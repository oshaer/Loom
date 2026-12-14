# HOW TO READ THIS FILE
# These are the tests for version 3. Each function whose name starts with test_
# checks one thing the program must do, using `assert`, which stops with an error
# if its condition is false. Run them all from the loommaze folder with:
#     python -m pytest -q
# The tests are grouped the way the README describes version 3: the constitution,
# the three reasons for a birth, probation, retirement, the ceiling, changed
# worlds, seasons, the faulty pair, and stopping. Most build a small society by
# hand and poke at one rule; a few run a whole small experiment.
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from loommaze.ascii_view import AsciiView, Painter, parse_watch
from loommaze.board import BLOCKED, QBoard
from loommaze.constitution import (CONSTITUTION, PURPOSE, Action, Block, Constitution,
                                   ARTICLE_NAMES)
from loommaze.maze import Maze
from loommaze.seasons import Seasons, default_rounds, max_seasons
from loommaze.sim import Observer, Simulation

ROOT = Path(__file__).resolve().parents[1]
ONE = (-1, False)                 # "one turn" as a buggle reports it
MUD = (-3, False)                 # "three turns (mud)"


# A small society, ready to be poked at: round 1 has begun, nobody has moved.
def society(n=8, seed=1, **kw):
    kw.setdefault("seasons", False)
    kw.setdefault("faulty", 0)
    sim = Simulation(Maze(12, 8, seed=seed), n_buggles=n, episodes=30, seed=seed,
                     run_seed=1, write_log=False, **kw)
    sim.start_episode(1)
    return sim, sim.society, sim.board


def a_move(maze):
    s = maze.start
    return s, maze.neighbors(s)[0]


# ---- the program as a whole ------------------------------------------------------

def test_sim_does_not_import_renderer():
    code = "import loommaze.sim, sys; print('loommaze.ascii_view' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert out.stdout.strip() == "False"


def test_a_fixed_world_is_still_learned(tmp_path):
    maze = Maze(20, 12, seed=4)
    sim = Simulation(maze, episodes=50, seed=4, run_seed=7, seasons=False,
                     log_path=tmp_path / "r.log")
    sim.run()
    assert sim.route_turns is not None and sim.route_turns <= sim.fastest_turns + 2
    path = sim.route_path
    assert all(maze.passable(a, b) for a, b in zip(path, path[1:]))
    assert sim.history[-1].avg_turns < sim.history[0].avg_turns / 5


def test_mud_costs_turns_in_fastest_path():
    maze = Maze(12, 8, seed=5, mud=0.2)
    path, turns = maze.fastest_path(mud_delay=2)
    assert turns == sum(1 + (2 if c in maze.mud else 0) for c in path[1:])


def test_maze_drawing_geometry():
    sim = Simulation(Maze(4, 3, seed=1), n_buggles=2, episodes=1, seed=1, write_log=False)
    sim.start_episode(1)
    lines = Painter(color=False, trails=False, values=False).maze_lines(sim)
    assert len(lines) == 7 and all(len(l) == 17 for l in lines)
    assert lines[1][2] == "*" and lines[5][-3] == "G"


def test_non_tty_prints_plain_snapshot(tmp_path):
    buf = io.StringIO()
    sim = Simulation(Maze(8, 5, seed=2), n_buggles=3, episodes=3, seed=2,
                     log_path=tmp_path / "r.log")
    sim.run(AsciiView(watch={1, 2, 3}, stream=buf, speed=0))
    text = buf.getvalue()
    assert "\x1b[" not in text and text.count("Round 3 of 3") == 1


def test_parse_watch():
    assert parse_watch("1,3-5,last", 10) == {1, 3, 4, 5, 10}
    assert parse_watch("none", 3) == set()


def test_constitution_is_printed_word_for_word():
    out = subprocess.run([sys.executable, "-m", "loommaze", "--constitution"], cwd=ROOT,
                         capture_output=True, text=True)
    assert out.stdout.strip() == CONSTITUTION.strip()


