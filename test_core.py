import pytest

from node import Node
from registry import add_node, add_edge
from scheduler import build_layers, make_schedule
from storage import save_nodes, load_nodes


def make_data():
    nodes = []
    add_node(nodes, Node(1, "alpha", 10))
    add_node(nodes, Node(2, "beta", 5))
    add_node(nodes, Node(3, "gamma", 8))
    add_node(nodes, Node(4, "delta", 7))
    add_node(nodes, Node(5, "omega", 2))
    add_edge(nodes, 3, 1)
    add_edge(nodes, 4, 2)
    add_edge(nodes, 5, 3)
    add_edge(nodes, 5, 4)
    return nodes


def test_weight_must_be_positive():
    with pytest.raises(ValueError):
        Node(1, "bad", 0)
    with pytest.raises(ValueError):
        Node(1, "bad", -5)


def test_duplicate_label_rejected():
    nodes = []
    add_node(nodes, Node(1, "Alpha", 10))
    with pytest.raises(ValueError):
        add_node(nodes, Node(2, "alpha", 5))


def test_link_to_missing_node_rejected():
    nodes = []
    add_node(nodes, Node(1, "alpha", 10))
    with pytest.raises(ValueError):
        add_edge(nodes, 1, 99)


def test_loop_is_rejected():
    nodes = make_data()
    with pytest.raises(ValueError):
        add_edge(nodes, 1, 3)  # 3 already needs 1


def test_layers_are_independent_groups():
    layers = build_layers(make_data())
    ids = [[node.node_id for node in layer] for layer in layers]
    assert ids == [[1, 2], [3, 4], [5]]


def test_total_uses_parallel_work():
    schedule, total, sequential = make_schedule(make_data())
    assert total == 20
    assert sequential == 32


def test_impossible_schedule_reports_error():
    nodes = make_data()
    nodes[0].parents.append(5)  # force a loop by hand
    with pytest.raises(ValueError, match="Impossible"):
        build_layers(nodes)


def test_json_roundtrip(tmp_path):
    file = tmp_path / "data.json"
    nodes = make_data()
    save_nodes(nodes, str(file))
    loaded = load_nodes(str(file))
    assert [n.node_id for n in loaded] == [1, 2, 3, 4, 5]
    assert loaded[4].parents == [3, 4]

# ---------- new features ----------

from config import Config, load_config, save_config, update_config
from scheduler import earliest_starts, schedule_with_limit, build_phases, peak_parallel
from registry import update_node, remove_edge
from plan import generate_plan, save_plan_json, save_plan_csv
from timeline import render_timeline
from history import record_run, load_history, compare_plans


def run(nodes, **kw):
    units = schedule_with_limit(nodes, Config(**kw))
    return {u.node_id: (u.start, u.end) for u in units}


def test_earliest_starts_ignore_limit():
    starts, finishes = earliest_starts(make_data())
    assert starts == {1: 0, 2: 0, 3: 10, 4: 5, 5: 18}
    assert finishes[5] == 20


def test_limit_two_schedule():
    times = run(make_data(), max_parallel=2)
    assert times == {1: (0, 10), 2: (0, 5), 4: (5, 12), 3: (10, 18), 5: (18, 20)}


def test_limit_one_is_sequential():
    units = schedule_with_limit(make_data(), Config(max_parallel=1))
    assert max(u.end for u in units) == 32
    assert peak_parallel(units) == 1


def test_no_limit_matches_earliest_starts():
    nodes = make_data()
    starts, _ = earliest_starts(nodes)
    assert {i: t[0] for i, t in run(nodes).items()} == starts


def test_phases_group_units_that_start_together():
    units = schedule_with_limit(make_data(), Config(max_parallel=2))
    phases = [[u.node_id for u in g] for g in build_phases(units)]
    assert phases == [[1, 2], [4], [3], [5]]
    assert all(len(g) <= 2 for g in phases)


def test_limit_is_never_exceeded():
    for limit in (1, 2, 3):
        units = schedule_with_limit(make_data(), Config(max_parallel=limit))
        assert peak_parallel(units) <= limit


def test_tie_break_rules_change_order():
    nodes = []
    add_node(nodes, Node(1, "short", 3))
    add_node(nodes, Node(2, "long", 9))
    assert run(nodes, max_parallel=1, tie_break="id")[1][0] == 0
    assert run(nodes, max_parallel=1, tie_break="longest_first")[2][0] == 0
    assert run(nodes, max_parallel=1, tie_break="shortest_first")[1][0] == 0
    assert run(nodes, max_parallel=1, tie_break="label")[2][0] == 0  # "long" < "short"


def test_critical_path_tie_break():
    nodes = []
    add_node(nodes, Node(1, "side", 5))
    add_node(nodes, Node(2, "head", 1))
    add_node(nodes, Node(3, "tail", 10))
    add_edge(nodes, 3, 2)
    assert run(nodes, max_parallel=1, tie_break="id")[1][0] == 0
    assert run(nodes, max_parallel=1, tie_break="critical_path")[2][0] == 0


def test_config_validation_and_roundtrip(tmp_path):
    for bad in (dict(max_parallel=0), dict(max_parallel=True),
                dict(tie_break="random"), dict(timeline_width=2),
                dict(history_limit=0)):
        with pytest.raises(ValueError):
            Config(**bad)

    file = str(tmp_path / "c.json")
    save_config(Config(max_parallel=3, tie_break="label"), file)
    assert load_config(file) == Config(max_parallel=3, tie_break="label")
    assert load_config(str(tmp_path / "missing.json")) == Config()
    assert update_config(Config(), "max_parallel", "none").max_parallel is None
    with pytest.raises(ValueError):
        update_config(Config(), "nope", "1")


