"""Find errors and warnings in Branchrail records.

An error means the records cannot be trusted as they are. A warning means the
records can be read, but something a person should look at is missing.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import comparison, forms, goals, messages, sources
from .records import (ARTIFACTS_DIR, CARRY, CLOSED_VALUES, FINISHED, HANDOVER_LIMIT, ITEM_HEADINGS, PICK_VALUES,
                      SESSION_HEADINGS, STEP_DOC_LIMIT, Item, Project, Session, begun_below, nfc, parse_time,
                      read_text, valid_id)


@dataclass
class Finding:
    level: str
    code: str
    path: str
    args: dict = field(default_factory=dict)


def _ancestors(item: Item, index: dict[str, Item]) -> list[Item]:
    """The item itself and its parents, nearest first. Stops if a loop is met."""
    chain, seen = [], set()
    current: Item | None = item
    while current is not None and current.id not in seen:
        chain.append(current)
        seen.add(current.id)
        current = index.get(current.parent) if current.parent else None
    return chain


def _waits_above(item: Item, index: dict[str, Item]) -> dict[str, str] | None:
    """An item above `item` that it waits for, so that neither can start.

    An item not started waits for what `after` names, on itself and on every item above it, and for what those wait
    for in turn while they are not started either: an item that has started can be finished without them. An item
    above is not done before `item` is. Gives the first item that `item` waits for (`target`), the item whose `after`
    names the item above (`holder`), and the item above (`above`).
    """
    chain = _ancestors(item, index)
    above = {a.id for a in chain[1:] if a.status not in FINISHED}
    queue, seen = [(item, "")], set()
    while queue:
        current, first = queue.pop(0)
        if current.id in seen:
            continue
        seen.add(current.id)
        for holder in _ancestors(current, index):
            for target in holder.after:
                if target not in index or index[target].status in FINISHED:
                    continue
                if target in above:
                    return {"target": first or target, "holder": holder.id, "above": target}
                if index[target].status == "todo":
                    queue.append((index[target], first or target))
    return None


def _finished_above(item: Item, index: dict[str, Item], with_self: bool, session_id: str,
                    decided: set[str] | frozenset = frozenset()) -> Item | None:
    """The nearest done or dropped item above `item` (or `item` itself when `with_self`).

    An item that the session itself finished is passed over: the session is about to close.
    Nothing is looked at above an open decision of a change of the goal: a change of a condition writes it under the
    step of preparation and leaves the step done.
    """
    chain = _ancestors(item, index)
    stop = next((n for n, a in enumerate(chain) if a.id in decided and a.status not in FINISHED), None)
    if stop is not None:
        chain = chain[:stop + 1]
    for above in (chain if with_self else chain[1:]):
        status_lines = [h for h in above.history if h.word != CARRY]
        by_itself = bool(status_lines) and status_lines[-1].session == session_id
        if above.status in FINISHED and not by_itself:
            return above
    return None


def updated_by(items: list[Item], decided: set[str] | frozenset = frozenset()) -> dict[str, list[Item]]:
    """The items each session updated, in the order of `items`, for every session in the histories.

    Items that were only carried over are used for a session that updated nothing else.
    A line that `set` wrote because an item below began is not an update of the item, and neither is a line written
    when the branches were sorted after a change of the goal (`decided`: the items of the decisions of the changes).
    The histories are read once for all the sessions.
    """
    touched: dict[str, list[Item]] = {}
    carried: dict[str, list[Item]] = {}
    parent_of = {i.id: i.parent for i in items}
    for i in items:
        for session_id in dict.fromkeys(h.session for h in i.history
                                        if h.word != CARRY and not begun_below(i, h, parent_of)
                                        and not goals.by_sorting(h, decided)):
            touched.setdefault(session_id, []).append(i)
        for session_id in dict.fromkeys(h.session for h in i.history if h.word == CARRY):
            carried.setdefault(session_id, []).append(i)
    return {session_id: touched.get(session_id) or carried[session_id]
            for session_id in dict.fromkeys([*touched, *carried])}


def _alternatives(home: str, items: list[Item], index: dict[str, Item]) -> list[str]:
    """What the items are of the choice `home`: the alternative each one is in, or `home` for `home` itself."""
    found = []
    for i in items:
        chain = _ancestors(i, index)
        if i.id == home:
            found.append(home)
        elif any(a.id == home for a in chain):
            found.append(next(a.id for a in chain if a.parent == home))
    return list(dict.fromkeys(found))


def session_homes(items: list[Item], index: dict[str, Item],
                  updated: dict[str, list[Item]] | None = None) -> dict[str, str | None]:
    """The branch each session belongs to, for every session in the histories. A session not in them has none.

    Go down from the goal while one branch holds more than half of the items
    the session updated. `updated` is what `updated_by` gives for `items`, when it is at hand.
    """
    children: dict[str | None, list[Item]] = {}
    for i in items:
        children.setdefault(i.parent if i.parent in index else None, []).append(i)
    homes: dict[str, str | None] = {}
    for session_id, mine in (updated_by(items) if updated is None else updated).items():
        chains = [{a.id for a in _ancestors(i, index)} for i in mine]
        current: str | None = None
        visited: set[str | None] = set()
        while current not in visited:
            visited.add(current)
            branch = next((c for c in children.get(current, [])
                           if children.get(c.id) and sum(c.id in chain for chain in chains) * 2 > len(mine)), None)
            if branch is None:
                break
            current = branch.id
        homes[session_id] = current
    return homes


def run(project: Project, changed: list | None = None) -> list[Finding]:
    """The errors and warnings. An evidence line whose text is only in a kept copy of its source is not one of them:
    it goes into `changed` when that is given."""
    found: list[Finding] = []
    copies = sources.Copies(project)

    def add(code: str, path: str, **args) -> None:
        found.append(Finding(messages.LEVEL[code], code, path, args))

    for problem in project.problems:
        add(problem.code, problem.path, **problem.args)

    # `init` leaves the goal and the purposes of the steps to be written during the first step.
    # They are missing only when a step is finished without them.
    past_first_step = any(i.readable and i.step and i.status in FINISHED for i in project.items)

    # A file that cannot be opened is 1 error. Nothing that its contents decide is reported.
    records_rel = project.rel(project.records_dir)
    goal_rel = f"{records_rel}/goal.md"
    if project.goal is None and goal_rel not in project.unreadable:
        add("goal-missing", goal_rel)
    elif project.goal == "" and past_first_step:
        add("goal-empty", goal_rel)

    settled = project.config.readable        # the settings decide the statuses, the sources and the language
    limit = STEP_DOC_LIMIT[project.config.lang]
    for name, (path, chars) in project.step_docs.items():
        if chars > limit and settled:
            add("step-doc-long", path, chars=chars, limit=limit)

    # IDs: one index for items, one for sessions, and no ID shared between them.
    index: dict[str, Item] = {}
    sessions: dict[str, Session] = {}
    owner: dict[str, str] = {}
    for record in [*project.items, *project.sessions]:
        if not record.readable:
            if isinstance(record, Item):
                index.setdefault(record.id, record)
            else:
                sessions.setdefault(record.id, record)
            continue
        required = ("id", "title", "status") if isinstance(record, Item) else ("id", "title", "started")
        for name in required:
            if not record.get(name):
                add("field-required", record.path, field=name)
        if record.get("id"):
            if not valid_id(record.id):
                add("id-chars", record.path, id=record.id)
            if record.id != nfc(record.stem):
                add("id-filename", record.path, id=record.id)
        if record.id in owner:
            add("id-duplicate", record.path, id=record.id, other=owner[record.id])
            continue
        owner[record.id] = record.path
        if isinstance(record, Item):
            index[record.id] = record
        else:
            sessions[record.id] = record

    # the history of the goal: lines of the same form as those of an item, and the goal of the last of them is the one
    # that goal.md says. A goal written over by hand is told: the goal before it would be lost
    for position, line in enumerate(project.goal_history):
        bad = line.word not in goals.WORDS or (line.word != "sort" and not (line.memo and line.memo[0])) or (
            line.word == "sort" and not all(part.split(" ", 1)[0] in goals.KINDS for part in line.memo))
        if bad and settled:
            add("history-line", goal_rel, line="- " + line.raw)
        if position and line.at < project.goal_history[position - 1].at:
            add("history-order", goal_rel, line="- " + line.raw)
        if line.session != "-" and line.session not in sessions:
            add("history-session", goal_rel, session=line.session)
    recorded = goals.last_goal(project)
    if recorded is not None and project.goal and forms.one_line(project.goal) != forms.one_line(recorded):
        add("goal-edited", goal_rel, goal=recorded)

    statuses = project.statuses
    # A change of a condition writes its decision under the step of preparation and leaves the step done: the item is
    # open under a finished one by the procedure, and `now` lists it among the items ready to start.
    decided = goals.decisions(project)
    children: dict[str, list[Item]] = {}
    for item in index.values():
        if item.parent in index:
            children.setdefault(item.parent, []).append(item)

    for item in project.items:
        if not item.readable:
            continue
        if item.status and item.status not in statuses and settled:
            add("status-unknown", item.path, status=item.status)
        if item.pick and item.pick not in PICK_VALUES:
            add("pick-value", item.path, value=item.pick)
        if item.status in FINISHED and index.get(item.id) is item:
            unfinished = [c.id for c in children.get(item.id, []) if c.status in statuses and c.status not in FINISHED]
            unfinished = [c for c in unfinished if c not in decided]
            if unfinished:
                add("children-open", item.path, children=", ".join(unfinished))

        parent = item.parent
        if len(item.parents) > 1:
            add("parent-many", item.path, parents=", ".join(item.parents))
        if parent and parent not in index:
            add("parent-missing", item.path, target=parent)
        elif parent:
            current, seen = index[parent], {item.id}
            while current.id not in seen:
                seen.add(current.id)
                if not current.parent or current.parent not in index:
                    break
                current = index[current.parent]
            if current.id == item.id:
                add("parent-cycle", item.path)

        for target in item.after:
            if target not in index:
                add("after-missing", item.path, target=target)
        stack, seen, cycle = [t for t in item.after if t in index], set(), False
        while stack:
            current_id = stack.pop()
            if current_id == item.id:
                add("after-cycle", item.path)
                cycle = True
                break
            if current_id in seen:
                continue
            seen.add(current_id)
            stack.extend(t for t in index[current_id].after if t in index)
        stuck = None if cycle or item.status != "todo" or index.get(item.id) is not item else _waits_above(item, index)
        if stuck:
            add("after-waits-above", item.path, **stuck)

        if not parent:
            if not item.step:
                add("step-missing", item.path)
            else:
                if item.step not in project.steps:
                    add("step-unknown", item.path, step=item.step)
                if not item.purpose and past_first_step:
                    add("step-purpose-empty", item.path)
        elif item.step:
            add("step-misplaced", item.path)

        asked = False                # the last status line was `ask`
        before = ""                  # the status before the question: `done` stays done
        for position, line in enumerate(item.history):
            if position and line.at < item.history[position - 1].at:
                add("history-order", item.path, line="- " + line.raw)
            if line.word != CARRY and line.word not in statuses:
                if settled:
                    add("history-line", item.path, line="- " + line.raw)
                continue
            if line.session != "-" and line.session not in sessions:
                add("history-session", item.path, session=line.session)
            elif line.session != "-":
                session = sessions[line.session]
                start, end = session.started_at, session.ended_at
                if (start and line.at < start) or (end and line.at > end):
                    add("history-outside-session", item.path, session=session.id, line="- " + line.raw)
            if line.word in ("dropped", "hold") and not line.has_memo:
                add("reason-none", item.path, word=line.word)
            if line.word == "ask" and not (line.memo and line.memo[0]):
                add("question-none", item.path)
            if line.word != CARRY:
                if asked and line.word == "done" and before != "done":
                    add("decision-done", item.path, line="- " + line.raw)
                elif asked and line.word not in ("ask", "dropped", "hold") and not line.has_memo:
                    add("decision-none", item.path, line="- " + line.raw)
                asked = line.word == "ask"
                if not asked:
                    before = line.word
        last = item.last_status
        if last and item.status and last in statuses and last != item.status:
            add("status-mismatch", item.path, status=item.status, last=last)
        if last is None and item.status in statuses and item.status != "todo":
            add("history-none", item.path, status=item.status)

        for line in item.evidence:
            where = {"id": item.id, "number": line.number}
            source = project.find_source(line.source)
            if source is None:
                if settled:
                    add("evidence-source", item.path, source=line.source, **where)
            elif not project.source_allowed(source):
                if settled:
                    add("evidence-place", item.path, source=line.source, **where)
            else:
                try:
                    text = read_text(source)
                except OSError:              # for example, a table that a spreadsheet program holds open
                    add("evidence-unreadable", item.path, source=line.source, **where)
                else:                        # spaces are compared as 1: the command writes the text in 1 line
                    if forms.one_line(line.text) in forms.one_line(text):
                        continue
                    if copies.have(source, line.text):      # the source was rewritten after the line was written
                        if changed is not None:
                            changed.append(line)
                    else:
                        add("evidence-text", item.path, text=line.text, source=line.source, **where)
        if item.status == "done" and not item.sections["evidence"]:
            add("evidence-none", item.path)
        for heading in item.headings:
            if heading.lower() not in ITEM_HEADINGS:
                add("heading-unknown", item.path, heading=heading)

    for name in project.artifact_dirs:
        if nfc(name) not in index:
            add("artifact-orphan", f"{records_rel}/{ARTIFACTS_DIR}/{name}", name=name)

    # the data of a comparison page, while the user is asked: the page must say what is so
    for item in project.items:
        if item.readable and item.status == "ask" and item.id in project.artifact_dirs and comparison.has_data(project, item.id):
            where = f"{records_rel}/{ARTIFACTS_DIR}/{item.id}/{comparison.DATA_NAME}"
            data, mistakes = comparison.read(project, item)
            if data is None or comparison.waits_on(item, data):      # the data of another question is not shown
                for mistake in mistakes:
                    add(mistake.code, where, **mistake.args)

    open_by_home: dict[str, list[Session]] = {}
    updated = updated_by(project.items, decided)
    homes = session_homes(project.items, index, updated)
    for session in project.sessions:
        if not session.readable:
            continue
        for name in ("started", "ended"):
            value = session.get(name)
            if value and parse_time(value) is None:
                add("session-time", session.path, field=name, value=value)
        if session.started_at and session.ended_at and session.ended_at < session.started_at:
            add("session-order", session.path)
        if bool(session.ended) != bool(session.closed):
            add("session-closed-pair", session.path)
        if session.closed and session.closed not in CLOSED_VALUES:
            add("session-closed-value", session.path, value=session.closed)
        if session.handover_chars > HANDOVER_LIMIT:
            add("handover-long", session.path, chars=session.handover_chars, limit=HANDOVER_LIMIT)
        if session.closed == "cut" and not any(label == "cut" and text for label, text in session.handover):
            add("cut-reason-none", session.path)
        for heading in session.headings:
            if heading.lower() not in SESSION_HEADINGS:
                add("heading-unknown", session.path, heading=heading)
        if session.is_open and sessions.get(session.id) is session:
            home = homes.get(session.id)
            mine = updated.get(session.id, [])
            if home is not None:
                open_by_home.setdefault(home, []).append(session)
            if home is not None and not any(i.id in decided for i in mine):
                above = [_finished_above(index[home], index, True, session.id, decided)]
            else:                    # no single branch, or a decision of the goal: look above each item it updated
                above = [_finished_above(i, index, False, session.id, decided) for i in mine]
            under = [a for a in above if a is not None]
            if len(under) * 2 > len(above):
                add("session-under-closed", session.path, parent=under[0].id)
    for home, group in open_by_home.items():
        if not index[home].pick:         # 2 working places hold 2 sets of files: told when they share a place or an item
            for n, session in enumerate(group[1:], start=1):
                mine = {i.id for i in updated.get(session.id, [])}
                other = next((o for o in group[:n] if o.worktree == session.worktree
                              or mine & {i.id for i in updated.get(o.id, [])}), None)
                if other is not None:
                    add("sessions-parallel", session.path, home=home, other=other.id)
            continue
        first: dict[str, str] = {}       # the alternatives of a choice are tried side by side: only 1 tried twice is told
        for session in group:
            mine = _alternatives(home, updated.get(session.id, []), index)
            other = next((first[a] for a in mine if a in first), None)
            if other is not None:
                add("sessions-parallel", session.path, home=home, other=other)
            for a in mine:
                first.setdefault(a, session.id)

    order = {"error": 0, "warning": 1}
    found.sort(key=lambda f: (order[f.level], f.path, f.code))
    return found
