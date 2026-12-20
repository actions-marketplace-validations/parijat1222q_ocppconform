"""Block G's Edition 4 assertions are made, and each case passes under Edition 4.

A case whose Edition 4 assertion is not written is skipped by the runner, so a test that
only asserted "pass" would pass over a skip. Each test names the check Edition 4 added,
which is what fails before the assertion is written.
"""

from __future__ import annotations

import asyncio
import unittest


class Edition4AvailabilityTest(unittest.TestCase):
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

    def test_g17_edition4_names_the_evse_in_the_notify_event_component(self) -> None:
        self.assert_passes(
            "TC_G_17_CS",
            4,
            "G17: the AvailabilityState NotifyEvent names the EVSE and connector in its component",
        )

    def test_g11_edition4_reports_unavailable_after_each_state(self) -> None:
        self.assert_passes(
            "TC_G_11_CS",
            4,
            "G11: the connector is reported Unavailable after the transaction is stopped",
            "G11: the connector is reported Unavailable once the transaction has ended",
            "G11: the AvailabilityState NotifyEvent names the EVSE and connector in its component",
        )

    def test_g19_passes_under_edition4_because_edition4_adds_no_assertion(self) -> None:
        # The classification calls this case BOTH, but the editions differ only in where the
        # pre-state is recorded, so there is no Edition 4 check to name.
        self.assert_passes(
            "TC_G_19_CS",
            4,
            "G19: the connectors report Unavailable again after the reboot",
        )

    def test_g14_edition4_checks_the_report_at_each_ending_step(self) -> None:
        self.assert_passes(
            "TC_G_14_CS",
            4,
            "G14: the connector is reported Unavailable after the transaction is stopped",
        )
