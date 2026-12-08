"""The comparison page: a page that puts alternatives side by side, for the user to decide.

The AI writes the data in `comparison.toml`, in the artifacts folder of the item that asks. The page is made from it as
`comparison.html` beside it, in the same form in every project: the request and the recommendation first, then the table
of the alternatives, the pictures with the name of each alternative above them, and the measured values with their
sources. `ask` checks the data and stops on a mistake. The page is made again with the diagram, so that it shows the
decision once there is one.
"""
from __future__ import annotations

import html
import os
import tomllib
from pathlib import Path
from urllib.parse import quote

from . import forms, messages
from .records import ARTIFACTS_DIR, Item, Project, nfc, read_text

DATA_NAME = "comparison.toml"
PAGE_NAME = "comparison.html"
CHOOSE = ("one", "some")
GRAY, BLUE, MARK = "#55555a", "#0b62c4", "#e0245e"
OTHERS = ("#8a4b00", "#2f6b3a", "#6b3fa0", "#9a2f5a")
WEB = ("http://", "https://")
SOUNDS = {".wav", ".mp3", ".ogg", ".oga", ".opus", ".m4a", ".aac", ".flac"}     # played on the page
VIDEOS = {".mp4", ".m4v", ".webm", ".ogv", ".mov"}
TAIL = "?#"            # what may follow the file in an address: a query or a fragment

# The fields of each table: (the fields that must be there, the fields that may be)
TOP = ({"question", "recommend", "choose", "option"},
       {"changes_if", "dropped", "term", "scene", "link", "value", "after", "unchecked"})
TABLES = {
    "option": ({"name", "change"}, {"title", "merit", "demerit", "now", "recommended", "item"}),
    "dropped": ({"name", "change", "why"}, set()),
    "term": ({"word", "meaning"}, set()),
    "scene": ({"title", "point"}, {"image"}),
    "image": ({"option", "file"}, {"note", "mark"}),
    "link": ({"text", "file"}, set()),
    "value": ({"what", "value", "source", "quote"}, set()),
}
ARRAYS = {"top": {"option", "dropped", "term", "scene", "link", "value"}, "scene": {"image"}}   # lists of tables
FLAGS = {"now", "recommended"}
LISTS = {"after", "unchecked"}


class Mistake:
    """1 mistake in the data: a code of messages._FINDINGS, with what fills it in."""

    def __init__(self, code: str, **args):
        self.code, self.args = code, args


def folder_of(project: Project, item_id: str) -> Path:
    return project.records_dir / ARTIFACTS_DIR / item_id


def has_data(project: Project, item_id: str) -> bool:
    return (folder_of(project, item_id) / DATA_NAME).is_file()


def page_place(project: Project, item_id: str) -> str:
    return project.place(folder_of(project, item_id) / PAGE_NAME)


def same_question(data: dict | None, question: str) -> bool:
    return isinstance(data, dict) and isinstance(data.get("question"), str) and \
        forms.one_line(data["question"]) == forms.one_line(question)


def _asked(item: Item, data: dict) -> int | None:
    """Where the question of the page is in the history: the last `ask` line with the same question as the data.

    A page belongs to its question: the item may be asked other questions later."""
    return max((n for n, h in enumerate(item.history) if h.word == "ask" and h.memo and same_question(data, h.memo[0])),
               default=None)


def decision(item: Item, data: dict) -> tuple[str, str] | None:
    """The time and the words of the decision on the question of the page, when it has one."""
    lines = item.history
    asked = _asked(item, data)
    if asked is None:
        return None
    after = next((h for h in lines[asked + 1:] if h.word != "carry" and h.has_memo), None)
    return (after.time, after.memo[0]) if after is not None else None


def asked_at(item: Item, data: dict) -> str:
    asked = _asked(item, data)
    return item.history[asked].time if asked is not None else ""


def waits_on(item: Item, data: dict | None) -> bool:
    """The item waits for a decision on the question of the page."""
    last = next((h for h in reversed(item.history) if h.word == "ask"), None)
    return item.status == "ask" and last is not None and bool(last.memo) and same_question(data, last.memo[0])


def waiting_page(project: Project, item: Item) -> str:
    """What `now` says of the comparison page of an item that waits for a decision: "page" when the item waits on the
    question of its page, "mistakes" when its data cannot be read or has mistakes, so that no page is made from it
    (the sources are looked up, as `made` and `check` do while the item waits), and "" when there
    is no data for the question."""
    if not has_data(project, item.id):
        return ""
    data, found = read(project, item)
    if data is None:
        return "mistakes"
    if not waits_on(item, data):
        return ""
    return "mistakes" if found else "page"


