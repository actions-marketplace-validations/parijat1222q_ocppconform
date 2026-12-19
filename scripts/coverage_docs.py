#!/usr/bin/env python3
"""Regenerate the coverage reports from the inventories and the registries.

Every row comes from the document's case list and from the cases the suite
registers, so the files cannot drift from the code:

    docs/COVERAGE.md      OCPP 2.0.1 Part 6 (FINAL, 2023-06-30), 230 cases
    docs/COVERAGE-16.md   OCPP 1.6 OCTT test-case document, 2026-02, 107 cases
    docs/COVERAGE-21.md   OCPP 2.1 Part 6 (Edition 2, 2025-12-03), 577 cases

    scripts/coverage_docs.py            # rewrite all three
    scripts/coverage_docs.py --check    # exit 1 if any of them is out of date
"""

from __future__ import annotations

import argparse
import json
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
    extras = coverage["summary"].get("extra_cases_not_in_document") or []
    if extras:
        lines.append(
            f"On top of the 2023 list the suite also registers {len(extras)} cases that Edition 4 added to "
            f"2.0.1 ({', '.join(sorted(extras))}); they count on the Edition 4 line below, not on the 2023 one."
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
        "# Coverage: charge-point cases of OCPP 1.6 Test case document OCTT, 2026-02",
        "",
        "Source: https://openchargealliance.org/wp-content/uploads/2025/09/"
        "CompliancyTestTool-TestCaseDocument.pdf",
        "",
        _counts(summary, summary["document"]),
        "",
    ]
    lines.extend(_rows(coverage["cases"], with_block=False))
    lines.append("")
    return "\n".join(lines)


#: Cases whose 2.1 behaviour needs a word beyond their row in the table.
NOTE_21 = {
    "TC_N_17_CS": (
        "only the too-high half is asserted here: 2.1's SetMonitoringLevelRequest gives "
        "severity a minimum of 0, so a negative level cannot be put on the wire for the "
        "station to refuse. The 2.0.1 case keeps both halves, where the schema has no minimum."
    ),
}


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
    for case_id, note in NOTE_21.items():
        lines.append(f"- `{case_id}`: {note}")
    if NOTE_21:
        lines.append("")
    return "\n".join(lines)


PART5_PATH = ROOT / "src" / "ocppconform" / "part5_matrix.json"
PART5_21_PATH = ROOT / "src" / "ocppconform" / "part5_matrix21.json"


README_BEGIN = "<!-- BEGIN GENERATED: part5-profiles -->"
README_END = "<!-- END GENERATED: part5-profiles -->"


def _part5_tally(registered: set[str]):
    """The Part 5 numbers, in one place so the report and the README agree."""
    matrix = json.loads(PART5_PATH.read_text(encoding="utf-8"))
    cs_rows = [row for row in matrix["rows"] if row["cs"]]
    have = {case_id[:-3] if case_id.endswith("_CS") else case_id for case_id in registered}
    tables: dict[str, dict[str, dict]] = {}
    for flag in ("M", "C"):
        out: dict[str, dict] = {}
        for row in cs_rows:
            if row["cs"] != flag:
                continue
            bucket = out.setdefault(row["profile"], {"rows": 0, "implemented": 0, "ids": set()})
            bucket["rows"] += 1
            bucket["ids"].add(row["id"])
            if row["id"] in have:
                bucket["implemented"] += 1
        tables[flag] = out
    distinct = {flag: {row["id"] for row in cs_rows if row["cs"] == flag} for flag in ("M", "C")}
    done = {flag: {case_id for case_id in distinct[flag] if case_id in have} for flag in ("M", "C")}
    return tables, distinct, done


def render_readme_part5(registered: set[str]) -> str:
    """The block the README shows, so a stale number cannot survive in it."""
    tables, distinct, done = _part5_tally(registered)
    mandatory = tables["M"]
    order = sorted(mandatory, key=lambda name: (-mandatory[name]["rows"], name))
    lines = [
        README_BEGIN,
        "| Profile | Mandatory cases | Implemented |",
        "| --- | --- | --- |",
    ]
    for profile in order:
        bucket = mandatory[profile]
        lines.append(f"| {profile} | {bucket['rows']} | {bucket['implemented']} |")
    lines.extend(
        [
            "",
            f"Of the {len(distinct['M'])} distinct mandatory charge-point cases across the profiles,",
            f"{len(done['M'])} are implemented. The table is generated from the Part 5 matrix by",
            "`scripts/coverage_docs.py`, and `tests/test_coverage_docs.py` fails if it drifts.",
            README_END,
        ]
    )
    return "\n".join(lines)


