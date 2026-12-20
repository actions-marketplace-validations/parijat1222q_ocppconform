"""Mock CSMS: the test driver that talks to the charge point under test.

The mock CSMS is a WebSocket server.  The charge point under test connects to
it, as a real charge point connects to a real CSMS.  Every frame in both
directions is recorded, so a case can assert on the wire traffic it caused.

A run may need more than one listener: a security-profile upgrade reconnects to
a second address, a certificate case needs a listener that presents a bad
certificate first, and an offline case needs the listener to disappear and come
back.  All listeners of one :class:`MockCSMS` share the trace and the response
policy, so a case sees one continuous story.
"""

from __future__ import annotations

import asyncio

#: Seconds a teardown may take before the test moves on.
TEARDOWN_TIMEOUT = 2.0
import errno
import socket
import base64
import ssl
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

from . import OCPP_SUBPROTOCOL, rpc, tls, ws
from .trace import Trace

CHARGING_STATION_ACTIONS = (
    "Authorize",
    "NotifyAllowedEnergyTransfer",
    "NotifyWebPaymentStarted",
    "UpdateDynamicSchedule",
    "BootNotification",
    "Heartbeat",
    "StatusNotification",
    "TransactionEvent",
    # Both are messages a station is entitled to send, and answering either with
    # NotImplemented refuses a message the document requires the CSMS to accept. They were
    # missing from this list, so the peer had no handler and the fallback refused them.
    "NotifyDisplayMessages",
    "NotifyCustomerInformation",
    "MeterValues",
    "NotifyEvent",
    "NotifyReport",
    "NotifyMonitoringReport",
    "SecurityEventNotification",
    "SignCertificate",
    "LogStatusNotification",
    "FirmwareStatusNotification",
    "GetCertificateStatus",
    "Get15118EVCertificate",
    "DataTransfer",
    "ClearedChargingLimit",
    "CostUpdated",
    "PublishFirmwareStatusNotification",
    "ReportChargingProfiles",
    "NotifyEVChargingNeeds",
    "NotifyEVChargingSchedule",
    "ReservationStatusUpdate",
    "PullDynamicScheduleUpdate",
    # 2.1 additions: messages a 2.1 station sends that 2.0.1 does not have.
    "NotifyChargingLimit",
    "NotifyPriorityCharging",
    "NotifySettlement",
    "NotifyDERAlarm",
    "NotifyDERStartStop",
    "ReportDERControl",
    "VatNumberValidation",
    "ChangeTransactionTariff",
    "ClearVariableMonitoring",
    "OpenPeriodicEventStream",
    "ClosePeriodicEventStream",
    "NotifyPeriodicEventStream",
)

ResponseSpec = dict | Callable[[rpc.Call], Awaitable[dict]] | rpc.CallErrorResponse


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class BasicAuthCheck:
    """Result of validating the HTTP Basic Authorization header (security profile 1)."""

    present: bool = False
    scheme_ok: bool = False
    username: str | None = None
    password: str | None = None
    username_matches_identity: bool = False
    password_length_ok: bool = False
    charset_ok: bool = False
    raw: str | None = None

    @property
    def ok(self) -> bool:
        return all(
            (
                self.present,
                self.scheme_ok,
                self.username_matches_identity,
                self.password_length_ok,
                self.charset_ok,
            )
        )


IDENTIFIER_CHARS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.~!*'()@%+")


def check_basic_auth(header: str | None, identity: str, expected_password: str | None = None) -> BasicAuthCheck:
    check = BasicAuthCheck(raw=header)
    if not header:
        return check
    check.present = True
    scheme, _, encoded = header.partition(" ")
    check.scheme_ok = scheme.lower() == "basic" and bool(encoded)
    if not check.scheme_ok:
        return check
    try:
        decoded = base64.b64decode(encoded).decode("utf-8")
    except Exception:
        return check
    username, _, password = decoded.partition(":")
    check.username = username
    check.password = password
    check.username_matches_identity = username == identity
    check.password_length_ok = 16 <= len(password) <= 40
    check.charset_ok = bool(password) and set(password) <= IDENTIFIER_CHARS
    if expected_password is not None:
        check.username_matches_identity = check.username_matches_identity and password == expected_password
    return check


