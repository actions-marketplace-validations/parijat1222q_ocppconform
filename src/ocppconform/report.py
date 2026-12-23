"""JSON, Markdown and HTML reports from a suite run."""

from __future__ import annotations

import html
import json
from pathlib import Path

from . import OCPP_VERSION, __version__
from .coverage import edition4_totals
from .coverage import render_markdown as render_coverage_markdown
from .runner import PART6_DOCUMENT, CaseResult, SuiteResult

STATUS_LABEL = {"pass": "PASS", "fail": "FAIL", "error": "ERROR", "skip": "SKIP"}


def write_json(result: SuiteResult, path: Path) -> Path:
    path.write_text(json.dumps(result.to_dict(), indent=2) + "\n", encoding="utf-8")
    return path


def run_case_account(result: SuiteResult) -> str | None:
    """Say how the cases this run executed relate to the case list it reports on.

    A 2.0.1 run executes the charge-point case list of the edition it targets, and the
    two lists differ: Edition 3 has 230 cases the suite all carries; Edition 4 has 423,
    of which the suite carries 422 (``TC_N_63_CS`` names a field only 2.1 defines) and
    drops ``TC_B_08_CS``, whose table number Edition 4 gives to a CSMS-side case. A
    report that prints a coverage line and a run count without saying so reads like a
    contradiction.
    """
    coverage = result.coverage or {}
    counts = coverage.get("counts") or {}
    document_cases = counts.get("document")
    if not document_cases:
        return None
    edition = coverage.get("part6_edition")
    if edition is None:
        # A 1.6 or 2.1 report: its own coverage renderer says what it implements.
        return None
    carried = counts.get("implemented") or 0
    executed = len(result.cases)
    if edition == 3:
        from . import coverage as coverage201

        added = len(coverage201.edition_ids(4) - coverage201.edition_ids(3))
        head = (
            f"This run executed all {carried} charge-point cases of the 2023-06-30 list."
            if executed == carried
            else f"This run executed {executed} of the {carried} charge-point cases of the "
            "2023-06-30 list."
        )
        return (
            f"{head} The suite also carries "
            f"{len(coverage['summary']['extra_cases_not_in_document'])} of the {added} cases "
            "Edition 4 added; they are not in the 2023-06-30 list, so they do not run against "
            "Edition 3."
        )
    not_carried = [
        row["id"] for row in coverage.get("cases") or [] if row.get("status") != "implemented"
    ]
    head = (
        f"This run executed all {carried} cases the suite carries of the {document_cases} "
        "charge-point cases in the Edition 4 list."
        if executed == carried
        else f"This run executed {executed} of the {carried} cases the suite carries of the "
        f"{document_cases} charge-point cases in the Edition 4 list."
    )
    if not_carried:
        head += (
            f" The list has {len(not_carried)} more, which the suite does not carry: "
            + ", ".join(not_carried) + "."
        )
    return head


def obligation_labels(result: SuiteResult) -> dict[str, str]:
    """``M (Core)`` / ``C (Core)`` / ``not in Part 5`` per case, or empty when there is no matrix.

    Empty for a 1.6 run, which has no Part 5 profiles: a report that printed a column of
    blanks would look like a gap in the data rather than a document without the table.
    """
    from . import profiles as profiles_mod

    found = result.obligation_map()
    if not found:
        return {}
    return {case_id: profiles_mod.label(item) for case_id, item in found.items()}


def left_out_label(result: SuiteResult, case_id: str) -> str:
    """The Part 5 label for a case the declaration left out, which has no result to label it."""
    from . import profiles as profiles_mod

    return profiles_mod.label(result.obligation_for(case_id))


def red_by_obligation(result: SuiteResult) -> str | None:
    """Red counted by what Part 5 makes of each case, not as one number.

    A gate of "no red cases" is a gate no certified product meets. The question a release
    decision asks is narrower - are any of the mandatory cases red - so the sentence keeps
    the three counts apart and names the cases no profile lists instead of folding them
    into the mandatory ones.
    """
    counts = result.obligations()
    if counts is None:
        return None
    mandatory = counts["mandatory"]
    conditional = counts["conditional"]
    unlisted = counts["not_in_part5"]

    def clause(bucket: dict) -> str:
        parts = []
        if bucket["failed"]:
            parts.append(f"{bucket['failed']} failed")
        if bucket["errors"]:
            parts.append(f"{bucket['errors']} error(s)")
        return f" ({', '.join(parts)})" if parts else ""

    text = (
        f"Red by obligation: {mandatory['red']} on mandatory cases{clause(mandatory)}, "
        f"{conditional['red']} on conditional cases{clause(conditional)}, "
        f"{unlisted['red']} on cases in no Part 5 profile{clause(unlisted)}."
    )
    if mandatory["skipped"]:
        text += (
            f" {mandatory['skipped']} mandatory case(s) did not run, which is untested rather "
            "than passed."
        )
    if mandatory["left_out"]:
        core = mandatory.get("left_out_core_mandatory", 0)
        other = mandatory.get("left_out_unclaimed_profile", 0)
        text += (
            f" {mandatory['left_out']} mandatory case(s) were left out by the declaration, which "
            f"is untested rather than passed: {core} mandatory in Core and {other} mandatory only "
            "in a profile the declaration does not claim."
        )
    if unlisted["total"]:
        named = ", ".join(unlisted["cases"])
        text += f" Cases in no Part 5 profile: {named}."
    return text


