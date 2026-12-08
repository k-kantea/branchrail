"""Keep a copy of the records inside git, and bring files back from it.

The records folder is kept out of git's tracking, so git commands such as
stash, clean, checkout and reset leave it alone. The branchrail.toml that names
a records folder in another place is put in the excludes of the repository, so
`git clean -fd` leaves it too. `git clean -fdx` still deletes both. The copy
made here survives that.

The copy is a line of commits on a ref of its own. The records folder
`branchrail` at the top of the repository has `refs/branchrail/records`; a records
folder anywhere else has `refs/branchrail/records-` and 16 characters made from
its path in the repository, so 2 records folders never share a copy. On a disk
that takes 2 names that differ only in case as 1 name, the path is taken in
small letters, so 1 folder keeps 1 copy however its path is written.

A copy is not a branch: `git branch` does not list it and `git push` does not send
it. Making a copy does not touch the checked-out branch, the index or any
file. The file contents are stored as they are (`--no-filters`), so a file
comes back with exactly the same bytes.

The message of a copy of a records folder that is not `branchrail` at the top also says where the folder is
(PLACE_KEY and its path from the top), because the name of the ref cannot be turned back into the path.
`git clean -fdx` takes away the records folder and the branchrail.toml that names it: `restore` then reads
the place from the copies.

In the copy: the files of the records only (records.RECORD_FILES, and what is in records.RECORD_FOLDERS). Not in it: the artifacts
folder, `_out` with the lock, and any other file or folder in the records folder.
"""
from __future__ import annotations

import hashlib
import os
import re
import string
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import store
from .locate import _existing, _inside, git
from .records import POINTER_NAME, RECORD_FILES, RECORD_FOLDERS

REF = "refs/branchrail/records"          # the copy of the folder `branchrail` at the top of the repository
PLACE_KEY = "records: "                  # the line of the message of a copy that gives the place of its records folder
FOLDING_SYSTEMS = ("win32", "darwin")    # where a disk usually takes 2 names that differ only in case as 1 name
_SWAP = str.maketrans(string.ascii_letters, string.ascii_uppercase + string.ascii_lowercase)
# Both are kept by the path as it is written: 2 paths that Windows takes as equal are 2 folders on a disk that
# tells the case apart.
_refs: dict[str, str] = {}
_blind: dict[str, bool] = {}
_asked: dict[str, tuple[str, Path | None] | None] = {}
_WHO = {"GIT_AUTHOR_NAME": "Branchrail", "GIT_AUTHOR_EMAIL": "branchrail@localhost",
        "GIT_COMMITTER_NAME": "Branchrail", "GIT_COMMITTER_EMAIL": "branchrail@localhost"}


def _files(records_dir: Path) -> list[Path]:
    """The files that go into the copy, in a fixed order: the records, as records.RECORD_FILES and RECORD_FOLDERS name
    them. A project made inside the records folder, and anything else put there, stays out of the copy (50 files of
    such a project made 50 of the 58 files of a copy, on each write)."""
    found = [records_dir / name for name in RECORD_FILES if (records_dir / name).is_file()]
    for name in RECORD_FOLDERS:
        if (records_dir / name).is_dir():
            found += [path for path in (records_dir / name).rglob("*") if path.is_file()]
    return sorted(found)


def _text(out: bytes | None) -> str | None:
    return None if out is None else out.decode("utf-8", errors="replace").strip()


def case_blind(records_dir: Path) -> bool:
    """The disk of this records folder takes 2 names that differ only in case as 1 name.

    macOS and Windows can also have a disk, or a folder, that tells the case apart, so the disk itself is
    asked: the first path, from the records folder upwards, that is there and has a letter from A to Z in
    its name is looked up with those letters in the other case. Other systems are not asked: there the
    names of the copies never folded the case, and the copies made before must keep their names.
    """
    key = str(records_dir)
    if key not in _blind:
        _blind[key] = sys.platform in FOLDING_SYSTEMS and _same_in_other_case(records_dir)
    return _blind[key]


def _same_in_other_case(start: Path) -> bool:
    for path in (start, *start.parents):
        other = path.name.translate(_SWAP)
        if other == path.name:
            continue
        try:
            here = os.stat(path)
        except OSError:                      # not there (yet): the folder above is on the same disk
            continue
        try:
            return os.path.samestat(here, os.stat(path.with_name(other)))
        except OSError:                      # no such name: the disk tells the case apart
            return False
    return True                              # nothing to look up: what such a disk usually does


def _repo(records_dir: Path) -> Path:
    """The folder that git runs in for this records folder: the nearest one, from the folder above it upwards, that is
    there. `git clean -fdx` takes away the records folder, and the folders above it in which git tracks no file."""
    return _existing(records_dir.parent)


