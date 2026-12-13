"""Seasons: the maze changes at set rounds, and nobody tells the buggles.

Three kinds of change are possible at each season round:

* wall:    a wall appears across the route the team currently uses most;
* opening: a wall disappears, opening a shortcut in a region nobody has
           visited recently;
* mud:     a square on the team's route turns to mud, which still lets buggles
           through but costs extra turns. With `spread` above 1, the mud spreads
           along the route one square a round.

Every random choice here comes from a generator seeded by the maze number, so
the same maze number, run seed and settings always give the same changes. The
place of a change also depends on where the team has been travelling, which
the run seed decides; so a whole run is repeated by giving both numbers.
"""

# HOW TO READ THIS FILE
# `Seasons.apply` is called by the simulation at the start of each round. On a
# season round it makes the changes listed in `kinds`, using the three functions
# `_wall`, `_opening` and `_mud`. Each change is written down as a `Change`, which
# the log reports and the experiments use to measure recovery.
from __future__ import annotations

import heapq
import random
from dataclasses import dataclass, field

from .maze import Cell, Maze


# One change to the maze, written down for the log and the experiments.
@dataclass
class Change:
    round: int
    kind: str                       # "wall", "opening" or "mud"
    where: tuple                    # a passage (a, b), or a square for mud
    fastest_before: int
    fastest_after: int
    note: str = ""


# The season rounds for a run of n rounds with `count` seasons, spread evenly.
# The run is cut into 3 x count + 2 equal parts: the team gets three parts to learn
# before the first change, three between changes, and two after the last change to
# recover. With two seasons that is three eighths and six eighths of the way
# through, which gives rounds 30 and 60 for the large maze's 80 rounds.
def default_rounds(n_rounds: int, count: int = 2) -> list[int]:
    if count <= 0:
        return []
    parts = 3 * count + 2
    return [round(n_rounds * 3 * i / parts) for i in range(1, count + 1)]


# The most seasons a run of n rounds can hold while keeping at least two rounds
# between changes and at least one round before the first.
def max_seasons(n_rounds: int) -> int:
    count = 0
    while True:
        rounds = default_rounds(n_rounds, count + 1)
        gaps = [b - a for a, b in zip([0] + rounds, rounds + [n_rounds + 1])]
        if min(gaps) < 2:
            return count
        count += 1


# One change in plain English, for the log, the terminal panel and the web page.
# The experimenter is speaking: the buggles are never told.
def describe(change: Change, mud_delay: int) -> str:
    w = lambda c: f"({c[0]},{c[1]})"
    if change.kind == "wall":
        return (f"a wall appeared between {w(change.where[0])} and {w(change.where[1])}, "
                f"across the route the team used most")
    if change.kind == "opening":
        return (f"the wall between {w(change.where[0])} and {w(change.where[1])} "
                f"disappeared, where nobody had been lately")
    turns = f"{mud_delay} extra turn{'' if mud_delay == 1 else 's'}"
    if "spread" in change.note:
        return f"the mud spread to {w(change.where)}, costing {turns}"
    return f"the square {w(change.where)} turned to mud costing {turns}"


