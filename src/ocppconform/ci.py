"""Machine-readable results for a CI job, and a diff between two runs.

Two jobs live here:

``render_junit`` turns a finished run into JUnit XML, which every CI service
already knows how to display, so a red case shows up as a red test with its
failed assertion as the message instead of as a log line to grep.

``compare`` answers the question a station team actually asks between two builds:
what changed. It reads two ``suite.json`` files and reports cases that appeared,
disappeared, flipped status, or changed how many assertions they make, with
regressions first because those are the ones that must fail a pipeline.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from .runner import SuiteResult


def render_junit(result: SuiteResult) -> str:
    """One testsuite per block, one testcase per case, failures carry the check."""
    by_block: dict[str, list] = {}
    for case in result.cases:
        by_block.setdefault(case.case.block or "?", []).append(case)

    not_run = getattr(result, "not_run", []) or []
    total = len(result.cases) + len(not_run)
    failures = sum(1 for c in result.cases if c.status == "fail")
    errors = sum(1 for c in result.cases if c.status == "error")
    skipped = sum(1 for c in result.cases if c.status == "skip") + len(not_run)
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<testsuites name="ocppconform" tests="{total}" failures="{failures}" '
            f'errors="{errors}" skipped="{skipped}" time="{result.duration_s:.3f}">'
        ),
    ]
    for block in sorted(by_block):
        cases = by_block[block]
        b_fail = sum(1 for c in cases if c.status == "fail")
        b_err = sum(1 for c in cases if c.status == "error")
        b_skip = sum(1 for c in cases if c.status == "skip")
        b_time = sum(c.duration_s for c in cases)
        lines.append(
            f'  <testsuite name={quoteattr(block)} tests="{len(cases)}" failures="{b_fail}" '
            f'errors="{b_err}" skipped="{b_skip}" time="{b_time:.3f}">'
        )
        for case in cases:
            name = quoteattr(case.case.id)
            classname = quoteattr(f"ocppconform.{block}")
            time_attr = f"{case.duration_s:.3f}"
            if case.status == "pass":
                lines.append(f'    <testcase name={name} classname={classname} time="{time_attr}"/>')
                continue
            lines.append(f'    <testcase name={name} classname={classname} time="{time_attr}">')
            if case.status == "skip":
                reason = case.error or case.case.preconditions or "skipped"
                lines.append(f"      <skipped message={quoteattr(reason)}/>")
            elif case.status == "error":
                detail = case.error or "the harness could not run this case"
                lines.append(f"      <error message={quoteattr(detail)}>{escape(_trace(case))}</error>")
            else:
                failed = case.failed_checks
                message = failed[0].name if failed else "assertion failed"
                if failed and failed[0].detail:
                    message = f"{message}: {failed[0].detail}"
                body = "\n".join(
                    f"{c.name}" + (f" - {c.detail}" if c.detail else "") for c in failed
                )
                lines.append(f"      <failure message={quoteattr(message)}>{escape(body)}</failure>")
            lines.append(f"      <system-out>{escape(_trace(case))}</system-out>")
            lines.append("    </testcase>")
        lines.append("  </testsuite>")
    if not_run:
        # A case the declaration left out is a skipped test, not an absent one: CI
        # should show the gap instead of a suite that silently looks complete.
        lines.append(
            f'  <testsuite name="not_run" tests="{len(not_run)}" failures="0" errors="0" '
            f'skipped="{len(not_run)}" time="0.000">'
        )
        for entry in not_run:
            message = entry.get("reason") or "not run under the capability declaration"
            lines.append(
                f'    <testcase name={quoteattr(entry.get("id", "?"))} '
                f'classname={quoteattr("ocppconform." + str(entry.get("block") or "?"))} time="0.000">'
            )
            lines.append(f"      <skipped message={quoteattr(message)}/>")
            lines.append("    </testcase>")
        lines.append("  </testsuite>")
    lines.append("</testsuites>")
    return "\n".join(lines) + "\n"


def _trace(case) -> str:
    """What the case saw, for the CI log: the title, the part-6 reference, the frames."""
    parts = [
        f"{case.case.id} - {case.case.title}",
        f"Part 6: {case.case.part6}",
        f"status: {case.status}",
    ]
    if case.case.preconditions:
        parts.append(f"preconditions: {case.case.preconditions}")
    for check in case.checks:
        mark = "ok" if check.ok else "FAILED"
        detail = f" - {check.detail}" if check.detail else ""
        parts.append(f"  [{mark}] {check.name}{detail}")
    if case.cp_errors:
        parts.append("charge point errors: " + "; ".join(case.cp_errors))
    if case.error:
        parts.append("error: " + case.error)
    return "\n".join(parts)


def write_junit(result: SuiteResult, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_junit(result), encoding="utf-8")
    return path


# ---------------------------------------------------------------- compare
@dataclass
class Comparison:
    """The difference between two runs, in the order a pipeline cares about."""

    regressions: list[dict] = field(default_factory=list)
    fixes: list[dict] = field(default_factory=list)
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    assertion_changes: list[dict] = field(default_factory=list)
    newly_untestable: list[dict] = field(default_factory=list)
    newly_testable: list[dict] = field(default_factory=list)
    #: Cases that moved between implemented and not implemented in the document's list.
    coverage_changes: list[dict] = field(default_factory=list)
    #: Per certification profile, where the mandatory result moved.
    profile_changes: list[dict] = field(default_factory=list)
    #: The documents the two runs came from, when they are not the same one.
    documents_differ: bool = False
    baseline: dict = field(default_factory=dict)
    current: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        lost_coverage = any(entry["to"] == "not_implemented" for entry in self.coverage_changes)
        return not self.regressions and not self.removed and not lost_coverage

    def to_dict(self) -> dict:
        return {
            "baseline": self.baseline,
            "current": self.current,
            "ok": self.ok,
            "regressions": self.regressions,
            "fixes": self.fixes,
            "added": self.added,
            "removed": self.removed,
            "assertion_changes": self.assertion_changes,
            "newly_untestable": self.newly_untestable,
            "newly_testable": self.newly_testable,
            "coverage_changes": self.coverage_changes,
            "profile_changes": self.profile_changes,
            "documents_differ": self.documents_differ,
        }


def _index(document: dict) -> dict[str, dict]:
    return {case["id"]: case for case in document.get("cases", [])}


def _checks(case: dict) -> int:
    return len([c for c in case.get("checks", []) if not str(c.get("name", "")).startswith("note: ")])


def compare_documents(baseline: dict, current: dict) -> Comparison:
    """Diff two parsed ``suite.json`` documents."""
    before = _index(baseline)
    after = _index(current)
    result = Comparison(
        baseline={
            "started_at": baseline.get("run", {}).get("started_at"),
            "version": baseline.get("suite", {}).get("version"),
            "summary": baseline.get("summary", {}),
        },
        current={
            "started_at": current.get("run", {}).get("started_at"),
            "version": current.get("suite", {}).get("version"),
            "summary": current.get("summary", {}),
        },
    )
    for case_id in sorted(set(before) - set(after)):
        result.removed.append(case_id)
    for case_id in sorted(set(after) - set(before)):
        result.added.append(case_id)
    before_not_run = {row["id"]: row for row in baseline.get("not_run", []) or []}
    after_not_run = {row["id"]: row for row in current.get("not_run", []) or []}
    for case_id in sorted(set(after_not_run) - set(before_not_run)):
        result.newly_untestable.append(after_not_run[case_id])
    for case_id in sorted(set(before_not_run) - set(after_not_run)):
        result.newly_testable.append(before_not_run[case_id])
    result.documents_differ = _document_of(baseline) != _document_of(current)
    result.coverage_changes = _coverage_changes(baseline.get("coverage") or {}, current.get("coverage") or {})
    result.profile_changes = _profile_changes(baseline.get("profiles") or {}, current.get("profiles") or {})
    for case_id in sorted(set(before) & set(after)):
        old, new = before[case_id], after[case_id]
        if old.get("status") != new.get("status"):
            entry = {
                "id": case_id,
                "title": new.get("title"),
                "from": old.get("status"),
                "to": new.get("status"),
                "failed_checks": [c.get("name") for c in new.get("checks", []) if not c.get("ok")],
                "error": new.get("error"),
            }
            if new.get("status") in ("fail", "error") and old.get("status") == "pass":
                result.regressions.append(entry)
            elif old.get("status") in ("fail", "error") and new.get("status") == "pass":
                result.fixes.append(entry)
            else:
                result.regressions.append(entry) if new.get("status") in ("fail", "error") else result.fixes.append(entry)
        old_checks, new_checks = _checks(old), _checks(new)
        if old_checks != new_checks:
            result.assertion_changes.append(
                {"id": case_id, "from": old_checks, "to": new_checks, "delta": new_checks - old_checks}
            )
    return result


def _document_of(document: dict) -> str:
    """Which document a run's cases come from: the coverage block, else the suite header."""
    coverage = document.get("coverage") or {}
    if coverage.get("document"):
        return str(coverage["document"])
    return str((document.get("suite") or {}).get("part6_document") or (document.get("suite") or {}).get("ocpp_version") or "")