@dataclass
class CsmsConfig:
    boot_status: str = "Accepted"
    boot_interval: int = 300
    valid_id_token: str = "04A1B2C3D4E5F6"
    transaction_id_token_status: str = "Accepted"
    #: Tokens the CSMS answers with NoCredit, as a prepaid card without credit (C03).
    no_credit_tokens: tuple[str, ...] = ()
    call_timeout: float = 5.0
    subprotocols: tuple[str, ...] = (OCPP_SUBPROTOCOL,)
    require_basic_auth: bool = False
    basic_auth_password: str | None = None


class Session:
    """One connected charge point."""

    def __init__(self, socket: ws.WebSocket, csms: "MockCSMS", listener: "Listener | None" = None) -> None:
        self.ws = socket
        self.csms = csms
        self.listener = listener
        self.identity = socket.path.strip("/")
        self.subprotocol = socket.subprotocol
        self.tls = socket.tls
        self.server_certificate = _listener_certificate(listener)
        self.connected_at = utc_now()
        self.basic_auth = check_basic_auth(
            socket.request_headers.get("authorization"), self.identity, csms.cfg.basic_auth_password
        )
        self.handshake_headers = dict(socket.request_headers)
        self.overrides: dict[str, deque] = defaultdict(deque)
        self.defaults: dict[str, ResponseSpec] = {}
        self.ignored: dict[str, int] = defaultdict(int)
        self.forced_errors: dict[str, deque] = defaultdict(deque)
        self.calls: list[rpc.Call] = []
        self.peer = rpc.RpcPeer(
            socket,
            name=f"csms:{self.identity}",
            call_timeout=csms.cfg.call_timeout,
            on_frame=self._on_frame,
            on_violation=self._on_violation,
        )
        for action in CHARGING_STATION_ACTIONS:
            self.peer.on_call(action, self._handle)
        self.peer.start()

    def _on_frame(self, direction: str, message: rpc.Message) -> None:
        self.csms.trace.record("csms->cp" if direction == "out" else "cp->csms", message)
        if direction != "out" and isinstance(message, rpc.Call):
            # The record of what the station sent is what every wire-derived answer is built
            # on, and it used to hold only the actions this CSMS had a handler for:
            # NotifyDisplayMessages and NotifyCustomerInformation were answered without ever
            # reaching it, so a case reading the record saw nothing where the station had
            # spoken. The handler still records its own calls; this catches the rest.
            if not any(existing.unique_id == message.unique_id for existing in self.calls):
                self.calls.append(message)

    def _on_violation(self, violation: rpc.RpcViolation) -> None:
        """Keep a response that answered no request this CSMS was waiting for."""
        self.csms.protocol_violations.append({"identity": self.identity, **violation.as_dict()})

    @property
    def client_certificate(self):
        return self.tls.peer_certificate if self.tls else None

    # -------------------------------------------------------------- responses
    def override_next(self, action: str, response: ResponseSpec) -> None:
        self.overrides[action].append(response)

    def set_default(self, action: str, response: ResponseSpec) -> None:
        self.defaults[action] = response
        # Survives a reconnect: a scripted response is a property of the CSMS,
        # not of one socket.
        self.csms.global_defaults[action] = response

    def on_next(self, action: str, hook) -> None:
        """Run ``hook`` inside the next handling of ``action``, before answering it."""
        self.csms.global_after_hooks.setdefault(action, deque()).append(hook)

    def ignore_next(self, action: str, count: int = 1) -> None:
        """Receive ``count`` requests of ``action`` and never answer them."""
        self.ignored[action] += count

    def error_next(self, action: str, count: int = 1, code: str = "InternalError", description: str = "injected") -> None:
        for _ in range(count):
            self.forced_errors[action].append(rpc.CallErrorResponse(code, description))

    async def _handle(self, call: rpc.Call) -> dict | None:
        self.calls.append(call)
        if self.ignored[call.action] > 0:
            self.ignored[call.action] -= 1
            # Never answered: the charge point has to time out and retry on its own.
            # Returning is what leaves the request unanswered. Raising RpcTimeout here
            # reached the peer's catch-all, which put CALLERROR(InternalError) on the
            # wire: the station was told the CSMS had failed instead of being left to
            # time out, and a station that gives up on an error never retries.
            return None
        if self.forced_errors[call.action]:
            injected = self.forced_errors[call.action].popleft()
            # A CALLERROR that answers a fault this suite injected is the fault working, not
            # the CSMS refusing a message it had to answer. The injection machinery is what
            # knows the difference, so it records the request and the judgement asks it.
            self.csms.injected_refusals.add(call.unique_id)
            raise injected
        response: ResponseSpec | None = None
        hook = None
        if self.csms.global_after_hooks.get(call.action):
            hook = self.csms.global_after_hooks[call.action].popleft()
        if self.overrides[call.action]:
            response = self.overrides[call.action].popleft()
        elif call.action in self.defaults:
            response = self.defaults[call.action]
        elif call.action in self.csms.global_defaults:
            response = self.csms.global_defaults[call.action]
        else:
            response = self._policy(call)
        if callable(response) and not isinstance(response, rpc.CallErrorResponse):
            response = await response(call)
        if isinstance(response, rpc.CallErrorResponse):
            raise response
        if hook is not None:
            # Runs while the charge point still waits for this answer, so the
            # station cannot get on with anything else first.
            await hook()
        return self.csms.faults.mutate_response(call.action, response or {})

    def _policy(self, call: rpc.Call) -> ResponseSpec:
        cfg = self.csms.cfg
        if call.action == "BootNotification":
            return {"status": cfg.boot_status, "interval": cfg.boot_interval, "currentTime": utc_now()}
        if call.action == "Heartbeat":
            return {"currentTime": utc_now()}
        if call.action in (
            "StatusNotification",
            "NotifyEvent",
            "NotifyReport",
            "MeterValues",
            "SecurityEventNotification",
            "ReservationStatusUpdate",
        ):
            return {}
        if call.action == "Authorize":
            token = (call.payload.get("idToken") or {}).get("idToken")
            if token in cfg.no_credit_tokens:
                return {
                    "idTokenInfo": {"status": "NoCredit", "cacheExpiryDateTime": utc_now()}
                }
            status = "Accepted" if token == cfg.valid_id_token else "Invalid"
            return {"idTokenInfo": {"status": status}}
        if call.action == "TransactionEvent":
            if call.payload.get("idToken"):
                return {"idTokenInfo": {"status": cfg.transaction_id_token_status}}
            return {}
        if call.action == "SignCertificate":
            return {"status": "Accepted"}
        if call.action == "LogStatusNotification":
            return {}
        if call.action == "FirmwareStatusNotification":
            return {}
        if call.action == "DataTransfer":
            return {"status": "Accepted"}
        if call.action == "ReportChargingProfiles":
            return {}
        if call.action in ("NotifySettlement", "NotifyDERAlarm", "NotifyDERStartStop", "ReportDERControl"):
            return {}
        if call.action in ("OpenPeriodicEventStream", "ClosePeriodicEventStream"):
            return {"status": "Accepted"}
        if call.action == "NotifyPeriodicEventStream":
            return {}
        if call.action == "VatNumberValidation":
            return {"status": "Accepted"}
        if call.action in ("NotifyEVChargingNeeds", "NotifyEVChargingSchedule"):
            return {"status": "Accepted"}
        if call.action == "PullDynamicScheduleUpdate":
            # The station asked for the current setpoint of a dynamic schedule.
            return {"status": "Accepted", "scheduleUpdate": {"limit": 6.0}}
        if call.action in (
            # Messages a station may send whose response the document leaves empty. An answer
            # is required and there is nothing to put in it, so it is answered with nothing
            # rather than refused: a CALLERROR for one of these fails a conformant station.
            "ClearedChargingLimit",
            "CostUpdated",
            "NotifyChargingLimit",
            "NotifyMonitoringReport",
            "NotifyPriorityCharging",
            "NotifyWebPaymentStarted",
            "PublishFirmwareStatusNotification",
        ):
            return {}
        # Messages a station may send whose response carries fields. None of these is answered
        # with an invented value: a CSMS with no certificate authority says so in the status the
        # document defines, because a fabricated certificate would pass a check and look right.
        if call.action == "Get15118EVCertificate":
            # status and exiResponse are both required. There is no certificate to hand out, so
            # the status says Failed and the response body is empty: an empty string satisfies
            # the schema, which sets no minimum length.
            return {"status": "Failed", "exiResponse": ""}
        if call.action == "GetCertificateStatus":
            return {"status": "Failed"}
        if call.action == "ChangeTransactionTariff":
            return {"status": "Rejected"}
        if call.action == "NotifyAllowedEnergyTransfer":
            return {"status": "Rejected"}
        if call.action == "UpdateDynamicSchedule":
            return {"status": "Rejected"}
        if call.action == "ClearVariableMonitoring":
            wanted = (call.payload or {}).get("clearMonitoringId") or []
            return {
                "clearMonitoringResult": [
                    {"status": "NotFound", "id": monitor_id} for monitor_id in wanted
                ]
                or [{"status": "NotFound", "id": 0}]
            }
        if call.action in ("NotifyDisplayMessages", "NotifyCustomerInformation"):
            # Both are messages a station is entitled to send, and the CSMS answers them with
            # an empty CALLRESULT. Refusing either with NotImplemented would fail a conformant
            # station for a message the document requires the CSMS to accept.
            return {}
        return rpc.CallErrorResponse("NotImplemented", f"Action {call.action} is not implemented")

    # ------------------------------------------------------------------ calls
    async def call(self, action: str, payload: dict | None = None, *, timeout: float | None = None) -> dict:
        return await self.peer.call(action, payload, timeout=timeout)

    async def wait_call(self, action: str, *, timeout: float | None = None) -> rpc.Call:
        return await self.peer.wait_call(action, timeout=timeout)

    async def send_raw(self, text: str) -> None:
        await self.peer.send_raw(text)

    def reset_script(self) -> None:
        """Drop overrides and defaults, and drain queued calls, between cases."""
        self.overrides.clear()
        self.defaults.clear()
        self.ignored.clear()
        self.forced_errors.clear()
        for action in list(self.peer._queues):
            self.peer.drain_queue(action)


