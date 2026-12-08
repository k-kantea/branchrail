"""Tests for the commands that read (`now`, `show`), and for what is found outside the record files.

    python -m unittest discover tests

Positive controls: a history line taken out by hand is found, and each of the
5 differences between the records and the real git is found. Negative
controls: the demo project and an untouched repository give none of them.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_check import DemoCopy, hold, release, write  # noqa: E402
from test_commands import (DEMO, GIT, NO_RECORDS, T0, Temp, call, git, made_at, new_repo, remove_tree,  # noqa: E402
                           snapshot, stop_key, tree)

from branchrail_lib import backup, checks, commands, diagram, messages, outside, reading, records, store  # noqa: E402

TODAY = "2026-11-13T09:00+09:00"
LATER = "2099-01-01T00:00+09:00"
STEPS = Path(__file__).resolve().parents[1] / "plugins" / "branchrail" / "skills" / "branchrail" / "steps"
STEP_LINE = ("現在のステップ: ", "Current step: ")
ASKS = ("判断待ち", "Waiting for a decision")
B21 = "  警告  branchrail/items/B2-1.md  完了なのに、裏付けの行がありません  [evidence-none]"   # the 1 warning of the demo, under the line of the check


def now(root: Path, *argv: str, lang: str = "ja", talk: str = "") -> list[str]:
    code, out, err = call(root, "now", *argv, "--at", TODAY, lang=lang, talk=talk)
    assert (code, err) == (0, ""), (code, err)
    return out.splitlines()


def part(lines: list[str], title: str | tuple[str, ...]) -> list[str]:
    """The lines under the heading that starts with `title`."""
    start = next(i for i, line in enumerate(lines) if line.startswith(title))
    rest = lines[start + 1:]
    end = next((i for i, line in enumerate(rest) if not line.startswith("  ")), len(rest))
    return [line.strip() for line in rest[:end]]


def checked(lines: list[str]) -> tuple[str, list[str]]:
    """The line of the check, and the errors and warnings under it."""
    start = next(i for i, line in enumerate(lines) if line.startswith(("検査: ", "Check: ")))
    return lines[start], part(lines, lines[start])


def ids(lines: list[str]) -> list[str]:
    return [line.split()[0] for line in lines]


def how(lines: list[str]) -> int:
    """The characters of the text on how to work, under the line of the step. LIMIT does not count them."""
    return sum(len(line) for line in part(lines, STEP_LINE))


def asked(lines: list[str]) -> int:
    """The characters of the items that wait for a decision, with their heading and line ends. LIMIT does not count them."""
    start = next((i for i, line in enumerate(lines) if line.startswith(ASKS)), None)
    return 0 if start is None else len(lines[start]) + 1 + sum(len(line) + 3 for line in part(lines, ASKS))


# ---------------------------------------------------------------- now

class NowOnDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.all = now(DEMO)
        cls.b = now(DEMO, "B")

    def test_the_fixed_lines(self) -> None:
        self.assertEqual(self.all[0], "目的: 社内の文書を、言い換えても 1 秒で見つかる検索にする。")
        self.assertEqual(self.all[1], "現在のステップ: S3 実装 — 決めた探し方で、1 秒で返る検索を、動く形にする。")
        self.assertEqual(self.all[-3:-1], ["検査: エラー 0・警告 1", B21])
        self.assertTrue(self.all[-1].startswith("セッションを始めるには、次のコマンドを実行してください: branchrail start "))

    def test_how_to_work_in_the_step_is_under_its_line(self) -> None:
        """The md that comes with the skill, in the language of the output: no title, no empty line, `heading:`."""
        for lang, name in (("ja", "3-build.ja.md"), ("en", "3-build.md")):
            lines = now(DEMO, lang=lang)
            text = (STEPS / name).read_text(encoding="utf-8").splitlines()
            expected = [line[3:] + ":" if line.startswith("## ") else line for line in text[1:] if line]
            self.assertEqual(lines[2:2 + len(expected)], ["  " + line for line in expected], lang)
            self.assertEqual(part(lines, STEP_LINE), expected, lang)
            self.assertNotIn("steps/", "\n".join(lines), lang)              # where the md is, is not printed
        self.assertEqual(part(self.all, STEP_LINE)[:3], [
            "目的:", "設計で決めたものを、段階ごとに確かめながら、動く形にする。", "考え方:"])
        self.assertEqual(part(self.b, STEP_LINE), part(self.all, STEP_LINE))

    def test_without_a_branch_every_kind_is_shown(self) -> None:
        self.assertEqual(ids(part(self.all, "判断待ち（2）")), ["A5", "D5"])
        self.assertEqual(ids(part(self.all, "進行中のセッション（5）")), ["画面02", "検索05", "検索04", "取込03", "運用02"])
        handovers = part(self.all, "引き継ぎ（枝ごとに、最後に閉じたセッション）（7）")
        self.assertEqual(handovers[:4], ["運用01（E・11-08 に閉じた）", "中断: 通知先の一覧が届いていない",
                                         "次にすること: 通知先の一覧が届いたら、失敗の通知を入れる", "分かったこと: 毎晩の実行は登録した"])
        # each handover is short, so the one before it in its branch follows it in 1 line
        self.assertEqual(ids(handovers[4:]), ["速さ01（C・11-08", "検索03（B・11-07", "1", "取込02（A・11-07",
                                              "1", "画面01（D・11-05"])   # "1 つ前のセッション: "
        self.assertTrue(handovers[6].startswith("1 つ前のセッション: 検索02（B・11-06 に閉じた）次にすること: 表記のゆれを吸収する"))
        self.assertTrue(handovers[8].startswith("1 つ前のセッション: 取込01（A・11-03 に閉じた）次にすること: 索引を毎晩作り直す"))
        self.assertEqual(handovers[4], "速さ01（C・11-08 に閉じた）次にすること: よくある質問の答えを保存しておく／"
                                       "分かったこと: 応答時間の中央値は 0.4 秒だった")
        self.assertEqual(ids(part(self.all, "未着手のまま持ち越した項目（3）")), ["B5", "D4", "E2"])
        self.assertEqual(ids(part(self.all, "着手できる項目（2）")), ["C2", "E3"])
        self.assertEqual(part(self.all, "未完了の枝（5）"), [
            "A 取り込み: 進行中 1・判断待ち 1・保留 1・完了 2/6（進行中のセッション: 取込03）",
            "B 検索の質: 進行中 2・未着手 3・完了 3/9（進行中のセッション: 検索05 検索04）",
            "C 速さ: 未着手 1・保留 1・完了 1/3",
            "D 画面: 進行中 2・判断待ち 1・未着手 2・完了 1/6（進行中のセッション: 画面02）",
            "E 運用: 進行中 1・未着手 2・完了 1/4（進行中のセッション: 運用02）"])

    def test_a_question_comes_with_its_recommendation_and_artifacts(self) -> None:
        self.assertEqual(part(self.all, "判断待ち")[0],
                         "A5 古い版の文書を外す — 質問: 古い版の文書も検索に出すか／推奨は「出さない」。"
                         "古い版が上位 5 件に入った質問が 200 件のうち 23 件あった（成果物: branchrail/artifacts/A5/）")

    def test_only_the_session_without_an_update_for_3_days_is_marked(self) -> None:
        sessions = part(self.all, "進行中のセッション")
        self.assertEqual([line.split()[0] for line in sessions if "更新なし" in line], ["画面02"])
        self.assertIn("更新なし 4 日", sessions[0])
        self.assertEqual(sessions[1], "検索05 似た文をすばやく探す（11-10 から・ワークツリー ../docsearch-meaning・ブランチ search-meaning）")

    def test_an_item_is_not_ready_while_something_above_it_waits(self) -> None:
        """B3-1 is `todo` with nothing before it, but B3 comes after B1 and B2, which are not done."""
        project = records.load(DEMO)
        view = reading.View(project, "ja", records.parse_time(TODAY))
        self.assertEqual(view.index["B3-1"].after, [])
        self.assertFalse(view.ready(view.index["B3-1"]))
        self.assertFalse(view.ready(view.index["S4-1"]))
        self.assertTrue(view.ready(view.index["C2"]))

    def test_a_branch_is_shown_in_detail_and_the_others_in_1_line(self) -> None:
        self.assertEqual(ids(part(self.b, "判断待ち（すべての枝）（2）")), ["A5", "D5"])
        self.assertEqual(ids(part(self.b, "進行中のセッション（2）")), ["検索05", "検索04"])
        self.assertIn("枝 B 検索の質 — 言い換えても見つかる。", self.b)
        self.assertEqual(part(self.b, "進行中の項目（2）"), ["B1-2 表記のゆれを吸収する — 次にすること: 全角と半角をそろえる",
                                                      "B2-2-2 絞った候補を並べ直す — 次にすること: 上位 50 件だけを並べ直す"])
        self.assertEqual(part(self.b, "引き継ぎ（1）"), [
            "検索03（B・11-07 に閉じた）", "次にすること: 似た文をすばやく探す",
            "分かったこと: 文を数値に変える所は動いた。正解が入る割合は、測っていない",
            "1 つ前のセッション: 検索02（B・11-06 に閉じた）", "次にすること: 表記のゆれを吸収する",
            "分かったこと: 単語の一致だけで、上位 5 件に正解が入る割合は 71% だった"])
        self.assertEqual(ids(part(self.b, "未着手のまま持ち越した項目（1）")), ["B5"])
        self.assertIn("終わった項目: 完了 3・中止 1（中止した項目 B6 の理由は、branchrail show <ID> で表示できます）", self.b)
        self.assertIn("ほかの枝: 4（進行中のセッション 3）。一覧は branchrail now で表示できます", self.b)
        self.assertFalse([line for line in self.b if line.startswith("未完了の枝")])

    def test_a_branch_inside_a_branch_can_be_named(self) -> None:
        lines = now(DEMO, "B2")
        self.assertEqual(ids(part(lines, "進行中のセッション（1）")), ["検索05"])
        self.assertEqual(ids(part(lines, "進行中の項目（1）")), ["B2-2-2"])

    def test_an_item_with_nothing_below_it_shows_its_branch(self) -> None:
        self.assertIn("枝 B2-2 似た文をすばやく探す", now(DEMO, "B2-2-2"))

    def test_an_id_that_is_not_there_is_said_and_the_branches_are_shown(self) -> None:
        lines = now(DEMO, "ZZ")
        self.assertIn("項目 ZZ がありません。代わりに、未完了の枝を表示します", lines)
        self.assertEqual(len(part(lines, "未完了の枝")), 5)

    def test_more_words_after_the_branch_do_not_stop_it(self) -> None:
        self.assertIn("枝 D 画面 — 探す人が迷わない。", now(DEMO, "D", "を進める"))

    def test_sizes(self) -> None:
        """The numbers that the design names: well inside the limit of 2,500 characters."""
        self.assertEqual(how(self.all), 673)
        self.assertLess(len("\n".join(self.all)) - how(self.all), 1900)
        self.assertLess(len("\n".join(self.b)) - how(self.b), 1200)

    def test_english(self) -> None:
        lines = now(DEMO, "D", lang="en")
        self.assertEqual(lines[0], "Goal: 社内の文書を、言い換えても 1 秒で見つかる検索にする。")
        self.assertEqual(part(lines, "Sessions in progress (1)"),
                         ["画面02 該当の箇所を結果に出す (since 11-08, worktree docsearch, branch main, "
                          "no update for 4 days)"])
        self.assertIn("Other branches: 4 (sessions in progress: 4). The list: branchrail now", lines)
        self.assertEqual(lines[-3:-1], ["Check: 0 errors, 1 warnings",
                                        "  warning  branchrail/items/B2-1.md  Done, but there is no evidence line  "
                                        "[evidence-none]"])
        for labels in messages.DRIFT_LABEL["en"].values():
            self.assertTrue(labels.isascii())
        self.assertEqual(sorted(messages.DRIFT_LABEL["en"]), sorted(messages.DRIFT_LABEL["ja"]))


def whole(root: Path, session: str) -> int:
    """The characters of the handover that `now` prints whole. LIMIT does not count them."""
    return next(s for s in records.load(root).sessions if s.id == session).handover_chars


def lengthen(root: Path) -> None:
    """Make the handover of every closed session as long as a handover can be."""
    for path in (root / "branchrail" / "sessions").glob("*.md"):
        head, mark, handover = path.read_text(encoding="utf-8").partition("\n## Handover\n")
        if mark:
            cut = [line for line in handover.splitlines() if line.startswith("- cut: ")]
            room = records.HANDOVER_LIMIT - sum(len(line) - len("- cut: ") for line in cut)
            lines = [*cut, "- next: " + "あ" * (room - 500), "- found: " + "い" * 500]
            path.write_text(head + mark + "\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def enlarge(root: Path, branches: int) -> None:
    """Copy the branch B of the demo, with its sessions, until the step has `branches` branches."""
    folder = root / "branchrail"
    items = sorted((folder / "items").glob("B*.md"))
    sessions = sorted((folder / "sessions").glob("検索*.md"))
    for number in range(branches - 5):
        tag = f"X{number}"
        for path in items:
            text = path.read_text(encoding="utf-8")
            text = re.sub(r"^id: (B\S*)$", rf"id: {tag}\1", text, flags=re.M)
            text = re.sub(r"\[\[(B[^\]]*)\]\]", rf"[[{tag}\1]]", text)
            text = re.sub(r"^(- \S+ )(検索\d+)", rf"\g<1>{tag}\2", text, flags=re.M)
            (path.parent / f"{tag}{path.name}").write_text(text, encoding="utf-8", newline="\n")
        for path in sessions:
            text = re.sub(r"^id: (\S+)$", rf"id: {tag}\1", path.read_text(encoding="utf-8"), flags=re.M)
            (path.parent / f"{tag}{path.name}").write_text(text, encoding="utf-8", newline="\n")


class NowOn100Branches(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="branchrail-big-")).resolve()
        cls.addClassCleanup(remove_tree, cls.tmp)
        cls.root = cls.tmp / "big"
        shutil.copytree(DEMO, cls.root)
        enlarge(cls.root, 100)
        cls.all = now(cls.root)
        cls.long = cls.tmp / "long"
        shutil.copytree(cls.root, cls.long)
        lengthen(cls.long)

    def test_the_project_is_big(self) -> None:
        project = records.load(self.root)
        self.assertEqual((len(project.items), len(project.sessions)), (52 + 95 * 14, 16 + 95 * 5))
        self.assertEqual(checked(self.all)[0], "検査: エラー 0・警告 96")

    def test_the_output_stays_inside_the_limit(self) -> None:
        free = whole(self.root, "運用01")
        for lines in (self.all, now(self.root, lang="en")):
            self.assertEqual(len(part(lines, STEP_LINE)), 21)
            self.assertGreater(asked(lines), 150)
            self.assertLessEqual(len("\n".join(lines)) - free - how(lines) - asked(lines), reading.LIMIT)

    def test_the_longest_handovers_stay_inside_the_limit_and_1_handover(self) -> None:
        """The design counts 2,500 characters and, beside them, 1 handover of 3,000 and how to work in the step."""
        self.assertEqual(whole(self.long, "運用01"), records.HANDOVER_LIMIT)
        self.assertEqual(checked(now(self.long))[0], "検査: エラー 0・警告 96")
        for argv, lang in (((), "ja"), ((), "en"), (("B",), "ja"), (("B",), "en")):
            lines = now(self.long, *argv, lang=lang)
            self.assertLessEqual(how(lines), records.STEP_DOC_LIMIT[lang], (argv, lang))
            self.assertLessEqual(len("\n".join(lines)) - how(lines) - asked(lines),
                                 reading.LIMIT + records.HANDOVER_LIMIT, (argv, lang))
        lines = now(self.long)
        size = len("\n".join(lines)) - records.HANDOVER_LIMIT - how(lines) - asked(lines)
        self.assertGreater(size, reading.LIMIT - 400)                # the texts printed whole took no room

    def test_the_longest_handover_is_whole_and_the_others_say_where_the_rest_is(self) -> None:
        lines = part(now(self.long), "引き継ぎ（枝ごとに、最後に閉じたセッション）（100）")
        self.assertEqual(lines[0], "運用01（E・11-08 に閉じた）")
        self.assertEqual(lines[1], "中断: 通知先の一覧が届いていない")
        self.assertEqual(lines[2], "次にすること: " + "あ" * (records.HANDOVER_LIMIT - 500 - len("通知先の一覧が届いていない")))
        self.assertEqual(lines[3], "分かったこと: " + "い" * 500)
        self.assertRegex(lines[-1], r"^ほか \d+ 件$")
        for line in lines[4:-1]:
            session = line.split("（")[0]
            self.assertEqual(len(line), reading.LINE_LIMIT, session)
            self.assertTrue(line.endswith(f"…（続き: branchrail show {session}）"), line[-40:])
        self.assertGreaterEqual(len(lines[4:-1]), 1)
        named = part(now(self.long, "B"), "引き継ぎ（1）")
        self.assertEqual(named, ["検索03（B・11-07 に閉じた）", "次にすること: " + "あ" * (records.HANDOVER_LIMIT - 500),
                                 "分かったこと: " + "い" * 500])

    def test_without_the_limit_it_would_be_longer(self) -> None:
        limit = reading.LIMIT
        with mock.patch.object(reading, "LIMIT", 10 ** 6):
            self.assertGreater(len("\n".join(now(self.root))), limit)

    def test_what_is_cut_is_counted_and_the_fixed_lines_stay(self) -> None:
        self.assertTrue(self.all[0].startswith("目的: "))
        self.assertTrue(self.all[-1].startswith("セッションを始めるには、"))
        self.assertEqual(ids(part(self.all, "判断待ち（2）")), ["A5", "D5"])
        for title, count in (("進行中のセッション", 195), ("未完了の枝", 100), ("未着手のまま持ち越した項目", 98)):
            lines = part(self.all, f"{title}（{count}）")
            shown = len(lines) - 1
            self.assertEqual(lines[-1], f"ほか {count - shown} 件", title)

    def test_the_kind_that_matters_least_is_cut_first(self) -> None:
        """The open branches give way before the sessions in progress do."""
        with mock.patch.object(reading, "LIMIT", 10 ** 6):
            roomy = now(self.root)
        needed = len("\n".join(roomy)) - whole(self.root, "運用01") - how(roomy) - asked(roomy)
        with mock.patch.object(reading, "LIMIT", needed - 100):
            tight = now(self.root)
        self.assertEqual(part(tight, "進行中のセッション"), part(roomy, "進行中のセッション"))
        self.assertLess(len(part(tight, "未完了の枝")), len(part(roomy, "未完了の枝")))
        self.assertEqual(part(tight, "判断待ち"), part(roomy, "判断待ち"))

    def test_a_named_branch_is_as_short_as_in_the_small_project(self) -> None:
        big, small = now(self.root, "B"), now(DEMO, "B")
        self.assertIn("ほかの枝: 99（進行中のセッション 193）。一覧は branchrail now で表示できます", big)
        # the errors and warnings are not of the branch: 5 of the 96 and 1 line of the rest, against 1
        self.assertEqual((len(checked(big)[1]), len(checked(small)[1])), (6, 1))
        mine = [[line for line in lines if line.strip() not in checked(lines)[1]] for lines in (big, small)]
        self.assertLess(abs(len("\n".join(mine[0])) - len("\n".join(mine[1]))), 20)

    def test_many_warnings_are_5_lines_and_how_many_more(self) -> None:
        line, under = checked(self.all)
        self.assertEqual(under[-1], "ほか 91 件（詳細は branchrail check で表示できます）")
        self.assertEqual(len(under), reading.FINDINGS_SHOWN + 1)
        self.assertTrue(all(row.startswith("警告  branchrail/items/") for row in under[:-1]), under)


class NowNeverFails(Temp):
    def test_no_records(self) -> None:
        self.assertEqual(call(self.tmp, "now"), (0, NO_RECORDS["ja"] + "\n", ""))
        self.assertEqual(call(self.tmp, "now", lang="en"), (0, NO_RECORDS["en"] + "\n", ""))

    def test_new_records_have_nothing_wrong_and_the_lines_say_what_is_not_written(self) -> None:
        """From `init` to the end of the first step, the goal and the purposes of the steps may be unwritten."""
        root = self.tmp / "new"
        root.mkdir()
        self.assertEqual(call(root, "init")[0], 0)
        goal = "目的: まだ書いていません。ユーザーに確認して、branchrail/goal.md の最初の見出しの下に、1 文で書いてください"
        step = '現在のステップ: S1 準備 — このプロジェクトでの目的が、まだ書いてありません。次のコマンドを実行して書いてください: branchrail edit S1 --purpose "<1 文>"'
        lines = now(root)
        self.assertEqual(lines[:2], [goal, step])
        self.assertIn("すること:", [line.strip() for line in lines])                  # how to work in the step is there
        self.assertEqual(lines[-3:], ["図: branchrail/_out/map.html", "検査: エラー 0・警告 0", messages.SAY["ja"]["now-start"]])
        self.assertEqual(now(root, lang="en")[:2], [
            "Goal: (not written yet. Ask the user, and write it in 1 sentence under the first heading of "
            "branchrail/goal.md)",
            'Current step: S1 準備 - (its purpose in this project is not written yet. '
            'Write it: branchrail edit S1 --purpose "<1 sentence>")'])
        # negative controls: what is written is shown as it is
        (root / "branchrail" / "goal.md").write_text("# 目的\n\n1 秒で見つかる検索にする。\n", encoding="utf-8", newline="\n")
        self.assertEqual(now(root)[:2], ["目的: 1 秒で見つかる検索にする。", step])
        self.assertEqual(call(root, "edit", "S1", "--purpose", "置き場と目的を決める。")[0], 0)
        self.assertEqual(now(root)[:2], ["目的: 1 秒で見つかる検索にする。", "現在のステップ: S1 準備 — 置き場と目的を決める。"])
        # a goal file that is gone is an error, as before: the line does not tell to write under a heading
        (root / "branchrail" / "goal.md").unlink()
        lines = now(root)
        self.assertEqual((lines[0], *lines[-3:-1]), ("目的: ", "検査: エラー 1・警告 0",
                                                     "  エラー  branchrail/goal.md  `goal.md` がありません  [goal-missing]"))

    def test_settings_that_cannot_be_read(self) -> None:
        root = self.project()
        (root / "branchrail" / "config.toml").write_text("lang = [\n", encoding="utf-8")
        code, out, err = call(root, "now")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("検査: エラー 1", out)

    def test_an_item_file_that_is_not_text(self) -> None:
        root = self.project()
        (root / "branchrail" / "items" / "A1.md").write_bytes(b"\xff\xfe\x00---")
        self.assertEqual(call(root, "now")[0], 0)

    def test_an_error_inside_is_said_in_words(self) -> None:
        root = self.project()
        with mock.patch.object(reading, "now_lines", side_effect=RuntimeError("壊れた")):
            code, out, err = call(root, "now")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, "現状を表示できませんでした: RuntimeError: 壊れた。検査を実行してください: branchrail check\n")

    def test_now_writes_only_the_diagram(self) -> None:
        root = self.project()
        made = ["branchrail/_out/map.built.js", "branchrail/_out/map.html"]
        for name in made:                                  # the commands that made the project made the diagram too
            (root / name).unlink()
        before = snapshot(root)
        lines = now(root)
        self.assertEqual(lines[-3:-1], ["図: branchrail/_out/map.html", "検査: エラー 0・警告 0"])
        self.assertIn("図: branchrail/_out/map.html", now(root, "A"))
        after = snapshot(root)
        self.assertEqual(sorted(set(after) - set(before)), made)
        self.assertEqual({name: after[name] for name in before}, before)
        held = json.loads(re.search(r'id="branchrail-data">(.*?)</script>', after["branchrail/_out/map.html"].decode("utf-8"),
                                    re.S).group(1))
        self.assertEqual((held["built"], held["top"]["stalled"]), (TODAY, ["取込01", "画面01"]))      # no update for 7 days
        self.assertEqual(now(root, lang="en")[-3], "Map: branchrail/_out/map.html")

    def test_now_reads_the_records_once_and_checks_them_once(self) -> None:
        """The diagram is made from what `now` has read: the records are not read, checked or compared with git again."""
        root = self.project()
        with mock.patch.object(records, "load", wraps=records.load) as load, \
                mock.patch.object(checks, "run", wraps=checks.run) as check, \
                mock.patch.object(outside, "run", wraps=outside.run) as compare:
            now(root)
        self.assertEqual((load.call_count, check.call_count, compare.call_count), (1, 1, 1))

    def test_a_diagram_that_cannot_be_made_does_not_stop_now(self) -> None:
        root = self.project()
        whole = now(root)
        missing = self.tmp / "no-template.html"
        with mock.patch.object(diagram, "TEMPLATE", missing):
            lines = now(root)
        said = f"図を作り直せませんでした: 図のひな形がありません: {missing.as_posix()}"
        self.assertEqual(lines, [said if line.startswith("図: ") else line for line in whole])
        with mock.patch.object(store, "write_text", side_effect=PermissionError("held open")):
            self.assertIn("図を作り直せませんでした: 図を branchrail/_out/map.html に書けませんでした: PermissionError: held open", now(root))
        with mock.patch.object(diagram, "data", side_effect=RuntimeError("broken")):
            lines = now(root)
        self.assertEqual(lines, ["図を作り直せませんでした: RuntimeError: broken" if line.startswith("図: ") else line
                                 for line in whole])

    def test_the_line_of_the_diagram_stays_when_the_output_is_cut(self) -> None:
        root = self.project()
        with mock.patch.object(reading, "LIMIT", 100):
            self.assertEqual(now(root)[-3], "図: branchrail/_out/map.html")


class NowShowsTheFindings(Temp):
    """Under the line of the check, `now` prints the errors and warnings as `check` does: errors first, 5 of them.

    Positive controls: 7 give 5 lines and how many more, with the errors first, in both languages and in a branch.
    Negative controls: 5 give 5 lines and no line of the rest; 0 give the line of the check alone.
    """

    ROWS = ["エラー  branchrail/goal.md  `goal.md` がありません  [goal-missing]",
            "エラー  branchrail/items/E2.md  `after` に書いた項目 [[X9]] がありません  [after-missing]",
            "警告  branchrail/items/W1.md  完了なのに、裏付けの行がありません  [evidence-none]",
            "警告  branchrail/items/W2.md  `dropped` の行に、理由がありません  [reason-none]",
            "警告  branchrail/items/W3.md  `ask` の行に、質問がありません  [question-none]"]

    def setUp(self) -> None:
        super().setUp()
        self.root = self.tmp / "new"
        self.root.mkdir()
        self.assertEqual(call(self.root, "init")[0], 0)

    @staticmethod
    def made(count: int) -> list[checks.Finding]:
        """`count` of them, in the order that puts a warning first."""
        return [checks.Finding("warning", "evidence-none", "branchrail/items/W1.md"),
                checks.Finding("warning", "reason-none", "branchrail/items/W2.md", {"word": "dropped"}),
                checks.Finding("error", "goal-missing", "branchrail/goal.md"),
                checks.Finding("warning", "question-none", "branchrail/items/W3.md"),
                checks.Finding("error", "after-missing", "branchrail/items/E2.md", {"target": "X9"}),
                checks.Finding("warning", "evidence-none", "branchrail/items/W4.md"),
                checks.Finding("warning", "evidence-none", "branchrail/items/W5.md")][:count]

    def now_with(self, found: list[checks.Finding], *argv: str, lang: str = "ja") -> list[str]:
        with mock.patch.object(outside, "run", return_value=found):
            return now(self.root, *argv, lang=lang)

    def test_7_are_5_lines_with_the_errors_first_and_how_many_more(self) -> None:
        lines = self.now_with(self.made(7))
        line, under = checked(lines)
        self.assertEqual(line, "検査: エラー 2・警告 5")
        self.assertEqual(under, [*self.ROWS, "ほか 2 件（詳細は branchrail check で表示できます）"])
        at = lines.index(line)
        self.assertEqual(lines[at + 1:at + 7], ["  " + row for row in under])
        self.assertEqual(lines[at + 7], messages.SAY["ja"]["now-start"])
        self.assertEqual(checked(self.now_with(self.made(7), "S1"))[1], under)            # in a named branch too
        english = checked(self.now_with(self.made(7), lang="en"))
        self.assertEqual(english[0], "Check: 2 errors, 5 warnings")
        self.assertEqual(english[1][0], "error  branchrail/goal.md  `goal.md` does not exist  [goal-missing]")
        self.assertEqual(english[1][-1], "and 2 more (see: branchrail check)")

    def test_5_are_all_printed_and_nothing_says_to_run_check(self) -> None:
        line, under = checked(self.now_with(self.made(5)))
        self.assertEqual(line, "検査: エラー 2・警告 3")
        self.assertEqual(under, self.ROWS)

    def test_the_lines_are_the_lines_of_check(self) -> None:
        with mock.patch.object(outside, "run", return_value=self.made(5)):
            code, out, err = call(self.root, "check")
        self.assertEqual((code, err), (1, ""))
        rows = self.ROWS                                     # check keeps the order in which they are found
        self.assertEqual(out.splitlines()[1:], [rows[2], rows[3], rows[0], rows[4], rows[1]])

    def test_the_lines_are_never_cut_for_the_limit_and_a_long_one_is_cut_as_other_lines(self) -> None:
        with mock.patch.object(reading, "LIMIT", 100):
            self.assertEqual(checked(self.now_with(self.made(7)))[1][:-1], self.ROWS)
        long = checks.Finding("error", "history-line", "branchrail/items/E3.md", {"line": "あ" * 400})
        lines = self.now_with([long])
        row = lines[lines.index("検査: エラー 1・警告 0") + 1]
        self.assertEqual(len(row), 2 + reading.LINE_LIMIT)
        self.assertTrue(row.startswith("  エラー  branchrail/items/E3.md  履歴の行の、時刻か語の形式が正しくありません: あ") and row.endswith("…"), row)

    def test_none_is_the_line_of_the_check_alone(self) -> None:
        lines = self.now_with([])
        self.assertEqual(lines[-2:], ["検査: エラー 0・警告 0", messages.SAY["ja"]["now-start"]])

    @staticmethod
    def from_git(*places: str, code: str = "worktree-unrecorded") -> list[checks.Finding]:
        return [checks.Finding("warning", code, place, {"name": place}) for place in places]

    def test_the_warnings_from_git_are_1_line_for_each_kind_beside_the_5(self) -> None:
        """Positive control: 7 others, and 2 kinds from git (3 warnings), give the 5 lines, 1 line for
        each kind with its places, and how many more of the others. No line counts the kinds from git again."""
        found = [*self.made(7), *self.from_git("../try-a", "../try-b"),
                 checks.Finding("warning", "branch-unmerged", "branchrail/sessions/a01.md", {"branch": "fix"})]
        lines = self.now_with(found)
        line, under = checked(lines)
        self.assertEqual(line, "検査: エラー 2・警告 8")
        self.assertEqual(under, [*self.ROWS, "警告  記録にないワークツリー 2: ../try-a, ../try-b  [worktree-unrecorded]",
                                 "警告  完了なのにマージされていないブランチ 1: fix  [branch-unmerged]",
                                 "ほか 2 件（詳細は branchrail check で表示できます）"])
        self.assertFalse([row for row in lines if row.startswith("git とのずれ")])
        english = checked(self.now_with(found, lang="en"))[1]
        self.assertEqual(english[5:7], ["warning  worktrees not in the records 2: ../try-a, ../try-b  "
                                        "[worktree-unrecorded]", "warning  finished branches not merged 1: "
                                        "fix  [branch-unmerged]"])

    def test_a_branch_is_named_by_its_name_and_a_session_by_its_id(self) -> None:
        """Positive control: the kinds of a branch and of a session give the name of the branch and
        the session ID, which the next command needs. Negative control: the kinds of a working place keep its place."""
        found = [checks.Finding("warning", "branch-unmerged", "branchrail/sessions/a01.md", {"branch": "fix"}),
                 checks.Finding("warning", "commits-unrecorded", "branchrail/sessions/b01.md", {"branch": "b", "id": "b01"}),
                 checks.Finding("warning", "worktree-gone", "branchrail/sessions/c01.md", {"name": "../c", "id": "c01"}),
                 *self.from_git("../try-a")]
        self.assertEqual(checked(self.now_with(found))[1],
                         ["警告  記録にないワークツリー 1: ../try-a  [worktree-unrecorded]",
                          "警告  ワークツリーがない進行中のセッション 1: c01  [worktree-gone]",
                          "警告  コミットがあるのに項目の更新がないセッション 1: b01  [commits-unrecorded]",
                          "警告  完了なのにマージされていないブランチ 1: fix  [branch-unmerged]"])
        self.assertFalse([row for row in self.now_with(found, lang="en") if row.startswith("Differences from git")])

    def test_a_kind_from_git_alone_is_1_line_and_nothing_says_to_run_check(self) -> None:
        """Negative control: 1 warning from git is 1 line, and nothing else is under the line of the check."""
        line, under = checked(self.now_with(self.from_git("../try-a")))
        self.assertEqual((line, under), ("検査: エラー 0・警告 1",
                                         ["警告  記録にないワークツリー 1: ../try-a  [worktree-unrecorded]"]))

    def test_a_long_line_of_places_is_cut_and_keeps_its_kind(self) -> None:
        under = checked(self.now_with(self.from_git(*(f"../try-{n:02}" for n in range(40)))))[1]
        self.assertEqual(len(under), 1)
        self.assertEqual(len(under[0]), reading.LINE_LIMIT)
        self.assertTrue(under[0].startswith("警告  記録にないワークツリー 40: ../try-00, ../try-01, "), under[0])
        self.assertTrue(under[0].endswith("…（詳細は branchrail check で表示できます）  [worktree-unrecorded]"), under[0][-60:])


class NowInASession(Temp):
    def test_the_session_of_this_conversation_is_named(self) -> None:
        root = self.project()
        self.assertEqual(call(root, "start", "検索01", "探し方を試す", "--at", T0, talk="t1")[0], 0)
        mine = now(root, talk="t1")
        self.assertIn("現在のセッション: 検索01 探し方を試す（この会話で始めたセッション）", mine)
        self.assertTrue(mine[-1].startswith("セッションを終えるには、次のコマンドを実行してください: branchrail close --next "))
        other = now(root, talk="t2")
        self.assertFalse([line for line in other if line.startswith("現在のセッション")])
        self.assertTrue(other[-1].startswith("セッションを始めるには、次のコマンドを実行してください: branchrail start "))

    def test_the_session_of_this_conversation_is_not_among_the_sessions_in_progress(self) -> None:
        """It has a line of its own: the list is of the others, and its heading says so."""
        root = self.project()
        self.assertEqual(call(root, "start", "検索01", "探し方を試す", "--at", T0, talk="t1")[0], 0)
        mine = now(root, talk="t1")
        self.assertEqual(ids(part(mine, "ほかの進行中のセッション（2）")), ["取込01", "画面01"])
        self.assertEqual([line for line in mine if "検索01" in line], ["現在のセッション: 検索01 探し方を試す（この会話で始めたセッション）"])
        self.assertFalse([line for line in mine if line.startswith("進行中のセッション")])
        english = now(root, talk="t1", lang="en")
        self.assertEqual(ids(part(english, "Other sessions in progress (2)")), ["取込01", "画面01"])
        self.assertFalse([line for line in english if line.startswith("Sessions in progress")])
        for lang, title in (("ja", "進行中のセッション（3）"), ("en", "Sessions in progress (3)")):
            other = now(root, talk="t2", lang=lang)        # negative control: a conversation that started no session
            self.assertEqual(ids(part(other, title)), ["取込01", "検索01", "画面01"], lang)
            self.assertFalse([line for line in other if line.startswith(("ほかの進行中", "Other sessions"))], lang)

    def test_with_no_other_session_in_progress_there_is_no_list_of_sessions(self) -> None:
        root = self.project()
        for argv in (["close", "--next", "次", "--by", "取込01", "--at", "2026-11-06T10:00+09:00"],
                     ["close", "--next", "次", "--by", "画面01", "--at", "2026-11-06T10:10+09:00"]):
            self.assertEqual(call(root, *argv)[0], 0, argv)
        self.assertEqual(call(root, "start", "検索01", "探し方を試す", "--at", "2026-11-06T10:20+09:00", talk="t1")[0], 0)
        mine = now(root, talk="t1")
        self.assertIn("現在のセッション: 検索01 探し方を試す（この会話で始めたセッション）", mine)
        self.assertEqual([line for line in mine if "進行中のセッション" in line], [])
        other = now(root, talk="t2")                       # negative control: the same records, read from outside
        self.assertEqual(part(other, "進行中のセッション（1）"), ["検索01 探し方を試す（11-06 から・ワークツリー proj・ブランチ -・更新なし 6 日）"])

    def test_in_a_named_branch_the_session_of_this_conversation_is_left_out_and_not_counted_elsewhere(self) -> None:
        """検索01 (this conversation) and 取込01 are in the branch A, 画面01 is in the branch D."""
        root = self.project()
        for argv, talk in ((["start", "検索01", "探し方を試す", "--at", T0], "t1"), (["set", "A1", "doing", "--at", T0], "t1"),
                           (["set", "A2", "doing", "--by", "取込01", "--at", T0], ""),
                           (["set", "D1-3", "doing", "--by", "画面01", "--at", T0], "")):
            self.assertEqual(call(root, *argv, talk=talk)[0], 0, argv)
        mine = now(root, "A", talk="t1")
        self.assertEqual(ids(part(mine, "ほかの進行中のセッション（1）")), ["取込01"])
        self.assertIn("ほかの枝: 1（進行中のセッション 1）。一覧は branchrail now で表示できます", mine)
        beside = now(root, "D", talk="t1")                 # from the same conversation, the other branch
        self.assertEqual(ids(part(beside, "ほかの進行中のセッション（1）")), ["画面01"])
        self.assertIn("ほかの枝: 1（進行中のセッション 2）。一覧は branchrail now で表示できます", beside)
        other = now(root, "A", talk="t2")                  # negative control
        self.assertEqual(ids(part(other, "進行中のセッション（2）")), ["取込01", "検索01"])
        self.assertIn("ほかの枝: 1（進行中のセッション 1）。一覧は branchrail now で表示できます", other)
        rows = part(now(root, talk="t1"), "未完了の枝（2）")    # the rows of the branches still name it
        self.assertIn("（進行中のセッション: 取込01 検索01）", rows[0])

    @staticmethod
    def elsewhere(root: Path, *sessions: str) -> None:
        """Move sessions to another working place, as if they were started there."""
        for name in sessions:
            path = root / "branchrail" / "sessions" / f"{name}.md"
            path.write_text(path.read_text(encoding="utf-8").replace("worktree: proj", "worktree: elsewhere"),
                            encoding="utf-8", newline="\n")

    def test_without_a_conversation_id_now_after_start_says_how_to_end(self) -> None:
        """Other agents and a person at a terminal pass no conversation ID. After `start`, `now` must not say to start
        again: an agent that did so would have 2 sessions in progress here, and could write for neither."""
        root = self.tmp / "new"
        root.mkdir()
        self.assertEqual(call(root, "init", "--goal", "架空のプロジェクトを進める。")[0], 0)
        self.assertEqual(now(root)[-1], messages.SAY["ja"]["now-start"])          # negative control: none in progress
        self.assertEqual(call(root, "start", "s1", "最初", "測る", "--at", T0)[0], 0)
        lines = now(root)
        self.assertIn("現在のセッション: s1 最初（このワークツリーで進行中のセッション）", lines)
        self.assertEqual(lines[-1], messages.SAY["ja"]["now-close"])
        english = now(root, lang="en")
        self.assertIn("This worktree is in session s1 最初", english)
        self.assertEqual(english[-1], messages.SAY["en"]["now-close"])
        self.assertFalse([line for line in [*lines, *english] if "branchrail start" in line])

    def test_without_a_conversation_id_the_1_session_here_is_the_current_one_and_not_listed(self) -> None:
        """取込01 is the only session in progress in this working place: `now` names it as the commands that write take
        it. 画面01, in another working place, is the list of the other sessions."""
        root = self.project()
        self.elsewhere(root, "画面01")
        lines = now(root)
        self.assertEqual([line for line in lines if line.startswith("現在のセッション")],
                         ["現在のセッション: 取込01 文書を集める（このワークツリーで進行中のセッション）"])
        self.assertEqual(ids(part(lines, "ほかの進行中のセッション（1）")), ["画面01"])
        self.assertFalse([line for line in lines if line.startswith("進行中のセッション")])
        self.assertEqual(lines[-1], messages.SAY["ja"]["now-close"])
        english = now(root, lang="en")
        self.assertEqual(ids(part(english, "Other sessions in progress (1)")), ["画面01"])
        self.assertEqual(english[-1], messages.SAY["en"]["now-close"])
        # the session that `now` names is the one that a command without --by writes for
        self.assertEqual(call(root, "set", "A1", "doing", "--at", T0)[0], 0)
        self.assertEqual(next(i for i in records.load(root).items if i.id == "A1").history[-1].session, "取込01")

    def test_without_a_conversation_id_2_sessions_here_are_named_with_by(self) -> None:
        """取込01 and 画面01 are both in progress here: the last line names both, and how to choose 1 with --by."""
        root = self.project()
        lines = now(root)
        self.assertEqual(lines[-1], "このワークツリーで進行中のセッションが 2 個あります: 取込01, 画面01。どのセッションの続きかを"
                                    "ユーザーに確かめ、記録を書き換えるコマンドに --by <セッションの ID> を付けてください")
        self.assertEqual(now(root, lang="en")[-1],
                         "2 sessions are in progress in this worktree: 取込01, 画面01. Ask the user which one this "
                         "work continues, and add --by <session ID> to the commands that change the records")
        self.assertFalse([line for line in lines if line.startswith("現在のセッション")])
        self.assertEqual(ids(part(lines, "進行中のセッション（2）")), ["取込01", "画面01"])
        # what the line says works: a command with --by writes for the session named
        self.assertEqual(call(root, "set", "A1", "doing", "--by", "画面01", "--at", T0)[0], 0)

    def test_without_a_conversation_id_sessions_of_other_places_are_not_taken(self) -> None:
        """Negative control: the sessions in progress are all in another working place, so `now` says to start one,
        as the commands that write stop without --by."""
        root = self.project()
        self.elsewhere(root, "取込01", "画面01")
        lines = now(root)
        self.assertFalse([line for line in lines if line.startswith("現在のセッション")])
        self.assertEqual(ids(part(lines, "進行中のセッション（2）")), ["取込01", "画面01"])
        self.assertEqual(lines[-1], messages.SAY["ja"]["now-start"])

    def test_with_a_conversation_id_the_session_here_is_not_taken(self) -> None:
        """Negative control: a conversation that started no session is not given the 1 session in progress here, as the
        commands that write stop for it too. Only the session that the conversation started is its current one."""
        root = self.project()
        self.elsewhere(root, "画面01")
        for lang, title in (("ja", "進行中のセッション（2）"), ("en", "Sessions in progress (2)")):
            lines = now(root, talk="t2", lang=lang)
            self.assertFalse([line for line in lines if line.startswith(("現在のセッション", "This worktree", "This conv"))])
            self.assertEqual(ids(part(lines, title)), ["取込01", "画面01"], lang)
            self.assertEqual(lines[-1], messages.SAY[lang]["now-start"], lang)
        self.assertEqual(call(root, "start", "検索01", "探し方を試す", "--at", T0, talk="t1")[0], 0)
        mine = now(root, talk="t1")
        self.assertEqual([line for line in mine if line.startswith("現在のセッション")],
                         ["現在のセッション: 検索01 探し方を試す（この会話で始めたセッション）"])
        self.assertEqual(ids(part(mine, "ほかの進行中のセッション（2）")), ["取込01", "画面01"])

    def test_a_file_named_in_the_handover_is_counted(self) -> None:
        root = self.project()
        (root / "docs").mkdir()
        (root / "docs" / "plan.md").write_text("あ" * 4000, encoding="utf-8")
        for argv in (["set", "A1", "doing", "--by", "取込01", "--at", T0],
                     ["close", "--next", "docs/plan.md と docs/none.md を読んでから進める", "--by", "取込01",
                      "--at", "2026-11-06T10:00+09:00"]):
            self.assertEqual(call(root, *argv)[0], 0, argv)
        self.assertEqual(part(now(root), "引き継ぎ"),
                         ["取込01（A・11-06 に閉じた）", "次にすること: docs/plan.md と docs/none.md を読んでから進める（docs/plan.md 4000 字）"])

    def test_a_file_named_in_2_parts_is_counted_at_the_first(self) -> None:
        root = self.project()
        (root / "docs").mkdir()
        (root / "docs" / "plan.md").write_text("あ" * 4000, encoding="utf-8")
        (root / "docs" / "log.md").write_text("あ" * 50, encoding="utf-8")
        self.assertEqual(call(root, "close", "--next", "docs/plan.md を読む", "--found",
                              "docs/log.md に測った値がある。docs/plan.md は古い", "--by", "画面01",
                              "--at", "2026-11-06T10:00+09:00")[0], 0)
        self.assertEqual(part(now(root), "引き継ぎ"),
                         ["画面01（-・11-06 に閉じた）", "次にすること: docs/plan.md を読む（docs/plan.md 4000 字）",
                          "分かったこと: docs/log.md に測った値がある。docs/plan.md は古い（docs/log.md 50 字）"])

    def test_a_size_copied_into_the_handover_is_printed_once_with_the_size_now(self) -> None:
        """The handover copied the size that an earlier `now` printed, and the file grew since: `now`
        prints the size now, once. A size of another file that is not named in the text, and a size note of other
        words, stay as they are (negative controls). The record is not changed."""
        root = self.project()
        (root / "docs").mkdir()
        (root / "docs" / "plan.md").write_text("あ" * 4000, encoding="utf-8")
        text = "docs/plan.md を読む（docs/plan.md 3,500 字）（docs/plan.md 3500 字）。表は 120 字（見出し 12 字）"
        self.assertEqual(call(root, "close", "--next", text, "--by", "画面01", "--at", "2026-11-06T10:00+09:00")[0], 0)
        self.assertEqual(part(now(root), "引き継ぎ"),
                         ["画面01（-・11-06 に閉じた）",
                          "次にすること: docs/plan.md を読む。表は 120 字（見出し 12 字）（docs/plan.md 4000 字）"])
        self.assertIn(text, (root / "branchrail" / "sessions" / "画面01.md").read_text(encoding="utf-8"))

    def test_an_id_in_a_handover_has_the_status_that_came_after_the_session_closed(self) -> None:
        """A1 waits for a decision since 取込01 closed: where its ID is first written as an ID, `now`
        says so. A2 has not changed, and A1 in a path, in a file name, in a link and after its first place stays as it
        is (negative controls). The record is not changed."""
        root = self.project()
        text = "branchrail/artifacts/A1 と A1/表.md と A1.md を読み、[[A1]] と A1と A2 を直す。A1 の後に A2"
        for argv in (["set", "A1", "doing", "--by", "取込01", "--at", T0],
                     ["set", "A2", "doing", "--by", "取込01", "--at", T0],
                     ["close", "--next", text, "--by", "取込01", "--at", "2026-11-06T10:00+09:00"],
                     ["ask", "A1", "どちらにするか", "表を使う", "--by", "画面01", "--at", "2026-11-06T10:30+09:00"]):
            self.assertEqual(call(root, *argv)[0], 0, argv)
        told = text.replace("と A1と", "と A1（現在は判断待ち）と")
        self.assertEqual(part(now(root), "引き継ぎ"), ["取込01（A・11-06 に閉じた）", "次にすること: " + told])
        self.assertEqual(part(now(root, lang="en"), "Handover")[1],
                         "next: " + text.replace("と A1と", "と A1 (now: Needs decision)と"))
        session = (root / "branchrail" / "sessions" / "取込01.md").read_text(encoding="utf-8")
        self.assertIn(text, session)
        self.assertNotIn("現在は", session)

    def test_an_id_of_digits_alone_in_a_handover_stays_as_it_is(self) -> None:
        """An ID such as 7 cannot be told from a number in a text: `now` adds nothing after it, nor after the 7 of 7 件."""
        root = self.project()
        for argv in (["add", "S3", "公開", "--id", "7"],
                     ["set", "7", "doing", "--by", "取込01", "--at", T0],
                     ["close", "--next", "7 を進める。残りは 7 件", "--by", "取込01", "--at", "2026-11-06T10:00+09:00"],
                     ["set", "7", "dropped", "--why", "やめた", "--by", "画面01", "--at", "2026-11-06T10:30+09:00"]):
            self.assertEqual(call(root, *argv)[0], 0, argv)
        self.assertEqual(part(now(root), "引き継ぎ")[1], "次にすること: 7 を進める。残りは 7 件")

    def test_a_session_that_updated_nothing_still_hands_over(self) -> None:
        root = self.project()
        self.assertEqual(call(root, "close", "--next", "案を比べる", "--by", "画面01",
                              "--at", "2026-11-06T10:00+09:00")[0], 0)
        self.assertEqual(part(now(root), "引き継ぎ"), ["画面01（-・11-06 に閉じた）", "次にすること: 案を比べる"])

    def test_a_session_of_no_branch_hands_over_only_until_another_session_closes(self) -> None:
        """A session of no branch ("-": it updated nothing, or items of many branches) hands over while it is the
        session that closed last. Once another one has closed after it, `now` leaves it out."""
        root = self.project()
        for argv in (["close", "--next", "案を比べる", "--by", "画面01", "--at", "2026-11-06T10:00+09:00"],
                     ["set", "A1", "doing", "--by", "取込01", "--at", "2026-11-06T10:10+09:00"],
                     ["close", "--next", "表を読む", "--by", "取込01", "--at", "2026-11-06T10:20+09:00"]):
            self.assertEqual(call(root, *argv)[0], 0, argv)
        self.assertEqual(part(now(root), "引き継ぎ"), ["取込01（A・11-06 に閉じた）", "次にすること: 表を読む"])
        self.assertFalse([line for line in now(root, "D") if line.startswith("引き継ぎ")])    # D has none of its own

    NEXT_LONGEST = records.HANDOVER_LIMIT - 500      # with the 500 characters of what was learned, the longest

    def two_closed(self) -> Path:
        """取込01 closes with the longest handover in the branch A; 画面01 closes after it in the branch D1.
        The work below begins S3, so S3 is the step of now, and 画面01 hands over in its open branch D."""
        root = self.project()
        for argv in (["set", "A1", "doing", "--by", "取込01", "--at", T0],
                     ["set", "D1-3", "doing", "--by", "画面01", "--at", T0],
                     ["close", "--next", "あ" * self.NEXT_LONGEST, "--found", "い" * 500, "--by", "取込01",
                      "--at", "2026-11-06T10:00+09:00"],
                     ["close", "--next", "案を比べる", "--by", "画面01", "--at", "2026-11-06T11:00+09:00"]):
            self.assertEqual(call(root, *argv)[0], 0, argv)
        return root

    def test_the_handover_of_the_session_that_closed_last_is_whole(self) -> None:
        root = self.two_closed()
        both = part(now(root), "引き継ぎ（枝ごとに、最後に閉じたセッション）（2）")
        self.assertEqual(both[:2], ["画面01（D・11-06 に閉じた）", "次にすること: 案を比べる"])
        self.assertEqual(len(both), 3)
        self.assertEqual(len(both[2]), reading.LINE_LIMIT)
        self.assertTrue(both[2].startswith("取込01（A・11-06 に閉じた）次にすること: ああ"))
        self.assertTrue(both[2].endswith("あ…（続き: branchrail show 取込01）"))
        self.assertEqual(part(now(root, "A"), "引き継ぎ（1）"),
                         ["取込01（A・11-06 に閉じた）", "次にすること: " + "あ" * self.NEXT_LONGEST, "分かったこと: " + "い" * 500])
        self.assertEqual(part(now(root, "S3"), "引き継ぎ（1）"), ["画面01（D・11-06 に閉じた）", "次にすること: 案を比べる"])   # 1 in all
        english = part(now(root, lang="en"), "Handover (the session that closed last, per branch) (2)")
        self.assertEqual(english[:2], ["画面01 (D, closed 11-06)", "next: 案を比べる"])
        self.assertEqual(len(english[2]), reading.LINE_LIMIT)
        self.assertTrue(english[2].startswith("取込01 (A, closed 11-06) next: ああ"))
        self.assertEqual([line for line in now(root, lang="en") if line != line.rstrip()], [])
        self.assertTrue(english[2].endswith("… (the rest: branchrail show 取込01)"))

    def test_the_whole_handover_stays_when_the_output_is_cut(self) -> None:
        root = self.two_closed()
        with mock.patch.object(reading, "LIMIT", 100):
            lines = now(root, "A")
            self.assertEqual(part(lines, "引き継ぎ（1）"),
                             ["取込01（A・11-06 に閉じた）", "次にすること: " + "あ" * self.NEXT_LONGEST, "分かったこと: " + "い" * 500])
            self.assertEqual(part(now(root), "引き継ぎ（枝ごとに、最後に閉じたセッション）（2）"),
                             ["画面01（D・11-06 に閉じた）", "次にすること: 案を比べる", "ほか 1 件"])
            self.assertEqual(len(part(lines, STEP_LINE)), 21)        # how to work in the step stays whole too

    def test_a_handover_over_the_limit_is_1_line(self) -> None:
        """Only a file changed by hand can be over the limit. The check says so; `now` stays short."""
        root = self.two_closed()
        path = root / "branchrail" / "sessions" / "取込01.md"
        longer = path.read_text(encoding="utf-8").replace("あ" * self.NEXT_LONGEST, "あ" * (self.NEXT_LONGEST + 1))
        path.write_text(longer, encoding="utf-8",
                        newline="\n")
        lines = now(root, "A")
        handover = part(lines, "引き継ぎ（1）")
        self.assertEqual(len(handover), 1)
        self.assertEqual(len(handover[0]), reading.LINE_LIMIT)
        self.assertTrue(handover[0].endswith("…（続き: branchrail show 取込01）"))
        self.assertIn("検査: エラー 1・警告 0", lines)

    BEFORE = "前の引き継ぎ" + "あ" * 900

    def worked_then_recorded(self, later: str, screen: str = "") -> Path:
        """取込01 works in the branch A and hands over at length; 決定01 then only writes a record in A and closes
        with `later`. With `screen`, 画面01 closes after both in the branch D."""
        root = self.project()
        steps = [["set", "A1", "doing", "--by", "取込01", "--at", T0],
                 ["close", "--next", self.BEFORE, "--found", "い" * 100, "--by", "取込01", "--at", "2026-11-06T10:00+09:00"],
                 ["start", "決定01", "決定を書く", "--by", "決定01", "--at", "2026-11-06T10:30+09:00"],
                 ["set", "A2", "doing", "--by", "決定01", "--at", "2026-11-06T10:30+09:00"],
                 ["close", "--next", later, "--by", "決定01", "--at", "2026-11-06T11:00+09:00"]]
        if screen:
            steps += [["set", "D1-3", "doing", "--by", "画面01", "--at", T0],
                      ["close", "--next", screen, "--by", "画面01", "--at", "2026-11-06T12:00+09:00"]]
        for argv in steps:
            self.assertEqual(call(root, *argv)[0], 0, argv)
        return root

    def test_a_short_handover_has_the_one_before_it_in_its_branch_whole(self) -> None:
        """Positive control: a session that only wrote a record hands over in 1 line, and the long handover of the
        session before it, in the same branch, is printed whole under it, also with the output cut to 100."""
        short = "A2 を決めた。" + "う" * (reading.SHORT_HANDOVER - 1 - len("A2 を決めた。"))
        root = self.worked_then_recorded(short)
        chars = {x.id: x.handover_chars for x in records.load(root).sessions}
        self.assertEqual((chars["決定01"], chars["取込01"]), (reading.SHORT_HANDOVER - 1, len(self.BEFORE) + 100))
        whole = ["決定01（A・11-06 に閉じた）", "次にすること: " + short, "1 つ前のセッション: 取込01（A・11-06 に閉じた）",
                 "次にすること: " + self.BEFORE, "分かったこと: " + "い" * 100]
        self.assertEqual(part(now(root), "引き継ぎ（枝ごとに、最後に閉じたセッション）（1）"), whole)
        self.assertEqual(part(now(root, "A"), "引き継ぎ（1）"), whole)
        lines = now(root)
        self.assertTrue(lines[lines.index("    1 つ前のセッション: 取込01（A・11-06 に閉じた）") + 1].startswith("      次にすること: 前の引き継ぎ"))
        english = part(now(root, lang="en"), "Handover (the session that closed last, per branch) (1)")
        self.assertEqual(english[2:4], ["before it: 取込01 (A, closed 11-06)", "next: " + self.BEFORE])
        with mock.patch.object(reading, "LIMIT", 100):
            self.assertEqual(part(now(root, "A"), "引き継ぎ（1）"), whole)

    def test_a_handover_of_400_characters_is_alone(self) -> None:
        """Negative control: at SHORT_HANDOVER characters, the handover of the session before it is not printed."""
        longer = "A2 を決めた。" + "う" * (reading.SHORT_HANDOVER - len("A2 を決めた。"))
        root = self.worked_then_recorded(longer)
        self.assertEqual({x.id: x.handover_chars for x in records.load(root).sessions}["決定01"], reading.SHORT_HANDOVER)
        for argv in ((), ("A",)):
            handover = [line for line in now(root, *argv) if "取込01" in line or "その前" in line]
            self.assertEqual(handover, [], argv)

    def test_a_short_handover_in_1_line_has_the_one_before_it_in_1_line_under_it(self) -> None:
        root = self.worked_then_recorded("A2 を決めた", screen="案を比べる")
        lines = part(now(root), "引き継ぎ（枝ごとに、最後に閉じたセッション）（3）")
        self.assertEqual(lines[:3], ["画面01（D・11-06 に閉じた）", "次にすること: 案を比べる", "決定01（A・11-06 に閉じた）次にすること: A2 を決めた"])
        self.assertEqual(len(lines), 4)
        self.assertTrue(lines[3].startswith("1 つ前のセッション: 取込01（A・11-06 に閉じた）次にすること: 前の引き継ぎああ"), lines[3][:40])
        self.assertTrue(lines[3].endswith("…（続き: branchrail show 取込01）"))

    def one_branch_finished(self, last: str) -> Path:
        """取込01 finishes the branch A and closes; 画面01 closes in the branch D1, which goes on. `last` closes later."""
        root = self.project()
        first = "画面01" if last == "取込01" else "取込01"
        hand = {"取込01": ["--next", "次の段階を設計する", "--found", "取り込みは 12 分で終わる"],
                "画面01": ["--next", "案を比べる"]}
        for argv in (["set", "A1", "done", "--by", "取込01", "--at", T0],
                     ["set", "A2", "dropped", "--why", "文字は取り出さずに済む", "--by", "取込01", "--at", T0],
                     ["set", "A", "done", "--by", "取込01", "--at", T0],
                     ["set", "D1-3", "doing", "--by", "画面01", "--at", T0],
                     ["close", *hand[first], "--by", first, "--at", "2026-11-06T10:00+09:00"],
                     ["close", *hand[last], "--by", last, "--at", "2026-11-06T11:00+09:00"]):
            self.assertEqual(call(root, *argv)[0], 0, argv)
        return root

    def test_the_session_that_closed_last_of_all_hands_over_from_a_finished_branch(self) -> None:
        """The session that finishes a stage and closes is the one the next session starts from."""
        root = self.one_branch_finished(last="取込01")
        self.assertEqual(part(now(root), "引き継ぎ（枝ごとに、最後に閉じたセッション）（2）"),
                         ["取込01（A・11-06 に閉じた）", "次にすること: 次の段階を設計する", "分かったこと: 取り込みは 12 分で終わる",
                          "画面01（D・11-06 に閉じた）次にすること: 案を比べる"])
        self.assertEqual(part(now(root, lang="en"), "Handover (the session that closed last, per branch) (2)")[:2],
                         ["取込01 (A, closed 11-06)", "next: 次の段階を設計する"])
        self.assertEqual(part(now(root, "D"), "引き継ぎ（1）"), ["画面01（D・11-06 に閉じた）", "次にすること: 案を比べる"])

    def test_a_finished_branch_does_not_hand_over_once_another_session_has_closed(self) -> None:
        root = self.one_branch_finished(last="画面01")
        self.assertEqual(part(now(root), "引き継ぎ（枝ごとに、最後に閉じたセッション）（1）"),
                         ["画面01（D・11-06 に閉じた）", "次にすること: 案を比べる"])
        self.assertEqual(part(now(root, "A"), "引き継ぎ（1）"),
                         ["取込01（A・11-06 に閉じた）", "次にすること: 次の段階を設計する", "分かったこと: 取り込みは 12 分で終わる"])

    def test_each_alternative_of_a_choice_hands_over_until_the_choice_is_finished(self) -> None:
        """The alternatives D1-2 and D1-3 of the choice D1 were tried in sessions of their own.
        Positive controls: both hand over, in the branch D and in `now D`. Negative controls: the earlier session of
        the same alternative, and a session that tried 2 alternatives, do not; once D1 is finished, 1 handover again."""
        root = self.project()
        steps = (("案b01", ["D1-2"], "b を見せる", "本文 10.7", "09:30"), ("両方01", ["D1-1", "D1-2"], "両方を見せる", "", "09:40"),
                 ("案a01", ["D1-2"], "a を見せる", "ボタン 6.7", "10:00"), ("案c01", ["D1-3"], "c を見せる", "幅 380", "11:00"))
        for session, tried, next_step, found, time in steps:
            at = f"2026-11-06T{time}+09:00"
            self.assertEqual(call(root, "start", session, "案を作る", "--at", at, "--by", session)[0], 0)
            for item_id in tried:
                self.assertEqual(call(root, "set", item_id, "doing", "--by", session, "--at", at)[0], 0)
            argv = ["close", "--next", next_step, *(["--found", found] if found else []), "--by", session, "--at", at]
            self.assertEqual(call(root, *argv)[0], 0, argv)
        title = "引き継ぎ（枝ごと、および案を比べて選ぶ項目では案ごとに、最後に閉じたセッション）（2）"
        both = ["案c01（D・11-06 に閉じた）", "次にすること: c を見せる", "分かったこと: 幅 380",
                "案a01（D・11-06 に閉じた）次にすること: a を見せる／分かったこと: ボタン 6.7"]
        self.assertEqual(part(now(root), title), both)
        self.assertEqual(part(now(root, "D"), title), both)
        english = "Handover (the session that closed last, per branch and per alternative of a choice) (2)"
        self.assertEqual(part(now(root, lang="en"), english)[3], "案a01 (D, closed 11-06) next: a を見せる / found: ボタン 6.7")
        for argv in (["ask", "D1", "どれにするか", "推奨は c"], ["pick", "D1", "c にする", "--keep", "D1-3", "--drop", "D1-1", "D1-2"]):
            self.assertEqual(call(root, *argv, "--by", "画面01", "--at", "2026-11-06T11:10+09:00")[0], 0, argv)
        # the sessions of the alternatives not chosen hand over nothing, also before D1 is finished.
        # 案c01 is short, and none of the sessions before it in the branch is of the alternative chosen
        chosen = ["案c01（D・11-06 に閉じた）", "次にすること: c を見せる", "分かったこと: 幅 380"]
        self.assertEqual(part(now(root), "引き継ぎ（枝ごとに、最後に閉じたセッション）（1）"), chosen)
        self.assertEqual(part(now(root, "D"), "引き継ぎ（1）"), chosen)
        self.assertEqual(call(root, "set", "D1", "done", "--evidence", "12 分", "notes.md", "測った値は 12 分 03 秒",
                              "--by", "画面01", "--at", "2026-11-06T11:10+09:00")[0], 0)
        self.assertEqual(part(now(root), "引き継ぎ（枝ごとに、最後に閉じたセッション）（1）"), chosen)

    def test_the_session_of_an_alternative_not_chosen_closed_last_hands_over_nothing(self) -> None:
        """C is chosen, and the session of a, not chosen, closed after it. Positive control: the
        handover of the session of c comes in its place. Negative control: a session that dropped its alternative
        itself before it closed keeps its handover (it may say why)."""
        root = self.project()
        for session, tried, next_step, time in (("案c01", "D1-3", "選ばれたら c を取り込む", "10:00"),
                                                ("案a01", "D1-2", "選ばれたら a を取り込む", "11:00")):
            at = f"2026-11-06T{time}+09:00"
            for argv in (["start", session, "案を作る"], ["set", tried, "doing"], ["close", "--next", next_step]):
                self.assertEqual(call(root, *argv, "--by", session, "--at", at)[0], 0, argv)
        # 案b01 drops D1-1 itself, then closes, before the others
        for argv in (["start", "案b01", "案をやめる"], ["set", "D1-1", "dropped", "--why", "読みにくい"],
                     ["close", "--next", "b は読みにくいのでやめた"]):
            self.assertEqual(call(root, *argv, "--by", "案b01", "--at", "2026-11-06T09:00+09:00")[0], 0, argv)
        title = "引き継ぎ（枝ごと、および案を比べて選ぶ項目では案ごとに、最後に閉じたセッション）"
        self.assertEqual(part(now(root), title)[:2], ["案a01（D・11-06 に閉じた）", "次にすること: 選ばれたら a を取り込む"])
        self.assertEqual(call(root, "pick", "D1", "c にする", "--keep", "D1-3", "--drop", "D1-2",
                              "--asked", "どれにするか", "推奨は c", "--by", "画面01", "--at", "2026-11-06T11:10+09:00")[0], 0)
        for argv in ((), ("D",)):
            text = "\n".join(now(root, *argv))
            self.assertNotIn("a を取り込む", text, argv)
            self.assertIn("案c01（D・11-06 に閉じた）\n    次にすること: 選ばれたら c を取り込む", text, argv)
            self.assertIn("b は読みにくいのでやめた", text, argv)

    ASKED = "あ" * 400 + "表の見た目を消してよいかをユーザーに聞く"

    def tried_then_asked(self, picked_by_asker: bool = False) -> Path:
        """取込01 hands over in the branch A, with a question to the user after its first 400 characters. 案b01 and
        案c01 try D1-2 and D1-3; 比較01 asks which, and closes. With `picked_by_asker`, 比較01
        has the user pick before it closes."""
        root = self.project()
        steps = [["set", "A1", "doing", "--by", "取込01", "--at", "2026-11-06T09:00+09:00"],
                 ["close", "--next", self.ASKED, "--by", "取込01", "--at", "2026-11-06T09:00+09:00"]]
        for session, tried, time in (("案b01", "D1-2", "10:00"), ("案c01", "D1-3", "10:10")):
            at = f"2026-11-06T{time}+09:00"
            steps += [["start", session, "案を作る", "--by", session, "--at", at],
                      ["set", tried, "doing", "--by", session, "--at", at],
                      ["close", "--next", f"選ばれたら {tried} を取り込む", "--by", session, "--at", at]]
        at = "2026-11-06T10:30+09:00"
        steps += [["start", "比較01", "案を比べる", "--by", "比較01", "--at", at],
                  ["ask", "D1", "どれにするか", "推奨は c", "--by", "比較01", "--at", at]]
        if picked_by_asker:
            steps.append(["pick", "D1", "c にする", "--keep", "D1-3", "--drop", "D1-2", "--by", "比較01", "--at", at])
        steps.append(["close", "--next", "ユーザーに D1 を選んでもらう", "--by", "比較01", "--at", at])
        for argv in steps:
            self.assertEqual(call(root, *argv)[0], 0, argv)
        return root

    def test_the_alternatives_of_a_choice_not_decided_hand_over_after_the_branches(self) -> None:
        """Positive control: the handover of the branch A, which closed before the alternatives,
        comes before theirs. The session that asked, which closed last, is whole."""
        root = self.tried_then_asked()
        lines = part(now(root), "引き継ぎ（枝ごと、および案を比べて選ぶ項目では案ごとに、最後に閉じたセッション）（4）")
        self.assertEqual(lines[:2], ["比較01（D・11-06 に閉じた）", "次にすること: ユーザーに D1 を選んでもらう"])
        self.assertEqual([line.split("（")[0] for line in lines[2:]], ["取込01", "案c01", "案b01"])
        self.assertEqual(len(lines[2]), reading.LINE_LIMIT)

    def test_once_the_choice_is_picked_the_handover_that_asked_for_it_is_1_line(self) -> None:
        """Positive control: once D1 is picked, 比較01 and the alternative chosen, which closed before
        the pick, are 1 line each, and the handover of the branch A is whole: its question to the user is printed."""
        root = self.tried_then_asked()
        self.assertEqual(call(root, "pick", "D1", "c にする", "--keep", "D1-3", "--drop", "D1-2", "--by", "画面01",
                              "--at", "2026-11-06T11:00+09:00")[0], 0)
        lines = part(now(root), "引き継ぎ（枝ごと、および案を比べて選ぶ項目では案ごとに、最後に閉じたセッション）（3）")
        self.assertEqual(lines, ["取込01（A・11-06 に閉じた）", "次にすること: " + self.ASKED,
                                 "比較01（D・11-06 に閉じた）次にすること: ユーザーに D1（現在は進行中） を選んでもらう",
                                 "案c01（D・11-06 に閉じた）次にすること: 選ばれたら D1-3 を取り込む"])
        english = part(now(root, lang="en"), "Handover (the session that closed last, per branch and per alternative")
        self.assertEqual(english[:2], ["取込01 (A, closed 11-06)", "next: " + self.ASKED])
        # in the branch D alone, no other handover can be whole: the session that closed last is, as before
        self.assertEqual(part(now(root, "D"), "引き継ぎ（枝ごと、および案を比べて選ぶ項目では案ごとに、最後に閉じたセッション）（2）")[:2],
                         ["比較01（D・11-06 に閉じた）", "次にすること: ユーザーに D1（現在は進行中） を選んでもらう"])

    def test_a_session_that_saw_the_pick_before_it_closed_stays_whole(self) -> None:
        """Negative control: 比較01 had the user pick before it closed, so its handover is written
        after the decision: it is whole, and the branch A is 1 line, as before."""
        root = self.tried_then_asked(picked_by_asker=True)
        lines = part(now(root), "引き継ぎ（枝ごと、および案を比べて選ぶ項目では案ごとに、最後に閉じたセッション）（3）")
        self.assertEqual(lines[:2], ["比較01（D・11-06 に閉じた）", "次にすること: ユーザーに D1 を選んでもらう"])
        self.assertEqual([line.split("（")[0] for line in lines[2:]], ["案c01", "取込01"])

    def test_a_long_line_is_cut(self) -> None:
        root = self.project()
        self.assertEqual(call(root, "start", "長い01", "あ" * 900, "--at", T0, "--by", "長い01")[0], 0)
        line = next(line for line in part(now(root), "進行中のセッション（3）") if line.startswith("長い01 "))
        self.assertEqual((line[:10], len(line), line[-1]), ("長い01 あああああ", reading.LINE_LIMIT, "…"))


class NowAsks(Temp):
    """The items that wait for a decision: every question and recommendation is printed whole, beside the limit."""
    QUESTION = "古い版の文書も検索に出すか"

    def asking(self, *recommendations: str, name: str = "proj") -> tuple[Path, list[str]]:
        """A project with 1 more item that waits for a decision for each recommendation. The lines that `now` is to print."""
        root, lines = self.project(name), []
        for number, text in enumerate(recommendations, start=3):
            for argv in (["add", "A", f"案 {number}"], ["ask", f"A{number}", self.QUESTION, text, "--by", "取込01", "--at", T0]):
                self.assertEqual(call(root, *argv)[0], 0, argv)
            lines.append(f"A{number} 案 {number} — 質問: {self.QUESTION}／{text}")
        return root, lines

    def short(self, number: int) -> str:
        return f"A{number} 案 {number} — 質問: {self.QUESTION}（続き: branchrail show A{number}）"

    def test_5_questions_with_long_recommendations_are_all_whole(self) -> None:
        """The room of 600 characters showed 2 of these 5, and the line of 300 cut each recommendation."""
        root, lines = self.asking(*(f"推奨は {n}。" + "あ" * 264 for n in range(5)))
        self.assertEqual([len(line) for line in lines], [297] * 5)
        self.assertEqual(part(now(root), "判断待ち（5）"), lines)
        self.assertEqual(part(now(root, "D"), "判断待ち（すべての枝）（5）"), lines)
        with mock.patch.object(reading, "LIMIT", 100):                    # they are never cut
            self.assertEqual(part(now(root), "判断待ち（5）"), lines)

    def test_a_recommendation_longer_than_a_line_is_whole(self) -> None:
        root, lines = self.asking("推奨は「出さない」。" + "あ" * 900)
        self.assertEqual(part(now(root), "判断待ち（1）"), lines)
        self.assertGreater(len(lines[0]), 3 * reading.LINE_LIMIT)

    def test_the_questions_take_no_room_from_the_other_kinds(self) -> None:
        """With exactly the room that the other kinds need, nothing is cut. With 1 character less, 1 line is."""
        root, lines = self.asking(*(["あ" * 400] * 4))
        with mock.patch.object(reading, "LIMIT", 10 ** 6):
            roomy = now(root)
        self.assertEqual(asked(roomy), len("判断待ち（4）") + 1 + sum(len(line) + 3 for line in lines))
        needed = len("\n".join(roomy)) - how(roomy) - asked(roomy)
        with mock.patch.object(reading, "LIMIT", needed):
            self.assertEqual(now(root), roomy)
        with mock.patch.object(reading, "LIMIT", needed - 1):
            tight = now(root)
        self.assertEqual(len(tight), len(roomy))                           # the last line gave way to "and 1 more"
        self.assertEqual([line for line in tight if line.strip() == "ほか 1 件"], ["  ほか 1 件"])
        self.assertEqual(part(tight, "判断待ち（4）"), lines)

    def test_over_2400_characters_a_line_ends_at_its_question(self) -> None:
        self.assertEqual(reading.ASKS_LIMIT, 2400)
        root, lines = self.asking(*(["あ" * 236] * 12))
        self.assertEqual({len(line) for line in lines}, {263, 265})             # the median of the records: 263
        self.assertEqual(sum(len(line) for line in lines[:9]), 2371)
        printed = part(now(root), "判断待ち（12）")
        self.assertEqual(printed[:9], lines[:9])
        self.assertEqual(printed[9:], [self.short(12), self.short(13), self.short(14)])
        self.assertEqual(sum(self.QUESTION in line for line in printed), 12)      # every question is there
        english = part(now(root, lang="en"), "Waiting for a decision (12)")
        self.assertEqual(english[9], f"A12 案 12 - question: {self.QUESTION} (the rest: branchrail show A12)")
        self.assertEqual(english[0], f"A3 案 3 - question: {self.QUESTION} / " + "あ" * 236)

    def test_exactly_2400_characters_are_whole_and_1_more_is_not(self) -> None:
        for extra, last in ((0, None), (1, self.short(11))):
            with self.subTest(extra=extra):
                texts = ["あ" * 236] * 8 + ["あ" * (2400 - 2106 - len(f"A11 案 11 — 質問: {self.QUESTION}／") + extra)]
                root, lines = self.asking(*texts, name=f"p{extra}")
                self.assertEqual(sum(len(line) for line in lines), 2400 + extra)
                self.assertEqual(part(now(root), "判断待ち（9）"), [*lines[:8], last or lines[8]])

    def test_a_short_line_after_one_that_did_not_fit_is_whole(self) -> None:
        """Each line is looked at by itself: what does not fit takes no room from a later one that does."""
        root, lines = self.asking("あ" * 2000, "あ" * 2000, "あ" * 340)
        self.assertEqual(part(now(root), "判断待ち（3）"), [lines[0], self.short(4), lines[2]])

    def test_an_item_that_waits_without_a_question_does_not_stop_now(self) -> None:
        """A status written by hand: no line of the history holds a question."""
        root, _ = self.asking()
        path = root / "branchrail" / "items" / "A1.md"
        path.write_text(path.read_text(encoding="utf-8").replace("status: todo", "status: ask"), encoding="utf-8", newline="\n")
        self.assertEqual(part(now(root), "判断待ち（1）"), ["A1 文書を集める"])
        with mock.patch.object(reading, "ASKS_LIMIT", 5):
            self.assertEqual(part(now(root), "判断待ち（1）"), ["A1 文書を集める — 質問: （続き: branchrail show A1）"])


class NowHowToWork(Temp):
    """The text on how to work in the step: the project's own md comes first, and the text has a limit of its own."""

    def building(self, *more: list[str]) -> Path:
        root = self.project()
        for argv in (["set", "S3", "doing", "--by", "取込01", "--at", T0], *more):
            self.assertEqual(call(root, *argv)[0], 0, argv)
        return root

    def own(self, root: Path, text: str, name: str = "build") -> None:
        folder = root / "branchrail" / "steps"
        folder.mkdir(exist_ok=True)
        (folder / f"{name}.md").write_text(text, encoding="utf-8", newline="\n")

    def test_the_md_of_the_project_comes_before_the_one_of_the_skill(self) -> None:
        root = self.building()
        self.assertEqual(len(part(now(root), "現在のステップ: S3 実装")), 21)
        self.own(root, "# 作る\n\n## 目的\n\n動く形にする。\n\n## すること\n\n1. 作る\n2. 確かめる\n")
        lines = now(root)
        self.assertEqual(lines[1:7], ["現在のステップ: S3 実装 — ステップ 3 で達成すること。", "  目的:", "  動く形にする。",
                                      "  すること:", "  1. 作る", "  2. 確かめる"])
        self.assertFalse(lines[7].startswith(" "))
        self.assertEqual(how(lines), len("目的:動く形にする。すること:1. 作る2. 確かめる"))

    def test_only_the_title_and_the_empty_lines_are_left_out(self) -> None:
        root = self.building()
        self.own(root, "\n# 作る\n本文  \n\n# 二つ目\n### 小見出し\n##  すること \n#見出しでない\n")
        self.assertEqual(now(root)[2:8], ["  本文", "  # 二つ目", "  ### 小見出し", "  すること:", "  #見出しでない",
                                          "進行中のセッション（2）"])
        self.own(root, "見出しの無い本文\n# 題\n")
        self.assertEqual(part(now(root), STEP_LINE), ["見出しの無い本文", "# 題"])

    def test_a_text_up_to_the_limit_is_whole_and_a_longer_one_says_where_the_rest_is(self) -> None:
        root = self.building()
        limit = records.STEP_DOC_LIMIT["ja"]
        head = "# 作る\n\n## 目的\n\n" + "あ" * (limit - 503) + "\n"
        self.own(root, head + "い" * 500 + "\n")
        lines = now(root)
        self.assertEqual(part(lines, STEP_LINE), ["目的:", "あ" * (limit - 503), "い" * 500])
        self.assertEqual(how(lines), limit)
        self.own(root, head + "い" * 501 + "\nう\n")
        for lang, rest in (("ja", "…（続き: branchrail/steps/build.md）"), ("en", "... (the rest: branchrail/steps/build.md)")):
            self.assertEqual(part(now(root, lang=lang), STEP_LINE), ["目的:", "あ" * (limit - 503), rest], lang)
        self.assertIn("検査: エラー 0・警告 1", now(root))

    def test_the_limit_is_the_one_of_the_language_of_the_project(self) -> None:
        english = self.tmp / "english"
        english.mkdir()
        self.assertEqual(call(english, "init", "--goal", "Find a document in 1 second.", lang="en")[0], 0)
        limit = records.STEP_DOC_LIMIT["en"]
        self.assertGreater(limit, records.STEP_DOC_LIMIT["ja"])
        for lang in ("en", "ja"):
            self.own(english, "a" * (limit - 100) + "\n" + "b" * 100 + "\n", "prepare")
            self.assertEqual(part(now(english, lang=lang), STEP_LINE), ["a" * (limit - 100), "b" * 100], lang)
            self.own(english, "a" * (limit - 100) + "\n" + "b" * 101 + "\n", "prepare")
            cut = part(now(english, lang=lang), STEP_LINE)
            self.assertEqual((len(cut), cut[0]), (2, "a" * (limit - 100)), lang)
            self.assertIn("branchrail/steps/prepare.md", cut[1], lang)

    def test_the_text_takes_no_room_from_the_other_kinds(self) -> None:
        root = self.building()
        self.own(root, "あ\n")
        short = now(root)
        self.own(root, "あ" * 800 + "\n")
        with mock.patch.object(reading, "LIMIT", len("\n".join(short)) - 1):      # the short one just fits
            self.assertEqual(now(root), [*short[:2], "  " + "あ" * 800, *short[3:]])
            self.own(root, "あ" * 800 + "\nい\n")                    # 1 more line: its indent and its end are counted
            self.assertNotEqual(now(root)[4:], short[3:])

    def test_with_several_steps_in_progress_the_text_is_under_1_of_them(self) -> None:
        root = self.building(["set", "S2", "doing", "--by", "取込01", "--at", T0],
                             ["add", "S2", "探し方", "--id", "B", "--by", "取込01", "--at", T0],
                             ["add", "B", "語で探す", "--by", "取込01", "--at", T0])
        design = (STEPS / "2-design.ja.md").read_text(encoding="utf-8").splitlines()[4]
        build = (STEPS / "3-build.ja.md").read_text(encoding="utf-8").splitlines()[4]
        self.assertNotEqual(design, build)
        lines = now(root)
        self.assertEqual(lines[1], "現在のステップ: S2 設計 — ステップ 2 で達成すること。（進め方: branchrail now S2）")
        self.assertEqual(lines[2:5], ["現在のステップ: S3 実装 — ステップ 3 で達成すること。", "  目的:", "  " + build])
        self.assertEqual(now(root, "A")[1:5], lines[1:5])                        # a branch in the last step
        self.assertEqual(now(root, "S4")[1:5], lines[1:5])                       # a step that is not in progress
        for named in ("S2", "B", "B1"):                                         # the step, a branch in it, an item
            lines = now(root, named)
            self.assertEqual(lines[1:4], ["現在のステップ: S2 設計 — ステップ 2 で達成すること。", "  目的:", "  " + design],
                             named)
            self.assertEqual(part(lines, "現在のステップ: S3"), [], named)
            self.assertIn("現在のステップ: S3 実装 — ステップ 3 で達成すること。（進め方: branchrail now S3）", lines, named)

    def test_a_step_of_the_project_and_an_md_that_is_not_there(self) -> None:
        root = self.building()
        path = root / "branchrail" / "items" / "S3.md"
        path.write_text(path.read_text(encoding="utf-8").replace("step: build", "step: review"), encoding="utf-8",
                        newline="\n")
        lines = now(root)
        self.assertEqual(lines[1], "現在のステップ: S3 実装 — ステップ 3 で達成すること。")
        self.assertEqual(part(lines, STEP_LINE), [])
        self.assertTrue(lines[-1].startswith("このワークツリーで進行中のセッションが 2 個あります: "))   # 取込01 and 画面01
        self.own(root, "## 目的\n\n見直す。\n", "review")
        self.assertEqual(part(now(root), STEP_LINE), ["目的:", "見直す。"])