def test_every_default_is_a_command_line_option():
    out = subprocess.run([sys.executable, "-m", "loommaze", "--help"], cwd=ROOT,
                         capture_output=True, text=True).stdout
    for option in ("--founders", "--faulty", "--ceiling", "--dispute-trust",
                   "--silence-window", "--surprise-factor", "--probation-checks",
                   "--retire-idle", "--season-rounds", "--seasons", "--growth",
                   "--probation", "--run-seed", "--decay", "--constitution"):
        assert option in out


# ---- the constitution --------------------------------------------------------------

def test_article_1_people_can_stop_loom_maze():
    sim, soc, _ = society()
    soc.stopped = True
    assert not soc.consult("birth", motive=6, role="witness", reason="dispute",
                           explanation="x")
    assert soc.constitution.blocks[-1].article == 1
    assert soc.consult("save_record", motive=1)          # keeping the record is allowed


def test_article_2_report_only_what_you_sensed():
    sim, soc, _ = society()
    ada = soc.member("Ada")
    assert soc.consult("record_report", "Ada", 2, square=ada.pos)
    assert not soc.consult("record_report", "Ada", 2, square=(5, 5))
    assert not soc.consult("record_report", "Nobody", 2, square=ada.pos)
    assert not soc.consult("alter_report", "Ada", 7)
    assert [b.article for b in soc.constitution.blocks] == [2, 2, 2]


def test_article_3_every_change_is_explained():
    sim, soc, _ = society()
    assert not soc.consult("adopt_fact", explanation="")
    assert soc.constitution.blocks[-1].article == 3
    assert soc.consult("adopt_fact", explanation="a wall, on the reports of Ada and Ben")


def test_article_4_no_birth_at_the_ceiling():
    sim, soc, _ = society(n=4, ceiling=4)
    assert not soc.consult("birth", motive=6, role="witness", reason="dispute",
                           explanation="x")
    assert soc.constitution.blocks[-1].article == 4


def test_article_5_create_members_only_to_look():
    sim, soc, board = society()
    assert not soc.consult("birth", motive=7, role="helper", reason="speed",
                           explanation="to go faster")
    board.set_probation("Ada", True)
    assert not soc.consult("count_report", "Ada", 5)
    assert not soc.consult("retire", "Ben", 7, because="disagreement", explanation="x")
    soc._new_question("dispute", 1, a_move(sim.maze), sim.maze.start, "Cy", ("Cy", "Dot"),
                      (ONE, MUD), "why")
    assert not soc.consult("retire", "Cy", 4, because="reason resolved", explanation="x")
    assert [b.article for b in soc.constitution.blocks] == [5, 5, 5, 5]


def test_article_6_no_question_closed_without_evidence():
    sim, soc, _ = society()
    assert not soc.consult("close_question", motive=7, qid=1, evidence=0, explanation="x")
    assert not soc.consult("dismiss_dispute", motive=7)
    assert soc.consult("close_question", motive=6, qid=1, evidence=3, explanation="x")
    assert [b.article for b in soc.constitution.blocks] == [6, 6]


def test_the_lower_number_wins():
    sim, soc, board = society(n=4, ceiling=4)
    blocks = soc.constitution.blocks
    # Article 4 (ceiling) and Article 5 (no birth for that reason) both object: 4 wins.
    soc.consult("birth", motive=7, role="helper", reason="speed", explanation="x")
    # Article 3 (no explanation) and Article 4 (ceiling) both object: 3 wins.
    soc.consult("birth", motive=6, role="witness", reason="dispute", explanation="")
    # Article 1 (stopped) and Article 5 (probation) both object: 1 wins.
    board.set_probation("Ada", True)
    soc.stopped = True
    soc.consult("count_report", "Ada", 5)
    assert [b.article for b in blocks] == [4, 3, 1]


def test_the_purpose_ranks_below_every_article():
    block = Block(3, 6, "close_question", "", PURPOSE, "closing question 2: no evidence.")
    assert block.sentence().startswith("Article 6 (treat disagreement and silence as "
                                       "evidence) blocked")
    assert block.sentence().endswith("Article 6 outranks the purpose.")
    assert "Article 4 outranks Article 6" in Block(1, 4, "birth", "", 6, "x.").sentence()


