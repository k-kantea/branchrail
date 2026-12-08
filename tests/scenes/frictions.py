"""In the runs with the plugin: every tool call that was denied or failed, with the reason.

    python frictions.py [<part of a run name> ...]
"""
from __future__ import annotations

import json
import sys

import judge


def main() -> int:
    wanted = sys.argv[1:] or ["-skill-", "-plain-"]
    for run in sorted(judge.RUNS.iterdir()):
        if not any(w in run.name for w in wanted):
            continue
        print(f"\n== {run.name}")
        for path in sorted(run.glob("m*.jsonl")):
            calls: dict[str, tuple[str, str]] = {}
            order = []
            for event in judge.events(path):
                if event.get("type") == "assistant":
                    for block in event["message"]["content"]:
                        if block["type"] == "tool_use":
                            given = block["input"]
                            text = given.get("command") or given.get("file_path") or given.get("skill") or json.dumps(given, ensure_ascii=False)
                            calls[block["id"]] = (block["name"], text.replace("\n", "⏎"))
                            order.append(block["id"])
                elif event.get("type") == "user" and isinstance(event["message"]["content"], list):
                    for block in event["message"]["content"]:
                        if block.get("type") == "tool_result" and block.get("is_error"):
                            body = block.get("content")
                            if isinstance(body, list):
                                body = " ".join(b.get("text", "") for b in body if isinstance(b, dict))
                            name, text = calls.get(block["tool_use_id"], ("?", "?"))
                            print(f"  {path.stem} × [{name}] {text[:170]}")
                            print(f"        → {str(body).replace(chr(10), '⏎')[:230]}")
            first = [calls[i] for i in order[:1]]
            if path.stem == "m1" and first:
                print(f"  m1 の最初の呼び出し: [{first[0][0]}] {first[0][1][:170]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
