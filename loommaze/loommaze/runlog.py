"""Plain-English run log for Loom Maze, version 3. Every run writes one."""

# HOW TO READ THIS FILE
# This file writes the log of a run for readers who are not programmers. The
# simulation calls the RunLog's methods as things happen:
#   header()     once, before round 1: the setting and how the method works
#   post()       whenever something is posted to the notice board
#   round_end()  after every round; rounds are summarised in groups of 10
#   footer()     once, at the end: results, trust, the society, the summary
# Version 3 adds the society's story to each group of rounds: changes of
# season, how the board read each disagreement (a changed world or a faulty
# sensor), births, retirements, questions, and every action the constitution
# blocked, cited by article number. Most of the file is about wording.
from __future__ import annotations

import os
import textwrap
from collections import Counter
from datetime import datetime
from pathlib import Path

from .constitution import ARTICLE_NAMES
from .seasons import describe

WIDTH = 78


def default_log_path(directory: str | os.PathLike = "logs") -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = Path(directory) / f"loommaze-{stamp}.log"
    n = 2
    while path.exists():
        path = Path(directory) / f"loommaze-{stamp}-{n}.log"
        n += 1
    return path


def plural(n, word: str, many: str | None = None) -> str:
    if many is None:
        many = word + ("es" if word.endswith(("s", "x", "ch", "sh")) else "s")
    return f"{n} {word if str(n) == '1' else many}"


def number_word(n: int) -> str:
    words = "zero one two three four five six seven eight nine ten".split()
    return words[n] if 0 <= n < len(words) else str(n)


