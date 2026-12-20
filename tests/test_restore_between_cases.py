"""What a case installs on the station is cleared before the next case runs.

An external run carries one connection, so a charging profile or a certificate a case
installs outlives it. The next case then meets a schedule it did not set, or a certificate
list it did not start with, and fails for a reason it did not cause.
"""

from __future__ import annotations

import asyncio
import unittest
from pathlib import Path

from ocppconform.case import Case
from ocppconform.cp import ChargePointConfig, ReferenceChargePoint
from ocppconform.runner import SuiteRunner

CERTIFICATE = (Path(__file__).resolve().parents[1] / "src/ocppconform/certs/chain-valid.pem").read_text()


def _case(case_id: str, run) -> Case:
    return Case(id=case_id, title=case_id, part6="test", purpose="test", run=run)


async def _install_a_profile(ctx) -> None:
    response = await ctx.send(
        "SetChargingProfile",
        {
            "evseId": 1,
            "chargingProfile": {
                "id": 1,
                "stackLevel": 0,
                "chargingProfilePurpose": "TxDefaultProfile",
                "chargingProfileKind": "Absolute",
                "chargingSchedule": [
                    {
                        "id": 1,
                        "chargingRateUnit": "A",
                        "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 16.0, "numberPhases": 3}],
                    }
                ],
            },
        },
    )
    ctx.check_equal("the profile is accepted", response.get("status"), "Accepted")


async def _expect_no_profile(ctx) -> None:
    response = await ctx.send(
        "GetChargingProfiles",
        {"requestId": 11, "chargingProfile": {"chargingProfilePurpose": "TxDefaultProfile"}},
    )
    ctx.check_equal("GetChargingProfilesResponse status is NoProfiles", response.get("status"), "NoProfiles")


INSTALLED_BEFORE: dict[str, int] = {}


async def _install_a_certificate(ctx) -> None:
    before = await ctx.send("GetInstalledCertificateIds", {})
    INSTALLED_BEFORE["count"] = len((before or {}).get("certificateHashDataChain") or [])
    response = await ctx.send(
        "InstallCertificate",
        {"certificateType": "V2GRootCertificate", "certificate": CERTIFICATE},
    )
    ctx.check_equal("the certificate is accepted", response.get("status"), "Accepted")


async def _expect_no_certificate(ctx) -> None:
    response = await ctx.send("GetInstalledCertificateIds", {})
    chain = (response or {}).get("certificateHashDataChain") or []
    ctx.check_equal(
        "the certificate list is back to what the station started with",
        len(chain),
        INSTALLED_BEFORE.get("count", 0),
    )


class RestoreBetweenCasesTest(unittest.TestCase):
    def _statuses(self, cases: list[Case], port: int) -> dict[str, str]:
        async def main() -> dict[str, str]:
            runner = SuiteRunner()
            url = f"ws://127.0.0.1:{port}/CP001"
            cp = ReferenceChargePoint(ChargePointConfig(identity="CP001"))

            async def station() -> None:
                await asyncio.sleep(0.5)
                await cp.connect(url)
                await cp.boot()

            task = asyncio.create_task(station())
            try:
                result = await runner.run_external(cases, url, connect_timeout=10)
            finally:
                task.cancel()
                await cp.close()
            return {item.case.id: item.status for item in result.cases}

        return asyncio.run(main())

    def test_a_charging_profile_left_installed_is_cleared(self) -> None:
        statuses = self._statuses(
            [_case("TC_T_31_CS", _install_a_profile), _case("TC_T_32_CS", _expect_no_profile)],
            port=9477,
        )
        self.assertEqual(statuses["TC_T_31_CS"], "pass")
        self.assertEqual(
            statuses["TC_T_32_CS"],
            "pass",
            "the profile the first case installed was still on the station for the next case",
        )

    def test_a_certificate_left_installed_is_removed(self) -> None:
        statuses = self._statuses(
            [_case("TC_T_33_CS", _install_a_certificate), _case("TC_T_34_CS", _expect_no_certificate)],
            port=9478,
        )
        self.assertEqual(statuses["TC_T_33_CS"], "pass")
        self.assertEqual(
            statuses["TC_T_34_CS"],
            "pass",
            "the certificate the first case installed was still on the station for the next case",
        )


if __name__ == "__main__":
    unittest.main()
