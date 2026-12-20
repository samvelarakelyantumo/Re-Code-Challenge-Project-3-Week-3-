"""Analysis of finished plans: critical path, bottlenecks, summary,
comparison of two plans, and explanations of why units cannot run together.

Everything here works on plan dictionaries (see plan.generate_plan), so it
works the same for a fresh plan and for a saved one.
"""
import heapq
from collections import deque

from plan import clean_number as _num

EPS = 1e-9


def _close(a, b):
    return abs(a - b) < EPS


def _index(plan):
    units = {u["id"]: u for u in plan["units"]}
    children = {i: [] for i in units}
    for u in plan["units"]:
        for p in u["depends_on"]:
            if p not in units:
                raise ValueError(f"Unit {u['id']} depends on unknown unit {p}")
            children[p].append(u["id"])
    for lst in children.values():
        lst.sort()
    return units, children


def _topological(units, children):
    waiting = {i: len(u["depends_on"]) for i, u in units.items()}
    heap = [i for i, n in waiting.items() if n == 0]
    heapq.heapify(heap)
    order = []
    while heap:
        i = heapq.heappop(heap)
        order.append(i)
        for c in children[i]:
            waiting[c] -= 1
            if waiting[c] == 0:
                heapq.heappush(heap, c)
    if len(order) != len(units):
        raise ValueError("Plan contains a circular dependency")
    return order


# ---------------------------------------------------------------- critical path

def critical_path(plan):
    """Dependency-only analysis (the parallel limit is ignored).

    slack      = how much a unit may slip without delaying the total time
    critical   = slack 0: any delay of these units delays the whole plan
    downstream = how many units directly or indirectly wait for it
    """
    units, children = _index(plan)
    if not units:
        return {"length": 0, "path": [], "critical_units": [], "ranking": []}

    order = _topological(units, children)
    early_start, early_end = {}, {}
    for i in order:
        early_start[i] = max((early_end[p] for p in units[i]["depends_on"]), default=0)
        early_end[i] = early_start[i] + units[i]["duration"]
    length = max(early_end.values())

    # tail = longest chain of work from the unit to the end (including itself)
    bit = {i: 1 << n for n, i in enumerate(order)}
    tail, reach = {}, {}
    for i in reversed(order):
        best, mask = 0, 0
        for c in children[i]:
            best = max(best, tail[c])
            mask |= bit[c] | reach[c]
        tail[i] = units[i]["duration"] + best
        reach[i] = mask      # bitmask of every unit that waits for i

    slack = {}
    for i in order:
        s = round(length - tail[i] - early_start[i], 9)
        slack[i] = 0 if abs(s) < EPS else s

    critical = [i for i in sorted(units) if slack[i] == 0]

    # one longest chain, always the lowest ID when there is a choice
    path = []
    starts = [i for i in critical if _close(early_start[i], 0)]
    if starts:
        cur = starts[0]
        path.append(cur)
        while True:
            nxt = [c for c in children[cur]
                   if slack[c] == 0 and _close(early_start[c], early_end[cur])]
            if not nxt:
                break
            cur = nxt[0]
            path.append(cur)

    on_path = set(path)
    ranking = [
        {
            "id": i,
            "label": units[i]["label"],
            "duration": units[i]["duration"],
            "slack": _num(slack[i]),
            "downstream": reach[i].bit_count(),
            "on_path": i in on_path,
        }
        for i in units
    ]
    ranking.sort(key=lambda r: (r["slack"], -r["downstream"], -r["duration"], r["id"]))

    return {
        "length": _num(length),
        "path": path,
        "critical_units": critical,
        "ranking": ranking,
    }


