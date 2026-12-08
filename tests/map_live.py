"""A page of the diagram stays open in a real browser while `branchrail ask` writes a question. Does the page follow?

    python tests/map_live.py                       (about 20 seconds; not part of `unittest discover`)
    python tests/map_live.py --pictures <folder>   (also writes 4 pictures of the page that stayed open)

The tests of the page (tests/test_map.py) open a page, let 5 seconds of the page pass and read it: the file beside
the page cannot change while they look. Here the browser keeps running, without a window, and is asked through its
debugging port (a small WebSocket client: standard library only). The demo project is copied to a folder of its own.

    1. the page is opened, and its own stamp is beside it: no button
    2. `branchrail ask` runs while the page is seen: the button "a new diagram is ready" is there within LIMIT seconds,
       and the page still shows the old diagram
    3. a press on the button: the page shows the new diagram, with 1 more item that waits for a decision
    4. another tab comes to the front, and the browser says that the page is not seen. `branchrail ask` runs again:
       the page loads the new diagram by itself within LIMIT_UNSEEN seconds

Every step prints what it found. The last line is "inside" when all of it held, and the exit code is 1 when not.
A browser that does not say "not seen" for a tab behind another one skips step 4, and says so.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_commands import remove_tree  # noqa: E402
from test_map import BROWSER, NO_BROWSER, own_temp, page_size  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "plugins" / "branchrail" / "skills" / "branchrail" / "scripts" / "branchrail.py"
LIMIT = 3.0             # seconds from the end of the command to the page showing it: the page looks every 2 seconds
LIMIT_UNSEEN = 4.0      # a browser lets the timers of a tab that is not seen run only once a second
AT = "2026-11-13T09:{:02}+09:00"
STATE = "document.getElementById('stat').dataset.fresh"
STAMP = "JSON.parse(document.getElementById('branchrail-data').textContent).stamp"
ASKS = "JSON.parse(document.getElementById('branchrail-data').textContent).top.ask.length"


class Tab:
    """1 tab of the browser, through the debugging port."""

    def __init__(self, url: str):
        address, _, path = url.removeprefix("ws://").partition("/")
        host, _, port = address.partition(":")
        self.sock = socket.create_connection((host, int(port)), timeout=30)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET /{path} HTTP/1.1\r\nHost: {address}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                           f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        answer = b""
        while b"\r\n\r\n" not in answer:
            answer += self._read(1)
        if b" 101 " not in answer.split(b"\r\n")[0]:
            raise ConnectionError(answer.decode("utf-8", errors="replace"))
        self.count = 0

    def _read(self, size: int) -> bytes:
        data = b""
        while len(data) < size:
            part = self.sock.recv(size - len(data))
            if not part:
                raise ConnectionError("the tab closed the connection")
            data += part
        return data

    def _message(self) -> dict:
        text = b""
        while True:
            first, second = self._read(2)
            size = second & 0x7F
            if size == 126:
                size = struct.unpack(">H", self._read(2))[0]
            elif size == 127:
                size = struct.unpack(">Q", self._read(8))[0]
            body = self._read(size)
            if first & 0x0F in (0, 1, 2):          # a text, or the next part of one
                text += body
                if first & 0x80:
                    return json.loads(text.decode("utf-8"))

    def call(self, method: str, **params) -> dict:
        self.count += 1
        body = json.dumps({"id": self.count, "method": method, "params": params}).encode("utf-8")
        head = bytearray([0x81])
        if len(body) < 126:
            head.append(0x80 | len(body))
        elif len(body) < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", len(body))
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", len(body))
        mask = os.urandom(4)
        self.sock.sendall(bytes(head) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(body)))
        while True:
            message = self._message()
            if message.get("id") == self.count:
                if "error" in message:
                    raise RuntimeError(f"{method}: {message['error']}")
                return message.get("result", {})

    def value(self, expression: str):
        return self.call("Runtime.evaluate", expression=expression, returnByValue=True)["result"].get("value")

    def wait(self, expression: str, wanted, seconds: float = 10.0) -> float | None:
        """Ask the page every 0.05 s until the expression gives the wanted value. The seconds it took, or None."""
        start = time.perf_counter()
        while time.perf_counter() - start < seconds:
            try:
                if self.value(expression) == wanted:
                    return time.perf_counter() - start
            except (RuntimeError, KeyError):
                pass                               # the page is being loaded at this moment
            time.sleep(0.05)
        return None


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def tabs(port: int) -> list[dict]:
    out = subprocess.run(["curl", "-s", "-m", "5", f"http://127.0.0.1:{port}/json/list"], capture_output=True,
                         stdin=subprocess.DEVNULL).stdout
    try:
        listed = json.loads(out.decode("utf-8"))
    except ValueError:                  # the browser does not answer yet: nothing came back
        return []
    return [tab for tab in listed if tab.get("type") == "page"]


def branchrail(root: Path, *argv: str) -> None:
    """Run 1 command as the agent of a user would."""
    done = subprocess.run([sys.executable, str(TOOL), *argv, "--root", str(root)], capture_output=True, encoding="utf-8",
                          env=dict(os.environ, PYTHONUTF8="1", CLAUDE_CODE_SESSION_ID=""), stdin=subprocess.DEVNULL)
    if done.returncode:
        raise RuntimeError(f"branchrail {' '.join(argv[:2])}: {done.stderr}")


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    if not BROWSER:
        print(NO_BROWSER)
        return 1
    pictures = Path(sys.argv[2]).resolve() if sys.argv[1:2] == ["--pictures"] and len(sys.argv) > 2 else None
    if pictures:
        pictures.mkdir(parents=True, exist_ok=True)
    held: list[bool] = []

    def check(holds: bool, text: str) -> None:
        held.append(bool(holds))
        print(("   ok      " if holds else "   NOT SO  ") + text, flush=True)

    work = Path(tempfile.mkdtemp(prefix="branchrail-live-"))
    root, port = work / "docsearch", free_port()
    shutil.copytree(REPO / "examples" / "demo", root, ignore=shutil.ignore_patterns("_*"))
    branchrail(root, "now", "--at", AT.format(0))
    page = root / "branchrail" / "_out" / "map.html"
    (work / "temp").mkdir()             # the browser keeps its temporary files here: they go away with `work`
    browser = subprocess.Popen([BROWSER, "--headless=new", "--disable-gpu", "--no-first-run", "--hide-scrollbars",
                                f"--user-data-dir={work / 'profile'}", f"--remote-debugging-port={port}",
                                *page_size((1600, 1000)), page.as_uri()], env=own_temp(work / "temp"),
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.perf_counter() + 20
        while not (found := tabs(port)) and time.perf_counter() < deadline:
            time.sleep(0.2)
        first = found[0]
        tab = Tab(first["webSocketDebuggerUrl"])
        tab.call("Page.enable")

        def picture(name: str) -> None:
            if pictures:
                (pictures / name).write_bytes(base64.b64decode(tab.call("Page.captureScreenshot", format="png")["data"]))

        print("1. the page as it is opened", flush=True)
        check(tab.wait(STATE, "same") is not None, "the page has read its own stamp")
        check(tab.value("document.getElementById('fresh').hidden") is True, "no button")
        old, asks = tab.value(STAMP), tab.value(ASKS)
        picture("1 the page as it is opened.png")

        print("2. `branchrail ask` while the page is seen", flush=True)
        branchrail(root, "ask", "D2", "検索の結果に、該当の箇所をどう出すか",
                 "推奨は「2 行で出す」。3 人に試してもらい、探していた文を見つけるまでの時間が、2 行で出す案は中央で 4 秒、"
                 "色を付ける案は 7 秒だった", "--by", "画面02", "--at", AT.format(10))
        took = tab.wait(STATE, "new")
        check(took is not None and took <= LIMIT,
              f"the button is there {took:.2f} s after the command ended" if took is not None else "no button in 10 s")
        check(tab.value("document.getElementById('fresh').hidden") is False and tab.value(STAMP) == old,
              "the button is shown, and the page still shows the old diagram")
        picture("2 after ask, while the page is seen.png")

        print("3. a press on the button", flush=True)
        tab.value("document.getElementById('fresh').click()")
        took = tab.wait(f"{STAMP}!=={json.dumps(old)}&&{STATE}==='same'", True)
        check(took is not None, f"the new diagram is there after {took:.2f} s" if took is not None else "not loaded in 10 s")
        check(tab.value(ASKS) == asks + 1, f"the items that wait for a decision: {asks} -> {tab.value(ASKS)}")
        tab.value("document.querySelector('[data-chip=ask]').click()")
        time.sleep(0.5)
        picture("3 after a press on the button, with the list of the items that wait.png")
        tab.value("document.querySelector('[data-chip=ask]').click()")

        print("4. `branchrail ask` while another tab is in front", flush=True)
        current = tab.value(STAMP)
        other = tab.call("Target.createTarget", url="about:blank")["targetId"]
        tab.call("Target.activateTarget", targetId=other)
        if tab.wait("document.hidden", True, seconds=3) is None:
            print("   skipped: this browser does not say that a tab behind another one is not seen", flush=True)
        else:
            branchrail(root, "ask", "B5", "社内の略語を、どこまで辞書に入れるか",
                     "推奨は「検索の記録に 3 回以上出た略語だけ」。全部の略語を入れると、辞書の手入れが月に 2 時間かかる",
                     "--by", "検索04", "--at", AT.format(20))
            took = tab.wait(f"{STAMP}!=={json.dumps(current)}", True)
            check(took is not None and took <= LIMIT_UNSEEN,
                  f"the page loaded the new diagram by itself, {took:.2f} s after the command ended" if took is not None
                  else "the page did not load the new diagram in 10 s")
            check(tab.value(ASKS) == asks + 2, f"the items that wait for a decision: {tab.value(ASKS)}")
            tab.call("Target.activateTarget", targetId=first["id"])
            time.sleep(1)
            picture("4 back on the tab after ask ran behind it.png")
    finally:
        browser.terminate()
        try:
            browser.wait(timeout=10)
        except subprocess.TimeoutExpired:
            subprocess.run(["taskkill", "/PID", str(browser.pid), "/T", "/F"], capture_output=True)
        deadline = time.perf_counter() + 10          # a browser that is closing still writes for a moment: try until it is gone
        while work.exists() and time.perf_counter() < deadline:
            try:
                remove_tree(work)                    # the folders of the copy are read-only on Windows
            except OSError:
                time.sleep(0.3)
    print("inside" if all(held) else f"NOT inside: {held.count(False)} of {len(held)} did not hold")
    return 0 if all(held) else 1


if __name__ == "__main__":
    sys.exit(main())
