"""Tests for the comparison page: the data that the AI writes, the page that the commands make of it.

    python -m unittest tests.test_comparison

Positive controls: data broken in 20 ways stops `ask`, which then writes nothing, and says what is wrong. Negative
controls: the data of the made-up project (tests/comparison/) has no mistake, and gives the page in the form of the
design: the request and the recommendation first, the table, the pictures with the names, the values with sources.
"""
from __future__ import annotations

import re
import shutil
import sys
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_commands import DEMO, Temp, call, records, remove_tree  # noqa: E402
from branchrail_lib import checks, comparison  # noqa: E402

DATA = Path(__file__).resolve().parent / "comparison"
AT = "2026-11-13T09:00+09:00"
LATER = "2026-11-13T09:20+09:00"
ASK = ("ask", "D2", "検索の結果に、該当の箇所をどう出すか", "推奨は案 D2-1", "--by", "画面02", "--at", AT)
PAGE = "branchrail/artifacts/D2/comparison.html"
VIDEOS = """
[[scene]]
title = "結果が出るときの動き"
point = "結果が並ぶまでの動き"

[[scene.image]]
option = "案 D2-1"
file = "../D2-1/動き.webm#t=0.5"
mark = [0, 0, 50, 50]

[[scene.image]]
option = "案 D2-2"
file = "../D2-2/動き.MOV"
"""


def wav() -> bytes:
    """A sound of 0.2 s (1,644 bytes): made here, so that the tests keep no sound file."""
    import io
    import wave
    out = io.BytesIO()
    with wave.open(out, "wb") as sound:
        sound.setnchannels(1)
        sound.setsampwidth(1)
        sound.setframerate(8000)
        sound.writeframes(bytes(128 + (40 if n % 20 < 10 else -40) for n in range(1600)))
    return out.getvalue()


def media_data() -> str:
    """The data of the made-up project, with a sound for each alternative in place of its picture, and a scene of
    videos."""
    good = (DATA / "comparison.toml").read_text(encoding="utf-8")
    return (good.replace('file = "../D2-1/結果の画面 2 行.svg"', 'file = "../D2-1/音.wav"')
            .replace('file = "../D2-2/結果の画面 色つき.svg"', 'file = "../D2-2/音.MP3"')
            .replace("mark = [2, 37, 96, 21]\n", "").replace("mark = [2, 45, 96, 13]\n", "") + VIDEOS)


def media_files(root: Path) -> None:
    """The sounds and the videos of `media_data`. The videos are only named so: the page is made of where they are."""
    for name, data in (("D2-1/音.wav", wav()), ("D2-2/音.MP3", wav()), ("D2-1/動き.webm", b"\0" * 16),
                       ("D2-2/動き.MOV", b"\0" * 16)):
        (root / "branchrail" / "artifacts" / name).write_bytes(data)


class _Demo(Temp):

    def demo(self, data: str | None = None, lang: str = "ja") -> Path:
        """A copy of the demo, with the data of the comparison page of D2 (as it is, or as `data` has it)."""
        root = self.tmp / "demo"
        shutil.copytree(DEMO, root)
        for path in root.rglob("*"):
            path.chmod(0o666 if path.is_file() else 0o777)
        folder = root / "branchrail" / "artifacts" / "D2"
        folder.mkdir()
        text = (DATA / "comparison.toml").read_text(encoding="utf-8") if data is None else data
        (folder / "comparison.toml").write_text(text, encoding="utf-8", newline="\n")
        shutil.copy(DATA / "screen-test.md", root / "docs" / "screen-test.md")
        if lang != "ja":
            config = root / "branchrail" / "config.toml"
            config.write_text(config.read_text(encoding="utf-8").replace('lang = "ja"', f'lang = "{lang}"'),
                              encoding="utf-8", newline="\n")
        return root

    def item(self, root: Path, item_id: str):
        return next(i for i in records.load(root).items if i.id == item_id)

    def text(self, root: Path) -> str:
        return (root / PAGE).read_text(encoding="utf-8")

    def tmp_reset(self) -> None:
        if (self.tmp / "demo").exists():
            remove_tree(self.tmp / "demo")

    def shown(self, root: Path) -> str:
        """What the page at PAGE shows: "" (no page), "held" (the data has mistakes: no comparison) or
        "comparison"."""
        if not (root / PAGE).exists():
            return ""
        text = self.text(root)
        held = "このページのデータにエラーがあるので、修正するまで比較を表示しません。" in text or "The comparison is not shown" in text
        if held:
            self.assertNotIn("<table", text)                 # nothing of the comparison is left on it
        return "held" if held else "comparison"


