"""Run 1 conversation with messages from a JSON file.

    python run_custom.py <name> <model> <on|off> <messages.json> [--plugin-dir <folder>] [--allow <rule>]

on / off: the installed plugin. --plugin-dir loads another copy of the plugin for this run only,
and the `branchrail` command of the conversation is the one of that copy.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import run_scenes as rs


def main() -> int:
    args = sys.argv[1:]
    name, model, installed, source = args[:4]
    extra, plugin_dir = [], None
    if "--plugin-dir" in args:
        plugin_dir = args[args.index("--plugin-dir") + 1]
        extra += ["--plugin-dir", plugin_dir]
    if "--allow" in args:
        extra += ["--allowedTools", args[args.index("--allow") + 1]]
    messages = json.loads(Path(source).read_text(encoding="utf-8"))
    run = rs.RUNS / name
    if run.exists():
        raise SystemExit(f"{run} is there already")
    run.mkdir(parents=True)
    project = rs.build(run, plugin_on=installed == "on")
    rs.snapshot(project, run / "state0")
    claude = rs.CLAUDE
    rs.CLAUDE = claude          # the command line is made in converse(); the extra arguments go in through EXTRA
    rs.EXTRA = extra
    rs.converse(project, model, messages, rs.clean_env(False, plugin_dir), run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
