"""Tests for the data of the diagram, and for `build`.

    python -m unittest discover tests

Positive controls: data that a page would trip over is found by `unsound`, a
text in the records that tries to end the data does not end it, and a template
without its 1 slot stops `build`. Negative controls: the demo project, the 115
broken copies of it and the 26 allowed changes all give data that is sound,
and the lists above the diagram are the ones `now` prints.

The recent decisions: the line that `decide` and `pick` write is one (positive
control), a line that follows no question, a decision older than 7 days and one
later than the time of the diagram are not (negative controls).

The texts of the md artifacts: those of the alternatives and of the items below
them, of 4,000 characters or fewer, are in the data (positive control). A longer
one, one that is not UTF-8, a file of another kind, the md of an item that is no
alternative, and the alternatives of a wrong mark are not (negative controls).
An md behind a link that leads out of the project is shown by its name only
(positive control); one behind a link to a file of the project, and the md files
of a records folder that is itself a link, have their texts (negative controls).
"""
from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
import sys
import unicodedata
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_check import (A4_LAST, A5_ASK, ALLOWED, BROKEN, CONFIG, REVIEW, SESSION, A, DemoCopy, I, S, both, edit,  # noqa: E402
                        hold, page_data, write)
from test_commands import DEMO, NO_RECORDS, T0, Temp, call, snapshot, stop_key  # noqa: E402
from test_reading import LATER, TODAY, ids, now, part  # noqa: E402

from branchrail_lib import checks, diagram, messages, outside, reading, records, store  # noqa: E402

OPEN = diagram.SLOT[:-len("</script>")]
TEMPLATE = "<!doctype html>\n<title>t</title>\n" + diagram.SLOT + "\n<p>after</p>\n"
NASTY = "</script><script>alert(1)</script><!--<b>&amp;"
ADDED = ("---\nid: {id}\ntitle: 足した項目\nparent: \"[[{parent}]]\"\nstatus: doing\nafter: []\nnext:\n---\n\n"
         "## History\n- 2026-11-12T09:30+09:00 {session} doing\n")
STARTED_AT = "---\nid: {id}\ntitle: 足したセッション\nstarted: {started}\nended:\nclosed:\n---\n足したセッション。\n"
# An md that an alternative has, and the same with the values of the other alternative.
TABLE = "# 測った値\n\n| 指標 | 値 |\n|---|---|\n| 1 件の時間 | 0.42 秒 |\n"
OTHER_TABLE = TABLE.replace("0.42", "0.47")


def link_folder(link: Path, target: Path) -> bool:
    """Make `link` lead to the folder `target`. False when this computer makes no link to a folder."""
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:                          # Windows without the right to make a link: a junction needs none
        try:
            made = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
        except OSError:
            return False
        return made.returncode == 0
    return True


def link_md(link: Path, target: Path) -> Path | None:
    """Make `link` lead to the md `target`, and give the md behind the link. None when this computer makes no link.

    A link to the file itself, where the computer allows one. Otherwise (Windows without that right) a link to
    the folder of the file, named as `link` without its ending: the md is then 1 folder deeper.
    """
    try:
        link.symlink_to(target)
        return link
    except OSError:
        folder = link.with_suffix("")
        return folder / target.name if link_folder(folder, target.parent) else None


def made(root: Path, lang: str = "ja", at: str = TODAY, extra: tuple = ()) -> dict:
    """The data of the diagram of the project in `root`, without what git would add."""
    project = records.load(root)
    return diagram.data(reading.View(project, lang, records.parse_time(at)), list(extra))


def by_id(rows: list[dict]) -> dict[str, dict]:
    return {row["id"]: row for row in rows}


def held(html: str) -> dict:
    """The data that a built page holds: the text between the opening of the slot and the first end of an element."""
    start = html.index(OPEN) + len(OPEN)
    return json.loads(html[start:html.index("</script>", start)])


def unstamped(d: dict) -> dict:
    """The data that a built page holds, without the stamp that `build` adds to it."""
    return {name: value for name, value in d.items() if name != "stamp"}


def unsound(d: dict) -> list[str]:
    """What a page would trip over in the data. An empty list: the page can walk the data without looking back."""
    out = []
    items, sessions = by_id(d["items"]), by_id(d["sessions"])
    if len(items) != len(d["items"]):
        out.append("an item ID is there twice")
    if len(sessions) != len(d["sessions"]):
        out.append("a session ID is there twice")
    kids: dict = {}
    for i in d["items"]:
        kids.setdefault(i["parent"], []).append(i["id"])
    for i in d["items"]:
        if i["parent"] is not None and i["parent"] not in items:
            out.append(f"{i['id']}: the parent {i['parent']} is not in the data")
        seen, at = set(), i["parent"]
        while at in items and at not in seen and at != i["id"]:
            seen.add(at)
            at = items[at]["parent"]
        if at == i["id"]:
            out.append(f"{i['id']}: above itself")
        out += [f"{i['id']}: comes after {t}, which is not in the data" for t in i.get("after", []) if t not in items]
        if i["id"] in i.get("after", []):
            out.append(f"{i['id']}: comes after itself")
        if i.get("step") and (i["parent"] is not None or not i.get("frame")):
            out.append(f"{i['id']}: a step that is not a frame under the goal")
        if i.get("frame") and not i.get("step") and not kids.get(i["id"]):
            out.append(f"{i['id']}: a frame with nothing in it")
    for s in d["sessions"]:
        home = s["home"]
        if home is not None and not (home in items and items[home].get("frame") and kids.get(home)):
            out.append(f"{s['id']}: its branch {home} is not a frame with children")
        out += [f"{s['id']}: updated {t}, which is not in the data"
                for t in (*s.get("updated", []), *s.get("carried", [])) if t not in items]
    for name, listed in d["top"].items():
        known = sessions if name in ("running", "stalled") else items
        out += [f"top {name}: {t} is not in the data" for t in listed if t not in known]
    out += [f"finding {f['code']}: {f['id']} is not in the data" for f in d["findings"]
            if "id" in f and f["id"] not in items and f["id"] not in sessions]
    out += [f"decision: {c['id']} is not in the data" for c in d["decisions"] if c["id"] not in items]
    if json.loads(json.dumps(d)) != d:
        out.append("JSON does not give the same data back")
    return out


# ---------------------------------------------------------------- the data of the demo

class DataOnDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.d = made(DEMO)
        cls.items, cls.sessions = by_id(cls.d["items"]), by_id(cls.d["sessions"])

    def test_the_demo_is_sound(self) -> None:
        self.assertEqual(unsound(self.d), [])

    def test_the_lists_above_the_diagram_are_those_of_now(self) -> None:
        lines, top = now(DEMO), self.d["top"]
        self.assertEqual(top["ask"], ids(part(lines, "判断待ち（2）")))
        running = part(lines, "進行中のセッション（5）")
        self.assertEqual(top["stalled"], [line.split()[0] for line in running if "更新なし" in line and "日）" in line])
        self.assertEqual(top["stalled"], ["画面02"])
        self.assertEqual(top["running"], [name for name in ids(running) if name != "画面02"])
        self.assertEqual(top["carried"], ids(part(lines, "未着手のまま持ち越した項目（3）")))
        self.assertEqual(top["ready"], ids(part(lines, "着手できる項目（2）")))
        self.assertEqual(self.d["check"], {"errors": 0, "warnings": 1})
        self.assertEqual(lines[-3:-1], ["検査: エラー 0・警告 1", "  警告  branchrail/items/B2-1.md  完了なのに、裏付けの行がありません  [evidence-none]"])

    def test_the_fixed_values(self) -> None:
        self.assertEqual((len(self.d["items"]), len(self.d["sessions"])), (52, 16))
        self.assertEqual(self.d["goal"], "社内の文書を、言い換えても 1 秒で見つかる検索にする。")
        self.assertEqual((self.d["lang"], self.d["built"]), ("ja", TODAY))
        self.assertEqual(list(self.d), ["lang", "built", "goal", "items", "sessions", "top", "check", "findings",
                                        "decisions", "recent_days", "text_limits", "docs", "labels"])
        self.assertEqual((self.d["decisions"], self.d["recent_days"]), ([], 7))     # 2 questions wait: nothing is decided
        self.assertEqual(self.d["text_limits"], [4000, 12000])     # 1 md, and the md files of 1 alternative together

    def test_items_are_in_the_order_of_their_ids(self) -> None:
        listed = [i["id"] for i in self.d["items"]]
        self.assertEqual(listed, sorted(listed, key=records.natural_key))
        self.assertLess(listed.index("B2-2"), listed.index("B3"))

    def test_the_frames(self) -> None:
        """The 4 steps, the 5 branches under a step, and the items a session is in. A2 and B3 have children only."""
        frames = [i["id"] for i in self.d["items"] if i.get("frame")]
        self.assertEqual(frames, ["A", "A4", "B", "B1", "B2", "B2-2", "C", "D", "D2", "E", "S1", "S2", "S3", "S4"])
        self.assertEqual([self.items[name]["parent"] for name in ("A2-1", "B3-1")], ["A2", "B3"])

    def test_the_steps(self) -> None:
        steps = {i["id"]: i["step"] for i in self.d["items"] if i.get("step")}
        self.assertEqual(steps, {"S1": "prepare", "S2": "design", "S3": "build", "S4": "refine"})
        self.assertEqual(self.items["S3"]["after"], ["S2"])
        self.assertEqual(self.items["S3"]["purpose"], "決めた探し方で、1 秒で返る検索を、動く形にする。")
        self.assertIsNone(self.items["S3"]["parent"])

    def test_a_step_says_how_to_work_in_it(self) -> None:
        """The md that comes with the skill, whole, in the language of the output. Its place has no folder of the user."""
        english = by_id(made(DEMO, lang="en")["items"])
        for number, (item_id, step) in enumerate((("S1", "prepare"), ("S2", "design"), ("S3", "build"), ("S4", "refine")), 1):
            with self.subTest(step):
                for items, name in ((self.items, f"{number}-{step}.ja.md"), (english, f"{number}-{step}.md")):
                    guide = items[item_id]["guide"]
                    self.assertEqual(guide, {"file": f"steps/{name}",
                                             "text": (diagram.STEPS_DIR / name).read_text(encoding="utf-8")})
        self.assertTrue(self.items["S3"]["guide"]["text"].startswith("# ステップ 3: 実装\n"))
        self.assertTrue(english["S3"]["guide"]["text"].startswith("# Step 3: Build\n"))
        self.assertEqual([i["id"] for i in self.d["items"] if "guide" in i], ["S1", "S2", "S3", "S4"])
        lines = now(DEMO)                         # `now` prints from the same file: its first lines are in the guide
        start = lines.index(next(line for line in lines if line.startswith("現在のステップ: S3")))
        self.assertEqual(lines[start + 1:start + 3], ["  目的:", "  設計で決めたものを、段階ごとに確かめながら、動く形にする。"])
        self.assertIn("## 目的\n\n設計で決めたものを、段階ごとに確かめながら、動く形にする。\n", self.items["S3"]["guide"]["text"])

    def test_sessions_are_in_the_order_they_started(self) -> None:
        self.assertEqual([s["id"] for s in self.d["sessions"]], [
            "準備01", "設計01", "設計02", "取込01", "検索01", "検索02", "検索03", "画面01", "取込02", "速さ01", "運用01",
            "画面02", "検索05", "検索04", "取込03", "運用02"])
        started = [records.parse_time(s["started"]) for s in self.d["sessions"]]
        self.assertEqual(started, sorted(started))

    def test_each_session_is_in_its_branch(self) -> None:
        self.assertEqual({s["id"]: s["home"] for s in self.d["sessions"]}, {
            "準備01": "S1", "設計01": "S2", "設計02": "S2", "取込01": "A", "検索01": "B", "検索02": "B1", "検索03": "B2",
            "画面01": "D", "取込02": "A4", "速さ01": "C", "運用01": "E", "画面02": "D2", "検索05": "B2-2", "検索04": "B1",
            "取込03": "A4", "運用02": "E"})
        view = reading.View(records.load(DEMO), "ja", records.parse_time(TODAY))
        self.assertEqual({s["id"]: s["home"] for s in self.d["sessions"]}, view.home)

    def test_a_session_says_how_it_stands_and_what_it_touched(self) -> None:
        self.assertEqual(self.sessions["運用01"], {
            "id": "運用01", "title": "毎晩の実行と失敗の通知", "started": "2026-11-08T13:00+09:00", "home": "E",
            "open": False, "purpose": "毎晩の実行を登録して、失敗したら通知する。", "ended": "2026-11-08T15:20+09:00",
            "closed": "cut", "cut": "通知先の一覧が届いていない", "worktree": "docsearch", "branch": "main",
            "updated": ["E", "E1"], "carried": ["E2"],
            "handover": [["next", "通知先の一覧が届いたら、失敗の通知を入れる"], ["found", "毎晩の実行は登録した"]]})
        self.assertEqual((self.sessions["画面02"]["idle"], self.sessions["画面02"]["stall"]), (4, True))
        self.assertEqual(self.sessions["画面02"]["updated"], ["D2", "D2-1", "D2-2", "D5"])
        self.assertEqual(self.sessions["検索04"]["idle"], 1)
        self.assertNotIn("stall", self.sessions["検索04"])
        self.assertEqual([name for name in ("idle", "stall", "ended", "closed", "cut", "carried")
                          if name in self.sessions["検索05"]], [])
        self.assertEqual([s["id"] for s in self.d["sessions"] if s["open"]], ["画面02", "検索05", "検索04", "取込03", "運用02"])

    def test_a_closed_session_has_its_handover(self) -> None:
        """What to do next and what was found, as the session wrote them. Why a session was cut short is in `cut` only.
        Negative control: a session in progress has written no handover, and has none."""
        self.assertEqual(self.sessions["取込01"]["handover"], [
            ["next", "索引を毎晩作り直す"], ["found", "集めた文書は 12,480 件。画像だけの PDF は全体の 4% で、後に回した"]])
        self.assertEqual(sum("handover" in s for s in self.d["sessions"]), 11)
        self.assertEqual([s["id"] for s in self.d["sessions"] if s["open"] and "handover" in s], [])
        self.assertEqual([s["id"] for s in self.d["sessions"] if any(label == "cut" for label, _ in s.get("handover", []))], [])

    def test_an_item_says_what_its_box_shows(self) -> None:
        asked = self.items["A5"]
        self.assertEqual((asked["question"], asked["recommendation"]), (
            "古い版の文書も検索に出すか", "推奨は「出さない」。古い版が上位 5 件に入った質問が 200 件のうち 23 件あった"))
        self.assertEqual(asked["artifacts"], ["A5/古い版が上位に入った質問.md"])
        self.assertEqual(asked["history"], [{"time": "2026-11-12T10:20+09:00", "session": "取込03", "word": "ask",
                                             "memo": [asked["question"], asked["recommendation"]]}])
        self.assertEqual(self.items["B6"]["reason"], "応答が 0.4 秒から 1.9 秒に延びた")
        self.assertEqual(self.items["A3"]["reason"], "画像だけの PDF は全体の 4%。索引が安定してから")
        self.assertEqual(self.items["C1"]["evidence"], [{"label": "中央 0.4 秒", "source": "docs/bench.md",
                                                         "text": "中央値 0.4 秒"}])
        self.assertEqual(self.items["B3"]["after"], ["B1", "B2"])
        self.assertEqual(self.items["A4"]["next"], "途中で落ちたときのやり直しを入れる")
        self.assertEqual(self.items["A"]["purpose"], "文書を集めて索引にする。")
        self.assertEqual([i["id"] for i in self.d["items"] if i.get("pick")], ["D2"])
        self.assertEqual([h["word"] for h in self.items["B5"]["history"]], ["carry", "carry"])
        self.assertEqual([h["word"] for h in self.items["A4-2"]["history"]], ["carry", "doing"])
        self.assertNotIn("carried", self.items["A4-2"])                 # taken up again: no longer left untouched
        self.assertEqual(sorted(i["id"] for i in self.d["items"] if i.get("artifacts")), ["A5", "D2-1", "D2-2"])

    def test_a_field_that_says_nothing_is_left_out(self) -> None:
        self.assertEqual(self.items["B3-1"], {"id": "B3-1", "parent": "B3", "title": "混ぜる割合を決める", "status": "todo"})
        doing = self.items["B2"]
        self.assertEqual(sorted(doing), ["frame", "history", "id", "parent", "status", "title"])
        self.assertEqual(doing["history"], [{"time": "2026-11-04T11:05+09:00", "session": "検索01", "word": "doing"}])
        for name in ("question", "recommendation"):                     # only an item that waits for a decision has them
            self.assertEqual([i["id"] for i in self.d["items"] if name in i], ["A5", "D5"])
        self.assertEqual({i["status"] for i in self.d["items"] if "reason" in i}, {"dropped", "hold"})

    def test_a_finding_names_the_item_it_is_about(self) -> None:
        self.assertEqual(self.d["findings"], [{"level": "warning", "code": "evidence-none", "path": I + "B2-1.md",
                                               "text": "完了なのに、裏付けの行がありません", "id": "B2-1"}])

    def test_the_documents(self) -> None:
        self.assertEqual([x["file"] for x in self.d["docs"]], ["branchrail/goal.md", "CLAUDE.md", "docs/design.md"])
        for doc in self.d["docs"]:
            self.assertEqual(doc["text"], (DEMO / doc["file"]).read_text(encoding="utf-8"))
        self.assertTrue(self.d["docs"][0]["text"].startswith("# 目的\n"))

    def test_the_words_are_in_the_language_asked_for(self) -> None:
        english = made(DEMO, lang="en")
        self.assertEqual(english["labels"], {"status": {"todo": "To do", "doing": "In progress", "done": "Done",
                                                        "dropped": "Dropped", "ask": "Needs decision",
                                                        "hold": "On hold"}, "carry": "carried over", "bar": " | ",
                                             "drift": messages.DRIFT_LABEL["en"], "ui": messages.MAP["en"]})
        self.assertEqual((self.d["labels"]["bar"], self.d["labels"]["drift"]), ("｜", messages.DRIFT_LABEL["ja"]))
        self.assertEqual(self.d["labels"]["drift"]["worktree-left"], "中止したのに残っているワークツリー")
        self.assertEqual(self.d["labels"]["status"]["ask"], "判断待ち")
        self.assertEqual(self.d["labels"]["carry"], "持ち越し")
        self.assertEqual(self.d["labels"]["ui"], messages.MAP["ja"])
        self.assertEqual((english["labels"]["ui"]["top-stalled"], self.d["labels"]["ui"]["top-stalled"]),
                         ("Sessions without an update", "更新のないセッション"))
        self.assertEqual((english["labels"]["ui"]["top-ask"], self.d["labels"]["ui"]["top-ask"]),
                         ("Waiting for a decision", "判断待ち"))                # the words that `now` prints
        self.assertEqual((english["lang"], english["findings"][0]["text"]), ("en", "Done, but there is no evidence line"))
        without = lambda rows: [{k: v for k, v in row.items() if k != "guide"} for row in rows]         # noqa: E731
        self.assertEqual(without(english["items"]), without(self.d["items"]))