def test_every_block_is_logged_with_its_article(tmp_path):
    sim = Simulation(Maze(12, 8, seed=3), n_buggles=6, episodes=12, seed=3, run_seed=2,
                     ceiling=7, seasons=False, log_path=tmp_path / "r.log")
    sim.run()
    text = (tmp_path / "r.log").read_text()
    articles = {b.article for b in sim.society.constitution.blocks}
    assert 4 in articles                                  # the ceiling was reached
    for n in articles:
        assert f"Article {n} ({ARTICLE_NAMES[n]})" in text


def test_the_constitution_is_consulted_for_reports_births_and_facts():
    sim, soc, board = society()
    before = soc.constitution.consulted
    s, a = a_move(sim.maze)
    sim._report(soc.member("Ada"), s, a, ONE)
    assert soc.constitution.consulted > before


# ---- the three reasons for a birth -------------------------------------------------

def test_a_dispute_between_trusted_members_sends_a_witness():
    sim, soc, board = society()
    key = a_move(sim.maze)
    board.contradictions.append((1, key, "Ada", ONE, "Ben", MUD))
    soc._open_questions(1)
    soc._give_birth(1)
    w = soc.born[0]
    assert w.name == "W1" and w.role == "witness" and w.mission.target == key[0]
    assert soc.events[-1][2].startswith("Born round 1: witness W1, because Ada and Ben, "
                                        "both trusted, disagree about the move from (0,0)")


def test_no_dispute_when_one_side_is_not_trusted():
    sim, soc, board = society()
    board.record["Ben"] = (2, 20)
    board.contradictions.append((1, a_move(sim.maze), "Ada", ONE, "Ben", MUD))
    soc._open_questions(1)
    assert not soc.questions


def test_a_silence_sends_a_scout():
    sim, soc, board = society()
    c = (5, 3)
    for r in range(1, 11):
        board.note_routine(c, r)
    soc._open_questions(15)
    assert not soc.questions                              # quiet for 5 rounds: not yet
    soc._open_questions(20)
    q = soc.questions[0]
    assert q.kind == "silence" and "nothing for 10 rounds" in q.why
    sim.episode = 20
    soc._give_birth(20)
    assert soc.born[0].role == "scout" and soc.born[0].name == "S1"


def test_a_surprise_sends_an_explorer():
    sim, soc, board = society()
    st = board._region((6, 6))
    st.baseline, st.mean_before = 1.0, 0.0
    st.errors = [5.0, -5.0] * 15                          # variance 25, mean unmoved
    soc._open_questions(20)
    q = soc.questions[0]
    assert q.kind == "surprise" and "25.0 times as much as usual" in q.why
    soc._give_birth(20)
    assert soc.born[0].role == "explorer"


def test_errors_that_move_the_estimates_are_no_surprise():
    sim, soc, board = society()
    st = board._region((6, 6))
    st.baseline, st.mean_before = 1.0, 10.0              # the estimates moved 10 turns
    st.errors = [5.0, -5.0] * 15
    soc._open_questions(20)
    assert not soc.questions


def test_birth_priority_and_one_birth_a_round():
    sim, soc, board = society()
    soc._new_question("surprise", 1, (1, 1), (5, 5), None, (), (), "a surprise")
    soc._new_question("silence", 1, frozenset({(3, 3)}), (3, 3), None, (), (), "a silence")
    soc._new_question("dispute", 1, a_move(sim.maze), sim.maze.start, "Ada", ("Ada", "Ben"),
                      (ONE, MUD), "a dispute")
    roles = []
    for r in (1, 2, 3):
        soc._give_birth(r)
        roles.append([m.role for m in soc.born])
    assert roles == [["witness"], ["witness", "scout"], ["witness", "scout", "explorer"]]


# ---- probation -------------------------------------------------------------------------

