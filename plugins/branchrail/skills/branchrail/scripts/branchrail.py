#!/usr/bin/env python3
"""Branchrail command line. Standard library only (Python 3.11+).

    python branchrail.py init [--lang ja] [--goal "<the goal in 1 sentence>"] [--records <place>]
    python branchrail.py start <session ID> "<title>" ["<what this session is to finish>"]
    python branchrail.py add <parent ID> "<title>" [--id <ID>] [--purpose "..."] [--after <ID> ...] [--next "..."] [--option]
                           [--ask "<question>" "<recommendation and reason>"]
    python branchrail.py set <ID> <status> [--why "..."] [--next "..."] [--evidence "<label>" "<source>" "<text>"]
    python branchrail.py edit <ID> [--title "..."] [--purpose "..."] [--next "..."] [--after <ID> ...] [--pick | --no-pick]
                            [--drop-evidence <number> ...] [--evidence "<label>" "<source>" "<text>"]
    python branchrail.py ask <ID> "<question>" "<recommendation and reason>"
    python branchrail.py decide <ID> "<what was decided>"
    python branchrail.py pick <parent ID> "<what was decided>" [--keep <ID> ...] [--drop <ID> ...]
    python branchrail.py goal "<the new goal>" --size reword|condition|change --why "..." [--from <ID>]
                            [--asked "<question>" "<recommendation and reason>"]
    python branchrail.py goal --sort [--keep <ID> ...] [--recheck <ID> ...] [--hold <ID> ...] [--drop <ID> ...] --why "..."
    python branchrail.py close --next "..." [--found "..."] [--cut "..."] [--carry <ID> ...]
    python branchrail.py now [<branch ID>] [--ready] [--read-only]
    python branchrail.py show <ID> [--read-only]
    python branchrail.py build [--open]
    python branchrail.py backup | restore [--lines] [--records <place>] | check [--read-only]

Every command takes --root <folder> (where to start looking for the records) and --lang en|ja.
The commands that change the records take --at <time> (2026-11-06T14:30+09:00) and --by <session ID>.
With --read-only, or with the environment variable BRANCHRAIL_READ_ONLY=1, now, show and check write nothing.
With that variable the other commands stop.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from branchrail_lib import checks, commands, diagram, goals, locate, messages, outside, reading, records  # noqa: E402

READ_ONLY_ENV = "BRANCHRAIL_READ_ONLY"   # set by whoever runs an AI that is only to read the records
READERS = ("now", "show", "check")       # the commands that work in the read-only mode; the others stop


def cmd_check(args: argparse.Namespace) -> tuple[int, list[str], list[str]]:
    found = locate.search(args.root or ".")
    place = found.place
    try:
        if place is None:
            raise records.RecordsNotFound(str(records.records_dir_of(Path(args.root or ".").resolve())))
        project = place.load()
    except records.RecordsNotFound as error:
        lang = args.lang or messages.computer_lang()
        return 2, [], [messages.UI[lang]["no-records"].format(path=error), *commands.above_lines(found, args, lang)]
    lang = args.lang or project.config.lang
    ui = messages.UI[lang]
    changed: list = []
    found = [*checks.run(project, changed), *outside.run(project)]
    errors = sum(f.level == "error" for f in found)
    out = [ui["summary"].format(errors=errors, warnings=len(found) - errors,
                                items=len(project.items), sessions=len(project.sessions),
                                changed=ui["summary-changed"].format(count=len(changed)) if changed else "")]
    out += [messages.finding_line(f, lang) for f in found]
    told = reading.told_lines(project, commands.session_here(project, project.here), lang)
    return (1 if errors else 0), [*told, *out], []


def writing(command, after=diagram.quietly):
    """A command that writes records. When it has written, it makes the diagram again."""
    return lambda args: commands.run(args, command, after=after)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="branchrail")
    sub = parser.add_subparsers(dest="command", required=True)

    def new(name: str, run, help_text: str, writes: bool = True) -> argparse.ArgumentParser:
        made = sub.add_parser(name, help=help_text)
        made.add_argument("--root", help="folder to start looking for the records (default: here)")
        made.add_argument("--lang", choices=records.LANGS, help="language of the output")
        if writes:
            made.add_argument("--at", metavar="TIME", help="time to write, as 2026-11-06T14:30+09:00 (default: now)")
            made.add_argument("--by", metavar="SESSION", help="the session to write for")
        made.set_defaults(run=run)
        return made

    # The arguments that take a list of IDs or numbers use action="extend": written more than once,
    # they keep the values of every time, not only those of the last time.
    evidence = dict(nargs=3, action="append", metavar=("LABEL", "SOURCE", "TEXT"),
                    help="a number that backs the item, the file it is in, and the text as it stands in that file")

    p = new("init", commands.init, "make the records folder and the 4 steps", writes=False)
    p.add_argument("--goal", help="the goal of the project in 1 sentence")
    p.add_argument("--records", metavar="PLACE", help="keep the records in this folder (made when it is not there)")

    p = new("start", writing(commands.start), "start a session")
    p.add_argument("id")
    p.add_argument("title")
    p.add_argument("purpose", nargs="?", help="what this session is to finish")

    p = new("add", writing(commands.add), "add an item under a parent")
    p.add_argument("parent")
    p.add_argument("title")
    p.add_argument("--id", help="ID of the new item (default: the next number under the parent)")
    p.add_argument("--purpose", help="what the item is for")
    p.add_argument("--after", nargs="+", action="extend", metavar="ID", help="items that must be done first")
    p.add_argument("--next", help="what to do next")
    p.add_argument("--option", action="store_true", help="the item is one of the alternatives to choose from")
    p.add_argument("--ask", nargs=2, metavar=("QUESTION", "RECOMMENDATION"),
                   help="propose the item: it waits for the user's decision from the start")

    p = new("set", writing(commands.set_status), "change the status of an item")
    p.add_argument("id")
    p.add_argument("status")
    p.add_argument("--why", help="the reason (needed for dropped and hold)")
    p.add_argument("--next", help="what to do next")
    p.add_argument("--evidence", **evidence)

    p = new("edit", writing(commands.edit), "change fields other than the status and the history")
    p.add_argument("id")
    p.add_argument("--title")
    p.add_argument("--purpose", help="line 1 of the body")
    p.add_argument("--next", help="what to do next")
    p.add_argument("--after", nargs="*", action="extend", metavar="ID",
                   help="items that must be done first (none: clear)")
    choose = p.add_mutually_exclusive_group()
    choose.add_argument("--pick", action="store_true", help="the children are alternatives to choose from")
    choose.add_argument("--no-pick", action="store_true")
    p.add_argument("--evidence", **evidence)
    p.add_argument("--drop-evidence", nargs="+", action="extend", metavar="NUMBER",
                   help="take out evidence lines by the numbers that `show` gives them (before --evidence adds any)")

    p = new("ask", writing(commands.ask), "ask the user to decide")
    p.add_argument("id")
    p.add_argument("question")
    p.add_argument("recommendation", help="what you recommend, and why")

    asked = dict(nargs=2, metavar=("QUESTION", "RECOMMENDATION"),
                 help="the question the user decided in the conversation, written with the decision")

    p = new("decide", writing(commands.decide), "record what the user decided")
    p.add_argument("id")
    p.add_argument("decision")
    p.add_argument("--asked", **asked)

    p = new("pick", writing(commands.pick), "record which alternatives the user chose")
    p.add_argument("id", help="the parent of the alternatives")
    p.add_argument("decision")
    p.add_argument("--keep", nargs="+", action="extend", metavar="ID", help="alternatives that go on")
    p.add_argument("--drop", nargs="+", action="extend", metavar="ID", help="alternatives that are dropped")
    p.add_argument("--asked", **asked)

    p = new("goal", writing(commands.goal), "change the goal, or sort the open branches after it changed")
    p.add_argument("goal", nargs="?", help="the new goal in 1 sentence")
    p.add_argument("--size", choices=goals.SIZES,
                   help="reword: the same goal in other words; condition: a condition of the goal changes; "
                        "change: another goal")
    p.add_argument("--why", help="why the goal changes; with --sort, why the branches are sorted so")
    p.add_argument("--from", dest="source", metavar="ID", help="the item that led to the change")
    p.add_argument("--asked", **asked)
    p.add_argument("--sort", action="store_true", help="sort the open branches after the last change of the goal")
    p.add_argument("--keep", nargs="+", action="extend", metavar="ID", help="branches that go on as they are")
    p.add_argument("--recheck", nargs="+", action="extend", metavar="ID",
                   help="branches that go on, and are checked again against the new goal")
    p.add_argument("--hold", nargs="+", action="extend", metavar="ID", help="branches that are held")
    p.add_argument("--drop", nargs="+", action="extend", metavar="ID",
                   help="branches that are dropped, with the items below them that are not finished")

    p = new("close", writing(commands.close, diagram.after), "close the session, hand over, make the map again")
    p.add_argument("--next", required=True, help="what the next session should do")
    p.add_argument("--found", help="what was found out")
    p.add_argument("--cut", help="why the session was cut short")
    p.add_argument("--carry", nargs="+", action="extend", metavar="ID", help="items carried over to a later session")

    new("backup", commands.make_backup, "make a backup of the records in git", writes=False)
    p = new("restore", commands.restore, "bring back record files from the backup", writes=False)
    p.add_argument("--lines", action="store_true", help="put back history lines that are gone from item files")
    p.add_argument("--records", metavar="PLACE",
                   help="bring back the records of this folder, and keep the records there (as init --records)")

    read_only = dict(action="store_true", help="write nothing: the records folder and the map stay as they are")
    p = new("now", lambda args: reading.now(args, diagram.line) if not args.read_only
            else reading.now(args, diagram.unbuilt), "where the project stands: what to read when a session starts",
            writes=False)
    p.add_argument("branch", nargs="*", help="show this branch in detail (the ID of an item with items below it)")
    p.add_argument("--at", metavar="TIME", help="the time to take as now (default: the clock)")
    p.add_argument("--ready", action="store_true",
                   help="print only the items ready to start, every one of them, with what to do next")
    p.add_argument("--read-only", **read_only)

    p = new("show", reading.show, "everything about 1 item or 1 session", writes=False)
    p.add_argument("id")
    p.add_argument("--read-only", **read_only)
    p = new("build", diagram.build, "make the map of the branches again, as 1 HTML file", writes=False)
    p.add_argument("--at", metavar="TIME", help="the time to take as now (default: the clock)")
    p.add_argument("--open", action="store_true", help="show the map in the browser of this computer")
    p = new("check", cmd_check, "find errors and warnings in the records", writes=False)
    p.add_argument("--read-only", **read_only)
    parser.commands = tuple(sub.choices)
    return parser


def unknown_command(argv: list[str]) -> str:
    """The line printed after the error of a command that Branchrail does not have: the commands that find items.

    It is in the language of the records: --lang when it was given, then the settings of the records.
    """
    def given(name: str) -> str | None:      # read by hand: a parser would print an error of its own
        for at, arg in enumerate(argv):
            if arg == name and at + 1 < len(argv):
                return argv[at + 1]
            if arg.startswith(name + "="):
                return arg[len(name) + 1:]
        return None

    lang = given("--lang")
    return messages.say("unknown-command", language(lang, given("--root")))


def language(lang: str | None, root: str | None) -> str:
    """The language to answer in before a command runs: `lang` when it is one, then the settings of the records."""
    if lang in records.LANGS:
        return lang
    try:
        place = locate.find(root or ".")
    except records.PointerUnreadable:
        place = None
    return (records.read_config(place.records_dir / records.CONFIG_NAME, "", []).lang if place
            else messages.computer_lang())


def read_only_env(environ=None) -> bool:
    """BRANCHRAIL_READ_ONLY has a value other than empty and 0: every command writes nothing, or stops."""
    return (os.environ if environ is None else environ).get(READ_ONLY_ENV, "").strip() not in ("", "0")


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    argv = sys.argv[1:] if argv is None else argv
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit:
        if argv and not argv[0].startswith("-") and argv[0] not in parser.commands:
            print(unknown_command(argv), file=sys.stderr)
        raise
    if read_only_env():
        if args.command not in READERS:
            lang = language(args.lang, args.root)
            print(messages.say("stopped", lang, reason=messages.say("read-only-stop", lang)), file=sys.stderr)
            return 1
        args.read_only = True
    try:
        code, out, err = args.run(args)
    except records.PointerUnreadable as error:      # where the records are is not known: no command can go on
        lang = args.lang or messages.computer_lang()
        reason = messages.say("pointer-unreadable", lang, path=error.path.as_posix())
        code, out, err = 1, [], [messages.say("stopped", lang, reason=reason)]
    for line in out:
        print(line)
    for line in err:
        print(line, file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
