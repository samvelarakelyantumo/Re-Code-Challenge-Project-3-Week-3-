"""Generate a large, reproducible dependency graph for stress testing.

    python generate_graph.py 500 --deps 8 --seed 1 --out big.json
    python main.py --file big.json schedule --no-save

The output has the same format as data.json. The same arguments always
produce the same file.
"""
import argparse
import json


def generate_units(count, max_deps=6, window=40, seed=1):
    """Return a list of unit dicts (data.json format).

    Unit i may depend on up to max_deps units chosen from the `window` units
    before it, so the graph is always acyclic. A small window makes long
    chains; a big window makes dense graphs; max_deps=0 makes independent units.
    Only random.random() is used, so results do not depend on the Python version.
    """
    import random
    rng = random.Random(seed)
    units = []

    for i in range(1, count + 1):
        low = max(1, i - window)
        available = i - low
        wanted = min(available, int(rng.random() * (max_deps + 1)))

        parents = set()
        attempts = 0
        while len(parents) < wanted and attempts < 10 * (wanted + 1):
            parents.add(low + int(rng.random() * available))
            attempts += 1

        weight = 1 + int(rng.random() * 9)
        if rng.random() < 0.3:
            weight += 0.5   # some fractional durations on purpose

        units.append({
            "id": i,
            "label": f"unit-{i:04d}",
            "weight": float(weight),
            "links_on": sorted(parents),
        })
    return units


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("count", type=int, help="number of units")
    parser.add_argument("--deps", type=int, default=6, help="max dependencies per unit")
    parser.add_argument("--window", type=int, default=40,
                        help="how far back a unit may depend (default 40)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--out", default="big.json")
    args = parser.parse_args()

    units = generate_units(args.count, args.deps, args.window, args.seed)
    with open(args.out, "w", encoding="utf-8") as file:
        json.dump({"nodes": units}, file, indent=2)
    edges = sum(len(u["links_on"]) for u in units)
    print(f"Wrote {len(units)} units and {edges} dependencies to {args.out}")


if __name__ == "__main__":
    main()
