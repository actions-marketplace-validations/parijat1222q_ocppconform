#!/usr/bin/env python3
"""Regenerate docs/COVERAGE.md from the inventory and the registry.

The report is data, not prose: every row comes from the document's case list
and from the cases the suite registers. Run this after adding or removing
cases so the file can never drift from the code.

    scripts/coverage_docs.py            # rewrite docs/COVERAGE.md
    scripts/coverage_docs.py --check    # exit 1 if the file is out of date
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from ocppconform import coverage as coverage_mod  # noqa: E402
from ocppconform.cases import all_cases  # noqa: E402

DOC_PATH = Path(__file__).resolve().parent.parent / "docs" / "COVERAGE.md"

RESERVED = """Blocks D, H and I contain no charge-point cases in this edition: D is marked
"intentionally blank", H (Reservation) and I (Tariff and Cost) are reserved."""


def render(coverage: dict) -> str:
    summary = coverage["summary"]
    rows = coverage["cases"]
    lines = [
        "# Coverage: charge-point cases of OCPP 2.0.1 Part 6 (FINAL, 2023-06-30)",
        "",
        "Every charge-point case of Part 6 is listed below with its block, table and status.",
    ]
    if summary["not_implemented"] == 0 and summary["excluded"] == 0:
        lines.append(
            f"All {summary['document_cases']} are implemented in this repository and pass in the "
            "simulated suite."
        )
    else:
        lines.append(
            f"{summary['implemented']} of {summary['document_cases']} are implemented; "
            f"{summary['excluded']} are excluded with a reason and "
            f"{summary['not_implemented']} are not written yet."
        )
    lines.extend(["", "| Case | Block | Table | Title | Status |", "| --- | --- | --- | --- | --- |"])
    for row in rows:
        lines.append(
            f"| {row['id']} | {row['block']} | {row['table']} | {row['name']} | {row['status']} |"
        )
    lines.extend(["", "## Per block", "", "| Block | Cases | Implemented |", "| --- | --- | --- |"])
    for block in sorted(coverage["blocks"]):
        bucket = coverage["blocks"][block]
        lines.append(f"| {block} | {bucket['total']} | {bucket['implemented']} |")
    lines.append(
        f"| **Total** | **{summary['document_cases']}** | **{summary['implemented']}** |"
    )
    lines.extend(
        [
            "",
            RESERVED,
            "",
            f"Reconciliation: {summary['document_cases']} = {summary['implemented']} implemented "
            f"+ {summary['excluded']} excluded + {summary['not_implemented']} not implemented.",
            "",
        ]
    )
    portability = coverage_mod.load_portability()
    if portability:
        lines.extend(coverage_mod.render_edition4_markdown(coverage, portability))
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="report drift, change nothing")
    args = parser.parse_args()

    coverage = coverage_mod.build(all_cases())
    text = render(coverage)
    current = DOC_PATH.read_text(encoding="utf-8") if DOC_PATH.exists() else ""
    if args.check:
        if current != text:
            print("docs/COVERAGE.md is out of date: run scripts/coverage_docs.py")
            return 1
        print("docs/COVERAGE.md is up to date")
        return 0
    DOC_PATH.write_text(text, encoding="utf-8")
    summary = coverage["summary"]
    print(
        f"wrote {DOC_PATH}: {summary['document_cases']} cases, {summary['implemented']} implemented, "
        f"{summary['excluded']} excluded, {summary['not_implemented']} not implemented"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