def slowest_cases(result: SuiteResult, limit: int = 5) -> list[tuple[CaseResult, float, float]]:
    """The cases that held the most time, longest first, with their share.

    A station that stalls on one message shows up as a single case holding most of
    the case time, which a 400-row table does not make obvious. The share is of the
    time the cases spent, not of the run's wall clock, because cases run
    concurrently: the shares add up to 1 even when the run took a fraction of that.
    """
    timed = [case for case in result.cases if case.duration_s > 0]
    if len(timed) < 2:
        return []
    total = sum(case.duration_s for case in timed)
    timed.sort(key=lambda case: case.duration_s, reverse=True)
    return [(case, case.duration_s, case.duration_s / total) for case in timed[:limit]]


def _render_coverage(result: SuiteResult) -> str:
    """Render the coverage block with the renderer of the document the run used."""
    from . import coverage16, coverage21

    if result.ocpp_version == "1.6":
        return coverage16.render_markdown(result.coverage)
    if result.ocpp_version == "2.1":
        return coverage21.render_markdown(result.coverage)
    return render_coverage_markdown(result.coverage)


# ----------------------------------------------------------------- Markdown
def _md_escape(text: str) -> str:
    return text.replace("|", "\\|")


def render_markdown(result: SuiteResult) -> str:
    summary = result.summary
    lines: list[str] = []
    lines.append("# ocppconform report")
    lines.append("")
    lines.append(f"- Suite: ocppconform {__version__} (OCPP {result.ocpp_version}, charge-point side)")
    lines.append(f"- Reference document: {result.part6_document}")
    lines.append(f"- Started: {result.started_at} · finished: {result.finished_at} · {result.duration_s:.1f}s")
    lines.append(f"- Target: {result.target}")
    lines.append(
        f"- Case timeout: {result.case_timeout_s:g}s per case · concurrency {result.concurrency}"
        + (f" · case order shuffled with seed {result.shuffle_seed}" if result.shuffle_seed else "")
        + " (a case that hits its timeout is reported as an error naming the limit, not as a slow pass)"
    )
    lines.append(f"- Mode: {result.mode}" + (" (charge point dialled in from outside; cases needing a physical action are skipped)" if result.mode == "external" else " (in-process reference charge point)"))
    lines.append(f"- Faults enabled: {', '.join(result.faults) if result.faults else 'none'}")
    lines.append(f"- Python: {result.to_dict()['run']['python']}")
    lines.append("")
    if summary["total"] == 0:
        verdict = "EMPTY"
    elif result.verdict == "no-result":
        verdict = "NO RESULT"
    elif result.verdict == "untrusted":
        verdict = "FAIL (untrusted)"
    elif summary["failed"] == 0 and summary["errors"] == 0:
        verdict = "PASS"
    else:
        verdict = "FAIL"
    skipped = f", {summary['skipped']} skipped" if summary.get("skipped") else ""
    if result.verdict == "no-result" and summary["total"]:
        lines.append(
            f"**Verdict: {verdict}** - no case ran: all {summary['total']} case(s) skipped, so nothing was "
            "tested and nothing passed."
        )
    else:
        lines.append(f"**Verdict: {verdict}** - {summary['passed']}/{summary['total'] - summary.get('skipped', 0)} run cases passed{skipped}, "
                     f"{summary['checks'] - summary['checks_failed']}/{summary['checks']} assertions held.")
    for reason in getattr(result, "untrusted_reasons", []):
        lines.append("")
        lines.append(f"**This run is not a pass:** {reason}.")
    obligation_line = red_by_obligation(result)
    if obligation_line:
        lines.append("")
        lines.append(f"**{obligation_line}**")
        lines.append("")
    labels = obligation_labels(result)
    header = ["Case", "Status"] + (["Part 5"] if labels else []) + ["Checks", "Duration", "Part 6 reference"]
    lines.append("| " + " | ".join(header) + " |")
    lines.append("| " + " | ".join("---" for _ in header) + " |")
    for case in result.cases:
        checks = f"{sum(1 for c in case.checks if c.ok)}/{len(case.checks)}"
        cells = [case.case.id, STATUS_LABEL[case.status]]
        if labels:
            cells.append(_md_escape(labels.get(case.case.id, "")))
        cells += [checks, f"{case.duration_s * 1000:.0f} ms", _md_escape(case.case.part6)]
        lines.append("| " + " | ".join(cells) + " |")
    lines.append("")
    if labels:
        lines.append(
            "Part 5 gives two flags per case, one for the charging station and one for the CSMS. "
            "The station's is the one printed here, because the station is the side this suite "
            "tests. M is mandatory, C conditional: a conditional case is required only when the "
            "station's declaration includes the capability it tests, which is how the official "
            "process filters the case list from the PICS (Test Procedure v3.2.1 section 7.2.2)."
        )
        lines.append("")
    performance = result.performance()
    if any(row["samples"] for row in performance["parameters"]):
        lines.append("## Performance parameters")
        lines.append("")
        lines.append(
            "The six parameters of OCA's 2.0.1 Test Procedure v3.2.1 section 8, measured from this "
            "run's own frames. A laboratory fixes the network and reports what the station does under "
            "those conditions; these are what it did on this machine, and they are not certificate values."
        )
        lines.append("")
        lines.append("| Parameter | Samples | Median | p95 | Max |")
        lines.append("| --- | --- | --- | --- | --- |")
        for row in performance["parameters"]:
            if not row["samples"]:
                continue
            lines.append(
                f"| {row['name']} | {row['samples']} | {row['median_ms']:.2f} ms | "
                f"{row['p95_ms']:.2f} ms | {row['max_ms']:.2f} ms |"
            )
        unmeasured = [row["name"] for row in performance["parameters"] if not row["samples"]]
        if unmeasured:
            lines.append("")
            lines.append("Not measured in this run, because no case produced the messages it needs: " + ", ".join(unmeasured) + ".")
        lines.append("")
    firmware = result.firmware()
    lines.append("## Firmware under test")
    lines.append("")
    if firmware["hash_known"]:
        image = firmware["image"]
        lines.append(
            f"- Image: `{_md_escape(image['name'])}`, {image['bytes']} bytes, "
            f"SHA-256 `{image['sha256']}`"
        )
    else:
        lines.append(f"- Image hash: unknown. {_md_escape(firmware.get('note', ''))}")
    if firmware["reported_version_after_install"]:
        lines.append(
            f"- FirmwareVersion the station reported: `{_md_escape(firmware['reported_version_after_install'])}`"
        )
    lines.append("")
    lines.append(
        "A certificate prints the hash of the image that was under test. This is the hash of the "
        "image the run was given, not a hash the station reported: the CSMS tells a station where "
        "to fetch firmware, so it never holds the bytes."
    )
    lines.append("")
    failures = [row for case in result.cases for row in case.failures()] if result.cases else []
    if failures:
        lines.append("What failed, and the message the station sent when it did:")
        lines.append("")
        header = ["Case"] + (["Part 5"] if labels else []) + [
            "Check", "What it found", "Last charge-point message", "Part 6",
        ]
        lines.append("| " + " | ".join(header) + " |")
        lines.append("| " + " | ".join("---" for _ in header) + " |")
        for case in result.cases:
            for row in case.failures():
                cells = [case.case.id]
                if labels:
                    cells.append(_md_escape(labels.get(case.case.id, "")))
                cells += [
                    _md_escape(row['check'] or 'case did not run'),
                    _md_escape(row['detail'] or ''),
                    row['last_charge_point_message'] or '-',
                    _md_escape(row['part6']),
                ]
                lines.append("| " + " | ".join(cells) + " |")
        lines.append("")
    skipped = [case for case in result.cases if case.status == "skip"]
    if skipped:
        lines.append(f"Not run: {len(skipped)} case(s), each with the reason it could not run.")
        lines.append("")
        header = ["Case"] + (["Part 5"] if labels else []) + ["Why it was not run", "Part 6"]
        lines.append("| " + " | ".join(header) + " |")
        lines.append("| " + " | ".join("---" for _ in header) + " |")
        for case in skipped:
            cells = [case.case.id]
            if labels:
                cells.append(_md_escape(labels.get(case.case.id, "")))
            cells += [_md_escape(case.error or 'no reason recorded'), _md_escape(case.case.part6)]
            lines.append("| " + " | ".join(cells) + " |")
        lines.append("")
        if labels:
            lines.append(
                "A skip of a case flagged M is not a conditional one: it is a mandatory case that "
                "did not run, and it counts as untested rather than passed. A skip of a case "
                "flagged C is legitimate only when the reason is the condition Part 5 states for "
                "it, so the reason is printed beside the flag rather than replaced by it."
            )
            lines.append("")
    if result.not_run:
        lines.append(
            f"Left out by the declaration: {len(result.not_run)} case(s) the declaration does not "
            "owe, each with the capability it needs."
        )
        lines.append("")
        header = ["Case"] + (["Part 5"] if labels else []) + ["Needs"]
        lines.append("| " + " | ".join(header) + " |")
        lines.append("| " + " | ".join("---" for _ in header) + " |")
        for entry in result.not_run:
            case_id = str(entry.get("id") or "")
            cells = [case_id]
            if labels:
                cells.append(_md_escape(labels.get(case_id) or left_out_label(result, case_id)))
            cells.append(_md_escape(str(entry.get("needs") or entry.get("reason") or "")))
            lines.append("| " + " | ".join(cells) + " |")
        lines.append("")
        if labels:
            lines.append(
                "A case flagged C is left out because the declaration does not include the "
                "capability it tests. A case flagged M here is mandatory only in a profile the "
                "declaration does not claim; a case mandatory in Core cannot appear in this table "
                "at all, because no declaration may leave one out."
            )
            lines.append("")
    slowest = slowest_cases(result)
    if slowest:
        lines.append("Slowest cases, as a share of the time the cases spent (cases run concurrently, "
                     "so these shares can add up to more wall clock than the run took):")
        lines.append("")
        lines.append("| Case | Duration | Share |")
        lines.append("| --- | --- | --- |")
        for case, duration, share in slowest:
            lines.append(f"| {case.case.id} | {duration:.2f}s | {share * 100:.0f}% |")
        lines.append("")
    if result.coverage:
        lines.append(_render_coverage(result))
        account = run_case_account(result)
        if account:
            lines.append("")
            lines.append(account)
        lines.append("")
    profile_report = result.profiles()
    if profile_report:
        from . import profiles as profiles_mod

        lines.append(profiles_mod.render_markdown(profile_report))
        lines.append("")

    for case in result.cases:
        lines.append(f"## {case.case.id} - {case.case.title}")
        lines.append("")
        lines.append(f"**Status:** {STATUS_LABEL[case.status]} · {len(case.checks)} checks · {case.duration_s * 1000:.0f} ms")
        lines.append("")
        lines.append(f"**Part 6:** {case.case.part6}")
        lines.append("")
        if labels.get(case.case.id):
            lines.append(f"**Part 5:** {labels[case.case.id]}")
            lines.append("")
        lines.append(f"**Purpose:** {case.case.purpose}")
        lines.append("")
        if case.case.requirements:
            lines.append(f"**Requirements:** {case.case.requirements}")
            lines.append("")
        if case.case.notes:
            # The note is where a case records a deliberate difference from the document:
            # a shortened window, a configuration the document assumes, a contradiction
            # between the document and the schema. A reader of the report needs it.
            lines.append("**Note:**")
            lines.append("")
            for paragraph in str(case.case.notes).split("\n\n"):
                lines.append(_md_escape(paragraph.strip()))
                lines.append("")
        if case.error:
            lines.append(f"**Error:** {case.error}")
            lines.append("")
        lines.append("Checks:")
        lines.append("")
        for check in case.checks:
            mark = "x" if check.ok else " "
            detail = f" - {check.detail}" if check.detail else ""
            lines.append(f"- [{mark}] {check.name}{detail}")
        lines.append("")
        if case.frames:
            lines.append("Wire trace:")
            lines.append("")
            lines.append("```text")
            for frame in case.frames:
                lines.append(f"{frame.t:7.3f}s  {frame.one_line()}")
            lines.append("```")
            lines.append("")
    lines.append("---")
    lines.append("")
    lines.append(
        "Generated by ocppconform. The charge point under test here is the suite's own reference "
        "simulator, not a certified product; a passing run shows the suite works, not that any real "
        "charge point is certified."
    )
    lines.append("")
    return "\n".join(lines)


