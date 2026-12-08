"""Find the records of a project, and the working place a command runs in.

The records live in one place, in the first working place of the repository.
A command that runs in another working place (a git worktree) writes there too.
The search goes up the folders and ends at the top of the repository (the folder that has `.git`):
a repository made inside the folder of another project does not read or write the records of that project.
Everything here works without git: then the folders are simply walked upwards.

git is asked 1 question per command: `git worktree list --porcelain`.
"""
from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import records


GIT_SECONDS = 30.0               # a git command that runs longer is stopped and counts as failed


def git(folder: Path, *args: str, data: bytes | None = None, env: dict | None = None) -> bytes | None:
    """What a git command prints. None when git is missing, the folder is not in a repository, or git fails."""
    try:
        done = subprocess.run(["git", *args], cwd=folder, input=data, capture_output=True, env=env,
                              stdin=None if data is not None else subprocess.DEVNULL, timeout=GIT_SECONDS)
    except (OSError, ValueError, subprocess.TimeoutExpired):     # a git that hangs must not keep the lock
        return None
    return done.stdout if done.returncode == 0 else None


def _existing(folder: Path) -> Path:
    while not folder.is_dir() and folder != folder.parent:
        folder = folder.parent
    return folder


@dataclass
class WorkingPlace:
    top: Path            # its top folder
    branch: str          # the branch that is checked out there ("" when none is)


def working_places(folder: Path) -> list[WorkingPlace]:
    """The working places of the repository that `folder` is in, the first one first. Empty without git."""
    out = git(_existing(folder), "worktree", "list", "--porcelain")
    places: list[WorkingPlace] = []
    bare = False
    for line in (out or b"").decode("utf-8", errors="replace").splitlines():
        if line.startswith("worktree "):
            places.append(WorkingPlace(Path(line[len("worktree "):]).resolve(), ""))
            bare = False
        elif line == "bare" and places and not bare:
            places.pop()                     # a repository without files of its own is not a working place
            bare = True
        elif line.startswith("branch refs/heads/") and places and not bare:
            places[-1].branch = line[len("branch refs/heads/"):]
    return places


def _inside(folder: Path, top: Path) -> str | None:
    """`folder` as a path from `top`. None when it is not in `top`."""
    try:
        inside = os.path.relpath(folder, top)
    except ValueError:                       # on Windows: another drive
        return None
    return None if inside.startswith("..") else inside


def place_of(folder: Path, places: list[WorkingPlace]) -> WorkingPlace | None:
    """The working place that `folder` is in: the one with the longest top folder that holds it."""
    holding = [p for p in places if _inside(folder, p.top) is not None]
    return max(holding, key=lambda p: len(str(p.top)), default=None)


def place_value(top: Path, places: list[WorkingPlace]) -> str:
    """What the records hold for the working place whose top folder is `top`.

    The first working place: the name of its folder. Another one: its path from the first one, with a `/`
    in it always, so no 2 working places get the same value. On another drive there is no such path:
    then its whole path.
    """
    if not places or top == places[0].top:
        return top.name
    return _path_from(top, places[0].top)


def folder_value(folder: Path, records_dir: Path) -> str:
    """What the records hold for a folder without git that holds the records folder or the branchrail.toml that names it.

    Records inside the folder: the name of the folder. Records outside it, which other folders may share through their
    own branchrail.toml: its path from the folder that holds the records folder, with a `/` in it always, so no 2 folders
    that share the records get the same value, even when their folders have the same name.
    """
    if _inside(records_dir, folder) is not None:
        return folder.name
    return _path_from(folder, records_dir.parent)


def _path_from(top: Path, base: Path) -> str:
    """`top` as a path from `base`, with a `/` in it always. On another drive there is no such path: its whole path."""
    try:
        path = Path(os.path.relpath(top, base)).as_posix()
    except ValueError:                       # on Windows: another drive
        return top.as_posix()
    return path if "/" in path else f"./{path}"


def old_names(places: list[WorkingPlace]) -> dict[str, str]:
    """Values of the older form (the name of the folder only), and the value each one stands for now.

    A name stands for the 1 other working place whose folder has that name. A name that 2 of them have
    stands for neither, and the name of the first working place stays the first one.
    """
    if not places:
        return {}
    named: dict[str, list[WorkingPlace]] = {}
    for place in places[1:]:
        named.setdefault(place.top.name, []).append(place)
    return {name: place_value(found[0].top, places) for name, found in named.items()
            if len(found) == 1 and name != places[0].top.name}


