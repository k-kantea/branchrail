"""The tokens that the plugin adds to every session: the same folder, the plugin on, off, on again."""
import json
import sys
import run_scenes as rs
import token_parts as tp

model = sys.argv[1]
base = rs.RUNS / f"onoff-{model}"
base.mkdir(parents=True)
project = rs.build(base, plugin_on=True)
sizes = []
for k, on in enumerate([True, False, True, False]):
    (project / ".claude" / "settings.local.json").write_text(json.dumps({"enabledPlugins": {"branchrail@branchrail": on}}), encoding="utf-8")
    run = base / f"{k}-{'on' if on else 'off'}"
    run.mkdir()
    rs.converse(project, model, [rs.TRIVIAL], rs.clean_env(False), run)
    sizes.append((on, tp.first_input(run)))
print(model, sizes)
