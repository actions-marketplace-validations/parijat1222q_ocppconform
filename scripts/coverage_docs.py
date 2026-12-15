#!/usr/bin/env python3
"""Regenerate the coverage reports from the inventories and the registries.

Every row comes from the document's case list and from the cases the suite
registers, so the files cannot drift from the code:

    docs/COVERAGE.md      OCPP 2.0.1 Part 6 (FINAL, 2023-06-30), 230 cases
    docs/COVERAGE-16.md   OCPP 1.6 OCTT test-case document, 2025-04, 102 cases
    docs/COVERAGE-21.md   OCPP 2.1 Part 6 (Edition 2, 2025-12-03), 578 cases

    scripts/coverage_docs.py            # rewrite all three
    scripts/coverage_docs.py --check    # exit 1 if any of them is out of date
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from ocppconform import coverage as coverage201  # noqa: E402
from ocppconform import coverage16, coverage21  # noqa: E402
from ocppconform import runner16, runner21  # noqa: E402
from ocppconform.cases import all_cases  # noqa: E402

RESERVED = """Blocks D, H and I contain no charge-point cases in this edition: D is marked
"intentionally blank", H (Reservation) and I (Tariff and Cost) are reserved."""


def _rows(cases: list[dict], with_block: bool) -> list[str]:
    if with_block:
        lines = ["| Case | Block | Table | Title | Status |", "| --- | --- | --- | --- | --- |"]
        for row in cases:
            lines.append(
                f"| {row['id']} | {row['block']} | {row['table']} | {row['name']} | {row['status']} |"
            )
        return lines
    lines = ["| Case | Title | Status | Reason |", "| --- | --- | --- | --- |"]
    for row in cases:
        lines.append(f"| {row['id']} | {row['name']} | {row['status']} | {row['reason'] or ''} |")
    return lines


def _counts(summary: dict, total: int) -> str:
    return (
        f"{total} charge-point cases in the document: {summary['implemented']} implemented, "
        f"{summary['excluded']} excluded, {summary['not_implemented']} not implemented."
    )


def _progress(coverage: dict) -> str:
    """Say which blocks are done, which are moving and which have not started."""
    totals: dict[str, list[int]] = {}
    for row in coverage["cases"]:
        block = row["id"].split("_")[1]
        bucket = totals.setdefault(block, [0, 0])
        bucket[0] += 1
        if row["status"] == "implemented":
            bucket[1] += 1
    done, moving, waiting = [], [], []
    for block in sorted(totals):
        total, implemented = totals[block]
        if implemented == total:
            done.append(block)
        elif implemented:
            moving.append(block)
        else:
            waiting.append(block)
    def phrase(blocks, singular, plural):
        word = "block " if len(blocks) == 1 else "blocks "
        return word + ", ".join(blocks) + (" " + singular if len(blocks) == 1 else " " + plural)

    parts = []
    if done:
        parts.append(phrase(done, "is complete", "are complete"))
    if moving:
        parts.append(phrase(moving, "is in progress", "are in progress"))
    if waiting:
        parts.append(phrase(waiting, "has not started", "have not started"))
    return "Status: " + "; ".join(parts) + ". A row marked `not_implemented` is the honest state of that case."


def render_201(coverage: dict) -> str:
    summary = coverage["summary"]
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
    lines.append("")
    lines.extend(_rows(coverage["cases"], with_block=True))
    lines.extend(["", "## Per block", "", "| Block | Cases | Implemented |", "| --- | --- | --- |"])
    for block in sorted(coverage["blocks"]):
        bucket = coverage["blocks"][block]
        lines.append(f"| {block} | {bucket['total']} | {bucket['implemented']} |")
    lines.append(f"| **Total** | **{summary['document_cases']}** | **{summary['implemented']}** |")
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
    portability = coverage201.load_portability()
    if portability:
        lines.extend(coverage201.render_edition4_markdown(coverage, portability))
    return "\n".join(lines)


def render_16(coverage: dict) -> str:
    summary = coverage["counts"]
    lines = [
        "# Coverage: charge-point cases of OCPP 1.6 Test case document OCTT, 2025-04",
        "",
        "Source: https://openchargealliance.org/wp-content/uploads/2025/08/"
        "CompliancyTestTool-TestCaseDocument.pdf",
        "",
        _counts(summary, summary["document"]),
        "",
    ]
    lines.extend(_rows(coverage["cases"], with_block=False))
    lines.append("")
    return "\n".join(lines)


def render_21(coverage: dict) -> str:
    summary = coverage["counts"]
    lines = [
        "# Coverage: charge-point cases of OCPP 2.1 Part 6 (Edition 2, 2025-12-03)",
        "",
        _progress(coverage),
        "",
        "Source: https://openchargealliance.org/downloads/",
        "",
        _counts(summary, summary["document"]),
        "",
    ]
    lines.extend(_rows(coverage["cases"], with_block=False))
    lines.append("")
    return "\n".join(lines)


DOCS = {
    "docs/COVERAGE.md": lambda: render_201(coverage201.build(all_cases())),
    "docs/COVERAGE-16.md": lambda: render_16(coverage16.build([case.id for case in runner16.register_all()])),
    "docs/COVERAGE-21.md": lambda: render_21(coverage21.build([case.id for case in runner21.register_all()])),
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="report drift, change nothing")
    args = parser.parse_args()

    stale = []
    for relative, build in DOCS.items():
        path = ROOT / relative
        text = build()
        current = path.read_text(encoding="utf-8") if path.exists() else ""
        if current == text:
            print(f"{relative}: up to date")
            continue
        stale.append(relative)
        if args.check:
            continue
        path.write_text(text, encoding="utf-8")
        print(f"{relative}: rewritten")
    if args.check and stale:
        print("out of date: " + ", ".join(stale) + " - run scripts/coverage_docs.py")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
