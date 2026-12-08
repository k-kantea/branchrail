"""The diagram of the branches: its data, and `build`, which puts the data into 1 HTML file.

    records --> build --> <records folder>/_out/map.html --> a browser

What the records decide is decided here, with the code that `now` uses: the
branch a session belongs to, the items that are ready, the sessions without an
update, the lists above the diagram. So the diagram and `now` give the same
numbers. What only a screen can decide (sizes, places, the paths of the
arrows) is decided in the browser, by the page in assets/map.html.

`now` and every command that writes records make the diagram again as their
last step, from the records they have read already. So the diagram is always
that of the records as they are. `now` and `close` say where it is in 1 line;
the other commands say nothing about it. A diagram that cannot be made does not
stop a command: 1 line says why.

Beside the page, `build` writes 1 line in BUILT_NAME: the stamp of the diagram
that is there now. A page that is open in a browser reads that file again and
again, and so knows that a new diagram was made.

`build` draws whatever the records hold. A mistake in them does not stop it:
the mistake is in the data as a finding. The data is a tree that a page can
walk without looking back: every parent, every item that must come first and
every branch of a session is in the data, and no item is above itself.

The texts of the records go into the page as data, never as HTML. So do the texts
of the md artifacts of alternatives, which the page shows side by side: only
those of TEXT_LIMIT characters or fewer, and of 1 alternative only TEXTS_LIMIT
characters together, so that the page stays small. Of the others the page has
the number of their characters, and says why it shows only their names.
"""
from __future__ import annotations

import hashlib
import json
import webbrowser
from datetime import datetime, timedelta
from pathlib import Path

from . import checks, comparison, goals, outside, reading, records, store
from .messages import DRIFT_LABEL, MAP, computer_lang, finding_text, say
from .records import CARRY, DEFAULT_STEPS, Item, Project

OPEN = webbrowser.open               # `build --open`: shows a file in the browser of this computer

TEMPLATE = Path(__file__).resolve().parents[2] / "assets" / "map.html"
SLOT = '<script type="application/json" id="branchrail-data"></script>'     # in the template: where the data goes
OUT_NAME = "map.html"
BUILT_NAME = "map.built.js"          # beside the page: the stamp of the diagram that is there now, as 1 line of script
BUILT_LINE = 'window.branchrailBuilt&&window.branchrailBuilt("{stamp}");\n'
STEPS_DIR = Path(__file__).resolve().parents[2] / "steps"       # how to work in each step, as it comes with the skill
RECENT_DAYS = 7                      # a decision of the last 7 days is in the list "recent decisions"
TEXT_LIMIT = 4000                    # characters: an md of an alternative up to this goes into the page whole
TEXTS_LIMIT = 12000                  # characters: the md files of 1 alternative (with the items below it) that go into the page, together
COUNTED_LIMIT = 1_000_000            # bytes: a longer md is not read to count its characters
DEFAULT_DOCS = ("CLAUDE.md", "AGENTS.md", "README.md")
# In the page these would end the data, or start HTML inside it. Written as \uXXXX they are the same text to JSON.
UNSAFE = ("<", ">", "&", chr(0x2028), chr(0x2029))


def _parents(view: reading.View) -> dict[str, str | None]:
    """The parent of each item, as the diagram draws it. None is the goal.

    An item whose parent is not in the records hangs under the goal. So does an
    item that is above itself: following its parents comes back to it.
    """
    out: dict[str, str | None] = {}
    for item in view.index.values():
        chain = checks._ancestors(item, view.index)
        above_itself = chain[-1].parent == item.id
        out[item.id] = item.parent if item.parent in view.index and not above_itself else None
    return out


def _homes(view: reading.View, parents: dict[str, str | None], kids: dict[str | None, list[str]]) -> dict:
    """The branch each session is drawn in: the one `now` gives, or the nearest item above it that has children here."""
    out = {}
    for session in view.sessions:
        home = view.home[session.id]
        while home is not None and not kids.get(home):
            home = parents.get(home)
        out[session.id] = home
    return out


