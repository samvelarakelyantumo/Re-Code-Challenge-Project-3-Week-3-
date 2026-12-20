import csv
import hashlib
import json
import os

from scheduler import (
    schedule_with_limit, earliest_starts, build_phases, peak_parallel,
)
from timeline import render_timeline
from validate import validate_nodes, verify_schedule

PLAN_VERSION = 1


def clean_number(x):
    """Clean number for output: 10.0 -> 10, 0.30000000000000004 -> 0.3"""
    x = round(float(x), 9)
    return int(x) if x == int(x) else x


def _plan_id(body):
    text = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def generate_plan(nodes, config):
    """Build the full execution plan as plain data (dicts and lists).

    The plan has no timestamps, so the same inputs always give the same
    plan (and the same plan_id).
    """
    validate_nodes(nodes)
    units = schedule_with_limit(nodes, config)
    verify_schedule(nodes, units, config.max_parallel)

    by_id = {n.node_id: n for n in nodes}
    _, earliest_finish = earliest_starts(nodes)
    total = max((u.end for u in units), default=0)

    body = {
        "version": PLAN_VERSION,
        "settings": {
            "max_parallel": config.max_parallel,
            "tie_break": config.tie_break,
        },
        "summary": {
            "unit_count": len(units),
            "phase_count": len(build_phases(units)),
            "total_time": clean_number(total),
            "unlimited_total_time": clean_number(max(earliest_finish.values(), default=0)),
            "sequential_time": clean_number(sum(n.weight for n in nodes)),
            "peak_parallel": peak_parallel(units),
        },
        "units": [
            {
                "id": u.node_id,
                "label": u.label,
                "duration": clean_number(u.weight),
                "depends_on": sorted(by_id[u.node_id].parents),
                "earliest_start": clean_number(u.earliest_start),
                "start": clean_number(u.start),
                "end": clean_number(u.end),
                "delay": clean_number(u.delay),
                "phase": u.phase,
            }
            for u in units
        ],
        "phases": [
            {
                "phase": group[0].phase,
                "start": clean_number(group[0].start),
                "units": [u.node_id for u in group],
            }
            for group in build_phases(units)
        ],
    }
    return {"plan_id": _plan_id(body), **body}


def format_plan(plan, config):
    s = plan["summary"]
    limit = plan["settings"]["max_parallel"]
    lines = [
        "",
        f"Plan {plan['plan_id']}  "
        f"(max parallel: {'unlimited' if limit is None else limit}, "
        f"tie-break: {plan['settings']['tie_break']})",
        "",
        "Phases (units that start together):",
    ]
    names = {u["id"]: f"[{u['id']}] {u['label']}" for u in plan["units"]}
    for ph in plan["phases"]:
        who = ", ".join(names[i] for i in ph["units"])
        lines.append(f"  Phase {ph['phase']} at {ph['start']:g}: {who}")

    lines += ["", "Units:"]
    lines.append(_table(
        ["ID", "Label", "Time", "Earliest", "Start", "End", "Delay"],
        [
            [u["id"], u["label"], f"{u['duration']:g}", f"{u['earliest_start']:g}",
             f"{u['start']:g}", f"{u['end']:g}", f"{u['delay']:g}"]
            for u in plan["units"]
        ],
    ))

    lines += [
        "",
        f"Total: {s['total_time']:g} units "
        f"(no limit: {s['unlimited_total_time']:g}, "
        f"one by one: {s['sequential_time']:g}, "
        f"peak parallel: {s['peak_parallel']})",
        "",
        "Timeline:",
        render_timeline(plan, config.timeline_width),
    ]
    return "\n".join(lines)


def format_earliest(nodes):
    """Earliest possible start of each unit, ignoring the parallel limit."""
    validate_nodes(nodes)
    starts, finishes = earliest_starts(nodes)
    rows = [
        [n.node_id, n.label, f"{starts[n.node_id]:g}", f"{finishes[n.node_id]:g}"]
        for n in sorted(nodes, key=lambda n: (starts[n.node_id], n.node_id))
    ]
    return "Earliest possible times (no parallel limit):\n" + _table(
        ["ID", "Label", "Earliest start", "Earliest end"], rows
    )


def _table(header, rows):
    rows = [[str(c) for c in row] for row in rows]
    widths = [max(len(str(h)), *(len(r[i]) for r in rows)) for i, h in enumerate(header)]
    out = ["  " + "  ".join(str(h).ljust(w) for h, w in zip(header, widths))]
    for row in rows:
        out.append("  " + "  ".join(c.ljust(w) for c, w in zip(row, widths)))
    return "\n".join(out)


# ---- saving ----

def write_json_atomic(data, filename):
    """Write to a temp file first so a crash never leaves a half-written file."""
    temp = filename + ".tmp"
    with open(temp, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)
        file.write("\n")
    os.replace(temp, filename)


def save_plan_json(plan, filename):
    write_json_atomic(plan, filename)


def save_plan_csv(plan, filename):
    with open(filename, "w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow([
            "id", "label", "duration", "depends_on",
            "earliest_start", "start", "end", "delay", "phase",
        ])
        for u in plan["units"]:
            writer.writerow([
                u["id"], u["label"], u["duration"],
                " ".join(str(d) for d in u["depends_on"]),
                u["earliest_start"], u["start"], u["end"], u["delay"], u["phase"],
            ])
