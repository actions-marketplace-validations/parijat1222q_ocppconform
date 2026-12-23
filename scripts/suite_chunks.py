"""Run the suite job's command in chunks that each fit one shell call.

CI runs `python -m unittest discover -s tests -v`. On a workstation that takes a few
minutes, and a sandbox or an editor task often caps one command at about two, which made
"run the exact command CI runs before pushing" a rule nobody could follow: the tempting
substitute is `python -m unittest tests.test_x`, and that is a *different* import root -
`discover -s tests` puts `tests/` on `sys.path` while `-m unittest tests.test_x` puts the
repository root there. A module that imports a helper beside it resolves under one and not
the other, which is how the 1.6 sweeps broke while the suite job stayed green.

This script performs the CI's own discovery - `unittest`'s discover, the same start
directory, the same pattern, the same top level - and then runs a slice of the tests it
found. The import root, the loader and the test list are the CI's; only the running is
split, so a chunk result means what the suite job means.

    python scripts/suite_chunks.py --list          # what each chunk covers, and the counts
    python scripts/suite_chunks.py --run 3         # run chunk 3 of 6
    python scripts/suite_chunks.py --run 3 --chunks 8
    python scripts/suite_chunks.py --total         # the whole suite, for the count only

The total is the number `discover -s tests` reports in CI: `--total` loads every test
without running it, which is what the count in the CI log is measured over.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import unittest

#: What the suite job in .github/workflows/ci.yml runs, split into its parts.
START_DIR = "tests"
PATTERN = "test_*.py"
DEFAULT_CHUNKS = 20

#: Modules that hold a sweep: one test that runs every case of a protocol, which takes a
#: minute or more on its own. Balancing by test count cannot see that, so each of these gets
#: a chunk to itself and the rest are balanced around them.
#:
#: A caveat learned by running them: the four false-pass modules run whole cases with a fault
#: injected, and several of their *individual* tests take over two minutes (CableLockCaseTest
#: and DeauthorizedEventTypeTest each exceeded a 108-second call on their own). No chunking
#: fixes that - those tests need an uncapped shell, or the CI suite job, which runs the whole
#: 716-test suite in about twelve minutes. This script covers everything else in a few
#: budgeted calls.
SLOW_MODULES = (
    "test_16",
    "test_21",
    # The false-pass modules run whole cases with a fault injected, so one test is minutes of
    # real waiting. Measured: test_case_false_pass_c alone exceeds a two-minute call.
    "test_case_false_pass_c",
    "test_case_false_pass_g",
    "test_case_false_pass_harness",
    "test_case_false_pass_other",
)

#: Where a run records how long each test took, so the next run can balance by time rather
#: than by count. A test that waits on a timeout is a second of count and a minute of clock,
#: and balancing by count is what left the first chunks unable to finish in one call.
CACHE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".suite-chunks.json")


def _prepare_path() -> None:
    """Put the repository root on sys.path, the way `python -m unittest` does.

    The CLI inserts the working directory; running this file directly would insert
    ``scripts/`` instead, and a test module that imports a sibling by its package name
    (``tests.something``) would then fail to load and be counted as one broken test rather
    than its real number. Same path as CI, whatever directory the script is called from.
    """
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if root not in sys.path:
        sys.path.insert(0, root)


class _TimedResult(unittest.TextTestResult):
    """A result that also records how long each test took."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.durations: dict[str, float] = {}
        self._started: dict[str, float] = {}

    def startTest(self, test: unittest.TestCase) -> None:  # noqa: N802 - unittest's name
        self._started[test.id()] = time.perf_counter()
        super().startTest(test)

    def stopTest(self, test: unittest.TestCase) -> None:  # noqa: N802 - unittest's name
        started = self._started.pop(test.id(), None)
        if started is not None:
            self.durations[test.id()] = time.perf_counter() - started
        super().stopTest(test)


def _load_cache() -> dict[str, float]:
    try:
        with open(CACHE, encoding="utf-8") as handle:
            return {str(k): float(v) for k, v in json.load(handle).items()}
    except (OSError, ValueError):
        return {}


