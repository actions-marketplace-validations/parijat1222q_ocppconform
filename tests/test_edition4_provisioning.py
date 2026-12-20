"""Block B's Edition 4 assertions are made, and each case passes under Edition 4.

A case whose Edition 4 assertion is not written is skipped by the runner, so a test that
only asserted "pass" would pass over a skip. Each test names the check Edition 4 added,
which is what fails before the assertion is written.
"""

from __future__ import annotations

import asyncio
import unittest


class Edition4ProvisioningTest(unittest.TestCase):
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

    def test_b21_edition4_splits_step_nine_by_connector(self) -> None:
        self.assert_passes(
            "TC_B_21_CS",
            4,
            "B21: the connector that held the transaction reports Occupied",
            "B21: other connectors of the same EVSE report Available or Unavailable",
        )

    def test_b22_edition4_lets_other_connectors_be_unavailable(self) -> None:
        self.assert_passes(
            "TC_B_22_CS",
            4,
            "B22: other connectors of the same EVSE report Available or Unavailable",
            "B22: the AvailabilityState NotifyEvent covers the connector and the others",
        )

    def test_b41_edition4_splits_step_thirteen_by_connector(self) -> None:
        self.assert_passes(
            "TC_B_41_CS",
            4,
            "B41: each connector that held a transaction reports Occupied",
            "B41: the station reports the state of every connector it has",
        )

    def test_b51_edition4_loosens_the_other_connector_and_names_the_evse(self) -> None:
        self.assert_passes(
            "TC_B_51_CS",
            4,
            "B51: the other connector of the same EVSE reports Available or Unavailable",
            "B51: the AvailabilityState NotifyEvent names the EVSE and connector",
        )

    def test_b52_edition4_names_the_evse_in_the_notify_event(self) -> None:
        self.assert_passes(
            "TC_B_52_CS",
            4,
            "B52: the AvailabilityState NotifyEvent names the EVSE and connector",
        )

    def test_b57_edition4_waits_twice_the_step_two_time(self) -> None:
        self.assert_passes(
            "TC_B_57_CS",
            4,
            "B57: the next reconnection waits at least twice the step-2 time",
            "B57: NetworkProfileConnectionAttempts is 3",
        )

    def test_b53_edition4_applies_the_variable_rule_set(self) -> None:
        self.assert_passes(
            "TC_B_53_CS", 4, "B53: every reported component/variable follows Edition 4's rule set"
        )