# ---------------------------------------------------------------- records with mistakes

class Sound(DemoCopy):
    def test_every_broken_copy_gives_sound_data(self) -> None:
        for name, code, path, change in BROKEN:
            with self.subTest(name):
                root = self.fresh()
                change(root)
                d = made(root)
                self.assertEqual(unsound(d), [])
                self.assertIn((code, path), [(f["code"], f["path"]) for f in d["findings"]])
                found = checks.run(records.load(root))
                errors = sum(f.level == "error" for f in found)
                self.assertEqual(d["check"], {"errors": errors, "warnings": len(found) - errors})

    def test_every_allowed_change_gives_sound_data(self) -> None:
        for name, change in ALLOWED:
            with self.subTest(name):
                root = self.fresh()
                change(root)
                d = made(root)
                self.assertEqual(unsound(d), [])
                self.assertEqual(d["check"], {"errors": 0, "warnings": 1})

    def test_unsound_data_is_found(self) -> None:
        good = made(DEMO)

        def broken(change) -> list[str]:
            d = copy.deepcopy(good)
            change(d, by_id(d["items"]), by_id(d["sessions"]))
            return unsound(d)

        cases = [
            ("a parent that is not there", lambda d, i, s: i["A1"].update(parent="Z"),
             ["A1: the parent Z is not in the data"]),
            ("an item above itself", lambda d, i, s: i["B"].update(parent="B2"),
             ["B: above itself", "B2: above itself"]),
            ("an item that is its own parent", lambda d, i, s: i["C1"].update(parent="C1"), ["C1: above itself"]),
            ("comes after an item that is not there", lambda d, i, s: i["B3"].update(after=["B1", "Z"]),
             ["B3: comes after Z, which is not in the data"]),
            ("comes after itself", lambda d, i, s: i["B3"].update(after=["B3"]), ["B3: comes after itself"]),
            ("a step under an item", lambda d, i, s: i["A"].update(step="build"),
             ["A: a step that is not a frame under the goal"]),
            ("a step that is not a frame", lambda d, i, s: i["S1"].pop("frame"),
             ["S1: a step that is not a frame under the goal", "準備01: its branch S1 is not a frame with children"]),
            ("a frame with nothing in it", lambda d, i, s: i["C1"].update(frame=True), ["C1: a frame with nothing in it"]),
            ("a session in an item without children", lambda d, i, s: s["速さ01"].update(home="C1"),
             ["速さ01: its branch C1 is not a frame with children"]),
            ("a session in an item that is not a frame", lambda d, i, s: s["速さ01"].update(home="B3"),
             ["速さ01: its branch B3 is not a frame with children"]),
            ("a session in an item that is not there", lambda d, i, s: s["速さ01"].update(home="Z"),
             ["速さ01: its branch Z is not a frame with children"]),
            ("a session that updated an item that is not there", lambda d, i, s: s["速さ01"].update(updated=["Z"]),
             ["速さ01: updated Z, which is not in the data"]),
            ("a session that carried an item that is not there", lambda d, i, s: s["速さ01"].update(carried=["Z"]),
             ["速さ01: updated Z, which is not in the data"]),
            ("a list above the diagram", lambda d, i, s: d["top"]["ready"].append("検索05"),
             ["top ready: 検索05 is not in the data"]),
            ("a list of sessions above the diagram", lambda d, i, s: d["top"]["stalled"].append("A1"),
             ["top stalled: A1 is not in the data"]),
            ("a finding about a record that is not there", lambda d, i, s: d["findings"][0].update(id="Z"),
             ["finding evidence-none: Z is not in the data"]),
            ("an item twice", lambda d, i, s: d["items"].append(dict(i["C1"])), ["an item ID is there twice"]),
            ("a session twice", lambda d, i, s: d["sessions"].append(dict(s["速さ01"])), ["a session ID is there twice"]),
            ("a value that JSON cannot hold as it is", lambda d, i, s: i["C1"].update(after=("C2",)),
             ["JSON does not give the same data back"]),
        ]
        for name, change, expected in cases:
            with self.subTest(name):
                self.assertEqual(broken(change), expected)
        self.assertEqual(broken(lambda d, i, s: None), [])


class Mended(DemoCopy):
    """What the data does with records that a page could not walk."""

    def data_of(self, *changes) -> tuple[dict, dict, dict]:
        root = self.fresh()
        for change in changes:
            change(root)
        d = made(root)
        self.assertEqual(unsound(d), [])
        return d, by_id(d["items"]), by_id(d["sessions"])

    def test_items_on_a_loop_of_parents_hang_under_the_goal(self) -> None:
        d, items, _ = self.data_of(edit(I + "B.md", 'parent: "[[S3]]"', 'parent: "[[B2]]"'))
        self.assertEqual([items[name]["parent"] for name in ("B", "B2", "B1", "B2-2")], [None, None, "B", "B2"])
        self.assertIn(("parent-cycle", "B"), [(f["code"], f.get("id")) for f in d["findings"]])

    def test_an_item_that_is_its_own_parent_hangs_under_the_goal(self) -> None:
        _, items, _ = self.data_of(edit(I + "C1.md", 'parent: "[[C]]"', 'parent: "[[C1]]"'))
        self.assertIsNone(items["C1"]["parent"])
        self.assertEqual(items["C2"]["parent"], "C")

    def test_an_item_whose_parent_is_not_there_hangs_under_the_goal(self) -> None:
        _, items, _ = self.data_of(edit(I + "C1.md", 'parent: "[[C]]"', 'parent: "[[Z9]]"'))
        self.assertIsNone(items["C1"]["parent"])
        self.assertNotIn("frame", items["C1"])

    def test_what_must_come_first_is_only_what_is_there(self) -> None:
        _, items, _ = self.data_of(edit(I + "B3.md", 'after: ["[[B1]]", "[[B2]]"]',
                                        'after: ["[[B1]]", "[[Z9]]", "[[B3]]", "[[B1]]"]'))
        self.assertEqual(items["B3"]["after"], ["B1"])

    def test_a_step_is_a_step_only_under_the_goal(self) -> None:
        _, items, _ = self.data_of(edit(I + "A.md", "status: doing\n", "status: doing\nstep: build\n"),
                                   edit(I + "C1.md", "status: done\n", "status: done\nstep: build\n"))
        self.assertNotIn("step", items["A"])
        self.assertEqual([name for name in ("step", "frame") if name in items["C1"]], [])
        self.assertEqual(items["S3"]["step"], "build")

    def test_an_item_with_grandchildren_is_a_frame(self) -> None:
        """A2 has 1 child and no session. With an item under that child, A2 is a frame; the child is a box."""
        _, items, _ = self.data_of(write(I + "A2-1-1.md", ADDED.format(id="A2-1-1", parent="A2-1", session="-")))
        self.assertEqual([items[name].get("frame") for name in ("A2", "A2-1", "A2-1-1")], [True, None, None])

    def test_items_are_in_the_order_of_their_ids_whatever_the_file_is_called(self) -> None:
        d, _, _ = self.data_of(write(I + "Z1.md", ADDED.format(id="A0", parent="A", session="-")),
                               write(I + "A10.md", ADDED.format(id="A10", parent="A", session="-")))
        listed = [i["id"] for i in d["items"]]
        self.assertEqual(listed[:3], ["A", "A0", "A1"])
        self.assertEqual(listed[listed.index("A5"):][:2], ["A5", "A10"])

    def test_a_choice_is_marked_only_by_the_value_of_the_format(self) -> None:
        _, items, _ = self.data_of(edit(I + "D2.md", "pick: one", "pick: two"))
        self.assertNotIn("pick", items["D2"])

    def test_the_memo_of_a_line_is_a_question_or_a_reason_only_by_the_status(self) -> None:
        """A4 is in progress: the 2 parts after its last line are a memo. 取込03 wrote 2 lines on A4 and is listed once."""
        _, items, sessions = self.data_of(edit(I + "A4.md", A4_LAST, A4_LAST + " | 一つめ | 二つめ\n"
                                               "- 2026-11-12T09:40+09:00 取込03 doing"))
        self.assertEqual([name for name in ("question", "recommendation", "reason") if name in items["A4"]], [])
        self.assertEqual(items["A4"]["history"][-2]["memo"], ["一つめ", "二つめ"])
        self.assertEqual(sessions["取込03"]["updated"], ["A4", "A4-2", "A5"])

    def test_the_question_stays_when_the_item_is_carried_over_after_it(self) -> None:
        _, items, _ = self.data_of(edit(I + "A5.md", A5_ASK, A5_ASK + "\n- 2026-11-12T10:30+09:00 取込03 carry"))
        self.assertEqual(items["A5"]["question"], "古い版の文書も検索に出すか")
        self.assertTrue(items["A5"]["recommendation"].endswith(A5_ASK))

    def test_a_reason_in_2_parts_is_joined(self) -> None:
        reason = "応答が 0.4 秒から 1.9 秒に延びた"
        _, items, _ = self.data_of(edit(I + "B6.md", reason, reason + " | 測った条件は docs/bench.md"))
        self.assertEqual(items["B6"]["reason"], reason + "｜測った条件は docs/bench.md")
        self.assertEqual([name for name in ("question", "recommendation") if name in items["B6"]], [])

    def test_a_session_file_that_cannot_be_read_is_not_drawn(self) -> None:
        """`now` does not show it either. The finding about the file names no record: there is none in the data."""
        d, _, sessions = self.data_of(edit(S + "速さ01.md", "---\n", ""))
        self.assertNotIn("速さ01", sessions)
        self.assertEqual(len(d["sessions"]), 15)
        self.assertEqual([f.get("id") for f in d["findings"] if f["path"] == S + "速さ01.md"], [None])

    def test_the_artifacts_are_the_files_under_the_folder_of_the_item(self) -> None:
        """A folder is not a file. A folder whose name is the ID in another Unicode form belongs to the item."""
        apart = unicodedata.normalize("NFD", "ガ1")
        self.assertNotEqual(apart, "ガ1")
        _, items, _ = self.data_of(write("branchrail/artifacts/A5/画面/a.png", "x"),
                                   write(I + "ガ1.md", ADDED.format(id="ガ1", parent="A", session="-")),
                                   write(f"branchrail/artifacts/{apart}/表.md", "x"))
        self.assertEqual(items["A5"]["artifacts"], ["A5/古い版が上位に入った質問.md", "A5/画面/a.png"])
        self.assertEqual(items["ガ1"]["artifacts"], [f"{apart}/表.md"])

    def test_the_files_in_a_folder_of_by_products_are_artifacts_of_the_data_by_name(self) -> None:
        """`show` prints such a folder as 1 line. The data of the diagram is as it was."""
        _, items, _ = self.data_of(write("branchrail/artifacts/A5/_shots/a.png", "x"),
                                   write("branchrail/artifacts/A5/tools/__pycache__/run.pyc", "x"))
        self.assertEqual(items["A5"]["artifacts"], ["A5/_shots/a.png", "A5/tools/__pycache__/run.pyc",
                                                    "A5/古い版が上位に入った質問.md"])

    def test_a_file_that_cannot_be_read_is_still_drawn(self) -> None:
        """Its ID is the name of the file. Line 1 of such a file is a field, not the purpose."""
        d, items, _ = self.data_of(edit(I + "B3.md", "---\n", ""))
        self.assertEqual(items["B3"], {"id": "B3", "parent": None, "title": "", "status": "", "frame": True})
        self.assertEqual([items[name]["parent"] for name in ("B3-1", "B3-2")], ["B3", "B3"])
        self.assertIn(("frontmatter-missing", "B3"), [(f["code"], f.get("id")) for f in d["findings"]])

    def test_of_2_records_with_the_same_id_the_first_is_drawn(self) -> None:
        d, items, sessions = self.data_of(
            write(I + "C1x.md", ADDED.format(id="C1", parent="E", session="運用02")),
            write(S + "速さ01x.md", STARTED_AT.format(id="速さ01", started="2026-11-12T09:00+09:00")))
        self.assertEqual((items["C1"]["parent"], items["C1"]["status"]), ("C", "done"))
        self.assertEqual((sessions["速さ01"]["title"], sessions["速さ01"]["open"]), ("応答の時間を測る", False))
        self.assertEqual((len(d["items"]), len(d["sessions"])), (52, 16))
        self.assertIn(("id-duplicate", "C1"), [(f["code"], f.get("id")) for f in d["findings"]])

    def test_a_session_is_drawn_in_a_branch_that_has_children_in_the_data(self) -> None:
        """Of 2 files with the ID B9, the session updated the second, which is under C2. The data has the first: C2 is empty."""
        root = self.fresh()
        write(I + "B9.md", ADDED.format(id="B9", parent="A", session="-"))(root)
        write(I + "B9x.md", ADDED.format(id="B9", parent="C2", session="追加01"))(root)
        write(S + "追加01.md", SESSION.format(id="追加01"))(root)
        view = reading.View(records.load(root), "ja", records.parse_time(TODAY))
        self.assertEqual(view.home["追加01"], "C2")
        d = made(root)
        self.assertEqual(unsound(d), [])
        self.assertEqual(by_id(d["sessions"])["追加01"]["home"], "C")
        self.assertEqual(by_id(d["items"])["B9"]["parent"], "A")

    def test_a_step_without_items_is_a_frame(self) -> None:
        root = self.fresh()
        for path in (root / "branchrail" / "items").glob("S4-*.md"):
            path.unlink()
        d = made(root)
        self.assertEqual(unsound(d), [])
        self.assertTrue(by_id(d["items"])["S4"]["frame"])

    def test_an_item_under_the_goal_that_is_not_a_step(self) -> None:
        """With children it is a frame, like a branch. Without, it is a box."""
        _, items, _ = self.data_of(edit(I + "B3.md", 'parent: "[[B]]"', "parent:"),
                                   edit(I + "C1.md", 'parent: "[[C]]"', "parent:"))
        self.assertEqual([(items[name]["parent"], items[name].get("frame"), items[name].get("step"))
                          for name in ("B3", "C1")], [(None, True, None), (None, None, None)])
        _, items, _ = self.data_of(edit(I + "B.md", 'parent: "[[S3]]"', "parent:"))     # B3 is under B, which is no step
        self.assertEqual([items[name].get("frame") for name in ("B", "B3")], [True, None])

    def test_a_status_added_in_the_settings_has_its_name(self) -> None:
        d, _, _ = self.data_of(write(CONFIG, REVIEW))
        self.assertEqual(d["labels"]["status"]["review"], "確認中")
        self.assertEqual(list(d["labels"]["status"]), [*records.STATUSES, "review"])


