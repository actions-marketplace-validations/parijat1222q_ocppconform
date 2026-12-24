"""Minimal RFC 6455 WebSocket transport, standard library only.

The suite needs a WebSocket transport that is small enough to audit and has no
runtime dependencies.  This module implements the subset OCPP-J needs:

* client and server opening handshakes (including subprotocol negotiation)
* text frames, fragmentation, ping/pong and the closing handshake
* the framing rules a conformance suite must be able to *check*, not just
  tolerate: client-to-server frames must be masked, server-to-client frames
  must not be, control frames must not be fragmented and must stay <= 125 bytes
"""

from __future__ import annotations

import asyncio

#: Seconds a socket close may take before the test moves on.
TEARDOWN_TIMEOUT = 2.0
import base64
import hashlib
import os
import struct
from dataclasses import dataclass
from typing import Iterable, Sequence
from urllib.parse import urlsplit

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

OP_CONTINUATION = 0x0
OP_TEXT = 0x1
OP_BINARY = 0x2
OP_CLOSE = 0x8
OP_PING = 0x9
OP_PONG = 0xA

CLOSE_NORMAL = 1000
CLOSE_GOING_AWAY = 1001
CLOSE_PROTOCOL_ERROR = 1002
CLOSE_UNSUPPORTED_DATA = 1003
CLOSE_INVALID_PAYLOAD = 1007
CLOSE_POLICY_VIOLATION = 1008
CLOSE_MESSAGE_TOO_BIG = 1009
CLOSE_INTERNAL_ERROR = 1011

DEFAULT_MAX_MESSAGE_BYTES = 1 << 20


class WebSocketError(Exception):
    """Base class for WebSocket problems."""


