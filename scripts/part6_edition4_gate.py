#!/usr/bin/env python3
"""Check an Edition 4 run against the two checked-in debt lists.

``ocppconform.part6_editions`` carries ``EXPECTED_FAILURES`` (cases whose Edition 4
assertion is written and which the reference station does not meet, so they run and
fail) and ``NOT_YET_ENCODED`` (cases whose Edition 4 assertion is not written, which
the runner skips rather than report a pass it cannot support). This gate is the
ratchet on both, and on everything else in the run:

* a case on ``EXPECTED_FAILURES`` that does not fail (passes, skips, or did not run)
  fails the check;
* a case on ``NOT_YET_ENCODED`` that runs at all, pass or fail, fails the check: it has
  left the debt list and must now be correct;
* a case on neither list that fails or errors fails the check, because nobody has
  accounted for it;
* a case on neither list that skips fails the check too, because a skip is only
  acceptable for a case on ``NOT_YET_ENCODED`` and nothing may hide by skipping.

    scripts/part6_edition4_gate.py reports/part6-edition4/suite.json

Exit status: 0 when the run matches the lists, 1 when it does not, 2 when the report is
not an Edition 4 run, the lists overlap, or a file cannot be read.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from ocppconform import part6_editions  # noqa: E402

STATUS_WORD = {"fail": "failed", "error": "errored", "pass": "passed", "skip": "skipped"}


def check(report: dict, expected: list[str] | set[str], not_encoded: list[str] | set[str]) -> list[str]:
    """Every way this run breaks the ratchet, as sentences that name the case."""
    statuses = {case["id"]: case["status"] for case in report.get("cases") or []}
    expected = set(expected)
    not_encoded = set(not_encoded)
    problems: list[str] = []
    for case_id in sorted(expected):
        status = statuses.get(case_id)
        if status is None:
            problems.append(f"{case_id} is on the expected-failure list but did not run")
        elif status == "pass":
            problems.append(
                f"{case_id} is on the expected-failure list but passed: remove it, the list only shrinks"
            )
        elif status == "skip":
            problems.append(
                f"{case_id} is on the expected-failure list but skipped: its Edition 4 assertion is "
                "written, so it must run and fail, not skip"
            )
    for case_id in sorted(not_encoded):
        status = statuses.get(case_id)
        if status is None:
            problems.append(f"{case_id} is on the not-yet-encoded list but did not run")
        elif status != "skip":
            problems.append(
                f"{case_id} {STATUS_WORD.get(status, status)} and is on the not-yet-encoded list: "
                "it has left the debt list, so it must now be correct and off the list"
            )
    for case_id, status in sorted(statuses.items()):
        if case_id in expected or case_id in not_encoded:
            continue
        if status in ("fail", "error"):
            problems.append(
                f"{case_id} {STATUS_WORD[status]} and is not on the expected-failure list"
            )
        elif status == "skip":
            problems.append(
                f"{case_id} skipped and is not on the not-yet-encoded list: a skip must be accounted for"
            )
    return problems


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: part6_edition4_gate.py SUITE.json", file=sys.stderr)
        return 2
    overlap = part6_editions.EXPECTED_FAILURES & part6_editions.NOT_YET_ENCODED
    if overlap:
        print(
            "part6-edition4 gate: these cases are on both lists: " + ", ".join(sorted(overlap)),
            file=sys.stderr,
        )
        return 2
    report_path = Path(argv[1])
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"part6-edition4 gate: cannot read {exc}", file=sys.stderr)
        return 2
    edition = (report.get("suite") or {}).get("part6_edition")
    if edition != 4:
        print(
            f"part6-edition4 gate: {report_path} is a Part 6 Edition {edition} run, not Edition 4; "
            "this gate only judges an Edition 4 run.",
            file=sys.stderr,
        )
        return 2
    problems = check(report, part6_editions.EXPECTED_FAILURES, part6_editions.NOT_YET_ENCODED)
    for problem in problems:
        print(f"part6-edition4 gate: {problem}", file=sys.stderr)
    if problems:
        print(f"part6-edition4 gate: {len(problems)} case(s) broke the rule", file=sys.stderr)
        return 1
    print(
        f"part6-edition4 gate: {len(part6_editions.EXPECTED_FAILURES)} expected failure(s) and "
        f"{len(part6_editions.NOT_YET_ENCODED)} not-yet-encoded skip(s) match the run; "
        "no unlisted red and no unaccounted skip"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
