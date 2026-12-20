import json
import os

from node import Node
from registry import add_node
from validate import validate_nodes

DATA_FILE = "data.json"


def save_nodes(nodes, filename=DATA_FILE):
    data = {
        "nodes": [
            {
                "id": node.node_id,
                "label": node.label,
                "weight": node.weight,
                "links_on": node.parents,
            }
            for node in nodes
        ]
    }

    with open(filename, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)


def load_nodes(filename=DATA_FILE):
    # first run: no file yet, start empty
    if not os.path.exists(filename):
        return []

    try:
        with open(filename, "r", encoding="utf-8") as file:
            data = json.load(file)

        nodes = []
        for item in data["nodes"]:
            node = Node(
                item["id"],
                item["label"],
                item["weight"],
                item["links_on"],
            )
            add_node(nodes, node)

    except (json.JSONDecodeError, KeyError, TypeError):
        raise ValueError(f"File {filename} is corrupted or has a wrong format")

    # unknown parents, duplicates and loops (a hand-edited file could have them)
    validate_nodes(nodes)

    return nodes
