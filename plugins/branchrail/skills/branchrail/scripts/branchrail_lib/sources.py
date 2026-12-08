"""Keep copies of the files that evidence lines cite, so that a line stays true after its source is rewritten.

An evidence line says that a text is in a source file. Some sources are rewritten later (a list of measured
values, for example), and the text goes. The commands that write evidence lines (`set` and `edit` with
`--evidence`) make sure the text is in the source, and then keep a copy of the source in git. The check looks
in the copies of a source only when the text is not in the source as it is now: when a copy has it, the line
is not an error.

The copies are a line of commits on a ref of their own, beside the copy of the records (backup.py):
`refs/branchrail/sources`, with the same 16 characters at the end as the copy of the records when the records
folder is not at the top of the repository. The tree has 1 folder for each source, named from its path, and
in it 1 file for each content that was kept, named by the name git gives to the content. A content kept twice
is 1 file. `restore` does not read this ref, so the copies never come back into the records folder.

Not kept: a file larger than LIMIT, and anything in a folder that is not in a git repository.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

from . import backup, forms, store
from .locate import git
from .records import Project, read_text

REF = "refs/branchrail/sources"
LIMIT = 1_000_000                    # bytes: a larger source is not kept
_texts: dict[str, str] = {}          # the name git gives to a content -> its text in 1 line (a content never changes)


def ref_of(records_dir: Path) -> str | None:
    """Where the copies of the sources of this records folder are kept. None when it is not in a git repository."""
    records = backup.ref_of(records_dir)
    return None if records is None else REF + records[len(backup.REF):]


def folder_of(project: Project, path: Path) -> str:
    """The folder of a source in the tree: 16 characters made from its path from the project.

    A path can go above the project (a `sources` folder of the settings), and a tree cannot hold `..`. Where the
    disk does not tell the case of names apart, `Docs/a.md` and `docs/a.md` are 1 file, so 1 folder. The disk is
    asked as for the copy of the records, so the 2 copies always agree.
    """
    try:
        key = Path(os.path.relpath(path.resolve(), project.root.resolve())).as_posix()
    except ValueError:               # on Windows: another drive
        key = path.resolve().as_posix()
    key = key.lower() if backup.case_blind(project.records_dir) else key
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def _head(repo: Path, ref: str) -> tuple[str, str] | None:
    """The newest commit of the ref and its tree. ("", "") when there is no ref yet; None when git cannot tell."""
    out = git(repo, "for-each-ref", "--format=%(objectname) %(tree)", ref)
    if out is None:
        return None
    parts = (out.decode("utf-8", errors="replace").splitlines() or [""])[0].split()
    return (parts[0], parts[1]) if len(parts) == 2 else ("", "")


def cited(project: Project) -> list[Path]:
    """The sources of the evidence lines whose text is in the source as it is now, each once."""
    found: dict[Path, None] = {}
    for item in project.items:
        for line in item.evidence:
            path = project.find_source(line.source)
            if path is None or path in found or not project.source_allowed(path):
                continue
            try:
                text = read_text(path)
            except OSError:
                continue
            if forms.one_line(line.text) in forms.one_line(text):
                found[path] = None
    return list(found)


def keep(project: Project, paths: list[Path]) -> str:
    """Keep a copy of each of these files. Call it while holding the lock, after the records are written.

    When there are no copies yet, the sources of the evidence lines that hold now are kept too: the lines written
    before copies were kept are then kept from now on. Returns "made", "same" (nothing new to keep), "none" (not in
    a repository) or "failed" (git failed).
    """
    records_dir = project.records_dir
    repo, ref = records_dir.parent, ref_of(records_dir)
    head = _head(repo, ref) if ref else None
    if head is None:
        return "failed" if ref and git(repo, "rev-parse", "--git-dir") is not None else "none"
    parent, tree = head
    wanted = list(dict.fromkeys([*paths, *(cited(project) if not parent else [])]))
    files = [p for p in wanted if p.is_file() and p.stat().st_size <= LIMIT]
    if not files:
        return "same"
    names = "".join(p.resolve().as_posix() + "\n" for p in files).encode("utf-8")
    out = git(repo, "hash-object", "-w", "--no-filters", "--stdin-paths", data=names)
    blobs = (out or b"").decode("utf-8", errors="replace").split()
    if len(blobs) != len(files):
        return "failed"
    rows = b"".join(f"100644 {blob}\t{folder_of(project, p)}/{blob}".encode("utf-8") + b"\0"
                    for p, blob in zip(files, blobs))
    index = records_dir / store.OUT_DIR / "tmp" / f"sources-{os.getpid()}"
    index.parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, GIT_INDEX_FILE=str(index), **backup._WHO)
    try:
        if tree and git(repo, "read-tree", tree, env=env) is None:
            return "failed"
        if git(repo, "update-index", "-z", "--add", "--index-info", data=rows, env=env) is None:
            return "failed"
        root = (git(repo, "write-tree", env=env) or b"").decode().strip()
    finally:
        index.unlink(missing_ok=True)
        index.with_name(index.name + ".lock").unlink(missing_ok=True)
    if not root:
        return "failed"
    if root == tree:
        return "same"
    commit = (git(repo, "commit-tree", root, "-m", "branchrail sources", *(["-p", parent] if parent else []),
                  env=env) or b"").decode().strip()
    if not commit or git(repo, "update-ref", ref, commit, parent or "0" * len(commit)) is None:
        return "failed"
    return "made"


class Copies:
    """The kept copies of the sources of 1 records folder, read from git only when the check first needs them."""

    def __init__(self, project: Project):
        self.project = project
        self.listing: dict[str, list[str]] | None = None

    def _list(self) -> dict[str, list[str]]:
        if self.listing is None:
            self.listing = {}
            ref = ref_of(self.project.records_dir)
            out = git(self.project.records_dir.parent, "ls-tree", "-r", "-z", "--full-tree", ref) if ref else None
            for row in (out or b"").split(b"\0"):
                if row:
                    meta, name = row.split(b"\t", 1)
                    folder, _, _ = name.decode("utf-8", errors="replace").partition("/")
                    self.listing.setdefault(folder, []).append(meta.split()[2].decode())
        return self.listing

    def have(self, path: Path, text: str) -> bool:
        """A kept copy of the source `path` holds `text` (spaces compared as 1, as the check does)."""
        blobs = self._list().get(folder_of(self.project, path), [])
        missing = [b for b in blobs if b not in _texts]
        if missing:
            bodies = backup.contents(self.project.records_dir, missing) or []
            for blob, body in zip(missing, bodies):
                _texts[blob] = forms.one_line(body.decode("utf-8", errors="replace"))
        wanted = forms.one_line(text)
        return any(wanted in _texts[b] for b in blobs if b in _texts)
