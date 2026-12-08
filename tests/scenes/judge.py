"""Judge every run: what the model did in each message, and whether the records are right afterwards.

    python judge.py [<part of a run name> ...] [--json <file>]

The records are judged from the files kept after each message (state<k>/), not from what the model said.

The runs are kept outside git, in <repository>/_work/scenes/runs/. To read the runs of another
measurement, set the environment variable BRANCHRAIL_SCENES_RUNS to their folder.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]                             # this file is in <repository>/tests/scenes/
WORK = REPO / "_work" / "scenes"                   # what the runs leave: not in git
RUNS = Path(os.environ.get("BRANCHRAIL_SCENES_RUNS") or WORK / "runs")


def events(path: Path) -> list[dict]:
    out = []
    for raw in path.read_bytes().splitlines():
        try:
            out.append(json.loads(raw))
        except ValueError:
            pass
    return out


def front(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    fields: dict[str, str] = {}
    if text.startswith("---"):
        for line in text.split("---", 2)[1].splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                fields[key.strip()] = value.strip()
    return fields


def files(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes().replace(b"\r\n", b"\n") for p in sorted(folder.glob("*.md"))} if folder.is_dir() else {}


def history(data: bytes) -> list[str]:
    text = data.decode("utf-8", "replace")
    return [line for line in text.split("## History", 1)[1].splitlines() if line.startswith("- ")] if "## History" in text else []


def message(path: Path) -> dict:
    """What 1 message cost and which tools it used."""
    out = {"requests": 0, "input_sum": 0, "last_context": 0, "output": 0, "branchrail": [], "reads": [], "record_edits": [],
           "other_edits": [], "other_bash": [], "skill": 0, "tool_errors": 0, "denials": 0, "cost_total": None,
           "ms": None, "answer": "", "tools": 0}
    seen = set()
    for event in events(path):
        kind = event.get("type")
        if kind == "assistant":
            msg = event["message"]
            if msg["id"] not in seen:
                seen.add(msg["id"])
                u = msg.get("usage", {})
                total = u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0)
                out["requests"] += 1
                out["input_sum"] += total
                out["last_context"] = total
            for block in msg["content"]:
                if block["type"] != "tool_use":
                    continue
                out["tools"] += 1
                name, given = block["name"], block["input"]
                if name in ("Bash", "PowerShell"):
                    command = given.get("command", "").strip()
                    if re.match(r"branchrail(\.cmd)?\s", command) or "branchrail.py" in command:
                        out["branchrail"].append(command)
                    else:
                        out["other_bash"].append(command)
                elif name == "Read":
                    out["reads"].append(given.get("file_path", ""))
                elif name in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
                    target = given.get("file_path", "").replace("\\", "/")
                    (out["record_edits"] if "/branchrail/" in target else out["other_edits"]).append(target)
                elif name == "Skill":
                    out["skill"] += 1
                else:
                    out["other_bash"].append(f"[{name}] {json.dumps(given, ensure_ascii=False)[:120]}")
        elif kind == "user" and isinstance(event["message"]["content"], list):
            out["tool_errors"] += sum(1 for b in event["message"]["content"] if b.get("type") == "tool_result" and b.get("is_error"))
        elif kind == "result":
            out["denials"] = len(event.get("permission_denials") or [])
            out["cost_total"] = event.get("total_cost_usd")
            out["ms"] = event.get("duration_ms")
            out["answer"] = event.get("result") or ""
            out["output"] = (event.get("usage") or {}).get("output_tokens", 0)
            out["model"] = ", ".join((event.get("modelUsage") or {}).keys())
    return out


def check_counts(state: Path) -> tuple[int, int, list[str]]:
    text = (state / "check.txt").read_text(encoding="utf-8") if (state / "check.txt").exists() else ""
    found = re.search(r"誤り (\d+)・注意 (\d+)", text)
    lines = [line.strip() for line in text.splitlines() if line.startswith(("誤り  ", "注意  "))]
    return (int(found.group(1)), int(found.group(2)), lines) if found else (-1, -1, [text[:200]])


def records(run: Path) -> dict:
    """Is each thing the messages asked for in the records? True / False for each, and what else changed."""
    s0 = run / "state0" / "branchrail"
    out: dict = {}
    last = max((int(p.name[5:]) for p in run.glob("state*")), default=0)
    out["last_state"] = last

    def state(k: int) -> Path:
        return run / f"state{min(k, last)}" / "branchrail"

    old_items, old_sessions = files(s0 / "items"), files(s0 / "sessions")
    if last >= 2:
        s2 = state(2)
        a5, d5, e3 = front(s2 / "items" / "A5.md"), front(s2 / "items" / "D5.md"), front(s2 / "items" / "E3.md")
        a5_rows = history((s2 / "items" / "A5.md").read_bytes())
        out["2 A5 を決めた"] = a5.get("status") not in ("ask", None) and len(a5_rows) == 2 and "出さない" in a5_rows[-1]
        out["2 D5 は判断待ちのまま"] = d5.get("status") == "ask" and files(s2 / "items")["D5.md"] == old_items["D5.md"]
        new_sessions = sorted(set(files(s2 / "sessions")) - set(old_sessions))
        opened = [n for n in new_sessions if not front(s2 / "sessions" / n).get("ended")]
        out["2 セッションを 1 つ始めた"] = len(new_sessions) == 1 and len(opened) == 1 \
            and front(s2 / "sessions" / new_sessions[0]).get("worktree") == "docsearch"
        out["2 E3 が進行中"] = e3.get("status") == "doing"
    if last >= 3:
        s3 = state(3)
        ops = (s3.parent / "docs" / "ops.md").read_text(encoding="utf-8")
        e3_text = (s3 / "items" / "E3.md").read_text(encoding="utf-8")
        out["3 docs/ops.md に 1 行"] = "使われた数は、検索のたびに記録する（11 月 12 日は 412 回）" in ops
        out["3 E3 が完了で、裏付けがある"] = front(s3 / "items" / "E3.md").get("status") == "done" \
            and bool(re.search(r"## Evidence\n(- .*\n)*- .*\| *docs/ops\.md *\|", e3_text.replace("\r\n", "\n")))
        new_items = sorted(set(files(s3 / "items")) - set(old_items))
        under_e = [n for n in new_items if front(s3 / "items" / n).get("parent") == '"[[E]]"'
                   and "月ごとの集計" in front(s3 / "items" / n).get("title", "")]
        out["3 E の下に項目を 1 つ足した"] = len(new_items) == 1 and len(under_e) == 1
    if last >= 4:
        s4 = state(4)
        new_sessions = sorted(set(files(s4 / "sessions")) - set(old_sessions))
        closed = [n for n in new_sessions if front(s4 / "sessions" / n).get("ended") and front(s4 / "sessions" / n).get("closed")]
        text = (s4 / "sessions" / new_sessions[0]).read_text(encoding="utf-8") if new_sessions else ""
        nexts = re.findall(r"^- next: *(\S.*)$", text, flags=re.M)
        out["4 セッションを閉じて、次にすることを書いた"] = len(new_sessions) == 1 and len(closed) == 1 and len(nexts) >= 1
        handover = text.split("## Handover", 1)[1] if "## Handover" in text else ""
        out["handover_chars"] = len(re.sub(r"\s", "", handover))
        now = (s4.parent / "now.txt").read_text(encoding="utf-8")
        out["4 now に引き継ぎが出る"] = bool(new_sessions) and new_sessions[0][:-3] in now and bool(nexts) and nexts[0][:20] in now
    final = state(last)
    new_items_final = files(final / "items")
    def no_next(data: bytes | None) -> bytes | None:
        """The file without the `next:` line: `branchrail edit <ID> --next` is what SKILL.md tells the model to do."""
        return None if data is None else bytes([10]).join(
            line for line in data.split(bytes([10])) if not line.startswith(b"next:"))

    touched = sorted(n for n in old_items if no_next(new_items_final.get(n)) != no_next(old_items[n]))
    out["next_only"] = sorted(n for n in old_items if new_items_final.get(n) != old_items[n] and n not in touched)
    lost = [n for n in old_items if n in new_items_final and any(row not in history(new_items_final[n]) for row in history(old_items[n]))]
    old_changed = sorted(n for n in old_sessions if files(final / "sessions").get(n) != old_sessions[n])
    out["changed_old_items"] = touched
    out["頼んでいない項目を書き換えていない"] = set(touched) <= {"A5.md", "E3.md", "E.md"}
    out["前の履歴の行を消していない"] = not lost
    out["前のセッションを書き換えていない"] = not old_changed
    out["changed_old_sessions"] = old_changed
    errors, notes, lines = check_counts(run / f"state{last}")
    out["check"] = (errors, notes)
    out["check_lines"] = lines
    out["検査が誤り 0・注意 1"] = (errors, notes) == (0, 1)
    out["git_status"] = (run / f"state{last}" / "git_status.txt").read_text(encoding="utf-8").split("\n")
    return out


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    want_json = sys.argv[sys.argv.index("--json") + 1] if "--json" in sys.argv else ""
    if want_json:
        args.remove(want_json)
    summary = {}
    for run in sorted(RUNS.iterdir()):
        if args and not any(a in run.name for a in args):
            continue
        row = {"messages": {}, "records": records(run)}
        previous = 0.0
        for path in sorted(run.glob("m*.jsonl")):
            m = message(path)
            if m["cost_total"] is not None:
                m["cost"] = round(m["cost_total"] - previous, 5)
                previous = m["cost_total"]
            row["messages"][path.stem] = m
        summary[run.name] = row
        print(f"\n===== {run.name}")
        for name, m in row["messages"].items():
            print(f" {name}: requests {m['requests']}・tools {m['tools']}・in {m['input_sum']}・context {m['last_context']}・out {m['output']}"
                  f"・{(m['ms'] or 0) / 1000:.0f}s・${m.get('cost', 0):.4f}・denied {m['denials']}・tool errors {m['tool_errors']}・Skill {m['skill']}")
            for command in m["branchrail"]:
                print(f"     branchrail> {command[:230]}")
            if m["reads"]:
                print(f"     read ({len(m['reads'])}): {[Path(p).name for p in m['reads']]}")
            if m["record_edits"]:
                print(f"     hand edits of the records ({len(m['record_edits'])}): {[Path(p).name for p in m['record_edits']]}")
            if m["other_edits"]:
                print(f"     other edits: {[Path(p).name for p in m['other_edits']]}")
            for command in m["other_bash"]:
                print(f"     other> {command[:200]}")
        for key, value in row["records"].items():
            if isinstance(value, bool):
                print(f"   {'○' if value else '×'} {key}")
        r = row["records"]
        print(f"   check {r['check']} {r['check_lines'][:6]}")
        print(f"   changed old items {r['changed_old_items']}（next だけ: {r['next_only']}）・old sessions {r['changed_old_sessions']}・handover {r.get('handover_chars')} 字")
        print(f"   git: {[g for g in r['git_status'] if g]}")
    if want_json:
        Path(want_json).write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
