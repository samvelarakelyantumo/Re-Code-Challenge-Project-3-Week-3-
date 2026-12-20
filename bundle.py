from dataclasses import asdict
from datetime import datetime, timezone

from analysis import critical_path, schedule_chain, summarize
from plan import write_json_atomic
from simulate import simulate
from timeline import render_timeline

BUNDLE_VERSION = 1


def build_entry(plan, timeline_width):
    """Everything known about one plan, in one structure."""
    return {
        "plan": plan,
        "timeline": {
            "width": timeline_width,
            "text": render_timeline(plan, timeline_width).splitlines(),
        },
        "summary": summarize(plan),
        "critical_path": critical_path(plan),
        "schedule_chain": schedule_chain(plan),
        "simulation": simulate(plan),
    }


def build_bundle(plan, config, saved=None, now=None):
    """One structured bundle: current plan (+ optionally all saved plans),
    timelines, analysis and metadata. Only metadata.created_at and the
    saved_at values change between runs with identical input."""
    now = now or datetime.now(timezone.utc).isoformat(timespec="seconds")
    saved = saved or []

    settings = asdict(config)
    return {
        "metadata": {
            "bundle_version": BUNDLE_VERSION,
            "program": "unit-scheduler",
            "created_at": now,
            "plan_id": plan["plan_id"],
            "unit_count": plan["summary"]["unit_count"],
            "settings": {k: settings[k] for k in ("max_parallel", "tie_break", "timeline_width")},
            "saved_plan_names": [name for name, _ in saved],
        },
        "current": build_entry(plan, config.timeline_width),
        "saved_plans": {
            name: {"saved_at": entry["saved_at"],
                   **build_entry(entry["plan"], config.timeline_width)}
            for name, entry in saved
        },
    }


def save_bundle(bundle, filename):
    write_json_atomic(bundle, filename)
