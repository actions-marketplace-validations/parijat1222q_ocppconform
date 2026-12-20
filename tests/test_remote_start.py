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


class RemoteStartStartPointTest(unittest.TestCase):
    """TC_F_01_CS pins the start point it reads, instead of assuming the station's.

    The case reads the last Started event's triggerReason and requires RemoteStart. With the
    station's own TxCtrlr.TxStartPoint left at EVConnected the setup's cable connection starts
    the session first, and a conformant station fails a case that was never about that. The
    case now configures the start point it is written for, so the station's own setting cannot
    change what it reads.
    """

    def test_the_cable_first_remote_start_passes_on_a_station_that_starts_on_ev_connected(self) -> None:
        from ocppconform.cases import all_cases
        from ocppconform.cp import ChargePointConfig

        case = next(case for case in all_cases() if case.id == "TC_F_01_CS")
        station = ChargePointConfig(variables={("TxCtrlr", "TxStartPoint"): "EVConnected"})
        result = asyncio.run(
            SuiteRunner(cp_config=station, case_timeout=case.timeout or 60).run_case(case)
        )
        self.assertEqual(
            "pass",
            result.status,
            f"failed: {[check.name for check in result.checks if not check.ok]}",
        )

    def test_the_three_remote_start_cases_configure_the_start_point(self) -> None:
        from ocppconform.cases import all_cases
        from ocppconform.cp import ChargePointConfig

        for case_id in ("TC_F_01_CS", "TC_F_02_CS", "TC_F_03_CS"):
            with self.subTest(case=case_id):
                case = next(case for case in all_cases() if case.id == case_id)
                self.assertIsNotNone(case.configure, f"{case_id} configures nothing")
                configured = case.configure(ChargePointConfig())
                self.assertEqual(
                    "Authorized",
                    configured.variables.get(("TxCtrlr", "TxStartPoint")),
                    f"{case_id} does not pin TxCtrlr.TxStartPoint",
                )


class RemoteStartNegativeAuthorizeTest(unittest.TestCase):
    """TC_F_03_CS asserts the AuthorizeRequest is not sent, not only that the session starts.

    With AuthorizeRemoteStart false the case checked nothing about authorization at all: the
    Authorize check sat inside `if authorize_remote_start` with no else, so a station that
    authorized anyway passed a case whose whole point is that it must not. The station switch
    remote_start_authorizes_when_not_required makes the reference station do exactly that, and
    the case now fails on the named check.
    """

    def test_a_station_that_authorizes_anyway_fails_the_case(self) -> None:
        from ocppconform.cases import all_cases
        from ocppconform.faults import Faults

        case = next(case for case in all_cases() if case.id == "TC_F_03_CS")
        clean = asyncio.run(SuiteRunner(case_timeout=60).run_case(case))
        self.assertEqual("pass", clean.status, [check.name for check in clean.checks if not check.ok])
        faulted = asyncio.run(
            SuiteRunner(
                case_timeout=60,
                faults=Faults(frozenset({"remote_start_authorizes_when_not_required"})),
            ).run_case(case)
        )
        self.assertEqual("fail", faulted.status)
        self.assertIn(
            "F03: no AuthorizeRequest is sent for the remote idToken",
            [check.name for check in faulted.checks if not check.ok],
        )


class RemoteStartAsyncAuthorizeTest(unittest.TestCase):
    """TC_F_02_CS waits for the Authorize instead of reading the window on the instant.

    The case checked the Authorize window immediately after the RequestStartTransaction
    response, with a 0.4s settle, so a station that authorizes after answering failed a case
    that was written about the authorization. The station switch remote_start_authorize_async
    makes the reference station do that: it answers first and authorizes a second later.
    """

    def test_a_station_that_authorizes_after_its_response_passes(self) -> None:
        from ocppconform.cases import all_cases
        from ocppconform.faults import Faults

        case = next(case for case in all_cases() if case.id == "TC_F_02_CS")
        clean = asyncio.run(SuiteRunner(case_timeout=60).run_case(case))
        self.assertEqual("pass", clean.status, [c.name for c in clean.checks if not c.ok])
        late = asyncio.run(
            SuiteRunner(
                case_timeout=60, faults=Faults(frozenset({"remote_start_authorize_async"}))
            ).run_case(case)
        )
        self.assertEqual(
            "pass",
            late.status,
            f"a station that authorizes after its response failed: {[c.name for c in late.checks if not c.ok]}",
        )
