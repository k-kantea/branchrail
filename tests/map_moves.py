"""Do the short movements of the page of the diagram really move? A browser without a window runs in real time, and the page is asked.

    python tests/map_moves.py           (about 55 seconds; not part of `unittest discover`)

The tests of the page (tests/test_map.py) let the time of the page pass at once, and a movement of the styles does not
start there. Here the browser keeps running, and is asked through its debugging port (the small client of tests/map_live.py).
The demo project is copied to a folder of its own.

For each movement, the page does what a user does (a click, or a press on the canvas), and then reads 1 value in every
frame that the browser draws, for LIMIT milliseconds: where something is, how large it is, or how much it shows through.
Printed for each movement:
  between   how many frames had a value between the start and the end (0: it did not move, it jumped)
  end at    the milliseconds after which the value stayed at its end
  frames    how many frames were drawn, and the longest wait between 2 of them

The page is opened twice. As it is, every movement must have frames between the start and the end. With ?anim=0 (the same
as a computer that is set to less movement) no movement may have one: the count would otherwise not see what it counts.
The last line is "inside" when both held, and the exit code is 1 when not.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from map_live import AT, REPO, Tab, free_port, branchrail, tabs  # noqa: E402
from test_commands import remove_tree  # noqa: E402
from test_map import BROWSER, NO_BROWSER, own_temp, page_size  # noqa: E402

LIMIT = 900
# A press on the canvas, as the page takes it: the page acts when the pointer goes up where it went down.
TAP = ("const tap=e=>{const r=e.getBoundingClientRect(), o={bubbles:true,clientX:r.left+r.width/2,clientY:r.top+Math.min(r.height/2,12),"
       "button:0,pointerId:1,isPrimary:true};e.dispatchEvent(new PointerEvent('pointerdown',o));e.dispatchEvent(new PointerEvent('pointerup',o));};")
Q = ("const q=s=>document.querySelector(s), op=e=>e?+getComputedStyle(e).opacity:null, mx=e=>new DOMMatrix(getComputedStyle(e).transform),"
     "dim=()=>Math.min(...[...document.querySelectorAll('.box')].map(e=>+getComputedStyle(e).opacity)),"
     "left=()=>(e=>e?e.getBoundingClientRect().left:0)(document.querySelector(`.frame[data-br=\"${window.__next}\"]`)),"
     "rightmost=()=>[...document.querySelectorAll('.box.card')].reduce((a,b)=>b.getBoundingClientRect().right>a.getBoundingClientRect().right?b:a);")
FOLD = "window.__next=[...document.querySelectorAll('.frame.d2')][1].dataset.br;tap(q('.frame.d2 .fold'))"
# name, what the user does, the value that is read in every frame
MOVES = [
    ("the list of a count opens", "q(\"[data-chip='ask']\").click()", "mx(q('#docs')).e"),
    ("a row of the list brings its box to the screen at 100%", "q('#docs .fl li[data-go]').click()", "mx(q('#world')).a"),
    ("the panel closes (a copy fades away)", "q('#docs [data-close]').click()", "op(q('.docs.ghost'))??-1"),
    ("the details of a box open in the panel", "tap(q('.box.card'))", "mx(q('#docs')).e"),
    ("the details close (a copy of the panel fades away)", "tap(q('.box.card'))", "op(q('.docs.ghost'))??-1"),
    ("the legend opens", "q('#lgbtn').click()", "op(q('#foot'))"),
    ("the button of the whole diagram", "q('[data-act=fit]').click()", "mx(q('#world')).a"),
    ("a box on the right is clicked: the diagram moves aside for the panel", "tap(rightmost())", "mx(q('#world')).e"),
    ("the panel closes: the screen goes back to where it was", "q('#docs [data-close]').click()", "mx(q('#world')).e"),
    ("the button of zooming in", "q('[data-act=in]').click()", "mx(q('#world')).a"),
    ("a frame is folded: the frame next to it goes to its new place", FOLD, "left()"),
    ("the frame is opened again: its boxes fade in", "tap(q('.frame.d2 .fold'))", "dim()"),
    ("the frame is folded once more", FOLD, "left()"),
    ("back to the automatic layout: the frame opens, and its boxes fade in", "q('[data-act=reset]').click()", "dim()"),
    ("into a branch that is 1 box", "tap(q('.foldbox'))", "mx(q('#world')).a"),
    ("back out of the branch: the screen goes back to where it was", "q('#crumb button').click()", "mx(q('#world')).a"),
    ("into the branch again and on to a branch beside it: the frame after that one goes to its new place",
     "tap(q('.foldbox'));tap(q(\".foldbox[data-key='fold:S3']\"))", "mx(q('.frame[data-br=\"S4\"]')).e"),
]
SAMPLE = ("(async()=>{%s%s const out=[], t0=performance.now();%s;"
          "await new Promise(done=>{const f=()=>{const t=performance.now()-t0;let v=null;try{v=%s;}catch(_){}out.push([Math.round(t),v]);"
          "t<%d?requestAnimationFrame(f):done();};requestAnimationFrame(f);});return JSON.stringify(out);})()")


def between(rows: list) -> tuple[int, int | None, str]:
    """How many frames had a value between the start and the end, when the value stayed at its end, and the start and the end."""
    values = [v for _, v in rows if v is not None]
    if not values:
        return -1, None, "nothing to read"
    first, last = values[0], values[-1]
    if last == -1:                      # a copy that fades away is there with a value that falls, and then it is gone
        there = [v for v in values if v != -1]
        return sum(1 for v in there if 0.02 < v < 0.98), next((t for t, v in rows if v == -1), None), "a copy" if there else "no copy"
    low, high = min(first, last), max(first, last)
    span = high - low
    count = sum(1 for v in values if span and low + 0.02 * span < v < high - 0.02 * span)
    end = next((t for i, (t, v) in enumerate(rows) if all(abs(w - last) <= 0.005 * (span or 1) for _, w in rows[i:] if w is not None)), None)
    return count, end, f"{first:.3g} -> {last:.3g}"


def run(page: Path, query: str, work: Path, moving: bool) -> bool:
    """Open the page, do every movement, and print what was read. True: every movement moved (or, when not `moving`, none did)."""
    port = free_port()
    (work / "temp").mkdir(parents=True)
    browser = subprocess.Popen([BROWSER, "--headless=new", "--disable-gpu", "--no-first-run", "--hide-scrollbars",
                                f"--user-data-dir={work / 'profile'}", f"--remote-debugging-port={port}",
                                *page_size((1440, 900)), page.as_uri() + query], env=own_temp(work / "temp"),
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    held = []
    try:
        deadline = time.perf_counter() + 20
        while not (found := tabs(port)) and time.perf_counter() < deadline:
            time.sleep(0.2)
        tab = Tab(found[0]["webSocketDebuggerUrl"])
        tab.call("Page.enable")
        tab.wait("document.getElementById('stat').dataset.msChecked>0", True)
        length = tab.value("getComputedStyle(document.getElementById('hr')).getPropertyValue('--hr-ms')")
        print(f"{query or 'the page as it is'}: a movement takes {length}, and every one {'must' if moving else 'must not'} move", flush=True)
        for name, act, read in MOVES:
            got = tab.call("Runtime.evaluate", expression=SAMPLE % (Q, TAP, act, read, LIMIT), returnByValue=True, awaitPromise=True)
            rows = json.loads(got["result"]["value"])
            count, end, change = between(rows)
            gaps = [b[0] - a[0] for a, b in zip(rows, rows[1:])]
            ok = count > 0 if moving else count == 0
            held.append(ok)
            print(f"   {'ok     ' if ok else 'NOT SO '}{name}: between {count} | end at {end} ms | frames {len(rows)}, "
                  f"longest wait {max(gaps, default=0)} ms | {change}", flush=True)
            time.sleep(0.3)
        error = tab.value("document.getElementById('stat').dataset.error||''")
        held.append(not error)
        print("   error of the page:", error or "none", flush=True)
    finally:
        browser.terminate()
        try:
            browser.wait(timeout=10)
        except subprocess.TimeoutExpired:
            subprocess.run(["taskkill", "/PID", str(browser.pid), "/T", "/F"], capture_output=True)
    return all(held)


def main() -> int:
    if not BROWSER:
        print(NO_BROWSER)
        return 1
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    work = Path(tempfile.mkdtemp(prefix="branchrail-moves-"))
    root = work / "docsearch"
    try:
        shutil.copytree(REPO / "examples" / "demo", root, ignore=shutil.ignore_patterns("_*"))
        branchrail(root, "now", "--at", AT.format(0))
        page = root / "branchrail" / "_out" / "map.html"
        moved = run(page, "", work / "moving", True)
        still = run(page, "?anim=0", work / "still", False)
    finally:
        deadline = time.perf_counter() + 10          # a browser that is closing still writes for a moment: try until it is gone
        while work.exists() and time.perf_counter() < deadline:
            try:
                remove_tree(work)
            except OSError:
                time.sleep(0.3)
    print("inside" if moved and still else "NOT inside: " + ("a movement did not move" if not moved else "something moved without movement"))
    return 0 if moved and still else 1


if __name__ == "__main__":
    sys.exit(main())
