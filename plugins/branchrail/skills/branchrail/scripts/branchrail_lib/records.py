"""Read Branchrail records (items, sessions, goal, settings) from Markdown files.

Standard library only. Reading never changes a file. Anything that cannot be
read is collected as a Problem so that `check` can report it.

Where things are:

    <project>/branchrail.toml          only when the records are somewhere else: records = "<place>"
    <project>/branchrail/              the records folder
    <project>/branchrail/config.toml   the settings

Places in the settings and in evidence lines start at the folder above the
records folder (`Project.root`).

A record file that cannot be opened (another program holds it open) is the
Problem `file-unreadable`, and nothing is read from it. A record file that is
not UTF-8 is the Problem `file-not-utf8`, and is not read either: a command that
wrote it back would put the replacement character in place of its text. An item
or a session is still known by its file name, so that its ID stays taken.
"""
from __future__ import annotations

import os
import re
import time
import tomllib
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

STATUSES = ("todo", "doing", "done", "dropped", "ask", "hold")
FINISHED = ("done", "dropped")
CARRY = "carry"
DEFAULT_STEPS = ("prepare", "design", "build", "refine")
CLOSED_VALUES = ("done", "cut")
PICK_VALUES = ("one",)
HANDOVER_LABELS = ("next", "found", "cut")
ITEM_HEADINGS = ("evidence", "history")
SESSION_HEADINGS = ("handover",)
LANGS = ("en", "ja")
HANDOVER_TARGET = 1500               # characters: what a handover is written within
HANDOVER_LIMIT = 3000                # characters: over this a handover is an error, and `close` stops
STEP_DOC_TARGET = {"ja": 1000, "en": 2500}   # characters: what a step md is written within. About as many tokens
STEP_DOC_LIMIT = {lang: 2 * chars for lang, chars in STEP_DOC_TARGET.items()}   # over this, a warning
CONFIG_NAME = "config.toml"          # the settings, in the records folder
POINTER_NAME = "branchrail.toml"        # in a project folder: 1 line that says where the records are
RECORDS_NAME = "branchrail"             # the records folder, when no branchrail.toml says otherwise
ARTIFACTS_DIR = "artifacts"
ITEMS_DIR = "items"
SESSIONS_DIR = "sessions"
STEPS_DIR = "steps"                     # step md files that the user wrote
GOAL_NAME = "goal.md"
IGNORE_NAME = ".gitignore"              # keeps the records folder out of git's tracking
# The records, as the record format names them: `load` reads them, and the backup keeps them and nothing else.
# A file that `load` comes to read must be named here too (tests/test_commands.py checks it).
RECORD_FILES = (IGNORE_NAME, CONFIG_NAME, GOAL_NAME)
RECORD_FOLDERS = (ITEMS_DIR, SESSIONS_DIR, STEPS_DIR)
READ_TRIES = 50                      # a file that another process is replacing is read again
READ_PAUSE = 0.01
UNREADABLE = "file-unreadable"        # the Problem of a record file that cannot be opened
NOT_UTF8 = "file-not-utf8"            # the Problem of a record file that is not UTF-8: it is not read either
CANNOT_READ = {UNREADABLE: "unreadable", NOT_UTF8: "not-utf8"}    # the ends of the names of their messages

_FIELD = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*):(.*)$")
_LINK = re.compile(r"\[\[([^\[\]|#]+)\]\]")
_HEADING2 = re.compile(r"^##\s+(.+?)\s*$")
_CLOCK = r"(?:[01][0-9]|2[0-3]):[0-5][0-9]"          # 00:00 to 23:59, the same on every Python version
_TIME = re.compile(rf"^[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}T{_CLOCK}[+-]{_CLOCK}$")
_MD_HEADING = re.compile(r"^#{1,6}(\s|$)")
_HANDOVER = re.compile(r"^(next|found|cut)\s*[:：]\s*(.*)$")
_SECTIONS = ("evidence", "history", "handover")


class RecordsNotFound(Exception):
    """The folder that holds the records does not exist."""


