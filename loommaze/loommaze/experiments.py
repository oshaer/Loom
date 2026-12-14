"""The experiments for version 3, as plain-text tables.

Run from the loommaze folder with:

    python -m loommaze.experiments

It takes a few minutes on a laptop. Two experiments:

1. SEASONS. Many runs of the large maze (30 by 18, 80 rounds), each with its own
   maze and its own faulty pair, with the maze changing at rounds 30 and 60. Three
   societies run on the same mazes: a fixed team of eight, a growing society, and
   a growing society without probation.
2. PROBATION. Can a society that creates members be taken over by copies of a
   faulty one? Small mazes, no seasons, faulty sensors that are wrong the same way
   every time (a "systematic" fault), so copies agree with each other. The growing
   societies here copy their newborns' sensors (newborn_sensor "inherited"), with
   witnesses copied from the member who raised the dispute: a stress test, since
   by default newborns get sensors of their own. Four boards: the naive board of
   version 2, the fixed team, the growing society, and the growing society without
   probation, whose newborns start with the founders' prior.

The numbers printed are the numbers the README quotes. Use --runs to do fewer or
more runs, and --random to draw fresh faulty pairs instead of the fixed list.
"""

# HOW TO READ THIS FILE
# `one_season_run` and `one_probation_run` each run one simulation and return a
# small dict of results. `seasons_table` and `probation_table` run many of them
# and print a table. `main` reads the command line and calls both. Nothing here
# changes how Loom Maze works: it only runs it many times and counts.
from __future__ import annotations

import argparse
import random
import statistics
import sys
import time

from .maze import Maze
from .sim import Observer, Simulation

CONDITIONS = [
    ("fixed team", dict(growth=False)),
    ("growing society", dict(growth=True, probation=True)),
    ("growing, no probation", dict(growth=True, probation=False)),
]


# ---- experiment 1: seasons ---------------------------------------------------------

def one_season_run(maze_seed: int, run_seed: int, **kw) -> dict:
    sim = Simulation(Maze(30, 18, seed=maze_seed), n_buggles=8, episodes=80,
                     seed=maze_seed, run_seed=run_seed, write_log=False, **kw)
    sim.run()
    soc = sim.society
    # How far the founders' average trip was from the fastest possible, over the
    # last five rounds before each change and before the end.
    excess = []
    for end in (30, 60, 81):
        rows = [h for h in sim.history if end - 5 <= h.episode < end and h.avg_turns]
        excess.append(statistics.mean(h.avg_turns - h.fastest for h in rows) if rows else None)
    return {
        "recover": [r["recovered"] for r in sim.recovery],
        "excess": excess,
        "false": sim.board.false_facts_total,
        "born": len(soc.born),
        "born_roles": [m.role for m in soc.born],
        "born_faulty": sum(m.faulty for m in soc.born),
        "retired": len(soc.retired),
        "retired_founders": sum(m.role == "founder" for m in soc.retired),
        "open": len(soc.open_questions()),
        "faulty": sim.faulty_pair,
    }


def _recovered(values) -> str:
    rounds = [v for v in values if isinstance(v, int)]
    if not rounds:
        return f"0 of {len(values)}"
    return f"{len(rounds)} of {len(values)}, median {statistics.median(rounds):g}"


def _mean(values, digits=1) -> str:
    values = [v for v in values if v is not None]
    return f"{statistics.mean(values):.{digits}f}" if values else "-"


def seasons_table(runs: list[tuple[int, int]], out=sys.stdout) -> dict:
    results = {}
    for name, kw in CONDITIONS:
        t0 = time.monotonic()
        results[name] = [one_season_run(m, r, **kw) for m, r in runs]
        print(f"  ran {len(runs)} runs of the {name} in {time.monotonic() - t0:.0f} s",
              file=sys.stderr)
    w = out.write
    w(f"Experiment 1: seasons. {len(runs)} runs of the large maze (30 by 18, 80 rounds),\n"
      f"each with its own maze and faulty pair; the maze changes at rounds 30 and 60.\n\n")
    w("Recovered: runs in which the board's route came within 2 turns of the new\n"
      "fastest trip before the next change (or the end), and the median rounds it took.\n"
      "Excess: the founders' average trip minus the fastest possible, over the five\n"
      "rounds before each change and before the end.\n\n")
    head = f"  {'':24}{'after 30':>22}{'after 60':>22}\n"
    w("Recovered\n" + head)
    for name, rows in results.items():
        w(f"  {name:24}{_recovered([r['recover'][0] for r in rows]):>22}"
          f"{_recovered([r['recover'][1] for r in rows]):>22}\n")
    w("\nExcess turns per trip (mean over runs)\n")
    w(f"  {'':24}{'rounds 25-29':>14}{'rounds 55-59':>14}{'rounds 76-80':>14}\n")
    for name, rows in results.items():
        w(f"  {name:24}" + "".join(f"{_mean([r['excess'][i] for r in rows]):>14}"
                                   for i in range(3)) + "\n")
    w("\nThe society (mean per run)\n")
    w(f"  {'':24}{'false facts':>12}{'births':>8}{'W':>5}{'S':>5}{'E':>5}"
      f"{'faulty':>8}{'retired':>9}{'founders':>10}{'open Qs':>9}\n")
    for name, rows in results.items():
        roles = lambda role: _mean([r["born_roles"].count(role) for r in rows])
        w(f"  {name:24}{_mean([r['false'] for r in rows]):>12}"
          f"{_mean([r['born'] for r in rows]):>8}{roles('witness'):>5}{roles('scout'):>5}"
          f"{roles('explorer'):>5}{_mean([r['born_faulty'] for r in rows]):>8}"
          f"{_mean([r['retired'] for r in rows]):>9}"
          f"{_mean([r['retired_founders'] for r in rows]):>10}"
          f"{_mean([r['open'] for r in rows]):>9}\n")
    w("  (faulty: newborns whose sensor was faulty; founders: founders retired to make\n"
      "  room at the ceiling; open Qs: questions still open at the end of the run)\n\n")
    return results