def write_markdown(result: SuiteResult, path: Path) -> Path:
    path.write_text(render_markdown(result), encoding="utf-8")
    return path


# --------------------------------------------------------------------- HTML
CSS = """
:root{
  --bg:#f6f7f9; --card:#ffffff; --ink:#151a21; --muted:#5a6472; --line:#e2e6ec;
  --pass:#0f7b3f; --pass-bg:#e7f5ec; --fail:#b3261e; --fail-bg:#fdecea;
  --error:#8a5300; --error-bg:#fff4e0; --accent:#1f4bd8;
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
  font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
.wrap{max-width:1080px;margin:0 auto;padding:0 24px}
header{background:#fff;border-bottom:1px solid var(--line);padding:40px 0 28px;margin-bottom:32px}
.eyebrow{margin:0 0 8px;font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted)}
h1{margin:0 0 6px;font-size:30px;letter-spacing:-.01em}
.lede{margin:0 0 24px;color:var(--muted)}
.cards{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:24px}
.card{background:var(--bg);border:1px solid var(--line);border-radius:10px;padding:14px 18px;min-width:120px}
.card .num{display:block;font-size:26px;font-weight:650;letter-spacing:-.02em}
.card .label{font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.06em}
.card.pass .num{color:var(--pass)} .card.fail .num{color:var(--fail)} .card.error .num{color:var(--error)}
.verdict{border-radius:10px;padding:14px 18px;font-weight:600;margin-bottom:24px}
.verdict.pass{background:var(--pass-bg);color:var(--pass);border:1px solid #bfe3cc}
.verdict.fail{background:var(--fail-bg);color:var(--fail);border:1px solid #f3c4c0}
dl.meta{display:grid;grid-template-columns:160px 1fr;gap:6px 16px;margin:0;font-size:13.5px}
dl.meta dt{color:var(--muted)} dl.meta dd{margin:0}
h2{font-size:19px;margin:36px 0 12px}
table{border-collapse:collapse;width:100%;background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden}
th,td{text-align:left;padding:9px 12px;border-bottom:1px solid var(--line);vertical-align:top;font-size:13.5px}
th{background:#fafbfc;font-weight:600;color:var(--muted);text-transform:uppercase;font-size:11px;letter-spacing:.06em}
tr:last-child td{border-bottom:none}
td.id{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;white-space:nowrap}
.pill{display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700;letter-spacing:.04em}
.pill.pass{background:var(--pass-bg);color:var(--pass)}
.pill.fail{background:var(--fail-bg);color:var(--fail)}
.pill.error{background:var(--error-bg);color:var(--error)}
.pill.skip{background:#eef1f4;color:#4a5561}
.pill.ext{background:#eef1fb;color:var(--accent);font-weight:600}
article.case{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px 22px;margin-bottom:16px}
article.case.fail{border-left:4px solid var(--fail)}
article.case.error{border-left:4px solid var(--error)}
article.case.pass{border-left:4px solid var(--pass)}
article.case h3{margin:10px 0 4px;font-size:17px}
article.case .ref{margin:0;color:var(--muted);font-size:13px}
article.case .purpose{margin:10px 0 14px}
article.case .note{margin:10px 0 14px;padding:10px 12px;border-left:3px solid var(--accent);background:rgba(0,0,0,.03);border-radius:6px}
article.case .note p{margin:0 0 8px}article.case .note p:last-child{margin-bottom:0}
h4{font-size:12px;text-transform:uppercase;letter-spacing:.07em;color:var(--muted);margin:18px 0 8px}
ul.assertions{margin:0;padding-left:18px;color:var(--muted);font-size:13.5px}
table.checks td.ok{color:var(--pass);font-weight:700;width:34px}
table.checks td.no{color:var(--fail);font-weight:700;width:34px}
table.checks td.detail{color:var(--muted);font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12.5px}
details{margin-top:16px}
summary{cursor:pointer;color:var(--accent);font-size:13.5px;font-weight:600}
table.trace td{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;white-space:pre-wrap;word-break:break-word}
table.trace td.t{color:var(--muted);white-space:nowrap}
table.trace td.dir{white-space:nowrap}
table.trace td.dir.in{color:var(--accent)} table.trace td.dir.out{color:#7a3fb8}
.error-box{background:var(--fail-bg);color:var(--fail);border-radius:8px;padding:10px 12px;font-size:13px;margin:10px 0}
footer{margin:48px 0 40px;color:var(--muted);font-size:12.5px;border-top:1px solid var(--line);padding-top:16px}
code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12.5px}
"""


