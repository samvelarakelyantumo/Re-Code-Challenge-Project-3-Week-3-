import math


class Node:
    def __init__(self,
                 node_id: int,
                 label: str,
                 weight: float,
                 parents: list[int] | None = None
    ):
        # bool is a subclass of int in Python, so True/False must be rejected separately
        if isinstance(node_id, bool) or not isinstance(node_id, int) or node_id <= 0:
            raise ValueError("ID must be a positive whole number")

        if not isinstance(label, str) or not label.strip():
            raise ValueError("Label cannot be empty")

        if isinstance(weight, bool) or not isinstance(weight, (int, float)):
            raise ValueError("Weight must be a number")

        if not math.isfinite(weight) or weight <= 0:
            raise ValueError("Weight must be a positive number")

        self.node_id = node_id
        self.label = label.strip()
        self.weight = weight
        # list(...) makes a copy, so we don't share the list with other code
        self.parents = list(parents) if parents is not None else []