def _coverage_changes(before: dict, after: dict) -> list[dict]:
    """Cases that moved between implemented and not implemented, and the document totals.

    The coverage block is about the suite's registry, not the run's selection, so a
    change here means the suite itself gained or lost a case of the document.
    """
    old_rows = {row.get("id"): row.get("status") for row in before.get("cases") or []}
    new_rows = {row.get("id"): row.get("status") for row in after.get("cases") or []}
    changes: list[dict] = []
    for case_id in sorted(set(old_rows) | set(new_rows)):
        was, now = old_rows.get(case_id), new_rows.get(case_id)
        if was == now or now is None or was is None:
            continue
        changes.append({"id": case_id, "from": was, "to": now, "name": ""})
    return changes


def _profile_changes(before: dict, after: dict) -> list[dict]:
    """Per profile, the mandatory cases this run passed, when the number moved."""
    old_rows = {row.get("profile"): row for row in before.get("profiles") or []}
    new_rows = {row.get("profile"): row for row in after.get("profiles") or []}
    changes: list[dict] = []
    for profile in sorted(set(old_rows) | set(new_rows)):
        was = (old_rows.get(profile) or {}).get("mandatory_passed")
        now = (new_rows.get(profile) or {}).get("mandatory_passed")
        if was is None or now is None or was == now:
            continue
        changes.append(
            {
                "profile": profile,
                "mandatory_passed_from": was,
                "mandatory_passed_to": now,
                "delta": now - was,
            }
        )
    return changes


