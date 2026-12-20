import json
import os
import re
from datetime import datetime, timezone

from node import Node
from plan import write_json_atomic
from validate import validate_nodes

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,39}$")
RESERVED = ("current",)   # 'current' always means "the plan of the data file right now"

_PLAN_KEYS = ("plan_id", "settings", "summary", "units", "phases")
_UNIT_KEYS = ("id", "label", "duration", "depends_on", "earliest_start",
              "start", "end", "delay", "phase")


def check_name(name):
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise ValueError(
            "Plan name must be 1-40 characters: letters, digits, '_', '-' or '.', "
            "starting with a letter or digit"
        )
    if name.lower() in RESERVED:
        raise ValueError(f"'{name}' is a reserved name")


def _read(filename):
    if not os.path.exists(filename):
        return {}

    try:
        with open(filename, "r", encoding="utf-8") as file:
            plans = json.load(file)["plans"]
        if not isinstance(plans, dict):
            raise TypeError
        for entry in plans.values():
            entry["saved_at"]
            for key in _PLAN_KEYS:
                entry["plan"][key]
            for unit in entry["plan"]["units"]:
                for key in _UNIT_KEYS:
                    unit[key]
    except (json.JSONDecodeError, KeyError, TypeError):
        raise ValueError(f"File {filename} is corrupted or has a wrong format")
    return plans


def save_plan(plan, name, filename, overwrite=False):
    """Store a plan under a user-defined name. Plans are fully independent."""
    check_name(name)
    plans = _read(filename)

    if name in plans and not overwrite:
        raise ValueError(f"A plan named '{name}' already exists (use --force to replace it)")

    entry = {
        "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "plan": plan,
    }
    plans[name] = entry
    write_json_atomic({"plans": plans}, filename)
    return entry


def load_plan(filename, name):
    plans = _read(filename)
    if name not in plans:
        known = ", ".join(sorted(plans)) or "none saved yet"
        raise ValueError(f"No saved plan named '{name}' (saved plans: {known})")
    return plans[name]


def list_plans(filename):
    plans = _read(filename)
    return [(name, plans[name]) for name in sorted(plans)]


def delete_plan(filename, name):
    plans = _read(filename)
    if name not in plans:
        raise ValueError(f"No saved plan named '{name}'")
    del plans[name]
    write_json_atomic({"plans": plans}, filename)


def nodes_from_plan(plan):
    """Rebuild the units (nodes) a plan was made from."""
    nodes = [
        Node(u["id"], u["label"], u["duration"], list(u["depends_on"]))
        for u in sorted(plan["units"], key=lambda u: u["id"])
    ]
    validate_nodes(nodes)
    return nodes


def format_plan_list(entries):
    if not entries:
        return "No saved plans yet"
    lines = ["Name                  Plan ID       Units  Total  Limit      Saved (UTC)"]
    for name, e in entries:
        p = e["plan"]
        limit = p["settings"]["max_parallel"]
        lines.append(
            f"{name:<21} {p['plan_id']:<13} {p['summary']['unit_count']:<6} "
            f"{p['summary']['total_time']:<6g} {'unlimited' if limit is None else limit:<10} "
            f"{e['saved_at']}"
        )
    return "\n".join(lines)
