"""Tests for the list of changes in tests/mutants.py.

    python -m unittest discover tests

Each entry of the list replaces 1 piece of text in the code. A change to the code can take that text away,
and a run of some entries by name (`python tests/mutants.py <part of a name>`) does not look at the others.
Negative control: every old text of the list is in the code exactly once. Positive controls: an entry whose
old text is not in the code, and an entry whose old text is there more than once, are named, and only they.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import mutants  # noqa: E402


class OldTexts(unittest.TestCase):
    def test_every_old_text_is_in_the_code_exactly_once(self) -> None:
        self.assertGreater(len(mutants.MUTANTS), 1000)
        self.assertEqual(mutants.not_once(mutants.MUTANTS), [])

    def test_an_old_text_that_is_not_in_the_code_is_named(self) -> None:
        for place in (0, len(mutants.MUTANTS) // 2, len(mutants.MUTANTS) - 1):
            with self.subTest(place=place):
                entries = list(mutants.MUTANTS)
                name, rel, old, *rest = entries[place]
                entries[place] = (name, rel, old + " (a text that is in no file)", *rest)
                self.assertEqual(mutants.not_once(entries), [name])

    def test_an_old_text_that_is_in_the_code_more_than_once_is_named(self) -> None:
        name, rel, old, *rest = mutants.MUTANTS[0]
        code = (mutants.REPO / rel).read_text(encoding="utf-8")
        self.assertGreater(code.count("\n"), 1)
        entries = [(name, rel, "\n", *rest), *mutants.MUTANTS[1:]]
        self.assertEqual(mutants.not_once(entries), [name])


class TestNames(unittest.TestCase):
    """The tests that an entry names in its 5th part are there. A name that is not makes the run fail at loading,
    and the change is then said to be noticed although no test looked at it."""

    def test_every_named_test_is_there(self) -> None:
        names = sorted({entry[4] for entry in mutants.MUTANTS if len(entry) > 4})
        self.assertGreater(len(names), 10)
        self.assertEqual([name for name in names if not named(name)], [])

    def test_a_name_that_is_not_there_is_found(self) -> None:
        self.assertTrue(named("tests.test_reading.NowOnDemo"))
        self.assertFalse(named("tests.test_reading.NowOnDemos"))
        self.assertFalse(named("tests.test_map.PageOfTheDemo."))


def named(name: str) -> bool:
    """Whether `python -m unittest <name>` finds tests by that name, as the run of an entry calls it from the top of
    the repository. The folder of the tests is the one on the path here, also under tests/run_parallel.py."""
    loader = unittest.TestLoader()
    tests, suites = [], [loader.loadTestsFromName(name.removeprefix("tests."))]
    while suites:
        for test in suites.pop():
            (suites if isinstance(test, unittest.TestSuite) else tests).append(test)
    return bool(tests) and not loader.errors and not any(type(test).__name__ == "_FailedTest" for test in tests)


if __name__ == "__main__":
    unittest.main()