def _frames(view: reading.View, parents: dict[str, str | None], kids: dict[str | None, list[str]],
            homes: set[str | None]) -> set[str]:
    """The items drawn as a frame; an item with children that is not one is drawn as 1 box with its children as rows.

    A step is a frame. Of the items with children, these are frames: one directly under
    a step or the goal, one with grandchildren, and one that a session is in.
    """
    frames = set()
    for item_id, parent in parents.items():
        step = parent is None and bool(view.index[item_id].step)
        under_step = parent is None or (parents[parent] is None and bool(view.index[parent].step))
        grandchildren = any(kids.get(kid) for kid in kids.get(item_id, []))
        if step or (kids.get(item_id) and (under_step or grandchildren or item_id in homes)):
            frames.add(item_id)
    return frames


def _compared(view: reading.View, parents: dict[str, str | None]) -> set[str]:
    """The items whose artifacts are in the columns of alternatives: every item below an item whose children are alternatives."""
    picks = {item.id for item in view.index.values() if item.pick in records.PICK_VALUES}
    out = set()
    for item_id in parents:
        above = parents[item_id]
        while above is not None:
            if above in picks:
                out.add(item_id)
                break
            above = parents[above]
    return out


def _pages(view: reading.View, good: list[tuple[Item, dict, str]]) -> dict[str, bool]:
    """The items that have a comparison page, and of each whether it waits for a decision on the question of its page."""
    return {item.id: comparison.waits_on(item, data) for item, data, _ in good if view.index.get(item.id) is item}


def _item(view: reading.View, item: Item, parent: str | None, frame: bool, compared: bool, asks: bool | None = None,
          sort: str = "") -> dict:
    """1 item. `id`, `parent`, `title` and `status` are always there; the other fields only when they say something.

    `compared`: its artifacts are in a column of alternatives, so its short md files go into the page whole.
    `asks`: it has a comparison page (not None), and whether it waits for a decision on the question of that page.
    `sort`: after the last change of a condition or of the goal, how the branch was sorted (goals.KINDS), or `wait`.
    """
    out: dict = {"id": item.id, "parent": parent, "title": item.title, "status": item.status}
    artifacts = _artifacts(view.p, item.id)
    last = next((h for h in reversed(item.history) if h.word == item.status), None)     # the line that set the status
    memo = [*(last.memo if last else []), "", ""]
    more = {
        "step": item.step if parent is None else "",
        "guide": _guide(view, item.step) if parent is None and item.step else None,
        "purpose": item.purpose if item.readable else "",       # without its top fields, line 1 is not the purpose
        "next": item.next,
        "after": [t for t in dict.fromkeys(item.after) if t in view.index and t != item.id],
        "pick": item.pick in records.PICK_VALUES,
        "frame": frame,
        "ready": view.ready(item),
        "carried": view.carried(item),
        "question": memo[0] if item.status == "ask" else "",
        "recommendation": memo[1] if item.status == "ask" else "",
        "reason": view.say("show-bar").join(m for m in memo if m) if item.status in ("dropped", "hold") else "",
        "evidence": [{"label": e.label, "source": e.source, "text": e.text} for e in item.evidence],
        "history": [{"time": h.time, "session": h.session, "word": h.word, **({"memo": h.memo} if h.has_memo else {})}
                    for h in item.history],
        "artifacts": artifacts,
        **(dict(zip(("texts", "long"), _texts(view.p, artifacts))) if compared else {}),
        "page": f"{item.id}/{comparison.PAGE_NAME}" if asks is not None else "",      # a place like those of the artifacts
        "page_asks": bool(asks),
        "sort": sort,
    }
    out.update({name: value for name, value in more.items() if value})
    return out