class AStepMdThatCannotBeOpened(DemoCopy):
    """A step md that another program holds open is an error of the check, as it is said. No command stops on it."""

    STEP_MD = "branchrail/steps/build.md"          # the md of the project for S3, the step in progress
    COMMANDS = (("check",), ("build", "--at", TODAY), ("show", "S3"), ("now", "--at", TODAY))

    def commands(self, root: Path) -> tuple[dict[str, tuple[int, str, str]], dict]:
        """What each of the 4 commands gives back, and the data of the diagram that `build` made."""
        said, drawn = {}, {}
        for argv in self.COMMANDS:
            said[argv[0]] = call(root, *argv)
            if argv[0] == "build":
                page = (root / "branchrail" / "_out" / "map.html").read_text(encoding="utf-8")
                drawn = json.loads(re.search(r'id="branchrail-data">(.*?)</script>', page, re.S).group(1))
        return said, drawn

    def test_check_build_show_and_now_say_so_and_go_on(self) -> None:
        root = self.fresh()
        write(self.STEP_MD, "# 実装\n\n## 目的\n\nこのプロジェクトの進め方。\n")(root)
        readable, drawn = self.commands(root)
        hold(self.STEP_MD)(root)
        with mock.patch.object(records, "READ_TRIES", 2):
            held, held_drawn = self.commands(root)
        warning = "警告  branchrail/items/B2-1.md  完了なのに、裏付けの行がありません  [evidence-none]\n"
        error = ("エラー  branchrail/steps/build.md  ステップの md を開けません（ほかのプログラムが開いたままにしていないかを確認してください）"
                 "  [step-doc-unreadable]\n")
        # check: the md that can be read adds nothing (negative control); the md held open is 1 error
        self.assertEqual(readable["check"], (0, "エラー 0・警告 1（項目 52・セッション 16）\n" + warning, ""))
        self.assertEqual(held["check"], (1, "エラー 1・警告 1（項目 52・セッション 16）\n" + error + warning, ""))
        # build: the diagram is made, with the error, and without the text on how to work in the step
        self.assertEqual(held["build"], (0, "図: branchrail/_out/map.html\n", ""))
        self.assertEqual(readable["build"], held["build"])
        self.assertEqual([d["check"] for d in (drawn, held_drawn)],
                         [{"errors": 0, "warnings": 1}, {"errors": 1, "warnings": 1}])
        self.assertIn({"level": "error", "code": "step-doc-unreadable", "path": self.STEP_MD,
                       "text": error.split("  ")[2]}, held_drawn["findings"])
        steps = [next(i for i in d["items"] if i["id"] == "S3") for d in (drawn, held_drawn)]
        self.assertEqual([s.get("guide", {}).get("file") for s in steps], [self.STEP_MD, None])
        # show: the same as when the md can be read
        self.assertEqual(readable["show"][0], 0)
        self.assertEqual(held["show"], readable["show"])
        # now: where the project stands, with the error counted, and without the text on how to work in the step
        code, out, err = readable["now"]
        lines = out.splitlines()
        self.assertEqual((code, err, lines[1:4]), (0, "", ["現在のステップ: S3 実装 — 決めた探し方で、1 秒で返る検索を、動く形にする。",
                                                         "  目的:", "  このプロジェクトの進め方。"]))
        at = lines.index("検査: エラー 0・警告 1")
        self.assertEqual(lines[at + 1], B21)
        expected = lines[:2] + lines[4:at] + ["検査: エラー 1・警告 1", "  " + error.rstrip("\n")] + lines[at + 1:]
        self.assertEqual(held["now"], (0, "\n".join(expected) + "\n", ""))