@dataclass
class Seasons:
    seed: int | None
    rounds: list[int] = field(default_factory=list)
    kinds: tuple[str, ...] = ("wall", "opening", "mud")
    mud_delay: int = 3              # extra turns a seasonal mud square costs
    spread: int = 1                 # squares of mud per season, one a round
    quiet: int = 10                 # "visited recently" means within this many rounds

    def __post_init__(self):
        self.rng = random.Random(f"seasons-{self.seed}")
        self.changes: list[Change] = []
        self._spreading: list[Cell] = []     # route squares still to turn to mud

    # Called at the start of each round with the team's recent traffic (how often
    # each passage was used) and the round each square was last visited.
    def apply(self, maze: Maze, now: int, traffic: dict, last_visit: dict) -> list[Change]:
        made: list[Change] = []
        if self._spreading:
            c = self._spreading.pop(0)
            made.append(self._make(maze, now, "mud", c, lambda: maze.add_mud(c, self.mud_delay),
                                   "the mud spread one square along the route"))
        if now in self.rounds:
            route = self._busiest_route(maze, traffic)
            for kind in self.kinds:
                change = {"wall": self._wall, "opening": self._opening,
                          "mud": self._mud}[kind](maze, now, route, traffic, last_visit)
                if change:
                    made.append(change)
        self.changes += made
        return made

    # Make one change, noting the fastest trip before and after it.
    def _make(self, maze: Maze, now: int, kind: str, where, do, note: str) -> Change:
        before = maze.fastest_path()[1]
        do()
        after = maze.fastest_path()[1]
        return Change(now, kind, where, before, after, note)

    # The route the team uses most: follow the busiest passage out of each square
    # from the start. Returns the list of squares.
    @staticmethod
    def _busiest_route(maze: Maze, traffic: dict) -> list[Cell]:
        path, seen, c = [maze.start], {maze.start}, maze.start
        while c != maze.goal:
            options = [(traffic.get(_edge(c, n), 0), n) for n in maze.neighbors(c)
                       if n not in seen]
            options = [o for o in options if o[0] > 0]
            if not options:
                break
            _, c = max(options, key=lambda o: (o[0], -o[1][1], -o[1][0]))
            path.append(c)
            seen.add(c)
        return path

    # A WALL across the busiest route. Any passage on the route will do, as long as
    # every square can still be reached afterwards; the ones near the start and the
    # finish are left alone.
    def _wall(self, maze, now, route, traffic, last_visit) -> Change | None:
        edges = list(zip(route[2:-3], route[3:-2]))
        self.rng.shuffle(edges)
        total = maze.width * maze.height
        for a, b in edges:
            maze.add_wall(a, b)
            ok = len(maze.reachable(maze.start)) == total
            maze.remove_wall(a, b)
            maze.changes -= 2                      # a trial, not a change
            if ok:
                return self._make(maze, now, "wall", (a, b), lambda: maze.add_wall(a, b),
                                  "a wall appeared across the route the team uses most")
        return None

    # An OPENING: knock down a wall between two squares nobody has visited lately,
    # choosing the one that shortens the fastest trip the most. If none shortens it,
    # choose the one that most shortens the way between its own two squares.
    def _opening(self, maze, now, route, traffic, last_visit) -> Change | None:
        def quiet(c):
            return now - last_visit.get(c, -10**6) > self.quiet
        walls = [(a, b) for a, b in maze.walls() if quiet(a) and quiet(b)]
        if not walls:
            return None
        from_start = _dijkstra(maze, maze.start)
        to_goal = _dijkstra(maze, maze.goal, entering=False)
        best_now = from_start[maze.goal]
        scored = []
        for a, b in walls:
            via = min(from_start[a] + maze.turns_to_enter(b) + to_goal[b],
                      from_start[b] + maze.turns_to_enter(a) + to_goal[a])
            gain = best_now - via
            local = _dijkstra(maze, a, stop=b).get(b, 10**6) - maze.turns_to_enter(b)
            scored.append((max(gain, 0), local, self.rng.random(), a, b))
        _gain, _local, _r, a, b = max(scored)
        return self._make(maze, now, "opening", (a, b), lambda: maze.remove_wall(a, b),
                          "a wall disappeared where nobody had been lately")

    # MUD on the busiest route, away from the start and finish. With `spread`, the
    # next squares along the route turn to mud on the following rounds.
    def _mud(self, maze, now, route, traffic, last_visit) -> Change | None:
        spots = [c for c in route[2:-2] if c not in maze.mud]
        if not spots:
            return None
        i = self.rng.randrange(len(spots))
        c = spots[i]
        self._spreading = spots[i + 1:i + self.spread]
        return self._make(maze, now, "mud", c, lambda: maze.add_mud(c, self.mud_delay),
                          "a square on the route turned to mud")


# A passage written the same way whichever end it is seen from.
def _edge(a: Cell, b: Cell) -> tuple:
    return (a, b) if a <= b else (b, a)


# Dijkstra's algorithm (see maze.py) from one square to every other. With
# entering=False it counts the cost of the squares after the first one, which is
# what "turns from here to the finish" needs when run backwards from the finish.
def _dijkstra(maze: Maze, src: Cell, entering: bool = True, stop: Cell | None = None) -> dict:
    dist = {src: 0}
    heap = [(0, src)]
    while heap:
        d, c = heapq.heappop(heap)
        if c == stop:
            break
        if d > dist[c]:
            continue
        for n in maze.neighbors(c):
            step = maze.turns_to_enter(n) if entering else maze.turns_to_enter(c)
            nd = d + step
            if nd < dist.get(n, 10**9):
                dist[n] = nd
                heapq.heappush(heap, (nd, n))
    if not entering:
        # Going backwards we paid for the square we left; turn that into "turns from
        # here to the finish", which pays for every square entered after this one.
        return {c: d for c, d in dist.items()}
    return dist
