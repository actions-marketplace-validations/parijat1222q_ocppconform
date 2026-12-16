"""Coverage of the OCPP 1.6 charge-point case list.

The 1.6 test case document (OCPP 1.6 Test case document OCTT, 2025-09) contains
107 charge-point cases: the ones whose id ends in ``_CS``. The ``_CSMS`` cases in
the same document test the other side and are not in this list.

This module reconciles that list against the 1.6 cases the suite registers, with
the same three outcomes as the 2.0.1 coverage: implemented, excluded with a stated
reason, or not implemented, which is a gap and is counted as one.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

INVENTORY_PATH = Path(__file__).parent / "part16_inventory.json"

DOCUMENT = "OCPP 1.6 Test case document OCTT, 2025-09"
SOURCE = "https://openchargealliance.org/wp-content/uploads/2025/09/CompliancyTestTool-TestCaseDocument.pdf"


@dataclass
class Entry:
    id: str
    name: str
    status: str  # implemented | excluded | not_implemented
    reason: str = ""


def inventory() -> list[dict]:
    return json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))


def build(
    implemented: list[str],
    excluded: dict[str, str] | None = None,
    *,
    inventory_path: Path | None = None,
    document: str | None = None,
    source: str | None = None,
) -> dict:
    """Reconcile a document's case list against the case ids the suite registers.

    The defaults are this module's own 1.6 document; another protocol passes its
    own inventory path, document name and source so one implementation serves all
    of them and the three outcomes mean the same thing everywhere.
    """
    excluded = excluded or {}
    have = set(implemented)
    entries: list[Entry] = []
    rows = json.loads(inventory_path.read_text(encoding="utf-8")) if inventory_path else inventory()
    for row in rows:
        case_id = row["id"]
        if case_id in have:
            entries.append(Entry(case_id, row["name"], "implemented"))
        elif case_id in excluded:
            entries.append(Entry(case_id, row["name"], "excluded", excluded[case_id]))
        else:
            entries.append(Entry(case_id, row["name"], "not_implemented"))
    counts = {
        "document": len(entries),
        "implemented": sum(1 for e in entries if e.status == "implemented"),
        "excluded": sum(1 for e in entries if e.status == "excluded"),
        "not_implemented": sum(1 for e in entries if e.status == "not_implemented"),
    }
    counts["accounted"] = counts["implemented"] + counts["excluded"]
    return {
        "document": document or DOCUMENT,
        "source": source or SOURCE,
        "counts": counts,
        "cases": [e.__dict__ for e in entries],
    }


def render_markdown(report: dict) -> str:
    c = report["counts"]
    lines = [
        f"# Coverage: charge-point cases of {report['document']}",
        "",
        f"Source: {report['source']}",
        "",
        f"{c['document']} charge-point cases in the document: {c['implemented']} implemented, "
        f"{c['excluded']} excluded, {c['not_implemented']} not implemented.",
        "",
        "| Case | Title | Status | Reason |",
        "| --- | --- | --- | --- |",
    ]
    for case in report["cases"]:
        lines.append(f"| {case['id']} | {case['name']} | {case['status']} | {case['reason']} |")
    return "\n".join(lines) + "\n"
