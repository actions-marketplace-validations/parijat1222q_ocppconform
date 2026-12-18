"""Security profile 1: the mock CSMS authenticates the WebSocket upgrade.

Without this the 2.0.1 mock accepted any station: a station that sent no credentials,
or the wrong ones, still got a session, so a case that checks the credentials could
only look at the header it received, never at what the CSMS does with it.
"""

from __future__ import annotations

import asyncio
import unittest

from ocppconform.cp import ChargePointConfig, ReferenceChargePoint
from ocppconform.csms import CsmsConfig, MockCSMS
from ocppconform.faults import Faults, FaultSpec

PASSWORD = "ocppconform-Test-2026"

WRONG_USERNAME = FaultSpec(
    name="basic_auth_wrong_username",
    description="Connects with an HTTP Basic username that is not the charging station identity in the URL.",
    expected_case="TC_A_01_CS",
    expected_check="Authorization username equals the identity in the URL",
)


class BasicAuthTest(unittest.TestCase):
    def test_the_stations_own_credentials_are_accepted(self) -> None:
        async def main() -> tuple[bool, int]:
            csms = MockCSMS(CsmsConfig(require_basic_auth=True, basic_auth_password=PASSWORD))
            await csms.start()
            cp = ReferenceChargePoint(ChargePointConfig(identity="CP001", basic_auth_password=PASSWORD))
            try:
                await cp.connect(f"{csms.url}/CP001")
                await cp.boot()
                return csms.session is not None, len(csms.auth_failures)
            finally:
                await cp.close()
                await csms.stop()

        session, failures = asyncio.run(main())
        self.assertTrue(session, "the station was refused although it sent the configured credentials")
        self.assertEqual(failures, 0)

    def test_a_wrong_username_is_refused(self) -> None:
        async def main() -> tuple[bool, int, int]:
            csms = MockCSMS(CsmsConfig(require_basic_auth=True, basic_auth_password=PASSWORD))
            await csms.start()
            faults = Faults(names=frozenset({"basic_auth_wrong_username"}))
            cp = ReferenceChargePoint(ChargePointConfig(identity="CP001", basic_auth_password=PASSWORD), faults=faults)
            try:
                try:
                    await cp.connect(f"{csms.url}/CP001")
                except Exception:  # noqa: BLE001 - the refusal is the point
                    pass
                await asyncio.sleep(0.3)
                return csms.session is not None, len(csms.auth_failures), csms.connection_count
            finally:
                await cp.close()
                await csms.stop()

        session, failures, connections = asyncio.run(main())
        self.assertFalse(session, "the CSMS kept a session for a station that authenticated as somebody else")
        self.assertEqual(failures, 1, "the refusal was not recorded")
        self.assertEqual(connections, 0)

    def test_an_unauthenticated_station_is_refused_when_the_profile_needs_it(self) -> None:
        async def main() -> tuple[bool, int]:
            csms = MockCSMS(CsmsConfig(require_basic_auth=True, basic_auth_password=PASSWORD))
            await csms.start()
            # Security profile 0 sends no Authorization header at all.
            cp = ReferenceChargePoint(ChargePointConfig(identity="CP001", security_profile=0))
            try:
                try:
                    await cp.connect(f"{csms.url}/CP001")
                except Exception:  # noqa: BLE001
                    pass
                await asyncio.sleep(0.3)
                return csms.session is not None, len(csms.auth_failures)
            finally:
                await cp.close()
                await csms.stop()

        session, failures = asyncio.run(main())
        self.assertFalse(session, "a station with no credentials got a session")
        self.assertEqual(failures, 1)

    def test_a_mock_that_does_not_require_credentials_still_accepts_everyone(self) -> None:
        async def main() -> bool:
            csms = MockCSMS(CsmsConfig())
            await csms.start()
            cp = ReferenceChargePoint(ChargePointConfig(identity="CP001", security_profile=0))
            try:
                await cp.connect(f"{csms.url}/CP001")
                await cp.boot()
                return csms.session is not None
            finally:
                await cp.close()
                await csms.stop()

        self.assertTrue(asyncio.run(main()))


if __name__ == "__main__":
    unittest.main()