class Sessions(DemoCopy):
    def test_the_order_is_the_order_of_time(self) -> None:
        """08:30 at +00:00 is after 17:00 at +09:00, though it sorts before it as text."""
        root = self.fresh()
        for name, started in (("追加02", "2026-11-12T08:30+00:00"), ("追加10", "2026-11-12T17:00+09:00"),
                              ("追加9", "2026-11-12T17:00+09:00"), ("追加01", "きのう")):
            write(S + f"{name}.md", STARTED_AT.format(id=name, started=started))(root)
        d = made(root)
        self.assertEqual(unsound(d), [])
        self.assertEqual([s["id"] for s in d["sessions"]][-5:], ["運用02", "追加9", "追加10", "追加02", "追加01"])
        self.assertIsNone(by_id(d["sessions"])["追加02"]["home"])

    def test_the_days_without_an_update_follow_the_settings_and_the_time(self) -> None:
        root = self.fresh()
        self.assertEqual(made(root)["top"]["stalled"], ["画面02"])
        self.assertEqual(made(root, at=LATER)["top"]["stalled"], ["画面02", "検索05", "検索04", "取込03", "運用02"])
        self.assertEqual(made(root, at=LATER)["top"]["running"], [])
        edit(CONFIG, "stall_days = 3", "stall_days = 1")(root)
        d = made(root)
        self.assertEqual((d["top"]["stalled"], d["top"]["running"]), (["画面02", "検索04"], ["検索05", "取込03", "運用02"]))
        marked = [line.split()[0] for line in part(now(root), "進行中のセッション") if "更新なし" in line]
        self.assertEqual(d["top"]["stalled"], marked)
        closed = [s for s in d["sessions"] if not s["open"]]
        self.assertEqual([s["id"] for s in closed if "idle" in s or "stall" in s], [])


class CurrentSteps(DemoCopy):
    def test_the_current_steps_are_those_that_now_prints(self) -> None:
        """The steps in progress or waiting for a decision, in their order; without one, the first that is not started.
        Negative control: with every step done, there is none."""
        for name, change, steps in (
                ("the demo", both(), ["S3"]),
                ("2 steps in progress", edit(I + "S4.md", "status: todo", "status: doing"), ["S3", "S4"]),
                ("a step waits for a decision", edit(I + "S3.md", "status: doing", "status: ask"), ["S3"]),
                ("none in progress", both(edit(I + "S3.md", "status: doing", "status: todo"),
                                          edit(I + "S1.md", "status: done", "status: todo")), ["S1"]),
                ("every step done", both(edit(I + "S3.md", "status: doing", "status: done"),
                                         edit(I + "S4.md", "status: todo", "status: done")), [])):
            with self.subTest(name):
                root = self.fresh()
                change(root)
                d = made(root)
                self.assertEqual(unsound(d), [])
                self.assertEqual(d["top"]["step"], steps)
                self.assertEqual([line.split()[1] for line in now(root) if line.startswith("現在のステップ: ")], steps)


A5_DECIDED = "- 2026-11-12T11:00+09:00 取込03 doing | 出さない"
D5_ASK = "検索の記録で回数が多い 3 部署"


