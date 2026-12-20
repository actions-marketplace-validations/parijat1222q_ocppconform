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

from case_false_pass_support import run_with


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