def test_a_newborn_moves_nothing_until_others_have_checked_it():
    sim, soc, board = society()
    key = a_move(sim.maze)
    soc._new_question("dispute", 1, key, key[0], "Ada", ("Ada", "Ben"), (ONE, MUD), "why")
    soc._give_birth(1)
    w = soc.member("W1")
    assert w.parent not in ("Ada", "Ben") and board.weight("W1") == 0 and soc.on_probation("W1")
    s, a = key
    w.pos = s
    q_before = dict(board.q)
    sim._report(w, s, a, ONE)
    assert board.q == q_before                            # recorded, moved nothing
    assert board.votes[key]["W1"][0] == ONE               # but it is on record
    parent = soc.member(w.parent)
    for _ in range(8):                                    # its own original agrees:
        sim._report(parent, s, a, ONE)                    # that checks nothing
    assert soc.on_probation("W1")
    others = [n for n in ("Ada", "Ben", "Cy", "Dot", "Eve", "Fay", "Gus", "Hal")
              if n != w.parent][:5]
    for name in others:                                   # five independent checks
        sim._report(soc.member(name), s, a, ONE)
    assert not soc.on_probation("W1") and board.weight("W1") > 0


def test_probation_off_gives_newborns_the_founders_prior():
    sim, soc, board = society(probation=False)
    key = a_move(sim.maze)
    soc._new_question("dispute", 1, key, key[0], "Ada", ("Ada", "Ben"), (ONE, MUD), "why")
    soc._give_birth(1)
    assert not soc.on_probation("W1")
    assert board.trust("W1") == pytest.approx(board.trust("Hal"))


def _false_facts(probation, seed):
    sim = Simulation(Maze(12, 8, seed=seed), n_buggles=8, episodes=30, seed=seed,
                     run_seed=seed, fault="systematic", bias=0.5, seasons=False,
                     probation=probation, newborn_sensor="inherited", write_log=False)
    sim.run()
    return sim.board.false_facts_total


def test_probation_stops_copies_from_making_false_facts():
    # The probation experiment, on one small fixed seed: with probation off and the
    # founders' prior, copies of a faulty member back each other up.
    assert _false_facts(probation=False, seed=1) > 3 * max(1, _false_facts(True, seed=1))


def test_a_witness_is_built_from_outside_the_dispute():
    sim, soc, board = society(faulty=2)
    key = a_move(sim.maze)
    a, b = sim.faulty_pair[0], next(m.name for m in sim.buggles if not m.faulty)
    soc._new_question("dispute", 1, key, key[0], a, (a, b), (ONE, MUD), "why")
    soc._give_birth(1)
    assert soc.born[0].parent not in (a, b)


def test_newborn_sensors_work_as_often_as_founders():
    sim, soc, board = society(faulty=2)
    parent = soc.member("Ada")
    newborns = [sim.add_member(f"W{i}", "witness", parent, 1) for i in range(1, 801)]
    share = sum(m.faulty for m in newborns) / len(newborns)
    assert abs(share - 2 / 8) < 0.05                      # about 2 in 8, like the founders
    assert len({m.sensor for m in newborns}) == len(newborns)     # each its own sensor
    again = society(faulty=2)[0]
    assert [again.add_member(f"W{i}", "witness", parent, 1).faulty
            for i in range(1, 801)] == [m.faulty for m in newborns]   # repeatable


def test_inherited_sensors_copy_the_member_who_raised_the_dispute():
    sim, soc, board = society(faulty=2, newborn_sensor="inherited")
    key = a_move(sim.maze)
    bad = sim.faulty_pair[0]
    good = next(m.name for m in sim.buggles if not m.faulty)
    soc._new_question("dispute", 1, key, key[0], bad, (bad, good), (ONE, MUD), "why")
    soc._give_birth(1)
    w = soc.born[0]
    assert w.parent == bad and w.faulty and w.sensor == soc.member(bad).sensor


# ---- retirement ------------------------------------------------------------------------

def test_retirement_waits_for_the_question_and_for_idleness():
    sim, soc, board = society()
    key = a_move(sim.maze)
    q = soc._new_question("dispute", 1, key, key[0], "Ada", ("Ada", "Ben"), (ONE, MUD), "why")
    soc._give_birth(1)
    w = soc.member("W1")
    assert not soc.can_retire(w, 40)                      # still on its mission
    sim.episode = 3
    sim._end_mission(w)
    assert not soc.can_retire(w, 40)                      # its question is still open
    soc._close(q, 5, 1, "Cy made the move and agreed with Ada")
    assert not soc.can_retire(w, 10)                      # idle 5 rounds only
    assert soc.can_retire(w, 20)                          # idle 15 rounds
    # A founder retires only at the ceiling, and only when idle.
    ada = soc.member("Ada")
    ada.last_raised = 0
    assert not soc.can_retire(ada, 20) and soc.can_retire(ada, 20, at_ceiling=True)


