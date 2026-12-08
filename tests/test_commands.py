"""Tests for the commands that write records, the lock, and the backup in git.

    python -m unittest discover tests

Positive controls: a command that must stop does stop, and leaves every file
as it was. Negative controls: the demo project is made again from nothing by
commands alone, and comes out the same, byte for byte.
"""
from __future__ import annotations

import atexit
import contextlib
import errno
import hashlib
import io
import json
import os
import random
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "plugins" / "branchrail" / "skills" / "branchrail" / "scripts"
DEMO_SOURCE = REPO / "examples" / "demo"         # the files in the repository (tests/make_demo.py writes them)


def remove_tree(folder: Path) -> None:
    """Remove a folder, also one with read-only files or folders in it (Windows does not remove those)."""
    def writable(function, path, _):
        os.chmod(path, stat.S_IWRITE)
        function(path)
    shutil.rmtree(folder, onerror=writable)


def _demo_outside_git() -> Path:
    """A copy of the demo outside any git repository, for the tests to read.

    In the repository the demo is inside git: in a parallel working place, its records would be read
    from the first working place, and the places in the output would differ between working places.
    The copy keeps the read-only marks of the folders it copies, so it is removed with remove_tree.
    """
    folder = Path(tempfile.mkdtemp(prefix="branchrail-demo-")).resolve()
    atexit.register(remove_tree, folder)
    shutil.copytree(DEMO_SOURCE, folder / "demo", ignore=shutil.ignore_patterns("_*"))
    return folder / "demo"


DEMO = _demo_outside_git()
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import branchrail  # noqa: E402
from demo_commands import COMMANDS, GOAL, MAIN, MEANING, WORD  # noqa: E402
from test_check import hold, release  # noqa: E402
from branchrail_lib import (backup, checks, commands, diagram, forms, locate, messages, outside, records,  # noqa: E402
                            sources, store)

GIT = shutil.which("git") is not None
T0 = "2026-11-06T09:00+09:00"
REAL_OPEN = diagram.OPEN
OPENED: list[str] = []          # what `build --open` asked the browser to show: no test opens a real browser
NO_RECORDS = {"ja": "記録がありません。記録を置くフォルダと、プロジェクトの目的の 1 文を、ユーザーに確認してから、"
                    "次のコマンドを実行して作成してください: branchrail init --lang <ja か en> --goal \"<目的の 1 文>\"",
              "en": "No records here. Ask the user where to keep the records, and for the goal of the project "
                    "in 1 sentence. Then make them: branchrail init --lang <ja or en> --goal \"<the goal in 1 sentence>\""}


def call(root: Path, *argv: str, talk: str = "", lang: str | None = "ja",
         claude_home: Path | None = None, computer: str = "") -> tuple[int, str, str]:
    """Run 1 command in this process. `talk` is the conversation it comes from.

    `claude_home` makes the command see itself inside Claude Code, with the user settings in that folder.
    Without it the command sees itself outside, also when the tests run inside Claude Code.
    `lang=None` runs the command without `--lang`, on a computer whose terminal is set to `computer`
    (the value of LANG. Empty: the terminal does not say, and the computer itself is asked).
    """
    out, err = io.StringIO(), io.StringIO()
    env = {commands.CONVERSATION_ENV: talk, commands.INSIDE_CLAUDE_ENV: "1",
           commands.CLAUDE_HOME_ENV: str(claude_home), "LC_ALL": "", "LC_MESSAGES": "", "LANG": computer}
    browser = OPENED.append if diagram.OPEN is REAL_OPEN else diagram.OPEN       # a test may have put its own in
    with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
            mock.patch.object(diagram, "OPEN", browser):
        if not talk:
            del os.environ[commands.CONVERSATION_ENV]
        if claude_home is None:
            del os.environ[commands.INSIDE_CLAUDE_ENV], os.environ[commands.CLAUDE_HOME_ENV]
        code = branchrail.main([*argv, "--root", str(root), *(["--lang", lang] if lang else [])])
    return code, out.getvalue(), err.getvalue()


def stop_key(root: Path, *argv: str, talk: str = "") -> str:
    """Why a command stopped, as the key in messages.SAY. Empty when it did not stop."""
    keys = {key: key for key in messages.SAY["ja"]}
    keys["stopped"] = "{reason}"
    with mock.patch.dict(messages.SAY["ja"], keys):
        code, _, err = call(root, *argv, talk=talk)
    return err.splitlines()[0] if code else ""


def snapshot(folder: Path, skip: tuple[str, ...] = ()) -> dict[str, bytes]:
    """Every file under a folder (path -> bytes), without the top-level names in `skip`."""
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*"))
            if p.is_file() and p.relative_to(folder).parts[0] not in skip}


def tree(folder: Path) -> dict[str, tuple]:
    """Every file and folder under `folder`: for a file its bytes and the time it was last written (in ns)."""
    return {p.relative_to(folder).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns) if p.is_file() else ("folder",)
            for p in sorted(folder.rglob("*"))}


def digest(folder: Path, skip: tuple[str, ...] = ()) -> tuple[str, int]:
    files = snapshot(folder, skip)
    hashed = hashlib.sha256(b"\0".join(name.encode() + b"\0" + body for name, body in files.items()))
    return hashed.hexdigest(), len(files)


def errors(root: Path) -> list[str]:
    return [f"{f.path} {f.code}" for f in checks.run(records.load(root)) if f.level == "error"]


def git(folder: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=folder, capture_output=True, encoding="utf-8")
    if done.returncode:
        raise AssertionError(f"git {' '.join(args)}: {done.stderr}")
    return done.stdout.strip()


def made_at(place: Path, when: str = "2026-11-06T08:00+09:00") -> None:
    """Set when git made the working place `place`. While a session that was in progress when a working place was made
    goes on, the check passes over it if no session ran in it. The default is before T0, when the
    sessions of the tests start: the working place is made outside them."""
    line = (place / ".git").read_text(encoding="utf-8").strip()
    stamp = datetime.fromisoformat(when).timestamp()
    os.utime(place / line[len("gitdir:"):].strip() / "commondir", (stamp, stamp))


def new_repo(folder: Path) -> None:
    folder.mkdir(parents=True)
    git(folder, "init", "-q", "-b", "main")
    git(folder, "config", "user.name", "tester")
    git(folder, "config", "user.email", "tester@example.invalid")
    git(folder, "config", "core.autocrlf", "true")      # the hard case for a backup that must give the same bytes back


def deny_writing(test: unittest.TestCase, folder: Path) -> None:
    """Until the end of the test, writing in `folder` fails as in a folder that may only be read: making a folder, making
    a file and opening a file to write there raise PermissionError. The rights of the folder are not changed: on
    Windows, icacls denies SYNCHRONIZE with any right to write, and the folder can then not be read either."""
    folder = folder.resolve()

    def inside(path) -> bool:
        return isinstance(path, (str, os.PathLike)) and Path(path).resolve().is_relative_to(folder)

    def refused(path):
        return PermissionError(errno.EACCES, "Access is denied", str(path))
    real_open, real_os_open, real_mkdir = open, os.open, Path.mkdir

    def guarded_open(file, mode="r", *args, **kwargs):
        if any(c in mode for c in "wax+") and inside(file):
            raise refused(file)
        return real_open(file, mode, *args, **kwargs)

    def guarded_os_open(path, flags, *args, **kwargs):
        if flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT) and inside(path):
            raise refused(path)
        return real_os_open(path, flags, *args, **kwargs)

    def guarded_mkdir(self, *args, **kwargs):
        if inside(self) and not self.is_dir():
            raise refused(self)
        return real_mkdir(self, *args, **kwargs)
    for patcher in (mock.patch.object(store, "open", guarded_open, create=True),
                    mock.patch.object(os, "open", guarded_os_open),
                    mock.patch.object(Path, "mkdir", guarded_mkdir)):
        patcher.start()
        test.addCleanup(patcher.stop)


class Temp(unittest.TestCase):
    USES_GIT = False         # most tests run in a folder without git: then git is not even started

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="branchrail-test-")).resolve()
        self.addCleanup(remove_tree, self.tmp)
        if not self.USES_GIT:
            for module in (locate, backup, sources):
                patcher = mock.patch.object(module, "git", return_value=None)
                patcher.start()
                self.addCleanup(patcher.stop)

    def project(self, name: str = "proj") -> Path:
        """A small project made by commands: the goal, the 4 steps, 2 sessions in progress, a few items."""
        root = self.tmp / name
        root.mkdir()
        (root / "notes.md").write_text("測った値は 12 分 03 秒\n", encoding="utf-8", newline="\n")
        for argv in (["init", "--goal", "言い換えても 1 秒で見つかる検索にする。"],
                     *(["edit", f"S{n}", "--purpose", f"ステップ {n} で達成すること。"] for n in range(1, 5)),
                     ["start", "取込01", "文書を集める", "--at", T0],
                     ["start", "画面01", "画面を作る", "--at", T0, "--by", "画面01"],
                     ["add", "S3", "取り込み", "--id", "A"],
                     ["add", "A", "文書を集める"],
                     ["add", "A", "文字を取り出す"],
                     ["add", "S3", "画面", "--id", "D"],
                     ["add", "D", "結果に該当の箇所を出す", "--next", "案を比べる"],
                     ["add", "D1", "2 行で出す", "--option"],
                     ["add", "D1", "色を付ける", "--option"],
                     ["add", "D1", "スマホの幅にする"]):
            code, _, err = call(root, *argv)
            self.assertEqual(code, 0, f"{argv}: {err}")
        return root


# ---------------------------------------------------------------- the demo, made again by commands

def build_demo(tmp: Path) -> tuple[Path, list, str]:
    """Make the demo records from nothing in `tmp`: 1 repository, 2 more working places, 121 commands.

    Returns the first working place, the result of every command, and the goal sentence that `init` wrote.
    """
    main = tmp / MAIN
    new_repo(main)
    shutil.copytree(DEMO / "docs", main / "docs")
    shutil.copyfile(DEMO / "CLAUDE.md", main / "CLAUDE.md")
    git(main, "add", "-A")
    git(main, "commit", "-q", "-m", "first")
    git(main, "worktree", "add", "-q", f"../{WORD}", "-b", "search-word")
    git(main, "worktree", "add", "-q", f"../{MEANING}", "-b", "search-meaning")
    results, goal_by_init = [], ""
    with mock.patch.object(backup, "backup", return_value="same"):      # backups have their own tests
        for place, talk, argv in COMMANDS:
            results.append((argv, *call(tmp / place, *argv, talk=talk)))
            if argv[0] == "init":      # what the commands do not write is copied: the rest of goal.md,
                goal_by_init = records._read_goal(main / "branchrail" / "goal.md")     # the settings, the artifacts
                for name in ("goal.md", "config.toml"):
                    shutil.copyfile(DEMO / "branchrail" / name, main / "branchrail" / name)
                shutil.copytree(DEMO / "branchrail" / "artifacts", main / "branchrail" / "artifacts")
    return main, results, goal_by_init


