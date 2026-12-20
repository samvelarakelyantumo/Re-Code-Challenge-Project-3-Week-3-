import pytest

from analysis import (
    critical_path, schedule_chain, summarize, format_summary, compare_saved,
    format_plan_comparison, explain_pair, explain_unit, phase_activity,
)
from config import Config
from node import Node
from plan import generate_plan
from registry import add_node, add_edge
from test_core import make_data


def plan_for(limit=None, tie_break="id", nodes=None):
    return generate_plan(nodes or make_data(), Config(max_parallel=limit, tie_break=tie_break))


# ---------------- critical path ----------------

def test_critical_path_of_sample_graph():
    cp = critical_path(plan_for())
    assert cp["length"] == 20
    assert cp["path"] == [1, 3, 5]                 # 10 + 8 + 2
    assert cp["critical_units"] == [1, 3, 5]


def test_slack_of_non_critical_units():
    cp = critical_path(plan_for())
    slack = {r["id"]: r["slack"] for r in cp["ranking"]}
    assert slack == {1: 0, 3: 0, 5: 0, 2: 6, 4: 6}   # 2 -> 4 -> 5 is 14 long


def test_ranking_puts_critical_and_most_blocking_units_first():
    ids = [r["id"] for r in critical_path(plan_for())["ranking"]]
    assert ids == [1, 3, 5, 2, 4]
    downstream = {r["id"]: r["downstream"] for r in critical_path(plan_for())["ranking"]}
    assert downstream == {1: 2, 2: 2, 3: 1, 4: 1, 5: 0}


def test_critical_path_ignores_parallel_limit():
    free, limited = critical_path(plan_for(limit=None)), critical_path(plan_for(limit=1))
    assert free["path"] == limited["path"] == [1, 3, 5]
    assert free["length"] == limited["length"] == 20


def test_critical_path_with_two_equal_paths_picks_lowest_id():
    nodes = []
    add_node(nodes, Node(1, "a", 5))
    add_node(nodes, Node(2, "b", 5))
    add_node(nodes, Node(3, "end", 1))
    add_edge(nodes, 3, 1)
    add_edge(nodes, 3, 2)
    cp = critical_path(plan_for(nodes=nodes))
    assert cp["critical_units"] == [1, 2, 3]
    assert cp["path"] == [1, 3]


def test_critical_path_single_unit_and_empty():
    nodes = []
    add_node(nodes, Node(1, "only", 4))
    assert critical_path(plan_for(nodes=nodes))["path"] == [1]
    assert critical_path({"units": []})["length"] == 0


def test_critical_path_rejects_circular_plan():
    plan = plan_for()
    plan["units"][0]["depends_on"] = [5]   # 1 needs 5, but 5 needs 3 needs 1
    with pytest.raises(ValueError, match="circular"):
        critical_path(plan)


def test_schedule_chain_with_limit_one():
    chain = schedule_chain(plan_for(limit=1))
    assert [c["id"] for c in chain] == [1, 2, 3, 4, 5]
    assert [c["kind"] for c in chain] == [None, "slot", "slot", "slot", "dependency"]
    assert chain[-1]["end"] == 32


def test_schedule_chain_without_limit_follows_critical_path():
    chain = schedule_chain(plan_for())
    assert [c["id"] for c in chain] == [1, 3, 5]
    assert all(c["kind"] in (None, "dependency") for c in chain)


# ---------------- summary ----------------

def test_summary_with_limit_two():
    sm = summarize(plan_for(limit=2))
    assert sm["total_units"] == 5
    assert sm["phases"] == 4
    assert sm["parallel_phases"] == 3
    assert sm["peak_parallel"] == 2
    assert sm["average_parallel"] == 1.6      # 32 units of work / 20
    assert sm["speedup"] == 1.6
    assert sm["bottlenecks"]["limit_delay"] == 0
    assert [r["id"] for r in sm["bottlenecks"]["critical_units"]] == [1, 3, 5]


def test_summary_reports_cost_of_the_limit():
    sm = summarize(plan_for(limit=1))
    b = sm["bottlenecks"]
    assert b["limit_delay"] == 12
    assert b["delayed_units"] == 4
    assert [d["id"] for d in b["most_delayed"]] == [4, 5, 2]
    text = format_summary(sm)
    assert "Units:" in text and "Phases:" in text and "Bottlenecks:" in text
    assert "adds 12 units" in text


