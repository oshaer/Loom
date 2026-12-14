"""Browser driver for Loom Maze, version 3. Runs inside Pyodide and steps the
real `loommaze` simulation one tick at a time, so the page can animate it."""

# HOW TO READ THIS FILE
# A web page cannot run a long Python loop without freezing the browser. So
# instead of calling Simulation.run(), which runs every round at once, the page
# asks this Driver to advance a few ticks at a time, then redraws, many times a
# second. The Driver does what run() does, split into small steps.
#
# Version 3 draws the maze as HTML, not as terminal text, so the page can show
# things a terminal cannot: members on probation drawn hollow, retired members
# fading out, mud shaded, and squares the seasons just changed lit up. Every
# square becomes a <span> with a class name, and the page's style sheet (in
# template.html) says what each class looks like.
import html
import json
import time

from loommaze.board import BLOCKED
from loommaze.constitution import ARTICLE_NAMES, CONSTITUTION
from loommaze.maze import Maze
from loommaze.runlog import RunLog
from loommaze.seasons import describe
from loommaze.sim import AT_GOAL, Simulation

# Maze presets for the page: (width, height, rounds). LOG is where the log is
# written, in the browser's own temporary file space.
SIZES = {"small": (12, 8, 30), "medium": (20, 12, 50), "large": (30, 18, 80)}
LOG = "/tmp/loom.log"
FADE_TICKS = 40                  # a retired member fades out over this many ticks
FLASH_TICKS = 30                 # squares the seasons changed stay lit this long
# Colours for founders, one each. Newborns are coloured by role in the style sheet.
FOUNDER_COLORS = ["#4ea3ff", "#ff5fd2", "#5ff0f0", "#b48cff", "#36b4ff", "#8af0d0",
                  "#d0a0ff", "#7f9cff", "#c47cff", "#58c8ff", "#e08cf0", "#9ad0ff"]
ROLE_WORDS = {"founder": "founder", "witness": "witness", "scout": "scout",
              "explorer": "explorer"}


def esc(text) -> str:
    return html.escape(str(text), quote=False)


