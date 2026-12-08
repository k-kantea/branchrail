"""The text of record files: make a new file, change 1 field, add 1 line.

A change touches only the lines it is about. Everything else in a file stays as
it was written, so a file that a person edited by hand is not rearranged.
Files are written with LF line ends.
"""
from __future__ import annotations

import re

ITEM_FIELDS = ("id", "title", "parent", "status", "step", "pick", "after", "next", "next_by")
SESSION_FIELDS = ("id", "title", "started", "ended", "closed", "worktree", "branch")
SECTIONS = ("Evidence", "History", "Handover")      # the order they are written in

_HEADING2 = re.compile(r"^##\s+(.+?)\s*$")
_MD_HEADING = re.compile(r"^#{1,6}(\s|$)")
_NEEDS_QUOTES = re.compile(r"""^[\[\]{}>|*&!%@`"'#?,:-]|:\s|\s#|:$""")


def one_line(text: str | None) -> str:
    """Records are read line by line: a text that spans lines becomes 1 line."""
    return " ".join((text or "").split())


def no_bar(text: str) -> str:
    """`|` separates the parts of a line. Inside a part it is written as the wide bar."""
    return text.replace("|", "｜")


def is_heading(text: str) -> bool:
    return bool(_MD_HEADING.match(text))


def value(text: str) -> str:
    """A field value. Quotes are added only when the plain text would be read as something else."""
    text = one_line(text)
    quoted = len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'"
    if text and (quoted or _NEEDS_QUOTES.search(text)):
        return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return text


def link(item_id: str) -> str:
    return f'"[[{item_id}]]"' if item_id else ""


def links(ids: list[str]) -> str:
    return "[" + ", ".join(link(i) for i in ids) + "]"


def _field(name: str, text: str) -> str:
    return f"{name}: {text}" if text else f"{name}:"


def new_item(item_id: str, title: str, parent: str, *, after: list[str] = (), next_step: str = "",
             purpose: str = "", step: str = "", status: str = "todo", next_by: str | None = None) -> str:
    lines = ["---", _field("id", item_id), _field("title", value(title)), _field("parent", link(parent)),
             _field("status", status)]
    if step:
        lines.append(_field("step", step))
    lines += [_field("after", links(list(after))), _field("next", value(next_step))]
    if next_by:                          # `add` gives it only with a text of what to do next
        lines.append(_field("next_by", value(next_by)))
    lines.append("---")
    if one_line(purpose):
        lines.append(one_line(purpose))
    return "\n".join(lines) + "\n"


def new_session(session_id: str, title: str, started: str, worktree: str, branch: str, purpose: str = "") -> str:
    lines = ["---", _field("id", session_id), _field("title", value(title)), _field("started", started),
             "ended:", "closed:", _field("worktree", value(worktree)), _field("branch", value(branch)), "---"]
    if one_line(purpose):
        lines.append(one_line(purpose))
    return "\n".join(lines) + "\n"


def history_line(time: str, session: str, word: str, *memo: str) -> str:
    """`- time session word | memo | memo`. A `|` inside a memo is written as the wide bar."""
    parts = [f"- {time} {session} {word}", *(no_bar(one_line(m)) for m in memo)]
    while len(parts) > 1 and not parts[-1]:
        parts.pop()
    return " | ".join(parts)


def evidence_line(label: str, source: str, text: str) -> str:
    return f"- {no_bar(one_line(label))} | {no_bar(one_line(source))} | {one_line(text)}"


