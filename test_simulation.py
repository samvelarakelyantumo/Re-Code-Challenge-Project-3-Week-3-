import pytest

from config import Config
from plan import generate_plan
from simulate import simulate, format_simulation
from test_core import make_data


def plan_for(limit):
    return generate_plan(make_data(), Config(max_parallel=limit))


def test_event_steps_limit_two():
    steps = simulate(plan_for(2))
    assert [s["time"] for s in steps] == [0, 5, 10, 12, 18, 20]
    assert [sorted(s["active"]) for s in steps] == [[1, 2], [1, 4], [3, 4], [3], [5], []]
    assert [sorted(s["started"]) for s in steps] == [[1, 2], [4], [3], [], [5], []]
    assert [sorted(s["finished"]) for s in steps] == [[], [2], [1], [4], [3], [5]]


def test_slots_used_never_exceed_limit():
    for limit in (1, 2, 3):
        for s in simulate(plan_for(limit)):
            assert s["slots_used"] == len(s["active"]) <= limit


def test_every_unit_starts_once_and_finishes_once():
    steps = simulate(plan_for(2))
    started = [i for s in steps for i in s["started"]]
    finished = [i for s in steps for i in s["finished"]]
    assert sorted(started) == sorted(finished) == [1, 2, 3, 4, 5]


def test_last_step_is_total_time_and_nothing_is_active():
    plan = plan_for(1)
    last = simulate(plan)[-1]
    assert last["time"] == plan["summary"]["total_time"] == 32
    assert last["active"] == [] and last["waiting"] == []


def test_waiting_units_are_ready_but_have_no_slot():
    steps = simulate(plan_for(1))
    assert steps[0]["time"] == 0
    assert steps[0]["active"] == [1] and steps[0]["waiting"] == [2]
    # unit 3 is ready at 10 (when 1 ends) but only starts at 15
    at_10 = next(s for s in steps if s["time"] == 10)
    assert 3 in at_10["waiting"]


def test_nothing_waits_without_a_limit():
    assert all(s["waiting"] == [] for s in simulate(plan_for(None)))


def test_fixed_time_step():
    steps = simulate(plan_for(2), step=5)
    assert [s["time"] for s in steps] == [0, 5, 10, 15, 20]
    at_15 = steps[3]
    assert at_15["active"] == [3] and at_15["finished"] == [4] and at_15["started"] == []


def test_fixed_step_that_does_not_divide_total_ends_at_total():
    steps = simulate(plan_for(2), step=7)
    assert [s["time"] for s in steps] == [0, 7, 14, 20]
    assert [i for s in steps for i in s["started"]].count(5) == 1


def test_invalid_steps_rejected():
    for bad in (0, -1):
        with pytest.raises(ValueError):
            simulate(plan_for(2), step=bad)


def test_same_input_same_simulation():
    assert simulate(plan_for(2)) == simulate(plan_for(2))


def test_empty_plan():
    assert simulate({"units": [], "settings": {"max_parallel": None}}) == []


def test_text_output():
    plan = plan_for(2)
    text = format_simulation(plan, simulate(plan))
    assert "t = 0" in text and "(2/2)" in text and "Done at t = 20" in text
    assert "[1] alpha" in text