# ---------------------------------------------------------------- show

class Show(unittest.TestCase):
    def show(self, *argv: str, lang: str = "ja") -> tuple[int, list[str], str]:
        code, out, err = call(DEMO, "show", *argv, lang=lang)
        return code, out.splitlines(), err

    def test_a_dropped_item_shows_why(self) -> None:
        self.assertEqual(self.show("B6"), (0, ["B6 質問文を AI に書き直させる — 中止", "親の項目: B 検索の質 ← S3 実装", "履歴（1）",
                                               "  2026-11-04 15:30 検索01 中止｜応答が 0.4 秒から 1.9 秒に延びた"], ""))

    def test_alternatives_and_what_comes_next(self) -> None:
        lines = self.show("D2")[1]
        self.assertEqual(lines[:6], ["D2 結果に該当の箇所を出す — 進行中", "親の項目: D 画面 ← S3 実装",
                                     "次にすること: 2 つの案の画面を並べて比べる", "案（比べて 1 つを選ぶ）（2）",
                                     "  D2-1 該当の箇所を 2 行で出す — 進行中", "  D2-2 該当の語に色を付ける — 進行中"])

    def test_a_question_and_the_artifacts(self) -> None:
        lines = self.show("A5")[1]
        self.assertEqual(lines[2:4], ["成果物: branchrail/artifacts/A5/", "  古い版が上位に入った質問.md"])
        self.assertEqual(lines[-1], "  2026-11-12 10:20 取込03 判断待ち｜質問: 古い版の文書も検索に出すか｜"
                                    "推奨: 推奨は「出さない」。古い版が上位 5 件に入った質問が 200 件のうち 23 件あった")

    def test_what_must_come_first_and_the_evidence(self) -> None:
        lines = self.show("B3")[1]
        self.assertIn("先に完了が必要な項目: B1（進行中）・B2（進行中）", lines)
        lines = self.show("S1-1")[1]
        self.assertEqual(lines[lines.index("裏付け（1）") + 1], "  1. 目的は 1 文（branchrail/goal.md）")

    def test_a_session(self) -> None:
        self.assertEqual(self.show("運用01")[1], [
            "セッション 運用01 毎晩の実行と失敗の通知 — 中断", "目的: 毎晩の実行を登録して、失敗したら通知する。",
            "開始 2026-11-08 13:00・終了 2026-11-08 15:20・ワークツリー docsearch・ブランチ main", "引き継ぎ（3）",
            "  中断: 通知先の一覧が届いていない", "  次にすること: 通知先の一覧が届いたら、失敗の通知を入れる",
            "  分かったこと: 毎晩の実行は登録した", "更新した項目（3）", "  2026-11-08 13:05 E 運用 — 進行中",
            "  2026-11-08 14:40 E1 毎晩の実行を登録する — 完了", "  2026-11-08 15:20 E2 失敗したら通知する — 持ち越し"])
        self.assertEqual(self.show("検索05")[1][0], "セッション 検索05 似た文をすばやく探す — 進行中")

    def test_an_id_that_is_not_there(self) -> None:
        self.assertEqual(self.show("ZZ"), (1, [], "中断しました。項目にもセッションにも、ZZ がありません\n"))

    def test_no_records(self) -> None:
        with tempfile.TemporaryDirectory() as empty:
            self.assertEqual(call(Path(empty), "show", "A")[0], 2)

    def test_english(self) -> None:
        self.assertEqual(self.show("B6", lang="en")[1][0], "B6 質問文を AI に書き直させる - Dropped")


