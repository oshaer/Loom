"""Build the browser versions of Loom Maze.

Each page embeds a package's sources and runs them with Pyodide, so the browser
and terminal versions run identical code. Rebuild after changing a package:

    python web/build.py                   # version 3 (loommaze) -> web/index.html
    python web/build.py --version 2       # version 2 (loomrl)   -> web/v2/index.html
    python web/build.py --pyodide URL     # e.g. a local copy for testing (repeatable)
"""

# HOW TO READ THIS FILE
# A web page is one HTML file that contains the whole Loom Maze program. This script
# makes it: it reads a template, inserts the source code of every package file and
# of a driver as text, and writes the page. When the page opens, Pyodide (Python
# compiled to run in the browser) writes those texts back out as files and runs
# them. VERSIONS says, for each version, which package, template and driver to use
# and where the page goes. Run this script again whenever a package changes.
import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
PYODIDE_VERSION = "314.0.8"
# Where the page downloads Pyodide from, tried in order until one works. The last
# is an older, long-published release kept as a fallback; the packages need
# Python 3.10 or later, which it provides.
DEFAULT_URLS = [
    f"https://cdn.jsdelivr.net/pyodide/v{PYODIDE_VERSION}/full/",
    f"https://cdn.jsdelivr.net/npm/pyodide@{PYODIDE_VERSION}/",
    "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/",
]

# The files each page needs. __main__.py is left out: the page is its own front door.
VERSIONS = {
    "2": {"package": HERE.parent / "loomrl" / "loomrl",
          "template": HERE / "v2" / "template.html", "driver": HERE / "v2" / "driver.py",
          "out": HERE / "v2" / "index.html",
          "modules": ["__init__.py", "maze.py", "board.py", "sim.py", "runlog.py",
                      "ascii_view.py"]},
    "3": {"package": HERE.parent / "loommaze" / "loommaze",
          "template": HERE / "template.html", "driver": HERE / "driver.py",
          "out": HERE / "index.html",
          "modules": ["__init__.py", "maze.py", "board.py", "constitution.py", "seasons.py",
                      "society.py", "sim.py", "runlog.py", "ascii_view.py"]},
}


# Fill the template's placeholders (__SOURCES__ and the others) with real content.
# json.dumps turns text into a JavaScript string literal with every quote and
# line break safely escaped.
def build(version: str, out: Path | None = None, pyodide_urls: list[str] | None = None,
          package: Path | None = None) -> Path:
    v = VERSIONS[version]
    package = package or v["package"]
    out = out or v["out"]
    sources = {name: (package / name).read_text(encoding="utf-8") for name in v["modules"]}
    driver = v["driver"].read_text(encoding="utf-8")
    page = v["template"].read_text(encoding="utf-8")
    # JSON is valid JavaScript; escape "</" so no source text can close the <script> tag.
    js = lambda obj: json.dumps(obj).replace("</", "<\\/")
    page = (page.replace("__SOURCES__", js(sources))
                .replace("__DRIVER__", js(driver))
                .replace("__PYODIDE_URLS__", js(pyodide_urls or DEFAULT_URLS)))
    out.write_text(page, encoding="utf-8")
    print(f"wrote {out} ({out.stat().st_size // 1024} KB)")
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--version", choices=sorted(VERSIONS), default="3",
                   help="which version's page to build")
    p.add_argument("--package", help="the package folder (default: the version's own)")
    p.add_argument("--out", help="where to write the page (default: the version's own)")
    p.add_argument("--pyodide", action="append",
                   help="where to load Pyodide from; repeat to give fallbacks")
    a = p.parse_args()
    build(a.version, Path(a.out) if a.out else None, a.pyodide,
          Path(a.package) if a.package else None)