class HandshakeError(WebSocketError):
    """The opening handshake failed."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class ProtocolError(WebSocketError):
    """A peer violated the framing rules."""


class ConnectionClosed(WebSocketError):
    """The connection is closed (locally or by the peer)."""

    def __init__(self, code: int = 1005, reason: str = "") -> None:
        super().__init__(f"websocket closed (code={code}, reason={reason!r})")
        self.code = code
        self.reason = reason


def close_code_allowed(code: int) -> bool:
    """Whether a peer may put this close code on the wire (RFC 6455 7.4.1 and 7.4.2).

    1004 is reserved, 1005 and 1006 exist so a local endpoint can say what happened when no
    code arrived, and 1015 is the same for a TLS failure: none of them may be sent. Codes
    below 1000, the unassigned 1016-2999 range, and anything above 4999 are invalid too.
    """
    if code in (1004, 1005, 1006, 1015):
        return False
    if 1000 <= code <= 1003 or 1007 <= code <= 1014:
        return True
    return 3000 <= code <= 4999


def _apply_mask(payload: bytes, mask: bytes) -> bytes:
    return bytes(b ^ mask[i & 3] for i, b in enumerate(payload))


def _accept_key(key: str) -> str:
    digest = hashlib.sha1((key + WS_GUID).encode("ascii")).digest()
    return base64.b64encode(digest).decode("ascii")


@dataclass
class _Frame:
    fin: bool
    opcode: int
    payload: bytes


async def _read_http_head(reader: asyncio.StreamReader, limit: int = 16384) -> bytes:
    """Read an HTTP head byte by byte so no frame bytes are consumed."""
    data = bytearray()
    while not data.endswith(b"\r\n\r\n"):
        chunk = await reader.read(1)
        if not chunk:
            raise HandshakeError("connection closed during handshake")
        data += chunk
        if len(data) > limit:
            raise HandshakeError("handshake head too large", status=431)
    return bytes(data)


def _parse_head(head: bytes) -> tuple[str, str, dict[str, str]]:
    text = head.decode("latin-1")
    lines = text.split("\r\n")
    request_line = lines[0]
    parts = request_line.split(" ")
    if len(parts) < 2:
        raise HandshakeError(f"malformed request line: {request_line!r}")
    headers: dict[str, str] = {}
    for line in lines[1:]:
        if not line:
            continue
        if ":" not in line:
            raise HandshakeError(f"malformed header line: {line!r}")
        name, _, value = line.partition(":")
        key = name.strip().lower()
        value = value.strip()
        # A header may arrive on more than one line, and RFC 7230 3.2.2 reads those as
        # one field with the values joined by commas. Keeping only the last value lost
        # a station's first Sec-WebSocket-Protocol line, and with it a subprotocol it
        # offered ahead of the one the CSMS then negotiated.
        headers[key] = f"{headers[key]}, {value}" if key in headers else value
    return parts[0], parts[1], headers


def _header_tokens(headers: dict[str, str], name: str) -> list[str]:
    value = headers.get(name, "")
    return [tok.strip() for tok in value.split(",") if tok.strip()]


def _tls_info(ssl_object):
    """Describe a negotiated TLS session without importing ssl at module level."""
    if ssl_object is None:
        return None
    from . import tls as tlsmod

    return tlsmod.info(ssl_object)


class WebSocket:
    """One established WebSocket connection."""

    def __init__(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        *,
        role: str,
        subprotocol: str | None = None,
        path: str = "/",
        request_headers: dict[str, str] | None = None,
        max_message_bytes: int = DEFAULT_MAX_MESSAGE_BYTES,
    ) -> None:
        if role not in ("client", "server"):
            raise ValueError("role must be 'client' or 'server'")
        self.reader = reader
        self.writer = writer
        self.role = role
        self.subprotocol = subprotocol
        self.path = path
        self.request_headers = request_headers or {}
        self.max_message_bytes = max_message_bytes
        #: The negotiated TLS session, when the connection is wss://.
        self.ssl_object = writer.get_extra_info("ssl_object")
        self.tls = _tls_info(self.ssl_object)
        self.close_code: int | None = None
        self.close_reason: str = ""
        self.frames_sent = 0
        self.frames_received = 0
        self._send_lock = asyncio.Lock()
        self._close_sent = False
        self._closed = asyncio.Event()

    # ------------------------------------------------------------------ sending
    async def send(self, data: str | bytes) -> None:
        if isinstance(data, str):
            await self._send_frame(OP_TEXT, data.encode("utf-8"))
        elif isinstance(data, (bytes, bytearray, memoryview)):
            await self._send_frame(OP_BINARY, bytes(data))
        else:
            raise TypeError(f"cannot send {type(data)!r}")

    async def ping(self, data: bytes = b"") -> None:
        await self._send_frame(OP_PING, data[:125])

    async def _send_frame(self, opcode: int, payload: bytes, fin: bool = True) -> None:
        if self._close_sent:
            raise ConnectionClosed(self.close_code or CLOSE_NORMAL, self.close_reason)
        if opcode >= 0x8 and (len(payload) > 125 or not fin):
            raise ProtocolError("control frames must be unfragmented and <= 125 bytes")
        header = bytearray()
        header.append((0x80 if fin else 0x00) | opcode)
        masked = 0x80 if self.role == "client" else 0x00
        length = len(payload)
        if length < 126:
            header.append(masked | length)
        elif length < 65536:
            header.append(masked | 126)
            header += struct.pack("!H", length)
        else:
            header.append(masked | 127)
            header += struct.pack("!Q", length)
        if self.role == "client":
            mask = os.urandom(4)
            header += mask
            payload = _apply_mask(payload, mask)
        async with self._send_lock:
            self.writer.write(bytes(header) + payload)
            await self.writer.drain()
            self.frames_sent += 1

    # ---------------------------------------------------------------- receiving
    async def recv(self) -> str:
        """Return the next complete text message."""
        buffer = bytearray()
        message_opcode: int | None = None
        while True:
            frame = await self._read_frame()
            if frame.opcode == OP_CLOSE:
                await self._handle_close(frame.payload)
                raise ConnectionClosed(self.close_code or CLOSE_NORMAL, self.close_reason)
            if frame.opcode == OP_PING:
                await self._send_frame(OP_PONG, frame.payload)
                continue
            if frame.opcode == OP_PONG:
                continue
            if frame.opcode in (OP_TEXT, OP_BINARY):
                if message_opcode is not None:
                    raise ProtocolError("new data frame while a message was still fragmented")
                message_opcode = frame.opcode
                buffer += frame.payload
            elif frame.opcode == OP_CONTINUATION:
                if message_opcode is None:
                    raise ProtocolError("continuation frame without a started message")
                buffer += frame.payload
            else:
                raise ProtocolError(f"unsupported opcode 0x{frame.opcode:02x}")
            if len(buffer) > self.max_message_bytes:
                await self.close(CLOSE_MESSAGE_TOO_BIG, "message too big")
                raise ProtocolError("message exceeds the configured maximum size")
            if frame.fin:
                if message_opcode == OP_BINARY:
                    await self.close(CLOSE_UNSUPPORTED_DATA, "binary frames are not supported")
                    raise ProtocolError("binary OCPP-J frames are not supported")
                try:
                    return bytes(buffer).decode("utf-8")
                except UnicodeDecodeError as exc:
                    await self.close(CLOSE_INVALID_PAYLOAD, "invalid UTF-8")
                    raise ProtocolError("text message was not valid UTF-8") from exc

    async def _read_frame(self) -> _Frame:
        head = await self.reader.readexactly(2)
        first, second = head[0], head[1]
        fin = bool(first & 0x80)
        rsv = first & 0x70
        opcode = first & 0x0F
        masked = bool(second & 0x80)
        length = second & 0x7F
        if rsv:
            await self.close(CLOSE_PROTOCOL_ERROR, "reserved bits set")
            raise ProtocolError("reserved bits set without a negotiated extension")
        if length == 126:
            length = struct.unpack("!H", await self.reader.readexactly(2))[0]
        elif length == 127:
            length = struct.unpack("!Q", await self.reader.readexactly(8))[0]
        if opcode >= 0x8 and (length > 125 or not fin):
            await self.close(CLOSE_PROTOCOL_ERROR, "bad control frame")
            raise ProtocolError("control frame was fragmented or longer than 125 bytes")
        if length > self.max_message_bytes:
            await self.close(CLOSE_MESSAGE_TOO_BIG, "frame too big")
            raise ProtocolError("frame exceeds the configured maximum size")
        mask = await self.reader.readexactly(4) if masked else b""
        payload = await self.reader.readexactly(length) if length else b""
        if masked:
            payload = _apply_mask(payload, mask)
        # RFC 6455 5.1: the client masks, the server does not.
        if self.role == "server" and not masked:
            await self.close(CLOSE_PROTOCOL_ERROR, "client frame was not masked")
            raise ProtocolError("client-to-server frame was not masked")
        if self.role == "client" and masked:
            raise ProtocolError("server-to-client frame was masked")
        self.frames_received += 1
        return _Frame(fin=fin, opcode=opcode, payload=payload)

    async def _handle_close(self, payload: bytes) -> None:
        code = CLOSE_NORMAL
        reason = ""
        if len(payload) >= 2:
            code = struct.unpack("!H", payload[:2])[0]
            reason = payload[2:].decode("utf-8", "replace")
        if not close_code_allowed(code):
            # A close code the standard forbids on the wire is a protocol error, not a
            # normal close: accepting it let a station end a connection with 1006 or 1015
            # and have the run read that as an ordinary shutdown.
            self.close_code = code
            self.close_reason = reason
            if not self._close_sent:
                self._close_sent = True
                await self._write_close(CLOSE_PROTOCOL_ERROR, "close code not allowed on the wire")
            raise ProtocolError(f"close frame carried code {code}, which RFC 6455 7.4.1 does not allow")
        self.close_code = code
        self.close_reason = reason
        if not self._close_sent:
            self._close_sent = True
            await self._write_close(code, reason)

    # ------------------------------------------------------------------ closing
    async def _write_close(self, code: int, reason: str = "") -> None:
        """Write a close frame directly; ``_send_frame`` refuses once closing started."""
        payload = struct.pack("!H", code) + reason.encode("utf-8")[:123]
        header = bytearray([0x80 | OP_CLOSE])
        if self.role == "client":
            mask = os.urandom(4)
            header.append(0x80 | len(payload))
            header += mask
            payload = _apply_mask(payload, mask)
        else:
            header.append(len(payload))
        try:
            self.writer.write(bytes(header) + payload)
            await self.writer.drain()
            self.frames_sent += 1
        except (ConnectionResetError, BrokenPipeError, ConnectionClosed):
            pass

    async def close(self, code: int = CLOSE_NORMAL, reason: str = "") -> None:
        if not self._close_sent:
            self._close_sent = True
            self.close_code = code
            self.close_reason = reason
            await self._write_close(code, reason)
        # A transport whose peer is already gone has nothing to close and nothing to wait
        # for. Ask before closing, because close() marks the transport closing itself and
        # would answer for us.
        transport = getattr(self.writer, "transport", None)
        peer_already_gone = transport is not None and (
            transport.is_closing() or transport.get_extra_info("socket") is None
        )
        try:
            self.writer.close()
            # From 3.12 StreamWriter.wait_closed() waits for the transport to finish, so a
            # peer that never drains it parks here. Bound it: the socket is closed either
            # way, and a teardown that waits for ever is what hung the 1.6 sweep.
            #
            # Skipping the wait when the peer is already gone is what keeps 3.12 and 3.13
            # green: there the timeout's cancellation of the inner wait_closed() task comes
            # back out of wait_for as CancelledError rather than as TimeoutError, and a
            # teardown that raises once the peer has disconnected turns every case that ends
            # with the station away into an error. 3.10 and 3.11 absorb it, which is why the
            # suite was green there and red on the two newer interpreters.
            if not peer_already_gone:
                await asyncio.wait_for(self.writer.wait_closed(), TEARDOWN_TIMEOUT)
        except (ConnectionResetError, BrokenPipeError, asyncio.TimeoutError):
            pass
        except asyncio.CancelledError:
            # Only our own caller may cancel this teardown. A cancellation this task is not
            # itself carrying came from wait_for's timeout on 3.12+ and is ours to absorb.
            task = asyncio.current_task()
            if task is not None and getattr(task, "cancelling", lambda: 0)():
                self._closed.set()
                raise
        self._closed.set()

    async def wait_closed(self) -> None:
        await self._closed.wait()

    @property
    def is_closed(self) -> bool:
        return self._closed.is_set()


async def accept(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    *,
    subprotocols: Sequence[str] = ("ocpp2.0.1",),
    require_subprotocol: bool = True,
    max_message_bytes: int = DEFAULT_MAX_MESSAGE_BYTES,
) -> WebSocket:
    """Perform the server side of the opening handshake.

    TLS, when used, is terminated by ``asyncio.start_server(ssl=...)`` before
    this coroutine runs; the negotiated session is recorded on the returned
    object so a case can assert on it.
    """
    try:
        head = await asyncio.wait_for(_read_http_head(reader), timeout=10)
    except (asyncio.TimeoutError, HandshakeError) as exc:
        await _reject(writer, 400, "Bad Request")
        raise HandshakeError(f"handshake failed: {exc}") from exc
    method, target, headers = _parse_head(head)
    upgrade = headers.get("upgrade", "").lower()
    connection = headers.get("connection", "").lower()
    version = headers.get("sec-websocket-version", "")
    key = headers.get("sec-websocket-key", "")
    if method != "GET":
        await _reject(writer, 405, "Method Not Allowed")
        raise HandshakeError(f"expected GET, got {method}", status=405)
    if "websocket" not in upgrade or "upgrade" not in connection:
        await _reject(writer, 400, "Bad Request")
        raise HandshakeError("not a WebSocket upgrade request", status=400)
    if version != "13":
        await _reject(writer, 426, "Upgrade Required", extra="Sec-WebSocket-Version: 13\r\n")
        raise HandshakeError(f"unsupported WebSocket version {version!r}", status=426)
    if not key:
        await _reject(writer, 400, "Bad Request")
        raise HandshakeError("missing Sec-WebSocket-Key", status=400)
    offered = _header_tokens(headers, "sec-websocket-protocol")
    chosen = next((proto for proto in offered if proto in subprotocols), None)
    if chosen is None and require_subprotocol:
        await _reject(writer, 400, "Bad Request")
        raise HandshakeError(
            f"no acceptable subprotocol offered (offered={offered}, supported={list(subprotocols)})",
            status=400,
        )
    response = [
        "HTTP/1.1 101 Switching Protocols",
        "Upgrade: websocket",
        "Connection: Upgrade",
        f"Sec-WebSocket-Accept: {_accept_key(key)}",
    ]
    if chosen:
        response.append(f"Sec-WebSocket-Protocol: {chosen}")
    writer.write(("\r\n".join(response) + "\r\n\r\n").encode("latin-1"))
    await writer.drain()
    return WebSocket(
        reader,
        writer,
        role="server",
        subprotocol=chosen,
        path=target,
        request_headers=headers,
        max_message_bytes=max_message_bytes,
    )


async def _reject(writer: asyncio.StreamWriter, status: int, phrase: str, extra: str = "") -> None:
    body = f"{status} {phrase}\n".encode("utf-8")
    try:
        writer.write(
            (
                f"HTTP/1.1 {status} {phrase}\r\n"
                f"{extra}"
                "Connection: close\r\n"
                "Content-Type: text/plain\r\n"
                f"Content-Length: {len(body)}\r\n\r\n"
            ).encode("latin-1")
            + body
        )
        await writer.drain()
        writer.close()
    except (ConnectionResetError, BrokenPipeError):
        pass


async def connect(
    url: str,
    *,
    subprotocols: Sequence[str] = ("ocpp2.0.1",),
    extra_headers: dict[str, str] | None = None,
    timeout: float = 10.0,
    max_message_bytes: int = DEFAULT_MAX_MESSAGE_BYTES,
    ssl_context=None,
    server_hostname: str | None = None,
) -> WebSocket:
    """Open a client connection to a ws:// or wss:// URL.

    ``ssl_context`` may be given for a ws:// URL too, which is how the
    charge point is told to speak TLS on a listener whose URL the case owns.
    """
    parts = urlsplit(url)
    if parts.scheme not in ("ws", "wss"):
        raise HandshakeError(f"only ws:// and wss:// URLs are supported, got {url!r}")
    host = parts.hostname or "127.0.0.1"
    port = parts.port or (443 if parts.scheme == "wss" else 80)
    target = parts.path or "/"
    if parts.query:
        target += "?" + parts.query
    use_tls = ssl_context is not None or parts.scheme == "wss"
    reader, writer = await asyncio.wait_for(
        asyncio.open_connection(
            host,
            port,
            limit=max_message_bytes + 4096,
            ssl=ssl_context,
            server_hostname=(server_hostname or host) if use_tls else None,
        ),
        timeout=timeout,
    )
    key = base64.b64encode(os.urandom(16)).decode("ascii")
    lines = [
        f"GET {target} HTTP/1.1",
        f"Host: {host}:{port}",
        "Upgrade: websocket",
        "Connection: Upgrade",
        f"Sec-WebSocket-Key: {key}",
        "Sec-WebSocket-Version: 13",
        f"Sec-WebSocket-Protocol: {', '.join(subprotocols)}",
    ]
    for name, value in (extra_headers or {}).items():
        lines.append(f"{name}: {value}")
    writer.write(("\r\n".join(lines) + "\r\n\r\n").encode("latin-1"))
    await writer.drain()
    try:
        head = await asyncio.wait_for(_read_http_head(reader), timeout=timeout)
    except Exception:
        writer.close()
        raise
    status_line, _, rest = head.decode("latin-1").partition("\r\n")
    fields = status_line.split(" ", 2)
    if len(fields) < 2 or fields[1] != "101":
        writer.close()
        raise HandshakeError(f"server refused the upgrade: {status_line!r}", status=int(fields[1]) if len(fields) > 1 and fields[1].isdigit() else None)
    headers: dict[str, str] = {}
    for line in rest.split("\r\n"):
        if ":" in line:
            name, _, value = line.partition(":")
            headers[name.strip().lower()] = value.strip()
    if headers.get("sec-websocket-accept") != _accept_key(key):
        writer.close()
        raise HandshakeError("server returned a wrong Sec-WebSocket-Accept value")
    chosen = headers.get("sec-websocket-protocol")
    if chosen is None and subprotocols:
        writer.close()
        raise HandshakeError("server did not select a subprotocol")
    return WebSocket(
        reader,
        writer,
        role="client",
        subprotocol=chosen,
        path=target,
        request_headers=headers,
        max_message_bytes=max_message_bytes,
    )
