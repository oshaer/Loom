# Loom Maze

*Created by Katie Dunbar on November 18, 1996. This is a version from 2026.*

**Run it in your browser:** https://oshaer.github.io/Loom/

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/oshaer/Loom)

## About Katie Dunbar

Katie Dunbar is a fictional character in *Weaving Wonder*, a novel by Orit Shaer. In the novel,
she graduates from Wellesley College in 1990 and completes her PhD at MIT in 1997, with Loom as
her dissertation project. The history described here belongs to the novel; the program itself is
real and can be run.

## The program

Katie wrote Loom Maze, the first version of Loom, in the fall of 1996, as a doctoral student at the MIT AI
Lab, to study how a group of learning programs should decide whose reports to believe. In Loom Maze,
eight agents, which she called buggles, learn by trial and error to cross a maze. Each turn
carries a small penalty, so a buggle does well only by reaching the finish quickly, and everything
the buggles learn is recorded on a single shared board.

The buggles learn by Q-learning, a method in which an agent keeps an estimate, for every
situation and every action available in it, of the total reward it can expect after taking that
action [18]. After each action, the agent moves its estimate toward the reward it received plus
its best estimate for the situation it reached, and with enough experience the estimates come to
describe the best course of action.

Two of the buggles have faulty sensors that corrupt what they report about the maze, and the
team is never told which two. The board therefore checks each report against what other buggles
reported for the same move, keeps a record of how often each buggle's reports have agreed with
the rest, and weighs every report by that record. Each run ends with a plain-English log that
records how much the team came to trust each buggle and compares the outcome with a naive board
that accepts every report.

Katie completed a third version in the spring of 1997, for her dissertation. In it the maze
changes while the buggles learn, and the team becomes a society that creates new members when
it needs to know something, retires them when the question is settled, and runs under a short
written constitution.

## Version 3: the growing society (spring 1997)

Version 3 lives in `loommaze/`. Run it with `cd loommaze && python -m loommaze --size medium`.

### Seasons

A maze that never changes lets a team learn it once and stop paying attention. In version 3 the
maze changes during a run, and nobody tells the buggles. Each change happens at the start of a
*season* round, and the maze holds still in between. `--seasons N` sets how many seasons a run
has (0 for none). They are spread evenly: the run is cut into 3N + 2 equal parts, which gives the
team three parts to learn before the first change, three between changes, and two after the last
change to recover. The default is two seasons, three eighths and six eighths of the way through:
rounds 30 and 60 of the 80-round large maze, and rounds 19 and 38 of the 50-round medium maze. A
short run holds fewer, because each change must leave the team at least two rounds. Each season
does three things. A wall appears across the route the team has used most.
A wall disappears somewhere nobody has visited lately, which opens a shortcut that only an
explorer will find. One square on the route turns to mud that costs three extra turns, and with
`--mud-spread` the mud can spread along the route one square a round. Every change is drawn from
the maze number, so the same maze number and run number give the same seasons. `--seasons 0`
(or `off`) turns them off, and `--season-rounds 20,45` puts them at exact rounds.

### How long a run lasts

A run always lasts its full number of rounds: 30 for the small maze, 50 for the medium, 80 for
the large and 150 for the huge (`--rounds` sets any other number). It does not stop when the
buggles find the fastest route, for two reasons. Nobody tells them the fastest route, so they
cannot know when they have found it; only the program, acting as referee, knows the answer, and
it uses it only to judge. And the maze may change later, so a route that is fastest now may be
blocked at the next season. The log notes the round when the learned route first matched the
fastest possible one, and the round it matched again after each change.

The referee finds the fastest possible route with Dijkstra's algorithm on the real maze, at the
start and again after every change. The buggles' own route is the one their shared estimates
point to: from the start, take the move with the best estimate, and repeat. When the two have the
same length, the buggles have learned the fastest way through without being told it.

On the web page, a banner over the maze says what changed whenever a season comes, and the panel
keeps a list of every change so far, with the fastest possible trip before and after. The
terminal panel shows the same, more briefly.

