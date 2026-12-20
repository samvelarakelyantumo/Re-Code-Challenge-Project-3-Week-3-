import math

EPS = 1e-9


def simulate(plan, step=None):
    """Advance time through a plan and record what is going on at each moment.

    step=None  -> one step for every moment something starts or ends
    step=X     -> one step every X time units (started/finished then cover
                  everything since the previous step)

    Each step: time, started, finished, active, waiting (ready but no free
    slot), slots_used and limit. Units are listed in plan order.
    """
    units = plan["units"]
    if not units:
        return []

    end = {u["id"]: u["end"] for u in units}
    ready = {u["id"]: max((end[p] for p in u["depends_on"]), default=0) for u in units}
    total = max(end.values())

    if step is None:
        times = sorted({u["start"] for u in units} | {u["end"] for u in units})
    else:
        if not isinstance(step, (int, float)) or isinstance(step, bool) or step <= 0:
            raise ValueError("Step must be a positive number")
        count = math.ceil(total / step - EPS)
        times = [round(k * step, 9) for k in range(count)]   # all strictly before the end
        times.append(total)                                  # the last step is always the end

    limit = plan["settings"]["max_parallel"]
    steps = []
    prev = None
    for t in times:
        def since_prev(x):
            return (prev is None or x > prev + EPS) and x <= t + EPS

        started = [u["id"] for u in units if since_prev(u["start"])]
        finished = [u["id"] for u in units if since_prev(u["end"])]
        active = [u["id"] for u in units if u["start"] <= t + EPS and u["end"] > t + EPS]
        waiting = [u["id"] for u in units if ready[u["id"]] <= t + EPS and u["start"] > t + EPS]
        steps.append({
            "time": t, "started": started, "finished": finished,
            "active": active, "waiting": waiting,
            "slots_used": len(active), "limit": limit,
        })
        prev = t
    return steps


def format_simulation(plan, steps):
    label = {u["id"]: f"[{u['id']}] {u['label']}" for u in plan["units"]}
    names = lambda ids: ", ".join(label[i] for i in ids) if ids else "-"
    limit = plan["settings"]["max_parallel"]

    if not steps:
        return "Nothing to simulate"

    lines = [f"Simulation ({len(steps)} steps, "
             f"parallel limit: {'none' if limit is None else limit})"]
    for s in steps:
        slots = f"{s['slots_used']}/{limit}" if limit is not None else f"{s['slots_used']} running"
        lines += [
            "",
            f"t = {s['time']:g}",
            f"  started : {names(s['started'])}",
            f"  finished: {names(s['finished'])}",
            f"  active  : {names(s['active'])}  ({slots})",
        ]
        if s["waiting"]:
            lines.append(f"  waiting : {names(s['waiting'])}  (ready, no free slot)")
    lines += ["", f"Done at t = {steps[-1]['time']:g}"]
    return "\n".join(lines)
