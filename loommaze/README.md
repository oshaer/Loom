# Loom Maze, version 3 (loommaze)

The growing society, completed by Katie Dunbar in the spring of 1997 for her dissertation.
Buggles learn to cross a maze with **shared, trust-weighted Q-learning**, as in version 2
(`loomrl`, unchanged). In version 3 the maze changes while they learn, the team becomes a society
that creates members when it needs to know something and retires them when the question is
settled, and everything it does is checked against a short written constitution. The top-level
README describes the ideas and the experiments; this page is a guide to the package.

```
python -m loommaze --size medium               # 20x12 maze, 50 rounds, seasons at rounds 19 and 38
python -m loommaze                             # large 30x18 maze, 80 rounds, seasons at 30 and 60
python -m loommaze --seed 4 --run-seed 7       # repeat a run exactly, faulty pair included
python -m loommaze --probation off             # newborns count at once
python -m loommaze --newborn-sensor inherited  # newborns share their parent's sensor
python -m loommaze --seasons 4                 # four changes, spread evenly over the run
python -m loommaze --growth off --seasons 0    # a fixed team in a fixed maze
python -m loommaze --constitution              # print the constitution
python -m loommaze.experiments                 # the experiments (about three minutes)
python -m pytest -q                            # the tests
```

## What is new in version 3

| idea | where | option |
|---|---|---|
| Seasons: a wall across the busiest route, a shortcut where nobody has been, spreading mud | `seasons.py` | `--seasons`, `--season-rounds`, `--season-mud`, `--mud-spread` |
| Dated reports; older ones count for less | `board.py`, `report` | `--decay` |
| A changed world (clustered disagreement) or a faulty sensor (scattered disagreement) | `board.py`, `review` | `--cluster-window`, `--cluster-min` |
| Births for a dispute (witness W), a silence (scout S) or a surprise (explorer E), one a round | `society.py`, `_open_questions`, `_give_birth` | `--growth`, `--dispute-trust`, `--silence-window`, `--surprise-factor` |
| Each newborn has a sensor of its own, faulty with the founders' chance; a witness is built from a member outside the dispute | `sim.py`, `add_member`; `society.py`, `_birth` | `--newborn-sensor` |
| Probation: a newborn's word counts for nothing until checked by others | `society.py`, `confirm`; `board.py` | `--probation`, `--probation-checks` |
| Retirement when idle and the question is closed; never for disagreeing | `society.py`, `can_retire` | `--retire-idle` |
| A ceiling on the society's size | `society.py`, `_make_room` | `--ceiling` |
| The constitution, with one check per article, consulted in rank order | `constitution.py` | `--constitution` |
| A fresh faulty pair each run, from a run number that is printed and logged | `sim.py` | `--run-seed` |
| Ctrl-C ends the run cleanly, saves the record and logs the open questions (Article 1) | `sim.py`, `run` and `stop` | `--record` |

`--help` lists every option with its default.

## How it learns

| RL term | In Loom Maze |
|---|---|
| agent | each buggle |
| state | the square it stands on |
| action | an open move to a neighbouring square |
| reward | -1 per turn; mud costs extra turns, so extra penalty |
| episode | a round: every buggle starts again at the start |
| Q-table | the notice board, shared by all members |
| exploration | epsilon-greedy random moves, decaying each round |
| optimistic initialisation | untried moves start at 0, so buggles seek them out |

Update after each move: `Q(s,a) += alpha * w * (reward + gamma * max Q(s',.) - Q(s,a))`, where
`w` is the square of the author's trust, and zero while it is on probation.

## Sizes

| `--size` | maze | default rounds | two seasons at |
|---|---|---|---|
| small | 12x8 | 30 | 11, 22 |
| medium | 20x12 | 50 | 19, 38 |
| large (default) | 30x18 | 80 | 30, 60 |
| huge | 48x24 | 150 | 56, 112 |

The large maze needs a terminal about 172 columns wide for maze and panel side by side.