@unittest.skipUnless(GIT, "git is not installed")
class Rebuild(unittest.TestCase):
    """The demo records, made by commands alone, are the same as the tracked files."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="branchrail-rebuild-")).resolve()
        cls.addClassCleanup(remove_tree, cls.tmp)
        cls.main, cls.results, cls.goal_by_init = build_demo(cls.tmp)

    def compare(self) -> list[str]:
        """Names of the item and session files that differ from the tracked demo."""
        different = []
        for part in ("items", "sessions"):
            made, kept = snapshot(self.main / "branchrail" / part), snapshot(DEMO / "branchrail" / part)
            different += [f"{part}/{name}" for name in sorted({*made, *kept}) if made.get(name) != kept.get(name)]
        return different

    def test_every_command_worked(self) -> None:
        self.assertEqual([(argv, err) for argv, code, _, err in self.results if code], [])
        self.assertEqual(len(self.results), 121)
        self.assertEqual(self.goal_by_init, GOAL)

    def test_the_files_are_the_same_byte_for_byte(self) -> None:
        self.assertEqual(self.compare(), [])
        made = snapshot(self.main / "branchrail" / "items"), snapshot(self.main / "branchrail" / "sessions")
        self.assertEqual((len(made[0]), len(made[1])), (52, 16))

    def test_the_comparison_notices_one_changed_line(self) -> None:
        path = self.main / "branchrail" / "items" / "B5.md"
        before = path.read_bytes()
        self.addCleanup(path.write_bytes, before)
        path.write_bytes(before.replace("検索01 carry".encode(), "検索03 carry".encode()))
        self.assertEqual(self.compare(), ["items/B5.md"])

    def test_the_check_gives_the_same_result(self) -> None:
        found = [(f.level, f.code, f.path) for f in checks.run(records.load(self.main))]
        self.assertEqual(found, [("warning", "evidence-none", "branchrail/items/B2-1.md")])

    def test_records_written_in_other_working_places_are_in_the_first_one(self) -> None:
        by_place = {s.id: (s.worktree, s.branch) for s in records.load(self.main).sessions}
        self.assertEqual(by_place["検索02"], (f"../{WORD}", "search-word"))
        self.assertEqual(by_place["検索05"], (f"../{MEANING}", "search-meaning"))
        self.assertEqual(by_place["取込01"], (MAIN, "main"))
        for place in (WORD, MEANING):
            self.assertFalse((self.tmp / place / "branchrail").exists())

    def test_git_does_not_track_the_records(self) -> None:
        self.assertEqual(git(self.main, "status", "--porcelain"), "")
        self.assertEqual((self.main / "branchrail" / ".gitignore").read_text(encoding="utf-8"), "*\n")

    def test_no_command_needed_by(self) -> None:
        """16 conversations, each with its own ID: the session is found without --by."""
        self.assertEqual([argv for argv, *_ in self.results if "--by" in argv], [])
        in_progress = [s for s in records.load(self.main).sessions if s.is_open]
        self.assertEqual(sum(s.worktree == MAIN for s in in_progress), 3)


# ---------------------------------------------------------------- commands that must stop

class Stops(Temp):
    def test_each_wrong_command_stops_and_changes_nothing(self) -> None:
        root = self.project()
        for argv in (["set", "A1", "doing"], ["ask", "A2", "古い版も出すか", "推奨は出さない"],
                     ["set", "D1", "doing"], ["ask", "D1", "どちらの案にするか", "推奨は 2 行"],
                     ["set", "D1-2", "dropped", "--why", "色の区別がつきにくい"], ["set", "A", "done"]):
            self.assertEqual(call(root, *argv, "--by", "取込01", "--at", "2026-11-06T09:30+09:00")[0], 0, argv)
        self.assertEqual(errors(root), [])
        long = "あ" * (records.HANDOVER_LIMIT + 1)
        wrong = [
            ("waiting", ["set", "A2", "done"]),
            ("waiting", ["set", "A2", "dropped", "--why", "やめる"]),
            ("status-ask", ["set", "A1", "ask"]),
            ("status-unknown", ["set", "A1", "finished"]),
            ("why-needed", ["set", "A1", "dropped"]),
            ("why-needed", ["set", "A1", "hold", "--why", "  "]),
            ("item-missing", ["set", "ZZ", "doing"]),
            ("item-missing", ["add", "ZZ", "足す"]),
            ("title-empty", ["add", "A", " "]),
            ("id-used", ["add", "A", "足す", "--id", "A1"]),
            ("id-used", ["add", "A", "足す", "--id", "a1"]),
            ("id-used", ["add", "A", "足す", "--id", "取込01"]),
            ("id-chars", ["add", "A", "足す", "--id", "A 9"]),
            ("id-chars", ["add", "A", "足す", "--id", "-"]),
            ("id-reserved", ["add", "A", "足す", "--id", "NUL"]),
            ("id-reserved", ["start", "com1", "セッション"]),
            ("purpose-heading", ["add", "A", "足す", "--purpose", "# 見出し"]),
            ("would-break", ["add", "A", "足す", "--after", "ZZ"]),
            ("would-break", ["edit", "A1", "--after", "A1"]),
            ("would-break", ["set", "A1", "done", "--evidence", "13 分", "notes.md", "13 分 00 秒"]),
            ("would-break", ["set", "A1", "done", "--evidence", "12 分", "nothing.md", "12 分 03 秒"]),
            ("would-break", ["set", "A1", "done", "--evidence", "12 分", "branchrail/items/A.md", "取り込み"]),
            ("would-break", ["edit", "A1", "--evidence", "13 分", "notes.md", "13 分 00 秒"]),
            ("would-break", ["set", "A1", "done", "--at", "2026-11-06T09:10+09:00"]),      # before the last line of A1
            ("time-form", ["set", "A1", "done", "--at", "2026-11-06 10:00"]),
            ("time-before-session", ["set", "A1", "done", "--at", "2026-11-05T10:00+09:00"]),
            ("ask-waiting", ["ask", "A2", "もう 1 つ", "推奨は A"]),
            ("ask-on-done", ["ask", "A", "やり直すか", "推奨はやり直さない"]),
            ("ask-finished", ["ask", "D1-2", "やり直すか", "推奨はやり直さない"]),
            ("ask-empty", ["ask", "A1", "質問だけ", ""]),
            ("ask-empty", ["ask", "A1", " ", "推奨だけ"]),
            ("ask-empty", ["add", "A", "提案", "--ask", "質問だけ", ""]),
            ("ask-empty", ["add", "A", "提案", "--ask", " ", "推奨だけ"]),
            ("session-missing", ["add", "A", "提案", "--ask", "足すか", "推奨は足す", "--by", "ZZ"]),
            ("not-waiting", ["decide", "A1", "決めた"]),
            ("decision-empty", ["decide", "A2", " "]),
            ("asked-waiting", ["decide", "A2", "決めた", "--asked", "もう 1 つ", "推奨は A"]),
            ("ask-empty", ["decide", "A1", "決めた", "--asked", "質問だけ", ""]),
            ("ask-empty", ["pick", "D1", "決めた", "--keep", "D1-1", "--asked", " ", "推奨だけ"]),
            ("ask-finished", ["decide", "D1-2", "決めた", "--asked", "やり直すか", "推奨はやり直さない"]),
            ("decision-empty", ["decide", "A1", " ", "--asked", "出すか", "推奨は出さない"]),
            ("pick-not-marked", ["pick", "A", "決めた", "--drop", "A1"]),
            ("pick-not-child", ["pick", "D1", "決めた", "--keep", "A1"]),
            ("pick-not-child", ["pick", "D1", "決めた", "--drop", "D"]),
            ("pick-both", ["pick", "D1", "決めた", "--keep", "D1-1", "--drop", "D1-1"]),
            ("pick-finished", ["pick", "D1", "決めた", "--drop", "D1-2"]),
            ("pick-finished", ["pick", "D1", "決めた", "--keep", "D1-2"]),
            ("decision-empty", ["pick", "D1", "", "--keep", "D1-1"]),
            ("record-missing", ["edit", "ZZ", "--title", "名前"]),
            ("edit-nothing", ["edit", "A1"]),
            ("edit-session", ["edit", "取込01", "--next", "次"]),
            ("edit-session", ["edit", "取込01", "--pick"]),
            ("title-empty", ["edit", "A1", "--title", ""]),
            ("session-missing", ["set", "A1", "done", "--by", "ZZ"]),
            ("id-used", ["start", "取込01", "もう一度"]),
            ("id-used", ["start", "A1", "項目と同じ ID"]),
            ("title-empty", ["start", "取込02", ""]),
            ("would-break", ["close", "--next", long]),
            ("time-before-session", ["close", "--next", "次へ", "--at", "2026-11-05T09:00+09:00"]),
            ("time-before-lines", ["close", "--next", "次へ", "--at", "2026-11-06T09:10+09:00"]),
            ("item-missing", ["close", "--next", "次へ", "--carry", "ZZ"]),
        ]
        before = snapshot(root)
        for key, argv in wrong:
            with self.subTest(argv=argv):
                by = [] if "--by" in argv else ["--by", "取込01"]
                at = [] if "--at" in argv else ["--at", "2026-11-06T10:00+09:00"]
                self.assertEqual(stop_key(root, *argv, *by, *at), key)
                self.assertEqual(snapshot(root), before)
        self.assertEqual(len({key for key, _ in wrong}), 29)

    def test_the_same_commands_work_when_they_are_right(self) -> None:
        """Negative control: the stops above come from what is wrong in each command."""
        root = self.project()
        right = [
            ["set", "A1", "doing"], ["set", "A1", "hold", "--why", "後で"],
            ["set", "A1", "done", "--evidence", "12 分", "notes.md", "12 分 03 秒"],
            ["edit", "A2", "--evidence", "12 分", "notes.md", "12 分 03 秒"],
            ["add", "A", "足す", "--id", "A9", "--after", "A1", "--purpose", "何かのためにある。"],
            ["edit", "A9", "--after"], ["edit", "A9", "--title", "名前: 直した"], ["edit", "取込01", "--title", "直した"],
            ["ask", "A2", "古い版も出すか", "推奨は出さない"], ["decide", "A2", "出さない"],
            ["add", "A", "提案した項目", "--id", "A8", "--ask", "足すか", "推奨は足す"], ["decide", "A8", "足す"],
            ["ask", "D1", "どちらの案にするか", "推奨は 2 行"],
            ["pick", "D1", "2 行の案を採る", "--keep", "D1-1", "--drop", "D1-2"],
            ["close", "--next", "あ" * records.HANDOVER_LIMIT, "--carry", "A2"],
        ]
        self.assertEqual(call(root, "edit", "D", "--pick")[0], 0)
        self.assertEqual(stop_key(root, "pick", "D", "決めた", "--by", "取込01"), "not-waiting")   # marked, but not asked
        for argv in right:
            with self.subTest(argv=argv):
                self.assertEqual(stop_key(root, *argv, "--by", "取込01", "--at", "2026-11-06T10:00+09:00"), "")
                self.assertEqual(errors(root), [])

    def test_case_tells_an_item_from_a_session_but_not_2_records_of_1_kind(self) -> None:
        """Records of 1 kind are files in 1 folder, where `A1` and `a1` would be the same file.
        An item and a session are in 2 folders: as in the check, only the same ID stops.
        So the first session of a new project can be `s1`, next to the step `S1`."""
        root = self.project()
        at = ["--at", "2026-11-06T10:00+09:00"]
        for argv in (["start", "s1", "1 つ目"], ["start", "s4", "2 つ目"], ["start", "Ab01", "3 つ目"],
                     ["start", "Cd01", "4 つ目"], ["add", "A", "足す", "--id", "ab01", "--by", "取込01"],
                     ["add", "A", "足す", "--id", "ef01", "--by", "取込01"]):
            with self.subTest(argv=argv):
                self.assertEqual(stop_key(root, *argv, *at), "")
        self.assertEqual(errors(root), [])
        before = snapshot(root)
        for argv, path in ((["start", "S1", "ステップと同じ ID"], "sessions/s1.md"),
                           (["start", "AB01", "セッションと大文字と小文字だけが違う"], "sessions/Ab01.md"),
                           (["start", "ef01", "項目と同じ ID"], "items/ef01.md"),
                           (["add", "A", "足す", "--id", "AB01", "--by", "取込01"], "items/ab01.md"),
                           (["add", "A", "足す", "--id", "s4", "--by", "取込01"], "items/S4.md"),
                           (["add", "A", "足す", "--id", "Cd01", "--by", "取込01"], "sessions/Cd01.md")):
            with self.subTest(argv=argv):
                code, _, err = call(root, *argv, *at)
                new = argv[argv.index("--id") + 1] if "--id" in argv else argv[1]
                self.assertEqual((code, err), (1, f"中断しました。ID {new} は、すでに使われています（branchrail/{path}）\n"))
                self.assertEqual(snapshot(root), before)

    def test_stops_are_on_the_error_stream_with_exit_code_1(self) -> None:
        root = self.project()
        code, out, err = call(root, "set", "ZZ", "doing", "--by", "取込01")
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, "中断しました。項目 ZZ がありません\n")
        code, out, err = call(root, "set", "ZZ", "doing", "--by", "取込01", lang="en")
        self.assertEqual(err, "Stopped. There is no item ZZ\n")
        code, out, err = call(self.tmp, "set", "A1", "doing")
        self.assertEqual((code, out, err), (2, "", f"中断しました。{NO_RECORDS['ja']}\n"))

    def test_now_and_build_stop_on_a_time_they_cannot_read(self) -> None:
        """As the commands that write do. Before, they took the clock of this computer and said nothing."""
        root = self.project()
        said = messages.SAY["ja"]["stopped"].format(reason=messages.SAY["ja"]["time-form"].format(value="yesterday"))
        for argv in (["now"], ["build"], ["set", "A1", "doing", "--by", "取込01"]):
            self.assertEqual(call(root, *argv, "--at", "yesterday"), (1, "", said + "\n"), argv)
            self.assertEqual(call(root, *argv, "--at", T0)[0], 0, argv)          # negative control

    def test_without_records_the_language_is_the_one_the_computer_is_set_to(self) -> None:
        """No settings say the language yet. `--lang` goes first, then the terminal, then the computer itself."""
        empty, pointed = self.tmp / "empty", self.tmp / "pointed"
        for folder in (empty, pointed):
            folder.mkdir()
        (pointed / "branchrail.toml").write_text('records = "missing"\n', encoding="utf-8")   # names a folder that is not there
        for argv, code, stream, start in ((["now"], 0, 1, ""), (["set", "A1", "doing"], 2, 2, "{stopped}"),
                                          (["show", "A1"], 2, 2, "{stopped}"), (["build"], 2, 2, "{stopped}"),
                                          (["backup"], 2, 2, "{stopped}")):
            for computer, lang in (("ja_JP.UTF-8", "ja"), ("en_US.UTF-8", "en"), ("fr_FR.UTF-8", "en")):
                for folder in (empty, pointed):
                    with self.subTest(argv=argv, computer=computer, folder=folder.name):
                        said = call(folder, *argv, lang=None, computer=computer)
                        stopped = start.format(stopped=messages.SAY[lang]["stopped"].format(reason=""))
                        self.assertEqual((said[0], said[stream]), (code, f"{stopped}{NO_RECORDS[lang]}\n"))
            with self.subTest(argv=argv, asked="en"):              # `--lang` goes before the computer
                self.assertIn(NO_RECORDS["en"], call(empty, *argv, lang="en", computer="ja_JP.UTF-8")[stream])
        root = self.project()
        with mock.patch.object(records, "load", side_effect=records.RecordsNotFound("gone")):
            for computer, lang in (("ja_JP.UTF-8", "ja"), ("en_US.UTF-8", "en")):
                with self.subTest(case="the folder went away after it was found", computer=computer):
                    code, _, err = call(root, "show", "A1", lang=None, computer=computer)
                    stopped = messages.SAY[lang]["stopped"].format(reason="")
                    self.assertEqual((code, err), (2, f"{stopped}{NO_RECORDS[lang]}\n"))
        for computer, lang in (("ja_JP.UTF-8", "ja"), ("en_US.UTF-8", "en")):
            with self.subTest(command="check", computer=computer):
                code, _, err = call(empty, "check", lang=None, computer=computer)
                self.assertEqual((code, err.split(":")[0]), (2, messages.UI[lang]["no-records"].split(":")[0]))
            with self.subTest(command="init", computer=computer):
                root = self.tmp / f"made-{lang}"
                root.mkdir()
                code, out, _ = call(root, "init", "--goal", "1 秒で見つかる検索にする。", lang=None, computer=computer)
                self.assertEqual((code, records.load(root).config.lang), (0, lang))
                self.assertEqual(out.splitlines()[1], messages.SAY[lang]["init-done"].splitlines()[1])

    def test_the_language_of_the_computer(self) -> None:
        def lang(computer: str = "", **environ: str) -> str:
            with mock.patch.object(messages, "_computer_language", return_value=computer):
                return messages.computer_lang(environ)

        # the terminal says it: LC_ALL goes before LC_MESSAGES, and that before LANG
        self.assertEqual(lang("en_US", LANG="ja_JP.UTF-8"), "ja")
        self.assertEqual(lang("Japanese_Japan", LANG="en_US.UTF-8"), "en")
        self.assertEqual(lang(LC_ALL="ja_JP.UTF-8", LC_MESSAGES="en_US.UTF-8", LANG="en_US.UTF-8"), "ja")
        self.assertEqual(lang(LC_ALL="en_US.UTF-8", LC_MESSAGES="ja_JP.UTF-8", LANG="ja_JP.UTF-8"), "en")
        self.assertEqual(lang(LC_MESSAGES="ja_JP.UTF-8", LANG="en_US.UTF-8"), "ja")
        self.assertEqual(lang(LC_ALL="", LC_MESSAGES="en_GB", LANG="ja_JP.UTF-8"), "en")
        # the terminal does not say it: nothing set, or a value that names no language
        for environ in ({}, {"LANG": ""}, {"LANG": "C"}, {"LANG": "C.UTF-8"}, {"LC_ALL": "POSIX", "LANG": "C.UTF-8"}):
            with self.subTest(environ=environ):
                self.assertEqual(lang("Japanese_Japan", **environ), "ja")
                self.assertEqual(lang("ja_JP", **environ), "ja")
                self.assertEqual(lang("ja", **environ), "ja")
                self.assertEqual(lang("English_United States", **environ), "en")
                self.assertEqual(lang("", **environ), "en")
        self.assertEqual(lang("Japanese_Japan", LC_ALL="C", LANG="en_US.UTF-8"), "en")    # the next one that says it
        # this computer, as it is: whatever it is set to, the answer is one of the 2 languages
        self.assertIsInstance(messages._computer_language(), str)
        self.assertIn(messages.computer_lang(), records.LANGS)

    def test_a_stop_for_an_error_says_which_error(self) -> None:
        root = self.project()
        _, _, err = call(root, "set", "A1", "done", "--evidence", "13 分", "notes.md", "13 分 00 秒", "--by", "取込01")
        self.assertEqual(err.splitlines(), [
            "中断しました。この書き込みで、記録にエラーが増えます:",
            "  branchrail/items/A1.md  裏付け 1 の「13 分 00 秒」が、出典 notes.md にありません  [evidence-text]"])

    def test_a_new_warning_is_shown_after_the_write(self) -> None:
        root = self.project()
        code, out, _ = call(root, "set", "A1", "done", "--by", "取込01")
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), [
            "A1 を「完了」にしました（取込01）", "親の項目 A・S3 も「進行中」にしました", "この書き込みの後に、検査が表示した指摘:",
            "  branchrail/items/A1.md  完了なのに、裏付けの行がありません  [evidence-none]"])
        code, out, _ = call(root, "set", "A2", "doing", "--by", "取込01")
        self.assertEqual(out.splitlines(), ["A2 を「進行中」にしました（取込01）"])


# ---------------------------------------------------------------- what the commands write

class Writes(Temp):
    def read(self, root: Path, rel: str) -> str:
        return (root / "branchrail" / rel).read_text(encoding="utf-8")

    def test_init_makes_records_with_nothing_wrong_and_says_what_to_do_next(self) -> None:
        root = self.tmp / "new"
        root.mkdir()
        code, out, _ = call(root, "init")
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), [
            f"記録のフォルダを作成しました: {root / 'branchrail'}",
            "次に branchrail now を実行し、出力の「すること」を順に進めてください",
            "目的の 1 文が、まだありません。ユーザーに確認して、goal.md の「# 目的」の下に書いてください"])
        self.assertEqual(checks.run(records.load(root)), [])      # negative control: new records have nothing wrong
        self.assertEqual(self.read(root, "config.toml"), 'lang = "ja"\n')
        self.assertEqual(self.read(root, ".gitignore"), "*\n")
        self.assertEqual(self.read(root, "items/S2.md"),
                         '---\nid: S2\ntitle: 設計\nparent:\nstatus: todo\nstep: design\nafter: ["[[S1]]"]\nnext:\n---\n')
        self.assertEqual(stop_key(root, "init"), "init-exists")
        english = self.tmp / "english"
        english.mkdir()
        _, out, _ = call(english, "init", "--goal", "Find a document in 1 second.", lang="en")
        self.assertEqual(out.splitlines(), [                      # the goal is given: no line asks for it
            f"Made the records folder: {english / 'branchrail'}",
            'Next: run branchrail now, and work through "What to do" in its output, in order'])
        self.assertEqual(self.read(english, "goal.md"),
                         "# Goal\n\nFind a document in 1 second.\n\n## Done when\n\n## Out of scope\n")
        self.assertEqual([i.title for i in records.load(english).items], ["Prepare", "Design", "Build", "Refine"])
        self.assertEqual(records.load(english).config.lang, "en")
        bare = self.tmp / "bare"
        bare.mkdir()
        self.assertEqual(call(bare, "init", lang="en")[1].splitlines()[2],
                         'The goal is not written yet. Ask the user for it, and write it in 1 sentence under "# Goal" '
                         'in goal.md')

    def test_the_first_step_cannot_be_finished_with_the_goal_or_a_purpose_unwritten(self) -> None:
        """What `init` leaves to be written is no error while the first step goes on. Finishing a step needs it."""
        root = self.tmp / "new"
        root.mkdir()
        unwritten = ["  branchrail/goal.md  目的の 1 文が空です  [goal-empty]",
                     *(f"  branchrail/items/S{n}.md  ステップの目的（本文の 1 行目）が空です  [step-purpose-empty]"
                       for n in range(1, 5))]

        def finish(step: str = "S1", status: tuple[str, ...] = ("done",)) -> list[str]:
            before = snapshot(root / "branchrail", skip=("_out",))
            code, _, err = call(root, "set", step, *status, "--by", "準備01")
            if code:
                self.assertEqual(snapshot(root / "branchrail", skip=("_out",)), before)      # a stop writes nothing
                self.assertEqual(err.splitlines()[0], "中断しました。この書き込みで、記録にエラーが増えます:")
            return err.splitlines()[1:]

        for argv in (["init"], ["start", "準備01", "準備", "--at", T0], ["set", "S1", "doing", "--by", "準備01"],
                     ["add", "S1", "置き場を決める", "--by", "準備01"], ["set", "S1-1", "done", "--by", "準備01"]):
            self.assertEqual(call(root, *argv)[0], 0, argv)       # negative controls: the work of the first step goes on
            self.assertEqual(errors(root), [])
        # positive controls: each way to finish a step, and each thing that is not written
        self.assertEqual(finish(), unwritten)
        self.assertEqual(finish("S1", ("dropped", "--why", "準備をしない")), unwritten)
        self.assertEqual(finish("S2"), unwritten)
        (root / "branchrail" / "goal.md").write_text("# 目的\n\n1 秒で見つかる検索にする。\n", encoding="utf-8", newline="\n")
        self.assertEqual(finish(), unwritten[1:])
        for n in (1, 2, 3):
            self.assertEqual(call(root, "edit", f"S{n}", "--purpose", f"ステップ {n} で達成すること。")[0], 0)
        self.assertEqual(finish(), unwritten[4:])
        self.assertEqual(call(root, "edit", "S4", "--purpose", "ステップ 4 で達成すること。")[0], 0)
        # negative control: everything is written
        self.assertEqual(finish(), [])
        self.assertEqual(errors(root), [])
        self.assertEqual(records.load(root).items[0].status, "done")
        # after that, a write that empties one of them is stopped as before
        self.assertEqual(stop_key(root, "edit", "S3", "--purpose", ""), "would-break")

    def test_init_that_finds_records_made_in_the_meantime_writes_nothing(self) -> None:
        """Another init made the records after this one looked and before it took the lock."""
        root = self.tmp / "race"
        root.mkdir()
        self.assertEqual(call(root, "init", "--goal", "先に作った目的。")[0], 0)
        made = snapshot(root / "branchrail", skip=("_out",))
        real, looked = records.is_records_dir, []

        def no_records_at_first(path: Path) -> bool:
            looked.append(path)
            return len(looked) > 1 and real(path)

        with mock.patch.object(records, "is_records_dir", side_effect=no_records_at_first):
            self.assertEqual(stop_key(root, "init", "--goal", "後から来た目的。"), "init-exists")
        self.assertEqual(len(looked), 2)
        self.assertEqual(snapshot(root / "branchrail", skip=("_out",)), made)
        linked = self.tmp / "linked"                 # with --records, the folder made in the meantime is linked
        linked.mkdir()
        self.assertEqual(call(linked, "init", "--records", "../race/branchrail")[0], 0)
        self.assertEqual(snapshot(root / "branchrail", skip=("_out",)), made)
        looked.clear()
        other = self.tmp / "other"
        other.mkdir()
        with mock.patch.object(records, "is_records_dir", side_effect=no_records_at_first):
            code, out, err = call(other, "init", "--records", "../race/branchrail", "--goal", "後から来た目的。")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, f"このフォルダは、{root / 'branchrail'} の記録を使います" + chr(10))
        self.assertEqual(snapshot(root / "branchrail", skip=("_out",)), made)
        free = self.tmp / "free"                     # negative control: nothing made in the meantime
        free.mkdir()
        looked.clear()
        with mock.patch.object(records, "is_records_dir", side_effect=no_records_at_first):
            self.assertEqual(call(free, "init", "--goal", "目的。")[0], 0)
        self.assertIn("目的。", self.read(free, "goal.md"))

    def test_init_that_waits_too_long_for_the_lock_stops(self) -> None:
        root = self.tmp / "held"
        (root / "branchrail" / store.OUT_DIR).mkdir(parents=True)
        with open(root / "branchrail" / store.OUT_DIR / store.LOCK_NAME, "a+b") as holder:
            self.assertTrue(store._os_lock(holder))
            try:
                with mock.patch.object(store, "WAIT_SECONDS", 0.3):
                    code, out, err = call(root, "init", "--goal", "目的。")
            finally:
                store._os_unlock(holder)
        self.assertEqual((code, out), (1, ""))
        self.assertIn("ほかのコマンドが、0 秒より長くロックを保持しています", err)
        self.assertFalse(records.is_records_dir(root / "branchrail"))
        self.assertEqual(call(root, "init", "--goal", "目的。")[0], 0)

    def test_init_tells_how_to_stop_the_asking_only_where_it_is_needed(self) -> None:
        def said(name: str, settings: str | None, inside: bool = True) -> bool:
            home, root = self.tmp / f"home-{name}", self.tmp / f"proj-{name}"
            home.mkdir()
            root.mkdir()
            if settings is not None:
                (home / "settings.json").write_text(settings, encoding="utf-8")
            code, out, _ = call(root, "init", claude_home=home if inside else None)
            self.assertEqual(code, 0)
            self.assertEqual(out.count("\n"), 4 if "permissions.allow" in out else 3)
            return out.endswith(": Bash(branchrail *) / PowerShell(branchrail *) / Skill(branchrail:branchrail)\n")

        # positive controls: inside Claude Code, and nothing in the user settings lets `branchrail` run
        self.assertTrue(said("none", None))
        self.assertTrue(said("broken", "{not json"))
        self.assertTrue(said("no-allow", '{"permissions": {}}'))
        self.assertTrue(said("list", '["Bash(branchrail *)"]'))
        self.assertTrue(said("other", '{"permissions": {"allow": ["Bash(git status *)", "Bash(branchrailx *)", 7]}}'))
        # negative controls: a rule is there, or the command does not run inside Claude Code
        self.assertFalse(said("rule", '{"permissions": {"allow": ["Read", "Bash(branchrail *)"]}}'))
        self.assertFalse(said("colon", '{"permissions": {"allow": ["Bash(branchrail:*)"]}}'))
        self.assertFalse(said("all", '{"permissions": {"allow": ["Bash"]}}'))
        self.assertFalse(said("outside", None, inside=False))

    def test_ids_are_given_in_order_and_not_used_again(self) -> None:
        root = self.project()
        project = records.load(root)
        self.assertEqual([i.id for i in project.items if not i.step], ["A", "A1", "A2", "D", "D1", "D1-1", "D1-2", "D1-3"])
        (root / "branchrail" / "items" / "A2.md").unlink()
        call(root, "add", "A", "足す", "--id", "A7")
        _, out, _ = call(root, "add", "A", "次の番号")
        self.assertEqual(out, "A8 を A の下に追加しました: 次の番号\n")
        _, out, _ = call(root, "add", "S1", "ステップの下")
        self.assertEqual(out, "S1-1 を S1 の下に追加しました: ステップの下\n")

    def test_an_item_file(self) -> None:
        root = self.project()
        for argv in (["set", "D1", "doing"], ["set", "D1-1", "doing", "--next", "幅を決める"],
                     ["set", "D1-1", "done", "--evidence", "12 分", "notes.md", "12 分 03 秒"],
                     ["ask", "D1", "どちらの | 案にするか", "推奨は 2 行。\n前後が読める"],
                     ["pick", "D1", "2 行の案を採る", "--keep", "D1-1", "--drop", "D1-2"]):
            self.assertEqual(call(root, *argv, "--by", "画面01", "--at", "2026-11-06T10:00+09:00")[0], 0, argv)
        self.assertEqual(self.read(root, "items/D1.md"), "\n".join([
            "---", "id: D1", "title: 結果に該当の箇所を出す", 'parent: "[[D]]"', "status: doing", "pick: one",
            "after: []", 'next: "案を比べる D1-1 から: 幅を決める"', "next_by: 画面01", "---", "", "## History",
            "- 2026-11-06T10:00+09:00 画面01 doing",
            "- 2026-11-06T10:00+09:00 画面01 ask | どちらの ｜ 案にするか | 推奨は 2 行。 前後が読める",
            "- 2026-11-06T10:00+09:00 画面01 doing | 2 行の案を採る", ""]))
        self.assertEqual(self.read(root, "items/D1-1.md"), "\n".join([
            "---", "id: D1-1", "title: 2 行で出す", 'parent: "[[D1]]"', "status: done", "after: []", "next:", "---",
            "", "## Evidence", "- 12 分 | notes.md | 12 分 03 秒", "", "## History",
            "- 2026-11-06T10:00+09:00 画面01 doing", "- 2026-11-06T10:00+09:00 画面01 done", ""]))
        self.assertEqual(self.read(root, "items/D1-2.md").splitlines()[-1],
                         "- 2026-11-06T10:00+09:00 画面01 dropped | 2 行の案を採る")
        self.assertEqual(self.read(root, "items/D1-3.md").count("\n"), 8)       # not named: not touched
        _, out, _ = call(root, "ask", "D1", "もう 1 回選ぶか", "推奨は選ばない", "--by", "画面01", "--at", T0[:11] + "11:00+09:00")
        _, out, _ = call(root, "pick", "D1", "そのまま", "--by", "画面01", "--at", T0[:11] + "11:00+09:00")
        self.assertEqual(out, "D1 の決定を記録しました。D1 は「進行中」に戻りました（画面01）。中止した案: なし。採用した案: なし。"
                              "変更していない子の項目: D1-3\n")

    def test_an_id_written_twice_is_taken_once(self) -> None:
        """`--keep`, `--drop` and `--carry`: 1 history line for each item, and each ID named once."""
        root = self.project()
        at = ("--by", "画面01", "--at", "2026-11-06T10:00+09:00")
        self.assertEqual(call(root, "ask", "D1", "どの案にするか", "推奨は 2 行", *at)[0], 0)
        _, out, _ = call(root, "pick", "D1", "2 行の案を採る", "--keep", "D1-1", "D1-1", "--drop", "D1-2", "D1-2", *at)
        self.assertEqual(out, "D1 の決定を記録しました。D1 は「未着手」に戻りました（画面01）。中止した案: D1-2。採用した案: D1-1。"
                              "変更していない子の項目: D1-3\n")
        self.assertEqual(self.read(root, "items/D1-2.md").count("画面01 dropped"), 1)
        self.assertEqual(call(root, "close", "--next", "次へ", "--carry", "D1-3", "D1-3", "A1", *at)[0], 0)
        for item in ("D1-3", "A1"):
            self.assertEqual(self.read(root, f"items/{item}.md").count("画面01 carry"), 1, item)
        self.assertEqual(errors(root), [])

    def test_a_list_argument_written_more_than_once_takes_the_values_of_every_time(self) -> None:
        """`--after`, `--keep`, `--drop`, `--drop-evidence` and `--carry` take a list of values. Written more than once,
        they take the values of every time, the same as the values written together after 1 argument."""
        def made(folder: str, each: bool) -> tuple[Path, list[str]]:
            """The records, and what the commands printed: `--keep` changes no record, only what `pick` prints."""
            def listed(name: str, *values: str) -> list[str]:          # `--x a --x b`, or `--x a b`
                return [arg for value in values for arg in (name, value)] if each else [name, *values]

            (self.tmp / folder).mkdir()
            root = self.project(f"{folder}/proj")          # the same folder name: the session files name the folder
            (root / "bench.md").write_text("1 回目 10 秒\n2 回目 20 秒\n3 回目 30 秒\n", encoding="utf-8", newline="\n")
            printed = []
            for argv in (["add", "D1", "幅を広げる", "--option"],
                         ["add", "D", "2 つを待つ", *listed("--after", "A1", "A2")],
                         ["add", "D", "後から待つ"],
                         ["edit", "D3", *listed("--after", "A2", "D2")],
                         *(["edit", "A1", "--evidence", f"{n} 回目", "bench.md", f"{n} 回目 {n}0 秒"] for n in (1, 2, 3)),
                         ["edit", "A1", *listed("--drop-evidence", "1", "3")],
                         ["ask", "D1", "どの案にするか", "推奨は 2 行"],
                         ["pick", "D1", "2 行の案を採る", *listed("--keep", "D1-1", "D1-3"), *listed("--drop", "D1-2", "D1-4")],
                         ["close", "--next", "次へ", *listed("--carry", "A1", "A2")]):
                code, out, err = call(root, *argv, "--by", "画面01", "--at", "2026-11-06T10:00+09:00")
                self.assertEqual(code, 0, f"{argv}: {err}")
                printed.append(out)
            return root, printed

        def found(root: Path) -> dict[str, tuple[str, list[str], list[str], int]]:
            """For each item: the status, the items it waits for, the evidence texts, and the carry-over lines."""
            return {i.id: (i.status, i.after, [e.text for e in i.evidence], sum(h.word == "carry" for h in i.history))
                    for i in records.load(root).items if not i.step}

        (each, printed), (together, printed_together) = made("each", each=True), made("together", each=False)
        # positive controls: every value of an argument written more than once is in the records and in what is printed
        self.assertEqual(printed[-2], "D1 の決定を記録しました。D1 は「未着手」に戻りました（画面01）。中止した案: D1-2, D1-4。"
                                      "採用した案: D1-1, D1-3。変更していない子の項目: なし\n")
        items = found(each)
        self.assertEqual(items["D2"][1], ["A1", "A2"])
        self.assertEqual(items["D3"][1], ["A2", "D2"])
        self.assertEqual(items["A1"][2], ["2 回目 20 秒"])
        self.assertEqual({i: items[i][0] for i in ("D1-1", "D1-2", "D1-3", "D1-4")},
                         {"D1-1": "todo", "D1-2": "dropped", "D1-3": "todo", "D1-4": "dropped"})
        self.assertEqual((items["A1"][3], items["A2"][3]), (1, 1))
        self.assertEqual(errors(each), [])
        # negative controls: the values written together after 1 argument give the same records, byte for byte, and
        # the same output; 1 value, and `edit --after` with none (which empties the field), work as they did
        self.assertEqual(snapshot(each / "branchrail", ("_out",)), snapshot(together / "branchrail", ("_out",)))
        self.assertEqual(printed, printed_together)
        for argv, after in ((["edit", "D3", "--after", "A1"], ["A1"]), (["edit", "D3", "--after"], [])):
            self.assertEqual(call(together, *argv, "--by", "取込01")[0], 0, argv)
            self.assertEqual(found(together)["D3"][1], after, argv)

    def test_evidence_in_a_source_with_tabs_and_2_spaces(self) -> None:
        """The command writes the text in 1 line, with 1 space between words: the source is compared the same way."""
        root = self.project()
        (root / "bench.md").write_text("中央値\t0.4 秒\n速さは  12 分 03 秒\n", encoding="utf-8", newline="\n")
        for quote in ("中央値\t0.4 秒", "中央値 0.4 秒", "速さは 12 分 03 秒", "速さは  12 分"):
            code, _, err = call(root, "edit", "A1", "--evidence", "測った値", "bench.md", quote)
            self.assertEqual((code, err), (0, ""), quote)
        self.assertEqual(errors(root), [])
        self.assertEqual(stop_key(root, "edit", "A1", "--evidence", "測った値", "bench.md", "中央値 0.5 秒"),
                         "would-break")                             # positive control: a text that is not there

    def test_the_next_number_skips_the_names_windows_keeps(self) -> None:
        root = self.project()
        for parent in ("COM", "LPT", "CO"):
            self.assertEqual(call(root, "add", "S3", "親", "--id", parent)[0], 0)
        for parent, child in (("COM", "COM10"), ("LPT", "LPT10"), ("CO", "CO1")):
            _, out, _ = call(root, "add", parent, "子")
            self.assertEqual(out, f"{child} を {parent} の下に追加しました: 子\n")
        self.assertEqual(errors(root), [])

    def test_a_decision_goes_back_to_the_status_before_the_question(self) -> None:
        root = self.project()
        at = iter(f"2026-11-06T10:{m:02}+09:00" for m in range(60))
        for argv, status in ((["ask", "A1", "出すか", "推奨は出さない"], "ask"), (["decide", "A1", "出さない"], "todo"),
                             (["set", "A1", "hold", "--why", "後で"], "hold"),
                             (["ask", "A1", "いつ戻すか", "推奨は来週"], "ask"), (["decide", "A1", "来週"], "hold"),
                             (["set", "A1", "doing"], "doing"), (["ask", "A1", "A か B か", "推奨は A"], "ask"),
                             (["decide", "A1", "A"], "doing")):
            call(root, *argv, "--by", "取込01", "--at", next(at))
            self.assertEqual(next(i for i in records.load(root).items if i.id == "A1").status, status, argv)
        self.assertEqual(errors(root), [])

    def test_a_session_file(self) -> None:
        root = self.project()
        call(root, "set", "A1", "doing", "--by", "取込01", "--at", T0)
        code, _, err = call(root, "close", "--cut", "通知先が届いていない", "--next", "届いたら入れる", "--found", "登録した",
                            "--carry", "A2", "A1", "--by", "取込01", "--at", "2026-11-06T17:00+09:00")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.read(root, "sessions/取込01.md"), "\n".join([
            "---", "id: 取込01", "title: 文書を集める", f"started: {T0}", "ended: 2026-11-06T17:00+09:00", "closed: cut",
            "worktree: proj", "branch:", "---", "", "## Handover", "- cut: 通知先が届いていない",
            "- next: 届いたら入れる", "- found: 登録した", ""]))
        self.assertEqual(self.read(root, "items/A2.md").splitlines()[-2:],
                         ["## History", "- 2026-11-06T17:00+09:00 取込01 carry"])
        self.assertEqual(next(i for i in records.load(root).items if i.id == "A1").status, "doing")
        self.assertEqual(stop_key(root, "set", "A1", "done", "--by", "取込01"), "session-closed")

    def test_a_handover_over_the_target_is_written_with_1_line_that_says_so(self) -> None:
        """Up to 1,500 characters: nothing is said. 1,501 to 3,000: written, with 1 line that names the aim and not the
        limit (a number that is named is written up to). Over 3,000: `close` stops."""
        self.assertEqual((records.HANDOVER_TARGET, records.HANDOVER_LIMIT), (1500, 3000))
        note = "引き継ぎが {} 字あります。そのまま書きました。目安は 1500 字です"
        for number, (cut, found, said) in enumerate(((0, 1500, None), (0, 1501, 1501), (0, 3000, 3000), (3, 1498, 1501),
                                                     (3, 1497, None))):
            with self.subTest(cut=cut, found=found):
                root = self.project(f"p{number}")
                argv = ["close", "--next", "あ" * 700, "--found", "い" * (found - 700), *(["--cut", "う" * cut] if cut else []),
                        "--by", "取込01", "--at", "2026-11-06T17:00+09:00"]
                code, out, err = call(root, *argv)
                self.assertEqual((code, err), (0, ""))
                closed = "セッション 取込01 を閉じました（{}）".format("中断" if cut else "完了")
                self.assertEqual(out.splitlines(), [closed, *([note.format(said)] if said else []),
                                                    "図: branchrail/_out/map.html"])
                self.assertEqual(errors(root), [])
        root = self.project("english")
        code, out, _ = call(root, "close", "--next", "a" * 1501, "--by", "取込01", "--at", "2026-11-06T17:00+09:00", lang="en")
        self.assertEqual(out.splitlines()[1], "The handover has 1501 characters. It was written as it is. Aim for 1500")
        root = self.project("stopped")
        before = snapshot(root)
        code, out, err = call(root, "close", "--next", "あ" * 3001, "--by", "取込01", "--at", "2026-11-06T17:00+09:00")
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err.splitlines(), ["中断しました。この書き込みで、記録にエラーが増えます:",
                                            "  branchrail/sessions/取込01.md  引き継ぎが 3001 字あります（3000 字まで）  [handover-long]"])
        self.assertEqual(snapshot(root), before)

    def held(self, root: Path) -> dict:
        """The data in the page of the diagram, as it is in the folder now."""
        page = (root / "branchrail" / "_out" / "map.html").read_text(encoding="utf-8")
        return json.loads(re.search(r'id="branchrail-data">(.*?)</script>', page, re.S).group(1))

    def test_every_command_that_writes_makes_the_diagram_again_and_says_nothing_about_it(self) -> None:
        """The diagram is always that of the records: an open page shows a question as soon as `ask` has written it."""
        root = self.project()
        stamp_file = root / "branchrail" / "_out" / "map.built.js"
        item = lambda d, name: next(i for i in d["items"] if i["id"] == name)                           # noqa: E731
        stamps = [self.held(root)["stamp"]]                    # the commands that made the project made the diagram too
        for argv, shown in (
                (["start", "検索01", "探し方を試す"], lambda d: [s["title"] for s in d["sessions"] if s["id"] == "検索01"] == ["探し方を試す"]),
                (["set", "A1", "doing"], lambda d: item(d, "A1")["status"] == "doing"),
                (["ask", "A2", "古い版も出すか", "推奨は出さない"],
                 lambda d: (d["top"]["ask"], item(d, "A2")["question"], item(d, "A2")["recommendation"])
                 == (["A2"], "古い版も出すか", "推奨は出さない")),
                (["decide", "A2", "出さない"], lambda d: (d["top"]["ask"], len(d["decisions"])) == ([], 1)),
                (["add", "A", "足す"], lambda d: item(d, "A3")["title"] == "足す"),
                (["edit", "A1", "--next", "次"], lambda d: item(d, "A1")["next"] == "次"),
                (["ask", "D1", "どれにするか", "推奨は 2 行"], lambda d: d["top"]["ask"] == ["D1"]),
                (["pick", "D1", "2 行で出す", "--keep", "D1-1", "--drop", "D1-2"],
                 lambda d: (item(d, "D1-1")["status"], item(d, "D1-2")["status"]) == ("todo", "dropped"))):
            code, out, err = call(root, *argv, "--by", "取込01", "--at", "2026-11-06T09:30+09:00")
            said = 2 if argv[0] == "set" else 1                # set says too that A and S3 above A1 began
            said += argv[:2] == ["ask", "D1"]                   # and ask, how to show alternatives (comparison page)
            self.assertEqual((code, len(out.splitlines()), err), (0, said, ""), argv)
            self.assertNotIn("map.html", out, argv)
            d = self.held(root)
            self.assertTrue(shown(d), argv)
            self.assertEqual(d["built"], "2026-11-06T09:30+09:00", argv)
            self.assertEqual(stamp_file.read_text(encoding="utf-8"),
                             'window.branchrailBuilt&&window.branchrailBuilt("' + d["stamp"] + '");\n', argv)
            stamps.append(d["stamp"])
        self.assertEqual(len(set(stamps)), 9)              # written in 1 minute, and each diagram has a stamp of its own
        self.assertEqual(sorted(p.name for p in stamp_file.parent.iterdir()),
                         ["lock", "map.built.js", "map.html", "map.lock", "records-written", "tmp"])

    def test_the_stamp_does_not_change_with_the_minute_alone(self) -> None:
        """An open page shows a button for a new map only when what it shows has changed."""
        root = self.project()
        stamps = []
        for at in ("2026-11-06T09:30+09:00", "2026-11-06T09:31+09:00", "2026-11-06T17:45+09:00"):
            self.assertEqual(call(root, "now", "--at", at)[0], 0)
            stamps.append((self.held(root)["built"], self.held(root)["stamp"]))
        self.assertEqual([built for built, _ in stamps],
                         ["2026-11-06T09:30+09:00", "2026-11-06T09:31+09:00", "2026-11-06T17:45+09:00"])
        self.assertEqual(len({stamp for _, stamp in stamps}), 1)
        call(root, "now", "--at", "2026-11-09T09:00+09:00")       # days without a move are in the data: a new stamp
        self.assertNotEqual(self.held(root)["stamp"], stamps[0][1])

    def test_a_diagram_made_from_older_records_does_not_take_the_place_of_a_newer_one(self) -> None:
        """A command makes its diagram after it let the lock go. When another command writes and draws in that
        time, the diagram stays that of the later records. `now` reads the records outside the lock: the same."""
        root = self.project()
        page = diagram.page
        for first, later in ((["set", "A1", "doing", "--by", "取込01"], "A2"), (["now"], "D1-3")):
            with self.subTest(first=first[0]):
                written = []

                def page_and_a_write_meanwhile(template, content):
                    if not written:                  # the first page: that of the first command
                        written.append(None)
                        written[0] = call(root, "set", later, "doing", "--by", "取込01", "--at", T0)
                    return page(template, content)
                with mock.patch.object(diagram, "page", page_and_a_write_meanwhile):
                    code, out, err = call(root, *first, "--at", T0)
                self.assertEqual((code, err, written[0][0]), (0, "", 0))
                self.assertNotIn("図を作り直せませんでした", out)
                status = {i["id"]: i["status"] for i in self.held(root)["items"]}
                self.assertEqual(status[later], "doing")
        self.assertEqual(status["A1"], "doing")
        self.assertEqual(call(root, "build", "--at", T0)[1], "図: branchrail/_out/map.html\n")    # nothing between: written
        self.assertEqual(errors(root), [])

    @contextlib.contextmanager
    def hold_after_the_page(self, root: Path, name: str = store.LOCK_NAME):
        """diagram.page is replaced: when the diagram is made, another command takes the lock `name` until the end of
        the `with`."""
        page, held = diagram.page, []

        def page_and_hold(template, content):
            holder = open(root / "branchrail" / store.OUT_DIR / name, "a+b")
            self.assertTrue(store._os_lock(holder))
            held.append(holder)
            return page(template, content)
        try:
            with mock.patch.object(diagram, "page", page_and_hold):
                yield
        finally:
            for holder in held:
                store._os_unlock(holder)
                holder.close()

    def test_a_diagram_does_not_wait_for_a_command_that_writes_the_records(self) -> None:
        """The diagram has a lock of its own: while another command holds the lock of the records, `now`, a writing
        command and `build` make the diagram at once."""
        root = self.project()
        out = root / "branchrail" / "_out" / "map.html"
        for argv in (["set", "A1", "doing", "--by", "取込01", "--at", T0], ["now", "--at", T0], ["build", "--at", T0],
                     ["close", "--next", "次へ", "--carry", "A2", "--by", "取込01", "--at", T0]):
            before = out.read_bytes()
            with self.hold_after_the_page(root), mock.patch.object(store, "WAIT_SECONDS", 30):
                started = time.monotonic()
                code, said, err = call(root, *argv)
                took = time.monotonic() - started
            self.assertEqual((code, err), (0, ""), argv)
            self.assertLess(took, 10, argv)
            self.assertNotIn("図を作り直せませんでした", said, argv)
            if argv[0] != "set":
                self.assertIn("図: branchrail/_out/map.html", said.splitlines(), argv)
            if argv[0] in ("set", "close"):
                self.assertNotEqual(out.read_bytes(), before, argv)
        self.assertEqual(next(i for i in records.load(root).items if i.id == "A1").status, "doing")

    def test_build_waits_for_the_lock_of_the_map_and_stops_when_it_is_held_too_long(self) -> None:
        root = self.project()
        before = (root / "branchrail" / "_out" / "map.html").read_bytes()
        with self.hold_after_the_page(root, store.MAP_LOCK_NAME), \
                mock.patch.object(store, "WAIT_SECONDS", 0.3):
            started = time.monotonic()
            code, out, err = call(root, "build", "--at", T0)
            took = time.monotonic() - started
        lock = root / "branchrail" / store.OUT_DIR / store.MAP_LOCK_NAME
        self.assertEqual((code, out), (1, ""))
        self.assertGreaterEqual(took, 0.3)
        self.assertEqual(err.strip().splitlines()[-1],
                         f"中断しました。ほかのコマンドが、0 秒より長くロックを保持していました（{lock}）。"
                         "そのコマンドが終わった後に、branchrail build を実行してください")
        self.assertEqual((root / "branchrail" / "_out" / "map.html").read_bytes(), before)

    def test_close_makes_the_diagram_again_from_what_it_wrote(self) -> None:
        root = self.project()
        code, out, err = call(root, "close", "--next", "次へ", "--carry", "A2", "--by", "取込01",
                              "--at", "2026-11-06T17:00+09:00")
        self.assertEqual((code, out, err), (0, "セッション 取込01 を閉じました（完了）\n図: branchrail/_out/map.html\n", ""))
        held = self.held(root)
        sessions = {s["id"]: s for s in held["sessions"]}
        self.assertEqual((sessions["取込01"]["open"], sessions["取込01"]["ended"], sessions["画面01"]["open"]),
                         (False, "2026-11-06T17:00+09:00", True))
        self.assertEqual((held["built"], held["top"]["carried"], held["lang"]), ("2026-11-06T17:00+09:00", ["A2"], "ja"))
        code, out, _ = call(root, "close", "--next", "next", "--by", "画面01", "--at", "2026-11-06T18:00+09:00", lang="en")
        self.assertEqual(out.splitlines()[-1], "Map: branchrail/_out/map.html")

    def test_a_command_that_stops_leaves_the_diagram_as_it_was(self) -> None:
        root = self.project()
        before = snapshot(root / "branchrail" / "_out")
        self.assertEqual(stop_key(root, "set", "ZZ", "doing", "--by", "取込01"), "item-missing")
        self.assertEqual(snapshot(root / "branchrail" / "_out"), before)

    def test_a_command_reads_the_records_once_more_than_it_did_and_not_again_for_the_diagram(self) -> None:
        for number, argv in enumerate((["close", "--next", "次へ"], ["set", "A1", "doing"],
                                       ["ask", "A1", "出すか", "推奨は出さない"])):
            root = self.project(f"p{number}")
            with mock.patch.object(records, "load", wraps=records.load) as load, \
                    mock.patch.object(checks, "run", wraps=checks.run) as check:
                self.assertEqual(call(root, *argv, "--by", "取込01", "--at", "2026-11-06T17:00+09:00")[0], 0)
            # as they were, and as they will be: the diagram uses the second of each
            self.assertEqual((load.call_count, check.call_count), (2, 2), argv)

    def test_the_diagram_of_close_holds_what_the_check_finds_after_it(self) -> None:
        """2 sessions in progress in 1 branch are a warning. When 1 of them closes, the warning is gone, in the diagram too."""
        root = self.project()
        for item, session in (("A1", "取込01"), ("A2", "画面01")):
            self.assertEqual(call(root, "set", item, "doing", "--by", session, "--at", "2026-11-06T09:30+09:00")[0], 0)
        codes = lambda: [f.code for f in checks.run(records.load(root))]                               # noqa: E731
        self.assertEqual(codes(), ["sessions-parallel"])
        self.assertEqual(call(root, "close", "--next", "次へ", "--by", "取込01", "--at", "2026-11-06T17:00+09:00")[0], 0)
        held = self.held(root)
        self.assertEqual(codes(), [])
        self.assertEqual((held["findings"], held["check"]), ([], {"errors": 0, "warnings": 0}))
        # and the diagram of another command holds the warning that the command brings
        self.assertEqual(call(root, "start", "取込02", "続きを集める", "--at", "2026-11-06T17:10+09:00")[0], 0)
        self.assertEqual(call(root, "set", "A1", "doing", "--by", "取込02", "--at", "2026-11-06T17:20+09:00")[0], 0)
        self.assertEqual(codes(), ["sessions-parallel"])
        held = self.held(root)
        self.assertEqual(([f["code"] for f in held["findings"]], held["check"]),
                         (["sessions-parallel"], {"errors": 0, "warnings": 1}))

    def test_a_diagram_that_cannot_be_made_does_not_stop_close(self) -> None:
        root = self.project()
        missing = self.tmp / "no-template.html"
        with mock.patch.object(diagram, "TEMPLATE", missing):
            code, out, err = call(root, "close", "--next", "次へ", "--by", "取込01", "--at", "2026-11-06T17:00+09:00")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.splitlines(), ["セッション 取込01 を閉じました（完了）",
                                            f"図を作り直せませんでした: 図のひな形がありません: {missing.as_posix()}"])
        self.assertEqual(stop_key(root, "set", "A1", "done", "--by", "取込01"), "session-closed")
        with mock.patch.object(diagram, "data", side_effect=RuntimeError("broken")):
            code, out, err = call(root, "close", "--next", "次へ", "--by", "画面01", "--at", "2026-11-06T17:00+09:00")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.splitlines()[-1], "図を作り直せませんでした: RuntimeError: broken")
        with mock.patch.object(diagram.reading, "View", side_effect=RuntimeError("no view")):
            self.assertEqual(diagram.after(records.load(root), [], "en", None),
                             "The map was not made again: RuntimeError: no view")

    def test_a_diagram_that_cannot_be_made_does_not_stop_the_other_commands_and_is_said_in_1_line(self) -> None:
        root = self.project()
        missing = self.tmp / "no-template.html"
        with mock.patch.object(diagram, "TEMPLATE", missing):
            code, out, err = call(root, "set", "A1", "doing", "--by", "取込01", "--at", T0)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.splitlines(), ["A1 を「進行中」にしました（取込01）", "親の項目 A・S3 も「進行中」にしました",
                                            f"図を作り直せませんでした: 図のひな形がありません: {missing.as_posix()}"])
        self.assertEqual(next(i for i in records.load(root).items if i.id == "A1").status, "doing")
        with mock.patch.object(diagram, "data", side_effect=RuntimeError("broken")):
            code, out, err = call(root, "ask", "A1", "出すか", "推奨は出さない", "--by", "取込01", "--at", T0, lang="en")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.splitlines()[1:], ["The map was not made again: RuntimeError: broken"])
        self.assertEqual(next(i for i in records.load(root).items if i.id == "A1").status, "ask")
        with mock.patch.object(diagram.reading, "View", side_effect=RuntimeError("no view")):
            self.assertEqual(diagram.quietly(records.load(root), [], "en", None),
                             "The map was not made again: RuntimeError: no view")
        self.assertEqual(diagram.quietly(records.load(root), [], "en", None), "")

    def test_edit_touches_only_the_lines_it_is_about(self) -> None:
        root = self.project()
        path = root / "branchrail" / "items" / "A1.md"
        by_hand = ("---\nid: A1\ntitle: 文書を集める\nparent: \"[[A]]\"\nstatus: todo\nowner: someone\n---\n"
                   "\n手で書いた 1 行目。\n\n手で書いた続き。\n\n## Notes\n- 手で書いたメモ\n")
        path.write_text(by_hand, encoding="utf-8", newline="\n")
        for argv in (["edit", "A1", "--purpose", "直した 1 行目。", "--next", "次にすること", "--after", "A2", "--pick"],
                     ["set", "A1", "doing", "--by", "取込01", "--at", T0]):
            self.assertEqual(call(root, *argv)[0], 0)
        self.assertEqual(path.read_text(encoding="utf-8"), (
            "---\nid: A1\ntitle: 文書を集める\nparent: \"[[A]]\"\nstatus: doing\npick: one\nafter: [\"[[A2]]\"]\n"
            "next: 次にすること\nowner: someone\n---\n"
            "\n直した 1 行目。\n\n手で書いた続き。\n\n## Notes\n- 手で書いたメモ\n\n## History\n"
            f"- {T0} 取込01 doing\n"))
        call(root, "edit", "A1", "--no-pick", "--purpose", "")
        self.assertNotIn("pick", path.read_text(encoding="utf-8"))
        self.assertNotIn("直した 1 行目", path.read_text(encoding="utf-8"))

    def test_values_come_back_as_they_were_written(self) -> None:
        for text in ("名前", "a: b", "# 見出しのような名前", '"引用"', "'引用'", "[かっこ]", "- 箇条書き", "末尾のコロン:",
                     'a "b" c', "back\\slash", '"a\\b"', "2 つの案", "100%", "@someone", "a #b"):
            with self.subTest(text):
                self.assertEqual(records._unquote(forms.value(text)), text)
        self.assertEqual(forms.value("2 つの結果を混ぜる"), "2 つの結果を混ぜる")      # plain text stays plain
        self.assertEqual(forms.value("a\nb  c"), "a b c")

    def test_a_bar_in_a_recommendation_a_decision_or_a_reason_is_kept(self) -> None:
        """`|` separates the parts of a history line. Inside any text of the line it is written as the wide bar,
        so `show` prints what comes after it too."""
        root = self.project()
        for argv in (["ask", "A1", "どちらに | するか", "A にする | 2 倍速い"],
                     ["decide", "A1", "A を採る | B は後で"],
                     ["set", "A2", "dropped", "--why", "遅い | 1.9 秒"],
                     ["set", "D1-3", "hold", "--why", "幅は | 後で決める"]):
            self.assertEqual(call(root, *argv, "--by", "取込01", "--at", T0)[0], 0, argv)
        lines = [line for rel in ("items/A1.md", "items/A2.md", "items/D1-3.md")
                 for line in self.read(root, rel).splitlines() if line.startswith("- ")]
        self.assertEqual(lines, ["- 2026-11-06T09:00+09:00 取込01 ask | どちらに ｜ するか | A にする ｜ 2 倍速い",
                                 "- 2026-11-06T09:00+09:00 取込01 todo | A を採る ｜ B は後で",
                                 "- 2026-11-06T09:00+09:00 取込01 dropped | 遅い ｜ 1.9 秒",
                                 "- 2026-11-06T09:00+09:00 取込01 hold | 幅は ｜ 後で決める"])
        shown = "".join(call(root, "show", i)[1] for i in ("A1", "A2", "D1-3"))
        for text in ("A にする ｜ 2 倍速い", "A を採る ｜ B は後で", "遅い ｜ 1.9 秒", "幅は ｜ 後で決める"):
            self.assertIn(text, shown)
        self.assertEqual(errors(root), [])

    def test_the_settings_rename_a_status_that_is_always_there(self) -> None:
        """`[status]` gives the name people see: for a status of its own, and in place of the usual name."""
        root = self.project()
        (root / "branchrail" / "config.toml").write_text('lang = "ja"\n\n[status]\nhold = "あとで"\ndoing = "作業中"\nreview = "確認中"\n',
                                                       encoding="utf-8", newline="\n")
        for argv, said in ((["set", "A1", "hold", "--why", "後で決める"], "A1 を「あとで」にしました（取込01）"),
                           (["set", "A2", "review"], "A2 を「確認中」にしました（取込01）"),
                           (["set", "D1-3", "doing"], "D1-3 を「作業中」にしました（取込01）\n親の項目 D1・D・S3 も「作業中」にしました")):
            self.assertEqual(call(root, *argv, "--by", "取込01", "--at", T0)[1], said + "\n", argv)
        shown = call(root, "show", "A1")[1].splitlines()
        self.assertEqual(shown[0], "A1 文書を集める — あとで")
        self.assertEqual(shown[-1], "  2026-11-06 09:00 取込01 あとで｜後で決める")
        self.assertEqual(errors(root), [])

    def test_the_time_is_the_clock_of_this_computer(self) -> None:
        root = self.project()
        before = time.time()
        call(root, "set", "A1", "doing", "--by", "取込01")
        line = next(i for i in records.load(root).items if i.id == "A1").history[0]
        self.assertIsNotNone(records.parse_time(line.time))
        self.assertLess(abs(line.at.timestamp() - before), 120)


# ---------------------------------------------------------------- which session a line is written for

class DropEvidence(Temp):
    """`edit --drop-evidence` takes out evidence lines by the numbers that `show` and the check give them."""

    def three(self) -> Path:
        root = self.project()
        (root / "bench.md").write_text("1 回目 10 秒\n2 回目 20 秒\n3 回目 30 秒\n", encoding="utf-8", newline="\n")
        for n in (1, 2, 3):
            code, _, err = call(root, "edit", "A1", "--evidence", f"{n} 回目", "bench.md", f"{n} 回目 {n}0 秒")
            self.assertEqual((code, err), (0, ""))
        return root

    def texts(self, root: Path, item: str = "A1") -> list[str]:
        return [e.text for e in next(i for i in records.load(root).items if i.id == item).evidence]

    def test_the_numbers_are_those_that_show_gives_before_the_edit(self) -> None:
        root = self.three()
        lines = call(root, "show", "A1")[1].splitlines()
        at = lines.index("裏付け（3）")
        self.assertEqual(lines[at + 1:at + 4], ["  1. 1 回目（bench.md）", "  2. 2 回目（bench.md）", "  3. 3 回目（bench.md）"])
        self.assertEqual(call(root, "show", "A1", lang="en")[1].splitlines()[at + 1], "  1. 1 回目 (bench.md)")
        self.assertEqual(call(root, "edit", "A1", "--drop-evidence", "1", "3"), (0, "A1 を変更しました: evidence\n", ""))
        self.assertEqual(self.texts(root), ["2 回目 20 秒"])
        self.assertIn("  1. 2 回目（bench.md）", call(root, "show", "A1")[1].splitlines())

    def test_a_line_is_replaced_in_1_command(self) -> None:
        root = self.three()
        argv = ("edit", "A1", "--drop-evidence", "2", "2", "--evidence", "2 回目", "bench.md", "2 回目 20")
        self.assertEqual(call(root, *argv)[0], 0)
        self.assertEqual(self.texts(root), ["1 回目 10 秒", "3 回目 30 秒", "2 回目 20"])
        self.assertEqual(errors(root), [])

    def test_a_number_that_is_not_there_stops(self) -> None:
        root = self.three()
        before = snapshot(root / "branchrail", ("_out",))
        for raw in ("0", "4", "a", "-1", "1.5", ""):
            self.assertEqual(stop_key(root, "edit", "A1", "--drop-evidence", "1", raw), "drop-evidence-number", raw)
        self.assertEqual(stop_key(root, "edit", "A2", "--drop-evidence", "1"), "drop-evidence-none")
        self.assertEqual(stop_key(root, "edit", "取込01", "--drop-evidence", "1"), "edit-session")
        self.assertEqual(snapshot(root / "branchrail", ("_out",)), before)
        _, _, err = call(root, "edit", "A1", "--drop-evidence", "4")
        self.assertEqual(err, "中断しました。A1 に、裏付け 4 の行はありません。行の番号は 1〜3 です（branchrail show A1）\n")
        self.assertIn("--drop-evidence", call(root, "edit", "A1")[2])          # named among the fields to change

    def test_dropping_a_line_before_a_broken_line_does_not_stop(self) -> None:
        """The number is not what tells 1 error from another: the error of a line after the dropped one is not new."""
        root = self.three()
        (root / "bench.md").write_text("1 回目 10 秒\n", encoding="utf-8", newline="\n")
        self.assertEqual(len(errors(root)), 2)
        self.assertEqual(call(root, "edit", "A1", "--drop-evidence", "1")[0], 0)
        code, out, _ = call(root, "check")
        self.assertEqual(code, 1)
        self.assertIn("裏付け 1 の「2 回目 20 秒」が、出典 bench.md にありません（消すには: "
                      "`branchrail edit A1 --drop-evidence 1`）  [evidence-text]", out)
        self.assertIn("裏付け 2 の「3 回目 30 秒」が、出典 bench.md にありません（消すには: "
                      "`branchrail edit A1 --drop-evidence 2`）", out)
        self.assertIn("\"3 回目 30 秒\" of evidence line 2 is not in the source bench.md (to drop the line: "
                      "`branchrail edit A1 --drop-evidence 2`)", call(root, "check", lang="en")[1])
        self.assertEqual(call(root, "edit", "A1", "--drop-evidence", "1", "2")[0], 0)
        self.assertEqual(errors(root), [])

    def test_dropping_every_line_of_a_done_item_warns_and_takes_the_part_out(self) -> None:
        root = self.project()
        argv = ("set", "A1", "done", "--evidence", "12 分", "notes.md", "12 分 03 秒", "--by", "取込01")
        self.assertEqual(call(root, *argv)[0], 0)
        code, out, _ = call(root, "edit", "A1", "--drop-evidence", "1")
        self.assertEqual(code, 0)
        self.assertIn("この書き込みの後に、検査が表示した指摘:\n  branchrail/items/A1.md  完了なのに、裏付けの行がありません  "
                      "[evidence-none]", out)
        text = (root / "branchrail" / "items" / "A1.md").read_text(encoding="utf-8")
        self.assertNotIn("Evidence", text)
        self.assertIn("\n\n## History\n", text)

    def test_a_line_that_cannot_be_read_is_numbered_and_can_be_dropped(self) -> None:
        """Every line of the part is counted, as the records are read: also a line that is not in 3 parts. An empty
        line and a smaller heading are not counted."""
        root = self.three()
        path = root / "branchrail" / "items" / "A1.md"
        text = path.read_text(encoding="utf-8")
        text = text.replace("- 2 回目 | bench.md | 2 回目 20 秒\n", "- 2 回目 だけ\n\n### 3 回目\n")
        path.write_text(text, encoding="utf-8", newline="\n")
        _, out, _ = call(root, "check")
        self.assertIn("裏付け 2 の行が 3 つに分かれていません: - 2 回目 だけ（消すには: `branchrail edit A1 --drop-evidence 2`）",
                      out)
        lines = call(root, "show", "A1")[1].splitlines()
        self.assertEqual(lines[lines.index("裏付け（2）") + 1:][:2], ["  1. 1 回目（bench.md）", "  3. 3 回目（bench.md）"])
        self.assertEqual(call(root, "edit", "A1", "--drop-evidence", "2")[0], 0)
        self.assertEqual(errors(root), [])
        self.assertEqual(self.texts(root), ["1 回目 10 秒", "3 回目 30 秒"])
        self.assertIn("### 3 回目", path.read_text(encoding="utf-8"))
        self.assertEqual(call(root, "edit", "A1", "--drop-evidence", "2")[0], 0)      # the smaller heading is not a line
        self.assertEqual(self.texts(root), ["1 回目 10 秒"])


class EvidenceNumbers(Temp):
    """`set` and `edit` tell the AI when none of the numbers of the text for the diagram is in the source, and write
    the line all the same."""
    NOTE = ("注意: 裏付け {n} の「{label}」の数字（{numbers}）が、出典 {source} にありません。数字が書かれた文書を出典に"
            "してください（入れ替えるには: `branchrail edit {id} --drop-evidence {n} --evidence \"<図に出す文>\" "
            "<出典のファイル> \"<そのファイルにある文字列>\"`）。出典の行や字数を数えた数なら、このままでかまいません\n")

    def notes(self, out: str) -> list[str]:
        return [line for line in out.splitlines() if line.startswith(("注意: 裏付け", "Note: the numbers"))]

    def test_a_source_without_the_numbers_is_told_and_the_line_is_written(self) -> None:
        """The line of a source that only names the stage."""
        root = self.project()
        (root / "eval.md").write_text("# 段階 6 の評価\n\n使った結果をまとめる。\n", encoding="utf-8", newline="\n")
        argv = ("set", "A1", "done", "--evidence", "now 2,744→2,442 字", "eval.md", "段階 6 の評価", "--by", "取込01")
        code, out, err = call(root, *argv)
        self.assertEqual((code, err), (0, ""))
        self.assertIn(self.NOTE.format(n=1, label="now 2,744→2,442 字", numbers="2,744・2,442", source="eval.md",
                                       id="A1"), out)
        self.assertEqual(len(self.notes(out)), 1)
        item = next(i for i in records.load(root).items if i.id == "A1")
        self.assertEqual((item.status, [e.text for e in item.evidence]), ("done", ["段階 6 の評価"]))
        self.assertEqual(errors(root), [])
        code, out, _ = call(root, "edit", "A1", "--evidence", "3 行", "eval.md", "使った結果", lang="en")
        self.assertEqual(code, 0)
        self.assertIn("Note: the numbers of evidence line 2 \"3 行\" (3) are not in the source eval.md. Cite a "
                      "document that has the numbers (to replace the line: `branchrail edit A1 --drop-evidence 2 "
                      "--evidence \"<text for the map>\" <source file> \"<text that is in that file>\"`). If they "
                      "were counted from the source, such as its lines or characters, leave the line as it is\n", out)

    def test_a_number_anywhere_in_the_source_is_enough(self) -> None:
        """The numbers are looked for in the whole source, not in the text quoted: the label of a table is quoted,
        and the numbers are in the table. 1 number of several is enough, and `,` is not compared."""
        root = self.project()
        (root / "bench.md").write_text("## テスト\n\n| 件数 | 秒 |\n|---|---|\n| 658 | 1000 |\n",
                                       encoding="utf-8", newline="\n")
        for label in ("テスト 658 件", "658 件・973 秒", "1,000 秒", "テスト 658 件（12-02）"):
            code, out, err = call(root, "edit", "A1", "--evidence", label, "bench.md", "## テスト")
            self.assertEqual((code, err, self.notes(out)), (0, "", []), label)
        (root / "bench.md").write_text("## テスト\n\n1,000 秒\n", encoding="utf-8", newline="\n")
        code, out, _ = call(root, "edit", "A2", "--evidence", "1000 秒", "bench.md", "テスト")
        self.assertEqual((code, self.notes(out)), (0, []))

    def test_what_is_not_a_number_is_not_looked_for(self) -> None:
        """A commit, a date, an item ID, a time, and a run next to a letter are not numbers: a label with only those
        is not told, as the source need not have them."""
        self.assertEqual(commands.numbers_in("コミット a1b2c3d・2026-11-05・B2-1・12:30・C3・版 0.1.0・v2"), [])
        self.assertEqual(commands.numbers_in("now 2,744→2,442 字。出力の 1.5〜5.5%、658件, 12."),
                         ["2,744", "2,442", "1.5", "5.5", "658", "12"])
        self.assertEqual(commands.numbers_in("3 回・3 回"), ["3"])
        root = self.project()
        code, out, _ = call(root, "edit", "A1", "--evidence", "B2-1 を 2026-11-05 12:30 に（a1b2c3d）", "notes.md",
                            "測った値")
        self.assertEqual((code, self.notes(out)), (0, []))

    def test_the_number_of_the_line_is_the_one_show_gives_after_the_edit(self) -> None:
        root = self.project()
        for n in (1, 2, 3):
            self.assertEqual(call(root, "edit", "A1", "--evidence", f"{n}2 分", "notes.md", "12 分")[0], 0)
        code, out, _ = call(root, "edit", "A1", "--drop-evidence", "1", "--evidence", "40 分", "notes.md", "測った値",
                            "--evidence", "12 分", "notes.md", "03 秒")
        self.assertEqual(code, 0)
        self.assertEqual([line.split(" の「")[0] for line in self.notes(out)], ["注意: 裏付け 3"])
        lines = call(root, "show", "A1")[1].splitlines()
        self.assertEqual(lines[lines.index("裏付け（4）") + 3], "  3. 40 分（notes.md）")

    def test_a_line_that_stops_or_has_no_source_is_not_told(self) -> None:
        """The check says what is wrong with them: the text is not in the source, or the source is not there."""
        root = self.project()
        code, out, err = call(root, "set", "A1", "done", "--evidence", "now 2,744 字", "eval.md", "段階 6",
                              "--by", "取込01")
        self.assertEqual((code, self.notes(out + err)), (1, []))
        self.assertIn("[evidence-source]", err)
        code, out, err = call(root, "edit", "A1", "--evidence", "now 2,744 字", "notes.md", "段階 6")
        self.assertEqual((code, self.notes(out + err)), (1, []))
        self.assertIn("[evidence-text]", err)


class CurrentSession(Temp):
    def session_of(self, root: Path, item: str) -> str:
        return next(i for i in records.load(root).items if i.id == item).history[-1].session

    def test_a_conversation_writes_for_the_session_it_started(self) -> None:
        root = self.project()                       # 取込01 and 画面01 are in progress in the same working place
        for talk, session in (("talk-1", "検索01"), ("talk-2", "検索02"), ("talk-3", "検索03")):
            self.assertEqual(call(root, "start", session, "同じフォルダの会話", "--at", T0, talk=talk)[0], 0)
        for talk, session, item in (("talk-2", "検索02", "A1"), ("talk-1", "検索01", "A2"), ("talk-3", "検索03", "D1")):
            self.assertEqual(call(root, "set", item, "doing", "--at", T0, talk=talk)[0], 0)
            self.assertEqual(self.session_of(root, item), session)
        self.assertEqual(stop_key(root, "start", "検索04", "2 つ目", talk="talk-1"), "session-already")

    def test_a_conversation_that_did_not_start_a_session_is_stopped(self) -> None:
        root = self.project()
        before = snapshot(root)
        self.assertEqual(stop_key(root, "set", "A1", "doing", talk="talk-new"), "session-not-started")
        self.assertEqual(stop_key(root, "close", "--next", "次へ", talk="talk-new"), "session-not-started")
        self.assertEqual(snapshot(root), before)
        _, _, err = call(root, "set", "A1", "doing", talk="talk-new")
        self.assertIn("（進行中: 取込01, 画面01）", err)

    def test_by_goes_on_with_a_session_and_is_remembered(self) -> None:
        root = self.project()
        self.assertEqual(call(root, "set", "A1", "doing", "--by", "画面01", "--at", T0, talk="talk-new")[0], 0)
        self.assertEqual(call(root, "set", "A2", "doing", "--at", T0, talk="talk-new")[0], 0)
        self.assertEqual(self.session_of(root, "A2"), "画面01")

    def test_after_close_the_conversation_can_start_the_next_session(self) -> None:
        root = self.project()
        call(root, "start", "検索01", "1 つ目", "--at", T0, talk="talk-1")
        self.assertEqual(call(root, "close", "--next", "次へ", "--at", T0, talk="talk-1")[0], 0)
        self.assertEqual(stop_key(root, "set", "A1", "doing", talk="talk-1"), "session-not-started")
        self.assertEqual(call(root, "start", "検索02", "2 つ目", "--at", T0, talk="talk-1")[0], 0)
        self.assertEqual(call(root, "set", "A1", "doing", "--at", T0, talk="talk-1")[0], 0)
        self.assertEqual(self.session_of(root, "A1"), "検索02")

    def test_a_lost_list_of_conversations_costs_one_by(self) -> None:
        root = self.project()
        call(root, "start", "検索01", "1 つ目", "--at", T0, talk="talk-1")
        (root / "branchrail" / "_out" / "conversations.json").unlink()
        self.assertEqual(stop_key(root, "set", "A1", "doing", talk="talk-1"), "session-not-started")
        self.assertEqual(call(root, "set", "A1", "doing", "--by", "検索01", "--at", T0, talk="talk-1")[0], 0)
        self.assertEqual(call(root, "set", "A2", "doing", "--at", T0, talk="talk-1")[0], 0)

    def test_without_a_conversation_the_working_place_decides(self) -> None:
        root = self.project()
        self.assertEqual(stop_key(root, "set", "A1", "doing"), "session-many-here")       # 取込01 and 画面01
        call(root, "close", "--next", "次へ", "--by", "画面01", "--at", T0)
        self.assertEqual(call(root, "set", "A1", "doing", "--at", T0)[0], 0)              # 1 left: that one
        self.assertEqual(self.session_of(root, "A1"), "取込01")
        call(root, "close", "--next", "次へ", "--at", T0)
        self.assertEqual(stop_key(root, "set", "A2", "doing"), "session-none-here")       # none left

    def test_a_session_of_another_working_place_is_not_taken(self) -> None:
        root = self.project()
        for name in ("取込01", "画面01"):
            path = root / "branchrail" / "sessions" / f"{name}.md"
            path.write_text(path.read_text(encoding="utf-8").replace("worktree: proj", "worktree: elsewhere"),
                            encoding="utf-8", newline="\n")
        self.assertEqual(stop_key(root, "set", "A1", "doing"), "session-none-here")

    def test_closing_another_session_with_by_keeps_the_own_one(self) -> None:
        root = self.project()
        call(root, "start", "検索01", "自分のセッション", "--at", T0, talk="talk-1")
        call(root, "start", "検索02", "別の会話のセッション", "--at", T0, talk="talk-2")
        self.assertEqual(call(root, "close", "--next", "次へ", "--by", "画面01", "--at", T0, talk="talk-1")[0], 0)
        self.assertEqual(call(root, "close", "--next", "次へ", "--by", "検索02", "--at", T0, talk="talk-1")[0], 0)
        self.assertEqual(call(root, "set", "A1", "doing", "--at", T0, talk="talk-1")[0], 0)
        self.assertEqual(self.session_of(root, "A1"), "検索01")
        talks = json.loads((root / "branchrail" / "_out" / "conversations.json").read_text(encoding="utf-8"))
        self.assertEqual(talks, {"talk-1": {"proj": "検索01"}})        # nothing points to a closed session
        self.assertEqual(stop_key(root, "set", "A2", "doing", talk="talk-2"), "session-not-started")

    def test_the_file_of_conversations_of_the_old_form_is_read(self) -> None:
        root = self.project()
        path = root / "branchrail" / "sessions" / "画面01.md"
        path.write_text(path.read_text(encoding="utf-8").replace("worktree: proj", "worktree: elsewhere"),
                        encoding="utf-8", newline="\n")
        call(root, "start", "検索05", "閉じたセッション", "--at", T0, talk="talk-5")
        call(root, "close", "--next", "次へ", "--at", T0, talk="talk-5")
        talks = root / "branchrail" / "_out" / "conversations.json"
        talks.write_text('{"talk-1": "取込01", "talk-2": "画面01", "talk-3": "無い01", "talk-5": "検索05"}\n',
                         encoding="utf-8")
        self.assertEqual(call(root, "set", "A1", "doing", "--at", T0, talk="talk-1")[0], 0)
        self.assertEqual(self.session_of(root, "A1"), "取込01")
        self.assertIn("現在のセッション: 取込01", call(root, "now", talk="talk-1")[1])
        self.assertEqual(stop_key(root, "set", "A2", "doing", talk="talk-2"), "session-elsewhere")
        for talk in ("talk-3", "talk-5"):                  # a session that is not there, and one that is closed
            self.assertEqual(stop_key(root, "set", "A2", "doing", talk=talk), "session-not-started")
        self.assertEqual(call(root, "start", "検索01", "新しい会話", "--at", T0, talk="talk-4")[0], 0)
        self.assertEqual(json.loads(talks.read_text(encoding="utf-8")),
                         {"talk-1": {"proj": "取込01"}, "talk-2": {"elsewhere": "画面01"}, "talk-5": {"proj": "検索05"},
                          "talk-4": {"proj": "検索01"}})


@unittest.skipUnless(GIT, "git is not installed")
class HelperInItsOwnPlace(Temp):
    """A helper that Claude Code starts in a working place of its own has the conversation ID of the one that started it.

    The working place is made where Claude Code makes it: in `.claude/worktrees/` of the first working place.
    """
    USES_GIT = True

    def setUp(self) -> None:
        super().setUp()
        patcher = mock.patch.object(backup, "backup", return_value="same")      # backups have their own tests
        patcher.start()
        self.addCleanup(patcher.stop)
        self.root = self.project()
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "config", "user.name", "tester")
        git(self.root, "config", "user.email", "tester@example.invalid")
        (self.root / ".gitignore").write_text("branchrail/\n.claude/\n", encoding="utf-8", newline="\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "first")
        git(self.root, "worktree", "add", "-q", ".claude/worktrees/agent-1", "-b", "worktree-agent-1")
        self.helper = self.root / ".claude" / "worktrees" / "agent-1"

    def session_of(self, item: str) -> str:
        return next(i for i in records.load(self.root).items if i.id == item).history[-1].session

    def test_the_helper_writes_for_a_session_of_its_own(self) -> None:
        root, helper = self.root, self.helper
        self.assertEqual(call(root, "start", "検索01", "元の会話", "--at", T0, talk="talk-1")[0], 0)
        self.assertEqual(call(helper, "start", "補助01", "案を作る", "--at", T0, talk="talk-1")[0], 0)
        self.assertEqual(stop_key(helper, "start", "補助02", "2 つ目", talk="talk-1"), "session-already")
        self.assertEqual(call(helper, "set", "A1", "doing", "--at", T0, talk="talk-1")[0], 0)
        self.assertEqual(call(root, "set", "A2", "doing", "--at", T0, talk="talk-1")[0], 0)
        self.assertEqual((self.session_of("A1"), self.session_of("A2")), ("補助01", "検索01"))
        self.assertIn("現在のセッション: 補助01", call(helper, "now", talk="talk-1")[1])
        self.assertIn("現在のセッション: 検索01", call(root, "now", talk="talk-1")[1])
        session = next(s for s in records.load(root).sessions if s.id == "補助01")
        self.assertEqual((session.worktree, session.branch), (".claude/worktrees/agent-1", "worktree-agent-1"))
        self.assertEqual(call(helper, "close", "--next", "選ばれたら取り込む", "--at", T0, talk="talk-1")[0], 0)
        self.assertEqual(call(root, "set", "D1", "doing", "--at", T0, talk="talk-1")[0], 0)
        self.assertEqual(self.session_of("D1"), "検索01")
        talks = json.loads((root / "branchrail" / "_out" / "conversations.json").read_text(encoding="utf-8"))
        self.assertEqual(talks, {"talk-1": {"proj": "検索01"}})

    def test_a_conversation_that_moves_to_another_place_is_told_where_its_session_is(self) -> None:
        root, helper = self.root, self.helper
        call(root, "start", "検索01", "元の会話", "--at", T0, talk="talk-1")
        before = snapshot(root / "branchrail")
        self.assertEqual(stop_key(helper, "set", "A1", "doing", talk="talk-1"), "session-elsewhere")
        self.assertEqual(snapshot(root / "branchrail"), before)
        _, _, err = call(helper, "set", "A1", "doing", talk="talk-1")
        self.assertIn("ワークツリー proj で、セッション 検索01 の中にいます。続けるときは、--by 検索01 を付けてください", err)
        self.assertIn("このワークツリー（.claude/worktrees/agent-1）", err)
        self.assertEqual(call(helper, "set", "A1", "doing", "--by", "検索01", "--at", T0, talk="talk-1")[0], 0)
        self.assertEqual(call(helper, "set", "A2", "doing", "--at", T0, talk="talk-1")[0], 0)
        self.assertEqual(self.session_of("A2"), "検索01")

    LEFT = ("ワークツリー .claude/worktrees/agent-1 に、コミットしていないファイルが {} 個あります（{}）。このままでは、"
            "ワークツリーを削除する git worktree remove がエラーで終了します。案の変更はコミットし、"
            "git が追跡しない成果物の元のファイルは、成果物のフォルダへ移し、作り直せるファイルは削除してください")

    def left(self, folder: Path, session: str, *argv: str, lang: str = "ja") -> list[str]:
        """The lines of `close` about files left in a working place."""
        code, out, err = call(folder, "close", "--next", "選ばれたら取り込む", "--by", session, "--at", T0, *argv,
                              talk="talk-1", lang=lang)
        self.assertEqual((code, err), (0, ""))
        return [line for line in out.splitlines() if "git worktree remove" in line]

    def test_close_names_the_files_that_would_stop_the_tidying_up(self) -> None:
        """`git worktree remove` stops on changed and untracked files. Files that git ignores do not stop it."""
        root, helper = self.root, self.helper
        (root / ".git" / "info" / "exclude").write_text("*.log\n", encoding="utf-8")     # every working place reads it
        cases = (("changed, untracked and ignored", {"notes.md": "書き換えた\n", "__pycache__/app.pyc": "",
                                                     "結果.txt": "12 分\n", "run.log": ""},
                  [3, "notes.md・__pycache__/・結果.txt"]),
                 ("more than 5", {f"{name}.txt": "" for name in "abcdefg"}, [7, "a.txt・b.txt・c.txt・d.txt・e.txt・ほか 2 個"]))
        for number, (name, files, said) in enumerate(cases, start=1):
            with self.subTest(name):
                call(helper, "start", f"補助0{number}", "案を作る", "--at", T0, talk="talk-1")
                for path, text in files.items():
                    (helper / path).parent.mkdir(exist_ok=True)
                    (helper / path).write_text(text, encoding="utf-8")
                self.assertEqual(self.left(helper, f"補助0{number}"), [self.LEFT.format(*said)])
                git(helper, "checkout", "--", "notes.md")
                git(helper, "clean", "-fdq")
        call(helper, "start", "補助03", "名前を変える", "--at", T0, talk="talk-1")
        git(helper, "mv", "notes.md", "memo.md")             # moved: the new name only
        self.assertEqual(self.left(helper, "補助03"), [self.LEFT.format(1, "memo.md")])
        call(helper, "start", "補助04", "英語", "--at", T0, talk="talk-1")
        self.assertEqual(self.left(helper, "補助04", lang="en"), [
            "Files not committed in the worktree .claude/worktrees/agent-1: 1 (memo.md). As they are, "
            "git worktree remove stops when the worktrees are removed. Commit the changes of the alternative, "
            "move the sources of artifacts that git does not track into the artifacts folder, "
            "and delete the files that can be made again"])
        call(helper, "start", "補助05", "元の会話が閉じる", "--at", T0, talk="talk-2")
        self.assertEqual(self.left(root, "補助05"), [self.LEFT.format(1, "memo.md")])     # the place of the session

    def test_close_says_nothing_when_the_working_place_can_be_tidied_up(self) -> None:
        root, helper = self.root, self.helper
        (root / ".git" / "info" / "exclude").write_text("*.log\n", encoding="utf-8")
        call(helper, "start", "補助01", "案を作る", "--at", T0, talk="talk-1")
        (helper / "notes.md").write_text("書き換えた\n", encoding="utf-8")
        git(helper, "commit", "-qam", "案")                  # committed: the branch keeps it
        (helper / "run.log").write_text("", encoding="utf-8")
        self.assertEqual(self.left(helper, "補助01"), [])
        (root / "draft.txt").write_text("", encoding="utf-8")      # the first working place is not tidied up
        call(root, "start", "検索01", "元の会話", "--at", T0, talk="talk-1")
        self.assertEqual(self.left(root, "検索01"), [])


class PlacesMadeDuringASession(Temp):
    """A working place that is made while a session is in progress, and that no session runs in
    (the AI of the session starts a helper of Claude Code in a working place of its own), is part of the work of that
    session. The check passes over it until the session is closed, and `close` names it."""
    USES_GIT = True
    NOTICE = ("このセッションの間に作ったワークツリーのうち、どのセッションも作業していないものが {} 個残っています（{}）。"
              "この後の検査は、これらを「記録にないワークツリー」として表示します。変更をマージしたものと不要なものは、"
              "次のコマンドを実行して削除してください: git worktree remove <ワークツリーのフォルダ>")

    def setUp(self) -> None:
        super().setUp()
        patcher = mock.patch.object(backup, "backup", return_value="same")      # backups have their own tests
        patcher.start()
        self.addCleanup(patcher.stop)
        self.root = self.tmp / "proj"
        new_repo(self.root)
        (self.root / ".gitignore").write_text("branchrail/\n.claude/\n", encoding="utf-8", newline="\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "first")
        for argv in (["init", "--goal", "在庫を 1 枚の画面で見られるようにする。"], ["add", "S3", "画面", "--id", "D"],
                     ["add", "D", "並べ替えを直す"], ["add", "D", "検索を直す"]):
            self.assertEqual(call(self.root, *argv)[0], 0, argv)

    def place(self, name: str, made: str = "") -> str:
        """A working place where Claude Code makes one for a helper. `made`: when git made it, if not now."""
        git(self.root, "worktree", "add", "-q", f".claude/worktrees/{name}", "-b", f"worktree-{name}")
        if made:
            made_at(self.root / ".claude" / "worktrees" / name, made)
        return f".claude/worktrees/{name}"

    def unrecorded(self) -> list[str]:
        return sorted(f.path for f in outside.drift(records.load(self.root)) if f.code == "worktree-unrecorded")

    def start(self, session: str, at: str = T0, talk: str = "talk-1") -> None:
        self.assertEqual(call(self.root, "start", session, "直す", "--at", at, talk=talk)[0], 0)

    def close(self, talk: str = "talk-1", lang: str = "ja") -> list[str]:
        """The lines of `close` about working places to tidy up."""
        code, out, err = call(self.root, "close", "--next", "取り込む", "--at", "2026-11-06T12:00+09:00",
                              talk=talk, lang=lang)
        self.assertEqual((code, err), (0, ""))
        return [line for line in out.splitlines() if "git worktree remove" in line]

    def test_a_helper_place_is_passed_over_until_the_session_that_made_it_is_closed(self) -> None:
        self.start("元01")
        running = self.place("agent-1")
        git(self.root, "worktree", "lock", "--reason", "claude agent agent-1 (pid 4242)", running)
        committed = self.place("agent-2")
        merged = self.place("agent-3")
        for name in (committed, merged):
            (self.root / name / "fix.py").write_text("x = 1\n", encoding="utf-8")
            git(self.root / name, "add", "-A")
            git(self.root / name, "commit", "-q", "-m", "直した")
        git(self.root, "merge", "-q", "--ff-only", "worktree-agent-3")
        self.assertEqual(self.unrecorded(), [])                     # while 元01 goes on
        self.assertNotIn("worktree-unrecorded", call(self.root, "check")[1])
        self.assertEqual(self.close(), [self.NOTICE.format(3, "・".join((running, committed, merged)))])
        self.assertEqual(self.unrecorded(), [running, committed, merged])

    def test_a_place_made_before_the_session_started_is_found(self) -> None:
        before = self.place("agent-1", made="2026-11-06T08:59:59+09:00")
        same = self.place("agent-2", made="2026-11-06T09:00:30+09:00")     # the start is written to the minute
        self.start("元01")
        self.assertEqual(self.unrecorded(), [before])
        self.assertEqual(self.close(), [self.NOTICE.format(1, same)])
        self.assertEqual(self.unrecorded(), [before, same])

    def test_a_place_made_while_no_session_was_in_progress_is_found(self) -> None:
        self.start("元01")
        self.close()
        between = self.place("agent-1", made="2026-11-06T12:30+09:00")
        self.assertEqual(self.unrecorded(), [between])                 # 元01 is closed
        self.start("元02", at="2026-11-06T13:00+09:00")
        self.assertEqual(self.unrecorded(), [between])                 # 元02 started after it was made
        code, out, _ = call(self.root, "close", "--next", "続ける", "--at", "2026-11-06T14:00+09:00", talk="talk-1")
        self.assertEqual((code, [line for line in out.splitlines() if "git worktree remove" in line]), (0, []))

    def test_a_place_made_while_2_sessions_were_in_progress_stays_with_the_one_left(self) -> None:
        self.start("元01")
        self.start("別01", at="2026-11-06T09:30+09:00", talk="talk-2")
        made = self.place("agent-1", made="2026-11-06T10:00+09:00")
        self.assertEqual(self.close(talk="talk-2"), [])                # 元01 goes on: the place is still its work
        self.assertEqual(self.unrecorded(), [])
        self.assertEqual(self.close(), [self.NOTICE.format(1, made)])
        self.assertEqual(self.unrecorded(), [made])

    def test_a_place_whose_time_cannot_be_read_is_found(self) -> None:
        self.start("元01")
        made = self.place("agent-1")
        (self.root / made / ".git").unlink()            # git for Windows hides it: a hidden file cannot be written over
        (self.root / made / ".git").write_text("not the place of git\n", encoding="utf-8")
        self.assertEqual(self.unrecorded(), [made])
        self.assertEqual(self.close(), [])

    def test_a_place_that_a_session_ran_in_is_not_named(self) -> None:
        self.start("元01")
        helper = self.place("agent-1")
        self.assertEqual(call(self.root / helper, "start", "補助01", "案", "--at", T0, talk="talk-3")[0], 0)
        self.assertEqual(call(self.root / helper, "close", "--next", "取り込む", "--at", T0, talk="talk-3")[0], 0)
        self.assertEqual(self.close(), [])
        self.assertEqual(self.unrecorded(), [])

    def test_close_names_5_and_counts_the_rest_in_english(self) -> None:
        self.start("元01")
        made = [self.place(f"agent-{n}") for n in range(1, 7)]
        self.assertEqual(self.close(lang="en"), [
            f"6 worktrees made during this session, where no session ran, are still there ({', '.join(made[:5])}, "
            "1 more). From now on the check shows them as worktrees not in the records. Remove those whose "
            "changes are merged and those not needed: git worktree remove <its folder>"])


class ParentAfterTheMerge(Temp):
    """When the last alternative is finished, the line that points to the parent says to finish it
    after the merge and the tidying up while a working place or a branch of an alternative is left.

    Positive controls: the working place of the alternative is there; it is gone, and its branch is not merged.
    Negative controls: the branch is merged; an item that is not one to choose 1 of, with the working place there.
    """
    USES_GIT = True

    def setUp(self) -> None:
        super().setUp()
        patcher = mock.patch.object(backup, "backup", return_value="same")      # backups have their own tests
        patcher.start()
        self.addCleanup(patcher.stop)
        self.root = self.project()
        new_repo_here = (["init", "-q", "-b", "main"], ["config", "user.name", "tester"],
                         ["config", "user.email", "tester@example.invalid"])
        for argv in new_repo_here:
            git(self.root, *argv)
        (self.root / ".gitignore").write_text("branchrail/\n.claude/\n", encoding="utf-8", newline="\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "first")
        git(self.root, "worktree", "add", "-q", ".claude/worktrees/agent-1", "-b", "worktree-agent-1")
        self.helper = self.root / ".claude" / "worktrees" / "agent-1"

    LEFT = ("D1 の下の項目が、すべて完了か中止になりました。案のワークツリーかブランチが残っているので、マージと削除の後に、"
            "D1 を完了にするか（branchrail set D1 done --evidence …）、次にすることを変更してください（branchrail edit D1 --next …）")
    PLAIN = ("{} の下の項目が、すべて完了か中止になりました。{} を完了にするか（branchrail set {} done --evidence …）、"
             "次にすることを変更してください（branchrail edit {} --next …）")
    EVIDENCE = ("--evidence", "12 分", "notes.md", "測った値は 12 分 03 秒")

    def finish(self, item_id: str, lang: str = "ja") -> list[str]:
        """Set the item to done again from the first working place. The lines about the items above it."""
        for argv in (["set", item_id, "doing"], ["set", item_id, "done", *self.EVIDENCE]):
            code, out, err = call(self.root, *argv, "--by", "画面01", "--at", T0, lang=lang)
            self.assertEqual((code, err), (0, ""), argv)
        return [line for line in out.splitlines() if "の下の項目" in line or "Every item under" in line]

    def test_the_parent_is_finished_after_the_merge_and_the_tidying_up(self) -> None:
        root, helper = self.root, self.helper
        self.assertEqual(call(helper, "start", "補助01", "案を作る", "--at", T0, talk="talk-1")[0], 0)
        self.assertEqual(call(helper, "set", "D1-1", "doing", "--at", T0, talk="talk-1")[0], 0)
        self.assertEqual(call(helper, "close", "--next", "選ばれたら取り込む", "--at", T0, talk="talk-1")[0], 0)
        git(root, "worktree", "add", "-q", ".claude/worktrees/agent-3", "-b", "worktree-agent-3")   # the one not taken
        dropped = root / ".claude" / "worktrees" / "agent-3"
        (dropped / "notes.md").write_text("採らない案\n", encoding="utf-8")
        git(dropped, "commit", "-qam", "採らない案")
        self.assertEqual(call(dropped, "start", "補助03", "別の案", "--at", T0, talk="talk-3")[0], 0)
        self.assertEqual(call(dropped, "set", "D1-2", "doing", "--at", T0, talk="talk-3")[0], 0)
        self.assertEqual(call(dropped, "close", "--next", "選ばれたら取り込む", "--at", T0, talk="talk-3")[0], 0)
        for argv in (["set", "D1-2", "dropped", "--why", "採らない"], ["set", "D1-3", "dropped", "--why", "要らない"]):
            self.assertEqual(call(root, *argv, "--by", "画面01", "--at", T0)[0], 0)
        self.assertEqual(self.finish("D1-1"), [self.LEFT])          # the working place is there (its branch is merged)
        english = self.finish("D1-1", lang="en")
        self.assertEqual(english, ["Every item under D1 is now done or dropped. A worktree or a branch of an "
                                   "alternative is left, so after the merge and the removal, finish D1 "
                                   "(branchrail set D1 done --evidence ...), or change what to do next on it "
                                   "(branchrail edit D1 --next ...)"])
        (helper / "notes.md").write_text("案の変更\n", encoding="utf-8")
        git(helper, "commit", "-qam", "案")
        git(root, "worktree", "remove", "--force", str(helper))
        git(root, "worktree", "remove", "--force", str(dropped))      # its branch stays, as the guide says
        self.assertEqual(self.finish("D1-1"), [self.LEFT])         # the branch of the one taken is not merged
        git(root, "merge", "-q", "worktree-agent-1")
        git(root, "branch", "-q", "other", "worktree-agent-1")             # a branch that no alternative was tried on
        git(root, "worktree", "add", "-q", ".claude/worktrees/agent-2", "other")
        other = root / ".claude" / "worktrees" / "agent-2"
        (other / "notes.md").write_text("ほかの作業\n", encoding="utf-8")
        git(other, "commit", "-qam", "ほか")
        self.assertEqual(call(other, "start", "補助02", "取り出す", "--at", T0, talk="talk-2")[0], 0)
        self.assertEqual(call(other, "set", "A1", "doing", "--at", T0, talk="talk-2")[0], 0)
        self.assertEqual(self.finish("D1-1"), [self.PLAIN.format(*["D1"] * 4)])   # the branch not taken is not counted

    def test_an_item_that_is_not_one_to_choose_from_is_pointed_to_as_before(self) -> None:
        root, helper = self.root, self.helper
        self.assertEqual(call(helper, "start", "補助01", "取り出す", "--at", T0, talk="talk-1")[0], 0)
        self.assertEqual(call(helper, "set", "A1", "doing", "--at", T0, talk="talk-1")[0], 0)
        self.assertEqual(call(helper, "close", "--next", "続ける", "--at", T0, talk="talk-1")[0], 0)
        self.assertEqual(call(root, "set", "A2", "dropped", "--why", "要らない", "--by", "画面01", "--at", T0)[0], 0)
        self.assertEqual(self.finish("A1"), [self.PLAIN.format(*["A"] * 4)])


class UnknownCommand(Temp):
    """A command that Branchrail does not have: after the error, 1 line names the commands that find items."""

    def run_main(self, *argv: str, computer: str = "en_US.UTF-8") -> tuple[object, list[str]]:
        err = io.StringIO()
        env = {"LC_ALL": "", "LC_MESSAGES": "", "LANG": computer}
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as stop:
            branchrail.main(list(argv))
        return stop.exception.code, err.getvalue().splitlines()

    JA = "項目を探すときは branchrail now <枝の ID>、1 つの項目を読むときは branchrail show <ID> を実行してください"
    EN = "To look for an item, run branchrail now <branch ID>. To read 1 item, run branchrail show <ID>"

    def test_the_line_is_in_the_language_of_the_records(self) -> None:
        root = self.project()
        empty = self.tmp / "empty"
        empty.mkdir()
        for argv, computer, line in ((["list", "--root", str(root)], "en_US.UTF-8", self.JA),
                                     (["list", "D1", "--root", str(root), "--lang", "en"], "ja_JP.UTF-8", self.EN),
                                     (["items", f"--root={root}", "--lang=en"], "ja_JP.UTF-8", self.EN),
                                     (["list", "--root", str(empty)], "ja_JP.UTF-8", self.JA),
                                     (["list", "--root", str(empty)], "en_US.UTF-8", self.EN),
                                     (["list", "--root"], "ja_JP.UTF-8", self.JA)):
            with self.subTest(argv=argv, computer=computer):
                code, err = self.run_main(*argv, computer=computer)
                self.assertEqual(code, 2)
                self.assertIn("invalid choice", err[-2])
                self.assertEqual(err[-1], line)

    def test_other_errors_of_the_command_line_have_no_such_line(self) -> None:
        root = self.project()
        for argv in ([], ["show", "--root", str(root)], ["set", "A1"], ["--root", str(root)], ["-h"]):
            with self.subTest(argv=argv):
                _, err = self.run_main(*argv)
                self.assertNotIn(self.JA, err)
                self.assertNotIn(self.EN, err)


class Proposals(Temp):
    """`add --ask`: an item that is proposed waits for the user from the moment it is added."""

    def item(self, root: Path, item_id: str):
        return next(i for i in records.load(root).items if i.id == item_id)

    def test_a_proposed_item_waits_and_goes_to_todo_when_decided(self) -> None:
        root = self.project()
        code, out, err = call(root, "add", "S3", "検索の速さを測る", "--ask", "足すか", "推奨は足す。1 秒を超える質問が 12 件ある",
                              "--by", "取込01", "--at", T0)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.splitlines()[:2], ["S3-1 を S3 の下に追加しました: 検索の速さを測る", "S3-1 を判断待ちにしました（取込01）"])
        item = self.item(root, "S3-1")
        self.assertEqual((item.status, [h.raw for h in item.history]),
                         ("ask", [f"{T0} 取込01 ask | 足すか | 推奨は足す。1 秒を超える質問が 12 件ある"]))
        self.assertEqual(errors(root), [])
        self.assertIn("S3-1 検索の速さを測る — 質問: 足すか／推奨は足す。1 秒を超える質問が 12 件ある", call(root, "now")[1])
        self.assertEqual(call(root, "decide", "S3-1", "足す", "--by", "取込01", "--at", T0)[0], 0)
        self.assertEqual(self.item(root, "S3-1").status, "todo")

    def test_an_item_added_without_ask_does_not_wait(self) -> None:
        root = self.project()
        code, out, _ = call(root, "add", "S3", "検索の速さを測る", "--at", T0)
        self.assertEqual(code, 0)
        self.assertNotIn("判断待ち", out)
        item = self.item(root, "S3-1")
        self.assertEqual((item.status, item.history), ("todo", []))


class WorkBelow(Temp):
    """`set`: work that begins below an item begins the item too, and finishing an item points at what may be out of date."""

    EVIDENCE = ("--evidence", "12 分", "notes.md", "測った値は 12 分 03 秒")

    def item(self, root: Path, item_id: str):
        return next(i for i in records.load(root).items if i.id == item_id)

    def run_all(self, root: Path, *argvs: list[str], lang: str = "ja") -> list[str]:
        """The lines that the last command printed."""
        for argv in argvs:
            code, out, err = call(root, *argv, "--by", "取込01", "--at", T0, lang=lang)
            self.assertEqual((code, err), (0, ""), argv)
        return out.splitlines()

    def test_the_items_above_that_are_todo_begin_with_the_first_work_below(self) -> None:
        root = self.project()
        out = self.run_all(root, ["set", "A1", "doing"])
        self.assertEqual(out, ["A1 を「進行中」にしました（取込01）", "親の項目 A・S3 も「進行中」にしました"])
        for item_id in ("A", "S3"):
            self.assertEqual((self.item(root, item_id).status, [h.raw for h in self.item(root, item_id).history]),
                             ("doing", [f"{T0} 取込01 doing | A1"]), item_id)
        self.assertEqual(self.run_all(root, ["set", "A2", "done", *self.EVIDENCE])[1:2], [])     # nothing above is todo
        self.assertEqual(errors(root), [])

    def test_only_todo_is_changed_and_the_items_above_it_still_begin(self) -> None:
        root = self.project()
        out = self.run_all(root, ["set", "A", "hold", "--why", "後で"], ["set", "A1", "done", *self.EVIDENCE])
        self.assertEqual(out[:2], ["A1 を「完了」にしました（取込01）", "親の項目 S3 も「進行中」にしました"])
        self.assertEqual([self.item(root, i).status for i in ("A", "S3", "S4")], ["hold", "doing", "todo"])

    def test_dropping_or_holding_an_item_begins_nothing_above_it(self) -> None:
        root = self.project()
        for argv in (["set", "A1", "dropped", "--why", "要らない"], ["set", "A2", "hold", "--why", "後で"]):
            self.assertNotIn("上の", "\n".join(self.run_all(root, argv)))
        self.assertEqual([self.item(root, i).status for i in ("A", "S3")], ["todo", "todo"])

    def test_finishing_an_item_names_the_next_steps_that_name_it(self) -> None:
        root = self.project()
        self.run_all(root, ["edit", "A2", "--next", "A1 の結果を見てから決める"],
                     ["edit", "D1-3", "--next", "A10 と A1-1 は別の項目"])
        out = self.run_all(root, ["set", "A1", "done", *self.EVIDENCE])
        self.assertEqual(out[2:], ["A2 の次にすることに A1 が書いてあります。古くなっていれば、次のコマンドを実行して変更してください: "
                                   "branchrail edit A2 --next \"<次にすること>\""])
        self.assertEqual(self.item(root, "A2").next, "A1 の結果を見てから決める")          # the records are not changed

    def test_the_last_finished_child_names_its_parent(self) -> None:
        root = self.project()
        self.assertEqual(self.run_all(root, ["set", "A1", "done", *self.EVIDENCE])[2:], [])
        out = self.run_all(root, ["set", "A2", "dropped", "--why", "要らない"])
        self.assertEqual(out[1:], ["A の下の項目が、すべて完了か中止になりました。A を完了にするか（branchrail set A done --evidence …）、"
                                   "次にすることを変更してください（branchrail edit A --next …）"])
        self.assertEqual(self.item(root, "A").status, "doing")

    def test_pick_names_the_next_steps_that_name_a_dropped_alternative(self) -> None:
        root = self.project()
        out = self.run_all(root, ["edit", "D1-3", "--next", "D1-2 の形に合わせる"], ["ask", "D1", "どちらにするか", "推奨は 2 行"],
                           ["pick", "D1", "2 行にする", "--keep", "D1-1", "--drop", "D1-2"])
        self.assertEqual(out[1:], ["D1-3 の次にすることに D1-2 が書いてあります。古くなっていれば、次のコマンドを実行して変更してください: "
                                   "branchrail edit D1-3 --next \"<次にすること>\""])

    def test_the_alternative_that_is_done_moves_what_to_do_next_to_the_end_of_its_parent(self) -> None:
        """The steps after the choice (merge, measure again) stay on the item to choose 1 of.
        Positive control: a taken alternative is done, and the parent had a text, and then one with no text."""
        root = self.project()
        self.run_all(root, ["edit", "D1-1", "--next", "ブランチを取り込み、行を測り直す"])
        out = self.run_all(root, ["set", "D1-1", "done", *self.EVIDENCE])
        self.assertIn("D1-1 の次にすることを、D1 の次にすることの後ろに移しました: ブランチを取り込み、行を測り直す", out)
        d1 = self.item(root, "D1")
        self.assertEqual((d1.next, d1.next_by), ("案を比べる D1-1 から: ブランチを取り込み、行を測り直す", "取込01"))
        self.assertEqual(self.item(root, "D1-1").next, "")
        english = self.project("english")
        self.run_all(english, ["edit", "D1", "--next", ""], ["edit", "D1-2", "--next", "Merge the branch"])
        out = self.run_all(english, ["set", "D1-2", "done", *self.EVIDENCE], lang="en")
        self.assertIn("What to do next on D1-2 was moved to the end of what to do next on D1: Merge the branch", out)
        self.assertEqual(self.item(english, "D1").next, "D1-2 から: Merge the branch")     # the records are in Japanese

    def test_nothing_is_moved_from_a_dropped_alternative_an_item_that_is_not_one_or_to_a_finished_parent(self) -> None:
        """Negative controls: a dropped alternative, a child of an item that is not one to choose from, an alternative
        with nothing to do next, a parent that is finished, and a `done` that writes what to do next itself."""
        root = self.project()
        self.run_all(root, ["edit", "D1-1", "--next", "採らない案の手順"], ["edit", "A1", "--next", "表を読む"],
                     ["set", "D1-1", "dropped", "--why", "要らない"], ["set", "A1", "done", *self.EVIDENCE],
                     ["set", "D1-3", "done", *self.EVIDENCE])
        self.assertEqual((self.item(root, "D1").next, self.item(root, "A").next), ("案を比べる", ""))
        self.run_all(root, ["edit", "D1-2", "--next", "取り込む"])
        out = self.run_all(root, ["set", "D1-2", "done", "--next", "後で見る", *self.EVIDENCE])
        self.assertEqual((self.item(root, "D1").next, self.item(root, "D1-2").next), ("案を比べる", "後で見る"))
        self.assertNotIn("後ろに移した", "\n".join(out))
        other = self.project("finished")
        self.run_all(other, ["edit", "D1-1", "--next", "取り込む"], ["set", "D1", "done", *self.EVIDENCE],
                     ["set", "D1-1", "done", *self.EVIDENCE])
        self.assertEqual(self.item(other, "D1").next, "")

    def test_without_git_the_parent_of_the_alternatives_is_pointed_to_as_before(self) -> None:
        """Without git there are no working places and no branches to look at, also when a session
        has the name of a branch in its record (records copied from a project with git)."""
        root = self.project()
        path = root / "branchrail" / "sessions" / "画面01.md"
        path.write_text(path.read_text(encoding="utf-8").replace("branch:", "branch: alt", 1), encoding="utf-8",
                        newline="\n")
        for argv in (["set", "D1-1", "doing"], ["set", "D1-2", "dropped", "--why", "採らない"],
                     ["set", "D1-3", "dropped", "--why", "要らない"]):
            self.assertEqual(call(root, *argv, "--by", "画面01", "--at", T0)[0], 0, argv)
        code, out, err = call(root, "set", "D1-1", "done", *self.EVIDENCE, "--by", "画面01", "--at", T0)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("D1 の下の項目が、すべて完了か中止になりました。D1 を完了にするか", out)

    def test_an_id_is_found_as_a_whole_word(self) -> None:
        """Not in a path, a file name or a link: those cases are the same as for `now`."""
        for item_id, text, found in (("S3-10", "先に S3-10を終える", True), ("S3-1", "先に S3-10 を終える", False),
                                     ("S3-1", "S3-1-2 の後", False), ("A1", "（A1）", True), ("A1", "BA1 と A1x", False),
                                     ("2", "段階 2 の後", False), ("A1", "A1. Then A2", True),
                                     ("A1", "branchrail/artifacts/A1 を見る", False), ("A1", "A1/表.md を読む", False),
                                     ("A1", "A1.md を読む", False), ("A1", "[[A1]] を読む", False)):
            self.assertEqual(commands._named(item_id, text), found, (item_id, text))

    def test_the_items_whose_next_step_names_a_finished_item_are_in_1_line(self) -> None:
        """2 items name A1, in 1 line with the ID to write left to the AI. D1-1 names A1 only in the
        place of an artifact (negative control)."""
        root = self.project()
        self.run_all(root, ["edit", "A2", "--next", "A1 の結果を見てから決める"],
                     ["edit", "D1-3", "--next", "A1 と同じ形で出す"],
                     ["edit", "D1-1", "--next", "branchrail/artifacts/A1/ の表を写す"])
        out = self.run_all(root, ["set", "A1", "done", *self.EVIDENCE])
        self.assertEqual(out[2:], ["A2・D1-3 の次にすることに A1 が書いてあります。古くなっていれば、次のコマンドを実行して変更してください: "
                                   "branchrail edit <ID> --next \"<次にすること>\""])


class DecideAsked(Temp):
    """`decide` and `pick` with --asked: the user decided a question of the conversation. 1 command writes the line of
    the question and the line of the decision, at the same time.

    Positive controls: the 2 lines are written, for `decide` and for `pick`. Negative controls: without --asked,
    a question is still needed, and the stop says how to write it with the decision.
    """

    def item(self, root: Path, item_id: str):
        return next(i for i in records.load(root).items if i.id == item_id)

    def test_decide_writes_the_question_and_the_decision(self) -> None:
        root = self.project()
        self.assertEqual(call(root, "set", "A1", "doing", "--by", "取込01", "--at", T0)[0], 0)
        code, out, err = call(root, "decide", "A1", "表は取らない", "--asked", "表の中の文字も取るか", "推奨は取らない。6 件しかない",
                              "--by", "取込01", "--at", "2026-11-06T09:10+09:00")
        self.assertEqual((code, err, out.splitlines()[0]), (0, "", "質問と決定を記録しました。A1 は「進行中」のままです（取込01）"))
        item = self.item(root, "A1")
        self.assertEqual((item.status, [h.raw for h in item.history][1:]), ("doing", [
            "2026-11-06T09:10+09:00 取込01 ask | 表の中の文字も取るか | 推奨は取らない。6 件しかない",
            "2026-11-06T09:10+09:00 取込01 doing | 表は取らない"]))
        self.assertEqual(errors(root), [])
        self.assertEqual([f.code for f in checks.run(records.load(root))], [])

    def test_pick_writes_the_question_and_the_decision(self) -> None:
        root = self.project()
        code, _, err = call(root, "pick", "D1", "2 行の案を採る", "--keep", "D1-1", "--drop", "D1-2",
                            "--asked", "どちらの案にするか", "推奨は 2 行", "--by", "画面01", "--at", T0)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual([h.raw for h in self.item(root, "D1").history],
                         [f"{T0} 画面01 ask | どちらの案にするか | 推奨は 2 行", f"{T0} 画面01 todo | 2 行の案を採る"])
        self.assertEqual(self.item(root, "D1-2").status, "dropped")

    def test_without_asked_the_stop_says_how_to_write_the_question_with_the_decision(self) -> None:
        root = self.project()
        _, _, err = call(root, "decide", "A1", "決めた", "--by", "取込01", "--at", T0)
        self.assertIn("ユーザーがすでに決めたなら、次のコマンドを実行して質問と一緒に書いてください: branchrail decide A1 … --asked", err)
        _, _, err = call(root, "pick", "D1", "決めた", "--keep", "D1-1", "--by", "取込01", "--at", T0, lang="en")
        self.assertIn("write the question with it: branchrail pick D1 ... --asked", err)
        self.assertEqual(self.item(root, "A1").history, [])

    def finish_a1(self, root: Path) -> None:
        argv = ("set", "A1", "done", "--evidence", "12 分", "notes.md", "12 分 03 秒", "--by", "取込01", "--at", T0)
        self.assertEqual(call(root, *argv)[0], 0)

    def test_a_done_item_takes_the_decision_and_stays_done(self) -> None:
        """What was decided after the work is 1 command, not `set doing`, `decide`, `set done`.
        The status, the evidence and the other fields stay; the decision is in the recent decisions of the diagram."""
        root = self.project()
        self.finish_a1(root)
        path = root / "branchrail" / "items" / "A1.md"
        before = path.read_text(encoding="utf-8")
        code, out, err = call(root, "decide", "A1", "選ばなかった見た目を消す", "--asked", "使わない見た目を消すか",
                              "推奨は消す。図に 2 つ並ぶ", "--by", "取込01", "--at", "2026-11-06T09:10+09:00")
        self.assertEqual((code, err, out.splitlines()[0]), (0, "", "質問と決定を記録しました。A1 は「完了」のままです（取込01）"))
        after = path.read_text(encoding="utf-8")
        self.assertEqual(after, before + "- 2026-11-06T09:10+09:00 取込01 ask | 使わない見た目を消すか | 推奨は消す。図に 2 つ並ぶ\n"
                                          "- 2026-11-06T09:10+09:00 取込01 done | 選ばなかった見た目を消す\n")
        item = self.item(root, "A1")
        self.assertEqual((item.status, [(e.label, e.source, e.text) for e in item.evidence]),
                         ("done", [("12 分", "notes.md", "12 分 03 秒")]))
        self.assertEqual([f.code for f in checks.run(records.load(root))], [])
        d = Writes.held(self, root)
        self.assertEqual((d["top"]["ask"], next(i["status"] for i in d["items"] if i["id"] == "A1")), ([], "done"))
        self.assertEqual([(c["id"], c["text"]) for c in d["decisions"]], [("A1", "選ばなかった見た目を消す")])

    def test_pick_on_a_done_parent_keeps_it_done(self) -> None:
        root = self.project()
        for argv in (["set", "D1-1", "done", "--evidence", "12 分", "notes.md", "12 分 03 秒"],
                     ["set", "D1", "done", "--evidence", "12 分", "notes.md", "12 分 03 秒"]):
            self.assertEqual(call(root, *argv, "--by", "画面01", "--at", T0)[0], 0, argv)
        code, _, err = call(root, "pick", "D1", "色の案は消す", "--drop", "D1-2", "--asked", "残った案を消すか", "推奨は消す",
                            "--by", "画面01", "--at", T0)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual((self.item(root, "D1").status, self.item(root, "D1-2").status), ("done", "dropped"))
        self.assertEqual(errors(root), [])

    def test_a_dropped_item_and_a_question_on_a_done_item_still_stop(self) -> None:
        """Positive controls: a dropped item would show the decision as the reason it was dropped, and `ask` would
        show a done item as waiting. The stop of `ask` says how to write it in 1 command."""
        root = self.project()
        self.finish_a1(root)
        self.assertEqual(call(root, "set", "A2", "dropped", "--why", "要らない", "--by", "取込01", "--at", T0)[0], 0)
        before = snapshot(root)
        self.assertEqual(stop_key(root, "decide", "A2", "決めた", "--asked", "戻すか", "推奨は戻さない", "--by", "取込01"),
                         "ask-finished")
        _, _, err = call(root, "ask", "A1", "消すか", "推奨は消す", "--by", "取込01")
        self.assertIn("branchrail decide A1 \"<決めたこと>\" --asked \"<質問>\" \"<推奨と理由>\"", err)
        self.assertIn("項目は「完了」のまま", err)
        _, _, err = call(root, "ask", "A1", "消すか", "推奨は消す", "--by", "取込01", lang="en")
        self.assertIn("branchrail decide A1 \"<what was decided>\" --asked", err)
        self.assertEqual(snapshot(root), before)


class CloseNext(Temp):
    """`close`: the only alternative that a session tried gets the handover as what to do next, when nothing is written
    there yet. What is written there is kept, and 1 line shows how to change it. Other items that the session updated
    and did not finish are named in 1 line, and they are not changed.

    Positive controls: 1 alternative is written; 1 that has its steps keeps them and is told; 2 alternatives and an
    item that is not one are named.
    Negative controls: finished and carried items are not named, and the alternatives that were not tried keep theirs.
    """

    NEXT = "案の画面を見せて選んでもらう"
    CHECK = ("このセッションが更新した、終わっていない項目: {}。古くなった「次にすること」は、次のコマンドを実行して変更してください: "
             "branchrail edit <ID> --next \"<次にすること>\"")

    def item(self, root: Path, item_id: str):
        return next(i for i in records.load(root).items if i.id == item_id)

    def run_all(self, root: Path, session: str, *argvs: list[str], lang: str = "ja") -> list[str]:
        """The lines that the last command printed."""
        for argv in argvs:
            code, out, err = call(root, *argv, "--by", session, "--at", T0, lang=lang)
            self.assertEqual((code, err), (0, ""), argv)
        return out.splitlines()

    def test_the_only_alternative_of_the_session_gets_the_handover(self) -> None:
        root = self.project()
        out = self.run_all(root, "画面01", ["set", "D1-1", "doing"], ["close", "--next", self.NEXT])
        self.assertEqual(self.item(root, "D1-1").next, self.NEXT)
        self.assertEqual(out[1:-1], ["案 D1-1 の次にすることも、引き継ぎの次にすることにしました"])     # D1 and D began from it
        self.assertEqual(self.item(root, "D1-2").next, "")
        english = self.project("english")
        out = self.run_all(english, "画面01", ["set", "D1-2", "doing"], ["close", "--next", "Show them"], lang="en")
        self.assertEqual(out[1:-1], ["What to do next on the alternative D1-2 is now the same as the handover"])

    def test_the_steps_written_on_the_alternative_are_kept_and_the_line_shows_how_to_change_them(self) -> None:
        steps = "1. 案の画面を作る 2. 2 つの幅で写す 3. 重なりを数える"
        root = self.project()
        out = self.run_all(root, "画面01", ["set", "D1-1", "doing", "--next", steps], ["close", "--next", self.NEXT])
        self.assertEqual((self.item(root, "D1-1").next, self.item(root, "D1-1").next_by), (steps, "画面01"))
        self.assertEqual(out[1:-1], ["案 D1-1 の次にすることは、書いてあったので、そのままにしました。引き継ぎの文にするには、"
                                     "次のコマンドを実行してください: "
                                     "branchrail edit D1-1 --next \"<次にすること>\""])      # and it is not named again
        english = self.project("english")
        out = self.run_all(english, "画面01", ["set", "D1-2", "doing", "--next", "Make the page"],
                           ["close", "--next", "Show them"], lang="en")
        self.assertEqual(self.item(english, "D1-2").next, "Make the page")
        self.assertEqual(out[1:-1], ["What to do next on the alternative D1-2 was written already, and it was kept. "
                                     "To make it the handover: branchrail edit D1-2 --next \"<what to do next>\""])

    def test_the_steps_that_another_session_wrote_are_replaced_with_the_handover(self) -> None:
        """The steps written when the alternative was added, before its session began its work.
        Positive control: added with steps by 1 session, tried and closed by another. The steps were the writer's."""
        steps = "2 つの幅で写す。作業場所は proj-two、進め方は 3 節"
        root = self.project()
        self.run_all(root, "取込01", ["add", "D1", "番号を付ける", "--option", "--next", steps])
        self.assertEqual((self.item(root, "D1-4").next, self.item(root, "D1-4").next_by), (steps, "取込01"))
        out = self.run_all(root, "画面01", ["set", "D1-4", "doing"], ["close", "--next", self.NEXT])
        self.assertEqual((self.item(root, "D1-4").next, self.item(root, "D1-4").next_by), (self.NEXT, "画面01"))
        self.assertEqual(out[1:-1], ["案 D1-4 の次にすることは、ほかのセッションが書いた文だったので、引き継ぎの次にすることで置き換えました"])
        english = self.project("english")
        out = self.run_all(english, "取込01", ["edit", "D1-2", "--next", "Make the page"], lang="en")
        out = self.run_all(english, "画面01", ["set", "D1-2", "doing"], ["close", "--next", "Show them"], lang="en")
        self.assertEqual(self.item(english, "D1-2").next, "Show them")
        self.assertEqual(out[1:-1], ["What to do next on the alternative D1-2 was written by another session, and it was "
                                     "replaced with the handover"])

    def test_steps_whose_writer_is_not_known_are_kept(self) -> None:
        """Negative controls: written where 2 sessions are in progress and none is named, and written by hand without
        the field (records written before it). `close` keeps them, as it did before the field."""
        steps = "1. 案の画面を作る 2. 2 つの幅で写す"
        root = self.project()
        self.assertEqual(call(root, "edit", "D1-1", "--next", steps)[0], 0)       # 2 sessions here: not known
        path = root / "branchrail" / "items" / "D1-1.md"
        self.assertNotIn("next_by", path.read_text(encoding="utf-8"))
        out = self.run_all(root, "画面01", ["set", "D1-1", "doing"], ["close", "--next", self.NEXT])
        self.assertEqual(self.item(root, "D1-1").next, steps)
        self.assertEqual(out[1:-1], ["案 D1-1 の次にすることは、書いてあったので、そのままにしました。引き継ぎの文にするには、"
                                     "次のコマンドを実行してください: "
                                     "branchrail edit D1-1 --next \"<次にすること>\""])
        self.run_all(root, "取込01", ["edit", "D1-2", "--next", steps])
        path = root / "branchrail" / "items" / "D1-2.md"
        path.write_text(path.read_text(encoding="utf-8").replace("next_by: 取込01\n", ""), encoding="utf-8", newline="\n")
        self.assertEqual(call(root, "start", "画面02", "画面の続き", "--at", T0)[0], 0)
        out = self.run_all(root, "画面02", ["set", "D1-2", "doing"], ["close", "--next", self.NEXT])
        self.assertEqual((self.item(root, "D1-2").next, out[1].startswith("案 D1-2 の次にすることは、書いてあった")),
                         (steps, True))

    def test_an_emptied_next_step_leaves_no_writer(self) -> None:
        """When `set` finishes an item, or `pick` drops it, what to do next is emptied, and so is its writer. The same when
        `set --next ""` empties it in a session that is known."""
        root = self.project()
        self.run_all(root, "画面01", ["edit", "D1-1", "--next", "画面を作る"], ["edit", "D1-2", "--next", "色を決める"],
                     ["edit", "D1-3", "--next", "幅を決める"], ["set", "D1-3", "doing", "--next", ""],
                     ["set", "D1-1", "done", "--evidence", "12 分", "notes.md", "測った値は 12 分 03 秒"],
                     ["ask", "D1", "どちらにするか", "推奨は 2 行"], ["pick", "D1", "2 行にする", "--drop", "D1-2"])
        for item_id in ("D1-1", "D1-2", "D1-3"):
            text = (root / "branchrail" / "items" / f"{item_id}.md").read_text(encoding="utf-8")
            self.assertIn("\nnext:\n", text, item_id)
            self.assertNotIn("next_by", text, item_id)

    def test_2_alternatives_and_an_item_that_is_not_one_are_named_and_not_changed(self) -> None:
        root = self.project()
        out = self.run_all(root, "画面01", ["set", "D1-1", "doing"], ["set", "D1-2", "doing"], ["close", "--next", self.NEXT])
        self.assertEqual(out[1:-1], [self.CHECK.format("D1-1・D1-2")])
        self.assertEqual([self.item(root, i).next for i in ("D1-1", "D1-2")], ["", ""])
        out = self.run_all(root, "取込01", ["set", "A1", "doing", "--next", "表を読む"], ["close", "--next", self.NEXT])
        self.assertEqual((out[1:-1], self.item(root, "A1").next), ([self.CHECK.format("A1")], "表を読む"))

    def test_finished_and_carried_items_are_not_named(self) -> None:
        root = self.project()
        out = self.run_all(root, "取込01", ["set", "A1", "done", "--evidence", "12 分", "notes.md", "測った値は 12 分 03 秒"],
                           ["close", "--next", self.NEXT, "--carry", "A2"])
        self.assertEqual(out[1:-1], [])
        out = self.run_all(root, "画面01", ["close", "--next", self.NEXT, "--carry", "D1-3"])     # it only carried D1-3
        self.assertEqual((out[1:-1], self.item(root, "D1-3").next), ([], ""))