class PointerUnreadable(Exception):
    """`branchrail.toml` cannot be opened: where the records are is not known, so no command can go on."""

    def __init__(self, path: Path):
        super().__init__(str(path))
        self.path = path


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def parse_time(text: str) -> datetime | None:
    """A time written as 2026-11-06T14:30+09:00: local time to the minute, with the UTC offset."""
    if not _TIME.match(text):
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def natural_key(text: str) -> list:
    """Sort key that puts A2 before A10."""
    return [(0, int(p), "") if p.isdecimal() else (1, 0, p) for p in re.split(r"(\d+)", text) if p]


def ids_in_text(ids) -> re.Pattern | None:
    """The IDs where a text writes them as IDs: not a part of a longer ID, a path, a file name or a link [[ID]].

    Only ASCII counts as a part: in Japanese, a word comes right after an ID with no space (`S3-10を`). An ID of digits
    alone is left out: in a text it cannot be told from a number. None when no ID is left.
    """
    either = "|".join(re.escape(i) for i in ids if not i.isdecimal())
    if not either:
        return None
    return re.compile(rf"(?<![A-Za-z0-9_./\\\[-])({either})(?![A-Za-z0-9_/\\-]|\.[A-Za-z0-9_])")


def valid_id(text: str) -> bool:
    """Letters, digits and hyphens. A lone `-` is not an ID: in the history it means "outside a session"."""
    return all(ch.isalnum() or ch == "-" for ch in text) and any(ch.isalnum() for ch in text)


@dataclass
class Problem:
    code: str
    path: str
    args: dict = field(default_factory=dict)


@dataclass
class HistoryLine:
    time: str
    session: str
    word: str
    memo: list[str]

    @property
    def at(self) -> datetime:
        return datetime.fromisoformat(self.time)

    @property
    def has_memo(self) -> bool:
        return any(self.memo)

    @property
    def raw(self) -> str:
        return " | ".join([f"{self.time} {self.session} {self.word}", *self.memo])


@dataclass
class EvidenceLine:
    label: str
    source: str
    text: str
    number: int = 0      # its place in `## Evidence`, from 1: `show` prints it, and `edit --drop-evidence` takes it


@dataclass
class Record:
    path: str
    stem: str
    fields: dict[str, str]
    readable: bool
    purpose: str
    sections: dict[str, list[str]]
    headings: list[str]

    def get(self, name: str) -> str:
        return _unquote(self.fields.get(name, ""))

    @property
    def id(self) -> str:
        return nfc(self.get("id")) or nfc(self.stem)

    @property
    def title(self) -> str:
        return self.get("title")


@dataclass
class Item(Record):
    history: list[HistoryLine] = field(default_factory=list)
    evidence: list[EvidenceLine] = field(default_factory=list)

    @property
    def status(self) -> str:
        return self.get("status")

    @property
    def step(self) -> str:
        return self.get("step")

    @property
    def next(self) -> str:
        return self.get("next")

    @property
    def next_by(self) -> str:
        """The session that wrote what to do next. Empty when it is not known (records written before the field)."""
        return nfc(self.get("next_by"))

    @property
    def pick(self) -> str:
        return self.get("pick")

    @property
    def parents(self) -> list[str]:
        return _links(self.fields.get("parent", ""))

    @property
    def parent(self) -> str | None:
        found = self.parents
        return found[0] if found else None

    @property
    def after(self) -> list[str]:
        return _links(self.fields.get("after", ""))

    @property
    def last_status(self) -> str | None:
        words = [h.word for h in self.history if h.word != CARRY]
        return words[-1] if words else None


def begun_below(item: Item, line: HistoryLine, parent_of: dict[str, str | None]) -> bool:
    """The line is the `doing` that `set` writes when an item below `item` begins: its note is the ID of that item.

    The work of the session was on the item below. `parent_of`: the parent of each item, by ID.
    """
    if line.word != "doing" or not line.memo or not line.memo[0]:
        return False
    above, seen = parent_of.get(line.memo[0]), set()
    while above is not None and above not in seen:
        if above == item.id:
            return True
        seen.add(above)
        above = parent_of.get(above)
    return False


