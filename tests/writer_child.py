"""Child process of the lock test: add history lines to one item, as fast as it can.

    python writer_child.py <project folder> <session ID> <item ID> <number of lines> lock|mark|nolock

With `nolock` the lock is taken out, to show that lines are lost without it. With `mark` the OS
lock is not there, as on a drive that cannot be locked: the lock falls back to the mark file.
git is switched off, so that the processes spend their time writing.
"""
from __future__ import annotations

import contextlib
import errno
import io
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "branchrail" / "skills" / "branchrail" / "scripts"))

import branchrail  # noqa: E402
from branchrail_lib import backup, locate, store  # noqa: E402


class NoLock:
    def __init__(self, *_) -> None:
        pass

    def __enter__(self) -> "NoLock":
        return self

    def __exit__(self, *_) -> None:
        pass


def main() -> int:
    root, session, item, count, mode = sys.argv[1:6]
    os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
    locate.git = backup.git = lambda *args, **kwargs: None
    if mode == "nolock":
        store.Lock = NoLock
    if mode == "mark":
        def no_os_lock(handle):
            raise OSError(errno.ENOLCK, "No locks available")
        store._os_lock = no_os_lock
    written = 0
    for n in range(int(count)):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            try:
                code = branchrail.main(["set", item, "doing", "--why", f"{session} {n}", "--by", session,
                                      "--root", root, "--at", "2026-11-06T14:30+09:00"])
            except Exception:           # without the lock, a write can fail outright
                code = 1
        written += code == 0
    print(written)
    return 0


if __name__ == "__main__":
    sys.exit(main())