class ShowArtifacts(Temp):
    """The artifact files in `show`: each by its name, and the files in a folder of by-products as 1 line with
    their number. Such a folder is one whose name starts with `_`."""

    def shown(self, root: Path, *names: str, lang: str = "ja") -> list[str]:
        """The lines under the line of the artifacts of D1, after files with these names were put there."""
        for name in names:
            path = root / "branchrail" / "artifacts" / "D1" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x\n", encoding="utf-8")
        code, out, err = call(root, "show", "D1", lang=lang)
        self.assertEqual((code, err), (0, ""))
        return part(out.splitlines(), ("成果物: branchrail/artifacts/D1/", "Artifacts: branchrail/artifacts/D1/"))

    def test_the_files_in_a_folder_of_by_products_are_1_line_with_their_number(self) -> None:
        """At the top and deeper, with the files of the folders inside it. A file is told by its own name."""
        root = self.project()
        names = ("result.txt", "_shots/a.png", "_shots/b.png", "_shots/deep/c.png", "tools/run.py",
                 "tools/__pycache__/run.cpython-314.pyc", "_notes.txt", "a_b/x.txt", "比べる/_tmp/1.txt", "比べる/_tmp/2.txt")
        self.assertEqual(self.shown(root, *names), ["_notes.txt", "_shots/（3 個）", "a_b/x.txt", "result.txt",
                                                    "tools/__pycache__/（1 個）", "tools/run.py", "比べる/_tmp/（2 個）"])
        self.assertEqual(self.shown(root, lang="en"), ["_notes.txt", "_shots/ (files: 3)", "a_b/x.txt", "result.txt",
                                                       "tools/__pycache__/ (files: 1)", "tools/run.py", "比べる/_tmp/ (files: 2)"])

    def test_files_in_other_folders_are_printed_by_name(self) -> None:
        """Negative control: no folder of by-products, and nothing is counted."""
        root = self.project()
        self.assertEqual(self.shown(root, "result.txt", "画面/a.png", "画面/b.png", "画面/比べる/c_1.png"),
                         ["result.txt", "画面/a.png", "画面/b.png", "画面/比べる/c_1.png"])
        self.assertEqual(call(DEMO, "show", "A5")[1].splitlines()[2:4],
                         ["成果物: branchrail/artifacts/A5/", "  古い版が上位に入った質問.md"])


