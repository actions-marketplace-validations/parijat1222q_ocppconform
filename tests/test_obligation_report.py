"""The Part 5 obligation of each case, and how a report counts red against it.

A bare "failed" says nothing about whether the case matters to a certification claim. Part 5
gives each case a flag per role, and these tests hold the report to the station's flag: the
role this suite tests, never the CSMS's, and never a default when the matrix does not list
the case at all.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ocppconform import profiles, report
from ocppconform.runner import CaseResult, SuiteResult

ROOT = Path(__file__).resolve().parents[1]

MANDATORY_CASE = "TC_B_46_CS"      # Core, M for the charging station
CONDITIONAL_CASE = "TC_F_01_CS"    # Core, C for the station and M for the CSMS
UNLISTED_CASE = "TC_B_08_CS"       # a case of the document no Part 5 profile lists


def case_result(case_id: str, status: str, error: str | None = None) -> CaseResult:
    from ocppconform.cases import all_cases

    found = next(case for case in all_cases() if case.id == case_id)
    return CaseResult(case=found, status=status, duration_s=0.1, error=error)


def suite(*results: CaseResult, **kwargs) -> SuiteResult:
    return SuiteResult(
        cases=list(results),
        started_at="2026-12-20T00:00:00Z",
        finished_at="2026-12-20T00:00:01Z",
        duration_s=1.0,
        target="test",
        faults=[],
        case_timeout_s=60.0,
        ocpp_version="2.0.1",
        **kwargs,
    )


class ObligationLookupTest(unittest.TestCase):
    def test_a_mandatory_case_reports_mandatory(self) -> None:
        found = profiles.obligation("2.0.1", MANDATORY_CASE)
        self.assertEqual("M", found["requirement"])
        self.assertEqual([{"profile": "Core", "requirement": "M"}], found["profiles"])
        self.assertEqual("charging_station", found["role"])

    def test_the_station_flag_wins_over_the_csms_flag(self) -> None:
        # TC_F_01 is M for the CSMS and C for the station. A station suite that printed M
        # would hold a station to the backend's obligation.
        found = profiles.obligation("2.0.1", CONDITIONAL_CASE)
        self.assertEqual("C", found["requirement"])
        self.assertEqual([{"profile": "Core", "requirement": "C"}], found["profiles"])

    def test_a_case_no_profile_lists_is_not_defaulted_to_mandatory(self) -> None:
        found = profiles.obligation("2.0.1", UNLISTED_CASE)
        self.assertIsNone(found["requirement"])
        self.assertEqual([], found["profiles"])
        self.assertEqual("not in Part 5", profiles.label(found))

    def test_a_protocol_without_a_matrix_returns_none(self) -> None:
        self.assertIsNone(profiles.obligation("1.6", "TC_001_CS"))
        self.assertIsNone(profiles.by_obligation("1.6", []))

    def test_the_2_1_report_reads_the_2_1_matrix(self) -> None:
        found = profiles.obligation("2.1", "TC_B_01_CS")
        self.assertIsNotNone(found)
        self.assertIn(found["requirement"], ("M", "C"))

    def test_a_case_in_two_profiles_is_mandatory_if_either_says_so(self) -> None:
        rows = profiles.matrix("2.0.1")["rows"]
        doubled = [
            row for row in rows if row.get("cs") == "C" and row.get("id") == "TC_B_49"
        ]
        self.assertTrue(doubled, "TC_B_49 is no longer conditional; pick another case for this test")
        # The rule itself: M anywhere wins, and every profile is listed.
        found = profiles._obligation_of(
            [
                {"profile": "Core", "cs": "C"},
                {"profile": "Smart Charging", "cs": "M"},
            ]
        )
        self.assertEqual("M", found["requirement"])
        self.assertEqual(
            [
                {"profile": "Core", "requirement": "C"},
                {"profile": "Smart Charging", "requirement": "M"},
            ],
            found["profiles"],
        )


class RedByObligationTest(unittest.TestCase):
    def test_red_is_counted_apart_for_mandatory_conditional_and_unlisted(self) -> None:
        result = suite(
            case_result(MANDATORY_CASE, "fail"),
            case_result(CONDITIONAL_CASE, "error", error="boom"),
            case_result(UNLISTED_CASE, "fail"),
            case_result("TC_B_01_CS", "pass"),
        )
        counts = result.obligations()
        self.assertEqual(1, counts["mandatory"]["red"])
        self.assertEqual(1, counts["conditional"]["red"])
        self.assertEqual(1, counts["not_in_part5"]["red"])
        self.assertEqual([UNLISTED_CASE], counts["not_in_part5"]["cases"])

        line = report.red_by_obligation(result)
        self.assertIn("1 on mandatory cases (1 failed)", line)
        self.assertIn("1 on conditional cases (1 error(s))", line)
        self.assertIn(f"Cases in no Part 5 profile: {UNLISTED_CASE}.", line)

    def test_a_skip_is_untested_rather_than_red(self) -> None:
        result = suite(
            case_result(MANDATORY_CASE, "skip", error="needs a physical action"),
            case_result(CONDITIONAL_CASE, "pass"),
        )
        counts = result.obligations()
        self.assertEqual(0, counts["mandatory"]["red"])
        self.assertEqual(1, counts["mandatory"]["skipped"])
        self.assertIn("1 mandatory case(s) did not run", report.red_by_obligation(result))

    def test_a_mandatory_case_left_out_by_the_declaration_is_counted(self) -> None:
        result = suite(case_result(CONDITIONAL_CASE, "pass"))
        result.not_run = [{"id": MANDATORY_CASE, "needs": "meter_values", "reason": "needs meter_values"}]
        counts = result.obligations()
        self.assertEqual(1, counts["mandatory"]["left_out"])
        self.assertIn("1 mandatory case(s) were left out by the declaration", report.red_by_obligation(result))

    def test_a_green_run_says_zero_on_every_bucket(self) -> None:
        result = suite(case_result(MANDATORY_CASE, "pass"))
        self.assertIn(
            "0 on mandatory cases, 0 on conditional cases, 0 on cases in no Part 5 profile",
            report.red_by_obligation(result),
        )


class ReportsCarryTheFlagTest(unittest.TestCase):
    def setUp(self) -> None:
        self.result = suite(
            case_result(MANDATORY_CASE, "fail"),
            case_result(CONDITIONAL_CASE, "pass"),
            case_result(UNLISTED_CASE, "pass"),
        )

    def test_the_json_carries_the_flag_per_case_and_the_counts(self) -> None:
        document = self.result.to_dict()
        by_id = {row["id"]: row["part5"] for row in document["cases"]}
        self.assertEqual("M", by_id[MANDATORY_CASE]["requirement"])
        self.assertEqual("C", by_id[CONDITIONAL_CASE]["requirement"])
        self.assertIsNone(by_id[UNLISTED_CASE]["requirement"])
        self.assertEqual(1, document["by_obligation"]["mandatory"]["red"])
        self.assertEqual([UNLISTED_CASE], document["by_obligation"]["not_in_part5"]["cases"])

    def test_the_markdown_prints_the_flag_and_the_red_line(self) -> None:
        markdown = report.render_markdown(self.result)
        self.assertIn("| Case | Status | Part 5 |", markdown)
        self.assertIn(f"| {MANDATORY_CASE} | FAIL | M (Core) |", markdown)
        self.assertIn(f"| {CONDITIONAL_CASE} | PASS | C (Core) |", markdown)
        self.assertIn(f"| {UNLISTED_CASE} | PASS | not in Part 5 |", markdown)
        self.assertIn("**Red by obligation:", markdown)

    def test_the_html_prints_the_flag_and_the_red_line(self) -> None:
        page = report.render_html(self.result)
        self.assertIn("<th>Part 5</th>", page)
        self.assertIn("M (Core)", page)
        self.assertIn("Red by obligation:", page)
        self.assertIn("red on mandatory", page)

    def test_a_1_6_run_has_no_part_5_column(self) -> None:
        result = SuiteResult(
            cases=[],
            started_at="2026-12-20T00:00:00Z",
            finished_at="2026-12-20T00:00:01Z",
            duration_s=1.0,
            target="test",
            faults=[],
            case_timeout_s=60.0,
            ocpp_version="1.6",
        )
        self.assertIsNone(report.red_by_obligation(result))
        self.assertNotIn("Part 5", report.render_markdown(result))


class DeclaredRunTest(unittest.TestCase):
    """The cases a declaration leaves out are named with their flag, not dropped."""

    def test_left_out_cases_carry_their_part_5_flag_in_the_report(self) -> None:
        directory = Path(tempfile.mkdtemp())
        pics = directory / "pics.toml"
        pics.write_text("[features]\ncore = true\nmeter_values = false\n", encoding="utf-8")
        out = directory / "reports"
        completed = subprocess.run(
            [
                sys.executable, "-m", "ocppconform", "run",
                "--case", "TC_B_01_CS", "--case", "TC_J_06_CS",
                "--pics", str(pics), "--out", str(out), "--quiet",
            ],
            cwd=str(ROOT),
            env=dict(os.environ, PYTHONPATH=str(ROOT / "src")),
            capture_output=True,
            text=True,
            timeout=300,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        markdown = (out / "suite.md").read_text(encoding="utf-8")
        self.assertIn("Left out by the declaration", markdown)
        # TC_J_06 is conditional in Core and needs meter_values, so the flag is what makes
        # the skip legitimate. TC_J_01, mandatory in Core, can no longer be left out at all.
        self.assertIn("| TC_J_06_CS | C (Core) | meter_values |", markdown)
        document = json.loads((out / "suite.json").read_text(encoding="utf-8"))
        self.assertEqual(0, document["by_obligation"]["mandatory"]["left_out"])
        self.assertEqual(1, document["by_obligation"]["conditional"]["left_out"])


class MandatoryRedGateTest(unittest.TestCase):
    """``ci --fail-on-mandatory-red``: the release question, asked as a gate.

    The flag moves the bar from "no red case" to "no red case Part 5 makes mandatory for the
    charging station". A red conditional case is printed and does not fail the job, and the
    result line says which of the two it is, so a green exit cannot be read as a clean run.
    """

    def run_ci(self, *args: str) -> subprocess.CompletedProcess:
        out = Path(tempfile.mkdtemp())
        return subprocess.run(
            [sys.executable, "-m", "ocppconform", "ci", "--quiet", "--out", str(out), *args],
            cwd=str(ROOT),
            env=dict(os.environ, PYTHONPATH=str(ROOT / "src")),
            capture_output=True,
            text=True,
            timeout=300,
        )

    def test_a_red_conditional_case_does_not_fail_the_gate(self) -> None:
        completed = self.run_ci(
            "--case", "TC_B_01_CS", "--case", "TC_F_01_CS",
            "--fault", "remote_start_after_cable_ignored", "--fail-on-mandatory-red",
        )
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        self.assertIn("green on mandatory cases", completed.stdout)
        self.assertIn("1 conditional case(s) red", completed.stdout)

    def test_the_same_run_fails_without_the_gate(self) -> None:
        completed = self.run_ci(
            "--case", "TC_B_01_CS", "--case", "TC_F_01_CS",
            "--fault", "remote_start_after_cable_ignored",
        )
        self.assertEqual(1, completed.returncode, completed.stdout + completed.stderr)
        self.assertIn("result: red", completed.stdout)

    def test_a_red_mandatory_case_fails_the_gate(self) -> None:
        completed = self.run_ci(
            "--case", "TC_B_01_CS", "--fault", "status_before_boot", "--fail-on-mandatory-red",
        )
        self.assertEqual(1, completed.returncode, completed.stdout + completed.stderr)
        self.assertIn("result: red", completed.stdout)

    def test_a_green_run_passes_the_gate(self) -> None:
        completed = self.run_ci("--case", "TC_B_01_CS", "--case", "TC_F_01_CS", "--fail-on-mandatory-red")
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        self.assertIn("result: green", completed.stdout)


if __name__ == "__main__":
    unittest.main()
