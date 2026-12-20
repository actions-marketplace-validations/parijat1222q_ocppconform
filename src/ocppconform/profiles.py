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

#: The role this suite tests. A Part 5 row carries a flag per role, and the two disagree
#: for some cases (TC_F_01 is conditional for the station and mandatory for the CSMS), so
#: a report has to say which one it is quoting.
ROLE = "charging_station"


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


def _rows_by_case(data: dict) -> dict[str, list[dict]]:
    """The matrix's rows keyed by bare case id, keeping only rows a profile requires."""
    out: dict[str, list[dict]] = {}
    for row in data.get("rows") or []:
        if (row.get("cs") or "").strip() in (MANDATORY, CONDITIONAL):
            out.setdefault(row.get("id") or "", []).append(row)
    return out


def _obligation_of(rows: list[dict] | None) -> dict:
    if not rows:
        return {"role": ROLE, "requirement": None, "profiles": []}
    listed = [
        {"profile": row.get("profile") or "", "requirement": (row.get("cs") or "").strip()}
        for row in rows
    ]
    requirement = MANDATORY if any(item["requirement"] == MANDATORY for item in listed) else CONDITIONAL
    return {"role": ROLE, "requirement": requirement, "profiles": listed}


def obligation(protocol: str, case_id: str) -> dict | None:
    """What Part 5 makes of one case for the role this suite tests.

    The station's flag is the one reported, never the CSMS's: TC_F_01 is ``C`` for the
    station and ``M`` for the CSMS, and a station suite that reported ``M`` would be
    holding a station to the backend's obligation. A case a profile does not mention gets
    ``requirement: None`` rather than a default, so a caller can name it instead of
    counting it as mandatory.

    ``None`` means this protocol has no matrix here (1.6), not that the case is missing.
    """
    data = matrix(protocol)
    if data is None:
        return None
    return _obligation_of(_rows_by_case(data).get(_bare(case_id)))


def obligations_for(protocol: str, case_ids: list[str]) -> dict[str, dict] | None:
    """The obligation of each case id, reading the matrix once instead of once per case."""
    data = matrix(protocol)
    if data is None:
        return None
    rows = _rows_by_case(data)
    return {case_id: _obligation_of(rows.get(_bare(case_id))) for case_id in case_ids}


def label(obligation_: dict | None) -> str:
    """``M (Core)``, ``C (Core, Smart Charging)``, ``not in Part 5``, or empty for no matrix."""
    if obligation_ is None:
        return ""
    requirement = obligation_.get("requirement")
    if requirement is None:
        return "not in Part 5"
    names = sorted({item["profile"] for item in obligation_.get("profiles") or [] if item.get("profile")})
    return f"{requirement} ({', '.join(names)})" if names else requirement


def by_obligation(protocol: str, cases: list, left_out: list[str] = ()) -> dict | None:
    """Red split by what Part 5 makes of each case, so a gate can be set on the mandatory ones.

    ``cases`` are results carrying ``case.id`` and ``status``; ``left_out`` are the ids a
    capability declaration did not owe, which never reach a result. A red case is a failure
    or an error: a skip is not red, and a case that did not run - skipped or left out - is
    counted apart because it is untested rather than failed. Cases no profile lists are
    named, never folded into either count, so a matrix gap cannot pass for an obligation.
    """
    data = matrix(protocol)
    if data is None:
        return None
    rows = _rows_by_case(data)
    buckets = {
        MANDATORY: {"total": 0, "passed": 0, "failed": 0, "errors": 0, "skipped": 0, "left_out": 0},
        CONDITIONAL: {"total": 0, "passed": 0, "failed": 0, "errors": 0, "skipped": 0, "left_out": 0},
        "none": {
            "total": 0,
            "passed": 0,
            "failed": 0,
            "errors": 0,
            "skipped": 0,
            "left_out": 0,
            "cases": [],
        },
    }
    for result in cases:
        found = _obligation_of(rows.get(_bare(result.case.id)))
        requirement = found.get("requirement") or "none"
        bucket = buckets[requirement]
        bucket["total"] += 1
        status = getattr(result, "status", "")
        if status == "pass":
            bucket["passed"] += 1
        elif status == "skip":
            bucket["skipped"] += 1
        elif status == "error":
            bucket["errors"] += 1
        elif status == "fail":
            bucket["failed"] += 1
        if requirement == "none":
            bucket["cases"].append(result.case.id)
    for case_id in left_out:
        found = _obligation_of(rows.get(_bare(case_id)))
        requirement = found.get("requirement") or "none"
        bucket = buckets[requirement]
        bucket["left_out"] += 1
        if requirement == MANDATORY:
            # Two different facts hide behind one count: a case mandatory in Core, which no
            # declaration may leave out, and one mandatory only in a profile the declaration
            # does not claim, which is the legitimate kind.
            if any(
                row["profile"] == "Core" and row["requirement"] == MANDATORY
                for row in found.get("profiles") or []
            ):
                bucket["left_out_core_mandatory"] = bucket.get("left_out_core_mandatory", 0) + 1
            else:
                bucket["left_out_unclaimed_profile"] = bucket.get("left_out_unclaimed_profile", 0) + 1
        if requirement == "none":
            bucket["cases"].append(case_id)
    for bucket in buckets.values():
        bucket["red"] = bucket["failed"] + bucket["errors"]
    return {
        "role": ROLE,
        "document": data.get("document", ""),
        "mandatory": buckets[MANDATORY],
        "conditional": buckets[CONDITIONAL],
        "not_in_part5": buckets["none"],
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