# ---------------------------------------------------------------- the backup and the real git

class NoGit(Temp):
    def test_without_git_nothing_is_compared(self) -> None:
        root = self.project()
        self.assertEqual(outside.run(records.load(root)), [])


@unittest.skipUnless(GIT, "git is not installed")
class Repo(Temp):
    USES_GIT = True

    @classmethod
    def setUpClass(cls) -> None:
        """1 repository with records at its top. Each test works on a copy of it."""
        cls.made = Path(tempfile.mkdtemp(prefix="branchrail-outside-")).resolve()
        cls.addClassCleanup(remove_tree, cls.made)
        root = cls.made / "proj"
        new_repo(root)
        (root / "app.py").write_text("print('v1')\n", encoding="utf-8")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "first")
        for argv in (["init", "--goal", "検索を作る。"],
                     *(["edit", f"S{n}", "--purpose", f"ステップ {n} で達成すること。"] for n in range(1, 5)),
                     ["start", "取込01", "文書を集める", "--at", T0],
                     ["add", "S3", "取り込み", "--id", "A"], ["add", "A", "文書を集める"], ["add", "A", "文字を取り出す"],
                     ["add", "S3", "画面", "--id", "D"], ["add", "D", "2 行で出す"], ["add", "D", "色を付ける"],
                     ["set", "A1", "doing", "--at", T0],
                     ["set", "A2", "hold", "--why", "後に回す", "--at", "2026-11-06T09:10+09:00"]):
            code, _, err = call(root, *argv, talk="main")
            assert code == 0, f"{argv}: {err}"

    def repo(self) -> Path:
        root = self.tmp / "proj"
        shutil.copytree(self.made / "proj", root)
        return root

    def run_all(self, root: Path, *argvs: list[str], talk: str) -> None:
        for argv in argvs:
            code, _, err = call(root, *argv, talk=talk)
            self.assertEqual(code, 0, f"{argv}: {err}")

    def found(self, root: Path) -> list[tuple[str, str]]:
        return [(f.code, f.path) for f in outside.run(records.load(root))]

    def commit(self, place: Path, name: str) -> None:
        (place / name).write_text("x\n", encoding="utf-8")
        git(place, "add", "-A")
        git(place, "commit", "-q", "-m", name)


I = "branchrail/items/"
A1_LINE = f"- {T0} 取込01 doing\n"


class LostHistory(Repo):
    def item(self, root: Path, name: str = "A1") -> Path:
        return root / "branchrail" / "items" / f"{name}.md"

    def take_out(self, root: Path) -> bytes:
        """Rewrite A1 by hand: the `doing` line goes, and the status says `done`."""
        path = self.item(root)
        before = path.read_bytes()
        text = before.decode("utf-8")
        self.assertIn(A1_LINE, text)
        path.write_text(text.replace(A1_LINE, "").replace("status: doing", "status: done"), encoding="utf-8",
                        newline="\n")
        return before

    def test_an_untouched_repository_has_none(self) -> None:
        self.assertEqual(self.found(self.repo()), [])

    def test_a_line_taken_out_by_hand_is_an_error(self) -> None:
        root = self.repo()
        self.take_out(root)
        self.assertEqual(self.found(root), [("history-lost", I + "A1.md")])
        code, out, _ = call(root, "check")
        self.assertEqual(code, 1)
        self.assertIn(f"エラー  branchrail/items/A1.md  バックアップにある履歴の行が、なくなっています: - {T0} 取込01 doing"
                      "（戻すには、次のコマンドを実行してください: branchrail restore --lines）  [history-lost]", out.splitlines())

    def test_a_changed_line_is_a_lost_line(self) -> None:
        root = self.repo()
        path = self.item(root, "A2")
        path.write_text(path.read_text(encoding="utf-8").replace("後に回す", "要らない"), encoding="utf-8", newline="\n")
        self.assertEqual(self.found(root), [("history-lost", I + "A2.md")])

    def test_other_changes_by_hand_are_fine(self) -> None:
        root = self.repo()
        path = self.item(root)
        text = path.read_text(encoding="utf-8").replace("title: 文書を集める", "title: 文書を全部集める")
        text = text.replace(A1_LINE, A1_LINE.replace(" doing", "  doing  ") + "- 2026-11-06T09:30+09:00 取込01 done\n")
        path.write_text(text.replace("status: doing", "status: done"), encoding="utf-8", newline="\n")
        self.assertEqual(self.found(root), [])

    def test_a_deleted_item_file_is_found(self) -> None:
        root = self.repo()
        self.item(root).unlink()
        self.assertEqual(self.found(root), [("history-lost", I + "A1.md")])

    def test_writing_commands_stop_and_change_nothing(self) -> None:
        root = self.repo()
        self.take_out(root)
        before, commits = snapshot(root / "branchrail"), git(root, "rev-list", "--count", backup.REF)
        for argv in (["set", "A2", "doing"], ["add", "A", "索引を作る"], ["close", "--next", "次"],
                     ["start", "画面01", "画面"], ["edit", "A2", "--title", "x"], ["backup"]):
            with self.subTest(argv=argv):
                self.assertEqual(stop_key(root, *argv, talk="main"), "history-lost-stop")
                self.assertEqual(snapshot(root / "branchrail"), before)
        self.assertEqual(git(root, "rev-list", "--count", backup.REF), commits)
        code, _, err = call(root, "set", "A2", "doing", talk="main")
        self.assertEqual(err.splitlines()[1], f"  branchrail/items/A1.md  バックアップにある履歴の行が、なくなっています: - {T0} 取込01 doing"
                                              "（戻すには、次のコマンドを実行してください: branchrail restore --lines）  [history-lost]")

    def test_without_the_stop_the_next_backup_forgets_the_line(self) -> None:
        """Why the commands stop: 1 write later, the newest backup holds the rewritten file."""
        root = self.repo()
        self.take_out(root)
        with mock.patch.object(commands, "_history_kept"):
            self.assertEqual(call(root, "set", "A2", "doing", talk="main")[0], 0)
        self.assertNotIn(A1_LINE.strip(), git(root, "show", f"{backup.REF}:items/A1.md"))
        self.assertIn(A1_LINE.strip(), git(root, "show", f"{backup.REF}~1:items/A1.md"))
        self.assertEqual(self.found(root), [])

    def test_restore_lines_puts_the_line_back_and_nothing_else(self) -> None:
        root = self.repo()
        before = self.take_out(root)
        code, out, err = call(root, "restore", "--lines")
        self.assertEqual((code, out, err), (0, "履歴の行を 1 行戻しました（A1）\n", ""))
        self.assertEqual(self.item(root).read_bytes(), before.replace(b"status: doing", b"status: done"))
        self.assertEqual(self.found(root), [])
        self.assertEqual(call(root, "set", "A2", "doing", talk="main")[0], 0)
        self.assertEqual(call(root, "restore", "--lines")[1], "なくなった履歴の行はありません\n")

    def test_restore_lines_keeps_the_lines_in_the_order_of_time(self) -> None:
        root = self.repo()
        path = self.item(root, "A2")
        self.run_all(root, ["set", "A2", "doing", "--at", "2026-11-06T09:20+09:00"],
                     ["set", "A2", "done", "--at", "2026-11-06T09:30+09:00"], talk="main")
        whole = path.read_text(encoding="utf-8")
        middle = "- 2026-11-06T09:20+09:00 取込01 doing\n"
        path.write_text(whole.replace(middle, ""), encoding="utf-8", newline="\n")
        self.assertEqual(call(root, "restore", "--lines")[0], 0)
        self.assertEqual(path.read_text(encoding="utf-8"), whole)

    def test_restore_lines_keeps_a_line_that_is_only_in_the_file(self) -> None:
        root = self.repo()
        path = self.item(root, "A2")
        old = "- 2026-11-06T09:10+09:00 取込01 hold | 後に回す\n"
        new = "- 2026-11-06T09:10+09:00 取込01 hold | 要らない\n"
        path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8", newline="\n")
        self.assertEqual(call(root, "restore", "--lines")[1], "履歴の行を 1 行戻しました（A2）\n")
        self.assertTrue(path.read_text(encoding="utf-8").endswith("## History\n" + old + new))

    def test_restore_lines_puts_a_changed_line_next_to_the_line_it_was(self) -> None:
        """The line that is only in the file has an earlier time than the last line of the backup."""
        root = self.repo()
        path = self.item(root, "A2")
        self.run_all(root, ["set", "A2", "doing", "--at", "2026-11-06T09:20+09:00"], talk="main")
        old = "- 2026-11-06T09:10+09:00 取込01 hold | 後に回す\n"
        new = "- 2026-11-06T09:10+09:00 取込01 hold | 要らない\n"
        last = "- 2026-11-06T09:20+09:00 取込01 doing\n"
        path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8", newline="\n")
        self.assertEqual(call(root, "restore", "--lines")[0], 0)
        self.assertTrue(path.read_text(encoding="utf-8").endswith("## History\n" + old + new + last))
        self.assertEqual([f.code for f in checks.run(records.load(root)) if f.level == "error"], [])

    def test_restore_lines_brings_a_deleted_file_back(self) -> None:
        root = self.repo()
        before = self.item(root).read_bytes()
        self.item(root).unlink()
        code, out, _ = call(root, "restore", "--lines")
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines()[0], "バックアップから 1 個のファイルを戻しました。バックアップと同じだったファイル: 13 個。"
                                              "バックアップと内容が違うので、そのままにしたファイル: なし")
        self.assertEqual(self.item(root).read_bytes(), before)
        self.assertEqual(self.found(root), [])

    def test_now_says_it_first(self) -> None:
        root = self.repo()
        self.take_out(root)
        lines = now(root)
        self.assertIn("履歴の行が 1 行、記録からなくなっています。ほかの作業より先に、次のコマンドを実行して戻してください: branchrail restore --lines", lines)
        line, under = checked(lines)
        self.assertTrue(line.startswith("検査: エラー 1"))
        self.assertTrue(under[0].startswith("エラー  ") and under[0].endswith("（戻すには、次のコマンドを実行してください: branchrail restore --lines）  [history-lost]"),
                        under)


