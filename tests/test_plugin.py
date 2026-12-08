"""Tests for what makes the repository a plugin: the launchers in plugins/branchrail/bin/ and the files that define the plugin.

    python -m unittest discover tests

Positive controls: a launcher that finds no Python says so and ends with 1; a
launcher gives back the exit code of a command that stops. Negative controls:
through a launcher, `now` and `show` print what the script prints when it is
run directly, and arguments with spaces and signs arrive as they were written.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PLUGIN = REPO / "plugins" / "branchrail"          # the folder that the marketplace points to; only it is copied to a user's PC
SCRIPT = PLUGIN / "skills" / "branchrail" / "scripts" / "branchrail.py"
DEMO_SOURCE = REPO / "examples" / "demo"
DEMO = DEMO_SOURCE             # setUpModule puts a copy of it outside any git repository here
SH = shutil.which("sh")
CMD = shutil.which("cmd") if os.name == "nt" else None
GIT = shutil.which("git")
TRICKY = "名前 (括弧) と & 記号 100% の項目"


def setUpModule() -> None:
    """The launchers run in a copy of the demo outside any git repository.

    In the repository the demo is inside git. In a parallel working place, the output then has a line that
    needs git (where the artifacts are), and a launcher run without git on its PATH would print one line less.
    """
    global DEMO
    folder = Path(tempfile.mkdtemp(prefix="branchrail-demo-")).resolve()
    unittest.addModuleCleanup(remove_tree, folder)
    shutil.copytree(DEMO_SOURCE, folder / "demo", ignore=shutil.ignore_patterns("_*"))
    DEMO = folder / "demo"


def remove_tree(folder: Path) -> None:
    """Remove a folder, also one with read-only folders in it: the copy keeps the marks of the demo's folders."""
    def writable(function, path, _):
        os.chmod(path, stat.S_IWRITE)
        function(path)
    shutil.rmtree(folder, onerror=writable)


def run(argv: list[str], cwd: Path, env: dict[str, str] | None = None) -> tuple[int, str]:
    done = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, stdin=subprocess.DEVNULL)
    return done.returncode, (done.stdout + done.stderr).decode("utf-8", errors="replace").replace("\r\n", "\n")


def direct(*args: str) -> tuple[int, str]:
    return run([sys.executable, str(SCRIPT), *args], DEMO)


class Launchers(unittest.TestCase):
    def launchers(self) -> list[list[str]]:
        found = []
        if SH:
            found.append([SH, str(REPO / "plugins" / "branchrail" / "bin" / "branchrail")])
        if CMD:
            found.append([CMD, "/d", "/c", str(REPO / "plugins" / "branchrail" / "bin" / "branchrail.cmd")])
        if not found:
            self.skipTest("neither sh nor cmd is here")
        return found

    def test_a_launcher_prints_what_the_script_prints(self) -> None:
        for launcher in self.launchers():
            for args in (["now", "B"], ["show", "B6"], ["check"]):
                with self.subTest(launcher=launcher[0], args=args):
                    self.assertEqual(run([*launcher, *args], DEMO), direct(*args))

    def test_a_launcher_gives_back_the_exit_code(self) -> None:
        for launcher in self.launchers():
            with self.subTest(launcher=launcher[0]):
                code, out = run([*launcher, "show", "NOPE"], DEMO)
                self.assertEqual((code, out), direct("show", "NOPE"))
                self.assertEqual(code, 1)
                self.assertEqual(run([*launcher, "no-such-command"], DEMO)[0], 2)

    def test_arguments_arrive_as_they_were_written(self) -> None:
        for number, launcher in enumerate(self.launchers()):
            with self.subTest(launcher=launcher[0]), tempfile.TemporaryDirectory(prefix="branchrail-test-") as tmp:
                root = Path(tmp)
                self.assertEqual(run([*launcher, "init", "--lang", "ja", "--root", str(root)], root)[0], 0)
                code, out = run([*launcher, "add", "S1", TRICKY, "--id", f"S1-{number + 1}",
                                 "--purpose", "空白 と \"引用符\" を含む 目的。", "--root", str(root)], root)
                self.assertEqual(code, 0, out)
                text = (root / "branchrail" / "items" / f"S1-{number + 1}.md").read_text(encoding="utf-8")
                self.assertIn(f"title: {TRICKY}\n", text)
                self.assertIn("空白 と \"引用符\" を含む 目的。\n", text)

    def test_without_python_a_launcher_says_what_is_needed(self) -> None:
        for launcher in self.launchers():
            with self.subTest(launcher=launcher[0]), tempfile.TemporaryDirectory(prefix="branchrail-test-") as tmp:
                env = {**os.environ, "PATH": tmp}            # an empty folder: no python, python3 or py
                if os.name == "nt":
                    env["PATH"] = os.pathsep.join([tmp, str(Path(os.environ["SystemRoot"]) / "System32")])  # `where`
                code, out = run([*launcher, "now"], DEMO, env)
                self.assertEqual(code, 1, out)
                self.assertIn("Branchrail needs Python 3.11 or later", out)
                self.assertEqual(out.count("\n"), 1)

    @unittest.skipUnless(SH, "sh is not here")
    def test_the_sh_launcher_passes_over_an_old_or_false_python(self) -> None:
        """A `python3` that is older than 3.11 (it ends with 86) or is not Python (49, 127) is not the one to use."""
        real = Path(sys.executable).as_posix()
        for code in (86, 49, 127):
            with self.subTest(code=code), tempfile.TemporaryDirectory(prefix="branchrail-test-") as tmp:
                for name, body in (("python3", f"exit {code}"), ("python", f'exec "{real}" "$@"'), ("py", "exit 99")):
                    path = Path(tmp, name)
                    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8", newline="\n")
                    path.chmod(0o755)
                env = {**os.environ, "PATH": os.pathsep.join([tmp, str(Path(SH).parent)]), "OS": ""}
                self.assertEqual(run([SH, str(REPO / "plugins" / "branchrail" / "bin" / "branchrail"), "show", "B6"], DEMO, env), direct("show", "B6"))

    @unittest.skipUnless(SH, "sh is not here")
    def test_the_sh_launcher_does_not_run_a_command_twice(self) -> None:
        """A command that stops (1) or that Python does not accept (2) ends there: the next name is not tried."""
        with tempfile.TemporaryDirectory(prefix="branchrail-test-") as tmp:
            for name in ("python3", "python", "py"):
                path = Path(tmp, name)
                path.write_text(f'#!/bin/sh\necho ran-{name}\nexit 1\n', encoding="utf-8", newline="\n")
                path.chmod(0o755)
            for system, first in (("", "python3"), ("Windows_NT", "python")):
                env = {**os.environ, "PATH": os.pathsep.join([tmp, str(Path(SH).parent)]), "OS": system}
                self.assertEqual(run([SH, str(REPO / "plugins" / "branchrail" / "bin" / "branchrail"), "now"], DEMO, env), (1, f"ran-{first}\n"))


