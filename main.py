import argparse
import sys
from dataclasses import replace

from analysis import (
    summarize, format_summary, format_critical, compare_saved,
    format_plan_comparison, explain_pair, explain_unit,
)
from bundle import build_bundle, save_bundle
from config import (
    CONFIG_FILE, load_config, save_config, update_config, parse_value, describe,
)
from history import (
    load_history, record_run, get_run, format_history, format_comparison,
)
from node import Node
from plan import generate_plan, format_plan, format_earliest, save_plan_json, save_plan_csv
from plan_store import (
    save_plan, load_plan, list_plans, delete_plan, nodes_from_plan, format_plan_list,
)
from registry import (
    add_node,
    remove_node,
    show_nodes,
    add_edge,
    remove_edge,
    update_node,
    next_id,
)
from simulate import simulate, format_simulation
from storage import load_nodes, save_nodes


def ask_weight(prompt="Enter weight: "):
    text = input(prompt)
    try:
        return float(text)
    except ValueError:
        raise ValueError("Weight must be a number")


def ask_id(prompt):
    text = input(prompt).strip()
    try:
        return int(text)
    except ValueError:
        raise ValueError("ID must be a whole number")


def ask_ids(prompt):
    """Read IDs separated by spaces or commas. Empty line = empty list."""
    parts = input(prompt).replace(",", " ").split()
    try:
        return [int(p) for p in parts]
    except ValueError:
        raise ValueError("IDs must be whole numbers")


def with_overrides(config, limit=None, tie_break=None):
    """Settings for one run only (nothing is written to the config file)."""
    if limit is not None:
        config = replace(config, max_parallel=parse_value("max_parallel", limit))
    if tie_break is not None:
        config = replace(config, tie_break=tie_break)
    return config


def resolve_plan(name, config, get_nodes):
    """A plan from a saved name, or (name empty / 'current') built from the data now."""
    if name is None or name == "current":
        nodes = get_nodes()
        if not nodes:
            raise ValueError("Nothing added yet")
        return generate_plan(nodes, config)
    return load_plan(config.plans_file, name)["plan"]


# ---- actions (used by both the commands and the menu) ----

def do_add(nodes, label, weight, filename):
    node_id = next_id(nodes)
    add_node(nodes, Node(node_id, label, weight))
    save_nodes(nodes, filename)
    print(f"Added with ID {node_id}.")


def do_remove(nodes, node_id, filename):
    if remove_node(nodes, node_id):
        save_nodes(nodes, filename)
        print("Removed successfully.")
    else:
        print("Not found.")


def do_link(nodes, node_id, parent_id, filename):
    if add_edge(nodes, node_id, parent_id):
        save_nodes(nodes, filename)
        print("Link added successfully.")
    else:
        print("That link already exists.")


def do_unlink(nodes, node_id, parent_id, filename):
    if remove_edge(nodes, node_id, parent_id):
        save_nodes(nodes, filename)
        print("Link removed.")
    else:
        print("That link does not exist.")


def do_schedule(nodes, config, save=True):
    """Build the plan, show it, and (optionally) save it and store it in history."""
    if not nodes:
        print("Nothing added yet")
        return

    plan = generate_plan(nodes, config)
    print(format_plan(plan, config))

    if save:
        save_plan_json(plan, config.output_file)
        save_plan_csv(plan, config.csv_file)
        entry, added = record_run(plan, config.history_file, config.history_limit)
        print(f"\nSaved to {config.output_file} and {config.csv_file}.")
        if added:
            print(f"Stored as run {entry['run']} in {config.history_file}.")
        else:
            print(f"Same as run {entry['run']} (unchanged), history not extended.")


def do_update(nodes, node_id, weight, deps, filename, config):
    update_node(nodes, node_id, weight, deps)   # raises if invalid, changes nothing
    save_nodes(nodes, filename)
    print(f"Unit {node_id} updated. Regenerating the plan...")
    do_schedule(nodes, config)


def do_compare(config, run_a=None, run_b=None):
    history = load_history(config.history_file)
    if run_a is None and run_b is None:
        if len(history) < 2:
            print("Need at least two stored runs to compare.")
            return
        old, new = history[-2], history[-1]
    elif run_a is not None and run_b is not None:
        old, new = get_run(history, run_a), get_run(history, run_b)
    else:
        raise ValueError("Give two run numbers, or none for the last two")
    print(format_comparison(old, new))