def _listener_certificate(listener: "Listener | None"):
    if listener is None or listener.tls_options is None:
        return None
    try:
        from . import x509

        return x509.first_certificate((tls.CERT_DIR / listener.tls_options.cert).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


@dataclass
class Listener:
    """One bound TCP listener of the mock CSMS."""

    host: str
    port: int
    url: str
    tls_options: tls.ServerOptions | None = None
    legacy: bool = False
    server: asyncio.AbstractServer | None = None
    alert_server: tls.ProtocolVersionAlertServer | None = None
    #: True while the listener is "down": the socket stays bound, connections are dropped.
    #:
    #: A listener that a case takes away has to come back on the same port: the station
    #: reconnects to the URL it was given, so a new port is a different server to it. A
    #: closed port is free for anyone to take, and under concurrency another suite's
    #: ephemeral bind does take it, after which the reopen fails with EADDRINUSE and the
    #: case dies of a port clash rather than of anything the station did. Closing the socket
    #: and holding the port some other way does not work either: SO_REUSEADDR lets a second
    #: socket bind a port that is bound but not listening. So the socket is not closed at
    #: all - it stays bound and every connection on it is dropped at once, which is what a
    #: station sees from a listener that is not there.
    down: bool = False


class MockCSMS:
    """WebSocket server plus scriptable responses for one charge point."""

    def __init__(
        self,
        config: CsmsConfig | None = None,
        *,
        host: str = "127.0.0.1",
        port: int = 0,
        tls_options: tls.ServerOptions | None = None,
        faults=None,
    ) -> None:
        self.cfg = config or CsmsConfig()
        self.host = host
        self.requested_port = port
        self.default_tls = tls_options
        self.port: int | None = None
        self.url: str | None = None
        self.trace = Trace()
        self.session: Session | None = None
        self.sessions: list[Session] = []
        #: Response scripts that outlive a socket (a reconnect makes a new Session).
        self.global_defaults: dict[str, ResponseSpec] = {}
        #: Callbacks that run inside the handling of a call, before it is answered.
        self.global_after_hooks: dict[str, deque] = {}
        self.handshake_failures: list[str] = []
        #: Requests whose CALLERROR this suite injected on purpose: answering one is the
        #: fault working, not a refusal of a message the CSMS had to answer.
        self.injected_refusals: set[str] = set()
        #: When each refused connection attempt arrived, on the loop clock. A station backing
        #: off leaves these at growing intervals, and that is what a case can measure.
        self.refused_attempts: list[float] = []
        #: Upgrades refused for missing or wrong HTTP Basic credentials (profile 1).
        self.auth_failures: list[dict] = []
        #: CALLRESULT/CALLERROR frames that answered no request: unsolicited, duplicate
        #: or late, with the uniqueId and action that make the three tellable apart.
        self.protocol_violations: list[dict] = []
        self.listeners: list[Listener] = []
        self.faults = faults if faults is not None else _NO_FAULTS
        self._connected = asyncio.Event()
        self._connection_count = 0

    # -------------------------------------------------------------- listeners
    async def start(self) -> "MockCSMS":
        listener = await self.add_listener(port=self.requested_port, tls_options=self.default_tls)
        self.port = listener.port
        self.url = listener.url
        return self

    async def add_listener(
        self,
        *,
        port: int = 0,
        tls_options: tls.ServerOptions | None = None,
        legacy_protocols: bool = False,
    ) -> Listener:
        """Bind another listener; all listeners share the trace and the policy."""
        if legacy_protocols:
            alert = tls.ProtocolVersionAlertServer(self.host)
            await alert.start()
            listener = Listener(
                host=self.host,
                port=alert.port,
                url=alert.url,
                tls_options=None,
                legacy=True,
                alert_server=alert,
            )
            self.listeners.append(listener)
            return listener
        context: ssl.SSLContext | None = None
        if tls_options is not None:
            context = tls.server_context(tls_options)
        server = await self._bind(self._accept, port, context)
        actual_port = server.sockets[0].getsockname()[1]
        scheme = "wss" if tls_options is not None else "ws"
        listener = Listener(
            host=self.host,
            port=actual_port,
            url=f"{scheme}://{self.host}:{actual_port}",
            tls_options=tls_options,
            server=server,
        )
        self.listeners.append(listener)
        return listener

    async def _bind(self, handler, port: int, context) -> asyncio.AbstractServer:
        """Bind a listener, retrying on a port the system says is taken.

        A port the operating system handed out can still be in use by a socket that
        is closing, and a CI run must not fail because of that. When the caller asked
        for a port of its own, the same port is tried again; otherwise a fresh
        ephemeral port is taken, which is always free.
        """
        attempts = 40
        for attempt in range(attempts):
            try:
                return await asyncio.start_server(handler, self.host, port, ssl=context)
            except OSError as exc:
                if exc.errno != errno.EADDRINUSE or attempt + 1 == attempts:
                    raise
                # A port a case asked for can be held by a socket another case is
                # still closing; the wait grows, then stays capped, so a busy run
                # waits its turn instead of failing.
                await asyncio.sleep(min(0.05 * (attempt + 1), 0.25))
        raise AssertionError("unreachable")

    async def close_listener(self, listener: Listener, *, release: bool = False) -> None:
        """Take the listener down: connections on it are dropped, the port stays ours.

        ``release`` closes the socket for good, which is what the end of a run needs; a case
        that takes a listener away and brings it back keeps the socket so the port cannot be
        taken by another suite in the gap.
        """
        if not release:
            listener.down = True
            return
        if listener.server is not None:
            listener.server.close()
            try:
                # Bounded for the reason given in csms16.stop(): from 3.12 this waits
                # for every handler, and a handler that never finishes is a hang the
                # case timeout cannot see.
                await asyncio.wait_for(listener.server.wait_closed(), TEARDOWN_TIMEOUT)
            except Exception:  # noqa: BLE001
                pass
            listener.server = None
        if listener.alert_server is not None:
            await listener.alert_server.stop()
            listener.alert_server = None


    async def reopen_listener(self, listener: Listener) -> Listener:
        """Bring the listener back up, after :meth:`close_listener`.

        The socket was never closed, so this only stops dropping connections: the port, the
        URL and the certificate are the ones the station already knows.
        """
        if listener.legacy:
            return await self.add_listener(legacy_protocols=True)
        listener.down = False
        if listener.server is not None:
            return listener
        context = tls.server_context(listener.tls_options) if listener.tls_options is not None else None
        # Through the bind path, so a port another case has not released yet is
        # retried rather than ending the case with EADDRINUSE.
        listener.server = await self._bind(self._accept, listener.port, context)
        listener.port = listener.server.sockets[0].getsockname()[1]
        listener.url = listener.url.split("://")[0] + f"://{listener.host}:{listener.port}"
        return listener

    async def _accept(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        listener = self._listener_for(writer)
        if listener is not None and listener.down:
            # The listener is down: the station gets a closed connection, not a handshake,
            # exactly as it would from a server that is not running.
            #
            # The attempt is recorded, because a refused attempt is the only evidence a CSMS
            # can have about a station's backoff: with the socket closed there is nothing to
            # see at all, and a case that measures the wait has to measure it against these.
            self.refused_attempts.append(asyncio.get_running_loop().time())
            writer.close()
            return
        try:
            socket = await ws.accept(reader, writer, subprotocols=self.cfg.subprotocols)
        except ws.HandshakeError as exc:
            self.handshake_failures.append(str(exc))
            try:
                writer.close()
            except Exception:  # noqa: BLE001
                pass
            return
        session = Session(socket, self, listener)
        if self.cfg.require_basic_auth and not session.basic_auth.ok:
            # Security profile 1: the CSMS authenticates the upgrade. Without this the
            # mock took any station, so a station that sent no credentials at all still
            # got a session and every case after it passed.
            self.auth_failures.append(
                {"path": socket.path, "authorization": socket.request_headers.get("authorization")}
            )
            try:
                await socket.close(1008, "Unauthorized")
            except Exception:  # noqa: BLE001
                pass
            return
        self.session = session
        self.sessions.append(session)
        self._connection_count += 1
        self._connected.set()
        try:
            await session.peer.closed.wait()
        except asyncio.CancelledError:
            raise

    def _listener_for(self, writer: asyncio.StreamWriter) -> Listener | None:
        try:
            port = writer.get_extra_info("sockname")[1]
        except Exception:  # noqa: BLE001
            return None
        return next((item for item in self.listeners if item.port == port), None)

    async def wait_for_cp(self, timeout: float = 10.0, *, after: int | None = None) -> Session:
        """Wait for a charge point to connect (optionally a *new* connection)."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        target = (after or 0) + 1
        while self._connection_count < target:
            remaining = deadline - loop.time()
            if remaining <= 0:
                raise asyncio.TimeoutError(f"no charge point connected within {timeout}s")
            self._connected.clear()
            try:
                await asyncio.wait_for(self._connected.wait(), remaining)
            except asyncio.TimeoutError:
                continue
        assert self.session is not None
        return self.session

    @property
    def connection_count(self) -> int:
        return self._connection_count

    def url_for(self, identity: str, listener: Listener | None = None) -> str:
        base = (listener.url if listener else self.url) or ""
        return f"{base}/{identity}"

    async def stop(self) -> None:
        if self.session:
            await self.session.peer.close()
        for listener in self.listeners:
            # The run is over, so the socket is closed and the port goes back to the system.
            await self.close_listener(listener, release=True)
        self.listeners.clear()

    # ------------------------------------------------------ connection control
    async def drop_connection(self) -> None:
        """Close the charge point's socket, the way a network outage would."""
        if self.session is not None:
            await self.session.peer.close()

    async def go_away(self, listener: Listener | None = None) -> None:
        """Close the connection *and* stop listening: a reconnect must fail."""
        listener = listener or (self.listeners[0] if self.listeners else None)
        await self.drop_connection()
        if listener is not None:
            await self.close_listener(listener)

    async def come_back(self, listener: Listener | None = None) -> Listener:
        listener = listener or (self.listeners[0] if self.listeners else None)
        if listener is None:
            raise RuntimeError("no listener to reopen")
        return await self.reopen_listener(listener)

    # convenience passthroughs (valid only once a CP is connected)
    def _session(self) -> Session:
        if self.session is None:
            raise RuntimeError("no charge point connected yet")
        return self.session

    def override_next(self, action: str, response: ResponseSpec) -> None:
        self._session().override_next(action, response)

    def set_default(self, action: str, response: ResponseSpec) -> None:
        self._session().set_default(action, response)

    def on_next(self, action: str, hook) -> None:
        self.global_after_hooks.setdefault(action, deque()).append(hook)

    def ignore_next(self, action: str, count: int = 1) -> None:
        self._session().ignore_next(action, count)

    def error_next(self, action: str, count: int = 1, code: str = "InternalError") -> None:
        self._session().error_next(action, count, code)

    async def call(self, action: str, payload: dict | None = None, *, timeout: float | None = None) -> dict:
        return await self._session().call(action, payload, timeout=timeout)

    async def wait_call(self, action: str, *, timeout: float | None = None) -> rpc.Call:
        return await self._session().wait_call(action, timeout=timeout)

    def drain(self, action: str) -> list[rpc.Call]:
        return self._session().peer.drain_queue(action)

    async def send_raw(self, text: str) -> None:
        await self._session().send_raw(text)

    def reset_script(self) -> None:
        self.global_defaults.clear()
        self.global_after_hooks.clear()
        if self.session is not None:
            self._session().reset_script()


class _NoFaults:
    def mutate_response(self, action: str, payload: dict) -> dict:
        return payload


_NO_FAULTS = _NoFaults()
