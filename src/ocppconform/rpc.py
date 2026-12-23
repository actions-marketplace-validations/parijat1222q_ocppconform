"""OCPP-J RPC framework: CALL / CALLRESULT / CALLERROR over a WebSocket.

Implements the message layer of OCPP 2.0.1 Part 4 (OCPP-J) that the suite needs:
frame encoding, unique-id correlation, request timeouts, the defined error codes,
and a peer object that both the mock CSMS and the reference charge point use.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from . import ws as wsmod

CALL = 2
CALL_RESULT = 3
CALL_ERROR = 4
#: OCPP 2.1 Part 4 section 4.1.3 adds two message types: an error answer to a CALLRESULT,
#: and a one-way message that is never answered. A 2.1 station may use either, so a peer
#: that only knows 2, 3 and 4 reads a conformant frame as a protocol error.
CALL_RESULT_ERROR = 5
SEND = 6

MESSAGE_TYPE_NAMES = {
    CALL: "CALL",
    CALL_RESULT: "CALLRESULT",
    CALL_ERROR: "CALLERROR",
    CALL_RESULT_ERROR: "CALLRESULTERROR",
    SEND: "SEND",
}

# OCPP-J (Part 4) error codes.
ERROR_CODES = (
    "NotImplemented",
    "NotSupported",
    "InternalError",
    "ProtocolError",
    "SecurityError",
    # OCPP-J names this FormationViolation. FormatViolation is not a code the specification
    # defines; it is accepted here so an older peer's frame is read rather than rejected as
    # an unknown frame, which used to turn a correct CALLERROR into a suite error.
    "FormationViolation",
    "FormatViolation",
    "PropertyConstraintViolation",
    "OccurrenceConstraintViolation",
    "TypeConstraintViolation",
    "GenericError",
    "MessageTypeNotSupported",
    "RpcFrameworkError",
)

MAX_UNIQUE_ID_LENGTH = 36


class RpcError(Exception):
    """Transport or framework level problem."""


class FrameError(RpcError):
    """A received message was not a valid OCPP-J frame."""


class RpcTimeout(RpcError):
    """A request did not receive a response in time."""


class CallErrorResponse(Exception):
    """Raised when the peer answered a CALL with CALLERROR."""

    def __init__(self, code: str, description: str = "", details: Any = None) -> None:
        super().__init__(f"{code}: {description}")
        self.code = code
        self.description = description
        self.details = details


@dataclass
class Call:
    unique_id: str
    action: str
    payload: dict

    @property
    def message_type(self) -> int:
        return CALL

    def as_list(self) -> list:
        return [CALL, self.unique_id, self.action, self.payload]


@dataclass
class CallResult:
    unique_id: str
    payload: dict

    @property
    def message_type(self) -> int:
        return CALL_RESULT

    def as_list(self) -> list:
        return [CALL_RESULT, self.unique_id, self.payload]


@dataclass
class CallError:
    unique_id: str
    code: str
    description: str = ""
    details: Any = None

    @property
    def message_type(self) -> int:
        return CALL_ERROR

    @property
    def details_ok(self) -> bool:
        """OCPP-J gives errorDetails a JSON object: ``{}`` when there is nothing to add.

        A null or a string there is a wire violation the suite used to pass over, both
        when reading a station's CALLERROR and when sending its own.
        """
        return isinstance(self.details, dict)

    def as_list(self) -> list:
        return [CALL_ERROR, self.unique_id, self.code, self.description, self.details if self.details_ok else {}]


@dataclass
class CallResultError:
    """A CALLRESULTERROR (2.1): the sender could not process the response it was given."""

    unique_id: str
    code: str
    description: str = ""
    details: Any = None

    @property
    def message_type(self) -> int:
        return CALL_RESULT_ERROR

    def as_list(self) -> list:
        return [
            CALL_RESULT_ERROR,
            self.unique_id,
            self.code,
            self.description,
            self.details if isinstance(self.details, dict) else {},
        ]


@dataclass
class Send:
    """A SEND (2.1): a one-way message, never answered."""

    unique_id: str
    action: str
    payload: dict

    @property
    def message_type(self) -> int:
        return SEND

    def as_list(self) -> list:
        return [SEND, self.unique_id, self.action, self.payload]


Message = Call | CallResult | CallError | CallResultError | Send


def encode(message: Message) -> str:
    return json.dumps(message.as_list(), separators=(",", ":"))


def decode(text: str) -> Message:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise FrameError(f"payload is not JSON: {exc}") from exc
    if not isinstance(data, list):
        raise FrameError("an OCPP-J message must be a JSON array")
    if len(data) < 3:
        raise FrameError(f"an OCPP-J message needs at least 3 elements, got {len(data)}")
    message_type, unique_id = data[0], data[1]
    if not isinstance(message_type, int) or isinstance(message_type, bool):
        raise FrameError("message type must be an integer")
    if not isinstance(unique_id, str):
        raise FrameError("uniqueId must be a string")
    if len(unique_id) > MAX_UNIQUE_ID_LENGTH:
        raise FrameError(f"uniqueId longer than {MAX_UNIQUE_ID_LENGTH} characters")
    if message_type == CALL:
        if len(data) != 4:
            raise FrameError(f"CALL must have 4 elements, got {len(data)}")
        action, payload = data[2], data[3]
        if not isinstance(action, str) or not action:
            raise FrameError("CALL action must be a non-empty string")
        if not isinstance(payload, dict):
            raise FrameError("CALL payload must be a JSON object")
        return Call(unique_id, action, payload)
    if message_type == CALL_RESULT:
        if len(data) != 3:
            raise FrameError(f"CALLRESULT must have 3 elements, got {len(data)}")
        if not isinstance(data[2], dict):
            raise FrameError("CALLRESULT payload must be a JSON object")
        return CallResult(unique_id, data[2])
    if message_type == CALL_ERROR:
        if len(data) != 5:
            raise FrameError(f"CALLERROR must have 5 elements, got {len(data)}")
        code, description, details = data[2], data[3], data[4]
        if not isinstance(code, str) or code not in ERROR_CODES:
            raise FrameError(f"unknown CALLERROR code {code!r}")
        if not isinstance(description, str):
            raise FrameError("CALLERROR description must be a string")
        if not isinstance(details, dict):
            # OCPP-J gives errorDetails a JSON object, {} when there is nothing to add.
            # A null, a string or an array there was read without a look, so a case that
            # only asserts the error code passed over a malformed frame.
            raise FrameError(
                f"CALLERROR errorDetails must be a JSON object, got {type(details).__name__}"
            )
        return CallError(unique_id, code, description, details)
    if message_type == CALL_RESULT_ERROR:
        if len(data) != 5:
            raise FrameError(f"CALLRESULTERROR must have 5 elements, got {len(data)}")
        code, description, details = data[2], data[3], data[4]
        if not isinstance(code, str) or code not in ERROR_CODES:
            raise FrameError(f"unknown CALLRESULTERROR code {code!r}")
        if not isinstance(description, str):
            raise FrameError("CALLRESULTERROR description must be a string")
        if not isinstance(details, dict):
            raise FrameError("CALLRESULTERROR errorDetails must be a JSON object")
        return CallResultError(unique_id, code, description, details)
    if message_type == SEND:
        # A SEND carries a request-shaped body and never gets an answer.
        if len(data) != 4:
            raise FrameError(f"SEND must have 4 elements, got {len(data)}")
        action, payload = data[2], data[3]
        if not isinstance(action, str) or not action:
            raise FrameError("SEND action must be a non-empty string")
        if not isinstance(payload, dict):
            raise FrameError("SEND payload must be a JSON object")
        return Send(unique_id, action, payload)
    raise FrameError(f"unknown message type {message_type!r}")


FrameHook = Callable[[str, Message], None]
Handler = Callable[[Call], Awaitable[dict | None]]


@dataclass(frozen=True)
class RpcViolation:
    """A CALLRESULT or CALLERROR that answered no outstanding request.

    A station that answers twice, or answers a uniqueId nobody sent, was making a
    mistake the suite swallowed: the frame was dropped and the mistake only surfaced
    later as a generic timeout on some other call. ``kind`` names which mistake it was:

    ``unsolicited``
        the uniqueId was never sent by this peer, so nobody asked for this answer;
    ``duplicate``
        the request had already been answered once;
    ``late``
        the request was sent, but this peer had already given up on it.
    """

    kind: str
    unique_id: str
    message_type: int
    action: str | None = None

    @property
    def message(self) -> str:
        described = MESSAGE_TYPE_NAMES.get(self.message_type, f"message type {self.message_type}")
        if self.kind == "duplicate":
            return f"a second {described} for uniqueId {self.unique_id}, which was already answered"
        if self.kind == "late":
            return (
                f"a {described} for uniqueId {self.unique_id} (sent for {self.action}) "
                "arrived after the request had already timed out"
            )
        return f"an unsolicited {described} for uniqueId {self.unique_id}: no such request was sent"

    def as_dict(self) -> dict:
        return {
            "kind": self.kind,
            "unique_id": self.unique_id,
            "message_type": self.message_type,
            "action": self.action,
            "message": self.message,
        }


ViolationHook = Callable[[RpcViolation], None]


class RpcPeer:
    """One side of an OCPP-J connection.

    The peer reads frames continuously, answers inbound CALLs with a registered
    handler (or NotImplemented), and lets the owner send CALLs and wait for the
    matching CALLRESULT/CALLERROR.
    """

    def __init__(
        self,
        websocket: wsmod.WebSocket,
        *,
        name: str,
        call_timeout: float = 10.0,
        on_frame: FrameHook | None = None,
        on_violation: ViolationHook | None = None,
    ) -> None:
        self.ws = websocket
        self.name = name
        self.call_timeout = call_timeout
        self.on_frame = on_frame
        self.on_violation = on_violation
        #: Responses that answered no outstanding request, in the order they arrived.
        self.violations: list[RpcViolation] = []
        #: Every uniqueId this peer has sent, and the action it sent it for.
        self._issued: dict[str, str] = {}
        #: uniqueIds that already came back, so a second answer is told from a first.
        self._answered: set[str] = set()
        #: Every CALLERROR this peer received for a request it sent, with the action and code.
        #: A refusal is a fact about the run even when the sender swallows the exception, which
        #: is how thirteen refused messages stayed invisible while the suite was green.
        self.refusals: list[dict] = []
        self._handlers: dict[str, Handler] = {}
        self._any_handler: Handler | None = None
        self._pending: dict[str, asyncio.Future] = {}
        #: SEND frames the peer sent, in arrival order. One-way messages carry no answer,
        #: so a case reads them here rather than waiting on a future.
        self.sent: list[Send] = []
        #: CALLRESULTERROR frames the peer sent about responses this peer gave it.
        self.result_errors: list[CallResultError] = []
        self._queues: dict[str, asyncio.Queue] = {}
        self._inbound: list[Call] = []
        self._tasks: set[asyncio.Task] = set()
        self._reader: asyncio.Task | None = None
        self.closed = asyncio.Event()
        self.close_reason: str | None = None

    # ------------------------------------------------------------- lifecycle
    def start(self) -> None:
        if self._reader is None:
            self._reader = asyncio.create_task(self._read_loop(), name=f"{self.name}-reader")

    async def close(self) -> None:
        if self._reader is not None:
            self._reader.cancel()
            try:
                await self._reader
            except (asyncio.CancelledError, Exception):
                pass
            self._reader = None
        for task in list(self._tasks):
            task.cancel()
        self._tasks.clear()
        try:
            await self.ws.close()
        except Exception:
            pass
        self.closed.set()

    # -------------------------------------------------------------- handlers
    def on_call(self, action: str, handler: Handler) -> None:
        self._handlers[action] = handler

    def on_call_any(self, handler: Handler) -> None:
        """Handle every inbound CALL with one handler, whatever its action.

        A peer that stands in for a whole role (the 1.6 mock CSMS answers whatever
        the station sends) should not have to enumerate the actions first.
        """
        self._any_handler = handler

    def queue_for(self, action: str) -> asyncio.Queue:
        return self._queues.setdefault(action, asyncio.Queue())

    @property
    def inbound_calls(self) -> list[Call]:
        return list(self._inbound)

    # --------------------------------------------------------------- sending
    async def call(self, action: str, payload: dict | None = None, *, timeout: float | None = None) -> dict:
        unique_id = uuid.uuid4().hex
        message = Call(unique_id, action, payload or {})
        future: asyncio.Future = asyncio.get_running_loop().create_future()
        self._pending[unique_id] = future
        self._issued[unique_id] = action
        seen = len(self.violations)
        await self._send(message)
        try:
            return await asyncio.wait_for(future, timeout or self.call_timeout)
        except asyncio.TimeoutError:
            self._pending.pop(unique_id, None)
            if not future.done():
                future.cancel()
            raise RpcTimeout(self._timeout_message(action, unique_id, timeout, seen)) from None

    def _timeout_message(self, action: str, unique_id: str, timeout: float | None, seen: int) -> str:
        message = f"no response to {action} ({unique_id}) within {timeout or self.call_timeout}s"
        unmatched = len(self.violations) - seen
        if unmatched:
            # A station that answers with a mangled uniqueId leaves this call to time
            # out; saying so turns a bare timeout into the mistake that caused it.
            message += (
                f"; {unmatched} response(s) arrived meanwhile for a uniqueId that matched"
                " no outstanding request"
            )
        return message

    async def send_raw(self, text: str) -> None:
        """Send arbitrary text; used by negative transport tests."""
        await self.ws.send(text)

    async def send(self, action: str, payload: dict | None = None) -> None:
        """Send a SEND (2.1): a message that is never answered.

        It goes on the wire as message type 6 with a uniqueId that no answer is expected
        for, which is what the document says and what a CSMS reads it as. Sending the same
        payload as a CALL would make it a request the CSMS may refuse or ignore, and the
        station's own reading of the run would never show the difference.
        """
        message = Send(uuid.uuid4().hex, action, payload or {})
        self._issued[message.unique_id] = action
        await self._send(message)

    async def _send(self, message: Message) -> None:
        text = encode(message)
        await self.ws.send(text)
        if self.on_frame:
            self.on_frame("out", message)

    async def _send_result(self, call: Call, payload: dict) -> None:
        await self._send(CallResult(call.unique_id, payload))

    async def _send_error(self, call: Call, code: str, description: str = "", details: Any = None) -> None:
        await self._send(CallError(call.unique_id, code, description, details))

    # ------------------------------------------------------------- receiving
    async def _read_loop(self) -> None:
        try:
            while True:
                text = await self.ws.recv()
                try:
                    message = decode(text)
                except FrameError as exc:
                    self.close_reason = f"protocol error: {exc}"
                    self._fail_pending(exc)
                    return
                if self.on_frame:
                    self.on_frame("in", message)
                if isinstance(message, Call):
                    self._inbound.append(message)
                    self.queue_for(message.action).put_nowait(message)
                    task = asyncio.create_task(self._dispatch(message))
                    self._tasks.add(task)
                    task.add_done_callback(self._tasks.discard)
                elif isinstance(message, Send):
                    # A SEND is one-way: record it for the cases, never answer it (Part 4
                    # section 4.1.6: the receiver SHALL NOT respond to a SEND).
                    self.sent.append(message)
                elif isinstance(message, CallResultError):
                    # It answers a CALLRESULT this peer sent, not a CALL: there is no pending
                    # call to fail, and it is not a response nobody asked for.
                    self.result_errors.append(message)
                else:
                    future = self._pending.pop(message.unique_id, None)
                    if future is None or future.done():
                        self._record_violation(message)
                        continue
                    self._answered.add(message.unique_id)
                    if isinstance(message, CallError):
                        self.refusals.append(
                            {
                                "unique_id": message.unique_id,
                                "action": self._issued.get(message.unique_id, "?"),
                                "code": message.code,
                                "description": message.description,
                            }
                        )
                        future.set_exception(
                            CallErrorResponse(message.code, message.description, message.details)
                        )
                    else:
                        future.set_result(message.payload)
        except wsmod.ConnectionClosed as exc:
            self.close_reason = str(exc)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # pragma: no cover - defensive
            self.close_reason = f"transport failure: {exc!r}"
        finally:
            self._fail_pending(RpcError(self.close_reason or "connection closed"))
            self.closed.set()

    def _record_violation(self, message: CallResult | CallError) -> None:
        unique_id = message.unique_id
        if unique_id in self._answered:
            kind = "duplicate"
        elif unique_id in self._issued:
            kind = "late"
        else:
            kind = "unsolicited"
        violation = RpcViolation(kind, unique_id, message.message_type, self._issued.get(unique_id))
        self.violations.append(violation)
        if self.on_violation is not None:
            self.on_violation(violation)

    def _fail_pending(self, exc: Exception) -> None:
        for future in self._pending.values():
            if future.done():
                continue
            future.set_exception(exc)
            # Mark the exception as retrieved so an abandoned request does not
            # surface as "Future exception was never retrieved" at shutdown.
            future.exception()
        self._pending.clear()

    async def _dispatch(self, call: Call) -> None:
        handler = self._handlers.get(call.action) or getattr(self, "_any_handler", None)
        if handler is None:
            await self._send_error(call, "NotImplemented", f"Action {call.action} is not implemented")
            return
        try:
            result = await handler(call)
        except CallErrorResponse as exc:
            await self._send_error(call, exc.code, exc.description, exc.details)
            return
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # pragma: no cover - defensive
            await self._send_error(call, "InternalError", f"handler failed: {exc}")
            return
        if result is None:
            return
        await self._send_result(call, result)

    # -------------------------------------------------------------- waiting
    async def wait_call(self, action: str, *, timeout: float | None = None) -> Call:
        queue = self.queue_for(action)
        try:
            return await asyncio.wait_for(queue.get(), timeout if timeout is not None else self.call_timeout)
        except asyncio.TimeoutError:
            raise RpcTimeout(f"no {action} request from {self.name} within {timeout}s") from None

    def drain_queue(self, action: str) -> list[Call]:
        queue = self.queue_for(action)
        drained = []
        while not queue.empty():
            drained.append(queue.get_nowait())
        return drained