def schedule_chain(plan):
    """What really decides the finish time of the limited schedule.

    Starts from the unit that finishes last and walks back: each unit was held
    back either by a dependency that ended exactly when it started, or by a
    parallel slot that was freed at that moment. Returns the chain in time order.
    """
    units = {u["id"]: u for u in plan["units"]}
    if not units:
        return []

    last_end = max(u["end"] for u in units.values())
    cur = min(i for i, u in units.items() if _close(u["end"], last_end))

    chain, seen = [], set()
    while cur not in seen:
        seen.add(cur)
        u = units[cur]
        held, kind = None, None
        if u["start"] > EPS:
            deps = [p for p in u["depends_on"] if _close(units[p]["end"], u["start"])]
            if deps:
                held, kind = min(deps), "dependency"
            else:
                blockers = [i for i, o in units.items()
                            if i != cur and _close(o["end"], u["start"])]
                if blockers:
                    held, kind = min(blockers), "slot"
        chain.append({"id": cur, "label": u["label"], "start": u["start"],
                      "end": u["end"], "held_by": held, "kind": kind})
        if held is None:
            break
        cur = held

    chain.reverse()
    return chain


def _names(units, ids):
    return ", ".join(f"[{i}] {units[i]['label']}" for i in ids)


def _short_path(units, path, keep=(6, 3)):
    return _join_names([f"[{i}] {units[i]['label']}" for i in path], keep)


def _join_names(names, keep=(6, 3)):
    if len(names) > sum(keep) + 2:
        hidden = len(names) - sum(keep)
        names = names[:keep[0]] + [f"... {hidden} more ..."] + names[-keep[1]:]
    return " -> ".join(names)


def format_critical(plan, rows=15):
    units = {u["id"]: u for u in plan["units"]}
    if not units:
        return "Nothing added yet"

    cp = critical_path(plan)
    limit = plan["settings"]["max_parallel"]

    lines = [
        f"Critical path (dependencies only, length {cp['length']:g}):",
        "  " + _short_path(units, cp["path"]),
        "",
        "Units ranked by influence on total time:",
        "  (slack = how far it can slip without delaying the end; "
        "blocks = units waiting for it)",
        "  ID  Label                 Time   Slack  Blocks",
    ]
    for r in cp["ranking"][:rows]:
        mark = "  <- critical" if r["slack"] == 0 else ""
        lines.append(
            f"  {r['id']:<3} {r['label'][:20]:<21} {r['duration']:<6g} "
            f"{r['slack']:<6g} {r['downstream']:<6}{mark}"
        )
    if len(cp["ranking"]) > rows:
        lines.append(f"  ... and {len(cp['ranking']) - rows} more units")

    chain = schedule_chain(plan)
    lines += ["", f"What decides the finish time of this schedule "
                  f"(parallel limit: {'none' if limit is None else limit}):"]
    for link in chain:
        if link["kind"] == "dependency":
            why = f"started when its dependency [{link['held_by']}] ended"
        elif link["kind"] == "slot":
            why = f"waited for a free slot, freed by [{link['held_by']}]"
        else:
            why = "started at the beginning"
        lines.append(
            f"  [{link['id']}] {link['label']}: {link['start']:g} -> {link['end']:g}  ({why})"
        )
    return "\n".join(lines)


# -------------------------------------------------------------------- summary

def phase_activity(plan):
    """For each phase: how many units start and how many are running then."""
    out = []
    for ph in plan["phases"]:
        t = ph["start"]
        active = sum(1 for u in plan["units"]
                     if u["start"] <= t + EPS and u["end"] > t + EPS)
        out.append({"phase": ph["phase"], "start": t,
                    "starting": len(ph["units"]), "active": active})
    return out


def summarize(plan, top=3):
    s = plan["summary"]
    units = plan["units"]
    total = s["total_time"]
    busy = sum(u["duration"] for u in units)
    activity = phase_activity(plan)
    cp = critical_path(plan)
    label = {u["id"]: u["label"] for u in units}

    delayed = sorted((u for u in units if u["delay"] > EPS),
                     key=lambda u: (-u["delay"], u["id"]))

    return {
        "total_units": s["unit_count"],
        "phases": s["phase_count"],
        "parallel_phases": sum(1 for a in activity if a["active"] >= 2),
        "phase_activity": activity,
        "total_time": total,
        "unlimited_total_time": s["unlimited_total_time"],
        "sequential_time": s["sequential_time"],
        "speedup": round(s["sequential_time"] / total, 2) if total else 0,
        "peak_parallel": s["peak_parallel"],
        "average_parallel": round(busy / total, 2) if total else 0,
        "max_parallel": plan["settings"]["max_parallel"],
        "critical_path": {
            "length": cp["length"],
            "path": [{"id": i, "label": label[i]} for i in cp["path"]],
        },
        "bottlenecks": {
            "critical_units": [r for r in cp["ranking"] if r["slack"] == 0][:top],
            "limit_delay": _num(total - s["unlimited_total_time"]),
            "delayed_units": len(delayed),
            "most_delayed": [
                {"id": u["id"], "label": u["label"], "delay": u["delay"]}
                for u in delayed[:top]
            ],
        },
    }


