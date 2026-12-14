"""Command line: python -m loommaze [options]"""

# HOW TO READ THIS FILE
# This is the program's front door. `python -m loommaze` runs this file, which
# reads the options typed on the command line, builds a maze and a simulation,
# and runs them with the terminal display. `python -m loommaze --help` lists
# every option; `python -m loommaze --constitution` prints the constitution.
#
# Stopping (Article 1): press Ctrl+C at any moment. Loom Maze stops at once,
# keeps its record whole (the log, and a record file next to it) and writes the
# list of open questions to the log.
from __future__ import annotations

import argparse
import os
import random
import sys

from .ascii_view import AsciiView, parse_watch
from .constitution import CONSTITUTION
from .logview import latest_log, offer, show
from .maze import Maze
from .seasons import max_seasons
from .sim import Simulation

# The maze presets: (width, height, number of rounds).
SIZES = {
    "small": (12, 8, 30),
    "medium": (20, 12, 50),
    "large": (30, 18, 80),
    "huge": (48, 24, 150),
}


# "on" or "off" for options such as --seasons on.
def on_off(text: str) -> bool:
    if text.lower() in ("on", "yes", "true", "1"):
        return True
    if text.lower() in ("off", "no", "false", "0"):
        return False
    raise argparse.ArgumentTypeError("expected on or off")


# A number of seasons for --seasons: a whole number, or "on" (two) or "off" (none).
def season_count(text: str) -> int:
    word = text.lower()
    if word in ("on", "yes", "true"):
        return 2
    if word in ("off", "no", "false"):
        return 0
    try:
        n = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("expected a number of seasons, such as 2, or on or off")
    if n < 0:
        raise argparse.ArgumentTypeError("the number of seasons cannot be negative")
    return n


