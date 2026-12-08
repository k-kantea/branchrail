"""Draw the diagram of every broken copy and every allowed change of the demo project, in a browser.

    python tests/map_copies.py           (about 1 minute; not part of `unittest discover`)

`build` draws whatever the records hold, so the page has to draw them too: 115 copies of the demo
with 1 mistake each, and 26 with a change that is allowed (141 pages). For each, the page must start without an
error, and count 0 arrows over a box, 0 boxes and 0 frames that overlap, 0 texts cut short and
nothing loaded from outside. A copy that does not is printed, and the run fails.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_check import ALLOWED, BROKEN, release  # noqa: E402
from test_commands import DEMO, remove_tree  # noqa: E402
from test_map import BROWSER, MUST_BE_0, NO_BROWSER, counts, opened, stat  # noqa: E402
from test_reading import TODAY  # noqa: E402

from branchrail_lib import diagram, reading, records  # noqa: E402

WORKERS = 6


def main() -> int:
    if not BROWSER:
        print(NO_BROWSER)
        return 1
    work = Path(tempfile.mkdtemp(prefix="branchrail-copies-"))
    template = diagram.TEMPLATE.read_text(encoding="utf-8")
    start = time.time()
    try:
        pages = []
        for number, (name, change) in enumerate([(entry[0], entry[3]) for entry in BROKEN] + list(ALLOWED)):
            root = work / f"c{number}"
            shutil.copytree(DEMO, root, ignore=shutil.ignore_patterns("_*"))
            change(root)
            view = reading.View(records.load(root), "ja", records.parse_time(TODAY))
            page = root / "map.html"
            page.write_text(diagram.page(template, diagram.data(view, [])), encoding="utf-8", newline="\n")
            pages.append((name, page))
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            doms = list(pool.map(lambda entry: opened(entry[1]), pages))
    finally:
        release()                    # some of the broken copies keep a file open, so that it cannot be read
        remove_tree(work)
    failed = 0
    for (name, _), dom in zip(pages, doms):
        found = stat(dom)
        if "error" in found or "arrows" not in found or any(counts(dom).values()):
            failed += 1
            print(f"NOT DRAWN  {name}: {found.get('error', '')[:200]} {counts(dom)}")
    print(f"pages: {len(pages)}, drawn with every count at 0 ({', '.join(MUST_BE_0)}): {len(pages) - failed}, "
          f"not: {failed} ({time.time() - start:.0f} s)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
