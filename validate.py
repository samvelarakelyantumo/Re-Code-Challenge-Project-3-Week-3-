import math

from scheduler import build_layers, peak_parallel


def validate_nodes(nodes):
    """Check that a list of nodes can always be scheduled.

    Raises ValueError with a clear message on the first problem found.
    """
    ids = set()
    labels = set()

    for node in nodes:
        if node.node_id in ids:
            raise ValueError(f"ID {node.node_id} appears more than once")
        ids.add(node.node_id)

        key = node.label.casefold()
        if key in labels:
            raise ValueError(f"Label '{node.label}' appears more than once")
        labels.add(key)

        w = node.weight
        if isinstance(w, bool) or not isinstance(w, (int, float)) \
                or not math.isfinite(w) or w <= 0:
            raise ValueError(f"{node.node_id}: weight must be a positive number")

    for node in nodes:
        seen = set()
        for parent in node.parents:
            if isinstance(parent, bool) or not isinstance(parent, int):
                raise ValueError(f"{node.node_id}: dependency IDs must be whole numbers")
            if parent == node.node_id:
                raise ValueError(f"{node.node_id} cannot depend on itself")
            if parent not in ids:
                raise ValueError(f"{node.node_id} depends on unknown ID {parent}")
            if parent in seen:
                raise ValueError(f"{node.node_id} lists dependency {parent} twice")
            seen.add(parent)

    build_layers(nodes)  # raises "Impossible schedule" on a loop


def verify_schedule(nodes, units, max_parallel):
    """Safety net: make sure a finished schedule really obeys every rule."""
    by_id = {u.node_id: u for u in units}

    if len(units) != len(nodes) or set(by_id) != {n.node_id for n in nodes}:
        raise ValueError("Invalid schedule: not every unit was scheduled exactly once")

    eps = 1e-9
    for node in nodes:
        unit = by_id[node.node_id]
        if abs((unit.end - unit.start) - node.weight) > eps:
            raise ValueError(f"Invalid schedule: wrong duration for {node.node_id}")
        for parent in node.parents:
            if unit.start < by_id[parent].end - eps:
                raise ValueError(
                    f"Invalid schedule: {node.node_id} starts before {parent} ends"
                )

    if max_parallel is not None and peak_parallel(units) > max_parallel:
        raise ValueError(f"Invalid schedule: more than {max_parallel} units at once")