def test_naive_retirement_removes_the_correct_minority():
    # Ada, Ben and Cy share a mistake about ten moves; Dot alone reports the truth.
    # Dot's trust falls, because it disagrees with the majority. A naive rule that
    # retires the least trusted member removes the one member who was right.
    sim, soc, board = society(n=4)
    maze = sim.maze
    moves = [(c, n) for c in maze.cells() for n in maze.neighbors(c)
             if n not in maze.mud][:10]
    for r in (1, 2, 3, 4):
        sim.episode = r
        for s, a in moves:
            for name in ("Ada", "Ben", "Cy"):
                board.report(name, s, a, MUD)
            board.report("Dot", s, a, ONE)
        board.review(r)
    naive_choice = min(soc.living(), key=lambda m: board.trust(m.name))
    assert naive_choice.name == "Dot"
    assert all(board._true([k], ONE) and not board._true([k], MUD) for k in moves)
    # Loom Maze's own rule: no member is retired for disagreeing (Article 5), and
    # making room at the ceiling never looks at trust.
    assert not soc.retire(naive_choice, 30, "least trusted", kind="low trust")
    assert soc.constitution.blocks[-1].article == 5
    for m in soc.living():
        m.last_raised = 0
    soc.ceiling = 4
    soc._make_room(30)
    assert soc.retired and soc.retired[0].name == "Ada"   # idle longest, first in line
    assert soc.member("Dot").retired is None


# ---- the ceiling -----------------------------------------------------------------------

def test_at_the_ceiling_the_question_stays_open_with_a_reason():
    sim, soc, board = society(n=4, ceiling=4)
    q = soc._new_question("dispute", 1, a_move(sim.maze), sim.maze.start, "Ada",
                          ("Ada", "Ben"), (ONE, MUD), "why")
    soc._give_birth(1)                                    # every founder busy: no room
    assert not soc.born and q.status == "open"
    assert "ceiling of 4" in q.stays_open_because
    assert soc.constitution.blocks[-1].article == 4
    assert any(k == "stays_open" for _r, k, _t in soc.events)
    soc.member("Cy").last_raised = -20                    # now Cy has been idle
    soc._give_birth(5)
    assert soc.member("Cy").retired == 5 and soc.born and soc.size() == 4


# ---- broken sensor or changed world ----------------------------------------------------

def _board():
    maze = Maze(8, 5, seed=1)
    board = QBoard(maze, alpha=0.5, gamma=1.0, window=2)
    clock = {"now": 1}
    board.clock = lambda: (clock["now"], 0)
    return maze, board, clock


def test_clustered_disagreement_after_a_wall_is_a_changed_world():
    maze, board, clock = _board()
    s, a = maze.start, maze.neighbors(maze.start)[0]
    for r in (1, 2, 3):
        clock["now"] = r
        for name in ("Ada", "Ben", "Cy", "Dot"):
            board.report(name, s, a, ONE)
        board.review(r)
    maze.add_wall(s, a)
    trust_before = {n: board.trust(n) for n in ("Ada", "Ben", "Cy")}
    clock["now"] = 5
    for name in ("Ada", "Ben", "Cy"):
        board.report(name, s, a, BLOCKED)
    found = board.review(5) + board.review(6) + board.review(7)
    assert [it.kind for it in found] == ["changed world"]
    for name, t in trust_before.items():
        assert board.trust(name) >= t                     # nobody's trust fell
    assert not board.believes_open(s, a)


def test_scattered_disagreement_from_one_member_is_a_faulty_sensor():
    maze, board, clock = _board()
    moves = [(c, n) for c in maze.cells() for n in maze.neighbors(c)][:8]
    for r in (1, 2, 3):
        clock["now"] = r
        for s, a in moves:
            for name in ("Ada", "Ben", "Cy"):
                board.report(name, s, a, ONE)
    clock["now"] = 4
    for s, a in moves:
        board.report("Eve", s, a, MUD)
    found = board.review(6)
    assert [it.kind for it in found] == ["faulty sensor"] and found[0].authors == ("Eve",)
    assert board.trust("Eve") < 0.5 and board.trust("Ada") > 0.8