# ---- experiment 2: probation ---------------------------------------------------------

class _Counter(Observer):
    def __init__(self):
        self.by_round = []

    def on_episode_end(self, sim):
        self.by_round.append(sim.board.false_facts_total)


def one_probation_run(seed: int, trust: bool = True, **kw) -> dict:
    sim = Simulation(Maze(12, 8, seed=seed), n_buggles=8, episodes=30, seed=seed,
                     run_seed=seed, fault="systematic", bias=0.5, seasons=False,
                     trust=trust, write_log=False, **kw)
    counter = _Counter()
    sim.run(counter)
    first = next((i + 1 for i, n in enumerate(counter.by_round) if n > 0), None)
    return {"first": first, "by10": counter.by_round[9], "total": counter.by_round[-1],
            "born": len(sim.society.born)}


PROBATION_CONDITIONS = [
    ("naive board (version 2)", dict(trust=False, growth=False)),
    ("fixed team", dict(growth=False)),
    ("growing society", dict(growth=True, probation=True, newborn_sensor="inherited")),
    ("growing, no probation", dict(growth=True, probation=False, newborn_sensor="inherited")),
]


def probation_table(seeds: list[int], out=sys.stdout) -> dict:
    results = {}
    for name, kw in PROBATION_CONDITIONS:
        results[name] = [one_probation_run(s, **kw) for s in seeds]
    w = out.write
    w(f"Experiment 2: probation. {len(seeds)} small mazes (12 by 8, 30 rounds, no\n"
      f"seasons). Two founders have systematic faults: on half the squares they always\n"
      f"misread mud and always see a dead end. In this stress test, newborns copy the\n"
      f"sensor of the member they are built from, and a witness is built from the member\n"
      f"who raised the dispute, so copies of a faulty member agree with it.\n\n")
    w(f"  {'':26}{'first false fact':>17}{'by round 10':>13}{'in 30 rounds':>14}"
      f"{'births':>8}\n")
    for name, rows in results.items():
        firsts = [r["first"] for r in rows if r["first"] is not None]
        first = (f"round {statistics.median(firsts):g}" if firsts else "never")
        if firsts and len(firsts) < len(rows):
            first += f" ({len(firsts)}/{len(rows)})"
        w(f"  {name:26}{first:>17}{_mean([r['by10'] for r in rows]):>13}"
          f"{_mean([r['total'] for r in rows]):>14}{_mean([r['born'] for r in rows]):>8}\n")
    w("  (first false fact: median round of the first false fact accepted, over the runs\n"
      "  that accepted one; the other columns are means per run)\n\n")
    w("  Totals per run:\n")
    for name, rows in results.items():
        w(f"  {name:26}{' '.join(str(r['total']) for r in rows)}\n")
    w("\n")
    return results


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m loommaze.experiments",
                                description="Run the version 3 experiments and print tables.",
                                formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    p.add_argument("--runs", type=int, default=10, help="runs of the large maze per society")
    p.add_argument("--probation-runs", type=int, default=8, help="small mazes for experiment 2")
    p.add_argument("--random", action="store_true",
                   help="draw fresh run numbers (and so fresh faulty pairs) for every run")
    p.add_argument("--only", choices=("seasons", "probation"), help="run one experiment only")
    args = p.parse_args(argv)
    t0 = time.monotonic()
    pick = random.SystemRandom()
    runs = [(m, pick.randrange(1, 10**6) if args.random else 100 + m)
            for m in range(1, args.runs + 1)]
    print("Loom Maze, version 3: experiments\n")
    if args.only != "probation":
        print("Runs (maze number, run number):",
              ", ".join(f"({m}, {r})" for m, r in runs), "\n")
        seasons_table(runs)
    if args.only != "seasons":
        probation_table(list(range(1, args.probation_runs + 1)))
    print(f"The experiments took {time.monotonic() - t0:.0f} seconds.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