def _split(text: str) -> tuple[list[str], list[str]]:
    """The lines of the top fields (without the `---` lines) and the lines of the body."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("no top fields")
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        raise ValueError("no top fields")
    return lines[1:end], lines[end + 1:]


def _join(top: list[str], body: list[str]) -> str:
    while body and not body[-1].strip():
        body = body[:-1]
    return "\n".join(["---", *top, "---", *body]) + "\n"


def set_field(text: str, name: str, new: str | None, order: tuple[str, ...] = ITEM_FIELDS) -> str:
    """Write `name: new`. `None` takes the field out. A field that is not there yet goes to its usual place."""
    top, body = _split(text)
    at = next((i for i, line in enumerate(top) if re.match(rf"^{re.escape(name)}\s*:", line)), None)
    if new is None:
        if at is not None:
            del top[at]
    elif at is not None:
        top[at] = _field(name, new)
    else:                        # right after the nearest field that comes before it in the usual order
        earlier = order[:order.index(name)] if name in order else order
        after = max((i for i, line in enumerate(top) if line.split(":", 1)[0].strip() in earlier), default=-1)
        top.insert(after + 1, _field(name, new))
    return _join(top, body)


def set_next(text: str, next_step: str, by: str | None) -> str:
    """Write what to do next, and the session that wrote it (`next_by`). Without a session that
    is known, or without a text, `next_by` is taken out: `close` then goes by the text alone, as it did before."""
    next_step = value(next_step)
    text = set_field(text, "next", next_step)
    return set_field(text, "next_by", value(by) if by and next_step else None)


def set_purpose(text: str, purpose: str) -> str:
    """Line 1 of the body: what the item is for, or what the session is to finish."""
    top, body = _split(text)
    purpose = one_line(purpose)
    first_heading = next((i for i, line in enumerate(body) if _HEADING2.match(line)), len(body))
    at = next((i for i in range(first_heading) if body[i].strip() and not is_heading(body[i].strip())), None)
    if at is not None:
        if purpose:
            body[at] = purpose
        else:
            del body[at]
    elif purpose:
        body.insert(0, purpose)
        if len(body) > 1 and body[1].strip():
            body.insert(1, "")
    return _join(top, body)


def add_line(text: str, heading: str, line: str) -> str:
    """Add a line at the end of a `## heading` part. The part is made when it is not there."""
    top, body = _split(text)
    while body and not body[-1].strip():
        body.pop()
    found = [(i, _HEADING2.match(row).group(1).strip()) for i, row in enumerate(body) if _HEADING2.match(row)]
    start = next((i for i, name in found if name.lower() == heading.lower()), None)
    if start is not None:
        end = next((i for i, _ in found if i > start), len(body))
        while end > start + 1 and not body[end - 1].strip():
            end -= 1
        body.insert(end, line)
        return _join(top, body)
    later = [name.lower() for name in SECTIONS[SECTIONS.index(heading) + 1:]] if heading in SECTIONS else []
    before = next((i for i, name in found if name.lower() in later), None)
    if before is None:
        body += ["", f"## {heading}", line]
    else:
        body[before:before] = [f"## {heading}", line, ""]
    return _join(top, body)


def _numbered(body: list[str], heading: str):
    """Each row with its number among the lines of the `## heading` parts (0 for a row that is not one of them).
    The lines are counted as the records are read: from 1, over the parts of that heading in order, every line
    that is not empty and not a heading."""
    current, count = None, 0
    for row in body:
        found = _HEADING2.match(row)
        if found:
            current = found.group(1).strip().lower()
        elif current == heading.lower() and row.strip() and not _MD_HEADING.match(row.strip()):
            count += 1
            yield row, count
            continue
        yield row, 0


def count_lines(text: str, heading: str) -> int:
    """The number of lines of the `## heading` parts, counted as `show` numbers them."""
    return max((number for _, number in _numbered(_split(text)[1], heading)), default=0)


def drop_lines(text: str, heading: str, numbers: set[int]) -> str:
    """Take out lines of the `## heading` parts by their numbers, counted as `_numbered` counts them. A part left
    with no line goes, with its heading."""
    top, body = _split(text)
    kept = [row for row, number in _numbered(body, heading) if number not in numbers]
    out, at = [], 0
    while at < len(kept):
        found = _HEADING2.match(kept[at])
        if found and found.group(1).strip().lower() == heading.lower():
            end = at + 1
            while end < len(kept) and not _HEADING2.match(kept[end]) and not kept[end].strip():
                end += 1
            if end == len(kept) or _HEADING2.match(kept[end]):
                at = end
                continue
        out.append(kept[at])
        at += 1
    return _join(top, out)


def goal_sentence(text: str, goal: str) -> str:
    """goal.md with `goal` as its 1 sentence: the first line under the first heading (or the first line, without a
    heading), as the records read it. Without one, it goes right under the first heading."""
    lines = text.splitlines()
    filled = [i for i, line in enumerate(lines) if line.strip()]
    if filled and not lines[filled[0]].strip().startswith("#"):
        lines[filled[0]] = goal
    elif len(filled) > 1 and not lines[filled[1]].strip().startswith("#"):
        lines[filled[1]] = goal
    elif filled:
        lines[filled[0] + 1:filled[0] + 1] = ["", goal]
    else:
        lines = [goal]
    return "\n".join(lines).rstrip("\n") + "\n"


def goal_line(text: str, line: str) -> str:
    """goal.md with a line added at the end of its `## History`. The part is made at the end when it is not there."""
    lines = text.splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    heads = [i for i, row in enumerate(lines) if _HEADING2.match(row)]
    start = next((i for i in heads if _HEADING2.match(lines[i]).group(1).strip().lower() == "history"), None)
    if start is None:
        lines += ["", "## History", line]
    else:
        end = next((i for i in heads if i > start), len(lines))
        while end > start + 1 and not lines[end - 1].strip():
            end -= 1
        lines.insert(end, line)
    return "\n".join(lines) + "\n"


def replace_lines(text: str, heading: str, lines: list[str]) -> str:
    """Put `lines` in place of the lines of a `## heading` part. The part is made when it is not there."""
    top, body = _split(text)
    found = [(i, _HEADING2.match(row).group(1).strip()) for i, row in enumerate(body) if _HEADING2.match(row)]
    start = next((i for i, name in found if name.lower() == heading.lower()), None)
    if start is None:
        for line in lines:
            text = add_line(text, heading, line)
        return text
    end = next((i for i, _ in found if i > start), len(body))
    body[start + 1:end] = [*lines, *([""] if end < len(body) else [])]
    return _join(top, body)