def test_update_weight_changes_plan():
    nodes = make_data()
    before = generate_plan(nodes, Config(max_parallel=2))
    update_node(nodes, 1, weight=20)
    after = generate_plan(nodes, Config(max_parallel=2))
    assert before["summary"]["total_time"] == 20
    assert after["summary"]["total_time"] == 30
    assert before["plan_id"] != after["plan_id"]


def test_update_dependencies():
    nodes = make_data()
    update_node(nodes, 5, parents=[1])
    assert find(nodes, 5).parents == [1]
    update_node(nodes, 5, parents=[])
    assert find(nodes, 5).parents == []


def find(nodes, node_id):
    return next(n for n in nodes if n.node_id == node_id)


def test_invalid_updates_change_nothing():
    nodes = make_data()
    for kwargs in (
        dict(weight=-1),
        dict(weight=0),
        dict(weight=float("nan")),
        dict(parents=[99]),          # unknown
        dict(parents=[1, 1]),        # duplicate
        dict(parents=[5]),           # self
        dict(),                      # nothing to do
    ):
        with pytest.raises(ValueError):
            update_node(nodes, 5 if "parents" in kwargs and 5 in kwargs["parents"] else 1, **kwargs)
    with pytest.raises(ValueError):
        update_node(nodes, 1, parents=[5])   # 5 depends on 1 -> loop
    with pytest.raises(ValueError):
        update_node(nodes, 42, weight=3)     # unknown node

    assert find(nodes, 1).weight == 10 and find(nodes, 1).parents == []
    assert find(nodes, 5).parents == [3, 4]


def test_remove_edge():
    nodes = make_data()
    assert remove_edge(nodes, 5, 4) is True
    assert remove_edge(nodes, 5, 4) is False
    assert find(nodes, 5).parents == [3]


def test_plan_is_identical_across_runs_and_input_order():
    cfg = Config(max_parallel=2, tie_break="critical_path")
    first = generate_plan(make_data(), cfg)
    for _ in range(5):
        assert generate_plan(make_data(), cfg) == first
    assert generate_plan(list(reversed(make_data())), cfg) == first


def test_plan_contents_and_files(tmp_path):
    plan = generate_plan(make_data(), Config(max_parallel=2))
    s = plan["summary"]
    assert (s["total_time"], s["unlimited_total_time"], s["sequential_time"]) == (20, 20, 32)
    delayed = {u["id"]: u["delay"] for u in plan["units"]}
    assert delayed == {1: 0, 2: 0, 4: 0, 3: 0, 5: 0}

    save_plan_json(plan, str(tmp_path / "p.json"))
    save_plan_csv(plan, str(tmp_path / "p.csv"))
    import json
    assert json.load(open(tmp_path / "p.json")) == plan
    assert len(open(tmp_path / "p.csv").read().splitlines()) == 6


def test_delay_shows_effect_of_limit():
    plan = generate_plan(make_data(), Config(max_parallel=1))
    assert plan["summary"]["total_time"] == 32
    assert plan["summary"]["unlimited_total_time"] == 20
    assert any(u["delay"] > 0 for u in plan["units"])


def test_timeline_is_aligned():
    plan = generate_plan(make_data(), Config(max_parallel=2))
    text = render_timeline(plan, 60)
    rows = [line for line in text.splitlines() if "|" in line and "#" in line]
    assert len(rows) == 5
    assert len({line.index("|") for line in rows}) == 1       # bars start together
    assert len({line.rindex("|") for line in rows}) == 1      # and end together
    assert "[3] gamma" in text


def test_history_stores_and_compares(tmp_path):
    file = str(tmp_path / "h.json")
    nodes = make_data()
    p1 = generate_plan(nodes, Config(max_parallel=2))

    _, added = record_run(p1, file, 10)
    assert added
    _, added = record_run(p1, file, 10)       # unchanged inputs: not stored twice
    assert not added

    update_node(nodes, 1, weight=20)
    p2 = generate_plan(nodes, Config(max_parallel=2))
    entry, added = record_run(p2, file, 10)
    assert added and entry["run"] == 2

    history = load_history(file)
    assert [e["run"] for e in history] == [1, 2]
    changes = compare_plans(history[0]["plan"], history[1]["plan"])
    assert any("total_time: 20 -> 30" in c for c in changes)
    assert any(c.startswith("unit 1") for c in changes)


def test_history_limit_keeps_newest(tmp_path):
    file = str(tmp_path / "h.json")
    nodes = make_data()
    for w in (11, 12, 13):
        update_node(nodes, 1, weight=w)
        record_run(generate_plan(nodes, Config()), file, 2)
    assert [e["run"] for e in load_history(file)] == [2, 3]


def test_loading_file_with_unknown_dependency_fails(tmp_path):
    file = tmp_path / "d.json"
    file.write_text('{"nodes":[{"id":1,"label":"a","weight":1,"links_on":[7]}]}')
    with pytest.raises(ValueError, match="unknown ID"):
        load_nodes(str(file))


def test_zero_parallel_limit_is_rejected_not_unlimited():
    with pytest.raises(ValueError):
        update_config(Config(), "max_parallel", "0")