def _guide(view: reading.View, step: str) -> dict | None:
    """How to work in a step, whole: the md of the project, or the one that comes with the skill. `now` prints from the same file.

    The place of the md of the skill is given from the folder of the skill: the page may be handed to
    others, and the whole place has the name of the folder of the user.
    """
    own = view.p.step_docs.get(step)
    if own:
        path, place = view.p.root / own[0], own[0]
    elif step in DEFAULT_STEPS:
        name = f"{DEFAULT_STEPS.index(step) + 1}-{step}{'.ja' if view.lang == 'ja' else ''}.md"
        path, place = STEPS_DIR / name, f"steps/{name}"
    else:
        return None
    try:
        return {"file": place, "text": records.read_text(path)}
    except OSError:
        return None


def _decisions(view: reading.View) -> list[dict]:
    """The decisions of the last RECENT_DAYS days, the newest first. 2 of the same minute are in the order of their items.

    A decision is the line of a history that comes after a question (`ask`): `decide` and `pick` write it.
    The list is there so that the user sees a decision that the user did not make.
    """
    since = view.today - timedelta(days=RECENT_DAYS)
    out = []
    for item in sorted(view.index.values(), key=lambda i: records.natural_key(i.id)):
        asked = None
        for line in item.history:
            if line.word == CARRY:
                continue
            if asked is not None and line.word != "ask" and since <= line.at <= view.today:
                one = {"id": item.id, "time": line.time, "session": line.session, "word": line.word,
                       "text": next((m for m in line.memo if m), ""), "question": next((m for m in asked.memo if m), "")}
                out.append({name: value for name, value in one.items() if value})
            asked = line if line.word == "ask" else None
    return sorted(out, key=lambda d: datetime.fromisoformat(d["time"]), reverse=True)


def _artifacts(project: Project, item_id: str) -> list[str]:
    """The artifact files of an item, as places from the artifacts folder (`<the folder of the item>/<file>`)."""
    out = []
    for name in project.artifact_dirs:
        if records.nfc(name) != item_id:
            continue
        folder = project.records_dir / records.ARTIFACTS_DIR / name
        try:
            out += [f"{name}/{path.relative_to(folder).as_posix()}" for path in sorted(folder.rglob("*"))
                    if path.is_file()]
        except OSError:
            pass
    return out


def _texts(project: Project, places: list[str]) -> tuple[dict[str, str], dict[str, list]]:
    """The md files among the artifacts at `places`, with their texts: those of TEXT_LIMIT characters or fewer.
    And the longer ones: [their number of characters, "long"]. The number is 0 for one of more than COUNTED_LIMIT bytes.

    A longer one, and one that is not UTF-8, is shown by its name only, like a file of any other kind.
    So is one behind a link that leads out of the project: the page may be handed to others, as in `_docs`.
    """
    out, long = {}, {}
    homes = (project.root, project.records_dir.resolve())      # the records folder may itself be a link
    for place in places:
        if not place.lower().endswith(".md"):
            continue
        path = project.records_dir / records.ARTIFACTS_DIR / place
        try:
            real = path.resolve()                            # where the file is, after every link on the way to it
            if not any(real.is_relative_to(home) for home in homes):
                continue
            size = path.stat().st_size
            if size > COUNTED_LIMIT:
                long[place] = [0, "long"]
                continue
            text = records.read_text(path, errors="strict")
        except (OSError, UnicodeDecodeError):
            continue
        if len(text) <= TEXT_LIMIT:
            out[place] = text
        else:
            long[place] = [len(text), "long"]
    return out, long


