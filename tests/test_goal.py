"""Tests for a change of the goal: `goal`, `goal --sort`, what `now`, `show` and `check` say after it, and the map.

    python -m unittest tests.test_goal

The demo changes its goal from a search to answers with their sources (as a user would after the trial of D5), then sorts
its 5 open branches: A and E go on, B is checked again, C is held, D is dropped.

Positive controls: the goal and its history are written and the decision is an item under the step of preparation; the
branches of the goal before wait to be sorted, in `now` and in the map, where they start folded with their mark; once sorted,
the branches held and dropped are 1 box in their step, and their reasons start with the decision; a session that started
before the change is told in the first line of what its commands print, until it is closed; a goal written over by hand is
a warning (tests/test_check.py); a name of a frame that goes past the side of its frame is counted as cut.
Negative controls: a goal.md whose history has only its first goal gives the same `now`, `check` and map as one without
a history; a branch made for the new goal does not wait; a session that started after the change is not told; a rewording
writes no item and sorts nothing.
"""
from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_check import DEMO_FINDINGS, I, DemoCopy, append_line, findings  # noqa: E402
from test_commands import call, snapshot, stop_key  # noqa: E402
from test_map import (BROWSER, MUST_BE_0, NO_BROWSER, OPEN_ALL, WIDE_SCREEN, built, canvas, counts, later,  # noqa: E402
                      opened, side, stat, with_added)

from branchrail_lib import checks, goals, records  # noqa: E402

OLD = "社内の文書を、言い換えても 1 秒で見つかる検索にする。"
NEW = "社内の文書から、質問への答えを、根拠の箇所つきで返す。"
WHY = "D5 で 3 人とも、一覧より答えの文を求めた"
SORTED_WHY = "答えを返す形では、1 秒の目標と結果の一覧の画面を決め直す"
ASKED = ("--asked", "目的を、答えを返す形に変えるか", "推奨は変える。3 人のうち 3 人が答えの文を求めた")
NOW_AT = "2026-11-13T12:00+09:00"
SORT = ("goal", "--sort", "--keep", "A", "E", "--recheck", "B", "--hold", "C", "--drop", "D", "--why", SORTED_WHY)
# a goal.md whose history has only its first goal, as `goal` begins it
START = f"\n## History\n- 2026-10-26T10:30+09:00 - start | {OLD}\n"


def at(clock: str) -> str:
    return f"2026-11-13T{clock}+09:00"


def ok(root: Path, *argv: str, talk: str = "") -> str:
    code, out, err = call(root, *argv, talk=talk)
    assert code == 0, (argv, out, err)
    return out


def changed(root: Path, size: str = "change", talk: str = "") -> str:
    """The session 目的01 starts and changes the goal. What `goal` printed."""
    ok(root, "start", "目的01", "目的を変える", "目的を変え、開いている枝を振り分ける", "--at", at("09:10"), talk=talk)
    new = {"change": NEW, "condition": OLD.replace("1 秒", "3 秒"), "reword": OLD.replace("言い換えても", "言い換えた質問でも")}[size]
    return ok(root, "goal", new, "--size", size, "--why", WHY, "--from", "D5", *(ASKED if size != "reword" else ()),
              "--by", "目的01", "--at", at("09:14"), talk=talk)


def sorted_(root: Path) -> str:
    return ok(root, *SORT, "--by", "目的01", "--at", at("09:20"))


def history(root: Path, item: str) -> list[str]:
    return [line.raw for line in records.load(root).items[[i.id for i in records.load(root).items].index(item)].history]


def item(root: Path, item_id: str) -> records.Item:
    return next(i for i in records.load(root).items if i.id == item_id)


def found(root: Path) -> list[tuple[str, str, str]]:
    return [(f.level, f.code, f.path) for f in findings(root)]