def format_summary(sm):
    limit = sm["max_parallel"]
    path = _join_names([f"[{p['id']}] {p['label']}" for p in sm["critical_path"]["path"]])
    b = sm["bottlenecks"]

    lines = [
        "Summary",
        f"  Units:            {sm['total_units']}",
        f"  Phases:           {sm['phases']} "
        f"({sm['parallel_phases']} with units running in parallel)",
        f"  Total time:       {sm['total_time']:g} "
        f"(no limit: {sm['unlimited_total_time']:g}, "
        f"one by one: {sm['sequential_time']:g}, speed-up x{sm['speedup']:g})",
        f"  Parallelism:      peak {sm['peak_parallel']}, average {sm['average_parallel']:g}, "
        f"limit {'none' if limit is None else limit}",
        f"  Critical path:    {path or '-'} (length {sm['critical_path']['length']:g})",
        "  Bottlenecks:",
    ]
    if b["critical_units"]:
        lines.append("    Zero-slack units (any delay here delays the end):")
        for n, r in enumerate(b["critical_units"], start=1):
            lines.append(
                f"      {n}. [{r['id']}] {r['label']} - {r['duration']:g} units, "
                f"{r['downstream']} unit(s) wait for it"
            )
    if b["limit_delay"] > 0:
        lines.append(
            f"    Parallel limit: adds {b['limit_delay']:g} units to the total, "
            f"{b['delayed_units']} unit(s) start late"
        )
        for d in b["most_delayed"]:
            lines.append(f"      [{d['id']}] {d['label']} starts {d['delay']:g} late")
    else:
        lines.append("    Parallel limit: no effect on the total time")
    return "\n".join(lines)


# ------------------------------------------------------------ comparing plans

def _order(plan):
    return [u["id"] for u in sorted(plan["units"], key=lambda u: (u["start"], u["id"]))]


def compare_saved(a, b):
    """Differences in ordering, parallelism and total duration of two plans."""
    sa, sb = summarize(a), summarize(b)

    def pair(key):
        return {"a": sa[key], "b": sb[key]}

    order_a, order_b = _order(a), _order(b)
    common = set(order_a) & set(order_b)
    pos_a = {i: n for n, i in enumerate(x for x in order_a if x in common)}
    pos_b = {i: n for n, i in enumerate(x for x in order_b if x in common)}
    label = {u["id"]: u["label"] for u in a["units"] + b["units"]}
    moved = [
        {"id": i, "label": label[i], "from": pos_a[i] + 1, "to": pos_b[i] + 1}
        for i in sorted(common) if pos_a[i] != pos_b[i]
    ]

    return {
        "duration": {
            "a": sa["total_time"], "b": sb["total_time"],
            "delta": _num(sb["total_time"] - sa["total_time"]),
            "unlimited_a": sa["unlimited_total_time"],
            "unlimited_b": sb["unlimited_total_time"],
            "sequential_a": sa["sequential_time"],
            "sequential_b": sb["sequential_time"],
        },
        "parallelism": {
            "limit": {"a": sa["max_parallel"], "b": sb["max_parallel"]},
            "peak": pair("peak_parallel"),
            "average": pair("average_parallel"),
            "phases": pair("phases"),
            "parallel_phases": pair("parallel_phases"),
        },
        "ordering": {
            "same_order": order_a == order_b,
            "order_a": order_a,
            "order_b": order_b,
            "moved": moved,
            "only_in_a": sorted(set(order_a) - set(order_b)),
            "only_in_b": sorted(set(order_b) - set(order_a)),
        },
        "tie_break": {"a": a["settings"]["tie_break"], "b": b["settings"]["tie_break"]},
        "critical_path": {
            "a": sa["critical_path"]["length"],
            "b": sb["critical_path"]["length"],
        },
    }


