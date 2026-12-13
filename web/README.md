# Loom Maze on the web

`index.html` runs version 3 of Loom Maze, the growing society, in a web browser. `v2/index.html`
runs version 2. Each page holds its package's Python sources (`loommaze` or `loomrl`) and runs
them with [Pyodide](https://pyodide.org), so the browser and terminal versions run the same
code. Nothing is sent anywhere; the simulation runs on the viewer's device.

- **Open it:** any static host works, including GitHub Pages. Locally, run
  `python -m http.server` in this folder and visit http://localhost:8000. (Opening the file
  directly also works in most browsers.)
- **After changing `loommaze`:** rebuild with `python build.py` (or `--version 3`). It reads
  `../loommaze/loommaze`, `driver.py` and `template.html` and writes `index.html`.
- **After changing `loomrl`:** rebuild with `python build.py --version 2`. It reads
  `../loomrl/loomrl`, `v2/driver.py` and `v2/template.html` and writes `v2/index.html`.

## Files

| file | role |
|---|---|
| `index.html` | the built page for version 3 (open or host this one) |
| `template.html` | version 3's layout, controls, Constitution panel and drawing code |
| `driver.py` | steps the version 3 simulation one tick at a time and draws it as HTML |
| `v2/index.html`, `v2/template.html`, `v2/driver.py` | the same three for version 2 |
| `build.py` | puts the sources into a template to make a page; `--version` picks which |

On the version 3 page: choose a maze size and number, a run number (empty means a fresh one,
and so a fresh faulty pair), the number of faulty founders, the ceiling and the number of seasons
(0 to 5), and turn growth and probation on or off. When a season changes the maze, a banner over
the maze says what changed, and the panel keeps a list of every change. **Play/Pause**, **Step**, **Skip round** and **Run to end**
control the run; **Speed** sets ticks per second. **Stop** ends the run at once, as Article 1
of the constitution asks: the log is finished with the questions that were open, and the record
can be downloaded. When an article blocks an action, it lights up in the Constitution panel and
the block is listed under it, in the same words as the log.
