"""A run that stopped being evidence about the station is not a pass.

Two things make a finished run untrustworthy without making any case fail: the station went
away and did not come back, and a restore step raised so the cases after it started from a
state the suite did not put back. Both used to leave a report saying PASS and an exit status
of 0, which is a false pass over cases that were never measured against a station the suite
controlled. The verdict, the JSON, the three report formats and the exit code all refuse it.
"""

from __future__ import annotations

import unittest

from ocppconform import cli, report
from ocppconform.case import Case, Check
from ocppconform.runner import CaseResult, SuiteResult


def _passing_case() -> Case:
    async def run(ctx) -> None:
        ctx.check("the case ran", True)

    return Case(id="TC_T_01_CS", title="passes", part6="test", purpose="test", run=run)


def _result(station_lost: bool = False, restore_failures: list[str] | None = None) -> SuiteResult:
    """A finished run with one passing case, plus the untrustworthy state under test."""
    case = _passing_case()
    return SuiteResult(
        cases=[CaseResult(case=case, status="pass", duration_s=0.01, checks=[Check("the case ran", True)])],
        started_at="2026-01-01T00:00:00+00:00",
        finished_at="2026-01-01T00:00:01+00:00",
        duration_s=1.0,
        target="test station",
        faults=[],
        case_timeout_s=10.0,
        mode="external",
        station_lost=station_lost,
        restore_failures=list(restore_failures or []),
    )


class TrustAxisTest(unittest.TestCase):
    def test_a_lost_station_is_not_a_pass(self) -> None:
        result = _result(station_lost=True)
        self.assertEqual(result.summary["passed"], 1)
        self.assertEqual(result.verdict, "untrusted")
        self.assertEqual(result.to_dict()["verdict"], "untrusted")
        self.assertTrue(result.untrusted_reasons)

    def test_a_failed_restore_is_not_a_pass(self) -> None:
        result = _result(restore_failures=["Reset: the station never answered"])
        self.assertEqual(result.verdict, "untrusted")
        self.assertEqual(result.to_dict()["verdict"], "untrusted")
        self.assertIn("restore", " ".join(result.untrusted_reasons))

    def test_a_clean_run_is_still_a_pass(self) -> None:
        result = _result()
        self.assertEqual(result.verdict, "pass")
        self.assertEqual(result.untrusted_reasons, [])

    def test_markdown_refuses_to_print_pass_and_says_why(self) -> None:
        result = _result(station_lost=True)
        markdown = report.render_markdown(result)
        self.assertIn("FAIL (untrusted)", markdown)
        self.assertNotIn("Verdict: PASS", markdown)
        self.assertIn("This run is not a pass", markdown)
        self.assertIn("station was lost", markdown)

    def test_html_refuses_to_print_pass_and_says_why(self) -> None:
        result = _result(restore_failures=["Reset: the station never answered"])
        html = report.render_html(result)
        self.assertNotIn("PASS -", html)
        self.assertIn("this run is not a pass", html)

    def test_the_exit_code_is_not_zero(self) -> None:
        for result in (_result(station_lost=True), _result(restore_failures=["boom"])):
            self.assertNotEqual(cli._exit_for(result), 0)
            self.assertEqual(cli._exit_for(result), cli.EXIT_UNTRUSTED)

    def test_fail_on_none_cannot_zero_an_untrusted_run(self) -> None:
        code, reasons = cli._trust_exit(_result(station_lost=True), 0, "none")
        self.assertEqual(code, cli.EXIT_UNTRUSTED)
        self.assertTrue(reasons)

    def test_fail_on_none_still_zeroes_a_clean_run(self) -> None:
        code, reasons = cli._trust_exit(_result(), 1, "none")
        self.assertEqual(code, 0)
        self.assertEqual(reasons, [])

    def test_a_trust_failure_keeps_the_worse_of_the_two_codes(self) -> None:
        code, _ = cli._trust_exit(_result(restore_failures=["boom"]), 1, "all")
        self.assertEqual(code, 1)

    def test_a_run_where_nothing_ran_is_not_green(self) -> None:
        # Every case skipped: no untrusted reason fires, so this used to keep exit 0 and print
        # "result: green" over zero executed cases.
        result = _result()
        result.cases = [type(result.cases[0])(case=result.cases[0].case, status="skip", duration_s=0.0)]
        self.assertEqual(result.verdict, "no-result")
        code, reasons = cli._trust_exit(result, 0, "all")
        self.assertEqual(code, cli.EXIT_NO_RESULT)
        self.assertTrue(reasons)
        code, _ = cli._trust_exit(result, 0, "none")
        self.assertEqual(code, cli.EXIT_NO_RESULT, "fail-on none cannot make a no-result run green")


if __name__ == "__main__":
    unittest.main()
