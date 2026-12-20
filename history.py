import json
import os
from datetime import datetime, timezone

from plan import write_json_atomic


def load_history(filename):
    if not os.path.exists(filename):
        return []

    try:
        with open(filename, "r", encoding="utf-8") as file:
            history = json.load(file)
        if not isinstance(history, list):
            raise TypeError
        for entry in history:
            entry["run"], entry["plan_id"], entry["plan"]  # must exist
    except (json.JSONDecodeError, KeyError, TypeError):
        raise ValueError(f"File {filename} is corrupted or has a wrong format")
    return history


def record_run(plan, filename, limit):
    """Store a plan in the history file.

    If it is identical to the latest stored plan nothing is added.
    Returns (entry, added).
    """
    history = load_history(filename)

    if history and history[-1]["plan_id"] == plan["plan_id"]:
        return history[-1], False

    entry = {
        "run": history[-1]["run"] + 1 if history else 1,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "plan_id": plan["plan_id"],
        "plan": plan,
    }
    history.append(entry)
    write_json_atomic(history[-limit:], filename)
    return entry, True


def get_run(history, run):
    for entry in history:
        if entry["run"] == run:
            return entry
    raise ValueError(f"Run {run} not found in history")


def compare_plans(old, new):
    """Return a list of readable differences between two plans."""
    changes = []

    for key in ("max_parallel", "tie_break"):
        a, b = old["settings"][key], new["settings"][key]
        if a != b:
            changes.append(f"setting {key}: {a} -> {b}")

    for key, a in old["summary"].items():
        b = new["summary"][key]
        if a != b:
            changes.append(f"{key}: {a:g} -> {b:g}" if isinstance(a, (int, float))
                           else f"{key}: {a} -> {b}")

    old_units = {u["id"]: u for u in old["units"]}
    new_units = {u["id"]: u for u in new["units"]}

    for uid in sorted(old_units.keys() - new_units.keys()):
        changes.append(f"unit {uid} ({old_units[uid]['label']}) was removed")
    for uid in sorted(new_units.keys() - old_units.keys()):
        changes.append(f"unit {uid} ({new_units[uid]['label']}) was added")

    for uid in sorted(old_units.keys() & new_units.keys()):
        a, b = old_units[uid], new_units[uid]
        diffs = [
            f"{k} {a[k]} -> {b[k]}"
            for k in ("duration", "depends_on", "start", "end", "phase")
            if a[k] != b[k]
        ]
        if diffs:
            changes.append(f"unit {uid} ({b['label']}): " + ", ".join(diffs))

    return changes


def format_history(history):
    if not history:
        return "No runs stored yet"

    lines = ["Run  Plan ID       Created (UTC)              Total  Parallel limit"]
    for e in history:
        p = e["plan"]
        limit = p["settings"]["max_parallel"]
        lines.append(
            f"{e['run']:<4} {e['plan_id']:<13} {e['created_at']:<26} "
            f"{p['summary']['total_time']:<6g} {'unlimited' if limit is None else limit}"
        )
    return "\n".join(lines)


def format_comparison(old_entry, new_entry):
    changes = compare_plans(old_entry["plan"], new_entry["plan"])
    head = f"Run {old_entry['run']} ({old_entry['plan_id']}) vs " \
           f"run {new_entry['run']} ({new_entry['plan_id']})"
    if not changes:
        return head + ": no differences"
    return head + ":\n" + "\n".join("  - " + c for c in changes)