def _status_class(status: str) -> str:
    return status if status in ("pass", "fail", "error", "skip") else "error"


def render_html(result: SuiteResult) -> str:
    summary = result.summary
    # A report with no cases has not passed anything; saying PASS over 0/0 is the one
    # verdict a conformance report must never print.
    if summary["total"] == 0 or result.verdict == "no-result":
        verdict = "fail"
    elif result.verdict == "untrusted":
        verdict = "fail"
    elif summary["failed"] == 0 and summary["errors"] == 0:
        verdict = "pass"
    else:
        verdict = "fail"
    ran = summary["total"] - summary.get("skipped", 0)
    skipped_note = f", {summary['skipped']} skipped" if summary.get("skipped") else ""
    if summary["total"] == 0:
        verdict_text = "NO CASES RUN - nothing was tested, so nothing passed."
    elif result.verdict == "no-result":
        verdict_text = (
            f"NO RESULT - no case ran: all {summary['total']} case(s) skipped, so nothing was tested "
            "and nothing passed."
        )
    elif result.verdict == "untrusted":
        verdict_text = "FAIL - this run is not a pass: " + "; ".join(getattr(result, "untrusted_reasons", [])) + "."
    elif verdict == "pass":
        verdict_text = (
            f"PASS - {summary['passed']}/{ran} run cases passed{skipped_note}, "
            f"{summary['checks'] - summary['checks_failed']}/{summary['checks']} assertions held."
        )
    else:
        verdict_text = (
            f"FAIL - {summary['passed']}/{ran} run cases passed{skipped_note}, "
            f"{summary['checks_failed']} assertion(s) failed."
        )
    esc = html.escape
    out: list[str] = []
    out.append("<!doctype html>")
    out.append('<html lang="en"><head><meta charset="utf-8">')
    out.append('<meta name="viewport" content="width=device-width, initial-scale=1">')
    out.append(f"<title>ocppconform report - {esc(result.started_at)}</title>")
    out.append(f"<style>{CSS}</style></head><body>")
    out.append('<header><div class="wrap">')
    out.append(f'<p class="eyebrow">ocppconform {__version__} &middot; OCPP {esc(result.ocpp_version)} &middot; charge-point side</p>')
    out.append("<h1>Charge-point conformance report</h1>")
    out.append(f'<p class="lede">{esc(result.part6_document)}</p>')
    out.append(f'<div class="verdict {verdict}">{esc(verdict_text)}</div>')
    obligation_line = red_by_obligation(result)
    obligation_counts = result.obligations()
    if obligation_line:
        out.append(f'<div class="note"><p>{esc(obligation_line)}</p></div>')
    out.append('<div class="cards">')
    out.append(f'<div class="card pass"><span class="num">{summary["passed"]}</span><span class="label">passed</span></div>')
    out.append(f'<div class="card fail"><span class="num">{summary["failed"]}</span><span class="label">failed</span></div>')
    out.append(f'<div class="card error"><span class="num">{summary["errors"]}</span><span class="label">errors</span></div>')
    out.append(f'<div class="card"><span class="num">{summary.get("skipped", 0)}</span><span class="label">skipped</span></div>')
    if obligation_counts:
        out.append(
            f'<div class="card"><span class="num">{obligation_counts["mandatory"]["red"]}</span>'
            '<span class="label">red on mandatory</span></div>'
        )
    out.append(f'<div class="card"><span class="num">{summary["checks"]}</span><span class="label">assertions</span></div>')
    out.append(f'<div class="card"><span class="num">{result.duration_s:.1f}s</span><span class="label">duration</span></div>')
    out.append("</div>")
    out.append('<dl class="meta">')
    out.append(f"<dt>Started</dt><dd>{esc(result.started_at)}</dd>")
    out.append(f"<dt>Finished</dt><dd>{esc(result.finished_at)}</dd>")
    out.append(f"<dt>Target</dt><dd>{esc(result.target)}</dd>")
    out.append(
        f"<dt>Case order</dt><dd>"
        + (
            f"shuffled with seed {result.shuffle_seed}"
            if result.shuffle_seed
            else "the registry's order"
        )
        + "</dd>"
        f"<dt>Case timeout</dt><dd>{result.case_timeout_s:g}s per case, concurrency "
        f"{result.concurrency} - a case that hits its timeout is an error naming the limit, "
        "not a slow pass</dd>"
    )
    out.append(f"<dt>Mode</dt><dd>{esc(result.mode)}" + (
        " - external charge point dialled in; cases needing a physical action are skipped"
        if result.mode == "external" else " - in-process reference charge point"
    ) + "</dd>")
    out.append(f"<dt>Faults</dt><dd>{esc(', '.join(result.faults) if result.faults else 'none')}</dd>")
    out.append(f"<dt>Python</dt><dd>{esc(result.to_dict()['run']['python'])} on {esc(result.to_dict()['run']['platform'])}</dd>")
    out.append("</dl></div></header>")

    out.append('<main class="wrap">')
    coverage = result.coverage or {}
    counts = coverage.get("counts") or {}
    edition4 = edition4_totals(coverage) if counts else None
    if counts:
        out.append("<h2>Coverage</h2>")
        out.append(
            f'<p>{counts.get("implemented", 0)} of {counts.get("document", 0)} charge-point cases of '
            f'{esc(coverage.get("document", result.part6_document))} are implemented'
            + (f'; {counts.get("not_implemented", 0)} are not.' if counts.get("not_implemented") else ".")
            + "</p>"
        )
        missing = [row for row in coverage.get("cases") or [] if row.get("status") == "not_implemented"]
        if missing:
            out.append("<ul>")
            for row in missing:
                out.append(f'<li>{esc(row.get("id", ""))} - {esc(row.get("name", ""))}</li>')
            out.append("</ul>")
        if edition4:
            out.append(
                f'<p>{esc(edition4["document"])} lists {edition4["document_cases"]} charge-point '
                f'cases; {edition4["implemented"]} of them are implemented.</p>'
            )
        account = run_case_account(result)
        if account:
            out.append(f"<p>{esc(account)}</p>")
    profile_report = result.profiles()
    if profile_report:
        out.append("<h2>Certification profiles</h2>")
        out.append(
            f'<p>{profile_report["mandatory_passed"]} of {profile_report["mandatory_distinct"]} distinct '
            f'mandatory charge-point cases passed in this run.</p>'
        )
        out.append(
            "<table><thead><tr><th>Profile</th><th>Mandatory</th><th>Implemented</th><th>Passed</th>"
            "<th>Conditional</th><th>Implemented</th><th>Passed</th></tr></thead><tbody>"
        )
        for row in profile_report["profiles"]:
            out.append(
                f'<tr><td>{esc(row["profile"])}</td><td>{row["mandatory"]}</td>'
                f'<td>{row["mandatory_implemented"]}</td><td>{row["mandatory_passed"]}</td>'
                f'<td>{row["conditional"]}</td><td>{row["conditional_implemented"]}</td>'
                f'<td>{row["conditional_passed"]}</td></tr>'
            )
        out.append("</tbody></table>")
    labels = obligation_labels(result)
    out.append("<h2>Cases</h2>")
    out.append(
        "<table><thead><tr><th>Case</th><th>Status</th>"
        + ("<th>Part 5</th>" if labels else "")
        + "<th>Title</th><th>Checks</th><th>Duration</th></tr></thead><tbody>"
    )
    for case in result.cases:
        ok = sum(1 for c in case.checks if c.ok)
        ext = ' <span class="pill ext">EXT</span>' if case.case.extension else ""
        part5 = (
            f'<td class="id">{esc(labels.get(case.case.id, ""))}</td>' if labels else ""
        )
        out.append(
            "<tr>"
            f'<td class="id">{esc(case.case.id)}</td>'
            f'<td><span class="pill {_status_class(case.status)}">{STATUS_LABEL[case.status]}</span></td>'
            f"{part5}"
            f"<td>{esc(case.case.title)}{ext}</td>"
            f"<td>{ok}/{len(case.checks)}</td>"
            f"<td>{case.duration_s * 1000:.0f} ms</td>"
            "</tr>"
        )
    out.append("</tbody></table>")
    if labels:
        out.append(
            "<p>Part 5 gives two flags per case, one for the charging station and one for the CSMS. "
            "The station's is the one printed here, because the station is the side this suite "
            "tests. M is mandatory, C conditional: a conditional case is required only when the "
            "station's declaration includes the capability it tests, which is how the official "
            "process filters the case list from the PICS (Test Procedure v3.2.1 section 7.2.2).</p>"
        )

    performance = result.performance()
    if any(row["samples"] for row in performance["parameters"]):
        out.append("<h2>Performance parameters</h2>")
        out.append(
            "<p>The six parameters of OCA's 2.0.1 Test Procedure v3.2.1 section 8, measured from this "
            "run's own frames. A laboratory fixes the network and reports what the station does under "
            "those conditions; these are what it did on this machine, and they are not certificate "
            "values.</p>"
        )
        out.append(
            "<table><thead><tr><th>Parameter</th><th>Samples</th><th>Median</th><th>p95</th>"
            "<th>Max</th></tr></thead><tbody>"
        )
        for row in performance["parameters"]:
            if not row["samples"]:
                continue
            out.append(
                "<tr>"
                f"<td>{esc(row['name'])}</td>"
                f"<td>{row['samples']}</td>"
                f"<td>{row['median_ms']:.2f} ms</td>"
                f"<td>{row['p95_ms']:.2f} ms</td>"
                f"<td>{row['max_ms']:.2f} ms</td>"
                "</tr>"
            )
        out.append("</tbody></table>")
        unmeasured = [row["name"] for row in performance["parameters"] if not row["samples"]]
        if unmeasured:
            out.append(
                "<p>Not measured in this run, because no case produced the messages it needs: "
                + esc(", ".join(unmeasured))
                + ".</p>"
            )

    firmware = result.firmware()
    out.append("<h2>Firmware under test</h2>")
    if firmware["hash_known"]:
        image = firmware["image"]
        out.append(
            "<p>Image: <code>"
            + esc(image["name"])
            + "</code>, "
            + f"{image['bytes']} bytes, SHA-256 <code>{esc(image['sha256'])}</code></p>"
        )
    else:
        out.append("<p>Image hash: unknown. " + esc(firmware.get("note", "")) + "</p>")
    if firmware["reported_version_after_install"]:
        out.append(
            "<p>FirmwareVersion the station reported: <code>"
            + esc(firmware["reported_version_after_install"])
            + "</code></p>"
        )
    out.append(
        "<p>A certificate prints the hash of the image that was under test. This is the hash of "
        "the image the run was given, not a hash the station reported: the CSMS tells a station "
        "where to fetch firmware, so it never holds the bytes.</p>"
    )

    skipped = [case for case in result.cases if case.status == "skip"]
    if skipped:
        out.append("<h2>Not run</h2>")
        out.append(
            f"<p>{len(skipped)} case(s) did not run. Each one states why, and none of them counts as "
            "a pass.</p>"
        )
        out.append(
            "<table><thead><tr><th>Case</th>"
            + ("<th>Part 5</th>" if labels else "")
            + "<th>Why it was not run</th></tr></thead><tbody>"
        )
        for case in skipped:
            part5 = (
                f'<td class="id">{esc(labels.get(case.case.id, ""))}</td>' if labels else ""
            )
            out.append(
                f'<tr><td class="id">{esc(case.case.id)}</td>'
                f"{part5}"
                f"<td>{esc(case.error or 'no reason recorded')}</td></tr>"
            )
        out.append("</tbody></table>")
        if labels:
            out.append(
                "<p>A skip of a case flagged M is not a conditional one: it is a mandatory case "
                "that did not run, and it counts as untested rather than passed. A skip of a case "
                "flagged C is legitimate only when the reason is the condition Part 5 states for "
                "it, so the reason is printed beside the flag rather than replaced by it.</p>"
            )

    if result.not_run:
        out.append("<h2>Left out by the declaration</h2>")
        out.append(
            f"<p>{len(result.not_run)} case(s) the declaration does not owe, each with the "
            "capability it needs.</p>"
        )
        out.append(
            "<table><thead><tr><th>Case</th>"
            + ("<th>Part 5</th>" if labels else "")
            + "<th>Needs</th></tr></thead><tbody>"
        )
        for entry in result.not_run:
            case_id = str(entry.get("id") or "")
            part5 = (
                f'<td class="id">{esc(labels.get(case_id) or left_out_label(result, case_id))}</td>'
                if labels
                else ""
            )
            out.append(
                f'<tr><td class="id">{esc(str(entry.get("id") or ""))}</td>'
                f"{part5}"
                f'<td>{esc(str(entry.get("needs") or entry.get("reason") or ""))}</td></tr>'
            )
        out.append("</tbody></table>")
        if labels:
            out.append(
                "<p>A case flagged C is left out because the declaration does not include the "
                "capability it tests. A case flagged M here is mandatory only in a profile the "
                "declaration does not claim; a case mandatory in Core cannot appear in this table "
                "at all, because no declaration may leave one out.</p>"
            )

    failing = [(case, row) for case in result.cases for row in case.failures()]
    if failing:
        out.append("<h2>What failed</h2>")
        out.append(
            "<p>Each failed check, what it found, and the last request the charge point sent while "
            "the check ran. The message is where to start looking; the check's own name says what "
            "was expected.</p>"
        )
        out.append(
            "<table><thead><tr><th>Case</th>"
            + ("<th>Part 5</th>" if labels else "")
            + "<th>Check</th><th>What it found</th>"
            "<th>Last charge-point message</th></tr></thead><tbody>"
        )
        for case, row in failing:
            part5 = (
                f'<td class="id">{esc(labels.get(case.case.id, ""))}</td>' if labels else ""
            )
            out.append(
                f'<tr><td class="id">{esc(case.case.id)}</td>'
                f"{part5}"
                f"<td>{esc(row['check'] or 'case did not run')}</td>"
                f"<td>{esc(row['detail'] or '')}</td>"
                f"<td>{esc(row['last_charge_point_message'] or '-')}</td></tr>"
            )
        out.append("</tbody></table>")

    slowest = slowest_cases(result)
    if slowest:
        out.append("<h2>Slowest cases</h2>")
        out.append(
            "<p>Share of the time the cases spent, not of the run's wall clock: cases run "
            "concurrently, so these shares can add up to more time than the run took.</p>"
        )
        out.append("<table><thead><tr><th>Case</th><th>Duration</th><th>Share</th></tr></thead><tbody>")
        for case, duration, share in slowest:
            out.append(
                f'<tr><td class="id">{esc(case.case.id)}</td><td>{duration:.2f}s</td>'
                f"<td>{share * 100:.0f}%</td></tr>"
            )
        out.append("</tbody></table>")

    out.append("<h2>Case detail</h2>")
    for case in result.cases:
        out.append(_render_case_html(case, esc, labels.get(case.case.id, "")))
    out.append("</main>")
    out.append(_footer(result))
    out.append("</body></html>")
    return "\n".join(out)


