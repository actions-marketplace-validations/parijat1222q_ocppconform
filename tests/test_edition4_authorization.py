"""Block C's Edition 4 assertions are made, and each case passes under Edition 4.

A case whose Edition 4 assertion is not written is skipped by the runner, so a test that
only asserted "pass" would pass over a skip. Each test names the check Edition 4 added,
which is what fails before the assertion is written.
"""

from __future__ import annotations

import asyncio
import unittest


class Edition4AuthorizationTest(unittest.TestCase):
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

    def test_c47_edition4_ends_each_transaction_with_an_ended_masterpass_event(self) -> None:
        self.assert_passes(
            "TC_C_47_CS",
            4,
            "C47: each transaction's last TransactionEventRequest is an Ended MasterPass stop",
            "C47: each stopped transaction's Ended event carries the master pass idToken once",
        )

    def test_c26_edition4_reports_the_connector_state_on_reconnect(self) -> None:
        self.assert_passes(
            "TC_C_26_CS",
            4,
            "C26: the station reports its running connector Occupied after reconnecting",
            "C26: the AvailabilityState NotifyEvent is a Delta reporting Occupied",
        )

    def test_c57_edition4_refuses_the_remote_start_and_does_not_charge(self) -> None:
        self.assert_passes(
            "TC_C_57_CS",
            4,
            "C57: the remote start with the cached invalid idToken is refused",
            "C57: the remote start sends no AuthorizeRequest",
            "C57: the station does not start charging",
        )

    def test_c15_edition4_keeps_the_transaction_running(self) -> None:
        self.assert_passes(
            "TC_C_15_CS",
            4,
            "C15: no Deauthorized event is sent",
            "C15: no ChargingStateChanged event reports SuspendedEVSE",
            "C15: the transaction is still running",
        )

    def test_c34_edition4_ends_the_transaction_on_the_invalid_token(self) -> None:
        self.assert_passes(
            "TC_C_34_CS",
            4,
            "C34: the invalid token ends the transaction with triggerReason Deauthorized",
        )

    def test_c04_edition4_forbids_an_idtoken_on_the_transaction_event(self) -> None:
        self.assert_passes(
            "TC_C_04_CS",
            4,
            "C04: no TransactionEventRequest after the second token carries an idToken",
            "C04: the station has not sent a TransactionEventRequest with eventType Ended",
        )

    def test_c17_edition4_reports_the_suspension_online_with_charging_state_changed(self) -> None:
        self.assert_passes(
            "TC_C_17_CS",
            4,
            "C17: the suspending event has triggerReason ChargingStateChanged and is not offline",
        )
