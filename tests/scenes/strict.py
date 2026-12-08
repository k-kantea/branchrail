"""Stricter: a message is invalid when the limit text is anywhere in it, or a request has no tokens."""
import sys
import judge

bad = 0
for run in sorted(judge.RUNS.iterdir()):
    marks = []
    for path in sorted(run.glob("m*.jsonl")) + sorted(run.glob("*/m*.jsonl")):
        zero = limit = 0
        seen = set()
        for event in judge.events(path):
            if event.get("type") == "assistant":
                m = event["message"]
                if m["id"] not in seen:
                    seen.add(m["id"])
                    u = m.get("usage", {})
                    if u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0) == 0:
                        zero += 1
                for block in m["content"]:
                    if block["type"] == "text" and "hit your" in block["text"] and "limit" in block["text"]:
                        limit += 1
            elif event.get("type") == "result" and "hit your" in (event.get("result") or ""):
                limit += 1
        label = path.stem if path.parent == run else f"{path.parent.name}/{path.stem}"
        marks.append(f"{label}:{'ok' if not (zero or limit) else f'LIMIT(zero {zero}, text {limit})'}")
    if any(not m.endswith(":ok") for m in marks):
        bad += 1
        print("×", run.name, " ".join(m for m in marks if not m.endswith(":ok")))
    else:
        print("○", run.name, len(marks), "メッセージ")
print("無効:", bad)