def _footer(result: SuiteResult) -> str:
    """What the report says about what was tested.

    A run against somebody's station is not a run against the reference simulator, and the
    footer used to say it was: the reader of an external report was told the charge point
    under test was the suite's own simulator, which is the opposite of what happened.
    """
    esc = html.escape
    tail = (
        "Part 6 test cases are referenced by their official IDs; the assertions shown are the "
        "subset this suite implements."
    )
    if result.mode == "external":
        return (
            '<footer class="wrap">Generated by ocppconform. The charge point under test is the station '
            f"connected to this run ({esc(result.target)}), not the suite's own reference simulator: a "
            "passing run shows that station met the assertions this suite implements, not that it is "
            f"certified. {tail}</footer>"
        )
    return (
        '<footer class="wrap">Generated by ocppconform. The charge point under test is the suite\'s own '
        "reference simulator, not a certified product: a passing run shows the suite works, not that any "
        f"real charge point is certified. {tail}</footer>"
    )


def _render_case_html(case: CaseResult, esc, part5_label: str = "") -> str:
    parts: list[str] = []
    parts.append(f'<article class="case {_status_class(case.status)}">')
    parts.append(
        f'<span class="pill {_status_class(case.status)}">{STATUS_LABEL[case.status]}</span>'
        + (' <span class="pill ext">EXTENSION</span>' if case.case.extension else "")
    )
    parts.append(f"<h3>{esc(case.case.id)} - {esc(case.case.title)}</h3>")
    parts.append(f'<p class="ref">{esc(case.case.part6)}</p>')
    if part5_label:
        parts.append(f'<p class="ref">Part 5: {esc(part5_label)}</p>')
    parts.append(f'<p class="purpose">{esc(case.case.purpose)}</p>')
    if case.case.requirements:
        parts.append(f'<p class="ref">Requirements: {esc(case.case.requirements)}</p>')
    if case.case.notes:
        parts.append('<div class="note">')
        for paragraph in str(case.case.notes).split("\n\n"):
            parts.append(f"<p>{esc(paragraph.strip())}</p>")
        parts.append("</div>")
    if case.error:
        parts.append(f'<div class="error-box">{esc(case.error)}</div>')
    if case.case.assertions:
        parts.append('<h4>What this case asserts</h4><ul class="assertions">')
        for assertion in case.case.assertions:
            parts.append(f"<li>{esc(assertion)}</li>")
        parts.append("</ul>")
    parts.append("<h4>Checks</h4>")
    parts.append("<table class=\"checks\"><tbody>")
    for check in case.checks:
        mark_class = "ok" if check.ok else "no"
        mark = "&#10003;" if check.ok else "&#10007;"
        detail = f'<td class="detail">{esc(check.detail)}</td>' if check.detail else "<td></td>"
        parts.append(f'<tr><td class="{mark_class}">{mark}</td><td>{esc(check.name)}</td>{detail}</tr>')
    parts.append("</tbody></table>")
    if case.frames:
        opened = " open" if case.status != "pass" else ""
        parts.append(f'<details{opened}><summary>Wire trace ({len(case.frames)} frames)</summary>')
        parts.append('<table class="trace"><thead><tr><th>t</th><th>dir</th><th>frame</th></tr></thead><tbody>')
        for frame in case.frames:
            direction = "CP &rarr; CSMS" if frame.direction == "cp->csms" else "CSMS &rarr; CP"
            dir_class = "in" if frame.direction == "cp->csms" else "out"
            parts.append(
                f'<tr><td class="t">{frame.t:7.3f}s</td><td class="dir {dir_class}">{direction}</td>'
                f"<td>{esc(frame.one_line())}</td></tr>"
            )
        parts.append("</tbody></table></details>")
    parts.append("</article>")
    return "\n".join(parts)


