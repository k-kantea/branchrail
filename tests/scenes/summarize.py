"""One table for all the runs: for each model and arm, what passed and what it cost.

    python summarize.py
"""
from __future__ import annotations

import re
import statistics
import sys

import judge

ARMS = ("skill", "base")
MODELS = ("haiku", "sonnet", "opus")


def runs(model: str, arm: str) -> list:
    return sorted(p for p in judge.RUNS.iterdir() if re.fullmatch(rf"{model}-{arm}-r\d+", p.name))


def med(values: list[float]) -> str:
    values = [v for v in values if v is not None]
    if not values:
        return "-"
    m = statistics.median(values)
    lo, hi = min(values), max(values)
    def f(x: float) -> str:
        return f"{x:,.0f}" if x >= 10 else f"{x:.3f}".rstrip("0").rstrip(".")
    return f(m) if lo == hi else f"{f(m)}（{f(lo)}〜{f(hi)}）"


def main() -> int:
    failed_keys: dict[str, list[str]] = {}
    for model in MODELS:
        for arm in ARMS:
            rows = []
            for run in runs(model, arm):
                rec = judge.records(run)
                msgs = {p.stem: judge.message(p) for p in sorted(run.glob("m*.jsonl"))}
                if len(msgs) < 4 or rec["last_state"] < 4:
                    print(f"（{run.name}: 途中。メッセージ {len(msgs)}）")
                    continue
                costs, previous = {}, 0.0
                for name, m in msgs.items():
                    costs[name] = (m["cost_total"] or previous) - previous
                    previous = m["cost_total"] or previous
                checks = {k: v for k, v in rec.items() if isinstance(v, bool)}
                failed = [k for k, v in checks.items() if not v]
                failed_keys[run.name] = failed
                rows.append({
                    "name": run.name, "passed": len(checks) - len(failed), "of": len(checks), "check": rec["check"],
                    "m1_requests": msgs["m1"]["requests"], "m1_tools": msgs["m1"]["tools"], "m1_in": msgs["m1"]["input_sum"],
                    "m1_reads": len(msgs["m1"]["reads"]), "m1_s": (msgs["m1"]["ms"] or 0) / 1000, "m1_cost": costs["m1"],
                    "m1_denied": msgs["m1"]["denials"], "m1_context": msgs["m1"]["last_context"],
                    "all_requests": sum(m["requests"] for m in msgs.values()), "all_tools": sum(m["tools"] for m in msgs.values()),
                    "all_in": sum(m["input_sum"] for m in msgs.values()), "all_out": sum(m["output"] for m in msgs.values()),
                    "all_s": sum((m["ms"] or 0) for m in msgs.values()) / 1000, "all_cost": previous,
                    "denied": sum(m["denials"] for m in msgs.values()), "errors": sum(m["tool_errors"] for m in msgs.values()),
                    "hand": sum(len(m["record_edits"]) for m in msgs.values()),
                    "end_context": msgs["m4"]["last_context"], "handover": rec.get("handover_chars"),
                })
            if not rows:
                continue
            print(f"\n## {model}・{arm}（{len(rows)} 回）")
            print("  通った項目:", ", ".join(f"{r['passed']}/{r['of']}" for r in rows), "｜検査（誤り, 注意）:", ", ".join(str(r["check"]) for r in rows))
            print(f"  最初のメッセージ: 要求 {med([r['m1_requests'] for r in rows])}・道具 {med([r['m1_tools'] for r in rows])}"
                  f"・読んだファイル {med([r['m1_reads'] for r in rows])}・入力 {med([r['m1_in'] for r in rows])} トークン"
                  f"・終わりの文脈 {med([r['m1_context'] for r in rows])}・{med([r['m1_s'] for r in rows])} 秒・${med([r['m1_cost'] for r in rows])}"
                  f"・拒否 {med([r['m1_denied'] for r in rows])}")
            print(f"  4 つの合計: 要求 {med([r['all_requests'] for r in rows])}・道具 {med([r['all_tools'] for r in rows])}"
                  f"・入力 {med([r['all_in'] for r in rows])}・出力 {med([r['all_out'] for r in rows])} トークン"
                  f"・終わりの文脈 {med([r['end_context'] for r in rows])}・{med([r['all_s'] for r in rows])} 秒・${med([r['all_cost'] for r in rows])}"
                  f"・拒否 {med([r['denied'] for r in rows])}・道具の失敗 {med([r['errors'] for r in rows])}"
                  f"・記録の手書き {med([r['hand'] for r in rows])}・引き継ぎ {med([r['handover'] for r in rows])} 字")
    print("\n## 通らなかった項目")
    for name, failed in failed_keys.items():
        if failed:
            print(f"  {name}: {failed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
