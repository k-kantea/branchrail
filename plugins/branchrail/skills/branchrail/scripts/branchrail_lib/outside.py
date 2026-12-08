"""What the record files alone cannot tell: the backup, and the real git.

`checks.run` reads only the record files. Here the records are compared with
2 things outside them:

- the newest backup: a history line that is in the backup and not in the item
  file was taken out by hand (`history-lost`, an error)
- the working places and branches of the repository: 7 kinds of difference
  between what the records say and what is there (warnings)

Without git there is nothing to compare with, and nothing is reported.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from . import backup, checks, forms, goals, locate
from .checks import Finding
from .messages import LEVEL
from .records import CARRY, FINISHED, POINTER_NAME, Item, Project, Session, history_lines, parse_time

HEADS = "refs/heads/"
SAME_MINUTE = timedelta(minutes=1)     # the start of a session is written to the minute


def _text(data: bytes) -> str:
    return data.decode("utf-8-sig", errors="replace")


def _utf8(data: bytes) -> bool:
    try:
        data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return False
    return True


def _changed(project: Project) -> list[tuple[str, bytes | None, bytes]]:
    """The item files that differ from the newest backup: (name, the file now or None, the file in the backup)."""
    records_dir = project.records_dir
    different = []
    for blob, name in backup.saved(records_dir) or []:
        if not name.startswith("items/") or not name.lower().endswith(".md"):
            continue
        try:
            now = (records_dir / name).read_bytes()
        except OSError:
            if (records_dir / name).is_file():       # it is there and cannot be opened: the check says so
                continue
            now = None
        if now is not None and not _utf8(now):       # the check says so, and nothing is put back in it
            continue
        if now is None or backup.blob_id(now, blob) != blob:
            different.append((blob, name, now))
    if not different:
        return []
    before = backup.contents(records_dir, [blob for blob, _, _ in different])
    return [(name, now, old) for (_, name, now), old in zip(different, before or [])]


def _lost(now: bytes | None, old: bytes) -> list[tuple[str, str]]:
    """The history lines of the backup that the file no longer has."""
    have = Counter(line for line, _ in history_lines(_text(now))) if now is not None else Counter()
    gone = []
    for line, written in history_lines(_text(old)):
        if have[line] > 0:
            have[line] -= 1
        else:
            gone.append((line, written))
    return gone


def lost_history(project: Project) -> list[Finding]:
    """History lines that the newest backup has and the item file has not."""
    return [Finding(LEVEL["history-lost"], "history-lost", project.rel(project.records_dir / name), {"line": line})
            for name, now, old in _changed(project) for line, _ in _lost(now, old)]


def put_back(project: Project) -> tuple[dict[Path, str], int, list[str]]:
    """The item files with their lost history lines back in: (path: new text), the lines, files it could not mend.

    The lines of the backup come first, in their order; a line that is only in
    the file follows. When every line has a time, they are put in the order of time.
    Nothing else in the file changes.
    """
    writes: dict[Path, str] = {}
    count, left = 0, []
    for name, now, old in _changed(project):
        gone = _lost(now, old)
        if not gone:
            continue
        if now is None:                      # the whole file is gone: `restore` brings it back as it was
            left.append(name)
            continue
        before = history_lines(_text(old))
        rest = Counter(line for line, _ in before)
        extra = []
        for line, written in history_lines(_text(now)):
            if rest[line] > 0:
                rest[line] -= 1
            else:
                extra.append((line, written))
        merged = [*before, *extra]
        times = [parse_time(line[2:].split(" ", 1)[0]) if line.startswith("- ") else None for line, _ in merged]
        if all(times):
            merged = [pair for _, pair in sorted(zip(times, merged), key=lambda both: both[0])]
        try:
            writes[project.records_dir / name] = forms.replace_lines(_text(now), "History", [w for _, w in merged])
        except ValueError:                   # the top fields cannot be read
            left.append(name)
            continue
        count += len(gone)
    return writes, count, left


def _fate(session: Session, updated: dict, index: dict) -> str | None:
    """What became of the items a session updated: all "dropped", all "finished", or None (some go on, or none).

    `updated` is what checks.updated_by gives for the items of the project.
    An item whose lower items are alternatives is passed over when the session
    also updated an item below it: what the session wrote on it is the question
    and the choice, and the work of the session is in the alternative.
    """
    mine = updated.get(session.id, [])
    chains = [checks._ancestors(i, index) for i in mine]
    choices = {a.id for chain in chains for a in chain[1:] if a.pick == "one"}
    mine = [i for i in mine if i.id not in choices]
    if not mine:
        return None
    states = ["dropped" if any(a.status == "dropped" for a in checks._ancestors(i, index)) else i.status
              for i in mine]
    if all(state == "dropped" for state in states):
        return "dropped"
    return "finished" if all(state in FINISHED for state in states) else None


def _chosen(item: Item, index: dict[str, Item]) -> Item | None:
    """The alternative that `item` is in (or is), when `pick` kept it and it is neither done nor dropped. Else None.

    `pick` writes nothing on the alternatives it keeps: an alternative is kept when the last question on the item
    above it has its decision, and every other alternative is dropped. While 2 or more go on, which one was
    chosen is not in the records.
    """
    for alternative in checks._ancestors(item, index):
        above = index.get(alternative.parent) if alternative.parent else None
        if above is None or above.pick != "one":
            continue
        if alternative.status in FINISHED or any(a.status == "dropped" for a in checks._ancestors(above, index)):
            return None
        lines = [h for h in above.history if h.word != CARRY]
        asked = [n for n, h in enumerate(lines) if h.word == "ask"]
        if not asked or asked[-1] + 1 >= len(lines):        # never asked, or waiting for the decision
            return None
        siblings = [i for i in index.values() if i.parent == above.id and i is not alternative]
        return alternative if all(sibling.status == "dropped" for sibling in siblings) else None
    return None


def _refs(folder: Path, *args: str) -> list[list[str]] | None:
    out = locate.git(folder, "for-each-ref", *args, HEADS)
    return None if out is None else [row.split("\t") for row in out.decode("utf-8", errors="replace").splitlines()]


def branches_left(top: Path) -> set[str] | None:
    """The branches that are not merged into the branch of the working place `top`, as the check finds them
    (branch-unmerged). None when git cannot tell."""
    every, merged = _refs(top, "--format=%(refname)"), _refs(top, "--merged", "HEAD", "--format=%(refname)")
    if every is None or merged is None:
        return None
    return {row[0][len(HEADS):] for row in every} - {row[0][len(HEADS):] for row in merged}


def _untracked(place: locate.WorkingPlace, below: Path, twin: Path) -> int | None:
    """How many files in `twin` git does not track. None when the folder is a copy that git made.

    Records that git tracks are copied into every working place: those copies are not misplaced.
    Files that git does not track (ignored ones too) were put there by hand.
    """
    out = locate.git(place.top, "ls-files", "-t", "--cached", "--others", "-z", "--", below.as_posix())
    if out is None:                          # git could not tell: every file counts
        return sum(path.is_file() for path in twin.rglob("*"))
    tags = [entry[:1] for entry in out.split(b"\0") if entry]
    untracked = tags.count(b"?")
    return None if untracked == 0 and len(tags) > untracked else untracked


def _elsewhere(project: Project, places: list[locate.WorkingPlace]) -> list[Finding]:
    """The other working places that have a folder where the first one has the records folder.

    Unless git tracks the records, no working place gets that folder by itself: files that belong
    in the records (artifacts, most likely) were put into the working place they were made in.
    """
    try:
        below = project.records_dir.relative_to(places[0].top)
    except ValueError:                       # the records are kept outside the repository
        return []
    found = []
    for place in places[1:]:
        twin = place.top / below
        try:
            if not twin.is_dir() or twin.samefile(project.records_dir):
                continue
            files = _untracked(place, below, twin)
        except OSError:
            continue
        if files is None:
            continue
        name = locate.place_value(place.top, places)
        found.append(Finding(LEVEL["records-elsewhere"], "records-elsewhere", f"{name}/{below.as_posix()}",
                             {"name": name, "folder": below.as_posix(), "files": files,
                              "first": places[0].top.name}))
    return found


def made_at(top: Path) -> datetime | None:
    """When git made the working place `top`. None when it cannot be told.

    `git worktree add` writes the file `commondir` in the folder that git keeps for the working place, and no
    git command writes it again (moving and repairing the working place write other files): its time is when the
    working place was made. The `.git` file at the top of the working place names that folder.
    """
    try:
        line = (top / ".git").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:                          # the first working place has a folder there, not a file
        return None
    if not line.startswith("gitdir:"):
        return None
    try:
        made = (top / line[len("gitdir:"):].strip() / "commondir").stat().st_mtime
        return datetime.fromtimestamp(made).astimezone()
    except (OSError, ValueError, OverflowError):
        return None


def _made_during(top: Path, sessions: list[Session]) -> list[Session]:
    """The sessions in progress that were in progress when the working place `top` was made.

    A helper that the AI of such a session starts in a working place of its own (a subagent of Claude Code) runs
    no session there: the working place is part of the work of that session, and the check passes over it until
    the session is closed. The start of a session is written to the minute: a working place made in the minute a
    session started counts as made during it.
    """
    made = made_at(top)
    if made is None:
        return []
    return [s for s in sessions if s.is_open and s.started_at is not None and s.started_at <= made]


def _not_ran_in(project: Project, places: list[locate.WorkingPlace]) -> list[locate.WorkingPlace]:
    """The working places other than the first one that no session of the records ran in."""
    old = locate.old_names(places)
    ran = {old.get(s.worktree, s.worktree) for s in project.sessions if s.readable}
    return [place for place in places[1:] if locate.place_value(place.top, places) not in ran]


def left_by(project: Project, session: Session, places: list[locate.WorkingPlace]) -> list[str]:
    """The working places that the check passes over while `session` is in progress, and shows when it is closed:
    no session ran in them, they were made while `session` was in progress, and no other session in progress
    was in progress then too. `close` names them."""
    if len(places) < 2 or places[0].top != project.root.resolve():
        return []
    sessions = [s for s in project.sessions if s.readable]
    left = []
    for place in _not_ran_in(project, places):
        during = _made_during(place.top, sessions)
        if during and all(s.id == session.id for s in during):
            left.append(locate.place_value(place.top, places))
    return left


def drift(project: Project) -> list[Finding]:
    """Differences between the records and the working places and branches of the repository.

    Sessions and branches are compared only for a project whose records folder is at the top of
    the first working place: a project in a folder below shares branches and working places with
    the other projects of the repository.
    """
    places = locate.working_places(project.root)
    if not places:
        return []
    found = _elsewhere(project, places)
    if places[0].top != project.root.resolve():
        return found

    def add(code: str, path: str, **args) -> None:
        found.append(Finding(LEVEL[code], code, path, args))

    index = {i.id: i for i in project.items}
    updated = checks.updated_by(project.items, goals.decisions(project))
    sessions = [s for s in project.sessions if s.readable]
    ran_in: dict[str, list[Session]] = {}
    old = locate.old_names(places)
    for session in sessions:
        ran_in.setdefault(old.get(session.worktree, session.worktree), []).append(session)
    for place in places[1:]:
        name = locate.place_value(place.top, places)
        ran = ran_in.get(name, [])
        if not ran:
            if not _made_during(place.top, sessions):
                add("worktree-unrecorded", name, name=name)
        elif all(not s.is_open and _fate(s, updated, index) == "dropped" for s in ran):
            add("worktree-left", name, name=name, sessions=", ".join(s.id for s in ran))
    # A session in progress in a working place that is gone (one made for a subagent, removed with no change).
    # Only the value of another working place counts: it has a `/` always. A name alone is of the older form. A folder
    # without git that shares the records has a `/` too (its path from the folder that holds the records folder): it is
    # not gone while its branchrail.toml is there.
    here = {locate.place_value(place.top, places) for place in places}
    for session in sessions:
        if session.is_open and "/" in session.worktree and session.worktree not in here:
            if not (project.records_dir.parent / session.worktree / POINTER_NAME).is_file():
                add("worktree-gone", session.path, name=session.worktree, id=session.id)

    if not any(s.branch for s in sessions):
        return found
    top = places[0].top
    tips = {row[0][len(HEADS):]: row[1] for row in _refs(top, "--format=%(refname)%09%(committerdate:iso-strict)") or []
            if len(row) == 2}
    merged = _refs(top, "--merged", "HEAD", "--format=%(refname)")
    merged_names = None if merged is None else {row[0][len(HEADS):] for row in merged}
    writers = {h.session for i in project.items for h in i.history}
    on_branch: dict[str, list[Session]] = {}
    for session in sessions:             # a session may have worked on more than 1 branch: it counts in each of them
        for name in session.branches:
            if name in tips:
                on_branch.setdefault(name, []).append(session)
    for branch, group in on_branch.items():
        for session in group:
            start = session.started_at
            late = start and datetime.fromisoformat(tips[branch]) - start >= SAME_MINUTE
            if session.is_open and session.id not in writers and late:
                add("commits-unrecorded", session.path, branch=branch, time=tips[branch][:16], id=session.id)
        closed = [s for s in group if s.ended_at]
        if len(closed) < len(group) or branch == places[0].branch or merged_names is None or branch in merged_names:
            continue
        last = max(closed, key=lambda s: s.ended_at)
        if _fate(last, updated, index) == "finished":
            add("branch-unmerged", last.path, branch=branch, into=places[0].branch or "HEAD")
            continue
        # an alternative that `pick` kept goes on, and its branch is not merged: merging it is the next step
        chosen = {c.id: c for s in group for i in updated.get(s.id, []) if (c := _chosen(i, index)) is not None}
        for item in chosen.values():
            add("chosen-unmerged", item.path, id=item.id, branch=branch, into=places[0].branch or "HEAD")
    return found


def run(project: Project) -> list[Finding]:
    return [*lost_history(project), *drift(project)]
