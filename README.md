# Re-Code-Challenge-Project-3-Week-3-
Team Leader:Samvel Arakelyan         Project Made by:Manuk Ohanyan &amp; Hasmik Poghosyan

The program starts with no data. `data.json`, `schedule_config.json`,
`plan.json`, `plan.csv`, `history.json`, `plans.json` and `bundle.json` are
created automatically when you add units, change settings, or run the commands
that save something.

Requires Python 3.10 or newer. No packages are needed to run it (only `pytest`
to run the tests).

## What this project is

In my words: this is a small **project-scheduling engine** with a text
interface. It combines two classic ideas:

1. **Critical path method (CPM).** If you ignore any limits, the earliest a unit
   can start is when all units it needs have finished. The longest chain of
   such units sets the minimum total time. Units on that chain have zero
   *slack*: any delay there delays everything.
2. **Resource-limited scheduling.** In reality you rarely have unlimited
   workers. The *parallel limit* says how many units may run at once, and the
   engine decides who goes first when more units are ready than there are free
   slots (the *tie-break rule*).

The same model fits many real situations: build steps in a build system, jobs in
a CI pipeline, tasks in a small project plan, or lessons and prerequisites in a
course. "Unit" and "duration" are deliberately generic.

Design ideas worth knowing:

- **The plan is plain data.** `generate_plan()` returns one dictionary with every
  unit's start, end, delay and phase. Saving, comparing, simulating, drawing the
  timeline and exporting are all built on that one structure, which is why a
  saved plan can be analysed later without the original data file.
- **Same input, same output.** Every tie is broken by unit ID at the end, and
  plans contain no timestamps, so repeated runs (and any input order) give an
  identical plan and the same `plan_id`.
- **Validate, then commit.** Edits are tried on a copy first; a rejected edit
  leaves your data untouched. Finished schedules are re-checked against every rule.

Honest limits:

- The engine is a *greedy* (list-scheduling) algorithm. It is fast and never
  leaves a slot idle when something is ready, and its result is provably never
  worse than twice the best possible time, but it is **not guaranteed to find the
  optimal schedule** when a limit is set. Different tie-break rules can give
  different totals; compare them with `save` and `compare-plans`.
- All slots are identical, time has no unit (minutes, days... is up to you),
  and there are no deadlines, costs or per-unit resources.
- It is a single-user tool working on local files; it is not safe for several
  people to edit the same files at the same time.

## Test Info

```
pip install pytest
python -m pytest
```

The tests cover scheduling, critical-path detection, simulation, saved plans,
bundles, and 500-unit graphs built by `generate_graph.py` (the whole suite takes
about 15 seconds).

## Add the units

IDs are assigned automatically (1, 2, 3 ...).

```
python main.py add "test1" 10
python main.py add "test2" 5
python main.py add "test3" 8
python main.py add "test4" 7
python main.py add "test5" 2
python main.py list
```

## Add dependencies

`link X Y` means "unit X needs unit Y to finish first".

```
python main.py link 3 1      # test3 needs test1
python main.py link 4 2      # test4 needs test2
python main.py link 5 3      # test5 needs test3
python main.py link 5 4      # test5 needs test4
```

## Earliest starts, schedule, timeline

```
python main.py earliest      # earliest possible times, ignoring the limit
python main.py schedule      # phases, table, totals and the text timeline
```

`schedule` also saves `plan.json` + `plan.csv` and stores the run in
`history.json`. To only look at it without saving: `python main.py schedule --no-save`.

## Change the limit and tie-break

```
python main.py config                                  # show settings
python main.py config set max_parallel 1
python main.py schedule
python main.py config set max_parallel 2
python main.py config set tie_break longest_first
python main.py schedule
python main.py config set max_parallel none            # no limit
```

Tie-break values: `id`, `label`, `longest_first`, `shortest_first`,
`critical_path`.

Try a setting for one run only (not saved to the config file). All commands that
build a plan accept this:

```
python main.py schedule --limit 1 --tie-break critical_path --no-save
```

## Edit, regenerate, compare runs

`update` changes a unit, then rebuilds, shows and saves the full plan.

```
python main.py update 1 --weight 20          # new duration
python main.py update 3 --deps 1             # new FULL dependency list
python main.py update 3 --deps               # clear dependencies
python main.py unlink 3 1                    # remove one dependency
python main.py history                       # all automatic runs
python main.py compare                       # last two runs
python main.py compare 1 2                   # any two runs
```

## Named plans (save, load, compare)

Named plans are independent of the data file and of the automatic run history.
Save the same units under different settings and compare them:

```
python main.py save one-worker --limit 1
python main.py save two-workers --limit 2
python main.py plans                                   # list saved plans
python main.py compare-plans one-worker two-workers    # differences
python main.py compare-plans one-worker current        # 'current' = data file right now
python main.py load one-worker                         # show a saved plan
python main.py load one-worker --restore               # also put its units back into data.json
python main.py save one-worker --force                 # replace an existing name
python main.py delete-plan one-worker
```

