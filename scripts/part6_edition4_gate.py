#!/usr/bin/env python3
"""Check an Edition 4 run against the checked-in expected-failure list.

The list, ``part6-edition4-expected-failures.txt``, holds the cases that fail under
``--part6-edition 4`` and are expected to: their Edition 4 assertions are not written
yet, or the reference station does not meet one that is. The list is a ratchet, and
this script is the click:

* a case on the list that passes fails the check, so the list cannot rot: a case that
  was fixed has to be removed from it;
* a case off the list that fails or errors fails the check, because nobody has
  accounted for it;
* a case on the list that did not run, or skipped, fails the check, because the list
  then names something the run cannot confirm.

    scripts/part6_edition4_gate.py reports/part6-edition4/suite.json \
        part6-edition4-expected-failures.txt

Exit status: 0 when every red is listed and every listed case is red, 1 otherwise,
2 when the report is not an Edition 4 run or the list cannot be read.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LIST = ROOT / "part6-edition4-expected-failures.txt"
STATUS_WORD = {"fail": "failed", "error": "errored"}


def load_list(path: Path) -> list[str]:
    """The case ids in the list, one per line, '#' starting a comment."""
    return [
        text
        for text in (line.split("#", 1)[0].strip() for line in path.read_text(encoding="utf-8").splitlines())
        if text
    ]


def check(report: dict, expected: list[str]) -> list[str]:
    """Every way this run breaks the ratchet, as sentences that name the case."""
    statuses = {case["id"]: case["status"] for case in report.get("cases") or []}
    listed = set(expected)
    problems: list[str] = []
    for case_id in sorted(listed):
        status = statuses.get(case_id)
        if status is None:
            problems.append(f"{case_id} is on the expected-failure list but did not run")
        elif status == "pass":
            problems.append(
                f"{case_id} is on the expected-failure list but passed: remove it, the list only shrinks"
            )
        elif status == "skip":
            problems.append(
                f"{case_id} is on the expected-failure list but skipped: a skip is not the expected failure"
            )
    for case_id, status in sorted(statuses.items()):
        if status in STATUS_WORD and case_id not in listed:
            problems.append(
                f"{case_id} {STATUS_WORD[status]} and is not on the expected-failure list"
            )
    return problems


def main(argv: list[str]) -> int:
    if len(argv) not in (2, 3):
        print(
            "usage: part6_edition4_gate.py SUITE.json [EXPECTED-FAILURES.txt]",
            file=sys.stderr,
        )
        return 2
    report_path = Path(argv[1])
    list_path = Path(argv[2]) if len(argv) == 3 else DEFAULT_LIST
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
        expected = load_list(list_path)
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
    problems = check(report, expected)
    for problem in problems:
        print(f"part6-edition4 gate: {problem}", file=sys.stderr)
    if problems:
        print(
            f"part6-edition4 gate: {len(problems)} case(s) broke the rule in {list_path.name}",
            file=sys.stderr,
        )
        return 1
    print(
        f"part6-edition4 gate: {len(expected)} expected failure(s), all listed and all red; "
        "no unlisted red"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
