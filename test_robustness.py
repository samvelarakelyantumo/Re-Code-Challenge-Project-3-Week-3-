"""Large and complex graphs, built by generate_graph.py (reproducible)."""
import time

import pytest

from analysis import critical_path, schedule_chain, summarize, compare_saved
from bundle import build_bundle
from config import Config, TIE_BREAKS
from generate_graph import generate_units
from node import Node
from plan import generate_plan
from registry import update_node
from scheduler import schedule_with_limit, peak_parallel
from simulate import simulate
from storage import load_nodes, save_nodes
from validate import validate_nodes, verify_schedule

SIZE = 500
LIMITS = [1, 2, 4, 16, None]

# name -> (max_deps, window): different shapes of graph
SHAPES = {
    "random": (8, 40),
    "dense": (10, SIZE),
    "chain": (1, 1),
    "independent": (0, 1),
    "wide_layers": (3, 120),
}


def build(shape, count=SIZE, seed=1):
    deps, window = SHAPES[shape]
    data = generate_units(count, deps, window, seed)
    if shape == "chain":
        for u in data[1:]:
            u["links_on"] = [u["id"] - 1]          # force a real 500-long chain
    return [Node(u["id"], u["label"], u["weight"], u["links_on"]) for u in data]


@pytest.fixture(scope="module", params=list(SHAPES))
def graph(request):
    nodes = build(request.param)
    validate_nodes(nodes)
    return request.param, nodes


def test_generator_is_reproducible_and_acyclic():
    assert generate_units(500, 8, 40, seed=3) == generate_units(500, 8, 40, seed=3)
    assert generate_units(500, 8, 40, seed=3) != generate_units(500, 8, 40, seed=4)
    for u in generate_units(500, 8, 40, seed=3):
        assert all(p < u["id"] for p in u["links_on"])
        assert len(set(u["links_on"])) == len(u["links_on"])


def test_random_graph_really_has_many_dependencies():
    data = generate_units(SIZE, 8, 40, seed=1)
    assert sum(len(u["links_on"]) for u in data) > 1500


@pytest.mark.parametrize("limit", LIMITS)
def test_schedule_is_valid_for_every_limit(graph, limit):
    shape, nodes = graph
    started = time.perf_counter()
    plan = generate_plan(nodes, Config(max_parallel=limit))   # verifies the schedule itself
    assert time.perf_counter() - started < 20, "scheduling 500 units is too slow"

    assert plan["summary"]["unit_count"] == SIZE
    if limit is not None:
        assert plan["summary"]["peak_parallel"] <= limit


@pytest.mark.parametrize("limit", LIMITS)
def test_total_time_respects_theory(graph, limit):
    """Lower bounds, and the classic guarantee of greedy list scheduling:
    total <= (2 - 1/m) * optimum <= (2 - 1/m) * max(critical path, work / m)."""
    shape, nodes = graph
    plan = generate_plan(nodes, Config(max_parallel=limit))
    total = plan["summary"]["total_time"]
    work = plan["summary"]["sequential_time"]
    cp = critical_path(plan)["length"]

    assert plan["summary"]["unlimited_total_time"] == cp
    assert total >= cp - 1e-6
    if limit is None:
        assert total == cp
    else:
        assert total >= work / limit - 1e-6
        assert total <= (2 - 1 / limit) * max(cp, work / limit) + 1e-6
    if limit == 1:
        assert total == work                       # never idle with one worker


def test_unlimited_is_never_slower_than_any_limit(graph):
    shape, nodes = graph
    unlimited = generate_plan(nodes, Config())["summary"]["total_time"]
    for limit in (1, 4, 16):
        assert generate_plan(nodes, Config(max_parallel=limit))["summary"]["total_time"] >= unlimited


def test_results_are_identical_across_runs_and_input_order(graph):
    shape, nodes = graph
    for tie_break in TIE_BREAKS:
        cfg = Config(max_parallel=4, tie_break=tie_break)
        first = generate_plan(nodes, cfg)
        assert generate_plan(nodes, cfg) == first
        shuffled = nodes[250:] + nodes[:250][::-1]
        assert generate_plan(shuffled, cfg) == first


