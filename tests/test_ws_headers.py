"""The handshake reads a header that arrives on more than one line.

A station may spread its subprotocol offers over two Sec-WebSocket-Protocol header
lines. Keeping only the last value dropped the first offer, so the CSMS negotiated
against a shortened list: a station that offered ocpp1.6 first got ocpp2.0.1 back.
"""

from __future__ import annotations

import asyncio
import base64
import os
import unittest

from ocppconform import ws


class ParseHeadTest(unittest.TestCase):
    def test_two_protocol_lines_keep_both_offers_in_order(self) -> None:
        head = (
            b"GET /CP001 HTTP/1.1\r\n"
            b"Host: 127.0.0.1:9000\r\n"
            b"Upgrade: websocket\r\n"
            b"Connection: Upgrade\r\n"
            b"Sec-WebSocket-Version: 13\r\n"
            b"Sec-WebSocket-Protocol: ocpp1.6\r\n"
            b"Sec-WebSocket-Protocol: ocpp2.0.1\r\n"
            b"\r\n"
        )
        _, _, headers = ws._parse_head(head)
        self.assertEqual(ws._header_tokens(headers, "sec-websocket-protocol"), ["ocpp1.6", "ocpp2.0.1"])

    def test_a_single_header_line_is_left_alone(self) -> None:
        head = (
            b"GET /CP001 HTTP/1.1\r\n"
            b"Host: 127.0.0.1:9000\r\n"
            b"Sec-WebSocket-Protocol: ocpp2.0.1\r\n"
            b"\r\n"
        )
        _, _, headers = ws._parse_head(head)
        self.assertEqual(headers["sec-websocket-protocol"], "ocpp2.0.1")


class HandshakeTest(unittest.TestCase):
    def test_the_stations_first_offer_is_the_one_negotiated(self) -> None:
        async def main() -> tuple[str, str | None]:
            accepted: dict[str, object] = {}
            settled = asyncio.Event()

            async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
                try:
                    socket = await ws.accept(reader, writer, subprotocols=("ocpp1.6", "ocpp2.0.1"))
                    accepted["subprotocol"] = socket.subprotocol
                    accepted["headers"] = socket.request_headers
                    await settled.wait()
                finally:
                    writer.close()

            server = await asyncio.start_server(handle, "127.0.0.1", 0)
            port = server.sockets[0].getsockname()[1]
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            key = base64.b64encode(os.urandom(16)).decode("ascii")
            writer.write(
                (
                    "GET /CP001 HTTP/1.1\r\n"
                    f"Host: 127.0.0.1:{port}\r\n"
                    "Upgrade: websocket\r\n"
                    "Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Key: {key}\r\n"
                    "Sec-WebSocket-Version: 13\r\n"
                    "Sec-WebSocket-Protocol: ocpp1.6\r\n"
                    "Sec-WebSocket-Protocol: ocpp2.0.1\r\n"
                    "\r\n"
                ).encode("latin-1")
            )
            await writer.drain()
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=5)
            await asyncio.wait_for(_wait_for_socket(accepted), timeout=5)
            settled.set()
            writer.close()
            server.close()
            await server.wait_closed()
            return head.decode("latin-1"), accepted.get("subprotocol")  # type: ignore[return-value]

        head, subprotocol = asyncio.run(main())
        self.assertIn("101 Switching Protocols", head)
        self.assertIn("Sec-WebSocket-Protocol: ocpp1.6", head, head)
        self.assertEqual(subprotocol, "ocpp1.6", "the CSMS negotiated against a shortened offer list")


async def _wait_for_socket(accepted: dict[str, object]) -> None:
    for _ in range(500):
        if "subprotocol" in accepted:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("the handshake never completed")


if __name__ == "__main__":
    unittest.main()


class TeardownWithPeerGoneTest(unittest.TestCase):
    """Closing a connection whose peer is already gone does not wait on it.

    A case that ends with the station away leaves the transport closing. On 3.12 and 3.13
    StreamWriter.wait_closed() never completes for it, and the cancellation asyncio.wait_for
    sends at the timeout comes back out as CancelledError instead of TimeoutError, which
    escaped asyncio.run and made every disconnect case an error on those two interpreters.
    The close path asks whether the peer is already gone before it waits at all.
    """

    def test_close_does_not_wait_for_a_transport_whose_peer_is_gone(self) -> None:
        import asyncio

        from ocppconform.ws import WebSocket

        class _Transport:
            def is_closing(self) -> bool:
                return True

            def get_extra_info(self, name: str):
                return None

        class _Writer:
            def __init__(self) -> None:
                self.transport = _Transport()
                self.waited = False

            def get_extra_info(self, name: str):
                return None

            def write(self, data: bytes) -> None:
                pass

            async def drain(self) -> None:
                pass

            def close(self) -> None:
                pass

            async def wait_closed(self) -> None:
                self.waited = True
                await asyncio.Event().wait()

        async def scenario() -> "_Writer":
            writer = _Writer()
            connection = WebSocket(asyncio.StreamReader(), writer, role="client")  # type: ignore[arg-type]
            connection._close_sent = True
            await asyncio.wait_for(connection.close(), 5.0)
            return writer

        writer = asyncio.run(scenario())
        self.assertFalse(writer.waited, "close() waited on a transport whose peer was gone")