class Page(_Demo):

    def test_the_data_of_the_made_up_project_has_no_mistake(self) -> None:
        root = self.demo()
        project = records.load(root)
        data, found = comparison.read(project, self.item(root, "D2"))
        self.assertEqual([m.code for m in found], [])
        self.assertEqual(len(data["option"]), 3)

    def test_ask_makes_the_page_in_the_form_of_the_design(self) -> None:
        root = self.demo()
        code, out, err = call(root, *ASK)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.splitlines()[:2], ["D2 を判断待ちにしました（画面02）", f"比較ページ: {PAGE}"])
        page = self.text(root)
        headings = re.findall(r"<h2>(.*?)</h2>", page)
        self.assertEqual(headings, ["1. 依頼事項と推奨案", "2. 比較表", "3. 画面の比較", "4. 測定値",
                                    "5. 決定後の作業と、確認していない範囲"])
        self.assertIn("推奨: 案 D2-1（該当の箇所を 2 行で出す）。", page)
        self.assertIn('<div class="if"><span>推奨が変わる条件</span>', page)
        rows = re.findall(r'<tr class="(\w*)"><td><b>(.*?)</b>', page.split('<table class="cmp">')[1].split("</table>")[0])
        self.assertEqual(rows, [("now", "現状"), ("rec", "案 D2-1"), ("", "案 D2-2")])
        self.assertEqual(re.findall(r"<td>(推奨|入れる（推奨）|入れない)?</td></tr>", page.split('<table class="cmp">')[1].split("</table>")[0]),
                         ["推奨", ""])
        figures = re.findall(r'<figure class="(\w*)" style="--c:(#\w+)"><div class="cap"><b>(.*?)</b>', page)
        self.assertEqual(figures, [("rec", comparison.BLUE, "案 D2-1 該当の箇所を 2 行で出す"),
                                   ("", comparison.OTHERS[0], "案 D2-2 該当の語に色を付ける")])
        self.assertEqual(page.count('<span class="badge">推奨</span>'), 1)
        self.assertIn('<i class="mark" style="left:2%;top:37%;width:96%;height:21%"></i>', page)
        self.assertIn('src="../D2-1/%E7%B5%90', page)                       # the picture of the alternative's item
        self.assertIn('<a href="../../../docs/screen-test.md">docs/screen-test.md</a>', page)
        self.assertIn("記録の項目 D2・判断待ち・2026-11-13 に質問した", page)
        self.assertNotIn('class="done"', page)
        _, now, _ = call(root, "now", "--at", AT)
        self.assertIn(f"（比較ページ: {PAGE}）", now)
        self.assertEqual([f.code for f in checks.run(records.load(root)) if f.code.startswith("comparison")], [])

    def test_broken_data_stops_ask_and_writes_nothing(self) -> None:
        good = (DATA / "comparison.toml").read_text(encoding="utf-8")
        option_2 = good.index('[[option]]\nname = "案 D2-2"')
        broken = {    # name: (the data, the code that must be said)
            "no recommendation": (good.replace('recommend = "', 'recommended_text = "', 1), "comparison-field"),
            "a word that is not a field": (good.replace("changes_if =", "change_if =", 1), "comparison-key"),
            "the lists after a table": (good.replace('after = ["選んだ案を、検索の結果の画面に入れる"]\n', "", 1)
                                        + 'after = ["選んだ案を入れる"]\n', "comparison-key"),
            "choose is not one or some": (good.replace('choose = "one"', 'choose = "two"'), "comparison-choose"),
            "nothing recommended": (good.replace("recommended = true\n", ""), "comparison-recommended"),
            "2 recommended, choose one": (good[:option_2] + good[option_2:].replace('item = "D2-2"', 'item = "D2-2"\nrecommended = true'),
                                          "comparison-recommended"),
            "the way it is now recommended": (good.replace("now = true", "now = true\nrecommended = true"), "comparison-now"),
            "1 alternative": (good[:option_2] + good[good.index("[[dropped]]"):].replace('option = "案 D2-2"', 'option = "案 D2-1"'),
                              "comparison-options"),
            "the same name twice": (good.replace('name = "案 D2-2"', 'name = "案 D2-1"'), "comparison-name"),
            "no drawback": (good.replace('demerit = "言い換えた語には色が付かず、なぜ出たかが分からない"\n', ""), "comparison-field"),
            "a flag that is text": (good.replace("now = true", 'now = "yes"'), "comparison-field"),
            "an item that is not there": (good.replace('item = "D2-2"', 'item = "D9"'), "comparison-item"),
            "a picture of no alternative": (good.replace('option = "案 D2-2"', 'option = "案 X"'), "comparison-image-option"),
            "a picture that is not there": (good.replace("色つき.svg", "白黒.svg"), "comparison-file"),
            "a picture outside the project": (good.replace("../D2-2/結果の画面 色つき.svg", "../../../../outside.svg"),
                                              "comparison-file"),
            "a line out of its picture": (good.replace("[2, 45, 96, 13]", "[2, 95, 96, 13]"), "comparison-mark"),
            "a source that is not there": (good.replace("docs/screen-test.md", "docs/none.md"), "comparison-source"),
            "a text that is not in its source": (good.replace("| D2-1 | 17/20 |", "| D2-1 | 18/20 |"), "comparison-quote"),
            "a record file as the source": (good.replace('source = "docs/screen-test.md"', 'source = "branchrail/items/D2.md"')
                                            .replace('quote = "| D2-1 | 17/20 |"', 'quote = "id: D2"'), "comparison-source"),
            "not TOML": (good.replace('choose = "one"', "choose = one"), "comparison-unreadable"),
        }
        for name, (data, code) in broken.items():
            with self.subTest(name):
                self.tmp_reset()
                root = self.demo(data)
                (self.tmp / "outside.svg").write_text("<svg/>", encoding="utf-8")     # there, but outside the project
                before = (root / "branchrail" / "items" / "D2.md").read_bytes()
                status, out, err = call(root, *ASK)
                self.assertEqual(status, 1, out)
                self.assertTrue(err.startswith("中断しました。比較ページのデータ branchrail/artifacts/D2/comparison.toml にエラーがあります。"), err)
                self.assertIn(f"[{code}]", err)
                self.assertEqual((root / "branchrail" / "items" / "D2.md").read_bytes(), before)
                self.assertFalse((root / PAGE).exists())
        self.assertEqual(len(broken), 20)

    def test_the_page_shows_the_decision_and_keeps_its_values_after_it(self) -> None:
        root = self.demo()
        self.assertEqual(call(root, *ASK)[0], 0)
        code, _, err = call(root, "pick", "D2", "案 D2-1 にする", "--keep", "D2-1", "--drop", "D2-2", "--by", "画面02", "--at", LATER)
        self.assertEqual((code, err), (0, ""))
        page = self.text(root)
        self.assertIn('<div class="done"><b>決定（2026-11-13）</b> 案 D2-1 にする</div>', page)
        self.assertIn("<small>D2-2・中止</small>", page)
        self.assertIn("記録の項目 D2・2026-11-13 に質問した", page)
        # after the decision the source may change: the page is still made, with the value of the question
        source = root / "docs" / "screen-test.md"
        source.write_text("書き直した\n", encoding="utf-8", newline="\n")
        self.assertEqual(call(root, "set", "D2-1", "done", "--evidence", "17 件", "docs/eval.md", "単語だけ", "--by", "画面02",
                              "--at", LATER)[0], 0)
        self.assertIn("<small>D2-1・完了</small>", self.text(root))
        self.assertEqual([f.code for f in checks.run(records.load(root)) if f.code.startswith("comparison")], [])

    def test_a_page_belongs_to_its_question_and_another_question_does_not_take_it(self) -> None:
        root = self.demo()
        self.assertEqual(call(root, *ASK)[0], 0)
        self.assertEqual(call(root, "pick", "D2", "案 D2-1 にする", "--keep", "D2-1", "--by", "画面02", "--at", LATER)[0], 0)
        code, out, err = call(root, "ask", "D2", "結果に日付も出すか", "推奨は出す", "--by", "画面02", "--at", LATER)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("比較ページのデータ branchrail/artifacts/D2/comparison.toml は、別の質問「検索の結果に、該当の箇所をどう出すか」"
                      "のものです。", out)
        self.assertNotIn("比較ページ: ", out)
        self.assertNotIn("先に branchrail/artifacts/D2/comparison.toml を書いてから", out)   # the data is there
        page = self.text(root)
        self.assertIn('<div class="done"><b>決定（2026-11-13）</b> 案 D2-1 にする</div>', page)   # the page of the first question
        self.assertIn("記録の項目 D2・2026-11-13 に質問した", page)
        _, now, _ = call(root, "now", "--at", LATER)
        self.assertNotIn("比較ページ: ", now)
        (root / "docs" / "screen-test.md").write_text("書き直した\n", encoding="utf-8", newline="\n")
        self.assertEqual([f.code for f in checks.run(records.load(root)) if f.code.startswith("comparison")], [])
        _, now, _ = call(root, "now", "--at", LATER)      # the data of another question: its mistakes are not this one's
        self.assertNotIn("比較ページのデータにエラー", now)

    def test_now_says_that_the_data_has_mistakes_in_place_of_a_page_that_is_not_made(self) -> None:
        """The question came first, and the data written after it has a mistake. No page is made,
        and `now` says so in place of the place of the page. Mended, `build` makes the page and `now` gives its place.
        A source changed after that: the page says the data has mistakes in the place of the comparison, and `now`
        says the data has mistakes again."""
        good = (DATA / "comparison.toml").read_text(encoding="utf-8")
        root = self.demo()
        data = root / "branchrail" / "artifacts" / "D2" / "comparison.toml"
        data.unlink()
        self.assertEqual(call(root, *ASK)[0], 0)
        mistakes = "（比較ページのデータにエラーがあるため、branchrail check を実行してください）"
        for broken in (good.replace('option = "案 D2-2"', 'option = "案 X"'), good.replace('choose = "one"', "choose = one")):
            data.write_text(broken, encoding="utf-8", newline="\n")
            self.assertEqual(call(root, "build")[0], 0)
            self.assertEqual(self.shown(root), "held")
            _, now, _ = call(root, "now", "--at", AT)
            self.assertIn(mistakes, now)
            self.assertNotIn(PAGE, now)
        _, now, _ = call(root, "now", "--at", AT, lang="en")
        self.assertIn(" (the data of the comparison page has mistakes: branchrail check)", now)
        data.write_text(good, encoding="utf-8", newline="\n")
        self.assertEqual(call(root, "build")[0], 0)
        _, now, _ = call(root, "now", "--at", AT)
        self.assertEqual((f"（比較ページ: {PAGE}）" in now, mistakes in now), (True, False))
        (root / "docs" / "screen-test.md").write_text("書き直した\n", encoding="utf-8", newline="\n")
        _, now, _ = call(root, "now", "--at", AT)
        self.assertEqual((f"（比較ページ: {PAGE}）" in now, mistakes in now), (False, True))
        self.assertEqual(self.shown(root), "held")        # `now` makes the diagram again, and the page says so

    def test_build_says_whether_the_page_of_a_waiting_item_is_made(self) -> None:
        """Positive control: the question came first; data with a mistake, then mended. `build` says
        each time, after the line of the diagram, whether the page is made, and the comparison made before the mistake
        goes: the page says the data has mistakes."""
        good = (DATA / "comparison.toml").read_text(encoding="utf-8")
        root = self.demo()
        data = root / "branchrail" / "artifacts" / "D2" / "comparison.toml"
        data.unlink()
        self.assertEqual(call(root, *ASK)[0], 0)
        made = "D2 の比較ページ: branchrail/artifacts/D2/comparison.html"
        mistakes = "D2 の比較ページは作成できませんでした。データにエラーがあります。検査を実行してください: branchrail check"
        said = []
        for text in (None, good, good.replace('option = "案 D2-2"', 'option = "案 X"'), good):
            if text is not None:
                data.write_text(text, encoding="utf-8", newline="\n")
            code, out, err = call(root, "build")
            self.assertEqual((code, err, out.startswith("図: ")), (0, "", True), out)
            said.append((out.splitlines()[1:], self.shown(root)))
        self.assertEqual(said, [([], ""), ([made], "comparison"), ([mistakes], "held"), ([made], "comparison")])
        self.assertEqual(call(root, "build", lang="en")[1].splitlines()[1:],
                         ["Comparison page of D2: branchrail/artifacts/D2/comparison.html"])
        data.write_text(good.replace('choose = "one"', "choose = one"), encoding="utf-8", newline="\n")   # not TOML
        self.assertEqual(call(root, "build", lang="en")[1].splitlines()[1:],
                         ["The comparison page of D2 was not made: its data has mistakes (branchrail check)"])
        self.assertEqual(self.shown(root), "held")
        self.assertIn("比較ページのデータを読み込めません: TOMLDecodeError", self.text(root))

    def test_build_says_nothing_of_the_pages_of_items_that_do_not_wait(self) -> None:
        """Negative controls: data that no question has taken yet, mended or not TOML (nothing is said; not TOML, the
        page says the data has mistakes); a page that the code could not make while the item waits
        (nothing is said, nothing is removed); and the page of a question that is decided (it stays as it was made)."""
        good = (DATA / "comparison.toml").read_text(encoding="utf-8")
        root = self.demo()
        data = root / "branchrail" / "artifacts" / "D2" / "comparison.toml"
        for text, shown in ((good, "comparison"), (good.replace('choose = "one"', "choose = one"), "held")):
            data.write_text(text, encoding="utf-8", newline="\n")
            code, out, _ = call(root, "build")
            self.assertEqual((code, out.splitlines()[1:], self.shown(root)), (0, [], shown), out)
        data.write_text(good, encoding="utf-8", newline="\n")
        self.assertEqual(call(root, *ASK)[0], 0)
        with mock.patch.object(comparison, "page", side_effect=RuntimeError("a mistake in the code of the page")):
            code, out, _ = call(root, "build")
        self.assertEqual((code, out.splitlines()[1:], (root / PAGE).exists()), (0, [], True), out)
        self.assertEqual(call(root, "pick", "D2", "案 D2-1 にする", "--keep", "D2-1", "--by", "画面02", "--at", LATER)[0], 0)
        (root / "docs" / "screen-test.md").write_text("書き直した\n", encoding="utf-8", newline="\n")
        code, out, _ = call(root, "build")
        self.assertEqual((code, out.splitlines()[1:], self.shown(root)), (0, [], "comparison"), out)
        self.assertIn("決定（", self.text(root))
        data.write_text(good.replace('choose = "one"', "choose = one"), encoding="utf-8", newline="\n")  # not TOML
        self.assertEqual(call(root, "build")[0], 0)
        self.assertEqual(self.shown(root), "comparison")

    def test_data_with_a_mistake_before_the_question_shows_no_comparison(self) -> None:
        """The page made from good data, before the question, gives way to a page that says the data
        has mistakes, lists them as `check` does, and gives the words to tell the AI. Mended, the comparison is back."""
        good = (DATA / "comparison.toml").read_text(encoding="utf-8")
        for lang, tell in (("ja", "AI に「branchrail check のエラーを修正してください」と伝えてください。"),
                           ("en", "Tell the AI: &quot;Correct the mistakes that branchrail check finds.&quot;")):
            with self.subTest(lang):
                self.tmp_reset()
                root = self.demo(lang=lang)
                data = root / "branchrail" / "artifacts" / "D2" / "comparison.toml"
                self.assertEqual(call(root, "build", lang=lang)[0], 0)
                self.assertEqual(self.shown(root), "comparison")
                data.write_text(good.replace('option = "案 D2-2"', 'option = "案 X"'), encoding="utf-8", newline="\n")
                code, out, _ = call(root, "build", lang=lang)
                self.assertEqual((code, out.splitlines()[1:], self.shown(root)), (0, [], "held"), out)
                page = self.text(root)
                self.assertIn(tell, page)
                self.assertIn("branchrail/artifacts/D2/comparison.toml", page)
                self.assertEqual(page.count("<li>"), 1, page)
                data.write_text(good, encoding="utf-8", newline="\n")
                self.assertEqual(call(root, "build", lang=lang)[0], 0)
                self.assertEqual(self.shown(root), "comparison")

    def test_data_that_no_question_has_taken_yet(self) -> None:
        root = self.demo()
        self.assertEqual(call(root, "build")[0], 0)
        self.assertIn("記録の項目 D2・まだ質問していない", self.text(root))

    def test_alternatives_that_can_be_combined(self) -> None:
        good = (DATA / "comparison.toml").read_text(encoding="utf-8")
        root = self.demo(good.replace('choose = "one"', 'choose = "some"')
                         .replace('item = "D2-2"', 'item = "D2-2"' + chr(10) + "recommended = true"))
        self.assertEqual(call(root, *ASK)[0], 0)
        page = self.text(root)
        self.assertIn("（組み合わせられる案から、入れる案を決めてください）", page)
        self.assertEqual(re.findall(r"<td>(入れる（推奨）|入れない)</td></tr>", page), ["入れる（推奨）", "入れる（推奨）"])
        self.assertEqual(page.count('<span class="badge">推奨</span>'), 2)

    def test_the_text_of_the_data_is_shown_as_text(self) -> None:
        good = (DATA / "comparison.toml").read_text(encoding="utf-8")
        root = self.demo(good.replace('change = "結果に、文書の題名だけを出す"', 'change = "<b>題名</b> & 日付"'))
        self.assertEqual(call(root, *ASK)[0], 0)
        page = self.text(root)
        self.assertIn("&lt;b&gt;題名&lt;/b&gt; &amp; 日付", page)
        self.assertNotIn("<b>題名</b>", page)

    def test_data_with_a_mistake_makes_no_page_and_the_diagram_is_made(self) -> None:
        good = (DATA / "comparison.toml").read_text(encoding="utf-8")
        for mistake in (('option = "案 D2-2"', 'option = "案 X"'), ("| D2-1 | 17/20 |", "| D2-1 | 18/20 |")):
            with self.subTest(mistake[1]):
                self.tmp_reset()
                root = self.demo(good.replace(*mistake))
                code, out, err = call(root, "build")
                self.assertEqual((code, err), (0, ""))
                self.assertTrue(out.startswith("図: "), out)
                self.assertEqual(self.shown(root), "held")

    def test_a_page_that_cannot_be_made_leaves_the_diagram_to_be_made(self) -> None:
        root = self.demo()
        with mock.patch.object(comparison, "page", side_effect=RuntimeError("a mistake in the code of the page")):
            code, out, err = call(root, "build")
        self.assertEqual((code, err, out.startswith("図: ")), (0, "", True))
        self.assertFalse((root / PAGE).exists())

    def test_check_shows_the_mistakes_while_the_item_waits(self) -> None:
        root = self.demo()
        self.assertEqual(call(root, *ASK)[0], 0)
        (root / "docs" / "screen-test.md").write_text("書き直した\n", encoding="utf-8", newline="\n")
        found = [(f.level, f.code, f.path) for f in checks.run(records.load(root)) if f.code.startswith("comparison")]
        self.assertEqual(found, [("warning", "comparison-quote", "branchrail/artifacts/D2/comparison.toml")])

    def test_the_commands_point_to_the_page_when_alternatives_are_compared(self) -> None:
        root = self.demo()
        (root / "branchrail" / "artifacts" / "D2" / "comparison.toml").unlink()
        hint = ("比較ページにして見せるなら、branchrail/artifacts/D2/comparison.toml に、question をこの質問と同じ文にして書き、"
                "branchrail build を実行してください（書き方は、この skill のフォルダの references/comparison.ja.md にあります）")
        code, out, _ = call(root, *ASK)
        self.assertEqual(code, 0)
        self.assertIn(hint, out)                         # after the question: what can still be done
        self.assertNotIn("書いてから ask を実行してください", out)
        self.assertNotIn("比較ページ: ", out)
        said = []
        for title in ("日付の順", "名前の順", "件数の順"):                  # the line is printed once: with the 2nd alternative
            code, out, _ = call(root, "add", "E4", title, "--option", "--by", "画面02", "--at", LATER)
            self.assertEqual(code, 0)
            said.append("先に branchrail/artifacts/E4/comparison.toml を書いてから ask を実行してください" in out)
        self.assertEqual(said, [False, True, False])
        code, out, _ = call(root, "add", "E3", "名前の順", "--by", "画面02", "--at", LATER)
        self.assertNotIn("比較ページ", out)                                   # not an alternative
        for title in ("一覧", "表"):                    # 2 items without the mark: the 1st alternative makes 3 to compare
            self.assertEqual(call(root, "add", "E2", title, "--by", "画面02", "--at", LATER)[0], 0)
        _, out, _ = call(root, "add", "E2", "地図", "--option", "--by", "画面02", "--at", LATER)
        self.assertIn("先に branchrail/artifacts/E2/comparison.toml を書いてから ask を実行してください", out)
        english = call(root, "ask", "E4", "Which order", "Dates", "--by", "画面02", "--at", LATER, lang="en")[1]
        self.assertIn("To show this question as a comparison page, write branchrail/artifacts/E4/comparison.toml with its "
                      "question in the same words as this one, then run branchrail build", english)

    def test_the_setting_turns_the_pointing_off(self) -> None:
        root = self.demo()
        (root / "branchrail" / "artifacts" / "D2" / "comparison.toml").unlink()
        config = root / "branchrail" / "config.toml"
        config.write_text(config.read_text(encoding="utf-8") + "comparison_page = false\n", encoding="utf-8", newline="\n")
        code, out, _ = call(root, *ASK)
        self.assertEqual(code, 0)
        self.assertNotIn("比較ページ", out)
        config.write_text(config.read_text(encoding="utf-8").replace("= false", '= "no"'), encoding="utf-8", newline="\n")
        found = [(f.code, f.args.get("field")) for f in checks.run(records.load(root)) if f.code == "config-value"]
        self.assertEqual(found, [("config-value", "comparison_page")])

    def test_the_setting_off_still_makes_a_page_from_data(self) -> None:
        root = self.demo()
        config = root / "branchrail" / "config.toml"
        config.write_text(config.read_text(encoding="utf-8") + "comparison_page = false\n", encoding="utf-8", newline="\n")
        code, out, _ = call(root, *ASK)
        self.assertIn(f"比較ページ: {PAGE}", out)

    def test_english_records_give_english_headings(self) -> None:
        root = self.demo(lang="en")
        self.assertEqual(call(root, *ASK, lang=None)[0], 0)
        page = self.text(root)
        self.assertEqual(re.findall(r"<h2>(.*?)</h2>", page)[:2], ["1. What to decide, and the recommendation", "2. Comparison"])
        self.assertIn('<html lang="en">', page)
        self.assertIn("Item D2, Needs decision, asked on 2026-11-13", page)

    def test_a_link_and_a_picture_may_carry_the_end_of_their_address(self) -> None:
        """Negative controls: a prototype opened with a query and a fragment, a picture with a fragment,
        and a file with `#` in its name make no mistake, and the page keeps the end of each address. Positive control:
        the file in front of a query is not there, and the mistake names that file, without the query."""
        good = (DATA / "comparison.toml").read_text(encoding="utf-8")
        link = ('\n[[link]]\ntext = "見本"\nfile = "../D2-1/mock/index.html?tab=2&size=s&名前=案 1#top"\n'
                '\n[[link]]\ntext = "記号の入った名前"\nfile = "a#b.html"\n'
                '\n[[link]]\ntext = "公開の見本"\nfile = "https://example.com/mock/?tab=2&size=s"\n')
        root = self.demo(good.replace('file = "../D2-1/結果の画面 2 行.svg"', 'file = "../D2-1/結果の画面 2 行.svg#top"')
                         + link)
        (root / "branchrail" / "artifacts" / "D2-1" / "mock").mkdir()
        (root / "branchrail" / "artifacts" / "D2-1" / "mock" / "index.html").write_text("<p>見本</p>", encoding="utf-8")
        (root / "branchrail" / "artifacts" / "D2" / "a#b.html").write_text("<p>a</p>", encoding="utf-8")
        code, out, err = call(root, *ASK)
        self.assertEqual((code, err), (0, ""), out)
        page = self.text(root)
        self.assertIn('href="../D2-1/mock/index.html?tab=2&amp;size=s&amp;%E5%90%8D%E5%89%8D=%E6%A1%88%201#top"', page)
        self.assertIn('href="a%23b.html"', page)
        self.assertIn('href="https://example.com/mock/?tab=2&amp;size=s"', page)
        self.assertIn('src="../D2-1/%E7%B5%90%E6%9E%9C%E3%81%AE%E7%94%BB%E9%9D%A2%202%20%E8%A1%8C.svg#top"', page)
        self.tmp_reset()
        root = self.demo(good + link.replace("mock/index.html?", "mock/none.html?"))
        (root / "branchrail" / "artifacts" / "D2" / "a#b.html").write_text("<p>a</p>", encoding="utf-8")
        status, _, err = call(root, *ASK)
        self.assertEqual(status, 1)
        self.assertIn("比較ページ: ファイル ../D2-1/mock/none.html がないか、プロジェクトの外にあります  [comparison-file]", err)
        self.assertEqual(err.count("[comparison-file]"), 1, err)

    def test_sounds_and_videos_are_played_on_the_page(self) -> None:
        """Negative control: each alternative with a sound and a video, a video with a line; the page
        plays them where the pictures are, and says so. The data of the made-up project, with pictures only, does not."""
        root = self.demo(media_data())
        media_files(root)
        code, out, err = call(root, *ASK)
        self.assertEqual((code, err), (0, ""), out)
        page = self.text(root)
        self.assertEqual(re.findall(r'<(audio|video) controls preload="metadata" src="([^"]*)"', page),
                         [("audio", "../D2-1/%E9%9F%B3.wav"), ("audio", "../D2-2/%E9%9F%B3.MP3"),
                          ("video", "../D2-1/%E5%8B%95%E3%81%8D.webm#t=0.5"), ("video", "../D2-2/%E5%8B%95%E3%81%8D.MOV")])
        self.assertEqual(page.count("<img"), 0)
        self.assertEqual(page.count('<i class="mark"'), 1)
        self.assertIn("音と動画は、このページの中で再生できます。", page)
        self.tmp_reset()
        root = self.demo()
        self.assertEqual(call(root, *ASK)[0], 0)
        self.assertNotIn("再生できる", self.text(root))

    def test_a_sound_or_a_video_that_is_not_there_or_a_line_on_a_sound_stops_ask(self) -> None:
        """Positive controls: the same checks as for pictures, and a line on a sound."""
        broken = {
            "a sound that is not there": (media_data().replace("音.MP3", "音2.MP3"), "comparison-file"),
            "a video that is not there": (media_data().replace("動き.MOV", "動き2.MOV"), "comparison-file"),
            "a sound outside the project": (media_data().replace("../D2-2/音.MP3", "../../../../outside.wav"),
                                            "comparison-file"),
            "a line on a sound": (media_data().replace('file = "../D2-2/音.MP3"', 'file = "../D2-2/音.MP3"\nmark = [0, 0, 9, 9]'),
                                  "comparison-mark-sound"),
        }
        for name, (data, code) in broken.items():
            with self.subTest(name):
                self.tmp_reset()
                root = self.demo(data)
                media_files(root)
                (self.tmp / "outside.wav").write_bytes(wav())
                status, _, err = call(root, *ASK)
                self.assertEqual(status, 1)
                self.assertEqual(re.findall(r"\[(comparison-[a-z-]+)\]", err), [code], err)
                self.assertFalse((root / PAGE).exists())
        self.assertIn("比較ページ: 音のファイル ../D2-2/音.MP3 に、枠 [0, 0, 9, 9] が付いています。", err)

    def test_a_page_that_is_the_same_is_not_written_again(self) -> None:
        root = self.demo()
        self.assertEqual(call(root, *ASK)[0], 0)
        page = root / PAGE
        page.write_bytes(page.read_bytes())
        before = page.stat().st_mtime_ns
        self.assertEqual(call(root, "build")[0], 0)
        self.assertEqual(page.stat().st_mtime_ns, before)
        self.assertEqual(comparison.pages(records.load(root)), {})


