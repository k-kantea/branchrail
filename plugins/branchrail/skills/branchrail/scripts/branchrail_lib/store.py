"""Write record files safely when several commands run at the same time.

One lock covers the whole records folder: an OS file lock on the file LOCK_NAME
(msvcrt.locking on Windows, fcntl.flock elsewhere). A command takes it, reads,
writes and then lets it go. The OS lets it go too when the command dies, and a
command that is paused (the computer slept, a debugger stopped it) keeps it, so
another command waits instead of writing at the same time. A file is written
under another name first and then put in place in 1 step, so a reader never sees
half of a file.

Where the folder cannot be locked (some network drives), the lock falls back to a
mark file that only one process can make; a mark older than STALE_SECONDS is
taken over. That fallback cannot tell a paused command from a dead one.

Without the lock, 4 processes that each added 150 lines to the same item kept
9 of the 600 lines (measured on Windows). With it, all 600 stayed.
A command paused for twice the stale age while holding the mark lost it to a
second command, which wrote while the first was paused; with the OS lock the
second command waited until the first had ended.

Each lock covers 1 thing, and is held only while that thing is written. The lock of
the records (LOCK_NAME) is held from the reading of the records to the end of the
backup. The diagram and the comparison pages are made from records that were read
already, and have a lock of their own (MAP_LOCK_NAME), held only while their files are
written: making them never waits for a command that writes the records, and a
command that writes the records never waits for them.

Each time record files are written, WRITTEN_NAME gets a new mark. A command makes the
diagram outside the locks, from records it read with the mark of that time, and writes
it under the lock of the diagram only while the mark is still the same: a diagram made
from older records never takes the place of a newer one. The command that wrote the
newer records makes their diagram after its own write, under the same lock.

A folder that cannot be written is told apart from a lock that another command holds
by making a file whose name no other command uses (`_writable`): only a folder that
cannot be written refuses it.
"""
from __future__ import annotations

import errno
import hashlib
import itertools
import json
import os
import random
import time
from dataclasses import dataclass
from pathlib import Path

LOCK_NAME = "lock"                 # the file that carries the OS lock; it stays. OneDrive does not take the name ".lock"
MAP_LOCK_NAME = "map.lock"         # the lock of the diagram and the comparison pages
MARK_END = ".mark"                 # the mark of the fallback lock is the name of the lock with this end
TAKEOVER_END = ".takeover"
MARK_NAME = LOCK_NAME + MARK_END
TAKEOVER_NAME = LOCK_NAME + TAKEOVER_END
OUT_DIR = "_out"                 # things that can be made again; never part of a backup
WRITTEN_NAME = "records-written"   # in OUT_DIR: a new mark each time record files are written
WAIT_SECONDS = 90.0              # how long a command waits for the lock before it gives up
STALE_SECONDS = 60.0             # fallback lock: a mark older than this was left by a command that died
REPLACE_TRIES = 500

_counter = itertools.count()


class Busy(Exception):
    """The lock could not be taken in time."""


class NotWritable(Busy):
    """The lock could not be taken because the records folder cannot be written. `error` says why."""

    def __init__(self, path: str, error: OSError):
        super().__init__(path)
        self.error = error

    @property
    def reason(self) -> str:
        """The kind of the error and its text, without the path that the error also gives."""
        return f"{type(self.error).__name__}: {self.error.strerror or self.error}"


def _pause() -> None:
    time.sleep(random.uniform(0.001, 0.005))


def _make(path: Path) -> bool:
    """Make the mark file. False when it is already there. A PermissionError is passed on: on Windows another process
    may be removing the mark at this moment, or the folder cannot be written."""
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w", encoding="utf-8") as mark:
        mark.write(f"{os.getpid()}\n")
    return True


