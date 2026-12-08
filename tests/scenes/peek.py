"""Print what happened in 1 message: what was loaded, every tool call, the tokens of every request, the answer."""
from __future__ import annotations

import json
import sys
from pathlib import Path


def events(path: Path) -> list[dict]:
    out = []
    for raw in path.read_bytes().splitlines():
        try:
            out.append(json.loads(raw))
        except ValueError:
            pass
    return out


def short(value, n: int = 200) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    text = text.replace("\n", "⏎")
    return text if len(text) <= n else text[:n] + f"…（{len(text)} 字）"


def main() -> int:
    path = Path(sys.argv[1])
    full = "--full" in sys.argv
    seen = set()
    for event in events(path):
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            print("model:", event.get("model"), "| permissionMode:", event.get("permissionMode"))
            print("plugins:", short(event.get("plugins"), 600))
            print("skills:", short([s for s in event.get("skills", []) if "branchrail" in str(s)], 300),
                  f"（全部で {len(event.get('skills', []))}）")
            print("slash_commands with branchrail:", [c for c in event.get("slash_commands", []) if "branchrail" in str(c)])
        elif kind == "system":
            print("system:", event.get("subtype"), short({k: v for k, v in event.items() if k not in ("type", "subtype", "uuid", "session_id")}, 300))
        elif kind == "assistant":
            message = event["message"]
            if message["id"] not in seen:
                seen.add(message["id"])
                u = message.get("usage", {})
                total = u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0)
                print(f"-- request: in {total}（new {u.get('input_tokens', 0)}・write {u.get('cache_creation_input_tokens', 0)}・read {u.get('cache_read_input_tokens', 0)}）")
            for block in message["content"]:
                if block["type"] == "text":
                    print("   text:", block["text"] if full else short(block["text"], 300))
                elif block["type"] == "tool_use":
                    print("   TOOL:", block["name"], short(block["input"], 400))
                elif block["type"] == "thinking":
                    print("   thinking:", short(block.get("thinking", ""), 120))
        elif kind == "user":
            content = event["message"]["content"]
            if isinstance(content, str):
                print("   user:", short(content, 300))
                continue
            for block in content:
                if block["type"] == "tool_result":
                    body = block.get("content")
                    if isinstance(body, list):
                        body = " ".join(b.get("text", "") for b in body if isinstance(b, dict))
                    print(f"   result{'（error）' if block.get('is_error') else ''}:", body if full else short(body or "", 300))
                elif block["type"] == "text":
                    print("   user-text:", block["text"] if full else short(block["text"], 300))
        elif kind == "result":
            u = event.get("usage", {})
            print("== result:", event.get("subtype"), "| turns", event.get("num_turns"), "| ms", event.get("duration_ms"),
                  "| cost", event.get("total_cost_usd"))
            print("   usage:", {k: v for k, v in u.items() if isinstance(v, int)})
            print("   models:", {k: {a: b for a, b in v.items() if isinstance(b, (int, float))} for k, v in event.get("modelUsage", {}).items()})
            print("   denials:", short(event.get("permission_denials"), 600))
            print("   answer:", event.get("result") if full else short(event.get("result") or "", 600))
    return 0


if __name__ == "__main__":
    sys.exit(main())
