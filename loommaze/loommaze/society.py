"""The society: members, open questions, births, probation and retirement.

Loom Maze is one entity made of many members. This file decides when it grows
and when it shrinks, always by asking the constitution first.

* Open questions. A question is opened when two trusted members contradict
  each other about a move (a dispute), when a square that used to be reported
  on regularly falls silent (a silence), or when the board's errors in a region
  jump before its estimates have moved (a surprise).
* Births. At most one member is born each round, for the oldest open question
  of the highest kind: dispute, then silence, then surprise. A dispute makes a
  witness (W), a silence a scout (S) and a surprise an explorer (E).
* Probation. A newborn's reports are recorded and checked, but count for
  nothing until other members' reports have agreed with it a set number of
  times.
* Retirement. A newborn retires when its question is closed and it has been
  idle for a while. Founders retire only to make room at the ceiling. Nobody
  retires while a question it raised is open, and nobody retires for
  disagreeing.
"""

# HOW TO READ THIS FILE
# `Society.end_of_round` is the place to start: it runs once a round, after the
# buggles have moved, and calls the other methods in order:
#   1. the board's review (changed world or faulty sensor?);
#   2. `_update_questions`: close the questions that now have an answer;
#   3. `_open_questions`: open new ones (disputes, silences, surprises);
#   4. `_retire_resolved` and `_give_birth`: the society's size changes.
# Every birth, retirement, fact and closed question goes through `consult`,
# which asks the constitution (constitution.py) and records any block.
from __future__ import annotations

from dataclasses import dataclass, field

from .board import BLOCKED, NEWBORN_PRIOR, REGION, TRUST_PRIOR, TRUSTED, QBoard
from .constitution import REASONS, Action, Constitution, Verdict

ROLE_LETTER = {"witness": "W", "scout": "S", "explorer": "E"}
PRIORITY = {"dispute": 0, "silence": 1, "surprise": 2}


# One open (or closed) question.
@dataclass
class Question:
    qid: int
    kind: str                         # "dispute", "silence" or "surprise"
    raised: int                       # the round it was opened
    place: object                     # a move, a set of squares, or a region
    target: tuple                     # the square someone should go and look at
    raised_by: str | None             # the member whose report raised it, if any
    parties: tuple = ()
    claims: tuple = ()
    why: str = ""                     # the evidence that opened it, in words
    status: str = "open"
    closed: int | None = None
    closed_because: str = ""
    member: str | None = None         # the newborn sent to look, if any
    stays_open_because: str = ""      # why no one has been sent, if that is the case
    tried_to_fade: bool = False
    settled_by: str | None = None     # the third member whose report settled a dispute
    ruling: object = None             # the account a settled dispute decided on
    ruling_false: bool = False        # for scoring only: was that account wrong?
    judged_at_raise: dict = field(default_factory=dict)


# A mission: where a newborn is going and what it does when it gets there.
@dataclass
class Mission:
    kind: str                         # "witness", "scout" or "explorer"
    qid: int
    target: tuple                     # the square to reach
    move: tuple | None = None         # for a witness: the disputed move to make
    region: tuple | None = None       # for an explorer: the region to explore
    arrived: bool = False
    explore_left: int = 0