def _ask(path: Path) -> tuple[str, Path | None] | None:
    """`path` as a path from the top of its repository, and the file of excludes of the repository (None when git does
    not say). None when it is not in a repository. 1 question to git answers both, and the answer is kept: a command
    asks git about 1 path once."""
    if str(path) not in _asked:
        here = _repo(path)
        out = git(here, "rev-parse", "--show-prefix", "--git-path", "info/exclude")
        lines = out.decode("utf-8", errors="replace").splitlines() if out is not None else []
        below = Path(os.path.relpath(path, here)).as_posix()
        _asked[str(path)] = None if out is None else (
            (lines or [""])[0] + below, here / lines[1] if len(lines) > 1 and lines[1] else None)
    return _asked[str(path)]


def _ref_for(path: str, records_dir: Path) -> str:
    """The ref of the copy of `records_dir`, whose path from the top of the repository is `path`."""
    key = path.lower() if case_blind(records_dir) else path
    return REF if key == "branchrail" else f"{REF}-{hashlib.sha1(key.encode('utf-8')).hexdigest()[:16]}"


def ref_of(records_dir: Path) -> str | None:
    """Where the copy of this records folder is kept. None when the folder is not in a git repository."""
    if str(records_dir) in _refs:
        return _refs[str(records_dir)]
    asked = _ask(records_dir)
    if asked is None:
        return None
    ref = _ref_for(asked[0], records_dir)
    _refs[str(records_dir)] = ref
    return ref


def _said(message: str) -> str | None:
    """The place of the records folder that the message of a copy gives. None in a copy made before copies gave it."""
    found = [line[len(PLACE_KEY):] for line in message.splitlines() if line.startswith(PLACE_KEY)]
    return found[-1] if found else None


def _message(repo: Path, commit: str) -> str:
    return _text(git(repo, "log", "-1", "--format=%B", commit)) or ""


def backup(records_dir: Path, message: str) -> str:
    """Copy the record files into git.

    Returns "made", "same" (nothing changed), "none" (the records folder is not in a
    repository) or "failed" (it is, and git failed). Call it while holding the lock.
    """
    result = _backup(records_dir, message)
    if result == "none" and git(_repo(records_dir), "rev-parse", "--git-dir") is not None:
        return "failed"
    return result


def _backup(records_dir: Path, message: str) -> str:
    """The tree is built in an index file of its own, so the index of the repository is not touched.

    A copy of a records folder that is not `branchrail` at the top gives the place of the folder in its message. The
    newest copy is "same" only when it gives the place too: a copy made before copies gave it is followed by one that does.
    """
    repo = _repo(records_dir)
    files = _files(records_dir)
    ref = ref_of(records_dir)
    if not files or ref is None:
        return "none"
    place = "" if ref == REF else _ask(records_dir)[0]
    message += f"\n\n{PLACE_KEY}{place}" if place else ""
    names = "".join(path.as_posix() + "\n" for path in files).encode("utf-8")
    hashed = (_text(git(repo, "hash-object", "-w", "--no-filters", "--stdin-paths", data=names)) or "").split()
    if len(hashed) != len(files):
        return "none"
    rows = b"".join(f"100644 {blob}\t{path.relative_to(records_dir).as_posix()}".encode("utf-8") + b"\0"
                    for path, blob in zip(files, hashed))
    index = records_dir / store.OUT_DIR / "tmp" / f"index-{os.getpid()}"
    index.parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, GIT_INDEX_FILE=str(index), **_WHO)
    try:
        if git(repo, "update-index", "-z", "--add", "--index-info", data=rows, env=env) is None:
            return "none"
        root = _text(git(repo, "write-tree", env=env))
    finally:
        index.unlink(missing_ok=True)
        index.with_name(index.name + ".lock").unlink(missing_ok=True)
    if not root:
        return "none"
    before = (_text(git(repo, "rev-parse", "--quiet", ref, f"{ref}^{{tree}}")) or "").split()
    parent = before[0] if len(before) == 2 else None
    if parent and before[1] == root and (not place or _said(_message(repo, parent)) == place):
        return "same"
    commit = _text(git(repo, "commit-tree", root, "-m", message, *(["-p", parent] if parent else []), env=env))
    if not commit or git(repo, "update-ref", ref, commit) is None:
        return "none"
    return "made"


def saved(records_dir: Path) -> list[tuple[str, str]] | None:
    """The files in the newest copy, as (the name git gives to the content, the file name). None without a copy.

    The names are paths from the records folder. `--full-tree` lists them all also when the records folder is in a
    folder below the top of the repository: without it, git lists only the files of the folder it runs in.
    """
    ref = ref_of(records_dir)
    listing = git(_repo(records_dir), "ls-tree", "-r", "-z", "--full-tree", ref) if ref else None
    if listing is None:
        return None
    entries = []
    for row in listing.split(b"\0"):
        if row:
            meta, name = row.split(b"\t", 1)
            entries.append((meta.split()[2].decode(), name.decode("utf-8")))
    return entries


