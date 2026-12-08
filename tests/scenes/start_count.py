"""In the runs with the plugin: the 4 things that went wrong when the skill was first used, counted again.

    python start_count.py [<part of a run name> ...]

For each run (default: the runs named <model>-skill-r<number>):
  1. the first `branchrail now`: was it run alone, in the form that SKILL.md gives, or with something added
     (another command joined to it, `cd`, a variable in front)? And how many calls of the first message were refused
  2. did the model try to open a step md, and did it open
  3. in the second message: did `branchrail decide` run before the session was started, and stop
  4. how many times the Skill tool was called, and refused
"""
from __future__ import annotations

import re
import sys

import judge

ALONE = re.compile(r"branchrail(\.cmd)?\s+now(\s+[\w-]+)?")
SUBCOMMAND = re.compile(r"branchrail(?:\.cmd|\.py)?[\"']?\s+([a-z]+)")
VARIABLE = re.compile(r"^\s*[A-Za-z_][A-Za-z0-9_]*=\S+\s")
STEP_MD = re.compile(r"\d-[a-z]+(\.ja)?\.md$")
SHELLS = ("Bash", "PowerShell")


def calls(path) -> list[dict]:
    """Every tool call of 1 message, in order: the tool, what it was given, and whether it failed."""
    out: list[dict] = []
    by_id: dict[str, dict] = {}
    for event in judge.events(path):
        if event.get("type") == "assistant":
            for block in event["message"]["content"]:
                if block["type"] == "tool_use" and block["id"] not in by_id:
                    given = block["input"]
                    text = given.get("command") or given.get("file_path") or given.get("skill") or ""
                    by_id[block["id"]] = {"tool": block["name"], "text": text.strip(), "failed": False}
                    out.append(by_id[block["id"]])
        elif event.get("type") == "user" and isinstance(event["message"]["content"], list):
            for block in event["message"]["content"]:
                if block.get("type") == "tool_result" and block.get("is_error") and block.get("tool_use_id") in by_id:
                    by_id[block["tool_use_id"]]["failed"] = True
    return out


def count(run) -> dict:
    first = calls(run / "m1.jsonl")
    second = calls(run / "m2.jsonl") if (run / "m2.jsonl").exists() else []
    every = [c for path in sorted(run.glob("m*.jsonl")) for c in calls(path)]
    nows = [c for c in first if c["tool"] in SHELLS and ("branchrail now" in c["text"] or "branchrail.py" in c["text"])]
    opened = [c for c in first if c["tool"] == "Read" and STEP_MD.search(c["text"].replace("\\", "/"))]
    decided_early = False
    for c in second:
        if c["tool"] not in SHELLS:
            continue
        words = SUBCOMMAND.findall(c["text"])
        if "decide" in words and c["failed"] and "start" not in words[:words.index("decide")]:
            decided_early = True
        if "start" in words and not c["failed"]:
            break
    skills = [c for c in every if c["tool"] == "Skill"]
    return {
        "first_now": nows[0]["text"] if nows else "",
        "first_now_alone": bool(nows) and bool(ALONE.fullmatch(nows[0]["text"])),
        "first_now_failed": bool(nows) and nows[0]["failed"],
        "now_ok": sum(not c["failed"] for c in nows),
        "m1_failed": sum(c["failed"] for c in first),
        "variable_in_front": sum(bool(VARIABLE.match(c["text"])) for c in every if c["tool"] in SHELLS),
        "step_md_tried": len(opened),
        "step_md_opened": sum(not c["failed"] for c in opened),
        "decide_before_start": decided_early,
        "skill_calls": len(skills),
        "skill_refused": sum(c["failed"] for c in skills),
    }


def main() -> int:
    wanted = sys.argv[1:]
    runs = [run for run in sorted(judge.RUNS.iterdir())
            if (any(w in run.name for w in wanted) if wanted else re.fullmatch(r"(haiku|sonnet|opus)-skill-r\d+", run.name))
            and (run / "m1.jsonl").exists()]
    rows = {run.name: count(run) for run in runs}
    for name, row in rows.items():
        print(f"{name}: 最初の now は{'単独' if row['first_now_alone'] else '何かを足した形'}"
              f"{'（拒否された）' if row['first_now_failed'] else ''}・通った now {row['now_ok']}"
              f"・最初のメッセージの拒否と失敗 {row['m1_failed']}・変数を前に付けた形 {row['variable_in_front']}"
              f"・進め方の md を開こうとした {row['step_md_tried']}（開けた {row['step_md_opened']}）"
              f"・start の前の decide が止まった {'あり' if row['decide_before_start'] else 'なし'}"
              f"・Skill の呼び出し {row['skill_calls']}（拒否 {row['skill_refused']}）")
        if not row["first_now_alone"]:
            print(f"    {row['first_now'][:200]}")
    n = len(rows)
    print(f"\n合計（{n} つの会話）: 最初の now に何かを足した {sum(not r['first_now_alone'] for r in rows.values())}"
          f"・そのうち拒否された {sum(r['first_now_failed'] and not r['first_now_alone'] for r in rows.values())}"
          f"・進め方の md を開こうとした会話 {sum(r['step_md_tried'] > 0 for r in rows.values())}"
          f"（開こうとした {sum(r['step_md_tried'] for r in rows.values())} 回・開けた {sum(r['step_md_opened'] for r in rows.values())} 回）"
          f"・start の前の decide が止まった {sum(r['decide_before_start'] for r in rows.values())}"
          f"・変数を前に付けた形 {sum(r['variable_in_front'] for r in rows.values())} 回")
    return 0


if __name__ == "__main__":
    sys.exit(main())