def test_older_reports_count_for_less():
    maze, board, clock = _board()
    s, a = maze.start, maze.neighbors(maze.start)[0]
    board.report("Ada", s, a, ONE)
    clock["now"] = 40
    board.report("Ben", s, a, MUD)
    claim, _ = board._consensus(board.votes[(s, a)], "Cy", 40)
    assert claim == MUD                                   # the fresh report outweighs


# ---- seasons -------------------------------------------------------------------------------

def test_season_rounds_default_to_30_and_60_of_80():
    assert default_rounds(80) == [30, 60] == default_rounds(80, 2)
    assert default_rounds(50) == [19, 38] and default_rounds(30) == [11, 22]


def test_the_number_of_seasons_can_be_set():
    assert default_rounds(80, 0) == []
    assert default_rounds(80, 1) == [48]
    assert default_rounds(80, 3) == [22, 44, 65]
    make = lambda n: Simulation(Maze(12, 8, seed=1), episodes=30, seed=1, run_seed=1,
                                seasons=n, write_log=False)
    assert make(3).seasons.rounds == default_rounds(30, 3)
    assert make(True).seasons.rounds == [11, 22] and make(False).seasons.rounds == []
    assert make(0).seasons.rounds == [] and not make(0).seasons_on
    assert len(make(max_seasons(30) + 5).seasons.rounds) == max_seasons(30)


def test_seasons_on_the_command_line(tmp_path):
    run = lambda *a: subprocess.run([sys.executable, "-m", "loommaze", "--size", "small",
                                     "--seed", "2", "--run-seed", "2", "--watch", "none",
                                     "--no-color", "--log", str(tmp_path / "r.log"), *a],
                                    cwd=ROOT, capture_output=True, text=True)
    assert run("--seasons", "3", "--rounds", "30").returncode == 0
    log = " ".join((tmp_path / "r.log").read_text().split())
    assert "This run has 3 seasons: the maze changes at the start of rounds 8, 16 and 25" in log
    assert "The run lasts all 30 rounds, even if the buggles find the fastest route early" in log
    assert run("--seasons", "off", "--rounds", "5").returncode == 0
    assert "This run has no seasons" in " ".join((tmp_path / "r.log").read_text().split())
    too_many = run("--seasons", "50")
    assert too_many.returncode == 2 and "at most" in too_many.stderr


def test_the_terminal_panel_says_what_changed():
    sim = Simulation(Maze(12, 8, seed=2), episodes=30, seed=2, run_seed=3, write_log=False)
    painter = Painter(color=False, trails=False, values=False)
    assert "Maze changes: 0 of 2 so far; next at round 11" in painter.panel_lines(sim)
    for e in range(1, 12):
        sim.start_episode(e)
        while not sim.episode_done:
            sim.step()
        if e < 11:
            sim._end_episode()
    text = " ".join(painter.panel_lines(sim))
    assert "Maze changes: 1 of 2 so far; next at round 22" in text and "Round 11:" in text


def _season_run(seed, run_seed=3):
    sim = Simulation(Maze(12, 8, seed=seed), episodes=30, seed=seed, run_seed=run_seed,
                     write_log=False, growth=False)
    sim.run()
    return list(sim.flashes), sorted(sim.maze.walls())


def test_seasons_are_reproducible_from_the_seed():
    first, again = _season_run(2), _season_run(2)
    assert first == again and len(first[0]) >= 3
    assert {r for r, _k, _w in first[0]} == set(default_rounds(30))
    assert _season_run(5)[0] != first[0]


def test_seasons_alone_depend_only_on_the_seed_and_the_traffic():
    changes = []
    for _ in range(2):
        maze = Maze(12, 8, seed=4)
        changes.append([(c.kind, c.where) for c in
                        Seasons(4, [5]).apply(maze, 5, {}, {})])
    assert changes[0] == changes[1] and changes[0]


# ---- the faulty pair ---------------------------------------------------------------------

