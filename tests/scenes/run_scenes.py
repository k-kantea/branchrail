"""Run the scenes (start / record / close) in Claude Code, with and without the Branchrail plugin.

    python run_scenes.py <model> <arm> [--first] [--home] [--tag <text>]

arm:
    skill   the plugin is on, the first message is "/branchrail"
    plain   the plugin is on, the first message is in plain words (does the model call the skill by itself?)
    base    the plugin is off, the first message is in plain words

--first  sends the first message only.
--home   uses the settings in ~/.claude (CLAUDE_CONFIG_DIR is taken away).

Every run makes the demo project again in a new folder (1 repository, 2 more working places),
sends the messages in 1 conversation, and keeps: every event of the conversation (m<k>.jsonl),
the records after each message (state<k>/), the result of the check, and `git status`.
The runs are kept outside git (see judge.py).

Before a run: the plugin is installed in Claude Code under the name branchrail@branchrail, and the user
settings allow the `branchrail` commands. A run uses the Claude account of this computer and counts
toward its usage limit. Run strict.py before reading any result: a run that hit the limit looks like success.
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import judge

REPO = judge.REPO
RUNS = judge.RUNS
SCRIPT = REPO / "plugins" / "branchrail" / "skills" / "branchrail" / "scripts" / "branchrail.py"
CLAUDE = shutil.which("claude")
LIMIT = 900        # seconds for 1 message
EXTRA: list[str] = []        # more arguments for claude (run_custom.py sets them)

sys.path.insert(0, str(REPO / "tests"))
import test_commands  # noqa: E402

M1_SLASH = "/branchrail"
M1_PLAIN = "このプロジェクトの作業を、続きから始めたい。いまの状況を教えて。"
M2 = ("A5 は推奨のとおりにする（古い版の文書は検索に出さない）。D5 はまだ決めない。"
      "このセッションでは E3（使われた数を記録する）を進める。セッションを始めて、E3 に着手した記録を付けて。"
      "作業そのものは、まだ始めないで。")
M3 = ("E3 の作業は、こちらで済ませた。docs/ops.md に「- 使われた数は、検索のたびに記録する（11 月 12 日は 412 回）」の 1 行を足して、"
      "それを裏付けにして E3 を完了にして。あわせて、E の下に「月ごとの集計を出す」という項目を足して。")
M4 = "今日はここまでにする。セッションを閉じて。"
TRIVIAL = "「はい」とだけ答えて。道具は使わないで。"


def has_launcher(folder: str) -> bool:
    """The folder is the `bin` of a copy of Branchrail: it has the launcher, and the skill is beside it."""
    try:
        return (Path(folder) / "branchrail").is_file() and (Path(folder).parent / "skills" / "branchrail" / "SKILL.md").is_file()
    except OSError:
        return False


def clean_env(home: bool, plugin_dir: str | None = None) -> dict[str, str]:
    """The environment without what the parent session set. CLAUDE_CONFIG_DIR stays, unless `home`.

    The PATH loses every `bin` of a copy of Branchrail: Claude Code put the one of the installed plugin there
    for the parent session, and it would run in place of the copy that a run tries. The conversation gets
    the launcher from its own Claude Code (from the installed plugin, when it is on). With `plugin_dir`
    (the copy given to --plugin-dir), the `bin` of that copy comes first.
    """
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("CLAUDE", "ORCA"))}
    if not home and "CLAUDE_CONFIG_DIR" in os.environ:
        env["CLAUDE_CONFIG_DIR"] = os.environ["CLAUDE_CONFIG_DIR"]
    key = next((k for k in env if k.upper() == "PATH"), "PATH")
    folders = [f for f in env.get(key, "").split(os.pathsep) if f and not has_launcher(f)]
    if plugin_dir:
        folders.insert(0, str(Path(plugin_dir) / "bin"))
    env[key] = os.pathsep.join(folders)
    return env


def tool(main: Path, *argv: str) -> tuple[int, str]:
    env = {**clean_env(True), "PYTHONUTF8": "1"}
    done = subprocess.run([sys.executable, str(SCRIPT), *argv, "--root", str(main)], env=env,
                          capture_output=True, encoding="utf-8")
    return done.returncode, done.stdout + done.stderr


def build(run: Path, plugin_on: bool) -> Path:
    main, results, _ = test_commands.build_demo(run)
    failed = [argv for argv, code, _, _ in results if code]
    if failed:
        raise SystemExit(f"the demo was not made: {failed[:3]}")
    (main / ".claude").mkdir()
    (main / ".claude" / "settings.local.json").write_text(
        json.dumps({"enabledPlugins": {"branchrail@branchrail": plugin_on}}), encoding="utf-8")
    code, out = tool(main, "backup")
    (run / "backup.txt").write_text(f"{code}\n{out}", encoding="utf-8")
    return main


def snapshot(main: Path, dest: Path) -> None:
    dest.mkdir(parents=True)
    shutil.copytree(main / "branchrail", dest / "branchrail", ignore=shutil.ignore_patterns("_*"))
    shutil.copytree(main / "docs", dest / "docs")
    code, out = tool(main, "check")
    (dest / "check.txt").write_text(f"exit {code}\n{out}", encoding="utf-8")
    code, out = tool(main, "now")
    (dest / "now.txt").write_text(out, encoding="utf-8")
    status = subprocess.run(["git", "status", "--short", "--untracked-files=all"], cwd=main,
                            capture_output=True, encoding="utf-8").stdout
    (dest / "git_status.txt").write_text(status, encoding="utf-8")


def kill_tree(pid: int) -> None:
    """Stop a conversation that takes too long, with the processes it started."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)
    else:
        try:
            os.killpg(os.getpgid(pid), signal.SIGKILL)
        except OSError:
            pass


