"""The Part 5 certification matrix, joined to what a run actually did.

Part 6 is the catalogue; Part 5 is the document a certification claim cites, and it
says per profile which charge-point cases are mandatory and which are conditional.
A vendor's question is narrower than "how many cases are there": it is "does my
station pass the mandatory list of the profile I am certifying against". This
module answers that from a run, by joining the matrix on the case id.

The matrix files are parsed from the published Part 5 documents; they are the
document's rows, not a list of what this suite implements.
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).parent
MATRIX_PATHS = {
    "2.0.1": HERE / "part5_matrix.json",
    "2.1": HERE / "part5_matrix21.json",
}

#: ``M`` is mandatory, ``C`` conditional, in the matrix's own notation.
MANDATORY = "M"
CONDITIONAL = "C"


def matrix(protocol: str) -> dict | None:
    """The Part 5 matrix for a protocol, or None when that document has no matrix here."""
    path = MATRIX_PATHS.get(protocol)
    if path is None or not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _bare(case_id: str) -> str:
    return case_id[:-3] if case_id.endswith("_CS") else case_id


def summary(protocol: str, registered: list[str], passed: list[str]) -> dict | None:
    """Per profile: the mandatory and conditional cases, and how the run did on them.

    ``registered`` is what the suite implements, ``passed`` is what this run passed.
    A mandatory case that ran and failed is the number a vendor has to look at, so
    the three counts are kept apart rather than collapsed into one percentage.
    """
    data = matrix(protocol)
    if data is None:
        return None
    have = {_bare(case_id) for case_id in registered}
    green = {_bare(case_id) for case_id in passed}
    profiles: dict[str, dict] = {}
    for row in data.get("rows") or []:
        flag = row.get("cs")
        if flag not in (MANDATORY, CONDITIONAL):
            continue
        bucket = profiles.setdefault(
            row["profile"],
            {
                "profile": row["profile"],
                "mandatory": 0,
                "mandatory_implemented": 0,
                "mandatory_passed": 0,
                "conditional": 0,
                "conditional_implemented": 0,
                "conditional_passed": 0,
            },
        )
        if flag == MANDATORY:
            bucket["mandatory"] += 1
            bucket["mandatory_implemented"] += int(row["id"] in have)
            bucket["mandatory_passed"] += int(row["id"] in green)
        else:
            bucket["conditional"] += 1
            bucket["conditional_implemented"] += int(row["id"] in have)
            bucket["conditional_passed"] += int(row["id"] in green)
    rows = sorted(profiles.values(), key=lambda item: item["profile"])
    mandatory_total = sum(1 for row in data.get("rows") or [] if row.get("cs") == MANDATORY)
    mandatory_ids = {row["id"] for row in data.get("rows") or [] if row.get("cs") == MANDATORY}
    return {
        "document": data.get("document", ""),
        "source": data.get("source", ""),
        "mandatory_cases": mandatory_total,
        "mandatory_distinct": len(mandatory_ids),
        "mandatory_implemented": sum(1 for case_id in mandatory_ids if case_id in have),
        "mandatory_passed": sum(1 for case_id in mandatory_ids if case_id in green),
        "profiles": rows,
    }


def render_markdown(report: dict) -> str:
    """The per-profile table a report can carry."""
    lines = [
        f"## Certification profiles (Part 5)",
        "",
        f"{report['mandatory_implemented']} of {report['mandatory_distinct']} distinct mandatory "
        f"charge-point cases are implemented; this run passed {report['mandatory_passed']} of them.",
        "",
        "| Profile | Mandatory | Implemented | Passed | Conditional | Implemented | Passed |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in report["profiles"]:
        lines.append(
            f"| {row['profile']} | {row['mandatory']} | {row['mandatory_implemented']} | "
            f"{row['mandatory_passed']} | {row['conditional']} | {row['conditional_implemented']} | "
            f"{row['conditional_passed']} |"
        )
    lines.append("")
    lines.append(
        "A conditional case is required only when the station declares the capability it tests; "
        "the matrix itself is the source for that split."
    )
    return "\n".join(lines)
