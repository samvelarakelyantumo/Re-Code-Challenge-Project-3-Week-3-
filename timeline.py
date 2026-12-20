import math


def render_timeline(plan, width=60):
    """Draw the plan as text, one row per unit, aligned by time.

    '#' = running, '.' = waiting for a free slot (it could have started
    earlier without the parallel limit).
    """
    units = plan["units"]
    if not units:
        return "(nothing to show)"

    total = plan["summary"]["total_time"]
    scale = min(4.0, width / total)          # columns per time unit
    if scale >= 1:
        scale = float(int(scale))            # whole columns keep ticks aligned

    def col(t):
        return int(round(t * scale))

    names = [f"P{u['phase']} [{u['id']}] {u['label']}" for u in units]
    name_w = max(len(n) for n in names)

    spans = []
    for u in units:
        e = col(u["earliest_start"])
        s = col(u["start"])
        f = max(col(u["end"]), s + 1)
        spans.append((e, s, f))
    length = max(col(total), max(f for _, _, f in spans))

    lines = []
    for u, name, (e, s, f) in zip(units, names, spans):
        bar = " " * e + "." * (s - e) + "#" * (f - s)
        lines.append(
            f"{name.ljust(name_w)} |{bar.ljust(length)}| {u['start']:g}-{u['end']:g}"
        )

    # time axis
    step = max(1, math.ceil(6 / scale))
    ruler = ["-"] * (length + 1)
    labels = [" "] * (length + 8)
    next_free = 0
    t = 0
    while t <= total:
        pos = col(t)
        ruler[pos] = "|"
        text = f"{t:g}"
        if pos >= next_free:
            labels[pos:pos + len(text)] = text
            next_free = pos + len(text) + 1
        t += step

    pad = " " * (name_w + 2)
    lines.append(pad + "".join(ruler))
    lines.append(pad + "".join(labels).rstrip())
    lines.append(f"(1 column = {1 / scale:.3g} time units; # running, . waiting)")
    return "\n".join(lines)
