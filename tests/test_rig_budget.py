"""The per-case budget has to be able to fire while a case waits on the rig.

The rig client's HTTP call used to run in the loop's own thread, so a rig that accepted a
connection and never answered held the loop: `asyncio.wait_for` can only cancel at an await
point, and a blocking call never reaches one. A case waiting on the rig therefore ignored its
own budget and the run hung - E_27 did exactly that, and B_46 and C_45 stalled for a minute
each on the same defect in miniature.

These tests are the ones that fail if a blocking call comes back: they assert the loop stays
free during a rig call, that the budget cuts a case waiting on a rig that never answers, and
that the failure names the action rather than only the budget.
"""

from __future__ import annotations

import asyncio
import socket
import threading
import time
import unittest

from ocppconform import actions, runner
from ocppconform.case import Case
from ocppconform.cp import ChargePointConfig
from ocppconform.external import ExternalChargePoint


class SilentRig:
    """A rig that accepts a connection and never answers: the hang, on demand."""

    def __init__(self) -> None:
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(8)
        self.url = f"http://127.0.0.1:{self._sock.getsockname()[1]}"
        self._held: list[socket.socket] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._accept, daemon=True)

    def start(self) -> "SilentRig":
        self._thread.start()
        return self

    def _accept(self) -> None:
        self._sock.settimeout(0.2)
        while not self._stop.is_set():
            try:
                connection, _ = self._sock.accept()
            except (TimeoutError, OSError):
                continue
            # Held open and never answered.
            self._held.append(connection)

    def stop(self) -> None:
        self._stop.set()
        for connection in self._held:
            try:
                connection.close()
            except OSError:
                pass
        self._sock.close()
        self._thread.join(timeout=2)


class TheLoopStaysFreeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.rig = SilentRig().start()
        self.addCleanup(self.rig.stop)

    def test_another_task_runs_while_a_rig_call_is_in_flight(self) -> None:
        client = actions.ActionClient(self.rig.url, timeout=1.0)

        async def scenario() -> float:
            pending = asyncio.ensure_future(client.state())
            started = time.perf_counter()
            await asyncio.sleep(0.2)
            elapsed = time.perf_counter() - started
            pending.cancel()
            return elapsed

        elapsed = asyncio.run(scenario())
        self.assertLess(
            elapsed,
            0.5,
            "the loop was held by the rig call: a blocking call in the loop's thread stops "
            f"every other task, and this one took {elapsed:.2f}s to sleep 0.2s",
        )


class TheBudgetCanFireTest(unittest.TestCase):
    def setUp(self) -> None:
        self.rig = SilentRig().start()
        self.addCleanup(self.rig.stop)

    def test_a_case_waiting_on_a_silent_rig_is_cut_by_its_budget(self) -> None:
        client = actions.ActionClient(self.rig.url, timeout=1.0)
        cp = ExternalChargePoint(ChargePointConfig(), object(), actions=client)  # type: ignore[arg-type]

        async def case_body() -> None:
            await cp.plug_in(1, 1)

        async def scenario() -> str:
            try:
                await asyncio.wait_for(case_body(), 0.5)
            except (asyncio.TimeoutError, TimeoutError):
                return runner._budget_error(
                    Case(id="TC_X_02_CS", title="a case that needs a cable", part6="test", purpose="test", run=case_body),
                    cp,
                    0.5,
                )
            raise AssertionError("the budget did not fire: a rig that never answers hung the case")

        message = asyncio.run(scenario())
        self.assertIn("did not finish within 0.5s", message)
        self.assertIn("plugging a cable", message, f"the failure does not say what it waited for: {message}")
        self.assertEqual(
            cp.waiting_on,
            "plugging a cable into the charge point",
            "the station dropped the action name on the way out, which is the only account of "
            "what the case was waiting for",
        )


class TheBudgetErrorNamesTheActionTest(unittest.TestCase):
    def test_a_station_that_names_no_action_gets_the_bare_budget(self) -> None:
        case = Case(id="TC_X_03_CS", title="t", part6="t", purpose="t", run=lambda ctx: None)  # type: ignore[arg-type]
        self.assertEqual(runner._budget_error(case, object(), 40.0), "case did not finish within 40s")


if __name__ == "__main__":
    unittest.main()