def format_plan_comparison(name_a, name_b, r):
    d, p, o = r["duration"], r["parallelism"], r["ordering"]
    show = lambda v: "none" if v is None else f"{v:g}" if isinstance(v, (int, float)) else str(v)
    sign = f"{d['delta']:+g}"

    lines = [
        f"Comparing '{name_a}' (A) with '{name_b}' (B)",
        "",
        "Total duration:",
        f"  A: {d['a']:g}   B: {d['b']:g}   difference: {sign}"
        + ("  (B is faster)" if d["delta"] < 0 else "  (B is slower)" if d["delta"] > 0 else "  (same)"),
        f"  without a limit: A {d['unlimited_a']:g}, B {d['unlimited_b']:g}; "
        f"one by one: A {d['sequential_a']:g}, B {d['sequential_b']:g}",
        "",
        "Parallelism:",
        f"  limit:           A {show(p['limit']['a'])}   B {show(p['limit']['b'])}",
        f"  peak parallel:   A {show(p['peak']['a'])}   B {show(p['peak']['b'])}",
        f"  average:         A {show(p['average']['a'])}   B {show(p['average']['b'])}",
        f"  phases:          A {show(p['phases']['a'])}   B {show(p['phases']['b'])}",
        f"  parallel phases: A {show(p['parallel_phases']['a'])}   B {show(p['parallel_phases']['b'])}",
        f"  tie-break:       A {r['tie_break']['a']}   B {r['tie_break']['b']}",
        "",
        "Ordering (by start time):",
    ]
    if o["same_order"]:
        lines.append("  Same start order in both plans")
    else:
        lines.append("  A: " + " ".join(str(i) for i in o["order_a"][:40])
                     + (" ..." if len(o["order_a"]) > 40 else ""))
        lines.append("  B: " + " ".join(str(i) for i in o["order_b"][:40])
                     + (" ..." if len(o["order_b"]) > 40 else ""))
        for m in o["moved"][:20]:
            lines.append(f"  [{m['id']}] {m['label']}: position {m['from']} -> {m['to']}")
        if len(o["moved"]) > 20:
            lines.append(f"  ... and {len(o['moved']) - 20} more units moved")
    if o["only_in_a"]:
        lines.append("  only in A: " + ", ".join(str(i) for i in o["only_in_a"]))
    if o["only_in_b"]:
        lines.append("  only in B: " + ", ".join(str(i) for i in o["only_in_b"]))
    lines.append("")
    lines.append(f"Critical path length: A {r['critical_path']['a']:g}   B {r['critical_path']['b']:g}")
    return "\n".join(lines)


# ------------------------------------------------------- conflict explanations

def _needs_path(units, src, dst):
    """Shortest chain src needs ... needs dst, or None."""
    prev = {src: None}
    queue = deque([src])
    while queue:
        cur = queue.popleft()
        if cur == dst:
            path = []
            while cur is not None:
                path.append(cur)
                cur = prev[cur]
            return path[::-1]
        for p in sorted(units[cur]["depends_on"]):
            if p not in prev:
                prev[p] = cur
                queue.append(p)
    return None


def _units(plan, *ids):
    units = {u["id"]: u for u in plan["units"]}
    for i in ids:
        if i not in units:
            raise ValueError(f"Unit {i} not found in this plan")
    return units