class PlaceValues(unittest.TestCase):
    """What the records hold for a working place: the first one by its folder name, another by its path from it."""

    def setUp(self) -> None:
        first = Path(tempfile.gettempdir()).resolve() / "main" / "task"
        self.places = [locate.WorkingPlace(first, "main"),
                       locate.WorkingPlace(first.parent.parent / "a" / "task", "task-a"),
                       locate.WorkingPlace(first.parent.parent / "b" / "task", "task-b"),
                       locate.WorkingPlace(first / "task", "inside"),
                       locate.WorkingPlace(first / ".claude" / "worktrees" / "agent-1", "worktree-agent-1")]

    def test_no_2_working_places_have_the_same_value(self) -> None:
        values = [locate.place_value(p.top, self.places) for p in self.places]
        self.assertEqual(values, ["task", "../../a/task", "../../b/task", "./task", ".claude/worktrees/agent-1"])
        self.assertEqual(len(set(values)), len(values))
        self.assertEqual(locate.place_value(self.places[0].top, []), "task")           # without git: the name

    def test_a_working_place_on_another_drive_has_its_whole_path(self) -> None:
        with mock.patch.object(locate.os.path, "relpath", side_effect=ValueError):
            self.assertEqual(locate.place_value(self.places[1].top, self.places), self.places[1].top.as_posix())

    def test_a_value_of_the_older_form_is_read_as_the_1_working_place_with_that_name(self) -> None:
        read = {name: locate.old_names(self.places).get(name, name)
                for name in ("task", "agent-1", "../../a/task", "missing")}
        self.assertEqual(read, {"task": "task", "agent-1": ".claude/worktrees/agent-1",
                                "../../a/task": "../../a/task", "missing": "missing"})
        self.assertEqual(locate.old_names([]), {})
        top = self.places[0].top.parent.parent
        two = [*self.places, locate.WorkingPlace(top / "c" / "word", "c"), locate.WorkingPlace(top / "d" / "word", "d")]
        self.assertNotIn("word", locate.old_names(two))                     # 2 working places have that name
        one = [self.places[0], locate.WorkingPlace(top / "a" / "task", "task-a")]
        self.assertEqual(locate.old_names(one), {})              # the name of the first one stays the first one

    def test_a_folder_without_git_by_its_name_or_by_its_path_from_the_folder_of_the_records(self) -> None:
        """Records in the folder: its name. Records outside it, that other folders may share: a path with a `/`."""
        top = self.places[0].top.parent.parent
        shared = top / "shared" / "branchrail"
        values = [locate.folder_value(folder, records_dir) for folder, records_dir in (
            (top / "x" / "app", shared), (top / "y" / "app", shared), (top / "shared" / "tools", shared),
            (top / "x" / "app", top / "x" / "app" / "branchrail"), (top / "x" / "app", top / "x" / "app" / "docs" / "recs"))]
        self.assertEqual(values, ["../x/app", "../y/app", "./tools", "app", "app"])
        with mock.patch.object(locate.os.path, "relpath", side_effect=ValueError):          # on another drive
            self.assertEqual(locate.folder_value(top / "x" / "app", shared), (top / "x" / "app").as_posix())


