"""The run header, the automatic concurrency default, and what a declaration records."""

from __future__ import annotations

import html
import json
import os
import types
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from ocppconform import config, report

ROOT = Path(__file__).resolve().parents[1]


def run_ci(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    return subprocess.run(
        [sys.executable, "-m", "ocppconform", "ci", "--quiet", *args],
        cwd=str(cwd or ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
    )


class HeaderTest(unittest.TestCase):
    def test_header_reports_defaults_when_no_file_exists(self) -> None:
        empty = Path(tempfile.mkdtemp())
        cfg = config.load(config.discover(empty))
        line = config.header(cfg)
        self.assertIn("defaults only", line)
        self.assertIn("station CP001", line)
        self.assertIn("concurrency", line)

    def test_header_reports_the_path_when_a_file_exists(self) -> None:
        directory = Path(tempfile.mkdtemp())
        path = directory / "ocppconform.toml"
        path.write_text('[station]\nidentity = "CP55"\n\n[run]\nconcurrency = 3\n', encoding="utf-8")
        cfg = config.load(config.discover(directory))
        line = config.header(cfg)
        self.assertIn(str(path), line)
        self.assertIn("station CP55", line)
        self.assertIn("concurrency 3", line)

    def test_auto_concurrency_is_the_cpu_count_capped(self) -> None:
        # The rule, not the value: this must hold on a 1-core box and a 64-core one.
        expected = max(1, min(os.cpu_count() or 1, config.AUTO_CONCURRENCY_CAP))
        cfg = config.load(None)
        self.assertEqual(cfg.get("run", "concurrency"), expected)
        self.assertLessEqual(expected, config.AUTO_CONCURRENCY_CAP)
        self.assertGreaterEqual(expected, 1)

    def test_explicit_concurrency_still_wins(self) -> None:
        cfg = config.load(None, overrides={"run.concurrency": 5})
        self.assertEqual(cfg.get("run", "concurrency"), 5)

    def test_run_prints_the_header(self) -> None:
        out = Path(tempfile.mkdtemp())
        completed = run_ci("--case", "TC_A_01_CS", "--out", str(out))
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("configuration:", completed.stdout)


class DeclarationReportTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.out = self.dir / "reports"
        self.pics = self.dir / "pics.toml"
        # Core only, meter values off. TC_J_06 is conditional in Core and needs meter_values,
        # so the flag is what leaves it out. TC_J_01 is mandatory in Core and no declaration
        # may leave it out, which is the rule this file's cases sit either side of.
        self.pics.write_text("[features]\ncore = true\nmeter_values = false\n", encoding="utf-8")

    def test_declaration_and_not_run_are_recorded(self) -> None:
        completed = run_ci(
            "--case", "TC_J_06_CS", "--case", "TC_A_01_CS",
            "--pics", str(self.pics), "--out", str(self.out),
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        report = json.loads((self.out / "suite.json").read_text())
        self.assertIsNotNone(report["declaration"])
        self.assertEqual(report["declaration"]["path"], str(self.pics))
        self.assertEqual(len(report["declaration"]["sha256"]), 64)
        self.assertFalse(report["declaration"]["capabilities"]["meter_values"])
        self.assertTrue(report["declaration"]["capabilities"]["core"])
        self.assertEqual([row["id"] for row in report["not_run"]], ["TC_J_06_CS"])
        self.assertEqual(report["not_run"][0]["needs"], "meter_values")
        self.assertEqual(report["not_run"][0]["outcome"], "report")
        self.assertEqual([case["id"] for case in report["cases"]], ["TC_A_01_CS"])

        junit = ET.parse(self.out / "junit.xml").getroot()
        suites = {suite.get("name"): suite for suite in junit.findall("testsuite")}
        self.assertIn("not_run", suites)
        skipped = suites["not_run"].findall("testcase")
        self.assertEqual([case.get("name") for case in skipped], ["TC_J_06_CS"])
        self.assertEqual(skipped[0].find("skipped").get("message"), "needs meter_values")
        # The total counts the case that was left out, so the gap is visible.
        self.assertEqual(junit.get("tests"), "2")
        self.assertEqual(junit.get("skipped"), "1")
        self.assertIn("left out by the declaration", completed.stdout)

    def test_compare_reports_a_case_that_became_testable(self) -> None:
        first = self.dir / "first"
        second = self.dir / "second"
        run_ci("--case", "TC_J_06_CS", "--pics", str(self.pics), "--out", str(first))
        run_ci("--case", "TC_J_06_CS", "--out", str(second))
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
        completed = subprocess.run(
            [sys.executable, "-m", "ocppconform", "compare",
             str(first / "suite.json"), str(second / "suite.json")],
            cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=120,
        )
        self.assertIn("newly testable: 1", completed.stdout)
        self.assertIn("TC_J_06_CS", completed.stdout)


if __name__ == "__main__":
    unittest.main()


class ReportHeaderTest(unittest.TestCase):
    """A report read weeks later has to say how long a case was allowed to take."""

    def test_the_markdown_header_names_the_timeout_and_the_concurrency(self) -> None:
        out = Path(tempfile.mkdtemp())
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
        done = subprocess.run(
            [sys.executable, "-m", "ocppconform", "run", "--case", "TC_A_01_CS",
             "--concurrency", "1", "--case-timeout", "45", "--format", "md",
             "--out", str(out), "--quiet"],
            cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=300,
        )
        self.assertEqual(0, done.returncode, done.stderr)
        text = (out / "suite.md").read_text(encoding="utf-8")
        self.assertIn("- Case timeout: 45s per case", text)
        self.assertIn("concurrency 1", text)

    def test_the_json_records_the_same_numbers(self) -> None:
        out = Path(tempfile.mkdtemp())
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
        done = subprocess.run(
            [sys.executable, "-m", "ocppconform", "run", "--case", "TC_A_01_CS",
             "--concurrency", "1", "--case-timeout", "45", "--format", "json",
             "--out", str(out), "--quiet"],
            cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=300,
        )
        self.assertEqual(0, done.returncode, done.stderr)
        run = json.loads((out / "suite.json").read_text(encoding="utf-8"))["run"]
        self.assertEqual(run["case_timeout_s"], 45)
        self.assertEqual(run["concurrency"], 1)


class RunCaseAccountTest(unittest.TestCase):
    """The coverage block and the run count must not contradict each other."""

    def _result(self, executed: int, edition: int = 3):
        from ocppconform import coverage, report
        from ocppconform.cases import all_cases

        coverage_block = coverage.build(all_cases(), edition)
        return report, types.SimpleNamespace(
            cases=[types.SimpleNamespace(duration_s=0.0, case=types.SimpleNamespace(id=f"C{n}")) for n in range(executed)],
            coverage=coverage_block,
        )

    def test_a_full_edition_3_run_names_its_list_and_what_it_leaves_out(self) -> None:
        report, result = self._result(230)
        account = report.run_case_account(result)
        self.assertIsNotNone(account)
        self.assertIn("executed all 230 charge-point cases of the 2023-06-30 list", account)
        self.assertIn("193 of the 194 cases Edition 4 added", account)

    def test_a_scoped_edition_3_run_says_only_what_it_ran(self) -> None:
        report, result = self._result(2)
        account = report.run_case_account(result)
        self.assertIsNotNone(account)
        self.assertIn("executed 2 of the 230 charge-point cases", account)
        self.assertNotIn("executed all", account)

    def test_a_full_edition_4_run_names_the_case_it_does_not_carry(self) -> None:
        report, result = self._result(422, edition=4)
        account = report.run_case_account(result)
        self.assertIsNotNone(account)
        self.assertIn("executed all 422 cases the suite carries of the 423", account)
        self.assertIn("TC_N_63_CS", account)

    def test_a_scoped_edition_4_run_says_only_what_it_ran(self) -> None:
        report, result = self._result(2, edition=4)
        account = report.run_case_account(result)
        self.assertIsNotNone(account)
        self.assertIn("executed 2 of the 422 cases", account)
        self.assertNotIn("executed all", account)

    def test_a_report_without_an_edition_says_nothing_about_one(self) -> None:
        from ocppconform import coverage, report

        coverage_block = coverage.build([], 3)
        coverage_block.pop("part6_edition", None)
        result = types.SimpleNamespace(cases=[], coverage=coverage_block)
        self.assertIsNone(report.run_case_account(result))


class Part6EditionTest(unittest.TestCase):
    """The Part 6 edition is an axis: it picks the document's case list and says so."""

    def test_the_two_lists_differ_by_what_each_edition_retired_and_added(self) -> None:
        from ocppconform.cli import _cases_for

        three = {case.id for case in _cases_for("2.0.1", None, 3)}
        four = {case.id for case in _cases_for("2.0.1", None, 4)}
        self.assertEqual(230, len(three))
        self.assertEqual(422, len(four))
        self.assertIn("TC_B_08_CS", three)  # the 2023 list has it at table 25
        self.assertNotIn("TC_B_08_CS", four)  # Edition 4 puts a CSMS-side case there
        self.assertIn("TC_A_12_CS", four)  # Edition 4 added it to 2.0.1
        self.assertNotIn("TC_A_12_CS", three)

    def test_the_default_edition_is_3(self) -> None:
        out = Path(tempfile.mkdtemp())
        completed = run_ci("--case", "TC_A_01_CS", "--out", str(out))
        self.assertEqual(completed.returncode, 0, completed.stderr)
        document = json.loads((out / "suite.json").read_text(encoding="utf-8"))
        self.assertEqual(3, document["suite"]["part6_edition"])
        self.assertEqual(3, document["coverage"]["part6_edition"])
        self.assertIn("FINAL, 2023-06-30", document["suite"]["part6_document"])

    def test_a_run_records_the_edition_it_tested_against(self) -> None:
        out = Path(tempfile.mkdtemp())
        completed = run_ci("--case", "TC_B_02_CS", "--part6-edition", "4", "--out", str(out))
        self.assertEqual(completed.returncode, 0, completed.stderr)
        document = json.loads((out / "suite.json").read_text(encoding="utf-8"))
        self.assertEqual(4, document["suite"]["part6_edition"])
        self.assertIn("Edition 4, 2025-12-03", document["suite"]["part6_document"])
        # The coverage block describes the same document the header names.
        self.assertEqual(document["suite"]["part6_document"], document["coverage"]["document"])
        self.assertEqual(4, document["coverage"]["part6_edition"])

    def test_a_case_outside_the_target_edition_is_refused_by_name(self) -> None:
        completed = run_ci("--case", "TC_A_12_CS", "--out", str(Path(tempfile.mkdtemp())))
        self.assertEqual(completed.returncode, 2, completed.stdout)
        self.assertIn("--part6-edition 4", completed.stderr)

    def test_the_case_the_editions_word_differently_branches_on_the_edition(self) -> None:
        """TC_E_22_CS keeps the branch, and its Edition 4 side is the stricter assertion.

        The behavioural version of this test ran the case under both editions and required a
        pass under 3 and a fail under 4. That was true while the reference station suspended
        with an Updated event; the station now ends the transaction on suspend, so the case
        meets Edition 4 and passes under both, and no run can tell the editions apart on this
        case any more. A test that reads the station would therefore have to be deleted, and
        deleting it would leave the branch unguarded, which is the regression that matters: a
        case that stops branching silently claims Edition 4 coverage with Edition 3 text.

        So this reads the branch instead. Edition 4 requires an Ended event with chargingState
        EVConnected and stoppedReason StoppedByEV; Edition 3 also accepts an Updated event
        with chargingState SuspendedEV. The three Edition 4 markers must be in the Edition 4
        branch, and the two that are Edition 4's alone must be absent from the Edition 3 one.
        """
        import inspect

        from ocppconform.cases.e_transactions import tc_e_22_cs

        source = inspect.getsource(tc_e_22_cs)
        self.assertIn("ctx.part6_edition >= 4", source, "TC_E_22_CS no longer branches on the edition")
        _before, _marker, rest = source.partition("ctx.part6_edition >= 4")
        self.assertIn("return", rest, "the Edition 4 branch no longer returns before the Edition 3 check")
        edition4, _return, edition3 = rest.partition("return")
        for marker in ("Ended", "EVConnected", "StoppedByEV"):
            with self.subTest(marker=marker, branch="Edition 4"):
                self.assertIn(marker, edition4, f"{marker} is not asserted in the Edition 4 branch")
        for marker in ("Ended", "EVConnected"):
            with self.subTest(marker=marker, branch="Edition 3"):
                self.assertNotIn(
                    marker, edition3, f"{marker} belongs to the Edition 4 branch, not the Edition 3 one"
                )
        self.assertIn("SuspendedEV", edition3, "the Edition 3 branch no longer accepts Updated/SuspendedEV")


class ProfileBlockTest(unittest.TestCase):
    """The certification-profile block in a report quotes the right Part 5 matrix.

    The 2.0.1 block was wrong once. The 2.1 block has to come from the 2.1 matrix
    (Core 107 mandatory, ISO 15118 46, DER Control 6) and not from the 2.0.1 one
    (Core 103, ISO 15118 54), and a 1.6 run has no Part 5 profiles at all, so it
    must not print a block that implies it has.
    """

    def test_the_2_1_block_quotes_the_2_1_matrix(self) -> None:
        from ocppconform import profiles

        M = profiles.MANDATORY
        rows = profiles.matrix("2.1")["rows"]
        mandatory: dict[str, int] = {}
        for row in rows:
            if (row.get("cs") or "").strip() == M:
                name = row.get("profile") or row.get("name") or ""
                mandatory[name] = mandatory.get(name, 0) + 1
        report = {
            "mandatory_distinct": sum(mandatory.values()),
            "mandatory_implemented": sum(mandatory.values()),
            "mandatory_passed": 0,
            "profiles": [
                {"profile": name, "mandatory": count, "mandatory_implemented": count,
                 "mandatory_passed": 0, "conditional": 0, "conditional_implemented": 0,
                 "conditional_passed": 0}
                for name, count in mandatory.items()
            ],
        }
        text = profiles.render_markdown(report)
        for name, count in mandatory.items():
            with self.subTest(profile=name):
                line = next(row for row in text.splitlines() if row.startswith(f"| {name} |"))
                self.assertTrue(line.startswith(f"| {name} | {count} |"), line)

    def test_the_1_6_report_has_no_profile_block(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            completed = subprocess.run(
                [sys.executable, "-m", "ocppconform", "run", "--protocol", "1.6",
                 "--case", "TC_001_CS", "--out", tmp, "--format", "md", "--quiet"],
                cwd=str(ROOT),
                env=dict(os.environ, PYTHONPATH=str(ROOT / "src")),
                capture_output=True,
                text=True,
                timeout=300,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            markdown = (Path(tmp) / "suite.md").read_text(encoding="utf-8")
        self.assertNotIn("Certification profiles", markdown)


class NotesInReportTest(unittest.TestCase):
    """A case's note reaches the reader of the report, in every format.

    The note is where a case records a deliberate difference from the document: a
    shortened window, a configuration the document assumes, a contradiction between
    the document and the message schema. The field was documented as "notes shown in
    the report" and no renderer printed it, so the JSON report was the only place it
    existed.
    """

    def test_the_note_appears_in_the_markdown_and_html_reports(self) -> None:
        import tempfile

        from ocppconform.cases import all_cases

        case = next(case for case in all_cases() if case.id == "TC_A_12_CS")
        self.assertTrue(case.notes)
        with tempfile.TemporaryDirectory() as tmp:
            completed = subprocess.run(
                [sys.executable, "-m", "ocppconform", "run", "--case", "TC_A_12_CS",
                 "--part6-edition", "4", "--out", tmp, "--format", "md,html", "--quiet"],
                cwd=str(ROOT),
                env=dict(os.environ, PYTHONPATH=str(ROOT / "src")),
                capture_output=True,
                text=True,
                timeout=300,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            markdown = (Path(tmp) / "suite.md").read_text(encoding="utf-8")
            page = (Path(tmp) / "suite.html").read_text(encoding="utf-8")
        self.assertIn("**Note:**", markdown)
        self.assertIn(case.notes.split(".")[0], markdown)
        self.assertIn('class="note"', page)
        # The HTML escapes the apostrophe in "document's", so compare the unescaped text.
        self.assertIn(case.notes.split(".")[0], html.unescape(page))


class FailuresTest(unittest.TestCase):
    """A red report has to say what it found and where to look, not just that it failed."""

    def test_a_failed_check_carries_what_it_found_and_the_last_message(self) -> None:
        from ocppconform.case import Check
        from ocppconform.cases import all_cases
        from ocppconform.runner import CaseResult
        from ocppconform.trace import FrameRecord

        case = {c.id: c for c in all_cases()}["TC_A_01_CS"]
        frame = FrameRecord(
            index=0, t=0.0, at="", direction="cp->csms", kind="CALL",
            action="BootNotification", unique_id="1", payload={},
        )
        result = CaseResult(
            case=case,
            status="fail",
            duration_s=0.1,
            checks=[Check(name="a check", ok=False, detail="expected 'x', got 'y'")],
            frames=[frame],
        )
        rows = result.failures()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["check"], "a check")
        self.assertEqual(rows[0]["detail"], "expected 'x', got 'y'")
        self.assertEqual(rows[0]["last_charge_point_message"], "BootNotification")
        self.assertIn("TC_A_01_CS", rows[0]["part6"])

    def test_a_passing_case_has_no_failure_rows(self) -> None:
        from ocppconform.case import Check
        from ocppconform.cases import all_cases
        from ocppconform.runner import CaseResult

        case = {c.id: c for c in all_cases()}["TC_A_01_CS"]
        result = CaseResult(case=case, status="pass", duration_s=0.1, checks=[Check(name="a check", ok=True)])
        self.assertEqual(result.failures(), [])


class SlowestCasesTest(unittest.TestCase):
    """A station that stalls on one message should be visible without reading 400 rows."""

    @staticmethod
    def _case(case_id: str, seconds: float) -> types.SimpleNamespace:
        return types.SimpleNamespace(duration_s=seconds, case=types.SimpleNamespace(id=case_id))

    def test_the_cases_that_held_the_time_come_first(self) -> None:
        result = types.SimpleNamespace(
            cases=[self._case("A", 0.0), self._case("B", 1.0), self._case("C", 3.0), self._case("D", 0.5)]
        )
        rows = report.slowest_cases(result, limit=2)
        self.assertEqual([row[0].case.id for row in rows], ["C", "B"])
        self.assertAlmostEqual(rows[0][2], 3.0 / 4.5)

    def test_an_untimed_case_is_not_a_slow_case(self) -> None:
        result = types.SimpleNamespace(cases=[self._case("A", 0.0), self._case("B", 0.0)])
        self.assertEqual(report.slowest_cases(result), [])

    def test_a_single_timed_case_is_not_ranked(self) -> None:
        result = types.SimpleNamespace(cases=[self._case("A", 2.0), self._case("B", 0.0)])
        self.assertEqual(report.slowest_cases(result), [])


class FooterTest(unittest.TestCase):
    """What the report's footer claims was tested.

    An external run's report told the reader the charge point under test was the suite's
    own reference simulator, which is the opposite of what happened: somebody's station
    was tested, and the footer has to say so.
    """

    def _footer(self, mode: str, target: str = "station at ws://10.0.0.5/CP1") -> str:
        import types

        from ocppconform import report

        return report._footer(types.SimpleNamespace(mode=mode, target=target))

    def test_an_external_run_names_the_station_and_not_the_simulator(self) -> None:
        footer = self._footer("external")
        self.assertIn("connected to this run", footer)
        self.assertIn("ws://10.0.0.5/CP1", footer)
        self.assertNotIn("reference simulator, not a certified product", footer)
        self.assertIn("not that it is certified", footer)

    def test_a_simulated_run_still_says_it_tested_the_reference_simulator(self) -> None:
        footer = self._footer("simulated")
        self.assertIn("reference simulator", footer)
        self.assertNotIn("connected to this run", footer)

    def test_the_station_is_escaped(self) -> None:
        footer = self._footer("external", target='<script>alert("x")</script>')
        self.assertNotIn("<script>", footer)