def explain_unit(plan, uid):
    """Why did this unit start exactly when it did?"""
    units = _units(plan, uid)
    u = units[uid]
    limit = plan["settings"]["max_parallel"]
    ready = max((units[p]["end"] for p in u["depends_on"]), default=0)
    lines = []

    if u["depends_on"]:
        lines.append(
            f"[{uid}] needs {_names(units, sorted(u['depends_on']))}; the last of them "
            f"ends at {ready:g}, so [{uid}] is ready at {ready:g}."
        )
    else:
        lines.append(f"[{uid}] has no dependencies, so it is ready at time 0.")

    if u["start"] > ready + EPS:
        running = [i for i, o in units.items()
                   if i != uid and o["start"] <= ready + EPS and o["end"] > ready + EPS]
        lines.append(
            f"At time {ready:g} the parallel limit ({limit}) was already used by "
            f"{len(running)} running unit(s): {_names(units, running)}."
        )
        freed = [i for i, o in units.items() if i != uid and _close(o["end"], u["start"])]
        tail = f", when {_names(units, sorted(freed))} finished and freed a slot" if freed else ""
        lines.append(f"So [{uid}] had to wait and started at {u['start']:g}{tail}.")
    else:
        lines.append(f"[{uid}] started at {u['start']:g}, as soon as it was ready.")
        if u["delay"] > EPS:
            lines.append(
                f"That is {u['delay']:g} later than the best possible {u['earliest_start']:g} "
                f"because its dependencies were themselves delayed by the parallel limit."
            )
    return lines


def explain_pair(plan, a, b):
    """Explain why two units do (or do not) run in parallel.

    kind is one of: dependency, limit, timing, overlap.
    """
    units = _units(plan, a, b)
    if a == b:
        raise ValueError("Give two different units")

    ua, ub = units[a], units[b]
    name = lambda i: f"[{i}] {units[i]['label']}"
    limit = plan["settings"]["max_parallel"]

    # 1. one needs the other (directly or through others)
    for x, y in ((b, a), (a, b)):
        path = _needs_path(units, x, y)
        if path:
            how = "directly needs" if len(path) == 2 else "needs"
            lines = [f"{name(x)} {how} {name(y)}"
                     + ("" if len(path) == 2 else " through: " + " -> ".join(f"[{i}]" for i in path)) + ".",
                     f"So {name(x)} cannot start before {name(y)} ends at {units[y]['end']:g}: "
                     f"they can never run in parallel, whatever the limit is."]
            return {"parallel_possible": False, "kind": "dependency",
                    "path": path, "lines": lines}

    overlap_start = max(ua["start"], ub["start"])
    overlap_end = min(ua["end"], ub["end"])

    # 2. independent and they really overlap
    if overlap_end - overlap_start > EPS:
        return {"parallel_possible": True, "kind": "overlap", "path": None, "lines": [
            f"{name(a)} and {name(b)} do not depend on each other, and in this plan "
            f"they run in parallel from {overlap_start:g} to {overlap_end:g}."]}

    first, second = (a, b) if ua["start"] < ub["start"] else (b, a)
    uf, us = units[first], units[second]
    free_overlap = (min(uf["earliest_start"] + uf["duration"], us["earliest_start"] + us["duration"])
                    - max(uf["earliest_start"], us["earliest_start"]))

    # 3. independent, would overlap without the limit -> the limit separates them
    if free_overlap > EPS:
        lines = [
            f"{name(a)} and {name(b)} do not depend on each other and could run together "
            f"(without a limit from {max(uf['earliest_start'], us['earliest_start']):g}).",
            f"The parallel limit of {limit} keeps them apart:",
        ]
        lines += ["  " + line for line in explain_unit(plan, second)]
        return {"parallel_possible": True, "kind": "limit", "path": None, "lines": lines}

    # 4. independent, but their own dependencies put them at different times
    ready = max((units[p]["end"] for p in us["depends_on"]), default=0)
    lines = [
        f"{name(a)} and {name(b)} do not depend on each other, but they do not "
        f"overlap even without a limit:",
        f"{name(first)} runs {uf['start']:g} -> {uf['end']:g}, "
        f"while {name(second)} cannot be ready before {ready:g} "
        f"because of its own dependencies.",
    ]
    return {"parallel_possible": True, "kind": "timing", "path": None, "lines": lines}