@unittest.skipUnless(GIT, "git is not installed")
class PlacesWithTheSameName(Temp):
    """Working places whose folders end in the same name: the first one `main/task`, and `a/task` and `b/task`."""
    USES_GIT = True

    def setUp(self) -> None:
        super().setUp()
        patcher = mock.patch.object(backup, "backup", return_value="same")      # backups have their own tests
        patcher.start()
        self.addCleanup(patcher.stop)
        self.root = self.tmp / "main" / "task"
        new_repo(self.root)
        (self.root / ".gitignore").write_text("branchrail/\n", encoding="utf-8", newline="\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "first")
        for argv in (["init", "--goal", "検索を作る。"],
                     *(["edit", f"S{n}", "--purpose", f"ステップ {n} で達成すること。"] for n in range(1, 5)),
                     ["add", "S3", "取り込み", "--id", "A"], ["add", "A", "文書を集める"], ["add", "A", "文字を取り出す"]):
            code, _, err = call(self.root, *argv)
            self.assertEqual(code, 0, f"{argv}: {err}")
        self.a, self.b = self.tmp / "a" / "task", self.tmp / "b" / "task"
        for place, branch in ((self.a, "task-a"), (self.b, "task-b")):
            git(self.root, "worktree", "add", "-q", str(place), "-b", branch)
            made_at(place)

    def session_of(self, item: str) -> str:
        return next(i for i in records.load(self.root).items if i.id == item).history[-1].session

    def places(self) -> dict[str, str]:
        return {s.id: s.worktree for s in records.load(self.root).sessions}

    def unrecorded(self) -> list[str]:
        return sorted(f.path for f in outside.drift(records.load(self.root)) if f.code == "worktree-unrecorded")

    def test_1_conversation_writes_for_the_session_it_started_in_each_working_place(self) -> None:
        for place, session in ((self.root, "元01"), (self.a, "案a"), (self.b, "案b")):
            self.assertEqual(call(place, "start", session, "同じ会話", "--at", T0, talk="talk-1")[0], 0, session)
        self.assertEqual(self.places(), {"元01": "task", "案a": "../../a/task", "案b": "../../b/task"})
        for place, item, session in ((self.b, "A1", "案b"), (self.a, "A2", "案a"), (self.root, "A", "元01")):
            self.assertEqual(call(place, "set", item, "doing", "--at", T0, talk="talk-1")[0], 0, item)
            self.assertEqual(self.session_of(item), session)
        self.assertEqual(stop_key(self.b, "start", "案b2", "2 つ目", talk="talk-1"), "session-already")

    def test_without_a_conversation_each_working_place_takes_its_own_session(self) -> None:
        for place, session in ((self.a, "案a"), (self.b, "案b")):
            self.assertEqual(call(place, "start", session, "会話なし", "--at", T0, "--by", session)[0], 0)
        self.assertEqual(call(self.b, "set", "A1", "doing", "--at", T0)[0], 0)
        self.assertEqual(self.session_of("A1"), "案b")
        self.assertEqual(stop_key(self.root, "set", "A2", "doing"), "session-none-here")

    def test_a_session_of_the_first_working_place_is_not_taken_for_one_of_another(self) -> None:
        """The name of a folder is read as the path of the folder only without git."""
        self.assertEqual(call(self.root, "start", "元01", "元の作業", "--at", T0)[0], 0)
        self.assertEqual(stop_key(self.a, "set", "A1", "doing"), "session-none-here")
        self.assertEqual(call(self.a, "start", "案a", "a の案", "--at", T0)[0], 0)
        self.assertEqual(call(self.a, "set", "A1", "doing", "--at", T0)[0], 0)
        self.assertEqual(self.session_of("A1"), "案a")

    def test_a_working_place_that_no_session_ran_in_is_found_when_the_first_one_has_its_name(self) -> None:
        self.assertEqual(call(self.root, "start", "元01", "元の作業", "--at", T0)[0], 0)
        self.assertEqual(self.unrecorded(), ["../../a/task", "../../b/task"])
        self.assertEqual(call(self.a, "start", "案a", "a の案", "--at", T0)[0], 0)
        self.assertEqual(self.unrecorded(), ["../../b/task"])

    def test_a_folder_named_like_the_records_is_said_for_each_working_place(self) -> None:
        for place in (self.a, self.b):
            (place / "branchrail" / "artifacts").mkdir(parents=True)
            (place / "branchrail" / "artifacts" / "画面.txt").write_text("成果物\n", encoding="utf-8")
        found = [f for f in outside.drift(records.load(self.root)) if f.code == "records-elsewhere"]
        self.assertEqual(sorted(f.path for f in found), ["../../a/task/branchrail", "../../b/task/branchrail"])
        self.assertEqual(sorted(f.args["name"] for f in found), ["../../a/task", "../../b/task"])

    def test_records_of_the_older_form_are_read_as_before(self) -> None:
        """A session file and the file of conversations that hold the name of the folder only."""
        word = self.tmp / "proj-word"
        git(self.root, "worktree", "add", "-q", str(word), "-b", "word")
        self.assertEqual(call(word, "start", "単語01", "単語で探す", "--at", T0, talk="talk-1")[0], 0)
        path = self.root / "branchrail" / "sessions" / "単語01.md"
        text = path.read_text(encoding="utf-8")
        self.assertIn("worktree: ../../proj-word\n", text)
        path.write_text(text.replace("worktree: ../../proj-word", "worktree: proj-word"), encoding="utf-8", newline="\n")
        talks = self.root / "branchrail" / "_out" / "conversations.json"
        talks.write_text(json.dumps({"talk-1": {"proj-word": "単語01"}}), encoding="utf-8")
        self.assertEqual(self.places()["単語01"], "proj-word")
        self.assertEqual(call(word, "set", "A1", "doing", "--at", T0, talk="talk-1")[0], 0)        # the conversation
        self.assertEqual(self.session_of("A1"), "単語01")
        self.assertEqual(call(word, "set", "A2", "doing", "--at", T0)[0], 0)                     # the working place
        self.assertEqual(self.session_of("A2"), "単語01")
        self.assertNotIn("../../proj-word", self.unrecorded())
        self.assertIn("ワークツリー ../../proj-word", call(self.root, "show", "単語01")[1])


class FoldersThatShareTheRecordsWithoutGit(Temp):
    """2 folders without git that have the same name, `x/app` and `y/app`, share the records in
    `shared/branchrail` through branchrail.toml. Each is told apart by its path from `shared`."""

    def setUp(self) -> None:
        super().setUp()
        self.x, self.y = self.tmp / "x" / "app", self.tmp / "y" / "app"
        self.records = self.tmp / "shared" / "branchrail"
        for folder in (self.x, self.y):
            folder.mkdir(parents=True)
        for argv in (["init", "--records", "../../shared/branchrail", "--goal", "検索を作る。"],
                     *(["edit", f"S{n}", "--purpose", f"ステップ {n} で達成すること。"] for n in range(1, 5)),
                     ["add", "S3", "取り込み", "--id", "A"], ["add", "A", "文書を集める"], ["add", "A", "文字を取り出す"],
                     ["add", "A", "索引を作る"]):
            code, _, err = call(self.x, *argv)
            self.assertEqual(code, 0, f"{argv}: {err}")
        self.assertEqual(call(self.y, "init", "--records", "../../shared/branchrail")[0], 0)

    def places(self) -> dict[str, str]:
        return {s.id: s.worktree for s in records.load(self.x).sessions}

    def session_of(self, item: str) -> str:
        return next(i for i in records.load(self.x).items if i.id == item).history[-1].session

    def test_1_conversation_starts_a_session_in_each_folder_and_writes_for_it(self) -> None:
        for folder, session in ((self.x, "xa"), (self.y, "ya")):
            self.assertEqual(call(folder, "start", session, "同じ会話", "--at", T0, talk="talk-1")[0], 0, session)
        self.assertEqual(self.places(), {"xa": "../x/app", "ya": "../y/app"})
        for folder, item, session in ((self.y, "A1", "ya"), (self.x, "A2", "xa"), (self.x / "src", "A3", "xa")):
            folder.mkdir(exist_ok=True)
            self.assertEqual(call(folder, "set", item, "doing", "--at", T0, talk="talk-1")[0], 0, item)
            self.assertEqual(self.session_of(item), session)
        self.assertEqual(stop_key(self.y, "start", "ya2", "2 つ目", talk="talk-1"), "session-already")
        self.assertEqual(errors(self.x), [])
        self.assertIn("ワークツリー ../y/app", call(self.x, "show", "ya")[1])

    def test_without_a_conversation_each_folder_takes_its_own_session(self) -> None:
        for folder, session in ((self.x, "xa"), (self.y, "ya")):
            self.assertEqual(call(folder, "start", session, "会話なし", "--at", T0)[0], 0)
        for folder, item, session in ((self.y, "A1", "ya"), (self.x, "A2", "xa")):
            self.assertEqual(call(folder, "set", item, "doing", "--at", T0)[0], 0, item)
            self.assertEqual(self.session_of(item), session)

    def test_a_folder_right_inside_the_folder_of_the_records_has_a_slash_too(self) -> None:
        tools = self.tmp / "shared" / "tools"
        tools.mkdir()
        self.assertEqual(call(tools, "init", "--records", "../branchrail")[0], 0)
        self.assertEqual(call(tools, "start", "道具01", "道具", "--at", T0)[0], 0)
        self.assertEqual(self.places(), {"道具01": "./tools"})

    def test_records_in_the_folder_itself_keep_the_name_of_the_folder(self) -> None:
        """Negative control: the records in `branchrail/`, and in a folder inside that branchrail.toml names."""
        for name, where in (("plain", ""), ("below", "docs/recs"), ("usual", "branchrail")):
            with self.subTest(where=where):
                root = self.tmp / name
                (root / "src").mkdir(parents=True)
                self.assertEqual(call(root, "init", "--goal", "検索を作る。", *(["--records", where] if where else []))[0], 0)
                self.assertEqual(call(root / "src", "start", "始め01", "始める", "--at", T0)[0], 0)
                self.assertEqual({s.id: s.worktree for s in records.load(root).sessions}, {"始め01": name})

    def test_a_value_of_the_older_form_is_read_as_the_folder_the_command_runs_in(self) -> None:
        """A session started before the value had a path: its file and the file of conversations hold `app`."""
        self.assertEqual(call(self.x, "start", "xa", "前の形", "--at", T0, talk="talk-1")[0], 0)
        path = self.records / "sessions" / "xa.md"
        text = path.read_text(encoding="utf-8")
        self.assertIn("worktree: ../x/app\n", text)
        path.write_text(text.replace("worktree: ../x/app", "worktree: app"), encoding="utf-8", newline="\n")
        talks = self.records / "_out" / "conversations.json"
        talks.write_text(json.dumps({"talk-1": {"app": "xa"}}), encoding="utf-8")
        self.assertEqual(self.places(), {"xa": "app"})
        self.assertEqual(call(self.x, "set", "A1", "doing", "--at", T0, talk="talk-1")[0], 0)        # the conversation
        self.assertEqual(self.session_of("A1"), "xa")
        self.assertEqual(call(self.x, "set", "A2", "doing", "--at", T0)[0], 0)                     # the folder
        self.assertEqual(self.session_of("A2"), "xa")
        self.assertEqual(stop_key(self.x, "start", "xa2", "2 つ目", talk="talk-1"), "session-already")
        self.assertIn("ワークツリー ../x/app", call(self.x, "show", "xa")[1])
        self.assertIn("worktree: app\n", path.read_text(encoding="utf-8"))                      # the file stays as it was


# ---------------------------------------------------------------- the lock

class Locks(Temp):
    def lines_kept(self, mode: str) -> tuple[int, int]:
        """4 processes each add 150 history lines to the same item. Returns (lines kept, writes that said OK)."""
        root = self.project(mode)
        sessions = [f"並列{n}" for n in range(1, 5)]
        for session in sessions:
            self.assertEqual(call(root, "start", session, "同時に書く", "--at", T0, "--by", session)[0], 0)
        child = Path(__file__).with_name("writer_child.py")
        running = [subprocess.Popen([sys.executable, str(child), str(root), session, "A1", "150", mode],
                                    stdout=subprocess.PIPE, encoding="utf-8") for session in sessions]
        said_ok = sum(int(p.communicate()[0].strip() or 0) for p in running)
        text = (root / "branchrail" / "items" / "A1.md").read_text(encoding="utf-8")
        return sum(line.startswith("- 2026-") for line in text.splitlines()), said_ok

    def test_without_the_lock_lines_are_lost(self) -> None:
        kept, said_ok = self.lines_kept("nolock")
        self.assertLess(kept, said_ok)             # a write said OK and its line is gone
        self.assertLess(kept, 600)

    def test_with_the_lock_all_600_lines_stay(self) -> None:
        kept, said_ok = self.lines_kept("lock")
        self.assertEqual((kept, said_ok), (600, 600))
        root = self.tmp / "lock"
        self.assertEqual(errors(root), [])
        self.assertFalse((root / "branchrail" / store.OUT_DIR / store.MARK_NAME).exists())          # the OS lock was used
        self.assertEqual(list((root / "branchrail" / "_out" / "tmp").iterdir()), [])

    def test_with_the_mark_instead_of_the_os_lock_all_600_lines_stay(self) -> None:
        kept, said_ok = self.lines_kept("mark")
        self.assertEqual((kept, said_ok), (600, 600))
        self.assertFalse((self.tmp / "mark" / "branchrail" / store.OUT_DIR / store.MARK_NAME).exists())

    def held(self, root: Path) -> contextlib.AbstractContextManager:
        """Hold the OS lock of the records folder from this test, as another command would."""
        @contextlib.contextmanager
        def holding():
            with open(root / "branchrail" / store.OUT_DIR / store.LOCK_NAME, "a+b") as handle:
                self.assertTrue(store._os_lock(handle))
                try:
                    yield
                finally:
                    store._os_unlock(handle)
        return holding()

    def test_a_held_lock_makes_the_command_wait_and_then_stop(self) -> None:
        root = self.project()
        before = snapshot(root)
        with self.held(root), mock.patch.object(store, "WAIT_SECONDS", 0.3):
            started = time.monotonic()
            code, _, err = call(root, "set", "A1", "doing", "--by", "取込01")
            self.assertGreater(time.monotonic() - started, 0.3)
        self.assertEqual(code, 1)
        self.assertEqual(err.strip(), f"中断しました。ほかのコマンドが、0 秒より長くロックを保持しています（{root / 'branchrail' / store.OUT_DIR / store.LOCK_NAME}）。"
                                      "そのコマンドが終わるのを待って、もう一度実行してください")
        self.assertEqual(snapshot(root), before)
        self.assertEqual(call(root, "set", "A1", "doing", "--by", "取込01", "--at", T0)[0], 0)     # let go: it works

    def test_a_lock_file_left_behind_does_not_stop_anything(self) -> None:
        root = self.project()
        self.assertTrue((root / "branchrail" / store.OUT_DIR / store.LOCK_NAME).is_file())               # it stays: only the lock goes
        self.assertEqual(call(root, "set", "A1", "doing", "--by", "取込01", "--at", T0)[0], 0)

    def test_a_lock_file_of_an_earlier_version_is_left_as_it_is(self) -> None:
        root = self.project()
        old = root / "branchrail" / store.OUT_DIR / ".lock"      # the name the lock file had in an earlier version
        old.write_bytes(b"x")
        self.assertEqual(call(root, "set", "A1", "doing", "--by", "取込01", "--at", T0)[0], 0)
        self.assertEqual(old.read_bytes(), b"x")
        self.assertTrue((root / "branchrail" / store.OUT_DIR / store.LOCK_NAME).is_file())
        self.assertEqual(errors(root), [])

    def test_the_names_of_the_lock_files_are_ones_that_onedrive_takes(self) -> None:
        """OneDrive does not sync these names (Microsoft: Restrictions and limitations in OneDrive and SharePoint)."""
        refused = {".lock", "con", "prn", "aux", "nul", "desktop.ini", *(f"com{i}" for i in range(10)), *(f"lpt{i}" for i in range(10))}
        for name in (store.LOCK_NAME, store.MARK_NAME, store.TAKEOVER_NAME, store.OUT_DIR, store.WRITTEN_NAME):
            with self.subTest(name):
                self.assertNotIn(name.lower(), refused)
                self.assertFalse(name.startswith("~$"))
                self.assertNotIn("_vti_", name)

    def other(self, root: Path, seconds: float) -> subprocess.Popen:
        """Another process that takes the lock, says so, and keeps it for `seconds` (as if it were paused)."""
        code = ("import sys, time; sys.path.insert(0, sys.argv[1]); from branchrail_lib import store; "
                "lock = store.Lock(__import__('pathlib').Path(sys.argv[2])); lock.__enter__(); "
                "print('in', flush=True); time.sleep(float(sys.argv[3])); print(time.time(), flush=True); "
                "lock.__exit__(None, None, None)")
        child = subprocess.Popen([sys.executable, "-c", code, str(SCRIPTS), str(root / "branchrail"), str(seconds)],
                                 stdout=subprocess.PIPE, encoding="utf-8")
        self.assertEqual(child.stdout.readline().strip(), "in")
        def end() -> None:                   # before the folder is removed: a killed process may still hold the file
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
            child.stdout.close()
        self.addCleanup(end)
        return child

    def test_a_paused_command_keeps_the_lock_longer_than_the_stale_age(self) -> None:
        """The other process keeps the lock for 3 times STALE_SECONDS: this command waits and writes after it."""
        root = self.project()
        with mock.patch.object(store, "STALE_SECONDS", 0.5), mock.patch.object(store, "WAIT_SECONDS", 10.0):
            child = self.other(root, 1.5)
            code, _, err = call(root, "set", "A1", "doing", "--by", "取込01", "--at", T0)
            done = time.time()
        ended = float(child.stdout.readline())
        self.assertEqual(code, 0, err)
        self.assertGreater(done, ended)                          # it wrote only after the other one had let go

    def test_a_command_that_waits_too_long_writes_nothing(self) -> None:
        root = self.project()
        before = snapshot(root / "branchrail", skip=(store.OUT_DIR,))      # the held lock file cannot be read
        with mock.patch.object(store, "STALE_SECONDS", 0.2), mock.patch.object(store, "WAIT_SECONDS", 0.6):
            self.other(root, 1.5)
            self.assertEqual(stop_key(root, "set", "A1", "doing", "--by", "取込01"), "busy")
            self.assertEqual(snapshot(root / "branchrail", skip=(store.OUT_DIR,)), before)

    def test_the_lock_of_a_dead_command_goes_at_once(self) -> None:
        root = self.project()
        child = self.other(root, 60.0)
        child.kill()
        child.wait()
        with mock.patch.object(store, "WAIT_SECONDS", 2.0):
            started = time.monotonic()
            self.assertEqual(call(root, "set", "A1", "doing", "--by", "取込01", "--at", T0)[0], 0)
        self.assertLess(time.monotonic() - started, 1.0)

    def no_os_lock(self):
        """A folder that cannot be locked by the OS (some network drives): the mark file is used."""
        return mock.patch.object(store, "_os_lock", side_effect=OSError(errno.ENOLCK, "No locks available"))

    def test_without_the_os_lock_a_mark_is_used(self) -> None:
        root = self.project()
        mark = root / "branchrail" / store.OUT_DIR / store.MARK_NAME
        with self.no_os_lock(), mock.patch.object(store, "_make", side_effect=store._make) as made:
            self.assertEqual(call(root, "set", "A1", "doing", "--by", "取込01", "--at", T0)[0], 0)
        self.assertIn(mark, [c.args[0] for c in made.call_args_list])
        self.assertFalse(mark.exists())

    def test_without_the_os_lock_a_mark_left_by_a_dead_command_is_taken_over(self) -> None:
        root = self.project()
        mark = root / "branchrail" / store.OUT_DIR / store.MARK_NAME
        mark.write_text("0\n", encoding="utf-8")
        old = time.time() - store.STALE_SECONDS - 5
        os.utime(mark, (old, old))
        with self.no_os_lock():
            self.assertEqual(call(root, "set", "A1", "doing", "--by", "取込01", "--at", T0)[0], 0)
        self.assertFalse(mark.exists())

    def test_without_the_os_lock_a_fresh_mark_makes_the_command_wait_and_then_stop(self) -> None:
        root = self.project()
        mark = root / "branchrail" / store.OUT_DIR / store.MARK_NAME
        mark.write_text("0\n", encoding="utf-8")
        before = snapshot(root)
        with self.no_os_lock(), mock.patch.object(store, "WAIT_SECONDS", 0.3):
            code, _, err = call(root, "set", "A1", "doing", "--by", "取込01")
        self.assertEqual(code, 1)
        self.assertEqual(err.strip(), f"中断しました。ほかのコマンドが、0 秒より長くロックを保持しています（{mark}）。"
                                      "実行中のコマンドがなければ、このファイルを削除してください")
        self.assertEqual(snapshot(root), before)

    def test_without_the_os_lock_the_diagram_has_a_mark_of_its_own(self) -> None:
        """While the mark of the records is held, `now` makes the diagram at once, under the mark of the diagram."""
        root = self.project()
        out = root / "branchrail" / store.OUT_DIR
        (out / store.MARK_NAME).write_text("0\n", encoding="utf-8")
        with self.no_os_lock(), mock.patch.object(store, "WAIT_SECONDS", 30), \
                mock.patch.object(store, "_make", side_effect=store._make) as made:
            started = time.monotonic()
            code, said, _ = call(root, "now", "--at", T0)
            took = time.monotonic() - started
        self.assertEqual(code, 0)
        self.assertLess(took, 10)
        self.assertIn("図: branchrail/_out/map.html", said.splitlines())
        self.assertIn(out / (store.MAP_LOCK_NAME + store.MARK_END), [c.args[0] for c in made.call_args_list])
        self.assertEqual(sorted(p.name for p in out.glob("*.mark")), [store.MARK_NAME])     # its own mark is gone


class GitTimeLimit(Temp):
    USES_GIT = True

    def test_a_git_that_hangs_is_stopped(self) -> None:
        with mock.patch.object(locate.subprocess, "run", side_effect=subprocess.TimeoutExpired("git", 30)) as ran:
            self.assertIsNone(locate.git(self.tmp, "status"))
        self.assertEqual(ran.call_args.kwargs["timeout"], locate.GIT_SECONDS)
        self.assertEqual(locate.GIT_SECONDS, 30.0)


class StoppedPartway(Temp):
    """A command that writes several files and stops partway: the next command writes the rest."""

    def failing(self, name: str, number: int):
        """Make the `number`-th call of store.<name> fail, as a full disk would."""
        real, calls = getattr(store, name), []

        def fake(*args, **kwargs):
            calls.append(args)
            if len(calls) == number:
                raise OSError(28, "No space left on device")
            return real(*args, **kwargs)
        return mock.patch.object(store, name, side_effect=fake)

    def stopped_pick(self, name: str = "proj") -> Path:
        """`pick` writes D1 (the decision) and then D1-2 (dropped); it stops before D1-2."""
        root = self.project(name)
        self.assertEqual(call(root, "ask", "D1", "どちらにするか", "D1-1 を推奨", "--by", "取込01")[0], 0)
        with self.failing("_put", 3):                                # the list, D1, then D1-2
            code, out, err = call(root, "pick", "D1", "2 行で出す", "--keep", "D1-1", "--drop", "D1-2", "--by", "取込01")
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err.strip(), "中断しました。記録を書く途中で中断しました（[Errno 28] No space left on device）。"
                         "書いたファイル: items/D1.md。書けなかったファイル: items/D1-2.md。残りは、次の branchrail のコマンドが書きます")
        self.assertTrue(self.pending(root).is_file())
        return root

    def pending(self, root: Path) -> Path:
        return root / "branchrail" / store.OUT_DIR / store.PENDING_NAME

    def held_map(self, root: Path) -> dict:
        """The data in the diagram."""
        page = (root / "branchrail" / store.OUT_DIR / "map.html").read_text(encoding="utf-8")
        return json.loads(re.search(r'id="branchrail-data">(.*?)</script>', page, re.S).group(1))

    def status(self, root: Path, item_id: str) -> str:
        return next(i.status for i in records.load(root).items if i.id == item_id)

    def drops(self, root: Path) -> int:
        text = (root / "branchrail" / "items" / "D1-2.md").read_text(encoding="utf-8")
        return sum(" dropped" in line for line in text.splitlines() if line.startswith("- 2026"))

    def test_every_write_of_record_files_gives_a_new_mark(self) -> None:
        """A write that stops partway changes the mark too, and so does writing the rest. Reading does not."""
        root = self.project()
        mark = lambda: store.written_mark(root / "branchrail")                   # noqa: E731
        self.assertEqual(call(root, "ask", "D1", "どちらにするか", "D1-1 を推奨", "--by", "取込01")[0], 0)
        marks = [mark()]
        with self.failing("_put", 3):                                # the list, D1, then D1-2
            self.assertEqual(call(root, "pick", "D1", "2 行で出す", "--keep", "D1-1", "--drop", "D1-2", "--by", "取込01")[0], 1)
        marks.append(mark())                                         # D1 is written
        self.assertEqual(call(root, "show", "D1")[0], 0)            # D1-2 is written
        marks.append(mark())
        self.assertEqual(call(root, "show", "D1")[0], 0)            # nothing is left
        self.assertEqual(mark(), marks[-1])
        with self.failing("_put", 1):                                # the list: no record is changed
            self.assertEqual(call(root, "set", "A1", "doing", "--by", "取込01")[0], 1)
        self.assertEqual(mark(), marks[-1])
        self.assertEqual(call(root, "set", "A1", "doing", "--by", "取込01")[0], 0)
        marks.append(mark())
        self.assertEqual(len(set(marks)), 4, marks)
        self.assertNotIn("", marks)

    def test_the_next_command_writes_the_rest(self) -> None:
        root = self.stopped_pick()
        self.assertEqual((self.status(root, "D1"), self.status(root, "D1-2")), ("todo", "todo"))   # half of it
        code, out, _ = call(root, "now")
        self.assertEqual(out.splitlines()[0], "中断したコマンドの残りを書きました（1 ファイル）")
        self.assertNotIn("書きませんでした", out)                         # D1 was written before the stop: not changed by a person
        self.assertEqual((self.status(root, "D1-2"), self.drops(root)), ("dropped", 1))
        self.assertFalse(self.pending(root).exists())
        self.assertEqual(errors(root), [])
        self.assertNotIn("途中で止まって", call(root, "now")[1])                  # said once

    def test_a_writing_command_writes_the_rest_before_its_own_change(self) -> None:
        root = self.stopped_pick()
        code, out, _ = call(root, "set", "A1", "doing", "--by", "取込01", "--at", T0)
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines()[:2], ["中断したコマンドの残りを書きました（1 ファイル）",
                                                "A1 を「進行中」にしました（取込01）"])
        self.assertEqual((self.status(root, "D1-2"), self.status(root, "A1")), ("dropped", "doing"))

    def test_finishing_again_and_again_changes_nothing(self) -> None:
        root = self.stopped_pick()
        with self.failing("_put", 1):                                # the finish stops too
            first = call(root, "now")[1].splitlines()[0]
        self.assertEqual(first, messages.SAY["ja"]["now-pending-not-finished"].format(
            error="[Errno 28] No space left on device", left="items/D1-2.md"))
        self.assertTrue(self.pending(root).is_file())
        self.assertEqual(self.status(root, "D1-2"), "todo")
        plan = self.pending(root).read_bytes()
        self.assertEqual(call(root, "now")[1].splitlines()[0], "中断したコマンドの残りを書きました（1 ファイル）")
        before = snapshot(root / "branchrail", skip=(store.OUT_DIR,))
        self.pending(root).write_bytes(plan)                         # the same list again: every file has its new text
        out = call(root, "now")[1]
        self.assertEqual(out.splitlines()[0], "中断したコマンドの残りを書きました（0 ファイル）")
        self.assertNotIn("書きませんでした", out)
        self.assertEqual(snapshot(root / "branchrail", skip=(store.OUT_DIR,)), before)
        self.assertEqual(self.drops(root), 1)
        self.assertIsNone(store.finish_pending(root / "branchrail"))

    def test_a_rest_that_cannot_be_written_stops_the_writing_commands(self) -> None:
        """No room on the disk, or a file of the rest held open by another program. Before, every command but
        `now` stopped with an exception. The commands that read go on, and say it in their first line."""
        self.addCleanup(release)
        for cause in ("disk", "held"):
            with self.subTest(cause):
                root = self.stopped_pick(cause)
                failing = (mock.patch.object(store, "_put", side_effect=OSError(28, "No space left on device"))
                           if cause == "disk" else contextlib.nullcontext())
                before = snapshot(root / "branchrail", skip=(store.OUT_DIR,))
                if cause == "held":
                    hold("branchrail/items/D1-2.md")(root)
                with failing, mock.patch.object(records, "READ_TRIES", 2):
                    for argv in (["set", "A1", "doing", "--by", "取込01"], ["add", "A", "足す"], ["backup"],
                                 ["close", "--next", "次へ", "--by", "取込01"]):
                        code, out, err = call(root, *argv)
                        self.assertEqual((code, out), (1, ""), argv)
                        self.assertTrue(err.startswith("中断しました。中断したコマンドの残りを書けませんでした（"), err)
                        self.assertIn("書けなかったファイル: items/D1-2.md。", err)
                    for argv in (["now"], ["show", "D1"]):
                        code, out, _ = call(root, *argv)
                        self.assertEqual(code, 0, argv)
                        self.assertTrue(out.startswith("中断したコマンドの残りを書けませんでした（"), argv)
                    code, _, err = call(root, "build")                 # with no room, the diagram cannot be written
                    self.assertEqual(code, 0 if cause == "held" else 1)
                    self.assertTrue(err == "" or err.startswith("中断しました。"), err)
                release()
                self.assertEqual(snapshot(root / "branchrail", skip=(store.OUT_DIR,)), before)
                self.assertTrue(self.pending(root).is_file())             # left for the next command
                code, out, _ = call(root, "set", "A1", "doing", "--by", "取込01", "--at", T0)    # negative control
                self.assertEqual((code, out.splitlines()[0]), (0, "中断したコマンドの残りを書きました（1 ファイル）"))

    def test_a_file_changed_by_hand_after_the_stop_is_not_written(self) -> None:
        root = self.stopped_pick()
        path = root / "branchrail" / "items" / "D1-2.md"
        by_hand = path.read_text(encoding="utf-8") + "手で書き足した行\n"
        path.write_text(by_hand, encoding="utf-8", newline="\n")
        lines = call(root, "now")[1].splitlines()
        self.assertEqual(lines[:2], ["中断したコマンドの残りを書きました（0 ファイル）",
                                     "中断した後に内容が変わっていたので、書きませんでした: items/D1-2.md。"
                                     "書くはずだった内容は _out/pending.kept.json にあります"])
        self.assertEqual(path.read_text(encoding="utf-8"), by_hand)
        kept = json.loads((root / "branchrail" / store.OUT_DIR / store.KEPT_NAME).read_text(encoding="utf-8"))
        self.assertEqual([f["path"] for f in kept["files"]], ["items/D1-2.md"])
        self.assertIn("status: dropped", kept["files"][0]["text"])
        self.assertFalse(self.pending(root).exists())

    def test_a_stop_before_any_record_changes_writes_nothing(self) -> None:
        for name, number in (("_temporary", 2), ("write_text", 1)):     # a new text / the list of what is to be written
            with self.subTest(name):
                root = self.project(name)
                call(root, "ask", "D1", "どちらにするか", "D1-1 を推奨", "--by", "取込01")
                before = snapshot(root / "branchrail", skip=(store.OUT_DIR,))
                with self.failing(name, number):
                    code, _, err = call(root, "pick", "D1", "2 行で出す", "--keep", "D1-1", "--drop", "D1-2", "--by", "取込01")
                self.assertEqual((code, err.strip()), (1, "中断しました。記録を書けませんでした（[Errno 28] No space left on device）。何も変更していません"))
                self.assertEqual(snapshot(root / "branchrail", skip=(store.OUT_DIR,)), before)
                self.assertFalse(self.pending(root).exists())
                self.assertEqual(list((root / "branchrail" / store.OUT_DIR / "tmp").iterdir()), [])

    def test_a_session_and_its_conversation_are_written_together(self) -> None:
        root = self.project()
        with self.failing("_put", 3):                                # the list, sessions/新規01.md, the conversations
            code, _, err = call(root, "start", "新規01", "続きの確かめ", "--at", T0, talk="会話A")
        self.assertEqual(code, 1)
        self.assertIn("書けなかったファイル: _out/conversations.json", err)
        code, out, _ = call(root, "set", "A1", "doing", "--at", T0, talk="会話A")
        self.assertEqual(out.splitlines()[:2], ["中断したコマンドの残りを書きました（1 ファイル）",
                                                "A1 を「進行中」にしました（新規01）"])

    def test_a_list_that_cannot_be_read_is_dropped(self) -> None:
        root = self.project()
        before = snapshot(root / "branchrail", skip=(store.OUT_DIR,))
        self.pending(root).write_text("{ not json", encoding="utf-8")
        code, out, _ = call(root, "now")
        self.assertEqual(out.splitlines()[0], "中断したコマンドの残りを書きました（0 ファイル）")
        self.assertFalse(self.pending(root).exists())
        self.assertEqual(snapshot(root / "branchrail", skip=(store.OUT_DIR,)), before)

    def test_backup_writes_the_rest_first(self) -> None:
        root = self.stopped_pick()
        code, out, _ = call(root, "backup")
        self.assertEqual(out.splitlines()[0], "中断したコマンドの残りを書きました（1 ファイル）")
        self.assertEqual(self.status(root, "D1-2"), "dropped")

    def test_now_and_show_read_on_while_another_command_writes(self) -> None:
        """They do not wait for the lock of the records. What they show is the records with the rest written, as in
        the read-only mode, and the diagram of those records."""
        root = self.stopped_pick()
        holder = open(root / "branchrail" / store.OUT_DIR / store.LOCK_NAME, "a+b")
        self.addCleanup(holder.close)
        self.assertTrue(store._os_lock(holder))
        self.addCleanup(store._os_unlock, holder)
        left = ("中断したコマンドの残りが 1 ファイルあります（items/D1-2.md）。ほかのコマンドが記録を書いているので、"
                "書いていません。表示は、残りを書いた後の記録です。残りは、次に記録を書くコマンドが書きます")
        with mock.patch.object(store, "WAIT_SECONDS", 30):
            started = time.monotonic()
            code, out, _ = call(root, "show", "D1-2")
            self.assertEqual((code, out.splitlines()[0]), (0, left))
            self.assertIn("中止", out.splitlines()[1])
            code, out, _ = call(root, "now")
            self.assertEqual((code, out.splitlines()[0]), (0, left))
            self.assertIn("図: branchrail/_out/map.html", out.splitlines())
            took = time.monotonic() - started
        item = next(i for i in self.held_map(root)["items"] if i["id"] == "D1-2")
        self.assertEqual(item["status"], "dropped")                  # the diagram of the records with the rest
        self.assertLess(took, 10)
        self.assertTrue(self.pending(root).is_file())                 # left for the command that is writing
        self.assertEqual(self.status(root, "D1-2"), "todo")

    def test_now_reads_the_rest_in_a_folder_that_cannot_be_written(self) -> None:
        root = self.stopped_pick()
        deny_writing(self, root / "branchrail")
        code, out, _ = call(root, "show", "D1-2")
        self.assertEqual((code, out.splitlines()[0]),
                         (0, "中断したコマンドの残りが 1 ファイルあります（items/D1-2.md）。記録のフォルダに書けないので、"
                             "書いていません。表示は、残りを書いた後の記録です"))
        self.assertIn("中止", out.splitlines()[1])
        self.assertTrue(self.pending(root).is_file())

    def test_a_command_that_does_not_stop_leaves_no_list(self) -> None:
        root = self.project()
        self.assertFalse(self.pending(root).exists())
        self.assertEqual(list((root / "branchrail" / store.OUT_DIR / "tmp").iterdir()), [])