# "30,60" for --season-rounds.
def round_list(text: str) -> list[int]:
    try:
        return sorted({int(x) for x in text.split(",") if x.strip()})
    except ValueError:
        raise argparse.ArgumentTypeError("expected round numbers such as 30,60")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="loommaze",
        description="Loom Maze, version 3 (spring 1997): a growing society of learning "
                    "buggles in a maze that changes, under a written constitution.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    g = p.add_argument_group("the maze")
    g.add_argument("--size", choices=SIZES, default="large",
                   help="maze preset: small 12x8, medium 20x12, large 30x18, huge 48x24")
    g.add_argument("--width", type=int, help="override the preset width")
    g.add_argument("--height", type=int, help="override the preset height")
    g.add_argument("--loops", type=float, default=0.10, help="share of extra walls removed")
    g.add_argument("--mud", type=float, default=0.08, help="share of squares that start as mud")
    g.add_argument("--seed", type=int, help="maze number (random if not given)")
    g = p.add_argument_group("the run")
    g.add_argument("--run-seed", type=int,
                   help="run number: decides the faulty pair and the buggles' random choices "
                        "(drawn fresh if not given, and printed so the run can be repeated)")
    g.add_argument("--founders", "--buggles", dest="founders", type=int, default=8,
                   help="members at the start (max 35)")
    g.add_argument("--faulty", type=int, default=2,
                   help="founders with faulty sensors, drawn at random each run")
    g.add_argument("--fault", choices=["noisy", "systematic"], default="noisy",
                   help="noisy sensors garble at random; systematic ones always misread the "
                        "same squares, and their copies share the mistakes")
    g.add_argument("--bias", type=float, default=0.3,
                   help="share of squares a systematic sensor misreads")
    g.add_argument("--episodes", "--rounds", dest="episodes", type=int,
                   help="number of rounds (default depends on --size: 80 for large)")
    g.add_argument("--max-steps", type=int, help="turn limit per round (default 4 x squares)")
    g.add_argument("--epsilon", type=float, default=0.2, help="starting share of random moves")
    g.add_argument("--epsilon-decay", type=float, default=0.93, help="per-round multiplier")
    g.add_argument("--alpha", type=float, default=0.5, help="learning rate")
    g.add_argument("--gamma", type=float, default=1.0, help="discount factor")
    g.add_argument("--no-trust", dest="trust", action="store_false",
                   help="naive board: every report counts in full, every claim is believed")
    g = p.add_argument_group("seasons (the maze changes)")
    g.add_argument("--seasons", type=season_count, default=2, metavar="N",
                   help="how many times the maze changes during the run, spread evenly "
                        "(0 or off: never; on: 2). Two seasons fall 3/8 and 6/8 of the way "
                        "through, so at rounds 30 and 60 for the large maze's 80 rounds; a "
                        "short run holds fewer")
    g.add_argument("--season-rounds", type=round_list, metavar="R1,R2",
                   help="the exact rounds at which the maze changes, in place of --seasons")
    g.add_argument("--season-kinds", default="wall,opening,mud",
                   help="changes made each season, from wall, opening and mud")
    g.add_argument("--season-mud", type=int, default=3, help="extra turns a new mud square costs")
    g.add_argument("--mud-spread", type=int, default=1, metavar="N",
                   help="squares of new mud per season, spreading one square a round")
    g = p.add_argument_group("telling a changed world from a faulty sensor")
    g.add_argument("--decay", type=float, default=0.95,
                   help="each round, an older report counts this much less")
    g.add_argument("--cluster-window", type=int, default=2,
                   help="rounds a disagreement waits before it is judged")
    g.add_argument("--cluster-min", type=int, default=2,
                   help="members needed to read a disagreement as a changed world")
    g = p.add_argument_group("the society")
    g.add_argument("--growth", type=on_off, default=True, metavar="on|off",
                   help="let Loom Maze create and retire members")
    g.add_argument("--ceiling", type=int, default=16, help="most members, founders included")
    g.add_argument("--probation", type=on_off, default=True, metavar="on|off",
                   help="newborns' reports count for nothing until checked, and start at "
                        "trust 1/3 (off: they count at once, with the founders' 2/3)")
    g.add_argument("--probation-checks", type=int, default=5,
                   help="agreements from others a newborn needs before its word counts")
    g.add_argument("--newborn-sensor", choices=("fresh", "inherited"), default="fresh",
                   help="fresh: each newborn gets a sensor of its own, faulty with the same "
                        "chance as a founder's; inherited: a newborn shares the sensor of "
                        "the member it was built from, and a witness is built from the "
                        "member who raised the dispute (the probation stress test)")
    g.add_argument("--dispute-trust", type=float, default=0.6,
                   help="trust both parties need for a contradiction to be a dispute")
    g.add_argument("--silence-window", type=int, default=10,
                   help="rounds without reports before a regular square counts as silent")
    g.add_argument("--surprise-factor", type=float, default=2.0,
                   help="a region is surprising when its TD-error variance exceeds this "
                        "many times its baseline")
    g.add_argument("--retire-idle", type=int, default=15,
                   help="idle rounds before a member whose work is done retires")
    g = p.add_argument_group("display and log")
    g.add_argument("--watch", default="1,last",
                   help="rounds to animate, e.g. '1,10,last', 'all', 'none'")
    g.add_argument("--speed", type=float, default=60.0, help="ticks per second while watching")
    g.add_argument("--trails", action="store_true", help="mark squares visited this round")
    g.add_argument("--values", action="store_true",
                   help="shade squares by the board's estimate of turns to the finish")
    g.add_argument("--color", choices=["auto", "always", "never"], default="auto")
    g.add_argument("--no-color", dest="color", action="store_const", const="never")
    g.add_argument("--compare", action="store_true",
                   help="also run a fixed team on the same maze and compare in the log")
    g.add_argument("--created-by", default="Katie Dunbar", metavar="NAME")
    g.add_argument("--created-on", default="spring 1997", metavar="DATE")
    g.add_argument("--version-note", default="This is a version from 2026.", metavar="TEXT")
    g.add_argument("--log-every", type=int, default=10, metavar="N",
                   help="summarise the log in groups of N rounds")
    g.add_argument("--log", metavar="PATH", help="log file (default logs/loommaze-<time>.log)")
    g.add_argument("--record", metavar="PATH",
                   help="record file (default: next to the log, ending .record.json)")
    g.add_argument("--view-log", nargs="?", const="latest", metavar="PATH",
                   help="show a log and exit: the most recent one, or the file given")
    g.add_argument("--show-log", action="store_true", help="show the log when the run ends")
    g.add_argument("--constitution", action="store_true",
                   help="print the Constitution of Loom Maze and exit")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.constitution:
        print(CONSTITUTION)
        return 0
    if args.view_log:
        path = latest_log() if args.view_log == "latest" else args.view_log
        if path is None or not os.path.exists(path):
            print("No log found. Logs are saved in the logs/ folder of the folder you run from.",
                  file=sys.stderr)
            return 1
        show(path)
        return 0
    w, h, rounds = SIZES[args.size]
    width, height = args.width or w, args.height or h
    episodes = args.episodes or rounds
    seed = args.seed if args.seed is not None else random.randrange(1, 10**6)
    run_seed = args.run_seed if args.run_seed is not None else random.SystemRandom().randrange(1, 10**6)
    kinds = tuple(k.strip() for k in args.season_kinds.split(",") if k.strip())
    for k in kinds:
        if k not in ("wall", "opening", "mud"):
            print(f"Unknown season kind '{k}'; use wall, opening and mud.", file=sys.stderr)
            return 2

    asked = any(a == "--seasons" or a.startswith("--seasons=") for a in (argv or sys.argv[1:]))
    if not asked:                                  # the default: two, if they fit
        args.seasons = min(args.seasons, max_seasons(episodes))
    if args.season_rounds is None and args.seasons > max_seasons(episodes):
        print(f"A run of {episodes} rounds can hold at most {max_seasons(episodes)} seasons, "
              f"so that each change leaves the team at least two rounds.", file=sys.stderr)
        return 2

    def make(growth: bool, write_log: bool) -> Simulation:
        sim = Simulation(
            Maze(width, height, seed=seed, loops=args.loops, mud=args.mud),
            n_buggles=args.founders, episodes=episodes, max_steps=args.max_steps,
            epsilon=args.epsilon, epsilon_decay=args.epsilon_decay, alpha=args.alpha,
            gamma=args.gamma, seed=seed, run_seed=run_seed, log_path=args.log,
            log_every=args.log_every, trust=args.trust, faulty=args.faulty,
            fault=args.fault, bias=args.bias, write_log=write_log,
            seasons=args.seasons,
            season_rounds=args.season_rounds,
            season_kinds=kinds, season_mud=args.season_mud, mud_spread=args.mud_spread,
            growth=growth, probation=args.probation, ceiling=args.ceiling,
            probation_checks=args.probation_checks, retire_idle=args.retire_idle,
            silence_window=args.silence_window, surprise_factor=args.surprise_factor,
            dispute_trust=args.dispute_trust, newborn_sensor=args.newborn_sensor, decay=args.decay, cluster_window=args.cluster_window,
            cluster_min=args.cluster_min, created_by=args.created_by,
            created_on=args.created_on, version_note=args.version_note)
        return sim

    sim = make(args.growth, write_log=True)
    sim.record_path = sim.log_path.with_suffix(".record.json") if not args.record else \
        type(sim.log_path)(args.record)
    print(f"Maze number {seed}, run number {run_seed}. To repeat this run exactly: "
          f"python -m loommaze --size {args.size} --seed {seed} --run-seed {run_seed}",
          flush=True)
    if args.compare and args.growth:
        if sys.stdout.isatty():
            print("Running a fixed team on the same maze first, for comparison...", flush=True)
        base = make(False, write_log=False)
        try:
            base.run()
        except KeyboardInterrupt:
            print("\nStopped.")
            return 130
        sim.baseline = base
    view = AsciiView(watch=parse_watch(args.watch, episodes), speed=args.speed,
                     trails=args.trails, values=args.values, color=args.color)
    try:
        sim.run(view)            # Ctrl+C inside the run is Article 1: a clean stop
    finally:
        view.restore()
    pair = " and ".join(sim.faulty_pair) or "nobody"
    if sim.stopped:
        open_q = sim.society.open_questions()
        print(f"\nStopped by you (Article 1) during round {sim.episode}. The record is whole, "
              f"and {len(open_q)} question{'s were' if len(open_q) != 1 else ' was'} open.")
        print(f"Log: {sim.log_path}\nRecord: {sim.record_path}")
        print(f"Faulty pair (never told to the society): {pair}. Run number {run_seed}.")
        return 130
    print(f"Faulty pair (never told to the society): {pair}. Run number {run_seed}.")
    if args.show_log:
        show(sim.log_path)
    else:
        offer(sim.log_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
