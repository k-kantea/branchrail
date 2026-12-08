"""The commands that read records: `now` (where the project stands) and `show` (1 item or session).

They change no record and take no lock. `now` ends by making the diagram of the
branches again, from the records it has read, and prints where it is in 1 line.
What they print is all that an agent
needs to read at the start of a session, so `now` keeps to a limit of
characters: each kind of line has room of its own, what does not fit becomes
"and n more", and when the whole is still too long, lines are taken away from
the kinds that matter least.

2 texts are printed whole, beside that limit. How to work in the current step:
an agent cannot open the md that comes with the skill, which is outside the
project, so `now` prints its text (never longer than STEP_DOC_LIMIT). And 1
handover: the one of the session that closed last (in the named branch, when a
branch is named). The next session starts from it, also when that session
finished its branch before it closed, and a handover is never longer than
HANDOVER_LIMIT. A session of a choice that closed before the choice was decided
gives that place to the one that closed last of the others. When a handover is shorter than SHORT_HANDOVER (a session that
only wrote records), the handover before it in the same branch follows it, in
the same way: whole under a whole one, in 1 line under a line.

The items that wait for a decision are printed beside that limit too, each with
its question and its recommendation whole: a session starts by having the user
decide them. Only when they are longer than ASKS_LIMIT together does a line end
at its question and say where the rest is.

`now --ready` prints only the items ready to start, every one of them as the first line of that list in `now`.
It makes no diagram. `now` prints the others by their ID and title, as many as fit, and names that command.

`now` never fails: whatever happens, it says so in words and the exit code is 0.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cached_property
from datetime import datetime
from pathlib import Path

from . import checks, commands, comparison, goals, locate, outside, records
from .messages import DRIFT_LABEL, computer_lang, finding_line, kind_line, say, status_label
from .records import CARRY, DEFAULT_STEPS, FINISHED, HANDOVER_LIMIT, STEP_DOC_LIMIT, Item, Project, Session

LIMIT = 2500                 # characters of the output of `now`, without the 2 texts printed whole
LINE_LIMIT = 300             # characters of 1 line
ASKS_LIMIT = 2400            # characters of the lines of the items that wait for a decision, printed whole
SHORT_HANDOVER = 400         # characters: a handover shorter than this has the one before it in its branch after it
FINDINGS_SHOWN = 5          # errors and warnings printed under the line of the check, errors first
BY_PRODUCTS = "_"            # a folder among the artifacts whose name starts so holds by-products: `show` counts its files
NOT_FINISHED = ("doing", "ask", "todo", "hold")
_FILE_NAME = re.compile(r"[\w./\\-]+\.[A-Za-z0-9]{1,5}")


@dataclass
class Block:
    """Lines of 1 kind. `rank`: 0 is never cut; of the others, the highest is cut first.

    `whole` are lines under the first line. They and the first line are never
    cut, and `free` of their characters are not counted in LIMIT. With `long`,
    every line is printed as it is under the title, and LIMIT counts none of the block.
    """
    lines: list[str]
    title: str = ""
    room: int = 0
    rank: int = 0
    whole: list[str] = field(default_factory=list)
    free: int = 0
    long: bool = False
    more: str = ""               # after "and n more": where the lines that are not printed can be read
    hidden: int = field(default=0, init=False)


@dataclass
class _Handover:
    """1 handover that `now` prints. `answered`: the decision it asked for, or waited for, came after it (View.answered).
    `waits`: of an alternative of a choice not decided yet. `before`: the session before a short one, and its line."""
    x: Session
    head: str
    answered: bool
    waits: bool
    before: tuple[Session, str] | None = None


class View:
    """The records, with the look-ups that `now` and `show` share."""

    def __init__(self, project: Project, lang: str, today: datetime):
        self.p, self.lang, self.today = project, lang, today
        self.mark: str | None = None         # the mark of the last write before the records were read (None: not taken)
        self.index: dict[str, Item] = {}
        for item in project.items:
            self.index.setdefault(item.id, item)
        self.kids: dict[str | None, list[Item]] = {}
        for item in self.index.values():
            self.kids.setdefault(item.parent if item.parent in self.index else None, []).append(item)
        self.sessions = [s for s in project.sessions if s.readable]
        self.decided = goals.decisions(project)
        self.updated = checks.updated_by(project.items, self.decided)
        homes = checks.session_homes(project.items, self.index, self.updated)
        self.home = {s.id: homes.get(s.id) for s in self.sessions}

    def say(self, key: str, **args) -> str:
        return say(key, self.lang, **args)

    def label(self, status: str) -> str:
        return status_label(status, self.lang, self.p.config.status_labels)

    @cached_property
    def found(self) -> list[checks.Finding]:
        """What `check` finds in the records. Looked for once: `now` and the diagram both show it."""
        return checks.run(self.p)

    def below(self, item_id: str) -> list[Item]:
        out, stack, seen = [], [item_id], {item_id}
        while stack:
            for kid in self.kids.get(stack.pop(), []):
                if kid.id not in seen:
                    seen.add(kid.id)
                    out.append(kid)
                    stack.append(kid.id)
        return sorted(out, key=lambda i: records.natural_key(i.id))

    def above(self, item: Item) -> list[Item]:
        return checks._ancestors(item, self.index)[1:]

    def current_steps(self) -> list[Item]:
        """The steps the project is in now: those in progress or waiting for a decision, else the first not started.

        `now` prints a line for each of them, and the diagram shows their names above it.
        """
        steps = [i for i in self.kids.get(None, []) if i.step]
        return [i for i in steps if i.status in ("doing", "ask")] or [i for i in steps if i.status == "todo"][:1]

    def group(self, item_id: str | None, tops: set[str]) -> str | None:
        """The open branch an item is in; the item itself when it is in none."""
        current = self.index.get(item_id) if item_id else None
        for one in ([current, *self.above(current)] if current else []):
            if one.id in tops:
                return one.id
        return item_id

    def ready(self, item: Item) -> bool:
        """Not started, nothing below it is open, and everything that must come first is done, above it too.

        The decision of a change of the goal is ready under a step that is done: a change of a condition writes it there.
        """
        if item.status != "todo" or item.step or self.carried(item):
            return False
        if any(k.status not in FINISHED for k in self.kids.get(item.id, [])):
            return False
        chain = [item, *self.above(item)]
        closed = ("dropped", "hold") if item.id in self.decided else (*FINISHED, "hold")
        if any(a.status in closed for a in chain[1:]):
            return False
        return all(self.index[t].status == "done" for a in chain for t in a.after if t in self.index)

    def choice(self, session: Session) -> Item | None:
        """The choice that the session worked on: its item, or the item above it that is to be chosen from."""
        home = self.index.get(self.home.get(session.id) or "")
        return next((a for a in ([home, *self.above(home)] if home else []) if a.pick == "one"), None)

    @staticmethod
    def decided_at(item: Item) -> datetime | None:
        """When the last question of the item was decided: the time of the line after it. None while it waits, or when
        it was never asked."""
        asks = [n for n, line in enumerate(item.history) if line.word == "ask"]
        if not asks or asks[-1] + 1 == len(item.history):
            return None
        return records.parse_time(item.history[asks[-1] + 1].time)

    def answered(self, session: Session) -> bool:
        """The session worked on a choice, and closed before the choice was decided: its handover
        asks for the decision, or says what to do if its alternative is chosen. `now` prints it whole only when no
        other handover can be."""
        choice = self.choice(session)
        decided = self.decided_at(choice) if choice is not None else None
        return session.ended_at is not None and decided is not None and decided > session.ended_at

    def tried(self, session: Session) -> str | None:
        """The alternative that the session worked on, when it worked on 1 of a choice that is not finished yet:
        `now` gives the handover of each alternative, not only of the one that closed last."""
        choice = self.choice(session)
        if choice is None or choice.status in FINISHED:
            return None
        found = [a for a in checks._alternatives(choice.id, self.updated.get(session.id, []), self.index)
                 if a != choice.id]
        return found[0] if len(found) == 1 else None

    def carried(self, item: Item) -> bool:
        """Carried over, and no session has taken it up since."""
        return item.status == "todo" and bool(item.history) and item.history[-1].word == CARRY

    def idle_days(self, session: Session) -> int:
        moves = [h.at for i in self.p.items for h in i.history if h.session == session.id]
        last = max([*moves, *([session.started_at] if session.started_at else [])], default=None)
        return (self.today - last).days if last else 0

    def item_line(self, item: Item, short: bool = False) -> str:
        """`short`: of an item that waits for a decision, the question alone, and where the rest is.

        The line of an item that waits is whole. Any other line is cut at LINE_LIMIT: it then says where
        the rest is, and the place of the artifacts stays whole at its end.
        """
        text = f"{item.id} {item.title}"
        if item.status == "ask":
            asked = next((h for h in reversed(item.history) if h.word == "ask"), None)
            memo = [*(asked.memo if asked is not None else []), "", ""]
            if short:
                return text + self.say("now-question-only", question=memo[0]) + self.say("now-rest", id=item.id)
            if asked is not None:
                text += self.say("now-question", question=memo[0], recommendation=memo[1])
        elif item.next:
            text += self.say("now-next", next=item.next)
        place = self.say("now-artifacts", path=self.artifacts(item)) if item.id in self.p.artifact_dirs else ""
        if item.status == "ask":
            page = comparison.waiting_page(self.p, item) if place else ""
            if page == "page":
                place = self.say("now-page", path=comparison.page_place(self.p, item.id))
            elif page == "mistakes":             # no page is made from the data: its place would lead nowhere
                place = self.say("now-page-mistakes")
            return text + place
        rest = self.say("now-rest", id=item.id)
        if len(rest) + len(place) >= LINE_LIMIT:      # no room for both: the place stays whole
            rest = ""
        return _clip(text + place, rest + place)

    def artifacts(self, item: Item) -> str:
        return f"{self.p.place(self.p.records_dir / records.ARTIFACTS_DIR / item.id)}/"

    def changed_since(self, session: Session) -> dict[str, str]:
        """The items whose status is not the one they had when `session` closed: the label of their status now.

        An ID with letters outside ASCII is left out: in Japanese, it cannot be told from the words around it.
        """
        if session.ended_at is None:
            return {}
        out = {}
        for item in self.index.values():
            if not item.id.isascii():
                continue
            then = self.status_then(item, session.ended_at)
            if then is not None and then != item.status:
                out[item.id] = self.label(item.status)
        return out

    def status_then(self, item: Item, when: datetime) -> str | None:
        """The status the item had at `when`, from its history. None when no line before it gives one."""
        then = None
        for line in item.history:
            at = records.parse_time(line.time)
            if at is not None and at <= when and (line.word in self.p.statuses or line.word == CARRY):
                then = "todo" if line.word == CARRY else line.word
        return then

    def dropped_after(self, session: Session) -> bool:
        """Every item the session updated is in an alternative of a choice that was dropped after the session closed:
        an alternative that was not chosen. Its handover is the steps of that alternative, and
        `now` leaves it out. The same items as for `check`, which does not count such a session among the branches not
        merged (outside._fate). An item dropped outside a choice keeps its handover."""
        if session.ended_at is None or outside._fate(session, self.updated, self.index) != "dropped":
            return False
        mine = self.updated.get(session.id, [])
        choices = {a.id for i in mine for a in self.above(i) if a.pick == "one"}
        for i in mine:
            if i.id in choices:
                continue
            gone = next(a for a in checks._ancestors(i, self.index) if a.status == "dropped")
            parent = self.index.get(gone.parent or "")
            if parent is None or parent.pick != "one":
                return False             # not an alternative of a choice
            if self.status_then(gone, session.ended_at) == "dropped":
                return False             # the session saw it dropped: its handover may say why
        return True

    def handover(self, session: Session) -> list[str]:
        """1 line for each part of the handover. A file named in it will be read too: its size comes after the part.

        An item whose status changed after the session closed has its status now after the first place its ID is
        written in (not inside a path, a file name or a link). The record is not changed.
        """
        out: list[str] = []
        sized: set[str] = set()
        changed = self.changed_since(session)
        told: set[str] = set()

        def tell(match: re.Match) -> str:
            found = match.group(1)
            if found in told:
                return found
            told.add(found)
            return self.say("now-id-state", id=found, state=changed[found])

        ids = records.ids_in_text(changed)
        for label, text in session.handover:
            told_text = ids.sub(tell, text) if ids else text
            line = self.say("now-labelled", label=self.say(f"now-label-{label}"), text=told_text) if label else told_text
            for name in dict.fromkeys(_FILE_NAME.findall(text)):
                line = self.copied_size(name).sub("", line)
                path = self.p.root / name
                try:
                    if name not in sized and path.is_file():
                        sized.add(name)
                        line += self.say("now-doc", name=name, chars=len(records.read_text(path)))
                except OSError:
                    pass
            out.append(line)
        return out

    def copied_size(self, name: str) -> re.Pattern:
        """The size of a file that an earlier `now` printed, with any number: a handover may have copied it."""
        head, tail = self.say("now-doc", name=name, chars="\0").split("\0")
        return re.compile(re.escape(head) + r"[\d,]+" + re.escape(tail))


def _clip(line: str, rest: str = "") -> str:
    """Cut a long line. `rest` says where the whole can be read; it has its place inside the limit."""
    return line if len(line) <= LINE_LIMIT else line[:max(0, LINE_LIMIT - 1 - len(rest))] + "…" + rest


def _fit(blocks: list[Block], lang: str) -> list[str]:
    """Give each kind its room, then cut the whole down to LIMIT, the least important kind first."""
    for block in blocks:
        if block.long:
            head = say("now-head", lang, title=block.title, count=len(block.lines))
            block.free = len(head) + 1 + sum(len(line) + 3 for line in block.lines) if block.lines else 0
            continue
        block.lines = [_clip(line) for line in block.lines]
        if not block.rank:
            continue
        used = 0
        for position, line in enumerate(block.lines):
            used += len(line) + 3
            if position and used > block.room:
                block.hidden = len(block.lines) - position
                break

    def render() -> list[str]:
        out = []
        for block in blocks:
            if not block.lines:
                continue
            if block.long:
                out.append(say("now-head", lang, title=block.title, count=len(block.lines)))
                out += ["  " + line for line in block.lines]
                continue
            if not block.rank:
                out += block.lines
                out += ["  " + line for line in block.whole]
                continue
            shown = block.lines[:len(block.lines) - block.hidden]
            out.append(say("now-head", lang, title=block.title, count=len(block.lines)))
            for position, line in enumerate(shown):
                out.append("  " + line)
                if not position:
                    out += ["    " + line for line in block.whole]
            if block.hidden:
                out.append("  " + say("now-more", lang, count=block.hidden) + block.more)
        return out

    free = sum(block.free for block in blocks)
    lines = render()
    while len("\n".join(lines)) - free > LIMIT:
        cuttable = [b for b in blocks if b.rank and b.hidden < len(b.lines) - bool(b.whole)]
        if not cuttable:
            break
        max(cuttable, key=lambda b: b.rank).hidden += 1
        lines = render()
    return lines


def _step_text(view: View, step: str) -> tuple[list[str], int]:
    """How to work in a step, as the lines under the line of the step, and how many of their characters are free.

    The text is the project's own md, or the one that comes with the skill. Its title and its empty
    lines are left out, and a heading becomes `heading:`. What is over STEP_DOC_LIMIT is left out
    too: then the last line says where the md is.
    """
    own = view.p.step_docs.get(step)
    if own:
        path, lang, place = view.p.root / own[0], view.p.config.lang, own[0]
    else:
        number = DEFAULT_STEPS.index(step) + 1 if step in DEFAULT_STEPS else 0
        lang = "ja" if view.lang == "ja" else "en"
        path = Path(__file__).resolve().parents[2] / "steps" / f"{number}-{step}{'.ja' if lang == 'ja' else ''}.md"
        place = path.as_posix()
    try:
        text = records.read_text(path)
    except OSError:
        return [], 0
    lines: list[str] = []
    used = 0
    for line in text.splitlines():
        line = line.rstrip()
        if not line or (not lines and line.startswith("# ")):
            continue
        if line.startswith("## "):
            line = line[3:].strip() + ":"
        if used + len(line) > STEP_DOC_LIMIT[lang]:
            lines.append(view.say("now-step-rest", doc=place))
            break
        used += len(line)
        lines.append(line)
    return lines, used


def _ask_lines(view: View) -> list[str]:
    """The items that wait for a decision. Each line is whole while the whole lines stay inside ASKS_LIMIT together."""
    out, used = [], 0
    for item in view.index.values():
        if item.status != "ask":
            continue
        line = view.item_line(item)
        if used + len(line) > ASKS_LIMIT:
            line = view.item_line(item, short=True)
        else:
            used += len(line)
        out.append(line)
    return out


def _scope(view: View, wanted: str | None) -> tuple[Item | None, Item | None, set[str] | None]:
    """The item named, the branch to show, and the IDs in that branch (None: no branch is named, every ID is in).

    The branch is the item named, or its parent when nothing is below it.
    """
    named = view.index.get(records.nfc(wanted)) if wanted else None
    branch = named
    if branch is not None and not view.kids.get(branch.id) and branch.parent in view.index:
        branch = view.index[branch.parent]                  # an item with nothing below it: show its branch
    return named, branch, {branch.id, *(i.id for i in view.below(branch.id))} if branch else None


def _ready(view: View, scope: set[str] | None) -> list[Item]:
    """The items ready to start, in the order of their IDs."""
    return [i for i in sorted(view.index.values(), key=lambda i: records.natural_key(i.id))
            if view.ready(i) and (scope is None or i.id in scope)]


def ready_lines(view: View, wanted: str | None) -> list[str]:
    """`now --ready`: every item ready to start, each line as the first one of that list in `now`. Beside no limit.

    A branch that is not in the records is said in 1 line, and the items of every branch follow, as `now` does.
    """
    named, branch, scope = _scope(view, wanted)
    missing = [view.say("now-ready-no-branch", id=wanted)] if wanted and named is None else []
    ready = _ready(view, scope)
    return [*missing, view.say("now-head", title=view.say("now-ready"), count=len(ready)),
            *("  " + _clip(view.item_line(i)) for i in ready)]


def goal_changed(view: View) -> str:
    """After the goal line of `now`: when the goal last changed, and the command that reads the goal before and why."""
    change = goals.latest(view.p)
    if change is None:
        return ""
    if change.item and change.size != "reword":
        return view.say(f"now-goal-{change.size}", day=change.day, id=change.item)
    return view.say("now-goal-reword" if change.size == "reword" else "now-goal-dated", day=change.day)


def branch_of(view: View, item_id: str | None) -> Item | None:
    """The branch directly under a step that the item is in (the item itself, when it is one)."""
    current = view.index.get(item_id) if item_id else None
    for one in ([current, *view.above(current)] if current else []):
        above = view.index.get(one.parent) if one.parent else None
        if above is not None and above.step and not above.parent:
            return one
    return None


def told_line(view: View, session: Session | None) -> str:
    """The line at the top of what a command prints for a session that started before the last change of a condition or
    of the goal, until it is closed: the branch it works on may be sorted away."""
    change = goals.to_sort(view.p)
    if change is None or session is None or not session.is_open or session.id == change.line.session:
        return ""
    if session.started_at is None or session.started_at >= change.line.at:
        return ""
    head = view.say(f"told-{change.size}", day=change.day, id=change.item or goals.NONE)
    branch = branch_of(view, view.home.get(session.id))
    if branch is None:
        return head + view.say("told-ask")
    kind = change.sorted.get(branch.id) or ("wait" if branch.id in {b.id for b in goals.waiting(view.p, change,
                                                                                                  view.index)} else "")
    if not kind:
        return head + view.say("told-ask")
    return head + view.say("told-branch", id=branch.id, state=view.say(f"sort-{kind}")) + view.say("told-ask")


def told_lines(project: Project, session: Session | None, lang: str) -> list[str]:
    """`told_line` for a command that has no view of the records yet."""
    if session is None or goals.to_sort(project) is None:
        return []
    line = told_line(View(project, lang, datetime.now().astimezone()), session)
    return [line] if line else []


def _goal_lines(view: View, item: Item) -> list[str]:
    """In `show` of the item of a decision on the goal: the goal before and after, why, and how the branches were sorted.
    The branches held or dropped by it come with their reasons; the items below them that went with them, in 1 line."""
    s = view.say
    change = next((c for c in goals.changes(view.p) if c.item == item.id), None)
    if change is None:
        return []
    out = [s(f"show-goal-{change.size}", day=change.day, session=change.line.session),
           "  " + s("show-goal-before", goal=change.before), "  " + s("show-goal-after", goal=change.goal),
           "  " + s("show-goal-why", why=change.why)]
    if change.source:
        source = view.index.get(change.source)
        out.append("  " + s("show-goal-from", id=change.source, title=source.title if source else s("show-no-item")))
    if change.sorted:
        named = {kind: s("now-join").join(i for i, k in change.sorted.items() if k == kind) or s("nothing")
                 for kind in goals.KINDS}
        out.append("  " + s("show-goal-sorted", **named))
    away = goals.sorted_away(view.p, change)
    tops = [(i, line) for i, line in away if i.id in change.sorted]
    if tops:
        out.append(s("now-head", title=s("show-goal-away"), count=len(tops)))
        out += ["  " + s("show-head", id=i.id, title=i.title, status=view.label(i.status))
                + s("show-bar") + line.memo[0] for i, line in tops]
    under = [i.id for i, _ in away if i.id not in change.sorted]
    if under:
        out.append("  " + s("show-goal-under", count=len(under), ids=s("now-join").join(under)))
    last = goals.to_sort(view.p)
    left = goals.waiting(view.p, change, view.index) if last is not None and last.item == change.item else []
    if left:
        out.append("  " + s("show-goal-waiting", ids=s("now-join").join(b.id for b in left)))
    return out


def now_lines(view: View, wanted: str | None, extra: list[checks.Finding], drawn: str = "") -> list[str]:
    """`drawn` is the line that says where the diagram is. It has its place inside the limit, above the line of the check."""
    p, s = view.p, view.say
    goal_path = p.place(p.records_dir / "goal.md")
    unwritten = s("now-no-goal", path=goal_path) if p.goal == "" else ""
    for why, files in p.cannot_read().items():
        if p.goal is None and p.rel(p.records_dir / "goal.md") in files:
            unwritten = s(f"now-goal-{why}", path=goal_path)
    blocks = [Block([s("now-goal", goal=p.goal or unwritten) + (goal_changed(view) if p.goal else "")])]
    current = view.current_steps()
    tops = {k.id for step in current for k in view.kids.get(step.id, [])
            if view.kids.get(k.id) and k.status not in FINISHED}
    named, branch, scope = _scope(view, wanted)

    # how to work is printed under 1 step: the one the named branch is in, or the last one in progress. After the goal
    # changed, while the step of preparation is in progress again, that step
    around = {a.id for a in ([branch, *view.above(branch)] if branch else [])}
    redo = goals.to_sort(p)
    again = next((i for i in current if i.step == "prepare"), None) if redo is not None and redo.size == "change" else None
    guided = next((i for i in current if i.id in around), again or (current[-1] if current else None))
    for i in current:
        line = s("now-step", id=i.id, title=i.title, purpose=i.purpose or s("now-step-no-purpose", id=i.id))
        if i is guided:
            text, free = _step_text(view, i.step)
            blocks.append(Block([line], whole=text, free=free))
        else:
            blocks.append(Block([line + s("now-step-other", id=i.id)]))
    if wanted and named is None:
        blocks.append(Block([s("now-no-branch", id=wanted)]))

    def inside(item: Item) -> bool:
        return scope is None or item.id in scope

    mine = commands.started_here(p, commands.conversation(), p.here)
    here = next((x for x in view.sessions if x.id == mine and x.is_open), None)
    # without a conversation ID, the commands that write take the session in progress in this working place when it
    # is the only one there (commands.who): `now` takes the same. With 2 or more, its last line says how to choose
    alike = [] if commands.conversation() else sorted(
        (x for x in view.sessions if x.is_open and x.worktree == p.here), key=lambda x: (x.started, x.id))
    if len(alike) == 1:
        here = alike[0]
    if here is not None:
        blocks.append(Block([s("now-session" if mine else "now-session-here", id=here.id, title=here.title)]))
        told = told_line(view, here)
        if told:                             # the goal changed after this session started: the first line says so
            blocks.insert(0, Block([told]))

    blocks.append(Block(_ask_lines(view), s("now-asks-all" if branch else "now-asks"), long=True))

    open_sessions = sorted((x for x in view.sessions if x.is_open), key=lambda x: (x.started, x.id))
    shown = [x for x in open_sessions if scope is None or view.home[x.id] in scope]
    lines = []
    for x in shown:
        if x is here:                         # it has the line above: the list is of the other sessions
            continue
        idle = view.idle_days(x)
        stall = s("now-stall", days=idle) if idle >= p.config.stall_days else ""
        lines.append(s("now-session-line", id=x.id, title=x.title, day=x.started[5:10], worktree=x.worktree,
                       branch=x.branch or "-", stall=stall))
    blocks.append(Block(lines, s("now-sessions-others" if here is not None else "now-sessions"), 500, 4))

    if branch:
        purpose = s("now-purpose", purpose=branch.purpose) if branch.purpose else ""
        blocks.append(Block([s("now-branch", id=branch.id, title=branch.title, purpose=purpose)]))
        doing = [i for i in view.below(branch.id) if i.status == "doing" and not view.kids.get(i.id)]
        blocks.append(Block([view.item_line(i) for i in doing], s("now-doing"), 400, 5))

    # a session whose items were all dropped after it closed (an alternative not chosen) hands over nothing: the one
    # that closed before it takes its place
    closed = sorted((x for x in view.sessions if x.ended_at and not view.dropped_after(x)),
                    key=lambda x: x.ended_at, reverse=True)
    seen: set = set()
    given: list[_Handover] = []          # in the order the sessions closed
    by_alternative = False
    short: dict = {}           # key -> the short handover of the branch: the one before it in its branch follows it

    def in_1_line(x: Session, head: str) -> str:
        body = s("now-handover-gap") + s("now-parts").join(view.handover(x))
        return _clip(head + body, s("now-rest", id=x.id))

    for x in closed:
        home = view.home[x.id]
        group = view.group(home, tops)
        if scope is not None and home not in scope:
            continue
        key = group if scope is None else branch.id                       # a named branch is 1 branch here
        tried = view.tried(x)            # each alternative of a choice hands over too, until the choice is finished
        if tried is not None:
            if (key, tried) in seen:
                continue
            by_alternative |= key in seen
            seen.add((key, tried))
        elif key in seen and key in short:
            # the handover of this branch was short: a session that only wrote records. The one before it follows
            short.pop(key).before = (x, s("now-handover-before", id=x.id, branch=group or "-", day=x.ended[5:10]))
            continue
        elif key in seen or (scope is None and x is not closed[0] and (group is None or group in view.index
                                                                       and view.index[group].status in FINISHED)):
            continue      # a finished branch, and no branch, hand over only through the session that closed last of all
        seen.add(key)
        # an alternative of a choice not decided yet says what to do if it is chosen: the other handovers come first
        waits = tried is not None and view.decided_at(view.choice(x)) is None
        given.append(_Handover(x, s("now-handover-line", id=x.id, branch=group or "-", day=x.ended[5:10]),
                               view.answered(x), waits))
        if tried is None and x.handover_chars < SHORT_HANDOVER:
            short[key] = given[-1]
    # all of 1 handover: of the session that closed last, unless the decision it asked for, or waited for, came after
    # it closed. Then of the one that closed last of the others, when there is one
    first = next((h for h in given if not h.answered), given[0] if given else None)
    lines, whole, free = [], [], 0
    if first is not None and first.x.handover_chars <= HANDOVER_LIMIT:
        lines, whole, free = [first.head], view.handover(first.x), first.x.handover_chars
        if first.before is not None and first.before[0].handover_chars <= HANDOVER_LIMIT:
            before = [first.before[1], *("  " + line for line in view.handover(first.before[0]))]
            whole += before
            free += sum(len(line) + 5 for line in before)
        elif first.before is not None:
            lines.append(in_1_line(*first.before))
    else:
        first = None
    for h in [h for h in given if h is not first and not h.waits] + [h for h in given if h is not first and h.waits]:
        lines.append(in_1_line(h.x, h.head))
        if h.before is not None:
            lines.append(in_1_line(*h.before))
    title = "now-handovers-alternatives" if by_alternative else "now-handover" if branch else "now-handovers"
    blocks.append(Block(lines, s(title), 600, 6, whole, free))

    items = sorted(view.index.values(), key=lambda i: records.natural_key(i.id))
    blocks.append(Block([view.item_line(i) for i in items if view.carried(i) and inside(i)], s("now-carried"), 300, 7))
    # the first item ready to start whole, the others by their ID and title, so that more of them fit in the room;
    # those that do not fit are named by `now --ready`
    ready = _ready(view, scope)
    blocks.append(Block([view.item_line(i) for i in ready[:1]] + [f"{i.id} {i.title}" for i in ready[1:]],
                        s("now-ready"), 400, 8,
                        more=s("now-ready-more", branch=f" {branch.id}" if branch else "")))

    rows = []
    waiting = [b.id for b in goals.waiting(p, index=view.index)]      # after a change of the goal: not sorted yet
    for top in sorted(tops, key=records.natural_key):
        leaves = [i for i in view.below(top) if not view.kids.get(i.id)]
        count = {status: sum(i.status == status for i in leaves) for status in p.statuses}
        running = [x.id for x in open_sessions if view.group(view.home[x.id], tops) == top]
        parts = [s("now-count", label=view.label(status), count=count[status])
                 for status in (*NOT_FINISHED, *(x for x in p.statuses if x not in (*NOT_FINISHED, *FINISHED)))
                 if count[status]]
        parts.append(s("now-row-done", done=count["done"], all=len(leaves)))
        title = view.index[top].title + (s("now-waiting") if top in waiting else "")
        rows.append((top, s("now-row", id=top, title=title, counts=s("now-join").join(parts))
                     + (s("now-row-sessions", ids=" ".join(running)) if running else "")))
    if branch:
        finished = [i for i in view.below(branch.id) if i.status in FINISHED]
        dropped = [i.id for i in finished if i.status == "dropped"]
        if finished:
            blocks.append(Block([s("now-finished", done=len(finished) - len(dropped), dropped=len(dropped))
                                 + (s("now-dropped", ids=" ".join(dropped)) if dropped else "")]))
        own = view.group(branch.id, tops)
        others = [top for top, _ in rows if top != own]
        if others:
            blocks.append(Block([s("now-others", count=len(others), sessions=len(open_sessions) - len(shown))]))
    else:
        blocks.append(Block([row for _, row in rows], s("now-branches"), 700, 9))
    if waiting:
        blocks.append(Block([s("now-sort", ids=s("now-join").join(waiting))]))

    if p.elsewhere:                   # the usual place, `branchrail/` in the folder of the command, is not the one
        blocks.append(Block([s("now-records" if p.away else "now-records-kept", path=p.place(p.records_dir),
                               worktree=p.away)]))
    if drawn:
        blocks.append(Block([drawn]))
    found = [*view.found, *extra]
    errors = sum(f.level == "error" for f in found)
    lost = sum(f.code == "history-lost" for f in found)
    from_git = DRIFT_LABEL[view.lang]
    ordered = sorted((f for f in found if f.code not in from_git), key=lambda f: f.level != "error")
    under = [_clip(finding_line(f, view.lang)) for f in ordered[:FINDINGS_SHOWN]]
    # what git tells: 1 line for each kind, with every place. They are beside the 5, so that every kind is printed
    for code in from_git:
        same = [f for f in found if f.code == code]
        if same:
            under.append(_clip(kind_line(same, view.lang), s("now-check-more") + f"  [{code}]"))
    if len(ordered) > FINDINGS_SHOWN:
        under.append(s("now-more", count=len(ordered) - FINDINGS_SHOWN) + s("now-check-more"))
    blocks.append(Block([s("now-check", errors=errors, warnings=len(found) - errors)], whole=under))
    for why, files in p.cannot_read().items():
        blocks.append(Block([s(f"now-{why}", files=", ".join(files))]))
    if lost:
        blocks.append(Block([s("now-lost", count=lost)]))
    if here is not None:
        last = s("now-close")
    elif len(alike) > 1:                 # a new session would only add 1 more to choose from
        last = s("now-choose", count=len(alike), ids=", ".join(x.id for x in alike))
    else:
        last = s("now-start")
    blocks.append(Block([last]))
    return _fit(blocks, view.lang)


def show_lines(view: View, wanted: str) -> list[str] | None:
    """Everything about 1 item or 1 session. None when no record has that ID."""
    s = view.say
    item = view.index.get(records.nfc(wanted))
    if item is None:
        session = next((x for x in view.sessions if x.id == records.nfc(wanted)), None)
        return _show_session(view, session) if session else None
    out = [s("show-head", id=item.id, title=item.title, status=view.label(item.status))]
    if item.purpose:
        out.append(s("show-purpose", purpose=item.purpose))
    chain = view.above(item)
    if chain:
        out.append(s("show-above", chain=s("show-arrow").join(f"{a.id} {a.title}" for a in chain)))
    if item.after:
        out.append(s("show-after", items=s("now-join").join(
            s("show-after-item", id=t, status=view.label(view.index[t].status) if t in view.index
              else s("show-no-item")) for t in item.after)))
    if item.next:
        out.append(s("show-next", next=item.next))
    kids = sorted(view.kids.get(item.id, []), key=lambda i: records.natural_key(i.id))
    if kids:
        out.append(s("now-head", title=s("show-options" if item.pick else "show-children"), count=len(kids)))
        out += ["  " + s("show-head", id=k.id, title=k.title, status=view.label(k.status)) for k in kids]
    if item.evidence:
        out.append(s("now-head", title=s("show-evidence"), count=len(item.evidence)))
        out += ["  " + s("show-evidence-line", number=e.number, label=e.label, source=e.source) for e in item.evidence]
    if item.id in view.p.artifact_dirs:
        out.append(s("show-artifacts", path=view.artifacts(item)))
        out += ["  " + line for line in _artifact_lines(view, view.p.records_dir / records.ARTIFACTS_DIR / item.id)]
    elif view.p.elsewhere:            # say where the artifacts go, before the first one is put there
        out.append(s("show-artifacts-none", path=view.artifacts(item)))
    if item.history:
        out.append(s("now-head", title=s("show-history"), count=len(item.history)))
        for line in item.history:
            word = s("show-carry") if line.word == CARRY else view.label(line.word)
            memo = [m for m in line.memo if m]
            if line.word == "ask":
                memo = [s(f"show-ask-{name}", text=text)
                        for name, text in zip(("question", "recommendation"), line.memo) if text]
            out.append(f"  {line.time[:16].replace('T', ' ')} {line.session} {word}"
                       + "".join(s("show-bar") + m for m in memo))
    return out + _goal_lines(view, item)


def _artifact_lines(view: View, folder: Path) -> list[str]:
    """The artifact files of an item, 1 line each: the place of the file from the folder of the item.

    The files in a folder of by-products are 1 line together: the folder, and how many files are in it.
    Such a folder is one whose name starts with `_` (`_shots`, `_tools`, `__pycache__`), at any depth.
    """
    out: list[str] = []
    counts: dict[str, int] = {}
    for path in sorted(folder.rglob("*")):
        if not path.is_file():
            continue
        parts = path.relative_to(folder).parts
        depth = next((n for n, part in enumerate(parts[:-1], start=1) if part.startswith(BY_PRODUCTS)), 0)
        name = "/".join(parts[:depth]) + "/" if depth else "/".join(parts)
        if name not in counts:
            out.append(name)
        counts[name] = counts.get(name, 0) + 1
    return [view.say("show-artifacts-folder", folder=name, count=counts[name]) if name.endswith("/") else name
            for name in out]


def _show_session(view: View, session: Session) -> list[str]:
    s = view.say
    state = s("show-session-open") if session.is_open else s(f"closed-{session.closed}" if session.closed in
                                                             records.CLOSED_VALUES else "show-session-open")
    out = [s("show-session", id=session.id, title=session.title, state=state)]
    if session.purpose:
        out.append(s("show-purpose", purpose=session.purpose))
    ended = s("show-session-ended", ended=session.ended[:16].replace("T", " ")) if session.ended else ""
    out.append(s("show-session-times", started=session.started[:16].replace("T", " "), ended=ended,
                 worktree=session.worktree or "-", branch=session.branch or "-"))
    if session.handover:
        out.append(s("now-head", title=s("now-handover"), count=len(session.handover)))
        out += ["  " + (s("now-labelled", label=s(f"now-label-{label}"), text=text) if label else text)
                for label, text in session.handover]
    lines = [(h, i) for i in view.p.items for h in i.history if h.session == session.id]
    if lines:
        out.append(s("now-head", title=s("show-updated"), count=len({i.id for _, i in lines})))
        for line, item in sorted(lines, key=lambda pair: pair[0].at):
            word = s("show-carry") if line.word == CARRY else view.label(line.word)
            out.append("  " + s("show-head", id=f"{line.time[:16].replace('T', ' ')} {item.id}", title=item.title,
                                status=word))
    return out


class Stopped(Exception):
    """A command that reads stops, as the commands that write do: the line for the error stream."""


def _view(args) -> tuple[View | None, str, list[str]]:
    """The records and the language to answer in. No view when there are no records: then the line that says where
    records are above the repository, when there are."""
    found = locate.search(args.root or ".")
    place = found.place
    if place is None:
        lang = args.lang or computer_lang()
        return None, lang, commands.above_lines(found, args, lang)
    not_finished = finished = pending = None
    left = "read-only-pending"
    if getattr(args, "read_only", False):    # nothing is written: the rest of a stopped command is read as written
        pending = commands.store.read_pending(place.records_dir)
    else:
        try:
            finished = commands.finish_pending(place.records_dir)    # a command that stopped partway: write the rest first
        except commands.store.NotWritable:       # read as in the read-only mode
            pending, left = commands.store.read_pending(place.records_dir), "pending-not-writable"
        except commands.store.Busy:              # a command is writing now: read as in the read-only mode too
            pending, left = commands.store.read_pending(place.records_dir), "pending-busy"
        except commands.store.NotFinished as error:      # the commands that write stop on it: say so, and read on
            finished, not_finished = None, error
    mark = commands.store.written_mark(place.records_dir)   # before the records: a write while they are read changes it
    project = place.load(pending.texts if pending else None)
    lang = args.lang or project.config.lang
    raw = getattr(args, "at", None)
    today = records.parse_time(raw) if raw else datetime.now().astimezone()
    if today is None:                        # as the commands that write do
        raise Stopped(say("stopped", lang, reason=say("time-form", lang, value=raw)))
    view = View(project, lang, today)
    view.mark = mark
    view.finished = commands.finished_lines(finished, lang)
    if pending is not None and pending.written:
        view.finished.append(say(left, lang, count=len(pending.written),
                                 files=", ".join(pending.written)))
    if pending is not None and pending.edited:
        view.finished.append(say("read-only-pending-edited", lang, files=", ".join(pending.edited)))
    if not_finished is not None:
        view.finished.append(say("now-pending-not-finished", lang, error=str(not_finished.error),
                                 left=", ".join(not_finished.left)))
    return view, "", []


def now(args, draw=None) -> tuple[int, list[str], list[str]]:
    """`draw` makes the diagram from the records that were read here, and gives the line that says where it is."""
    lang = args.lang or computer_lang()
    try:
        view, lang_without, above = _view(args)
        if view is None:
            return 0, [say("no-records-init", lang_without), *above], []
        lang = view.lang
        if getattr(args, "ready", False):            # the list alone: no check against git, and no diagram
            return 0, [*view.finished, *ready_lines(view, args.branch[0] if args.branch else None)], []
        extra = outside.run(view.p)
        drawn = draw(view, extra) if draw else ""
        return 0, [*view.finished, *now_lines(view, args.branch[0] if args.branch else None, extra, drawn)], []
    except records.PointerUnreadable:        # where the records are is not known: every command says so
        raise
    except Stopped as stop:                  # the command was written wrong: it says how to write it
        return 1, [], [str(stop)]
    except Exception as error:               # `now` is run when a session starts: it must not stop that
        return 0, [say("now-failed", lang, error=f"{type(error).__name__}: {error}")], []


def show(args) -> tuple[int, list[str], list[str]]:
    try:
        view, lang_without, above = _view(args)
    except records.RecordsNotFound:
        view, lang_without, above = None, args.lang or computer_lang(), []
    if view is None:
        return 2, [], [say("stopped", lang_without, reason=say("no-records-init", lang_without)), *above]
    asked = next((r for r in (*view.p.items, *view.p.sessions) if r.id == records.nfc(args.id)), None)
    for why, files in view.p.cannot_read().items():
        if asked is not None and asked.path in files:              # nothing of it can be read
            return 1, [], [say("stopped", view.lang, reason=say(f"files-{why}", view.lang, files=asked.path))]
    lines = show_lines(view, args.id)
    if lines is None:
        return 1, [], [say("stopped", view.lang, reason=say("record-missing", view.lang, id=args.id))]
    told = told_line(view, commands.session_here(view.p, view.p.here)) if goals.to_sort(view.p) else ""
    return 0, [*([told] if told else []), *view.finished, *lines], []