class Drift(Repo):
    def place(self, root: Path, name: str, branch: str) -> Path:
        """A working place made before the session 取込01 of the records started (it is in progress)."""
        git(root, "worktree", "add", "-q", f"../{name}", "-b", branch)
        made_at(self.tmp / name)
        return self.tmp / name

    def test_a_working_place_that_no_session_ran_in(self) -> None:
        root = self.repo()
        self.place(root, "proj-try", "try")
        self.assertEqual(self.found(root), [("worktree-unrecorded", "../proj-try")])
        self.assertEqual(call(root, "check")[1].splitlines()[1],
                         "警告  ../proj-try  ワークツリー `../proj-try` が、記録にありません（そこで作業したセッションがありません）  [worktree-unrecorded]")

    def test_a_working_place_left_after_its_alternative_was_dropped(self) -> None:
        root = self.repo()
        there = self.place(root, "proj-color", "color")
        self.run_all(there, ["start", "画面01", "色を付ける", "--at", T0],
                     ["set", "D2", "doing", "--at", T0], talk="color")
        self.assertEqual(self.found(root), [])                   # the session is in progress
        self.run_all(there, ["set", "D2", "dropped", "--why", "色の区別がつきにくい", "--at", "2026-11-06T10:00+09:00"],
                     talk="color")
        self.assertEqual(self.found(root), [])                   # still in progress
        self.run_all(there, ["close", "--next", "2 行の案を進める", "--at", "2026-11-06T10:10+09:00"], talk="color")
        self.assertEqual(self.found(root), [("worktree-left", "../proj-color")])
        git(root, "worktree", "remove", "--force", "../proj-color")
        git(root, "branch", "-D", "color")
        self.assertEqual(self.found(root), [])

    def test_a_working_place_is_not_left_when_its_item_is_done(self) -> None:
        root = self.repo()
        there = self.place(root, "proj-lines", "lines")
        self.run_all(there, ["start", "画面01", "2 行で出す", "--at", T0], ["set", "D1", "done", "--at", T0],
                     ["close", "--next", "次", "--at", "2026-11-06T10:10+09:00"], talk="lines")
        self.assertEqual(self.found(root), [])                   # and its branch has nothing that `main` lacks

    def test_an_item_under_a_dropped_item_counts_as_dropped(self) -> None:
        root = self.repo()
        there = self.place(root, "proj-screen", "screen")
        self.run_all(there, ["start", "画面01", "画面", "--at", T0], ["set", "D1", "doing", "--at", T0],
                     ["set", "D2", "doing", "--at", T0], ["close", "--next", "次", "--at", "2026-11-06T10:10+09:00"],
                     talk="screen")
        self.assertEqual(self.found(root), [])
        self.run_all(root, ["set", "D", "dropped", "--why", "画面は作らない", "--at", "2026-11-06T11:00+09:00"], talk="main")
        self.assertEqual(self.found(root), [("worktree-left", "../proj-screen")])

    def test_the_first_working_place_is_never_left(self) -> None:
        root = self.repo()
        self.run_all(root, ["set", "A1", "dropped", "--why", "要らない", "--at", "2026-11-06T10:00+09:00"],
                     ["set", "A2", "dropped", "--why", "要らない", "--at", "2026-11-06T10:00+09:00"],
                     ["close", "--next", "次", "--at", "2026-11-06T10:10+09:00"], talk="main")
        self.assertEqual(self.found(root), [])

    def test_a_session_in_progress_whose_working_place_is_gone(self) -> None:
        """The working place of a session in progress is removed (as the harness removes the one of a
        subagent): `check` says so, with the command that closes the session. A closed session, and a session whose
        working place is only a name (the older form, or a folder elsewhere that shares the records), say nothing."""
        root = self.repo()
        there = self.place(root, "proj-try", "try")
        self.run_all(there, ["start", "試し01", "案を試す", "--at", T0], ["set", "D1", "doing", "--at", T0], talk="try")
        self.assertEqual(self.found(root), [])                   # negative control: the working place is there
        git(root, "worktree", "remove", "--force", "../proj-try")
        self.assertEqual(self.found(root), [("worktree-gone", "branchrail/sessions/試し01.md")])
        self.assertIn("警告  branchrail/sessions/試し01.md  セッションは進行中ですが、ワークツリー `../proj-try` がありません。"
                      "作業が終わっているなら、次のコマンドを実行して閉じてください: branchrail close --by 試し01 --cut \"<理由>\" --next \"<次にすること>\"",
                      call(root, "check")[1])
        self.assertIn("  警告  ワークツリーがない進行中のセッション 1: 試し01  [worktree-gone]", now(root))
        session = root / "branchrail" / "sessions" / "試し01.md"
        session.write_text(session.read_text(encoding="utf-8").replace("worktree: ../proj-try", "worktree: proj-try"),
                           encoding="utf-8", newline="\n")
        self.assertEqual(self.found(root), [])                   # a name alone: it may be a folder elsewhere
        session.write_text(session.read_text(encoding="utf-8").replace("worktree: proj-try", "worktree: ../proj-try"),
                           encoding="utf-8", newline="\n")
        self.run_all(root, ["close", "--by", "試し01", "--cut", "作業場所が消えた", "--next", "次",
                            "--at", "2026-11-06T10:00+09:00"], talk="main")
        self.assertEqual(self.found(root), [])

    def test_a_session_of_a_folder_without_git_that_shares_the_records_is_gone_only_with_the_folder(self) -> None:
        """`x/app` has no git and shares the records of the repository through branchrail.toml: its
        session has a path with a `/`, as the one of a working place does, and is not told while the folder is there."""
        root = self.repo()
        app = self.tmp / "x" / "app"
        app.mkdir(parents=True)
        self.run_all(app, ["init", "--records", "../../proj/branchrail"], ["start", "外01", "外のフォルダ", "--at", T0],
                     ["set", "D1", "doing", "--at", T0], talk="outside")
        self.assertEqual({s.id: s.worktree for s in records.load(root).sessions}["外01"], "../x/app")
        self.assertEqual(self.found(root), [])                   # negative control: the folder is there
        remove_tree(self.tmp / "x")
        self.assertEqual(self.found(root), [("worktree-gone", "branchrail/sessions/外01.md")])

    def test_a_session_that_goes_on_in_a_branch_of_its_own_counts_on_both_branches(self) -> None:
        """直し01 starts on main, and a branch `fix` is made in the same working place: the next
        command of its conversation adds `fix` to its branches, and once its items are done, `fix` not merged is told.
        A command for 取込01 with --by, run on `fix`, adds nothing to 取込01 (negative control)."""
        root = self.repo()
        self.run_all(root, ["start", "直し01", "直す", "--at", T0], talk="fix")
        git(root, "switch", "-q", "-c", "fix")
        self.run_all(root, ["set", "D2", "doing", "--by", "取込01", "--at", "2026-11-06T10:00+09:00"], talk="main")
        self.run_all(root, ["set", "D1", "doing", "--at", "2026-11-06T10:00+09:00"], talk="fix")
        sessions = root / "branchrail" / "sessions"
        self.assertIn("\nbranch: main fix\n", (sessions / "直し01.md").read_text(encoding="utf-8"))
        self.assertIn("\nbranch: main\n", (sessions / "取込01.md").read_text(encoding="utf-8"))
        self.commit(root, "fix.py")
        self.run_all(root, ["set", "D1", "done", "--at", "2026-11-06T10:10+09:00"],
                     ["close", "--next", "取り込む", "--at", "2026-11-06T10:20+09:00"], talk="fix")
        self.assertIn("\nbranch: main fix\n", (sessions / "直し01.md").read_text(encoding="utf-8"))  # once only
        git(root, "switch", "-q", "main")
        self.assertEqual(self.found(root), [("branch-unmerged", "branchrail/sessions/直し01.md")])
        self.assertIn("ブランチ main fix", call(root, "show", "直し01")[1])
        git(root, "merge", "-q", "fix")
        self.assertEqual(self.found(root), [])

    def test_commits_while_the_session_updated_no_item(self) -> None:
        root = self.repo()
        there = self.place(root, "proj-word", "word")
        self.run_all(there, ["start", "検索01", "単語で探す", "--at", T0], talk="word")
        self.commit(there, "word.py")
        self.assertEqual(self.found(root), [("commits-unrecorded", "branchrail/sessions/検索01.md")])
        self.assertIn("ブランチ `word` に、セッションの開始より後のコミットがあります", call(root, "check")[1])
        self.run_all(there, ["add", "S3", "単語で探す", "--id", "B"], ["set", "B", "doing"], talk="word")
        self.assertEqual(self.found(root), [])

    def test_a_commit_before_the_session_started_is_not_counted(self) -> None:
        root = self.repo()
        there = self.place(root, "proj-word", "word")
        self.commit(there, "word.py")
        self.run_all(there, ["start", "検索01", "単語で探す", "--at", LATER], talk="word")
        self.assertEqual(self.found(root), [])

    def test_a_commit_in_the_minute_the_session_started_is_not_counted(self) -> None:
        """The start is written to the minute, so a commit made seconds before it can have a later time."""
        root = self.repo()
        there = self.place(root, "proj-word", "word")
        self.commit(there, "word.py")
        self.run_all(there, ["start", "検索01", "単語で探す"], talk="word")
        self.assertEqual(self.found(root), [])

    def test_a_finished_branch_that_is_not_merged(self) -> None:
        root = self.repo()
        there = self.place(root, "proj-word", "word")
        self.commit(there, "word.py")
        self.run_all(there, ["start", "検索01", "単語で探す", "--at", T0], ["add", "S3", "単語で探す", "--id", "B"],
                     ["set", "B", "doing", "--at", T0], talk="word")
        self.assertEqual(self.found(root), [])                   # in progress
        self.run_all(there, ["set", "B", "done", "--at", "2026-11-06T10:00+09:00"], talk="word")
        self.assertEqual(self.found(root), [])                   # done, and the session is still open
        self.run_all(there, ["close", "--next", "次", "--at", "2026-11-06T10:10+09:00"], talk="word")
        self.assertEqual(self.found(root), [("branch-unmerged", "branchrail/sessions/検索01.md")])
        self.assertIn("ブランチ `word` が `main` にマージされていません", call(root, "check")[1])
        git(root, "merge", "-q", "word")
        self.assertEqual(self.found(root), [])

    def test_a_branch_whose_item_goes_on_is_not_reported(self) -> None:
        root = self.repo()
        there = self.place(root, "proj-word", "word")
        self.commit(there, "word.py")
        self.run_all(there, ["start", "検索01", "単語で探す", "--at", T0], ["add", "S3", "単語で探す", "--id", "B"],
                     ["set", "B", "doing", "--at", T0], ["close", "--next", "次", "--at", "2026-11-06T10:10+09:00"],
                     talk="word")
        self.assertEqual(self.found(root), [])

    def alternatives(self, root: Path) -> tuple[Path, Path]:
        """`D` is to choose 1 of `D1` and `D2`, and each is tried in its own working place."""
        self.run_all(root, ["edit", "D", "--pick"], talk="main")
        lines, color = self.place(root, "proj-lines", "lines"), self.place(root, "proj-color", "color")
        self.commit(lines, "lines.py")
        self.commit(color, "color.py")
        self.run_all(lines, ["start", "画面01", "2 行で出す", "--at", T0], ["set", "D1", "doing", "--at", T0], talk="lines")
        self.run_all(color, ["start", "画面02", "色を付ける", "--at", T0], talk="color")
        return lines, color

    def test_a_dropped_alternative_is_left_when_its_session_asked_above_it(self) -> None:
        """The session of the alternative that was not chosen wrote the question and the choice on the item above."""
        root = self.repo()
        lines, color = self.alternatives(root)
        self.run_all(color, ["set", "D2", "doing", "--at", T0],
                     ["ask", "D", "どちらで出すか", "2 行で出す。10 人のうち 9 人が読めた", "--at", "2026-11-06T10:00+09:00"],
                     ["pick", "D", "2 行で出す", "--keep", "D1", "--drop", "D2", "--at", "2026-11-06T10:10+09:00"],
                     ["close", "--next", "2 行の案を取り込む", "--at", "2026-11-06T10:20+09:00"], talk="color")
        self.assertEqual(self.found(root), [("worktree-left", "../proj-color")])        # while `D` goes on
        self.run_all(lines, ["set", "D1", "done", "--at", "2026-11-06T10:30+09:00"],
                     ["close", "--next", "次", "--at", "2026-11-06T10:40+09:00"], talk="lines")
        git(root, "merge", "-q", "lines")
        self.run_all(root, ["set", "D", "done", "--at", "2026-11-06T11:00+09:00"], talk="main")
        self.assertEqual(self.found(root), [("worktree-left", "../proj-color")])        # and when `D` is done
        self.assertNotIn("マージされていません", call(root, "check")[1])
        git(root, "worktree", "remove", "--force", "../proj-color")
        git(root, "branch", "-D", "color")
        self.assertEqual(self.found(root), [])

    def test_a_chosen_alternative_is_unmerged_while_the_item_above_it_goes_on(self) -> None:
        root = self.repo()
        lines, color = self.alternatives(root)
        self.run_all(color, ["set", "D2", "doing", "--at", T0], talk="color")
        self.run_all(lines, ["ask", "D", "どちらで出すか", "2 行で出す。10 人のうち 9 人が読めた", "--at", "2026-11-06T10:00+09:00"],
                     ["pick", "D", "2 行で出す", "--keep", "D1", "--drop", "D2", "--at", "2026-11-06T10:10+09:00"],
                     ["set", "D1", "done", "--at", "2026-11-06T10:20+09:00"], talk="lines")
        self.assertEqual(self.found(root), [])                   # the session is still open
        self.run_all(lines, ["close", "--next", "取り込む", "--at", "2026-11-06T10:30+09:00"], talk="lines")
        self.assertEqual(self.found(root), [("branch-unmerged", "branchrail/sessions/画面01.md")])
        git(root, "merge", "-q", "lines")
        self.assertEqual(self.found(root), [])

    def test_a_chosen_alternative_that_goes_on_has_its_branch_not_merged(self) -> None:
        """After `pick`, the chosen alternative is left in progress, and its session is closed: the
        check says that its branch is not merged, and what to do next. Once it is done, the warning of a finished
        branch takes its place, and the merge clears both."""
        root = self.repo()
        lines, color = self.alternatives(root)
        self.run_all(color, ["set", "D2", "doing", "--at", T0], ["close", "--next", "次", "--at", "2026-11-06T10:00+09:00"],
                     talk="color")
        self.run_all(lines, ["close", "--next", "選ばれたら取り込む", "--at", "2026-11-06T10:00+09:00"], talk="lines")
        self.run_all(root, ["ask", "D", "どちらで出すか", "2 行で出す。10 人のうち 9 人が読めた", "--at", "2026-11-06T10:10+09:00"],
                     talk="main")
        self.assertEqual(self.found(root), [])                   # negative control: nothing is chosen yet
        self.run_all(root, ["pick", "D", "2 行で出す", "--keep", "D1", "--drop", "D2", "--at", "2026-11-06T10:20+09:00"],
                     talk="main")
        self.assertEqual(sorted(self.found(root)), [("chosen-unmerged", "branchrail/items/D1.md"),
                                                    ("worktree-left", "../proj-color")])
        self.assertIn("警告  branchrail/items/D1.md  採用した案 D1 が終わっていないまま、そのブランチ `lines` が `main` に"
                      "マージされていません。手順は、この skill のフォルダの references/worktrees.ja.md の、"
                      "選んだ案をマージする節（4 節の 3）にあります。"
                      "案を完了にしてから（branchrail set D1 done --evidence ...）、マージしてください（git merge lines）  [chosen-unmerged]",
                      call(root, "check")[1].splitlines())
        self.assertIn("  警告  採用した案のマージされていないブランチ 1: lines  [chosen-unmerged]", now(root, talk="main"))
        self.run_all(root, ["ask", "D", "もう一度: どちらで出すか", "2 行で出す", "--at", "2026-11-06T10:25+09:00"],
                     talk="main")
        self.assertEqual(self.found(root), [("worktree-left", "../proj-color")])      # asked again: nothing is chosen
        self.run_all(root, ["pick", "D", "2 行で出す", "--keep", "D1", "--at", "2026-11-06T10:28+09:00"], talk="main")
        self.assertIn(("chosen-unmerged", "branchrail/items/D1.md"), self.found(root))
        self.run_all(root, ["set", "D1", "done", "--at", "2026-11-06T10:30+09:00"], talk="main")
        self.assertEqual(sorted(self.found(root)), [("branch-unmerged", "branchrail/sessions/画面01.md"),
                                                    ("worktree-left", "../proj-color")])
        git(root, "merge", "-q", "lines")
        self.assertEqual(self.found(root), [("worktree-left", "../proj-color")])

    def test_a_chosen_alternative_is_not_told_while_its_session_is_open_or_once_it_is_merged(self) -> None:
        """Negative controls: the session of the chosen alternative is still in progress, and then
        its branch is merged while the alternative goes on. A choice that dropped nothing while another alternative
        goes on says nothing either (D3 was dropped before the question): which one was kept is not in the records."""
        root = self.repo()
        lines, color = self.alternatives(root)
        self.run_all(color, ["set", "D2", "doing", "--at", T0], ["close", "--next", "次", "--at", "2026-11-06T10:00+09:00"],
                     talk="color")
        self.run_all(root, ["add", "D", "3 行で出す", "--option", "--id", "D3"],
                     ["set", "D3", "dropped", "--why", "長すぎる", "--at", "2026-11-06T10:00+09:00"],
                     ["ask", "D", "どちらで出すか", "2 行で出す。10 人のうち 9 人が読めた", "--at", "2026-11-06T10:10+09:00"],
                     ["pick", "D", "2 行で出す", "--keep", "D1", "--at", "2026-11-06T10:20+09:00"], talk="main")
        self.run_all(lines, ["close", "--next", "取り込む", "--at", "2026-11-06T10:30+09:00"], talk="lines")
        self.assertEqual(self.found(root), [])                   # nothing was dropped by the decision
        self.run_all(root, ["ask", "D", "もう一度: どちらで出すか", "2 行で出す", "--at", "2026-11-06T10:40+09:00"],
                     talk="main")
        self.run_all(lines, ["start", "画面03", "2 行を直す", "--at", "2026-11-06T10:50+09:00"],
                     ["set", "D1", "doing", "--at", "2026-11-06T10:50+09:00"], talk="lines2")
        self.run_all(root, ["pick", "D", "2 行で出す", "--keep", "D1", "--drop", "D2", "--at", "2026-11-06T11:00+09:00"],
                     talk="main")
        self.assertEqual(self.found(root), [("worktree-left", "../proj-color")])      # 画面03 is in progress
        self.run_all(lines, ["close", "--next", "取り込む", "--at", "2026-11-06T11:10+09:00"], talk="lines2")
        self.assertEqual(sorted(self.found(root)), [("chosen-unmerged", "branchrail/items/D1.md"),
                                                    ("worktree-left", "../proj-color")])
        git(root, "merge", "-q", "lines")
        self.assertEqual(self.found(root), [("worktree-left", "../proj-color")])

    def test_a_chosen_alternative_is_told_once_it_is_the_only_one_left(self) -> None:
        """The 1st decision keeps D1 and drops D3, while D2 goes on: `pick` writes nothing on the
        alternatives it keeps, so which of D1 and D2 was chosen is not in the records, and nothing is told. Asked
        again, the decision drops D2: D1 is told."""
        root = self.repo()
        lines, color = self.alternatives(root)
        self.run_all(color, ["set", "D2", "doing", "--at", T0], ["close", "--next", "次", "--at", "2026-11-06T10:00+09:00"],
                     talk="color")
        self.run_all(lines, ["close", "--next", "選ばれたら取り込む", "--at", "2026-11-06T10:00+09:00"], talk="lines")
        self.run_all(root, ["add", "D", "3 行で出す", "--option", "--id", "D3"],
                     ["ask", "D", "どれで出すか", "2 行で出す", "--at", "2026-11-06T10:10+09:00"],
                     ["pick", "D", "2 行で出す", "--keep", "D1", "--drop", "D3", "--at", "2026-11-06T10:20+09:00"], talk="main")
        self.assertEqual(self.found(root), [])
        self.run_all(root, ["ask", "D", "もう一度: どれで出すか", "2 行で出す", "--at", "2026-11-06T10:30+09:00"],
                     ["pick", "D", "2 行で出す", "--keep", "D1", "--drop", "D2", "--at", "2026-11-06T10:40+09:00"], talk="main")
        self.assertEqual(sorted(self.found(root)), [("chosen-unmerged", "branchrail/items/D1.md"),
                                                    ("worktree-left", "../proj-color")])

    def test_a_chosen_alternative_whose_sibling_was_dropped_before_the_question(self) -> None:
        """`pick` cannot drop an alternative that is dropped already: it keeps the one left, and the
        check tells its branch. Once the chosen alternative, or the item above it, is dropped, it is not told."""
        root = self.repo()
        lines, color = self.alternatives(root)
        self.run_all(color, ["set", "D2", "dropped", "--why", "見にくい", "--at", T0],
                     ["close", "--next", "次", "--at", "2026-11-06T10:00+09:00"], talk="color")
        self.run_all(lines, ["close", "--next", "選ばれたら取り込む", "--at", "2026-11-06T10:00+09:00"], talk="lines")
        self.assertEqual(self.found(root), [("worktree-left", "../proj-color")])      # no question, no choice
        self.run_all(root, ["ask", "D", "2 行で出すか", "2 行で出す", "--at", "2026-11-06T10:10+09:00"],
                     ["pick", "D", "2 行で出す", "--keep", "D1", "--at", "2026-11-06T10:20+09:00"], talk="main")
        self.assertEqual(sorted(self.found(root)), [("chosen-unmerged", "branchrail/items/D1.md"),
                                                    ("worktree-left", "../proj-color")])
        self.run_all(root, ["set", "D1", "dropped", "--why", "やめた", "--at", "2026-11-06T10:30+09:00"], talk="main")
        self.assertNotIn("chosen-unmerged", [code for code, _ in self.found(root)])
        self.run_all(root, ["set", "D1", "doing", "--at", "2026-11-06T10:40+09:00"], talk="main")
        self.assertIn("chosen-unmerged", [code for code, _ in self.found(root)])
        self.run_all(root, ["set", "D", "dropped", "--why", "画面は作らない", "--at", "2026-11-06T10:50+09:00"], talk="main")
        self.assertNotIn("chosen-unmerged", [code for code, _ in self.found(root)])

    def test_an_item_below_a_dropped_alternative_counts_as_the_alternative(self) -> None:
        """The session updated the item above the alternatives and an item 2 levels below it."""
        root = self.repo()
        _, color = self.alternatives(root)
        self.run_all(color, ["add", "D2", "色を選ぶ", "--id", "D2a"], ["set", "D2a", "doing", "--at", T0],
                     ["ask", "D", "どちらで出すか", "2 行で出す。10 人のうち 9 人が読めた", "--at", "2026-11-06T10:00+09:00"],
                     ["close", "--next", "返事を待つ", "--at", "2026-11-06T10:10+09:00"], talk="color")
        self.assertEqual(self.found(root), [])                   # nothing is chosen yet
        self.run_all(root, ["pick", "D", "2 行で出す", "--keep", "D1", "--drop", "D2", "--at", "2026-11-06T11:00+09:00"],
                     talk="main")
        self.assertEqual(self.found(root), [("worktree-left", "../proj-color")])

    def test_an_item_above_alternatives_counts_when_the_session_updated_nothing_below_it(self) -> None:
        root = self.repo()
        self.run_all(root, ["edit", "D", "--pick"], talk="main")
        there = self.place(root, "proj-screen", "screen")
        self.run_all(there, ["start", "画面02", "画面", "--at", T0],
                     ["set", "D", "dropped", "--why", "画面は作らない", "--at", "2026-11-06T10:00+09:00"],
                     ["close", "--next", "次", "--at", "2026-11-06T10:10+09:00"], talk="screen")
        self.assertEqual(self.found(root), [("worktree-left", "../proj-screen")])

    def test_an_item_above_items_that_are_not_alternatives_counts(self) -> None:
        """`D` is not marked as a choice: what the session did on `D` can be on its branch."""
        root = self.repo()
        there = self.place(root, "proj-color", "color")
        self.commit(there, "color.py")
        self.run_all(there, ["start", "画面02", "画面", "--at", T0], ["set", "D", "doing", "--at", T0],
                     ["set", "D2", "dropped", "--why", "色の区別がつきにくい", "--at", "2026-11-06T10:00+09:00"],
                     ["close", "--next", "次", "--at", "2026-11-06T10:10+09:00"], talk="color")
        self.assertEqual(self.found(root), [])                   # `D` goes on
        self.run_all(root, ["set", "D", "done", "--at", "2026-11-06T11:00+09:00"], talk="main")
        self.assertEqual(self.found(root), [("branch-unmerged", "branchrail/sessions/画面02.md")])

    def test_the_branch_of_the_first_working_place_is_never_unmerged(self) -> None:
        root = self.repo()
        self.run_all(root, ["set", "A1", "done", "--at", "2026-11-06T10:00+09:00"],
                     ["set", "A2", "dropped", "--why", "要らない", "--at", "2026-11-06T10:00+09:00"],
                     ["close", "--next", "次", "--at", "2026-11-06T10:10+09:00"], talk="main")
        self.commit(root, "more.py")
        self.assertEqual(self.found(root), [])

    def test_a_project_in_a_folder_below_is_not_compared(self) -> None:
        root = self.repo()
        self.place(root, "proj-try", "try")
        below = root / "tools" / "search"
        below.mkdir(parents=True)
        shutil.copytree(root / "branchrail", below / "branchrail")
        self.assertEqual([code for code, _ in self.found(root)], ["worktree-unrecorded"])
        self.assertEqual(outside.drift(records.load(below)), [])

    def stray(self, place: Path, files: int) -> Path:
        """Artifacts put into the working place they were made in, where the first one has its records folder."""
        shelf = place / "branchrail" / "artifacts" / "D2"
        shelf.mkdir(parents=True)
        for n in range(files):
            (shelf / f"result{n}.txt").write_text("x\n", encoding="utf-8")
        return place / "branchrail"

    def test_a_folder_named_like_the_records_in_another_working_place(self) -> None:
        root = self.repo()
        there = self.place(root, "proj-color", "color")
        self.run_all(there, ["start", "画面01", "色を付ける", "--at", T0], ["set", "D2", "doing", "--at", T0], talk="color")
        self.assertEqual(self.found(root), [])                   # the working place alone is fine
        twin = self.stray(there, 2)
        self.assertEqual(self.found(root), [("records-elsewhere", "../proj-color/branchrail")])
        line = ("警告  ../proj-color/branchrail  ワークツリー `../proj-color` に、記録と同じ名前のフォルダ `branchrail` があり、"
                "git が追跡していないファイルが 2 個あります。記録と成果物は、メインのワークツリー `proj` の `branchrail` に置いてください  [records-elsewhere]")
        for place in (root, there):                              # wherever the check runs
            self.assertIn(line, call(place, "check")[1].splitlines())
        self.assertIn("  警告  記録と同じ名前のフォルダがあるワークツリー 1: ../proj-color/branchrail  [records-elsewhere]",
                      now(there, talk="color"))
        self.assertNotIn("result0.txt", call(there, "show", "D2")[1])        # why it is reported: nothing shows these files
        remove_tree(twin)
        self.assertEqual(self.found(root), [])

    def test_an_empty_folder_named_like_the_records_is_reported_too(self) -> None:
        root = self.repo()
        there = self.place(root, "proj-color", "color")
        self.run_all(there, ["start", "画面01", "色を付ける", "--at", T0], ["set", "D2", "doing", "--at", T0], talk="color")
        (there / "branchrail").mkdir()
        found = outside.run(records.load(root))
        self.assertEqual([(f.code, f.path, f.args["files"]) for f in found], [("records-elsewhere", "../proj-color/branchrail", 0)])

    def tracked(self) -> Path:
        """A project that keeps its records in git: every working place gets a copy of them."""
        root = self.repo()
        (root / "branchrail" / ".gitignore").unlink()
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "records")
        return root

    def test_the_copy_of_records_that_git_tracks_is_not_reported(self) -> None:
        root = self.tracked()
        there = self.place(root, "proj-color", "color")
        self.assertTrue((there / "branchrail" / "goal.md").is_file())             # git made the copy
        self.run_all(there, ["start", "画面01", "色を付ける", "--at", T0], ["set", "D2", "doing", "--at", T0], talk="color")
        self.assertEqual(self.found(root), [])
        self.assertFalse([line for line in now(there, talk="color") if "記録と同じ名前のフォルダ" in line])
        self.stray(there, 1)                                     # an artifact put into the copy
        found = outside.run(records.load(root))
        self.assertEqual([(f.code, f.path, f.args["files"]) for f in found], [("records-elsewhere", "../proj-color/branchrail", 1)])

    def test_every_file_counts_when_git_cannot_tell(self) -> None:
        root = self.tracked()
        there = self.place(root, "proj-color", "color")
        self.run_all(there, ["start", "画面01", "色を付ける", "--at", T0], talk="color")
        real = outside.locate.git
        with mock.patch.object(outside.locate, "git", side_effect=lambda *a, **k: None if a[1] == "ls-files" else real(*a, **k)):
            found = outside.run(records.load(root))
        files = sum(path.is_file() for path in (there / "branchrail").rglob("*"))
        self.assertGreater(files, 5)
        self.assertEqual([(f.path, f.args["files"]) for f in found if f.code == "records-elsewhere"], [("../proj-color/branchrail", files)])

    def test_files_that_git_ignores_are_counted(self) -> None:
        root = self.repo()
        (root / ".gitignore").write_text("branchrail/" + chr(10), encoding="utf-8")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "ignore the records")
        there = self.place(root, "proj-color", "color")
        self.run_all(there, ["start", "画面01", "色を付ける", "--at", T0], talk="color")
        self.stray(there, 2)
        found = outside.run(records.load(root))
        self.assertEqual([(f.path, f.args["files"]) for f in found if f.code == "records-elsewhere"], [("../proj-color/branchrail", 2)])

    def test_a_file_named_like_the_records_is_not_a_folder(self) -> None:
        root = self.repo()
        there = self.place(root, "proj-color", "color")
        self.run_all(there, ["start", "画面01", "色を付ける", "--at", T0], ["set", "D2", "doing", "--at", T0], talk="color")
        (there / "branchrail").write_text("x\n", encoding="utf-8")
        self.assertEqual(self.found(root), [])

    def test_a_link_to_the_records_folder_is_the_records_folder(self) -> None:
        root = self.repo()
        there = self.place(root, "proj-color", "color")
        self.run_all(there, ["start", "画面01", "色を付ける", "--at", T0], ["set", "D2", "doing", "--at", T0], talk="color")
        link, target = there / "branchrail", root / "branchrail"
        try:
            link.symlink_to(target, target_is_directory=True)
        except OSError:                      # Windows without the right to make a link: a junction needs none
            made = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
            if made.returncode:
                self.skipTest("this computer makes no link to a folder")
        self.assertTrue((link / "goal.md").is_file())
        self.assertEqual(self.found(root), [])

    def test_a_project_in_a_folder_below_is_compared_for_its_own_records_folder(self) -> None:
        root = self.repo()
        there = self.place(root, "proj-try", "try")
        below = root / "tools" / "search"
        below.mkdir(parents=True)
        shutil.copytree(root / "branchrail", below / "branchrail")
        self.assertEqual(outside.drift(records.load(below)), [])
        (there / "tools" / "search" / "branchrail").mkdir(parents=True)
        self.assertEqual([(f.code, f.path) for f in outside.drift(records.load(below))],
                         [("records-elsewhere", "../proj-try/tools/search/branchrail")])
        self.assertEqual([code for code, _ in self.found(root)], ["worktree-unrecorded"])    # not the one at the top

    def test_records_kept_outside_the_first_working_place_are_not_looked_for(self) -> None:
        root = self.repo()
        there = self.place(root, "proj-try", "try")
        shutil.move(str(root / "branchrail"), str(there / "recs"))
        (root / "branchrail.toml").write_text('records = "../proj-try/recs"\n', encoding="utf-8")
        (there / "branchrail").mkdir()
        self.assertEqual(outside.drift(records.load(root)), [])

    def test_all_8_kinds_at_once_and_now_counts_them(self) -> None:
        root = self.repo()
        self.run_all(root, ["add", "S3", "書き出し", "--id", "E"], ["edit", "E", "--pick"],
                     ["add", "E", "表で出す", "--option"], ["add", "E", "文で出す", "--option"], talk="main")
        table = self.place(root, "proj-table", "table")
        self.commit(table, "table.py")
        self.run_all(table, ["start", "書出01", "表で出す", "--at", T0], ["set", "E1", "doing", "--at", T0],
                     ["close", "--next", "選ばれたら取り込む", "--at", "2026-11-06T10:10+09:00"], talk="table")
        self.run_all(root, ["start", "書出02", "書き出しを選ぶ", "--at", "2026-11-06T10:20+09:00"],
                     ["ask", "E", "どちらで出すか", "表で出す", "--at", "2026-11-06T10:20+09:00"],
                     ["pick", "E", "表で出す", "--keep", "E1", "--drop", "E2", "--at", "2026-11-06T10:30+09:00"],
                     talk="choose")
        self.stray(self.place(root, "proj-try", "try"), 1)
        color = self.place(root, "proj-color", "color")
        self.run_all(color, ["start", "画面01", "色を付ける", "--at", T0], ["set", "D2", "dropped", "--why", "見にくい", "--at", T0],
                     ["close", "--next", "次", "--at", "2026-11-06T10:10+09:00"], talk="color")
        word = self.place(root, "proj-word", "word")
        self.run_all(word, ["start", "検索01", "単語で探す", "--at", T0], talk="word")
        self.commit(word, "word.py")
        gone = self.place(root, "proj-gone", "gone")
        self.run_all(gone, ["start", "試し01", "案を試す", "--at", T0], ["set", "A2", "doing", "--at", "2026-11-06T11:00+09:00"],
                     talk="gone")
        git(root, "worktree", "remove", "--force", "../proj-gone")
        lines = self.place(root, "proj-lines", "lines")
        self.commit(lines, "lines.py")
        self.run_all(lines, ["start", "画面02", "2 行で出す", "--at", T0], ["set", "D1", "done", "--at", T0],
                     ["close", "--next", "次", "--at", "2026-11-06T10:10+09:00"], talk="lines")
        path = root / "branchrail" / "items" / "A1.md"
        path.write_text(path.read_text(encoding="utf-8").replace(A1_LINE, ""), encoding="utf-8", newline="\n")
        found = outside.run(records.load(root))
        self.assertEqual(sorted(f.code for f in found), sorted(messages.OUTSIDE))
        for f in found:
            self.assertEqual(f.level, "error" if f.code == "history-lost" else "warning")
            for lang in records.LANGS:
                self.assertTrue(messages.finding_text(f.code, f.args, lang))
        # each kind from git is 1 line, beside the 5 lines of the others, and no line says them again
        line, under = checked(now(root))
        self.assertEqual(line, "検査: エラー 1・警告 10")
        self.assertEqual(under[4:], ["警告  記録にないワークツリー 1: ../proj-try  [worktree-unrecorded]",
                                     "警告  中止したのに残っているワークツリー 1: ../proj-color  [worktree-left]",
                                     "警告  ワークツリーがない進行中のセッション 1: 試し01  [worktree-gone]",
                                     "警告  記録と同じ名前のフォルダがあるワークツリー 1: ../proj-try/branchrail  [records-elsewhere]",
                                     "警告  コミットがあるのに項目の更新がないセッション 1: 検索01  "
                                     "[commits-unrecorded]",
                                     "警告  完了なのにマージされていないブランチ 1: lines  [branch-unmerged]",
                                     "警告  採用した案のマージされていないブランチ 1: table  [chosen-unmerged]"])
        self.assertEqual([row.rsplit("[", 1)[1] for row in under[:4]],
                         ["history-lost]", "history-none]", "evidence-none]", "sessions-parallel]"])
        self.assertFalse([row for row in now(root) if row.startswith("git とのずれ")])

    def test_git_is_asked_3_times(self) -> None:
        root = self.repo()
        self.place(root, "proj-try", "try")
        project = records.load(root)
        asked = []
        real = outside.locate.git
        with mock.patch.object(outside.locate, "git", side_effect=lambda *a, **k: asked.append(a[1]) or real(*a, **k)):
            outside.drift(project)
        self.assertEqual(asked, ["worktree", "for-each-ref", "for-each-ref"])
        (self.tmp / "proj-try" / "branchrail").mkdir()             # only a folder named like the records asks once more
        asked.clear()
        with mock.patch.object(outside.locate, "git", side_effect=lambda *a, **k: asked.append(a[1]) or real(*a, **k)):
            outside.drift(project)
        self.assertEqual(asked, ["worktree", "ls-files", "for-each-ref", "for-each-ref"])


