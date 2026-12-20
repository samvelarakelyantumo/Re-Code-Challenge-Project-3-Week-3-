from dataclasses import dataclass


@dataclass(frozen=True)
class ScheduledUnit:
    node_id: int
    label: str
    weight: float
    earliest_start: float  # best possible start, ignoring the parallel limit
    start: float
    end: float
    phase: int  # units that start at the same moment share a phase

    @property
    def delay(self):
        return self.start - self.earliest_start


def _by_id(nodes):
    return {node.node_id: node for node in nodes}


def creates_loop(nodes, node_id, parent_id):
    """Would 'node_id needs parent_id' create a loop?

    It does if parent_id already (directly or through other nodes)
    depends on node_id.
    """
    by_id = _by_id(nodes)
    stack = [parent_id]
    seen = set()

    while stack:
        current = stack.pop()
        if current == node_id:
            return True
        if current in seen:
            continue
        seen.add(current)

        node = by_id.get(current)
        if node is not None:
            stack.extend(node.parents)

    return False


def build_layers(nodes):
    """Split nodes into layers. Nodes in one layer are independent of each other."""
    by_id = _by_id(nodes)
    remaining = {node.node_id: set(node.parents) for node in nodes}
    done = set()
    layers = []

    while remaining:
        # nodes whose parents are all finished
        ready = sorted(nid for nid, deps in remaining.items() if deps <= done)

        if not ready:
            raise ValueError(
                "Impossible schedule: there is a circular dependency between nodes"
            )

        layers.append([by_id[nid] for nid in ready])
        for nid in ready:
            del remaining[nid]
        done.update(ready)

    return layers


def earliest_starts(nodes, layers=None):
    """Earliest possible start/finish of every node, ignoring any parallel limit.

    Returns (starts, finishes), both dicts {node_id: time}.
    """
    if layers is None:
        layers = build_layers(nodes)

    starts = {}
    finishes = {}
    for layer in layers:
        for node in layer:
            start = max((finishes[p] for p in node.parents), default=0)
            starts[node.node_id] = start
            finishes[node.node_id] = start + node.weight
    return starts, finishes


def make_schedule(nodes):
    """Return (schedule, total, sequential) with NO parallel limit.

    schedule is a list of layers; each layers is a list of (node, start, finish).
    """
    layers = build_layers(nodes)
    starts, finish = earliest_starts(nodes, layers)
    schedule = [
        [(node, starts[node.node_id], finish[node.node_id]) for node in layer]
        for layer in layers
    ]
    total = max(finish.values(), default=0)
    sequential = sum(node.weight for node in nodes)
    return schedule, total, sequential


def _tails(nodes):
    """Longest chain of work from each node to the end (including itself)."""
    children = {node.node_id: [] for node in nodes}
    for node in nodes:
        for p in node.parents:
            children[p].append(node.node_id)

    tail = {}
    for layer in reversed(build_layers(nodes)):
        for node in layer:
            tail[node.node_id] = node.weight + max(
                (tail[c] for c in children[node.node_id]), default=0
            )
    return tail


def _priority_key(nodes, tie_break):
    """Sort key used when more units are ready than free slots.

    Every key ends with node_id, so ties can never depend on input order.
    """
    if tie_break == "id":
        return lambda n: (n.node_id,)
    if tie_break == "label":
        return lambda n: (n.label.casefold(), n.node_id)
    if tie_break == "longest_first":
        return lambda n: (-n.weight, n.node_id)
    if tie_break == "shortest_first":
        return lambda n: (n.weight, n.node_id)
    if tie_break == "critical_path":
        tail = _tails(nodes)
        return lambda n: (-tail[n.node_id], n.node_id)
    raise ValueError(f"Unknown tie_break '{tie_break}'")


def schedule_with_limit(nodes, config):
    """Scheduling engine: assign a start and end time to every node.

    Rules: a node starts only after all its parents ended, and at most
    config.max_parallel nodes run at the same time (None = no limit).
    When more nodes are ready than there are free slots, config.tie_break
    decides who goes first. Returns a list of ScheduledUnit.
    """
    build_layers(nodes)  # raises on circular dependencies
    earliest, _ = earliest_starts(nodes)

    by_id = _by_id(nodes)
    key = _priority_key(nodes, config.tie_break)
    limit = config.max_parallel

    pending = set(by_id)
    finish = {}      # node_id -> end time, for nodes already started
    running = []
    placed = []      # (node, start)
    now = 0

    while pending or running:
        running = [i for i in running if finish[i] > now]

        ready = [
            by_id[i] for i in pending
            if all(p in finish and finish[p] <= now for p in by_id[i].parents)
        ]
        ready.sort(key=key)

        free = len(ready) if limit is None else max(limit - len(running), 0)
        for node in ready[:free]:
            finish[node.node_id] = now + node.weight
            running.append(node.node_id)
            pending.discard(node.node_id)
            placed.append((node, now))

        if not running:
            if pending:
                raise ValueError("Impossible schedule: nothing can run")
            break

        # jump to the moment the next running unit ends
        now = min(finish[i] for i in running)

    phase_of = {t: n for n, t in enumerate(sorted({t for _, t in placed}), start=1)}
    return [
        ScheduledUnit(
            node.node_id, node.label, node.weight,
            earliest[node.node_id], start, finish[node.node_id], phase_of[start],
        )
        for node, start in placed
    ]


def build_phases(units):
    """Group scheduled units into phases (units that start together)."""
    phases = {}
    for unit in units:
        phases.setdefault(unit.phase, []).append(unit)
    return [phases[number] for number in sorted(phases)]


def peak_parallel(units):
    """Largest number of units running at the same time."""
    return max(
        (sum(1 for o in units if o.start <= u.start < o.end) for u in units),
        default=0,
    )


def print_schedule(nodes):
    if not nodes:
        print("Nothing added yet")
        return

    schedule, total, sequential = make_schedule(nodes)

    print("\nSchedule:")
    for number, row in enumerate(schedule, start=1):
        note = " (can run together)" if len(row) > 1 else ""
        print(f"  Layer {number}{note}:")
        for node, start, end in row:
            print(f"    [{node.node_id}] {node.label}: {start:g} -> {end:g} units")

    print(f"\nTotal: {total:g} units")
    print(f"(one by one it would be {sequential:g} units)")