"""A station that reports no connector status must fail a G case, not crash it.

The availability cases read the last StatusNotification the station sent. When the station
sends none, indexing that list raised IndexError, and the runner reports an exception as an
error: a station that reports nothing at all arrived looking like a problem with the harness
and was triaged as one. Each site now reads the last status through one guard, so the case
fails on its own check and the report says what the station did not do.
"""

from __future__ import annotations

import unittest

from ocppconform.cp import ReferenceChargePoint

try:  # `discover -s tests` puts tests/ on sys.path; `-m unittest tests.x` does not
    from case_false_pass_support import run_with
except ImportError:
    from tests.case_false_pass_support import run_with


class SilentStatusStation(ReferenceChargePoint):
    """Sends no StatusNotificationRequest at all.

    Not a station anyone ships: it is the empty list the availability cases used to index.
    """

    async def status_notification(self, evse_id, connector_id, status, *, notify=True, force_notify=False):
        return {}


class SilentStatusTest(unittest.TestCase):
    def test_a_station_that_reports_no_status_fails_the_check(self) -> None:
        for case_id, check_name in (
            ("TC_G_01_CS", "StatusNotificationRequest reports Occupied"),
            ("TC_G_02_CS", "StatusNotificationRequest reports Available"),
            ("TC_G_10_CS", "the connectors stay Unavailable"),
            ("TC_G_13_CS", "the connectors stay Unavailable"),
            ("TC_G_16_CS", "the connector stays Unavailable"),
        ):
            with self.subTest(case=case_id):
                result = run_with([case_id], SilentStatusStation)
                case = result.cases[0]
                self.assertEqual(
                    "fail",
                    case.status,
                    f"{case_id} has to fail a station that reports no status rather than error: "
                    f"status={case.status} error={case.error!r}",
                )
                failed = [check.name for check in case.checks if not check.ok]
                self.assertIn(
                    check_name,
                    failed,
                    f"{case_id} has to fail on the status it did not get: {failed}",
                )


if __name__ == "__main__":
    unittest.main()


class EchoesAvailableBeforeUnavailable(ReferenceChargePoint):
    """Reports Available for a connector, then Unavailable, when the EVSE is made inoperative.

    That is a station doing what the requirement asks: the connector ends Unavailable. The
    availability cases used to assert over every notification in the window, so this station
    failed them for the order it chose. G_03 and G_05 read the final status per connector now.
    """

    async def change_availability(self, operational_status, evse_id=None, connector_id=None, **kwargs):
        answer = await super().change_availability(
            operational_status, evse_id, connector_id, **kwargs
        )
        if str(operational_status).lower() == "inoperative":
            for connector in (1, 2):
                await self.status_notification(1, connector, "Available", force_notify=True)
                await self.status_notification(1, connector, "Unavailable", force_notify=True)
        return answer


class OrderOfNotificationsTest(unittest.TestCase):
    def test_a_connector_that_passes_through_available_still_ends_unavailable(self) -> None:
        for case_id, check_name in (
            ("TC_G_03_CS", "every connector of that EVSE ends Unavailable"),
            ("TC_G_05_CS", "every connector ends Unavailable"),
        ):
            with self.subTest(case=case_id):
                result = run_with([case_id], EchoesAvailableBeforeUnavailable)
                case = result.cases[0]
                self.assertEqual(case.status, "pass", case.error)
                self.assertIn(check_name, [c.name for c in case.checks if c.ok])
