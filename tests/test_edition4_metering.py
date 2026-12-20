"""Block J's Edition 4 assertions are made, and each case passes under Edition 4.

A case whose Edition 4 assertion is not written is skipped by the runner, so a test that
only asserted "pass" would pass over a skip. Each test names the check Edition 4 added,
which is what fails before the assertion is written.
"""

from __future__ import annotations

import asyncio
import unittest

from ocppconform.trace import utc_now
from ocppconform.cp import ReferenceChargePoint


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


def run_with_station(case_id: str, station, edition: int):
    """Run one case against a station that answers differently from the reference one."""
    import asyncio

    from ocppconform.cases import find
    from ocppconform.runner import SuiteRunner

    class Runner(SuiteRunner):
        cp_class = station

    return asyncio.run(Runner(case_timeout=60, part6_edition=edition).run(find([case_id])))


class ClockValueSecondStation(ReferenceChargePoint):
    """Sends the clock-aligned reading second, behind a periodic one.

    Both editions validate "sampledValue[0].context must be Sample.Clock" for the clock-aligned
    cases. A case that accepted Sample.Clock anywhere in the message passed this station.
    """

    async def _send(self, action: str, payload: dict) -> dict:
        if action == "MeterValues":
            for meter in payload.get("meterValue") or []:
                meter["sampledValue"] = [
                    {"value": 0.0, "context": "Sample.Periodic", "measurand": "Energy.Active.Import.Register"}
                ] + list(meter.get("sampledValue") or [])
        return await super()._send(action, payload)


class ClockAlignedIndexTest(unittest.TestCase):
    def test_j01_fails_a_station_whose_first_sampled_value_is_not_the_clock_one(self) -> None:
        result = run_with_station("TC_J_01_CS", ClockValueSecondStation, 3)
        case = result.cases[0]
        self.assertEqual(
            "fail",
            case.status,
            "sampledValue[0].context is Sample.Periodic here, which is what the document forbids; "
            f"the case accepted the clock value anywhere in the message: {[(x.name, x.detail[:160]) for x in case.checks if x.ok]}",
        )


class ReportsAnotherMeasurandStation(ReferenceChargePoint):
    """Reports a measurand the case did not configure.

    Every J case carries the tool validation "sampledValue must contain <An element per configured
    measurand at the ... Measurands>". A station that reports a different measurand has not met it,
    and before the check existed the cases passed it.
    """

    async def _send(self, action: str, payload: dict) -> dict:
        if action == "MeterValues":
            for meter in payload.get("meterValue") or []:
                for value in meter.get("sampledValue") or []:
                    value["measurand"] = "Current.Import"
        return await super()._send(action, payload)


class ConfiguredMeasurandTest(unittest.TestCase):
    def test_j01_fails_a_station_that_reports_another_measurand(self) -> None:
        result = run_with_station("TC_J_01_CS", ReportsAnotherMeasurandStation, 3)
        case = result.cases[0]
        self.assertEqual(
            "fail",
            case.status,
            "the case configures Energy.Active.Import.Register and the station reports Current.Import, "
            f"so no sampled value carries the configured measurand: {[(x.name, x.detail[:160]) for x in case.checks if x.ok]}",
        )


class SplitsTheTickStation(ReferenceChargePoint):
    """Stamps each message of one interval a fraction of a second apart.

    Part 6's clock-aligned post-scenario requires that the messages carrying one interval's data
    "must all be the same" timestamp, because otherwise the CSMS reads two messages for one
    interval as two intervals.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._tick = 0

    async def _send(self, action: str, payload: dict) -> dict:
        if action == "MeterValues":
            for meter in payload.get("meterValue") or []:
                self._tick += 1
                meter["timestamp"] = _shift(utc_now(), self._tick * 0.2)
        return await super()._send(action, payload)


def _shift(stamp: str, seconds: float) -> str:
    from datetime import datetime, timedelta, timezone

    parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    return (parsed + timedelta(seconds=seconds)).astimezone(timezone.utc).isoformat()


class TickTimestampTest(unittest.TestCase):
    def test_j01_fails_a_station_that_splits_one_interval_across_timestamps(self) -> None:
        result = run_with_station("TC_J_01_CS", SplitsTheTickStation, 3)
        case = result.cases[0]
        self.assertEqual(
            "fail",
            case.status,
            "two messages for one interval are stamped apart, which the document forbids; before "
            f"the check existed the case passed it: {[(x.name, x.detail[:160]) for x in case.checks if x.ok]}",
        )

    def test_j02_and_j06_and_j09_assert_the_tick_timestamps(self) -> None:
        import asyncio

        from ocppconform.cases import find
        from ocppconform.runner import SuiteRunner

        for case_id, name in (
            ("TC_J_02_CS", "J02: the messages of one interval share a timestamp and the intervals are AlignedDataCtrlr.Interval"),
            ("TC_J_06_CS", "J06: the messages of one interval share a timestamp and the intervals are AlignedDataCtrlr.Interval"),
            ("TC_J_09_CS", "J09: the messages of one interval share a timestamp and the intervals are SampledDataCtrlr.TxUpdatedInterval"),
        ):
            with self.subTest(case=case_id):
                case = next(case for case in find([case_id]))
                result = asyncio.run(SuiteRunner(case_timeout=60, part6_edition=3).run_case(case))
                self.assertIn(name, [check.name for check in result.checks])
                self.assertEqual("pass", result.status, [c.name for c in result.failed_checks])