def do_config(config, config_file, action, key, value):
    if action == "set":
        if key is None or value is None:
            raise ValueError("Usage: config set <name> <value>")
        config = update_config(config, key, value)
        save_config(config, config_file)
        print(f"Saved to {config_file}.")
    print("Settings:")
    print(describe(config))
    return config


# ---- named plans and analysis ----

def do_save_plan(config, get_nodes, name, force=False):
    plan = resolve_plan(None, config, get_nodes)
    save_plan(plan, name, config.plans_file, overwrite=force)
    print(f"Saved plan '{name}' ({plan['plan_id']}) to {config.plans_file}.")


def do_load_plan(config, filename, name, restore=False):
    plan = load_plan(config.plans_file, name)["plan"]
    print(format_plan(plan, config))
    if restore:
        nodes = nodes_from_plan(plan)
        save_nodes(nodes, filename)
        s = plan["settings"]
        print(f"\nRestored {len(nodes)} units into {filename}.")
        print(f"(The plan was made with max_parallel={s['max_parallel']}, "
              f"tie_break={s['tie_break']}; settings were not changed.)")


def do_compare_plans(config, get_nodes, name_a, name_b):
    a = resolve_plan(name_a, config, get_nodes)
    b = resolve_plan(name_b, config, get_nodes)
    print(format_plan_comparison(name_a, name_b, compare_saved(a, b)))


def do_why(plan, unit_a, unit_b=None):
    if unit_b is None:
        print("\n".join(explain_unit(plan, unit_a)))
    else:
        print("\n".join(explain_pair(plan, unit_a, unit_b)["lines"]))


def do_bundle(config, get_nodes, filename=None, include_saved=False):
    plan = resolve_plan(None, config, get_nodes)
    saved = list_plans(config.plans_file) if include_saved else []
    filename = filename or config.bundle_file
    save_bundle(build_bundle(plan, config, saved), filename)
    print(f"Bundle written to {filename} (current plan + {len(saved)} saved plan(s)).")


# ---- interactive menu (no arguments) ----

def run_menu(nodes, filename, config, config_file):
    get_nodes = lambda: nodes
    while True:
        print("\n--- Menu ---")
        print("1. Add node")
        print("2. Remove node")
        print("3. List nodes")
        print("4. Add link")
        print("5. Remove link")
        print("6. Update node (weight / dependencies)")
        print("7. Show schedule")
        print("8. Show earliest start times")
        print("9. Settings")
        print("10. Run history")
        print("11. Compare last two runs")
        print("12. Save current plan under a name")
        print("13. List saved plans")
        print("14. Show a saved plan")
        print("15. Compare two plans")
        print("16. Critical path")
        print("17. Summary")
        print("18. Simulation")
        print("19. Why can't units run in parallel?")
        print("20. Export bundle")
        print("21. Exit")

        choice = input("Choose an option: ").strip()

        try:
            if choice == "1":
                label = input("Enter label: ")
                weight = ask_weight()
                do_add(nodes, label, weight, filename)

            elif choice == "2":
                node_id = ask_id("Enter ID to remove: ")
                do_remove(nodes, node_id, filename)

            elif choice == "3":
                show_nodes(nodes)

            elif choice == "4":
                node_id = ask_id("Enter the ID that needs another: ")
                parent_id = ask_id("Enter the required ID: ")
                do_link(nodes, node_id, parent_id, filename)

            elif choice == "5":
                node_id = ask_id("Enter the ID that needs another: ")
                parent_id = ask_id("Enter the required ID to remove: ")
                do_unlink(nodes, node_id, parent_id, filename)

            elif choice == "6":
                node_id = ask_id("Enter ID to update: ")
                text = input("New weight (empty = keep): ").strip()
                weight = float(text) if text else None
                deps = None
                if input("Change dependencies? (y/n): ").strip().lower() == "y":
                    deps = ask_ids("New full list of required IDs (empty = none): ")
                do_update(nodes, node_id, weight, deps, filename, config)

            elif choice == "7":
                do_schedule(nodes, config)

            elif choice == "8":
                print(format_earliest(nodes))

            elif choice == "9":
                config = do_config(config, config_file, "show", None, None)
                key = input("Setting to change (empty = none): ").strip()
                if key:
                    value = input("New value: ")
                    config = do_config(config, config_file, "set", key, value)

            elif choice == "10":
                print(format_history(load_history(config.history_file)))

            elif choice == "11":
                do_compare(config)

            elif choice == "12":
                do_save_plan(config, get_nodes, input("Name for this plan: ").strip())

            elif choice == "13":
                print(format_plan_list(list_plans(config.plans_file)))

            elif choice == "14":
                do_load_plan(config, filename, input("Plan name: ").strip())

            elif choice == "15":
                a = input("First plan name (or 'current'): ").strip()
                b = input("Second plan name (or 'current'): ").strip()
                do_compare_plans(config, get_nodes, a, b)

            elif choice == "16":
                print(format_critical(resolve_plan(None, config, get_nodes)))

            elif choice == "17":
                print(format_summary(summarize(resolve_plan(None, config, get_nodes))))

            elif choice == "18":
                plan = resolve_plan(None, config, get_nodes)
                print(format_simulation(plan, simulate(plan)))

            elif choice == "19":
                plan = resolve_plan(None, config, get_nodes)
                first = ask_id("First unit ID: ")
                text = input("Second unit ID (empty = just explain the first): ").strip()
                do_why(plan, first, int(text) if text else None)

            elif choice == "20":
                do_bundle(config, get_nodes)

            elif choice == "21":
                print("Goodbye!")
                break

            else:
                print("Invalid option.")

        except ValueError as error:
            print("Error:", error)