# ---------------------------------------------------------------- git: tracking, backup, restore

@unittest.skipUnless(GIT, "git is not installed")
class Git(Temp):
    USES_GIT = True

    @classmethod
    def setUpClass(cls) -> None:
        """Make 1 repository with records. Each test works on a copy of it."""
        cls.made = Path(tempfile.mkdtemp(prefix="branchrail-git-")).resolve()
        cls.addClassCleanup(remove_tree, cls.made)
        root = cls.made / "proj"
        new_repo(root)
        (root / "app.py").write_text("print('v1')\n", encoding="utf-8")
        (root / "notes.md").write_text("測った値は 12 分 03 秒\n", encoding="utf-8", newline="\n")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "first")
        for argv in (["init", "--goal", "検索を作る。"],
                     *(["edit", f"S{n}", "--purpose", f"ステップ {n} で達成すること。"] for n in range(1, 5)),
                     ["start", "取込01", "文書を集める", "--at", T0],
                     ["add", "S3", "取り込み", "--id", "A"], ["add", "A", "文書を集める"],
                     ["set", "A1", "doing", "--at", T0]):
            code, _, err = call(root, *argv)
            assert code == 0, f"{argv}: {err}"
        records_dir = root / "branchrail"
        (records_dir / "artifacts" / "A1").mkdir(parents=True)
        (records_dir / "artifacts" / "A1" / "画面.txt").write_text("成果物\n", encoding="utf-8")
        (records_dir / "items" / "CRLF.md").write_bytes(                    # a file saved by a Windows editor
            "---\r\nid: CRLF\r\ntitle: 改行が CR LF\r\nparent: \"[[A]]\"\r\nstatus: todo\r\n---\r\n".encode())
        assert call(root, "backup")[0] == 0

    def repo(self, name: str = "proj") -> Path:
        root = self.tmp / name
        shutil.copytree(self.made / "proj", root)
        return root

    def commits(self, root: Path) -> int:
        return int(git(root, "rev-list", "--count", backup.REF))

    def test_git_commands_leave_the_records(self) -> None:
        root = self.repo()
        before = digest(root / "branchrail")
        git(root, "worktree", "add", "-q", "../proj-word", "-b", "word")
        (self.tmp / "proj-word" / "word.py").write_text("print('word')\n", encoding="utf-8")
        git(self.tmp / "proj-word", "add", "-A")
        git(self.tmp / "proj-word", "commit", "-q", "-m", "word")
        (root / "app.py").write_text("print('v2')\n", encoding="utf-8")
        (root / "new.txt").write_text("x\n", encoding="utf-8")
        for args in (["status", "--porcelain"], ["stash", "-u"], ["stash", "pop"], ["clean", "-fd"],
                     ["checkout", "--", "."], ["checkout", "-q", "-b", "other"], ["checkout", "-q", "main"],
                     ["reset", "-q", "--hard"], ["merge", "-q", "word"]):
            git(root, *args)
            with self.subTest(args=args):
                self.assertEqual(digest(root / "branchrail"), before)
        # .gitignore, the settings, the goal, 7 items, 1 session, 1 artifact, and the diagram: the page and its stamp
        self.assertEqual(before[1], 17)       # with the 2 lock files (records, diagram) and the mark of the last write

    def test_clean_fdx_deletes_the_records_and_restore_brings_them_back(self) -> None:
        root = self.repo()
        left_out = ("artifacts", "_out")
        before = snapshot(root / "branchrail", left_out)
        subprocess.run(["git", "clean", "-q", "-fdx"], cwd=root, capture_output=True)
        self.assertEqual(snapshot(root / "branchrail") if (root / "branchrail").exists() else {}, {})
        code, out, err = call(root, "restore")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, f"バックアップから {len(before)} 個のファイルを戻しました。バックアップと同じだったファイル: 0 個。"
                              "バックアップと内容が違うので、そのままにしたファイル: なし\n")
        self.assertEqual(snapshot(root / "branchrail", left_out), before)          # the same bytes, the CR LF file too
        self.assertEqual(sorted(snapshot(root / "branchrail" / "_out")), ["lock", "records-written"])
        self.assertIn(b"\r\n", before["items/CRLF.md"])
        self.assertEqual(git(root, "status", "--porcelain"), "")      # .gitignore is back: still not tracked

    def test_restore_never_overwrites_a_file(self) -> None:
        root = self.repo()
        items = root / "branchrail" / "items"
        (items / "A1.md").unlink()
        changed = (items / "A.md").read_bytes() + "手で足した行\n".encode()
        (items / "A.md").write_bytes(changed)
        _, out, _ = call(root, "restore")
        self.assertIn("バックアップから 1 個のファイルを戻しました",out)
        self.assertIn("そのままにしたファイル: items/A.md", out)
        self.assertEqual((items / "A.md").read_bytes(), changed)
        self.assertTrue((items / "A1.md").is_file())

    def test_restore_waits_for_the_lock(self) -> None:
        """A command that writes at the same time keeps the lock: `restore` waits, and then stops without writing."""
        root = self.repo()
        records_dir = root / "branchrail"
        (records_dir / "items" / "A1.md").unlink()
        mark = store.written_mark(records_dir)
        for argv in (["restore"], ["restore", "--lines"]):
            with self.subTest(argv=argv), open(records_dir / store.OUT_DIR / store.LOCK_NAME, "a+b") as holder:
                self.assertTrue(store._os_lock(holder))
                try:
                    with mock.patch.object(store, "WAIT_SECONDS", 0.3):
                        code, out, err = call(root, *argv)
                finally:
                    store._os_unlock(holder)
                self.assertEqual((code, out), (1, ""))
                self.assertIn("ほかのコマンドが、0 秒より長くロックを保持しています", err)
                self.assertFalse((records_dir / "items" / "A1.md").exists())
        self.assertEqual(store.written_mark(records_dir), mark)
        self.assertIn("バックアップから 1 個のファイルを戻しました",call(root, "restore")[1])
        self.assertTrue((records_dir / "items" / "A1.md").is_file())
        self.assertNotEqual(store.written_mark(records_dir), mark)          # a diagram made before is old
        mark = store.written_mark(records_dir)
        self.assertIn("バックアップから 0 個のファイルを戻しました",call(root, "restore")[1])
        self.assertEqual(store.written_mark(records_dir), mark)

    def test_restore_without_records_and_without_a_copy_makes_no_folder(self) -> None:
        root = self.tmp / "nothing"
        new_repo(root)
        self.assertEqual(stop_key(root, "restore"), "restore-none")
        self.assertEqual(sorted(p.name for p in root.iterdir()), [".git"])

    def test_the_backup_is_not_a_branch_and_touches_nothing(self) -> None:
        root = self.repo()
        seen = lambda: (git(root, "rev-parse", "HEAD"), git(root, "branch", "--show-current"),      # noqa: E731
                        git(root, "status", "--porcelain"), git(root, "diff", "--cached", "--stat"))
        before = seen()
        self.assertEqual(call(root, "set", "A1", "hold", "--why", "後で", "--at", T0)[0], 0)
        self.assertEqual(seen(), before)
        self.assertEqual(git(root, "branch", "--format=%(refname:short)").split(), ["main"])
        bare = self.tmp / "remote.git"
        git(self.tmp, "init", "-q", "--bare", str(bare))
        git(root, "remote", "add", "origin", str(bare))
        git(root, "push", "-q", "--all", "origin")
        self.assertEqual(git(bare, "for-each-ref", "--format=%(refname)").split(), ["refs/heads/main"])
        git(root, "gc", "-q", "--prune=now")
        self.assertEqual(call(root, "backup")[1], "バックアップは、現在の記録と同じです\n")
        names = git(root, "ls-tree", "-r", "--name-only", backup.REF).splitlines()
        self.assertEqual([n for n in names if n.startswith(("artifacts", "_out", "lock"))], [])
        self.assertEqual(git(root, "log", "-1", "--format=%an <%ae>", backup.REF), "Branchrail <branchrail@localhost>")

    def test_the_backup_holds_the_records_and_nothing_else_of_the_folder(self) -> None:
        """A project made inside the records folder, with its own git or without, stays out of the copy."""
        root = self.repo()
        records_dir = root / "branchrail"
        (records_dir / "steps").mkdir()
        (records_dir / "steps" / "S3.md").write_text("# 実装\n", encoding="utf-8", newline="\n")
        child = records_dir / "newproj"
        new_repo(child)
        loose = records_dir / "loose"
        loose.mkdir()
        for n in range(50):
            (child / f"f{n}.txt").write_text(f"{n}\n", encoding="utf-8")
        (loose / "notes.md").write_text("メモ\n", encoding="utf-8")
        (records_dir / "memo.txt").write_text("メモ\n", encoding="utf-8")
        self.assertEqual(call(root, "set", "A1", "doing", "--at", T0)[0], 0)
        names = git(root, "-c", "core.quotepath=false", "ls-tree", "-r", "--name-only", backup.REF).splitlines()
        tops = sorted({name.split("/")[0] for name in names})
        self.assertEqual(tops, [".gitignore", "config.toml", "goal.md", "items", "sessions", "steps"])
        self.assertIn("steps/S3.md", names)
        self.assertEqual(len(names), len([p for p in records_dir.rglob("*") if p.is_file()
                                          and p.relative_to(records_dir).parts[0] in tops]))

    def test_every_write_makes_a_backup(self) -> None:
        root = self.repo()
        count = self.commits(root)
        for argv in (["set", "A1", "done", "--evidence", "12 分", "notes.md", "12 分 03 秒", "--at", T0],
                     ["add", "A", "文字を取り出す"], ["edit", "A2", "--next", "PDF を読む"],
                     ["ask", "A2", "古い版も出すか", "推奨は出さない", "--at", T0], ["decide", "A2", "出さない", "--at", T0],
                     ["close", "--next", "次へ", "--at", T0]):
            self.assertEqual(call(root, *argv)[0], 0, argv)
            count += 1
            self.assertEqual(self.commits(root), count, argv)
        self.assertEqual(stop_key(root, "set", "ZZ", "doing"), "item-missing")       # a stop makes no backup
        self.assertEqual(self.commits(root), count)

    def test_a_write_from_another_working_place_lands_in_the_first_one(self) -> None:
        root = self.repo()
        git(root, "worktree", "add", "-q", "../proj-word", "-b", "word")
        other = self.tmp / "proj-word"
        (other / "deep" / "er").mkdir(parents=True)
        self.assertEqual(call(other / "deep" / "er", "start", "検索02", "単語の一致で探す", "--at", T0, "--by", "検索02")[0], 0)
        self.assertEqual(call(other, "set", "A1", "done", "--at", T0)[0], 0)        # 1 session in progress there
        project = records.load(root)
        session = next(s for s in project.sessions if s.id == "検索02")
        self.assertEqual((session.worktree, session.branch), ("../proj-word", "word"))
        self.assertEqual(next(i for i in project.items if i.id == "A1").history[-1].session, "検索02")
        self.assertFalse((other / "branchrail").exists())
        self.assertEqual(git(other, "status", "--porcelain"), "")

    def test_a_repository_in_a_folder_with_a_japanese_name(self) -> None:
        root = self.repo("検索の試作")
        git(root, "worktree", "add", "-q", "../単語の一致", "-b", "word")
        other = self.tmp / "単語の一致"
        self.assertEqual(call(other, "start", "検索02", "単語の一致で探す", "--at", T0, "--by", "検索02")[0], 0)
        session = next(s for s in records.load(root).sessions if s.id == "検索02")
        self.assertEqual((session.worktree, session.branch), ("../単語の一致", "word"))
        self.assertFalse((other / "branchrail").exists())

    def test_a_backup_that_fails_is_said_and_the_records_are_written(self) -> None:
        root = self.repo()
        real = backup.git

        def no_commit(folder, *args, **kwargs):
            return None if args[0] == "commit-tree" else real(folder, *args, **kwargs)

        with mock.patch.object(backup, "git", side_effect=no_commit):
            code, out, _ = call(root, "set", "A1", "hold", "--why", "後で", "--at", T0)
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), [
            "A1 を「保留」にしました（取込01）",
            "バックアップを作成できませんでした（git が失敗しました）。記録そのものは書いてあります。もう一度作成するには、次のコマンドを実行してください: branchrail backup"])
        self.assertEqual(next(i for i in records.load(root).items if i.id == "A1").status, "hold")
        self.assertEqual(call(root, "backup")[1], "記録のバックアップを作成しました\n")

    def test_without_git_nothing_is_backed_up_and_nothing_fails(self) -> None:
        root = self.tmp / "plain"
        shutil.copytree(self.made / "proj", root, ignore=shutil.ignore_patterns(".git"))
        self.assertEqual(call(root, "backup")[1], "バックアップは作成していません: 記録のフォルダが、git のリポジトリの中にありません\n")
        self.assertEqual(stop_key(root, "restore"), "restore-none")

    def mono(self, *names: str) -> Path:
        """1 repository with records in folders below its top: 1 records folder in each of `names`."""
        root = self.tmp / "mono"
        new_repo(root)
        for name in names:                           # a folder that git tracks: git clean leaves it
            (root / name).mkdir(parents=True)
            (root / name / "README.md").write_text(name + chr(10), encoding="utf-8")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "first")
        for name in names:
            short = Path(name).name
            for argv in (["init", "--goal", f"{name} の目的。"], ["start", f"{short}01", f"{name} の作業", "--at", T0],
                         ["set", "S1", "doing", "--next", f"{name} の次", "--at", T0]):
                code, _, err = call(root / name, *argv)
                assert code == 0, f"{name} {argv}: {err}"
        return root

    def test_records_below_the_top_are_brought_back_from_their_backup(self) -> None:
        """6-30-1: git lists the copy from a folder below the top too."""
        root = self.mono("tools/a")
        records_dir = root / "tools" / "a" / "branchrail"
        before = snapshot(records_dir, ("artifacts", "_out"))
        (records_dir / "goal.md").unlink()
        (records_dir / "items" / "S2.md").unlink()
        _, out, _ = call(root / "tools" / "a", "restore")
        self.assertIn("バックアップから 2 個のファイルを戻しました",out)
        self.assertEqual(snapshot(records_dir, ("artifacts", "_out")), before)
        subprocess.run(["git", "clean", "-q", "-fdx"], cwd=root, capture_output=True)
        self.assertFalse(records_dir.exists())
        _, out, _ = call(root / "tools" / "a", "restore")
        self.assertIn(f"バックアップから {len(before)} 個のファイルを戻しました",out)
        self.assertEqual(snapshot(records_dir, ("artifacts", "_out")), before)
        s1 = records_dir / "items" / "S1.md"            # a history line taken out by hand is found, and put back
        kept = s1.read_bytes()
        s1.write_text("".join(line for line in kept.decode().splitlines(keepends=True)        # the history line only
                              if not (line.startswith("- ") and " a01 " in line)),
                      encoding="utf-8", newline="")
        self.assertEqual(stop_key(root / "tools" / "a", "edit", "S1", "--next", "次"), "history-lost-stop")
        self.assertIn("branchrail restore --lines", call(root / "tools" / "a", "check")[1])
        self.assertEqual(call(root / "tools" / "a", "restore", "--lines")[0], 0)
        self.assertEqual(s1.read_bytes(), kept)
        self.assertEqual(call(root / "tools" / "a", "check")[0], 0)

    def test_records_in_the_folder_that_branchrail_toml_names_are_read_there_by_restore(self) -> None:
        """`restore --lines` reads the records where they were found, before and after the files come back."""
        root = self.tmp / "named"
        new_repo(root)
        for argv in (["init", "--goal", "A fictional project.", "--records", "keep/rec space"],
                     ["start", "s1", "First", "Measure", "--at", T0],
                     ["set", "S1", "doing", "--next", "Measure again", "--at", T0],
                     ["close", "--next", "Continue", "--at", T0]):
            code, _, err = call(root, *argv, lang="en")
            self.assertEqual((code, err), (0, ""), argv)
        records_dir = root / "keep" / "rec space"
        self.assertEqual(call(root, "restore", "--lines", lang="en"), (0, "No history line is missing\n", ""))
        s1 = records_dir / "items" / "S1.md"
        kept = s1.read_bytes()
        s1.write_text("".join(line for line in kept.decode().splitlines(keepends=True)       # the history line only
                              if not (line.startswith("- ") and " s1 " in line)), encoding="utf-8", newline="")
        self.assertNotEqual(s1.read_bytes(), kept)
        self.assertEqual(call(root, "restore", "--lines", lang="en"), (0, "Put 1 history lines back (S1)\n", ""))
        self.assertEqual(s1.read_bytes(), kept)
        self.assertEqual(call(root, "backup", lang="en"), (0, "The backup is already up to date\n", ""))
        before = snapshot(records_dir, ("artifacts", "_out"))
        remove_tree(records_dir)                      # gone: made again where branchrail.toml says, and read there
        code, out, err = call(root, "restore", "--lines", lang="en")
        self.assertEqual((code, err), (0, ""))
        self.assertIn(f"Brought back {len(before)} files from the backup", out)
        self.assertEqual(snapshot(records_dir, ("artifacts", "_out")), before)
        self.assertFalse((root / "branchrail").exists() or (root / "keep" / "branchrail").exists())
        self.assertEqual(call(root, "check", lang="en")[0], 0)

    def test_2_records_folders_in_1_repository_keep_2_backups(self) -> None:
        """6-30-2: each records folder has a copy of its own, and the top folder keeps the first name."""
        root = self.mono("a", "b")
        self.assertEqual(call(root, "init", "--goal", "上の目的。")[0], 0)
        refs = git(root, "for-each-ref", "--format=%(refname)", "refs/branchrail").split()
        self.assertEqual(len(refs), 3)
        self.assertIn(backup.REF, refs)
        self.assertEqual(git(root, "show", f"{backup.REF}:goal.md").splitlines()[2], "上の目的。")
        for name in ("a", "b"):
            ref = backup.ref_of(root / name / "branchrail")
            self.assertIn(ref, refs)
            self.assertEqual(git(root, "show", f"{ref}:goal.md").splitlines()[2], f"{name} の目的。")
        self.assertEqual(call(root / "b", "set", "S1", "hold", "--why", "後で", "--at", T0)[0], 0)
        self.assertEqual(call(root / "a", "check"), (0, "エラー 0・警告 0（項目 4・セッション 1）" + chr(10), ""))
        self.assertEqual(call(root / "a", "edit", "S1", "--next", "a の次の次")[0], 0)
        (root / "a" / "branchrail" / "goal.md").unlink()
        self.assertIn("バックアップから 1 個のファイルを戻しました",call(root / "a", "restore")[1])
        self.assertIn("a の目的。", (root / "a" / "branchrail" / "goal.md").read_text(encoding="utf-8"))
        self.assertEqual(sorted(p.stem for p in (root / "a" / "branchrail" / "sessions").glob("*.md")), ["a01"])

    def test_the_place_of_a_backup_does_not_change_with_the_case_of_its_path(self) -> None:
        root = self.mono("Tools/a")
        names = {}
        for path in (root / "Tools" / "a" / "branchrail", root / "tools" / "A" / "BRANCHRAIL", root / "branchrail",
                     root / "Branchrail"):
            names[path.relative_to(root).as_posix()] = backup.ref_of(path)
        if backup.case_blind(root / "Tools" / "a" / "branchrail"):
            self.assertEqual(names["tools/A/BRANCHRAIL"], names["Tools/a/branchrail"])
            self.assertEqual(names["Branchrail"], backup.REF)
        self.assertEqual(names["branchrail"], backup.REF)
        self.assertNotEqual(names["Tools/a/branchrail"], backup.REF)
        self.assertRegex(names["Tools/a/branchrail"], "^refs/branchrail/records-[0-9a-f]{16}$")

    def copies(self, root: Path, ref: str = sources.REF) -> list[str]:
        return git(root, "ls-tree", "-r", "--name-only", ref).split()

    def test_a_source_rewritten_after_the_line_was_written_is_found_in_its_copy(self) -> None:
        """6-4: the command keeps a copy of the source, and the check looks in the copies when the text is gone."""
        root = self.repo()
        notes = root / "notes.md"
        code, out, err = call(root, "set", "A1", "done", "--evidence", "12 分", "notes.md", "12 分 03 秒", "--at", T0)
        self.assertEqual((code, err), (0, ""))
        self.assertNotIn("写し", out)
        self.assertEqual(len(self.copies(root)), 1)
        notes.write_text("測った値は 11 分 50 秒\n", encoding="utf-8", newline="\n")
        self.assertEqual(call(root, "check"),
                         (0, "エラー 0・警告 0（項目 7・セッション 1・書いた後に出典が変わった裏付け 1 行）\n", ""))
        self.assertEqual(call(root, "check", lang="en")[1], "Errors: 0. Warnings: 0. (Items: 7. Sessions: 1. "
                                                            "Evidence lines whose source changed after they were written: 1.)\n")
        self.assertIn("検査: エラー 0・警告 0", call(root, "now")[1].splitlines())
        item = root / "branchrail" / "items" / "A1.md"           # positive control: a line written by hand
        item.write_text(item.read_text(encoding="utf-8").replace(
            "12 分 03 秒\n", "12 分 03 秒\n- 手 | notes.md | 13 分 00 秒\n"), encoding="utf-8", newline="\n")
        code, out, _ = call(root, "check")
        self.assertEqual(code, 1)
        self.assertIn("裏付け 2 の「13 分 00 秒」が、出典 notes.md にありません（消すには: "
                      "`branchrail edit A1 --drop-evidence 2`）", out)
        argv = ("edit", "A1", "--drop-evidence", "2", "--evidence", "11 分", "notes.md", "11 分 50 秒")
        self.assertEqual(call(root, *argv)[0], 0)
        self.assertEqual(len(self.copies(root)), 2)               # a 2nd content of the same source
        notes.write_text("測った値は 10 分\n", encoding="utf-8", newline="\n")
        self.assertIn("書いた後に出典が変わった裏付け 2 行", call(root, "check")[1])
        # the copies are not in the backup of the records, and restore does not bring them into the records folder
        self.assertEqual([n for n in git(root, "ls-tree", "--name-only", backup.REF).split()
                          if re.fullmatch("[0-9a-f]{16}", n)], [])
        before = snapshot(root / "branchrail", ("artifacts", "_out"))
        subprocess.run(["git", "clean", "-q", "-fdx"], cwd=root, capture_output=True)
        self.assertEqual(call(root, "restore", "--lines")[0], 0)
        self.assertEqual(snapshot(root / "branchrail", ("artifacts", "_out")), before)

    def test_the_first_write_keeps_the_sources_of_the_lines_written_before(self) -> None:
        root = self.repo()
        notes = root / "notes.md"
        item = root / "branchrail" / "items" / "A1.md"
        item.write_text(item.read_text(encoding="utf-8").replace(
            "## History", "## Evidence\n- 12 分 | notes.md | 12 分 03 秒\n- 無い | notes.md | 99 分\n\n## History"),
            encoding="utf-8", newline="\n")
        self.assertEqual(git(root, "for-each-ref", sources.REF), "")
        self.assertEqual(call(root, "edit", "A", "--next", "次")[0], 0)
        self.assertEqual(len(self.copies(root)), 1)
        self.assertEqual(call(root, "edit", "A", "--next", "次の次")[0], 0)         # nothing new: no new copy
        self.assertEqual(git(root, "rev-list", "--count", sources.REF), "1")
        notes.write_text("測った値は 11 分\n", encoding="utf-8", newline="\n")
        code, out, _ = call(root, "check")
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith("エラー 1・警告 0（項目 7・セッション 1・書いた後に出典が変わった裏付け 1 行）\n"), out)
        self.assertIn("裏付け 2 の「99 分」", out)
        (root / "big.md").write_text("大きい 1\n", encoding="utf-8", newline="\n")       # larger than the limit: not kept
        with mock.patch.object(sources, "LIMIT", 5):
            argv = ("edit", "A1", "--drop-evidence", "2", "--evidence", "大きい", "big.md", "大きい 1")
            self.assertEqual(call(root, *argv)[0], 0)
        self.assertEqual(len(self.copies(root)), 1)
        (root / "big.md").write_text("大きい 2\n", encoding="utf-8", newline="\n")
        self.assertIn("裏付け 2 の「大きい 1」が、出典 big.md にありません", call(root, "check")[1])

    def test_without_git_a_rewritten_source_is_an_error(self) -> None:
        root = self.tmp / "plain"
        shutil.copytree(self.made / "proj", root, ignore=shutil.ignore_patterns(".git"))
        code, out, err = call(root, "set", "A1", "done", "--evidence", "12 分", "notes.md", "12 分 03 秒", "--at", T0,
                              "--by", "取込01")
        self.assertEqual((code, err), (0, ""))
        self.assertNotIn("写し", out)
        (root / "notes.md").write_text("測った値は 11 分\n", encoding="utf-8", newline="\n")
        self.assertEqual(errors(root), ["branchrail/items/A1.md evidence-text"])

    def test_a_copy_that_cannot_be_kept_is_said_and_the_next_write_keeps_it(self) -> None:
        root = self.repo()
        real = sources.git

        def no_commit(folder, *args, **kwargs):
            return None if args[0] == "commit-tree" else real(folder, *args, **kwargs)

        with mock.patch.object(sources, "git", side_effect=no_commit):
            code, out, _ = call(root, "set", "A1", "done", "--evidence", "12 分", "notes.md", "12 分 03 秒", "--at", T0)
        self.assertEqual(code, 0)
        self.assertIn("裏付けの出典の写しを取れませんでした（git が失敗しました）。記録そのものは書いてあります。"
                      "出典を書き換えると、その裏付けの行はエラーになります", out.splitlines())
        self.assertEqual(next(i for i in records.load(root).items if i.id == "A1").status, "done")
        self.assertEqual(git(root, "for-each-ref", sources.REF), "")
        self.assertEqual(call(root, "edit", "A", "--next", "次")[1], "A を変更しました: next\n")
        self.assertEqual(len(self.copies(root)), 1)

    def test_2_records_folders_keep_their_copies_apart(self) -> None:
        root = self.mono("a", "b")
        for name in ("a", "b"):
            (root / name / "m.md").write_text(f"{name} の値 1\n", encoding="utf-8", newline="\n")
            self.assertEqual(call(root / name, "edit", "S1", "--evidence", "値", "m.md", f"{name} の値 1")[0], 0)
        refs = [r for r in git(root, "for-each-ref", "--format=%(refname)", "refs/branchrail").split()
                if r.startswith(sources.REF)]
        self.assertEqual(sorted(refs), sorted(sources.ref_of(root / n / "branchrail") for n in ("a", "b")))
        for ref in refs:
            self.assertRegex(ref, "^refs/branchrail/sources-[0-9a-f]{16}$")
        for name in ("a", "b"):
            (root / name / "m.md").write_text(f"{name} の値 2\n", encoding="utf-8", newline="\n")
        self.assertIn("書いた後に出典が変わった裏付け 1 行", call(root / "a", "check")[1])
        item = root / "a" / "branchrail" / "items" / "S1.md"   # the copy of b is not looked in from a
        item.write_text(item.read_text(encoding="utf-8").replace(
            "a の値 1\n", "a の値 1\n- b | m.md | b の値 1\n"), encoding="utf-8", newline="\n")
        self.assertIn("裏付け 2 の「b の値 1」が、出典 m.md にありません", call(root / "a", "check")[1])