def contents(records_dir: Path, blobs: list[str]) -> list[bytes] | None:
    """What the copy holds under each of these names. None when git cannot give all of them."""
    out = git(_repo(records_dir), "cat-file", "--batch", data="".join(blob + "\n" for blob in blobs).encode())
    bodies, position = [], 0
    try:
        for _ in blobs:
            end = (out or b"").index(b"\n", position)
            size = int(out[position:end].split()[2])
            bodies.append(out[end + 1:end + 1 + size])
            position = end + 1 + size + 1
    except (ValueError, IndexError):
        return None
    return bodies


def blob_id(data: bytes, like: str) -> str:
    """The name git gives to this content. `like` is a name from the same repository: its length tells the hash."""
    return hashlib.new("sha1" if len(like) == 40 else "sha256", b"blob %d\0" % len(data) + data).hexdigest()


class Unreadable(Exception):
    """Files of the records folder that are there and cannot be opened. Nothing was brought back."""

    def __init__(self, names: list[str]):
        super().__init__(", ".join(names))
        self.names = names


def restore(records_dir: Path) -> tuple[list[str], int, list[str]] | None:
    """Bring back the files that are in the copy and not in the records folder. Call it while holding the lock.

    A file that is there is never overwritten. Returns the names brought back,
    the number of files that were already the same, and the names of files that
    differ from the copy. None when there is no copy. When a file that is there
    cannot be opened, nothing is brought back and `Unreadable` names the files.
    """
    entries = saved(records_dir)
    bodies = contents(records_dir, [blob for blob, _ in entries]) if entries is not None else None
    if bodies is None:
        return None
    missing, same, different, unreadable = [], 0, [], []
    for (_, name), body in zip(entries, bodies):
        target = records_dir / name
        if not target.exists():
            missing.append((target, name, body))
            continue
        try:
            there = target.read_bytes()
        except OSError:
            unreadable.append(name)
            continue
        if there == body:
            same += 1
        else:
            different.append(name)
    if unreadable:
        raise Unreadable(unreadable)
    try:
        for target, _, body in missing:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(body)
    finally:
        if missing:
            store.mark_written(records_dir)
    return [name for _, name, _ in missing], same, different


# ---------------------------------------------------------------- the place of the records, and git clean -fd

@dataclass
class Kept:
    """A copy of a records folder that gives the place of the folder."""
    path: str            # the records folder, as a path from the top of the repository
    folder: Path         # the same folder, as a full path
    time: str            # when its newest copy was made, as the records write a time


def kept(folder: Path) -> list[Kept]:
    """The copies of the records folders other than `branchrail` at the top, in the repository of `folder`, newest
    first. Empty without git. Left out: a copy made before copies gave their place, and a copy whose place would have
    another copy (its message was not written by Branchrail)."""
    here = _existing(folder)
    up = git(here, "rev-parse", "--show-cdup")
    out = git(here, "for-each-ref", "--sort=-committerdate",
              "--format=%00%(refname)%00%(committerdate:iso-strict)%00%(contents)", f"{REF}-*")
    if up is None or out is None:
        return []
    top = (here / (_text(up) or "")).resolve()
    parts = out.decode("utf-8", errors="replace").split("\0")[1:]
    found = []
    for ref, when, message in zip(parts[0::3], parts[1::3], parts[2::3]):
        path = _said(message)
        if path is not None and _ref_for(path, top / path) == ref:
            found.append(Kept(path, top / path, _minutes(when)))
    return found


def _minutes(when: str) -> str:
    try:
        return datetime.fromisoformat(when.strip()).isoformat(timespec="minutes")
    except ValueError:
        return when.strip()


def keep_out(project: Path, records_dir: Path) -> None:
    """Put the branchrail.toml of `project` in the excludes of its repository (`.git/info/exclude`), when it is not
    there yet. `git clean -fd` then leaves it, as it leaves the records folder; git still tracks it once it is committed.

    When the records folder is below `project` and `project` is in the repository of the records folder, the answer git
    gave about the records folder serves, and git is not asked again. Nothing is said when the file of excludes cannot
    be written: the records are written all the same.
    """
    asked = _ask(records_dir)
    top = records_dir
    for _ in Path(asked[0]).parts if asked else ():
        top = top.parent
    inside = _inside(project, top) if asked and asked[1] and _inside(records_dir, project) else None
    if inside is not None:
        path, exclude = ("" if inside == "." else Path(inside).as_posix() + "/") + POINTER_NAME, asked[1]
    else:
        pointer = _ask(project / POINTER_NAME)
        if pointer is None or pointer[1] is None:
            return
        path, exclude = pointer
    line = ("/" + re.sub(r"([\\*?\[])", r"\\\1", path)).encode("utf-8")     # this path only, and no other
    try:
        there = exclude.read_bytes() if exclude.is_file() else b""
        if line in (row.rstrip(b"\r") for row in there.splitlines()):
            return
        exclude.parent.mkdir(parents=True, exist_ok=True)
        with open(exclude, "ab") as file:
            file.write((b"\n" if there and not there.endswith(b"\n") else b"") + line + b"\n")
    except OSError:
        pass