def _together(items: list[dict], kids: dict[str | None, list[str]]) -> None:
    """Of each alternative, the md texts of it and of the items below it go into the page while they are TEXTS_LIMIT characters
    together, in the order of the items and of their files. The others are [their number of characters, "over"]."""
    by_id = {i["id"]: i for i in items}
    for pick in (i for i in items if i.get("pick")):
        for alternative in kids.get(pick["id"], []):
            below, todo, used = [], [alternative], 0
            while todo:
                one = todo.pop(0)
                below.append(one)
                todo = kids.get(one, []) + todo
            for item in sorted((by_id[i] for i in below), key=lambda i: records.natural_key(i["id"])):
                for place, text in list(item.get("texts", {}).items()):
                    if used + len(text) > TEXTS_LIMIT:
                        item.setdefault("long", {})[place] = [len(text), "over"]
                        del item["texts"][place]
                    else:
                        used += len(text)
                if "texts" in item and not item["texts"]:
                    del item["texts"]


def _sessions(view: reading.View, homes: dict) -> list[dict]:
    """The sessions in the order they started. 2 sessions that started in the same minute are in the order of their IDs."""
    updated: dict[str, list[str]] = {}
    carried: dict[str, list[str]] = {}
    parent_of = {i.id: i.parent for i in view.index.values()}
    decided = goals.decisions(view.p)
    for item in view.index.values():
        for line in item.history:
            # the work was on the item below, or the line was written when the branches were sorted after the goal changed
            if records.begun_below(item, line, parent_of) or goals.by_sorting(line, decided):
                continue
            into = carried if line.word == CARRY else updated
            if item.id not in into.setdefault(line.session, []):
                into[line.session].append(item.id)
    out, seen = [], set()
    for s in sorted(view.sessions, key=lambda s: (s.started_at is None, s.started_at.timestamp() if s.started_at else 0,
                                                  records.natural_key(s.id))):
        if s.id in seen:
            continue
        seen.add(s.id)
        idle = view.idle_days(s) if s.is_open else 0
        one: dict = {"id": s.id, "title": s.title, "started": s.started, "home": homes[s.id], "open": s.is_open}
        more = {
            "purpose": s.purpose,
            "ended": s.ended,
            "closed": s.closed,
            "cut": next((text for label, text in s.handover if label == "cut"), ""),
            "worktree": s.worktree,
            "branch": s.branch,
            "idle": idle,
            "stall": s.is_open and idle >= view.p.config.stall_days,
            "updated": updated.get(s.id, []),
            "carried": carried.get(s.id, []),
            # what it handed over as it closed: what to do next and what was found. Why it was cut short is in `cut`
            "handover": [[label or "", text] for label, text in s.handover if label != "cut"],
        }
        one.update({name: value for name, value in more.items() if value})
        out.append(one)
    return out


def _sorts(view: reading.View) -> dict[str, str]:
    """How each branch was sorted after the last change of a condition or of the goal; `wait`: not sorted yet."""
    change = goals.to_sort(view.p)
    if change is None:
        return {}
    return {**{b.id: "wait" for b in goals.waiting(view.p, change, view.index)}, **change.sorted}


def _goal_history(view: reading.View) -> list[dict]:
    """Each change of the goal, the oldest first: the goal before and after, why, and the branches that it held or dropped
    (with their reasons). The page shows the last one in the box of the goal, and all of them beside goal.md."""
    out = []
    for change in goals.changes(view.p):
        away = goals.sorted_away(view.p, change)
        one = {"time": change.line.time, "session": change.line.session, "word": change.size, "goal": change.goal,
               "before": change.before, "why": change.why, "from": change.source or "", "item": change.item or "",
               "sorted": {kind: [i for i, k in change.sorted.items() if k == kind] for kind in goals.KINDS
                          if kind in change.sorted.values()},
               "away": [{"id": i.id, "word": line.word, "reason": line.memo[0]} for i, line in away
                        if i.id in change.sorted],
               "under": [i.id for i, _ in away if i.id not in change.sorted]}
        out.append({name: value for name, value in one.items() if value or name in ("time", "word", "goal")})
    return out