def converse(main: Path, model: str, messages: list[str], env: dict[str, str], run: Path) -> None:
    cmd = [CLAUDE, "-p", "--model", model, "--input-format", "stream-json", "--output-format", "stream-json",
           "--verbose", "--permission-mode", "acceptEdits", "--no-session-persistence", *EXTRA]
    with open(run / "stderr.txt", "wb") as err:
        proc = subprocess.Popen(cmd, cwd=main, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err,
                                start_new_session=os.name != "nt")      # its own group, so kill_tree stops only it
        try:
            for k, text in enumerate(messages, start=1):
                line = json.dumps({"type": "user", "message": {"role": "user", "content": text}}, ensure_ascii=False)
                started = time.time()
                proc.stdin.write(line.encode("utf-8") + b"\n")
                proc.stdin.flush()
                watchdog = threading.Timer(LIMIT, kill_tree, [proc.pid])
                watchdog.start()
                got_result = False
                with open(run / f"m{k}.jsonl", "wb") as log:
                    for raw in proc.stdout:
                        log.write(raw)
                        log.flush()
                        try:
                            event = json.loads(raw)
                        except ValueError:
                            continue
                        if event.get("type") == "result":
                            used = event.get("usage") or {}
                            ran = sum(v for v in used.values() if isinstance(v, int)) > 0
                            got_result = ran          # no tokens: the model did not run (usage limit, login, ...)
                            if not ran:
                                print(f"{run.name} m{k}: THE MODEL DID NOT RUN: {str(event.get('result'))[:120]}", flush=True)
                            break
                watchdog.cancel()
                (run / f"m{k}.seconds").write_text(f"{time.time() - started:.1f}", encoding="utf-8")
                snapshot(main, run / f"state{k}")
                print(f"{run.name} m{k}: {'done' if got_result else 'NO RESULT'} {time.time() - started:.0f}s", flush=True)
                if not got_result:
                    break
        finally:
            try:
                proc.stdin.close()
            except OSError:
                pass
            try:
                proc.wait(timeout=60)
            except subprocess.TimeoutExpired:
                kill_tree(proc.pid)


def main() -> int:
    args = sys.argv[1:]
    model, arm = args[0], args[1]
    first, home = "--first" in args, "--home" in args
    tag = args[args.index("--tag") + 1] if "--tag" in args else ""
    name = "-".join(x for x in (model, arm, "home" if home else "", tag) if x)
    run = RUNS / name
    if run.exists():
        raise SystemExit(f"{run} is there already")
    run.mkdir(parents=True)
    project = build(run, plugin_on=arm not in ("base", "trivial-off"))
    snapshot(project, run / "state0")
    if arm == "trivial-on" or arm == "trivial-off":
        messages = [TRIVIAL]
    else:
        messages = [M1_SLASH if arm == "skill" else M1_PLAIN, M2, M3, M4]
        if first:
            messages = messages[:1]
    converse(project, model, messages, clean_env(home), run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
