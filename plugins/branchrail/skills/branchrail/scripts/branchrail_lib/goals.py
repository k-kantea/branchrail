"""What the goal of a project has been: the history at the end of goal.md, and how the open branches were sorted after
the goal changed.

    ## History
    - <time> <session> start | <the first goal>
    - <time> <session> change | <the new goal> | <the reason> | [[<the item that led to it>]] | [[<the item of the decision>]]
    - <time> <session> sort | keep [[A]] [[E]] | recheck [[B]] | hold [[C]] | drop [[D]]

The words of the lines that give a goal: `start` (the goal at first), `reword` (the same goal in other words), `condition`
(a condition of the goal changed), `change` (another goal). The goal before a line is that of the line before it.
After a `condition` or a `change`, the open branches of the steps are sorted with `sort` lines: kept, checked again,
held, dropped. A branch that is held or dropped has a `hold` or `dropped` line in its own history, whose reason starts
with the item of the decision as a link ([[S1-3]]): so it can be told apart from a branch held or dropped for another
reason. A branch that is kept or checked again keeps its status: only the `sort` line names it.

A branch waits to be sorted when it is open, is directly under a step, has items below it, was worked on before the
change (it, or an item below it, has a history line from before), and no `sort` line after the change names it.
A branch made for the new goal has no history line from before the change, and does not wait.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .records import FINISHED, HistoryLine, Item, Project, natural_key, nfc

WORDS = ("start", "reword", "condition", "change", "sort")
SIZES = ("reword", "condition", "change")          # the 3 sizes of a change, from the smallest
SORTED = ("change", "condition")                    # the sizes after which the open branches are sorted
KINDS = ("keep", "recheck", "hold", "drop")         # how a branch is sorted
NONE = "-"                                          # in the place of an item that a line does not name
_LINK = re.compile(r"\[\[([^\[\]|#]+)\]\]")
_HEAD_LINK = re.compile(r"^[^\[\]]*\[\[([^\[\]|#]+)\]\]")    # the first link of a reason, with nothing in brackets before it


def link_of(text: str) -> str | None:
    found = _LINK.search(text or "")
    return nfc(found.group(1).strip()) if found else None


@dataclass
class Change:
    """1 line of the history that changed the goal, with the `sort` lines after it."""
    line: HistoryLine
    before: str                                       # the goal before this line
    sorted: dict[str, str] = field(default_factory=dict)   # item ID -> how it was sorted (KINDS), in the order written
    sort_lines: list[HistoryLine] = field(default_factory=list)

    @property
    def size(self) -> str:
        return self.line.word

    @property
    def goal(self) -> str:
        return self.line.memo[0] if self.line.memo else ""

    @property
    def why(self) -> str:
        return self.line.memo[1] if len(self.line.memo) > 1 else ""

    @property
    def source(self) -> str | None:
        """The item that led to the change."""
        return link_of(self.line.memo[2]) if len(self.line.memo) > 2 else None

    @property
    def item(self) -> str | None:
        """The item that holds the question, the recommendation and the decision."""
        return link_of(self.line.memo[3]) if len(self.line.memo) > 3 else None

    @property
    def day(self) -> str:
        return self.line.time[5:10]


def goal_lines(project: Project) -> list[HistoryLine]:
    """The lines that give a goal: start, reword, condition, change."""
    return [h for h in project.goal_history if h.word in WORDS and h.word != "sort"]


def last_goal(project: Project) -> str | None:
    """The goal that the history gives last. None when goal.md has no history."""
    lines = goal_lines(project)
    if not lines:
        return None
    return lines[-1].memo[0] if lines[-1].memo else ""


def changes(project: Project) -> list[Change]:
    """Every change of the goal, in the order written, each with the `sort` lines that come after it and before the next
    change that sorts (a rewording between them does not end them)."""
    out: list[Change] = []
    before = ""
    sorting: Change | None = None
    for line in project.goal_history:
        if line.word == "sort":
            if sorting is not None:
                sorting.sort_lines.append(line)
                for part in line.memo:
                    kind = part.split(" ", 1)[0].strip()
                    if kind in KINDS:
                        for target in _LINK.findall(part):
                            sorting.sorted[nfc(target.strip())] = kind
            continue
        if line.word not in WORDS:
            continue
        if line.word in SIZES:
            change = Change(line, before)
            out.append(change)
            if line.word in SORTED:
                sorting = change
        before = line.memo[0] if line.memo else ""
    return out


def latest(project: Project) -> Change | None:
    """The last change of the goal, of any size."""
    found = changes(project)
    return found[-1] if found else None


def to_sort(project: Project) -> Change | None:
    """The last change after which the open branches are sorted (`condition` or `change`)."""
    return next((c for c in reversed(changes(project)) if c.size in SORTED), None)


def decisions(project: Project) -> set[str]:
    """The items that hold the decisions of the changes."""
    return {c.item for c in changes(project) if c.item}


def reason_item(line: HistoryLine) -> str | None:
    """The item at the head of the reason of a `hold` or `dropped` line: the decision that sorted the branch."""
    if line.word not in ("hold", "dropped") or not line.memo:
        return None
    found = _HEAD_LINK.match(line.memo[0])
    return nfc(found.group(1).strip()) if found else None


def by_sorting(line: HistoryLine, decided: set[str]) -> bool:
    """The line was written when the branches were sorted after a change of the goal: it is not an update of the work."""
    return bool(decided) and reason_item(line) in decided


def branches(project: Project, index: dict[str, Item] | None = None) -> list[Item]:
    """The open items directly under a step that have items below them: the branches that a change of the goal sorts."""
    index = index if index is not None else {i.id: i for i in project.items}
    parents = {i.parent for i in index.values() if i.parent}
    return [i for i in index.values()
            if i.readable and i.parent in index and index[i.parent].step and not index[i.parent].parent
            and i.id in parents and i.status not in FINISHED]


def _below(item_id: str, index: dict[str, Item]) -> list[Item]:
    kids: dict[str, list[Item]] = {}
    for i in index.values():
        if i.parent:
            kids.setdefault(i.parent, []).append(i)
    out, stack, seen = [], [item_id], {item_id}
    while stack:
        for kid in kids.get(stack.pop(), []):
            if kid.id not in seen:
                seen.add(kid.id)
                out.append(kid)
                stack.append(kid.id)
    return out


def worked_before(item: Item, change: Change, index: dict[str, Item]) -> bool:
    """The branch, or an item below it, has a history line from before the change: it is of the goal before."""
    at = change.line.at
    return any(h.at < at for i in [item, *_below(item.id, index)] for h in i.history)


def waiting(project: Project, change: Change | None = None, index: dict[str, Item] | None = None) -> list[Item]:
    """The branches that wait to be sorted after the last change that sorts, in the order of their IDs."""
    change = change if change is not None else to_sort(project)
    if change is None:
        return []
    index = index if index is not None else {i.id: i for i in project.items}
    found = [b for b in branches(project, index) if b.id not in change.sorted and b.id != change.item
             and worked_before(b, change, index)]
    return sorted(found, key=lambda i: natural_key(i.id))


def sorted_away(project: Project, change: Change) -> list[tuple[Item, HistoryLine]]:
    """The items held or dropped by the decision of `change`, with the line that did it, in the order of their IDs."""
    if not change.item:
        return []
    out = []
    for item in project.items:
        line = next((h for h in reversed(item.history) if reason_item(h) == change.item), None)
        if line is not None:
            out.append((item, line))
    return sorted(out, key=lambda pair: natural_key(pair[0].id))