class PluginFiles(unittest.TestCase):
    def read(self, folder: Path, name: str) -> dict:
        return json.loads((folder / ".claude-plugin" / name).read_text(encoding="utf-8"))

    def test_the_plugin_and_its_place_have_the_same_name(self) -> None:
        plugin, place = self.read(PLUGIN, "plugin.json"), self.read(REPO, "marketplace.json")
        self.assertEqual(plugin["name"], "branchrail")
        self.assertRegex(plugin["version"], r"^\d+\.\d+\.\d+$")
        self.assertTrue(plugin["description"])
        self.assertEqual([(p["name"], p["source"]) for p in place["plugins"]], [("branchrail", "./plugins/branchrail")])
        self.assertTrue(place["owner"]["name"])
        self.assertFalse((REPO / ".claude-plugin" / "plugin.json").exists())

    def test_the_plugin_folder_holds_only_what_runs(self) -> None:
        """Claude Code copies the plugin folder to the PC of a user; the tests, the example and the documents stay out.
        The 2 change logs go in, so that the PC of the user has the changes of the version it runs."""
        self.assertEqual(sorted(p.name for p in PLUGIN.iterdir() if p.name != "__pycache__"),
                         [".claude-plugin", "CHANGELOG.ja.md", "CHANGELOG.md", "bin", "skills"])
        self.assertEqual(sorted(p.name for p in (PLUGIN / "skills").iterdir()), ["branchrail"])
        self.assertEqual(sorted(p.name for p in (PLUGIN / "bin").iterdir()), ["branchrail", "branchrail.cmd"])

    def test_the_rules_for_this_repository_are_not_at_the_plugin_root(self) -> None:
        """A CLAUDE.md at the root of a plugin is not loaded, and `claude plugin validate` warns about it."""
        self.assertFalse((PLUGIN / "CLAUDE.md").exists())
        self.assertFalse((REPO / "CLAUDE.md").exists())

    def test_the_readmes_give_the_number_of_the_scripts(self) -> None:
        scripts = PLUGIN / "skills" / "branchrail" / "scripts"
        count = sum(1 for p in scripts.rglob("*.py") if "__pycache__" not in p.parts)
        self.assertEqual(count, 16)
        self.assertIn(f"The scripts of Branchrail ({count} files)", (REPO / "README.md").read_text(encoding="utf-8"))
        self.assertIn(f"Branchrail のスクリプト（{count} ファイル）", (REPO / "README.ja.md").read_text(encoding="utf-8"))

    def test_the_launchers_are_kept_in_the_form_each_shell_needs(self) -> None:
        self.assertNotIn(b"\r", (REPO / "plugins" / "branchrail" / "bin" / "branchrail").read_bytes())
        self.assertTrue((REPO / "plugins" / "branchrail" / "bin" / "branchrail").read_bytes().startswith(b"#!/bin/sh\n"))
        attributes = (REPO / ".gitattributes").read_text(encoding="utf-8").splitlines()
        self.assertIn("*.cmd text eol=crlf", attributes)
        if GIT and (REPO / ".git").exists():
            listed = subprocess.run([GIT, "ls-files", "-s", "plugins/branchrail/bin/branchrail"], cwd=REPO, capture_output=True,
                                    encoding="utf-8").stdout
            self.assertTrue(listed.startswith("100755 "), listed)     # macOS and Linux run it only with this mark


if __name__ == "__main__":
    unittest.main()