def replace_readme_block(text: str, block: str) -> str:
    """Swap the generated block in and out of the README, leaving everything else alone."""
    if README_BEGIN not in text or README_END not in text:
        raise SystemExit("README.md is missing the generated Part 5 block markers")
    head = text[: text.index(README_BEGIN)]
    tail = text[text.index(README_END) + len(README_END) :]
    return head + block + tail


def render_part5(
    registered: set[str],
    *,
    matrix_path: Path = PART5_PATH,
    heading: str = "Coverage: the OCPP 2.0.1 Part 5 certification profiles",
    matrix_label: str = "src/ocppconform/part5_matrix.json",
    extra_sections: tuple[str, ...] = (),
    tail: tuple[str, ...] | None = None,
) -> str:
    """The certification view: what Part 5 asks of a charge point, and what we run."""
    matrix = json.loads(matrix_path.read_text(encoding="utf-8"))
    rows = matrix["rows"]
    cs_rows = [row for row in rows if row["cs"]]
    have = {case_id[:-3] if case_id.endswith("_CS") else case_id for case_id in registered}

    def tally(flag: str) -> dict[str, dict[str, int]]:
        out: dict[str, dict[str, int]] = {}
        for row in cs_rows:
            if row["cs"] != flag:
                continue
            bucket = out.setdefault(row["profile"], {"rows": 0, "distinct": 0, "implemented": 0, "ids": set()})
            bucket["rows"] += 1
            bucket["ids"].add(row["id"])
            if row["id"] in have:
                bucket["implemented"] += 1
        for bucket in out.values():
            bucket["distinct"] = len(bucket.pop("ids"))
        return out

    mandatory, conditional = tally("M"), tally("C")
    profiles = sorted(set(mandatory) | set(conditional))
    totals = {}
    for name, table in (("mandatory", mandatory), ("conditional", conditional)):
        totals[name] = {key: sum(bucket[key] for bucket in table.values()) for key in ("rows", "distinct", "implemented")}
        totals[name]["distinct"] = len({row["id"] for row in cs_rows if row["cs"] == ("M" if name == "mandatory" else "C")})

    lines = [
        f"# {heading}",
        "",
        "Part 5 is the document a certification claim cites: it lists, profile by profile, which "
        "cases a charge point and a CSMS have to pass. Part 6 is the full catalogue of test cases, "
        "so a case can be in Part 6 and in no profile at all. This report joins the two on the case "
        "id and answers one question per profile: how much of what certification asks for does this "
        "suite run.",
        "",
        f"Generated by `scripts/coverage_docs.py` from `{matrix_label}`, which "
        "holds the case ids and their mandatory or conditional flag per profile, and from the cases "
        "this suite registers. A row counts as implemented when the suite registers that case id.",
        "",
        "## The Charging Station column",
        "",
        "| Profile | Mandatory rows | Distinct | Implemented | Conditional rows | Distinct | Implemented |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for profile in profiles:
        m = mandatory.get(profile, {"rows": 0, "distinct": 0, "implemented": 0})
        c = conditional.get(profile, {"rows": 0, "distinct": 0, "implemented": 0})
        lines.append(
            f"| {profile} | {m['rows']} | {m['distinct']} | {m['implemented']} | "
            f"{c['rows']} | {c['distinct']} | {c['implemented']} |"
        )
    lines.append(
        f"| **All profiles** | **{totals['mandatory']['rows']}** | **{totals['mandatory']['distinct']}** | "
        f"**{totals['mandatory']['implemented']}** | **{totals['conditional']['rows']}** | "
        f"**{totals['conditional']['distinct']}** | **{totals['conditional']['implemented']}** |"
    )
    distinct_mandatory = {row["id"] for row in cs_rows if row["cs"] == "M"}
    distinct_conditional = {row["id"] for row in cs_rows if row["cs"] == "C"}
    done_mandatory = {case_id for case_id in distinct_mandatory if case_id in have}
    done_conditional = {case_id for case_id in distinct_conditional if case_id in have}
    lines.extend(
        [
            "",
            f"Of the {len(distinct_mandatory)} distinct mandatory charge-point cases, "
            f"{len(done_mandatory)} are implemented. Of the {len(distinct_conditional)} distinct "
            f"conditional ones, {len(done_conditional)} are.",
            "",
            "The Implemented columns count rows, so a case in two profiles counts twice there; the "
            "Distinct columns count cases once. Rows are larger than distinct cases because a case "
            "can sit in more than one profile.",
            "",
            "The CSMS column of the same matrix is not covered here: this suite tests charge points.",
            "",
            "## What the gaps are",
            "",
        ]
    )
    for flag, label in (("M", "mandatory"), ("C", "conditional")):
        lines.append(f"### {label}")
        lines.append("")
        for profile in profiles:
            missing = sorted(
                row["id"] for row in cs_rows if row["cs"] == flag and row["profile"] == profile and row["id"] not in have
            )
            if not missing:
                lines.append(f"- {profile}: nothing missing.")
                continue
            lines.append(
                f"- {profile}: {len(missing)} {label} cases not written yet ({', '.join(missing[:12])}"
                + (", ..." if len(missing) > 12 else "") + ")."
            )
        lines.append("")
    lines.extend(extra_sections)
    if tail is not None:
        lines.extend(tail)
        return "\n".join(lines)
    # Only rows with a Charging Station flag put the case in a charge-point profile: a case that
    # appears in the matrix solely as a CSMS row is in no profile this suite can run.
    profiled = {row["id"] for row in rows if row["cs"]}
    in_no_profile = sorted(
        case_id for case_id in registered
        if (case_id[:-3] if case_id.endswith("_CS") else case_id) not in profiled
    )
    portability_path = ROOT / "src" / "ocppconform" / "portability201.json"
    edition4_unprofiled = 0
    if portability_path.exists():
        edition4 = json.loads(portability_path.read_text(encoding="utf-8")).get("edition4_ids") or []
        edition4_unprofiled = sum(
            1 for case_id in edition4
            if (case_id[:-3] if case_id.endswith("_CS") else case_id) not in profiled
        )
    lines.extend(
        [
            "",
            "## Cases in Part 6 that no profile requires",
            "",
            ("One of this suite's cases sits" if len(in_no_profile) == 1 else
             f"{len(in_no_profile)} of this suite's cases sit")
            + " in no Part 5 profile"
            + (": " + ", ".join(in_no_profile) + "." if in_no_profile else "."),
            "It is worth running, and it does not move a certification profile." if len(in_no_profile) == 1
            else "They are worth running, and they do not move a certification profile.",
            "",
            "A certification claim should cite Part 5. Part 6 is the catalogue: "
            f"{len(matrix['rows'])} rows over {len({row['id'] for row in rows})} distinct case ids, of which "
            f"{len(profiled)} are charge-point cases, and {edition4_unprofiled} of the Edition 4 "
            "charging-station cases appear in no profile at all.",
            "",
        ]
    )
    return "\n".join(lines)


def _blocks(matrix_path: Path) -> dict[str, int]:
    """Charge-point rows per block letter in one Part 5 matrix."""
    matrix = json.loads(matrix_path.read_text(encoding="utf-8"))
    out: dict[str, int] = {}
    for row in matrix["rows"]:
        if not row["cs"]:
            continue
        block = row["id"].split("_")[1]
        out[block] = out.get(block, 0) + 1
    return out


def render_part5_21(registered: set[str]) -> str:
    """The same certification view for the 2.1 Part 5 matrix."""
    matrix = json.loads(PART5_21_PATH.read_text(encoding="utf-8"))
    spot_checked = [row for row in matrix["rows"] if row["row_validation"] == "spot-checked"]
    spot_profiles = sorted({row["profile"] for row in spot_checked})
    blocks_201 = _blocks(PART5_PATH)
    blocks_21 = _blocks(PART5_21_PATH)
    only_21 = sorted(set(blocks_21) - set(blocks_201))
    only_201 = sorted(set(blocks_201) - set(blocks_21))
    extra = [
        "",
        "## Message coverage that the schema set does not imply",
        "",
        "The suite vendors the 181 OCPP 2.1 message schemas, which says what a conformant",
        "message looks like, not that every message is exercised. Three 2.1 actions have no",
        "case at all:",
        "",
        "- `GetCertificateChainStatus` - the CSMS asks for the status of certificate chains.",
        "- `GetPeriodicEventStream` - the CSMS reads the parameters of an open stream.",
        "- `NotifyWebPaymentStarted` - the station tells the CSMS a payment terminal flow started.",
        "",
        "A run that reports these blocks green is not saying anything about those three messages.",
        "",
        "## How the matrix was read",
        "",
        f"The matrix comes from the Edition 2 document's section 4. In {len(matrix['rows']) - len(spot_checked)} of "
        f"{len(matrix['rows'])} rows the section's own header row supplied the column bands, so the flags were read "
        "by position and checked against the document's own totals. The other "
        f"{len(spot_checked)} rows ({', '.join(spot_profiles)}) are spot-checked: the section header could not be read, "
        "the previous section's band was inherited, and the flags were then checked by eye against the page. They "
        "agree, but treat those rows as spot-checked rather than machine-verified.",
        "",
        "## Where the two documents diverge",
        "",
        f"Blocks {', '.join(only_21)} exist only in the 2.1 matrix"
        + (f", and blocks {', '.join(only_201)} only in the 2.0.1 one" if only_201 else "")
        + ". A case id that both documents carry can reuse one body, because the two texts ask for the same "
        "behaviour; a case in a block the other document does not have has to be written for its own protocol. "
        "The reuse therefore stops at the block boundary.",
        "",
    ]
    profiled = {row["id"] for row in matrix["rows"]}
    inventory = json.loads((ROOT / "src" / "ocppconform" / "part21_inventory.json").read_text(encoding="utf-8"))
    catalogue = [
        row["id"][:-3] if row["id"].endswith("_CS") else row["id"]
        for row in (inventory["rows"] if isinstance(inventory, dict) else inventory)
    ]
    bare = [case_id for case_id in catalogue if case_id not in profiled]
    have = {case_id[:-3] if case_id.endswith("_CS") else case_id for case_id in registered}
    bare_running = [case_id for case_id in bare if case_id in have]
    extra.extend(
        [
            "## Cases in Part 6 that no profile requires",
            "",
            f"The 2.1 catalogue holds {len(catalogue)} charge-point cases. {len(bare)} of them appear in no "
            f"profile at all, and this suite runs {len(bare_running)} of those"
            + (": " + ", ".join(bare_running) + "." if bare_running else "."),
            "They are worth running, and they do not move a certification profile.",
            "",
        ]
    )
    return render_part5(
        registered,
        matrix_path=PART5_21_PATH,
        heading="Coverage: the OCPP 2.1 Part 5 certification profiles",
        matrix_label="src/ocppconform/part5_matrix21.json",
        extra_sections=tuple(extra),
        tail=(),
    )


DOCS = {
    "docs/COVERAGE.md": lambda: render_201(coverage201.build(all_cases())),
    "docs/COVERAGE-16.md": lambda: render_16(coverage16.build([case.id for case in runner16.register_all()])),
    "docs/COVERAGE-21.md": lambda: render_21(coverage21.build([case.id for case in runner21.register_all()])),
    "docs/COVERAGE-PART5.md": lambda: render_part5({case.id for case in all_cases()}),
    "docs/COVERAGE-PART5-21.md": lambda: render_part5_21({case.id for case in runner21.register_all()}),
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="report drift, change nothing")
    args = parser.parse_args()

    registered = {case.id for case in all_cases()}
    readme_path = ROOT / "README.md"
    readme_now = readme_path.read_text(encoding="utf-8")
    readme_wanted = replace_readme_block(readme_now, render_readme_part5(registered))
    stale = []
    if readme_now != readme_wanted:
        stale.append("README.md")
        if not args.check:
            readme_path.write_text(readme_wanted, encoding="utf-8")
            print("README.md: rewritten")
    else:
        print("README.md: up to date")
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
