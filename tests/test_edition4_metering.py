"""Block J's Edition 4 assertions are made, and each case passes under Edition 4.

A case whose Edition 4 assertion is not written is skipped by the runner, so a test that
only asserted "pass" would pass over a skip. Each test names the check Edition 4 added,
which is what fails before the assertion is written.
"""

from __future__ import annotations

import asyncio
import unittest


class Edition4MeteringTest(unittest.TestCase):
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

    def test_j01_edition4_drops_the_notify_event_and_adds_the_location_rule(self) -> None:
        self.assert_passes(
            "TC_J_01_CS",
            4,
            "J01: no sampledValue carries location EV except when measurand is SoC",
            "a MeterValuesRequest carries context Sample.Clock",
        )

    def test_j06_edition4_adds_the_location_rule(self) -> None:
        self.assert_passes(
            "TC_J_06_CS",
            4,
            "J06: no sampledValue carries location EV except when measurand is SoC",
            "clock-aligned meter values keep arriving",
        )

    def test_j09_edition4_adds_the_location_rule(self) -> None:
        self.assert_passes(
            "TC_J_09_CS",
            4,
            "J09: no sampledValue carries location EV except when measurand is SoC",
            "an Updated event has triggerReason MeterValuePeriodic",
        )

    def test_j02_edition4_adds_the_location_rule(self) -> None:
        self.assert_passes(
            "TC_J_02_CS",
            4,
            "J02: no sampledValue carries location EV except when measurand is SoC",
            "a MeterValuesRequest or a MeterValueClock transaction event carries context Sample.Clock during the transaction",
        )

    def test_j04_edition4_adds_the_location_rule(self) -> None:
        self.assert_passes("TC_J_04_CS", 4, "J04: no sampledValue carries location EV except when measurand is SoC")

    def test_j07_edition4_adds_the_location_rule(self) -> None:
        self.assert_passes("TC_J_07_CS", 4, "J07: no sampledValue carries location EV except when measurand is SoC")

    def test_j10_edition4_adds_the_location_rule(self) -> None:
        self.assert_passes("TC_J_10_CS", 4, "J10: no sampledValue carries location EV except when measurand is SoC")

    def test_j03_edition4_checks_context_everywhere_and_the_timestamp_window(self) -> None:
        self.assert_passes(
            "TC_J_03_CS",
            4,
            "J03: every sampled value has context Sample.Clock",
            "J03: the first meterValue timestamp is at or after the transaction start",
            "J03: the last meterValue timestamp is at or before the transaction end",
        )

    def test_j08_edition4_validates_the_first_request_with_an_evse(self) -> None:
        self.assert_passes(
            "TC_J_08_CS",
            4,
            "J08: the first TransactionEventRequest carrying an evse value carries Transaction.Begin values",
        )

    def test_j11_edition4_adds_the_location_rule(self) -> None:
        self.assert_passes("TC_J_11_CS", 4, "J11: no sampledValue carries location EV except when measurand is SoC")