# One run of Loom Maze inside the page, with an optional fixed-team comparison run.
class Driver:
    def __init__(self, size, seed, founders, faulty, run_seed, seasons, growth, probation,
                 ceiling, compare):
        w, h, rounds = SIZES[size]
        run_seed = int(run_seed) if run_seed else None

        def make(grow, rs):
            return Simulation(Maze(w, h, seed=seed), n_buggles=founders, episodes=rounds,
                              seed=seed, run_seed=rs, faulty=faulty, seasons=seasons,
                              growth=grow, probation=probation,
                              ceiling=max(ceiling, founders), write_log=False, log_path=LOG)

        self.sim = make(growth, run_seed)
        self.base = make(False, self.sim.run_seed) if (compare and growth) else None
        self.sim.baseline = self.base            # the log compares with the fixed team
        self.sim.log = RunLog(LOG, every=10)
        self.sim.log.header(self.sim)
        self.t0 = time.monotonic()
        self.finished = self.base_done = self.footer_written = False
        self.retired_at: dict = {}               # name -> tick count when it retired
        self.ticks = 0                           # ticks run in all, for fading
        self.flash_until = 0
        self.flash_cells: set = set()
        self.flashes_seen = 0
        self.sim.start_episode(1)
        self._note_flashes()
        if self.base:
            self.base.start_episode(1)
        else:
            self.base_done = True

    # ---- stepping ------------------------------------------------------
    # One tick of a simulation, starting the next round when one ends. Returns True
    # when the last round is over.
    def _advance(self, sim):
        sim.step()
        if sim is self.sim:
            self.ticks += 1
        if sim.episode_done:
            before = {m.name for m in sim.buggles if m.retired is not None}
            sim._end_episode()
            if sim is self.sim:
                for m in sim.buggles:
                    if m.retired is not None and m.name not in before:
                        self.retired_at[m.name] = self.ticks
            if sim.episode >= sim.n_episodes:
                return True
            sim.start_episode(sim.episode + 1)
            if sim is self.sim:
                self._note_flashes()
        return False

    # Remember the squares the seasons changed this round, to light them up.
    def _note_flashes(self):
        new = self.sim.flashes[self.flashes_seen:]
        self.flashes_seen = len(self.sim.flashes)
        if new:
            self.flash_cells = set()
            for _r, _kind, where in new:
                if isinstance(where[0], tuple):
                    self.flash_cells |= set(where)
                else:
                    self.flash_cells.add(where)
            self.flash_until = self.ticks + FLASH_TICKS

    # Advance the main run by n ticks (the page chooses n from the speed setting).
    def tick(self, n=1):
        for _ in range(int(n)):
            if self.finished:
                break
            self.finished = self._advance(self.sim)
        return self.finished

    # Run to the end of the current round at once.
    def skip_round(self, limit=200000):
        start = self.sim.episode
        for _ in range(limit):
            if self.finished or self.sim.episode != start:
                break
            self.finished = self._advance(self.sim)

    # Advance the comparison run a little. The page calls this repeatedly after the
    # main run ends, so the browser stays responsive.
    def base_work(self, ticks=400):
        for _ in range(int(ticks)):
            if self.base_done:
                break
            self.base_done = self._advance(self.base)
        return self.base_done

    # ARTICLE 1. The page's Stop button. Loom Maze stops at once, keeps its record
    # whole and writes the open questions into the log.
    def stop(self):
        if self.footer_written:
            return
        self.sim.stop()
        self.finished = self.base_done = True
        self.sim.baseline = None                  # the comparison never finished
        self.sim.complete = False
        self.sim.finish(time.monotonic() - self.t0)
        self.footer_written = True

    # When both runs are done, write the log's closing section.
    def finalize(self):
        if self.finished and self.base_done and not self.footer_written:
            self.sim.complete = True
            self.sim.finish(time.monotonic() - self.t0)
            self.footer_written = True
        return self.footer_written

    def close(self):
        if not self.footer_written and self.sim.log:
            self.sim.log.close()

    # ---- what the page shows -------------------------------------------
    # The maze as HTML. Each square is 3 characters wide; every row is two lines,
    # the wall above it and the row itself, as in the terminal version.
    def maze(self):
        sim = self.sim
        m, board = sim.maze, sim.board
        here: dict = {}
        for b in sim.living:
            if b.status != AT_GOAL:
                here.setdefault(b.pos, []).append(b)
        fading = []
        for name, t in self.retired_at.items():
            left = 1 - (self.ticks - t) / FADE_TICKS
            if left > 0:
                fading.append((sim.by_name[name], left))
        ghosts = {b.pos: (b, left) for b, left in fading if b.pos not in here}
        questions = {q.target: q for q in sim.society.open_questions()}
        route = set(sim.route_path[1:])
        route_cls = "route" if sim.route_turns is not None else "partial"
        flash = self.flash_cells if self.ticks < self.flash_until else set()

        def cell(c) -> str:
            cls = []
            if c in m.mud:
                cls.append("mud")
            if c in flash:
                cls.append("flash")
            group = here.get(c)
            if group and len(group) > 1:
                text, style = "*", ""
                cls.append("b")
            elif group:
                text, style, extra = self._member(group[0])
                cls += extra
            elif c in ghosts:
                b, left = ghosts[c]
                text, style, extra = self._member(b)
                cls += extra
                style += f"opacity:{left:.2f};"
            elif c == m.start:
                text, style = "S", ""
                cls.append("b")
            elif c == m.goal:
                text, style = "G", ""
                cls.append("b")
            elif c in questions:
                text, style = "!", ""
                cls.append("q")
            elif c in route:
                text, style = ".", ""
                cls.append(route_cls)
            elif c in board.dead_ends:
                text, style = "x", ""
                cls.append("dead")
            elif c in board.claims:
                text, style = "?", ""
                cls.append("claim")
            elif c in m.mud:
                text, style = "~", ""
            else:
                text, style = " ", ""
            attr = f' class="{" ".join(cls)}"' if cls else ""
            attr += f' style="{style}"' if style else ""
            return f"<span{attr}> {text} </span>" if attr else f" {text} "

        lines = []
        for y in range(m.height):
            top, mid = "+", ""
            for x in range(m.width):
                top += ("   " if y > 0 and m.passable((x, y - 1), (x, y)) else "---") + "+"
                left_open = x > 0 and m.passable((x - 1, y), (x, y))
                mid += (" " if left_open else "|") + cell((x, y))
            lines += [top, mid + "|"]
        lines.append("+" + "---+" * m.width)
        return "\n".join(lines)

    # The symbol, inline style and classes for one member.
    def _member(self, b):
        cls = ["b"]
        style = ""
        if b.role == "founder":
            style = f"color:{FOUNDER_COLORS[b.index % len(FOUNDER_COLORS)]};"
        else:
            cls.append(b.role)
        if b.name in self.sim.board.silent:
            cls.append("hollow")
        return b.symbol, style, cls

    # The panel beside the maze, as HTML.
    def panel(self):
        sim, board, soc = self.sim, self.sim.board, self.sim.society
        out = []
        rt = sim.route_turns
        if rt is not None:
            route = (f"Learned route: <b>{rt}</b> turns (+{rt - sim.fastest_turns}), "
                     f"fastest {sim.fastest_turns}")
        else:
            route = f"No complete route yet. Fastest possible: {sim.fastest_turns}"
        out.append(f"<div>Round <b>{sim.episode}</b> of {sim.n_episodes}, tick {sim.tick}"
                   f"{'. Stopped.' if sim.stopped else ''}</div>")
        out.append(f"<div>{route}</div>")
        out.append(self._season_html())
        out.append(f"<div>Members: <b>{soc.size()}</b> of a ceiling of {soc.ceiling}. "
                   f"Born {len(soc.born)}, retired {len(soc.retired)}. "
                   f"Open questions: <b class='q'>{len(soc.open_questions())}</b></div>")
        # The members.
        rows = ["<tr><th>Who</th><th>Role</th><th>Trust</th><th>Sensor</th><th>Now</th></tr>"]
        for b in sim.buggles:
            if b.retired is not None and b.name not in self._recently_retired():
                continue
            sym, style, cls = self._member(b)
            name = f"<span class='{' '.join(cls)}' style='{style}'>{esc(b.name)}</span>"
            t = board.trust(b.name)
            trust_cls = "low" if t < 0.5 else ""
            sensor = "<span class='low'>faulty</span>" if b.faulty else "fine"
            if b.retired is not None:
                now = f"retired round {b.retired}"
            elif b.name in board.silent:
                now = f"probation, {board.confirmations.get(b.name, 0)} of " \
                      f"{soc.probation_checks} checks"
            elif b.mission is not None:
                now = f"looking into question {b.mission.qid}"
            elif b.status == AT_GOAL:
                now = "at the finish"
            else:
                now = "exploring"
            row_cls = " class='gone'" if b.retired is not None else ""
            rows.append(f"<tr{row_cls}><td>{name}</td><td>{ROLE_WORDS[b.role]}</td>"
                        f"<td class='{trust_cls}'>{t:.0%}</td><td>{sensor}</td>"
                        f"<td>{esc(now)}</td></tr>")
        out.append("<table class='members'>" + "".join(rows) + "</table>")
        # The open questions, newest first.
        qs = soc.open_questions()[-4:][::-1]
        if qs:
            items = []
            for q in qs:
                who = f" {q.member} is looking." if q.member else ""
                why = q.stays_open_because or ""
                items.append(f"<li><b>Question {q.qid}</b> ({q.kind}): {esc(q.why)}.{who}"
                             f"{' <i>' + esc(why) + '.</i>' if why and not q.member else ''}</li>")
            out.append("<div class='h'>Open questions</div><ul class='qs'>" + "".join(items)
                       + "</ul>")
        # The latest events.
        # (The per-round readings of faulty sensors are left to the log.)
        events = [e for e in soc.events if e[1] != "faulty"][-5:][::-1]
        if events:
            out.append("<div class='h'>Latest</div><ul class='ev'>"
                       + "".join(f"<li>{esc(t)}</li>" for _r, _k, t in events) + "</ul>")
        return "\n".join(out)

    # THE MAZE'S CHANGES, for the person watching (the buggles are never told): how
    # many seasons there are, when the next is due, and every change so far, newest
    # first. A change made this round or the last is marked as new.
    def _season_html(self):
        sim = self.sim
        rounds = sim.seasons.rounds
        if not rounds:
            return "<div class='seasons'>Maze changes: none in this run. The maze holds still.</div>"
        done = [r for r in rounds if r <= sim.episode]
        ahead = [r for r in rounds if r > sim.episode]
        head = (f"Maze changes: <b>{len(done)}</b> of {len(rounds)}. "
                + (f"Next at round {ahead[0]}." if ahead else "No more to come.")
                + " The buggles are not told.")
        items = []
        for r, text, before, after in reversed(self.change_list()):
            new = " class='new'" if sim.episode - r < 2 else ""
            items.append(f"<li{new}><b>Round {r}:</b> {esc(text)}. Fastest trip "
                         f"{before} &rarr; {after} turns.</li>")
        body = "<ul class='changes'>" + "".join(items) + "</ul>" if items else ""
        return f"<div class='seasons'>{head}{body}</div>"

    # Every season so far as [round, what changed, fastest before, fastest after].
    def change_list(self):
        seasons = self.sim.seasons
        out = []
        for r in sorted({c.round for c in seasons.changes}):
            now = [c for c in seasons.changes if c.round == r]
            text = "; ".join(describe(c, seasons.mud_delay) for c in now)
            out.append([r, text[0].upper() + text[1:], now[0].fastest_before, now[-1].fastest_after])
        return out

    # The latest season, as JSON, for the banner over the maze.
    def last_change(self):
        changes = self.change_list()
        return json.dumps(changes[-1] if changes else None)

    def _recently_retired(self):
        return {n for n, t in self.retired_at.items() if self.ticks - t < FADE_TICKS * 3}

    # The constitution's blocks since block number `start`, as [article, sentence].
    def blocks(self, start=0):
        return json.dumps([[b.article, f"Round {b.round}: {b.sentence()}"]
                           for b in self.sim.society.constitution.blocks[int(start):][-50:]])

    def block_count(self):
        return len(self.sim.society.constitution.blocks)

    def status(self):
        s, b = self.sim, self.base
        return {
            "round": s.episode, "rounds": s.n_episodes, "tick": s.tick,
            "finished": self.finished, "footer": self.footer_written,
            "base_round": b.episode if b else 0, "base_done": self.base_done,
            "route": s.route_turns, "fastest": s.fastest_turns,
            "flashes": len(s.flashes), "stopped": s.stopped,
            "seasons": len(s.seasons.rounds),
            "next_season": next((r for r in s.seasons.rounds if r > s.episode), 0),
            "run_seed": s.run_seed, "faulty": ", ".join(s.faulty_pair),
            "open": len(s.society.open_questions()),
        }

    def log_text(self):
        with open(LOG, encoding="utf-8") as f:
            return f.read()

    def record_text(self):
        return json.dumps(self.sim.record())


# The constitution's text as HTML, one paragraph per article, for the page's panel.
def constitution_html():
    out = []
    for para in CONSTITUTION.strip().split("\n\n"):
        first = para.split(".", 1)[0]
        n = int(first) if first.isdigit() else 0
        if para.startswith("The Constitution"):
            out.append(f"<h3>{esc(para)}</h3>")
        elif n:
            title, rest = para.split(". ", 1)[1].split(". ", 1) if ". " in para else (para, "")
            out.append(f"<p data-article='{n}' title='Article {n}: {esc(ARTICLE_NAMES[n])}'>"
                       f"<b>{n}. {esc(title)}.</b> {esc(rest)}</p>")
        else:
            label, rest = para.split(". ", 1)
            out.append(f"<p><b>{esc(label)}.</b> {esc(rest)}</p>")
    return "\n".join(out)