def _findings(view: reading.View, extra: list[checks.Finding]) -> list[dict]:
    """What `check` finds, and the differences from git. `id` is the item or session a finding is about, when it is about one."""
    about = {record.path: record.id for record in (*view.p.items, *view.sessions)}
    out = []
    for f in (*view.found, *extra):
        one = {"level": f.level, "code": f.code, "path": f.path, "text": finding_text(f.code, f.args, view.lang)}
        if f.path in about:
            one["id"] = about[f.path]
        if f.code in DRIFT_LABEL[view.lang]:
            one["git"] = True
        out.append(one)
    return out


def _docs(project: Project) -> list[dict]:
    """The goal, and the documents that say how the project is run: the ones in the settings, or the usual 3.

    Only files inside the project are read: their text goes into the page, and the page may be handed to others.
    """
    names = [project.rel(project.records_dir / "goal.md"), *(project.config.docs or DEFAULT_DOCS)]
    out = []
    for name in dict.fromkeys(names):
        path = project.root / name
        try:
            if path.is_file() and path.resolve().is_relative_to(project.root):
                out.append({"file": name, "text": records.read_text(path)})
        except OSError:
            pass
    return out


def data(view: reading.View, extra: list[checks.Finding], good: list[tuple[Item, dict, str]] | None = None) -> dict:
    """Everything the page needs, as 1 value that JSON can hold. `extra` are the findings from outside the records.

    `good`: the comparison pages as `comparison.made` gives them, when they are made already.
    """
    linked = _pages(view, comparison.made(view.p) if good is None else good)
    parents = _parents(view)
    kids: dict[str | None, list[str]] = {}
    for item_id, parent in parents.items():
        kids.setdefault(parent, []).append(item_id)
    homes = _homes(view, parents, kids)
    sessions = _sessions(view, homes)
    frames = _frames(view, parents, kids, set(homes.values()))
    compared = _compared(view, parents)
    sorts = _sorts(view)
    items = [_item(view, item, parents[item.id], item.id in frames, item.id in compared, linked.get(item.id),
                   sorts.get(item.id, ""))
             for item in sorted(view.index.values(), key=lambda i: records.natural_key(i.id))]
    _together(items, kids)
    findings = _findings(view, extra)
    errors = sum(f["level"] == "error" for f in findings)
    history = _goal_history(view)        # only when the goal has changed: the data of other records stays as it was
    return {
        **({"goal_history": history} if history else {}),
        "lang": view.lang,
        "built": view.today.isoformat(timespec="minutes"),
        "goal": view.p.goal or "",
        "items": items,
        "sessions": sessions,
        "top": {
            "ask": [i["id"] for i in items if i["status"] == "ask"],
            "running": [s["id"] for s in sessions if s["open"] and not s.get("stall")],
            "stalled": [s["id"] for s in sessions if s.get("stall")],
            "carried": [i["id"] for i in items if i.get("carried")],
            "ready": [i["id"] for i in items if i.get("ready")],
            "step": [i.id for i in view.current_steps()],     # the current steps, as `now` prints them
        },
        "check": {"errors": errors, "warnings": len(findings) - errors},
        "findings": findings,
        "decisions": _decisions(view),
        "recent_days": RECENT_DAYS,
        "text_limits": [TEXT_LIMIT, TEXTS_LIMIT],
        "docs": _docs(view.p),
        "labels": {"status": {status: view.label(status) for status in view.p.statuses},
                   "carry": view.say("show-carry"), "bar": view.say("show-bar"), "drift": DRIFT_LABEL[view.lang],
                   "ui": MAP[view.lang]},
    }


class NoSlot(Exception):
    """The template does not have exactly 1 place for the data."""


def page(template: str, content: dict) -> str:
    """The template with the data in its slot. The data cannot end its own element, whatever text the records hold."""
    if template.count(SLOT) != 1:
        raise NoSlot
    text = json.dumps(content, ensure_ascii=False, separators=(",", ":"))
    for char in UNSAFE:
        text = text.replace(char, f"\\u{ord(char):04x}")
    return template.replace(SLOT, SLOT[:-len("</script>")] + text + "</script>")