@unittest.skipUnless(GIT, "git is not installed")
class RecordsElsewhere(Temp):
    """Records in the folder that branchrail.toml names, and `git clean`. -fd leaves branchrail.toml, as it leaves the
    records folder. -fdx takes both away, with the folders above the records folder in which git tracks no file, and
    `restore` brings both back from the place that the backup gives."""
    USES_GIT = True
    LEFT_OUT = ("artifacts", "_out")

    def repo(self, *places: str, name: str = "proj") -> Path:
        """A repository with 1 file that git tracks, and records in each of `places`, backed up 1 day after the other.
        branchrail.toml names the last of them."""
        root = self.tmp / name
        new_repo(root)
        (root / "app.py").write_text("print('v1')\n", encoding="utf-8")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "first")
        for day, place in enumerate(places, start=1):
            (root / records.POINTER_NAME).unlink(missing_ok=True)
            with mock.patch.dict(os.environ, {"GIT_COMMITTER_DATE": f"2026-11-0{day}T09:00:00+09:00"}):
                for argv in (["init", "--goal", "A fictional project.", "--records", place],
                             ["start", f"s{day}", "First", "Measure", "--at", T0],
                             ["set", "S1", "doing", "--next", f"Measure in {place}", "--at", T0]):
                    code, _, err = call(root, *argv, lang="en")
                    self.assertEqual((code, err), (0, ""), argv)
        return root

    def excluded(self, root: Path) -> list[str]:
        """The lines of the excludes of the repository, without the comments that `git init` writes."""
        text = (root / ".git" / "info" / "exclude").read_text(encoding="utf-8")
        return [line for line in text.splitlines() if line and not line.startswith("#")]

    def ignored(self, root: Path, path: str) -> bool:
        return subprocess.run(["git", "check-ignore", "-q", path], cwd=root, capture_output=True).returncode == 0

    def test_init_puts_branchrail_toml_in_the_excludes(self) -> None:
        root = self.tmp / "proj"
        new_repo(root)
        self.assertEqual(call(root, "init", "--goal", "A fictional project.", "--records", "notes/records", lang="en")[0], 0)
        self.assertEqual(self.excluded(root), ["/branchrail.toml"])
        self.assertEqual(git(root, "status", "--porcelain"), "")
        git(root, "clean", "-q", "-fd")
        self.assertEqual((root / records.POINTER_NAME).read_text(encoding="utf-8"), 'records = "notes/records"\n')

    def test_git_clean_fd_leaves_branchrail_toml_and_now_finds_the_records(self) -> None:
        root = self.repo("notes/records")
        before = snapshot(root, (".git",))
        git(root, "clean", "-q", "-fd")
        self.assertEqual(snapshot(root, (".git",)), before)
        code, out, _ = call(root, "now", lang="en")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("Goal: A fictional project.\n"), out[:300])
        git(root, "add", "-f", records.POINTER_NAME)          # committed, git tracks it all the same
        git(root, "commit", "-q", "-m", "the place of the records")
        (root / records.POINTER_NAME).write_text('records = "notes/records"  \n', encoding="utf-8")
        self.assertEqual(git(root, "status", "--porcelain"), f"M {records.POINTER_NAME}")

    def test_a_project_whose_init_came_before_gets_the_line_once(self) -> None:
        """A writing command puts the line there, when it is not there yet: also in a project whose init did not."""
        root = self.repo("notes/records")
        exclude = root / ".git" / "info" / "exclude"
        for argv in (["edit", "S1", "--next", "Measure again"], ["backup"]):
            with self.subTest(argv=argv):
                exclude.write_bytes(b"*.log")               # no line end after the last line
                git(root, "clean", "-q", "-fd")
                self.assertFalse((root / records.POINTER_NAME).exists())
                (root / records.POINTER_NAME).write_text('records = "notes/records"\n', encoding="utf-8")
                self.assertEqual(call(root, *argv, lang="en")[0], 0)
                self.assertEqual(exclude.read_bytes(), b"*.log\n/branchrail.toml\n")
        for argv in (["edit", "S1", "--next", "And again"], ["backup"]):
            self.assertEqual(call(root, *argv, lang="en")[0], 0, argv)
        self.assertEqual(exclude.read_bytes(), b"*.log\n/branchrail.toml\n")
        git(root, "clean", "-q", "-fd")
        self.assertTrue((root / records.POINTER_NAME).is_file())

    def test_the_line_names_the_branchrail_toml_of_the_project_and_no_other_file(self) -> None:
        """Records below the project, beside it, and in the repository around the repository of the project."""
        root = self.tmp / "mono"
        new_repo(root)
        new_repo(root / "inner")
        for folder, place in (("a[1] b", "recs"), ("app", "../shared/recs"), ("inner", "../inner-recs")):
            (root / folder).mkdir(exist_ok=True)
            self.assertEqual(call(root / folder, "init", "--goal", "A fictional project.", "--records", place)[0], 0)
        self.assertEqual(self.excluded(root), [r"/a\[1] b/branchrail.toml", "/app/branchrail.toml"])
        self.assertEqual(self.excluded(root / "inner"), ["/branchrail.toml"])
        (root / "a1 b").mkdir()
        (root / "a1 b" / records.POINTER_NAME).write_text("", encoding="utf-8")
        (root / records.POINTER_NAME).write_text("", encoding="utf-8")
        self.assertEqual([self.ignored(root, path) for path in ("a[1] b/branchrail.toml", "app/branchrail.toml",
                                                                "a1 b/branchrail.toml", "branchrail.toml")],
                         [True, True, False, False])

    def test_after_git_clean_fdx_restore_brings_back_the_records_and_branchrail_toml(self) -> None:
        root = self.repo("notes/records")
        records_dir = root / "notes" / "records"
        before, pointer = snapshot(records_dir, self.LEFT_OUT), (root / records.POINTER_NAME).read_bytes()
        other = git(root, "commit-tree", git(root, "rev-parse", "HEAD^{tree}"), "-m",
                    "branchrail set\n\nrecords: other/records")      # a place whose backup would be another one
        git(root, "update-ref", f"{backup.REF}-0123456789abcdef", other)
        git(root, "clean", "-q", "-fdx")
        self.assertFalse((root / "notes").exists() or (root / records.POINTER_NAME).exists())
        code, out, err = call(root, "restore", lang="en")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, f"Brought back {len(before)} files from the backup. Already the same: 0. "
                              "Different from the backup, left as they are: none\n"
                              f"This folder now uses the records in {records_dir}\n")
        self.assertEqual(snapshot(records_dir, self.LEFT_OUT), before)
        self.assertEqual((root / records.POINTER_NAME).read_bytes(), pointer)
        self.assertEqual(call(root, "check", lang="en"), (0, "Errors: 0. Warnings: 0. (Items: 4. Sessions: 1.)\n", ""))
        self.assertEqual(git(root, "status", "--porcelain"), "")
        self.assertEqual(self.excluded(root), ["/branchrail.toml"])
        (root / records.POINTER_NAME).write_text('records = "nowhere"\n', encoding="utf-8")   # branchrail.toml decides
        self.assertEqual(stop_key(root, "restore"), "restore-none")
        self.assertFalse((root / "nowhere").exists())

    def test_restore_lines_after_git_clean(self) -> None:
        """After -fdx the files come back first. After -fd of a project whose init came before, the files are there."""
        root = self.repo("notes/records")
        records_dir = root / "notes" / "records"
        linked = f"This folder now uses the records in {records_dir}"
        git(root, "clean", "-q", "-fdx")
        code, out, err = call(root, "restore", "--lines", lang="en")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.splitlines()[1:], [linked, "No history line is missing"])
        (root / records.POINTER_NAME).unlink()
        self.assertEqual(call(root, "restore", "--lines", lang="en"), (0, f"{linked}\nNo history line is missing\n", ""))
        (root / records.POINTER_NAME).unlink()
        self.assertEqual(call(root, "restore", lang="en"),
                         (0, f"Brought back 0 files from the backup. Already the same: {len(snapshot(records_dir, self.LEFT_OUT))}."
                             f" Different from the backup, left as they are: none\n{linked}\n", ""))

    def test_the_folder_above_the_records_folder_is_gone_too(self) -> None:
        for committed in (True, False):
            with self.subTest(committed=committed):
                root = self.repo("keep/rec space", name=f"proj-{committed}")
                if committed:
                    git(root, "add", "-f", records.POINTER_NAME)
                    git(root, "commit", "-q", "-m", "the place of the records")
                records_dir = root / "keep" / "rec space"
                before = snapshot(records_dir, self.LEFT_OUT)
                git(root, "clean", "-q", "-fdx")
                self.assertFalse((root / "keep").exists())
                self.assertEqual((root / records.POINTER_NAME).is_file(), committed)
                code, out, err = call(root, "restore", lang="en")
                self.assertEqual((code, err), (0, ""))
                self.assertIn(f"Brought back {len(before)} files from the backup", out)
                self.assertEqual(snapshot(records_dir, self.LEFT_OUT), before)
                self.assertEqual((root / records.POINTER_NAME).read_text(encoding="utf-8"), 'records = "keep/rec space"\n')
                self.assertEqual(call(root, "check", lang="en")[0], 0)

    def test_with_2_places_restore_lists_them_and_brings_back_the_one_named(self) -> None:
        root = self.repo("notes/records", "keep/rec space")
        kept = root / "keep" / "rec space"
        before = snapshot(kept, self.LEFT_OUT)
        git(root, "clean", "-q", "-fdx")
        code, out, err = call(root, "restore", lang="en")
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err.splitlines(), [
            "Stopped. There are backups of records in 2 places, and no branchrail.toml says which records this folder "
            "uses. Ask the user which records to bring back, then run that command:",
            '  branchrail restore --records "keep/rec space"  (last backup: 2026-11-02T09:00+09:00)',
            '  branchrail restore --records "notes/records"  (last backup: 2026-11-01T09:00+09:00)'])
        self.assertEqual(stop_key(root, "restore", "--records", "elsewhere"), "restore-none")
        self.assertEqual(sorted(p.name for p in root.iterdir()), [".git", "app.py"])     # nothing was made
        code, out, err = call(root, "restore", "--records", "keep/rec space", lang="en")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.splitlines()[1], f"This folder now uses the records in {kept}")
        self.assertEqual(snapshot(kept, self.LEFT_OUT), before)
        self.assertEqual((root / records.POINTER_NAME).read_text(encoding="utf-8"), 'records = "keep/rec space"\n')
        self.assertFalse((root / "notes").exists())
        self.assertEqual(call(root, "check", lang="en")[0], 0)
        self.assertEqual(stop_key(root, "restore", "--records", "notes/records"), "pointer-exists")
        self.assertFalse((root / "notes").exists())

    def test_a_backup_made_before_backups_gave_their_place(self) -> None:
        """It is read as before: restore brings the records back into the folder that branchrail.toml names, and the
        next backup gives the place. Without branchrail.toml it cannot be placed, and nothing is made."""
        root = self.repo("notes/records")
        records_dir = root / "notes" / "records"
        ref = backup.ref_of(records_dir)
        old = git(root, "commit-tree", git(root, "rev-parse", f"{ref}^{{tree}}"), "-m", "branchrail set")
        git(root, "update-ref", ref, old)
        before = snapshot(records_dir, self.LEFT_OUT)
        remove_tree(records_dir)
        code, out, err = call(root, "restore", lang="en")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, f"Brought back {len(before)} files from the backup. Already the same: 0. "
                              "Different from the backup, left as they are: none\n")
        self.assertEqual(snapshot(records_dir, self.LEFT_OUT), before)
        self.assertEqual(call(root, "backup", lang="en"), (0, "Made a backup of the records\n", ""))
        self.assertEqual(git(root, "log", "-1", "--format=%B", ref), "branchrail backup\n\nrecords: notes/records")
        self.assertEqual(call(root, "backup", lang="en"), (0, "The backup is already up to date\n", ""))
        git(root, "update-ref", ref, old)
        git(root, "clean", "-q", "-fdx")
        self.assertEqual(stop_key(root, "restore"), "restore-none")
        self.assertEqual(sorted(p.name for p in root.iterdir()), [".git", "app.py"])

    def test_the_records_folder_at_the_top_is_as_before(self) -> None:
        """No line in the excludes, and no place in the messages of its backup: the name of the ref gives the place."""
        root = self.tmp / "proj"
        new_repo(root)
        exclude = (root / ".git" / "info" / "exclude").read_bytes()
        for argv in (["init", "--goal", "A fictional project."], ["start", "s1", "First", "--at", T0], ["backup"]):
            self.assertEqual(call(root, *argv, lang="en")[0], 0, argv)
        self.assertEqual((root / ".git" / "info" / "exclude").read_bytes(), exclude)
        self.assertEqual(git(root, "log", "--format=%B", backup.REF).split(), ["branchrail", "start", "branchrail", "init"])