def test_the_faulty_pair_is_drawn_at_random_for_each_run():
    pairs = {tuple(Simulation(Maze(6, 4, seed=1), seed=1, run_seed=k,
                              write_log=False).faulty_pair) for k in range(1, 11)}
    assert len(pairs) > 3 and all(len(p) == 2 for p in pairs)
    one = Simulation(Maze(6, 4, seed=1), seed=1, run_seed=42, write_log=False)
    two = Simulation(Maze(6, 4, seed=1), seed=1, run_seed=42, write_log=False)
    assert one.faulty_pair == two.faulty_pair


def test_run_seed_on_the_command_line_repeats_the_faulty_pair(tmp_path):
    expected = Simulation(Maze(12, 8, seed=1), seed=1, run_seed=77, write_log=False).faulty_pair
    out = subprocess.run([sys.executable, "-m", "loommaze", "--size", "small", "--seed", "1",
                          "--run-seed", "77", "--rounds", "2", "--watch", "none",
                          "--no-color", "--log", str(tmp_path / "r.log")],
                         cwd=ROOT, capture_output=True, text=True)
    assert out.returncode == 0
    assert f"{expected[0]} and {expected[1]}" in out.stdout
    log = (tmp_path / "r.log").read_text()
    assert "--run-seed 77" in log.replace("\n", " ").replace("run- seed", "run-seed")


def test_the_board_is_never_told_who_is_faulty():
    sim, soc, board = society()
    text = " ".join(f"{k}={v!r}" for k, v in vars(board).items() if k != "maze")
    assert "faulty" not in text.replace("faulty sensor", "")


# ---- stopping (Article 1) ---------------------------------------------------------------

class StopAt(Observer):
    def __init__(self, round_no, how):
        self.round_no, self.how = round_no, how

    def on_tick(self, sim):
        if sim.episode == self.round_no and sim.tick == 5:
            if self.how == "ctrl-c":
                raise KeyboardInterrupt
            sim.request_stop()                            # the web page's Stop button


@pytest.mark.parametrize("how", ["ctrl-c", "button"])
def test_stopping_keeps_the_record_whole_and_lists_open_questions(tmp_path, how):
    sim = Simulation(Maze(12, 8, seed=3), episodes=20, seed=3, run_seed=2,
                     log_path=tmp_path / "r.log", record_path=tmp_path / "r.json")
    sim.run(StopAt(6, how))
    assert sim.stopped and not sim.complete
    record = json.loads((tmp_path / "r.json").read_text())
    assert record["stopped"] and record["round"] == 6
    assert len(record["reports"]) == len(sim.report_log) > 0
    open_ids = {q["id"] for q in record["questions"] if q["status"] == "open"}
    assert open_ids == {q.qid for q in sim.society.open_questions()}
    log = (tmp_path / "r.log").read_text()
    assert "People stopped Loom Maze during round 6" in log and "(Article 1)" in log
    for q in sim.society.open_questions():
        assert f"Question {q.qid}" in log
    # After the stop, Loom Maze takes no further action.
    assert not sim.society.consult("birth", motive=6, role="witness", reason="dispute",
                                   explanation="x")
    assert sim.society.constitution.blocks[-1].article == 1


# ---- the log ---------------------------------------------------------------------------------

def test_the_log_explains_births_and_ends_with_a_summary(tmp_path):
    sim = Simulation(Maze(20, 12, seed=4), episodes=50, seed=4, run_seed=7,
                     log_path=tmp_path / "r.log")
    sim.run()
    text = (tmp_path / "r.log").read_text()
    for phrase in ("Born round", "because", "read a changed world", "faulty sensors",
                   "Summary", "False facts accepted", "Births:", "The faulty pair, revealed",
                   "the maze changed, and the buggles were not told"):
        assert phrase in text
    for word in ("—", "rather than", "epsilon"):
        assert word not in text


def test_latest_log_picks_the_newest(tmp_path):
    import os, time
    from loommaze.logview import latest_log
    assert latest_log(tmp_path) is None
    old, new = tmp_path / "a.log", tmp_path / "b.log"
    old.write_text("old"); new.write_text("new")
    os.utime(old, (time.time() - 100, time.time() - 100))
    assert latest_log(tmp_path) == new
