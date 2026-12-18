"""A connector one case took out of service is back in service for the next one.

In external mode the whole run shares one connection, so without a restore the connector
state a case leaves behind - Inoperative from ChangeAvailability, Occupied from a
transaction - is the next case's starting state, and the next case fails for a reason it
did not cause.
"""

from __future__ import annotations

import asyncio
import unittest

from ocppconform.case import Case
from ocppconform.cp import ChargePointConfig, ReferenceChargePoint
from ocppconform.runner import SuiteRunner


def _case(case_id: str, run) -> Case:
    return Case(id=case_id, title=case_id, part6="test", purpose="test", run=run)


async def _take_out_of_service(ctx) -> None:
    response = await ctx.send(
        "ChangeAvailability",
        {"operationalStatus": "Inoperative", "evse": {"id": 1, "connectorId": 1}},
    )
    ctx.check_equal("the connector is taken out of service", response.get("status"), "Accepted")
    await ctx.settle(0.3)


async def _expect_available(ctx) -> None:
    await ctx.send(
        "TriggerMessage",
        {"requestedMessage": "StatusNotification", "evse": {"id": 1, "connectorId": 1}},
    )
    await ctx.settle(0.5)
    statuses = []
    for frame in ctx.cp_calls("StatusNotification"):
        payload = frame.payload or {}
        evse = payload.get("evse") or {}
        if int(evse.get("id", payload.get("evseId", 0))) != 1:
            continue
        if int(evse.get("connectorId", payload.get("connectorId", 0))) != 1:
            continue
        statuses.append(payload.get("connectorStatus"))
    ctx.check(
        "the connector is Available at the start of the case",
        bool(statuses) and statuses[-1] == "Available",
        f"statuses={statuses}",
    )


class ConnectorRestoreTest(unittest.TestCase):
    def test_a_connector_left_inoperative_is_restored_for_the_next_case(self) -> None:
        async def main() -> dict[str, str]:
            runner = SuiteRunner(case_timeout=10)
            url = "ws://127.0.0.1:9473/CP001"
            cp = ReferenceChargePoint(ChargePointConfig(identity="CP001"))

            async def station() -> None:
                await asyncio.sleep(0.5)
                await cp.connect(url)
                await cp.boot()

            task = asyncio.create_task(station())
            try:
                result = await runner.run_external(
                    [
                        _case("TC_T_11_CS", _take_out_of_service),
                        _case("TC_T_12_CS", _expect_available),
                    ],
                    url,
                    connect_timeout=10,
                )
            finally:
                task.cancel()
                await cp.close()
            return {item.case.id: item.status for item in result.cases}

        statuses = asyncio.run(main())
        self.assertEqual(statuses["TC_T_11_CS"], "pass")
        self.assertEqual(
            statuses["TC_T_12_CS"],
            "pass",
            "the connector the first case took out of service was not restored",
        )


if __name__ == "__main__":
    unittest.main()
