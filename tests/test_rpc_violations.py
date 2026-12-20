"""A response frame that answers no outstanding request is a protocol violation.

A station that answers twice, or answers a uniqueId nobody sent, used to be ignored: the
frame was dropped where it arrived and the mistake only showed up later as a generic
timeout on some unrelated call. The three mistakes are now told apart and kept.
"""

from __future__ import annotations

import asyncio
import json
import unittest

from ocppconform import rpc
from ocppconform.cp import ChargePointConfig, ReferenceChargePoint
from ocppconform.csms import CsmsConfig, MockCSMS


class _FakeSocket:
    """Just enough of a WebSocket for a peer: frames in, frames out."""

    def __init__(self) -> None:
        self.inbox: asyncio.Queue[str] = asyncio.Queue()
        self.sent: list[str] = []

    async def recv(self) -> str:
        return await self.inbox.get()

    async def send(self, text: str) -> None:
        self.sent.append(text)

    async def close(self) -> None:
        return None


async def _wait_for(predicate, description: str, timeout: float = 2.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while not predicate():
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError(f"timed out waiting for {description}")
        await asyncio.sleep(0.01)


async def _sent_call(socket: _FakeSocket, action: str) -> str:
    """Send one CALL through the peer and return its uniqueId once it is on the wire."""
    await _wait_for(lambda: bool(socket.sent), f"the {action} call to be sent")
    return json.loads(socket.sent[0])[1]


class ViolationTest(unittest.TestCase):
    def test_an_answer_nobody_asked_for_is_unsolicited(self) -> None:
        async def main() -> rpc.RpcViolation:
            socket = _FakeSocket()
            peer = rpc.RpcPeer(socket, name="test", call_timeout=0.2)
            peer.start()
            try:
                await socket.inbox.put(json.dumps([3, "nobody-sent-this", {}]))
                await _wait_for(lambda: bool(peer.violations), "the violation to be recorded")
                return peer.violations[0]
            finally:
                await peer.close()

        violation = asyncio.run(main())
        self.assertEqual(violation.kind, "unsolicited")
        self.assertEqual(violation.unique_id, "nobody-sent-this")
        self.assertEqual(violation.message_type, rpc.CALL_RESULT)
        self.assertIsNone(violation.action)
        self.assertIn("unsolicited", violation.message)

    def test_a_second_answer_to_the_same_request_is_a_duplicate(self) -> None:
        async def main() -> rpc.RpcViolation:
            socket = _FakeSocket()
            peer = rpc.RpcPeer(socket, name="test", call_timeout=2.0)
            peer.start()
            try:
                task = asyncio.create_task(peer.call("Heartbeat"))
                unique_id = await _sent_call(socket, "Heartbeat")
                await socket.inbox.put(json.dumps([3, unique_id, {"currentTime": "now"}]))
                self.assertEqual(await task, {"currentTime": "now"})
                await socket.inbox.put(json.dumps([3, unique_id, {"currentTime": "now"}]))
                await _wait_for(lambda: bool(peer.violations), "the duplicate to be recorded")
                return peer.violations[0]
            finally:
                await peer.close()

        violation = asyncio.run(main())
        self.assertEqual(violation.kind, "duplicate")
        self.assertEqual(violation.action, "Heartbeat")
        self.assertIn("already answered", violation.message)

    def test_an_answer_that_arrives_after_the_timeout_is_late(self) -> None:
        async def main() -> rpc.RpcViolation:
            socket = _FakeSocket()
            peer = rpc.RpcPeer(socket, name="test", call_timeout=0.05)
            peer.start()
            try:
                with self.assertRaises(rpc.RpcTimeout):
                    await peer.call("Heartbeat")
                unique_id = json.loads(socket.sent[0])[1]
                await socket.inbox.put(json.dumps([3, unique_id, {"currentTime": "now"}]))
                await _wait_for(lambda: bool(peer.violations), "the late answer to be recorded")
                return peer.violations[0]
            finally:
                await peer.close()

        violation = asyncio.run(main())
        self.assertEqual(violation.kind, "late")
        self.assertEqual(violation.action, "Heartbeat")
        self.assertIn("timed out", violation.message)

    def test_a_timeout_says_an_unmatched_answer_arrived_meanwhile(self) -> None:
        """A mangled uniqueId used to leave only a bare timeout behind."""

        async def main() -> str:
            socket = _FakeSocket()
            peer = rpc.RpcPeer(socket, name="test", call_timeout=0.3)
            peer.start()
            try:
                task = asyncio.create_task(peer.call("Heartbeat"))
                await _sent_call(socket, "Heartbeat")
                await socket.inbox.put(json.dumps([3, "mangled-id", {"currentTime": "now"}]))
                with self.assertRaises(rpc.RpcTimeout) as caught:
                    await task
                return str(caught.exception)
            finally:
                await peer.close()

        message = asyncio.run(main())
        self.assertIn("no response to Heartbeat", message)
        self.assertIn("matched no outstanding request", message)


class CsmsViolationTest(unittest.TestCase):
    def test_the_mock_csms_keeps_what_a_station_answered_for_nothing(self) -> None:
        async def main() -> list[dict]:
            csms = MockCSMS(CsmsConfig(call_timeout=1.0))
            await csms.start()
            cp = ReferenceChargePoint(ChargePointConfig(identity="CP001"))
            try:
                await cp.connect(f"{csms.url}/CP001")
                await cp.boot()
                await cp.peer.send_raw(json.dumps([3, "never-asked", {}]))
                await asyncio.sleep(0.3)
                return list(csms.protocol_violations)
            finally:
                await cp.close()
                await csms.stop()

        violations = asyncio.run(main())
        self.assertEqual(len(violations), 1, f"expected one violation, got {violations}")
        self.assertEqual(violations[0]["kind"], "unsolicited")
        self.assertEqual(violations[0]["unique_id"], "never-asked")
        self.assertEqual(violations[0]["identity"], "CP001")


if __name__ == "__main__":
    unittest.main()
