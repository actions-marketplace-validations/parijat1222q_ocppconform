"""A failed plug retention lock stops its own connector, not the station.

TC_G_20_CS fails the lock and then proves no charge starts. The station kept that
failure as one flag for the whole station, so a case that failed the lock on one
connector left every other connector refusing to charge: a two-connector station
looked broken everywhere after one physical fault, and a later case on the other
connector failed for a reason it did not cause. The failure is per connector now.
"""

from __future__ import annotations

import asyncio
import unittest

from ocppconform.cp import ChargePointConfig, ReferenceChargePoint
from ocppconform.csms import MockCSMS

TOKEN = ChargePointConfig().valid_id_token


class LockFailureScopeTest(unittest.TestCase):
    def test_a_failed_lock_stops_only_its_own_connector(self) -> None:
        async def main():
            csms = MockCSMS()
            await csms.start()
            station = ReferenceChargePoint(ChargePointConfig(identity="CP001"))
            try:
                await station.connect(csms.url)
                await station.boot()
                await station.connector_lock_failure(1, 1)
                # The connector whose lock is fine still takes a session.
                await station.present_token(TOKEN, evse_id=1, connector_id=2)
                await station.plug_in(1, 2)
                await station.start_energy_transfer(1, 2)
                healthy = station.transactions.get((1, 2))
                # The one whose lock failed does not, and says why.
                await station.present_token(TOKEN, evse_id=1, connector_id=1)
                await station.plug_in(1, 1)
                await station.start_energy_transfer(1, 1)
                locked = station.transactions.get((1, 1))
                held = set(station.lock_problem)
                await station.reset_connector(1, 1)
                after_reset = set(station.lock_problem)
                return healthy, locked, held, after_reset
            finally:
                await station.close()
                await csms.stop()

        healthy, locked, held, after_reset = asyncio.run(main())
        self.assertIsNotNone(healthy, "the connector with a working lock has to start a session")
        self.assertIsNone(locked, "a connector whose lock failed must not start a session")
        self.assertEqual({(1, 1)}, held, "only the connector whose lock failed carries the failure")
        self.assertEqual(set(), after_reset, "the connector reset clears the failed lock")


if __name__ == "__main__":
    unittest.main()