class GoalCommand(DemoCopy):
    def test_a_change_writes_the_goal_its_history_and_the_decision(self) -> None:
        root = self.fresh()
        out = changed(root)
        self.assertEqual(out.splitlines()[:6], [
            "目的を変えました（目的01）。前の目的は goal.md の履歴に残しました",
            "S1-3 を S1 の下に追加しました: 目的の変更（11-13）",
            "S1 を「進行中」に戻しました。目的の準備をやり直します",
            "振り分け待ちの枝（5）: A 取り込み・B 検索の質・C 速さ・D 画面・E 運用",
            "次: 枝ごとに、続ける・確かめ直す・保留・中止の案を、理由を付けてユーザーに出してください。決まったら、次のコマンドを"
            "実行してください: branchrail goal --sort --keep <ID …> --recheck <ID …> --hold <ID …> --drop <ID …> --why \"<理由>\"",
            "目的を変える前に始まった進行中のセッション 5 個（取込03・検索04・検索05・画面02・運用02）には、次に実行するコマンドの"
            "出力の先頭で知らせます"])
        project = records.load(root)
        self.assertEqual(project.goal, NEW)
        self.assertEqual([h.raw for h in project.goal_history], [
            f"2026-10-26T10:30+09:00 - start | {OLD}",
            f"2026-11-13T09:14+09:00 目的01 change | {NEW} | {WHY} | [[D5]] | [[S1-3]]"])
        decision = item(root, "S1-3")
        self.assertEqual((decision.parent, decision.status, decision.title, decision.purpose),
                         ("S1", "todo", "目的の変更（11-13）", NEW))
        self.assertEqual([h.word for h in decision.history], ["ask", "todo"])
        self.assertEqual(decision.history[1].memo, [f"目的を変える。理由: {WHY}"])
        step = item(root, "S1")
        self.assertEqual((step.status, step.history[-1].raw), ("doing", "2026-11-13T09:14+09:00 目的01 doing | S1-3"))
        self.assertEqual(found(root), DEMO_FINDINGS)        # the goal before is in the history: its evidence still holds

    def test_the_first_line_of_the_history_is_the_goal_until_then(self) -> None:
        """At the time of the earliest history line of the records, outside a session. A second change adds 1 line."""
        root = self.fresh()
        changed(root)
        ok(root, "goal", OLD, "--size", "change", "--why", "答えの文は読まれなかった", *ASKED, "--by", "目的01",
           "--at", at("09:30"))
        lines = records.load(root).goal_history
        self.assertEqual([(h.time, h.session, h.word) for h in lines],
                         [("2026-10-26T10:30+09:00", "-", "start"), (at("09:14"), "目的01", "change"),
                          (at("09:30"), "目的01", "change")])
        self.assertEqual([h.memo[0] for h in lines], [OLD, NEW, OLD])
        self.assertEqual(lines[2].memo[2:], ["-", "[[S1-4]]"])          # no item led to it
        self.assertEqual(records.load(root).goal, OLD)

    def test_a_rewording_writes_the_goal_and_1_line_only(self) -> None:
        root = self.fresh()
        before = snapshot(root / "branchrail" / "items")
        out = changed(root, "reword")
        self.assertEqual(out.strip().splitlines(), ["目的を言い直しました（目的01）。前の文は goal.md の履歴に残しました"])
        self.assertEqual(snapshot(root / "branchrail" / "items"), before)
        self.assertEqual([h.word for h in records.load(root).goal_history], ["start", "reword"])
        self.assertEqual(goals.waiting(records.load(root)), [])
        self.assertEqual(found(root), DEMO_FINDINGS)

    def test_a_change_of_a_condition_writes_the_decision_under_the_finished_step(self) -> None:
        """The step stays finished. The decision under it is ready to start, and the check tells nothing of it: the
        procedure put it there. Another item under the finished step is still told of (positive control)."""
        root = self.fresh()
        out = changed(root, "condition")
        self.assertIn("S1-3 を S1 の下に追加しました: 条件の変更（11-13）", out)
        self.assertIn("S1 は「完了」のままです（条件の変更では、準備に戻しません）。枝の振り分けが済んだら、S1-3 を完了に"
                      "してください（branchrail set S1-3 done --evidence …）", out)
        self.assertNotIn("戻しました", out)
        self.assertEqual(item(root, "S1").status, "done")
        self.assertEqual(found(root), DEMO_FINDINGS)
        ok(root, "close", "--next", "C を 3 秒で測り直す", "--by", "目的01", "--at", at("09:30"))
        self.assertEqual(found(root), DEMO_FINDINGS)
        ready = ok(root, "now", "--ready", "--at", at("09:31")).splitlines()
        self.assertTrue(any(line.startswith("  S1-3 条件の変更（11-13）") for line in ready), ready)
        ok(root, "start", "準備09", "準備に足す", "--at", at("09:40"))
        ok(root, "add", "S1", "用語の一覧を作る", "--purpose", "言い換えを集める", "--by", "準備09", "--at", at("09:41"))
        self.assertEqual(found(root), sorted([*DEMO_FINDINGS, ("warning", "children-open", I + "S1.md")],
                                             key=lambda f: (f[0] != "error", f[2], f[1])))
        ready = ok(root, "now", "--ready", "--at", at("09:42")).splitlines()
        self.assertTrue(any(line.startswith("  S1-3 ") for line in ready), ready)
        self.assertFalse(any(line.startswith("  S1-4 ") for line in ready), ready)

    def test_what_stops(self) -> None:
        root = self.fresh()
        ok(root, "start", "目的01", "目的を変える", "--at", at("09:10"))
        before = snapshot(root / "branchrail", skip=("_out",))
        base = ("--why", WHY, "--by", "目的01", "--at", at("09:14"))
        for argv, key in (
                (("goal", NEW, *base), "goal-size"),
                (("goal", "", "--size", "change", *base), "goal-new-empty"),
                (("goal", "# 見出し", "--size", "change", *base), "purpose-heading"),
                (("goal", NEW, "--size", "change", "--by", "目的01"), "goal-why"),
                (("goal", OLD, "--size", "change", *ASKED, *base), "goal-same"),
                (("goal", NEW, "--size", "change", *base), "goal-asked"),
                (("goal", NEW, "--size", "reword", *ASKED, *base), "goal-asked-reword"),
                (("goal", NEW, "--size", "change", "--from", "Z9", *ASKED, *base), "item-missing"),
                (("goal", NEW, "--size", "change", "--keep", "A", *ASKED, *base), "goal-sort-options"),
                (("goal", "--sort", "--keep", "A", *base), "sort-no-change")):
            with self.subTest(argv):
                self.assertEqual(stop_key(root, *argv), key)
        self.assertEqual(snapshot(root / "branchrail", skip=("_out",)), before)


