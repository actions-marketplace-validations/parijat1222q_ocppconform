"""A remote start with no cable is a session that waits, and a station that waits ends it.

The reference station used to answer a RequestStartTransaction by claiming the EV was
connected, reporting the connector Occupied and charging - a station that can never fail
the way a real one does when no cable ever arrives. A station whose TxStartPoint is
Authorized starts the transaction on the authorization and ends it on
TxCtrlr.EVConnectionTimeOut with triggerReason EVConnectTimeout.
"""

from __future__ import annotations

import asyncio
import unittest
from dataclasses import replace

from ocppconform.case import Case
from ocppconform.cases import _common as common
from ocppconform.runner import SuiteRunner


def _events(ctx) -> list[dict]:
    return [frame.payload or {} for frame in ctx.cp_calls("TransactionEvent")]


async def _remote_start_with_no_cable(ctx) -> None:
    await common.booted(ctx)
    response = await ctx.send(
        "RequestStartTransaction",
        {
            "idToken": {"idToken": ctx.cp.cfg.valid_id_token, "type": "ISO14443"},
            "remoteStartId": 4,
            "evseId": 1,
        },
    )
    ctx.check_equal("the station accepted the remote start", response.get("status"), "Accepted")
    ctx.check(
        "the station does not claim an EV it does not have",
        not ctx.cp.ev.connected,
        f"connected={ctx.cp.ev.connected}",
    )
    # Nothing in this case fires the timer: the station has to end the session itself.
    await ctx.wait_until(
        lambda: any(
            event.get("eventType") == "Ended" and event.get("triggerReason") == "EVConnectTimeout"
            for event in _events(ctx)
        ),
        timeout=10,
    )
    ended = [
        event
        for event in _events(ctx)
        if event.get("eventType") == "Ended" and event.get("triggerReason") == "EVConnectTimeout"
    ]
    ctx.check(
        "the station ends the session on its own EV connection timeout",
        bool(ended),
        f"events={[(e.get('eventType'), e.get('triggerReason')) for e in _events(ctx)]}",
    )


def _short_timer(config):
    return replace(config, variables={("TxCtrlr", "EVConnectionTimeOut"): "1"})


class RemoteStartWithoutCableTest(unittest.TestCase):
    def test_a_remote_start_with_no_cable_ends_on_the_stations_own_timeout(self) -> None:
        case = Case(
            id="TC_X_31_CS",
            title="remote start with no cable",
            part6="test",
            purpose="test",
            run=_remote_start_with_no_cable,
            configure=_short_timer,
        )

        async def main():
            runner = SuiteRunner()
            return await runner.run([case])

        result = asyncio.run(main())
        self.assertEqual(
            [item.status for item in result.cases],
            ["pass"],
            [check.name for check in result.cases[0].checks if not check.ok],
        )


if __name__ == "__main__":
    unittest.main()