class PageInTheBrowser(_Demo):
    """The page at the width of the user's screen (1,273 px) and of a phone (380 px): nothing goes out at the side,
    and every picture is drawn."""

    def test_nothing_goes_out_at_the_side_and_the_pictures_are_drawn(self) -> None:
        import test_map as T
        root = self.demo()
        self.assertEqual(call(root, *ASK)[0], 0)
        page = root / PAGE
        probe = ('<div class="stat" id="stat" style="display:none"></div><script>addEventListener("load",()=>{'
                 'const W=document.body.getBoundingClientRect().right, s=document.getElementById("stat");'
                 's.dataset.past=[...document.body.querySelectorAll("*")].filter(e=>e.getBoundingClientRect().right>W+1).length;'
                 's.dataset.pictures=[...document.images].filter(i=>i.naturalWidth>0).length+"/"+document.images.length;});</script></body>')
        for width in (1273, 380):
            with self.subTest(width=width):
                narrow = f"<style>body{{width:{width}px}}</style>" if width < 512 else ""
                added = page.with_name("probe.html")
                added.write_text(self.text(root).replace("</head>", narrow + "</head>", 1).replace("</body>", probe, 1),
                                 encoding="utf-8", newline="\n")
                got = T.stat(T.opened(added, "", (max(width, 512) + 22, 900)))
                self.assertEqual((got.get("past"), got.get("pictures")), ("0", "2/2"))

    def test_sounds_and_videos_stay_inside_and_the_sounds_load(self) -> None:
        """The players are as wide as the pictures were, and the sounds can be played (the browser
        read how long they are). The videos are only named so, and are measured for their width."""
        import test_map as T
        root = self.demo(media_data())
        media_files(root)
        self.assertEqual(call(root, *ASK)[0], 0)
        page = root / PAGE
        probe = ('<div class="stat" id="stat" style="display:none"></div><script>addEventListener("load",()=>setTimeout(()=>{'
                 'const W=document.body.getBoundingClientRect().right, s=document.getElementById("stat");'
                 's.dataset.past=[...document.body.querySelectorAll("*")].filter(e=>e.getBoundingClientRect().right>W+1).length;'
                 'const a=[...document.querySelectorAll("audio")];'
                 's.dataset.sounds=a.filter(x=>x.readyState>0&&x.duration>0).length+"/"+a.length;'
                 's.dataset.players=[...document.querySelectorAll("audio,video")].filter(x=>x.getBoundingClientRect().width'
                 '>=x.closest("figure").getBoundingClientRect().width-30).length;'
                 '},1500));</script></body>')
        for width in (1273, 380):
            with self.subTest(width=width):
                narrow = f"<style>body{{width:{width}px}}</style>" if width < 512 else ""
                added = page.with_name("probe.html")
                added.write_text(self.text(root).replace("</head>", narrow + "</head>", 1).replace("</body>", probe, 1),
                                 encoding="utf-8", newline="\n")
                got = T.stat(T.opened(added, "", (max(width, 512) + 22, 900)))
                self.assertEqual((got.get("past"), got.get("sounds"), got.get("players")), ("0", "2/2", "4"))



if __name__ == "__main__":
    unittest.main()