class Sorting(DemoCopy):
    def test_sorting_writes_the_sort_line_and_holds_and_drops_with_the_decision_as_the_reason(self) -> None:
        root = self.fresh()
        changed(root)
        out = sorted_(root)
        self.assertEqual(out.splitlines()[:5], [
            "枝を振り分けました（目的01）: 続ける A・E／確かめ直す B／保留 C／中止 D",
            "D の下の終わっていない項目 6 個（D2・D2-1・D2-2・D3・D4・D5）も中止にしました",
            "中止にした枝で、セッションが進行中です: 画面02（ワークツリー docsearch）。閉じるか、ほかの枝に移してください",
            "開いている枝を、すべて振り分けました。決定の作業が済んだら、S1-3 を完了にしてください"
            "（branchrail set S1-3 done --evidence …）",
            "この書き込みの後に、検査が表示した指摘:"])
        self.assertEqual((item(root, "S1-3").next, item(root, "S1-3").next_by),
                         ("開いている枝の振り分けは済んだ。新しい目的に合わせて、完了の条件とやらないことを見直し、"
                          "S1-3 を完了にする", "目的01"))
        project = records.load(root)
        self.assertEqual(project.goal_history[-1].raw,
                         "2026-11-13T09:20+09:00 目的01 sort | keep [[A]] [[E]] | recheck [[B]] | hold [[C]] | drop [[D]]")
        reason = f"目的の変更 [[S1-3]]: {SORTED_WHY}"
        self.assertEqual((item(root, "C").status, history(root, "C")[-1]), ("hold", f"{at('09:20')} 目的01 hold | {reason}"))
        for dropped in ("D", "D2", "D2-1", "D2-2", "D3", "D4", "D5"):
            self.assertEqual((item(root, dropped).status, history(root, dropped)[-1], item(root, dropped).next),
                             ("dropped", f"{at('09:20')} 目的01 dropped | {reason}", ""), dropped)
        self.assertEqual(item(root, "D1").status, "done")                  # finished before: as it was
        self.assertEqual(item(root, "B").next, f"目的の変更 [[S1-3]]: 新しい目的に照らして確かめ直す。{SORTED_WHY}")
        self.assertEqual([item(root, i).status for i in ("A", "E")], ["doing", "doing"])
        self.assertEqual(goals.to_sort(project).sorted, {"A": "keep", "E": "keep", "B": "recheck", "C": "hold", "D": "drop"})
        # the session that sorted is in the step of preparation: the lines of sorting are not its work on C and D
        index = {i.id: i for i in project.items}
        updated = checks.updated_by(project.items, goals.decisions(project))
        self.assertEqual([i.id for i in updated["目的01"]], ["S1-3"])
        self.assertEqual(checks.session_homes(project.items, index, updated)["目的01"], "S1")
        self.assertEqual(sorted(i.id for i in checks.updated_by(project.items)["目的01"]),
                         sorted(["C", "D", "D2", "D2-1", "D2-2", "D3", "D4", "D5", "S1-3"]))      # as they were counted before

    def test_branches_not_named_wait_and_can_be_sorted_later(self) -> None:
        root = self.fresh()
        changed(root)
        out = ok(root, "goal", "--sort", "--keep", "A", "--why", "取り込みは答えにも要る", "--by", "目的01", "--at", at("09:20"))
        self.assertIn("まだ振り分けていない枝（4）: B 検索の質・C 速さ・D 画面・E 運用", out)
        self.assertEqual([b.id for b in goals.waiting(records.load(root))], ["B", "C", "D", "E"])
        self.assertEqual(item(root, "S1-3").next,            # what is left: not changed while branches wait
                         "新しい目的に合わせて、完了の条件とやらないことを見直し、開いている枝を振り分ける")
        ok(root, "edit", "S1-3", "--next", "利用者に聞いてから振り分ける", "--by", "目的01", "--at", at("09:21"))
        ok(root, "goal", "--sort", "--keep", "B", "C", "D", "E", "--why", "残りも続ける", "--by", "目的01", "--at", at("09:25"))
        self.assertEqual(goals.waiting(records.load(root)), [])
        self.assertEqual(item(root, "S1-3").next, "利用者に聞いてから振り分ける")     # written by someone: it stays
        self.assertEqual([h.word for h in records.load(root).goal_history], ["start", "change", "sort", "sort"])

    def test_with_no_branch_to_sort_what_is_left_of_the_decision_is_said_at_once(self) -> None:
        root = Path(self._tmp.name) / "new"
        root.mkdir()
        ok(root, "init", "--goal", OLD)
        ok(root, "start", "目的01", "目的を変える", "条件を変える", "--at", at("09:10"))
        out = ok(root, "goal", OLD.replace("1 秒", "3 秒"), "--size", "condition", "--why", WHY, *ASKED,
                 "--by", "目的01", "--at", at("09:14"))
        self.assertIn("振り分け待ちの枝はありません", out)
        decision = next(i for i in records.load(root).items if i.title.startswith("条件の変更"))
        self.assertEqual((decision.next, decision.next_by),
                         (f"開いている枝の振り分けは済んだ。{decision.id} を完了にする", "目的01"))

    def test_a_branch_made_for_the_new_goal_does_not_wait(self) -> None:
        """Nor does an item directly under a step with no item below it: it is not a branch. It can be named, as a branch
        below another can."""
        root = self.fresh()
        ok(root, "add", "S3", "1 つだけの作業", "--id", "G", "--at", at("09:00"))
        ok(root, "set", "G", "doing", "--by", "取込03", "--at", at("09:01"))
        changed(root)
        ok(root, "add", "S3", "答えの文を作る", "--id", "F", "--by", "目的01", "--at", at("09:16"))
        ok(root, "add", "F", "根拠の箇所を探す", "--by", "目的01", "--at", at("09:16"))
        ok(root, "set", "F1", "doing", "--by", "目的01", "--at", at("09:17"))
        self.assertEqual([b.id for b in goals.waiting(records.load(root))], ["A", "B", "C", "D", "E"])
        ok(root, "goal", "--sort", "--hold", "G", "--why", "答えの形が決まるまで待つ", "--by", "目的01", "--at", at("09:20"))
        self.assertEqual(item(root, "G").status, "hold")

    def test_a_rewording_between_a_change_and_its_sorting_does_not_end_it(self) -> None:
        root = self.fresh()
        changed(root)
        ok(root, "goal", NEW.replace("返す", "示す"), "--size", "reword", "--why", "言葉を合わせる", "--by", "目的01",
           "--at", at("09:16"))
        sorted_(root)
        self.assertEqual(goals.waiting(records.load(root)), [])
        self.assertEqual(goals.to_sort(records.load(root)).item, "S1-3")

    def test_the_map_that_goal_makes_is_that_of_the_new_goal(self) -> None:
        root = self.fresh()
        changed(root)
        page = (root / "branchrail" / "_out" / "map.html").read_text(encoding="utf-8")
        data = json.loads(re.search(r'id="branchrail-data">(.*?)</script>', page, re.S).group(1))
        self.assertEqual((data["goal"], [c["word"] for c in data["goal_history"]]), (NEW, ["change"]))
        self.assertEqual(sorted(i["id"] for i in data["items"] if i.get("sort") == "wait"), ["A", "B", "C", "D", "E"])

    def test_what_stops_sorting(self) -> None:
        root = self.fresh()
        changed(root)
        before = snapshot(root / "branchrail", skip=("_out",))
        base = ("--why", SORTED_WHY, "--by", "目的01", "--at", at("09:20"))
        for argv, key in (
                (("goal", "--sort", *base), "sort-nothing"),
                (("goal", "--sort", "--keep", "A", "--by", "目的01"), "goal-why"),
                (("goal", "--sort", "--keep", "A", "--drop", "A", *base), "sort-twice"),
                (("goal", "--sort", "--hold", "S3", *base), "sort-not-branch"),
                (("goal", "--sort", "--hold", "S1-3", *base), "sort-not-branch"),
                (("goal", "--sort", "--drop", "A1", *base), "sort-finished"),
                (("goal", "--sort", "--keep", "Z9", *base), "item-missing"),
                (("goal", NEW, "--sort", "--keep", "A", *base), "sort-goal-options")):
            with self.subTest(argv):
                self.assertEqual(stop_key(root, *argv), key)
        self.assertEqual(snapshot(root / "branchrail", skip=("_out",)), before)


