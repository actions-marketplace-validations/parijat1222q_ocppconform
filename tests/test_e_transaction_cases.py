"""The E-block transaction cases against the station behaviours a real one shows.

These drive real cases through the runner, with the reference station and the fault that
stands in for a station getting the behaviour wrong, so a case that passes when it should
fail shows up here rather than in a lab.
"""

from __future__ import annotations

import asyncio
import unittest

from ocppconform.cases import find
from ocppconform.faults import Faults
from ocppconform.runner import SuiteRunner


def run_cases(case_ids: list[str], *, faults: tuple[str, ...] = (), case_timeout: float = 60.0):
    async def main():
        runner = SuiteRunner(faults=Faults(names=frozenset(faults)), case_timeout=case_timeout)
        return await runner.run(find(case_ids))

    return asyncio.run(main())


class SuspendResumeCursorTest(unittest.TestCase):
    """TC_E_26_CS reads only what the second plug-in produced.

    The setup plugs the cable in and starts charging, so its events carry CablePluggedIn and
    Charging as well. A case that asks "did any event report Charging" answers yes because
    of the setup, whatever the station does when the cable comes back.
    """

    def test_the_reconnected_cable_is_judged_from_the_reconnect_only(self) -> None:
        result = run_cases(["TC_E_26_CS"], faults=("suspend_does_not_resume",))
        case = result.cases[0]
        detail = next(check.detail for check in case.checks if check.name == "the reconnected cable is reported")
        self.assertNotIn(
            "Authorized",
            detail,
            f"the check still reads the setup's events: {detail}",
        )


class AskOnReconnectTest(unittest.TestCase):
    """The offline queue cases ask when the socket is back, not when a boot happens.

    A station that reconnects without sending BootNotification is not an unusual station,
    and the question about its queue is due at the moment it is connected again.
    """

    class FakeCSMS:
        def __init__(self, *, connects: bool) -> None:
            self.connects = connects
            self.calls: list[tuple[str, dict]] = []
            self.connection_count = 1
            self.boot_hooks: list = []

        def on_next(self, action: str, hook) -> None:
            # The old path: a hook that only runs if the station sends a BootNotification.
            self.boot_hooks.append(hook)

        async def wait_for_cp(self, timeout: float = 10.0, *, after: int | None = None):
            if not self.connects:
                raise asyncio.TimeoutError("no charge point connected")
            return object()

        async def call(self, action: str, payload: dict, timeout: float | None = None) -> dict:
            self.calls.append((action, payload))
            return {"messagesInQueue": True, "ongoingIndicator": True}

    def _ask(self, csms):
        from ocppconform.cases import e_transactions

        ctx = type("Ctx", (), {"csms": csms})()

        async def scenario():
            return await asyncio.wait_for(
                e_transactions._ask_on_reconnect(ctx, {"transactionId": "T1"}, after=1), timeout=1.0
            )

        return asyncio.run(scenario())

    def test_a_station_that_reconnects_without_booting_is_still_asked(self) -> None:
        csms = self.FakeCSMS(connects=True)
        status = self._ask(csms)
        self.assertEqual({"messagesInQueue": True, "ongoingIndicator": True}, status)
        self.assertEqual(["GetTransactionStatus"], [action for action, _payload in csms.calls])
        self.assertEqual([], csms.boot_hooks, "the question still waits for a BootNotification")


class CallTimeoutRestoreTest(unittest.TestCase):
    """A retry case shortens the CSMS's call timeout for itself, not for the rest of the run."""

    def test_the_timeout_is_put_back_after_the_retry_cases(self) -> None:
        async def main():
            runner = SuiteRunner(case_timeout=90)
            before = runner.csms_config.call_timeout
            await runner.run(find(["TC_E_42_CS"]))
            return before, runner.csms_config.call_timeout

        before, after = asyncio.run(main())
        self.assertEqual(before, after, "the shortened call timeout leaked out of the case")


if __name__ == "__main__":
    unittest.main()
