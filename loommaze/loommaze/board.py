"""The shared blackboard, version 3: estimates, facts, trust and a map that can age.

Version 2's board assumed the maze never changes, so any report that
contradicted the record had to be a mistake. Version 3 drops that assumption:

* Every report carries the round it was made in, and older reports count for
  less (the decay).
* A disagreement is not held against its author at once. It waits a short
  window. If several members disagree with the old record at the same place,
  starting at the same time, the board reads it as a changed world: the old
  record there is aged out and nobody's trust falls. If one member disagrees
  with everyone, all over the maze, the board reads it as a faulty sensor and
  that member's trust falls.
* The board keeps its own map of the maze. It starts from a survey of the maze
  as it was on the first day, and changes only on evidence: a trusted report of
  a wall closes a passage, and a report of a move through a passage opens it.

With trust switched off the board is naive, as in version 2: every report
counts in full, every claim is believed at once, and nobody keeps score.
"""

# HOW TO READ THIS FILE
# Reading order that works well:
#   1. `report`: what happens when a member says "I made this move, it cost this".
#   2. `_consensus` and `_defer`: how a report is checked, and why a disagreement
#      waits before anyone's trust falls.
#   3. `review`: run once a round; it tells a changed world from a faulty sensor.
#   4. `_refresh_wall`, `claim_dead_end`, `check_square`: facts about the maze.
#   5. `end_round_regions`: the bookkeeping behind "surprise" (see society.py).
#
# Two terms from reinforcement learning, as in version 2:
#   * Q-value: the team's estimate of the reward still to come after a move. Every
#     turn costs -1, so -40 means "about 40 turns from here to the finish".
#   * TD error ("temporal difference" error): how far a new piece of evidence is
#     from the old estimate. Large TD errors mean the board is being surprised.
from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass, field

from .maze import Cell, Maze

# Settings that shape trust (as in version 2).
#   TRUST_PRIOR: each founder starts as if it had 6 matching reports and 3 clashing
#     ones, so its trust begins at 2/3, the benefit of the doubt.
#   NEWBORN_PRIOR: a member created later starts at 1 and 2, so 1/3.
TRUST_PRIOR = (6, 3)
NEWBORN_PRIOR = (1, 2)
MIN_EVIDENCE = 20             # checked reports needed before announcing a change in trust
CONFIRM_WEIGHT = 0.75         # trusted support needed before a claim counts as fact
LOST, REGAINED = 0.5, 0.6     # thresholds for announcing a change in trust
TRUSTED = 0.6                 # "trusted", for disputes and for surprise
BLOCKED = "blocked"           # what a member reports when a wall stops it
REGION = 5                    # surprise is watched in regions of 5 by 5 squares


# A Message is one post on the notice board, such as "Ada set a record". Version 3
# adds kinds for births, retirements, questions and the interpretations of
# disagreement; the log turns each into a sentence.
@dataclass(frozen=True)
class Message:
    episode: int
    tick: int
    author: str          # a member's name, or "team"
    kind: str
    turns: int = 0       # a number that goes with the message, if any
    detail: str = ""     # extra words for the log

    # The one-line version shown in the notice-board panel.
    def short(self) -> str:
        who = self.author
        text = {
            "FIRST_FINISH": f"{who} finished first, {self.turns} turns",
            "RECORD_RUN": f"{who} record trip, {self.turns} turns",
            "ROUTE_LEARNED": f"route learned, {self.turns} turns",
            "ROUTE_IMPROVED": f"route improved, {self.turns} turns",
            "ROUTE_OPTIMAL": f"route is fastest possible, {self.turns}",
            "TRUST_LOST": f"team stopped trusting {who} ({self.turns}%)",
            "TRUST_REGAINED": f"team trusts {who} again ({self.turns}%)",
            "FALSE_CLAIM": f"{who}'s false dead end caught",
            "CHANGED_WORLD": f"changed world at {self.detail.split('|')[0]}",
            "WALL_FACT": f"wall adopted at {self.detail.split('|')[0]}",
            "WALL_WITHDRAWN": f"wall withdrawn at {self.detail.split('|')[0]}",
            "BORN": f"born: {who} ({self.detail.split('|')[0]})",
            "RETIRED": f"retired: {who}",
            "PROBATION_ENDED": f"{who}'s word now counts",
            "QUESTION_OPEN": f"question {self.turns} open ({self.detail.split('|')[0]})",
            "QUESTION_CLOSED": f"question {self.turns} closed",
            "SEASON": "the maze changed (members not told)",
            "STOPPED": "stopped by a person (Article 1)",
        }.get(self.kind, self.kind.lower())
        return f"r{self.episode} t{self.tick} {text}"


