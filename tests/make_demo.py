"""Write the item and session files of the demo project again, from the list of commands.

    python tests/make_demo.py

Run it after you change tests/demo_commands.py. The commands run in a new
repository in a temporary folder. What they write replaces the files in
examples/demo/branchrail/items and examples/demo/branchrail/sessions.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_commands  # noqa: E402


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="branchrail-demo-")).resolve()
    try:
        made, results, _ = test_commands.build_demo(tmp)
        failed = [(argv, err) for argv, code, _, err in results if code]
        for argv, err in failed:
            print(f"did not work: {argv}\n  {err.strip()}", file=sys.stderr)
        if failed:
            return 1
        for part in ("items", "sessions"):
            target = test_commands.DEMO_SOURCE / "branchrail" / part
            for old in target.glob("*.md"):
                old.unlink()
            for new in sorted((made / "branchrail" / part).glob("*.md")):
                shutil.copyfile(new, target / new.name)
            print(f"{part}: {len(list(target.glob('*.md')))} files")
    finally:
        test_commands.remove_tree(tmp)
    return 0


if __name__ == "__main__":
    sys.exit(main())