@dataclass
class Session(Record):
    handover: list[tuple[str | None, str]] = field(default_factory=list)

    @property
    def started(self) -> str:
        return self.get("started")

    @property
    def ended(self) -> str:
        return self.get("ended")

    @property
    def closed(self) -> str:
        return self.get("closed")

    @property
    def worktree(self) -> str:
        return self.get("worktree")

    @property
    def branch(self) -> str:
        return self.get("branch")

    @property
    def branches(self) -> list[str]:
        """The branches the session worked on, in order, as `branch: main fix` holds them. A space
        is between them: no name of a git branch has one."""
        return self.branch.split()

    @property
    def started_at(self) -> datetime | None:
        return parse_time(self.started)

    @property
    def ended_at(self) -> datetime | None:
        return parse_time(self.ended)

    @property
    def is_open(self) -> bool:
        return not self.ended and not self.closed

    @property
    def handover_chars(self) -> int:
        """The characters that were written: `next:`, `found:` and `cut:` are not counted."""
        return sum(len(text) for _, text in self.handover)


@dataclass
class Config:
    lang: str = "en"
    stall_days: int = 3
    sources: list[str] = field(default_factory=lambda: ["."])
    docs: list[str] = field(default_factory=list)
    status_labels: dict[str, str] = field(default_factory=dict)
    comparison_page: bool = True    # the commands point the AI to the comparison page for a question that compares
    readable: bool = True    # False: the file is there and cannot be opened, so the values above are not its own


@dataclass
class Project:
    root: Path
    config: Config
    records_dir: Path
    items: list[Item]
    sessions: list[Session]
    goal: str | None
    step_docs: dict[str, tuple[str, int]]
    artifact_dirs: list[str]
    problems: list[Problem]
    folder: Path | None = None   # the folder of the project: it holds the records folder, or the branchrail.toml
    away: str = ""               # the working place the command runs in, when the records are in another one
    here: str = ""               # the working place the command runs in, as the records hold it
    old_places: dict[str, str] = field(default_factory=dict)   # a working place of the older form -> its value now
    goal_history: list[HistoryLine] = field(default_factory=list)   # the lines of `## History` at the end of goal.md

    @property
    def statuses(self) -> tuple[str, ...]:
        extra = tuple(k for k in self.config.status_labels if k not in STATUSES)
        return STATUSES + extra

    @property
    def steps(self) -> tuple[str, ...]:
        return DEFAULT_STEPS + tuple(k for k in self.step_docs if k not in DEFAULT_STEPS)

    @property
    def unreadable(self) -> list[str]:
        """The record files that cannot be read (not opened, or not UTF-8), as the check names them."""
        return [p.path for p in self.problems if p.code in CANNOT_READ]

    def cannot_read(self) -> dict[str, list[str]]:
        """The same files by why, as the end of the name of the message that says it. Files held open come first."""
        return {why: files for code, why in CANNOT_READ.items()
                if (files := [p.path for p in self.problems if p.code == code])}

    def rel(self, path: Path) -> str:
        return _rel(path, self.root)

    def place(self, path: Path) -> str:
        """Where something in the records folder is, for whoever reads what a command prints.

        A path from the folder of the project, when the reader can follow it from there. The whole
        path otherwise: the command runs in a second working place (the records are in the first
        one), or the records are kept outside the folder of the project.
        """
        home = self.folder or self.root
        if not self.away and path.is_relative_to(home):
            return path.relative_to(home).as_posix()
        return path.as_posix()

    @property
    def elsewhere(self) -> bool:
        """The records are not in `branchrail/` of the folder the command runs in: the reader is told where they are."""
        return bool(self.away) or self.records_dir != (self.folder or self.root) / RECORDS_NAME

    def file_of(self, record: Record) -> Path:
        return self.root / record.path

    def source_allowed(self, path: Path) -> bool:
        """A source is a file in the project (or in a `sources` folder), and not an item or session file."""
        path = path.resolve()
        homes = [self.root, *((self.root / base).resolve() for base in self.config.sources)]
        records = [self.records_dir / "items", self.records_dir / "sessions"]
        return any(path.is_relative_to(h) for h in homes) and not any(path.is_relative_to(r) for r in records)

    def find_source(self, source: str) -> Path | None:
        name = source.split("#", 1)[0].strip()
        if not name:
            return None
        for base in self.config.sources:
            candidate = self.root / base / name
            if candidate.is_file():
                return candidate
        return None


