"""Run all the tests with 1 process for each test class, several processes at a time.

    python tests/run_parallel.py              (4 processes)
    python tests/run_parallel.py --jobs 2     (another number of processes)
    python tests/run_parallel.py test_docs    (only the classes whose name has one of the words)

It finds the tests as `python -m unittest discover tests` does, and runs each class in a process of its own,
the longest first: the seconds of each class in the last run are kept in tests/_parallel/times.json. A line
is printed as each class ends. At the end it prints the tests that failed with what they printed, and whether
the computer was on mains power at the start and at the end: on a battery the tests take longer.
The exit code is 0 when every test passed.
"""
from __future__ import annotations

import argparse
import ctypes
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TESTS = Path(__file__).resolve().parent
REPO = TESTS.parent
TIMES = TESTS / "_parallel" / "times.json"
LIMIT = 60 * 60                  # a class that runs longer is stopped and counted as failed
GUESS = 2.0                      # seconds for each test of a class that has no time yet


def power() -> str:
    """Where the power comes from: "mains", "battery" or "unknown"."""
    if os.name == "nt":
        class Status(ctypes.Structure):
            _fields_ = [("ac", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte),
                        ("saver", ctypes.c_ubyte), ("left", ctypes.c_ulong), ("full", ctypes.c_ulong)]
        status = Status()
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
            return "unknown"
        return {0: "battery", 1: "mains"}.get(status.ac, "unknown")
    supplies = [p for p in Path("/sys/class/power_supply").glob("*")
                if (p / "type").is_file() and (p / "type").read_text().strip() == "Mains"]
    if not supplies:
        return "unknown"
    return "mains" if any((p / "online").read_text().strip() == "1" for p in supplies) else "battery"


def classes(words: list[str]) -> tuple[dict[str, int], list[str]]:
    """The test classes with their numbers of tests, and the modules that could not be imported."""
    sys.path.insert(0, str(TESTS))
    found: dict[str, int] = {}
    broken: list[str] = []

    def walk(suite: unittest.TestSuite) -> None:
        for test in suite:
            if isinstance(test, unittest.TestSuite):
                walk(test)
            elif type(test).__name__ == "_FailedTest":
                broken.append(test.id().rsplit(".", 1)[-1])
            else:
                name = f"{type(test).__module__}.{type(test).__qualname__}"
                found[name] = found.get(name, 0) + 1

    walk(unittest.TestLoader().discover(str(TESTS), top_level_dir=str(TESTS)))
    if words:
        found = {name: count for name, count in found.items() if any(w in name for w in words)}
    return found, broken


def one(name: str, out: Path) -> None:
    """Run 1 class in this process, and write what happened to `out` as JSON."""
    sys.path.insert(0, str(TESTS))
    began = time.monotonic()
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=0).run(unittest.TestLoader().loadTestsFromName(name))
    failed = [[test.id(), text] for test, text in result.failures + result.errors]
    failed += [[test.id(), "unexpected success"] for test in result.unexpectedSuccesses]
    out.write_text(json.dumps({"run": result.testsRun, "skipped": len(result.skipped), "failed": failed,
                               "seconds": time.monotonic() - began}), encoding="utf-8")


def run(name: str, folder: Path) -> dict:
    """Run 1 class in a process of its own. What the process prints goes to a file, and is read when it fails."""
    out, log = folder / f"{name}.json", folder / f"{name}.log"
    env = {**os.environ, "PYTHONUTF8": "1"}
    began = time.monotonic()
    with log.open("wb") as sink:
        try:
            subprocess.run([sys.executable, "-u", str(Path(__file__).resolve()), "--one", name, "--out", str(out)],
                           cwd=REPO, env=env, stdin=subprocess.DEVNULL, stdout=sink, stderr=sink, timeout=LIMIT)
        except subprocess.TimeoutExpired:
            return {"run": 0, "skipped": 0, "seconds": time.monotonic() - began,
                    "failed": [[name, f"the tests did not end in {LIMIT // 60} minutes"]]}
    if out.is_file():
        return json.loads(out.read_text(encoding="utf-8"))
    printed = log.read_text(encoding="utf-8", errors="replace")[-4000:]
    return {"run": 0, "skipped": 0, "seconds": time.monotonic() - began,
            "failed": [[name, "the process ended without a result:\n" + printed]]}


def load_times() -> dict[str, float]:
    try:
        return json.loads(TIMES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Run the tests, 1 process for each test class.")
    parser.add_argument("words", nargs="*", help="run only the classes whose name has one of these")
    parser.add_argument("--jobs", type=int, default=4, help="the number of processes at a time (4)")
    parser.add_argument("--one", help=argparse.SUPPRESS)
    parser.add_argument("--out", help=argparse.SUPPRESS)
    a = parser.parse_args(argv)
    if a.one:
        one(a.one, Path(a.out))
        return 0
    at_start = power()
    found, broken = classes(a.words)
    if broken:
        print("These test modules could not be imported: " + ", ".join(broken))
        return 1
    if not found:
        print("No test class has that name")
        return 1
    times = load_times()
    order = sorted(found, key=lambda n: times.get(n, found[n] * GUESS), reverse=True)
    print(f"power at the start: {at_start}. {sum(found.values())} tests in {len(order)} classes, "
          f"{a.jobs} processes at a time", flush=True)
    began = time.monotonic()
    results: dict[str, dict] = {}
    lock = threading.Lock()
    with tempfile.TemporaryDirectory(prefix="branchrail-parallel-") as folder:
        def task(name: str) -> None:
            got = run(name, Path(folder))
            with lock:
                results[name] = got
                mark = "ok" if not got["failed"] else f"FAILED ({len(got['failed'])})"
                print(f"{len(results):>4}/{len(order)}  {got['seconds']:7.1f} s  {name}  {mark}", flush=True)

        with ThreadPoolExecutor(max_workers=max(1, a.jobs)) as pool:
            list(pool.map(task, order))
    seconds = time.monotonic() - began
    if not a.words:                      # all the classes ran: the times of classes that are gone are dropped
        times = {name: t for name, t in times.items() if name in found}
    times.update({name: round(got["seconds"], 1) for name, got in results.items()})
    TIMES.parent.mkdir(exist_ok=True)
    TIMES.write_text(json.dumps(dict(sorted(times.items())), indent=1) + "\n", encoding="utf-8", newline="\n")
    failed = [item for name in order for item in results[name]["failed"]]
    for test_id, text in failed:
        print("=" * 70 + f"\n{test_id}\n" + "-" * 70 + f"\n{text}")
    run_count = sum(got["run"] for got in results.values())
    skipped = sum(got["skipped"] for got in results.values())
    print(f"Ran {run_count} tests in {seconds:.1f} s with {a.jobs} processes at a time"
          + (f" ({skipped} skipped)" if skipped else ""))
    print(f"power at the start: {at_start}, at the end: {power()}")
    if failed:
        print(f"FAILED ({len(failed)}): " + ", ".join(test_id for test_id, _ in failed))
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