### A broken sensor or a changed world

When a buggle's report disagrees with the record, there are two explanations, and they call for
opposite responses. Either the buggle's sensor is faulty, and its trust should fall, or the world
has changed, and the record should give way. In version 2 every disagreement counted against the
reporter. Version 3 dates every report with its round, lets older reports count for less (each
round multiplies a report's weight by 0.95, set with `--decay`), and waits two rounds before
judging a disagreement. If several members, from separate lines (see probation, below), disagree
with an established record at the same place, starting at the same time, and together they are
trusted enough to make a fact, the board reads a changed world: the old reports there age out
and nobody's trust falls. If the disagreement stays scattered, one member against everyone in
many places, the board reads a faulty sensor, and that member's trust falls. The log says which
reading it made, where, and on whose reports.

### Three reasons to create a member

The society may create a member for three reasons only, and each makes a member with one job.

- **Dispute.** Two members whose trust is at least 0.6 contradict each other about the same move.
  The society opens a question and creates a witness (`W`), which travels the best known route
  to the disputed square, makes the move itself, reports, and then joins the ordinary work.
- **Silence.** A square or corridor that was reported on in each of ten rounds goes quiet for ten
  rounds. The society creates a scout (`S`) to go and look.
- **Surprise.** In one region of the maze, the spread of the board's errors this round is more
  than twice its usual size, while the region's estimates have barely moved. Something there is
  not what the board thinks. The society creates an explorer (`E`), which explores the region
  until the errors settle.

At most one member is born each round. When several questions wait, a dispute comes first, then
a silence, then a surprise. A newborn is built from the member the society trusts most. A
witness is built from the most trusted member outside the dispute, neither one of its two sides
nor a copy of either, so that it comes to the question as an outsider. Each newborn gets a sensor
of its own, which works with the same chance as a founder's: with eight founders and two faulty,
a newborn's sensor is faulty one time in four. Nobody in the society is told which. The log
records every birth with its reason and evidence, for instance: "Born round 1: witness W1,
because Eve and Hal, both trusted, disagree about the move from (0,0) east: Eve reported one
turn, Hal reported 3 turns (mud). It was built from Gus and has a sensor of its own."

An earlier design built a witness from the member whose report raised the dispute, with that
member's sensor. Early in a run the faulty founders still look trusted, so they raised most of
the first disputes, and most of the first witnesses came out as faulty copies of them. That
design is kept as `--newborn-sensor inherited`, because it is the hardest test of probation (see
the experiments below).

### Probation

A society that can create members can create members who agree with each other. If copies of a
faulty member, sharing its sensor, counted at once, they could vote its mistakes into fact. With
sensors of their own, newborns rarely agree this way, but probation does not depend on that. A
newborn starts on probation: its reports are recorded and checked, and they move nothing, until other members'
reports have agreed with its own five times (`--probation-checks`). Agreement from the member it
was built from, or from another copy of that member, does not count as a check. A newborn also
starts from a doubtful record (one agreement and two disagreements), where a founder starts from
a trusting one (six and three). With probation on, copies of the same member also count once
between them when the board weighs support for a fact or settles a dispute. `--probation off`
removes all of this: newborns count at once, with the founders' record.

### Retirement and dissent

A newborn retires when the question it was born for is closed and it has been idle for fifteen
rounds (`--retire-idle`). A founder retires only when the society is at its ceiling and needs
room, and only if it has been idle. No member is retired while a question it raised is still
open, and no member is ever retired for disagreeing or for low trust. A member with low trust
stays, and its reports stay on record. This matters because the member who disagrees with
everyone is sometimes the one who is right. The tests build such a case: three members share a
mistake about ten moves and one member reports the truth. The truthful member's trust falls,
and a rule that retired the least trusted member would remove it. Loom Maze's rule does not.

### The ceiling

The society never grows past sixteen members (`--ceiling`). At the ceiling, a member must retire
before another is born. If nobody can retire, the question stays open, and the log says why.

### The constitution

Katie first called these "the rules of the board." She renamed them after describing the project
to two friends who were in law school. They pointed out that her document did what a
constitution does: it defined one entity, Loom Maze, made of many members, and it bound that
entity's power over its members and over the people who run it. They also asked questions the
document did not answer. Who consented to these rules? Who can amend them? And when the words
and the code disagree, who judges? Katie kept the name and left those questions open.

The constitution is in `loommaze/loommaze/constitution.py`, word for word, with one check
function for each article. Loom Maze consults it before every report it accepts, every fact it
adopts or withdraws, every birth and every retirement. The articles are ranked by number: when
two disagree, the lower number wins, and the purpose ranks below every article, so an action
taken only to go faster can be blocked by any of them. Every block is written in the log with
the article's number. `python -m loommaze --constitution` prints the text, and the web page shows
it beside the maze. Here it is in full:

> **The Constitution of Loom Maze**
>
> Purpose. Loom Maze exists to help people find the fastest way through a maze that changes over time. Every step it takes honors the rules below.
>
> Who Loom Maze is. Loom Maze is one entity made of many members, a society that learns together and grows when it needs to. The rules below bind Loom Maze and every member in it.
>
> 1. People can stop Loom Maze. When stopped, it keeps its record whole and states which questions were open.
>
> 2. Report only what you sensed. No member may report on a move it did not make or a square it did not visit, and Loom Maze never alters a member's report.
>
> 3. Give an explanation people can read. Every change of trust, every fact adopted or withdrawn, every birth and every retirement is written in the log in plain English, with its evidence.
>
> 4. Stay small enough to account for. Loom Maze never grows past its ceiling. At the ceiling, a member must retire before another is born. If no one can retire, the question stays open in the log.
>
> 5. Create members only to look. Loom Maze may create a member to settle a disagreement, to visit a silence, or to explore a surprise, and for no other reason. A new member's word counts for nothing until others have checked it. No member is retired while a question it raised is open, and no member is retired for disagreeing.
>
> 6. Treat disagreement and silence as evidence. When trusted members contradict each other, Loom Maze marks the question open and sends someone to look. Where reports are expected and none arrive, it counts the silence and sends someone to look. Loom Maze may leave a question open. It may not close one without evidence.

Article 1 is concrete. Ctrl-C in the terminal, or the Stop button on the web page, ends the run
at once. Loom Maze takes no further action, saves its record (every report as it was made, every
member, every question and every block), and the log lists the questions that were open.

### What the experiments found

`python -m loommaze.experiments` runs two experiments and prints the tables below. It takes
about three minutes on a laptop. These are the results it printed for this version.

**Experiment 1: seasons.** Ten runs of the large maze (30 by 18, 80 rounds), each with its own
maze number and run number, so each has its own faulty pair. The maze changes at rounds 30 and
60. A fixed team of eight, the growing society, and the growing society without probation run
on the same mazes. "Recovered" counts the runs in which the board's route came within two turns
of the new fastest trip before the next change or the end, with the median number of rounds it
took. "Excess" is the founders' average trip minus the fastest possible trip, over the five rounds
before each change and before the end.

```
Recovered
                                        after 30              after 60
  fixed team                  8 of 10, median 14     2 of 10, median 3
  growing society              6 of 10, median 9     1 of 10, median 8
  growing, no probation       8 of 10, median 10  2 of 10, median 17.5

Excess turns per trip (mean over runs)
                            rounds 25-29  rounds 55-59  rounds 76-80
  fixed team                        76.5           7.7          32.1
  growing society                   39.3           4.3          27.3
  growing, no probation             39.5           4.1          19.7

The society (mean per run)
                           false facts  births    W    S    E  faulty  retired  founders  open Qs
  fixed team                       1.3     0.0  0.0  0.0  0.0     0.0      0.0       0.0      6.1
  growing society                  2.7    21.6 13.2  6.9  1.5     5.9     17.8       2.3      5.5
  growing, no probation            3.2    23.7 14.3  7.4  2.0     6.1     18.5       3.9      4.5
  (faulty: newborns whose sensor was faulty; founders: founders retired to make
  room at the ceiling; open Qs: questions still open at the end of the run)
```

Read plainly: the growing society learned the large maze faster than the fixed team before the
first change (39.3 extra turns per trip against 76.5), probably because its witnesses and scouts
keep exploring while the founders settle on a route. After the first change it recovered in 6 of
10 runs, against 8 for the fixed team, though faster when it did (a median of 9 rounds against
14). After the second change all three did badly: within the twenty rounds left, the growing
society brought its route back within two turns of the new fastest trip in 1 run of 10, the fixed
team in 2. By the end its founders' trips were 27 extra turns longer than the fastest, a little
better than the fixed team's 32. The cause of the poor second recovery has not been traced. A
likely one is that the second season's shortcut lies far from where the team goes, while the
society is near its ceiling and its explorers are still busy with earlier surprises.

Growth cost some accuracy: the growing society accepted 2.7 false facts per run against 1.3 for
the fixed team, and 3.2 without probation. About one newborn in four drew a faulty sensor (5.9 of
21.6 per run), as intended.

These results are for the current design, where newborns get sensors of their own. An earlier
design, where a witness was a copy of the member who raised the dispute, learned faster before
the first change (16.6 extra turns per trip) and recovered from it in 8 of 10 runs, but accepted
more false facts (3.3 per run, and 5.9 without probation), and most of its first witnesses were
faulty copies of the faulty founders. Recovery after a change is the weakest part of this version,
and these numbers say so.

**Experiment 2: probation.** This is the test of whether created members who agree with each
other can make false claims into facts. With the default faulty sensors, which garble at random,
copies of a faulty member disagree with each other as often as with anyone else, so there is
nothing for them to agree on. This experiment therefore gives the faulty pair systematic faults
(`--fault systematic --bias 0.5`): on half the squares they always misread mud and always see a
dead end. The growing societies here use `--newborn-sensor inherited`: each witness is a copy of
the member who raised the dispute and shares its sensor, so copies of the faulty founders share
their mistakes. This is a stress test; by default newborns get sensors of their own. Eight small
mazes, 30 rounds, no seasons.

```
                             first false fact  by round 10  in 30 rounds  births
  naive board (version 2)             round 1        811.4        1442.6     0.0
  fixed team                          round 2          2.9           3.0     0.0
  growing society                   round 2.5          7.5           9.0    10.0
  growing, no probation             round 2.5         18.4          81.4    11.5
  (first false fact: median round of the first false fact accepted, over the runs
  that accepted one; the other columns are means per run)

  Totals per run:
  naive board (version 2)   1376 1426 1862 1479 1107 1432 1808 1051
  fixed team                6 3 2 1 1 2 1 8
  growing society           17 4 2 7 23 2 11 6
  growing, no probation     268 14 85 48 57 39 66 74
```

With probation off and newborns given the founders' record, copies of the faulty members backed
each other up, and the society accepted 81 false facts per run on average, nine times as many as
with probation on (9.0) and 27 times as many as the fixed team (3.0). By round 10 the gap was
already 18.4 against 7.5. Probation did not bring the growing society all the way back to the
fixed team: its witnesses settle disputes, and some rulings go the wrong way before the faulty
members' trust has fallen. The comparison with the naive board of version 2 runs the other way
from what one might expect. The naive board believes every claim at once, so it accepted far
more false facts (1,443 per run) and accepted them sooner than any society with trust. Growth
without probation is dangerous next to a trusting team; it is still much safer than a board that
does not weigh its sources at all.

## What it contributed, in 1997 terms

By 1996, Q-learning was well established [18], and agents could already learn together by sharing
a single table of estimates [17]. Cooperation was known to speed learning, for instance when agents
learn by watching one another [20, 21], and a survey published that year summarized the field [4].
This work assumed that every agent reported accurately and that the world held still. Katie asked
how a group should learn when some of its members are wrong, no one knows which, and the world
itself may change.

1. **Trust learned from evidence.** A buggle's standing is the share of its reports that agree
   with what other buggles observed, and each report changes the shared estimates in proportion
   to that standing. Shared tables [17] and cooperative learners [20, 21] treated every partner as
   reliable. Marsh had formalized trust for artificial agents [7], and the Byzantine Generals
   result showed that a group can agree despite traitors only while fewer than a third are
   traitors [6]. Loom applies trust to the way reinforcement learners pool their experience, and
   keeps its faulty members below that bound by counting copies of a member once.
2. **Facts beside estimates.** The board holds explicit claims, such as "this square is a dead
   end" or "there is a wall here," alongside the learned estimates. A claim becomes a fact only
   when trusted members support it, and any trusted member that reaches the place checks it. This
   brings the blackboard architecture of Hearsay-II [2] together with Q-learning.
3. **A broken sensor or a changed world.** Sutton's Dyna experiments had shown learners in mazes
   where a wall appears or a shortcut opens [15], and the 1996 survey treated a changing world as
   an open problem [4]. Both assumed the learner's own senses were sound. Loom tells the two
   failures apart: disagreement clustered in place and time means the world changed, and scattered
   disagreement from one member means its sensor is faulty.
4. **Growth for the sake of knowledge.** Organizations of production systems could already
   divide and merge agents to balance their load [3], networks could add units when an input was
   novel [12], and curious learners could seek out what they could not yet predict [13]. Loom
   creates a member only when it has a question about the world that nobody can answer: a dispute,
   a silence or a surprise. Each member is born with that question and retires when it is closed.
5. **Growth that cannot buy agreement.** A society that can create members can create members who
   agree. Loom's newborns count for nothing until members outside their own line have checked
   them, and copies of one member count once. Five years later, Douceur named the general danger
   the Sybil attack: one party posing as many to outvote the rest [1]. The probation experiment
   above measures what Loom's guard is worth.
6. **Protection for dissent.** Voting schemes, the Byzantine bound [6] among them, assume the
   majority is right. Loom keeps the minority. No member is retired for disagreeing or for low
   trust, and its reports stay on record, because after the world changes the dissenter is
   sometimes the only member who is right.
7. **A constitution for a society that grows.** Weld and Etzioni had taken Asimov's First Law of
   Robotics as a call to arms for planners that must not cause harm [19], and Shoham and
   Tennenholtz had shown how social laws, designed in advance, can keep a fixed group of agents
   out of each other's way [14]. Minsky had argued that much of what experts know is knowing what
   not to do [10]. Loom's constitution binds a society that creates its own members: it limits
   when the society may grow and how large it may become, and it binds members not yet born. Its
   six articles are ranked, every action is checked against them in order, and every block is
   logged with the article that made it. Several of the contributions above are its articles at
   work: the explanations follow from Article 3, probation and the protection of dissent from
   Article 5. Article 1 gives the people who run Loom the right to stop it with its record whole.
8. **Explanation for readers outside the field.** Expert systems of the 1980s had made explanation
   part of AI, justifying their advice by describing how it was derived [16]. Learning systems
   rarely offered a comparable account, because what they learned was held in tables of numbers.
   Loom's log explains in plain English every change of trust, every fact, every birth and every
   retirement, each with its evidence, and it compares the society with a fixed team on the same
   maze, so the effect of growth can be seen directly.

The closest contemporary work is Maja Matarić's research on reinforcement learning in groups of
robots, published in 1997 [8, 9]. The grid-world setting follows Sutton's Dyna experiments [15],
and Koenig and Simmons had analyzed how quickly Q-learning reaches a goal in worlds of this
kind [5]. Article 1, the right to stop the program, was later studied as a property of learning
agents in its own right [11].

## Three versions

| folder | what it is | run it |
|---|---|---|
| `bugglemaze/` | Version 1. Buggles follow fixed rules and share dead ends and the best route on a bulletin board; there is no learning and no trust. | `cd bugglemaze && python -m bugglemaze` |
| `loomrl/` | Version 2 (fall 1996): shared Q-learning, with trust learned from evidence and facts verified by trusted buggles. | `cd loomrl && python -m loomrl --size medium` |
| `loommaze/` | Version 3 (spring 1997), the dissertation version: a growing society in a maze that changes, under a written constitution. | `cd loommaze && python -m loommaze --size medium` |
| `web/` | Versions 3 and 2 in a web browser, running the same Python code through Pyodide. Version 3 is `web/index.html` and version 2 is `web/v2/index.html`; each page links to the other. | open `web/index.html`, or the link above |

The terminal versions require Python 3.10 or later and no other software. Each writes a
plain-English log to a `logs/` folder, and `--help` lists every option.

To read a log, use the **Show log** button on the web page, which can be opened at any point
during a run. In the terminal, versions 2 and 3 offer to open the log when a run ends;
`python -m loommaze --view-log` opens the most recent log, and `--view-log PATH` opens any other.

### Running version 3

```
cd loommaze
python -m loommaze --size medium                 # 20x12 maze, 50 rounds, seasons at 19 and 38
python -m loommaze                               # large 30x18 maze, 80 rounds, seasons at 30 and 60
python -m loommaze --seed 4 --run-seed 7         # repeat a run exactly, faulty pair included
python -m loommaze --probation off               # newborns count at once
python -m loommaze --newborn-sensor inherited    # newborns share their parent's sensor
python -m loommaze --seasons 4                   # four changes, spread evenly over the run
python -m loommaze --growth off --seasons 0      # a fixed team in a fixed maze
python -m loommaze --constitution                # print the constitution
python -m loommaze.experiments                   # the experiments, about three minutes
```

Every run draws a fresh run number unless one is given. The run number decides the faulty pair,
and it is printed at the start, written in the log, and revealed with the faulty pair at the end.
Each default is an option, listed by `--help`: eight founders with two faulty (`--founders`,
`--faulty`), a ceiling of sixteen (`--ceiling`), a dispute threshold of 0.6 (`--dispute-trust`),
silence after ten rounds (`--silence-window`), surprise at twice the usual error
(`--surprise-factor`), five checks on probation (`--probation-checks`), retirement after fifteen
idle rounds (`--retire-idle`), and two seasons, at three eighths and six eighths of the run
(`--seasons`, `--season-rounds`). `--fault systematic` gives the faulty pair sensors that are wrong the same
way every time, which is what the probation experiment uses.

## Running Loom Maze on GitHub

Loom Maze can be run entirely on GitHub, with nothing to install.

- **In the browser.** The web version is published with GitHub Pages at
  https://oshaer.github.io/Loom/ and runs on any computer or phone.
- **From the Actions tab.** Open **Actions**, choose **Run Loom**, and click **Run workflow**. A
  form sets the version, maze size, maze number, number of buggles, number of faulty buggles, and
  whether trust is used, and for version 3 the run number, the number of seasons, and whether
  growth and probation are on. GitHub runs the simulation, usually within a minute, and the results page
  shows the full log and the final maze. The log can also be downloaded under **Artifacts**.
- **In a Codespace.** The **Open in GitHub Codespaces** button above opens the repository in a
  complete programming environment in the browser, with Python ready. In its terminal,
  `cd loommaze && python -m loommaze --size medium` shows the animated simulation, and the code
  can be read and changed in place.

## Reading the code

The code is annotated for readers who are new to programming. Each file opens with a note headed
**HOW TO READ THIS FILE**, and the comments explain what each part of the program does and which
features of Python it relies on.

For version 3 (`loommaze/loommaze/`), this reading order works well:

1. `constitution.py`: the six articles, as text and as checks, and `consult`, which runs them in
   order.
2. `board.py`: start with `report`, where one member's report is checked, dated, weighed by trust
   and learned from; then `review`, which tells a changed world from a faulty sensor.
3. `society.py`: questions, births, probation and retirement. Read `end_of_round`, then
   `_open_questions` and `_give_birth`.
4. `seasons.py`: how the maze changes.
5. `sim.py`: the experiment itself. Read `run`, then `step`, then `_act`, which is one buggle's
   turn, and `stop`, which is Article 1.
6. `runlog.py`, `ascii_view.py` and `experiments.py`: the plain-English log, the terminal display
   and the experiments.

For version 2 (`loomrl/loomrl/`), read `maze.py`, then `board.py` (start with `report`), then
`sim.py`. Version 1 (`bugglemaze/`) is a useful starting point, since its `sim.py` shows agents
following fixed rules before any learning is introduced. In `web/driver.py`, the version 3
simulation runs in small steps inside a web page.

## For the repository owner

One setting is needed once, after the first upload. Under **Settings → Pages → Build and
deployment**, set **Source** to **GitHub Actions**; the website is then published on every push.
Its home page is made from this README, and the browser version of Loom Maze is linked from it. The **Run Loom** workflow
and Codespaces need no setup. On a free GitHub account, Pages requires the repository to be public,
and Codespaces includes a monthly allowance of free hours for each user.

## Tests

Inside `bugglemaze/`, `loomrl/` or `loommaze/`, run `python -m pytest -q` (after installing
`pytest`). The version 3 tests check each article of the constitution, that the lower number
wins and that every block is logged with its number; each reason for a birth and their priority;
that probation moves nothing until checked, and the direction of the probation experiment on a
small fixed maze; the retirement rules, including the case where retiring the least trusted
member would remove the one who was right; the ceiling; that clustered disagreement after a new
wall does not lower an honest reporter's trust; that seasons repeat from the maze number; that
the faulty pair changes from run to run and repeats with `--run-seed`; and that stopping leaves
the record whole and lists the open questions. GitHub runs all three suites on every push and
checks that `web/index.html` and `web/v2/index.html` were rebuilt after any change to `loommaze`
or `loomrl` (`python web/build.py --version 3` and `--version 2`).

## References

Publication details were checked against publisher records and standard indexes. Each link is a
DOI or the publisher's or author's own page.

1. John R. Douceur. 2002. The Sybil Attack. In *Peer-to-Peer Systems: First International
   Workshop (IPTPS 2002)* (Lecture Notes in Computer Science, Vol. 2429). Springer, 251–260.
   https://doi.org/10.1007/3-540-45748-8_24
2. Lee D. Erman, Frederick Hayes-Roth, Victor R. Lesser, and D. Raj Reddy. 1980. The Hearsay-II
   Speech-Understanding System: Integrating Knowledge to Resolve Uncertainty. *ACM Computing
   Surveys* 12, 2 (June 1980), 213–253. https://doi.org/10.1145/356810.356816
3. Toru Ishida, Les Gasser, and Makoto Yokoo. 1992. Organization Self-Design of Distributed
   Production Systems. *IEEE Transactions on Knowledge and Data Engineering* 4, 2 (1992),
   123–134. https://doi.org/10.1109/69.134249
4. Leslie Pack Kaelbling, Michael L. Littman, and Andrew W. Moore. 1996. Reinforcement Learning:
   A Survey. *Journal of Artificial Intelligence Research* 4 (1996), 237–285.
   https://doi.org/10.1613/jair.301
5. Sven Koenig and Reid G. Simmons. 1993. Complexity Analysis of Real-Time Reinforcement Learning.
   In *Proceedings of the Eleventh National Conference on Artificial Intelligence (AAAI '93)*.
   AAAI Press. https://mlanthology.org/aaai/1993/koenig1993aaai-complexity/
6. Leslie Lamport, Robert Shostak, and Marshall Pease. 1982. The Byzantine Generals Problem.
   *ACM Transactions on Programming Languages and Systems* 4, 3 (July 1982), 382–401.
   https://www.microsoft.com/en-us/research/publication/byzantine-generals-problem/
7. Stephen Paul Marsh. 1994. *Formalising Trust as a Computational Concept*. Ph.D. Dissertation.
   University of Stirling. https://hdl.handle.net/1893/2010
8. Maja J. Matarić. 1997. Reinforcement Learning in the Multi-Robot Domain. *Autonomous Robots*
   4, 1 (1997), 73–83. https://doi.org/10.1023/A:1008819414322
9. Maja J. Matarić. 1997. Using Communication to Reduce Locality in Multi-Robot Learning. In
   *Proceedings of the Fourteenth National Conference on Artificial Intelligence (AAAI '97)*.
   AAAI Press, 643–648. https://mlanthology.org/aaai/1997/mataric1997aaai-using/
10. Marvin Minsky. 1994. Negative Expertise. *International Journal of Expert Systems* 7, 1
    (1994). https://www.mit.edu/~dxh/marvin/web.media.mit.edu/~minsky/papers/NegExp.mss.txt
11. Laurent Orseau and Stuart Armstrong. 2016. Safely Interruptible Agents. In *Proceedings of
    the Thirty-Second Conference on Uncertainty in Artificial Intelligence (UAI '16)*. AUAI Press.
    https://mlanthology.org/uai/2016/orseau2016uai-safely/
12. John Platt. 1991. A Resource-Allocating Network for Function Interpolation. *Neural
    Computation* 3, 2 (1991), 213–225. https://doi.org/10.1162/neco.1991.3.2.213
13. Jürgen Schmidhuber. 1991. Curious Model-Building Control Systems. In *Proceedings of the
    IEEE International Joint Conference on Neural Networks (IJCNN '91)*. IEEE.
    https://ieeexplore.ieee.org/document/6294131
14. Yoav Shoham and Moshe Tennenholtz. 1995. On Social Laws for Artificial Agent Societies:
    Off-Line Design. *Artificial Intelligence* 73, 1–2 (1995), 231–252.
    https://doi.org/10.1016/0004-3702(94)00007-N
15. Richard S. Sutton. 1990. Integrated Architectures for Learning, Planning, and Reacting Based on
    Approximating Dynamic Programming. In *Proceedings of the Seventh International Conference on
    Machine Learning (ICML '90)*. Morgan Kaufmann, 216–224.
    https://www.cs.utexas.edu/~shivaram/readings/b2hd-Sutton1990.html
16. William R. Swartout. 1983. XPLAIN: A System for Creating and Explaining Expert Consulting
    Programs. *Artificial Intelligence* 21, 3 (September 1983), 285–325.
    https://doi.org/10.1016/S0004-3702(83)80014-9
17. Ming Tan. 1993. Multi-Agent Reinforcement Learning: Independent vs. Cooperative Agents. In
    *Proceedings of the Tenth International Conference on Machine Learning (ICML '93)*. Morgan
    Kaufmann, 330–337. https://doi.org/10.1016/B978-1-55860-307-3.50049-6
18. Christopher J. C. H. Watkins and Peter Dayan. 1992. Q-learning. *Machine Learning* 8, 3–4
    (1992), 279–292. https://doi.org/10.1007/BF00992698
19. Daniel Weld and Oren Etzioni. 1994. The First Law of Robotics (a Call to Arms). In
    *Proceedings of the Twelfth National Conference on Artificial Intelligence (AAAI '94)*. AAAI
    Press. https://mlanthology.org/aaai/1994/weld1994aaai-first/
20. Steven D. Whitehead. 1991. A Complexity Analysis of Cooperative Mechanisms in Reinforcement
    Learning. In *Proceedings of the Ninth National Conference on Artificial Intelligence
    (AAAI '91)*. AAAI Press. https://mlanthology.org/aaai/1991/whitehead1991aaai-complexity/
21. Steven D. Whitehead. 1991. Complexity and Cooperation in Q-Learning. In *Proceedings of the
    Eighth International Workshop on Machine Learning (ML '91)*. Morgan Kaufmann.
    https://doi.org/10.1016/B978-1-55860-200-7.50075-1

## Copyright

© 2026 Orit Shaer. *Weaving Wonder*, Katie Dunbar and the story of Loom are the work of Orit
Shaer. All rights reserved, including for the code, until a license is chosen.
