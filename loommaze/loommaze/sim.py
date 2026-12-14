"""Loom Maze, version 3: a growing society of buggles in a maze that changes.

Each buggle is a reinforcement-learning agent, as in version 2, and every
member reads and writes one shared board. Version 3 adds:

* seasons: at set rounds the maze changes, and nobody is told (seasons.py);
* a board that tells a changed world from a faulty sensor (board.py);
* a society that creates members for three reasons and retires them when
  their work is done, under a written constitution (society.py and
  constitution.py);
* a faulty pair drawn at random for every run, recorded so the run can be
  scored and repeated (`run_seed`);
* Stop: people can end a run at any moment, and the record stays whole
  (Article 1).

No rendering code here: watchers implement the Observer hooks.
"""

# HOW TO READ THIS FILE
# The vocabulary is the same as version 2: a "round" (an "episode" in the code)
# is one trip from start to finish for every member; a "tick" is one beat of the
# clock, in which every travelling member takes one turn; "epsilon" is the
# chance of a random move.
# Start with `Simulation.run`, then `start_episode` (where seasons change the
# maze), `step` (one tick) and `_act` (one member's turn). Newborns on a mission
# take their turns in `_mission_move`. Once a round, `_end_episode` hands over
# to the society (society.py).
from __future__ import annotations

import json
import random
import time
from collections import Counter, deque
from dataclasses import dataclass, field
from pathlib import Path

from .board import BLOCKED, REGION, Message, QBoard
from .maze import Cell, Maze
from .runlog import RunLog, default_log_path
from .seasons import Seasons, default_rounds, max_seasons
from .society import Society

EXPLORING, AT_GOAL, OUT_OF_STEPS = "exploring", "at goal", "out of turns"
# Founders' names. Plain short names make the log easy to read aloud.
NAMES = ("Ada Ben Cy Dot Eve Fay Gus Hal Ivy Jo Kit Lou Max Ned Oz Pam Quin Rex Sue Tom "
         "Uma Vic Wes Xan Yul Zoe").split()
SYMBOLS = "123456789abcdefghijklmnopqrstuvwxyz"


# One member of the society. Founders are there from the start; newborns are
# created by the society. `faulty` is known to the experimenter, never to the board.
@dataclass
class Buggle:
    index: int
    name: str
    symbol: str
    role: str = "founder"         # founder, witness, scout or explorer
    born: int = 0                 # the round it was born (0 for founders)
    parent: str | None = None
    pos: Cell = (0, 0)
    steps: int = 0
    reward: float = 0.0
    status: str = EXPLORING
    stuck: int = 0
    random_moves: int = 0
    faulty: bool = False
    visited: set[Cell] = field(default_factory=set)
    retired: int | None = None    # the round it retired, if it has
    retired_because: str = ""
    mission: object = None        # see society.Mission
    mission_qid: int | None = None
    mission_done: int | None = None
    last_raised: int = 0          # the last round it raised a question
    seen_walls: set = field(default_factory=set)
    sensor: int = 0               # which sensor it carries (see add_member for newborns)
    path: list = field(default_factory=list)      # a newborn's planned way to its target

    def reset(self, start: Cell) -> None:
        self.pos, self.steps, self.reward, self.status = start, 0, 0.0, EXPLORING
        self.stuck = self.random_moves = 0
        self.visited = {start}
        self.path = []
        if self.mission is not None:
            self.mission.arrived = False
            self.mission.explore_left = Simulation.EXPLORE_TICKS


@dataclass
class RoundStats:
    episode: int
    epsilon: float
    ticks: int
    finished: int
    buggles: int
    avg_turns: float | None          # mean turns of the founders that finished
    best_turns: int | None
    route_turns: int | None
    known: int
    reach: int
    dead_ends: int = 0
    false_believed: int = 0
    false_caught: int = 0
    members: int = 0                 # living members at the end of the round
    fastest: int = 0                 # the fastest possible trip this round
    open_questions: int = 0