class Decisions(DemoCopy):
    def decided(self, root: Path, at: str = TODAY) -> list[dict]:
        d = made(root, at=at)
        self.assertEqual(unsound(d), [])
        return d["decisions"]

    def test_the_line_after_a_question_is_a_decision(self) -> None:
        root = self.fresh()
        self.assertEqual(self.decided(root), [])
        edit(I + "A5.md", A5_ASK, A5_ASK + "\n" + A5_DECIDED)(root)
        self.assertEqual(self.decided(root), [{"id": "A5", "time": "2026-11-12T11:00+09:00", "session": "取込03",
                                               "word": "doing", "text": "出さない", "question": "古い版の文書も検索に出すか"}])

    def test_only_those_of_the_last_7_days_and_not_after_the_time_of_the_diagram(self) -> None:
        root = self.fresh()
        edit(I + "A5.md", A5_ASK, A5_ASK + "\n" + A5_DECIDED)(root)
        for at, n in (("2026-11-12T10:59+09:00", 0), ("2026-11-12T11:00+09:00", 1), ("2026-11-19T11:00+09:00", 1),
                      ("2026-11-19T11:01+09:00", 0), ("2026-11-19T02:00+00:00", 1), ("2026-11-19T02:01+00:00", 0)):
            with self.subTest(at):
                self.assertEqual(len(self.decided(root, at)), n)

    def test_the_newest_is_first_and_the_same_minute_is_in_the_order_of_the_items(self) -> None:
        root = self.fresh()
        edit(I + "A5.md", A5_ASK, A5_ASK + "\n" + A5_DECIDED)(root)
        edit(I + "D5.md", D5_ASK, D5_ASK + "\n- 2026-11-09T10:00+09:00 画面02 todo | 3 部署から 1 人ずつ")(root)
        self.assertEqual([(c["id"], c["text"]) for c in self.decided(root)], [("A5", "出さない"), ("D5", "3 部署から 1 人ずつ")])
        edit(I + "D5.md", "2026-11-09T10:00+09:00 画面02 todo", "2026-11-12T02:00+00:00 画面02 todo")(root)   # 11:00 at +09:00
        self.assertEqual([c["id"] for c in self.decided(root)], ["A5", "D5"])
        edit(I + "D5.md", "2026-11-12T02:00+00:00 画面02 todo", "2026-11-12T11:01+09:00 画面02 todo")(root)
        self.assertEqual([c["id"] for c in self.decided(root)], ["D5", "A5"])
        edit(I + "D5.md", "2026-11-12T11:01+09:00 画面02 todo", "2026-11-12T12:00+12:00 画面02 todo")(root)   # 09:00 at +09:00:
        self.assertEqual([c["id"] for c in self.decided(root)], ["A5", "D5"])                                # earlier, and later as text

    def test_what_is_and_what_is_not_a_decision(self) -> None:
        ask = "- 2026-11-12T10:20+09:00 取込03 ask | 古い版の文書も検索に出すか | 推奨は「出さない」。古い版が上位 5 件に入った質問が " + A5_ASK
        for name, lines, wanted in (
                ("a carry between the question and the decision", ["- 2026-11-12T10:30+09:00 取込03 carry", A5_DECIDED],
                 [("doing", "出さない")]),
                ("a question asked again is not a decision", ["- 2026-11-12T10:40+09:00 取込03 ask | もう一度聞く | 推奨は同じ"], []),
                ("the line after the decision is not one", [A5_DECIDED, "- 2026-11-12T11:30+09:00 取込03 hold | 後に回す"],
                 [("doing", "出さない")]),
                ("dropped after a question is a decision, and its reason is the text",
                 ["- 2026-11-12T11:00+09:00 取込03 dropped | 要らない"], [("dropped", "要らない")]),
                ("a decision that says nothing is still one", ["- 2026-11-12T11:00+09:00 取込03 doing"], [("doing", None)]),
                ("2 questions, 2 decisions", [A5_DECIDED, "- 2026-11-12T12:00+09:00 取込03 ask | 版は何で見分けるか | 推奨は日付",
                                              "- 2026-11-12T12:30+09:00 取込03 doing | 日付で見分ける"],
                 [("doing", "日付で見分ける"), ("doing", "出さない")])):
            with self.subTest(name):
                root = self.fresh()
                edit(I + "A5.md", ask, "\n".join([ask, *lines]))(root)
                self.assertEqual([(c["word"], c.get("text")) for c in self.decided(root)], wanted)
        root = self.fresh()                                    # no question before it: a reason, not a decision
        edit(I + "A4.md", A4_LAST, A4_LAST + "\n- 2026-11-12T11:00+09:00 取込03 hold | 後に回す")(root)
        self.assertEqual(self.decided(root), [])


class DecisionsByCommands(Temp):
    def test_decide_and_pick_write_them(self) -> None:
        """The decisions are read from what the 2 commands really write. The alternative that `pick` drops is not a second one."""
        root = self.project()
        by = ["--by", "取込01"]
        for argv in (["edit", "D1", "--pick"], ["ask", "A2", "古い版も出すか", "推奨は出さない", "--at", "2026-11-06T10:00+09:00"],
                     ["ask", "D1", "どちらの案にするか", "推奨は 2 行", "--at", "2026-11-06T10:00+09:00"]):
            self.assertEqual(call(root, *argv, *by)[0], 0, argv)
        self.assertEqual(made(root, at="2026-11-07T09:00+09:00")["decisions"], [])
        for argv in (["decide", "A2", "出さない", "--at", "2026-11-06T10:10+09:00"],
                     ["pick", "D1", "2 行の案を採る", "--keep", "D1-1", "--drop", "D1-2", "--at", "2026-11-06T10:20+09:00"]):
            self.assertEqual(call(root, *argv, *by)[0], 0, argv)
        d = made(root, at="2026-11-07T09:00+09:00")
        self.assertEqual(unsound(d), [])
        self.assertEqual([(c["id"], c["text"], c["question"], c["session"]) for c in d["decisions"]],
                         [("D1", "2 行の案を採る", "どちらの案にするか", "取込01"), ("A2", "出さない", "古い版も出すか", "取込01")])
        self.assertEqual(by_id(d["items"])["D1-2"]["status"], "dropped")


class WorkBelowByCommands(Temp):
    def test_the_items_that_began_with_the_work_below_are_not_work_of_the_session(self) -> None:
        """`set` begins D1, D and S3 with D1-1. The session stays in D1, and its updated items are D1-1 alone.
        A line with the ID of an item that is not below is work on the item itself."""
        root = self.project()
        self.assertEqual(call(root, "set", "D1-1", "doing", "--by", "画面01", "--at", T0)[0], 0)
        self.assertEqual(call(root, "set", "A1", "doing", "--why", "D1-1", "--by", "取込01", "--at", T0)[0], 0)
        d = made(root)
        self.assertEqual(unsound(d), [])
        self.assertEqual([by_id(d["items"])[i]["status"] for i in ("D1", "D", "S3", "A", "A2")],
                         ["doing", "doing", "doing", "doing", "todo"])
        sessions = by_id(d["sessions"])
        self.assertEqual([(s["home"], s["updated"]) for s in (sessions["画面01"], sessions["取込01"])],
                         [("D1", ["D1-1"]), ("A", ["A1"])])


class Guides(DemoCopy):
    def test_the_md_of_the_project_takes_the_place_of_the_one_of_the_skill(self) -> None:
        root = self.fresh()
        write("branchrail/steps/build.md", "# 実装\n\n## 目的\n\nこのプロジェクトの進め方。\n")(root)
        for lang in ("ja", "en"):
            items = by_id(made(root, lang=lang)["items"])
            self.assertEqual(items["S3"]["guide"], {"file": "branchrail/steps/build.md",
                                                    "text": "# 実装\n\n## 目的\n\nこのプロジェクトの進め方。\n"})
        self.assertEqual(items["S2"]["guide"]["file"], "steps/2-design.md")

    def test_a_step_without_an_md_and_an_md_that_cannot_be_opened(self) -> None:
        root = self.fresh()
        view = reading.View(records.load(root), "ja", records.parse_time(TODAY))
        self.assertIsNone(diagram._guide(view, "review"))                       # not 1 of the 4 steps, and no md of its own
        self.assertEqual(diagram._guide(view, "refine")["file"], "steps/4-refine.ja.md")
        write("branchrail/steps/build.md", "# 実装\n")(root)
        view = reading.View(records.load(root), "ja", records.parse_time(TODAY))
        self.assertEqual(diagram._guide(view, "build"), {"file": "branchrail/steps/build.md", "text": "# 実装\n"})
        (root / "branchrail/steps/build.md").unlink()                             # gone after the records were read
        self.assertIsNone(diagram._guide(view, "build"))
        items = by_id(diagram.data(view, [])["items"])
        self.assertNotIn("guide", items["S3"])
        self.assertIn("guide", items["S2"])
        self.assertEqual(unsound({**made(DEMO), "decisions": [{"id": "ZZ"}]}), ["decision: ZZ is not in the data"])


class Findings(unittest.TestCase):
    def test_the_differences_from_git_are_marked(self) -> None:
        extra = (checks.Finding("warning", "worktree-unrecorded", "docsearch-old", {"name": "docsearch-old"}),
                 checks.Finding("warning", "branch-unmerged", S + "速さ01.md", {"branch": "fast", "into": "main"}),
                 checks.Finding("error", "history-lost", I + "A1.md", {"line": "- x"}))
        d = made(DEMO, extra=extra)
        self.assertEqual(unsound(d), [])
        self.assertEqual(d["check"], {"errors": 1, "warnings": 3})
        self.assertEqual([(f["code"], f.get("id"), f.get("git")) for f in d["findings"]], [
            ("evidence-none", "B2-1", None), ("worktree-unrecorded", None, True), ("branch-unmerged", "速さ01", True),
            ("history-lost", "A1", None)])
        self.assertEqual(d["findings"][1]["text"], "ワークツリー `docsearch-old` が、記録にありません（そこで作業したセッションがありません）")


