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
import os
import sys
import unittest

#: What the suite job in .github/workflows/ci.yml runs, split into its parts.
START_DIR = "tests"
PATTERN = "test_*.py"
DEFAULT_CHUNKS = 12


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
    """Split the modules into ``chunks`` groups, balanced by test count, order kept.

    Modules stay whole: a chunk that ran half a module would report a failure without the
    tests that share its fixtures.
    """
    groups = by_module()
    total = sum(len(tests) for _name, tests in groups)
    target = total / chunks if chunks else total
    buckets: list[list[tuple[str, list[unittest.TestCase]]]] = [[] for _ in range(chunks)]
    counts = [0] * chunks
    index = 0
    for group in groups:
        name, tests = group
        # Fill the current bucket until it reaches the target, then move on, so the chunks
        # come out in discovery order with roughly the same number of tests each.
        while index < chunks - 1 and counts[index] >= target and buckets[index]:
            index += 1
        buckets[index].append(group)
        counts[index] += len(tests)
    return buckets


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--chunks", type=int, default=DEFAULT_CHUNKS, help="how many chunks (default 12)")
    parser.add_argument("--run", type=int, metavar="N", help="run chunk N (1-based)")
    parser.add_argument("--list", action="store_true", help="list the chunks and their counts")
    parser.add_argument("--total", action="store_true", help="print the suite's test count")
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

    bucket = buckets[args.run - 1]
    tests = [test for _name, module_tests in bucket for test in module_tests]
    print(
        f"chunk {args.run}/{len(buckets)}: {len(tests)} tests in {len(bucket)} modules "
        f"(of {total} in the whole suite)",
        file=sys.stderr,
    )
    suite = unittest.TestSuite(tests)
    result = unittest.TextTestRunner(verbosity=2 if args.verbose else 1).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
