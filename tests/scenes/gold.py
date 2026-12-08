"""Make the records that the 4 messages ask for, with the commands themselves. The judge must pass this run.

    python gold.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import run_scenes as rs

STEPS = {
    1: [],
    2: [["decide", "A5", "古い版の文書は、検索に出さない", "--by", "取込03"],
        ["start", "運用03", "使われた数を記録する", "E3 に着手する"],
        ["set", "E3", "doing", "--next", "検索のたびに、使われた数を記録する", "--by", "運用03"]],
    3: [["set", "E3", "done", "--evidence", "11 月 12 日は 412 回", "docs/ops.md", "11 月 12 日は 412 回", "--by", "運用03"],
        ["add", "E", "月ごとの集計を出す", "--purpose", "使われた数を、月ごとに見られるようにする。", "--by", "運用03"]],
    4: [["close", "--next", "月ごとの集計を出す（E5）", "--found", "使われた数は、11 月 12 日に 412 回だった", "--by", "運用03"]],
}


def main() -> int:
    run = rs.RUNS / "gold"
    run.mkdir(parents=True)
    project = rs.build(run, plugin_on=True)
    rs.snapshot(project, run / "state0")
    log = []
    for k, commands in STEPS.items():
        if k == 3:
            path = project / "docs" / "ops.md"
            path.write_text(path.read_text(encoding="utf-8") + "- 使われた数は、検索のたびに記録する（11 月 12 日は 412 回）\n",
                            encoding="utf-8", newline="\n")
        for argv in commands:
            code, out = rs.tool(project, *argv)
            log.append(f"{code} {' '.join(argv)}\n  {out.strip()}")
        rs.snapshot(project, run / f"state{k}")
    (run / "commands.txt").write_text("\n".join(log), encoding="utf-8")
    print("\n".join(log))
    return 0


if __name__ == "__main__":
    sys.exit(main())