def _save_cache(durations: dict[str, float]) -> None:
    try:
        with open(CACHE, "w", encoding="utf-8") as handle:
            json.dump(durations, handle, indent=0, sort_keys=True)
    except OSError:
        pass


def discover() -> unittest.TestSuite:
    """The suite exactly as `python -m unittest discover -s tests` builds it."""
    _prepare_path()
    loader = unittest.TestLoader()
    # top_level_dir defaults to start_dir in unittest, which is what the CLI does too.
    return loader.discover(START_DIR, pattern=PATTERN)


def flatten(suite: unittest.TestSuite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


def module_of(test: unittest.TestCase) -> str:
    return test.id().rsplit(".", 1)[0] if "." in test.id() else test.id()


def by_module() -> list[tuple[str, list[unittest.TestCase]]]:
    """Every test, grouped by module, in discovery order."""
    groups: dict[str, list[unittest.TestCase]] = {}
    for test in flatten(discover()):
        groups.setdefault(module_of(test), []).append(test)
    return list(groups.items())


def plan(chunks: int) -> list[list[tuple[str, list[unittest.TestCase]]]]:
    """Split the suite into ``chunks`` groups, balanced by test count, order kept.

    Modules stay whole: a chunk that ran half a module would report a failure without the
    tests that share its fixtures. A module in SLOW_MODULES gets a chunk to itself, because
    one test in it runs every case of a protocol and no amount of balancing by count can make
    that fit a capped shell call alongside anything else.
    """
    groups = by_module()
    durations = _load_cache()
    slow_names = {name.split(".")[0] for name in dict(groups)} & set(SLOW_MODULES)
    slow = [group for group in groups if group[0].split(".")[0] in slow_names]
    fast = [group for group in groups if group[0].split(".")[0] not in slow_names]
    # One chunk per slow module, and the rest shared between what is left.
    slow_chunks = len(slow_names)
    room = max(chunks - slow_chunks, 1)

    def weight(tests: list[unittest.TestCase]) -> float:
        """Seconds the group is expected to take, from the cache; its size when unknown."""
        measured = [durations[t.id()] for t in tests if t.id() in durations]
        if len(measured) >= max(1, len(tests) // 2):
            return sum(measured)
        return float(len(tests))

    target = sum(weight(tests) for _name, tests in fast) / room if fast else 0
    buckets: list[list[tuple[str, list[unittest.TestCase]]]] = [[] for _ in range(room)]
    counts = [0] * room
    index = 0
    for group in fast:
        _name, tests = group
        while index < room - 1 and counts[index] >= target and buckets[index]:
            index += 1
        buckets[index].append(group)
        counts[index] += weight(tests)
    # A slow module with many tests is split by test class: naming it slow means its tests
    # wait on real time, and a module's worth of them is still more than a capped call allows
    # (test_case_false_pass_c is 16 tests and over two minutes). A small one stays whole, so
    # the chunk count does not explode into one call per class.
    slow_by_module: dict[str, list] = {}
    for group in slow:
        slow_by_module.setdefault(group[0].split(".")[0], []).append(group)
    for name in sorted(slow_by_module):
        groups = slow_by_module[name]
        count = sum(len(tests) for _group, tests in groups)
        if count <= 8:
            buckets.append(groups)
        else:
            buckets.extend([group] for group in groups)
    # A bucket can come out empty when the fast modules do not fill the room; an empty chunk
    # is a call that runs nothing and reports OK, which reads as a green chunk that tested
    # nothing at all.
    return [bucket for bucket in buckets if bucket]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--chunks", type=int, default=DEFAULT_CHUNKS, help="how many chunks (default 20)")
    parser.add_argument("--run", type=int, metavar="N", help="run chunk N (1-based)")
    parser.add_argument("--list", action="store_true", help="list the chunks and their counts")
    parser.add_argument("--total", action="store_true", help="print the suite's test count")
    parser.add_argument(
        "--budget",
        type=float,
        metavar="SECONDS",
        help="run chunks from --run onwards until this many seconds are spent, then say which "
        "chunk to start from next; the way to cover a long suite in a few capped calls",
    )
    parser.add_argument(
        "--module",
        action="append",
        metavar="NAME",
        help="run one module (or several, repeated) exactly as discovery loaded it; the "
        "escape hatch for a chunk that is still too slow because of one long test",
    )
    parser.add_argument("--verbose", "-v", action="store_true", help="per-test output, like CI")
    args = parser.parse_args(argv)

    buckets = plan(args.chunks)
    total = sum(len(tests) for bucket in buckets for _name, tests in bucket)

    if args.total:
        print(f"{total} tests in {sum(len(b) for b in buckets)} modules")
        return 0

    if args.list:
        for number, bucket in enumerate(buckets, start=1):
            count = sum(len(tests) for _name, tests in bucket)
            print(f"chunk {number}/{len(buckets)}: {count} tests in {len(bucket)} modules")
            for name, tests in bucket:
                print(f"    {name} ({len(tests)})")
        print(f"total: {total} tests")
        return 0

    if args.module:
        # Test ids are `module.Class.test_name`, so a module is every group whose first
        # component is the name the caller gave.
        wanted = set(args.module)
        known = {name.split(".")[0] for name in dict(by_module())}
        unknown = sorted(wanted - known)
        if unknown:
            parser.error(f"no such module in the suite: {', '.join(unknown)}")
        tests = [
            test
            for name, module_tests in by_module()
            if name.split(".")[0] in wanted
            for test in module_tests
        ]
        print(f"{len(tests)} tests in {len(args.module)} modules", file=sys.stderr)
        result = unittest.TextTestRunner(verbosity=2 if args.verbose else 1).run(unittest.TestSuite(tests))
        return 0 if result.wasSuccessful() else 1

    if args.run is None:
        parser.error("give --run N, --module NAME, --list, or --total")
    if not 1 <= args.run <= len(buckets):
        parser.error(f"--run takes 1 to {len(buckets)}")

    if args.budget:
        started = time.perf_counter()
        index = args.run or 1
        ran: list[int] = []
        failed: list[int] = []
        durations = _load_cache()
        while index <= len(buckets):
            bucket = buckets[index - 1]
            tests = [test for _name, module_tests in bucket for test in module_tests]
            # Do not start a chunk that will not fit: the estimate is the measured time of
            # these tests when the cache has it, and a guess of one second a test otherwise.
            estimate = sum(durations.get(test.id(), 1.0) for test in tests)
            if time.perf_counter() - started + estimate > args.budget and ran:
                break
            print(f"chunk {index}/{len(buckets)}: {len(tests)} tests", file=sys.stderr)
            runner = unittest.TextTestRunner(verbosity=0, resultclass=_TimedResult)
            result = runner.run(unittest.TestSuite(tests))
            known = _load_cache()
            known.update(getattr(result, "durations", {}))
            _save_cache(known)
            ran.append(index)
            if not result.wasSuccessful():
                failed.append(index)
                for test, trace in result.failures + result.errors:
                    print(f"FAILED {test.id()}: {trace.strip().splitlines()[-1]}", file=sys.stderr)
            index += 1
        print(
            f"ran chunks {ran[0] if ran else '-'}..{ran[-1] if ran else '-'} "
            f"({len(ran)} chunks, {time.perf_counter() - started:.1f}s); "
            f"next: --run {index}" + (f"; failed: {failed}" if failed else ""),
            file=sys.stderr,
        )
        return 1 if failed else 0

    bucket = buckets[args.run - 1]
    tests = [test for _name, module_tests in bucket for test in module_tests]
    print(
        f"chunk {args.run}/{len(buckets)}: {len(tests)} tests in {len(bucket)} modules "
        f"(of {total} in the whole suite)",
        file=sys.stderr,
    )
    suite = unittest.TestSuite(tests)
    runner = unittest.TextTestRunner(verbosity=2 if args.verbose else 1, resultclass=_TimedResult)
    result = runner.run(suite)
    known = _load_cache()
    known.update(getattr(result, "durations", {}))
    _save_cache(known)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
