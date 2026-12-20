"""A station that is power-cycled must still retry a boot the CSMS rejects.

The rig power-cycles a station by closing the socket and dialling again (POST /cold-boot does
close(), connect(), boot()). close() marks the station as closing so its background loops stop,
and connect() did not clear that mark, so a boot answered Rejected after a power cycle scheduled
a retry that returned without sending anything. The station then sat there, registered nowhere,
for the rest of the run - the same silent stop as a loop that ends early, and invisible to any
case that did not wait for the retry.

TC_B_03_CS is that case, and it is why the defect was found: over the wire, after a power cycle,
it reported "no retry within 3s" against a station that should have retried after the interval it
was given.
"""

from __future__ import annotations

import asyncio
import unittest

from ocppconform.cp import ChargePointConfig, ReferenceChargePoint
from ocppconform.csms import MockCSMS
from ocppconform.device_model import now_iso


def _boots(csms: MockCSMS) -> list:
    return [
        frame
        for frame in csms.trace.frames
        if frame.direction == "cp->csms" and frame.kind == "CALL" and frame.action == "BootNotification"
    ]


class BootRetryAfterPowerCycleTest(unittest.TestCase):
    def test_a_station_retries_a_rejected_boot_after_a_power_cycle(self) -> None:
        async def main() -> int:
            csms = MockCSMS()
            await csms.start()
            station = ReferenceChargePoint(ChargePointConfig(identity="CP001"))
            try:
                await station.connect(csms.url_for("CP001"))
                await station.boot("PowerUp")
                # What the rig's POST /cold-boot does: drop the socket and dial again.
                await station.close()
                await station.connect(csms.url_for("CP001"))
                csms.set_default(
                    "BootNotification", {"status": "Rejected", "interval": 1, "currentTime": now_iso()}
                )
                await station.boot("PowerUp")
                after_rejection = len(_boots(csms))
                deadline = asyncio.get_running_loop().time() + 3.0
                while asyncio.get_running_loop().time() < deadline and len(_boots(csms)) <= after_rejection:
                    await asyncio.sleep(0.05)
                return len(_boots(csms)) - after_rejection
            finally:
                await station.close()
                await csms.stop()

        retries = asyncio.run(main())
        self.assertGreaterEqual(
            retries,
            1,
            "the station did not retry its boot after the power cycle: a Rejected answer schedules a "
            "retry, and after close()/connect() the retry task returns without sending",
        )


if __name__ == "__main__":
    unittest.main()