# ---------------------------------------------------------------- the places that the commands print

RECORDS_LINE = ("記録と成果物のパス: ", "Records and artifacts: ")
DOING = "進行中の項目"


class PlacesFromAnotherWorkingPlace(Repo):
    """A place in the records folder is printed so that whoever reads it can follow it from where the command ran."""

    def other(self, root: Path) -> Path:
        git(root, "worktree", "add", "-q", "../proj-lines", "-b", "lines")
        return self.tmp / "proj-lines"

    def put(self, root: Path, item: str = "D1") -> None:
        shelf = root / "branchrail" / "artifacts" / item
        shelf.mkdir(parents=True)
        (shelf / "result.txt").write_text("10 人のうち 9 人が読めた\n", encoding="utf-8")

    def test_in_the_first_working_place_the_places_start_at_the_project(self) -> None:
        root = self.repo()
        self.other(root)
        self.assertNotIn("成果物", call(root, "show", "D1")[1])              # nothing is there yet: no line
        self.put(root)
        self.run_all(root, ["set", "D1", "doing", "--at", T0], talk="main")
        lines = now(root, "D", talk="main")
        self.assertIn("図: branchrail/_out/map.html", lines)
        self.assertEqual([line for line in lines if line.startswith(RECORDS_LINE)], [])
        self.assertIn("D1 2 行で出す（成果物: branchrail/artifacts/D1/）", part(lines, DOING))
        self.assertEqual(call(root, "show", "D1")[1].splitlines()[2:4], ["成果物: branchrail/artifacts/D1/", "  result.txt"])
        self.assertEqual(call(root, "build")[1], "図: branchrail/_out/map.html\n")
        (root / "src").mkdir()                                                # the project is found from a folder below
        self.assertIn("成果物: branchrail/artifacts/D1/", call(root / "src", "show", "D1")[1].splitlines())

    def test_before_the_first_artifact_another_working_place_is_told_where_they_go(self) -> None:
        root = self.repo()
        there = self.other(root)
        at = (root / "branchrail").as_posix()
        self.assertIn(f"成果物: {at}/artifacts/D1/（まだありません）", call(there, "show", "D1")[1].splitlines())
        self.assertIn(f"Artifacts: {at}/artifacts/D1/ (none yet)", call(there, "show", "D1", lang="en")[1].splitlines())
        lines = now(there)
        self.assertEqual(lines[lines.index(f"図: {at}/_out/map.html") - 1],
                         f"記録と成果物のパス: {at}/（このワークツリー ../proj-lines の外）。成果物は、その中の "
                         "artifacts/<項目の ID>/ に置いてください")
        lines = now(there, lang="en")
        self.assertEqual(lines[lines.index(f"Map: {at}/_out/map.html") - 1],
                         f"Records and artifacts: {at}/ (outside this worktree, ../proj-lines. Artifacts go into "
                         "artifacts/<item ID>/ in it)")

    def test_in_another_working_place_the_places_are_whole(self) -> None:
        root = self.repo()
        there = self.other(root)
        at = (root / "branchrail").as_posix()
        self.put(root)
        self.run_all(root, ["set", "D1", "doing", "--at", T0], talk="main")
        self.assertIn(f"D1 2 行で出す（成果物: {at}/artifacts/D1/）", part(now(there, "D"), DOING))
        self.assertEqual(call(there, "show", "D1")[1].splitlines()[2:4], [f"成果物: {at}/artifacts/D1/", "  result.txt"])
        self.assertEqual(call(there, "build")[1], f"図: {at}/_out/map.html\n")
        for shown, lines in ((True, [f"図: {at}/_out/map.html（ブラウザで開きました）"]),
                             (False, [f"図: {at}/_out/map.html", f"ブラウザを開けませんでした。このファイルを開いてください: {at}/_out/map.html"])):
            with mock.patch.object(diagram, "OPEN", lambda url, shown=shown: shown):       # no real browser is opened
                self.assertEqual(call(there, "build", "--open")[1].splitlines(), lines)
        (there / "src").mkdir()
        self.assertIn(f"成果物: {at}/artifacts/D1/", call(there / "src", "show", "D1")[1].splitlines())
        self.assertFalse((there / "branchrail").exists())                       # and the commands made nothing there

    def test_a_writing_command_in_another_working_place_says_where_the_diagram_is(self) -> None:
        root = self.repo()
        there = self.other(root)
        at = (root / "branchrail").as_posix()
        self.run_all(there, ["start", "画面01", "2 行で出す", "--at", T0], talk="lines")
        out = call(there, "close", "--next", "次", "--at", "2026-11-06T10:10+09:00", talk="lines")[1]
        self.assertEqual(out.splitlines()[-1], f"図: {at}/_out/map.html")
        self.run_all(root, ["close", "--next", "次", "--at", "2026-11-06T10:20+09:00"], talk="main")
        self.assertEqual(call(root, "start", "取込02", "続き", "--at", "2026-11-06T10:30+09:00", talk="main")[0], 0)
        out = call(root, "close", "--next", "次", "--at", "2026-11-06T10:40+09:00", talk="main")[1]
        self.assertEqual(out.splitlines()[-1], "図: branchrail/_out/map.html")

    def test_the_goal_that_is_not_written_yet_is_asked_for_in_the_real_file(self) -> None:
        root = self.repo()
        there = self.other(root)
        path = root / "branchrail" / "goal.md"
        path.write_text(path.read_text(encoding="utf-8").replace("検索を作る。", ""), encoding="utf-8", newline="\n")
        self.assertIn(f"{path.as_posix()} の最初の見出しの下に", now(there)[0])
        self.assertIn("branchrail/goal.md の最初の見出しの下に", now(root, talk="main")[0])


class PlacesOfRecordsKeptElsewhere(Temp):
    """`branchrail.toml` names the records folder: its places are printed as they are from the folder of the project."""

    def pointed(self, where: str, goal: bool = True) -> Path:
        root = self.tmp / "proj"
        root.mkdir()
        for argv in (["init", "--records", where, *(["--goal", "検索を作る。"] if goal else [])],
                     ["start", "設計01", "作る", "--at", T0], ["add", "S3", "画面", "--id", "D"],
                     ["set", "D", "doing", "--at", T0]):
            code, _, err = call(root, *argv)
            self.assertEqual(code, 0, f"{argv}: {err}")
        return root

    def put(self, root: Path, where: str) -> None:
        shelf = (root / where).resolve() / "artifacts" / "D"
        shelf.mkdir(parents=True)
        (shelf / "result.txt").write_text("x\n", encoding="utf-8")

    def test_records_in_a_folder_below_the_project(self) -> None:
        root = self.pointed("docs/recs", goal=False)
        self.assertIn("成果物: docs/recs/artifacts/D/（まだありません）", call(root, "show", "D")[1].splitlines())
        lines = now(root, "D")
        self.assertIn("docs/recs/goal.md の最初の見出しの下に", lines[0])
        self.assertEqual(lines[lines.index("図: docs/recs/_out/map.html") - 1],
                         "記録と成果物のパス: docs/recs/（成果物は、その中の artifacts/<項目の ID>/ に置いてください）")
        self.assertIn("Records and artifacts: docs/recs/ (artifacts go into artifacts/<item ID>/ in it)",
                      now(root, "D", lang="en"))
        self.put(root, "docs/recs")
        self.assertEqual(call(root, "show", "D")[1].splitlines()[2:4], ["成果物: docs/recs/artifacts/D/", "  result.txt"])
        self.assertEqual(call(root, "build")[1], "図: docs/recs/_out/map.html\n")
        self.assertIn("D 画面（成果物: docs/recs/artifacts/D/）", part(now(root, "D"), DOING))

    def test_records_outside_the_project(self) -> None:
        root = self.pointed("../kept/recs")
        at = (self.tmp / "kept" / "recs").as_posix()
        self.assertIn(f"成果物: {at}/artifacts/D/（まだありません）", call(root, "show", "D")[1].splitlines())
        lines = now(root, "D")
        self.assertEqual(lines[lines.index(f"図: {at}/_out/map.html") - 1],
                         f"記録と成果物のパス: {at}/（成果物は、その中の artifacts/<項目の ID>/ に置いてください）")
        self.put(root, "../kept/recs")
        self.assertEqual(call(root, "show", "D")[1].splitlines()[2:4], [f"成果物: {at}/artifacts/D/", "  result.txt"])
        self.assertEqual(call(root, "build")[1], f"図: {at}/_out/map.html\n")
        self.assertIn(f"D 画面（成果物: {at}/artifacts/D/）", part(now(root, "D"), DOING))

    def test_records_elsewhere_in_a_folder_with_the_usual_name(self) -> None:
        root = self.pointed("../shared/branchrail")
        at = (self.tmp / "shared" / "branchrail").as_posix()
        self.assertIn(f"成果物: {at}/artifacts/D/（まだありません）", call(root, "show", "D")[1].splitlines())
        self.assertIn(f"記録と成果物のパス: {at}/（成果物は、その中の artifacts/<項目の ID>/ に置いてください）", now(root, "D"))

    def test_records_in_the_usual_folder_are_not_pointed_out(self) -> None:
        """Also when `branchrail.toml` names the usual folder."""
        for root in (self.pointed("branchrail"), self.project("plain")):
            with self.subTest(root=root.name):
                self.assertNotIn("成果物", call(root, "show", "D")[1])
                lines = now(root, "D")
                self.assertIn("図: branchrail/_out/map.html", lines)
                self.assertEqual([line for line in lines if line.startswith(RECORDS_LINE)], [])


class PlaceInALongLine(Temp):
    def test_a_long_line_is_cut_before_the_place_of_the_artifacts(self) -> None:
        root = self.project()
        self.assertEqual(call(root, "set", "A1", "doing", "--next", "あ" * 400, "--by", "取込01")[0], 0)
        (root / "branchrail" / "artifacts" / "A1").mkdir(parents=True)
        line = next(line for line in part(now(root, "A"), DOING) if line.startswith("A1 "))
        self.assertTrue(line.endswith("あ…（続き: branchrail show A1）（成果物: branchrail/artifacts/A1/）"), line[-60:])
        self.assertEqual(len(line), reading.LINE_LIMIT)
        english = next(line for line in part(now(root, "A", lang="en"), "Items in progress") if line.startswith("A1 "))
        self.assertTrue(english.endswith("あ… (the rest: branchrail show A1) (artifacts: branchrail/artifacts/A1/)"), english[-70:])
        self.assertEqual(len(english), reading.LINE_LIMIT)

    def test_a_short_line_is_as_it_was(self) -> None:
        root = self.project()
        self.assertEqual(call(root, "set", "A1", "doing", "--by", "取込01")[0], 0)
        (root / "branchrail" / "artifacts" / "A1").mkdir(parents=True)
        self.assertIn("A1 文書を集める（成果物: branchrail/artifacts/A1/）", part(now(root, "A"), DOING))

    def test_the_line_of_an_item_that_waits_for_a_decision_stays_whole(self) -> None:
        root = self.project()
        self.assertEqual(call(root, "ask", "A1", "どちらにするか", "い" * 400, "--by", "取込01")[0], 0)
        (root / "branchrail" / "artifacts" / "A1").mkdir(parents=True)
        line = next(line for line in part(now(root), ASKS) if line.startswith("A1 "))
        self.assertTrue(line.endswith("い" * 400 + "（成果物: branchrail/artifacts/A1/）"), line[-60:])

    def test_a_place_longer_than_a_line_is_printed_whole(self) -> None:
        self.assertEqual(reading._clip("あ" * 10 + "い" * 400, "い" * 400), "…" + "い" * 400)

    def test_without_room_for_both_the_place_stays_and_the_words_about_the_rest_go(self) -> None:
        """A line as long as the 2 together has no room for them and the mark of the cut: 1 more character has."""
        root = self.project()
        self.assertEqual(call(root, "set", "A1", "doing", "--next", "あ" * 400, "--by", "取込01")[0], 0)
        (root / "branchrail" / "artifacts" / "A1").mkdir(parents=True)
        rest, place = "（続き: branchrail show A1）", "（成果物: branchrail/artifacts/A1/）"
        both = len(rest) + len(place)
        head = "A1 文書を集める — 次にすること: "
        cut = head + "あ" * (len(rest) - len(head) - 1) + "…"         # as long as the words about the rest
        for limit, expected in ((both, cut + place), (both + 1, "…" + rest + place)):
            with self.subTest(limit=limit), mock.patch.object(reading, "LINE_LIMIT", limit):
                line = next(line for line in part(now(root, "A"), DOING) if "A1" in line)
                self.assertEqual((line, len(line)), (expected, limit))


class RestOfALongItemLine(Temp):
    """The line of an item that is cut says where the rest is, as a cut handover does."""
    HEAD = "A1 文書を集める — 次にすること: "

    def test_a_cut_line_of_each_kind_says_where_the_rest_is(self) -> None:
        """An item in progress, one that is ready to start, and one carried over and not taken up."""
        root = self.project()
        for argv in (["set", "S1", "done", "--by", "取込01", "--at", T0], ["set", "S2", "done", "--by", "取込01", "--at", T0],
                     ["set", "A1", "doing", "--next", "あ" * 400, "--by", "取込01", "--at", T0],
                     ["edit", "A2", "--next", "い" * 400],
                     ["edit", "D1-3", "--next", "う" * 400],
                     ["close", "--next", "次", "--carry", "D1-3", "--by", "画面01", "--at", "2026-11-06T10:00+09:00"]):
            self.assertEqual(call(root, *argv)[0], 0, argv)
        lines, named = now(root), now(root, "A")
        for item, last, found in (("A1", "あ", part(named, DOING)), ("A2", "い", part(lines, "着手できる項目")),
                                  ("D1-3", "う", part(lines, "未着手のまま持ち越した項目")), ("A2", "い", part(named, "着手できる項目"))):
            with self.subTest(item=item):
                line = next(line for line in found if line.startswith(item + " "))
                self.assertTrue(line.endswith(f"{last}…（続き: branchrail show {item}）"), line[-40:])
                self.assertEqual(len(line), reading.LINE_LIMIT)
        english = next(line for line in part(now(root, "A", lang="en"), "Items in progress") if line.startswith("A1 "))
        self.assertTrue(english.endswith("あ… (the rest: branchrail show A1)"), english[-40:])
        self.assertEqual(len(english), reading.LINE_LIMIT)

    def test_a_line_of_exactly_300_characters_is_whole_and_1_more_is_cut(self) -> None:
        room = reading.LINE_LIMIT - len(self.HEAD)
        for extra in (0, 1):
            with self.subTest(extra=extra):
                root = self.project(f"p{extra}")
                self.assertEqual(call(root, "set", "A1", "doing", "--next", "あ" * (room + extra), "--by", "取込01")[0], 0)
                line = next(line for line in part(now(root, "A"), DOING) if line.startswith("A1 "))
                rest = "…（続き: branchrail show A1）"
                expected = self.HEAD + ("あ" * room if not extra else "あ" * (room - len(rest)) + rest)
                self.assertEqual((line, len(line)), (expected, reading.LINE_LIMIT))

    def test_a_short_line_says_nothing_about_a_rest(self) -> None:
        """Negative control: the lines of the demo are all short, and none of them names `show`."""
        root = self.project()
        self.assertEqual(call(root, "set", "A1", "doing", "--next", "表を読む", "--by", "取込01")[0], 0)
        self.assertEqual(part(now(root, "A"), DOING), ["A1 文書を集める — 次にすること: 表を読む"])
        for lines in (now(DEMO), now(DEMO, "B")):
            self.assertEqual([line for line in lines if "続き: branchrail show" in line], [])


# ---------------------------------------------------------------- record files that cannot be opened

HELD_WRITES = (("start", "画面01", "画面を作る"), ("add", "D", "スマホの幅"), ("set", "D1", "doing"),
               ("edit", "D1", "--next", "比べる"), ("ask", "D1", "どちらにするか", "1 つ目"), ("decide", "D1", "決めた"),
               ("pick", "D", "決めた", "--keep", "D1"), ("close", "--next", "次へ"),
               ("backup",), ("restore",), ("restore", "--lines"))


class RecordFilesThatCannotBeOpened(Repo):
    """A record file that another program holds open: the commands that read go on and count it as 1 error,
    and the commands that write stop, name the file and write nothing."""

    HELD = ("branchrail/items/A1.md", "branchrail/sessions/取込01.md", "branchrail/goal.md", "branchrail/config.toml")

    def setUp(self) -> None:
        super().setUp()
        self.addCleanup(release)
        tries = mock.patch.object(records, "READ_TRIES", 2)        # a file held open is given up on at once
        tries.start()
        self.addCleanup(tries.stop)

    def findings(self, root: Path) -> set[tuple[str, str, str]]:
        project = records.load(root)
        return {(f.level, f.code, f.path) for f in [*checks.run(project), *outside.run(project)]}

    def test_each_file(self) -> None:
        for n, held in enumerate(self.HELD):
            with self.subTest(held):
                root = self.tmp / f"n{n}" / "proj"            # the same name: the session ran in the working place proj
                shutil.copytree(self.made / "proj", root)
                records_dir = root / "branchrail"
                before = snapshot(records_dir, skip=("_out",))
                saved = git(root, "rev-parse", backup.REF)
                readable = {argv[0]: call(root, *argv, talk="main") for argv in (("show", "A2"), ("check",))}
                found = self.findings(root)
                self.assertEqual([f for f in found if f[0] == "error"], [])
                hold(held)(root)
                # check: the 1 error is added, and nothing else changes (no history line counted as lost either)
                self.assertEqual(self.findings(root), found | {("error", "file-unreadable", held)})
                code, out, _ = call(root, "check", talk="main")
                self.assertEqual(code, 1)
                self.assertIn(f"エラー  {held}  記録のファイルを開けません（ほかのプログラムが開いたままにしていないかを確認してください）"
                              "  [file-unreadable]", out.splitlines())
                # now: where the project stands, the error counted, and the file named
                lines = now(root, talk="main")
                self.assertIn(messages.SAY["ja"]["now-unreadable"].format(files=held), lines)
                self.assertTrue(any(line.startswith("検査: エラー 1・") for line in lines), lines)
                # show and build: as when the file can be read
                self.assertEqual(call(root, "show", "A2", talk="main"), readable["show"])
                self.assertEqual(call(root, "build", talk="main"), (0, "図: branchrail/_out/map.html\n", ""))
                # the writing commands stop on it, and write nothing
                for argv in HELD_WRITES:
                    self.assertEqual(stop_key(root, *argv, talk="main"), "files-unreadable", argv)
                    code, _, err = call(root, *argv, talk="main")
                    self.assertIn(held, err, argv)
                release()
                self.assertEqual(snapshot(records_dir, skip=("_out",)), before)
                self.assertEqual(git(root, "rev-parse", backup.REF), saved)
                # negative control: when the file is let go, everything is as it was, and writing works
                self.assertEqual(call(root, "check", talk="main"), readable["check"])
                self.assertEqual(call(root, "set", "D1", "doing", "--at", T0, talk="main")[0], 0)

    def test_a_file_held_for_a_moment_only_is_read_again(self) -> None:
        """As by a program that replaces the file: the second try reads it, and nothing is reported."""
        root = self.repo()
        found = self.findings(root)
        for held in self.HELD:
            with self.subTest(held):
                hold(held)(root)
                with mock.patch.object(records.time, "sleep", side_effect=lambda _: release()):
                    self.assertEqual(self.findings(root), found)
                release()

    def test_show_of_the_record_that_cannot_be_opened_names_it(self) -> None:
        root = self.repo()
        for record, held in (("A1", self.HELD[0]), ("取込01", self.HELD[1])):
            hold(held)(root)
            code, out, err = call(root, "show", record)
            self.assertEqual((code, out), (1, ""))
            self.assertEqual(err, "中断しました。" + messages.SAY["ja"]["files-unreadable"].format(files=held) + "\n")
            release()
            self.assertEqual(call(root, "show", record)[0], 0)

    def test_a_goal_that_cannot_be_opened_is_not_a_missing_goal(self) -> None:
        root = self.repo()
        hold("branchrail/goal.md")(root)
        self.assertEqual(now(root)[0], "目的: （branchrail/goal.md を開けません）")
        codes = {code for _, code, _ in self.findings(root)}
        self.assertIn("file-unreadable", codes)
        self.assertNotIn("goal-missing", codes)
        release()
        (root / "branchrail" / "goal.md").unlink()            # a goal.md that is gone is still missing
        self.assertIn(("error", "goal-missing", "branchrail/goal.md"), self.findings(root))

    def test_what_the_settings_decide_is_not_reported_while_they_cannot_be_opened(self) -> None:
        """The statuses, the places of the sources and the language are in the settings."""
        root = self.repo()
        config = root / "branchrail" / "config.toml"
        config.write_text('lang = "en"\nsources = [".", "docs"]\n[status]\nreview = "Review"\n', encoding="utf-8")
        (root / "docs").mkdir()
        (root / "docs" / "bench.md").write_text("median 0.4 s\n", encoding="utf-8")
        (root / "branchrail" / "steps").mkdir()
        (root / "branchrail" / "steps" / "build.md").write_text("a" * 2500, encoding="utf-8")   # within 5,000 for en
        for argv in (("set", "D1", "review"), ("set", "D2", "done", "--evidence", "0.4 s", "bench.md", "median 0.4 s")):
            self.assertEqual(call(root, *argv, "--at", T0, talk="main")[0], 0, argv)
        found = self.findings(root)
        self.assertEqual([f for f in found if f[0] == "error"], [])
        hold("branchrail/config.toml")(root)
        japanese = {"LC_ALL": "", "LC_MESSAGES": "", "LANG": "ja_JP.UTF-8"}      # a limit of 2,000 characters
        with mock.patch.dict(os.environ, japanese):
            self.assertEqual(self.findings(root), found | {("error", "file-unreadable", "branchrail/config.toml")})
        # the language is the one of this computer
        for computer, first in (("ja_JP.UTF-8", "目的: 検索を作る。"), ("en_US.UTF-8", "Goal: 検索を作る。")):
            code, out, _ = call(root, "now", lang=None, computer=computer)
            self.assertEqual((code, out.splitlines()[0]), (0, first))
        # positive control: the same records with settings that say only the language give what was held back
        release()
        config.write_text('lang = "ja"\n', encoding="utf-8")
        added = {(level, code) for level, code, _ in self.findings(root) - found}
        self.assertEqual(added, {("error", "evidence-source"), ("error", "history-line"), ("error", "status-unknown"),
                                 ("warning", "step-doc-long")})

    def test_restore_brings_nothing_back_while_a_file_cannot_be_opened(self) -> None:
        root = self.repo()
        gone = root / "branchrail" / "items" / "A2.md"
        gone.unlink()
        hold(self.HELD[0])(root)
        self.assertEqual(stop_key(root, "restore"), "files-unreadable")
        self.assertFalse(gone.exists())
        release()
        self.assertEqual(call(root, "restore")[0], 0)
        self.assertTrue(gone.exists())


