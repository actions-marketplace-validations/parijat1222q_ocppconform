"""Block E's five start-option cases make Edition 4's reusable-state checks.

A case whose Edition 4 assertion is not written is skipped by the runner, so a test that only
asserted "pass" would pass over a skip. Each test names the check Edition 4 added, which is what
fails before the branch is written.
"""

from __future__ import annotations

import asyncio
import unittest


class Edition4StartOptionsTest(unittest.TestCase):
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

    def test_e01_edition4_runs_on_to_energy_transfer(self) -> None:
        self.assert_passes("TC_E_01_CS", 4, "EnergyTransferStarted: the transaction reports chargingState Charging")

    def test_e09_edition4_runs_on_to_energy_transfer(self) -> None:
        self.assert_passes("TC_E_09_CS", 4, "EnergyTransferStarted: the transaction reports chargingState Charging")

    def test_e10_edition4_enters_ev_connected_and_energy_transfer(self) -> None:
        self.assert_passes(
            "TC_E_10_CS",
            4,
            "EVConnectedPreSession: StatusNotificationRequest reports the connector Occupied",
            "EnergyTransferStarted: the transaction reports chargingState Charging",
        )

    def test_e12_edition4_enters_ev_connected_and_energy_transfer(self) -> None:
        self.assert_passes(
            "TC_E_12_CS",
            4,
            "EVConnectedPreSession: StatusNotificationRequest reports the connector Occupied",
            "EnergyTransferStarted: the transaction reports chargingState Charging",
        )

    def test_e13_edition4_enters_ev_connected_and_energy_transfer(self) -> None:
        self.assert_passes(
            "TC_E_13_CS",
            4,
            "EVConnectedPreSession: StatusNotificationRequest reports the connector Occupied",
            "EnergyTransferStarted: the transaction reports chargingState Charging",
        )

    def test_e14_edition4_accepts_an_omitted_stopped_reason(self) -> None:
        self.assert_passes(
            "TC_E_14_CS",
            4,
            "E14: stoppedReason is Local, EVDisconnected or omitted",
        )

    def test_e52_edition4_does_not_start_charging(self) -> None:
        self.assert_passes(
            "TC_E_52_CS",
            4,
            "E52: no transaction is started",
            "E52: the station does not start charging",
        )

    def test_e31_edition4_runs_the_remote_scenario(self) -> None:
        self.assert_passes(
            "TC_E_31_CS",
            4,
            "E31: the station is offline before the EV suspends the transfer",
            "E31: the flushed events run from EnergyTransferSuspended",
            "E31: the flushed events end with the transaction ended",
            "E31: the connector reports Available again once the parking bay is free",
        )