def write_html(result: SuiteResult, path: Path) -> Path:
    path.write_text(render_html(result), encoding="utf-8")
    return path


# ------------------------------------------------------------ fault matrix
def render_fault_matrix_markdown(matrix: dict) -> str:
    summary = matrix["summary"]
    lines = [
        "# ocppconform fault matrix",
        "",
        f"{summary['caught']}/{summary['total']} injected faults were caught by the assertion they were written to trip.",
        "",
        "| Fault | Expected case | Expected check | Caught | Collateral |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in matrix["faults"]:
        caught = "yes" if row["caught"] else "**NO**"
        collateral = ", ".join(row["collateral_failures"]) or "-"
        lines.append(
            f"| {row['name']} | {row['expected_case']} | {_md_escape(row['expected_check'])} | {caught} | {collateral} |"
        )
    lines.append("")
    lines.append("## Fault descriptions")
    lines.append("")
    for row in matrix["faults"]:
        lines.append(f"- **{row['name']}** - {row['description']}")
    lines.append("")
    return "\n".join(lines)


def render_fault_matrix_html(matrix: dict) -> str:
    esc = html.escape
    summary = matrix["summary"]
    verdict = "pass" if summary["missed"] == 0 else "fail"
    out = [
        "<!doctype html>",
        '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<title>ocppconform fault matrix</title>",
        f"<style>{CSS}</style></head><body>",
        '<header><div class="wrap">',
        f'<p class="eyebrow">ocppconform {esc(matrix["suite"]["version"])} &middot; OCPP {esc(matrix["suite"]["ocpp_version"])}</p>',
        "<h1>Fault matrix</h1>",
        f'<p class="lede">Each fault breaks one charge-point behaviour; the suite must catch it with the assertion written for it.</p>',
        f'<div class="verdict {verdict}">{summary["caught"]}/{summary["total"]} injected faults caught</div>',
        "</div></header>",
        '<main class="wrap">',
        "<table><thead><tr><th>Fault</th><th>Expected case</th><th>Expected check</th><th>Caught</th><th>Collateral failures</th></tr></thead><tbody>",
    ]
    for row in matrix["faults"]:
        pill = "pass" if row["caught"] else "fail"
        label = "caught" if row["caught"] else "MISSED"
        out.append(
            "<tr>"
            f'<td class="id">{esc(row["name"])}</td>'
            f'<td class="id">{esc(row["expected_case"])}</td>'
            f"<td>{esc(row['expected_check'])}</td>"
            f'<td><span class="pill {pill}">{label}</span></td>'
            f"<td>{esc(', '.join(row['collateral_failures']) or '-')}</td>"
            "</tr>"
        )
    out.append("</tbody></table>")
    out.append("<h2>What each fault breaks</h2>")
    out.append("<table><thead><tr><th>Fault</th><th>Behaviour</th></tr></thead><tbody>")
    for row in matrix["faults"]:
        out.append(f'<tr><td class="id">{esc(row["name"])}</td><td>{esc(row["description"])}</td></tr>')
    out.append("</tbody></table>")
    out.append("</main>")
    out.append('<footer class="wrap">Generated by ocppconform.</footer>')
    out.append("</body></html>")
    return "\n".join(out)
