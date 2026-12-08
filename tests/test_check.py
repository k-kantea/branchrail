"""Tests for `check`.

Positive controls: each deliberately broken copy of the demo project must be
found. Negative controls: the demo project as it is must have 0 errors.

    python -m unittest discover tests
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "plugins" / "branchrail" / "skills" / "branchrail" / "scripts"
DEMO = REPO / "examples" / "demo"
sys.path.insert(0, str(SCRIPTS))

from branchrail_lib import checks, messages, records  # noqa: E402

I = "branchrail/items/"
S = "branchrail/sessions/"
A = "branchrail/artifacts/"


def edit(rel: str, old: str, new: str):
    """Replace `old` with `new` once. Fails if `old` is not in the file."""
    def apply(root: Path) -> None:
        path = root / rel
        text = path.read_text(encoding="utf-8")
        assert old in text, f"{rel}: the text to break is not there: {old!r}"
        path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="\n")
    return apply


def write(rel: str, text: str):
    def apply(root: Path) -> None:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    return apply


def append_bytes(rel: str, data: bytes):
    """Add bytes at the end of a file, as an editor that saves in another encoding does."""
    def apply(root: Path) -> None:
        with open(root / rel, "ab") as handle:
            handle.write(data)
    return apply


def saved_as(rel: str, encoding: str):
    """Save a whole file again in another encoding, as an editor that is set to it does."""
    def apply(root: Path) -> None:
        path = root / rel
        path.write_bytes(path.read_text(encoding="utf-8").encode(encoding))
    return apply


def copy(rel: str, to: str):
    def apply(root: Path) -> None:
        shutil.copyfile(root / rel, root / to)
    return apply


def remove(rel: str):
    def apply(root: Path) -> None:
        (root / rel).unlink()
    return apply


def mkdir(rel: str):
    def apply(root: Path) -> None:
        (root / rel).mkdir(parents=True)
    return apply


def append_line(rel: str, text: str):
    """Add lines at the end of a text file."""
    def apply(root: Path) -> None:
        path = root / rel
        path.write_text(path.read_text(encoding="utf-8").rstrip("\n") + "\n" + text, encoding="utf-8", newline="\n")
    return apply


def both(*steps):
    def apply(root: Path) -> None:
        for step in steps:
            step(root)
    return apply


def source_by_full_path(root: Path) -> None:
    """Evidence that names a file outside the project by its full path."""
    target = root.parent / "outside_full.md"
    target.write_text("中央値 0.9 秒\n", encoding="utf-8")
    edit(I + "C1.md", C1_EVIDENCE, MADE_UP.format(source=target.as_posix()))(root)


def hold(rel: str):
    """Make a file impossible to read, the way a program that holds it open does."""
    def apply(root: Path) -> None:
        path = root / rel
        if os.name == "nt":
            import msvcrt
            handle = open(path, "rb+")
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, max(path.stat().st_size, 1))
            HELD.append(handle.close)
        else:
            mode = path.stat().st_mode
            path.chmod(0)
            HELD.append(lambda: path.chmod(mode))
    return apply


def release() -> None:
    while HELD:
        HELD.pop()()


def then(rel: str, line: str, added: str):
    """Add the history line `added` right after `line`."""
    return edit(rel, line, line + "\n" + added)


ITEM = "---\nid: {id}\ntitle: 足した項目\nparent: \"[[A]]\"\nstatus: todo\nafter: []\nnext:\n---\n"
SESSION = ("---\nid: {id}\ntitle: 足したセッション\nstarted: 2026-11-12T09:00+09:00\nended:\nclosed:\n---\n"
           "足したセッション。\n")
C1_HISTORY = "- 2026-11-08T10:40+09:00 速さ01 done"
C1_EVIDENCE = "- 中央 0.4 秒 | docs/bench.md | 中央値 0.4 秒"
A4_LAST = "- 2026-11-12T09:30+09:00 取込03 doing"
A4_2_LAST = "- 2026-11-12T09:35+09:00 取込03 doing"
A5_ASK = "200 件のうち 23 件あった"
B2_LAST = "- 2026-11-04T11:05+09:00 検索01 doing"
B2_2_LAST = "- 2026-11-10T09:40+09:00 検索05 doing"
D2_2_LAST = "- 2026-11-08T16:50+09:00 画面02 doing"
CHOICE = "---\nid: D6\ntitle: 足した選ぶ項目\nparent: \"[[D]]\"\nstatus: todo\npick: one\nafter: []\nnext:\n---\n"
OPTION = ("---\nid: {id}\ntitle: 足した案\nparent: \"[[D6]]\"\nstatus: doing\nafter: []\nnext:\n---\n\n"
          "## History\n- {time} {session} doing\n")
# a choice D6 with 2 alternatives, each tried by a session of its own (画面03 and 画面04)
TRIED_APART = (write(I + "D6.md", CHOICE),
               write(I + "D6-1.md", OPTION.format(id="D6-1", time="2026-11-12T10:00+09:00", session="画面03")),
               write(I + "D6-2.md", OPTION.format(id="D6-2", time="2026-11-12T10:10+09:00", session="画面04")),
               write(S + "画面03.md", SESSION.format(id="画面03")), write(S + "画面04.md", SESSION.format(id="画面04")))


def BESIDE_B1_2(worktree: str) -> tuple:
    """A session that works on B1-3, in the branch B1 where 検索04 works on B1-2 in the working
    place ../docsearch-word. Told when both are in the same working place; not when they are in 2 of them."""
    item = ("---\nid: B1-3\ntitle: 足した項目\nparent: \"[[B1]]\"\nstatus: doing\nafter: []\nnext:\n---\n\n"
            "## History\n- 2026-11-12T10:00+09:00 検索06 doing\n")
    session = SESSION.format(id="検索06").replace("closed:\n", f"closed:\nworktree: {worktree}\n")
    return write(I + "B1-3.md", item), write(S + "検索06.md", session)


B5_FIRST = "- 2026-11-06T17:40+09:00 検索02 carry"
GOAL = "branchrail/goal.md"
GOAL_NOW = "社内の文書を、言い換えても 1 秒で見つかる検索にする。"
GOAL_START = f"\n## History\n- 2026-10-26T10:30+09:00 - start | {GOAL_NOW}\n"      # the history that `goal` starts with
# a change of the goal as `goal` writes it, and the branches sorted after it: the reason of each starts with the decision
GOAL_NEW = "社内の文書から、質問への答えを、根拠の箇所つきで返す。"
GOAL_CHANGED = (GOAL_START + f"- 2026-11-13T09:04+09:00 取込03 change | {GOAL_NEW} | D5 で答えの文を求めた | [[D5]] | [[S1-3]]\n"
                "- 2026-11-13T09:20+09:00 取込03 sort | keep [[A]] | hold [[C]]\n")
DECISION = ("---\nid: S1-3\ntitle: 目的の変更（11-13）\nparent: \"[[S1]]\"\nstatus: todo\nafter: []\nnext:\n---\n" + GOAL_NEW
            + "\n\n## History\n- 2026-11-13T09:04+09:00 取込03 ask | 目的を変えるか | 推奨は変える\n"
              "- 2026-11-13T09:04+09:00 取込03 todo | 目的を変える\n")
A5_EVIDENCE = edit(I + "A5.md", "\n## History", "\n## Evidence\n- 古い版が 23 件 | "
                   "branchrail/artifacts/A5/古い版が上位に入った質問.md | 23 件\n\n## History")
MADE_UP = "- 中央 0.9 秒 | {source} | 中央値 0.9 秒"
B5_LAST = B5_FIRST                 # 検索02 wrote the last line of B5
FOUND_02 = "単語の一致だけで、上位 5 件に正解が入る割合は 71% だった"      # the `found` line of 検索02
CONFIG = "branchrail/config.toml"
HELD: list = []                    # files kept unreadable until the test ends
STARTED = "started: 2026-11-05T09:10+09:00"
REVIEW = 'lang = "ja"\n\n[status]\nreview = "確認中"\n'
CLOSED_SESSION = ("---\nid: {id}\ntitle: 足したセッション\nstarted: 2026-11-12T09:00+09:00\n"
                  "ended: 2026-11-12T09:00+09:00\nclosed: done\n---\n足したセッション。\n")
ENDED = "ended: 2026-11-06T17:40+09:00"

# the data of a comparison page for the question that A5 waits on (comparison.py): without a mistake
PAGE_DATA = "branchrail/artifacts/A5/comparison.toml"
A5_PAGE = ('question = "古い版の文書も検索に出すか"\nrecommend = "案 1。古い版が上位に入った質問が 23 件ある"\nchoose = "one"\n\n'
           '[[option]]\nname = "案 1"\ntitle = "外す"\nrecommended = true\nchange = "古い版を外す"\n'
           'merit = "古い版が上位に入らない"\ndemerit = "古い版を探せない"\n\n'
           '[[option]]\nname = "案 2"\ntitle = "残す"\nitem = "A5"\nchange = "古い版を残す"\nmerit = "古い版を探せる"\n'
           'demerit = "古い版が上位に入る"\n\n'
           '[[scene]]\ntitle = "古い版が上位に入った質問"\npoint = "上位の文書"\n\n'
           '[[scene.image]]\noption = "案 1"\nfile = "古い版が上位に入った質問.md"\nmark = [0, 0, 50, 50]\n\n'
           '[[value]]\nwhat = "古い版が上位に入った質問"\nvalue = "23 件"\n'
           'source = "branchrail/artifacts/A5/古い版が上位に入った質問.md"\nquote = "23 件"\n')


def page_data(old: str = "", new: str = ""):
    """The data of the comparison page of A5, with `old` changed to `new` (once)."""
    assert not old or A5_PAGE.count(old) == 1, old
    return write(PAGE_DATA, A5_PAGE.replace(old, new) if old else A5_PAGE)


# (name, code that must be found, file it must be reported on, how to break the demo)
BROKEN = [
    ("top fields not enclosed", "frontmatter-missing", I + "B3.md", edit(I + "B3.md", "---\n", "")),
    ("line that is not a field", "frontmatter-line", I + "B3.md",
     edit(I + "B3.md", "status: todo\n", "status: todo\nこの行は欄ではない\n")),
    ("same field twice", "field-duplicate", I + "B3.md",
     edit(I + "B3.md", "status: todo\n", "status: todo\nstatus: done\n")),
    ("item without title", "field-required", I + "B3.md", edit(I + "B3.md", "title: 2 つの結果を混ぜる\n", "")),
    ("session without started", "field-required", S + "検索02.md", edit(S + "検索02.md", STARTED + "\n", "")),
    ("ID differs from file name", "id-filename", I + "C1.md", edit(I + "C1.md", "id: C1\n", "id: C9\n")),
    ("same ID in 2 items", "id-duplicate", I + "C1x.md", copy(I + "C1.md", I + "C1x.md")),
    ("same ID in an item and a session", "id-duplicate", S + "A1.md", write(S + "A1.md", SESSION.format(id="A1"))),
    ("ID with a character that cannot be used", "id-chars", I + "A_9.md",
     write(I + "A_9.md", ITEM.format(id="A_9"))),
    ("ID that is a hyphen alone", "id-chars", S + "-.md", write(S + "-.md", SESSION.format(id="-"))),
    ("parent does not exist", "parent-missing", I + "B3.md",
     edit(I + "B3.md", 'parent: "[[B]]"', 'parent: "[[ZZ]]"')),
    ("parents form a loop", "parent-cycle", I + "A4.md",
     edit(I + "A4.md", 'parent: "[[A]]"', 'parent: "[[A4-1]]"')),
    ("after does not exist", "after-missing", I + "B3.md",
     edit(I + "B3.md", '"[[B2]]"]', '"[[ZZ]]"]')),
    ("after: an ID without brackets next to a link", "after-missing", I + "B3.md",
     edit(I + "B3.md", '"[[B2]]"]', '"ZZ"]')),
    ("after forms a loop", "after-cycle", I + "C1.md", edit(I + "C1.md", "after: []", 'after: ["[[C2]]"]')),
    ("an item waits for a stage of the next step, which waits for the step above the item", "after-waits-above",
     I + "E2.md", edit(I + "E2.md", "after: []", 'after: ["[[S4-1]]"]')),
    ("status that does not exist", "status-unknown", I + "B3.md",
     edit(I + "B3.md", "status: todo", "status: finished")),
    ("pick with a value that does not exist", "pick-value", I + "D2.md", edit(I + "D2.md", "pick: one", "pick: two")),
    ("pick in capital letters", "pick-value", I + "D2.md", edit(I + "D2.md", "pick: one", "pick: ONE")),
    ("item under the goal without step", "step-missing", I + "S2.md", edit(I + "S2.md", "step: design\n", "")),
    ("step on an item that has a parent", "step-misplaced", I + "A.md",
     edit(I + "A.md", "status: doing\n", "status: doing\nstep: build\n")),
    ("step without a step md", "step-unknown", I + "S2.md", edit(I + "S2.md", "step: design", "step: research")),
    ("step with an empty purpose", "step-purpose-empty", I + "S3.md",
     edit(I + "S3.md", "決めた探し方で、1 秒で返る検索を、動く形にする。\n", "")),
    ("history: impossible date", "history-line", I + "C1.md",
     edit(I + "C1.md", C1_HISTORY, "- 2026-13-45T10:40+09:00 速さ01 done")),
    ("history: date without a time", "history-line", I + "C1.md",
     edit(I + "C1.md", C1_HISTORY, "- 2026-11-08 速さ01 done")),
    ("history: time without the offset", "history-line", I + "C1.md",
     edit(I + "C1.md", C1_HISTORY, "- 2026-11-08T10:40 速さ01 done")),
    ("history: date and time split by a space", "history-line", I + "C1.md",
     edit(I + "C1.md", C1_HISTORY, "- 2026-11-08 10:40 速さ01 done")),
    # Python 3.14 reads 24:00 as the next day and 3.13 does not: the form must not depend on the version.
    ("history: 24:00", "history-line", I + "C1.md",
     edit(I + "C1.md", C1_HISTORY, "- 2026-11-08T24:00+09:00 速さ01 done")),
    ("history: unknown word", "history-line", I + "C1.md",
     edit(I + "C1.md", C1_HISTORY, "- 2026-11-08T10:40+09:00 速さ01 finished")),
    ("history: session left out", "history-line", I + "C1.md",
     edit(I + "C1.md", C1_HISTORY, "- 2026-11-08T10:40+09:00 done")),
    ("history: session does not exist", "history-session", I + "C1.md",
     edit(I + "C1.md", C1_HISTORY, "- 2026-11-08T10:40+09:00 速さ99 done")),
    ("history: a line earlier than the line before it", "history-order", I + "A4-2.md",
     edit(I + "A4-2.md", A4_2_LAST, "- 2026-11-07T09:00+09:00 取込03 doing")),
    # As text, 10:00+12:00 comes after 09:40+09:00. As a time, it is 2 hours 40 minutes earlier.
    ("history: earlier only when the offsets are read", "history-order", I + "A4.md",
     edit(I + "A4.md", A4_LAST, "- 2026-11-06T10:00+12:00 取込03 doing")),
    ("history: line 3 earlier than line 2 but later than line 1", "history-order", I + "A4.md",
     then(I + "A4.md", A4_LAST, "- 2026-11-10T09:00+09:00 取込03 doing")),
    ("history: an earlier line written outside a session", "history-order", I + "A4-2.md",
     edit(I + "A4-2.md", A4_2_LAST, "- 2026-11-07T09:00+09:00 - doing")),
    ("history: an earlier carry line", "history-order", I + "B5.md",
     edit(I + "B5.md", B5_LAST, "- 2026-11-03T18:00+09:00 検索02 carry")),
    ("evidence: 2 parts only", "evidence-line", I + "C1.md",
     edit(I + "C1.md", C1_EVIDENCE, "- 中央 0.4 秒 | docs/bench.md")),
    ("evidence: source file does not exist", "evidence-source", I + "C1.md",
     edit(I + "C1.md", C1_EVIDENCE, "- 中央 0.4 秒 | docs/none.md | 中央値 0.4 秒")),
    ("evidence: the source is the item file itself", "evidence-place", I + "C1.md",
     edit(I + "C1.md", C1_EVIDENCE, MADE_UP.format(source="branchrail/items/C1.md"))),
    ("evidence: the source is another item file", "evidence-place", I + "C1.md",
     edit(I + "C1.md", C1_EVIDENCE, "- 12,480 件 | branchrail/items/A1.md | 12,480 件")),
    ("evidence: the source is a session file", "evidence-place", I + "C1.md",
     edit(I + "C1.md", C1_EVIDENCE, "- 中央 0.4 秒 | branchrail/sessions/速さ01.md | 中央値は 0.4 秒")),
    ("evidence: the source is outside the project", "evidence-place", I + "C1.md",
     both(write("../outside.md", "中央値 0.9 秒\n"),
          edit(I + "C1.md", C1_EVIDENCE, MADE_UP.format(source="../outside.md")))),
    ("evidence: the source is outside the project, by its full path", "evidence-place", I + "C1.md",
     source_by_full_path),
    ("evidence: number differs from the source", "evidence-text", I + "C1.md",
     edit(I + "C1.md", C1_EVIDENCE, "- 中央 0.5 秒 | docs/bench.md | 中央値 0.5 秒")),
    ("evidence: source changed afterwards", "evidence-text", I + "C1.md",
     edit("docs/bench.md", "中央値 0.4 秒", "中央値 0.6 秒")),
    ("session: date in another form", "session-time", S + "検索02.md",
     edit(S + "検索02.md", STARTED, "started: 2026/11/05T09:10+09:00")),
    ("session: date without a time", "session-time", S + "検索02.md",
     edit(S + "検索02.md", STARTED, "started: 2026-11-05")),
    ("session: time without the offset", "session-time", S + "検索02.md",
     edit(S + "検索02.md", STARTED, "started: 2026-11-05T09:10")),
    ("session: impossible time", "session-time", S + "検索02.md",
     edit(S + "検索02.md", ENDED, "ended: 2026-11-06T25:40+09:00")),
    ("session: offset with 60 minutes", "session-time", S + "検索02.md",
     edit(S + "検索02.md", STARTED, "started: 2026-11-05T09:10+09:60")),
    ("session: ended before it started", "session-order", S + "検索02.md",
     edit(S + "検索02.md", ENDED, "ended: 2026-11-04T17:40+09:00")),
    # As text, 10:00+12:00 comes after 09:10+09:00. As a time, it is 2 hours 10 minutes earlier.
    ("session: ended before it started only when the offsets are read", "session-order", S + "検索02.md",
     edit(S + "検索02.md", ENDED, "ended: 2026-11-05T10:00+12:00")),
    ("session: closed as cut, and ended before it started", "session-order", S + "運用01.md",
     edit(S + "運用01.md", "ended: 2026-11-08T15:20+09:00", "ended: 2026-11-08T12:00+09:00")),
    ("session: ended without closed", "session-closed-pair", S + "検索02.md",
     edit(S + "検索02.md", "closed: done", "closed:")),
    ("session: closed with an unknown value", "session-closed-value", S + "検索02.md",
     edit(S + "検索02.md", "closed: done", "closed: finished")),
    ("handover over 3,000 characters", "handover-long", S + "検索02.md",
     edit(S + "検索02.md", "- next: 表記のゆれを吸収する", "- next: " + "あ" * (3001 - len(FOUND_02)))),
    ("goal written over by hand after its history", "goal-edited", GOAL,
     both(append_line(GOAL, GOAL_START), edit(GOAL, GOAL_NOW + "\n\n## 完了", "社内の文書を、すぐに見つかる検索にする。\n\n## 完了"))),
    ("goal history line with a word that is not one of its words", "history-line", GOAL,
     append_line(GOAL, GOAL_START.replace(" start ", " started "))),
    ("goal history line of a change without the new goal", "history-line", GOAL,
     append_line(GOAL, GOAL_START + "- 2026-11-13T09:04+09:00 - change\n")),
    ("sort line that sorts in a way that is not one of its ways", "history-line", GOAL,
     append_line(GOAL, GOAL_START + "- 2026-11-13T09:20+09:00 - sort | stop [[A]]\n")),
    ("goal history line earlier than the line before it", "history-order", GOAL,
     append_line(GOAL, GOAL_START + f"- 2026-10-01T09:00+09:00 - reword | {GOAL_NOW}\n")),
    ("goal history line of a session that does not exist", "history-session", GOAL,
     append_line(GOAL, GOAL_START.replace(" - start ", " 目的99 start "))),
    ("goal.md does not exist", "goal-missing", "branchrail/goal.md", remove("branchrail/goal.md")),
    ("goal sentence is empty", "goal-empty", "branchrail/goal.md",
     write("branchrail/goal.md", "# 目的\n\n## 完了の条件\n\n- 応答時間の中央値が 1 秒以内\n")),
    ("settings: broken file", "config-syntax", CONFIG, write(CONFIG, 'lang = "ja\n')),
    ("settings: language that does not exist", "config-value", CONFIG, write(CONFIG, 'lang = "fr"\n')),
    ("settings: carry added as a status", "config-value", CONFIG,
     write(CONFIG, 'lang = "ja"\n\n[status]\ncarry = "持ち越し"\n')),
    ("settings: nested 3,000 levels deep", "config-syntax", CONFIG,
     write(CONFIG, "a = " + "[" * 3000 + "]" * 3000 + "\n")),
    ("settings written in branchrail.toml of the project folder", "config-place", "branchrail.toml",
     write("branchrail.toml", 'lang = "ja"\n')),
    ("branchrail.toml: broken file", "config-syntax", "branchrail.toml", write("branchrail.toml", 'records = "branchrail\n')),
    ("branchrail.toml: records is not a place", "config-value", "branchrail.toml", write("branchrail.toml", "records = 3\n")),
    ("parent: 2 items", "parent-many", I + "B3.md",
     edit(I + "B3.md", 'parent: "[[B]]"', 'parent: ["[[B]]", "[[C]]"]')),
    ("evidence: source that cannot be opened", "evidence-unreadable", I + "C1.md", hold("docs/bench.md")),
    ("status without a history line", "history-none", I + "B3.md", edit(I + "B3.md", "status: todo", "status: doing")),
    ("status with carry lines only", "history-none", I + "B5.md", edit(I + "B5.md", "status: todo", "status: doing")),
    ("added status without a history line", "history-none", I + "B3.md",
     both(write(CONFIG, REVIEW), edit(I + "B3.md", "status: todo", "status: review"))),
    ("done without evidence", "evidence-none", I + "A1.md",
     edit(I + "A1.md", "\n## Evidence\n- 12,480 件を集めた | docs/ingest.md | 12,480 件\n", "")),
    ("done right after a question, without evidence", "evidence-none", I + "A5.md",
     both(edit(I + "A5.md", "status: ask", "status: done"),
          then(I + "A5.md", A5_ASK, "- 2026-11-13T09:05+09:00 取込03 done | 古い版は出さない"))),
    ("dropped without a reason", "reason-none", I + "A2-1.md",
     edit(I + "A2-1.md", " | 表の中を探す質問は 200 件のうち 6 件だった", "")),
    ("ask without a question", "question-none", I + "A5.md",
     edit(I + "A5.md", " | 古い版の文書も検索に出すか | 推奨は「出さない」。古い版が上位 5 件に入った質問が 200 件のうち 23 件あった", "")),
    ("ask with a recommendation but an empty question", "question-none", I + "A5.md",
     edit(I + "A5.md", " | 古い版の文書も検索に出すか | ", " |  | ")),
    ("line after a question without what was decided", "decision-none", I + "A5.md",
     both(edit(I + "A5.md", "status: ask", "status: todo"),
          then(I + "A5.md", A5_ASK, "- 2026-11-13T09:05+09:00 取込03 todo"))),
    ("work resumed after a question without what was decided", "decision-none", I + "A5.md",
     both(edit(I + "A5.md", "status: ask", "status: doing"),
          then(I + "A5.md", A5_ASK, "- 2026-11-13T09:05+09:00 取込03 doing"))),
    ("carry line, then a line without what was decided", "decision-none", I + "A5.md",
     both(edit(I + "A5.md", "status: ask", "status: todo"),
          then(I + "A5.md", A5_ASK, "- 2026-11-12T18:00+09:00 取込03 carry\n"
                                    "- 2026-11-13T09:05+09:00 取込03 todo"))),
    ("done right after a question, without what was decided", "decision-done", I + "A5.md",
     both(edit(I + "A5.md", "status: ask", "status: done"),
          then(I + "A5.md", A5_ASK, "- 2026-11-13T09:05+09:00 取込03 done"))),
    ("done right after a question, with evidence and what was decided", "decision-done", I + "A5.md",
     both(edit(I + "A5.md", "status: ask", "status: done"), A5_EVIDENCE,
          then(I + "A5.md", A5_ASK, "- 2026-11-13T09:05+09:00 取込03 done | 古い版は出さない"))),
    ("cut without a reason", "cut-reason-none", S + "運用01.md",
     edit(S + "運用01.md", "- cut: 通知先の一覧が届いていない\n", "")),
    ("status differs from the history", "status-mismatch", I + "C1.md",
     edit(I + "C1.md", "status: done", "status: doing")),
    ("status differs from the history, and the last line is a carry line", "status-mismatch", I + "A4.md",
     both(edit(I + "A4.md", "status: doing", "status: todo"),
          then(I + "A4.md", A4_LAST, "- 2026-11-12T18:00+09:00 取込03 carry"))),
    ("heading with a spelling mistake", "heading-unknown", I + "C1.md",
     both(edit(I + "C1.md", "## History", "## Histroy"),
          edit(I + "C1.md", C1_HISTORY, "- 2026-13-99 速さ99 doing"))),
    ("heading in another language", "heading-unknown", I + "C1.md", edit(I + "C1.md", "## History", "## 履歴")),
    ("session heading in an item", "heading-unknown", I + "C1.md",
     edit(I + "C1.md", C1_HISTORY, C1_HISTORY + "\n\n## Handover\n- next: 次にすること")),
    ("session heading with a spelling mistake", "heading-unknown", S + "検索02.md",
     edit(S + "検索02.md", "## Handover", "## Handovr")),
    ("done parent with a child in progress", "children-open", I + "A4.md",
     both(edit(I + "A4.md", "status: doing", "status: done"),
          then(I + "A4.md", A4_LAST, "- 2026-11-12T11:00+09:00 取込03 done"))),
    ("done parent with a child on hold", "children-open", I + "S2.md",
     both(edit(I + "S2-4.md", "status: dropped", "status: hold"),
          edit(I + "S2-4.md", "設計02 dropped", "設計02 hold"))),
    ("done parent with a child that waits for a decision", "children-open", I + "S2.md",
     both(edit(I + "S2-4.md", "status: dropped", "status: ask"),
          edit(I + "S2-4.md", "設計02 dropped", "設計02 ask"))),
    ("done parent with a child in a status added in the settings", "children-open", I + "S2.md",
     both(write(CONFIG, REVIEW),
          edit(I + "S2-4.md", "status: dropped", "status: review"),
          edit(I + "S2-4.md", "設計02 dropped", "設計02 review"))),
    ("dropped parent with children that are not started", "children-open", I + "B3.md",
     both(edit(I + "B3.md", "status: todo", "status: dropped"),
          edit(I + "B3.md", "next:\n---\n",
               "next:\n---\n\n## History\n- 2026-11-12T10:00+09:00 取込03 dropped | 単語の一致だけにする\n"))),
    ("session in progress under an item that another session finished", "session-under-closed", S + "検索05.md",
     both(edit(I + "B2-2.md", "status: doing", "status: done"),
          then(I + "B2-2.md", B2_2_LAST, "- 2026-11-12T10:30+09:00 取込03 done"))),
    ("session in progress under a dropped branch", "session-under-closed", S + "検索05.md",
     both(edit(I + "B2.md", "status: doing", "status: dropped"),
          then(I + "B2.md", B2_LAST, "- 2026-11-12T10:30+09:00 取込03 dropped | 単語の一致だけにする"))),
    ("session in progress across 2 finished branches", "session-under-closed", S + "追加01.md",
     both(write(S + "追加01.md", SESSION.format(id="追加01")),
          then(I + "S1-1.md", "- 2026-10-26T10:30+09:00 準備01 done", "- 2026-11-12T10:00+09:00 追加01 done"),
          then(I + "S2-1.md", "- 2026-10-27T15:00+09:00 設計01 done", "- 2026-11-12T10:05+09:00 追加01 done"))),
    ("history line after the session was closed", "history-outside-session", I + "C1.md",
     edit(I + "C1.md", C1_HISTORY, "- 2026-11-09T10:40+09:00 速さ01 done")),
    ("history line before the session started", "history-outside-session", I + "A4-2.md",
     edit(I + "A4-2.md", A4_2_LAST, "- 2026-11-12T09:00+09:00 取込03 doing")),
    ("carry line after the session was closed", "history-outside-session", I + "B5.md",
     edit(I + "B5.md", B5_FIRST, "- 2026-11-06T18:40+09:00 検索02 carry")),
    # As text, 18:00+12:00 comes after 16:30+09:00. As a time, it is 1 hour 30 minutes earlier.
    ("history line after the end only when the offsets are read", "history-outside-session", I + "B1-1.md",
     edit(S + "検索02.md", ENDED, "ended: 2026-11-06T18:00+12:00")),
    ("artifacts folder without an item", "artifact-orphan", A + "D9", write(A + "D9/memo.md", "メモ\n")),
    ("artifacts folder named after a session", "artifact-orphan", A + "検索02",
     write(A + "検索02/memo.md", "メモ\n")),
    ("artifacts folder in small letters for an ID in capital letters", "artifact-orphan", A + "a1",
     write(A + "a1/memo.md", "メモ\n")),
    ("2 sessions in progress in the same branch", "sessions-parallel", S + "検索06.md",
     both(write(S + "検索06.md", SESSION.format(id="検索06")),
          then(I + "B1-2.md", "- 2026-11-11T10:20+09:00 検索04 doing", "- 2026-11-12T10:00+09:00 検索06 doing"))),
    ("2 sessions in progress in the same branch and the same working place, on 2 items", "sessions-parallel",
     S + "検索06.md", both(*BESIDE_B1_2("../docsearch-word"))),
    ("2 sessions in progress on the same alternative of a choice", "sessions-parallel", S + "画面04.md",
     both(*TRIED_APART, then(I + "D6-1.md", "- 2026-11-12T10:00+09:00 画面03 doing", "- 2026-11-12T10:20+09:00 画面04 doing"))),
    ("a session on an alternative of the choice that another session also tried", "sessions-parallel", S + "画面03.md",
     both(write(S + "画面03.md", SESSION.format(id="画面03")),
          then(I + "D2-1.md", "- 2026-11-08T16:10+09:00 画面02 doing", "- 2026-11-12T10:00+09:00 画面03 doing"))),
    ("own step md over 2,000 characters", "step-doc-long", "branchrail/steps/research.md",
     write("branchrail/steps/research.md", "あ" * 2001)),
    ("own step md over 5,000 characters in an English project", "step-doc-long", "branchrail/steps/research.md",
     both(edit(CONFIG, 'lang = "ja"', 'lang = "en"'), write("branchrail/steps/research.md", "a" * 5001))),
    ("own step md that cannot be opened", "step-doc-unreadable", "branchrail/steps/research.md",
     both(write("branchrail/steps/research.md", "# 調べる\n"), hold("branchrail/steps/research.md"))),
    ("item file that cannot be opened", "file-unreadable", I + "A1.md", hold(I + "A1.md")),
    ("session file that cannot be opened", "file-unreadable", S + "取込01.md", hold(S + "取込01.md")),
    ("goal.md that cannot be opened", "file-unreadable", "branchrail/goal.md", hold("branchrail/goal.md")),
    ("settings that cannot be opened", "file-unreadable", CONFIG, hold(CONFIG)),
    ("item file that is not UTF-8", "file-not-utf8", I + "A1.md", saved_as(I + "A1.md", "cp932")),
    ("session file that is not UTF-8", "file-not-utf8", S + "取込01.md", saved_as(S + "取込01.md", "cp932")),
    ("goal.md that is not UTF-8", "file-not-utf8", "branchrail/goal.md", saved_as("branchrail/goal.md", "cp932")),
    ("settings with a line that is not UTF-8", "config-syntax", CONFIG,
     append_bytes(CONFIG, "# 設定のメモ\n".encode("cp932"))),
    ("comparison page: not TOML", "comparison-unreadable", PAGE_DATA, page_data('choose = "one"', "choose = one")),
    ("comparison page: no recommendation", "comparison-field", PAGE_DATA, page_data("recommend = ", "recommended = ")),
    ("comparison page: a field name misspelled", "comparison-key", PAGE_DATA, page_data('merit = "古い版が上位に入らない"', 'merits = "古い版が上位に入らない"')),
    ("comparison page: choose two", "comparison-choose", PAGE_DATA, page_data('choose = "one"', 'choose = "two"')),
    ("comparison page: an item that is not there", "comparison-item", PAGE_DATA, page_data('item = "A5"', 'item = "ZZ"')),
    ("comparison page: 1 alternative", "comparison-options", PAGE_DATA,
     page_data('name = "案 2"', 'name = "案 2"\nnow = true')),
    ("comparison page: 2 alternatives of the same name", "comparison-name", PAGE_DATA,
     page_data('name = "案 2"', 'name = "案 1"')),
    ("comparison page: nothing recommended", "comparison-recommended", PAGE_DATA,
     page_data("recommended = true\n", "")),
    ("comparison page: 2 ways it is now", "comparison-now", PAGE_DATA,
     page_data('[[option]]\nname = "案 2"', '[[option]]\nname = "現状"\nnow = true\nchange = "いま"\n\n'
               '[[option]]\nname = "現状 2"\nnow = true\nchange = "いま"\n\n[[option]]\nname = "案 2"')),
    ("comparison page: a picture of no alternative", "comparison-image-option", PAGE_DATA,
     page_data('option = "案 1"', 'option = "案 9"')),
    ("comparison page: a picture that is not there", "comparison-file", PAGE_DATA,
     page_data('file = "古い版が上位に入った質問.md"', 'file = "無い.png"')),
    ("comparison page: a line out of its picture", "comparison-mark", PAGE_DATA, page_data("[0, 0, 50, 50]", "[60, 0, 50, 50]")),
    ("comparison page: a line on a sound", "comparison-mark-sound", PAGE_DATA,
     both(write("branchrail/artifacts/A5/音.wav", "RIFF"), page_data('file = "古い版が上位に入った質問.md"', 'file = "音.wav"'))),
    ("comparison page: a source that is not there", "comparison-source", PAGE_DATA,
     page_data('source = "branchrail/artifacts/A5/古い版が上位に入った質問.md"', 'source = "docs/無い.md"')),
    ("comparison page: a text that is not in its source", "comparison-quote", PAGE_DATA,
     page_data('quote = "23 件"', 'quote = "24 件"')),
]

# Changes that are allowed: the demo must still have 0 errors after each of them.
ALLOWED = [
    ("2 sessions in progress, each on another alternative of a choice", both(*TRIED_APART)),
    ("2 sessions in progress in the same branch, in 2 working places, on 2 items", both(*BESIDE_B1_2("../docsearch-meaning"))),
    ("own step md", both(write("branchrail/steps/research.md", "# 調べる\n\n## 目的\n\n似た道具を調べる。\n"),
                         edit(I + "S2.md", "step: design", "step: research"))),
    ("own step md of exactly 2,000 characters", write("branchrail/steps/research.md", "あ" * 2000)),
    ("own step md of exactly 5,000 characters in an English project", both(
        edit(CONFIG, 'lang = "ja"', 'lang = "en"'), write("branchrail/steps/research.md", "a" * 5000))),
    ("status added in the settings", both(
        write(CONFIG, REVIEW),
        edit(I + "B3.md", "status: todo", "status: review"),
        edit(I + "B3.md", "next:\n---\n", "next:\n---\n\n## History\n- 2026-11-12T10:00+09:00 取込03 review\n"))),
    ("branchrail.toml that names the records folder", write("branchrail.toml", 'records = "branchrail"\n')),
    ("handover of exactly 3,000 characters", edit(S + "検索02.md", "- next: 表記のゆれを吸収する",
                                                   "- next: " + "あ" * (3000 - len(FOUND_02)))),
    ("history line written outside a session", edit(I + "C1.md", C1_HISTORY, "- 2026-11-08T10:40+09:00 - done")),
    ("decision that puts the item back to the status before the question", both(
        edit(I + "A5.md", "status: ask", "status: todo"),
        then(I + "A5.md", A5_ASK, "- 2026-11-13T09:05+09:00 取込03 todo | 古い版は出さない"))),
    ("decision to drop the item", both(
        edit(I + "A5.md", "status: ask", "status: dropped"),
        then(I + "A5.md", A5_ASK, "- 2026-11-13T09:05+09:00 取込03 dropped | 古い版も出すと決めた"))),
    ("question asked again", then(I + "A5.md", A5_ASK,
                                  "- 2026-11-13T09:05+09:00 取込03 ask | 古い版を別の一覧に出すか | 推奨は「出さない」")),
    ("carry line between the question and the decision", both(
        edit(I + "A5.md", "status: ask", "status: todo"),
        then(I + "A5.md", A5_ASK, "- 2026-11-12T18:00+09:00 取込03 carry\n"
                                  "- 2026-11-13T09:05+09:00 取込03 todo | 古い版は出さない"))),
    ("session without a branch", edit(S + "検索02.md", "branch: search-word", "branch:")),
    ("the same times written with other offsets", both(
        edit(S + "検索02.md", STARTED, "started: 2026-11-05T00:10+00:00"),
        edit(S + "検索02.md", ENDED, "ended: 2026-11-06T03:40-05:00"))),
    ("evidence taken from a file in the artifacts folder", edit(
        I + "C1.md", C1_EVIDENCE, "- 古い版が 23 件 | branchrail/artifacts/A5/古い版が上位に入った質問.md | 23 件")),
    ("1 alternative kept and the other dropped", both(
        edit(I + "D2-2.md", "status: doing", "status: dropped"),
        then(I + "D2-2.md", D2_2_LAST, "- 2026-11-12T14:00+09:00 画面02 dropped | 語が 5 個を超えると読みにくい"))),
    ("artifacts folder that is empty", write(A + "D2/.keep", "")),
    ("file directly in the artifacts folder", write(A + "memo.md", "メモ\n")),
    ("decision on 1 line, and done with evidence on a later line", both(
        edit(I + "A5.md", "status: ask", "status: done"), A5_EVIDENCE,
        then(I + "A5.md", A5_ASK, "- 2026-11-13T09:05+09:00 取込03 todo | 古い版は出さない\n"
                                  "- 2026-11-13T15:30+09:00 取込03 done"))),
    ("source in a folder outside the project that the settings list", both(
        write(CONFIG, 'lang = "ja"\nsources = [".", "../shared"]\n'),
        write("../shared/measured.md", "中央値 0.4 秒\n"),
        edit(I + "C1.md", C1_EVIDENCE, "- 中央 0.4 秒 | measured.md | 中央値 0.4 秒"))),
    ("heading in small letters", edit(I + "C1.md", "## History", "## history")),
    ("work that goes on after the decision", both(
        edit(I + "A5.md", "status: ask", "status: doing"),
        then(I + "A5.md", A5_ASK, "- 2026-11-13T09:05+09:00 取込03 todo | 古い版は出さない\n"
                                  "- 2026-11-13T09:30+09:00 取込03 doing"))),
    ("2 history lines in the same minute", then(I + "A4.md", A4_LAST, "- 2026-11-12T09:30+09:00 取込03 carry")),
    ("session that started and ended in the same minute", write(S + "追加01.md", CLOSED_SESSION.format(id="追加01"))),
    ("folders whose names end in .md", both(mkdir(I + "Z9.md"), mkdir(S + "Z9.md"), mkdir("branchrail/steps/Z9.md"))),
    ("step purpose that begins with a number sign", edit(I + "S3.md", "決めた探し方で、", "#1 の探し方で、")),
    ("goal with its history and nothing changed", append_line(GOAL, GOAL_START)),
    ("change of the goal and a branch held, as goal writes them", both(
        append_line(GOAL, GOAL_CHANGED), edit(GOAL, GOAL_NOW + "\n\n## 完了", GOAL_NEW + "\n\n## 完了"),
        write(I + "S1-3.md", DECISION), edit(I + "S1.md", "status: done", "status: doing"),
        append_line(I + "S1.md", "- 2026-11-13T09:04+09:00 取込03 doing | S1-3\n"),
        edit(I + "C.md", "status: doing", "status: hold"),
        append_line(I + "C.md", "- 2026-11-13T09:20+09:00 取込03 hold | 目的の変更 [[S1-3]]: 1 秒の目標を決め直す\n"))),
]

DEMO_FINDINGS = [("warning", "evidence-none", I + "B2-1.md")]


def findings(root: Path):
    return checks.run(records.load(root))


class DemoCopy(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.addCleanup(release)
        self.n = 0

    def fresh(self) -> Path:
        self.n += 1
        root = Path(self._tmp.name) / f"demo{self.n}"
        shutil.copytree(DEMO, root, ignore=shutil.ignore_patterns("_*"))
        return root


class NotBroken(DemoCopy):
    def test_demo_has_no_errors(self) -> None:
        found = [(f.level, f.code, f.path) for f in findings(DEMO)]
        self.assertEqual(found, DEMO_FINDINGS)

    def test_demo_size(self) -> None:
        project = records.load(DEMO)
        self.assertEqual((len(project.items), len(project.sessions)), (52, 16))
        self.assertEqual(sum(bool(i.step) for i in project.items), 4)
        self.assertEqual([i.id for i in project.items if i.pick], ["D2"])
        self.assertEqual(project.artifact_dirs, ["A5", "D2-1", "D2-2"])
        self.assertEqual(sorted({s.branch for s in project.sessions}), ["main", "search-meaning", "search-word"])

    def test_demo_times_are_spread(self) -> None:
        """No 2 sessions start or end at the same time, so their order is decided."""
        project = records.load(DEMO)
        starts = [s.started_at for s in project.sessions]
        ends = [s.ended_at for s in project.sessions if s.ended]
        self.assertNotIn(None, starts + ends)
        self.assertEqual(len(set(starts)), len(starts))
        self.assertEqual(len(set(ends)), len(ends))

    def test_allowed_changes_have_no_errors(self) -> None:
        for name, change in ALLOWED:
            with self.subTest(name):
                root = self.fresh()
                change(root)
                found = [(f.level, f.code, f.path) for f in findings(root)]
                self.assertEqual(found, DEMO_FINDINGS)


class Broken(DemoCopy):
    def test_every_broken_copy_is_found(self) -> None:
        for name, code, path, change in BROKEN:
            with self.subTest(name):
                root = self.fresh()
                change(root)
                found = findings(root)
                self.assertIn((code, path), [(f.code, f.path) for f in found])
                for f in found:
                    for lang in records.LANGS:
                        self.assertTrue(messages.finding_text(f.code, f.args, lang))

    def test_marks_come_from_the_breaking(self) -> None:
        before = {(f.code, f.path) for f in findings(DEMO)}
        for name, code, path, _ in BROKEN:
            with self.subTest(name):
                self.assertNotIn((code, path), before)

    def test_every_code_has_a_broken_copy(self) -> None:
        """The codes that need the backup or the real git have their cases in tests/test_reading.py."""
        self.assertEqual(sorted({code for _, code, _, _ in BROKEN} | set(messages.OUTSIDE)), sorted(messages.LEVEL))

    def test_errors_and_warnings_are_separated(self) -> None:
        for name, code, path, change in BROKEN:
            with self.subTest(name):
                root = self.fresh()
                change(root)
                errors = [f for f in findings(root) if f.level == "error"]
                self.assertEqual(bool(errors), messages.LEVEL[code] == "error")


class Details(DemoCopy):
    def test_what_init_leaves_unwritten_is_an_error_only_when_a_step_is_finished(self) -> None:
        """The goal and the purposes of the steps are written during the first step. BROKEN has them on the demo,
        where steps are finished. Here: records as `init` leaves them, and then each way a step can be finished."""
        unwritten = [("goal-empty", "branchrail/goal.md"), *(("step-purpose-empty", f"{I}S{n}.md") for n in range(1, 5))]

        def found(*changes) -> list[tuple[str, str]]:
            self.n += 1
            root = Path(self._tmp.name) / f"new{self.n}"
            for n, step in enumerate(records.DEFAULT_STEPS, 1):
                write(f"{I}S{n}.md", f"---\nid: S{n}\ntitle: ステップ {n}\nparent:\nstatus: todo\nstep: {step}\n"
                                     f"after: []\nnext:\n---\n")(root)
            both(write("branchrail/goal.md", "# 目的\n\n## 完了の条件\n"), write(CONFIG, 'lang = "ja"\n'), *changes)(root)
            return [(f.code, f.path) for f in findings(root)]

        def reported(*changes) -> list[tuple[str, str]]:
            return [f for f in found(*changes) if f in unwritten]

        # negative controls: no step is finished
        self.assertEqual(found(), [])
        for status in ("doing", "ask", "hold"):
            with self.subTest(status):
                self.assertEqual(reported(edit(I + "S1.md", "status: todo", f"status: {status}")), [])
        below = write(I + "A.md", '---\nid: A\ntitle: 下の項目\nparent: "[[S1]]"\nstatus: done\nafter: []\nnext:\n---\n')
        self.assertEqual(reported(below), [])                      # an item under a step is not a step
        # positive controls: a step is finished, whichever it is
        for n, status in ((1, "done"), (1, "dropped"), (3, "done")):
            with self.subTest(step=n, status=status):
                self.assertEqual(reported(edit(f"{I}S{n}.md", "status: todo", f"status: {status}")), unwritten)
        written = both(edit(I + "S1.md", "status: todo", "status: done"),
                       write("branchrail/goal.md", "# 目的\n\n1 秒で見つかる検索にする。\n"),
                       edit(I + "S2.md", "next:\n---\n", "next:\n---\n設計で達成すること。\n"))
        self.assertEqual(reported(written), [u for u in unwritten if u[1] not in ("branchrail/goal.md", I + "S2.md")])

    def test_an_unfinished_grandchild_is_reported_on_its_parent_only(self) -> None:
        root = self.fresh()
        both(edit(I + "B2.md", "status: doing", "status: done"),
             then(I + "B2.md", B2_LAST, "- 2026-11-12T10:30+09:00 取込03 done"),
             edit(I + "B2-2.md", "status: doing", "status: done"),
             then(I + "B2-2.md", B2_2_LAST, "- 2026-11-12T10:30+09:00 検索05 done"))(root)
        found = [f for f in findings(root) if f.code == "children-open"]
        self.assertEqual([(f.path, f.args["children"]) for f in found], [(I + "B2-2.md", "B2-2-2")])

    def test_a_session_is_not_reported_under_an_item_it_finished_itself(self) -> None:
        def reported(*changes) -> list[str]:
            root = self.fresh()
            both(*changes)(root)
            return [f.args["parent"] for f in findings(root)
                    if (f.code, f.path) == ("session-under-closed", S + "検索05.md")]

        by_itself = both(edit(I + "B2-2.md", "status: doing", "status: done"),
                         then(I + "B2-2.md", B2_2_LAST, "- 2026-11-12T10:30+09:00 検索05 done"))
        above = both(edit(I + "B2.md", "status: doing", "status: dropped"),
                     then(I + "B2.md", B2_LAST, "- 2026-11-12T10:40+09:00 取込03 dropped | 単語の一致だけにする"))
        self.assertEqual(reported(by_itself), [])              # about to close: no warning
        self.assertEqual(reported(by_itself, above), ["B2"])   # the item above was finished by another session

    def test_a_session_across_branches_is_reported_under_the_item_above_its_first_item(self) -> None:
        """With no single branch, the warning names what is above the first of its items, in the order of the IDs."""
        root = self.fresh()
        both(write(S + "追加01.md", SESSION.format(id="追加01")),
             then(I + "S2-1.md", "- 2026-10-27T15:00+09:00 設計01 done", "- 2026-11-12T10:00+09:00 追加01 done"),
             then(I + "S1-1.md", "- 2026-10-26T10:30+09:00 準備01 done", "- 2026-11-12T10:05+09:00 追加01 done"))(root)
        found = [f.args["parent"] for f in findings(root)
                 if (f.code, f.path) == ("session-under-closed", S + "追加01.md")]
        self.assertEqual(found, ["S1"])

    def test_children_are_listed_by_id(self) -> None:
        root = self.fresh()
        both(edit(I + "A.md", "status: doing", "status: dropped"),
             edit(I + "A.md", "文書を集めて索引にする。\n",
                  "文書を集めて索引にする。\n\n## History\n- 2026-11-12T10:00+09:00 取込03 dropped | 方針を変えた\n"))(root)
        found = [f.args["children"] for f in findings(root) if (f.code, f.path) == ("children-open", I + "A.md")]
        self.assertEqual(found, ["A3, A4, A5"])       # A1 and A2 are done: not listed

    def test_one_line_gets_one_warning(self) -> None:
        """A line after `ask` that already has its own warning does not get `decision-none` on top."""
        for name, status, line, expected in (
                ("asked again without a question", "ask", "- 2026-11-13T09:05+09:00 取込03 ask", ["question-none"]),
                ("dropped without a reason", "dropped", "- 2026-11-13T09:05+09:00 取込03 dropped", ["reason-none"]),
                ("put on hold without a reason", "hold", "- 2026-11-13T09:05+09:00 取込03 hold", ["reason-none"]),
                ("done without what was decided", "done", "- 2026-11-13T09:05+09:00 取込03 done",
                 ["decision-done", "evidence-none"])):
            with self.subTest(name):
                root = self.fresh()
                both(edit(I + "A5.md", "status: ask", "status: " + status), then(I + "A5.md", A5_ASK, line))(root)
                self.assertEqual([f.code for f in findings(root) if f.path == I + "A5.md"], expected)

    def test_an_item_that_waits_for_the_item_above_it(self) -> None:
        """E2 (not started, in S3) waits for S4-1, and S4 waits for S3, which is not done before E2
        is: a warning on E2 that names the 3 items. Through another item not started: E2 waits for C2, which waits for
        S4-2: both are reported. Negative controls: S4 waits for an item inside S3 instead; E4 waits the same way but
        has started (and D3, which waits for E4, is not reported either); E3 waits for E1, which is done."""
        def reported(*changes) -> list[tuple[str, dict]]:
            root = self.fresh()
            both(*changes)(root)
            return [(f.path, f.args) for f in findings(root) if f.code == "after-waits-above"]

        e2 = edit(I + "E2.md", "after: []", 'after: ["[[S4-1]]"]')
        self.assertEqual(reported(e2), [(I + "E2.md", {"target": "S4-1", "holder": "S4", "above": "S3"})])
        self.assertEqual(reported(e2, edit(I + "S4.md", 'after: ["[[S3]]"]', 'after: ["[[E1]]"]')), [])
        self.assertEqual(reported(edit(I + "E4.md", "after: []", 'after: ["[[S4-1]]"]')), [])
        self.assertEqual(reported(), [])
        through = both(edit(I + "E2.md", "after: []", 'after: ["[[C2]]"]'),
                       edit(I + "C2.md", 'after: ["[[C1]]"]', 'after: ["[[S4-2]]"]'))
        self.assertEqual(reported(through), [(I + "C2.md", {"target": "S4-2", "holder": "S4", "above": "S3"}),
                                             (I + "E2.md", {"target": "C2", "holder": "S4", "above": "S3"})])

    def test_a_decision_on_a_done_item(self) -> None:
        """An item that was done before the question stays done with its decision: no warning.
        Positive control: without what was decided, the line is still a missing decision."""
        ask = "- 2026-11-08T10:45+09:00 - ask | 古い表を消すか | 推奨は消す"
        for name, line, expected in (
                ("with what was decided", "- 2026-11-08T10:45+09:00 - done | 古い表を消す", []),
                ("without what was decided", "- 2026-11-08T10:45+09:00 - done", ["decision-none"])):
            with self.subTest(name):
                root = self.fresh()
                then(I + "C1.md", C1_HISTORY, ask + "\n" + line)(root)
                self.assertEqual([f.code for f in findings(root) if f.path == I + "C1.md"], expected)

    def test_session_home(self) -> None:
        def home(*changes) -> str | None:
            root = self.fresh()
            both(write(S + "追加01.md", SESSION.format(id="追加01")), *changes)(root)
            project = records.load(root)
            return checks.session_homes(project.items, {i.id: i for i in project.items}).get("追加01")

        s1 = then(I + "S1-1.md", "- 2026-10-26T10:30+09:00 準備01 done", "- 2026-11-12T10:00+09:00 追加01 done")
        s2 = then(I + "S2-1.md", "- 2026-10-27T15:00+09:00 設計01 done", "- 2026-11-12T10:05+09:00 追加01 done")
        carried = then(I + "B5.md", B5_LAST, "- 2026-11-12T18:00+09:00 追加01 carry")
        s1_twice = then(I + "S1-1.md", "- 2026-10-26T10:30+09:00 準備01 done",
                        "- 2026-11-12T09:50+09:00 追加01 doing\n- 2026-11-12T10:00+09:00 追加01 done")
        carried_twice = then(I + "B5.md", B5_LAST,
                             "- 2026-11-12T17:50+09:00 追加01 carry\n- 2026-11-12T18:00+09:00 追加01 carry")
        s1_carried = then(I + "S1-1.md", "- 2026-10-26T10:30+09:00 準備01 done",
                          "- 2026-11-12T18:00+09:00 追加01 carry")
        self.assertIsNone(home())                       # updated nothing
        self.assertEqual(home(s1), "S1")
        self.assertIsNone(home(s1, s2))                 # exactly half in each branch: no branch
        self.assertIsNone(home(s1_twice, s2))           # an item counts once, however many lines it has
        self.assertEqual(home(carried), "B")            # only carried over: the carried item is used
        self.assertIsNone(home(carried_twice, s1_carried))
        self.assertEqual(home(s1, carried), "S1")       # an updated item comes before a carried one

    def test_md_in_capital_letters_is_read_on_every_system(self) -> None:
        root = self.fresh()
        both(write(I + "Z7.MD", ITEM.format(id="Z7")), write(S + "Z8.Md", SESSION.format(id="Z8")))(root)
        project = records.load(root)
        self.assertIn("Z7", [i.id for i in project.items])
        self.assertIn("Z8", [s.id for s in project.sessions])
        self.assertEqual([(f.level, f.code, f.path) for f in checks.run(project)], DEMO_FINDINGS)

    def test_a_step_md_that_cannot_be_opened_is_still_a_step(self) -> None:
        """Its error is the only finding: the items of its step are not reported, and it is not taken as too long."""
        step = "branchrail/steps/research.md"
        text = "# 調べる\n\n## 目的\n\n似た道具を調べる。\n"
        root = self.fresh()
        both(write(step, text), edit(I + "S2.md", "step: design", "step: research"), hold(step))(root)
        with mock.patch.object(records, "READ_TRIES", 2):
            self.assertEqual([(f.level, f.code, f.path) for f in findings(root)],
                             [("error", "step-doc-unreadable", step), *DEMO_FINDINGS])
        # held for a moment only, as by a program that replaces the file: it is read again, and nothing is reported
        with mock.patch.object(records.time, "sleep", side_effect=lambda _: release()):
            project = records.load(root)
        self.assertEqual(project.step_docs["research"], (step, len(text)))
        self.assertEqual([(f.level, f.code, f.path) for f in checks.run(project)], DEMO_FINDINGS)

    def test_the_handover_is_counted_without_its_labels(self) -> None:
        root = self.fresh()
        edit(S + "運用01.md", "- cut: 通知先の一覧が届いていない", "- cut: " + "あ" * 500 + "\n- 続きの行")(root)
        session = next(s for s in records.load(root).sessions if s.id == "運用01")
        rest = len("通知先の一覧が届いたら、失敗の通知を入れる") + len("毎晩の実行は登録した")
        self.assertEqual(session.handover_chars, 500 + len("続きの行") + rest)

    def test_records_in_another_place(self) -> None:
        """branchrail.toml names the records folder. Places in the settings start at the folder above it."""
        root = self.fresh()
        kept = root.parent / "kept"
        kept.mkdir()
        shutil.move(root / "branchrail", kept / "records")
        for name in ("docs", "CLAUDE.md"):
            shutil.move(root / name, kept / name)
        write("branchrail.toml", 'records = "../kept/records"\n')(root)
        project = records.load(root)
        self.assertEqual((project.root, project.records_dir), (kept.resolve(), (kept / "records").resolve()))
        found = [(f.level, f.code, f.path) for f in checks.run(project)]
        self.assertEqual(found, [("error", "evidence-source", "records/items/S1-1.md"),
                                 ("error", "evidence-source", "records/items/S1.md"),
                                 ("error", "evidence-source", "records/items/S2-1.md"),
                                 ("error", "evidence-source", "records/items/S2-2.md"),
                                 ("warning", "evidence-none", "records/items/B2-1.md")])

    def test_links_are_read_one_by_one(self) -> None:
        for raw, expected in (('"[[A4]]"', ["A4"]), ("[]", []), ("", []), ('["[[B1]]", "[[B2]]"]', ["B1", "B2"]),
                              ('["[[B1]]", "ZZ"]', ["B1", "ZZ"]), ("[ZZ]", ["ZZ"]), ("A4", ["A4"]),
                              ("[[B1]], [[B2]]", ["B1", "B2"])):
            with self.subTest(raw):
                self.assertEqual(records._links(raw), expected)

    def test_a_records_folder_on_another_drive_is_shown_in_full(self) -> None:
        with mock.patch("os.path.relpath", side_effect=ValueError("path is on mount")):
            self.assertEqual(records._rel(Path("/share/branchrail/items/A.md"), Path("/work")),
                             "/share/branchrail/items/A.md")


class Times(unittest.TestCase):
    def test_the_one_form_is_read(self) -> None:
        for text in ("2026-11-06T14:30+09:00", "2026-03-08T02:30-05:00", "2026-11-06T00:00+00:00",
                     "2026-11-06T14:30+05:30"):
            with self.subTest(text):
                self.assertIsNotNone(records.parse_time(text))

    def test_other_forms_are_not_read(self) -> None:
        for text in ("", "2026-11-06", "2026-11-06T14:30", "2026-11-06 14:30", "2026-11-06 14:30+09:00",
                     "2026-11-06T14:30:05+09:00", "2026-11-06T14:30Z", "2026-11-06T14:30+0900",
                     "2026/11/06T14:30+09:00", "2026-13-06T14:30+09:00", "2026-11-31T14:30+09:00",
                     "2026-11-06T24:30+09:00", "2026-11-06T24:00+09:00", "2026-11-06T14:60+09:00",
                     "2026-11-06T14:30+09:60", "2026-11-06T14:30+24:00", "２０２６-11-06T14:30+09:00",
                     " 2026-11-06T14:30+09:00"):
            with self.subTest(text):
                self.assertIsNone(records.parse_time(text))

    def test_times_are_compared_as_times(self) -> None:
        same = records.parse_time("2026-11-06T14:30+09:00"), records.parse_time("2026-11-06T00:30-05:00")
        self.assertEqual(*same)
        early, late = "2026-11-06T18:00+12:00", "2026-11-06T16:30+09:00"
        self.assertGreater(early, late)                                        # as text
        self.assertLess(records.parse_time(early), records.parse_time(late))  # as a time


class Messages(unittest.TestCase):
    def test_both_languages_have_the_same_placeholders(self) -> None:
        for code in messages.LEVEL:
            en, ja = (set(re.findall(r"\{(\w+)\}", messages.TEXT[lang][code])) for lang in ("en", "ja"))
            self.assertEqual(en, ja, code)

    def test_english_texts_have_no_japanese(self) -> None:
        texts = [*messages.TEXT["en"].values(), *messages.UI["en"].values(), *messages.STATUS_LABEL["en"].values()]
        for text in texts:
            self.assertTrue(text.isascii(), text)

    def test_status_labels_cover_every_status(self) -> None:
        for lang in records.LANGS:
            self.assertEqual(sorted(messages.STATUS_LABEL[lang]), sorted(records.STATUSES))


class CommandLine(DemoCopy):
    def run_check(self, root: Path, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPTS / "branchrail.py"), "check", "--root", str(root), *args],
                              capture_output=True, encoding="utf-8")

    def test_exit_codes(self) -> None:
        self.assertEqual(self.run_check(DEMO).returncode, 0)
        root = self.fresh()
        edit(I + "B3.md", 'parent: "[[B]]"', 'parent: "[[ZZ]]"')(root)
        self.assertEqual(self.run_check(root).returncode, 1)
        self.assertEqual(self.run_check(Path(self._tmp.name) / "nothing").returncode, 2)

    def test_output_language(self) -> None:
        ja = self.run_check(DEMO).stdout.splitlines()
        en = self.run_check(DEMO, "--lang", "en").stdout.splitlines()
        self.assertEqual(ja[0], "エラー 0・警告 1（項目 52・セッション 16）")
        self.assertEqual(en[0], "Errors: 0. Warnings: 1. (Items: 52. Sessions: 16.)")
        self.assertEqual(len(ja), 2)
        self.assertEqual(len(en), 2)


if __name__ == "__main__":
    unittest.main()
