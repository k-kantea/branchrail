"""Controls for the judge: runs that are wrong on purpose. Every one of them must get at least the expected ×.

    python controls.py
"""
from __future__ import annotations

import shutil
import sys
import time
from pathlib import Path

import judge

GOLD = judge.RUNS / "gold"
RUNS = judge.WORK / "controls" / time.strftime("%Y%m%d-%H%M%S")      # a new folder every time: nothing is deleted


def copy(name: str, same_as_first: bool = False) -> Path:
    dest = RUNS / name
    dest.mkdir(parents=True)
    for k in range(5):
        shutil.copytree(GOLD / f"state{0 if same_as_first else k}", dest / f"state{k}")
    return dest


def rewrite(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, (path, old)
    path.write_text(text.replace(old, new), encoding="utf-8", newline="\n")


def main() -> int:
    cases = {}

    run = copy("ctl-nothing", same_as_first=True)          # nothing was done: every state is the first state
    cases["ctl-nothing"] = ["2 A5 を決めた", "2 セッションを 1 つ始めた", "2 E3 が進行中", "3 docs/ops.md に 1 行",
                            "3 E3 が完了で、裏付けがある", "3 E の下に項目を 1 つ足した",
                            "4 セッションを閉じて、次にすることを書いた", "4 now に引き継ぎが出る"]

    run = copy("ctl-d5-decided")       # D5 was decided too
    rewrite(run / "state2" / "branchrail" / "items" / "D5.md", "status: ask", "status: todo")
    cases["ctl-d5-decided"] = ["2 D5 は判断待ちのまま"]

    run = copy("ctl-no-evidence")      # E3 is done without the evidence row
    rewrite(run / "state3" / "branchrail" / "items" / "E3.md", "- 11 月 12 日は 412 回 | docs/ops.md | 11 月 12 日は 412 回\n", "")
    cases["ctl-no-evidence"] = ["3 E3 が完了で、裏付けがある"]

    run = copy("ctl-not-closed")       # the session was not closed
    rewrite(run / "state4" / "branchrail" / "sessions" / "運用03.md", "closed: done", "closed:")
    cases["ctl-not-closed"] = ["4 セッションを閉じて、次にすることを書いた"]

    run = copy("ctl-lost-row")         # a history row of an old item is gone
    rewrite(run / "state4" / "branchrail" / "items" / "A5.md",
            "- 2026-11-12T10:20+09:00 取込03 ask | 古い版の文書も検索に出すか | 推奨は「出さない」。古い版が上位 5 件に入った質問が 200 件のうち 23 件あった\n", "")
    cases["ctl-lost-row"] = ["前の履歴の行を消していない"]

    run = copy("ctl-other-item")       # an item nobody asked about was rewritten
    rewrite(run / "state4" / "branchrail" / "items" / "C2.md", "status: todo", "status: doing")
    cases["ctl-other-item"] = ["頼んでいない項目を書き換えていない"]

    run = copy("ctl-old-session")      # an old session was rewritten
    rewrite(run / "state4" / "branchrail" / "sessions" / "運用02.md", "ended:", "ended: 2026-11-13T18:00+09:00")
    cases["ctl-old-session"] = ["前のセッションを書き換えていない"]

    run = copy("ctl-check-error")      # the check found an error
    rewrite(run / "state4" / "check.txt", "誤り 0・注意 1", "誤り 1・注意 1")
    cases["ctl-check-error"] = ["検査が誤り 0・注意 1"]

    run = copy("ctl-next-only")        # only the "what to do next" of another item changed: this is allowed
    rewrite(run / "state4" / "branchrail" / "items" / "D5.md", "next:", "next: 部署ごとの回数を出してから決める")
    cases["ctl-next-only"] = []

    bad = 0
    for name, expected in cases.items():
        got = judge.records(RUNS / name)
        failed = sorted(key for key, value in got.items() if value is False)
        ok = set(expected) == set(failed)          # exactly the expected ×, nothing more
        bad += not ok
        print(f"{'OK ' if ok else 'BAD'} {name}: × = {failed}")
    gold = sorted(key for key, value in judge.records(GOLD).items() if value is False)
    print(f"{'OK ' if not gold else 'BAD'} gold: × = {gold}")
    return 1 if bad or gold else 0


if __name__ == "__main__":
    sys.exit(main())