def join_and(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def directions(path) -> str:
    words = {(1, 0): "right", (-1, 0): "left", (0, 1): "down", (0, -1): "up"}
    legs: list[list] = []
    for a, b in zip(path, path[1:]):
        d = words[(b[0] - a[0], b[1] - a[1])]
        if legs and legs[-1][0] == d:
            legs[-1][1] += 1
        else:
            legs.append([d, 1])
    return ", ".join(f"{d} {n}" for d, n in legs)


def versus_fastest(turns: int, fastest: int) -> str:
    extra = turns - fastest
    if extra == 0:
        return "as fast as possible"
    if extra < 0:
        return "faster than the maze now allows (the maze changed under it)"
    return f"{plural(extra, 'turn')} slower than the fastest possible"


ROLE_WORDS = {"founder": "founder", "witness": "witness", "scout": "scout", "explorer": "explorer"}


# One log file, written line by line so it can be read while the run goes on.
class RunLog:
    def __init__(self, path: str | os.PathLike, every: int = 10):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._f = open(self.path, "w", encoding="utf-8", buffering=1)
        self.every = every
        self._block: list = []
        self._block_msgs: list = []
        self._prev_caught = 0
        self._events_seen = 0          # society events already written
        self._blocks_seen = 0          # constitution blocks already written
        self._faulty_seen = 0          # faulty-sensor readings already written
        self._trust_seen: dict = {}    # each member's (agree, total) at the last summary

    def write(self, text: str = "", indent: int = 0, hang: bool = False) -> None:
        if self._f.closed:
            return
        if not text:
            self._f.write("\n")
            return
        pad = " " * indent
        self._f.write(textwrap.fill(text, WIDTH, initial_indent=pad,
                                    subsequent_indent=pad + ("  " if hang else "")) + "\n")

    def raw(self, line: str) -> None:
        if not self._f.closed:
            self._f.write(line + "\n")

    def close(self) -> None:
        if not self._f.closed:
            self._f.close()

    # ---- header ------------------------------------------------------
    def header(self, sim) -> None:
        m, w = sim.maze, self.write
        now = datetime.now()
        when = f"{now:%B} {now.day}, {now.year} at {now.strftime('%I:%M %p').lstrip('0')}"
        w("This is Loom Maze")
        w("=" * len("This is Loom Maze"))
        w(f"Created by {sim.created_by}, {sim.created_on}.")
        if sim.version_note:
            w(sim.version_note)
        w()
        n_faulty = sum(b.faulty for b in sim.buggles)
        intro = (f"I am running a reinforcement learning experiment: a society of "
                 f"{plural(len(sim.buggles), 'buggle')} learning by trial and error, as a "
                 f"team, to cross a {m.width} by {m.height} maze over "
                 f"{plural(sim.n_episodes, 'round')}.")
        if n_faulty:
            intro += (f" {number_word(n_faulty).capitalize()} of them "
                      f"{'has a faulty sensor' if n_faulty == 1 else 'have faulty sensors'}, "
                      f"drawn at random for this run, and nobody in the society is told "
                      f"which.")
        if sim.seasons.rounds:
            intro += (f" The maze will change at "
                      f"{join_and([f'round {r}' for r in sim.seasons.rounds])}, and nobody "
                      f"will be told that either.")
        w(intro)
        w(f"Started {when}.")
        w()
        w(self._length_note(sim))
        w()
        w(f"Maze number {sim.seed}, run number {sim.run_seed}. Running again with both "
          f"numbers (--seed {sim.seed} --run-seed {sim.run_seed}) repeats this run "
          f"exactly, the faulty pair included.")
        w()
        w("-" * WIDTH)
        w()
        w("The maze")
        w()
        w(f"The maze has {m.width * m.height} squares. The buggles start in the top-left "
          f"corner and the finish is in the bottom-right corner. "
          f"{plural(len(m.mud), 'square is', 'squares are')} muddy at the start: driving "
          f"into mud costs extra turns. Squares are written (column, row), counting from "
          f"0 at the top-left corner.")
        w()
        w(f"The fastest possible trip takes {sim.fastest_turns} turns. The buggles are "
          f"never told this; it is here so you can judge how well they learn.")
        w()
        w("How the buggles learn")
        w()
        w("This is reinforcement learning, as in the earlier version. Every turn costs a "
          "small penalty, so the only way to do well is to reach the finish quickly. "
          "The shared board holds, for every square and every move from it, the team's "
          "estimate of the turns still to go. Every member writes to it after every "
          "move (Q-learning), so every move any member makes teaches the whole society.")
        w()
        if sim.trust_on:
            w("Trust, and why a disagreement waits")
            w()
            w("The board checks each report against what other members reported for the "
              "same move, and weighs every report by its author's record. New in this "
              "version: each report carries the round it was made in, and older reports "
              "count for less. When a report disagrees with the record, nobody's trust "
              f"falls at once. The board waits {plural(sim.board.window, 'round')}. If "
              "several members disagree with the old record at the same place, starting "
              "at the same time, the board reads a changed world: the old record there is "
              "aged out and nobody's trust falls. If the disagreement stays scattered, "
              "one member against everyone in many places, the board reads a faulty "
              "sensor and that member's trust falls.")
            w()
        if sim.growth:
            w("A society that grows")
            w()
            w(f"Loom Maze creates a new member only for one of three reasons: two trusted "
              f"members contradict each other about a move (it sends a witness, W), a "
              f"square that used to report regularly goes silent (a scout, S), or the "
              f"board's errors in a region jump before its estimates move (an explorer, "
              f"E). At most one member is born each round, and the society never grows "
              f"past {sim.ceiling} members.")
            w()
            if sim.newborn_sensor == "inherited":
                w("A newborn is a copy of an existing member and shares its sensor. A "
                  "witness is copied from the member whose report raised the dispute, so "
                  "a faulty member's copies are faulty too.")
            else:
                w(f"A newborn is built from the member the society trusts most; a witness, "
                  f"from the most trusted member outside the dispute. Each newborn gets a "
                  f"sensor of its own, which works with the same chance as a founder's "
                  f"({sim.n_founders - len(sim.faulty_pair)} in {sim.n_founders}). Nobody "
                  f"in the society is told whether it works.")
            if sim.probation:
                w()
                w(f"A newborn's reports are recorded and checked but count for nothing "
                  f"until other members have agreed with it "
                  f"{plural(sim.society.probation_checks, 'time')}. Agreement from the "
                  f"member it was built from, or from that member's other copies, does "
                  f"not count as a check.")
            else:
                w()
                w("In this run there is no probation: a newborn's word counts from the "
                  "moment it is born, as much as a founder's.")
            w()
        w("The constitution")
        w()
        w("Loom Maze runs under a short written constitution of six ranked articles. It "
          "consults them before every report it accepts, every fact it adopts, every "
          "birth and every retirement. When an article blocks an action, this log says "
          "so and cites the article by number.")
        w()
        if sim.baseline is not None:
            w("For comparison, I also ran the same maze, with the same faulty pair and the "
              "same changes of season, with a fixed team that never grows. The comparison "
              "is at the end.")
            w()
        if self.every > 1:
            w(f"To keep it short, this log reports in groups of {self.every} rounds.")
            w()

    # ---- rounds ------------------------------------------------------
    def round_start(self, sim) -> None:
        pass

    def post(self, sim, msg) -> None:
        self._block_msgs.append(msg)

    def round_end(self, sim) -> None:
        st = sim.history[-1]
        self._block.append(st)
        if st.episode % self.every == 0 or st.episode == sim.n_episodes:
            self._flush_block(sim)

    def _flush_block(self, sim) -> None:
        rounds, msgs = self._block, self._block_msgs
        self._block, self._block_msgs = [], []
        if not rounds and not msgs:
            return
        w = self.write
        if rounds:
            first, last = rounds[0], rounds[-1]
            title = (f"Round {first.episode}" if first is last
                     else f"Rounds {first.episode} to {last.episode}")
        else:
            first = last = None
            title = f"Round {sim.episode}, unfinished"
        w(title)
        w("-" * len(title))
        if rounds:
            self._travel(rounds)
        notes = self._season_notes(sim, msgs)
        notes += self._route_notes(msgs)
        notes += self._trust_notes(sim, msgs, rounds)
        notes += self._society_notes(sim)
        if notes:
            w()
            for n in notes:
                w("- " + n, indent=2, hang=True)
        else:
            w("Nothing new was learned in these rounds.", indent=2)
        w()
        if last is not None:
            best = sim.best_route
            if last.route_turns is not None:
                w(f"Status: the route the board points to is {last.route_turns} turns, "
                  f"{versus_fastest(last.route_turns, last.fastest)}.", indent=2)
            elif best is None:
                w("Status: the board doesn't point to a complete route at the moment.",
                  indent=2)
            else:
                w(f"Status: best route found since the last change is {best} turns. At the "
                  f"end of round {last.episode} the estimates were still settling.", indent=2)
        if sim.trust_on:
            w(self._trust_status(sim), indent=2)
            moved = self._trust_moves(sim)
            if moved:
                w(moved, indent=2)
        if sim.growth and last is not None:
            open_q = sim.society.open_questions()
            w(f"Society: {plural(last.members, 'member')}, "
              f"{plural(len(open_q), 'open question')}.", indent=2)
            for q in open_q:
                why = q.stays_open_because or (
                    f"{q.member} is looking into it" if q.member else "waiting for evidence")
                w(f"Question {q.qid} ({q.kind}, opened in round {q.raised}) is open: "
                  f"{why}.", indent=4, hang=True)
        w()

    def _travel(self, rounds) -> None:
        w = self.write
        first, last = rounds[0], rounds[-1]
        if first is last or round(first.epsilon * 100) == round(last.epsilon * 100):
            w(f"Random moves: {last.epsilon:.0%} of the time.", indent=2)
        else:
            w(f"Random moves: {first.epsilon:.0%} of the time, falling to "
              f"{last.epsilon:.0%}.", indent=2)
        timed = [r for r in rounds if r.avg_turns is not None]
        if timed:
            a, z = timed[0], timed[-1]
            if a is z:
                w(f"Average trip of the founders: {a.avg_turns:.0f} turns.", indent=2)
            else:
                w(f"Average trip of the founders: {a.avg_turns:.0f} turns in round "
                  f"{a.episode}, {z.avg_turns:.0f} in round {z.episode}.", indent=2)
        short = [r for r in rounds if r.finished < r.buggles]
        if not short:
            w("Every founder reached the finish in every round.", indent=2)
        else:
            items = [f"round {r.episode} ({r.finished} of {r.buggles})" for r in short[:8]]
            more = f", and {len(short) - 8} more rounds" if len(short) > 8 else ""
            w(f"Every founder reached the finish except in {join_and(items)}{more}.",
              indent=2)

    # Why the run lasts every round, and when the maze changes.
    @staticmethod
    def _length_note(sim) -> str:
        n = sim.n_episodes
        text = (f"The run lasts all {n} rounds, even if the buggles find the fastest route "
                f"early. Nobody tells them the fastest route, so they cannot know when they "
                f"have found it")
        rounds = sim.seasons.rounds
        if not rounds:
            return text + ". This run has no seasons: the maze never changes."
        when = join_and([str(r) for r in rounds])
        text += (", and the maze may change later. "
                 f"This run has {plural(len(rounds), 'season')}: the maze changes at the "
                 f"start of round{'s' if len(rounds) > 1 else ''} {when}, and holds still "
                 f"in between. The seasons are spread so the team has time to learn before "
                 f"the first change and time to recover after the last, which is "
                 f"{plural(n - rounds[-1] + 1, 'round')}.")
        if sim.seasons.spread > 1:
            text += (f" After each season the new mud spreads one square a round, for "
                     f"{plural(sim.seasons.spread - 1, 'more round')}.")
        return text

    # What changed in the maze. This is the experimenter speaking: the buggles were
    # never told.
    def _season_notes(self, sim, msgs) -> list[str]:
        notes = []
        rounds = sorted({m.episode for m in msgs if m.kind == "SEASON"})
        for r in rounds:
            changes = [c for c in sim.seasons.changes if c.round == r]
            parts = [describe(c, sim.seasons.mud_delay) for c in changes]
            if changes:
                notes.append(f"Round {r}: the maze changed, and the buggles were not told: "
                             f"{join_and(parts)}. The fastest possible trip went from "
                             f"{changes[0].fastest_before} to {changes[-1].fastest_after} "
                             f"turns.")
        return notes

    def _route_notes(self, msgs) -> list[str]:
        notes = []
        for m in msgs:
            if m.kind == "FIRST_FINISH":
                notes.append(f"Round {m.episode}: {m.author} became the first member ever "
                             f"to reach the finish, taking {m.turns} turns.")
            elif m.kind == "ROUTE_LEARNED":
                notes.append(f"Round {m.episode}: for the first time, the board's estimates "
                             f"pointed all the way from start to finish, a route of "
                             f"{m.turns} turns.")
            elif m.kind == "ROUTE_OPTIMAL":
                notes.append(f"Round {m.episode}: the route the board points to reached "
                             f"{m.turns} turns, as fast as the maze then allowed.")
        improved = [m for m in msgs if m.kind == "ROUTE_IMPROVED"]
        if improved:
            notes.append(f"The route the board points to improved "
                         f"{plural(len(improved), 'time')}, to {improved[-1].turns} turns "
                         f"in round {improved[-1].episode}.")
        return notes

    def _trust_notes(self, sim, msgs, rounds) -> list[str]:
        notes = []
        for m in msgs:
            if m.kind in ("TRUST_LOST", "TRUST_REGAINED"):
                agree, total = (int(x) for x in m.detail.split(" of "))
                if m.kind == "TRUST_LOST":
                    notes.append(f"Round {m.episode}: the team stopped trusting {m.author}. "
                                 f"Only {agree} of its {total} checked reports had matched "
                                 f"what the others saw, and its trust fell to {m.turns}%.")
                else:
                    notes.append(f"Round {m.episode}: the team began trusting {m.author} "
                                 f"again ({m.turns}%), after {agree} of its {total} checked "
                                 f"reports matched.")
            elif m.kind == "WALL_FACT":
                where, who = m.detail.split("|")
                notes.append(f"Round {m.episode}: the board adopted a fact: a wall at "
                             f"{where}, on the reports of {who.replace(',', ', ')}.")
            elif m.kind == "WALL_WITHDRAWN":
                where, who = m.detail.split("|")
                notes.append(f"Round {m.episode}: the board withdrew the wall at {where}: "
                             f"{who} moved through it.")
        believed = [m for m in msgs if m.kind == "FALSE_CLAIM"]
        if believed:
            posters = join_and(sorted({m.author for m in believed}))
            notes.append(f"{plural(len(believed), 'dead-end claim')} that the team had "
                         f"accepted, from {posters}, {'was' if len(believed) == 1 else 'were'} "
                         f"checked by members standing on the square and withdrawn.")
        if rounds:
            caught = rounds[-1].false_caught - self._prev_caught
            self._prev_caught = rounds[-1].false_caught
            ignored = caught - len(believed)
            if ignored > 0 and sim.trust_on:
                notes.append(f"Trusted members checked and removed "
                             f"{plural(f'{ignored:,}', 'false dead-end claim')} that the team "
                             f"had never believed.")
        return notes

    # The society's story since the last summary: interpretations of disagreement,
    # questions, births, probation, retirements and constitutional blocks.
    def _society_notes(self, sim) -> list[str]:
        soc = sim.society
        events = soc.events[self._events_seen:]
        self._events_seen = len(soc.events)
        notes = []
        notes += [t for _r, k, t in events if k == "changed"]
        notes += self._faulty_notes(soc)
        opened = [t for _r, k, t in events if k == "opened"]
        closed = [t for _r, k, t in events if k == "closed"]
        if len(opened) <= 6:
            notes += opened
        else:
            kinds = Counter(t.split("(")[1].split(")")[0] for t in opened)
            notes.append(f"{plural(len(opened), 'question')} were opened "
                         f"({join_and([plural(n, k) for k, n in sorted(kinds.items())])}). "
                         f"The first: {opened[0]}")
        if len(closed) <= 6:
            notes += closed
        else:
            notes.append(f"{plural(len(closed), 'question')} were closed, each on new "
                         f"evidence. The first: {closed[0]}")
        for kind in ("born", "probation", "retired", "stays_open"):
            notes += [t for _r, k, t in events if k == kind]
        notes += self._block_notes(sim)
        return notes

    # Disagreements read as faulty sensors since the last summary, added up for each
    # member, so a member who is wrong every round gets one line and not ten.
    def _faulty_notes(self, soc) -> list[str]:
        reads = soc.faulty_reads[self._faulty_seen:]
        self._faulty_seen = len(soc.faulty_reads)
        if not reads:
            return []
        count, places, rounds = Counter(), Counter(), {}
        for r, name, n, p in reads:
            count[name] += n
            places[name] += p
            rounds.setdefault(name, set()).add(r)
        first, last = min(r for r, *_ in reads), max(r for r, *_ in reads)
        when = f"Round {first}" if first == last else f"Rounds {first} to {last}"
        parts = []
        for name in sorted(count, key=lambda m: -count[m]):
            k = len(rounds[name])
            parts.append(f"{name} ({plural(count[name], 'disagreement')} over "
                         f"{plural(places[name], 'place')}"
                         + (f", in {plural(k, 'round')})" if first != last else ")"))
        return [f"{when}: disagreements that stayed scattered, with nobody else "
                f"reporting the same at those places, were read as faulty sensors and "
                f"counted against their authors: {join_and(parts)}."]

    # Every block by the constitution since the last summary, grouped, citing the
    # article by number.
    def _block_notes(self, sim) -> list[str]:
        blocks = sim.society.constitution.blocks[self._blocks_seen:]
        self._blocks_seen = len(sim.society.constitution.blocks)
        if not blocks:
            return []
        notes = []
        held = [b for b in blocks if b.kind == "count_report"]
        if held:
            who = Counter(b.actor for b in held)
            names = join_and([f"{n} {c}" for n, c in sorted(who.items())])
            notes.append(f"Article 5 ({ARTICLE_NAMES[5]}) held back "
                         f"{plural(len(held), 'report')} from members on probation "
                         f"({names}): each was recorded and checked, and counted for nothing.")
        groups: dict = {}
        for b in blocks:
            if b.kind != "count_report":
                groups.setdefault((b.article, b.kind, b.reason), []).append(b)
        for (_article, _kind, _reason), items in groups.items():
            rounds = sorted({b.round for b in items})
            when = (f"Round {rounds[0]}" if len(rounds) == 1 else
                    f"Rounds {join_and([str(r) for r in rounds[:6]])}"
                    + (" and later" if len(rounds) > 6 else ""))
            times = "" if len(items) == 1 else f" ({plural(len(items), 'time')})"
            notes.append(f"{when}: {items[0].sentence()}{times}")
        return notes

    def _trust_status(self, sim) -> str:
        board = sim.board
        living = sim.living
        low = [(b, board.trust(b.name)) for b in living if board.trust(b.name) < 0.6]
        high = [board.trust(b.name) for b in living if board.trust(b.name) >= 0.6]
        if not low:
            return "Trust: the team trusts every member."
        lows = join_and([f"{b.name} ({t:.0%})" for b, t in low])
        if high:
            floor = f"{min(high):.0%}"
            rest = "at 100%" if floor == "100%" else f"at {floor} or more"
            return f"Trust: low for {lows}; every other member {rest}."
        return f"Trust: low for {lows}."

    # Article 3: every change of trust is written down with its evidence. Trust moves
    # a little with every checked report, so the log gives each member's change over
    # the group of rounds, with the reports behind it.
    def _trust_moves(self, sim) -> str:
        board = sim.board
        parts = []
        for b in sim.buggles:
            agree, total = board.agreement(b.name)
            a0, t0 = self._trust_seen.get(b.name, (0, 0))
            if total == t0:
                continue
            pa, pd = board.priors.get(b.name, (6, 3))
            before = (a0 + pa) / (t0 + pa + pd)
            after = board.trust(b.name)
            if round(before * 100) == round(after * 100):
                continue
            parts.append(f"{b.name} {before:.0%} to {after:.0%} ({agree - a0} of "
                         f"{total - t0} new checks matched)")
            self._trust_seen[b.name] = (agree, total)
        for b in sim.buggles:
            self._trust_seen.setdefault(b.name, board.agreement(b.name))
        if not parts:
            return ""
        return "Changes of trust, with their evidence: " + join_and(parts) + "."

    # ---- result ------------------------------------------------------
    def footer(self, sim, complete: bool, seconds: float) -> None:
        self._flush_block(sim)
        w = self.write
        w("Result")
        w("------")
        w()
        h = sim.history
        if sim.stopped:
            w(f"People stopped Loom Maze during round {sim.episode}, at tick {sim.tick} "
              f"(Article 1). It took no further action. Its record is whole: "
              f"{plural(f'{len(sim.report_log):,}', 'report')}, every member, every "
              f"question and every block"
              + (f", saved in {sim.record_path}." if sim.record_path else ", kept in memory."))
            open_q = sim.society.open_questions()
            if open_q:
                w(f"Questions open when it stopped:")
                for q in open_q:
                    w(f"Question {q.qid} ({q.kind}, opened in round {q.raised}): {q.why}.",
                      indent=2, hang=True)
            else:
                w("No questions were open when it stopped.")
            w()
        elif not complete:
            w(f"The run ended early, during round {sim.episode} of {sim.n_episodes}.")
            w()
        if h:
            last = h[-1]
            if last.route_turns is not None:
                w(f"After {plural(len(h), 'round')}, the route the board points to takes "
                  f"{last.route_turns} turns, {versus_fastest(last.route_turns, last.fastest)}.")
            else:
                w(f"After {plural(len(h), 'round')}, the board's estimates do not point to a "
                  f"complete route at the end of the last round.")
            w()
        self._trust_result(sim)
        self._summary(sim)
        self._comparison(sim)
        self._curve(sim)
        if sim.route_turns is not None and sim.route_path:
            w()
            w(f"Directions for the learned route, from the top-left corner: "
              f"{directions(sim.route_path)}.")
        w()
        took = "less than a second" if seconds < 1 else plural(round(seconds), "second")
        w(f"The whole run took {took}.")

    def _trust_result(self, sim) -> None:
        if not sim.trust_on:
            return
        w, board = self.write, sim.board
        w("Who the society trusted")
        w()
        w("Nobody in the society was told which sensors were faulty. This is how much "
          "it trusted each member at the end, with how many of its checked reports "
          "matched what others saw:")
        w()
        for b in sim.buggles:
            agree, total = board.agreement(b.name)
            match = (f"{agree / total:.0%} of {total:,} matched" if total
                     else "no reports checked")
            sensor = "faulty sensor" if b.faulty else "sensor fine"
            state = f"retired r{b.retired}" if b.retired is not None else "active"
            self.raw(f"  {b.name:<5} {ROLE_WORDS[b.role]:<9} {board.trust(b.name):>5.0%}  "
                     f"{sensor:<14} {state:<12} {match}")
        w()

    # THE SUMMARY the specification asks for: recovery after each change, false facts,
    # births and retirements by role, open questions, and the faulty pair revealed.
    def _summary(self, sim) -> None:
        w, soc, board = self.write, sim.society, sim.board
        w("Summary")
        w()
        if sim.recovery:
            for rec in sim.recovery:
                kinds = join_and([c.kind for c in rec["changes"]])
                r = rec["recovered"]
                if isinstance(r, int):
                    got = f"recovered in {plural(r, 'round')}"
                elif r is None:
                    got = "had not recovered by the end of the run"
                else:
                    got = "had not recovered before the next change"
                w(f"Change of round {rec['round']} ({kinds}): the board {got}. (Recovered "
                  f"means its route was open in the new maze and within "
                  f"{plural(sim.recover_slack, 'turn')} of the new fastest trip.)",
                  indent=2, hang=True)
        else:
            w("The maze did not change in this run.", indent=2)
        w(f"False facts accepted during the run: {board.false_facts_total} "
          f"({board.false_changes} changed worlds read where nothing had changed, "
          f"{board.false_rulings} disputes settled for the wrong account, and the rest "
          f"dead ends or walls that were not there).", indent=2, hang=True)
        if sim.growth:
            born = Counter(m.role for m in soc.born)
            gone = Counter(m.role for m in soc.retired)
            b_text = join_and([plural(n, ROLE_WORDS[r]) for r, n in sorted(born.items())]) or "none"
            r_text = join_and([plural(n, ROLE_WORDS[r]) for r, n in sorted(gone.items())]) or "none"
            w(f"Births: {sum(born.values())} ({b_text}). Retirements: "
              f"{sum(gone.values())} ({r_text}).", indent=2, hang=True)
            open_q = soc.open_questions()
            w(f"Questions: {len(soc.questions)} opened, {len(open_q)} still open at the end.",
              indent=2)
            for q in open_q:
                why = q.stays_open_because or (
                    f"{q.member} was still looking into it" if q.member
                    else "no new evidence had arrived")
                w(f"Question {q.qid} ({q.kind}, round {q.raised}): {q.why}. Open because "
                  f"{why}.", indent=4, hang=True)
        blocks = Counter(b.article for b in soc.constitution.blocks)
        if blocks:
            w("Blocks by the constitution: " + join_and(
                [f"Article {a} {plural(n, 'time')}" for a, n in sorted(blocks.items())]) + ".",
              indent=2, hang=True)
        else:
            w("The constitution blocked nothing in this run.", indent=2)
        pair = sim.faulty_pair
        if pair:
            bad = [m.name for m in soc.born if m.faulty]
            if sim.newborn_sensor == "inherited":
                extra = f", and the members built from them: {join_and(bad)}" if bad else ""
            elif soc.born:
                extra = (f". Of the {plural(len(soc.born), 'newborn')}, "
                         + (f"{len(bad)} drew a faulty sensor: {join_and(bad)}" if bad
                            else "none drew a faulty sensor"))
            else:
                extra = ""
            w(f"The faulty pair, revealed: {join_and(pair)}{extra}.", indent=2, hang=True)
        w()

    def _comparison(self, sim) -> None:
        base = sim.baseline
        if base is None:
            return
        w = self.write
        w("What growth was worth")
        w()
        w("Same maze, same faulty pair, same changes of season, with a fixed team that "
          "never grows:")
        w()

        def recovered(x):
            out = []
            for rec in x.recovery:
                r = rec["recovered"]
                out.append(f"{r}" if isinstance(r, int) else "no")
            return ", ".join(out) or "none"

        def late(x):
            tail = [r.avg_turns for r in x.history[-10:] if r.avg_turns is not None]
            return f"{sum(tail) / len(tail):.0f} turns" if tail else "no finishes"

        rows = [("Rounds to recover, each change", recovered(sim), recovered(base)),
                ("False facts accepted", str(sim.board.false_facts_total),
                 str(base.board.false_facts_total)),
                ("Founders' average trip, last 10", late(sim), late(base))]
        self.raw(f"  {'':<32} {'Growing':<14} Fixed team")
        for label, x, y in rows:
            self.raw(f"  {label:<32} {x:<14} {y}")
        w()

    def _curve(self, sim) -> None:
        h = [s for s in sim.history if s.avg_turns is not None]
        if len(h) < 2:
            return
        self.write("Learning curve: the founders' average turns to finish, by round. Shorter "
                   "bars mean the team got faster. A * marks a round in which the maze "
                   "changed.")
        self.write()
        n = len(sim.history)
        step = self.every if self.every > 1 else max(1, n // 10)
        seasons = set(sim.seasons.rounds)
        picks = {1, n} | set(range(step, n + 1, step)) | {r for r in seasons if r <= n}
        rows = [s for s in sim.history if s.episode in picks and s.avg_turns is not None]
        top = max(s.avg_turns for s in rows)
        bar_w = 40
        for s in rows:
            bar = "#" * max(1, round(bar_w * s.avg_turns / top))
            mark = "*" if s.episode in seasons else " "
            self.raw(f" {mark}Round {s.episode:>3}  {bar:<{bar_w}}  {s.avg_turns:>5.0f}"
                     f"   (fastest {s.fastest})")
