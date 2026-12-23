"""The 1.6 external driver, against a station that really dials in.

The station here is the suite's reference station, but the driver does not know that: it
only has a CSMS with a live socket and, in these tests, no rig. That is enough to pin the
two things that matter most about external mode - what the driver reads from the frames it
saw, and what it refuses to pretend it can do.
"""

from __future__ import annotations

import unittest

from ocppconform.cp16 import ChargePoint16Config, ReferenceChargePoint16
from ocppconform.csms16 import Csms16Config, MockCSMS16
from ocppconform.external import ActionUnavailable, StationInternal
from ocppconform.external16 import ExternalChargePoint16


class External16DriverTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.csms = MockCSMS16(Csms16Config())
        await self.csms.start()
        self.station = ReferenceChargePoint16(ChargePoint16Config())
        await self.station.connect(self.csms.url)
        self.driver = ExternalChargePoint16(ChargePoint16Config(), self.csms)

    async def asyncTearDown(self) -> None:
        await self.station.close()
        await self.csms.stop()

    async def test_a_case_waits_for_the_boot_the_station_sent(self) -> None:
        self.assertIsNone(self.driver.connect_error)
        self.assertIsInstance(self.driver, ExternalChargePoint16)
        self.driver.boot  # the attribute exists, so a case can await it
        # The station boots on its own; the driver reports what arrived.
        boot = await self.station.boot()
        self.assertEqual(boot.get("status"), "Accepted")
        self.assertEqual(len(self.driver.sent("BootNotification")), 1)

    async def test_transactions_and_connector_status_are_read_from_the_frames(self) -> None:
        await self.station.boot()
        await self.station.plug_in(connector_id=1)
        started = await self.station.begin_session(connector_id=1, meter_start=0)
        self.assertIn(int(started.get("transactionId") or 0), self.driver.transactions)
        self.assertEqual(self.driver.connector_status.get(1), "Charging")
        await self.station.stop_transaction(int(started.get("transactionId") or 0), reason="Local")
        self.assertEqual(self.driver.transactions, {})

    async def test_a_physical_action_without_a_rig_is_refused_not_faked(self) -> None:
        with self.assertRaises(ActionUnavailable) as caught:
            await self.driver.begin_session(connector_id=1)
        self.assertIn("action API", str(caught.exception))

    async def test_the_station_s_own_state_is_reported_as_unavailable(self) -> None:
        for name in ("outbox", "security_events", "unlock_events", "socket"):
            with self.assertRaises(StationInternal):
                getattr(self.driver, name)
        self.assertFalse(self.driver.faults.on("any_fault_at_all"))


if __name__ == "__main__":
    unittest.main()
