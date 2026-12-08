"""Count what the browser leaves in the temporary folder of the computer after it opened the diagram.

    python tests/map_left.py           (about 40 seconds; not part of `unittest discover`)

A browser without a window writes temporary files where the computer keeps them, and leaves some of them there.
`opened()` and `map_live.py` give the browser a folder of its own for them, which goes away at the end.

For the length of this run the temporary folder is an empty folder, so what is in it afterwards is what the run
left. The page is opened 10 times the way `opened()` does it, then `map_live.py` runs once, then the page is
opened 10 times the way it was before (the browser keeps its files in the temporary folder). The run fails when
something is left after the first or the second, or when nothing is left after the third: the count would then
not see what it counts.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_map  # noqa: E402
from test_commands import DEMO, remove_tree  # noqa: E402
from test_map import BROWSER, NO_BROWSER, opened, stat  # noqa: E402
from test_reading import TODAY  # noqa: E402

from branchrail_lib import diagram, reading, records  # noqa: E402

RUNS = 10
SETTLE = 2.0            # seconds: a browser that is closing still writes for a moment


def use(folder: Path) -> None:
    """Make `folder` the temporary folder of this run, and of what it starts."""
    folder.mkdir()
    os.environ.update(TEMP=str(folder), TMP=str(folder), TMPDIR=str(folder))
    tempfile.tempdir = str(folder)


def left(folder: Path) -> list[str]:
    time.sleep(SETTLE)
    return sorted(entry.name for entry in folder.iterdir())


def main() -> int:
    if not BROWSER:
        print(NO_BROWSER)
        return 1
    before = {name: os.environ.get(name) for name in ("TEMP", "TMP", "TMPDIR")}
    work = Path(tempfile.mkdtemp(prefix="branchrail-left-"))
    start = time.time()
    try:
        view = reading.View(records.load(DEMO), "ja", records.parse_time(TODAY))
        page = work / "map.html"
        page.write_text(diagram.page(diagram.TEMPLATE.read_text(encoding="utf-8"), diagram.data(view, [])),
                        encoding="utf-8", newline="\n")

        use(work / "own")
        drawn = sum("arrows" in stat(opened(page)) for _ in range(RUNS))
        own = left(work / "own")

        use(work / "live")
        live_ran = subprocess.run([sys.executable, str(Path(__file__).with_name("map_live.py"))], capture_output=True,
                                  stdin=subprocess.DEVNULL, check=False).returncode == 0
        live = left(work / "live")

        use(work / "shared")
        keep, test_map.own_temp = test_map.own_temp, lambda folder: dict(os.environ)
        try:
            for _ in range(RUNS):
                opened(page)
        finally:
            test_map.own_temp = keep
        shared = left(work / "shared")
    finally:
        tempfile.tempdir = None
        for name, value in before.items():
            os.environ.pop(name, None) if value is None else os.environ.update({name: value})
        deadline = time.perf_counter() + 10
        while work.exists() and time.perf_counter() < deadline:
            try:
                remove_tree(work)
            except OSError:
                time.sleep(0.3)
    print(f"left in the temporary folder: {len(own)} after {RUNS} runs of opened() (the page was drawn in {drawn}), "
          f"{len(live)} after map_live.py ({'it passed' if live_ran else 'IT DID NOT PASS'}), "
          f"{len(shared)} after {RUNS} runs as it was before ({time.time() - start:.0f} s)")
    for name, entries in (("opened()", own), ("map_live.py", live)):
        if entries:
            print(f"LEFT by {name}: {', '.join(entries[:8])}")
    if not shared:
        print("NOTHING was left by the runs as it was before: the count does not see what it counts")
    return 0 if drawn == RUNS and live_ran and not own and not live and shared else 1


if __name__ == "__main__":
    sys.exit(main())