# A disagreement waiting for its window to pass before it is judged.
@dataclass
class Pending:
    author: str
    round: int
    key: tuple
    place: object                  # a square, or a passage for wall reports
    claim: object
    before: object = None          # what this member itself said here before, if anything


# One decision about clustered or scattered disagreement, kept for the log.
@dataclass
class Interpretation:
    round: int
    kind: str                      # "changed world" or "faulty sensor"
    place: object = None
    authors: tuple = ()
    old: object = None
    new: object = None
    count: int = 0                 # disagreements behind the decision
    places: int = 0                # how many places they were spread over
    because: str = ""


# Per-region bookkeeping for surprise: this round's TD errors and a slow baseline.
@dataclass
class RegionStats:
    errors: list = field(default_factory=list)   # TD errors this round
    baseline: float | None = None                # usual variance of TD errors
    last_var: float = 0.0
    mean_before: float | None = None             # mean estimate at the start of the round
    mean_after: float = 0.0
    last_round: int = -1                         # the last round with enough reports
    last_n: int = 0                              # how many reports that round


class QBoard:
    def __init__(self, maze: Maze, alpha: float, gamma: float, trust: bool = True,
                 history: int = 5000, decay: float = 0.95, window: int = 2,
                 cluster_min: int = 2, changed_world: bool = True):
        self.maze = maze
        self.alpha, self.gamma = alpha, gamma
        self.trust_on = trust
        self.decay = decay                 # each round, an old report counts this much less
        self.window = window               # rounds a disagreement waits before it is judged
        self.cluster_min = cluster_min     # members needed for a clustered disagreement
        self.changed_world_on = changed_world
        # Powers of the decay, worked out once: _pow[age] = decay ** age.
        self._pow = [decay ** k for k in range(2000)]
        self.q: dict[tuple[Cell, Cell], float] = {}   # missing entries are 0: optimistic
        self.known: set[Cell] = set()
        self.updates = 0
        self.reports = 0
        # For each move, each member's latest account of it and the round it was made:
        # votes[(s, a)][name] = (claim, round). One entry per member, so repeating a
        # report cannot add votes.
        self.votes: dict[tuple[Cell, Cell], dict[str, tuple[object, int]]] = {}
        self.record: dict[str, list[int]] = {}       # name -> [agree, disagree]
        self.priors: dict[str, tuple[int, int]] = {}  # name -> its starting record
        self.silent: set[str] = set()     # members whose word counts for nothing (probation)
        self._wcache: dict[str, float] = {}
        self.waiting: dict[str, int] = {}   # disagreements each member has waiting
        self.confirmations: dict[str, int] = {}   # times others agreed with a newborn
        self.on_confirm = None
        self.lineage: dict[str, str] = {}         # newborn -> the founder it descends from
        self.independent = True                   # checks come only from other lines
        self.dispute_trust = TRUSTED              # both sides of a dispute need this trust
        self.distrusted: set[str] = set()
        self.pending: list[Pending] = []
        self.interpretations: list[Interpretation] = []
        self.judged_disagreements = 0
        self.excused_disagreements = 0
        # Contradictions between members, collected for society.py to consider.
        self.contradictions: list[tuple] = []
        # Facts: dead-end claims (as in version 2) and walls.
        self.claims: dict[Cell, set[str]] = {}
        self.dead_ends: set[Cell] = set()
        self.false_caught = 0
        self.false_accepted: set[Cell] = set()
        self.false_facts_total = 0            # every false fact ever adopted, kept for scoring
        self.false_changes = 0                # changed worlds read where nothing changed
        self.false_rulings = 0                # disputes settled for a wrong account
        # The board's map: the survey of day one, minus walls it believes in, plus
        # passages it has seen used that the survey did not have.
        self._survey = set(maze._open)
        self.closed: set[frozenset] = set()
        self.extra_open: set[frozenset] = set()
        self._nbrs: dict[Cell, list[Cell]] = {}       # cache of the map, per square
        self.changed_cells: dict[Cell, int] = {}      # squares where the map changed, and when
        # Silence and surprise bookkeeping.
        self.report_rounds: dict[Cell, deque] = {}    # rounds in which a square was reported on
        self.last_report: dict[Cell, int] = {}        # any report at all
        self.last_routine: dict[Cell, int] = {}       # reports from ordinary work
        self.regions: dict[tuple[int, int], RegionStats] = {}
        self.messages: deque[Message] = deque(maxlen=history)
        self.on_post = None
        self.clock = lambda: (0, 0)                   # (round, tick), set by the simulation
        # `guard` asks the constitution before a fact is adopted or withdrawn. The
        # society replaces it; on its own the board allows everything.
        self.guard = lambda kind, actor, explanation, motive=6: True

    # ---- trust -------------------------------------------------------
    # Trust: the share of a member's checked reports that matched, with its starting
    # record (prior) added in. A member on probation still has a trust number, but
    # `weight` makes its word count for nothing.
    def trust(self, author: str) -> float:
        if not self.trust_on:
            return 1.0
        a, d = self.record.get(author, (0, 0))
        pa, pd = self.priors.get(author, TRUST_PRIOR)
        return (a + pa) / (a + d + pa + pd)

    # How much one report counts. Squaring makes doubt bite; probation makes it zero.
    # Weights are asked for very often, so each is worked out once and kept in
    # `_wcache` until that member's record changes.
    #
    # While a member has disagreements waiting to be judged, its word counts as if
    # they were disagreements (its record itself is not touched). Without this, a
    # faulty member would gain weight from its agreements while its disagreements
    # waited. If the board later reads the disagreements as a changed world, they
    # are dropped and the member's word counts in full again.
    def weight(self, author: str) -> float:
        w = self._wcache.get(author)
        if w is None:
            if author in self.silent:
                w = 0.0
            elif not self.trust_on:
                w = 1.0
            else:
                a, d = self.record.get(author, (0, 0))
                pa, pd = self.priors.get(author, TRUST_PRIOR)
                d += self.waiting.get(author, 0)
                w = ((a + pa) / (a + d + pa + pd)) ** 2
            self._wcache[author] = w
        return w

    # Put a member on probation (its word counts for nothing) or take it off.
    def set_probation(self, author: str, on: bool) -> None:
        if on:
            self.silent.add(author)
        else:
            self.silent.discard(author)
        self._wcache.pop(author, None)

    # Give a member its starting record (TRUST_PRIOR or NEWBORN_PRIOR).
    def set_prior(self, author: str, prior: tuple[int, int]) -> None:
        self.priors[author] = prior
        self._wcache.pop(author, None)

    def agreement(self, author: str) -> tuple[int, int]:
        a, d = self.record.get(author, (0, 0))
        return a, a + d

    # Record one judgment of a member's report and announce threshold crossings.
    def _judge(self, author: str, agreed: bool) -> None:
        if not self.trust_on:
            return
        rec = self.record.setdefault(author, [0, 0])
        rec[0 if agreed else 1] += 1
        self._wcache.pop(author, None)
        if not agreed:
            self.judged_disagreements += 1
        agree, total = rec[0], rec[0] + rec[1]
        if total < MIN_EVIDENCE:
            return
        t = self.trust(author)
        if t < LOST and author not in self.distrusted:
            self.distrusted.add(author)
            self._post(author, "TRUST_LOST", round(t * 100), f"{agree} of {total}")
        elif t > REGAINED and author in self.distrusted:
            self.distrusted.discard(author)
            self._post(author, "TRUST_REGAINED", round(t * 100), f"{agree} of {total}")

    # ---- the board's map ---------------------------------------------------
    # Is the passage between a and b open, as far as the board knows?
    def believes_open(self, a: Cell, b: Cell) -> bool:
        p = frozenset((a, b))
        return (p in self._survey and p not in self.closed) or p in self.extra_open

    # The squares the board believes can be reached from s in one move.
    def map_neighbors(self, s: Cell) -> list[Cell]:
        got = self._nbrs.get(s)
        if got is None:
            got = [n for n in self.maze._adjacent(s) if self.believes_open(s, n)]
            self._nbrs[s] = got
        return got

    def _map_changed(self, a: Cell, b: Cell) -> None:
        self._nbrs.pop(a, None)
        self._nbrs.pop(b, None)
        now = self.clock()[0]
        self.changed_cells[a] = self.changed_cells[b] = now

    # ---- estimates -----------------------------------------------------
    def Q(self, s: Cell, a: Cell) -> float:
        return self.q.get((s, a), 0.0)

    # The moves the board considers from s: its map, minus believed dead ends
    # (unless that is all there is).
    def moves(self, s: Cell) -> list[Cell]:
        nbrs = self.map_neighbors(s)
        if not self.dead_ends:
            return nbrs
        keep = [a for a in nbrs if a not in self.dead_ends or a == self.maze.goal]
        return keep or nbrs

    def value(self, s: Cell) -> float:
        if s == self.maze.goal:
            return 0.0
        moves = self.moves(s)
        return max((self.Q(s, a) for a in moves), default=-1000.0)

    # THE CORE OF LOOM, version 3. One member reports one move.
    #   s, a    = the square it moved from and the square it moved to (or tried to)
    #   claim   = (reward, finished?) for a move it made, or BLOCKED for a wall
    #   counts  = False while the member is on probation: the report is recorded
    #             and checked, but moves nothing
    # Returns the TD error of the update (0 if nothing was learned).
    def report(self, author: str, s: Cell, a: Cell, claim, counts: bool = True) -> float:
        now = self.clock()[0]
        self.reports += 1
        self.last_report[s] = now
        key = (s, a)
        box = self.votes.setdefault(key, {})
        # Step 1, CHECK the report against everyone else's latest account of this move.
        consensus, backing = self._consensus(box, author, now)
        if consensus is not None:
            if claim == consensus:
                self._judge(author, True)
            elif self.trust_on:
                self._defer(author, key, claim, now, box.get(author))
            self._look_for_contradiction(author, key, claim, box, now)
        # A counting member who says the same as a newborn on probation confirms it,
        # unless it is the member the newborn was built from, or another newborn built
        # from that same member: a copy agreeing with its original checks nothing.
        if self.silent and author not in self.silent:
            mine = self.lineage.get(author, author)
            for who, (c, _r) in box.items():
                if (who in self.silent and c == claim
                        and (not self.independent or self.lineage.get(who, who) != mine)):
                    self.confirmations[who] = self.confirmations.get(who, 0) + 1
                    if self.on_confirm:
                        self.on_confirm(who)
        # Step 2, REMEMBER this account, with its round, unaltered.
        box[author] = (claim, now)

        if claim == BLOCKED:
            self._refresh_wall(s, a)
            return 0.0
        # A report of a move proves the passage is open, whatever the map said.
        if not self.believes_open(s, a) and (counts or not self.trust_on):
            self._open_passage(s, a, author)
        if not counts:
            return 0.0                    # recorded and checked, but it moves nothing
        reward, terminal = claim
        # When trusted members have already seen this move, learn from what they saw;
        # a report that contradicts them is set aside until the board decides
        # whether the world changed.
        if (self.trust_on and consensus is not None and consensus != BLOCKED
                and backing >= CONFIRM_WEIGHT and claim != consensus):
            reward, terminal = consensus
            step = self.alpha
        else:
            step = self.alpha * self.weight(author)
        # Step 3, LEARN: the Q-learning update (Watkins and Dayan, 1992).
        future = 0.0 if terminal else self.value(a)
        old = self.Q(s, a)
        td = reward + self.gamma * future - old
        self.q[key] = old + step * td
        self.known.add(s)
        self.updates += 1
        # Surprise is measured on what trusted members report.
        if self.trust(author) >= TRUSTED and step > 0:
            self._region(s).errors.append(td)
        return td

    # The account of a move with the most trusted support, leaving one member out.
    # Each vote counts by its author's weight times the decay for its age.
    #
    # With `independent` on (it goes with probation), members of the same line of
    # copies as the one being checked are left out as well: a copy agreeing with its
    # original is not a check.
    def _consensus(self, box: dict, exclude: str, now: int):
        tally: dict = {}
        pw = self._pow
        line = self.lineage.get(exclude, exclude) if self.independent else None
        for who, (claim, r) in box.items():
            if who != exclude and (line is None or self.lineage.get(who, who) != line):
                w = self.weight(who)
                if w:
                    age = now - r
                    tally[claim] = tally.get(claim, 0.0) + w * (pw[age] if age < 2000 else 0.0)
        if not tally:
            return None, 0.0
        best = max(tally, key=tally.get)
        return best, tally[best]

    # How much support a group of members gives, from {name: weight}. With
    # `independent` on, each line of copies counts once, at its strongest member's
    # weight, so making copies of a member cannot add support.
    def support(self, weights: dict) -> float:
        if not self.independent or not self.lineage:
            return sum(weights.values())
        best: dict = {}
        for who, w in weights.items():
            line = self.lineage.get(who, who)
            if w > best.get(line, 0.0):
                best[line] = w
        return sum(best.values())

    def _lines(self, names) -> set:
        if not self.independent:
            return set(names)
        return {self.lineage.get(n, n) for n in names}

    # The place a disagreement is about: the square entered for a cost, the passage
    # for a wall. Disagreements about the same place may be a changed world.
    @staticmethod
    def place(key, claim):
        return frozenset(key) if claim == BLOCKED else key[1]

    def _defer(self, author: str, key, claim, now: int, before=None) -> None:
        if not self.changed_world_on:
            self._judge(author, False)        # version 2 behaviour: judged at once
            return
        old = before[0] if before and before[1] < now else None
        self.pending.append(Pending(author, now, key, self.place(key, claim), claim, old))
        self.waiting[author] = self.waiting.get(author, 0) + 1
        self._wcache.pop(author, None)

    # Two trusted members, both counting, who recently said different things about
    # the same move. society.py decides whether this opens a question.
    def _look_for_contradiction(self, author, key, claim, box, now) -> None:
        bar = self.dispute_trust
        if not self.trust_on or author in self.silent or self.trust(author) < bar:
            return
        for who, (other, r) in box.items():
            if (who != author and other != claim and now - r <= self.window
                    and who not in self.silent and self.trust(who) >= bar):
                self.contradictions.append((now, key, author, claim, who, other))
                return

    # ---- telling a changed world from a faulty sensor ------------------------
    # Run once a round, at its end. First look for clustered disagreement (a changed
    # world); then judge the disagreements whose window has passed (faulty sensors).
    def review(self, now: int) -> list[Interpretation]:
        found: list[Interpretation] = []
        if not self.trust_on or not self.changed_world_on:
            return found
        by_place: dict = {}
        for p in self.pending:
            by_place.setdefault(p.place, []).append(p)
        excused: set[int] = set()
        for place, items in by_place.items():
            # The new account most members gave at this place.
            claims: dict = {}
            for p in items:
                if self.weight(p.author) > 0:
                    claims.setdefault(p.claim, set()).add(p.author)
            if not claims:
                continue
            new = max(claims, key=lambda c: (len(claims[c]), str(c)))
            authors = claims[new]
            # Several members, and together trusted enough to make a fact.
            if (len(self._lines(authors)) < self.cluster_min
                    or self.support({a: self.weight(a) for a in authors}) < CONFIRM_WEIGHT):
                continue
            onset = min(p.round for p in items if p.claim == new)
            # Since the disagreement began, does the new account have more support
            # than everything else said at this place?
            keys = {p.key for p in items}
            if new == BLOCKED:
                a, b = tuple(place)
                keys |= {(a, b), (b, a)}
            new_side: dict = {}
            old_side: dict = {}
            old_claims: dict = {}
            for k in keys:
                for who, (c, r) in self.votes.get(k, {}).items():
                    if self._same_side(c, new):
                        if r >= onset:
                            new_side[who] = self.weight(who)
                    else:
                        old_claims[c] = old_claims.get(c, 0) + 1
                        if r >= onset:
                            old_side[who] = self.weight(who)
            if self.support(new_side) <= self.support(old_side):
                continue
            # The old record must have been an established one, reported by several
            # members. A record made by one member is simply corrected.
            # A member that now reports the change may itself have helped make the old
            # record: its earlier report was replaced by its new one, so it is counted
            # from what it said before.
            old_authors = {who for k in keys for who, (c, r) in self.votes.get(k, {}).items()
                           if not self._same_side(c, new) and r < onset}
            old_authors |= {p.author for p in items
                            if p.before is not None and not self._same_side(p.before, new)}
            for p in items:
                if p.before is not None and not self._same_side(p.before, new):
                    old_claims[p.before] = old_claims.get(p.before, 0) + 1
            if len(self._lines(old_authors)) < self.cluster_min:
                continue
            # A changed world. Age out the old record here, and excuse the members
            # who reported the change.
            old = max(old_claims, key=old_claims.get) if old_claims else None
            for k in keys:
                box = self.votes.get(k, {})
                for who in [w for w, (c, r) in box.items()
                            if not self._same_side(c, new) and r < onset]:
                    del box[who]
            for p in items:
                if self._same_side(p.claim, new):
                    excused.add(id(p))
            if new == BLOCKED:
                self._refresh_wall(*tuple(place))
            # Scoring only (the board never uses it): was the new account true?
            if not self._true(keys, new):
                self.false_facts_total += 1
                self.false_changes += 1
            interp = Interpretation(now, "changed world", place, tuple(sorted(authors)),
                                    old, new, count=sum(1 for p in items if id(p) in excused),
                                    because=f"{len(authors)} members disagreed with the old "
                                            f"record here, starting in round {onset}")
            self.interpretations.append(interp)
            found.append(interp)
            self._post("team", "CHANGED_WORLD", len(authors),
                       f"{self.where(place)}|{','.join(sorted(authors))}")
        # Judge the disagreements whose window has passed and that were not excused.
        keep, faulty = [], {}
        for p in self.pending:
            if id(p) in excused or now - p.round >= self.window:
                self.waiting[p.author] -= 1
                self._wcache.pop(p.author, None)
            if id(p) in excused:
                self.excused_disagreements += 1
            elif now - p.round >= self.window:
                # Judge it against the record as it stands now. If the others have
                # since come round to the same account, it was the record that was
                # wrong, and the report counts as agreeing.
                consensus, _ = self._consensus(self.votes.get(p.key, {}), p.author, now)
                if consensus == p.claim:
                    self._judge(p.author, True)
                    continue
                self._judge(p.author, False)
                faulty.setdefault(p.author, []).append(p)
            else:
                keep.append(p)
        self.pending = keep
        for author, items in faulty.items():
            places = {p.place for p in items}
            interp = Interpretation(now, "faulty sensor", None, (author,),
                                    count=len(items), places=len(places),
                                    because="nobody else reported the same at those places")
            self.interpretations.append(interp)
            found.append(interp)
        return found

    # For scoring only: is `claim` what the real maze would say about these moves?
    def _true(self, keys, claim) -> bool:
        m = self.maze
        for s, a in keys:
            truth = (BLOCKED if not m.passable(s, a)
                     else (-m.turns_to_enter(a), a == m.goal))
            if truth != claim:
                return False
        return True

    # A wall report and a move report are on different sides; two move reports are on
    # the same side only if they are equal.
    @staticmethod
    def _same_side(a, b) -> bool:
        return a == b

    # ---- facts: walls ---------------------------------------------------------
    # Weigh the reports about one passage: walls on one side, moves through it on the
    # other. Close it on the board's map when trusted support for a wall is enough,
    # and open it again when the moves outweigh the wall.
    def _refresh_wall(self, a: Cell, b: Cell) -> None:
        now = self.clock()[0]
        walls: dict = {}
        moves: dict = {}
        for k in ((a, b), (b, a)):
            for who, (c, r) in self.votes.get(k, {}).items():
                age = now - r
                w = self.weight(who) * (self._pow[age] if age < 2000 else 0.0)
                side = walls if c == BLOCKED else moves
                side[who] = max(side.get(who, 0.0), w)
        wall, through = self.support(walls), self.support(moves)
        backers = list(walls)
        p = frozenset((a, b))
        closed = p in self.closed or (p not in self._survey and p not in self.extra_open)
        believe_wall = (wall > 0 and not self.trust_on) or (wall >= CONFIRM_WEIGHT and wall > through)
        if believe_wall and not closed:
            if not self.guard("adopt_fact", "", f"a wall between {self.where_cell(a)} and "
                              f"{self.where_cell(b)}, reported by "
                              f"{', '.join(sorted(set(backers)))}"):
                return
            self.closed.add(p)
            self.extra_open.discard(p)
            self._map_changed(a, b)
            if self.maze.passable(a, b):
                self.false_facts_total += 1
            self._post("team", "WALL_FACT", len(set(backers)),
                       f"{self.where(p)}|{','.join(sorted(set(backers)))}")

    # A move through a passage the board believed closed (or never knew): open it.
    def _open_passage(self, a: Cell, b: Cell, author: str) -> None:
        p = frozenset((a, b))
        if not self.guard("withdraw_fact" if p in self.closed else "adopt_fact", author,
                          f"{author} moved between {self.where_cell(a)} and "
                          f"{self.where_cell(b)}, so the passage is open"):
            return
        was_wall = p in self.closed
        self.closed.discard(p)
        if p not in self._survey:
            self.extra_open.add(p)
        self._map_changed(a, b)
        if was_wall:
            self._post(author, "WALL_WITHDRAWN", 1, f"{self.where(p)}|{author}")

    # ---- facts: dead ends (as in version 2) ----------------------------------
    def claim_dead_end(self, author: str, c: Cell) -> None:
        if c in (self.maze.start, self.maze.goal):
            return
        backers = self.claims.setdefault(c, set())
        if author in backers:
            return
        backers.add(author)
        self._refresh(c)

    # A trusted member standing on a claimed square counts the ways out. If the claim
    # is wrong, it is removed, and its backers lose trust, unless the board's map
    # changed at that square since: then the claim may have been true when made,
    # and nobody is blamed.
    def check_square(self, viewer: str, c: Cell) -> None:
        if c not in self.claims:
            return
        if self.trust_on and (self.trust(viewer) < REGAINED or viewer in self.silent):
            return
        exits = len(self.maze.neighbors(c))
        true_dead_end = exits == 1 and c not in (self.maze.start, self.maze.goal)
        backers = [b for b in self.claims[c] if b != viewer]
        if true_dead_end:
            for b in backers:
                self._judge(b, True)
            return
        was_fact = c in self.dead_ends
        if was_fact and not self.guard("withdraw_fact", viewer,
                                       f"{viewer} stood on {self.where_cell(c)} and found "
                                       f"{exits} ways out"):
            return
        del self.claims[c]
        self.dead_ends.discard(c)
        self.false_accepted.discard(c)
        self.false_caught += 1
        if c not in self.changed_cells:
            for b in backers:
                self._judge(b, False)
                self._judge(b, False)        # a false fact is a worse error than a bad number
        if was_fact:
            for b in backers:
                self._post(b, "FALSE_CLAIM", 1, f"{self.where_cell(c)}|{viewer}")

    def _refresh(self, c: Cell) -> None:
        backers = self.claims.get(c, ())
        backing = self.support({b: self.weight(b) for b in backers})
        if (backing >= CONFIRM_WEIGHT and self.trust_on) or (not self.trust_on and backers):
            if c not in self.dead_ends:
                if not self.guard("adopt_fact", "", f"a dead end at {self.where_cell(c)}, "
                                  f"claimed by {', '.join(sorted(backers))}"):
                    return
                self.dead_ends.add(c)
                if len(self.maze.neighbors(c)) > 1:
                    self.false_accepted.add(c)
                    self.false_facts_total += 1
        elif c in self.dead_ends:
            if not self.guard("withdraw_fact", "", f"the dead end at {self.where_cell(c)}: "
                              f"its backers are no longer trusted enough"):
                return
            self.dead_ends.discard(c)
            self.false_accepted.discard(c)

    def refresh_claims(self) -> None:
        for c in list(self.claims):
            self._refresh(c)

    # ---- silence and surprise bookkeeping --------------------------------------
    # The simulation calls this for reports made during ordinary work (not by a
    # newborn on a mission), so that silence measures the team's routine.
    def note_routine(self, c: Cell, now: int) -> None:
        rounds = self.report_rounds.get(c)
        if not rounds or rounds[-1] != now:
            self.last_routine[c] = now
            if rounds is None:
                rounds = self.report_rounds[c] = deque(maxlen=12)
            rounds.append(now)

    def _region(self, c: Cell) -> RegionStats:
        k = (c[0] // REGION, c[1] // REGION)
        st = self.regions.get(k)
        if st is None:
            st = self.regions[k] = RegionStats()
        return st

    # The mean estimate of every move that starts in each region.
    def region_means(self) -> dict:
        sums: dict = {}
        for (s, _a), v in self.q.items():
            k = (s[0] // REGION, s[1] // REGION)
            t = sums.setdefault(k, [0.0, 0])
            t[0] += v
            t[1] += 1
        return {k: t[0] / t[1] for k, t in sums.items()}

    # At the end of a round, work out each region's variance of TD errors and how far
    # its mean estimate moved. Returns {region: (variance, baseline, moved)}.
    def end_round_regions(self, min_samples: int = 6) -> dict:
        means = self.region_means()
        out = {}
        for k, st in self.regions.items():
            st.mean_after = means.get(k, 0.0)
            n = len(st.errors)
            if n >= min_samples:
                mu = sum(st.errors) / n
                st.last_var = sum((e - mu) ** 2 for e in st.errors) / n
                moved = abs(st.mean_after - (st.mean_before if st.mean_before is not None
                                             else st.mean_after))
                out[k] = (st.last_var, st.baseline, moved, n)
            st.errors = []
            st.mean_before = st.mean_after
        return out

    # ---- what the team has learned -----------------------------------
    # Follow the best tried move from the start, on the board's own map. The cost is
    # worked out on the real maze, and is None if the route stops short or would walk
    # through a wall the board does not know about.
    def learned_route(self, mud_delay: int | None = None) -> tuple[list[Cell], int | None]:
        m = self.maze
        path, seen, c = [m.start], {m.start}, m.start
        while c != m.goal:
            tried = [a for a in self.moves(c) if (c, a) in self.q]
            if not tried:
                return path, None
            nxt = max(tried, key=lambda a: (self.q[(c, a)], -a[1], -a[0]))
            if nxt in seen:
                return path, None
            path.append(nxt)
            seen.add(nxt)
            c = nxt
        if not all(m.passable(x, y) for x, y in zip(path, path[1:])):
            return path, None
        turns = sum(m.turns_to_enter(c) for c in path[1:])
        return path, turns

    # Pick the move with the best Q-value among `moves`, breaking ties at random.
    def greedy(self, s: Cell, rng: random.Random, moves: list[Cell] | None = None) -> Cell:
        moves = moves if moves is not None else self.moves(s)
        best = max(self.Q(s, a) for a in moves)
        return rng.choice([a for a in moves if self.Q(s, a) == best])

    # ---- words ----------------------------------------------------------------
    # Squares are written (column, row), counting from 0 at the top-left corner.
    @staticmethod
    def where_cell(c: Cell) -> str:
        return f"({c[0]},{c[1]})"

    @classmethod
    def where(cls, place) -> str:
        if isinstance(place, frozenset):
            a, b = sorted(place)
            return f"{cls.where_cell(a)}-{cls.where_cell(b)}"
        return cls.where_cell(place)

    # ---- message feed --------------------------------------------------
    def _post(self, author: str, kind: str, turns: int = 0, detail: str = "") -> None:
        e, t = self.clock()
        self.post(Message(e, t, author, kind, turns, detail))

    def post(self, msg: Message) -> None:
        self.messages.append(msg)
        if self.on_post:
            self.on_post(msg)

    def recent(self, n: int = 6) -> list[Message]:
        return list(self.messages)[-n:]