def load_document(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _short(items: list[str], limit: int = 8) -> str:
    shown = ", ".join(items[:limit])
    if len(items) > limit:
        shown += f" and {len(items) - limit} more"
    return shown


def render_comparison(comparison: Comparison) -> str:
    base = comparison.baseline
    cur = comparison.current
    lines = [
        f"baseline: {base.get('started_at')} (suite {base.get('version')})",
        f"current:  {cur.get('started_at')} (suite {cur.get('version')})",
        "",
    ]
    if comparison.documents_differ:
        lines.append(
            "warning: the two runs are of different documents, so a case id may mean two different "
            "things; read the counts below with that in mind"
        )
        lines.append("")
    lines.append(f"regressions: {len(comparison.regressions)}")
    for entry in comparison.regressions:
        checks = ", ".join(entry["failed_checks"]) if entry["failed_checks"] else (entry.get("error") or "")
        lines.append(f"  {entry['id']:14s} {entry['from']} -> {entry['to']}  {checks}")
    lines.append(f"fixed: {len(comparison.fixes)}")
    for entry in comparison.fixes:
        lines.append(f"  {entry['id']:14s} {entry['from']} -> {entry['to']}")
    if comparison.added:
        lines.append(f"added cases: {len(comparison.added)}  {_short(comparison.added)}")
    if comparison.removed:
        lines.append(f"removed cases: {len(comparison.removed)}  {_short(comparison.removed)}")
        lines.append(
            "  (a case that disappears from the registry is a regression; a run scoped with "
            "--case or --block removes every case it did not select)"
        )
    if comparison.newly_untestable:
        lines.append(f"newly untestable: {len(comparison.newly_untestable)}")
        for row in comparison.newly_untestable:
            lines.append(f"  {row.get('id', '?'):14s} {row.get('reason', '')}")
    if comparison.newly_testable:
        lines.append(f"newly testable: {len(comparison.newly_testable)}")
        for row in comparison.newly_testable:
            lines.append(f"  {row.get('id', '?'):14s} no longer left out")
    if comparison.coverage_changes:
        lost = [e for e in comparison.coverage_changes if e["to"] == "not_implemented"]
        gained = [e for e in comparison.coverage_changes if e["to"] == "implemented"]
        lines.append(f"coverage changes: {len(comparison.coverage_changes)}")
        for entry in lost:
            lines.append(f"  {entry['id']:14s} implemented -> not implemented")
        for entry in gained:
            lines.append(f"  {entry['id']:14s} not implemented -> implemented")
    if comparison.profile_changes:
        lines.append(f"profile changes: {len(comparison.profile_changes)}")
        for entry in comparison.profile_changes:
            lines.append(
                f"  {entry['profile']:24s} mandatory passed {entry['mandatory_passed_from']} -> "
                f"{entry['mandatory_passed_to']} ({entry['delta']:+d})"
            )
    if comparison.assertion_changes:
        lines.append(f"assertion count changed in {len(comparison.assertion_changes)} case(s):")
        for entry in comparison.assertion_changes:
            lines.append(f"  {entry['id']:14s} {entry['from']} -> {entry['to']} assertions")
    if comparison.ok:
        lines.append("")
        lines.append(
            "verdict: no regressions (but the two runs are of different documents)"
            if comparison.documents_differ
            else "verdict: no regressions"
        )
    else:
        lines.append("")
        lines.append("verdict: REGRESSION")
    return "\n".join(lines) + "\n"
