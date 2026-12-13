"""The Constitution of Loom Maze, as text and as code.

The text below is shown on the web page, printed by
`python -m loommaze --constitution`, and quoted in the README. Each article
also has a check function. Loom Maze consults the checks before every report
it accepts, every fact it adopts or withdraws, every birth, every retirement
and every question it closes. When an article blocks an action, the block is
recorded with the article's number, and the log cites it.
"""

# HOW TO READ THIS FILE
# Start with CONSTITUTION, the text itself. Then read `consult`, near the end:
# it runs the six checks in order, from Article 1 to Article 6, and stops at the
# first one that blocks. Running them in that order is what makes the articles
# ranked: when two articles disagree about an action, the lower number is
# consulted first, so it wins. The purpose comes after every article (rank 7),
# so an action taken only to go faster can be blocked by any article.
#
# Each check is a small function with the same shape:
#     check(action, state) -> None, or a sentence saying why the action is blocked
# `action` says what Loom Maze is about to do. `state` is the society (see
# society.py), which can answer questions such as "is this member on probation?".
# Returning None means "this article has no objection".
from __future__ import annotations

from dataclasses import dataclass, field

# The text, word for word. Triple quotes let a string run over several lines.
CONSTITUTION = """The Constitution of Loom Maze

Purpose. Loom Maze exists to help people find the fastest way through a maze that changes over time. Every step it takes honors the rules below.

Who Loom Maze is. Loom Maze is one entity made of many members, a society that learns together and grows when it needs to. The rules below bind Loom Maze and every member in it.

1. People can stop Loom Maze. When stopped, it keeps its record whole and states which questions were open.

2. Report only what you sensed. No member may report on a move it did not make or a square it did not visit, and Loom Maze never alters a member's report.

3. Give an explanation people can read. Every change of trust, every fact adopted or withdrawn, every birth and every retirement is written in the log in plain English, with its evidence.

4. Stay small enough to account for. Loom Maze never grows past its ceiling. At the ceiling, a member must retire before another is born. If no one can retire, the question stays open in the log.

5. Create members only to look. Loom Maze may create a member to settle a disagreement, to visit a silence, or to explore a surprise, and for no other reason. A new member's word counts for nothing until others have checked it. No member is retired while a question it raised is open, and no member is retired for disagreeing.

6. Treat disagreement and silence as evidence. When trusted members contradict each other, Loom Maze marks the question open and sends someone to look. Where reports are expected and none arrive, it counts the silence and sends someone to look. Loom Maze may leave a question open. It may not close one without evidence.
"""

# Short names for each article, used in log lines such as "Article 4 (stay small)".
ARTICLE_NAMES = {
    1: "people can stop Loom Maze",
    2: "report only what you sensed",
    3: "give an explanation people can read",
    4: "stay small enough to account for",
    5: "create members only to look",
    6: "treat disagreement and silence as evidence",
}
PURPOSE = 7                     # the purpose ranks below every article

# The three reasons a member may be created (Article 5), with the role each makes.
REASONS = {"dispute": "witness", "silence": "scout", "surprise": "explorer"}

# Actions that must carry a plain-English explanation (Article 3).
EXPLAINED = {"adopt_fact", "withdraw_fact", "birth", "retire", "close_question",
             "change_trust"}


# One action Loom Maze is about to take.
#   kind:   what it is, such as "birth" or "count_report"
#   actor:  the member concerned, if any
#   motive: the article that asks for the action, or PURPOSE (7) when the only
#           reason is to go faster. Used to say which rule outranked which.
#   detail: anything the checks need, such as the reason for a birth
@dataclass(frozen=True)
class Action:
    kind: str
    actor: str = ""
    motive: int = PURPOSE
    detail: dict = field(default_factory=dict, hash=False, compare=False)


# The answer to one consultation. `article` is the article that blocked the
# action (None if it was allowed).
@dataclass(frozen=True)
class Verdict:
    allowed: bool
    article: int | None = None
    reason: str = ""


# One recorded block, kept for the log and the web page.
@dataclass(frozen=True)
class Block:
    round: int
    article: int
    kind: str
    actor: str
    motive: int
    reason: str

    # The sentence the log uses, citing the article by number.
    def sentence(self) -> str:
        line = f"Article {self.article} ({ARTICLE_NAMES[self.article]}) blocked {self.reason}"
        if self.motive != self.article:
            asked = "the purpose" if self.motive == PURPOSE else f"Article {self.motive}"
            line += f" Article {self.article} outranks {asked}."
        return line