class AfterTheChange(DemoCopy):
    def test_now_says_when_the_goal_changed_and_which_branches_wait(self) -> None:
        root = self.fresh()
        changed(root, talk="会話1")
        now = ok(root, "now", "--at", NOW_AT, talk="会話1").splitlines()
        self.assertEqual(now[0], f"目的: {NEW}（11-13 に変えた。前の目的と理由: branchrail show S1-3）")
        self.assertEqual(now[1], "現在のステップ: S1 準備 — 置き場・目的・守るルールを決める。")
        self.assertEqual(now[2], "  目的:")                     # how to work in the step of preparation, which is done again
        rows = [line for line in now if line.startswith("  ") and "［振り分け待ち］" in line]
        self.assertEqual([line.split()[0] for line in rows], ["A", "B", "C", "D", "E"])
        self.assertIn("前の目的のときの枝で、振り分け待ち: A・B・C・D・E。振り分ける: branchrail goal --sort --keep <ID …> "
                      "--recheck <ID …> --hold <ID …> --drop <ID …> --why \"<理由>\"", now)
        sorted_(root)
        after = ok(root, "now", "--at", NOW_AT, talk="会話1")
        self.assertNotIn("振り分け待ち", after)
        self.assertIn("  E 運用: 進行中 1・未着手 2・完了 1/4（進行中のセッション: 運用02）", after.splitlines())

    def test_a_session_that_started_before_the_change_is_told_in_the_first_line_until_it_is_closed(self) -> None:
        root = self.fresh()
        ok(root, "start", "画面09", "画面を直す", "--at", at("09:05"), talk="会話2")
        changed(root, talk="会話1")
        told = "目的が 11-13 に変わりました（S1-3）。続ける前に、ユーザーに確かめてください"
        self.assertEqual(ok(root, "now", "--at", NOW_AT, talk="会話2").splitlines()[0], told)
        self.assertEqual(ok(root, "show", "A", talk="会話2").splitlines()[0], told)
        self.assertNotEqual(ok(root, "now", "--at", NOW_AT, talk="会話1").splitlines()[0], told)     # it changed the goal
        sorted_(root)
        self.assertEqual(ok(root, "edit", "D2-1", "--next", "答えの画面に合わせる", "--by", "画面02").splitlines()[0],
                         "目的が 11-13 に変わりました（S1-3）。この枝 D は「中止」になりました。続ける前に、ユーザーに確かめてください")
        self.assertEqual(ok(root, "edit", "E3", "--next", "答えの数を記録する", "--by", "運用02").splitlines()[0],
                         "目的が 11-13 に変わりました（S1-3）。この枝 E は「続ける」になりました。続ける前に、ユーザーに確かめてください")
        ok(root, "close", "--next", "答えの画面を作る", "--by", "画面02", "--at", at("09:40"))
        ok(root, "start", "画面10", "答えの画面", "--at", at("09:45"), talk="会話3")
        for talk in ("会話3",):                             # started after the change: not told
            self.assertNotIn("変わりました", ok(root, "now", "--at", NOW_AT, talk=talk).splitlines()[0])

    def test_show_of_the_decision_gives_the_goal_before_and_the_branches_held_or_dropped(self) -> None:
        root = self.fresh()
        changed(root)
        sorted_(root)
        shown = ok(root, "show", "S1-3").splitlines()
        start = shown.index("目的の変更（11-13・目的01）")
        self.assertEqual(shown[start:], [
            "目的の変更（11-13・目的01）",
            f"  前の目的: {OLD}",
            f"  新しい目的: {NEW}",
            f"  理由: {WHY}",
            "  きっかけ: D5 試作を 3 人に使ってもらう",
            "  振り分け: 続ける A・E／確かめ直す B／保留 C／中止 D",
            "この変更で保留・中止にした枝（2）",
            f"  C 速さ — 保留｜目的の変更 [[S1-3]]: {SORTED_WHY}",
            f"  D 画面 — 中止｜目的の変更 [[S1-3]]: {SORTED_WHY}",
            "  一緒に中止にした下の項目（6）: D2・D2-1・D2-2・D3・D4・D5"])

    def test_a_history_with_the_first_goal_only_changes_nothing_that_is_shown(self) -> None:
        """Negative control: `now`, `check` and the data of the map (but the text of goal.md) are as without a history."""
        plain, kept = self.fresh(), self.fresh()
        append_line("branchrail/goal.md", START)(kept)
        outputs = []
        for root in (plain, kept):
            data = json.loads(re.search(r'id="branchrail-data">(.*?)</script>',
                                        built(root, "--at", NOW_AT).read_text(encoding="utf-8"), re.S).group(1))
            for name in ("stamp", "docs"):
                data.pop(name)
            outputs.append((ok(root, "now", "--at", NOW_AT).replace(root.name, "<root>"),
                            ok(root, "check"), json.dumps(data, ensure_ascii=False)))
        self.assertEqual(outputs[0], outputs[1])