def test_phase_activity_counts_running_units():
    act = phase_activity(plan_for(limit=2))
    assert [(a["start"], a["starting"], a["active"]) for a in act] == \
        [(0, 2, 2), (5, 1, 2), (10, 1, 2), (18, 1, 1)]


# ---------------- comparing plans ----------------

def test_compare_duration_parallelism_and_ordering():
    a, b = plan_for(limit=1), plan_for(limit=2)
    r = compare_saved(a, b)
    assert r["duration"]["a"] == 32 and r["duration"]["b"] == 20
    assert r["duration"]["delta"] == -12
    assert r["parallelism"]["limit"] == {"a": 1, "b": 2}
    assert r["parallelism"]["peak"] == {"a": 1, "b": 2}
    assert r["ordering"]["same_order"] is False
    assert r["ordering"]["order_a"] == [1, 2, 3, 4, 5]
    assert r["ordering"]["order_b"] == [1, 2, 4, 3, 5]
    assert {m["id"] for m in r["ordering"]["moved"]} == {3, 4}


def test_compare_identical_plans_has_no_differences():
    r = compare_saved(plan_for(limit=2), plan_for(limit=2))
    assert r["duration"]["delta"] == 0
    assert r["ordering"]["same_order"] and r["ordering"]["moved"] == []
    assert "Same start order" in format_plan_comparison("x", "y", r)


def test_compare_plans_with_different_units():
    nodes = make_data()
    other = make_data()
    add_node(other, Node(6, "extra", 3))
    r = compare_saved(plan_for(nodes=nodes), plan_for(nodes=other))
    assert r["ordering"]["only_in_b"] == [6]
    assert r["ordering"]["only_in_a"] == []


def test_comparison_text_mentions_the_key_numbers():
    text = format_plan_comparison("slow", "fast", compare_saved(plan_for(limit=1), plan_for(limit=2)))
    assert "A: 32" in text and "B: 20" in text and "B is faster" in text


# ---------------- conflict explanations ----------------

def test_dependency_conflict_direct_and_indirect():
    plan = plan_for(limit=2)
    direct = explain_pair(plan, 3, 1)
    assert direct["kind"] == "dependency" and direct["path"] == [3, 1]
    assert direct["parallel_possible"] is False

    indirect = explain_pair(plan, 1, 5)          # 5 needs 3 needs 1
    assert indirect["kind"] == "dependency" and indirect["path"] == [5, 3, 1]
    assert "through" in indirect["lines"][0]


def test_limit_is_named_as_the_reason():
    r = explain_pair(plan_for(limit=1), 3, 4)
    assert r["kind"] == "limit" and r["parallel_possible"] is True
    text = " ".join(r["lines"])
    assert "parallel limit of 1" in text and "freed a slot" in text


def test_units_that_really_overlap():
    r = explain_pair(plan_for(limit=2), 3, 4)    # 4: 5-12, 3: 10-18
    assert r["kind"] == "overlap"
    assert "from 10 to 12" in r["lines"][0]


def test_independent_units_separated_only_by_timing():
    r = explain_pair(plan_for(limit=2), 2, 3)    # 2 ends at 5, 3 cannot start before 10
    assert r["kind"] == "timing"


def test_explain_pair_is_symmetric_in_kind():
    plan = plan_for(limit=1)
    assert explain_pair(plan, 3, 4)["kind"] == explain_pair(plan, 4, 3)["kind"]


def test_explain_errors():
    plan = plan_for()
    with pytest.raises(ValueError):
        explain_pair(plan, 1, 99)
    with pytest.raises(ValueError):
        explain_pair(plan, 2, 2)


def test_explain_unit_waiting_for_slot_and_not_waiting():
    waiting = " ".join(explain_unit(plan_for(limit=1), 4))
    assert "ready at 15" in waiting and "started at 23" in waiting
    prompt = " ".join(explain_unit(plan_for(limit=2), 3))
    assert "as soon as it was ready" in prompt
