"""A meter loop that comes back late must not look like a station reporting the wrong interval.

The station's periodic and clock-aligned loops used to sleep the interval and stamp
``utc_now()`` when they woke, so their timestamps were the machine's schedule rather than the
intervals the messages report. On a loaded runner one late wake turns a one-second interval
into a two-second gap, and the tick-timestamp checks in the J block (TC_J_09_CS for the
periodic values, TC_J_01/J_02/J_06 for the clock-aligned ones) fail a station that did
nothing wrong. CI showed exactly that once, on one interpreter, on TC_J_09_CS.

The station now stamps the interval each tick belongs to, so the test here is a station whose
loop is deliberately late: the case must still pass, and the gaps it reports must still be
the configured interval.
"""

from __future__ import annotations

import asyncio
import unittest

from ocppconform.cp import ReferenceChargePoint
from ocppconform.runner import SuiteRunner


def run_case(case_id: str, station: type[ReferenceChargePoint], edition: int = 4):
    from ocppconform.cases import all_cases

    case = next(case for case in all_cases() if case.id == case_id)
    runner = SuiteRunner(case_timeout=60, part6_edition=edition)
    runner.cp_class = station
    return asyncio.run(runner.run_case(case))


class LateTickStation(ReferenceChargePoint):
    """A station whose meter loop comes back 1.2 s late on its second tick.

    Not a defect: a machine under load wakes a sleeping task late. The station still reports
    the intervals it covers, which is what the document asks of it and what the case asserts.
    """

    late_by = 1.2

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.ticks = 0

    async def _tick_sleep(self, deadline: float) -> None:
        self.ticks += 1
        if self.ticks == 2:
            await asyncio.sleep(self.late_by)
        await super()._tick_sleep(deadline)


class LateTickTest(unittest.TestCase):
    def test_a_late_periodic_tick_keeps_the_reported_interval(self) -> None:
        result = run_case("TC_J_09_CS", LateTickStation)
        failed = [(check.name, check.detail) for check in result.checks if not check.ok]
        self.assertEqual(
            "pass",
            result.status,
            "a station whose meter loop woke late has still reported the configured interval: "
            f"{failed}",
        )

    def test_the_periodic_stamps_are_the_configured_interval_apart(self) -> None:
        result = run_case("TC_J_09_CS", LateTickStation)
        tick = next(
            (check for check in result.checks if "share a timestamp" in check.name), None
        )
        self.assertIsNotNone(tick, "TC_J_09_CS has to make the tick-timestamp check")
        self.assertTrue(
            tick.ok,
            "the gaps between the periodic stamps have to be the configured interval even "
            f"though the loop woke late: {tick.detail}",
        )
        self.assertIn("gaps=[1.0]", tick.detail.replace(" ", ""), f"detail={tick.detail}")


if __name__ == "__main__":
    unittest.main()