class Observer:
    def on_start(self, sim: "Simulation") -> None: ...
    def on_episode_start(self, sim: "Simulation") -> None: ...
    def on_tick(self, sim: "Simulation") -> None: ...
    def on_episode_end(self, sim: "Simulation") -> None: ...
    def on_finish(self, sim: "Simulation") -> None: ...


class Simulation:
    # Settings, with their defaults. The version 2 settings come first; then:
    #   run_seed: decides the faulty pair and every random choice of the buggles
    #     (drawn fresh if not given; printed and logged so the run can be repeated)
    #   seasons: how many times the maze changes (True means 2, False means 0)
    #   season_rounds / season_kinds / season_mud / mud_spread: the changes
    #   growth, probation, ceiling, probation_checks, retire_idle, silence_window,
    #     surprise_factor: the society (society.py)
    #   decay, cluster_window, cluster_min: the board's reading of disagreement
    def __init__(self, maze: Maze, n_buggles: int = 8, episodes: int = 60,
                 max_steps: int | None = None, epsilon: float = 0.2,
                 epsilon_decay: float = 0.93, epsilon_min: float = 0.01,
                 alpha: float = 0.5, gamma: float = 1.0, mud_delay: int = 2,
                 seed: int | None = None, run_seed: int | None = None,
                 log_path: str | None = None, log_every: int = 10, trust: bool = True,
                 faulty: int = 2, write_log: bool = True, p_bad_cost: float = 0.6,
                 p_fake_finish: float = 0.15, p_false_claim: float = 0.1,
                 p_false_wall: float = 0.05, fault: str = "noisy", bias: float = 0.3,
                 seasons: int | bool = 2, season_rounds: list[int] | None = None,
                 season_kinds: tuple[str, ...] = ("wall", "opening", "mud"),
                 season_mud: int = 3, mud_spread: int = 1,
                 growth: bool = True, probation: bool = True, ceiling: int = 16,
                 probation_checks: int = 5, retire_idle: int = 15,
                 silence_window: int = 10, surprise_factor: float = 2.0,
                 dispute_trust: float = 0.6, newborn_sensor: str = "fresh", decay: float = 0.95, cluster_window: int = 2, cluster_min: int = 2,
                 changed_world: bool = True, record_path: str | None = None,
                 created_by: str = "Katie Dunbar",
                 created_on: str = "spring 1997",
                 version_note: str = "This is a version from 2026."):
        if not 1 <= n_buggles <= len(SYMBOLS):
            raise ValueError(f"buggles must be between 1 and {len(SYMBOLS)}")
        if ceiling < n_buggles:
            raise ValueError("the ceiling must be at least the number of founders")
        self.maze = maze
        self.mud_delay = mud_delay
        self.board = QBoard(maze, alpha, gamma, trust=trust, decay=decay,
                            window=cluster_window, cluster_min=cluster_min,
                            changed_world=changed_world)
        self.board.on_post = self._log_post
        self.board.clock = lambda: (self.episode, self.tick)
        self.trust_on = trust
        self.created_by, self.created_on, self.version_note = created_by, created_on, version_note
        self.write_log = write_log
        self.p_bad_cost, self.p_fake_finish = p_bad_cost, p_fake_finish
        self.p_false_claim, self.p_false_wall = p_false_claim, p_false_wall
        # Two kinds of faulty sensor. A "noisy" one (as in version 2) garbles reports at
        # random. A "systematic" one is miscalibrated: on a fixed share (`bias`) of the
        # squares it always misreads mud and always sees a dead end. Copies of a
        # systematic sensor make the same mistakes, which is what a society that can
        # create members must guard against (see the probation experiment).
        if fault not in ("noisy", "systematic"):
            raise ValueError("fault must be 'noisy' or 'systematic'")
        self.fault, self.bias = fault, bias
        self._biased: dict[int, set] = {}
        self.baseline: "Simulation | None" = None
        self.seed = seed
        # THE RUN SEED. Version 2 tied the faulty pair to the maze number. Here a fresh
        # number is drawn for every run, unless one is given, and it decides the faulty
        # pair and all the buggles' random choices. It is printed and logged.
        self.run_seed = run_seed if run_seed is not None else random.SystemRandom().randrange(1, 10**6)
        self.rng = random.Random(f"run-{seed}-{self.run_seed}")
        self.n_episodes = episodes
        self.max_steps = max_steps or 4 * maze.width * maze.height
        self.epsilon0, self.epsilon_decay, self.epsilon_min = epsilon, epsilon_decay, epsilon_min
        self.buggles: list[Buggle] = []
        self.by_name: dict[str, Buggle] = {}
        for i in range(n_buggles):
            name = NAMES[i] if i < len(NAMES) else f"Buggle {i + 1}"
            self._add(Buggle(i, name, SYMBOLS[i], sensor=i))
        n_faulty = max(0, min(faulty, n_buggles - 1))
        for i in sorted(random.Random(f"faulty-{self.run_seed}").sample(range(n_buggles), n_faulty)):
            self.buggles[i].faulty = True
        self.faulty_pair = [b.name for b in self.buggles if b.faulty]
        self.n_founders = n_buggles
        # NEWBORN SENSORS. "fresh" (the default): every newborn gets a sensor of its own,
        # which is faulty with the same chance as a founder's (2 in 8 by default).
        # "inherited": a newborn shares the sensor of the member it was built from, and a
        # witness is built from the member whose report raised the dispute. That is how
        # copies of a faulty member appear, which the probation experiment needs.
        if newborn_sensor not in ("fresh", "inherited"):
            raise ValueError("newborn_sensor must be 'fresh' or 'inherited'")
        self.newborn_sensor = newborn_sensor
        self.p_faulty = n_faulty / n_buggles
        self.society = Society(self, growth=growth, probation=probation, ceiling=ceiling,
                               probation_checks=probation_checks, retire_idle=retire_idle,
                               silence_window=silence_window, surprise_factor=surprise_factor,
                               dispute_trust=dispute_trust)
        self.growth, self.probation, self.ceiling = growth, probation, ceiling
        # The number of seasons. True and False are kept for older callers: they mean
        # the default two seasons, and none.
        count = 2 if seasons is True else 0 if seasons is False else int(seasons)
        # A short run holds fewer seasons: each change must leave the team at least
        # two rounds. The command line refuses a number that does not fit; here the
        # count is simply cut down to what fits.
        count = max(0, min(count, max_seasons(episodes)))
        self.seasons = Seasons(seed, sorted(season_rounds) if season_rounds is not None
                               else default_rounds(episodes, count),
                               tuple(season_kinds), season_mud, mud_spread)
        if count == 0:
            self.seasons.rounds = []
        self.seasons_on = bool(self.seasons.rounds)
        self.fastest_path, self.fastest_turns = maze.fastest_path()
        self.history: list[RoundStats] = []
        self.route_path: list[Cell] = []
        self.route_turns: int | None = None
        self.record_run: int | None = None
        self.episode = self.tick = 0
        self.epsilon = epsilon
        self.log_path = Path(log_path) if log_path else default_log_path()
        self.record_path = Path(record_path) if record_path else None
        self.log: RunLog | None = None
        self.log_every = max(1, log_every)
        # Bookkeeping for seasons and for scoring.
        self.traffic: deque[Counter] = deque(maxlen=5)   # passages used, last 5 rounds
        self.last_visit: dict[Cell, int] = {}
        self.recovery: list[dict] = []                    # one entry per season round
        self.report_log: list = []                         # every report, as made
        self.stopped = False
        self.stop_requested = False
        self.complete = False
        self.flashes: list[tuple] = []                    # season changes, for the web page

    def _add(self, b: Buggle) -> Buggle:
        self.buggles.append(b)
        self.by_name[b.name] = b
        return b

    # Called by the society when a member is born.
    def add_member(self, name: str, role: str, parent: Buggle | None, now: int) -> Buggle:
        if self.newborn_sensor == "inherited" and parent is not None:
            faulty, sensor = parent.faulty, parent.sensor
        else:
            # A sensor of its own, drawn from the run number and the newborn's name, so a
            # run repeats exactly and the draw does not disturb any other random choice.
            draw = random.Random(f"newborn-{self.seed}-{self.run_seed}-{name}").random()
            faulty, sensor = draw < self.p_faulty, 1000 + len(self.buggles)
        b = Buggle(len(self.buggles), name, name[0], role=role, born=now,
                   parent=parent.name if parent else None,
                   faulty=faulty, last_raised=now, sensor=sensor)
        b.reset(self.maze.start)
        b.status = AT_GOAL                    # it joins at the start of the next round
        self._add(b)
        return b

    @property
    def living(self) -> list[Buggle]:
        return [b for b in self.buggles if b.retired is None]

    @property
    def alpha(self) -> float:
        return self.board.alpha

    @property
    def gamma(self) -> float:
        return self.board.gamma

    @property
    def finished(self) -> int:
        return sum(b.status == AT_GOAL for b in self.living)

    @property
    def episode_done(self) -> bool:
        return all(b.status != EXPLORING for b in self.living)

    # ---- main loop ---------------------------------------------------
    # The whole experiment. Ctrl+C (KeyboardInterrupt) is how a person stops Loom
    # Maze in the terminal: it is caught here and handled as Article 1 asks, so the
    # record stays whole and the log lists the open questions.
    def run(self, observer: Observer | None = None) -> None:
        obs = observer or Observer()
        if self.write_log:
            self.log = RunLog(self.log_path, every=self.log_every)
            self.log.header(self)
        t0 = time.monotonic()
        try:
            obs.on_start(self)
            for e in range(1, self.n_episodes + 1):
                self.start_episode(e)
                obs.on_episode_start(self)
                while not self.episode_done and not self.stop_requested:
                    self.step()
                    obs.on_tick(self)
                if self.stop_requested:
                    break
                self._end_episode()
                obs.on_episode_end(self)
            self.complete = not self.stop_requested
        except KeyboardInterrupt:
            self.stop_requested = True
        finally:
            if self.stop_requested:
                self.stop()
            self.finish(time.monotonic() - t0)
        if self.complete:
            obs.on_finish(self)

    # Write the end of the log and save the record. Safe to call more than once.
    def finish(self, seconds: float = 0.0) -> None:
        if self.log and not getattr(self, "_finished", False):
            self.log.footer(self, self.complete, seconds)
            self.log.close()
        self._finished = True
        self.save_record()

    # ARTICLE 1. People can stop Loom Maze. It stops at once, keeps its record whole
    # and states which questions were open.
    def stop(self) -> list:
        if self.stopped:
            return self.society.open_questions()
        self.stopped = self.stop_requested = True
        self.board._post("team", "STOPPED", self.episode, "")
        return self.society.stop()

    def request_stop(self) -> None:
        self.stop_requested = True

    # The record: every report as it was made, every member, every question and the
    # board's trust. Saved as JSON next to the log when a record path is given.
    def record(self) -> dict:
        b = self.board
        return {
            "maze_number": self.seed, "run_seed": self.run_seed,
            "stopped": self.stopped, "round": self.episode, "tick": self.tick,
            "faulty_pair": self.faulty_pair,
            "reports": [[r, t, who, list(s), list(a), c if c == BLOCKED else list(c)]
                        for (r, t, who, s, a, c) in self.report_log],
            "members": [{"name": m.name, "role": m.role, "born": m.born,
                         "retired": m.retired, "trust": round(b.trust(m.name), 4),
                         "agreement": list(b.agreement(m.name))} for m in self.buggles],
            "questions": [{"id": q.qid, "kind": q.kind, "raised": q.raised,
                           "status": q.status, "why": q.why,
                           "closed_because": q.closed_because,
                           "stays_open_because": q.stays_open_because}
                          for q in self.society.questions],
            "blocks": [[k.round, k.article, k.kind, k.actor, k.reason]
                       for k in self.society.constitution.blocks],
        }

    def save_record(self) -> None:
        if self.record_path:
            self.record_path.parent.mkdir(parents=True, exist_ok=True)
            self.record_path.write_text(json.dumps(self.record()), encoding="utf-8")

    # Begin round e. Seasons may change the maze first; the buggles are not told.
    def start_episode(self, e: int) -> None:
        if self.stopped:
            return
        self.episode, self.tick = e, 0
        self.epsilon = max(self.epsilon_min, self.epsilon0 * self.epsilon_decay ** (e - 1))
        if self.seasons_on:
            traffic = Counter()
            for c in self.traffic:
                traffic.update(c)
            made = self.seasons.apply(self.maze, e, traffic, self.last_visit)
            if made:
                self.fastest_path, self.fastest_turns = self.maze.fastest_path()
                for ch in made:
                    self.flashes.append((e, ch.kind, ch.where))
                    self.board._post("team", "SEASON", ch.fastest_after, ch.kind)
                if e in self.seasons.rounds:
                    self.best_route = None          # the old best route may be gone
                    self.recovery.append({"round": e, "changes": made, "recovered": None})
        self.traffic.append(Counter())
        for b in self.living:
            b.reset(self.maze.start)
            b.seen_walls = set()
        if self.log:
            self.log.round_start(self)

    # ONE TICK. Every travelling member takes a turn, in a random order.
    def step(self) -> None:
        if self.stopped:
            return
        self.tick += 1
        order = self.living
        self.rng.shuffle(order)
        for b in order:
            if b.status != EXPLORING:
                continue
            b.steps += 1
            if b.stuck:
                b.stuck -= 1
            else:
                self._act(b)
            if b.status == EXPLORING and b.steps >= self.max_steps:
                b.status = OUT_OF_STEPS
        if self.tick % 25 == 0:
            self.board.refresh_claims()
        # Reading off the learned route takes time, so it is done every fourth tick
        # (and at the end of every round).
        if self.tick % 4 == 0:
            self._check_route()

    # ---- one member's turn ----------------------------------------------
    # As in version 2: choose a move, make it, report it, look around. A member
    # senses the walls around the square it stands on. Where the board's map shows a
    # passage that is not there, it reports the wall.
    def _act(self, b: Buggle) -> None:
        s = b.pos
        real = self.maze.neighbors(s)
        for n in self.board.map_neighbors(s):
            if n not in real and (s, n) not in b.seen_walls:
                b.seen_walls.add((s, n))
                self._report(b, s, n, BLOCKED)
        if b.faulty and real and self.rng.random() < self.p_false_wall:
            self._report(b, s, self.rng.choice(real), BLOCKED)        # a wall that isn't there
        if b.mission is not None:
            a = self._mission_move(b, s, real)
        else:
            a = self._choose(b, s, real, self.epsilon)
        if a is None:
            return
        self._move(b, s, a)

    def _choose(self, b: Buggle, s: Cell, real: list[Cell], epsilon: float) -> Cell:
        board = self.board
        moves = real
        if board.dead_ends:
            keep = [a for a in real if a not in board.dead_ends or a == self.maze.goal]
            moves = keep or real
        if self.rng.random() < epsilon:
            b.random_moves += 1
            return self.rng.choice(moves)
        return board.greedy(s, self.rng, moves)

    # Make the move from s to a: report it, pay for it, look around.
    def _move(self, b: Buggle, s: Cell, a: Cell) -> None:
        extra = self.maze.mud.get(a, 0)
        reward = -(1 + extra)
        finished = a == self.maze.goal
        self._report(b, s, a, (reward, finished))
        b.reward += reward
        b.pos = a
        b.visited.add(a)
        self.last_visit[a] = self.episode
        self.traffic[-1][(s, a) if s <= a else (a, s)] += 1
        if extra:
            b.stuck = extra
        self._look_around(b, a)
        if finished:
            b.status = AT_GOAL
            self._finished_run(b)

    # A NEWBORN'S TURN. Travel to the target along the board's map; then do the job.
    #   witness: make the disputed move, then join ordinary work;
    #   scout: explore around the silent square for a while;
    #   explorer: explore its region while its question is open.
    def _mission_move(self, b: Buggle, s: Cell, real: list[Cell]) -> Cell | None:
        m = b.mission
        if not m.arrived and s == m.target:
            m.arrived = True
            b.path = []
        if not m.arrived:
            if m.explore_left <= 0 and m.kind == "explorer":
                return self._choose(b, s, real, self.epsilon)     # done for this round
            step = self._path_step(b, s, m.target)
            if step is None:
                return self._choose(b, s, real, 0.5)
            if step not in real:
                b.seen_walls.add((s, step))
                b.path = []
                self._report(b, s, step, BLOCKED)
                return None
            return step
        if m.kind == "witness":
            target = m.move[1]
            self._end_mission(b)
            if target in real:
                return target
            self._report(b, s, target, BLOCKED)
            return None
        if m.kind == "scout":
            m.explore_left -= 1
            if m.explore_left <= 0:
                self._end_mission(b)
            return self._choose(b, s, real, 0.5)
        # explorer: explore with many random moves for a while each round, going back
        # if it wanders out of its region; then head for the finish like anyone else.
        q = self.society._question(m.qid)
        if q is None or q.status != "open":
            self._end_mission(b)
            return self._choose(b, s, real, self.epsilon)
        m.explore_left -= 1
        if m.explore_left <= 0:
            return self._choose(b, s, real, self.epsilon)
        if (s[0] // REGION, s[1] // REGION) != m.region:
            m.arrived = False
        return self._choose(b, s, real, 0.6)

    def _end_mission(self, b: Buggle) -> None:
        b.mission_qid = b.mission.qid
        b.mission = None
        b.mission_done = self.episode

    # The next square on the shortest way from s to target on the board's map,
    # leaving out walls this member has seen. Breadth-first search, as in maze.py.
    def _path_step(self, b: Buggle, s: Cell, target: Cell) -> Cell | None:
        # The path is worked out once and followed; it is worked out again only if the
        # member finds itself off it.
        if b.path and b.path[0] == s and len(b.path) > 1:
            b.path.pop(0)
            return b.path[0]
        prev = {s: None}
        q = deque([s])
        while q:
            c = q.popleft()
            if c == target:
                break
            for n in self.board.map_neighbors(c):
                if n not in prev and (c, n) not in b.seen_walls:
                    prev[n] = c
                    q.append(n)
        if target not in prev:
            b.path = []
            return None
        path, c = [], target
        while c is not None:
            path.append(c)
            c = prev[c]
        b.path = path[::-1]                 # from s to the target
        b.path.pop(0)
        return b.path[0] if b.path else None

    # REPORTING. Article 2: the report must be about the square the member stands on,
    # and is stored as made. Article 5: a newborn on probation is recorded and
    # checked, but its report counts for nothing. Faulty sensors garble reports.
    def _report(self, b: Buggle, s: Cell, a: Cell, claim) -> None:
        if b.faulty and claim != BLOCKED:
            reward, finished = claim
            if self.fault == "systematic":
                if a in self.biased(b):
                    reward = -1 if reward < -1 else -(1 + self.mud_delay)
            else:
                if self.rng.random() < self.p_bad_cost:
                    reward = -1 if reward < -1 else -(1 + self.mud_delay)
                if not finished and self.rng.random() < self.p_fake_finish:
                    finished = True
            claim = (reward, finished)
        soc = self.society
        if not soc.consult("record_report", b.name, 2, square=s):
            return
        counts = b.name not in self.board.silent or soc.consult("count_report", b.name, 5)
        self.report_log.append((self.episode, self.tick, b.name, s, a, claim))
        if b.mission is None:
            self.board.note_routine(s, self.episode)
        self.board.report(b.name, s, a, claim, counts=counts)

    def _look_around(self, b: Buggle, c: Cell) -> None:
        exits = len(self.maze.neighbors(c))
        if b.faulty:
            wrong = (c in self.biased(b) if self.fault == "systematic"
                     else self.rng.random() < self.p_false_claim)
            if exits > 1 and wrong:
                self.board.claim_dead_end(b.name, c)
        elif exits == 1:
            self.board.claim_dead_end(b.name, c)
        self.board.check_square(b.name, c)

    # The squares a systematic sensor always misreads, chosen once per sensor.
    def biased(self, b: Buggle) -> set:
        got = self._biased.get(b.sensor)
        if got is None:
            cells = [c for c in self.maze.cells() if c not in (self.maze.start, self.maze.goal)]
            rng = random.Random(f"sensor-{self.run_seed}-{b.sensor}")
            got = self._biased[b.sensor] = set(rng.sample(cells, int(len(cells) * self.bias)))
        return got

    def _finished_run(self, b: Buggle) -> None:
        turns = b.steps
        if self.record_run is None:
            self.record_run = turns
            self.board.post(Message(self.episode, self.tick, b.name, "FIRST_FINISH", turns))
        elif turns < self.record_run:
            self.record_run = turns
            self.board.post(Message(self.episode, self.tick, b.name, "RECORD_RUN", turns))

    def _check_route(self) -> None:
        self.route_path, self.route_turns = self.board.learned_route()
        turns = self.route_turns
        if turns is None:
            return
        if self.best_route is not None and turns >= self.best_route:
            return
        if turns == self.fastest_turns:
            kind = "ROUTE_OPTIMAL"
            if self.first_optimal is None:
                self.first_optimal = self.episode
        elif self.best_route is None:
            kind = "ROUTE_LEARNED"
        else:
            kind = "ROUTE_IMPROVED"
        self.best_route = turns
        self.board.post(Message(self.episode, self.tick, "team", kind, turns))

    EXPLORE_TICKS = 60            # turns a scout or explorer spends exploring each round

    best_route: int | None = None
    first_optimal: int | None = None

    # RECOVERY after a season: the first round, counting the season round as round 1,
    # at whose end the learned route is open in the new maze and within
    # `recover_slack` turns of the new fastest trip.
    recover_slack = 2

    def _score_recovery(self) -> None:
        for rec in self.recovery:
            if rec["recovered"] is None and self.route_turns is not None \
                    and self.route_turns <= self.fastest_turns + self.recover_slack:
                rec["recovered"] = self.episode - rec["round"] + 1
        # A new season resets the measure for the old one: record that it never recovered.
        for rec in self.recovery[:-1]:
            if rec["recovered"] is None:
                rec["recovered"] = "not before the next change"

    def _end_episode(self) -> None:
        self.board.refresh_claims()
        self._check_route()
        self.society.end_of_round(self.episode)
        self._score_recovery()
        founders = [b for b in self.buggles[:self.n_founders] if b.retired is None]
        done = [b.steps for b in founders if b.status == AT_GOAL]
        self.history.append(RoundStats(
            episode=self.episode, epsilon=self.epsilon, ticks=self.tick,
            finished=len(done), buggles=len(founders),
            avg_turns=sum(done) / len(done) if done else None,
            best_turns=min(done) if done else None,
            route_turns=self.route_turns, known=len(self.board.known),
            reach=len(self.route_path), dead_ends=len(self.board.dead_ends),
            false_believed=len(self.board.false_accepted),
            false_caught=self.board.false_caught, members=len(self.living),
            fastest=self.fastest_turns,
            open_questions=len(self.society.open_questions())))
        if self.log:
            self.log.round_end(self)

    def _log_post(self, msg: Message) -> None:
        if self.log:
            self.log.post(self, msg)
