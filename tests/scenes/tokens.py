"""How many tokens each part adds, from the input size of every request in the first message.

    python tokens.py <run name> ...

Prints, for each request of m1: the input size, the growth from the request before, and what the model did.
"""
from __future__ import annotations

import sys

import judge


def main() -> int:
    for name in sys.argv[1:]:
        run = judge.RUNS / name
        print(f"== {name}")
        seen, before = set(), None
        pending = []
        for event in judge.events(run / "m1.jsonl"):
            if event.get("type") != "assistant":
                continue
            message = event["message"]
            if message["id"] not in seen:
                seen.add(message["id"])
                u = message.get("usage", {})
                total = u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0)
                grow = "" if before is None else f"（+{total - before}）"
                print(f"  入力 {total}{grow} 出力 {u.get('output_tokens', 0)}")
                before = total
            for block in message["content"]:
                if block["type"] == "tool_use":
                    given = block["input"]
                    print(f"      → {block['name']}: {(given.get('command') or given.get('file_path') or given.get('skill') or str(given))[:110]}")
                elif block["type"] == "text":
                    print(f"      → 答え {len(block['text'])} 字")
    return 0


if __name__ == "__main__":
    sys.exit(main())