def _writable(folder: Path) -> OSError | None:
    """None when a file can be made in `folder`; else why not. The file has a name that no other command uses, so
    another command that makes or removes its own files at the same moment cannot make it fail."""
    probe = folder / f"probe-{os.getpid()}-{next(_counter)}"
    try:
        os.close(os.open(probe, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    except OSError as error:
        return error
    _remove(probe)
    return None


def _remove(path: Path) -> None:
    for _ in range(REPLACE_TRIES):
        try:
            path.unlink()
            return
        except FileNotFoundError:
            return
        except PermissionError:
            time.sleep(0.01)


def _age(path: Path) -> float | None:
    try:
        return time.time() - path.stat().st_mtime
    except OSError:
        return None


# errors that mean "another process has the lock"; any other error means the folder cannot be locked
HELD = {errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK, getattr(errno, "EDEADLOCK", errno.EDEADLK), errno.EDEADLK}


def _os_lock(handle) -> bool:
    """Take the OS lock on byte 0 of an open file. False when another process has it."""
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError as error:
        if error.errno in HELD:
            return False
        raise


def _os_unlock(handle) -> None:
    if os.name == "nt":
        import msvcrt
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


class Lock:
    """`with Lock(records_dir):` — only one command at a time reads and writes the records.
    `with Lock(records_dir, MAP_LOCK_NAME):` — only one command at a time writes the diagram and the comparison pages.

    `wait` is how long to wait for a lock that another command holds (None: WAIT_SECONDS). With 0 it is tried once:
    a command that only reads the records does not wait for one that writes them. A folder that cannot be written
    raises NotWritable at once."""

    def __init__(self, records_dir: Path, name: str = LOCK_NAME, wait: float | None = None):
        out = records_dir / OUT_DIR          # the lock file stays, and it cannot be read while it is held:
        self.path = out / name               # it is kept with the other files that git does not track
        self.mark = out / (name + MARK_END)
        self.takeover = out / (name + TAKEOVER_END)
        self.wait = WAIT_SECONDS if wait is None else wait
        self.handle = None

    def __enter__(self) -> "Lock":
        deadline = time.monotonic() + self.wait
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise NotWritable(str(self.path.parent), error) from None
        try:
            self.handle = open(self.path, "a+b")
        except OSError:                      # the mark tells whether the folder can be written at all
            self.handle = None
        while self.handle is not None:
            try:
                if _os_lock(self.handle):
                    return self
            except OSError:                  # this folder cannot be locked: use a mark file instead
                self.handle.close()
                self.handle = None
                break
            if time.monotonic() >= deadline:
                self.handle.close()
                self.handle = None
                raise Busy(str(self.path))
            _pause()
        while True:
            try:
                if _make(self.mark):
                    return self
            except PermissionError:          # Windows: another command may be removing its mark at this moment
                error = _writable(self.mark.parent)
                if error is not None:
                    raise NotWritable(str(self.mark.parent), error) from None
            except OSError as error:
                raise NotWritable(str(self.mark.parent), error) from None
            self._take_over_a_dead_mark()
            if time.monotonic() >= deadline:
                raise Busy(str(self.mark))
            _pause()

    def __exit__(self, *exc) -> None:
        if self.handle is not None:
            try:
                _os_unlock(self.handle)
            finally:
                self.handle.close()
                self.handle = None
        else:
            _remove(self.mark)

    def _take_over_a_dead_mark(self) -> None:
        """Remove a mark that is older than STALE_SECONDS.

        Two waiting commands must not both remove it: the second would remove the
        fresh mark of the first. So the removal has its own mark, and the age is
        looked at again after that mark is made.
        """
        age = _age(self.mark)
        if age is None or age <= STALE_SECONDS:
            return
        try:
            made = _make(self.takeover)
        except OSError:
            made = False
        if not made:
            other = _age(self.takeover)
            if other is not None and other > STALE_SECONDS:
                _remove(self.takeover)
            return
        try:
            age = _age(self.mark)
            if age is not None and age > STALE_SECONDS:
                _remove(self.mark)
        finally:
            _remove(self.takeover)


def _temporary(records_dir: Path, text: str) -> Path:
    """Write `text` to a new file beside the records, to be put in place later."""
    folder = records_dir / OUT_DIR / "tmp"
    folder.mkdir(parents=True, exist_ok=True)
    temporary = folder / f"{os.getpid()}-{next(_counter)}.tmp"
    try:
        temporary.write_text(text, encoding="utf-8", newline="\n")
    except OSError:
        temporary.unlink(missing_ok=True)
        raise
    return temporary


def _put(temporary: Path, path: Path) -> None:
    """Put a temporary file in place of `path` in 1 step."""
    path.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(REPLACE_TRIES):
        try:
            os.replace(temporary, path)
            return
        except PermissionError:  # Windows: a reader has the file open at this moment
            if attempt == REPLACE_TRIES - 1:
                temporary.unlink(missing_ok=True)
                raise
            time.sleep(0.01)


def write_text(records_dir: Path, path: Path, text: str) -> None:
    """Put `text` in `path` in 1 step. Call it while holding the lock."""
    _put(_temporary(records_dir, text), path)


def remove(path: Path) -> None:
    """Remove a file that the commands made, when it is there. Call it while holding the lock."""
    _remove(path)


def written_mark(records_dir: Path) -> str:
    """The mark of the last time record files were written. "" when there is none."""
    try:
        return (records_dir / OUT_DIR / WRITTEN_NAME).read_text(encoding="utf-8")
    except (OSError, ValueError):
        return ""


def mark_written(records_dir: Path) -> None:
    """Record files were written: a diagram made from them as they were before must not be written any more.
    Call it while holding the lock. When the mark cannot be written, the diagram may stay old until the next command."""
    try:
        write_text(records_dir, records_dir / OUT_DIR / WRITTEN_NAME, os.urandom(8).hex())
    except OSError:
        pass


# ---------------------------------------------------------------- writing several files

PENDING_NAME = "pending.json"        # in OUT_DIR: what a command was writing when it stopped
KEPT_NAME = "pending.kept.json"      # in OUT_DIR: what was not written, because a person had changed the file


class NotWritten(Exception):
    """Writing stopped before any record file was changed."""


class PartlyWritten(Exception):
    """Writing stopped partway. `written` and `left` are paths relative to the records folder."""

    def __init__(self, error: OSError, written: list[str], left: list[str]):
        super().__init__(str(error))
        self.error, self.written, self.left = error, written, left


class NotFinished(Exception):
    """The rest of a command that stopped partway could not be written. `left` are paths relative to the records
    folder. The list of what is to be written stays, so the next command tries again."""

    def __init__(self, error: OSError, left: list[str]):
        super().__init__(str(error))
        self.error, self.left = error, left


@dataclass
class Finished:
    """What `finish_pending` did: files it wrote, and files it left because a person had changed them."""
    written: list[str]
    edited: list[str]


def _digest(path: Path) -> str | None:
    """A fingerprint of the bytes of a file. None when there is no file."""
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except FileNotFoundError:
        return None


def _name(records_dir: Path, path: Path) -> str:
    return path.relative_to(records_dir).as_posix()


def write_all(records_dir: Path, writes: dict[Path, str]) -> None:
    """Write several files so that a stop partway can be finished by the next command.

    1. every new text goes to a temporary file (most failures happen here, before any record changes)
    2. the list of what is to be written, with a fingerprint of each file as it was, goes to PENDING_NAME
    3. the temporary files are put in place, one by one
    4. the list is removed
    A stop in 3 leaves the list: `finish_pending` writes the rest. Call it while holding the lock.
    """
    if not writes:
        return
    pending = records_dir / OUT_DIR / PENDING_NAME
    temporaries: dict[Path, Path] = {}
    try:
        for path, text in writes.items():
            temporaries[path] = _temporary(records_dir, text)
        plan = [{"path": _name(records_dir, path), "before": _digest(path), "text": text} for path, text in writes.items()]
        write_text(records_dir, pending, json.dumps({"files": plan}, ensure_ascii=False))
    except OSError as error:
        for temporary in temporaries.values():
            temporary.unlink(missing_ok=True)
        raise NotWritten(str(error)) from error
    written: list[str] = []
    try:
        for path, temporary in temporaries.items():
            try:
                _put(temporary, path)
            except OSError as error:
                for rest in temporaries.values():
                    rest.unlink(missing_ok=True)
                raise PartlyWritten(error, written,
                                    [_name(records_dir, p) for p in writes if _name(records_dir, p) not in written])
            written.append(_name(records_dir, path))
    finally:
        if written:
            mark_written(records_dir)
    _remove(pending)


@dataclass
class Pending:
    """What `finish_pending` would write, read without writing: the texts by full path, and the files it would leave
    because a person had changed them."""
    texts: dict[Path, str]
    written: list[str]       # paths relative to the records folder, of the texts
    edited: list[str]


def read_pending(records_dir: Path) -> Pending | None:
    """The rest of a command that stopped partway, as `finish_pending` judges it, with nothing written or removed.
    None when nothing was left, or the list cannot be read."""
    try:
        plan = json.loads((records_dir / OUT_DIR / PENDING_NAME).read_text(encoding="utf-8"))["files"]
        pending = Pending({}, [], [])
        for entry in plan:
            path = records_dir / entry["path"]
            state = _state(path, entry)
            if state == "edited":
                pending.edited.append(entry["path"])
            elif state == "left":
                pending.texts[path] = entry["text"]
                pending.written.append(entry["path"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return pending


def _state(path: Path, entry: dict) -> str:
    """How a file of the list stands: "done" (it has the new text), "edited" (a person changed it after the stop),
    or "left" (it is as it was, and the new text is still to be written)."""
    now = _digest(path)
    if now == hashlib.sha256(entry["text"].encode("utf-8")).hexdigest():
        return "done"
    if now != entry["before"]:
        return "edited"
    return "left"


def finish_pending(records_dir: Path) -> Finished | None:
    """Write what a command that stopped partway did not write. None when nothing was left.

    A file that already has the new text is left alone, so running this again changes nothing.
    A file that is neither as it was nor as it was to be was changed by a person after the stop:
    it is not written, and its new text is kept in KEPT_NAME. Call it while holding the lock.
    """
    pending = records_dir / OUT_DIR / PENDING_NAME
    try:
        plan = json.loads(pending.read_text(encoding="utf-8"))["files"]
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError):
        _remove(pending)                     # cannot be read: there is nothing it can tell
        return Finished([], [])
    written, edited, kept = [], [], []
    try:
        for n, entry in enumerate(plan):
            path = records_dir / entry["path"]
            try:
                state = _state(path, entry)
                if state == "done":
                    continue                 # written before the stop, or by an earlier finish
                if state == "edited":
                    edited.append(entry["path"])
                    kept.append(entry)
                    continue
                write_text(records_dir, path, entry["text"])
            except OSError as error:         # held open, or no room on the disk: the list stays for the next command
                raise NotFinished(error, [e["path"] for e in plan[n:]]) from error
            written.append(entry["path"])
    finally:
        if written:
            mark_written(records_dir)
    if kept:
        try:
            write_text(records_dir, records_dir / OUT_DIR / KEPT_NAME,
                       json.dumps({"files": kept}, ensure_ascii=False))
        except OSError as error:
            raise NotFinished(error, [f"{OUT_DIR}/{KEPT_NAME}"]) from error
    _remove(pending)
    return Finished(written, edited)