# ---------------------------------------------------------------- reading the data and finding its mistakes

def read(project: Project, item: Item, sources: bool = True) -> tuple[dict | None, list[Mistake]]:
    """The data of the page of `item`, and its mistakes. Without `sources`, the values are not looked up in their sources:
    after the decision, a source may have changed, and the page keeps what was measured when the user was asked."""
    path = folder_of(project, item.id) / DATA_NAME
    try:
        data = tomllib.loads(read_text(path, errors="strict"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        return None, [Mistake("comparison-unreadable", detail=f"{type(error).__name__}: {error}")]
    return data, mistakes(project, item, data, sources)


def _text(value) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _fields(found: list[Mistake], table: dict, kind: str, where: str) -> bool:
    """The fields of 1 table: those that must be there are text, flags are true or false, no other field is there."""
    must, may = TABLES[kind] if kind in TABLES else TOP
    ok = True
    for name in sorted(must | may):
        if name not in table:
            if name in must:
                found.append(Mistake("comparison-field", field=where + name))
                ok = False
            continue
        value = table[name]
        if name in FLAGS:
            good = isinstance(value, bool)
        elif name in LISTS:
            good = isinstance(value, list) and all(_text(v) for v in value)
        elif name in ARRAYS.get(kind, ()):
            good = isinstance(value, list) and all(isinstance(v, dict) for v in value)
        elif name == "mark":
            good = True                       # looked at with the picture
        else:
            good = _text(value)
        if not good:
            found.append(Mistake("comparison-field", field=where + name))
            ok = False
    for name in sorted(set(table) - must - may):
        found.append(Mistake("comparison-key", field=where + name))
    return ok


def _inside(project: Project, path: Path) -> bool:
    """A file of the project or of the records: the page may be handed to others."""
    real = path.resolve()
    return any(real.is_relative_to(home) for home in (project.root.resolve(), project.records_dir.resolve()))


def split(folder: Path, file: str) -> tuple[str, str]:
    """The file of a picture or a link, and the end of its address after it: a prototype may need a query
    (`index.html?tab=2&size=s`), a video a fragment (`clip.mp4#t=5`). A file whose whole name is there is taken
    whole, with the `#` in its name."""
    cut = min((file.find(c) for c in TAIL if c in file), default=-1)
    if cut <= 0 or (folder / file).exists():
        return file, ""
    return file[:cut], file[cut:]


def kind_of(file: str) -> str:
    """"sound", "video" or "picture": how the page shows the file of a scene."""
    suffix = Path(file).suffix.lower()
    return "sound" if suffix in SOUNDS else "video" if suffix in VIDEOS else "picture"


def mistakes(project: Project, item: Item, data: dict, sources: bool = True) -> list[Mistake]:
    found: list[Mistake] = []
    if not _fields(found, data, "top", ""):
        if not isinstance(data.get("option"), list):
            return found
    if "choose" in data and data["choose"] not in CHOOSE:
        found.append(Mistake("comparison-choose", value=str(data["choose"])))
    folder = folder_of(project, item.id)
    options = [o for o in data.get("option", []) if isinstance(o, dict)]
    for n, option in enumerate(options, 1):
        if _fields(found, option, "option", f"option {n}: ") and not option.get("now"):
            for name in ("title", "merit", "demerit"):
                if name not in option:
                    found.append(Mistake("comparison-field", field=f"option {n}: {name}"))
        if "item" in option and _text(option["item"]) and not any(i.id == nfc(option["item"]) for i in project.items):
            found.append(Mistake("comparison-item", id=option["item"]))
    names = [o.get("name") for o in options]
    if len([o for o in options if not o.get("now")]) < 2:
        found.append(Mistake("comparison-options"))
    for name in dict.fromkeys(n for n in names if names.count(n) > 1 and _text(n)):
        found.append(Mistake("comparison-name", name=name))
    picked = [o for o in options if o.get("recommended")]
    if not picked or (data.get("choose") == "one" and len(picked) > 1):
        found.append(Mistake("comparison-recommended", count=len(picked)))
    if sum(1 for o in options if o.get("now")) > 1 or any(o.get("now") and o.get("recommended") for o in options):
        found.append(Mistake("comparison-now"))
    for kind in ("dropped", "term", "link", "value"):
        for n, table in enumerate(t for t in data.get(kind, []) if isinstance(t, dict)):
            _fields(found, table, kind, f"{kind} {n + 1}: ")
    for n, scene in enumerate((s for s in data.get("scene", []) if isinstance(s, dict)), 1):
        if not _fields(found, scene, "scene", f"scene {n}: "):
            continue
        for m, image in enumerate((i for i in scene.get("image", []) if isinstance(i, dict)), 1):
            if not _fields(found, image, "image", f"scene {n} image {m}: "):
                continue
            if image["option"] not in names:
                found.append(Mistake("comparison-image-option", option=image["option"]))
            name = split(folder, image["file"])[0]
            path = folder / name
            if not path.is_file() or not _inside(project, path):
                found.append(Mistake("comparison-file", file=name))
            mark = image.get("mark")
            if mark is not None and kind_of(name) == "sound":
                found.append(Mistake("comparison-mark-sound", mark=str(mark), file=name))
            elif mark is not None:
                numbers = isinstance(mark, list) and len(mark) == 4 and all(
                    isinstance(v, (int, float)) and not isinstance(v, bool) for v in mark)
                if not (numbers and mark[0] >= 0 and mark[1] >= 0 and mark[2] > 0 and mark[3] > 0
                        and mark[0] + mark[2] <= 100 and mark[1] + mark[3] <= 100):
                    found.append(Mistake("comparison-mark", mark=str(mark)))
    for link in (t for t in data.get("link", []) if isinstance(t, dict) and _text(t.get("file"))):
        if link["file"].startswith(WEB):
            continue
        name = split(folder, link["file"])[0]
        path = folder / name
        if not path.exists() or not _inside(project, path):
            found.append(Mistake("comparison-file", file=name))
    if sources:
        for value in (t for t in data.get("value", []) if isinstance(t, dict)):
            if not (_text(value.get("source")) and _text(value.get("quote"))):
                continue
            source = project.find_source(value["source"])
            if source is None or not project.source_allowed(source):
                found.append(Mistake("comparison-source", source=value["source"]))
                continue
            try:
                text = read_text(source)
            except OSError:
                found.append(Mistake("comparison-source", source=value["source"]))
                continue
            if forms.one_line(value["quote"]) not in forms.one_line(text):
                found.append(Mistake("comparison-quote", quote=value["quote"], source=value["source"]))
    return found


# ---------------------------------------------------------------- the page

STYLE = """:root{--ink:#1d1d1f;--sub:#616166;--line:#d2d2d7;--soft:#f5f5f7;--blue:%s;--mark:%s}
body{font-family:system-ui,"Yu Gothic UI","Hiragino Sans",sans-serif;line-height:1.75;color:var(--ink);background:#fff;max-width:1240px;margin:0 auto;padding:24px 16px 80px;overflow-wrap:anywhere}
h1{font-size:24px;margin:0 0 4px}h2{font-size:20px;margin:40px 0 8px;padding-top:12px;border-top:1px solid var(--line)}h3{font-size:17px;margin:26px 0 4px}
p,li{font-size:15px}.meta{color:var(--sub);font-size:13px;margin:0}
table{border-collapse:collapse;margin:10px 0 14px;font-size:14px;width:100%%}th,td{border:1px solid var(--line);padding:6px 10px;text-align:left;vertical-align:top}
th{background:var(--soft);font-weight:600}table.cmp td:last-child,table.cmp th:last-child{white-space:nowrap}table.cmp td:first-child{min-width:7em}
tr.rec td{background:#eef5ff}tr.rec td:last-child{color:var(--blue);font-weight:700}tr.now td{color:var(--sub)}small{color:var(--sub)}
.ask{background:#eef5ff;border:2px solid var(--blue);border-radius:10px;padding:12px 16px;margin:12px 0;font-size:16px}.ask>b{color:var(--blue)}
.if{margin-top:8px;font-size:14px}.if span{display:inline-block;border:1px solid var(--blue);color:var(--blue);border-radius:6px;padding:0 8px;margin-right:6px;font-size:13px}
.done{background:#eef7f0;border:2px solid #2f6b3a;border-radius:10px;padding:10px 16px;margin:12px 0;font-size:16px}.done b{color:#2f6b3a}
.look{margin:2px 0 8px}.look b{display:inline-block;background:var(--mark);color:#fff;border-radius:6px;padding:0 8px;margin-right:6px;font-size:13px}
.shots{display:grid;gap:12px;margin:8px 0 6px}.shots.n2{grid-template-columns:repeat(2,minmax(0,1fr))}.shots.n1{grid-template-columns:minmax(0,780px)}
figure{margin:0;border:3px solid var(--c);border-radius:10px;overflow:hidden;background:#fff}figure.rec{box-shadow:0 0 0 3px #b9d6fb}
.pic{position:relative;line-height:0}.pic img,.pic video,.pic audio{width:100%%;display:block}.pic video{background:#000}.pic.snd{padding:14px 10px}
.mark{position:absolute;border:3px solid var(--mark);border-radius:6px;box-shadow:0 0 0 2px #fff;pointer-events:none}
.cap{background:var(--c);color:#fff;padding:6px 10px;line-height:1.4}.cap b{font-size:18px;margin-right:8px}.cap span{font-size:13px}
.cap .badge{background:#fff;color:var(--c);border-radius:999px;padding:0 10px;font-weight:700;font-size:13px;margin-right:8px}
code{background:var(--soft);padding:1px 5px;border-radius:4px;font-size:13px}
@media(max-width:760px){.shots.n2{grid-template-columns:1fr}table.cmp{font-size:13px}th,td{padding:4px 6px}}
""" % (BLUE, MARK)


def _colors(options: list[dict]) -> dict[str, str]:
    out, n = {}, 0
    for o in options:
        if o.get("now"):
            out[o["name"]] = GRAY
        elif o.get("recommended"):
            out[o["name"]] = BLUE
        else:
            out[o["name"]] = OTHERS[n % len(OTHERS)]
            n += 1
    return out


def _row(*cells: str, head: bool = False, cls: str = "") -> str:
    tag = "th" if head else "td"
    return f'<tr class="{cls}">' + "".join(f"<{tag}>{c}</{tag}>" for c in cells) + "</tr>"


def _href(text: str) -> str:
    return html.escape(text if text.startswith(WEB) else quote(text), quote=True)


def _address(folder: Path, file: str) -> str:
    """The address of the file of a picture or a link, with the end of its address kept: its spaces and letters that
    are not ASCII are written with %, the rest is left as it was written."""
    if file.startswith(WEB):
        return _href(file)
    name, tail = split(folder, file)
    return html.escape(quote(name) + quote(tail, safe="?#&=+;:,/@!$'()*~%"), quote=True)


def page(project: Project, item: Item, data: dict, lang: str) -> str:
    """The page, from data without mistakes."""
    t = lambda key, **args: html.escape(messages.say(key, lang, **args))
    e = html.escape
    options = data["option"]
    by_name = {o["name"]: o for o in options}
    color = _colors(options)
    one = data["choose"] == "one"
    folder = folder_of(project, item.id)
    index = {i.id: i for i in project.items}
    parts: list[str] = []
    number = 0

    def heading(key: str) -> str:
        nonlocal number
        number += 1
        return f"<h2>{number}. {t(key)}</h2>"

    decided = decision(item, data)
    if decided:
        parts.append(f'<div class="done"><b>{t("page-decided", date=decided[0][:10])}</b> {e(decided[1])}</div>')
    parts.append(heading("page-ask"))
    parts.append(f'<div class="ask">{e(data["question"])}{t("page-one" if one else "page-some")}<br>'
                 f'<b>{t("page-recommend", text=data["recommend"])}</b>'
                 + (f'<div class="if"><span>{t("page-changes-if")}</span>{e(data["changes_if"])}</div>'
                    if data.get("changes_if") else "") + "</div>")
    if data.get("term"):
        parts.append("<table>" + _row(t("page-term"), t("page-meaning"), head=True)
                     + "".join(_row(e(x["word"]), e(x["meaning"])) for x in data["term"]) + "</table>")

    parts.append(heading("page-compare"))
    rows = [_row(t("page-option"), t("page-change"), t("page-merit"), t("page-demerit"), t("page-recommended"), head=True)]
    for o in options:
        about = ""
        if o.get("item") and nfc(o["item"]) in index:
            linked = index[nfc(o["item"])]
            about = "<br><small>" + e(f"{linked.id}・" if lang == "ja" else f"{linked.id}, ") + e(
                messages.status_label(linked.status, lang, project.config.status_labels)) + "</small>"
        name = f'<b>{e(o["name"])}</b>' + (f'<br>{e(o["title"])}' if o.get("title") else "") + about
        if o.get("now"):
            rows.append(_row(name, e(o["change"]), "—", "—", "—", cls="now"))
            continue
        mark = (t("page-rec-one") if o.get("recommended") else "") if one else t(
            "page-rec-in" if o.get("recommended") else "page-rec-out")
        rows.append(_row(name, e(o["change"]), e(o["merit"]), e(o["demerit"]), mark, cls="rec" if o.get("recommended") else ""))
    parts.append('<table class="cmp">' + "".join(rows) + "</table>")
    if data.get("dropped"):
        parts.append(f"<p>{t('page-dropped')}</p><table>"
                     + _row(t("page-option"), t("page-what"), t("page-why"), head=True)
                     + "".join(_row(e(x["name"]), e(x["change"]), e(x["why"])) for x in data["dropped"]) + "</table>")

    if data.get("scene"):
        parts.append(heading("page-screens"))
        played = any(kind_of(split(folder, i["file"])[0]) != "picture" for s in data["scene"] for i in s.get("image", []))
        parts.append(f"<p>{t('page-screens-note')}{t('page-screens-play') if played else ''}</p>")
        for n, scene in enumerate(data["scene"]):
            images = scene.get("image", [])
            letter = chr(65 + n) if n < 26 else str(n + 1)
            parts.append(f'<h3>{letter}. {e(scene["title"])}</h3><p class="look"><b>{t("page-point")}</b> {e(scene["point"])}</p>'
                         f'<div class="shots n{min(len(images), 2)}">' + "".join(
                             _figure(image, by_name[image["option"]], color[image["option"]], lang, folder) for image in images)
                         + "</div>")
    if data.get("link"):
        parts.append(heading("page-links"))
        parts.append("<ul>" + "".join(f'<li><a href="{_address(folder, x["file"])}" target="_blank" rel="noopener">'
                                       f'{e(x["text"])}</a></li>' for x in data["link"]) + "</ul>")
    if data.get("value"):
        parts.append(heading("page-values"))
        cells = []
        for v in data["value"]:
            source = project.find_source(v["source"])
            name = e(v["source"])
            if source is not None:
                name = f'<a href="{_href(Path(os.path.relpath(source, folder)).as_posix())}">{name}</a>'
            cells.append(_row(e(v["what"]), f'<b>{e(v["value"])}</b>', f'{name}<br><code>{e(v["quote"])}</code>'))
        parts.append("<table>" + _row(t("page-measured"), t("page-value"), t("page-source"), head=True) + "".join(cells) + "</table>")
        parts.append(f"<p>{t('page-values-note')}</p>")
    if data.get("after") or data.get("unchecked"):
        parts.append(heading("page-after-all"))
        for key in ("after", "unchecked"):
            if data.get(key):
                parts.append(f"<h3>{t('page-' + key)}</h3><ul>" + "".join(f"<li>{e(x)}</li>" for x in data[key]) + "</ul>")
    status = messages.status_label(item.status, lang, project.config.status_labels)
    when = asked_at(item, data)[:10]
    meta = (t("page-meta-decided", id=item.id, date=when) if decided else t("page-meta", id=item.id, status=status, date=when)
            if when else t("page-meta-new", id=item.id))
    return (f'<!doctype html>\n<html lang="{lang}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
            f"<title>{e(data['question'])}</title>\n<style>\n{STYLE}</style></head><body>\n"
            f'<h1>{e(data["question"])}</h1>\n<p class="meta">{meta}</p>\n' + "\n".join(parts) + "\n</body></html>\n")


def _figure(image: dict, option: dict, color: str, lang: str, folder: Path) -> str:
    e = html.escape
    src = _address(folder, image["file"])
    badge = f'<span class="badge">{e(messages.say("page-rec-one", lang))}</span>' if option.get("recommended") else ""
    label = option["name"] + (" " + option["title"] if option.get("title") and not option.get("now") else "")
    mark = image.get("mark")
    box = f'<i class="mark" style="left:{mark[0]}%;top:{mark[1]}%;width:{mark[2]}%;height:{mark[3]}%"></i>' if mark else ""
    kind = kind_of(split(folder, image["file"])[0])
    if kind == "sound":      # played where it is: a sound has no picture to open at full size
        shown = f'<div class="pic snd"><audio controls preload="metadata" src="{src}" aria-label="{e(label)}"></audio></div>'
    elif kind == "video":
        shown = (f'<div class="pic"><video controls preload="metadata" src="{src}" aria-label="{e(label)}"></video>'
                 f'{box}</div>')
    else:
        shown = (f'<a href="{src}" target="_blank" rel="noopener"><div class="pic"><img src="{src}" alt="{e(label)}" '
                 f'loading="lazy">{box}</div></a>')
    return (f'<figure class="{"rec" if option.get("recommended") else ""}" style="--c:{color}"><div class="cap"><b>{e(label)}</b>'
            f'{badge}<span>{e(image.get("note", ""))}</span></div>{shown}</figure>')


def made(project: Project) -> list[tuple[Item, dict, str]]:
    """Every item with data and without mistakes, with that data and the text of its page as it is to be.

    A page with mistakes in its data is not made: `ask` and `check` say what the mistakes are, and before the decision
    the page says so in the place of the comparison (`held`). The diagram leads to the pages of these
    items only."""
    out = []
    lang = project.config.lang
    for item in project.items:
        if not item.readable or item.id not in project.artifact_dirs or not has_data(project, item.id):
            continue
        data, found = read(project, item, sources=False)
        if data is None:
            continue
        if decision(item, data) is None:     # after the decision, a source may change: the page keeps its values
            found = mistakes(project, item, data)
        if found:
            continue
        try:
            text = page(project, item, data, lang)
        except Exception:                    # the diagram is made after the pages: a page must not stop it
            continue
        out.append((item, data, text))
    return out


def held(project: Project) -> list[tuple[Item, str]]:
    """Each item whose data has mistakes before the decision, with the text of the page that takes the
    place of its comparison page until the data is mended: that the comparison is not shown, the mistakes as `check`
    says them, and the words to tell the AI. The data of a question not asked yet counts too. After the decision, the
    page made then stays: it is the record of what the user was shown. Data that cannot be read is taken as before the
    decision while the item waits for one, or when no question has been asked on the item."""
    out = []
    lang = project.config.lang
    for item in project.items:
        if not item.readable or item.id not in project.artifact_dirs or not has_data(project, item.id):
            continue
        data, found = read(project, item, sources=False)
        if data is None:
            if item.status != "ask" and any(h.word == "ask" for h in item.history):
                continue
        elif decision(item, data) is not None:
            continue
        else:
            found = mistakes(project, item, data)
        if found:
            out.append((item, held_page(project, item, data, found, lang)))
    return out


def held_page(project: Project, item: Item, data: dict | None, found: list[Mistake], lang: str) -> str:
    t = lambda key, **args: html.escape(messages.say(key, lang, **args))
    question = data.get("question") if isinstance(data, dict) else None
    title = html.escape(question) if isinstance(question, str) and question.strip() else t("page-held-title", id=item.id)
    where = html.escape(project.place(folder_of(project, item.id) / DATA_NAME))
    rows = "".join(f"<li>{html.escape(messages.finding_text(m.code, m.args, lang))}</li>" for m in found)
    return (f'<!doctype html>\n<html lang="{lang}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
            f"<title>{title}</title>\n<style>\n{STYLE}</style></head><body>\n"
            f'<h1>{title}</h1>\n<p class="meta">{t("page-held-meta", id=item.id)}</p>\n'
            f'<div class="ask"><b>{t("page-held")}</b></div>\n'
            f'<h2>{t("page-held-mistakes", count=len(found))}</h2>\n<ul>{rows}</ul>\n<p><code>{where}</code></p>\n'
            f'<h2>{t("page-held-fix")}</h2>\n<p>{t("page-held-tell")}</p>\n</body></html>\n')


def pages(project: Project, good: list[tuple[Item, dict, str]] | None = None) -> dict[Path, str]:
    """The pages to write: of the pages of `made` (`good`, when they are made already) and of `held`, those whose text
    is not the one there."""
    out = {}
    for item, _, text in [*(made(project) if good is None else good), *((i, None, x) for i, x in held(project))]:
        path = folder_of(project, item.id) / PAGE_NAME
        try:
            if path.is_file() and read_text(path, errors="strict") == text:
                continue
        except (OSError, UnicodeDecodeError):
            pass
        out[path] = text
    return out
