"""A one-way message goes on the wire as a SEND, and nothing answers it.

OCPP 2.1 has messages that carry no answer (Part 4 section 4.1.6), and the document says so
by giving them a schema with no Request and no Response: ``NotifyPeriodicEventStream`` is the
one this suite sends. The station used to put it on the wire as a CALL - message type 2 with a
uniqueId that waits for a reply - so a conformant 2.1 CSMS saw a request it may refuse, and a
CSMS that answered it turned a one-way notification into a two-way exchange the document does
not have. The defect is invisible in the objects the cases read, so these tests check the
bytes that leave the socket.
"""

from __future__ import annotations

import asyncio
import json
import unittest

from ocppconform import rpc
from ocppconform.cp import ReferenceChargePoint
from ocppconform.cp21 import ReferenceChargePoint21
from ocppconform.schema import SCHEMA21_DIR, SCHEMA_DIR, SchemaStore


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


def _online_station(station_class, socket: _FakeSocket):
    station = station_class()
    station.peer = rpc.RpcPeer(socket, name="station", call_timeout=0.2)
    station.peer.start()
    station._online.set()
    return station


STREAM = {
    "id": 1,
    "pending": 0,
    "basetime": "2026-12-23T12:00:00Z",
    "data": [{"t": 0, "v": "1"}],
}


class OneWaySetTest(unittest.TestCase):
    def test_the_set_is_the_actions_whose_schema_has_no_answer(self) -> None:
        self.assertEqual(SchemaStore(SCHEMA21_DIR).one_way_actions(), {"NotifyPeriodicEventStream"})

    def test_2_0_1_has_none(self) -> None:
        self.assertEqual(SchemaStore(SCHEMA_DIR).one_way_actions(), set())


class SendOnTheWireTest(unittest.TestCase):
    def test_a_one_way_action_leaves_as_message_type_6(self) -> None:
        async def main() -> list:
            socket = _FakeSocket()
            station = _online_station(ReferenceChargePoint21, socket)
            try:
                await station._send("NotifyPeriodicEventStream", dict(STREAM))
                self.assertEqual(len(socket.sent), 1, f"frames sent: {socket.sent}")
                return json.loads(socket.sent[0])
            finally:
                await station.peer.close()

        frame = asyncio.run(main())
        self.assertEqual(frame[0], rpc.SEND, f"the frame was {frame!r}")
        self.assertEqual(frame[2], "NotifyPeriodicEventStream")
        self.assertEqual(frame[3], STREAM)
        self.assertIsInstance(frame[1], str)
        self.assertTrue(frame[1])

    def test_a_two_way_action_still_leaves_as_a_call(self) -> None:
        async def main() -> list:
            socket = _FakeSocket()
            station = _online_station(ReferenceChargePoint21, socket)
            try:
                task = asyncio.create_task(station._send("Heartbeat", {}))
                await _wait_for(lambda: bool(socket.sent), "the frame to go out")
                frame = json.loads(socket.sent[0])
                # Answer it so the station's own wait ends rather than timing out.
                await socket.inbox.put(json.dumps([3, frame[1], {"currentTime": "now"}]))
                await task
                return frame
            finally:
                await station.peer.close()

        frame = asyncio.run(main())
        self.assertEqual(frame[0], rpc.CALL, f"the frame was {frame!r}")
        self.assertEqual(frame[2], "Heartbeat")

    def test_a_2_0_1_station_keeps_a_one_way_name_a_call(self) -> None:
        """The 2.0.1 document has no SEND at all, so the name is not special there."""

        async def main() -> list:
            socket = _FakeSocket()
            station = _online_station(ReferenceChargePoint, socket)
            try:
                task = asyncio.create_task(station._send("NotifyPeriodicEventStream", dict(STREAM)))
                await _wait_for(lambda: bool(socket.sent), "the frame to go out")
                frame = json.loads(socket.sent[0])
                await socket.inbox.put(json.dumps([3, frame[1], {}]))
                await task
                return frame
            finally:
                await station.peer.close()

        frame = asyncio.run(main())
        self.assertEqual(frame[0], rpc.CALL, f"the frame was {frame!r}")

    def test_the_receiver_records_a_send_and_answers_nothing(self) -> None:
        async def main() -> tuple[list[str], list[rpc.Send]]:
            station_socket = _FakeSocket()
            csms_socket = _FakeSocket()
            station = _online_station(ReferenceChargePoint21, station_socket)
            csms = rpc.RpcPeer(csms_socket, name="csms", call_timeout=0.2)
            csms.start()
            try:
                await station._send("NotifyPeriodicEventStream", dict(STREAM))
                await csms_socket.inbox.put(station_socket.sent[0])
                await _wait_for(lambda: bool(csms.sent), "the CSMS to read the SEND")
                # A SEND is one-way: the receiver must not answer it.
                await asyncio.sleep(0.1)
                return csms_socket.sent, list(csms.sent)
            finally:
                await csms.close()
                await station.peer.close()

        answered, recorded = asyncio.run(main())
        self.assertEqual(answered, [], f"the CSMS answered a SEND: {answered}")
        self.assertEqual(len(recorded), 1)
        self.assertEqual(recorded[0].action, "NotifyPeriodicEventStream")
        self.assertEqual(recorded[0].payload, STREAM)


if __name__ == "__main__":
    unittest.main()