def above_line(records_dir: Path, path: str) -> str:
    """The line that says where records are above the repository, as the commands print it in Japanese."""
    return (f"このリポジトリの外に、別の記録があります: {records_dir}。その記録を使うかどうかも、ユーザーに確認してください。"
            f"使うときは、次のコマンドを実行してください: branchrail init --records \"{path}\"")


def run_here(folder: Path, *argv: str) -> tuple[int, str, str]:
    """Run 1 command in another process, in `folder`, without --root: as a person or an AI runs it there."""
    env = {k: v for k, v in os.environ.items()
           if k not in (commands.CONVERSATION_ENV, commands.INSIDE_CLAUDE_ENV, commands.CLAUDE_HOME_ENV)}
    done = subprocess.run([sys.executable, str(SCRIPTS / "branchrail.py"), *argv, "--lang", "ja"], cwd=folder, env=env,
                          capture_output=True, stdin=subprocess.DEVNULL)
    return (done.returncode, done.stdout.decode("utf-8").replace("\r\n", "\n"),
            done.stderr.decode("utf-8").replace("\r\n", "\n"))


@unittest.skipUnless(GIT, "git is not installed")
class RepositoryInsideAnother(Temp):
    """A repository made inside the folder of another project, that has records. The search for the records ends at the
    top of the repository: the commands do not read or write the records of the other project, and say where they are,
    with the command that makes the repository use them."""
    USES_GIT = True
    WRITES = (["start", "子01", "子の作業"], ["set", "S1", "doing"], ["add", "S3", "子の項目"], ["show", "S1"], ["build"],
              ["backup"])

    def setUp(self) -> None:
        super().setUp()
        self.outer = self.tmp / "outer"
        self.repo(self.outer)
        self.assertEqual(call(self.outer, "init", "--goal", "外のプロジェクトの目的。")[0], 0)
        self.records = self.outer / "branchrail"

    def repo(self, folder: Path) -> Path:
        new_repo(folder)
        (folder / "app.py").write_text("print('v1')\n", encoding="utf-8")
        git(folder, "add", "-A")
        git(folder, "commit", "-q", "-m", "first")
        return folder

    def state(self, folder: Path) -> tuple[dict, str]:
        """Every file of the records folder, and the backups in git: what a command must leave as it was."""
        return snapshot(folder), git(self.outer, "for-each-ref", "refs/branchrail")

    def assert_stops_and_tells(self, folder: Path, records_dir: Path, path: str) -> None:
        """Run in `folder` (with --root, so the path is from `folder`): every command stops, and says where the records are."""
        before = self.state(records_dir)
        told = above_line(records_dir, path)
        self.assertEqual(call(folder, "now"), (0, f"{NO_RECORDS['ja']}\n{told}\n", ""))
        for argv in self.WRITES:
            self.assertEqual(call(folder, *argv), (2, "", f"中断しました。{NO_RECORDS['ja']}\n{told}\n"), argv)
        self.assertEqual(call(folder, "check"),
                         (2, "", f"記録のフォルダがありません: {folder / 'branchrail'}\n{told}\n"))
        self.assertEqual(self.state(records_dir), before)

    def test_a_repository_inside_the_project_does_not_read_or_write_its_records(self) -> None:
        child = self.repo(self.outer / "child")
        (child / "src").mkdir()
        self.assert_stops_and_tells(child, self.records, "../branchrail")
        self.assert_stops_and_tells(child / "src", self.records, "../../branchrail")

    def test_a_repository_made_inside_the_records_folder_does_not_read_or_write_them(self) -> None:
        """As it happened on 2026-12-03: a new project made in the records folder of another one."""
        newproj = self.repo(self.records / "newproj")
        self.assert_stops_and_tells(newproj, self.records, "..")

    def test_the_line_names_the_records_that_branchrail_toml_of_the_project_above_names(self) -> None:
        shared = self.tmp / "shared"
        repo = self.repo(self.tmp / "app")
        self.assertEqual(call(repo, "init", "--records", "../shared/branchrail", "--goal", "共有する。")[0], 0)
        child = self.repo(repo / "child")
        self.assert_stops_and_tells(child, shared / "branchrail", "../../shared/branchrail")

    def test_a_repository_below_records_in_a_folder_without_git_stops_too(self) -> None:
        work = self.tmp / "work"
        work.mkdir()
        self.assertEqual(call(work, "init", "--goal", "まとめる。")[0], 0)
        app = self.repo(work / "app")
        self.assert_stops_and_tells(app, work / "branchrail", "../branchrail")
        notes = work / "notes"           # negative control: a folder without git below them reads them
        notes.mkdir()
        self.assertIn("まとめる。", call(notes, "now")[1])

    def submodule(self) -> Path:
        source = self.repo(self.tmp / "source")
        git(self.outer, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(source), "sub")
        git(self.outer, "commit", "-q", "-m", "sub")
        sub = self.outer / "sub"
        self.assertTrue((sub / ".git").is_file())
        return sub

    def test_a_submodule_stops_as_the_other_repositories_do(self) -> None:
        sub = self.submodule()
        (sub / "src").mkdir()
        self.assert_stops_and_tells(sub, self.records, "../branchrail")
        self.assert_stops_and_tells(sub / "src", self.records, "../../branchrail")

    def run_the_command_it_names(self, folder: Path) -> None:
        """Run in `folder` without --root the `init` that the line names: the records above are used from then on."""
        code, out, _ = run_here(folder, "now")
        self.assertEqual(code, 0)
        path = re.search(r'branchrail init --records "([^"]+)"', out).group(1)
        self.assertEqual(run_here(folder, "init", "--records", path)[0], 0)
        self.assertIn("外のプロジェクトの目的。", run_here(folder, "now")[1])

    def test_the_command_in_the_line_makes_the_repository_use_the_records_above(self) -> None:
        top = self.repo(self.outer / "top")
        below = self.repo(self.outer / "below")
        (below / "src").mkdir()
        sub = self.submodule()
        (sub / "src").mkdir()
        for folder in (top, below / "src", sub / "src"):
            with self.subTest(folder=folder.name):
                self.run_the_command_it_names(folder)
        for folder, session in ((top, "上01"), (below / "src", "下01"), (sub, "副01")):
            with self.subTest(folder=folder):
                self.assertEqual(call(folder, "start", session, "外の記録に書く", "--at", T0)[0], 0)
                self.assertTrue((self.records / "sessions" / f"{session}.md").is_file())
        self.assertEqual(call(self.outer, "check")[0], 0)

    def test_negative_control_the_records_of_the_repository_and_its_worktrees_are_read_as_before(self) -> None:
        (self.outer / "src" / "deep").mkdir(parents=True)
        (self.outer / "notes").mkdir()
        alt = self.tmp / "outer-alt"
        agent = self.outer / ".claude" / "worktrees" / "agent-1"
        git(self.outer, "worktree", "add", "-q", str(alt), "-b", "alt")
        git(self.outer, "worktree", "add", "-q", str(agent), "-b", "agent1")
        for place in (alt, agent):
            made_at(place)
        (alt / "src").mkdir()
        for folder in (self.outer, self.outer / "src" / "deep", self.outer / "notes", alt, alt / "src", agent):
            with self.subTest(folder=folder):
                code, out, err = call(folder, "now")
                self.assertEqual((code, err), (0, ""))
                self.assertIn("外のプロジェクトの目的。", out)
                self.assertNotIn("このリポジトリの外に", out)
        for folder, session in ((alt, "並び01"), (agent, "作業者01")):
            self.assertEqual(call(folder, "start", session, "ワークツリーで書く", "--at", T0)[0], 0)
            self.assertTrue((self.records / "sessions" / f"{session}.md").is_file())

    def test_negative_control_a_repository_inside_with_records_of_its_own_reads_them(self) -> None:
        child = self.repo(self.outer / "child")
        (child / "src").mkdir()
        self.assertEqual(call(child, "init", "--goal", "子の目的。")[0], 0)
        for folder in (child, child / "src"):
            out = call(folder, "now")[1]
            self.assertIn("子の目的。", out)
            self.assertNotIn("このリポジトリの外に", out)
        self.assertIn("外のプロジェクトの目的。", call(self.outer, "now")[1])

    def test_negative_control_2_repositories_share_records_through_branchrail_toml_at_their_tops(self) -> None:
        web, api = self.repo(self.tmp / "web"), self.repo(self.tmp / "api")
        self.assertEqual(call(web, "init", "--records", "../shared/branchrail", "--goal", "2 つで共有する。")[0], 0)
        self.assertEqual(call(api, "init", "--records", "../shared/branchrail")[0], 0)
        (api / "src").mkdir()
        for folder in (web, api / "src"):
            self.assertIn("2 つで共有する。", call(folder, "now")[1])

    def test_negative_control_no_records_anywhere_gives_the_line_as_before(self) -> None:
        alone = self.repo(self.tmp / "alone")
        plain = self.tmp / "plain"
        plain.mkdir()
        for folder in (alone, plain):
            self.assertEqual(call(folder, "now"), (0, NO_RECORDS["ja"] + "\n", ""))
            self.assertEqual(call(folder, "start", "s1", "始める"), (2, "", f"中断しました。{NO_RECORDS['ja']}\n"))

    def test_negative_control_records_in_a_folder_inside_the_repository(self) -> None:
        mono = self.repo(self.tmp / "mono")
        web, api = mono / "apps" / "web", mono / "apps" / "api"
        (web / "src").mkdir(parents=True)
        api.mkdir(parents=True)
        self.assertEqual(call(web, "init", "--goal", "web の目的。")[0], 0)
        self.assertIn("web の目的。", call(web / "src", "now")[1])
        self.assertEqual(call(api, "now"), (0, NO_RECORDS["ja"] + "\n", ""))


