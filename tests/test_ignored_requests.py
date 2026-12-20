"""A request the CSMS was told to ignore is left unanswered, not answered with an error.

``ignore_next`` exists so a case can make the station time out and retry. Raising
``RpcTimeout`` from the handler reached the peer's catch-all, which sent
``CALLERROR(InternalError)``: the station was told the CSMS had failed, and a station
that gives up on an error never retries, so the retry cases measured the wrong thing.
"""

from __future__ import annotations

import asyncio
import json
import unittest

from ocppconform.cp import ChargePointConfig, ReferenceChargePoint
from ocppconform.csms import CsmsConfig, MockCSMS


class IgnoredRequestTest(unittest.TestCase):
    def test_an_ignored_request_is_left_unanswered(self) -> None:
        async def main() -> tuple[list[str], list[str]]:
            csms = MockCSMS(CsmsConfig(call_timeout=0.2))
            await csms.start()
            cp = ReferenceChargePoint(ChargePointConfig(identity="CP001"))
            try:
                await cp.connect(f"{csms.url}/CP001")
                await cp.boot()
                csms.ignore_next("Heartbeat")
                await cp.peer.send_raw(json.dumps([2, "ignored-request", "Heartbeat", {}]))
                # Longer than the CSMS's own call timeout, so an answer it meant to
                # send late still lands inside the window this test watches.
                await asyncio.sleep(1.0)
                incoming = [f.kind for f in csms.trace.frames if f.direction == "cp->csms" and f.unique_id == "ignored-request"]
                answers = [f.kind for f in csms.trace.frames if f.direction == "csms->cp" and f.unique_id == "ignored-request"]
                return incoming, answers
            finally:
                await cp.close()
                await csms.stop()

        incoming, answers = asyncio.run(main())
        self.assertEqual(incoming, ["CALL"], "the request under test never reached the CSMS")
        self.assertEqual(answers, [], "the CSMS answered a request it was told to ignore")

    def test_the_session_answers_the_next_request_normally(self) -> None:
        async def main() -> list[str]:
            csms = MockCSMS(CsmsConfig(call_timeout=0.2))
            await csms.start()
            cp = ReferenceChargePoint(ChargePointConfig(identity="CP001"))
            try:
                await cp.connect(f"{csms.url}/CP001")
                await cp.boot()
                csms.ignore_next("Heartbeat")
                await cp.peer.send_raw(json.dumps([2, "ignored-request", "Heartbeat", {}]))
                await asyncio.sleep(0.4)
                await cp.peer.send_raw(json.dumps([2, "answered-request", "Heartbeat", {}]))
                await asyncio.sleep(0.4)
                return [f.kind for f in csms.trace.frames if f.direction == "csms->cp" and f.unique_id == "answered-request"]
            finally:
                await cp.close()
                await csms.stop()

        answers = asyncio.run(main())
        self.assertEqual(answers, ["CALLRESULT"], "ignoring one request stopped the session answering the next")


if __name__ == "__main__":
    unittest.main()