def _rel(path: Path, root: Path) -> str:
    try:
        return Path(os.path.relpath(path, root)).as_posix()
    except ValueError:               # on Windows: another drive, or a shared folder
        return path.as_posix()


def _unquote(raw: str) -> str:
    value = raw.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        inner = value[1:-1]
        if value[0] == '"':
            inner = inner.replace('\\"', '"').replace("\\\\", "\\")
        return inner
    return value


def _links(raw: str) -> list[str]:
    """IDs written as [[ID]], alone or in a list. A bare ID is accepted too."""
    out = []
    for part in raw.split(","):
        link = _LINK.search(part)
        name = link.group(1) if link else _unquote(part.strip().strip("[]").strip())
        if name.strip():
            out.append(nfc(name.strip()))
    return out


def read_text(path: Path, overlay: dict[Path, str] | None = None, errors: str = "replace") -> str:
    """The text of a file. `overlay` holds texts that are about to be written, by full path.

    On Windows a file cannot be opened while another process replaces it, so the read is tried again.
    """
    if overlay and path in overlay:
        return overlay[path]
    for attempt in range(READ_TRIES):
        try:
            return path.read_text(encoding="utf-8-sig", errors=errors)
        except PermissionError:
            if attempt == READ_TRIES - 1:
                raise
            time.sleep(READ_PAUSE)
    raise AssertionError("not reached")


def _read_markdown(path: Path, rel: str, problems: list[Problem], overlay: dict[Path, str] | None = None):
    lines = read_text(path, overlay, errors="strict").splitlines()
    fields: dict[str, str] = {}
    readable = False
    body = lines
    if lines and lines[0].strip() == "---":
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        if end is not None:
            readable = True
            body = lines[end + 1:]
            for line in lines[1:end]:
                if not line.strip():
                    continue
                match = _FIELD.match(line.rstrip())
                if not match:
                    problems.append(Problem("frontmatter-line", rel, {"line": line.strip()}))
                elif match.group(1) in fields:
                    problems.append(Problem("field-duplicate", rel, {"field": match.group(1)}))
                else:
                    fields[match.group(1)] = match.group(2).strip()
    if not readable:
        problems.append(Problem("frontmatter-missing", rel))
    purpose, sections, headings = _read_body(body)
    return fields, readable, purpose, sections, headings


def _read_record(path: Path, rel: str, problems: list[Problem], overlay: dict[Path, str] | None = None):
    """What `_read_markdown` gives. A file that cannot be opened, or is not UTF-8, gives nothing but the Problem."""
    try:
        return _read_markdown(path, rel, problems, overlay)
    except OSError:
        problems.append(Problem(UNREADABLE, rel))
    except UnicodeDecodeError:
        problems.append(Problem(NOT_UTF8, rel))
    return {}, False, "", {name: [] for name in _SECTIONS}, []


def _read_body(lines: list[str]) -> tuple[str, dict[str, list[str]], list[str]]:
    purpose = ""
    sections: dict[str, list[str]] = {name: [] for name in _SECTIONS}
    headings: list[str] = []
    current: str | None = None
    for line in lines:
        text = line.strip()
        heading = _HEADING2.match(line)
        if heading:
            headings.append(heading.group(1).strip())
            current = heading.group(1).strip().lower()
            continue
        if not text or _MD_HEADING.match(text):
            continue
        if current is None:
            purpose = purpose or text
        elif current in sections:
            sections[current].append(text)
    return purpose, sections, headings


def _parse_history(lines: list[str], rel: str, problems: list[Problem]) -> list[HistoryLine]:
    out = []
    for line in lines:
        head, *memo = [p.strip() for p in line[2:].split("|")] if line.startswith("- ") else [""]
        tokens = head.split()
        if len(tokens) != 3 or parse_time(tokens[0]) is None:
            problems.append(Problem("history-line", rel, {"line": line}))
            continue
        out.append(HistoryLine(tokens[0], nfc(tokens[1]), tokens[2], memo))
    return out


def history_lines(text: str) -> list[tuple[str, str]]:
    """The history lines of an item file: (the line with its spaces set right, the line as it is written).

    Two lines that differ only in the spaces around `|` are the same line.
    """
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        lines = lines[end + 1:] if end is not None else lines
    out = []
    for line in _read_body(lines)[1]["history"]:
        read = _parse_history([line], "", [])
        out.append(("- " + read[0].raw if read else line, line))
    return out


