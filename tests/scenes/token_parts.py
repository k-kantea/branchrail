"""Tokens of SKILL.md, of the output of `now` and of the step md: the input size with the text minus without it.

    python token_parts.py <model>

1 project, the plugin off. Every run is 1 message: a fixed sentence, then the text. Nothing else changes.
"""
from __future__ import annotations

import sys

import judge
import run_scenes as rs

SKILL = rs.REPO / "plugins" / "branchrail" / "skills" / "branchrail"


def body(path) -> str:
    text = path.read_text(encoding="utf-8")
    return text.split("---", 2)[2].strip() if text.startswith("---") else text.strip()


def first_input(run) -> int:
    for event in judge.events(run / "m1.jsonl"):
        if event.get("type") == "assistant":
            u = event["message"].get("usage", {})
            return u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0)
    return -1


def main() -> int:
    model = sys.argv[1]
    base = rs.RUNS / f"parts2-{model}"
    base.mkdir(parents=True)
    project = rs.build(base, plugin_on=False)
    _, now = rs.tool(project, "now")
    parts = {
        "none": "",
        "none2": "",                                   # the same again: how much the count moves by itself
        "skill_en": body(SKILL / "SKILL.md"),
        "skill_ja": body(SKILL / "SKILL.ja.md"),
        "now_demo": now.strip(),
        "step3_ja": (SKILL / "steps" / "3-build.ja.md").read_text(encoding="utf-8").strip(),
        "step3_en": (SKILL / "steps" / "3-build.md").read_text(encoding="utf-8").strip(),
    }
    sizes = {}
    for name, text in parts.items():
        run = base / name
        run.mkdir()
        message = rs.TRIVIAL + ("\n\n" + text if text else "")
        rs.converse(project, model, [message], rs.clean_env(False), run)
        sizes[name] = first_input(run)
    if min(sizes.values()) <= 0:
        print(f"{model}: NOT MEASURED, a run has no tokens: {sizes}")
        return 1
    zero = sizes["none"]
    print(f"{model}: none {zero}・none2 {sizes['none2']}")
    for name, text in parts.items():
        if text:
            chars = len("".join(text.split()))
            print(f"{model}: {name} {len(text)} 字（空白を除いて {chars}）→ {sizes[name] - zero} トークン（1 字 {(sizes[name] - zero) / max(len(text), 1):.2f}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
