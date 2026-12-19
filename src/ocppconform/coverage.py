"""Coverage of the Part 6 charge-point case list, case by case.

The document contains 230 charge-point test cases.  This module holds that list
(``part6_inventory.json``, parsed from the published PDF) and reconciles it
against the cases the suite actually registers, so the report can answer one
question without hand-waving: for every case ID in the document, is it
implemented, or is it excluded, and why.

Three outcomes, and nothing else:

``implemented``   a case with that ID is registered and ran
``excluded``      the case cannot be run against a simulated charge point, with
                  a stated reason (hardware, a human at the reader, a block this
                  edition leaves empty, a paid service)
``not_implemented`` the case is in scope of the document and simply is not
                  written yet.  This is a gap, and the report counts it as one.

A case that ran and failed is still ``implemented``: the coverage question is
whether the suite exercises it, and the run result answers the other question.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

#: The document this reconciliation is against, and where it comes from.
DOCUMENT = "OCPP 2.0.1 Part 6 - Test Cases, Core & Advanced Security, FINAL, 2023-06-30"
SOURCE = "https://openchargealliance.org/downloads/"

#: The Part 6 editions this suite can run, and the document each one names. Edition 3
#: is the FINAL 2023-06-30 list the suite was built on. Edition 4 is the 2025-12-03
#: revision that OCA's Test Procedure v3.2.1 section 7.2.1 makes the basis for
#: conformance testing, with no transition window for Edition 3.
EDITIONS = (3, 4)
DOCUMENTS = {
    3: DOCUMENT,
    4: "OCPP 2.0.1 Part 6 - Test Cases, Core & Advanced Security, Edition 4, 2025-12-03",
}


def document(edition: int = 3) -> str:
    """The Part 6 document one edition names."""
    try:
        return DOCUMENTS[int(edition)]
    except (KeyError, TypeError, ValueError):
        raise ValueError(
            f"unknown Part 6 edition {edition!r}; this suite can run "
            + ", ".join(str(value) for value in EDITIONS)
        ) from None


def edition_ids(edition: int = 3) -> set[str]:
    """The charge-point case ids of one edition's Part 6 list.

    Edition 3 is the vendored 2023-06-30 inventory. Edition 4 is the id list
    ``portability201.json`` records from the 2025-12-03 document with Errata 2026-11
    applied: a case the errata removed is not in it, a case the edition added is, and
    ``TC_B_08_CS`` is not, because Edition 4 puts a CSMS-side case at that table
    number.
    """
    if int(edition) == 4:
        return set((load_portability() or {}).get("edition4_ids") or [])
    return {row["id"] for row in load_inventory() if row["id"].endswith("_CS")}


INVENTORY_PATH = Path(__file__).parent / "part6_inventory.json"
PORTABILITY_PATH = Path(__file__).parent / "portability201.json"

BLOCK_TITLES = {
    "A": "A - Security",
    "B": "B - Provisioning",
    "C": "C - Authorization",
    "D": "D - Local Authorization List Management",
    "E": "E - Transactions",
    "F": "F - Remote Control",
    "G": "G - Availability",
    "H": "H - Reservation",
    "I": "I - Tariff and Cost",
    "J": "J - Meter Values",
    "K": "K - Smart Charging",
    "L": "L - Firmware Management",
    "M": "M - ISO 15118 Certificate Management",
    "N": "N - Diagnostics",
    "O": "O - Display Message",
    "P": "P - Data Transfer",
}

#: Why a case is excluded, when it is.  Keyed by case id; a block-wide reason
#: is used when the whole block is out of the current milestone.
BLOCK_REASONS = {
    "H": "Reservation is not implemented by the reference charge point in this milestone, "
    "so the reservation cases are listed but not run.",
    "I": "Tariff and Cost is not implemented by the reference charge point in this milestone, "
    "so the tariff cases are listed but not run.",
    "J": "Meter values are produced only as part of the transaction and TriggerMessage cases; "
    "the clock-aligned and sampled meter-value cases of block J are not written yet.",
    "K": "Smart Charging is not implemented by the reference charge point in this milestone.",
    "L": "Firmware management is not implemented beyond the status message the TriggerMessage cases need.",
    "M": "Certificate management is implemented only as far as block A needs it "
    "(install, list, delete, CertificateSigned); the block M cases are not written yet.",
    "N": "Diagnostics is implemented only as far as the TriggerMessage LogStatus cases need.",
    "O": "This edition of the document leaves the Display Message block empty.",
    "P": "Data Transfer is answered UnknownVendorId by the reference charge point; the two block P cases "
    "are not written yet.",
}

#: Per-case exclusions that are not block-wide.
CASE_REASONS = {
    # Nothing yet: every A-G case is implemented as of this milestone.
}


@dataclass
class CoverageRow:
    id: str
    table: int
    block: str
    name: str
    status: str  # implemented | excluded | not_implemented
    reason: str = ""
    case_title: str = ""

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "table": self.table,
            "block": self.block,
            "name": self.name,
            "status": self.status,
            "reason": self.reason,
            "case_title": self.case_title,
        }


def load_inventory() -> list[dict]:
    return json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))


def _table_number(case) -> int:
    digits = "".join(ch for ch in (case.table or "") if ch.isdigit())
    return int(digits) if digits else 0


def _inventory_rows(by_id: dict) -> list[CoverageRow]:
    """The 2023-06-30 charge-point cases, reconciled against the registration."""
    rows: list[CoverageRow] = []
    for item in load_inventory():
        if item["id"].endswith("_CSMS"):
            # The document also lists cases for the CSMS; this suite tests the charge point.
            continue
        case = by_id.get(item["id"])
        if case is not None:
            rows.append(
                CoverageRow(
                    id=item["id"],
                    table=item["table"],
                    block=item["block"],
                    name=item["name"],
                    status="implemented",
                    case_title=case.title,
                )
            )
        elif item["id"] in CASE_REASONS:
            rows.append(
                CoverageRow(
                    id=item["id"], table=item["table"], block=item["block"], name=item["name"],
                    status="excluded", reason=CASE_REASONS[item["id"]],
                )
            )
        elif item["block"] in BLOCK_REASONS:
            rows.append(
                CoverageRow(
                    id=item["id"], table=item["table"], block=item["block"], name=item["name"],
                    status="excluded", reason=BLOCK_REASONS[item["block"]],
                )
            )
        else:
            rows.append(
                CoverageRow(
                    id=item["id"], table=item["table"], block=item["block"], name=item["name"],
                    status="not_implemented",
                    reason="in scope of the document and not written yet",
                )
            )
    return rows


def _edition4_rows(by_id: dict) -> list[CoverageRow]:
    """The Edition 4 charge-point list, case by case.

    A case the 2023 list also carries keeps the name and table number the vendored
    2023 inventory gives it. A case Edition 4 added is named by its registration,
    which is where its title lives. The one case the suite does not carry,
    ``TC_N_63_CS``, is named from the 2.1 inventory, which lists the same case, and
    its table number is 0 because no vendored 2.0.1 Edition 4 inventory gives one.
    """
    from . import coverage21

    inventory = {row["id"]: row for row in load_inventory()}
    names_21 = {row["id"]: row["name"] for row in coverage21.inventory()}
    records = {record["id"]: record for record in (load_portability() or {}).get("cases") or []}
    rows: list[CoverageRow] = []
    for case_id in edition_ids(4):
        known = inventory.get(case_id)
        case = by_id.get(case_id)
        record = records.get(case_id) or {}
        name = (known or {}).get("name") or (case.title if case else "") or names_21.get(case_id, "")
        table = (known or {}).get("table") or (_table_number(case) if case else 0)
        block = (known or {}).get("block") or (case.block if case else "") or record.get("block", "")
        if case is not None:
            rows.append(
                CoverageRow(
                    id=case_id, table=table, block=block, name=name,
                    status="implemented", case_title=case.title,
                )
            )
        else:
            rows.append(
                CoverageRow(
                    id=case_id, table=table, block=block, name=name,
                    status="not_implemented",
                    reason="not carried in the 2.0.1 registry: "
                    + (record.get("reason") or "in scope of the document and not written yet"),
                )
            )
    rows.sort(key=lambda row: (row.block, row.table, row.id))
    return rows


def build(cases, edition: int = 3) -> dict:
    """Reconcile one edition's Part 6 case list against the registered cases.

    ``edition`` 3 is the FINAL 2023-06-30 list the suite was built on; 4 is the
    2025-12-03 revision, whose list ``portability201.json`` records id by id with
    Errata 2026-11 applied. The rows are that edition's charge-point cases and
    nothing else, so a run's coverage block describes the document the run targeted.
    """
    edition = int(edition)
    by_id = {case.id: case for case in cases}
    rows = _edition4_rows(by_id) if edition == 4 else _inventory_rows(by_id)

    registered = set(by_id)
    extra = sorted(registered - {row.id for row in rows})
    blocks: dict[str, dict] = {}
    for row in rows:
        bucket = blocks.setdefault(
            row.block,
            {"title": BLOCK_TITLES.get(row.block, row.block), "total": 0, "implemented": 0,
             "excluded": 0, "not_implemented": 0},
        )
        bucket["total"] += 1
        bucket[row.status] += 1
    summary = {
        "document_cases": len(rows),
        "implemented": sum(1 for row in rows if row.status == "implemented"),
        "excluded": sum(1 for row in rows if row.status == "excluded"),
        "not_implemented": sum(1 for row in rows if row.status == "not_implemented"),
        "extra_cases_not_in_document": extra,
    }
    return {
        # The same three keys the 1.6 and 2.1 reconciliations carry, so a pipeline reads
        # one shape whichever document it ran.
        "document": document(edition),
        "source": SOURCE,
        "part6_edition": edition,
        "counts": {
            "document": len(rows),
            "implemented": summary["implemented"],
            "excluded": summary["excluded"],
            "not_implemented": summary["not_implemented"],
            "accounted": summary["implemented"] + summary["excluded"],
        },
        "summary": summary,
        "blocks": blocks,
        "cases": [row.to_dict() for row in rows],
    }


def load_portability() -> dict | None:
    """The Edition 4 record, when the checkout has one."""
    try:
        return json.loads(PORTABILITY_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def edition4_totals(coverage: dict, portability: dict | None = None) -> dict | None:
    """The Edition 4 counts, so every renderer draws the same numbers."""
    if coverage.get("part6_edition", 3) == 4:
        # An Edition 4 run's coverage block already is the Edition 4 list; the
        # 2023-versus-Edition-4 comparison belongs to an Edition 3 report.
        return None
    portability = portability if portability is not None else load_portability()
    if not portability:
        return None
    # Only the 2.0.1 coverage block has the 2023 inventory behind it; a 1.6 or 2.1 report
    # has no Edition 4 line to draw.
    if "summary" not in coverage or "cases" not in coverage:
        return None
    edition4 = set(portability.get("edition4_ids") or [])
    if not edition4:
        return None
    records = portability.get("cases") or []
    implemented = {row["id"] for row in coverage["cases"] if row["status"] == "implemented"}
    # Cases the suite registers that the 2023 inventory does not list are the Edition 4 ones.
    implemented |= set(coverage["summary"].get("extra_cases_not_in_document") or [])
    shared = sorted(implemented & edition4)
    return {
        "document": portability.get("document") or "Edition 4 of the same document (2025-12-03)",
        "document_cases": len(edition4),
        "implemented": len(shared),
        "portable_pending": len(
            [
                record["id"]
                for record in records
                if record["verdict"] == "portable" and record["id"] not in implemented
            ]
        ),
        "not_countable": len([record for record in records if record["verdict"] != "portable"]),
    }


def render_edition4_markdown(coverage: dict, portability: dict) -> list[str]:
    """The Edition 4 line, next to the 2023 line the rest of this report draws."""
    edition4 = set(portability.get("edition4_ids") or [])
    if not edition4:
        return []
    records = portability.get("cases") or []
    implemented = {row["id"] for row in coverage["cases"] if row["status"] == "implemented"}
    # Cases the suite registers that the 2023 inventory does not list are the Edition 4 ones.
    implemented |= set(coverage["summary"].get("extra_cases_not_in_document") or [])
    shared = sorted(implemented & edition4)
    portable_pending = sorted(
        record["id"] for record in records
        if record["verdict"] == "portable" and record["id"] not in implemented
    )
    only_21 = sorted(record["id"] for record in records if record["verdict"] != "portable")
    flagged = sorted(
        record["id"] for record in records
        if record["verdict"] == "portable"
        and any(note.startswith("mentions_2_1_field:") for note in record.get("notes") or [])
    )
    lines = [
        "## Coverage of the Edition 4 case list",
        "",
        f"Edition 4 of the same document (2025-12-03) lists {len(edition4)} charge-point cases, and "
        f"{len(shared)} of them are implemented. {len(records)} of the {len(edition4)} are cases "
        "Edition 4 added that the 2023 list does not contain; each is recorded in "
        "`src/ocppconform/portability201.json` with the actions it names and whether 2.0.1 defines "
        "them:",
        "",
        f"- {len(portable_pending)} can run against 2.0.1 unchanged, and count toward this line as "
        "they are written;",
        f"- {len(only_21)} needs a message or field only 2.1 defines, and does not count here"
        + (": " + ", ".join(only_21) + "." if only_21 else "."),
    ]
    if flagged:
        lines.append(
            f"- {len(flagged)} of the portable ones name a field that only 2.1 defines; each is "
            "checked before it is written: " + ", ".join(flagged) + "."
        )
    for record in records:
        if record["verdict"] != "2.1-only-field":
            continue
        lines.append(
            f"- `{record['id']}` is registered in the 2.1 list only: {record['reason']}. It cannot run "
            "against a real 2.0.1 station as the vendored schema set stands, so it is not in the 2.0.1 "
            "registry and its assertions are unchanged; it returns to the 2.0.1 list if an Edition 4 "
            "schema set that carries the field is ever vendored."
        )
    lines.extend(
        [
            "",
            "| Edition | Document cases | Implemented | Portable, not yet written | Not countable |",
            "| --- | --- | --- | --- | --- |",
            f"| FINAL, 2023-06-30 | {coverage['summary']['document_cases']} | "
            f"{coverage['summary']['implemented']} | 0 | 0 |",
            f"| Edition 4, 2025-12-03 | {len(edition4)} | {len(shared)} | "
            f"{len(portable_pending)} | {len(only_21)} |",
            "",
            "One table number means two different cases across the editions. Table 25 is a "
            "charge-point case in the 2023 list, `TC_B_08_CS`, which this suite implements and counts "
            "on the 2023 line; Edition 4 puts a CSMS-side case at that table number instead, "
            "`TC_B_08_CSMS`, which no charge-point implementation can satisfy and which is not in the "
            "Edition 4 charge-point list. So the 2023 line counts 230 cases and the Edition 4 line "
            f"counts {len(edition4)}, and the 2023 case has no Edition 4 counterpart.",
            "",
        ]
    )
    return lines


def render_markdown(coverage: dict) -> str:
    summary = coverage["summary"]
    edition = coverage.get("part6_edition", 3)
    list_name = "2023-06-30" if edition == 3 else "Edition 4"
    lines = ["## Coverage of the Part 6 charge-point case list", ""]
    lines.append(
        f"- Charge-point cases in the {list_name} list: **{summary['document_cases']}**"
    )
    lines.append(f"- Implemented by this suite from that list: **{summary['implemented']}**")
    lines.append(f"- Excluded with a reason: **{summary['excluded']}**")
    lines.append(f"- Not implemented (gaps): **{summary['not_implemented']}**")
    if summary["extra_cases_not_in_document"]:
        if edition == 3:
            lines.append(
                "- Cases Edition 4 added that the 2023-06-30 list does not contain: "
                + ", ".join(summary["extra_cases_not_in_document"])
            )
        else:
            lines.append(
                "- Cases this suite registers that the Edition 4 list does not contain "
                "(retired in that edition): " + ", ".join(summary["extra_cases_not_in_document"])
            )
    lines.append("")
    lines.append("| Block | Cases | Implemented | Excluded | Not implemented |")
    lines.append("| --- | --- | --- | --- | --- |")
    for block in sorted(coverage["blocks"]):
        bucket = coverage["blocks"][block]
        lines.append(
            f"| {bucket['title']} | {bucket['total']} | {bucket['implemented']} | "
            f"{bucket['excluded']} | {bucket['not_implemented']} |"
        )
    lines.append("")
    gaps = [row for row in coverage["cases"] if row["status"] != "implemented"]
    if gaps:
        lines.append("Cases not implemented, by ID:")
        lines.append("")
        lines.append("| Case | Table | Document title | Status | Why |")
        lines.append("| --- | --- | --- | --- | --- |")
        for row in gaps:
            lines.append(
                f"| {row['id']} | {row['table']} | {row['name']} | {row['status']} | {row['reason']} |"
            )
        lines.append("")
    portability = load_portability()
    if portability and edition == 3:
        lines.extend(render_edition4_markdown(coverage, portability))
    return "\n".join(lines)