`compare-plans` reports differences in **total duration** (also without a limit
and one by one), **parallelism** (limit, peak, average, phases) and **ordering**
(which units start earlier or later in B than in A).

## Critical path and summary

```
python main.py critical                      # critical path, slack, what decides the end
python main.py summary                       # units, phases, bottlenecks
python main.py critical --name one-worker    # same for a saved plan
```

Example `summary` for the units above with a limit of 2:

```
Summary
  Units:            5
  Phases:           4 (3 with units running in parallel)
  Total time:       20 (no limit: 20, one by one: 32, speed-up x1.6)
  Parallelism:      peak 2, average 1.6, limit 2
  Critical path:    [1] test1 -> [3] test3 -> [5] test5 (length 20)
  Bottlenecks:
    Zero-slack units (any delay here delays the end):
      1. [1] test1 - 10 units, 2 unit(s) wait for it
      2. [3] test3 - 8 units, 1 unit(s) wait for it
      3. [5] test5 - 2 units, 0 unit(s) wait for it
    Parallel limit: no effect on the total time
```

Two kinds of bottleneck are reported:

- **Dependency bottlenecks**: zero-slack units on the critical path, ranked by
  how many units wait for them and then by duration.
- **Limit bottlenecks**: how much time the parallel limit adds, and which units
  start late because of it. `critical` also prints the *schedule chain*: the
  units (linked by a finished dependency or a freed slot) that decide the final
  finish time of the limited schedule.

## Simulation

Steps through time and prints which units are active at each moment.

```
python main.py simulate                      # one step per moment something starts/ends
python main.py simulate --step 5             # fixed steps of 5 time units
python main.py simulate --name one-worker    # a saved plan
```

Each step shows what started, what finished, what is active (with slots used),
and what is *waiting*: ready, but no free slot.

## Why can't these units run in parallel?

```
python main.py why 3 4 --name one-worker     # two units
python main.py why 1 5                       # a dependency (direct or through others)
python main.py why 4                         # one unit: why did it start exactly then?
```

The answer is one of: a **dependency** (one needs the other, directly or
through a chain, so they can never overlap), the **parallel limit** (they could
run together, but all slots were busy), **timing** (independent, but their own
dependencies put them at different times), or they **do** run in parallel.

## Export a bundle

One JSON file with the full plan, text timeline, summary, critical path,
simulation steps and metadata:

```
python main.py bundle                        # writes bundle.json
python main.py bundle report.json --saved    # custom name, include all saved plans
```

Everything in a bundle is identical for identical input, except
`metadata.created_at` and the `saved_at` times.

## Large graphs (stress test)

`generate_graph.py` creates a reproducible dependency graph in the same format
as `data.json`:

```
python generate_graph.py 500 --deps 8 --seed 1 --out big.json
python main.py --file big.json schedule --limit 4 --no-save
python main.py --file big.json summary --limit 4
```

`--window` controls the shape: a small window makes long chains, a large one
makes dense graphs, `--deps 0` makes fully independent units. 500 units with
about 2000 dependencies take roughly a tenth of a second to schedule.

## Validation errors

Each of these is rejected and nothing is changed (assuming the units above):

```
python main.py update 1 --weight -5          # weight must be positive
python main.py update 1 --deps 5             # circular dependency
python main.py update 1 --deps 99            # unknown ID
python main.py config set max_parallel 0     # limit must be >= 1 (or none)
python main.py save current                  # 'current' is a reserved plan name
python main.py simulate --step 0             # step must be positive
python main.py why 1 99                      # unit not in the plan
```

## Interactive menu

Run `python main.py` with no command to use the menu instead. It offers the same
functions (add, edit, schedule, saved plans, critical path, simulation,
explanations, bundle export).

## Use other files

```
python main.py --file other.json --config other_config.json schedule
```

## Project layout

| File | Purpose |
|---|---|
| `main.py` | command line and menu |
| `node.py`, `registry.py`, `storage.py` | units, editing, `data.json` |
| `validate.py` | checks for data and for finished schedules |
| `scheduler.py` | earliest starts, the scheduling engine, phases |
| `config.py` | settings (limit, tie-break, file names) |
| `plan.py` | builds the plan, tables, JSON/CSV export |
| `timeline.py` | text timeline |
| `history.py` | automatic run history and `compare` |
| `plan_store.py` | named plans |
| `analysis.py` | critical path, summary, plan comparison, explanations |
| `simulate.py` | step-by-step simulation |
| `bundle.py` | single-file export |
| `generate_graph.py` | large test graphs |
| `test_*.py` | automated tests |