# what a page shows after the goal changed: the folded frames, the 1 boxes of branches that are not shown, the marks of the
# branches, the box of the goal, and the frame each session box is in
LOOK = ("{const d=$('stat').dataset;d.xFolded=[...frames.values()].filter(f=>folded.has(f.id)).map(f=>f.id).sort().join(',');"
        "d.xMore=[...MORE.entries()].map(([k,m])=>k+':'+m.kids.join('+')).join(' ');"
        "d.xMarks=[...world.querySelectorAll('.m.sort')].map(e=>(e.closest('[data-ref]')||e.closest('.box')).dataset.ref"
        "||e.closest('.box').dataset.key).map((r,i)=>r+'='+world.querySelectorAll('.m.sort')[i].textContent).join(' ');"
        "d.xGoal=world.querySelector('.goalbox').textContent;d.xSession=boxes.get('ses:目的01').fr;}")


@unittest.skipUnless(BROWSER, NO_BROWSER)
class MapAfterTheChange(DemoCopy):
    def page(self, sort: bool) -> Path:
        root = self.fresh()
        changed(root)
        if sort:
            sorted_(root)
        return built(root, "--at", NOW_AT)

    def test_before_sorting_the_branches_of_the_goal_before_are_folded_where_they_are(self) -> None:
        dom = opened(with_added(self.page(False), script=later(LOOK)), size=WIDE_SCREEN)
        found = stat(dom)
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        self.assertEqual(counts(dom, ("boxes", "frames", "arrows")), {"boxes": 13, "frames": 9, "arrows": 8})
        self.assertEqual(found["x-folded"], "A,B,C,D,E,S2")
        self.assertEqual(found["x-marks"], " ".join(f"i:{b}=前の目的のとき・振り分け待ち" for b in "ABCDE"))
        self.assertEqual(found["x-goal"], f"目的{NEW}11-13 に目的を変えた（S1-3）。前の目的:{OLD}"
                                          "クリックすると、このプロジェクトの方針を表示します")
        self.assertIn(f'<span class="gpre">{OLD}</span>', canvas(dom))
        self.assertEqual(found["x-session"], "S1")

    def test_after_sorting_the_branches_held_and_dropped_are_1_box_in_their_step(self) -> None:
        dom = opened(with_added(self.page(True), script=later(LOOK)), size=WIDE_SCREEN)
        found = stat(dom)
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        self.assertEqual(counts(dom, ("boxes", "frames", "arrows", "hidden")),
                         {"boxes": 36, "frames": 12, "arrows": 24, "hidden": 2})
        self.assertEqual(found["x-more"], "~S3:C+D")
        self.assertEqual(found["x-marks"], "i:A=続ける i:B=確かめ直す i:E=続ける old:S3=前の目的のとき・保留 "
                                           "old:S3=前の目的のとき・中止")
        self.assertIn("前の目的のときの枝 2", canvas(dom))
        self.assertEqual(found["x-session"], "S1")
        # what is related to an item inside the 1 box leaves the 1 box bright
        lit = stat(opened(with_added(self.page(True), script=later(
            "focus('i:D2',new Map());$('stat').dataset.xOn=String(boxes.get('old:S3').el.classList.contains('on'));")),
            size=WIDE_SCREEN))
        self.assertEqual(lit["x-on"], "true")

    def test_the_box_of_the_goal_and_the_box_of_the_branches_held_or_dropped_open_their_lists(self) -> None:
        page = self.page(True)
        goal = side(opened(with_added(page, script=later("press(world.querySelector('.goalbox'));")), size=WIDE_SCREEN))
        self.assertIn("目的の変更（1）", goal)
        self.assertIn("11-13 の目的の変更", goal)
        self.assertEqual(re.findall(r'<li data-go="i:([^"]+)">', goal), ["C", "D"])
        self.assertIn(f"目的の変更 [[S1-3]]: {SORTED_WHY}", goal)
        self.assertIn("一緒に中止にした下の項目（6）: D2・D2-1・D2-2・D3・D4・D5", goal)
        listed = side(opened(with_added(page, script=later("press(boxes.get('old:S3').el);")), size=WIDE_SCREEN))
        self.assertIn("前の目的のときの枝 2", listed)
        self.assertEqual(re.findall(r'<li data-into="([^"]+)">', listed), ["C", "D"])
        self.assertEqual(listed.count(f"目的の変更 [[S1-3]]: {SORTED_WHY}"), 2)

    def test_a_name_of_a_frame_that_goes_past_its_side_is_cut(self) -> None:
        """Zoomed out, the name of a step is in 1 line and larger. Positive control: a long name of a step; negative
        control: the demo, at the same zoom."""
        root = self.fresh()
        ok(root, "edit", "S2", "--title", "設計の名前がとても長いステップで、縮小すると枠の幅を超えてしまう")
        for page, cut in ((built(root, "--at", NOW_AT), True), (built(self.fresh(), "--at", NOW_AT), False)):
            with self.subTest(cut=cut):
                self.assertEqual(int(stat(opened(page, "?zoom=0.3"))["cut"]) > 0, cut)


if __name__ == "__main__":
    unittest.main()
