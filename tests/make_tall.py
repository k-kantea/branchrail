"""Write the records of a made-up project in which 1 branch has many unfinished items, and arrows that end at them.

    python tests/make_tall.py <folder> [<items>] [even] [early]

It is for the boxes below the sessions of a frame. The branch T has 9 sessions, 3 branches between them, and <items>
unfinished items (16 without a number): some in progress in the session that is open, some carried over, some that wait
for another one or for a branch, 1 that waits for a decision. The branch C has only items (the same number), some of them
waiting for the one before. With `even`, the branch E has 9 items, and 3 of them are high boxes: each has 5 items below it.
With `early`, 1 more item of T (T-00) was carried over by its first session, 検索01, and not taken up since: the session is
above the row of the 2 branches TB and TC, which join at 検索04, and the boxes of T are beside the session in progress.
TC has 2 branches side by side in it, so the row is wider than the sessions.
After it, `branchrail build --root <folder> --at 2026-11-12T09:00+09:00` makes the diagram.
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

JST = timezone(timedelta(hours=9))
START = datetime(2026, 11, 9, 9, 0, tzinfo=JST)
AT = "2026-11-12T09:00+09:00"
WORK = ("表記のゆれをそろえる", "同じ意味の語を足す", "質問を短く切る", "題名を重く見る", "古い文書を下げる", "図の中の字を読む",
        "部署の名前で絞る", "日付で絞る", "略語を開く", "英語の文書も探す", "結果を 2 行で出す", "該当の箇所に色を付ける",
        "よく開く文書を先に出す", "書いた人で絞る", "似た文書をまとめる", "打ち間違いを直して探す", "見出しだけを探す",
        "添付の表を読む", "検索の履歴を出す", "探した語を残す")


def stamp(time: datetime) -> str:
    return time.strftime("%Y-%m-%dT%H:%M+09:00")


def make(root: Path, many: int = 16, even: bool = False, early: bool = False) -> tuple[int, int]:
    """Write the records under `root`. Returns how many items and sessions there are."""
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

    # a small branch
    taken = START + timedelta(hours=3)
    session("取込01", "文書を集めて文字を取り出す", taken, taken + timedelta(hours=2), "索引を作る")
    item("A", "取り込み", "S3", "doing", [(taken + timedelta(minutes=1), "取込01", "doing", "")], purpose="文書を集めて索引にする。")
    item("A-1", "文字を取り出す", "A", "done",
         [(taken + timedelta(minutes=2), "取込01", "doing", ""), (taken + timedelta(minutes=90), "取込01", "done", "")], evidence=True)
    item("A-2", "画像だけの PDF を読む", "A", "todo", [])

    # the branch with many items: 9 sessions, 3 branches between them
    t0 = START + timedelta(hours=6)
    at = [t0 + timedelta(hours=3 * i) for i in range(10)]          # the starts of 検索01 to 検索09, and 1 more
    names = ("探し方を 2 通りに分ける", "単語の一致で探す", "意味の近さで探す", "2 つの結果を比べる", "足りない所を数える",
             "言い換えの辞書を作る", "辞書を入れて測り直す", "残りの作業を並べる", "残りの作業を進める")
    for i, name in enumerate(names):
        running = i == len(names) - 1
        session(f"検索{i + 1:02d}", name, at[i], None if running else at[i] + timedelta(hours=2), "続きを進める")
    done = lambda i, sid: [(at[i] + timedelta(minutes=3), sid, "doing", ""), (at[i] + timedelta(minutes=80), sid, "done", "")]
    doing = lambda i, sid: [(at[i] + timedelta(minutes=3), sid, "doing", "")]
    item("T", "検索の質", "S3", "doing", [(at[0] + timedelta(minutes=1), "検索01", "doing", ""), (at[3] + timedelta(minutes=1), "検索04", "doing", ""),
                                       (at[4] + timedelta(minutes=1), "検索05", "doing", ""), (at[6] + timedelta(minutes=1), "検索07", "doing", ""),
                                       (at[7] + timedelta(minutes=1), "検索08", "doing", ""), (at[8] + timedelta(minutes=1), "検索09", "doing", "")],
         purpose="言い換えても見つかる。")
    item("TB", "単語の一致で探す", "T", "doing", doing(1, "検索02"), purpose="語が同じ文書を探す。")
    item("TB-1", "語に分ける", "TB", "done", done(1, "検索02"), evidence=True)
    item("TB-2", "語の重みを決める", "TB", "doing", doing(1, "検索02"), following="重みを測る")
    item("TC", "意味の近さで探す", "T", "doing", doing(2, "検索03"), purpose="意味が近い文書を探す。")
    item("TC-1", "文を数の並びにする", "TC", "doing", doing(2, "検索03"), following="速さを測る")
    item("TD", "言い換えの辞書", "T", "doing", doing(5, "検索06"), purpose="社内の言い換えを辞書にする。")
    item("TD-1", "辞書の元の表を集める", "TD", "todo", [])
    for k in range(1, many + 1):
        item_id, title = f"T-{k:02d}", WORK[(k - 1) % len(WORK)]
        if k % 8 == 1:          # in progress in the session that is open
            item(item_id, title, "T", "doing", doing(8, "検索09"), following="続きを作る")
        elif k % 8 == 4:        # carried over from the session before, and not taken up
            item(item_id, title, "T", "todo", [(at[7] + timedelta(minutes=100), "検索08", "carry", "")])
        elif k == 6:            # waits for a decision
            item(item_id, title, "T", "ask", doing(8, "検索09") + [(at[8] + timedelta(minutes=30), "検索09", "ask",
                                                                 "古い文書を下げるか | 推奨は下げる。上位 10 件の正解が 6 件から 8 件になった")])
        elif k == 7:            # waits for a branch
            item(item_id, title, "T", "todo", [], after='["[[TD]]"]')
        elif k % 5 == 0:        # waits for the item 2 before it
            item(item_id, title, "T", "todo", [], after=f'["[[T-{k - 2:02d}]]"]')
        else:
            item(item_id, title, "T", "todo", [], following="作り方を決める" if k % 3 == 0 else "")
    if early:               # carried over by the first session, above the row of TB and TC. TC is wide: 2 branches side by side
        item("T-00", "古い表記を残す", "T", "todo", [(at[0] + timedelta(minutes=100), "検索01", "carry", "")])
        for k, (title, below, last) in enumerate((("近さの尺度", "尺度を比べる", "2 つの尺度で測る"),
                                                  ("数の並びの保存", "保存の形", "形を決める")), start=2):
            item(f"TC-{k}", title, "TC", "todo", [])
            item(f"TC-{k}-1", below, f"TC-{k}", "todo", [])
            item(f"TC-{k}-1-1", last, f"TC-{k}-1", "todo", [])
    for k in range(1, 4):
        item(f"T-9{k}", f"測り方を決める {k}", "T", "done", done(3, "検索04"), evidence=True)

    # a branch with items only
    item("C", "画面", "S3", "todo", [], purpose="探す人が迷わない。")
    for k in range(1, many + 1):
        after = f'["[[C-{k - 1:02d}]]"]' if k % 4 == 2 else "[]"
        item(f"C-{k:02d}", WORK[(k + 9) % len(WORK)], "C", "todo", [], after=after, following="画面の案を 2 つ描く" if k % 3 == 1 else "")

    # a branch with 9 items: the 1st, the 4th and the 7th are high boxes
    if even:
        item("E", "結果の並べ方", "S3", "todo", [], purpose="上に出す文書を決める。")
        for k in range(1, 10):
            item(f"E-{k:02d}", WORK[(k + 4) % len(WORK)], "E", "todo", [])
            if k % 3 == 1:
                for below in range(1, 6):
                    item(f"E-{k:02d}-{below}", WORK[(k + below + 9) % len(WORK)], f"E-{k:02d}", "todo", [])
    return count["items"], count["sessions"]


if __name__ == "__main__":
    made = make(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 16, "even" in sys.argv[3:], "early" in sys.argv[3:])
    print(f"items: {made[0]}, sessions: {made[1]}")
