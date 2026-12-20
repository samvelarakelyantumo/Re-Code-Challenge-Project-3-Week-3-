from node import Node
from scheduler import creates_loop
from validate import validate_nodes


def next_id(nodes):
    # first node gets 1, every next one gets (biggest existing ID) + 1
    if not nodes:
        return 1
    return max(node.node_id for node in nodes) + 1


def find_node(nodes, node_id):
    for node in nodes:
        if node.node_id == node_id:
            return node

    return None


def add_node(nodes, node):
    # Check if ID already exists
    if find_node(nodes, node.node_id) is not None:
        raise ValueError(f"ID {node.node_id} already exists")

    # Check if label already exists
    for existing in nodes:
        if existing.label.casefold() == node.label.casefold():
            raise ValueError(f"Label '{node.label}' already exists")

    nodes.append(node)


def remove_node(nodes, node_id):
    node = find_node(nodes, node_id)

    if node is None:
        return False

    # Check if another node depends on this node
    for other in nodes:
        if node_id in other.parents:
            raise ValueError(
                f"Cannot remove {node_id}: "
                f"{other.node_id} depends on it"
            )

    nodes.remove(node)
    return True


def show_nodes(nodes):
    if not nodes:
        print("Nothing added yet")
        return

    for node in nodes:
        line = (
            f"{node.node_id}: {node.label} "
            f"({node.weight:g} units)"
        )

        if node.parents:
            line += " - needs: " + ", ".join(str(p) for p in node.parents)

        print(line)


def add_edge(nodes, node_id, parent_id):
    node = find_node(nodes, node_id)

    if node is None:
        raise ValueError(f"ID {node_id} does not exist")

    if find_node(nodes, parent_id) is None:
        raise ValueError(f"ID {parent_id} does not exist")

    if node_id == parent_id:
        raise ValueError("A node cannot depend on itself")

    if parent_id in node.parents:
        return False

    if creates_loop(nodes, node_id, parent_id):
        raise ValueError(
            f"Cannot add: {node_id} needs {parent_id}, "
            f"but {parent_id} already depends on {node_id} "
            f"(circular dependency)"
        )

    node.parents.append(parent_id)
    return True


def remove_edge(nodes, node_id, parent_id):
    node = find_node(nodes, node_id)

    if node is None:
        raise ValueError(f"ID {node_id} does not exist")

    if parent_id not in node.parents:
        return False

    node.parents.remove(parent_id)
    return True


def update_node(nodes, node_id, weight=None, parents=None):
    """Change the duration and/or the full dependency list of one node.

    The change is checked on a copy first. If the result would be invalid
    (bad weight, unknown ID, duplicate, loop...) nothing is changed.
    """
    node = find_node(nodes, node_id)

    if node is None:
        raise ValueError(f"ID {node_id} does not exist")

    if weight is None and parents is None:
        raise ValueError("Nothing to update: give a new weight and/or dependencies")

    candidate = Node(
        node.node_id,
        node.label,
        node.weight if weight is None else weight,   # Node checks the weight
        node.parents if parents is None else parents,
    )

    trial = [candidate if n.node_id == node_id else n for n in nodes]
    try:
        validate_nodes(trial)
    except ValueError as error:
        raise ValueError(f"Update rejected, nothing was changed: {error}")

    # only now touch the real node
    node.weight = candidate.weight
    node.parents = candidate.parents