# ---- argparse ----

def _overrides(parser):
    parser.add_argument("--limit", help="parallel limit for this run only (number or 'none')")
    parser.add_argument("--tie-break", help="tie-break rule for this run only")


def _name(parser):
    parser.add_argument("--name", help="use this saved plan instead of the current data")


def build_parser():
    parser = argparse.ArgumentParser(
        description="Run without a command to open the interactive menu."
    )
    parser.add_argument(
        "--file", default="data.json",
        help="JSON data file (default: data.json)",
    )
    parser.add_argument(
        "--config", default=CONFIG_FILE,
        help=f"settings file (default: {CONFIG_FILE})",
    )

    sub = parser.add_subparsers(dest="command")

    p_add = sub.add_parser("add", help="add a node")
    p_add.add_argument("label", help='label, in quotes if it has spaces')
    p_add.add_argument("weight", type=float, help="positive number")

    p_remove = sub.add_parser("remove", help="remove a node")
    p_remove.add_argument("node_id", type=int, help="ID of the node")

    sub.add_parser("list", help="list all nodes")

    p_link = sub.add_parser("link", help="node X needs node Y to be done first")
    p_link.add_argument("node_id", type=int, help="the node that waits (X)")
    p_link.add_argument("needs_id", type=int, help="the node that must be done first (Y)")

    p_unlink = sub.add_parser("unlink", help="remove the 'X needs Y' link")
    p_unlink.add_argument("node_id", type=int, help="the node that waits (X)")
    p_unlink.add_argument("needs_id", type=int, help="the required node (Y)")

    p_update = sub.add_parser(
        "update", help="change weight and/or dependencies, then rebuild the plan"
    )
    p_update.add_argument("node_id", type=int, help="ID of the node")
    p_update.add_argument("--weight", type=float, help="new weight")
    p_update.add_argument(
        "--deps", type=int, nargs="*", default=None,
        help="new FULL list of required IDs (give none to clear)",
    )

    p_sched = sub.add_parser("schedule", help="build, show and save the plan")
    _overrides(p_sched)
    p_sched.add_argument("--no-save", action="store_true",
                         help="only show the plan, do not write files or history")

    sub.add_parser("earliest", help="earliest possible start of each node (no limit)")

    p_conf = sub.add_parser("config", help="show or change scheduling settings")
    p_conf.add_argument("action", nargs="?", choices=["show", "set"], default="show")
    p_conf.add_argument("key", nargs="?")
    p_conf.add_argument("value", nargs="?")

    sub.add_parser("history", help="list stored runs")

    p_cmp = sub.add_parser("compare", help="compare two stored runs (default: last two)")
    p_cmp.add_argument("run_a", type=int, nargs="?")
    p_cmp.add_argument("run_b", type=int, nargs="?")

    # named plans
    p_save = sub.add_parser("save", help="save the current plan under a name")
    p_save.add_argument("name")
    p_save.add_argument("--force", action="store_true", help="replace an existing plan")
    _overrides(p_save)

    sub.add_parser("plans", help="list saved plans")

    p_load = sub.add_parser("load", help="show a saved plan")
    p_load.add_argument("name")
    p_load.add_argument("--restore", action="store_true",
                        help="also put the saved units back into the data file")

    p_del = sub.add_parser("delete-plan", help="delete a saved plan")
    p_del.add_argument("name")

    p_cp = sub.add_parser("compare-plans",
                          help="compare two saved plans (a name, or 'current')")
    p_cp.add_argument("name_a")
    p_cp.add_argument("name_b")

    # analysis
    p_crit = sub.add_parser("critical", help="critical path and units that decide the total time")
    _name(p_crit)
    _overrides(p_crit)

    p_sum = sub.add_parser("summary", help="units, phases and bottlenecks")
    _name(p_sum)
    _overrides(p_sum)

    p_sim = sub.add_parser("simulate", help="step through time and show active units")
    _name(p_sim)
    _overrides(p_sim)
    p_sim.add_argument("--step", type=float,
                       help="fixed time step (default: every start/end moment)")

    p_why = sub.add_parser("why", help="explain why units cannot run in parallel")
    p_why.add_argument("unit_a", type=int)
    p_why.add_argument("unit_b", type=int, nargs="?",
                       help="second unit (leave out to explain when unit_a starts)")
    _name(p_why)
    _overrides(p_why)

    p_bun = sub.add_parser("bundle", help="export plan, timeline and metadata as one JSON file")
    p_bun.add_argument("out", nargs="?", metavar="file",
                       help="output file (default: bundle_file setting)")
    p_bun.add_argument("--saved", action="store_true", help="include all saved plans")
    _overrides(p_bun)

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()

    try:
        config = load_config(args.config)

        cache = {}

        def get_nodes():
            if "nodes" not in cache:
                cache["nodes"] = load_nodes(args.file)
            return cache["nodes"]

        cmd = args.command

        # commands that do not need the data file
        if cmd == "config":
            do_config(config, args.config, args.action, args.key, args.value)
        elif cmd == "history":
            print(format_history(load_history(config.history_file)))
        elif cmd == "compare":
            do_compare(config, args.run_a, args.run_b)
        elif cmd == "plans":
            print(format_plan_list(list_plans(config.plans_file)))
        elif cmd == "load":
            do_load_plan(config, args.file, args.name, args.restore)
        elif cmd == "delete-plan":
            delete_plan(config.plans_file, args.name)
            print(f"Deleted plan '{args.name}'.")
        elif cmd == "compare-plans":
            do_compare_plans(config, get_nodes, args.name_a, args.name_b)

        elif cmd is None:
            run_menu(get_nodes(), args.file, config, args.config)
        elif cmd == "add":
            do_add(get_nodes(), args.label, args.weight, args.file)
        elif cmd == "remove":
            do_remove(get_nodes(), args.node_id, args.file)
        elif cmd == "list":
            show_nodes(get_nodes())
        elif cmd == "link":
            do_link(get_nodes(), args.node_id, args.needs_id, args.file)
        elif cmd == "unlink":
            do_unlink(get_nodes(), args.node_id, args.needs_id, args.file)
        elif cmd == "update":
            do_update(get_nodes(), args.node_id, args.weight, args.deps, args.file, config)
        elif cmd == "schedule":
            do_schedule(get_nodes(), with_overrides(config, args.limit, args.tie_break),
                        save=not args.no_save)
        elif cmd == "earliest":
            print(format_earliest(get_nodes()))
        elif cmd == "save":
            do_save_plan(with_overrides(config, args.limit, args.tie_break),
                         get_nodes, args.name, args.force)
        elif cmd == "bundle":
            do_bundle(with_overrides(config, args.limit, args.tie_break),
                      get_nodes, args.out, args.saved)
        else:
            # critical, summary, simulate, why: work on one plan
            cfg = with_overrides(config, args.limit, args.tie_break)
            plan = resolve_plan(args.name, cfg, get_nodes)
            if cmd == "critical":
                print(format_critical(plan))
            elif cmd == "summary":
                print(format_summary(summarize(plan)))
            elif cmd == "simulate":
                print(format_simulation(plan, simulate(plan, args.step)))
            elif cmd == "why":
                do_why(plan, args.unit_a, args.unit_b)

    except ValueError as error:
        print("Error:", error)
        sys.exit(1)


if __name__ == "__main__":
    main()