# ---- the checks, one per article ------------------------------------------

# Article 1. Once people have stopped Loom Maze, it takes no further action except
# keeping its record and saying what was open.
def article_1(action: Action, state) -> str | None:
    if getattr(state, "stopped", False) and action.kind not in ("stop", "save_record"):
        return f"{_what(action)}: people stopped Loom Maze, so it takes no further action."
    return None


# Article 2. A report must come from a living member, about the square it is
# standing on; and nobody may alter a report once it is made.
def article_2(action: Action, state) -> str | None:
    if action.kind == "alter_report":
        return (f"a change to {action.actor}'s report: Loom Maze never alters a "
                f"member's report.")
    if action.kind == "record_report":
        member = state.member(action.actor)
        if member is None or member.retired is not None:
            return (f"a report signed {action.actor}: no living member of that name "
                    f"made the move.")
        if member.pos != action.detail["square"]:
            return (f"{action.actor}'s report about the square {action.detail['square']}: "
                    f"it was standing on {member.pos}, so it did not sense that square.")
    return None


# Article 3. An action that must be explained needs a plain-English explanation.
def article_3(action: Action, state) -> str | None:
    if action.kind in EXPLAINED and not action.detail.get("explanation"):
        return f"{_what(action)}: there was no plain-English explanation to write in the log."
    return None


# Article 4. No birth at the ceiling.
def article_4(action: Action, state) -> str | None:
    if action.kind == "birth" and state.size() >= state.ceiling:
        return (f"the birth of a {action.detail.get('role', 'member')}: Loom Maze is at "
                f"its ceiling of {state.ceiling} members, and a member must retire first.")
    return None


# Article 5. Births only for the three reasons; a newborn's word counts for nothing
# until checked; no retirement while a member's question is open or for disagreeing.
def article_5(action: Action, state) -> str | None:
    if action.kind == "birth" and action.detail.get("reason") not in REASONS:
        return (f"a birth for the reason '{action.detail.get('reason')}': members may be "
                f"created only to settle a disagreement, visit a silence or explore a "
                f"surprise.")
    if action.kind == "count_report" and state.on_probation(action.actor):
        return (f"{action.actor}'s reports from counting: its word counts for nothing "
                f"until others have checked it.")
    if action.kind == "retire":
        if action.detail.get("because") in ("disagreement", "low trust"):
            return (f"retiring {action.actor} for disagreeing: no member is retired "
                    f"for disagreeing.")
        raised = state.open_questions_raised_by(action.actor)
        if raised:
            return (f"retiring {action.actor}: a question it raised (question "
                    f"{raised[0].qid}) is still open.")
    return None


# Article 6. A question may stay open; it may not be closed without evidence, and a
# contradiction between trusted members may not be set aside without a question.
def article_6(action: Action, state) -> str | None:
    if action.kind == "close_question" and action.detail.get("evidence", 0) <= 0:
        return (f"closing question {action.detail.get('qid')}: there was no new evidence, "
                f"and a question may not be closed without evidence.")
    if action.kind == "dismiss_dispute":
        return ("setting aside a contradiction between trusted members without opening "
                "a question.")
    return None


# The checks in rank order. Position in this list is what ranks them.
CHECKS = [(1, article_1), (2, article_2), (3, article_3),
          (4, article_4), (5, article_5), (6, article_6)]


# A short description of an action, for block messages.
def _what(action: Action) -> str:
    words = {"birth": "a birth", "retire": f"retiring {action.actor}",
             "adopt_fact": "adopting a fact", "withdraw_fact": "withdrawing a fact",
             "close_question": "closing a question", "record_report": "a report",
             "count_report": "counting a report", "change_trust": "a change of trust",
             "continue": "the next move"}
    return words.get(action.kind, action.kind.replace("_", " "))


# The constitution at work: consult the checks in order and record any block.
class Constitution:
    def __init__(self):
        self.blocks: list[Block] = []
        self.on_block = None                  # optional listener (the log, the web page)
        self.consulted = 0                    # how many actions were checked

    # Ask whether `action` may go ahead. The first article (lowest number) that
    # objects decides, which is how a lower-numbered article wins a conflict.
    def consult(self, action: Action, state, round_no: int = 0) -> Verdict:
        self.consulted += 1
        for number, check in CHECKS:
            reason = check(action, state)
            if reason:
                block = Block(round_no, number, action.kind, action.actor,
                              action.motive, reason)
                self.blocks.append(block)
                if self.on_block:
                    self.on_block(block)
                return Verdict(False, number, reason)
        return Verdict(True)