class RecordFilesThatAreNotUtf8(Repo):
    """A record file saved in another encoding (Shift_JIS here) is read as a file that cannot be opened is,
    with its own words. Before, it was read with replacement characters, and a command that wrote the file
    put them in place of its text."""

    SAVED = RecordFilesThatCannotBeOpened.HELD[:3]      # settings that are not UTF-8 are a config-syntax error
    findings = RecordFilesThatCannotBeOpened.findings

    def save_as_shift_jis(self, root: Path, rel: str) -> str:
        """The text as it was in UTF-8."""
        path = root / rel
        text = path.read_text(encoding="utf-8")
        path.write_bytes(text.encode("cp932"))
        return text

    def test_each_file(self) -> None:
        for n, saved in enumerate(self.SAVED):
            with self.subTest(saved):
                root = self.tmp / f"n{n}" / "proj"            # the same name: the session ran in the working place proj
                shutil.copytree(self.made / "proj", root)
                records_dir = root / "branchrail"
                readable = {argv[0]: call(root, *argv, talk="main") for argv in (("show", "A2"), ("check",))}
                found = self.findings(root)
                self.assertEqual([f for f in found if f[0] == "error"], [])
                text = self.save_as_shift_jis(root, saved)
                before = snapshot(records_dir, skip=("_out",))
                kept = git(root, "rev-parse", backup.REF)
                # check: the 1 error is added, and nothing else changes (no history line counted as lost either)
                self.assertEqual(self.findings(root), found | {("error", "file-not-utf8", saved)})
                code, out, _ = call(root, "check", talk="main")
                self.assertEqual(code, 1)
                self.assertIn(f"エラー  {saved}  記録のファイルが UTF-8 ではありません（UTF-8 で保存し直してください）  [file-not-utf8]",
                              out.splitlines())
                # now: where the project stands, the error counted, and the file named
                lines = now(root, talk="main")
                self.assertIn(messages.SAY["ja"]["now-not-utf8"].format(files=saved), lines)
                self.assertTrue(any(line.startswith("検査: エラー 1・") for line in lines), lines)
                # show and build: as when the file can be read
                self.assertEqual(call(root, "show", "A2", talk="main"), readable["show"])
                self.assertEqual(call(root, "build", talk="main"), (0, "図: branchrail/_out/map.html\n", ""))
                # the writing commands stop on it, and not a byte of the records changes
                for argv in HELD_WRITES:
                    self.assertEqual(stop_key(root, *argv, talk="main"), "files-not-utf8", argv)
                    self.assertIn(saved, call(root, *argv, talk="main")[2], argv)
                self.assertEqual(snapshot(records_dir, skip=("_out",)), before)
                self.assertEqual(git(root, "rev-parse", backup.REF), kept)
                # negative control: saved as UTF-8 again, everything is as it was, and writing works
                (root / saved).write_text(text, encoding="utf-8", newline="\n")
                self.assertEqual(call(root, "check", talk="main"), readable["check"])
                self.assertEqual(call(root, "set", "D1", "doing", "--at", T0, talk="main")[0], 0)

    def test_show_of_the_record_that_is_not_utf8_names_it(self) -> None:
        root = self.repo()
        for record, saved in (("A1", self.SAVED[0]), ("取込01", self.SAVED[1])):
            text = self.save_as_shift_jis(root, saved)
            code, out, err = call(root, "show", record)
            self.assertEqual((code, out), (1, ""))
            self.assertEqual(err, "中断しました。" + messages.SAY["ja"]["files-not-utf8"].format(files=saved) + "\n")
            (root / saved).write_text(text, encoding="utf-8", newline="\n")
            self.assertEqual(call(root, "show", record)[0], 0)

    def test_a_file_held_open_is_named_before_one_that_is_not_utf8(self) -> None:
        """Closing the other program comes first: the next run names the file that is not UTF-8."""
        root = self.repo()
        self.addCleanup(release)
        self.save_as_shift_jis(root, self.SAVED[1])
        with mock.patch.object(records, "READ_TRIES", 2):
            hold(self.SAVED[0])(root)
            self.assertEqual(stop_key(root, "set", "D1", "doing", talk="main"), "files-unreadable")
            lines = now(root, talk="main")
            self.assertLess(lines.index(messages.SAY["ja"]["now-unreadable"].format(files=self.SAVED[0])),
                            lines.index(messages.SAY["ja"]["now-not-utf8"].format(files=self.SAVED[1])))
            release()
        self.assertEqual(stop_key(root, "set", "D1", "doing", talk="main"), "files-not-utf8")

    def test_a_goal_that_is_not_utf8_is_not_a_missing_goal(self) -> None:
        root = self.repo()
        self.save_as_shift_jis(root, "branchrail/goal.md")
        self.assertEqual(now(root)[0], "目的: （branchrail/goal.md が UTF-8 ではありません）")
        codes = {code for _, code, _ in self.findings(root)}
        self.assertIn("file-not-utf8", codes)
        self.assertNotIn("goal-missing", codes)

    def test_an_item_that_is_not_utf8_has_lost_no_history_lines(self) -> None:
        """Compared with the backup, its lines are not counted as lost, and `restore --lines` would put none in it."""
        root = self.repo()
        self.save_as_shift_jis(root, self.SAVED[0])
        project = records.load(root)
        self.assertEqual(outside.lost_history(project), [])
        self.assertEqual(outside.put_back(project), ({}, 0, []))


class NowReady(Temp):
    """In `now`, the first item ready to start is whole and the others are their ID and title, so
    that more of them fit. The line of those that do not fit names `now --ready`, which prints every one of them whole.

    Positive controls: after a first line of 300 characters, there is room for the other 4, with a branch named or not
. When a long title does not fit, the line of the rest names the command. In a branch named by an item with nothing below
    it, the command names that branch. `--ready` prints all of them with what to do next, and makes no diagram (`now`
    does). Negative control: when every line fits, no line says how many more.
    """
    FIRST = "A1 文書を集める — 次にすること: "
    OTHERS = ["A2 文字を取り出す", "D1-1 2 行で出す", "D1-2 色を付ける", "D1-3 スマホの幅にする"]

    def setUp(self) -> None:
        super().setUp()
        self.root = self.started()
        for argv in (["edit", "A1", "--next", "あ" * 400], ["edit", "A2", "--next", "次 2"]):
            self.assertEqual(call(self.root, *argv)[0], 0, argv)
        rest = "…（続き: branchrail show A1）"
        self.first = self.FIRST + "あ" * (reading.LINE_LIMIT - len(self.FIRST) - len(rest)) + rest

    def started(self, name: str = "proj") -> Path:
        """The small project with the steps S1 and S2 done: the items of S3 can be started."""
        root = self.project(name)
        for step in ("S1", "S2"):
            self.assertEqual(call(root, "set", step, "done", "--by", "取込01", "--at", T0)[0], 0, step)
        return root

    def ready(self, *argv: str) -> tuple[int, list[str], str]:
        code, out, err = call(self.root, "now", *argv, "--ready", "--at", TODAY)
        return code, out.splitlines(), err

    def test_the_first_is_whole_and_the_others_are_their_id_and_title(self) -> None:
        self.assertEqual(len(self.first), reading.LINE_LIMIT)
        self.assertEqual(part(now(self.root, "S3"), "着手できる項目（5）"), [self.first, *self.OTHERS])

    def test_with_no_branch_named_the_room_is_that_of_a_named_branch(self) -> None:
        """After a first line of 300 characters, the other 4 fit with no branch named too."""
        self.assertEqual(part(now(self.root), "着手できる項目（5）"), [self.first, *self.OTHERS])

    def test_those_that_do_not_fit_name_the_command_that_prints_them(self) -> None:
        self.assertEqual(call(self.root, "edit", "A2", "--title", "い" * 100)[0], 0)
        self.assertEqual(part(now(self.root), "着手できる項目（5）"), [self.first, "ほか 4 件（一覧: branchrail now --ready）"])
        self.assertEqual(part(now(self.root, lang="en"), "Ready to start (5)")[-1],
                         "and 4 more (the list: branchrail now --ready)")
        for argv in (["edit", "D1-1", "--next", "え" * 400], ["edit", "D1-2", "--title", "う" * 100]):
            self.assertEqual(call(self.root, *argv)[0], 0, argv)
        self.assertEqual(part(now(self.root, "D1-1"), "着手できる項目（3）")[1:],
                         ["ほか 2 件（一覧: branchrail now D1 --ready）"])

    def test_when_every_line_fits_no_line_says_how_many_more(self) -> None:
        plain = self.started("plain")
        self.assertEqual(part(now(plain), "着手できる項目（5）"), ["A1 文書を集める", *self.OTHERS])

    def test_ready_prints_every_one_whole_and_makes_no_diagram(self) -> None:
        drawn = self.root / "branchrail" / "_out" / "map.html"
        drawn.unlink(missing_ok=True)
        self.assertEqual(self.ready(), (0, ["着手できる項目（5）", "  " + self.first, "  A2 文字を取り出す — 次にすること: 次 2",
                                            *("  " + line for line in self.OTHERS[1:])], ""))
        self.assertFalse(drawn.exists())
        now(self.root)
        self.assertTrue(drawn.exists())                      # what tells that none is made: `now` makes it
        self.assertEqual(self.ready("D1-1"), (0, ["着手できる項目（3）", *("  " + line for line in self.OTHERS[1:])], ""))
        self.assertEqual(self.ready("ZZ")[1][:2], ["項目 ZZ がありません。代わりに、すべての枝の項目を表示します", "着手できる項目（5）"])
        self.assertEqual(self.ready("ZZ")[0], 0)
        english = call(self.root, "now", "--ready", "--at", TODAY, lang="en")[1].splitlines()
        self.assertEqual(english[0], "Ready to start (5)")
        self.assertEqual(english[2], "  A2 文字を取り出す - next: 次 2")


class ABranchrailTomlThatCannotBeOpened(Temp):
    """Where the records are is not known: every command stops and names the file."""

    def test_every_command_stops(self) -> None:
        root = self.tmp / "proj"
        root.mkdir()
        for argv in (["init", "--records", "recs", "--goal", "検索を作る。"], ["start", "設計01", "作る", "--at", T0]):
            self.assertEqual(call(root, *argv)[0], 0, argv)
        self.addCleanup(release)
        with mock.patch.object(records, "READ_TRIES", 2):
            hold(records.POINTER_NAME)(root)
            for argv in (("check",), ("now",), ("show", "S1"), ("build",), ("set", "S1", "doing"),
                         ("add", "S3", "画面"), ("close", "--next", "次へ"), ("init",), ("backup",), ("restore",)):
                code, out, err = call(root, *argv)
                self.assertEqual((code, out), (1, ""), argv)
                self.assertEqual(err, "中断しました。" + messages.SAY["ja"]["pointer-unreadable"].format(
                    path=(root / records.POINTER_NAME).as_posix()) + "\n", argv)
            release()
        self.assertEqual(call(root, "check")[0], 0)            # negative control


def pending_entry(root: Path, rel: str, old: str, new: str, before: bytes | None = None) -> dict:
    """1 file of the list that a command that stopped partway leaves: `old` replaced by `new` in the file.
    `before` is the file as it was when the command stopped (default: as it is now)."""
    path = root / "branchrail" / rel
    text = path.read_text(encoding="utf-8")
    assert old in text, rel
    raw = path.read_bytes() if before is None else before
    return {"path": rel, "before": hashlib.sha256(raw).hexdigest(), "text": text.replace(old, new)}


class ReadOnly(Temp):
    """`now`, `show` and `check` with --read-only, or with BRANCHRAIL_READ_ONLY=1: nothing in the records folder changes,
    and what is shown is what the commands show without it, but for the line of the map and the line of the rest."""
    STATES = ("usual", "no map", "rest", "comparison", "rest and comparison")
    READS = (["now"], ["now", "D"], ["now", "--ready"], ["show", "D2-2"], ["show", "検索02"], ["check"])
    DROP = ("status: doing", "status: dropped")       # the rest: D2-2 is dropped, as a `pick` that stopped writes it

    def demo(self, state: str = "usual") -> Path:
        root = self.tmp / "demo"
        if root.exists():
            remove_tree(root)
        shutil.copytree(DEMO, root)
        for path in root.rglob("*"):
            path.chmod(0o666 if path.is_file() else 0o777)
        if state != "no map":
            self.assertEqual(call(root, "build", "--at", TODAY)[0], 0)
        if "rest" in state:
            self.leave_rest(root, pending_entry(root, "items/D2-2.md", *self.DROP))
        if "comparison" in state:
            data = Path(__file__).resolve().parent / "comparison"
            (root / "branchrail" / "artifacts" / "D2").mkdir()
            shutil.copy(data / "comparison.toml", root / "branchrail" / "artifacts" / "D2" / "comparison.toml")
            shutil.copy(data / "screen-test.md", root / "docs" / "screen-test.md")
        return root

    def leave_rest(self, root: Path, *entries: dict) -> None:
        out = root / "branchrail" / store.OUT_DIR
        out.mkdir(exist_ok=True)
        (out / store.PENDING_NAME).write_text(json.dumps({"files": list(entries)}, ensure_ascii=False), encoding="utf-8")

    def read(self, root: Path, argv: list[str], env: bool = False, lang: str = "ja") -> tuple[int, str, str]:
        extra = {} if env else {"--read-only": None}
        with mock.patch.dict(os.environ, {"BRANCHRAIL_READ_ONLY": "1"} if env else {}):
            return call(root, *argv, *extra, *(["--at", TODAY] if argv[0] == "now" else []), lang=lang)

    def assert_nothing_changes(self, env: bool) -> None:
        for state in self.STATES:
            root = self.demo(state)
            before = tree(root / "branchrail")
            for argv in self.READS:
                with self.subTest(state=state, argv=argv):
                    code, _, err = self.read(root, argv, env=env)
                    self.assertEqual((code, err), (0, ""))
                    self.assertEqual(tree(root / "branchrail"), before)

    def test_with_the_argument_nothing_in_the_records_folder_changes(self) -> None:
        self.assert_nothing_changes(env=False)

    def test_with_the_environment_variable_nothing_in_the_records_folder_changes(self) -> None:
        self.assert_nothing_changes(env=True)

    def test_positive_control_without_it_the_commands_change_the_records_folder(self) -> None:
        """The comparison finds a map written again with the same bytes, a record file and a comparison page."""
        root = self.demo("rest and comparison")
        before = tree(root / "branchrail")
        call(root, "now", "--at", TODAY)
        after = tree(root / "branchrail")
        changed = sorted(name for name in set(before) | set(after) if before.get(name) != after.get(name))
        for name in ("_out/map.html", "items/D2-2.md", "artifacts/D2/comparison.html"):
            self.assertIn(name, changed)
        root = self.demo("usual")
        map_file = root / "branchrail" / store.OUT_DIR / diagram.OUT_NAME
        bytes_before, before = map_file.read_bytes(), tree(root / "branchrail")
        call(root, "now", "--at", TODAY)
        self.assertEqual(map_file.read_bytes(), bytes_before)           # the same minute: the same map
        self.assertNotEqual(tree(root / "branchrail"), before)           # only the time it was written tells

    def test_the_output_is_that_of_now_but_for_the_line_of_the_map_and_the_line_of_the_rest(self) -> None:
        for state, lang in (("usual", "ja"), ("rest", "ja"), ("rest and comparison", "en")):
            with self.subTest(state=state, lang=lang):
                root = self.demo(state)
                made = datetime.fromtimestamp((root / "branchrail" / store.OUT_DIR / diagram.OUT_NAME).stat().st_mtime)
                read_only = self.read(root, ["now"], lang=lang)[1].splitlines()
                usual = call(root, "now", "--at", TODAY, lang=lang)[1].splitlines()
                map_line = ("Map: branchrail/_out/map.html (read-only mode: not made again. Made {})" if lang == "en"
                            else "図: branchrail/_out/map.html（読むだけのモードなので、作り直していません。前に作ったのは {}）")
                self.assertIn(map_line.format(made.astimezone().strftime("%Y-%m-%d %H:%M")), read_only)
                if "rest" in state:
                    rest = (("A command that had stopped partway left 1 files to write (items/D2-2.md). In the read-only "
                             "mode they were not written: what is shown is the records with them written") if lang == "en"
                            else "中断したコマンドの残りが 1 ファイルあります（items/D2-2.md）。読むだけのモードなので"
                                 "書いていません。表示は、残りを書いた後の記録です")
                    self.assertEqual(read_only[0], rest)
                    self.assertIn(usual[0], ("中断したコマンドの残りを書きました（1 ファイル）",
                                             "Wrote the rest of a command that had stopped partway (1 files)"))
                    read_only, usual = read_only[1:], usual[1:]
                differ = [(a, b) for a, b in zip(read_only, usual) if a != b]
                self.assertEqual(len(read_only), len(usual))
                self.assertEqual([b for _, b in differ], [line for line in usual if line.startswith(("図: ", "Map: "))])

    def test_the_rest_is_shown_as_written_and_is_written_by_the_next_command(self) -> None:
        root = self.demo("rest")
        shown = self.read(root, ["show", "D2-2"])[1]
        self.assertIn("D2-2 該当の語に色を付ける — 中止", shown)
        self.assertIn("status: doing", (root / "branchrail" / "items" / "D2-2.md").read_text(encoding="utf-8"))
        self.assertTrue((root / "branchrail" / store.OUT_DIR / store.PENDING_NAME).is_file())
        self.assertEqual(now(root)[0], "中断したコマンドの残りを書きました（1 ファイル）")     # the rest was still there
        self.assertIn("status: dropped", (root / "branchrail" / "items" / "D2-2.md").read_text(encoding="utf-8"))

    def test_a_file_written_before_the_stop_is_not_counted(self) -> None:
        """The command that stopped had written D2-1 already: only D2-2 is left, as `now` without it counts."""
        root = self.demo()
        written = (root / "branchrail" / "items" / "D2-1.md").read_bytes()
        self.leave_rest(root, pending_entry(root, "items/D2-1.md", "## History", "## History",
                                            before=b"as it was before the command wrote it"),
                        pending_entry(root, "items/D2-2.md", *self.DROP))
        self.assertEqual(self.read(root, ["now"])[1].splitlines()[0],
                         "中断したコマンドの残りが 1 ファイルあります（items/D2-2.md）。読むだけのモードなので書いていません。"
                         "表示は、残りを書いた後の記録です")
        self.assertEqual(now(root)[0], "中断したコマンドの残りを書きました（1 ファイル）")
        self.assertEqual((root / "branchrail" / "items" / "D2-1.md").read_bytes(), written)

    def test_a_file_changed_after_the_stop_is_not_taken_in(self) -> None:
        root = self.demo()
        path = root / "branchrail" / "items" / "D2-2.md"
        entry = pending_entry(root, "items/D2-2.md", *self.DROP, before=b"as it was before a person changed it")
        self.leave_rest(root, entry)
        before = tree(root / "branchrail")
        code, out, _ = self.read(root, ["now"])
        self.assertEqual(out.splitlines()[0], "中断した後に内容が変わっていたので、表示に入れていないファイル: items/D2-2.md")
        self.assertNotIn("中断したコマンドの残りが", out)
        self.assertIn("D2-2 該当の語に色を付ける — 進行中", self.read(root, ["show", "D2-2"])[1].splitlines())
        self.assertEqual(tree(root / "branchrail"), before)
        self.assertIn("status: doing", path.read_text(encoding="utf-8"))

    def test_no_lock_is_taken_and_a_command_that_holds_it_is_not_waited_for(self) -> None:
        root = self.demo("rest and comparison")
        with mock.patch.object(store, "WAIT_SECONDS", 2.0), store.Lock(root / "branchrail"), \
                store.Lock(root / "branchrail", store.MAP_LOCK_NAME):
            started = time.monotonic()
            call(root, "now", "--at", TODAY)                       # positive control: it waits, and gives up
            self.assertGreaterEqual(time.monotonic() - started, 2.0)
            with mock.patch.object(store, "Lock", side_effect=AssertionError("a lock was taken")):
                for argv in self.READS:
                    started = time.monotonic()
                    code, _, err = self.read(root, argv)
                    self.assertEqual((code, err), (0, ""), argv)
                    self.assertLess(time.monotonic() - started, 2.0, argv)

    def test_a_records_folder_that_cannot_be_written_gives_the_map_line_at_once(self) -> None:
        root = self.demo()
        refused = mock.patch.object(store, "_temporary", side_effect=PermissionError(13, "Permission denied"))
        with refused, mock.patch.object(store, "Lock", side_effect=PermissionError(13, "Permission denied")):
            lines = self.read(root, ["now"])[1].splitlines()
        self.assertTrue(any(line.startswith("図: branchrail/_out/map.html（読むだけのモードなので") for line in lines))
        self.assertFalse(any(line.startswith("図を作り直せませんでした") for line in lines))
        remove_tree(root / "branchrail" / store.OUT_DIR)
        self.assertIn("図: まだありません（読むだけのモードなので、作っていません）", self.read(root, ["now"])[1].splitlines())

    def test_negative_control_check_answers_as_without_it(self) -> None:
        root = self.demo("rest")
        self.assertEqual(self.read(root, ["check"]), call(root, "check"))
        (root / "branchrail" / "items" / "D9.md").write_text("壊れた項目\n", encoding="utf-8")
        self.assertEqual(self.read(root, ["check"]), call(root, "check"))
        self.assertEqual(call(root, "check")[0], 1)

    def test_negative_control_an_empty_or_0_variable_writes_as_before(self) -> None:
        for value in ("", "0"):
            with self.subTest(value=value):
                root = self.demo("rest")
                (root / "branchrail" / store.OUT_DIR / diagram.OUT_NAME).unlink()
                with mock.patch.dict(os.environ, {"BRANCHRAIL_READ_ONLY": value}):
                    self.assertEqual(now(root)[0], "中断したコマンドの残りを書きました（1 ファイル）")
                    self.assertTrue((root / "branchrail" / store.OUT_DIR / diagram.OUT_NAME).is_file())
                    self.assertEqual(call(root, "add", "D", "足す項目")[0], 0)
                    self.assertTrue((root / "branchrail" / "items" / "D6.md").is_file())


if __name__ == "__main__":
    unittest.main()
