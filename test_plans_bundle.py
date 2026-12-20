import json

import pytest

from bundle import build_bundle, save_bundle
from config import Config
from plan import generate_plan
from plan_store import (
    save_plan, load_plan, list_plans, delete_plan, nodes_from_plan, check_name,
)
from test_core import make_data


def plan_for(limit):
    return generate_plan(make_data(), Config(max_parallel=limit))


def test_save_and_load_independent_plans(tmp_path):
    file = str(tmp_path / "plans.json")
    p1, p2 = plan_for(1), plan_for(2)
    save_plan(p1, "slow", file)
    save_plan(p2, "fast", file)

    assert load_plan(file, "slow")["plan"] == p1
    assert load_plan(file, "fast")["plan"] == p2
    assert [n for n, _ in list_plans(file)] == ["fast", "slow"]

    delete_plan(file, "slow")
    assert [n for n, _ in list_plans(file)] == ["fast"]
    assert load_plan(file, "fast")["plan"] == p2       # other plan untouched


def test_overwrite_needs_force(tmp_path):
    file = str(tmp_path / "plans.json")
    save_plan(plan_for(1), "x", file)
    with pytest.raises(ValueError, match="already exists"):
        save_plan(plan_for(2), "x", file)
    save_plan(plan_for(2), "x", file, overwrite=True)
    assert load_plan(file, "x")["plan"]["settings"]["max_parallel"] == 2


def test_bad_and_reserved_names():
    for bad in ("", " ", "a b", "../x", "-x", "x" * 41, None, 5):
        with pytest.raises(ValueError):
            check_name(bad)
    for reserved in ("current", "CURRENT"):
        with pytest.raises(ValueError, match="reserved"):
            check_name(reserved)
    check_name("plan-1.v2_final")


def test_missing_plan_and_missing_file(tmp_path):
    file = str(tmp_path / "plans.json")
    assert list_plans(file) == []
    with pytest.raises(ValueError, match="No saved plan"):
        load_plan(file, "nope")
    with pytest.raises(ValueError):
        delete_plan(file, "nope")


def test_corrupted_plan_file_is_reported(tmp_path):
    file = tmp_path / "plans.json"
    for text in ("not json", "[]", '{"plans": {"a": {}}}', '{"plans": 5}'):
        file.write_text(text)
        with pytest.raises(ValueError, match="corrupted"):
            list_plans(str(file))


def test_restore_units_from_saved_plan(tmp_path):
    file = str(tmp_path / "plans.json")
    save_plan(plan_for(2), "x", file)
    nodes = nodes_from_plan(load_plan(file, "x")["plan"])
    assert [n.node_id for n in nodes] == [1, 2, 3, 4, 5]
    assert nodes[4].parents == [3, 4]
    assert generate_plan(nodes, Config(max_parallel=2)) == plan_for(2)


def test_bundle_contains_plan_timeline_and_metadata(tmp_path):
    cfg = Config(max_parallel=2)
    plan = plan_for(2)
    saved = [("slow", {"saved_at": "t0", "plan": plan_for(1)})]
    bundle = build_bundle(plan, cfg, saved, now="2026-01-01T00:00:00+00:00")

    assert set(bundle) == {"metadata", "current", "saved_plans"}
    meta = bundle["metadata"]
    assert meta["plan_id"] == plan["plan_id"] and meta["unit_count"] == 5
    assert meta["saved_plan_names"] == ["slow"]
    assert meta["settings"]["max_parallel"] == 2

    cur = bundle["current"]
    assert set(cur) == {"plan", "timeline", "summary", "critical_path",
                        "schedule_chain", "simulation"}
    assert cur["plan"] == plan
    assert any("[3] gamma" in line for line in cur["timeline"]["text"])
    assert bundle["saved_plans"]["slow"]["plan"]["summary"]["total_time"] == 32
    assert bundle["saved_plans"]["slow"]["saved_at"] == "t0"

    file = str(tmp_path / "b.json")
    save_bundle(bundle, file)
    assert json.load(open(file)) == bundle


def test_bundle_is_deterministic_for_same_input():
    cfg = Config(max_parallel=2)
    a = build_bundle(plan_for(2), cfg, now="x")
    b = build_bundle(plan_for(2), cfg, now="x")
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