@dataclass
class Place:
    project: Path        # the folder that holds the records folder, or the branchrail.toml that points to it
    records_dir: Path
    worktree: str        # the working place the command runs in, as the records hold it (place_value or folder_value)
    branch: str          # its branch ("" without git, and when no branch is checked out)
    first: bool = True   # the command runs in the first working place: the one that has the records
    places: list[WorkingPlace] = field(default_factory=list)     # every working place of the repository

    def load(self, overlay: dict[Path, str] | None = None) -> records.Project:
        """The records, read for a command that runs in this working place.

        A working place of the older form, in a session, is read as the value it stands for now. Without git, in a
        folder whose records are outside it, the older form is the name of the folder: it is read as this folder.
        """
        project = records.load(self.project, overlay)
        project.old_places = old_names(self.places)
        if not self.places and self.worktree != self.project.name:
            project.old_places[self.project.name] = self.worktree
        for session in project.sessions:
            if session.readable and session.worktree in project.old_places:
                session.fields["worktree"] = project.old_places[session.worktree]
        project.away = "" if self.first else self.worktree
        project.here = self.worktree
        return project


GIT_NAME = ".git"     # a folder in the first working place; a file in another one and in a submodule


@dataclass
class Search:
    place: Place | None      # the records that were found
    top: Path | None = None  # without records: the top of the repository, where the search ended


def search(start: Path | str) -> Search:
    """Go up from `start` until a folder has `branchrail.toml` or a records folder.

    The first `branchrail.toml` ends the search: when the folder it names is not there, there are no records,
    and the records of a folder further up are not the ones it means.
    The top of a repository ends it too, after the records and `branchrail.toml` of that folder were looked for:
    the records of a folder outside the repository belong to another project.
    In a second working place, the search starts at the same folder of the first one.
    """
    start = Path(start).resolve()
    places = working_places(start)
    here = place_of(start, places)
    look = _existing(start)
    if here is not None and here is not places[0]:
        look = _existing(places[0].top / (_inside(start, here.top) or "."))
    for folder in (look, *look.parents):
        records_dir = _records_of(folder)
        if records_dir is not None:
            value = place_value(here.top, places) if here else folder_value(folder, records_dir)
            place = Place(folder, records_dir, value, here.branch if here else "", here is None or here is places[0], places)
            return Search(place)
        if (folder / records.POINTER_NAME).is_file():
            return Search(None)
        if (folder / GIT_NAME).exists():
            return Search(None, folder)
    return Search(None)


def _records_of(folder: Path) -> Path | None:
    """The records folder that the branchrail.toml of `folder` names, or `folder/branchrail`. None when it is not there."""
    pointed = records.pointed_records(folder)
    records_dir = pointed or folder / records.RECORDS_NAME
    if records_dir.is_dir() and (pointed is not None or records.is_records_dir(records_dir)):
        return records_dir
    return None


def find(start: Path | str) -> Place | None:
    """The records for a command that runs in `start` (see `search`). None when there are none."""
    return search(start).place


@dataclass
class Above:
    records_dir: Path    # records outside the repository, that the search did not read
    path: str            # that folder as a path from the folder where `init` writes branchrail.toml


def records_above(found: Search, start: Path | str, exact: bool) -> Above | None:
    """Records above the repository where the search ended, found as the search finds them in a folder without git.

    `start` and `exact` are those of `init`, so `init --records <path>` there makes the repository use these records.
    None when the search did not end at the top of a repository, or no records are above it.
    """
    if found.top is None:
        return None
    for folder in found.top.parents:
        try:
            records_dir = _records_of(folder)
        except records.PointerUnreadable:    # the settings of another project: they say nothing about this one
            return None
        if records_dir is not None:
            base = Path(start).resolve() if exact else found.top
            try:
                path = Path(os.path.relpath(records_dir, base)).as_posix()
            except ValueError:               # on Windows: another drive
                path = records_dir.as_posix()
            return Above(records_dir, path)
        if (folder / records.POINTER_NAME).is_file():
            break                            # it names a folder that is not there: as the search, no records
    return None


def _repository_top(folder: Path) -> Path | None:
    """The nearest folder, `folder` or one above it, that has `.git`. None outside a repository."""
    return next((f for f in (folder, *folder.parents) if (f / GIT_NAME).exists()), None)


def project_for_init(start: Path | str, exact: bool) -> Path:
    """Where `init` makes the records: the folder that was named, or the top of the first working place.

    In a submodule git names its own folder in place of the working place: then the top is the folder that has `.git`.
    """
    start = Path(start).resolve()
    if exact:
        return start
    places = working_places(start)
    if places and place_of(start, places) is not None:
        return places[0].top
    return _repository_top(_existing(start)) or start