@unittest.skipUnless(GIT, "git is not installed")
class RecordFiles(Temp):
    def test_every_file_that_the_records_are_read_from_is_kept_in_the_backup(self) -> None:
        """The backup keeps records.RECORD_FILES and RECORD_FOLDERS and nothing else. A file that `load` comes to read
        and that the list does not name would be lost to `git clean -fdx`."""
        root = self.project()
        records_dir = (root / "branchrail").resolve()
        (records_dir / "steps").mkdir()
        (records_dir / "steps" / "S3.md").write_text("# 実装\n", encoding="utf-8", newline="\n")
        read, real = [], Path.read_text

        def spy(path, *args, **kwargs):
            read.append(Path(path).resolve())
            return real(path, *args, **kwargs)
        with mock.patch.object(Path, "read_text", spy):
            records.load(root)
        tops = {path.relative_to(records_dir).parts[0] for path in read if path.is_relative_to(records_dir)}
        self.assertEqual(tops, {"config.toml", "goal.md", "items", "sessions", "steps"})     # what load reads now
        self.assertLessEqual(tops, {*records.RECORD_FILES, *records.RECORD_FOLDERS})
        kept = {path.relative_to(records_dir).parts[0] for path in backup._files(records_dir)}
        self.assertEqual(kept, tops | {".gitignore"})


class NotWritable(Temp):
    """A records folder that may only be read: the commands say so at once, and do not wait for a lock that no other
    command holds."""

    def check_folder(self, root: Path, place: Path) -> None:
        with mock.patch.object(store, "WAIT_SECONDS", 30):
            started = time.monotonic()
            now = call(root, "now")
            show = call(root, "show", "A")
            build = call(root, "build")
            written = call(root, "set", "A1", "doing", "--by", "取込01")
            took = time.monotonic() - started
        self.assertLess(took, 15)
        self.assertEqual((now[0], now[2], show[0], show[2]), (0, "", 0, ""))
        self.assertIn("文書を集める", now[1])
        line = next(line for line in now[1].splitlines() if line.startswith("図"))
        self.assertTrue(line.startswith(f"図を作り直せませんでした: 記録のフォルダに書けません（{place}: PermissionError"), line)
        self.assertEqual(build[:2], (1, ""))
        self.assertTrue(build[2].startswith(f"中断しました。記録のフォルダに書けません（{place}: PermissionError"), build[2])
        self.assertEqual(written[:2], (1, ""))
        self.assertTrue(written[2].startswith(f"中断しました。記録のフォルダに書けません（{place}: PermissionError"),
                        written[2])
        self.assertIn("記録を読むだけなら、now・show・check に --read-only を付けて実行してください", written[2])

    def test_a_folder_with_its_output_folder(self) -> None:
        root = self.project()
        deny_writing(self, root / "branchrail")
        self.check_folder(root, root / "branchrail" / store.OUT_DIR)

    def test_a_folder_without_its_output_folder(self) -> None:
        root = self.project()
        remove_tree(root / "branchrail" / store.OUT_DIR)
        deny_writing(self, root / "branchrail")
        self.check_folder(root, root / "branchrail" / store.OUT_DIR)

    def test_a_mark_refused_while_another_command_removes_it_is_waited_for(self) -> None:
        """On Windows a mark that another command is removing refuses to be made for a moment: that is no reason to
        stop. The lock is taken when the refusal ends."""
        root = self.project()
        real, calls = store._make, []

        def refuse_twice(path):
            calls.append(path)
            if len(calls) <= 2:
                raise PermissionError(errno.EACCES, "removing")
            return real(path)
        with mock.patch("builtins.open", side_effect=OSError(errno.EIO, "no lock here")), \
                mock.patch.object(store, "_make", side_effect=refuse_twice):
            with store.Lock(root / "branchrail"):
                self.assertTrue((root / "branchrail" / store.OUT_DIR / store.MARK_NAME).is_file())
        self.assertEqual(len(calls), 3)
        self.assertFalse((root / "branchrail" / store.OUT_DIR / store.MARK_NAME).exists())
        self.assertEqual(list((root / "branchrail" / store.OUT_DIR).glob("probe-*")), [])   # what told it is gone

    def test_a_refused_mark_held_by_another_command_is_waited_for_as_a_held_one(self) -> None:
        """The refusal comes while another command holds the mark: the folder can still be written, and the command
        waits for that command as for any held mark. The file that tells whether the folder can be written has a
        name of its own: it does not run into the mark that is there."""
        root = self.project()
        mark = root / "branchrail" / store.OUT_DIR / store.MARK_NAME
        mark.write_text("0\n", encoding="utf-8")
        real, calls = store._make, []

        def refuse_once(path):
            calls.append(path)
            if len(calls) == 1:
                raise PermissionError(errno.EACCES, "removing")
            return real(path)
        with mock.patch.object(store, "_os_lock", side_effect=OSError(errno.ENOLCK, "No locks available")), \
                mock.patch.object(store, "_make", side_effect=refuse_once), mock.patch.object(store, "WAIT_SECONDS", 0.3):
            self.assertEqual(stop_key(root, "set", "A1", "doing", "--by", "取込01"), "busy-mark")
        self.assertGreater(len(calls), 2)
        self.assertEqual(list(mark.parent.glob("probe-*")), [])


class ReadOnlyByTheEnvironment(Temp):
    """With BRANCHRAIL_READ_ONLY=1 every command other than now, show and check stops, and writes nothing: not the
    records folder, not the backups and copies in git, and not the excludes of the repository."""
    USES_GIT = True
    STOP = ("中断しました。読むだけのモード（環境変数 BRANCHRAIL_READ_ONLY）なので、記録を書きません。"
            "記録を書く必要があるときは、そのことをユーザーに伝えてください\n")
    WRITES = (["start", "読01", "読む", "--at", T0], ["add", "S3", "足す"], ["set", "A1", "doing", "--by", "取込01"],
              ["edit", "A1", "--next", "次にすること"], ["ask", "D1", "どれにするか", "D1-1 を推奨", "--by", "取込01"],
              ["decide", "A2", "決めた", "--asked", "どうするか", "推奨", "--by", "取込01"],
              ["pick", "D1", "選んだ", "--keep", "D1-1", "--drop", "D1-2", "--by", "取込01"],
              ["goal", "言い換えた目的。", "--size", "reword", "--why", "言い換える"],
              ["close", "--next", "次へ", "--by", "取込01"], ["build"], ["backup"], ["restore"], ["init", "--goal", "目的。"])

    def setUp(self) -> None:
        super().setUp()
        self.root = self.project()
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "config", "user.name", "tester")
        git(self.root, "config", "user.email", "tester@example.invalid")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "first")
        self.assertEqual(call(self.root, "backup")[0], 0)

    def state(self) -> tuple:
        return (tree(self.root / "branchrail"), git(self.root, "for-each-ref", "refs/branchrail"),
                (self.root / ".git" / "info" / "exclude").read_bytes())

    def test_every_command_that_writes_stops(self) -> None:
        before = self.state()
        empty = self.tmp / "empty"
        empty.mkdir()
        with mock.patch.dict(os.environ, {"BRANCHRAIL_READ_ONLY": "1"}):
            for argv in self.WRITES:
                self.assertEqual(call(self.root, *argv), (1, "", self.STOP), argv)
            self.assertEqual(call(empty, "init", "--goal", "目的。"), (1, "", self.STOP))
            for argv in (["now"], ["show", "A1"], ["check"]):                    # these read
                self.assertEqual(call(self.root, *argv)[0], 0, argv)
        self.assertEqual(self.state(), before)
        self.assertEqual(list(empty.iterdir()), [])

    def test_negative_control_without_it_the_same_commands_write(self) -> None:
        for argv, changed in ((["add", "S3", "足す"], "items/S3-1.md"), (["build"], "_out/map.html")):
            before = tree(self.root / "branchrail")
            self.assertEqual(call(self.root, *argv)[0], 0, argv)
            self.assertNotEqual(tree(self.root / "branchrail").get(changed), before.get(changed), argv)


class CaseOfNames(unittest.TestCase):
    """The names of the copies fold the case of a path only on a disk that takes 2 names that differ in case as 1."""

    NAMES_FOLDED = ("refs/branchrail/records-f8923b7ee23884ea", "refs/branchrail/sources-f8923b7ee23884ea",
                    "00f2f15f644b064a")      # the names given before the disk was asked: they must stay readable
    NAMES_KEPT = ("refs/branchrail/records-917a8c88489e8e8d", "refs/branchrail/sources-917a8c88489e8e8d",
                  "795f2bcbf4ff2ac1")

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="branchrail-case-")).resolve()
        self.addCleanup(remove_tree, self.tmp)
        for cache in (backup._refs, getattr(backup, "_blind", {}), getattr(backup, "_asked", {})):
            patcher = mock.patch.dict(cache, clear=True)
            patcher.start()
            self.addCleanup(patcher.stop)

    def names(self, blind: bool, folder: str, records_name: str, source: str) -> tuple[str, str, str]:
        """The copy of the records, the copies of the sources, and the folder of 1 source, with the disk said to be `blind`.

        git answers the path of the folder it runs in from the top of the repository (self.tmp), as it is written here:
        the case of the folders made on the disk is not looked at.
        """
        records_dir = self.tmp / folder / records_name

        def prefix(cwd, *args, **kwargs):
            inside = os.path.relpath(cwd, self.tmp)
            return ("" if inside == "." else Path(inside).as_posix() + "/").encode() + b"\n"

        project = mock.Mock(root=self.tmp, records_dir=records_dir)
        with mock.patch.object(backup, "case_blind", return_value=blind, create=True), \
                mock.patch.object(backup, "git", side_effect=prefix):
            return backup.ref_of(records_dir), sources.ref_of(records_dir), sources.folder_of(project, self.tmp / source)

    def test_a_disk_that_tells_the_case_apart_gives_2_folders_2_copies(self) -> None:
        upper, lower = self.names(False, "A", "branchrail", "Docs/a.md"), self.names(False, "a", "branchrail", "docs/a.md")
        for made, other in zip(upper, lower):
            self.assertNotEqual(made, other)
        self.assertEqual(self.names(False, "Keep", "Rec Space", "Docs/Notes.md"), self.NAMES_KEPT)

    def test_a_disk_that_does_not_tell_the_case_apart_keeps_the_names_it_gave(self) -> None:
        self.assertEqual(self.names(True, "Keep", "Rec Space", "Docs/Notes.md"), self.NAMES_FOLDED)
        self.assertEqual(self.names(True, "keep", "rec space", "docs/notes.md"), self.NAMES_FOLDED)
        self.assertEqual(self.names(True, "A", "branchrail", "Docs/a.md"), self.names(True, "a", "branchrail", "docs/a.md"))

    def test_the_disk_itself_is_asked(self) -> None:
        """A name with its letters in the other case is looked up on the disk; a records folder not there yet is
        judged by the folder above it, and a name without letters to change is passed over."""
        (self.tmp / "Rec Space").mkdir()
        (self.tmp / "記録").mkdir()
        folds = (self.tmp / "rEC sPACE").exists()
        here = sys.platform in ("win32", "darwin")
        for path in (self.tmp / "Rec Space", self.tmp / "Rec Space" / "not yet", self.tmp / "記録"):
            backup._blind.clear()
            self.assertEqual(backup.case_blind(path), folds and here, path)
        real_stat = os.stat

        def apart(path, *args, **kwargs):            # a disk that tells the case apart: the other name is not there
            if Path(path).name == "rEC sPACE":
                raise FileNotFoundError(path)
            return real_stat(path, *args, **kwargs)

        with mock.patch.object(backup, "FOLDING_SYSTEMS", (sys.platform,)):
            backup._blind.clear()
            self.assertEqual(backup.case_blind(self.tmp / "Rec Space"), folds)
            with mock.patch.object(backup.os, "stat", side_effect=apart):
                backup._blind.clear()
                self.assertFalse(backup.case_blind(self.tmp / "Rec Space"))
        with mock.patch.object(backup, "FOLDING_SYSTEMS", ()):     # elsewhere the names given before never folded
            backup._blind.clear()
            self.assertFalse(backup.case_blind(self.tmp / "Rec Space"))


class Places(Temp):
    def test_the_records_are_found_from_a_folder_below(self) -> None:
        root = self.project()
        (root / "src" / "deep").mkdir(parents=True)
        self.assertEqual(call(root / "src" / "deep", "set", "A1", "doing", "--by", "取込01", "--at", T0)[0], 0)
        self.assertEqual(call(root / "src" / "deep", "check")[0], 0)

    def test_a_branchrail_toml_ends_the_search_also_when_the_folder_it_names_is_not_there(self) -> None:
        """The records of a folder further up are not the ones it means: no command reads them or writes them."""
        root = self.project()
        tools = root / "tools"
        tools.mkdir()
        before = snapshot(root / "branchrail", skip=("_out",))
        for text, missing in (('records = "missing"\n', "missing"), ('lang = "ja"\n', "branchrail")):   # no place
            with self.subTest(text=text):
                (tools / "branchrail.toml").write_text(text, encoding="utf-8")
                self.assertEqual(call(tools, "now"), (0, NO_RECORDS["ja"] + "\n", ""))
                self.assertEqual(call(tools, "check"), (2, "", f"記録のフォルダがありません: {tools / missing}\n"))
                for argv in (["start", "道具01", "道具"], ["set", "A1", "doing", "--by", "取込01"], ["add", "S3", "道具"],
                             ["show", "A1"], ["build"], ["backup"]):
                    self.assertEqual(call(tools, *argv), (2, "", f"中断しました。{NO_RECORDS['ja']}\n"), argv)
                self.assertEqual(snapshot(root / "branchrail", skip=("_out",)), before)
        (tools / "branchrail.toml").write_text('records = "missing"\n', encoding="utf-8")
        self.assertEqual(call(tools, "init", "--goal", "道具を作る。")[0], 0)       # made where the line says
        self.assertTrue(records.is_records_dir(tools / "missing"))
        self.assertEqual(snapshot(root / "branchrail", skip=("_out",)), before)
        (tools / "branchrail.toml").unlink()             # negative control: without it, the records above are found
        remove_tree(tools / "missing")
        self.assertEqual(call(tools, "set", "A1", "doing", "--by", "取込01", "--at", T0)[0], 0)
        self.assertNotEqual(snapshot(root / "branchrail", skip=("_out",)), before)

    def test_a_folder_that_is_only_named_branchrail_is_not_the_records(self) -> None:
        folder = self.tmp / "skills" / "branchrail"
        folder.mkdir(parents=True)
        self.assertEqual(call(self.tmp / "skills", "check")[0], 2)

    def test_2_folders_share_the_records_through_branchrail_toml(self) -> None:
        first, second = self.tmp / "first", self.tmp / "second"
        first.mkdir()
        second.mkdir()
        self.assertEqual(call(first, "init", "--records", "../shared/records", "--goal", "検索を作る。")[0], 0)
        self.assertEqual((first / "branchrail.toml").read_text(encoding="utf-8"), 'records = "../shared/records"\n')
        self.assertEqual(call(second, "init", "--records", "../shared/records")[1],
                         f"このフォルダは、{self.tmp / 'shared' / 'records'} の記録を使います\n")
        self.assertFalse((first / "branchrail").exists() or (second / "branchrail").exists())
        for n in range(1, 5):
            call(first, "edit", f"S{n}", "--purpose", "達成すること。")
        self.assertEqual(call(first, "start", "取込01", "1 つ目のフォルダ", "--at", T0)[0], 0)
        self.assertEqual(call(second, "start", "画面01", "2 つ目のフォルダ", "--at", T0)[0], 0)
        self.assertEqual(call(second, "add", "S3", "画面", "--id", "D")[0], 0)
        self.assertEqual(call(second, "set", "D", "doing", "--at", T0)[0], 0)        # 1 session in progress in `second`
        project = records.load(first)
        self.assertEqual({s.id: s.worktree for s in project.sessions}, {"取込01": "../first", "画面01": "../second"})
        self.assertEqual(next(i for i in project.items if i.id == "D").history[-1].session, "画面01")
        self.assertEqual(errors(second), [])
        self.assertEqual(stop_key(second, "init", "--records", "../elsewhere"), "pointer-exists")


# ---------------------------------------------------------------- many commands in a random order

class Random(Temp):
    def test_no_command_adds_an_error_and_no_stop_changes_a_file(self) -> None:
        root = self.project()
        rng = random.Random(20261113)
        minute, made, stopped = 0, 0, 0
        texts = ["決めた", "後で", "", "色の区別がつきにくい", "a | b", "# 見出し"]
        for step in range(400):
            project = records.load(root)
            items = [i.id for i in project.items] + ["ZZ"]
            sessions = [s.id for s in project.sessions] + ["ZZ"]
            one, two = rng.choice(items), rng.choice(items)
            argv = rng.choice([
                ["set", one, rng.choice([*records.STATUSES, "finished"]), "--why", rng.choice(texts)],
                ["set", one, rng.choice(["doing", "done"]), "--next", rng.choice(texts)],
                ["set", one, "done", "--evidence", "12 分", rng.choice(["notes.md", "none.md"]),
                 rng.choice(["12 分 03 秒", "13 分"])],
                ["add", one, rng.choice(texts), *rng.choice([[], ["--option"], ["--after", two], ["--id", two]])],
                ["ask", one, rng.choice(texts), rng.choice(texts)],
                ["decide", one, rng.choice(texts)],
                ["pick", one, rng.choice(texts), *rng.choice([[], ["--keep", two], ["--drop", two]])],
                ["edit", one, *rng.choice([["--title", rng.choice(texts)], ["--purpose", rng.choice(texts)],
                                           ["--after", two], ["--pick"], ["--no-pick"], ["--next", "次"]])],
                ["start", f"追加{step}", rng.choice(texts)],
                ["close", "--next", rng.choice(texts), *rng.choice([[], ["--carry", one], ["--cut", "中断"]])],
            ])
            minute += rng.choice([0, 0, 1, 1, 2, -3])
            at = f"2026-11-06T{9 + max(minute, 0) // 60:02}:{max(minute, 0) % 60:02}+09:00"
            before = snapshot(root)
            code, _, err = call(root, *argv, "--by", rng.choice(sessions), "--at", at)
            with self.subTest(step=step, argv=argv):
                self.assertNotIn("Traceback", err)
                if code:
                    stopped += 1
                    self.assertEqual(snapshot(root), before)
                else:
                    made += 1
                    self.assertEqual(errors(root), [])
        self.assertGreater(made, 80)            # both happen often enough to mean something
        self.assertGreater(stopped, 80)


class Texts(unittest.TestCase):
    def test_both_languages_have_the_same_placeholders(self) -> None:
        import re
        for key in messages.SAY["en"]:
            en, ja = (set(re.findall(r"\{(\w+)\}", messages.SAY[lang][key])) for lang in ("en", "ja"))
            self.assertEqual(en, ja, key)

    def test_english_texts_have_no_japanese(self) -> None:
        for key, text in messages.SAY["en"].items():
            self.assertTrue(text.isascii(), key)


if __name__ == "__main__":
    unittest.main()