class Documents(DemoCopy):
    def files(self, root: Path) -> list[str]:
        return [doc["file"] for doc in made(root)["docs"]]

    def test_without_a_list_in_the_settings_the_usual_3_are_read(self) -> None:
        root = self.fresh()
        write(CONFIG, 'lang = "ja"\n')(root)
        self.assertEqual(self.files(root), ["branchrail/goal.md", "CLAUDE.md"])
        write("README.md", "# 読むもの\n")(root)
        write("AGENTS.md", "# 決まり\n")(root)
        self.assertEqual(self.files(root), ["branchrail/goal.md", "CLAUDE.md", "AGENTS.md", "README.md"])
        (root / "CLAUDE.md").unlink()
        self.assertEqual(self.files(root), ["branchrail/goal.md", "AGENTS.md", "README.md"])

    def test_a_list_in_the_settings_takes_their_place(self) -> None:
        root = self.fresh()
        write("README.md", "# 読むもの\n")(root)
        self.assertEqual(self.files(root), ["branchrail/goal.md", "CLAUDE.md", "docs/design.md"])

    def test_a_file_that_is_not_there_or_listed_twice(self) -> None:
        root = self.fresh()
        write(CONFIG, 'lang = "ja"\ndocs = ["nope.md", "CLAUDE.md", "branchrail/goal.md", "CLAUDE.md", "docs"]\n')(root)
        self.assertEqual(self.files(root), ["branchrail/goal.md", "CLAUDE.md"])

    def test_a_file_outside_the_project_is_not_read(self) -> None:
        root = self.fresh()
        (root.parent / "outside.md").write_text("外の文書\n", encoding="utf-8")
        write(CONFIG, f'lang = "ja"\ndocs = ["../outside.md", "{(root.parent / "outside.md").as_posix()}", '
                      '"CLAUDE.md"]\n')(root)
        self.assertTrue((root / "../outside.md").is_file())
        self.assertEqual(self.files(root), ["branchrail/goal.md", "CLAUDE.md"])

    def test_a_file_that_cannot_be_opened_is_left_out(self) -> None:
        root = self.fresh()
        hold("CLAUDE.md")(root)
        with mock.patch.object(records, "READ_TRIES", 2):
            self.assertEqual(self.files(root), ["branchrail/goal.md", "docs/design.md"])

    def test_without_a_goal_file(self) -> None:
        root = self.fresh()
        (root / "branchrail" / "goal.md").unlink()
        d = made(root)
        self.assertEqual((d["goal"], [doc["file"] for doc in d["docs"]]), ("", ["CLAUDE.md", "docs/design.md"]))


class Texts(DemoCopy):
    """The md artifacts that the page shows whole when the alternatives of D2 are compared."""

    def texts(self, *changes) -> tuple[dict, dict]:
        """The texts in the data, by item (only the items that have some), and the items."""
        root = self.fresh()
        for change in changes:
            change(root)
        d = made(root)
        self.assertEqual(unsound(d), [])
        return {i["id"]: i["texts"] for i in d["items"] if "texts" in i}, by_id(d["items"])

    def test_the_short_md_files_of_the_alternatives_and_of_the_items_below_them(self) -> None:
        """Up to 4,000 characters. In kana these are 12,001 bytes, more than 4,000."""
        exactly = "あ" * (diagram.TEXT_LIMIT - 1) + "\n"
        found, items = self.texts(write(A + "D2-1/表.md", TABLE), write(A + "D2-2/表.md", OTHER_TABLE),
                                  write(I + "D2-1-1.md", ADDED.format(id="D2-1-1", parent="D2-1", session="-")),
                                  write(A + "D2-1-1/下の項目.md", "# 下の項目\n"),
                                  write(A + "D2-2/ちょうど.md", exactly), write(A + "D2-2/大文字.MD", "- 一つ目\n"))
        self.assertEqual(len(exactly), 4000)
        self.assertEqual(found, {"D2-1": {"D2-1/表.md": TABLE}, "D2-1-1": {"D2-1-1/下の項目.md": "# 下の項目\n"},
                                 "D2-2": {"D2-2/ちょうど.md": exactly, "D2-2/大文字.MD": "- 一つ目\n", "D2-2/表.md": OTHER_TABLE}})
        self.assertEqual(items["D2-1"]["artifacts"], ["D2-1/結果の画面 2 行.svg", "D2-1/表.md"])     # listed as before

    def test_what_is_shown_by_its_name_only(self) -> None:
        """Negative controls. The files are still artifacts: their names are shown."""
        over = "あ" * diagram.TEXT_LIMIT + "\n"
        not_utf8 = lambda root: (root / A / "D2-2" / "シフト.md").write_bytes("# 表\n".encode("cp932"))     # noqa: E731
        found, items = self.texts(write(A + "D2-1/長い.md", over), write(A + "D2-1/とても長い.md", "a" * 20000),
                                  write(A + "D2-1/表.csv", "a,b\n1,2\n"), write(A + "D2-1/表.md.txt", TABLE), not_utf8,
                                  write(A + "D2/親の表.md", TABLE))
        self.assertEqual(found, {})
        # of the 2 that are too long the page has the number of their characters, to say why it shows only their names
        self.assertEqual(items["D2-1"]["long"], {"D2-1/とても長い.md": [20000, "long"], "D2-1/長い.md": [4001, "long"]})
        self.assertNotIn("long", items["D2-2"])
        self.assertEqual(len(items["D2-1"]["artifacts"]) + len(items["D2-2"]["artifacts"]) + len(items["D2"]["artifacts"]), 8)
        self.assertEqual(items["A5"]["artifacts"], ["A5/古い版が上位に入った質問.md"])       # not an alternative
        self.assertNotIn("texts", items["A5"])
        demo = made(DEMO)
        self.assertEqual([i["id"] for i in demo["items"] if "texts" in i], [])

    def test_the_md_files_of_1_alternative_are_in_the_data_up_to_12000_characters_together(self) -> None:
        """In the order of the items (the alternative, then the items below it) and of their files. Positive controls: the 4th
        file of D2-1 would make 14,000 characters, and the 2nd file of the item below it 12,500. Negative controls: the 1st
        file of the item below D2-1 still fits after it, and D2-2, whose 3 files are 10,500 characters, has all of them."""
        part = "い" * 3499 + "\n"
        found, items = self.texts(*(write(A + f"D2-1/メモ{i}.md", part) for i in range(1, 5)),
                                  write(I + "D2-1-1.md", ADDED.format(id="D2-1-1", parent="D2-1", session="-")),
                                  write(A + "D2-1-1/下1.md", "う" * 999 + "\n"), write(A + "D2-1-1/下2.md", "え" * 999 + "\n"),
                                  *(write(A + f"D2-2/メモ{i}.md", part) for i in range(1, 4)))
        self.assertEqual(diagram.TEXTS_LIMIT, 12000)
        self.assertEqual(sorted(found["D2-1"]), ["D2-1/メモ1.md", "D2-1/メモ2.md", "D2-1/メモ3.md"])
        self.assertEqual(items["D2-1"]["long"], {"D2-1/メモ4.md": [3500, "over"]})
        self.assertEqual(found["D2-1-1"], {"D2-1-1/下1.md": "う" * 999 + "\n"})
        self.assertEqual(items["D2-1-1"]["long"], {"D2-1-1/下2.md": [1000, "over"]})
        self.assertEqual(sorted(found["D2-2"]), ["D2-2/メモ1.md", "D2-2/メモ2.md", "D2-2/メモ3.md"])
        self.assertNotIn("long", items["D2-2"])
        self.assertEqual(made(DEMO)["text_limits"], [4000, 12000])

    def test_an_md_behind_a_link_that_leads_out_of_the_project_is_shown_by_its_name_only(self) -> None:
        """Positive control. The page may be handed to others: a text from outside the project stays out of it."""
        root = self.fresh()
        outside = root.parent / "outside"
        write("表.md", TABLE)(outside)
        md = link_md(root / A / "D2-1" / "外の表.md", outside / "表.md")
        if md is None:
            self.skipTest("this computer makes no link")
        write(A + "D2-1/表.md", OTHER_TABLE)(root)
        self.assertEqual(md.read_text(encoding="utf-8"), TABLE)                # the link leads to the text
        d = made(root)
        self.assertEqual(unsound(d), [])
        item = by_id(d["items"])["D2-1"]
        self.assertIn(md.relative_to(root / A).as_posix(), item["artifacts"])  # the file is still an artifact
        self.assertEqual(item["texts"], {"D2-1/表.md": OTHER_TABLE})
        self.assertNotIn("0.42", json.dumps(d, ensure_ascii=False))            # the value of the table outside

    def test_an_md_behind_a_link_to_a_file_of_the_project_has_its_text(self) -> None:
        """Negative control: the link leads out of the records folder, and stays in the project."""
        root = self.fresh()
        write("notes/表.md", TABLE)(root)
        md = link_md(root / A / "D2-1" / "中の表.md", root / "notes" / "表.md")
        if md is None:
            self.skipTest("this computer makes no link")
        found = {i["id"]: i["texts"] for i in made(root)["items"] if "texts" in i}
        self.assertEqual(found, {"D2-1": {md.relative_to(root / A).as_posix(): TABLE}})

    def test_the_md_files_of_a_records_folder_that_is_a_link_have_their_texts(self) -> None:
        """Negative control: the records are kept outside the project, behind a link named `branchrail`."""
        root = self.fresh()
        write(A + "D2-1/表.md", TABLE)(root)
        kept = root.parent / "kept"
        shutil.move(str(root / "branchrail"), str(kept))
        if not link_folder(root / "branchrail", kept):
            self.skipTest("this computer makes no link to a folder")
        self.assertFalse((root / A / "D2-1" / "表.md").resolve().is_relative_to(root.resolve()))
        found = {i["id"]: i["texts"] for i in made(root)["items"] if "texts" in i}
        self.assertEqual(found, {"D2-1": {"D2-1/表.md": TABLE}})

    def test_the_alternatives_of_a_wrong_mark_have_no_texts(self) -> None:
        found, _ = self.texts(edit(I + "D2.md", "pick: one", "pick: two"), write(A + "D2-1/表.md", TABLE))
        self.assertEqual(found, {})
        found, _ = self.texts(write(A + "D2-1/表.md", TABLE))
        self.assertEqual(found, {"D2-1": {"D2-1/表.md": TABLE}})

    def test_a_text_cannot_end_the_data_or_start_html(self) -> None:
        root = self.fresh()
        write(A + "D2-1/表.md", TABLE + NASTY + "\u2028\n")(root)
        d = made(root)
        html = diagram.page(TEMPLATE, d)
        inside = html[html.index(OPEN) + len(OPEN):html.rindex("</script>")]
        for char in ("<", ">", "&", "\u2028"):
            self.assertNotIn(char, inside, repr(char))
        self.assertEqual((html.count("<script"), html.count("</script>")), (1, 1))
        self.assertEqual(by_id(held(html)["items"])["D2-1"]["texts"], {"D2-1/表.md": TABLE + NASTY + "\u2028\n"})


