"""Tests for the documents that are distributed (README and everything under plugins/).

Every document exists as an English file (`name.md`) and a Japanese file
(`name.ja.md`). The 2 files must have the same shape: headings, list items,
paragraphs, tables, code blocks, code words, numbers and links.

    python -m unittest discover tests
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "plugins" / "branchrail" / "skills" / "branchrail" / "scripts"))

import branchrail  # noqa: E402
from branchrail_lib import messages, records  # noqa: E402

SKILL = REPO / "plugins" / "branchrail" / "skills" / "branchrail"
# The text that every session loads: characters, lines, characters of the description.
# The same text is about as many tokens in both languages when the English one has 2.5 times the characters.
# The number of characters to aim at is 3,000 (Japanese) and 7,500 (English). A text may pass it by a little:
# cutting sentences that were tried with real sessions costs more than the characters it saves.
# The test stops a text only at 1.1 times that number.
SKILL_LIMITS = {"SKILL.ja.md": (3400, 120, 200), "SKILL.md": (8500, 120, 500)}
SKILL_FIELDS = ["name", "description", "allowed-tools"]

_SPAN = re.compile(r"`([^`]+)`")
_CALL = re.compile(r"branchrail ([a-z]+)\b")
_OPTION = re.compile(r"(?<![\w-])--[a-z]+(?:-[a-z]+)*")
_FIELD = re.compile(r"^([A-Za-z-]+): (.*)$")
_LINK = re.compile(r"\]\(([^)]+)\)")
# A Japanese file points to its Japanese partner: name.ja.md, or an image such as name.ja.webp.
_JA = re.compile(r"\.ja\.([A-Za-z0-9]+)$")
_NUMBER = re.compile(r"\d+(?:,\d{3})*")
# Japanese writes large numbers in ten thousands: "58 万" is 580,000 in English.
_MAN = re.compile(r"(\d+(?:,\d{3})*)\s*万")
_LIST = re.compile(r"^\s*(- |\d+\.\s)")
_RULE = re.compile(r"^\|[\s:|-]+\|$")
_CELL = re.compile(r"(?<!\\)\|")
_KEY = re.compile(r"^([A-Za-z_]+):")
# Pages of the standards that have a Japanese translation: the Japanese file points to it, the English file to the
# English page. They count as the same link.
_SAME_PAGE = {"https://keepachangelog.com/ja/1.1.0/": "https://keepachangelog.com/en/1.1.0/",
              "https://semver.org/lang/ja/": "https://semver.org/spec/v2.0.0.html"}
PLUGIN = REPO / "plugins" / "branchrail"
CHANGELOGS = (PLUGIN / "CHANGELOG.md", PLUGIN / "CHANGELOG.ja.md")
_SECTION = re.compile(r"^## \[(\d+\.\d+\.\d+)\] - (\d{4}-\d{2}-\d{2})$", re.M)
# The heading of the part of a section that tells how to move the records to the form of the version.
MIGRATING = ("### Migrating the records", "### 記録を移す")


def distributed() -> list[Path]:
    return sorted([*REPO.glob("README*.md"), *(REPO / "plugins").rglob("*.md")])


def find_pairs(files: list[Path]) -> tuple[list[tuple[Path, Path]], list[Path]]:
    """Pairs of (English, Japanese) files, and the files that have no partner."""
    names = set(files)
    pairs, alone = [], []
    for path in files:
        if path.name.endswith(".ja.md"):
            partner = path.with_name(path.name[:-len(".ja.md")] + ".md")
            if partner not in names:
                alone.append(path)
        else:
            partner = path.with_name(path.name[:-len(".md")] + ".ja.md")
            if partner in names:
                pairs.append((path, partner))
            else:
                alone.append(path)
    return pairs, alone


def shape(text: str) -> dict:
    layout: list[tuple] = []
    keys: list[str] = []
    spans: list[str] = []
    numbers: list[int] = []
    links: list[str] = []
    in_code = False
    kind = None                      # what the previous line was
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code = not in_code
            if in_code:
                layout.append(("code", 0))
            kind = "code"
            continue
        if in_code:
            layout[-1] = ("code", layout[-1][1] + 1)
            key = _KEY.match(line)
            if key:
                keys.append(key.group(1))
            continue
        if not stripped:
            kind = None
            continue
        if stripped.startswith("#"):
            layout.append(("heading", len(stripped) - len(stripped.lstrip("#"))))
            kind = "heading"
        elif stripped.startswith("|"):
            if not _RULE.match(stripped):
                cells = len(_CELL.split(stripped)) - 2
                if kind == "table":
                    layout[-1] = ("table", layout[-1][1] + 1, layout[-1][2])
                else:
                    layout.append(("table", 1, cells))
            kind = "table"
        elif _LIST.match(line):
            if kind == "list":
                layout[-1] = ("list", layout[-1][1] + 1)
            else:
                layout.append(("list", 1))
            kind = "list"
        else:
            if kind != "paragraph":
                layout.append(("paragraph",))
            kind = "paragraph"
        spans += _SPAN.findall(line)
        prose = _SPAN.sub(" ", line)
        links += [_SAME_PAGE.get(target, _JA.sub(r".\1", target)) for target in _LINK.findall(prose)]
        prose = re.sub(r"^\s*\d+\.\s", "", _LINK.sub("]", prose))
        prose = _MAN.sub(lambda m: str(int(m.group(1).replace(",", "")) * 10000), prose)
        numbers +=[int(n.replace(",", "")) for n in _NUMBER.findall(prose)]
    return {"layout": layout, "keys": keys, "spans": spans,
            "numbers": Counter(n for n in numbers if n != 1), "links": Counter(links)}


def differences(english: str, japanese: str) -> list[str]:
    """Where the 2 texts differ in shape. An empty list means they match."""
    en, ja = shape(english), shape(japanese)
    out = []
    if en["layout"] != ja["layout"]:
        at = next((i for i, (a, b) in enumerate(zip(en["layout"], ja["layout"])) if a != b),
                  min(len(en["layout"]), len(ja["layout"])))
        out.append(f"layout differs at block {at}: en {en['layout'][at:at + 2]} / ja {ja['layout'][at:at + 2]}")
    if en["keys"] != ja["keys"]:
        out.append(f"field names in code blocks differ: en {en['keys']} / ja {ja['keys']}")
    if en["numbers"] != ja["numbers"]:
        out.append(f"numbers differ: en only {dict(en['numbers'] - ja['numbers'])} / "
                   f"ja only {dict(ja['numbers'] - en['numbers'])}")
    if en["links"] != ja["links"]:
        out.append(f"links differ: en only {dict(en['links'] - ja['links'])} / "
                   f"ja only {dict(ja['links'] - en['links'])}")
    en_spans, ja_ascii = Counter(en["spans"]), Counter(s for s in ja["spans"] if s.isascii())
    if ja_ascii - en_spans or len(en["spans"]) != len(ja["spans"]):
        out.append(f"code words differ: ja only {dict(ja_ascii - en_spans)} / "
                   f"count en {len(en['spans'])}, ja {len(ja['spans'])}")
    return out


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def front_matter(text: str) -> dict[str, str]:
    """The fields between the 2 lines of `---` at the top of a skill text."""
    lines = text.splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        return {}
    fields = (_FIELD.match(line) for line in lines[1:lines.index("---", 1)])
    return {field.group(1): field.group(2) for field in fields if field}


def skill_problems(text: str, chars: int, lines: int, description: int) -> list[str]:
    """What is wrong with a skill text: the fields at the top, and the 3 sizes."""
    fields = front_matter(text)
    out = []
    if list(fields) != SKILL_FIELDS:
        out.append(f"fields: {list(fields)}")
    if fields.get("name") != "branchrail":
        out.append(f"name: {fields.get('name')}")
    if not 0 < len(fields.get("description", "")) <= description:
        out.append(f"description: {len(fields.get('description', ''))} characters (up to {description})")
    if len(text) > chars:
        out.append(f"{len(text)} characters (up to {chars})")
    if len(text.splitlines()) > lines:
        out.append(f"{len(text.splitlines())} lines (up to {lines})")
    return out


def tool() -> dict[str, set[str]]:
    """Every command of the command line, with the options it takes."""
    parser = branchrail.build_parser()
    commands = next(action.choices for action in parser._actions if getattr(action, "choices", None))
    return {name: {option for action in made._actions for option in action.option_strings
                   if option.startswith("--") and option != "--help"}
            for name, made in commands.items()}


def code(text: str) -> list[str]:
    """Every piece of code in a document: the code words in the sentences, and the lines of the code blocks."""
    out, in_code = [], False
    for line in text.splitlines():
        if line.strip().startswith("```"):
            in_code = not in_code
        elif in_code:
            out += [line.strip()] if line.strip() else []
        else:
            out += _SPAN.findall(line)
    return out


def not_in_the_tool(text: str, commands: dict[str, set[str]]) -> list[str]:
    """Commands and options that a document names and the command line does not have."""
    every = set().union(*commands.values())
    out = []
    for piece in code(text):
        call = _CALL.match(piece)
        first = piece.split()[0]
        name = call.group(1) if call else first if first in commands else None
        if call and name not in commands:
            out.append(f"branchrail {name}")
        if name is None and not piece.startswith("--"):
            continue                                 # the code of another program, such as `git reset --hard`
        known = commands.get(name, every)
        out += [f"branchrail {name} {option}" if name in commands else option
                for option in _OPTION.findall(piece) if option not in known]
    return out


def not_in_the_list(text: str, commands: dict[str, set[str]]) -> list[str]:
    """Commands and options of the command line that the list of commands does not name."""
    pieces = code(text)
    called = {call.group(1) for call in map(_CALL.match, pieces) if call}
    named = {option for piece in pieces for option in _OPTION.findall(piece)}
    return sorted([f"branchrail {name}" for name in commands if name not in called]
                  + [option for option in set().union(*commands.values()) if option not in named])


def changelog_problems(text: str, version: str) -> list[str]:
    """What is wrong with a change log for the version in plugin.json. An empty list means nothing."""
    sections = _SECTION.findall(text)
    if not sections:
        return ["no section"]
    problems = [] if sections[0][0] == version else [f"the first section is {sections[0][0]}, not {version}"]
    numbers = [tuple(int(n) for n in found.split(".")) for found, _ in sections]
    if numbers != sorted(set(numbers), reverse=True):
        problems.append("the sections are not newest first, each once")
    for found, _ in sections:
        if f"\n[{found}]: https://github.com/k-kantea/branchrail/releases/tag/v{found}" not in text:
            problems.append(f"no link to the release of {found}")
    for part in re.split(r"^(?=## )", text, flags=re.M):
        for heading in MIGRATING:
            if heading in part:
                rest = part.split(heading, 1)[1].split("\n### ", 1)[0]
                if "```" not in rest and not re.search(r"^ {4}\S", rest, re.M):
                    problems.append(f"{heading.strip('# ')} gives no command")
    return problems


class Pairs(unittest.TestCase):
    def test_every_document_has_both_languages(self) -> None:
        pairs, alone = find_pairs(distributed())
        self.assertEqual(alone, [])
        self.assertEqual(len(pairs), 11)

    def test_a_file_without_a_partner_is_found(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("a.md", "a.ja.md", "b.md", "c.ja.md"):
                (Path(tmp) / name).write_text("# x\n", encoding="utf-8")
            pairs, alone = find_pairs(sorted(Path(tmp).glob("*.md")))
            self.assertEqual([p.name for p in alone], ["b.md", "c.ja.md"])
            self.assertEqual(len(pairs), 1)

    def test_pairs_have_the_same_shape(self) -> None:
        for english, japanese in find_pairs(distributed())[0]:
            with self.subTest(english.relative_to(REPO).as_posix()):
                self.assertEqual(differences(read(english), read(japanese)), [])

    def test_a_japanese_number_in_ten_thousands_is_read_as_its_value(self) -> None:
        self.assertEqual(differences("about 580,000 characters\n", "約 58 万字\n"), [])
        self.assertEqual(differences("about 190,000 characters\n", "約 19万字\n"), [])
        self.assertNotEqual(differences("about 58 characters\n", "約 58 万字\n"), [])
        self.assertNotEqual(differences("about 580,000 characters\n", "約 58 字\n"), [])

    def test_english_files_are_english(self) -> None:
        for english, japanese in find_pairs(distributed())[0]:
            with self.subTest(english.name):
                text = read(english).replace("[日本語]", "")
                self.assertTrue(text.isascii() or set(c for c in text if not c.isascii()) <= set("→"),
                                sorted(set(c for c in text if not c.isascii())))
                self.assertFalse(read(japanese).isascii())

    def test_a_changed_translation_is_found(self) -> None:
        spec = REPO / "plugins" / "branchrail" / "skills" / "branchrail" / "references"
        english, japanese = read(spec / "records.md"), read(spec / "records.ja.md")
        readme_en, readme_ja = read(REPO / "README.md"), read(REPO / "README.ja.md")
        broken = [
            ("list item removed", english, japanese, "- Write the order of the steps with `after`\n", ""),
            ("table row removed", english, japanese, "| `title` | Always | The name |\n", ""),
            ("number changed", english, japanese, "within 1,500 characters in total", "within 1,400 characters in total"),
            ("code word removed", english, japanese, "A `carry` line goes", "A carry line goes"),
            ("code word changed", english, japanese, "write the `step` field", "write the `steps` field"),
            ("heading removed", english, japanese, "## 4. Steps\n", ""),
            ("paragraph removed", english, japanese, "An added status is treated as a status that is not finished.\n", ""),
            ("line removed from a code block", english, japanese, "step: design\n", ""),
            ("field renamed in a code block", english, japanese, "worktree: ../docsearch", "workspace: ../docsearch"),
            ("link changed", readme_en, readme_ja, "steps/1-prepare.md", "steps/1-prepair.md"),
            ("paragraph removed from README", readme_en, readme_ja,
             "These numbers come from the following design choices.\n", ""),
            ("number in ten thousands changed", readme_en, readme_ja,
             "(about 580,000 characters)", "(about 590,000 characters)"),
        ]
        for name, en, ja, old, new in broken:
            with self.subTest(name):
                self.assertIn(old, en)
                self.assertNotEqual(differences(en.replace(old, new, 1), ja), [])


class ChangeLog(unittest.TestCase):
    def test_both_change_logs_begin_with_the_version_of_the_plugin_on_the_same_date(self) -> None:
        version = json.loads(read(PLUGIN / ".claude-plugin" / "plugin.json"))["version"]
        dates = set()
        for path in CHANGELOGS:
            with self.subTest(path.name):
                self.assertEqual(changelog_problems(read(path), version), [])
                dates.add(_SECTION.search(read(path)).group(2))
        self.assertEqual(len(dates), 1, dates)

    def test_a_change_log_that_is_wrong_is_found(self) -> None:
        link = "\n[{0}]: https://github.com/k-kantea/branchrail/releases/tag/v{0}\n"
        good = "# Changelog\n\n## [0.2.0] - 2027-01-20\n\n### Fixed\n\n- x\n\n## [0.1.0] - 2026-12-03\n\nFirst.\n"
        good += link.format("0.2.0") + link.format("0.1.0").lstrip("\n")
        self.assertEqual(changelog_problems(good, "0.2.0"), [])
        moving = good.replace("### Fixed", "### Migrating the records\n\n    branchrail migrate\n\n### Fixed")
        self.assertEqual(changelog_problems(moving, "0.2.0"), [])
        broken = {
            "the version of the plugin is newer": (good, "0.3.0"),
            "no section": ("# Changelog\n\nFirst.\n", "0.1.0"),
            "the older section first": (good.replace("0.2.0", "0.0.9"), "0.0.9"),
            "a version twice": (good.replace("[0.1.0] - 2026", "[0.2.0] - 2026"), "0.2.0"),
            "no link to the release": (good.replace(link.format("0.1.0").lstrip("\n"), ""), "0.2.0"),
            "moving the records without a command": (good.replace("### Fixed", "### Migrating the records\n\nRun it.\n\n### Fixed"), "0.2.0"),
            "the same in Japanese": (good.replace("### Fixed", "### 記録を移す\n\n実行する。\n\n### Fixed"), "0.2.0"),
        }
        for name, (text, version) in broken.items():
            with self.subTest(name):
                self.assertNotEqual(changelog_problems(text, version), [])

    def test_the_readme_points_to_the_change_log_of_its_language(self) -> None:
        self.assertIn("(plugins/branchrail/CHANGELOG.md)", read(REPO / "README.md"))
        self.assertIn("(plugins/branchrail/CHANGELOG.ja.md)", read(REPO / "README.ja.md"))


class Skill(unittest.TestCase):
    def test_the_skill_texts_are_inside_the_limits(self) -> None:
        for name, limits in SKILL_LIMITS.items():
            with self.subTest(name):
                self.assertEqual(skill_problems(read(SKILL / name), *limits), [])

    def test_both_languages_allow_the_same_tools(self) -> None:
        allowed = {front_matter(read(SKILL / name))["allowed-tools"] for name in SKILL_LIMITS}
        self.assertEqual(allowed, {"Bash(branchrail *) PowerShell(branchrail *)"})

    def test_a_skill_text_outside_the_limits_is_found(self) -> None:
        text = read(SKILL / "SKILL.ja.md")
        limits = SKILL_LIMITS["SKILL.ja.md"]
        description = front_matter(text)["description"]
        field = "argument-hint: <ID>\n"
        broken = [        # each one as long as the text is, but the first: the text may be near its own limit
            ("too long", text + "あ" * (3401 - len(text)), ["3401 characters (up to 3400)"]),
            ("too many lines", "\n".join(text.rsplit(" ", 43)), ["121 lines (up to 120)"]),      # as many characters as before
            ("long description", text.replace(description, description + "あ" * (201 - len(description)))[:len(description) - 201],
             ["description: 201 characters (up to 200)"]),
            ("no description", text.replace(f"description: {description}\n", ""),
             ["fields: ['name', 'allowed-tools']", "description: 0 characters (up to 200)"]),
            ("a field that Agent Skills does not name", text.replace("allowed-tools:", field + "allowed-tools:")[:-len(field)],
             ["fields: ['name', 'description', 'argument-hint', 'allowed-tools']"]),
            ("another name", text.replace("name: branchrail", "name: branchrails"), ["name: branchrails"]),
        ]
        self.assertEqual((len(text), len(text.splitlines()), len(description)), (3393, 78, 165))
        for name, changed, expected in broken:
            with self.subTest(name):
                self.assertEqual(skill_problems(changed, *limits), expected)


class DocumentsMatchTheCommandLine(unittest.TestCase):
    def test_the_documents_name_only_what_the_command_line_has(self) -> None:
        commands = tool()
        self.assertEqual(len(commands), 16)
        for path in distributed():
            with self.subTest(path.relative_to(REPO).as_posix()):
                self.assertEqual(not_in_the_tool(read(path), commands), [])

    def test_the_list_of_commands_names_all_of_the_command_line(self) -> None:
        for name in ("commands.md", "commands.ja.md"):
            with self.subTest(name):
                self.assertEqual(not_in_the_list(read(SKILL / "references" / name), tool()), [])

    def test_what_the_command_line_does_not_have_is_found(self) -> None:
        commands = tool()
        broken = [
            ("a command that is not there", "Run `branchrail lst`.", ["branchrail lst"]),
            ("an option that is not there", '`branchrail close --nxt "..."`', ["branchrail close --nxt"]),
            ("an option of another command", "`branchrail show <ID> --lines`", ["branchrail show --lines"]),
            ("an option alone", "Add `--carri <ID>` to it.", ["--carri"]),
            ("a line of a code block", '```\nbranchrail start s1 "x" --goal "y"\n```', ["branchrail start --goal"]),
            ("a command without the name of the tool", "Put the mark with `edit --pik`.", ["branchrail edit --pik"]),
        ]
        for name, text, expected in broken:
            with self.subTest(name):
                self.assertEqual(not_in_the_tool(text, commands), expected)
        fine = ('`branchrail close --next "..." --carry <ID>`, `--by <ID>`, `branchrail/artifacts/`, the `branchrail` commands, '
                '`restore --lines`, `git reset --hard`')
        self.assertEqual(not_in_the_tool(fine, commands), [])

    def test_what_the_list_of_commands_leaves_out_is_found(self) -> None:
        text = read(SKILL / "references" / "commands.md")
        for name, old, new, expected in (
                ("a command", "branchrail check", "check", ["branchrail check"]),
                ("an option", " [--no-pick]", "", ["--no-pick"]),
                ("an option that every command takes", "`--root <folder>`", "`<folder>`", ["--root"])):
            with self.subTest(name):
                self.assertIn(old, text)
                self.assertEqual(not_in_the_list(text.replace(old, new), tool()), expected)


class SpecMatchesCode(unittest.TestCase):
    def table(self, name: str) -> dict[str, str]:
        text = read(REPO / "plugins" / "branchrail" / "skills" / "branchrail" / "references" / name)
        return dict(re.findall(r"^\| `(\w+)` \| ([^|]+?) \|", text.split("## 3.")[0], flags=re.M))

    def test_status_names(self) -> None:
        self.assertEqual(self.table("records.md"), messages.STATUS_LABEL["en"])
        self.assertEqual(self.table("records.ja.md"), messages.STATUS_LABEL["ja"])

    def test_limits(self) -> None:
        for name in ("records.md", "records.ja.md"):
            numbers = shape(read(REPO / "plugins" / "branchrail" / "skills" / "branchrail" / "references" / name))["numbers"]
            self.assertEqual((numbers[records.HANDOVER_TARGET], numbers[records.HANDOVER_LIMIT]), (1, 2), name)
            for target, limit in zip(records.STEP_DOC_TARGET.values(), records.STEP_DOC_LIMIT.values()):
                self.assertEqual((numbers[target], numbers[limit]), (1, 2), name)

    def test_times_in_the_spec_can_be_read(self) -> None:
        for name in ("records.md", "records.ja.md"):
            text = read(REPO / "plugins" / "branchrail" / "skills" / "branchrail" / "references" / name)
            times = re.findall(r"\d{4}-\d{2}-\d{2}[^\s`|]*", text)
            self.assertEqual(len(times), 12, name)
            for value in times:
                self.assertIsNotNone(records.parse_time(value), f"{name}: {value}")

    def test_fixed_words(self) -> None:
        for name in ("records.md", "records.ja.md"):
            text = read(REPO / "plugins" / "branchrail" / "skills" / "branchrail" / "references" / name)
            spans = shape(text)["spans"]
            for word in ("pick", "branch", f"branchrail/{records.ARTIFACTS_DIR}/",
                         *(f"pick: {value}" for value in records.PICK_VALUES)):
                self.assertIn(word, spans, f"{name}: {word}")
            self.assertIn(f"    {records.ARTIFACTS_DIR}/ ", text, name)

    def test_step_files_exist(self) -> None:
        steps = REPO / "plugins" / "branchrail" / "skills" / "branchrail" / "steps"
        for number, step in enumerate(records.DEFAULT_STEPS, start=1):
            for suffix, lang in ((".md", "en"), (".ja.md", "ja")):
                path = steps / f"{number}-{step}{suffix}"
                self.assertTrue(path.is_file(), path.name)
                self.assertLessEqual(len(read(path)), records.STEP_DOC_TARGET[lang], path.name)   # the aim, not the limit


if __name__ == "__main__":
    unittest.main()
