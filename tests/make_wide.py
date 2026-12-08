"""Write the records of a made-up project in which 1 session is followed by many branches side by side, and a later session.

    python tests/make_wide.py <folder> <branches>

It is for the arrows of a row of branches: every branch forks from the session before the row and joins at the session
after it. 12 branches are 49 items and 16 sessions. The statuses come from a fixed seed: the same number gives the same records.
After it, `branchrail build --root <folder> --at 2026-11-12T09:00+09:00` makes the diagram.
"""
from __future__ import annotations

import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

JST = timezone(timedelta(hours=9))
START = datetime(2026, 11, 9, 9, 0, tzinfo=JST)
AT = "2026-11-12T09:00+09:00"          # a time after every record that `make` writes for up to 30 branches
WAYS = ("単語の一致", "意味の近さ", "題名だけ", "見出しと本文", "言い換えの辞書", "部署ごとの索引", "最近の文書を先に",
        "よく開く文書を先に", "2 段階で絞る", "質問を言い換える", "文書を短く切る", "図の中の字も読む", "英語の文書も探す",
        "略語を開く", "日付で絞る", "書いた人で絞る")


def stamp(time: datetime) -> str:
    return time.strftime("%Y-%m-%dT%H:%M+09:00")


def make(root: Path, branches: int) -> tuple[int, int]:
    """Write the records under `root`. Returns how many items and sessions there are."""
    rng = random.Random(11)
    folder = root / "branchrail"
    for part in ("items", "sessions"):
        (folder / part).mkdir(parents=True, exist_ok=True)
    (root / "docs").mkdir(exist_ok=True)
    (root / "docs" / "bench.md").write_text("# 測った値\n\n- 応答 0.4 秒\n", encoding="utf-8", newline="\n")
    (folder / "config.toml").write_text('lang = "ja"\nstall_days = 3\n', encoding="utf-8", newline="\n")
    (folder / "goal.md").write_text("# 目的\n\n社内の文書を、言い換えても 1 秒で見つかる検索にする。\n\n## 完了の条件\n\n## やらないこと\n",
                                    encoding="utf-8", newline="\n")
    count = {"items": 0, "sessions": 0}

    def item(item_id: str, title: str, parent: str, status: str, history: list, step: str = "", after: str = "[]",
             purpose: str = "", evidence: bool = False, following: str = "") -> None:
        lines = ["---", f"id: {item_id}", f"title: {title}", f'parent: "[[{parent}]]"' if parent else "parent:",
                 f"status: {status}"]
        if step:
            lines.append(f"step: {step}")
        lines += [f"after: {after}", f"next: {following}", "---"]
        if purpose:
            lines.append(purpose)
        if evidence:
            lines += ["", "## Evidence", "- 0.4 秒 | docs/bench.md | 応答 0.4 秒"]
        if history:
            lines += ["", "## History"] + [f"- {stamp(time)} {session_id} {word}" + (f" | {memo}" if memo else "")
                                           for time, session_id, word, memo in history]
        (folder / "items" / f"{item_id}.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        count["items"] += 1

    def session(session_id: str, title: str, started: datetime, ended: datetime | None, following: str) -> None:
        lines = ["---", f"id: {session_id}", f"title: {title}", f"started: {stamp(started)}",
                 f"ended: {stamp(ended) if ended else ''}", f"closed: {'done' if ended else ''}",
                 f"worktree: wt-{session_id}", f"branch: br-{session_id}", "---", f"{title}を終える"]
        if ended:
            lines += ["", "## Handover", f"- next: {following}", "- found: 応答は 0.4 秒だった"]
        (folder / "sessions" / f"{session_id}.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        count["sessions"] += 1

    session("s0", "準備と設計", START, START + timedelta(hours=2), "実装を始める")
    first_steps = [(START + timedelta(minutes=5), "s0", "doing", ""), (START + timedelta(minutes=50), "s0", "done", "")]
    item("S1", "準備", "", "done", first_steps, step="prepare", purpose="置き場と目的を決める。", evidence=True)
    item("S2", "設計", "", "done", first_steps, step="design", after='["[[S1]]"]', purpose="作る物を決める。", evidence=True)
    item("S3", "実装", "", "doing", [(START + timedelta(minutes=55), "s0", "doing", "")], step="build", after='["[[S2]]"]',
         purpose="動く形にする。")
    item("S4", "修正", "", "todo", [], step="refine", after='["[[S3]]"]', purpose="指摘を直す。")

    # a small branch before the wide one
    taken = START + timedelta(hours=3)
    session("取込01", "文書を集めて文字を取り出す", taken, taken + timedelta(hours=2), "索引を作る")
    item("A", "取り込み", "S3", "doing", [(taken + timedelta(minutes=1), "取込01", "doing", "")], purpose="文書を集めて索引にする。")
    item("A-1", "文字を取り出す", "A", "done",
         [(taken + timedelta(minutes=2), "取込01", "doing", ""), (taken + timedelta(minutes=90), "取込01", "done", "")], evidence=True)
    item("A-2", "画像だけの PDF を読む", "A", "todo", [])

    # the wide branch: 1 session, then the branches side by side, then 1 session
    forked = START + timedelta(hours=6)
    session("検索01", f"探し方を {branches} 通りに分ける", forked, forked + timedelta(hours=1), "それぞれを試す")
    wide_history = [(forked + timedelta(minutes=1), "検索01", "doing", "")]
    last = forked + timedelta(hours=1)
    for b in range(branches):
        branch, way = f"B{b + 1:02d}", WAYS[b % len(WAYS)]
        session_id, started = f"検索{b + 2:02d}", forked + timedelta(hours=2 + b)
        running = b % 5 == 1
        session(session_id, f"{way}で探す", started, None if running else started + timedelta(hours=3), "精度を測る")
        last = max(last, started)
        if b % 6 == 3:
            status = "ask"
        elif running or b % 3 == 0:
            status = "doing"
        elif b % 4 == 2:
            status = "done"
        elif b % 7 == 6:
            status = "todo"
        else:
            status = "doing"
        history = [(started + timedelta(minutes=1), session_id, "doing", "")]
        if status == "ask":
            history.append((started + timedelta(minutes=30), session_id, "ask", f"{way}を続けるか | 推奨は続ける。0.4 秒で返る"))
        if status == "done":
            history.append((started + timedelta(minutes=170), session_id, "done", ""))
        if status == "todo":
            history.append((started + timedelta(minutes=20), session_id, "todo", ""))
        item(branch, f"{way}で探す", "W", status, history, purpose=f"{way}で、言い換えた質問に答えられるかを試す。",
             evidence=status == "done")
        for leaf in range(1, 2 + b % 3):
            leaf_status = "done" if status == "done" else rng.choice(["done", "doing", "todo"])
            leaf_history = [(started + timedelta(minutes=2 + leaf), session_id, "doing", "")]
            if leaf_status == "done":
                leaf_history.append((started + timedelta(minutes=60 + leaf), session_id, "done", ""))
            if leaf_status == "todo":
                leaf_history = []
            item(f"{branch}-{leaf}", f"{way}の {leaf} つ目の作業", branch, leaf_status, leaf_history,
                 evidence=leaf_status == "done", following="続きを作る" if leaf_status == "doing" else "")
    joined = last + timedelta(hours=2)
    session("検索99", "試した探し方を比べる", joined, joined + timedelta(hours=1), "混ぜ方を決める")
    wide_history.append((joined + timedelta(minutes=5), "検索99", "doing", ""))
    item("W", "検索の質", "S3", "doing", wide_history, purpose="言い換えても見つかる。")
    item("W-1", "2 つの結果を混ぜる", "W", "doing", [(joined + timedelta(minutes=6), "検索99", "doing", "")], following="重みを決める")
    item("W-2", "社内の略語に対応する", "W", "todo", [])

    shown = joined + timedelta(hours=3)
    session("画面01", "検索の箱と結果の一覧", shown, None, "")
    item("C", "画面", "S3", "doing", [(shown + timedelta(minutes=1), "画面01", "doing", "")], purpose="探す人が迷わない。")
    item("C-1", "結果に該当の箇所を出す", "C", "doing", [(shown + timedelta(minutes=2), "画面01", "doing", "")], following="2 行で出す")
    item("C-2", "スマホで使える幅にする", "C", "todo", [])
    return count["items"], count["sessions"]


if __name__ == "__main__":
    made = make(Path(sys.argv[1]), int(sys.argv[2]))
    print(f"items: {made[0]}, sessions: {made[1]}")
