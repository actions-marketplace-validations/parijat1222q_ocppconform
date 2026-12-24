"""The CSMS peer for the OCPP 1.6J cases.

It answers the station's calls with defaults a conforming CSMS would send, lets a
case override any answer, records every call in order, and can send the
CSMS-initiated requests a 1.6 case needs (RemoteStartTransaction, Reset,
ChangeAvailability, GetConfiguration and the rest).
"""

from __future__ import annotations

import asyncio

#: Seconds a teardown may take before the test moves on. See stop().
TEARDOWN_TIMEOUT = 2.0
from dataclasses import dataclass, field
from typing import Any, Callable

from . import rpc, tls, ws

OCPP16_SUBPROTOCOL = "ocpp1.6"


@dataclass
class Csms16Config:
    boot_status: str = "Accepted"
    boot_interval: int = 300
    id_tag_status: str = "Accepted"
    parent_id_tag: str | None = None
    call_timeout: float = 5.0
    #: When set, the CSMS rejects a handshake without these credentials.
    require_basic_auth: bool = False
    basic_auth_password: str | None = None
    #: Answer the n-th call of an action with this payload instead. Keyed by action.
    subprotocols: tuple[str, ...] = (OCPP16_SUBPROTOCOL,)


class MockCSMS16:
    """A WebSocket server that speaks 1.6J and can be scripted per action."""

    def __init__(
        self,
        config: Csms16Config | None = None,
        *,
        host: str = "127.0.0.1",
        port: int = 0,
        tls_options: "tls.ServerOptions | None" = None,
    ) -> None:
        self.cfg = config or Csms16Config()
        self.tls_options = tls_options
        self.host = host
        self.requested_port = port
        self.port: int | None = None
        self.server: asyncio.AbstractServer | None = None
        self.session: _Session16 | None = None
        self.connected = asyncio.Event()
        #: Every CALL the station sent: action, payload, the answer we gave.
        self.calls: list[dict[str, Any]] = []
        #: The requests this CSMS made to the station and the answers it got, so the schema
        #: check sees both directions rather than only what the station volunteered.
        self.requests: list[dict[str, Any]] = []
        #: Per-action overrides: a payload, a callable taking the payload, or an Exception.
        self.overrides: dict[str, Any] = {}
        #: Handlers for inbound CALLs from the station, replacing the defaults.
        self.handlers: dict[str, Callable[[dict[str, Any]], Any]] = {}
        #: Handshakes that arrived without the credentials this CSMS requires.
        self.auth_failures: list[dict[str, str]] = []
        #: Every connection the CSMS accepted, in order, with the profile it came in on.
        self.connections: list[dict[str, Any]] = []
        #: Connections that failed the WebSocket handshake, such as TLS to a plain listener.
        self.rejected_handshakes = 0

    # ------------------------------------------------------------- lifecycle
    @property
    def url(self) -> str:
        if self.port is None:
            raise RuntimeError("the mock CSMS has not started")
        scheme = "wss" if self.tls_options is not None else "ws"
        return f"{scheme}://{self.host}:{self.port}/CP001"

    async def start(self) -> "MockCSMS16":
        context = tls.server_context(self.tls_options) if self.tls_options is not None else None
        self.server = await asyncio.start_server(self._accept, self.host, self.requested_port, ssl=context)
        sockets = self.server.sockets or []
        self.port = sockets[0].getsockname()[1] if sockets else self.requested_port
        return self

    @property
    def tls_connections(self) -> int:
        """How many connections arrived over TLS, which is what profile 2 and 3 mean."""
        return sum(1 for connection in self.connections if connection["tls"])

    async def restart(self, tls_options: "tls.ServerOptions | None" = None) -> None:
        """Move the listener to another security profile, keeping the same port.

        The station's URL stays valid, so the only thing that changes for it is the
        profile it has to speak to get back on the wire.
        """
        self.tls_options = tls_options
        await self.stop()
        self.requested_port = self.port or self.requested_port
        self.server = None
        self.session = None
        self.connected.clear()
        await self.start()

    async def stop(self) -> None:
        if self.session is not None:
            await self.session.close()
        if self.server is not None:
            self.server.close()
            # Python 3.12 changed Server.wait_closed() to wait until every handler has
            # finished, where before it returned as soon as the listening socket was
            # closed. A handler still parked on a connection that never reported its
            # close therefore made teardown wait for ever, outside the per-case timeout
            # in runner16, and the whole 1.6 sweep sat there: that is the 40-minute
            # cancellation in the nightly on 3.12 and 3.13. The listening socket is
            # closed either way, so teardown gets a budget instead of an unbounded wait.
            try:
                await asyncio.wait_for(self.server.wait_closed(), TEARDOWN_TIMEOUT)
            except (asyncio.TimeoutError, Exception):  # noqa: BLE001 - teardown must not raise
                pass

    async def _accept(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            socket = await ws.accept(reader, writer, subprotocols=self.cfg.subprotocols)
        except ws.HandshakeError:
            self.rejected_handshakes += 1
            writer.close()
            return
        if self.cfg.require_basic_auth and not self._basic_auth_ok(socket):
            self.auth_failures.append(dict(socket.request_headers))
            await socket.close(1008, "Unauthorized")
            return
        session = _Session16(socket, self)
        self.connections.append({"tls": socket.tls is not None})
        self.session = session
        self.connected.set()
        try:
            await session.peer.closed.wait()
        except asyncio.CancelledError:
            raise
        finally:
            # The link is what `connected` and `session` report, so both are cleared when the
            # socket goes. Leaving them set told a reconnect that the station was back when it
            # was not, and a case went on against a station that had dropped.
            if self.session is session:
                self.session = None
                self.connected.clear()

    def _basic_auth_ok(self, socket: ws.WebSocket) -> bool:
        import base64

        header = (socket.request_headers or {}).get("authorization", "")
        if not header.lower().startswith("basic "):
            return False
        try:
            decoded = base64.b64decode(header.split(None, 1)[1]).decode()
        except Exception:  # noqa: BLE001 - a malformed header is a failed handshake, not a crash
            return False
        username, _, password = decoded.partition(":")
        return bool(username) and password == (self.cfg.basic_auth_password or "")

    # ------------------------------------------------------------- scripting
    def set_override(self, action: str, answer: Any) -> None:
        """Answer the next call of ``action`` with ``answer`` instead of the default."""
        self.overrides[action] = answer

    def clear_overrides(self) -> None:
        self.overrides.clear()

    def on(self, action: str, handler: Callable[[dict[str, Any]], Any]) -> None:
        """Handle an inbound call from the station with ``handler``."""
        self.handlers[action] = handler

    async def answer(self, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        override = self.overrides.get(action)
        if override is not None:
            if isinstance(override, Exception):
                raise override
            if callable(override):
                result = override(payload)
                if asyncio.iscoroutine(result):
                    result = await result
                return result
            return dict(override)
        handler = self.handlers.get(action)
        if handler is not None:
            result = handler(payload)
            if asyncio.iscoroutine(result):
                result = await result
            return result
        return self._default_answer(action, payload)

    def _default_answer(self, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        if action == "BootNotification":
            return {"status": self.cfg.boot_status, "currentTime": _now(), "interval": self.cfg.boot_interval}
        if action == "Heartbeat":
            return {"currentTime": _now()}
        if action == "StatusNotification":
            return {}
        if action == "Authorize":
            info: dict[str, Any] = {"status": self.cfg.id_tag_status}
            # parentIdTag is optional, and null is not a value the 1.6 schema allows: a
            # station reading the answer is entitled to see a string or nothing at all.
            if self.cfg.parent_id_tag is not None:
                info["parentIdTag"] = self.cfg.parent_id_tag
            return {"idTagInfo": info}
        if action == "StartTransaction":
            status = self.cfg.id_tag_status
            return {"transactionId": 1 if status == "Accepted" else 0, "idTagInfo": {"status": status}}
        if action == "StopTransaction":
            return {"idTagInfo": {"status": "Accepted"}}
        if action == "MeterValues":
            return {}
        if action == "DataTransfer":
            return {"status": "Accepted"}
        return {}

    # ------------------------------------------------------------ CSMS -> CP
    async def request(
        self, action: str, payload: dict[str, Any] | None = None, *, wait: float | None = None
    ) -> dict[str, Any]:
        if self.session is None:
            # A station that rebooted or lost power is dialling back in while a case is still
            # running, and a CSMS that raised at once made that a failure of the case rather
            # than a reconnect. The wait is bounded by the call timeout, and a station that
            # never comes back is still an error.
            timeout = self.cfg.call_timeout if wait is None else wait
            deadline = asyncio.get_running_loop().time() + max(0.0, timeout)
            while self.session is None:
                if asyncio.get_running_loop().time() >= deadline:
                    raise RuntimeError("no charge point is connected")
                await asyncio.sleep(0.02)
        record: dict[str, Any] = {"action": action, "payload": payload or {}, "response": None}
        self.requests.append(record)
        response = await self.session.peer.call(action, payload or {})
        record["response"] = response
        return response

    async def wait_for_calls(self, action: str, count: int = 1, timeout: float = 5.0) -> list[dict[str, Any]]:
        """Wait until ``count`` calls of ``action`` have arrived, then return them."""
        deadline = asyncio.get_running_loop().time() + timeout
        while True:
            found = self.calls_of(action)
            if len(found) >= count:
                return found
            if asyncio.get_running_loop().time() >= deadline:
                raise TimeoutError(f"{len(found)} of {count} {action} call(s) arrived within {timeout}s")
            await asyncio.sleep(0.01)

    def calls_of(self, action: str) -> list[dict[str, Any]]:
        return [call for call in self.calls if call["action"] == action]

    def last(self, action: str) -> dict[str, Any] | None:
        found = self.calls_of(action)
        return found[-1] if found else None


class _Session16:
    """One connected charge point, with its own RPC peer."""

    def __init__(self, socket: ws.WebSocket, csms: MockCSMS16) -> None:
        self.socket = socket
        self.csms = csms
        self.peer = rpc.RpcPeer(socket, name="csms16", call_timeout=csms.cfg.call_timeout)
        self.peer.on_call_any(self._handle)
        self.peer.start()

    async def _handle(self, call: rpc.Call) -> dict[str, Any]:
        payload = call.payload or {}
        try:
            answer = await self.csms.answer(call.action, payload)
        except rpc.CallErrorResponse as exc:
            self.csms.calls.append({"action": call.action, "payload": payload, "error": exc.code})
            raise
        self.csms.calls.append({"action": call.action, "payload": payload, "response": answer})
        return answer

    async def close(self) -> None:
        await self.peer.close()
        await self.socket.close()


def _now() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