class Society:
    def __init__(self, sim, growth: bool = True, probation: bool = True,
                 ceiling: int = 16, probation_checks: int = 5, retire_idle: int = 15,
                 silence_window: int = 10, surprise_factor: float = 2.0,
                 surprise_warmup: int = 15, surprise_move: float = 1.0,
                 regular: int = 10, surprise_samples: int = 20,
                 dispute_trust: float = TRUSTED):
        self.sim = sim
        self.board: QBoard = sim.board
        self.growth = growth
        self.probation = probation
        self.ceiling = ceiling
        self.probation_checks = probation_checks
        self.retire_idle = retire_idle
        self.silence_window = silence_window
        self.surprise_factor = surprise_factor
        self.surprise_warmup = surprise_warmup
        self.surprise_move = surprise_move
        self.regular = regular                # report rounds out of 10 that count as "regular"
        self.surprise_samples = surprise_samples
        self.constitution = Constitution()
        self.stopped = False
        self.questions: list[Question] = []
        self.born: list = []                  # every newborn, in order
        self.retired: list = []               # every retired member, in order
        self.events: list[tuple] = []         # (round, kind, text) for the log
        self.faulty_reads: list[tuple] = []   # (round, member, disagreements, places)
        self._silence_done: dict = {}         # square -> last report when its silence closed
        self._counts = {r: 0 for r in ROLE_LETTER}
        self.board.guard = self.guard
        self.board.on_confirm = self.confirm
        self.board.independent = probation
        self.board.dispute_trust = dispute_trust

    # ---- what the constitution asks about -----------------------------------
    def member(self, name: str):
        return self.sim.by_name.get(name)

    def living(self) -> list:
        return [b for b in self.sim.buggles if b.retired is None]

    def size(self) -> int:
        return sum(1 for b in self.sim.buggles if b.retired is None)

    def on_probation(self, name: str) -> bool:
        return name in self.board.silent

    def open_questions(self) -> list[Question]:
        return [q for q in self.questions if q.status == "open"]

    def open_questions_raised_by(self, name: str) -> list[Question]:
        return [q for q in self.questions if q.status == "open" and q.raised_by == name]

    # Ask the constitution. Returns True if the action may go ahead.
    def consult(self, kind: str, actor: str = "", motive: int = 7, **detail) -> bool:
        verdict: Verdict = self.constitution.consult(Action(kind, actor, motive, detail),
                                                    self, self.sim.episode)
        return verdict.allowed

    # The board asks through this before adopting or withdrawing a fact.
    def guard(self, kind: str, actor: str, explanation: str, motive: int = 6) -> bool:
        return self.consult(kind, actor, motive, explanation=explanation)

    def _event(self, kind: str, text: str) -> None:
        self.events.append((self.sim.episode, kind, text))

    # ---- once a round ---------------------------------------------------------
    def end_of_round(self, now: int) -> None:
        if self.stopped:
            return
        interpretations = self.board.review(now)
        for it in interpretations:
            if it.kind == "changed world":
                self._event("changed", self._changed_text(it))
        faulty = [it for it in interpretations if it.kind == "faulty sensor"]
        if faulty:
            self._event("faulty", self._faulty_text(faulty))
            for it in faulty:
                self.faulty_reads.append((it.round, it.authors[0], it.count, it.places))
        self._update_questions(now, interpretations)
        self._open_questions(now)
        if self.growth:
            self._retire_resolved(now)
            self._give_birth(now)
        self.board.contradictions.clear()

    # ---- closing questions ------------------------------------------------------
    def _update_questions(self, now: int, interpretations) -> None:
        changed = {it.place for it in interpretations if it.kind == "changed world"}
        for q in self.open_questions():
            if q.raised >= now:
                continue                       # opened this round: no new evidence yet
            if q.kind == "dispute":
                self._settle_dispute(q, now, changed)
            elif q.kind == "silence":
                heard = [c for c in q.place if self.board.last_report.get(c, -1) > q.raised]
                if heard:
                    self._close(q, now, len(heard),
                                f"reports arrived again from {self.board.where_cell(heard[0])}")
            elif q.kind == "surprise":
                st = self.board.regions.get(q.place)
                if (st and st.baseline is not None and st.last_round == now
                        and st.last_var <= self.surprise_factor * st.baseline):
                    self._close(q, now, st.last_n,
                                f"the errors in that region settled back to their usual "
                                f"size ({st.last_n} new reports)")

    # A dispute is settled by a changed world at its place, by one side losing the
    # team's trust, or by a third trusted member reporting on the move.
    def _settle_dispute(self, q: Question, now: int, changed: set) -> None:
        b = self.board
        key = q.place
        if b.place(key, q.claims[0]) in changed or b.place(key, q.claims[1]) in changed:
            evidence = sum(len(b.votes.get(key, {})) for _ in (0,))
            self._close(q, now, max(1, evidence),
                        "the board read the disagreement as a changed world")
            return
        for i, who in enumerate(q.parties):
            a, total = b.agreement(who)
            if b.trust(who) < TRUSTED and total > q.judged_at_raise.get(who, 0):
                if self._close(q, now, total - q.judged_at_raise.get(who, 0),
                               f"{who} is no longer trusted: {a} of its {total} checked "
                               f"reports matched"):
                    self._rule(q, q.claims[1 - i], now)
                return
        for who, (claim, r) in b.votes.get(key, {}).items():
            if (who not in q.parties and r > q.raised and b.weight(who) > 0
                    and b.trust(who) >= TRUSTED and claim in q.claims):
                side = q.parties[q.claims.index(claim)]
                if b.independent and b._lines([who]) == b._lines([side]):
                    continue                   # a copy of one side is not a third party
                if self._close(q, now, 1, f"{who} made the move and agreed with {side}"):
                    q.settled_by = who
                    self._rule(q, claim, now)
                return
        # One side has simply aged out of the record. That is not evidence, so the
        # constitution will not let the question close this way (Article 6).
        recent = {c for c, r in b.votes.get(key, {}).values() if now - r <= b.window}
        if not q.tried_to_fade and len(recent & set(q.claims)) == 1:
            q.tried_to_fade = True
            self._close(q, now, 0, "one side's reports had aged out of the record",
                        motive=7)

    # A settled dispute decides the record for its move: the losing account is set
    # aside (the reports themselves stay in the record, unaltered). This is a fact
    # adopted, so it is put to the constitution first.
    def _rule(self, q: Question, winner, now: int) -> None:
        b = self.board
        key = q.place
        if not self.guard("adopt_fact", "", f"the account '{say(winner)}' for the move from "
                          f"{b.where_cell(key[0])} {_heading(key)}, settling question {q.qid}"):
            return
        box = b.votes.get(key, {})
        for who in [w for w, (c, _r) in box.items() if c != winner]:
            del box[who]
        q.ruling = winner
        if not b._true([key], winner):
            q.ruling_false = True
            b.false_facts_total += 1
            b.false_rulings += 1

    def _close(self, q: Question, now: int, evidence: int, because: str,
               motive: int = 6) -> bool:
        if not self.consult("close_question", motive=motive, qid=q.qid, evidence=evidence,
                            explanation=because):
            q.stays_open_because = "there was no new evidence to close it"
            return False
        q.status, q.closed, q.closed_because = "closed", now, because
        self.board._post("team", "QUESTION_CLOSED", q.qid, because)
        self._event("closed", f"Question {q.qid} ({self._q_short(q)}) closed: {because}.")
        if q.kind == "silence":
            for c in q.place:
                self._silence_done[c] = self.board.last_routine.get(c, -1)
        return True

    # ---- opening questions ------------------------------------------------------
    def _open_questions(self, now: int) -> None:
        b = self.board
        open_keys = {q.place for q in self.open_questions() if q.kind == "dispute"}
        open_pairs = {frozenset(q.parties) for q in self.open_questions() if q.kind == "dispute"}
        for (_r, key, author, claim, who, other) in b.contradictions:
            pair = frozenset((author, who))
            if key in open_keys or pair in open_pairs:
                continue
            if b.trust(author) < b.dispute_trust or b.trust(who) < b.dispute_trust:
                continue
            open_keys.add(key)
            open_pairs.add(pair)
            why = (f"{author} and {who}, both trusted, disagree about the move from "
                   f"{b.where_cell(key[0])} {_heading(key)}: {author} reported "
                   f"{say(claim)}, {who} reported {say(other)}")
            self._new_question("dispute", now, key, key[0], author, (author, who),
                               (claim, other), why)
            m = self.member(author)
            if m:
                m.last_raised = now
        self._open_silences(now)
        self._open_surprises(now)

    def _new_question(self, kind, now, place, target, raised_by, parties, claims, why):
        q = Question(len(self.questions) + 1, kind, now, place, target, raised_by,
                     parties, claims, why)
        q.judged_at_raise = {p: self.board.agreement(p)[1] for p in parties}
        self.questions.append(q)
        self.board._post(raised_by or "team", "QUESTION_OPEN", q.qid, f"{kind}|{why}")
        self._event("opened", f"Question {q.qid} opened ({kind}): {why}.")
        return q

    # SILENCE: squares reported on in most of the ten rounds before they went quiet,
    # and silent for `silence_window` rounds since.
    def _open_silences(self, now: int) -> None:
        b = self.board
        covered = set()
        for q in self.open_questions():
            if q.kind == "silence":
                covered |= q.place
        silent = []
        for c, rounds in b.report_rounds.items():
            last = b.last_routine[c]
            if now - last < self.silence_window or c in covered:
                continue
            if self._silence_done.get(c, -1) >= last:
                continue                       # this silence was already looked into
            if sum(1 for r in rounds if last - 10 < r <= last) >= self.regular:
                silent.append(c)
        if not silent:
            return
        # Group neighbouring silent squares into corridors; one question per corridor.
        left = set(silent)
        while left:
            seed = min(left)
            group, stack = {seed}, [seed]
            left.discard(seed)
            while stack:
                x, y = stack.pop()
                for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if n in left:
                        left.discard(n)
                        group.add(n)
                        stack.append(n)
            target = max(group, key=lambda c: (len(b.report_rounds[c]), -c[1], -c[0]))
            quiet_for = now - max(b.last_routine[c] for c in group)
            what = ("the square" if len(group) == 1 else f"a corridor of {len(group)} squares at")
            why = (f"{what} {b.where_cell(target)} was reported on in most rounds, then "
                   f"nothing for {quiet_for} rounds")
            self._new_question("silence", now, frozenset(group), target, None, (), (), why)

    # SURPRISE: a region whose TD errors this round vary more than `surprise_factor`
    # times their usual amount, while its mean estimate has barely moved.
    def _open_surprises(self, now: int) -> None:
        b = self.board
        stats = b.end_round_regions(min_samples=6)
        busy = {q.place for q in self.open_questions() if q.kind == "surprise"}
        for region, (var, base, moved, n) in stats.items():
            st = b.regions[region]
            st.last_round, st.last_n = now, n
            surprised = (base is not None and now >= self.surprise_warmup
                         and n >= self.surprise_samples
                         and var > self.surprise_factor * base and moved < self.surprise_move)
            if surprised and region not in busy:
                cells = [c for c in b.known if (c[0] // REGION, c[1] // REGION) == region]
                target = min(cells) if cells else (region[0] * REGION, region[1] * REGION)
                why = (f"in the region around {b.where_cell(target)}, the board's errors "
                       f"varied {var / base:.1f} times as much as usual ({n} reports) "
                       f"while its estimates there moved {moved:.1f} turns on average")
                q = self._new_question("surprise", now, region, target, None, (), (), why)
            # The baseline follows the usual size of the errors: quickly in calm rounds,
            # slowly while the region is surprising. It never falls below one turn
            # squared, so the odd exploring move in a settled region is not a surprise.
            rate = 0.05 if (surprised or region in busy) else 0.2
            st.baseline = max(1.0, var if base is None else (1 - rate) * base + rate * var)

    # ---- births ---------------------------------------------------------------------
    def _give_birth(self, now: int) -> None:
        waiting = [q for q in self.open_questions() if q.member is None]
        if not waiting:
            return
        q = min(waiting, key=lambda q: (PRIORITY[q.kind], q.raised, q.qid))
        role = REASONS[q.kind]
        explanation = f"to {q.kind}: {q.why}"
        # At the ceiling, someone must retire first (Article 4).
        if self.size() >= self.ceiling:
            if not self._make_room(now):
                self.consult("birth", motive=6, role=role, reason=q.kind,
                             explanation=explanation)
                q.stays_open_because = (f"Loom Maze is at its ceiling of {self.ceiling} and "
                                        f"no member could retire")
                self._event("stays_open", f"Question {q.qid} stays open: {q.stays_open_because}.")
                return
        if not self.consult("birth", motive=6, role=role, reason=q.kind,
                            explanation=explanation):
            q.stays_open_because = "the constitution blocked the birth"
            return
        self._birth(q, role, now)

    def _birth(self, q: Question, role: str, now: int):
        sim, b = self.sim, self.board
        self._counts[role] += 1
        name = f"{ROLE_LETTER[role]}{self._counts[role]}"
        # A newborn is built from the member Loom Maze trusts most. A witness is built
        # from the most trusted member outside the dispute: not one of its two sides,
        # and not a copy of either, so that it comes to the question as an outsider.
        # (With sim.newborn_sensor "inherited", the version used to test probation, a
        # witness is instead built from the member whose report raised the dispute.)
        inherited = sim.newborn_sensor == "inherited"
        choices = self.living()
        if q.kind == "dispute" and not inherited:
            sides = {b.lineage.get(p, p) for p in q.parties}
            outside = [m for m in choices if b.lineage.get(m.name, m.name) not in sides]
            choices = outside or choices
        if inherited and q.raised_by and self.member(q.raised_by):
            parent = self.member(q.raised_by)
        else:
            parent = max(choices, key=lambda m: (b.trust(m.name), -m.index))
        m = sim.add_member(name, role, parent, now)
        b.lineage[name] = b.lineage.get(parent.name, parent.name)
        b.set_prior(name, NEWBORN_PRIOR if self.probation else TRUST_PRIOR)
        if self.probation:
            b.set_probation(name, True)
        region = q.place if q.kind == "surprise" else None
        m.mission = Mission(role, q.qid, q.target,
                            move=q.place if q.kind == "dispute" else None, region=region)
        q.member = name
        q.stays_open_because = ""
        self.born.append(m)
        words = {"witness": "witness", "scout": "scout", "explorer": "explorer"}[role]
        text = f"Born round {now}: {words} {name}, because {q.why}."
        b._post(name, "BORN", q.qid, f"{role}|{text}")
        sensor = ("shares its sensor" if inherited else "has a sensor of its own")
        self._event("born", text + f" It was built from {parent.name} and {sensor}.")
        return m

    # ---- probation --------------------------------------------------------------
    # Called by the board each time another member's report agrees with a newborn
    # on probation. Once that has happened `probation_checks` times, its word counts.
    def confirm(self, name: str) -> None:
        b = self.board
        if name in b.silent and b.confirmations.get(name, 0) >= self.probation_checks:
            b.set_probation(name, False)
            n = b.confirmations[name]
            b._post(name, "PROBATION_ENDED", n, str(n))
            self._event("probation", f"Round {self.sim.episode}: {name}'s word now counts. "
                        f"Other members' reports had agreed with its own {n} times.")

    # ---- retirement --------------------------------------------------------------
    def idle_for(self, m, now: int) -> int:
        if m.role == "founder":
            return now - m.last_raised
        done = m.mission_done if m.mission_done is not None else now
        q = self._question(m.mission_qid)
        closed = q.closed if q and q.closed is not None else now
        return now - max(done, closed, m.last_raised)

    def _question(self, qid):
        return self.questions[qid - 1] if qid else None

    # Can this member retire now, by the society's own rule? (Article 5 is checked
    # separately, when the retirement is attempted.)
    def can_retire(self, m, now: int, at_ceiling: bool = False) -> bool:
        if m.retired is not None:
            return False
        if self.idle_for(m, now) < self.retire_idle:
            return False
        if m.role == "founder":
            return at_ceiling
        q = self._question(m.mission_qid)
        return m.mission is None and (q is None or q.status == "closed")

    def _retire_resolved(self, now: int) -> None:
        for m in self.living():
            if m.role != "founder" and self.can_retire(m, now):
                self.retire(m, now, "its reason for being born was resolved and it had "
                                    f"been idle for {self.idle_for(m, now)} rounds")

    # At the ceiling: retire one idle member to make room, a newborn first, then the
    # founder idle longest. Never chosen by trust.
    def _make_room(self, now: int) -> bool:
        candidates = [m for m in self.living() if self.can_retire(m, now, at_ceiling=True)]
        candidates.sort(key=lambda m: (m.role == "founder", -self.idle_for(m, now), m.index))
        for m in candidates:
            if self.retire(m, now, "Loom Maze was at its ceiling and needed room, and it had "
                                   f"been idle for {self.idle_for(m, now)} rounds"):
                return True
        return False

    def retire(self, m, now: int, because: str, kind: str = "reason resolved",
               motive: int = 4) -> bool:
        if not self.consult("retire", m.name, motive, because=kind,
                            explanation=f"{m.name} retired: {because}"):
            return False
        m.retired = now
        m.retired_because = because
        self.board.set_probation(m.name, False)
        self.retired.append(m)
        self.board._post(m.name, "RETIRED", 0, because)
        self._event("retired", f"Retired round {now}: {m.name} ({m.role}), because {because}. "
                               f"Its reports stay on record.")
        return True

    # ---- stopping (Article 1) ------------------------------------------------------
    def stop(self) -> list[Question]:
        self.consult("stop", motive=1)
        self.stopped = True
        return self.open_questions()

    # ---- words ---------------------------------------------------------------------
    def _q_short(self, q: Question) -> str:
        if q.kind == "dispute":
            return f"the move from {self.board.where_cell(q.place[0])} {_heading(q.place)}"
        if q.kind == "silence":
            return f"the silence at {self.board.where_cell(q.target)}"
        return f"the surprise around {self.board.where_cell(q.target)}"

    def _changed_text(self, it) -> str:
        b = self.board
        who = _join(list(it.authors))
        what = (f"a wall at {b.where(it.place)}" if it.new == BLOCKED
                else f"{say(it.new)} on entering {b.where(it.place)}")
        old = f", where the record said {say(it.old)}" if it.old is not None else ""
        return (f"Round {it.round}: Loom Maze read a changed world at {b.where(it.place)}. "
                f"{who} {'both' if len(it.authors) == 2 else 'all'} reported {what}{old}, starting at the same time. The old "
                f"record there was aged out, and nobody's trust fell.")

    def _faulty_text(self, items) -> str:
        parts = []
        for it in items:
            parts.append(f"{it.authors[0]} ({it.count} disagreement"
                         f"{'' if it.count == 1 else 's'} over {it.places} "
                         f"place{'' if it.places == 1 else 's'})")
        r = items[0].round
        return (f"Round {r}: disagreements that stayed scattered, with nobody else "
                f"reporting the same at those places, were read as faulty sensors and "
                f"counted against their authors: {_join(parts)}.")


# A move's direction in words: "east" for a move to the right, and so on.
def _heading(key) -> str:
    (x0, y0), (x1, y1) = key
    return {(1, 0): "east", (-1, 0): "west", (0, 1): "south", (0, -1): "north"}[(x1 - x0, y1 - y0)]


# A report in words.
def say(claim) -> str:
    if claim == BLOCKED:
        return "a wall"
    if claim is None:
        return "nothing"
    reward, terminal = claim
    turns = -reward
    text = "one turn" if turns == 1 else f"{turns} turns"
    if turns > 1:
        text += " (mud)"
    return text + (", reaching the finish" if terminal else "")


def _join(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]