class ComparisonPages(DemoCopy):
    """The comparison page of an item in the data: `page` is its place among the artifacts, and `page_asks` is there
    while the item waits for a decision on the question of that page. A5 of the demo waits on the question of PAGE_DATA."""

    def pages(self, root: Path) -> dict[str, tuple]:
        """The 2 fields, by item: only the items that have one of them."""
        d = made(root)
        self.assertEqual(unsound(d), [])
        return {i["id"]: (i.get("page"), i.get("page_asks")) for i in d["items"] if "page" in i or "page_asks" in i}

    def test_an_item_with_a_page_names_it_and_says_that_it_waits_on_its_question(self) -> None:
        root = self.fresh()
        self.assertEqual(self.pages(root), {})                      # negative control: the demo has no data of a page
        page_data()(root)
        self.assertEqual(self.pages(root), {"A5": ("A5/comparison.html", True)})
        self.assertEqual(by_id(made(root)["items"])["A5"]["artifacts"],                # the list of the artifacts is as before
                         ["A5/comparison.toml", "A5/古い版が上位に入った質問.md"])

    def test_build_writes_the_page_that_the_data_names(self) -> None:
        root = self.fresh()
        page_data()(root)
        self.assertFalse((root / A / "A5" / "comparison.html").exists())
        self.assertEqual(call(root, "build", "--at", TODAY)[0], 0)
        html = (root / "branchrail" / "_out" / "map.html").read_text(encoding="utf-8")
        item = by_id(held(html)["items"])["A5"]
        self.assertEqual((item["page"], item["page_asks"]), ("A5/comparison.html", True))
        self.assertTrue((root / "branchrail" / "artifacts" / item["page"]).is_file())
        with mock.patch.object(diagram.comparison, "made", wraps=diagram.comparison.made) as made_pages:
            self.assertEqual(call(root, "build", "--at", TODAY)[0], 0)
        self.assertEqual(made_pages.call_count, 1)                  # the pages are made once for the links and the files

    def test_data_with_a_mistake_names_no_page_even_beside_a_page_made_before(self) -> None:
        """A page that is left as it is may say what is no longer so. Negative control: the data without the mistake."""
        root = self.fresh()
        page_data()(root)
        self.assertEqual(call(root, "build", "--at", TODAY)[0], 0)
        self.assertTrue((root / A / "A5" / "comparison.html").is_file())
        for name, broken in (("nothing is recommended", page_data("recommended = true\n", "")),
                             ("not TOML", page_data('choose = "one"', "choose = one")),
                             ("a source that is not there", page_data('source = "branchrail/artifacts/A5/古い版が上位に入った質問.md"',
                                                                     'source = "docs/無い.md"'))):
            with self.subTest(name):
                broken(root)
                self.assertEqual(self.pages(root), {})
                self.assertTrue((root / A / "A5" / "comparison.html").is_file())
        page_data()(root)
        self.assertEqual(self.pages(root), {"A5": ("A5/comparison.html", True)})

    def test_the_page_of_a_decided_question_stays_and_does_not_ask(self) -> None:
        root = self.fresh()
        page_data()(root)
        by = ["--by", "取込03"]
        self.assertEqual(call(root, "decide", "A5", "出さない", "--at", "2026-11-12T12:00+09:00", *by)[0], 0)
        self.assertEqual(self.pages(root), {"A5": ("A5/comparison.html", None)})
        # asked something else: the page is that of the question before, which is decided
        self.assertEqual(call(root, "ask", "A5", "古い版を、いつまで残すか", "推奨は 1 年", "--at", "2026-11-12T12:10+09:00", *by)[0], 0)
        self.assertEqual(self.pages(root), {"A5": ("A5/comparison.html", None)})
        self.assertEqual(by_id(made(root)["items"])["A5"]["question"], "古い版を、いつまで残すか")
        # that one is decided too, and the question of the page is asked again: the item waits on it
        self.assertEqual(call(root, "decide", "A5", "1 年", "--at", "2026-11-12T12:15+09:00", *by)[0], 0)
        self.assertEqual(self.pages(root), {"A5": ("A5/comparison.html", None)})
        self.assertEqual(call(root, "ask", "A5", "古い版の文書も検索に出すか", "推奨は「出さない」", "--at", "2026-11-12T12:20+09:00", *by)[0], 0)
        self.assertEqual(self.pages(root), {"A5": ("A5/comparison.html", True)})

    def test_of_2_records_with_the_same_id_the_page_is_that_of_the_one_that_is_drawn(self) -> None:
        """The second record is decided, the first waits: the item that is drawn waits on the question of the page."""
        root = self.fresh()
        page_data()(root)
        first = (root / I / "A5.md").read_text(encoding="utf-8")
        second = first.replace("status: ask", "status: todo") + "- 2026-11-12T12:00+09:00 取込03 todo | 出さない\n"
        self.assertNotEqual(first, second)
        write(I + "A5 の写し.md", second)(root)
        project = records.load(root)
        self.assertEqual([(i.id, i.status) for i in project.items if i.id == "A5"], [("A5", "ask"), ("A5", "todo")])
        self.assertEqual(self.pages(root), {"A5": ("A5/comparison.html", True)})


# ---------------------------------------------------------------- the page

class Page(unittest.TestCase):
    def test_the_data_goes_into_the_slot(self) -> None:
        d = made(DEMO)
        html = diagram.page(TEMPLATE, d)
        self.assertTrue(html.startswith("<!doctype html>\n<title>t</title>\n" + OPEN + '{"lang":"ja",'))
        self.assertTrue(html.endswith("</script>\n<p>after</p>\n"))
        self.assertEqual(held(html), d)
        self.assertIn("社内の文書を、言い換えても 1 秒で見つかる検索にする。", html)       # written as it is, not as \\uXXXX

    def test_a_text_cannot_end_the_data_or_start_html(self) -> None:
        d = {"title": NASTY, "text": "a\u2028b\u2029c", "nested": [{"k<": ">&"}]}
        html = diagram.page(TEMPLATE, d)
        inside = html[html.index(OPEN) + len(OPEN):html.rindex("</script>")]
        for char in ("<", ">", "&", "\u2028", "\u2029"):
            self.assertNotIn(char, inside, repr(char))
        self.assertEqual((html.count("<script"), html.count("</script>")), (1, 1))
        self.assertEqual(held(html), d)
        self.assertIn(r"\u003c/script\u003e", inside)

    def test_a_template_needs_exactly_1_slot(self) -> None:
        for name, template in (("none", "<p>no place</p>"), ("2", TEMPLATE + diagram.SLOT),
                               ("another id", TEMPLATE.replace("branchrail-data", "data"))):
            with self.subTest(name):
                with self.assertRaises(diagram.NoSlot):
                    diagram.page(template, {})


