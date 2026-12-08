"""Time the diagram on the demo project with its branches copied until there are 100, in a browser.

    python tests/map_speed.py            (about 20 seconds; not part of `unittest discover`)
    python tests/map_speed.py 5 25 50    (other numbers of branches)

The aim of the design: with more than 1,600 items and sessions, the diagram and the counts of its
checks are on the screen within 3 seconds of opening the page. The page writes 2 times into the row
at the bottom left: the milliseconds from the opening of the page to the diagram (`data-ms-drawn`)
and to the counts (`data-ms-checked`). A page that is over the aim, or does not start, fails the run.
The times are those of this computer: they are printed to be read, and no test depends on them.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_commands import DEMO, call, remove_tree  # noqa: E402
from test_map import BROWSER, MUST_BE_0, NO_BROWSER, counts, opened, stat  # noqa: E402
from test_reading import TODAY, enlarge  # noqa: E402

from branchrail_lib import records  # noqa: E402

AIM_MS = 3000


def main() -> int:
    if not BROWSER:
        print(NO_BROWSER)
        return 1
    sizes = [int(arg) for arg in sys.argv[1:]] or [100]
    work = Path(tempfile.mkdtemp(prefix="branchrail-speed-"))
    failed = 0
    try:
        for branches in sizes:
            root = work / f"b{branches}"
            shutil.copytree(DEMO, root, ignore=shutil.ignore_patterns("_*"))
            enlarge(root, branches)
            project = records.load(root)
            start = time.perf_counter()
            code, _, err = call(root, "build", "--at", TODAY)
            build = time.perf_counter() - start
            if code:
                print(f"NOT BUILT  {branches} branches: {err}")
                failed += 1
                continue
            dom = opened(root / "branchrail" / "_out" / "map.html")
            found = stat(dom)
            drawn, checked = int(found.get("ms-drawn", -1)), int(found.get("ms-checked", -1))
            bad = "error" in found or checked < 0 or checked > AIM_MS or any(counts(dom).values())
            failed += bad
            print(f"{'OVER      ' if bad else 'inside    '}{branches} branches: items {len(project.items)}, "
                  f"sessions {len(project.sessions)}, build {build:.2f} s, boxes {found.get('boxes')}, "
                  f"arrows {found.get('arrows')}, pairs of arrows compared {found.get('compared')}, "
                  f"drawn {drawn} ms, counted {checked} ms, {counts(dom)} {found.get('error', '')[:200]}")
    finally:
        remove_tree(work)
    print(f"\npages: {len(sizes)}, inside the aim ({AIM_MS} ms to the counts, and 0 for {', '.join(MUST_BE_0)}): "
          f"{len(sizes) - failed}, not: {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
