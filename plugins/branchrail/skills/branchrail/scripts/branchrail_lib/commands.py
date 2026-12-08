"""The commands that write records: init, start, add, set, edit, ask, decide, pick, close.

Every command works the same way:

1. take the lock of the records folder
2. read the records; if a history line of the backup is gone from them, stop
3. work out the new text of the files it changes
4. run the check on the records as they would be; if that adds an error, stop
5. write the files, and make a backup in git

A command that stops raises `Stop` and writes nothing.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import backup, checks, comparison, forms, goals, locate, outside, records, sources, store
from .messages import LEVEL, computer_lang, finding_text, say, status_label
from .records import CARRY, FINISHED, HANDOVER_LIMIT, HANDOVER_TARGET, Item, Project, Record, Session, nfc

CONVERSATION_ENV = "CLAUDE_CODE_SESSION_ID"     # Claude Code sets it for each conversation
CONVERSATIONS_FILE = "conversations.json"        # conversation -> working place -> the session it started there
INSIDE_CLAUDE_ENV = "CLAUDECODE"                 # Claude Code sets it to 1 for the commands it runs
CLAUDE_HOME_ENV = "CLAUDE_CONFIG_DIR"            # where Claude Code keeps the user settings (default: ~/.claude)
ALLOW_RULES = ("Bash(branchrail *)", "PowerShell(branchrail *)", "Skill(branchrail:branchrail)")
ALLOWS_BRANCHRAIL = {"Bash(branchrail *)", "Bash(branchrail:*)", "Bash(*)", "Bash"}
EDIT_OPTIONS = "--title, --purpose, --next, --after, --pick, --no-pick, --evidence, --drop-evidence"
STEPS = (("S1", "prepare", "Prepare", "準備"), ("S2", "design", "Design", "設計"),
         ("S3", "build", "Build", "実装"), ("S4", "refine", "Refine", "修正"))
GOAL = {"en": ("Goal", "Done when", "Out of scope"), "ja": ("目的", "完了の条件", "やらないこと")}
LEFT_NAMES = 5                                   # files left in a working place that `close` names, at most
RESERVED = {"con", "prn", "aux", "nul", *(f"com{n}" for n in range(1, 10)), *(f"lpt{n}" for n in range(1, 10))}


class Stop(Exception):
    """The command writes nothing. `key` names the text in messages.SAY that says why."""

    def __init__(self, key: str, **args):
        super().__init__(key)
        self.key, self.details = key, args
        self.findings: list[checks.Finding] = []


@dataclass
class Job:
    """One run of a command: what it read, and what it is going to write."""
    project: Project
    place: locate.Place
    args: object
    lang: str
    writes: dict[Path, str] = field(default_factory=dict)        # full path -> new text
    talks: dict[tuple[str, str], str | None] = field(default_factory=dict)   # (conversation, working place) -> session
    #                                                                          (None: forget)
    notes: list[str] = field(default_factory=list)               # lines to print after the line of the command
    sources: list[Path] = field(default_factory=list)            # the sources of the evidence lines it writes
    written: Project | None = None                               # the records as they are after the command
    found: list[checks.Finding] = field(default_factory=list)    # what the check finds in them

    def text(self, path: Path) -> str:
        return self.writes[path] if path in self.writes else records.read_text(path)

    def change(self, record: Record, how) -> None:
        path = self.project.file_of(record)
        self.writes[path] = how(self.text(path))

    def say(self, key: str, **args) -> str:
        return say(key, self.lang, **args)

    def label(self, status: str) -> str:
        return status_label(status, self.lang, self.project.config.status_labels)


# ---------------------------------------------------------------- looking things up

def _once(raws: list[str] | None) -> list[str]:
    """The IDs of an argument, each once: an ID written twice must not write its history line twice."""
    return list(dict.fromkeys(nfc(raw) for raw in raws or []))


def _item(job: Job, raw: str) -> Item:
    wanted = nfc(raw)
    found = next((i for i in job.project.items if i.id == wanted), None)
    if found is None:
        raise Stop("item-missing", id=raw)
    if not found.readable:
        raise Stop("record-unreadable", path=found.path)
    return found


def _new_id(job: Job, raw: str, session: bool) -> str:
    """An ID that no item and no session uses.

    Records of 1 kind are files in 1 folder: there `A1` and `a1` count as the same, as they would be the same file.
    An item and a session are in 2 folders: as in the check, only the same ID stops (step `S1` and session `s1` can both be).
    """
    new = nfc(raw)
    if not records.valid_id(new):
        raise Stop("id-chars", id=raw)
    if new.casefold() in RESERVED:           # a record must be a file on every system
        raise Stop("id-reserved", id=new)
    same, other = (job.project.sessions, job.project.items) if session else (job.project.items, job.project.sessions)
    for record in same:
        if record.id.casefold() == new.casefold() or nfc(record.stem).casefold() == new.casefold():
            raise Stop("id-used", id=new, path=record.path)
    for record in other:
        if record.id == new:
            raise Stop("id-used", id=new, path=record.path)
    return new


def _next_id(job: Job, parent: str) -> str:
    """`A` -> `A1`, `A2`...; `A2` -> `A2-1`, `A2-2`... A number that was used once is not used again."""
    stem = parent + ("-" if parent[-1].isdigit() else "")
    used = {r.id.casefold() for r in (*job.project.items, *job.project.sessions)}
    rest = (name[len(stem):] for name in used if name.startswith(stem.casefold()))
    number = max((int(r) for r in rest if r.isdecimal()), default=0) + 1
    while f"{stem}{number}".casefold() in used or f"{stem}{number}".casefold() in RESERVED:   # COM -> COM10
        number += 1
    return f"{stem}{number}"


def _title(raw: str) -> str:
    title = forms.one_line(raw)
    if not title:
        raise Stop("title-empty")
    return title


def _purpose(raw: str | None) -> str:
    purpose = forms.one_line(raw)
    if forms.is_heading(purpose):
        raise Stop("purpose-heading")
    return purpose


def conversation() -> str:
    return os.environ.get(CONVERSATION_ENV, "").strip()


def _talks(project: Project) -> dict[str, dict[str, str]]:
    """The file of conversations: conversation -> working place -> the session it started there.

    A conversation is told apart by the working place too: a helper that Claude Code starts in a working place
    of its own has the same conversation ID as the conversation that started it.
    The old form (conversation -> session) is read as the working place that the session has.
    A working place of the older form (the name of its folder) is read as the value it stands for now.
    """
    try:
        data = json.loads((project.records_dir / store.OUT_DIR / CONVERSATIONS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    where = {s.id: s.worktree for s in project.sessions if s.readable}
    talks: dict[str, dict[str, str]] = {}
    for talk, places in data.items():
        if isinstance(places, str):
            places = {where[places]: places} if places in where else {}
        if isinstance(places, dict):
            kept = {project.old_places.get(place, place): session for place, session in places.items()
                    if isinstance(session, str)}
            if kept:
                talks[talk] = kept
    return talks


def started_here(project: Project, talk: str, worktree: str) -> str:
    """The session that the conversation started in this working place. Empty when it started none."""
    return _talks(project).get(talk, {}).get(worktree, "") if talk else ""


def _open_sessions(job: Job) -> list[Session]:
    return [s for s in job.project.sessions if s.readable and s.is_open]


def _ids(job: Job, things) -> str:
    return ", ".join(t if isinstance(t, str) else t.id for t in things) or job.say("nothing")


def who(job: Job) -> Session:
    """The session that a history line is written for.

    1. `--by <ID>`
    2. the session that this conversation started in this working place (when the conversation is known)
    3. the one session in progress in this working place (when the conversation is not known)
    """
    by_id = {s.id: s for s in job.project.sessions if s.readable}
    talk, here = conversation(), job.place.worktree
    wanted = getattr(job.args, "by", None)
    if wanted:
        session = by_id.get(nfc(wanted))
        if session is None:
            raise Stop("session-missing", id=wanted)
        if not session.is_open:
            raise Stop("session-closed", id=session.id)
        if talk:
            job.talks[(talk, here)] = session.id
        return session
    if talk:
        places = _talks(job.project).get(talk, {})
        session = by_id.get(places.get(here, ""))
        if session is not None and session.is_open:
            return _follow_branch(job, session)
        away = [(place, by_id[s]) for place, s in places.items() if s in by_id and by_id[s].is_open]
        if away:
            place, session = away[0]
            raise Stop("session-elsewhere", worktree=here, other=place, id=session.id)
        raise Stop("session-not-started", open=_ids(job, _open_sessions(job)))
    here = [s for s in _open_sessions(job) if s.worktree == job.place.worktree]
    if len(here) == 1:
        return _follow_branch(job, here[0])
    if not here:
        raise Stop("session-none-here", worktree=job.place.worktree, open=_ids(job, _open_sessions(job)))
    raise Stop("session-many-here", count=len(here), ids=_ids(job, here))


def session_here(project: Project, worktree: str, by: str | None = None) -> Session | None:
    """The session a command runs for, as far as it can be told without stopping, in the order of `who`: `--by`, the
    session that this conversation started in this working place, the one session in progress in this working place."""
    by_id = {s.id: s for s in project.sessions if s.readable}
    if by:
        return by_id.get(nfc(by))
    talk = conversation()
    if talk:
        found = by_id.get(started_here(project, talk, worktree))
        return found if found is not None and found.is_open else None
    here = [s for s in by_id.values() if s.is_open and s.worktree == worktree]
    return here[0] if len(here) == 1 else None


def _writer(job: Job) -> str | None:
    """The session that writes what to do next, for the field `next_by`. `add` and `edit` also run
    outside a session: then it is not known (None), and `close` goes by the text alone, as it did before the field."""
    try:
        return who(job).id
    except Stop:
        return None


def _follow_branch(job: Job, session: Session) -> Session:
    """The branch of this working place is added to the branches of its session when it is not among them yet:
    a session started on `main` that goes on in a branch of its own works on both, and the
    checks of the branches look at both. Not with `--by`: that command writes for another session."""
    now = job.place.branch
    if now and now not in session.branches:
        names = " ".join([*session.branches, now])
        job.change(session, lambda text: forms.set_field(text, "branch", forms.value(names), forms.SESSION_FIELDS))
    return session


def when(job: Job, session: Session | None) -> str:
    """The time to write: `--at`, or the clock of this computer in local time."""
    raw = getattr(job.args, "at", None)
    if raw and records.parse_time(raw) is None:
        raise Stop("time-form", value=raw)
    text = raw or datetime.now().astimezone().isoformat(timespec="minutes")
    start = session.started_at if session else None
    if start and records.parse_time(text) < start:
        raise Stop("time-before-session", time=text, session=session.id, started=session.started)
    return text


def _before_ask(item: Item) -> str:
    """The status the item had before the question. `todo` when it had none."""
    words = [h.word for h in item.history if h.word != CARRY]
    while words and words[-1] == "ask":
        words.pop()
    return words[-1] if words else "todo"


def _evidence(job: Job, item_id: str, text: str) -> str:
    """Add the `--evidence` lines. Their sources are kept in git after the write."""
    for label, source, quote in getattr(job.args, "evidence", None) or []:
        text = forms.add_line(text, "Evidence", forms.evidence_line(label, source, quote))
        found = job.project.find_source(forms.one_line(source))
        if found is not None and job.project.source_allowed(found):
            job.sources.append(found)
            _numbers_cited(job, item_id, forms.count_lines(text, "Evidence"), label, source, quote, found)
    return text


_NUMBER_RUN = re.compile(r"[0-9A-Za-z_.,:-]+")


def numbers_in(label: str) -> list[str]:
    """The numbers of the text for the diagram, each once. A number is a run of digits that may
    hold `,` and 1 decimal point. Not numbers: a run next to a letter (`a1b2c3d`, `v2`), runs joined by `-` (a date,
    an item ID) or `:` (a time)."""
    found = []
    for run in _NUMBER_RUN.findall(label):
        run = run.rstrip(".,")
        if run and run[0].isdigit() and set(run) <= set("0123456789,.") and run.count(".") <= 1:
            found.append(run)
    return list(dict.fromkeys(found))


def _numbers_cited(job: Job, item_id: str, number: int, label: str, source: str, quote: str, path: Path) -> None:
    """Tell the AI when none of the numbers of the text for the diagram is in the source: the
    source may be a document that has nothing to do with them. The line is written all the same: a number counted
    from the source (its lines, its characters) cannot be told apart by the command. Not told when the text quoted
    is not in the source as it is now: then the check says so, or a kept copy holds it."""
    wanted = numbers_in(forms.one_line(label))
    if not wanted:
        return
    try:
        text = records.read_text(path)
    except OSError:
        return
    if forms.one_line(quote) not in forms.one_line(text):
        return
    plain = text.replace(",", "")
    if any(n.replace(",", "") in plain for n in wanted):
        return
    job.notes.append(job.say("evidence-numbers", id=item_id, number=number, label=forms.one_line(label),
                             numbers=job.say("now-join").join(wanted), source=forms.one_line(source)))


def _drop_evidence(job: Job, item: Item, text: str) -> str:
    """Take out the evidence lines that `--drop-evidence` numbers, as `show` numbers them."""
    count = len(item.sections["evidence"])
    if not count:
        raise Stop("drop-evidence-none", id=item.id)
    numbers = set()
    for raw in job.args.drop_evidence:
        number = int(raw) if raw.strip().isdecimal() else 0
        if not 1 <= number <= count:
            raise Stop("drop-evidence-number", id=item.id, number=raw, count=count)
        numbers.add(number)
    return forms.drop_lines(text, "Evidence", numbers)


def _start_above(job: Job, item: Item, session: Session, time: str) -> list[str]:
    """The items above `item` that are `todo` become `doing`: the work below them has begun. Their IDs, nearest first.

    The note of each history line is the ID of `item`: the line is not counted as work of the session on that item.
    """
    index = {i.id: i for i in job.project.items if i.readable}
    started, seen = [], {item.id}
    above = index.get(item.parent) if item.parent else None
    while above is not None and above.id not in seen:
        seen.add(above.id)
        if above.status == "todo":
            job.change(above, lambda text: forms.add_line(forms.set_field(text, "status", "doing"), "History",
                                                       forms.history_line(time, session.id, "doing", item.id)))
            started.append(above.id)
        above = index.get(above.parent) if above.parent else None
    return started


def _named(item_id: str, text: str) -> bool:
    """`text` names the item, as `now` finds IDs in a handover (records.ids_in_text): `S3-1` is not in `S3-10`,
    `S3-10` is in `S3-10を`, and an ID in a path, a file name or a link, or of digits only, is not found."""
    pattern = records.ids_in_text([item_id])
    return pattern is not None and pattern.search(text) is not None


def _after_finishing(job: Job, finished: list[Item]) -> list[str]:
    """What to look at again when items are finished. Nothing is written: the next steps are for the AI to change.

    1. an unfinished item whose next step names a finished item
    2. a parent whose children are now all done or dropped
    """
    gone = {i.id for i in finished}
    readable = [i for i in job.project.items if i.readable]
    left = [i for i in readable if i.id not in gone and i.status not in FINISHED]
    notes = []
    for done in finished:                # 1 line for each finished item, with all the items whose next step names it
        others = [other.id for other in left if other.next and _named(done.id, other.next)]
        if others:
            notes.append(job.say("after-next-names", others=job.say("now-join").join(others), id=done.id,
                                 edit=others[0] if len(others) == 1 else "<ID>"))
    by_id = {i.id: i for i in left}
    for parent_id in dict.fromkeys(i.parent for i in finished if i.parent in by_id):
        children = [i for i in readable if i.parent == parent_id]
        if all(i.id in gone or i.status in FINISHED for i in children):
            left_behind = by_id[parent_id].pick == "one" and _alternatives_left(job, parent_id)
            notes.append(job.say("after-children-finished-left" if left_behind else "after-children-finished",
                                 id=parent_id))
    return notes


def _alternatives_left(job: Job, parent_id: str) -> bool:
    """A session that worked on an alternative of `parent_id` still has its working place, or a
    branch that is not merged. Then the parent is finished after the merge and the tidying up (references/worktrees.md,
    section 4). The working places are those of git, and the branches are found as the check finds them."""
    places = job.place.places
    if not places:
        return False
    kids = {i.id for i in job.project.items if i.parent == parent_id}
    updated = checks.updated_by(job.project.items, goals.decisions(job.project))
    tried = [s for s in job.project.sessions if s.readable and any(i.id in kids for i in updated.get(s.id, []))]
    others = {locate.place_value(p.top, places) for p in places[1:]}
    if any(s.worktree in others for s in tried):
        return True

    def kept(session: Session) -> bool:      # the branch of an alternative that was not taken stays (worktrees.md,
        return any(i.status != "dropped" for i in updated.get(session.id, []) if i.id in kids)   # section 4): as check
    branches = {b for s in tried if kept(s) for b in s.branches}
    left = outside.branches_left(places[0].top) if branches else None
    return bool(left and branches & left)


# ---------------------------------------------------------------- the commands

def start(job: Job) -> str:
    a = job.args
    new = _new_id(job, a.id, session=True)
    title = _title(a.title)
    talk = conversation()
    if talk:
        mine = started_here(job.project, talk, job.place.worktree)
        current = next((s for s in _open_sessions(job) if s.id == mine), None)
        if current is not None:
            raise Stop("session-already", id=current.id)
        job.talks[(talk, job.place.worktree)] = new
    path = job.project.records_dir / "sessions" / f"{new}.md"
    job.writes[path] = forms.new_session(new, title, when(job, None), job.place.worktree, job.place.branch,
                                         _purpose(a.purpose))
    return job.say("start-done", id=new, worktree=job.place.worktree, branch=job.place.branch or "-")


def add(job: Job) -> str:
    a = job.args
    parent = _item(job, a.parent)
    title = _title(a.title)
    new = _new_id(job, a.id, session=False) if a.id else _next_id(job, parent.id)
    path = job.project.records_dir / "items" / f"{new}.md"
    text = forms.new_item(new, title, parent.id, after=[nfc(i) for i in a.after or []],
                          next_step=a.next or "", purpose=_purpose(a.purpose),
                          next_by=_writer(job) if forms.one_line(a.next) else None)
    if a.ask:                                # a proposal: the item waits for the user from the start
        question, recommendation = (forms.one_line(part) for part in a.ask)
        if not question or not recommendation:
            raise Stop("ask-empty")
        session = who(job)
        text = forms.add_line(forms.set_field(text, "status", "ask"), "History",
                              forms.history_line(when(job, session), session.id, "ask", question, recommendation))
        job.notes.append(job.say("ask-done", id=new, session=session.id))
    job.writes[path] = text
    if a.option and parent.pick != "one":
        job.change(parent, lambda text: forms.set_field(text, "pick", "one"))
    if a.option and _now_2_alternatives(job, parent):
        _comparison_hint(job, parent, "comparison-hint")
    return job.say("add-done", id=new, parent=parent.id, title=title)


def _now_2_alternatives(job: Job, parent: Item) -> bool:
    """The alternatives can be compared from this one on: the item has 2 children now, or it becomes one to choose 1
    of with more (the line that points to the comparison page is printed once, not for each)."""
    count = sum(1 for i in job.project.items if i.parent == parent.id) + 1
    return count == 2 or (count > 2 and parent.pick != "one")


def set_status(job: Job) -> str:
    a = job.args
    item = _item(job, a.id)
    if a.status == "ask":
        raise Stop("status-ask", id=item.id)
    if a.status not in job.project.statuses:
        raise Stop("status-unknown", status=a.status,
                   statuses=", ".join(s for s in job.project.statuses if s != "ask"))
    if item.status == "ask":
        raise Stop("waiting", id=item.id)
    why = forms.one_line(a.why)
    if a.status in ("dropped", "hold") and not why:
        raise Stop("why-needed", status=job.label(a.status))
    session = who(job)
    time = when(job, session)

    def change(text: str) -> str:
        text = forms.set_field(text, "status", a.status)
        if a.next is not None:
            text = forms.set_next(text, a.next, session.id)
        elif a.status in FINISHED:
            text = forms.set_next(text, "", None)
        text = _evidence(job, item.id, text)
        return forms.add_line(text, "History", forms.history_line(time, session.id, a.status, why))

    job.change(item, change)
    if a.status in ("doing", "done"):
        started = _start_above(job, item, session, time)
        if started:
            job.notes.append(job.say("set-above", ids=job.say("now-join").join(started), status=job.label("doing")))
    if a.status == "done" and a.next is None:
        _move_next_up(job, item, session)
    if a.status in FINISHED:
        job.notes.extend(_after_finishing(job, [item]))
    return job.say("set-done", id=item.id, status=job.label(a.status), session=session.id)


def _move_next_up(job: Job, item: Item, session: Session) -> None:
    """An alternative that was taken and is now done may hold what to do after the choice (merge
    its branch, measure again). `done` empties it, so it goes to the end of what to do next on the item to choose 1 of,
    while that is not finished: the work goes on there. The text of a dropped alternative is not moved: it was for a
    way that was not taken. The line that tells of the move gives the text, so that the AI reads it
    before the merge and the clean-up, and before `done` on the parent empties it."""
    parent = next((i for i in job.project.items if i.id == item.parent and i.readable), None)
    if parent is None or parent.pick != "one" or parent.status in FINISHED or not item.next.strip():
        return
    moved = say("next-moved-text", job.project.config.lang, id=item.id, text=item.next)
    joined = f"{parent.next} {moved}" if parent.next.strip() else moved
    job.change(parent, lambda text: forms.set_next(text, joined, session.id))
    job.notes.append(job.say("set-next-moved", id=item.id, parent=parent.id, text=item.next))


def edit(job: Job) -> str:
    a = job.args
    wanted = nfc(a.id)
    record = next((r for r in (*job.project.items, *job.project.sessions) if r.id == wanted), None)
    if record is None:
        raise Stop("record-missing", id=a.id)
    if not record.readable:
        raise Stop("record-unreadable", path=record.path)
    is_item = isinstance(record, Item)
    drop = getattr(a, "drop_evidence", None)
    only_items = a.next is not None or a.after is not None or a.pick or a.no_pick or a.evidence or drop
    if not is_item and only_items:
        raise Stop("edit-session")
    changed: list[str] = []
    by = _writer(job) if is_item and forms.one_line(a.next) else None

    def change(text: str) -> str:
        if a.title is not None:
            text = forms.set_field(text, "title", forms.value(_title(a.title)))
            changed.append("title")
        if a.purpose is not None:
            text = forms.set_purpose(text, _purpose(a.purpose))
            changed.append("purpose")
        if a.next is not None:
            text = forms.set_next(text, a.next, by)
            changed.append("next")
        if a.after is not None:
            text = forms.set_field(text, "after", forms.links([nfc(i) for i in a.after]))
            changed.append("after")
        if a.pick or a.no_pick:
            text = forms.set_field(text, "pick", "one" if a.pick else None)
            changed.append("pick")
        if drop or a.evidence:                       # dropped first: the numbers are those before the edit
            if drop:
                text = _drop_evidence(job, record, text)
            text = _evidence(job, record.id, text)
            changed.append("evidence")
        return text

    job.change(record, change)
    if not changed:
        raise Stop("edit-nothing", options=EDIT_OPTIONS)
    return job.say("edit-done", id=record.id, fields=", ".join(changed))


def ask(job: Job) -> str:
    a = job.args
    item = _item(job, a.id)
    question, recommendation = forms.one_line(a.question), forms.one_line(a.recommendation)
    if not question or not recommendation:
        raise Stop("ask-empty")
    if item.status == "ask":
        raise Stop("ask-waiting", id=item.id)
    if item.status == "done":                 # a decision on it is written with `decide --asked`
        raise Stop("ask-on-done", id=item.id, status=job.label(item.status))
    if item.status in FINISHED:
        raise Stop("ask-finished", id=item.id, status=job.label(item.status))
    session = who(job)
    time = when(job, session)
    page, other = _comparison_checked(job, item, question)
    job.change(item, lambda text: forms.add_line(
        forms.set_field(text, "status", "ask"), "History",
        forms.history_line(time, session.id, "ask", question, recommendation)))
    if page:
        job.notes.append(job.say("comparison-made", path=page))
    elif not other and item.pick == "one":
        _comparison_hint(job, item, "comparison-hint-asked")       # the page can still be made after the question
    return job.say("ask-done", id=item.id, session=session.id)


def _comparison_checked(job: Job, item: Item, question: str) -> tuple[str, bool]:
    """The place of the comparison page of the question, when the item has data for it: the page is made with the
    diagram. The second value says that the data is there for another question.

    Mistakes in the data stop the question: the user would be shown a page that says what is not so."""
    if not comparison.has_data(job.project, item.id):
        return "", False
    data, mistakes = comparison.read(job.project, item)
    if data is not None and not comparison.same_question(data, question):
        path = job.project.place(comparison.folder_of(job.project, item.id) / comparison.DATA_NAME)
        job.notes.append(job.say("comparison-other", path=path, question=forms.one_line(str(data.get("question", "")))))
        return "", True
    if mistakes:
        path = job.project.rel(comparison.folder_of(job.project, item.id) / comparison.DATA_NAME)
        stop = Stop("comparison-mistakes", path=path)
        stop.findings = [checks.Finding(LEVEL[m.code], m.code, path, m.args) for m in mistakes]
        raise stop
    return comparison.page_place(job.project, item.id), False


def _comparison_hint(job: Job, item: Item, key: str) -> None:
    """Point the AI to the comparison page of a question that compares alternatives, when the settings ask for it."""
    if job.project.config.comparison_page and not comparison.has_data(job.project, item.id):
        data = job.project.place(comparison.folder_of(job.project, item.id) / comparison.DATA_NAME)
        job.notes.append(job.say(key, path=data))


def _decision(job: Job, item: Item) -> tuple[Session, str, str, str]:
    """What `decide` and `pick` share: the item goes back to the status before the question.

    With --asked, the question was put to the user in the conversation, and the user has decided: the line of the
    question and the line of the decision are written together, at the same time.

    A done item takes it too, and stays done with its evidence: what was decided after the work
    (to remove a look that was not taken) is 1 command. A dropped item does not: the line of the decision would be a
    `dropped` line, and its text would be read as the reason for dropping it.
    """
    asked = getattr(job.args, "asked", None)
    if asked:
        question, recommendation = (forms.one_line(part) for part in asked)
        if not question or not recommendation:
            raise Stop("ask-empty")
        if item.status == "ask":
            raise Stop("asked-waiting", id=item.id, command=job.args.command)
        if item.status in FINISHED and item.status != "done":
            raise Stop("ask-finished", id=item.id, status=job.label(item.status))
    elif item.status != "ask":
        raise Stop("not-waiting", id=item.id, command=job.args.command)
    decision = forms.one_line(job.args.decision)
    if not decision:
        raise Stop("decision-empty")
    session = who(job)
    time = when(job, session)
    back = _before_ask(item)

    def change(text: str) -> str:
        if asked:
            text = forms.add_line(text, "History", forms.history_line(time, session.id, "ask", question, recommendation))
        return forms.add_line(forms.set_field(text, "status", back), "History",
                              forms.history_line(time, session.id, back, decision))

    job.change(item, change)
    return session, time, back, decision


def decide(job: Job) -> str:
    item = _item(job, job.args.id)
    session, _, back, _ = _decision(job, item)
    done = "decide-asked-done" if job.args.asked else "decide-done"
    return job.say(done, id=item.id, status=job.label(back), session=session.id)


def pick(job: Job) -> str:
    a = job.args
    parent = _item(job, a.id)
    if parent.pick != "one":
        raise Stop("pick-not-marked", id=parent.id)
    children = {i.id: i for i in job.project.items if i.parent == parent.id and i.readable}
    keep, drop = _once(a.keep), _once(a.drop)
    for child in (*keep, *drop):
        if child not in children:
            raise Stop("pick-not-child", child=child, id=parent.id, children=_ids(job, children))
    for child in keep:
        if child in drop:
            raise Stop("pick-both", child=child)
    for child in (*drop, *(c for c in keep if children[c].status == "dropped")):
        if children[child].status in FINISHED:
            raise Stop("pick-finished", child=child, status=job.label(children[child].status))
    session, time, back, decision = _decision(job, parent)
    for child in drop:
        job.change(children[child], lambda text: forms.add_line(
            forms.set_next(forms.set_field(text, "status", "dropped"), "", None), "History",
            forms.history_line(time, session.id, "dropped", decision)))
    rest = [c for c, item in children.items() if c not in keep and c not in drop and item.status not in FINISHED]
    job.notes.extend(_after_finishing(job, [children[c] for c in drop]))
    return job.say("pick-done", id=parent.id, status=job.label(back), session=session.id,
                   dropped=_ids(job, drop), kept=_ids(job, keep), rest=_ids(job, rest))


# ---------------------------------------------------------------- the goal changes

SORT_OPTIONS = ("keep", "recheck", "hold", "drop")      # the options of `goal --sort`, in the order of goals.KINDS


def _goal_path(job: Job) -> Path:
    return job.project.records_dir / "goal.md"


def _prepare_step(job: Job) -> Item:
    """The step of preparation: the decision of a change of the goal is written under it. Without a step `prepare`, the
    first step of the project."""
    steps = [i for i in job.project.items if i.readable and i.step and not i.parent]
    order = {name: n for n, name in enumerate(job.project.steps)}
    found = next((i for i in steps if i.step == "prepare"), None) or min(
        steps, key=lambda i: (order.get(i.step, len(order)), records.natural_key(i.id)), default=None)
    if found is None:
        raise Stop("goal-no-step")
    return found


def _branch_list(job: Job, items: list[Item]) -> str:
    return job.say("now-join").join(f"{i.id} {i.title}" for i in items) or job.say("nothing")


def goal(job: Job) -> str:
    """`goal "<the new goal>"`: write the goal in goal.md, and the line of the change in its history. After a change of
    a condition or of the goal, the decision is an item under the step of preparation, and the open branches wait to be
    sorted (`goal --sort`). After a change of the goal, the step of preparation is in progress again."""
    a = job.args
    if a.sort:
        return _sort(job)
    if any(getattr(a, name) for name in SORT_OPTIONS):
        raise Stop("goal-sort-options")
    new = forms.one_line(a.goal)
    if not new:
        raise Stop("goal-new-empty")
    if forms.is_heading(new):
        raise Stop("purpose-heading")
    if not a.size:
        raise Stop("goal-size")
    why = forms.one_line(a.why)
    if not why:
        raise Stop("goal-why")
    project = job.project
    if project.goal is None:
        raise Stop("goal-no-file", path=project.place(_goal_path(job)))
    if new == forms.one_line(project.goal):
        raise Stop("goal-same")
    sorting = a.size in goals.SORTED
    if sorting and not a.asked:
        raise Stop("goal-asked", size=a.size)
    if not sorting and a.asked:
        raise Stop("goal-asked-reword")
    source = _item(job, a.source).id if a.source else None
    session = who(job)
    time = when(job, session)
    path = _goal_path(job)
    text = job.text(path)
    if not project.goal_history and project.goal:       # the goal until now becomes the first line of the history
        times = [h.time for i in project.items for h in i.history]
        first = min([*times, time], key=lambda t: records.parse_time(t))
        text = forms.goal_line(text, forms.history_line(first, "-", "start", project.goal))
    item_id = None
    lang = project.config.lang
    if sorting:
        # under the step of preparation for both sizes: the session that changes the goal is drawn there, and not below
        # the step in progress, where the arrows of the branches into it would cross that step
        step = _prepare_step(job)
        item_id = _next_id(job, step.id)
        question, recommendation = (forms.one_line(part) for part in a.asked)
        if not question or not recommendation:
            raise Stop("ask-empty")
        decided = say(f"goal-decided-{a.size}", lang, why=why)
        item = forms.new_item(item_id, say(f"goal-item-{a.size}", lang, day=time[5:10]), step.id,
                              purpose=new,
                              next_step=say(f"goal-item-next-{a.size}", lang), next_by=session.id)
        item = forms.add_line(forms.add_line(item, "History", forms.history_line(time, session.id, "ask", question,
                                                                                    recommendation)),
                              "History", forms.history_line(time, session.id, "todo", decided))
        job.writes[project.records_dir / "items" / f"{item_id}.md"] = item
        job.notes.append(job.say("add-done", id=item_id, parent=step.id, title=say(f"goal-item-{a.size}", lang,
                                                                                    day=time[5:10])))
        if a.size == "change" and step.status not in ("doing", "ask"):      # the goal is prepared again
            job.change(step, lambda t: forms.add_line(forms.set_field(t, "status", "doing"), "History",
                                                      forms.history_line(time, session.id, "doing", item_id)))
            job.notes.append(job.say("goal-step-back", id=step.id, status=job.label("doing")))
        elif step.status in FINISHED:       # the check tells of the item under the finished step: it is not to be undone
            job.notes.append(job.say("goal-step-stays", step=step.id, status=job.label(step.status), id=item_id))
    line = forms.history_line(time, session.id, a.size, new, why, f"[[{source}]]" if source else goals.NONE,
                              *([f"[[{item_id}]]"] if item_id else []))
    job.writes[path] = forms.goal_line(forms.goal_sentence(text, new), line)
    if sorting:
        change = goals.Change(records.HistoryLine(time, session.id, a.size, [new, why]), project.goal or "")
        waiting = goals.waiting(project, change)
        job.notes.append(job.say("goal-waiting", count=len(waiting), branches=_branch_list(job, waiting))
                         if waiting else job.say("goal-waiting-none"))
        if not waiting:                  # nothing to sort: what is left of the decision is said at once
            written = project.records_dir / "items" / f"{item_id}.md"
            job.writes[written] = forms.set_next(job.writes[written], say(f"goal-item-sorted-{a.size}", lang,
                                                                          id=item_id), session.id)
        if waiting:
            job.notes.append(job.say("goal-sort-how"))
        told = [s.id for s in _open_sessions(job) if s.id != session.id and s.started_at
                and s.started_at < records.parse_time(time)]
        if told:
            job.notes.append(job.say("goal-told", count=len(told), ids=job.say("now-join").join(told)))
    earlier = [(item, change) for change in goals.changes(project) for item, _ in goals.sorted_away(project, change)
               if item.id in change.sorted and item.status in ("hold", "dropped")]
    if earlier:
        job.notes.append(job.say("goal-earlier", count=len(earlier), items=job.say("now-join").join(
            job.say("goal-earlier-item", id=item.id, title=item.title, status=job.label(item.status), day=c.day)
            for item, c in earlier)))
    return job.say(f"goal-done-{a.size}", session=session.id)


def _sort(job: Job) -> str:
    """`goal --sort`: how the open branches go on after the last change of a condition or of the goal. A branch that is held
    or dropped gets a line in its history whose reason starts with the item of the decision; a dropped branch takes the
    items below it that are not finished with it. A branch that is checked again gets what to do next. The `sort` line in
    goal.md names them all. A branch not named waits, and can be sorted later."""
    a = job.args
    if a.goal or a.size or a.asked or a.source:
        raise Stop("sort-goal-options")
    change = goals.to_sort(job.project)
    if change is None:
        raise Stop("sort-no-change")
    if not change.item:
        raise Stop("sort-no-item")
    groups = {kind: _once(getattr(a, option)) for kind, option in zip(goals.KINDS, SORT_OPTIONS)}
    if not any(groups.values()):
        raise Stop("sort-nothing")
    why = forms.one_line(a.why)
    if not why:
        raise Stop("goal-why")
    chosen: dict[str, str] = {}
    items: dict[str, Item] = {}
    for kind, ids in groups.items():
        for raw in ids:
            item = _item(job, raw)
            if item.id in chosen:
                raise Stop("sort-twice", id=item.id)
            if item.step or item.id == change.item:
                raise Stop("sort-not-branch", id=item.id)
            if item.status in FINISHED:
                raise Stop("sort-finished", id=item.id, status=job.label(item.status))
            chosen[item.id], items[item.id] = kind, item
    session = who(job)
    time = when(job, session)
    lang = job.project.config.lang
    reason = say(f"sort-reason-{change.size}", lang, id=change.item, why=why)
    below: dict[str, list[str]] = {}
    index = {i.id: i for i in job.project.items if i.readable}

    def stop_item(item: Item, word: str) -> None:
        job.change(item, lambda t: forms.add_line(
            forms.set_next(forms.set_field(t, "status", word), "", None) if word == "dropped"
            else forms.set_field(t, "status", word), "History", forms.history_line(time, session.id, word, reason)))

    for item_id, kind in chosen.items():
        item = items[item_id]
        if kind == "hold":
            stop_item(item, "hold")
        elif kind == "drop":
            stop_item(item, "dropped")
            under = [i for i in goals._below(item_id, index) if i.status not in FINISHED and i.id not in chosen]
            for i in under:
                stop_item(i, "dropped")
            if under:
                below[item_id] = [i.id for i in sorted(under, key=lambda i: records.natural_key(i.id))]
        elif kind == "recheck":
            job.change(item, lambda t: forms.set_next(t, say(f"sort-recheck-{change.size}", lang, id=change.item,
                                                             why=why), session.id))
    parts = [f"{kind} " + " ".join(f"[[{i}]]" for i in ids) for kind, ids in
             ((kind, [i for i, k in chosen.items() if k == kind]) for kind in goals.KINDS) if ids]
    path = _goal_path(job)
    job.writes[path] = forms.goal_line(job.text(path), forms.history_line(time, session.id, "sort", *parts))
    for item_id, ids in below.items():
        job.notes.append(job.say("sort-dropped-below", id=item_id, count=len(ids), ids=job.say("now-join").join(ids)))
    dropped = [i for i, k in chosen.items() if k == "drop"]
    if dropped:
        homes = checks.session_homes(job.project.items, index,
                                     checks.updated_by(job.project.items, goals.decisions(job.project)))

        def in_dropped(other: Session) -> bool:
            home = homes.get(other.id)
            return home in index and any(above.id in dropped for above in checks._ancestors(index[home], index))

        stuck = [s for s in _open_sessions(job) if s.id != session.id and in_dropped(s)]
        if stuck:
            job.notes.append(job.say("sort-sessions", sessions=job.say("now-join").join(
                job.say("sort-session", id=s.id, worktree=s.worktree or "-") for s in stuck)))
        job.notes.extend(_after_finishing(job, [items[i] for i in dropped]))
    still = [b for b in goals.waiting(job.project, change) if b.id not in chosen]
    if still:
        job.notes.append(job.say("sort-left", count=len(still), branches=_branch_list(job, still)))
    else:
        job.notes.append(job.say("sort-all", id=change.item))
        decision = index.get(change.item)
        # what `goal` wrote as next is done now; a text that someone wrote after it is theirs, and stays
        if decision is not None and decision.next == say(f"goal-item-next-{change.size}", lang):
            job.change(decision, lambda t: forms.set_next(t, say(f"goal-item-sorted-{change.size}", lang,
                                                                 id=change.item), session.id))
    named = {kind: job.say("now-join").join(i for i, k in chosen.items() if k == kind) or job.say("nothing")
             for kind in goals.KINDS}
    return job.say("sort-done", session=session.id, **named)


def _unfinished(job: Job, session: Session) -> list[Item]:
    """The items that the session updated that are not done or dropped.

    The lines of the carried items are not there yet: only `close` writes them, in the same write.
    """
    mine = checks.updated_by(job.project.items, goals.decisions(job.project)).get(session.id, [])
    return [i for i in mine if i.readable and i.status not in FINISHED]


def _left_files(job: Job, session: Session) -> list[str]:
    """What `git status` shows in the working place of the session, when that is not the first one.

    Each of them stops `git worktree remove` when the working places of the alternatives are tidied up.
    Files that git ignores do not: they are not shown.
    """
    places = job.place.places
    top = next((p.top for p in places[1:] if locate.place_value(p.top, places) == session.worktree), None)
    out = locate.git(top, "status", "--porcelain", "-z") if top is not None else None
    names, entries = [], iter((out or b"").decode("utf-8", errors="replace").split("\0"))
    for entry in entries:
        if len(entry) > 3:
            names.append(entry[3:])
            if entry[0] in "RC":             # a file moved or copied: its old name follows, and is not shown
                next(entries, None)
    return names


def _handover_goes_in(item: Item, session: Session) -> bool:
    """What to do next on the alternative that the session tried is replaced with the handover when it is empty, or when
    another session wrote it (the steps written when the alternative was added, before the work).
    What this session wrote is kept. When the writer is not known (records written before `next_by`), only an empty
    one is replaced, as before."""
    if not item.next.strip():
        return True
    return bool(item.next_by) and item.next_by != session.id


def close(job: Job) -> str:
    a = job.args
    session = who(job)
    time = when(job, session)
    lines = [h for i in job.project.items for h in i.history if h.session == session.id]
    last = max(lines, key=lambda h: h.at, default=None)
    if last is not None and records.parse_time(time) < last.at:
        raise Stop("time-before-lines", session=session.id, last=last.time, time=time)
    cut = forms.one_line(a.cut)
    parts = (("cut", cut), ("next", forms.one_line(a.next)), ("found", forms.one_line(a.found)))
    chars = session.handover_chars + sum(len(body) for _, body in parts)
    if HANDOVER_TARGET < chars <= HANDOVER_LIMIT:        # written as it is: over the aim is not worth a rewrite
        job.notes.append(job.say("close-long", chars=chars, target=HANDOVER_TARGET))
    for raw in _once(a.carry):
        job.change(_item(job, raw), lambda text: forms.add_line(
            text, "History", forms.history_line(time, session.id, CARRY)))

    def change(text: str) -> str:
        text = forms.set_field(text, "ended", time, forms.SESSION_FIELDS)
        text = forms.set_field(text, "closed", "cut" if cut else "done", forms.SESSION_FIELDS)
        for label, body in parts:
            if body:
                text = forms.add_line(text, "Handover", f"- {label}: {body}")
        return text

    job.change(session, change)
    index = {i.id: i for i in job.project.items}
    unfinished = _unfinished(job, session)
    tried = [i for i in unfinished if i.parent in index and index[i.parent].pick]
    only = tried[0] if len(tried) == 1 and a.next else None
    if only is not None and _handover_goes_in(only, session):   # an alternative tried in its own session: its card
        job.change(only, lambda text: forms.set_next(text, a.next, session.id))           # shows the handover
        job.notes.append(job.say("close-next-alternative" if not only.next.strip() else "close-next-replaced",
                                 id=only.id))
    elif only is not None:               # what is written there may be the steps that the handover points to: kept
        job.notes.append(job.say("close-next-kept", id=only.id))
    rest = [i.id for i in unfinished if i is not only]
    if rest:
        job.notes.append(job.say("close-next-check", ids=job.say("now-join").join(rest)))
    left = _left_files(job, session)
    if left:
        more = [job.say("close-left-more", count=len(left) - LEFT_NAMES)] if len(left) > LEFT_NAMES else []
        job.notes.append(job.say("close-left", worktree=session.worktree, count=len(left),
                                 names=job.say("now-join").join([*left[:LEFT_NAMES], *more])))
    made = outside.left_by(job.project, session, job.place.places)
    if made:                             # the check passed over them while the session was in progress
        more = [job.say("close-left-more", count=len(made) - LEFT_NAMES)] if len(made) > LEFT_NAMES else []
        job.notes.append(job.say("close-places", count=len(made),
                                 names=job.say("now-join").join([*made[:LEFT_NAMES], *more])))
    here = (conversation(), job.place.worktree)
    if job.talks.get(here) == session.id:        # `--by` named the session: this conversation does not move to it
        del job.talks[here]
    for talk, places in _talks(job.project).items():     # nothing points to the closed session any more
        for place, started in places.items():
            if started == session.id:
                job.talks[(talk, place)] = None
    return job.say("close-done", id=session.id, how=job.say("closed-cut" if cut else "closed-done"))


# ---------------------------------------------------------------- running a command

def _key(finding: checks.Finding) -> tuple:
    """What tells 1 finding from another. The number of an evidence line is not in it: dropping a line before it
    changes the number, and the finding is still the same one."""
    return finding.code, finding.path, tuple(sorted((k, str(v)) for k, v in finding.args.items() if k != "number"))


def _check_first(job: Job) -> list[checks.Finding]:
    """Run the check on the records as they would be. An added error stops the command.

    Returns the warnings that the write adds, so the command can show them.
    """
    before = {_key(f) for f in checks.run(job.project)}
    job.written = job.place.load(overlay=job.writes)
    after = job.found = checks.run(job.written)
    added = [f for f in after if _key(f) not in before]
    errors = [f for f in added if f.level == "error"]
    if errors:
        stop = Stop("would-break")
        stop.findings = errors
        raise stop
    return added


def _all_open(project: Project) -> None:
    """Stop when a record file cannot be read: the records are read only in part, and no backup could be made."""
    for why, files in project.cannot_read().items():     # 1 reason at a time: files held open first
        raise Stop(f"files-{why}", files=", ".join(files))


def _history_kept(project: Project) -> None:
    """Stop when a history line of the backup is gone from the records.

    The next backup would hold the records as they are now, and the line could no longer be found.
    """
    lost = outside.lost_history(project)
    if lost:
        stop = Stop("history-lost-stop")
        stop.findings = lost
        raise stop


def _talks_write(job: Job) -> dict[Path, str]:
    """The new text of the file of conversations, when the command changes it."""
    if not job.talks:
        return {}
    talks = _talks(job.project)
    for (talk, place), session in job.talks.items():
        places = talks.setdefault(talk, {})
        if session is None:
            places.pop(place, None)
        else:
            places[place] = session
        if not places:
            del talks[talk]
    path = job.project.records_dir / store.OUT_DIR / CONVERSATIONS_FILE
    return {path: json.dumps(talks, ensure_ascii=False, indent=1) + "\n"}


def finish_pending(records_dir: Path) -> store.Finished | None:
    """For the commands that read: write what a command that stopped partway left. The lock is taken only when
    something was left, and it is tried once: a command that reads does not wait for one that writes (store.Busy).
    It then reads the records as they are with the rest written (store.read_pending), and leaves the rest to the next
    command that writes."""
    if not (records_dir / store.OUT_DIR / store.PENDING_NAME).exists():
        return None
    with store.Lock(records_dir, wait=0):
        return store.finish_pending(records_dir)


def above_lines(found: locate.Search, args, lang: str) -> list[str]:
    """Without records in the repository: 1 line when records are above it. Where they are, and the `init` that makes
    the repository use them, from the folder where `init` with the same `--root` writes branchrail.toml."""
    above = locate.records_above(found, args.root or ".", exact=bool(args.root))
    return [say("records-above", lang, records=str(above.records_dir), path=above.path)] if above else []


def finished_lines(finished: store.Finished | None, lang: str) -> list[str]:
    if finished is None:
        return []
    out = [say("pending-finished", lang, count=len(finished.written))]
    if finished.edited:
        out.append(say("pending-edited", lang, files=", ".join(finished.edited),
                       kept=f"{store.OUT_DIR}/{store.KEPT_NAME}"))
    return out


def _busy(busy: store.Busy, lang: str) -> str:
    """Why the lock could not be taken. The mark of the fallback lock can be removed by hand; the OS lock cannot."""
    if isinstance(busy, store.NotWritable):
        return say("not-writable", lang, path=str(busy), error=busy.reason)
    key = "busy-mark" if Path(str(busy)).name.endswith(store.MARK_END) else "busy"
    return say(key, lang, seconds=int(store.WAIT_SECONDS), path=str(busy))


def _write_stopped(error: Exception, lang: str) -> str:
    if isinstance(error, store.PartlyWritten):
        nothing = say("nothing", lang)
        return say("stopped", lang, reason=say("write-partly", lang, error=str(error.error),
                                               written=", ".join(error.written) or nothing,
                                               left=", ".join(error.left) or nothing))
    return say("stopped", lang, reason=say("write-none", lang, error=str(error)))


def _finish_stopped(error: store.NotFinished, lang: str) -> str:
    """The rest of a command that stopped partway cannot be written: nothing else is written either."""
    return say("stopped", lang, reason=say("pending-not-finished", lang, error=str(error.error),
                                           left=", ".join(error.left)))


def run(args, command, after=None) -> tuple[int, list[str], list[str]]:
    """Run a writing command. Returns the exit code, the lines to print, and the lines for the error stream.

    `after` is called when the records are written and the lock is given back, with the records as they
    are then, what the check found in them and the mark of the last write. A line that it returns is printed
    last (the commands make the diagram again this way: `close` says where it is, the others say only that
    it was not made).
    """
    lang = args.lang or computer_lang()
    found = locate.search(args.root or ".")
    place = found.place
    if place is None:
        return 2, [], [say("stopped", lang, reason=say("no-records-init", lang)), *above_lines(found, args, lang)]
    finished = None
    try:
        with store.Lock(place.records_dir):
            finished = store.finish_pending(place.records_dir)
            project = place.load()
            lang = args.lang or project.config.lang
            _all_open(project)
            _history_kept(project)
            job = Job(project, place, args, lang)
            line = command(job)
            added = _check_first(job)
            store.write_all(place.records_dir, {**job.writes, **_talks_write(job)})
            backed_up = backup.backup(place.records_dir, f"branchrail {args.command}")
            _keep_pointer(place)
            kept = sources.keep(job.written, job.sources)
            mark = store.written_mark(place.records_dir)
    except Stop as stop:
        out = [say("stopped", lang, reason=say(stop.key, lang, **stop.details))]
        out += [f"  {f.path}  {_finding(f, lang, hint=False)}" for f in stop.findings]   # the line was not written
        return 1, finished_lines(finished, lang), out
    except (store.NotWritten, store.PartlyWritten) as error:
        return 1, finished_lines(finished, lang), [_write_stopped(error, lang)]
    except store.NotFinished as error:
        return 1, [], [_finish_stopped(error, lang)]
    except store.Busy as busy:
        reason = _busy(busy, lang)
        return 1, [], [say("stopped", lang, reason=reason)]
    except records.RecordsNotFound:
        return 2, [], [say("stopped", lang, reason=say("no-records-init", lang))]
    from .reading import told_lines        # reading uses this module: it is taken when a command has run
    told = told_lines(job.written, session_here(job.written, place.worktree, getattr(args, "by", None)), lang)
    out = [*told, *finished_lines(finished, lang), line, *job.notes]
    if added:
        out.append(say("new-findings", lang))
        out += [f"  {f.path}  {_finding(f, lang)}" for f in added]
    if backed_up == "failed":
        out.append(say("backup-failed", lang))
    if kept == "failed" and job.sources:
        out.append(say("sources-failed", lang))
    if after is not None:
        last = after(job.written, job.found, lang, getattr(args, "at", None), mark=mark)
        if last:
            out.append(last)
    return 0, out, []


def _finding(finding: checks.Finding, lang: str, hint: bool = True) -> str:
    return f"{finding_text(finding.code, finding.args, lang, hint)}  [{finding.code}]"


def _keep_pointer(place: locate.Place) -> None:
    """The branchrail.toml that names the records stays out of `git clean -fd`, also in a project whose `init` came
    before `init` put it in the excludes of the repository."""
    if (place.project / records.POINTER_NAME).is_file():
        backup.keep_out(place.project, place.records_dir)


# ---------------------------------------------------------------- init, backup, restore

def _toml_text(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _link(project: Path, records_dir: Path, lang: str) -> str:
    """Write the branchrail.toml of `project`, that names `records_dir`, and keep it out of `git clean -fd`."""
    try:
        inside = Path(os.path.relpath(records_dir, project)).as_posix()
    except ValueError:                     # on Windows: another drive
        inside = records_dir.as_posix()
    (project / records.POINTER_NAME).write_text(f"records = {_toml_text(inside)}\n", encoding="utf-8", newline="\n")
    backup.keep_out(project, records_dir)
    return say("init-linked", lang, path=str(records_dir))


def needs_allow_rule() -> bool:
    """Inside Claude Code, with no rule in the user settings that lets `branchrail` run without asking."""
    if os.environ.get(INSIDE_CLAUDE_ENV) != "1":
        return False
    home = os.environ.get(CLAUDE_HOME_ENV) or os.path.join(os.path.expanduser("~"), ".claude")
    try:
        allow = json.loads(Path(home, "settings.json").read_text(encoding="utf-8"))["permissions"]["allow"]
        return not any(rule in ALLOWS_BRANCHRAIL for rule in allow if isinstance(rule, str))
    except (OSError, ValueError, KeyError, TypeError):
        return True


def init(args) -> tuple[int, list[str], list[str]]:
    lang = args.lang or computer_lang()
    project = locate.project_for_init(args.root or ".", exact=bool(args.root))
    try:
        if args.records:
            records_dir = (project / args.records).resolve()
            pointer = project / records.POINTER_NAME
            if pointer.is_file() and records.pointed_records(project) != records_dir:
                raise Stop("pointer-exists", path=str(project))
        else:
            records_dir = records.records_dir_of(project)
        exists = records.is_records_dir(records_dir)
        if exists and not args.records:
            raise Stop("init-exists", path=str(records_dir))
    except Stop as stop:
        return 1, [], [say("stopped", lang, reason=say(stop.key, lang, **stop.details))]
    out = []
    if not exists:
        goal = forms.one_line(args.goal)
        heading, done_when, out_of_scope = GOAL[lang]
        files = {
            ".gitignore": "*\n",              # keeps the whole folder out of git's tracking
            records.CONFIG_NAME: f"lang = {_toml_text(lang)}\n",
            "goal.md": f"# {heading}\n\n" + (f"{goal}\n\n" if goal else "") + f"## {done_when}\n\n## {out_of_scope}\n",
        }
        previous = ""
        for item_id, step, english, japanese in STEPS:
            files[f"items/{item_id}.md"] = forms.new_item(item_id, japanese if lang == "ja" else english, "",
                                                          after=[previous] if previous else [], step=step)
            previous = item_id
        try:
            with store.Lock(records_dir):
                exists = records.is_records_dir(records_dir)     # another init may have made them in the meantime
                if exists and not args.records:
                    raise Stop("init-exists", path=str(records_dir))
                if not exists:
                    (records_dir / "items").mkdir(parents=True, exist_ok=True)
                    (records_dir / "sessions").mkdir(exist_ok=True)
                    store.write_all(records_dir, {records_dir / name: text for name, text in files.items()})
                    backed_up = backup.backup(records_dir, "branchrail init")
        except Stop as stop:
            return 1, [], [say("stopped", lang, reason=say(stop.key, lang, **stop.details))]
        except store.Busy as busy:
            return 1, [], [say("stopped", lang, reason=_busy(busy, lang))]
        except (store.NotWritten, store.PartlyWritten) as error:
            return 1, [], [_write_stopped(error, lang)]
    if not exists:
        out.append(say("init-done", lang, path=str(records_dir)))
        if not goal:
            out.append(say("init-no-goal", lang, heading=heading))
        if needs_allow_rule():
            out.append(say("init-allow", lang, rules=" / ".join(ALLOW_RULES)))
        if backed_up == "failed":
            out.append(say("backup-failed", lang))
    if args.records:
        out.append(_link(project, records_dir, lang))
    return 0, out, []


def _lang(args, records_dir: Path) -> str:
    return args.lang or records.read_config(records_dir / records.CONFIG_NAME, "", []).lang


def make_backup(args) -> tuple[int, list[str], list[str]]:
    found = locate.search(args.root or ".")
    place = found.place
    if place is None:
        lang = args.lang or computer_lang()
        return 2, [], [say("stopped", lang, reason=say("no-records-init", lang)), *above_lines(found, args, lang)]
    lang = _lang(args, place.records_dir)
    try:
        with store.Lock(place.records_dir):
            finished = store.finish_pending(place.records_dir)
            project = records.load(place.project)
            _all_open(project)
            _history_kept(project)
            result = backup.backup(place.records_dir, "branchrail backup")
            _keep_pointer(place)
    except Stop as stop:
        return 1, [], [say("stopped", lang, reason=say(stop.key, lang, **stop.details)),
                       *(f"  {f.path}  {_finding(f, lang)}" for f in stop.findings)]
    except store.NotFinished as error:
        return 1, [], [_finish_stopped(error, lang)]
    except store.Busy as busy:
        reason = _busy(busy, lang)
        return 1, [], [say("stopped", lang, reason=reason)]
    return 0, [*finished_lines(finished, lang), say(f"backup-{result}", lang)], []


def restore(args) -> tuple[int, list[str], list[str]]:
    """Works when the records folder is gone too: then it is made again where it was.

    Where it was: the folder that branchrail.toml names, or `branchrail`. When there is no branchrail.toml and no copy
    of `branchrail`, the place that the copies give (`git clean -fdx` takes away the branchrail.toml too): with 1 such
    copy, the records and their branchrail.toml come back. With 2 or more, the places are listed for `--records`, and
    nothing is brought back. `--records` names the folder, as `init --records` does.
    The lock is held from the start to the end, so a command that writes at the same time waits.
    """
    place = locate.find(args.root or ".")
    link = False
    if place is not None and not args.records:
        project, records_dir = place.project, place.records_dir
    else:
        project = locate.project_for_init(args.root or ".", exact=bool(args.root))
        pointed = records.pointed_records(project)
        records_dir = (project / args.records).resolve() if args.records else pointed or project / records.RECORDS_NAME
        if pointed is not None and pointed != records_dir:
            lang = args.lang or computer_lang()
            return 1, [], [say("stopped", lang, reason=say("pointer-exists", lang, path=str(project)))]
        if place is not None and place.records_dir != records_dir:
            place = None
        if not args.records and pointed is None and backup.saved(records_dir) is None:
            found = backup.kept(project)
            if len(found) > 1:
                return 1, [], _choose(args, project, found)
            records_dir = found[0].folder if found else records_dir
        link = pointed is None and records_dir != project / records.RECORDS_NAME
        if backup.saved(records_dir) is None:    # the lock would make the folder, with nothing to bring back into it
            lang = _lang(args, records_dir)
            return 1, [], [say("stopped", lang, reason=say("restore-none", lang))]
    try:
        with store.Lock(records_dir):
            return _restore(args, place, project, records_dir, link)
    except store.Busy as busy:
        lang = _lang(args, records_dir)
        return 1, [], [say("stopped", lang, reason=_busy(busy, lang))]


def _choose(args, project: Path, found: list[backup.Kept]) -> list[str]:
    """The lines that list the places of the copies: 1 command for each, newest first."""
    lang = args.lang or computer_lang()
    out = [say("stopped", lang, reason=say("restore-choose", lang, count=len(found)))]
    for kept in found:
        try:
            path = Path(os.path.relpath(kept.folder, project)).as_posix()
        except ValueError:                     # on Windows: another drive
            path = kept.folder.as_posix()
        out.append(say("restore-choose-line", lang, path=path, time=kept.time))
    return out


def _restore(args, place: locate.Place | None, project: Path, records_dir: Path,
             link: bool = False) -> tuple[int, list[str], list[str]]:
    """`restore`, while the lock is held.

    `project` is the folder whose records are `records_dir`: the records are read from it, also when its
    branchrail.toml names a records folder of another name, or in another folder. With `link`, the files are brought
    back into a folder that no branchrail.toml names yet: `project` gets one that names it.
    """
    if place is not None:
        try:
            not_utf8 = place.load().cannot_read().get("not-utf8")   # files held open: the copy finds them below
        except records.RecordsNotFound:      # the folder went away after it was found: it is made again
            not_utf8 = None
        if not_utf8:
            lang = _lang(args, records_dir)
            return 1, [], [say("stopped", lang, reason=say("files-not-utf8", lang, files=", ".join(not_utf8)))]
    try:
        result = backup.restore(records_dir)
    except backup.Unreadable as error:
        lang = _lang(args, records_dir)
        names = ", ".join(records._rel(records_dir / name, records_dir.parent) for name in error.names)
        return 1, [], [say("stopped", lang, reason=say("files-unreadable", lang, files=names))]
    lang = _lang(args, records_dir)         # after: the settings may be among the files brought back
    if result is None:
        return 1, [], [say("stopped", lang, reason=say("restore-none", lang))]
    brought, same, different = result
    linked = [_link(project, records_dir, lang)] if link else []     # before --lines: it reads the records from project
    nothing = say("nothing", lang)
    out = [say("restore-done", lang, brought=len(brought), same=same, different=", ".join(different) or nothing),
           *linked]
    if getattr(args, "lines", False):
        out = linked if not brought else out
        try:
            out[:0] = finished_lines(store.finish_pending(records_dir), lang)
            writes, count, left = outside.put_back(records.load(project))
            store.write_all(records_dir, writes)
            if writes and not outside.lost_history(records.load(project)):
                backup.backup(records_dir, "branchrail restore --lines")
        except (store.NotWritten, store.PartlyWritten) as error:
            return 1, out, [_write_stopped(error, lang)]
        except store.NotFinished as error:
            return 1, out, [_finish_stopped(error, lang)]
        items =", ".join(sorted((path.stem for path in writes), key=records.natural_key))
        out.append(say("lines-back", lang, lines=count, items=items) if writes else say("lines-none", lang))
        if left:
            out.append(say("lines-left", lang, names=", ".join(left)))
    return 0, out, []