class Build(DemoCopy):
    def setUp(self) -> None:
        super().setUp()
        self.template = Path(self._tmp.name) / "template.html"
        self.template.write_text(TEMPLATE, encoding="utf-8", newline="\n")
        patcher = mock.patch.object(diagram, "TEMPLATE", self.template)
        patcher.start()
        self.addCleanup(patcher.stop)

    def out(self, root: Path) -> Path:
        return root / "branchrail" / "_out" / "map.html"

    def test_it_writes_the_page_and_its_stamp_and_says_where_the_page_is(self) -> None:
        root = self.fresh()
        before = snapshot(root)
        self.assertEqual(call(root, "build", "--at", TODAY), (0, "図: branchrail/_out/map.html\n", ""))
        html = self.out(root).read_text(encoding="utf-8")
        self.assertEqual(unstamped(held(html)), made(root))
        self.assertEqual(list(held(html))[-1], "stamp")
        self.assertEqual(html, diagram.page(TEMPLATE, {**made(root), "stamp": held(html)["stamp"]}))
        after = snapshot(root)
        self.assertEqual(sorted(set(after) - set(before)),          # the lock: the files are written while it is held
                         ["branchrail/_out/map.built.js", "branchrail/_out/map.html", "branchrail/_out/map.lock"])
        self.assertEqual({name: after[name] for name in before}, before)
        self.assertEqual(list((root / "branchrail" / "_out" / "tmp").iterdir()), [])

    def stamp_of(self, root: Path, *argv: str, lang: str = "ja") -> str:
        """Build, and give the stamp. It is in the page and, as 1 line of script, in the file beside the page."""
        self.assertEqual(call(root, "build", *argv, lang=lang)[0], 0)
        stamp = held(self.out(root).read_text(encoding="utf-8"))["stamp"]
        self.assertRegex(stamp, r"^[0-9a-f]{16}$")
        self.assertEqual(self.out(root).with_name("map.built.js").read_bytes().decode("utf-8"),
                         'window.branchrailBuilt&&window.branchrailBuilt("' + stamp + '");\n')
        return stamp

    def test_the_stamp_is_the_same_for_the_same_diagram_and_another_for_another(self) -> None:
        root = self.fresh()
        first = self.stamp_of(root, "--at", TODAY)
        self.assertEqual(first, diagram.stamp(TEMPLATE, made(root)))
        self.assertEqual(self.stamp_of(root, "--at", TODAY), first)                    # made again from the same records
        self.assertEqual(self.stamp_of(root, "--at", "2026-11-13T09:01+09:00"), first)     # 1 minute later: the same map
        edit(I + "C2.md", "title: ", "title: 直した ")(root)
        changed = self.stamp_of(root, "--at", TODAY)
        self.assertNotEqual(changed, first)                                            # 1 word of 1 record
        self.template.write_text(TEMPLATE + "<p>a new version of the page</p>\n", encoding="utf-8", newline="\n")
        self.assertNotIn(self.stamp_of(root, "--at", TODAY), (first, changed))         # the same records in another template
        self.assertNotEqual(self.stamp_of(root, "--at", TODAY, lang="en"), self.stamp_of(root, "--at", TODAY))

    def test_the_stamp_is_written_after_the_page(self) -> None:
        """A page that reads the new stamp loads the diagram again: the new diagram must be there by then."""
        root = self.fresh()
        with mock.patch.object(store, "write_text", wraps=store.write_text) as write_text:
            self.assertEqual(call(root, "build", "--at", TODAY)[0], 0)
        self.assertEqual([args[1].name for args, _ in write_text.call_args_list], ["map.html", "map.built.js"])
        self.assertEqual({args[1].parent for args, _ in write_text.call_args_list}, {root / "branchrail" / "_out"})

    def test_a_stamp_that_cannot_be_written_stops_build_and_says_so(self) -> None:
        root = self.fresh()
        real = store.write_text

        def only_the_page(records_dir: Path, path: Path, text: str) -> None:
            if path.name != "map.html":
                raise PermissionError("held open")
            real(records_dir, path, text)

        with mock.patch.object(store, "write_text", side_effect=only_the_page):
            code, out, err = call(root, "build")
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, "中断しました。図を branchrail/_out/map.html に書けませんでした: PermissionError: held open\n")

    def test_it_is_made_again_from_the_records_as_they_are(self) -> None:
        root = self.fresh()
        self.assertEqual(call(root, "build", "--at", TODAY)[0], 0)
        self.assertNotIn("carried", by_id(held(self.out(root).read_text(encoding="utf-8"))["items"])["C2"])
        edit(I + "C2.md", "status: todo", "status: doing")(root)
        self.assertEqual(call(root, "build", "--at", LATER)[0], 0)
        again = held(self.out(root).read_text(encoding="utf-8"))
        self.assertEqual((by_id(again["items"])["C2"]["status"], again["built"]), ("doing", LATER))
        self.assertEqual(again["top"]["ready"], ["E3"])
        self.assertIn(("history-none", "C2"), [(f["code"], f.get("id")) for f in again["findings"]])

    def test_the_language_is_the_one_of_the_settings_or_of_the_command(self) -> None:
        root = self.fresh()
        self.assertEqual(call(root, "build", lang="en"), (0, "Map: branchrail/_out/map.html\n", ""))
        self.assertEqual(held(self.out(root).read_text(encoding="utf-8"))["labels"]["carry"], "carried over")
        args = mock.Mock(root=str(root), lang=None, at=TODAY, open=False)
        with mock.patch.dict("os.environ", {"LC_ALL": "en_US.UTF-8"}):      # a computer set to English: the settings decide
            self.assertEqual(diagram.build(args), (0, ["図: branchrail/_out/map.html"], []))
        self.assertEqual(held(self.out(root).read_text(encoding="utf-8"))["lang"], "ja")

    def test_a_text_of_the_records_stays_text(self) -> None:
        root = self.fresh()
        path = root / I / "B3.md"
        text = path.read_text(encoding="utf-8")
        path.write_text(re.sub(r"^title: .*$", lambda _: "title: " + NASTY, text, flags=re.M)
                        + "\n" + NASTY + "\n", encoding="utf-8", newline="\n")
        write("CLAUDE.md", f"# 決まり\n{NASTY}\na\u2028b\n")(root)
        self.assertEqual(call(root, "build", "--at", TODAY)[0], 0)
        html = self.out(root).read_text(encoding="utf-8")
        self.assertEqual((html.count("<script"), html.count("</script>"), html.count("<!--")), (1, 1, 0))
        self.assertNotIn("\u2028", html)
        d = held(html)
        self.assertEqual(by_id(d["items"])["B3"]["title"], NASTY)
        self.assertEqual(d["docs"][1]["text"], f"# 決まり\n{NASTY}\na\u2028b\n")
        self.assertEqual(unstamped(d), made(root))

    def test_the_differences_from_git_go_into_the_page(self) -> None:
        root = self.fresh()
        extra = [checks.Finding("warning", "worktree-unrecorded", "docsearch-old", {"name": "docsearch-old"})]
        with mock.patch.object(outside, "run", return_value=extra):
            self.assertEqual(call(root, "build", "--at", TODAY)[0], 0)
        d = held(self.out(root).read_text(encoding="utf-8"))
        self.assertEqual([(f["code"], f.get("git")) for f in d["findings"]],
                         [("evidence-none", None), ("worktree-unrecorded", True)])
        self.assertEqual(d["check"], {"errors": 0, "warnings": 2})

    def test_without_the_template_it_stops(self) -> None:
        root = self.fresh()
        self.template.unlink()
        code, out, err = call(root, "build")
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, f"中断しました。図のひな形がありません: {self.template.as_posix()}\n")
        self.assertFalse(self.out(root).exists())

    def test_with_a_template_without_its_1_slot_it_stops(self) -> None:
        root = self.fresh()
        for text in ("<p>no place</p>", TEMPLATE + diagram.SLOT):
            self.template.write_text(text, encoding="utf-8")
            self.assertEqual(stop_key(root, "build"), "build-no-slot")
            self.assertFalse(self.out(root).exists())

    def test_when_the_file_cannot_be_written_it_says_so(self) -> None:
        root = self.fresh()
        with mock.patch.object(store, "write_text", side_effect=PermissionError("held open")):
            code, out, err = call(root, "build")
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, "中断しました。図を branchrail/_out/map.html に書けませんでした: PermissionError: held open\n")

    def test_open_shows_the_page_in_the_browser(self) -> None:
        root = self.fresh()
        shown: list[str] = []
        with mock.patch.object(diagram, "OPEN", lambda url: shown.append(url) or True):
            self.assertEqual(call(root, "build", "--at", TODAY), (0, "図: branchrail/_out/map.html\n", ""))
            self.assertEqual(shown, [])                                    # only when it is asked for
            self.assertEqual(call(root, "build", "--open", "--at", TODAY),
                             (0, "図: branchrail/_out/map.html（ブラウザで開きました）\n", ""))
            self.assertEqual(call(root, "build", "--open", lang="en"),
                             (0, "Map: branchrail/_out/map.html (opened in the browser)\n", ""))
        self.assertEqual(shown, [self.out(root).as_uri()] * 2)
        self.assertTrue(shown[0].startswith("file:///"))
        self.assertEqual(held(self.out(root).read_text(encoding="utf-8"))["lang"], "en")     # made before it is shown

    def test_when_the_browser_cannot_be_opened_it_says_which_file_to_open(self) -> None:
        root = self.fresh()
        place = self.out(root).as_posix()
        for browser in (mock.Mock(return_value=False), mock.Mock(side_effect=OSError("no browser"))):
            with mock.patch.object(diagram, "OPEN", browser):
                code, out, err = call(root, "build", "--open", "--at", TODAY)
            self.assertEqual((code, err), (0, ""))
            self.assertEqual(out.splitlines(), ["図: branchrail/_out/map.html", f"ブラウザを開けませんでした。このファイルを開いてください: {place}"])
            self.assertEqual(browser.call_count, 1)

    def test_what_is_not_made_is_not_opened(self) -> None:
        root = self.fresh()
        self.template.unlink()
        browser = mock.Mock(return_value=True)
        with mock.patch.object(diagram, "OPEN", browser):
            self.assertEqual(call(root, "build", "--open")[0], 1)
        self.assertEqual(browser.call_count, 0)

    def test_without_records_it_says_how_to_make_them(self) -> None:
        empty = Path(self._tmp.name) / "empty"
        empty.mkdir()
        with mock.patch.object(reading.locate, "git", return_value=None):
            self.assertEqual(call(empty, "build"), (2, "", f"中断しました。{NO_RECORDS['ja']}\n"))


class BuildInAProject(Temp):
    def test_a_project_made_by_commands(self) -> None:
        """Steps without items, an item with alternatives (D1: 1 box, its children are rows), 2 sessions with no update."""
        root = self.project()
        template = self.tmp / "template.html"
        template.write_text(TEMPLATE, encoding="utf-8", newline="\n")
        with mock.patch.object(diagram, "TEMPLATE", template):
            code, out, err = call(root, "build", "--at", T0)
        self.assertEqual((code, out, err), (0, "図: branchrail/_out/map.html\n", ""))
        d = held((root / "branchrail" / "_out" / "map.html").read_text(encoding="utf-8"))
        self.assertEqual(unsound(d), [])
        self.assertEqual([i["id"] for i in d["items"] if i.get("frame")], ["A", "D", "S1", "S2", "S3", "S4"])
        self.assertEqual([i["id"] for i in d["items"] if i["parent"] == "D1"], ["D1-1", "D1-2", "D1-3"])
        self.assertEqual({s["id"]: s["home"] for s in d["sessions"]}, {"取込01": None, "画面01": None})
        self.assertEqual(d["top"]["running"], ["取込01", "画面01"])
        self.assertEqual(d["docs"][0]["file"], "branchrail/goal.md")


if __name__ == "__main__":
    unittest.main()