def _parse_evidence(lines: list[str], rel: str, problems: list[Problem], item_id: str) -> list[EvidenceLine]:
    """Every line of the part counts for the numbers, also a line that cannot be read: it can be dropped by its number."""
    out = []
    for number, line in enumerate(lines, start=1):
        parts = [p.strip() for p in line[2:].split("|", 2)] if line.startswith("- ") else []
        if len(parts) != 3 or not all(parts):
            problems.append(Problem("evidence-line", rel, {"line": line, "id": item_id, "number": number}))
            continue
        out.append(EvidenceLine(*parts, number=number))
    return out


def _parse_handover(lines: list[str]) -> list[tuple[str | None, str]]:
    out: list[tuple[str | None, str]] = []
    for line in lines:
        text = line[2:].strip() if line.startswith("- ") else line
        match = _HANDOVER.match(text)
        out.append((match.group(1), match.group(2).strip()) if match else (None, text))
    return out


def _read_toml(path: Path, rel: str, problems: list[Problem]) -> dict | None:
    try:
        return tomllib.loads(read_text(path, errors="strict"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError, RecursionError) as error:
        problems.append(Problem("config-syntax", rel, {"file": rel, "detail": str(error)}))
    except OSError:
        problems.append(Problem(UNREADABLE, rel))
    return None


def is_records_dir(path: Path) -> bool:
    """A folder that holds records. A folder that is only named `branchrail` is not one."""
    return (path / "items").is_dir() or (path / "goal.md").is_file() or (path / CONFIG_NAME).is_file()


def pointed_records(folder: Path, problems: list[Problem] | None = None) -> Path | None:
    """The records folder that `branchrail.toml` in `folder` points to. None when there is no such line."""
    path = folder / POINTER_NAME
    if not path.is_file():
        return None
    found: list[Problem] = []
    data = _read_toml(path, POINTER_NAME, found)
    if any(p.code == UNREADABLE for p in found):
        raise PointerUnreadable(path)
    target = None
    for name, value in (data or {}).items():
        if name != "records":
            found.append(Problem("config-place", POINTER_NAME, {"field": name}))
        elif isinstance(value, str) and value.strip():
            target = (folder / value).resolve()
        else:
            found.append(Problem("config-value", POINTER_NAME, {"file": POINTER_NAME, "field": name}))
    if problems is not None:
        problems.extend(found)
    return target


def records_dir_of(folder: Path, problems: list[Problem] | None = None) -> Path:
    """Where the records of the project in `folder` are (the folder may not exist yet)."""
    return pointed_records(folder, problems) or folder / RECORDS_NAME


def read_config(path: Path, rel: str, problems: list[Problem]) -> Config:
    config = Config()
    if not path.is_file():
        return config
    found: list[Problem] = []
    data = _read_toml(path, rel, found)
    problems.extend(found)
    if any(p.code == UNREADABLE for p in found):
        from .messages import computer_lang      # the language of the project is in the file: take this computer's
        config.lang, config.readable = computer_lang(), False
    if data is None:
        return config

    def bad(name: str) -> None:
        problems.append(Problem("config-value", rel, {"file": rel, "field": name}))

    def text_list(value) -> bool:
        return isinstance(value, list) and all(isinstance(v, str) for v in value)

    if "lang" in data:
        if data["lang"] in LANGS:
            config.lang = data["lang"]
        else:
            bad("lang")
    if "stall_days" in data:
        value = data["stall_days"]
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            config.stall_days = value
        else:
            bad("stall_days")
    if "comparison_page" in data:
        if isinstance(data["comparison_page"], bool):
            config.comparison_page = data["comparison_page"]
        else:
            bad("comparison_page")
    for name in ("sources", "docs"):
        if name in data:
            if text_list(data[name]):
                setattr(config, name, data[name])
            else:
                bad(name)
    if "status" in data:
        table = data["status"]
        if isinstance(table, dict) and all(isinstance(v, str) and valid_id(k) and k != CARRY
                                           for k, v in table.items()):
            config.status_labels = dict(table)
        else:
            bad("status")
    return config


def _read_goal(path: Path, rel: str = "", problems: list[Problem] | None = None,
               history: list[HistoryLine] | None = None, overlay: dict[Path, str] | None = None) -> str | None:
    """The 1-sentence goal: line 1 under the first heading of goal.md. None when there is no goal.md,
    or when it cannot be opened or is not UTF-8 (then that is a Problem).

    The lines of its `## History` go into `history`: what the goal was before, and how it changed. A line that
    cannot be read is the Problem `history-line`, as in an item."""
    if not path.is_file() and path not in (overlay or {}):
        return None
    try:
        text = read_text(path, overlay, errors="strict")
    except (OSError, UnicodeDecodeError) as error:
        if problems is None:
            raise
        problems.append(Problem(UNREADABLE if isinstance(error, OSError) else NOT_UTF8, rel))
        return None
    if history is not None:
        history.extend(_parse_history(_read_body(text.splitlines())[1]["history"], rel,
                                      problems if problems is not None else []))
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return ""
    if not lines[0].startswith("#"):
        return lines[0]
    if len(lines) > 1 and not lines[1].startswith("#"):
        return lines[1]
    return ""


def _md_files(folder: Path, overlay: dict[Path, str] | None = None) -> list[Path]:
    """The .md files directly in a folder, A2 before A10. A folder named x.md is not a record.

    `.MD` is read too, so that the same folder gives the same records on every system.
    """
    on_disk = [p for p in folder.iterdir() if p.suffix.lower() == ".md" and p.is_file()] if folder.is_dir() else []
    coming = [p for p in (overlay or {}) if p.parent == folder and p not in on_disk]
    return sorted([*on_disk, *coming], key=lambda p: natural_key(p.stem))


def load(folder: Path | str, overlay: dict[Path, str] | None = None) -> Project:
    """Read the records of the project in `folder`.

    `overlay` holds the texts of record files as they would be after a write (full path: text).
    With it, a command can check its result before it changes a file.
    """
    folder = Path(folder).resolve()
    problems: list[Problem] = []
    records_dir = records_dir_of(folder, problems)
    if not records_dir.is_dir():
        raise RecordsNotFound(str(records_dir))
    root = records_dir.parent
    for problem in problems:                 # problems of branchrail.toml: say where the file is
        problem.path = _rel(folder / POINTER_NAME, root)
        if "file" in problem.args:
            problem.args["file"] = problem.path
    config = read_config(records_dir / CONFIG_NAME, _rel(records_dir / CONFIG_NAME, root), problems)

    items: list[Item] = []
    for path in _md_files(records_dir / ITEMS_DIR, overlay):
        rel = _rel(path, root)
        fields, readable, purpose, sections, headings = _read_record(path, rel, problems, overlay)
        item = Item(rel, path.stem, fields, readable, purpose, sections, headings,
                    history=_parse_history(sections["history"], rel, problems))
        item.evidence = _parse_evidence(sections["evidence"], rel, problems, item.id)
        items.append(item)

    sessions: list[Session] = []
    for path in _md_files(records_dir / SESSIONS_DIR, overlay):
        rel = _rel(path, root)
        fields, readable, purpose, sections, headings = _read_record(path, rel, problems, overlay)
        sessions.append(Session(rel, path.stem, fields, readable, purpose, sections, headings,
                                handover=_parse_handover(sections["handover"])))

    step_docs = {}
    for path in _md_files(records_dir / STEPS_DIR):
        rel = _rel(path, root)
        try:
            chars = len(read_text(path))
        except OSError:                  # for example, a step md that another program holds open
            problems.append(Problem("step-doc-unreadable", rel))
            chars = 0                    # the step is still known: its items get no `step-unknown`
        step_docs[nfc(path.stem)] = (rel, chars)

    artifacts = records_dir / ARTIFACTS_DIR
    artifact_dirs = sorted(p.name for p in artifacts.iterdir() if p.is_dir()) if artifacts.is_dir() else []

    goal_history: list[HistoryLine] = []
    goal_path = records_dir / GOAL_NAME
    goal = _read_goal(goal_path, _rel(goal_path, root), problems, goal_history, overlay)
    return Project(root, config, records_dir, items, sessions, goal, step_docs, artifact_dirs, problems, folder,
                   goal_history=goal_history)
