"""Block N's Edition 4 assertions are made, and each case passes under Edition 4.

A case whose Edition 4 assertion is not written is skipped by the runner, so a test that
only asserted "pass" would pass over a skip. Each test names the check Edition 4 added,
which is what fails before the assertion is written.
"""

from __future__ import annotations

import asyncio
import unittest


class Edition4DiagnosticsTest(unittest.TestCase):
    def run_case(self, case_id: str, edition: int):
        from ocppconform.cases import all_cases
        from ocppconform.runner import SuiteRunner

        case = next(case for case in all_cases() if case.id == case_id)
        runner = SuiteRunner(case_timeout=60, part6_edition=edition)
        return asyncio.run(runner.run_case(case))

    def assert_passes(self, case_id: str, edition: int, *checks: str):
        result = self.run_case(case_id, edition)
        names = [check.name for check in result.checks]
        for name in checks:
            self.assertIn(name, names, f"{case_id} under Edition {edition}")
        self.assertEqual("pass", result.status, [c.name for c in result.failed_checks])

    def test_n30_edition4_requires_the_report_to_end(self) -> None:
        self.assert_passes(
            "TC_N_30_CS",
            4,
            "N30: the last NotifyCustomerInformationRequest does not set tbc",
        )

    def test_n36_edition4_numbers_the_second_upload(self) -> None:
        self.assert_passes(
            "TC_N_36_CS",
            4,
            "N36: the second upload reports Uploading and Uploaded for its own requestId",
        )

    def test_l13_edition4_relaxes_the_reboot_and_checks_every_connector(self) -> None:
        self.assert_passes(
            "TC_L_13_CS",
            4,
            "L13: the update completes once the transaction has ended",
            "L13: every connector reports Unavailable after the transaction, by StatusNotification or NotifyEvent",
        )