def stamp(template: str, content: dict) -> str:
    """A name for 1 diagram: the same for the same template and the same data, another as soon as either differs.

    The time the diagram was made is left out: an open page shows "a new map" only when what it shows has changed,
    not each minute. What depends on the day (days without a move, what is recent) is in the data and still counts.
    """
    held = json.dumps({key: value for key, value in content.items() if key != "built"},
                      ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256((template + held).encode("utf-8")).hexdigest()[:16]


class NotMade(Exception):
    """The diagram was not made. `key` names the text in messages.SAY that says why."""

    def __init__(self, key: str, **details):
        super().__init__(key)
        self.key, self.details = key, details


def waiting_pages(project: Project, good: list[tuple[Item, dict, str]]) -> list[tuple[Item, bool]]:
    """Each item that waits for a decision and has the data of a comparison page for its question,
    and whether the page is made from that data (False: the data has mistakes). `now` says the same in the line of the
    item (comparison.waiting_page), and `build` says it in 1 line for each."""
    made_ids = {item.id for item, _, _ in good}
    out = []
    for item in project.items:
        if not item.readable or item.status != "ask" or item.id not in project.artifact_dirs:
            continue
        state = comparison.waiting_page(project, item)
        if state == "page" and item.id in made_ids:
            out.append((item, True))
        elif state == "mistakes":
            out.append((item, False))
    return out


def write(view: reading.View, extra: list[checks.Finding]) -> tuple[Path, list[tuple[Item, bool]]]:
    """Make the diagram from records that are read already. Returns where it is, and the comparison pages of the
    items that wait for a decision, as `waiting_pages` gives them.

    The diagram is made outside the locks and written under the lock of the diagram (store.MAP_LOCK_NAME), which is
    held only while these files are written: a command that writes the records does not hold it up. When the records
    were written again after `view.mark` was taken, it is not written: the command that wrote them makes the diagram
    of them after its write.
    The page of an item whose data has mistakes before the decision says so, in the place of the comparison
    (comparison.held): what the comparison showed is no longer what the data says, and the data is
    mended before the user is shown a comparison.
    """
    try:
        template = records.read_text(TEMPLATE)
    except OSError:
        raise NotMade("build-no-template", path=TEMPLATE.as_posix()) from None
    good = comparison.made(view.p)           # once, for the links of the diagram and for the pages to write
    content = data(view, extra, good)
    content["stamp"] = stamp(template, content)
    try:
        made = page(template, content)
    except NoSlot:
        raise NotMade("build-no-slot", path=TEMPLATE.as_posix()) from None
    records_dir = view.p.records_dir
    out = records_dir / store.OUT_DIR / OUT_NAME
    # the comparison pages show the decision once there is one; a page whose data has mistakes says so instead
    pages = comparison.pages(view.p, good)
    waiting = waiting_pages(view.p, good)
    try:
        with store.Lock(records_dir, store.MAP_LOCK_NAME):
            if view.mark is not None and store.written_mark(records_dir) != view.mark:
                return out, []               # written again after these records were read: that command draws them
            for path, text in pages.items():
                store.write_text(records_dir, path, text)
            store.write_text(records_dir, out, made)
            # after the page: a page that reads the new stamp and loads the diagram again must find the new diagram
            store.write_text(records_dir, out.with_name(BUILT_NAME), BUILT_LINE.format(stamp=content["stamp"]))
    except store.NotWritable as error:
        raise NotMade("build-not-writable", path=str(error), error=error.reason) from None
    except store.Busy as busy:
        raise NotMade("build-busy", seconds=int(store.WAIT_SECONDS), path=str(busy)) from None
    except OSError as error:
        raise NotMade("build-not-written", path=view.p.place(out), error=f"{type(error).__name__}: {error}") from None
    return out, waiting


def line(view: reading.View, extra: list[checks.Finding], said: bool = True) -> str:
    """For `now`: make the diagram again, and say where it is in 1 line. When it cannot be made, the line says why.

    Without `said`, a diagram that was made gives no line.
    """
    try:
        made = say("build-done", view.lang, path=view.p.place(write(view, extra)[0]))
        return made if said else ""
    except NotMade as stop:
        return say("build-failed", view.lang, reason=say(stop.key, view.lang, **stop.details))
    except Exception as error:               # the diagram comes after the work of the command: it must not undo it
        return say("build-failed", view.lang, reason=f"{type(error).__name__}: {error}")


def unbuilt(view: reading.View, extra: list[checks.Finding]) -> str:
    """For `now` in the read-only mode: the diagram is not made again. The line says where it is, and when it was made."""
    out = view.p.records_dir / store.OUT_DIR / OUT_NAME
    try:
        made = datetime.fromtimestamp(out.stat().st_mtime).astimezone()
    except OSError:
        return say("build-read-only-none", view.lang)
    return say("build-read-only", view.lang, path=view.p.place(out), time=made.strftime("%Y-%m-%d %H:%M"))


def after(project: Project, found: list[checks.Finding], lang: str, at: str | None, said: bool = True,
          mark: str | None = None) -> str:
    """For `close`: the same line, for the records as the command wrote them. `at` is the time to take as now.

    `found` is what the command's own check found in those records: they are not checked again.
    `mark` is the mark of the last write when the command let the lock go.
    """
    try:
        today = (records.parse_time(at) if at else None) or datetime.now().astimezone()
        view = reading.View(project, lang, today)
        view.found = found
        view.mark = mark
        return line(view, outside.run(project), said)
    except Exception as error:
        return say("build-failed", lang, reason=f"{type(error).__name__}: {error}")


def quietly(project: Project, found: list[checks.Finding], lang: str, at: str | None,
            mark: str | None = None) -> str:
    """For the other commands that write records: the diagram is made again, and only one that was not made gives a line."""
    return after(project, found, lang, at, said=False, mark=mark)


def build(args) -> tuple[int, list[str], list[str]]:
    """Make the diagram again from the records, and say where it is in 1 line. The records are not changed.

    With `--open` the diagram is then shown in the browser of this computer. After the line of the diagram, 1 line
    for each item that waits for a decision with the data of a comparison page: where the page is, or that the data
    has mistakes.
    """
    lang = args.lang or computer_lang()
    try:
        view, _, above = reading._view(args)
    except reading.Stopped as stop:
        return 1, [], [str(stop)]
    if view is None:
        return 2, [], [say("stopped", lang, reason=say("no-records-init", lang)), *above]
    lang = view.lang
    try:
        out, waiting = write(view, outside.run(view.p))
    except NotMade as stop:
        return 1, [], [say("stopped", lang, reason=say(stop.key, lang, **stop.details))]
    told = [say("build-page", lang, id=item.id, path=comparison.page_place(view.p, item.id)) if made_page
            else say("build-page-mistakes", lang, id=item.id) for item, made_page in waiting]
    first = []
    if goals.to_sort(view.p) is not None:         # a session that started before the goal changed: the first line says so
        from .commands import session_here
        first = [line for line in [reading.told_line(view, session_here(view.p, view.p.here))] if line]
    if not getattr(args, "open", False):
        return 0, [*first, say("build-done", lang, path=view.p.place(out)), *told], []
    try:
        shown = bool(OPEN(out.as_uri()))
    except Exception:
        shown = False
    if shown:
        return 0, [*first, say("build-opened", lang, path=view.p.place(out)), *told], []
    return 0, [*first, say("build-done", lang, path=view.p.place(out)), say("build-not-opened", lang, path=out.as_posix()),
               *told], []
