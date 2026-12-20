"""Block F's Edition 4 assertions are made, and each case passes under Edition 4.

A case whose Edition 4 assertion is not written is skipped by the runner, so a test that
only asserted "pass" would pass over a skip. Each test names the check Edition 4 added,
which is what fails before the assertion is written.
"""

from __future__ import annotations

import asyncio
import unittest


class Edition4RemoteControlTest(unittest.TestCase):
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

    def test_f04_edition4_asserts_the_ended_event_its_validations_require(self) -> None:
        self.assert_passes(
            "TC_F_04_CS",
            4,
            "F04: the EVConnectTimeout event is an Ended event",
            "triggerReason is EVConnectTimeout",
        )

    def test_f19_passes_under_edition4_because_edition4_adds_no_assertion(self) -> None:
        # The classification calls this case BOTH, but Edition 4 declares the added steps out of
        # scope, so there is no Edition 4 check to name. Under Edition 4 the case used to be
        # skipped for that reason.
        self.assert_passes(
            "TC_F_19_CS",
            4,
            # Behaviour, not the label: the case must answer the trigger under Edition 4 as
            # under Edition 3. A test pinned to a check name breaks every time the name is
            # improved, which is how this one broke.
            "F19: the station answers the trigger with a firmware status",
        )