def test_critical_path_is_a_real_chain(graph):
    shape, nodes = graph
    plan = generate_plan(nodes, Config(max_parallel=4))
    cp = critical_path(plan)
    by_id = {u["id"]: u for u in plan["units"]}

    assert sum(by_id[i]["duration"] for i in cp["path"]) == pytest.approx(cp["length"])
    for before, after in zip(cp["path"], cp["path"][1:]):
        assert before in by_id[after]["depends_on"]
    assert set(cp["path"]) <= set(cp["critical_units"])
    assert all(r["slack"] >= 0 for r in cp["ranking"])


def test_schedule_chain_explains_the_finish_time(graph):
    shape, nodes = graph
    plan = generate_plan(nodes, Config(max_parallel=4))
    chain = schedule_chain(plan)
    assert chain[0]["start"] == 0
    assert chain[-1]["end"] == plan["summary"]["total_time"]
    for a, b in zip(chain, chain[1:]):
        assert a["end"] == pytest.approx(b["start"])        # no gaps: it is one connected chain


def test_simulation_never_exceeds_the_limit(graph):
    shape, nodes = graph
    plan = generate_plan(nodes, Config(max_parallel=4))
    steps = simulate(plan)
    assert max(s["slots_used"] for s in steps) <= 4
    started = [i for s in steps for i in s["started"]]
    assert sorted(started) == list(range(1, SIZE + 1))


def test_summary_compare_and_bundle_work_on_large_plans(graph):
    shape, nodes = graph
    a = generate_plan(nodes, Config(max_parallel=2))
    b = generate_plan(nodes, Config(max_parallel=8, tie_break="critical_path"))
    sm = summarize(a)
    assert sm["total_units"] == SIZE
    r = compare_saved(a, b)
    assert r["duration"]["delta"] == pytest.approx(b["summary"]["total_time"] - a["summary"]["total_time"])
    bundle = build_bundle(a, Config(max_parallel=2), [("other", {"saved_at": "t", "plan": b})], now="x")
    assert bundle["current"]["summary"]["total_units"] == SIZE


def test_critical_path_tie_break_is_never_worse_than_id_on_random_graph():
    """Not a guarantee in theory, but a sanity check that the rule does something useful."""
    nodes = build("random")
    by_id = generate_plan(nodes, Config(max_parallel=2, tie_break="id"))["summary"]["total_time"]
    by_cp = generate_plan(nodes, Config(max_parallel=2, tie_break="critical_path"))["summary"]["total_time"]
    assert by_cp <= by_id * 1.05


def test_loop_in_a_large_graph_is_detected():
    nodes = build("random")
    nodes[0].parents.append(SIZE)          # unit 1 now needs the last unit
    with pytest.raises(ValueError):
        validate_nodes(nodes)
    with pytest.raises(ValueError):
        generate_plan(nodes, Config())


def test_invalid_update_on_large_chain_is_rejected_and_changes_nothing():
    nodes = build("chain")
    with pytest.raises(ValueError, match="rejected"):
        update_node(nodes, 1, parents=[SIZE])       # would close the loop 1 -> 500 -> ... -> 1
    assert nodes[0].parents == []
    update_node(nodes, 250, weight=100)             # a valid change still works
    assert generate_plan(nodes, Config())["summary"]["total_time"] > 500


def test_large_graph_survives_save_and_load(tmp_path):
    nodes = build("random")
    file = str(tmp_path / "big.json")
    save_nodes(nodes, file)
    loaded = load_nodes(file)
    assert len(loaded) == SIZE
    assert generate_plan(loaded, Config(max_parallel=4)) == generate_plan(nodes, Config(max_parallel=4))


def test_verify_schedule_catches_a_broken_schedule():
    nodes = build("random", count=60)
    units = schedule_with_limit(nodes, Config(max_parallel=3))
    verify_schedule(nodes, units, 3)

    with pytest.raises(ValueError):                 # too many at once for a smaller limit
        if peak_parallel(units) > 1:
            verify_schedule(nodes, units, 1)
        else:
            raise ValueError
    broken = list(units)
    broken[-1] = type(broken[-1])(*(*[getattr(broken[-1], f) for f in
        ("node_id", "label", "weight", "earliest_start")], 0, broken[-1].weight, 1))
    with pytest.raises(ValueError):
        verify_schedule(nodes, broken, 3)


def test_many_seeds_stay_valid():
    for seed in range(1, 11):
        data = generate_units(150, 6, 30, seed)
        nodes = [Node(u["id"], u["label"], u["weight"], u["links_on"]) for u in data]
        for limit in (1, 3, None):
            generate_plan(nodes, Config(max_parallel=limit))
