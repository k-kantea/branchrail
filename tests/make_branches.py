"""Write the records of a made-up project with many branches, to see what the diagram shows as branches grow.

    python tests/make_branches.py <folder> <branches>

Under the step of building there are <branches> branches, each with 4 branches inside, each of those with 8 items
and 1 session. 10 branches are 374 items and 41 sessions, 30 are 1,114 and 121, 90 are 3,334 and 361.
The statuses come from a fixed seed: the same numbers give the same records.
`around` adds 2 sessions that belong to the step itself: one before the branches, which wrote the first 2 of
them, and one after all of them, which updated the same 2. The branches then fork from the first and join at the second.
After it, `branchrail build --root <folder> --at 2026-11-25T09:00+09:00` makes the diagram.
"""
from __future__ import annotations

import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

JST = timezone(timedelta(hours=9))
START = datetime(2026, 11, 9, 9, 0, tzinfo=JST)
AT = "2026-11-25T09:00+09:00"          # a time after every record that `make` writes for up to 90 branches


def stamp(time: datetime) -> str:
    return time.strftime("%Y-%m-%dT%H:%M+09:00")


def make(root: Path, branches: int, inside: int = 4, leaves: int = 8, around: bool = False) -> tuple[int, int]:
    """Write the records under `root`. Returns how many items and sessions there are."""
    rng = random.Random(7)
    folder = root / "branchrail"
    for part in ("items", "sessions"):
        (folder / part).mkdir(parents=True, exist_ok=True)
    (root / "docs").mkdir(exist_ok=True)
    (root / "docs" / "bench.md").write_text("# 測った値\n\n- 応答 0.4 秒\n", encoding="utf-8", newline="\n")
    (folder / "config.toml").write_text('lang = "ja"\nstall_days = 3\n', encoding="utf-8", newline="\n")
    (folder / "goal.md").write_text("# 目的\n\n枝が増えたときの見え方を確かめる。\n\n## 完了の条件\n\n## やらないこと\n",
                                    encoding="utf-8", newline="\n")
    count = {"items": 0, "sessions": 0}

    def item(item_id: str, title: str, parent: str, status: str, history: list, step: str = "", after: str = "[]",
             purpose: str = "", evidence: bool = False, pick: bool = False, following: str = "") -> None:
        lines = ["---", f"id: {item_id}", f"title: {title}", f'parent: "[[{parent}]]"' if parent else "parent:",
                 f"status: {status}"]
        if step:
            lines.append(f"step: {step}")
        if pick:
            lines.append("pick: one")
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
    before, after = START + timedelta(hours=2, minutes=30), START + timedelta(hours=14 + branches * inside)
    if around:
        session("a0", "枝を分ける", before, before + timedelta(minutes=20), "枝を進める")
        session("z9", "枝をまとめる", after, after + timedelta(hours=1), "次へ進む")
    number = 0
    for b in range(branches):
        branch, first = f"K{b + 1:02d}x", None
        for s in range(1, inside + 1):
            number += 1
            session_id, started = f"w{number:03d}", START + timedelta(hours=3 + number)
            running = rng.random() < 0.35
            session(session_id, f"{branch}{s} の作業", started, None if running else started + timedelta(hours=5),
                    f"{branch}{s} の続き")
            if first is None:
                first = (started, session_id)
            pick = rng.random() < 0.25
            if pick and rng.random() < 0.4:
                status = "ask"
            else:
                status = "doing" if running else rng.choice(["done", "doing", "todo"])
            history = [(started + timedelta(minutes=1), session_id, "doing", "")]
            if status == "ask":
                history.append((started + timedelta(minutes=30), session_id, "ask",
                                f"{branch}{s} はどの案にするか | 推奨は 1 つ目。0.4 秒で返る"))
            if status == "done":
                history.append((started + timedelta(minutes=200), session_id, "done", ""))
            if status == "todo":
                history = []
            item(f"{branch}{s}", f"{branch} の {s} 番目の枝", branch, status, history, purpose=f"{branch}{s} を動く形にする。",
                 pick=pick, evidence=status == "done")
            for leaf in range(1, leaves + 1):
                if status == "done":
                    leaf_status = rng.choice(["done", "done", "dropped"])
                elif status == "todo":
                    leaf_status = "todo"
                else:
                    leaf_status = rng.choice(["done", "doing", "todo", "todo", "dropped", "hold"])
                leaf_history = []
                if leaf_status != "todo":
                    leaf_history.append((started + timedelta(minutes=2 + leaf), session_id, "doing", ""))
                    memo = {"done": "", "dropped": "遅かった", "hold": "後に回す"}
                    if leaf_status in memo:
                        leaf_history.append((started + timedelta(minutes=60 + leaf), session_id, leaf_status, memo[leaf_status]))
                item(f"{branch}{s}-{leaf}", f"{branch}{s} の {leaf} つ目の作業をする", f"{branch}{s}", leaf_status, leaf_history,
                     evidence=leaf_status == "done", following="続きを作る" if leaf_status == "doing" else "")
        history = [(first[0] + timedelta(minutes=1), first[1], "doing", "")]
        if around and b < 2:
            history = [(before + timedelta(minutes=5), "a0", "todo", ""), *history, (after + timedelta(minutes=5), "z9", "doing", "")]
        item(branch, f"枝 {branch}", "S3", "doing", history, purpose=f"{branch} を作る。")
    return count["items"], count["sessions"]


if __name__ == "__main__":
    made = make(Path(sys.argv[1]), int(sys.argv[2]))
    print(f"items: {made[0]}, sessions: {made[1]}")
