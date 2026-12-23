"""Case framework: a case drives the charge point and records checks."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field, replace
from typing import Awaitable, Callable

from . import rpc
from .cp import ReferenceChargePoint
from .csms import MockCSMS
from .faults import FaultSpec, register
from .tls import ServerOptions
from .schema import SchemaStore
from .trace import FrameRecord


@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ""

    def to_dict(self) -> dict:
        return {"name": self.name, "ok": self.ok, "detail": self.detail}


@dataclass
class Case:
    id: str
    title: str
    part6: str
    purpose: str
    run: Callable[["CaseContext"], Awaitable[None]]
    block: str = ""
    table: str = ""
    requirements: str = ""
    preconditions: str = ""
    extension: bool = False
    assertions: tuple[str, ...] = ()
    configure: Callable | None = None
    needs_physical_action: bool = False
    needs_cold_boot: bool = False
    #: The case asserts on the CSMS's own answer to a boot it triggers (Pending, Rejected).
    #: Against a station that dialled in the boot is already past, so external mode skips it.
    needs_controlled_boot: bool = False
    #: The case needs the suite to present a specific TLS listener (a bad certificate, a
    #: legacy TLS version) and to watch the station refuse it. A station that dialled in to
    #: the run's own endpoint is already connected, so external mode skips the case.
    needs_tls_listener: bool = False
    #: The connector status this case needs the station to be in before it runs. A case that
    #: checks what a station does with an Unavailable connector has to say so, rather than
    #: inherit whatever the previous case left: the run sets it before the case and puts the
    #: station back afterwards. Default Available, which is what a station offers when idle.
    boot_connector_status: str = "Available"
    #: The injected fault this case must catch, if one is declared.
    fault: FaultSpec | None = None
    #: Notes shown in the report (limits, configuration used).
    notes: str = ""
    #: TLS options for the mock CSMS listeners this case needs.
    csms_tls: ServerOptions | None = None
    #: Extra setup once the CSMS is up (extra listeners); returns config overrides.
    prepare: Callable[[MockCSMS], Awaitable[dict | None]] | None = None
    #: A case that has to watch real time for longer than the suite default says so here.
    timeout: float | None = None
    #: A case whose subject is a malformed message sends one on purpose, so the runner
    #: leaves it out of the payload sweep: the case asserts on that message itself.
    skips_payload_check: bool = False

    def __post_init__(self) -> None:
        # A note written as a parenthesised tuple of strings is one note with paragraphs,
        # not a list of notes: the report and the JSON record carry a note as a string.
        if not isinstance(self.notes, str):
            self.notes = "\n\n".join(str(part).strip() for part in self.notes if str(part).strip())

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "block": self.block,
            "table": self.table,
            "part6": self.part6,
            "purpose": self.purpose,
            "requirements": self.requirements,
            "preconditions": self.preconditions,
            "extension": self.extension,
            "assertions": list(self.assertions),
            "needs_physical_action": self.needs_physical_action,
            "needs_cold_boot": self.needs_cold_boot,
            "needs_controlled_boot": self.needs_controlled_boot,
            "needs_tls_listener": self.needs_tls_listener,
            "notes": self.notes,
            "fault": self.fault.name if self.fault else None,
        }


CASES: list[Case] = []


def case(
    *,
    id: str,
    title: str,
    part6: str,
    purpose: str,
    block: str = "",
    table: str = "",
    assertions: tuple[str, ...] = (),
    requirements: str = "",
    preconditions: str = "",
    boot_connector_status: str = "Available",
    extension: bool = False,
    configure: Callable | None = None,
    needs_physical_action: bool = False,
    needs_cold_boot: bool = False,
    needs_controlled_boot: bool = False,
    needs_tls_listener: bool = False,
    fault: FaultSpec | None = None,
    notes: str = "",
    csms_tls: ServerOptions | None = None,
    prepare: Callable[[MockCSMS], Awaitable[dict | None]] | None = None,
    skips_payload_check: bool = False,
    timeout: float | None = None,
):
    def decorator(fn: Callable[[CaseContext], Awaitable[None]]):
        if fault is not None:
            register(replace(fault, protocol=fault.protocol or "2.0.1"))
        CASES.append(
            Case(
                id=id,
                title=title,
                part6=part6,
                purpose=purpose,
                run=fn,
                block=block,
                table=table,
                requirements=requirements,
                preconditions=preconditions,
                boot_connector_status=boot_connector_status,
                extension=extension,
                assertions=assertions,
                configure=configure,
                needs_physical_action=needs_physical_action,
                needs_cold_boot=needs_cold_boot,
                needs_controlled_boot=needs_controlled_boot,
                needs_tls_listener=needs_tls_listener,
                fault=fault,
                notes=notes,
                csms_tls=csms_tls,
                prepare=prepare,
                skips_payload_check=skips_payload_check,
                timeout=timeout,
            )
        )
        return fn

    return decorator


class CaseAborted(Exception):
    """Raised when a case cannot continue (timeout, missing message)."""


class CaseSkipped(Exception):
    """Raised when the run could not set up what the case needs.

    A skip is not a pass and not a failure: the case did not get to test what it
    asserts. The reason travels with it into the report.
    """


def _lookup(payload, path: str):
    node = payload
    for part in path.replace("[", ".").replace("]", "").split("."):
        if not part:
            continue
        if isinstance(node, list):
            try:
                node = node[int(part)]
            except (IndexError, ValueError):
                return None
        elif isinstance(node, dict):
            if part not in node:
                return None
            node = node[part]
        else:
            return None
    return node


class CaseContext:
    def __init__(
        self,
        case: Case,
        csms: MockCSMS,
        cp: ReferenceChargePoint,
        schemas: SchemaStore,
        frames_start: int,
        trace,
        part6_edition: int = 3,
    ) -> None:
        self.case = case
        self.csms = csms
        self.cp = cp
        self.schemas = schemas
        self.trace = trace
        self.frames_start = frames_start
        #: The Part 6 edition this run tests against: 3 (FINAL 2023-06-30) or 4
        #: (2025-12-03). A case whose requirement the editions word differently reads
        #: it here and asserts the target edition's text, rather than accepting either.
        self.part6_edition = int(part6_edition)
        self.checks: list[Check] = []
        #: (message name, payload) pairs this case validated itself, so the runner's
        #: payload sweep does not report the same message twice.
        self.schema_checked: set[tuple[str, str]] = set()
        #: Violations in messages the suite's own CSMS sent. A defect in this tool, not a
        #: finding about the station, so the runner reports it as an error.
        self.suite_errors: list[str] = []

    # ------------------------------------------------------------- assertions
    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.checks.append(Check(name=name, ok=bool(ok), detail=detail))
        return bool(ok)

    def check_equal(self, name: str, actual, expected) -> bool:
        ok = actual == expected
        return self.check(name, ok, "" if ok else f"expected {expected!r}, got {actual!r}")

    def check_in(self, name: str, value, allowed) -> bool:
        ok = value in allowed
        return self.check(name, ok, "" if ok else f"got {value!r}, allowed {list(allowed)!r}")

    def check_field(self, name: str, payload: dict | None, path: str, expected) -> bool:
        actual = _lookup(payload or {}, path)
        return self.check_equal(name, actual, expected)

    def check_present(self, name: str, payload: dict | None, path: str) -> bool:
        value = _lookup(payload or {}, path)
        return self.check(name, value not in (None, "", [], {}), f"{path} was {value!r}")

    def check_absent(self, name: str, payload: dict | None, path: str) -> bool:
        value = _lookup(payload or {}, path)
        return self.check(name, value is None, f"{path} was {value!r}")

    def check_schema(self, message_name: str, payload: dict, label: str | None = None) -> bool:
        errors = self.schemas.validate(message_name, payload)
        detail = "" if not errors else "; ".join(errors[:4])
        self.schema_checked.add((message_name, self.payload_fingerprint(payload)))
        return self.check(label or f"{message_name} matches the {self.schemas.version} schema", not errors, detail)

    @staticmethod
    def payload_fingerprint(payload) -> str:
        """A payload as a stable string, so the same message is recognised when it repeats."""
        return json.dumps(payload, sort_keys=True, default=str)

    def fail(self, name: str, detail: str) -> None:
        self.check(name, False, detail)

    def skip(self, reason: str) -> None:
        """Stop the case as a skip, because a precondition could not be met."""
        raise CaseSkipped(reason)

    def note(self, text: str) -> None:
        """Record something the report should show without failing the case."""
        self.checks.append(Check(name=f"note: {text}", ok=True, detail=""))

    # ----------------------------------------------------------------- frames
    def frames(self) -> list[FrameRecord]:
        return self.trace.since(self.frames_start)

    def all_cp_calls(self, action: str | None = None) -> list[FrameRecord]:
        """Every charge-point request in the whole run (external mode reuses one connection)."""
        # A 2.1 SEND is a message the station sent too; filtering on CALL alone hides it here
        # exactly as it did in cp_calls.
        calls = [f for f in self.trace.frames if f.direction == "cp->csms" and f.kind in ("CALL", "SEND")]
        if action:
            calls = [f for f in calls if f.action == action]
        return calls

    def cp_calls(self, action: str | None = None) -> list[FrameRecord]:
        """The charge-point calls this case saw, and only those.

        The window is the case: in external mode one connection carries the whole run, and
        a frame an earlier case caused must not satisfy this case's assertion.  A case that
        asks about the connection rather than the window - the reusable Booted state, which
        is about a boot that happened before the case - reads it from
        ``self.cp.connection_calls()`` instead, which is what ``cases/_common._calls`` does.
        """
        # A 2.1 SEND is a message the station sent too, and a station that sends
        # NotifyPeriodicEventStream the way Part 4 says is only visible here: filtering on
        # CALL alone made the case read a conformant station as silent.
        calls = [f for f in self.frames() if f.direction == "cp->csms" and f.kind in ("CALL", "SEND")]
        if action:
            calls = [f for f in calls if f.action == action]
        return calls

    def csms_calls(self, action: str | None = None) -> list[FrameRecord]:
        calls = [f for f in self.frames() if f.direction == "csms->cp" and f.kind == "CALL"]
        if action:
            calls = [f for f in calls if f.action == action]
        return calls

    def call_errors(self, direction: str = "cp->csms") -> list[FrameRecord]:
        return [f for f in self.frames() if f.direction == direction and f.kind == "CALLERROR"]

    def payloads(self, action: str) -> list[dict]:
        return [f.payload or {} for f in self.cp_calls(action)]

    def responses_to(self, action: str) -> list[dict]:
        """CALLRESULT payloads the CSMS sent for ``action`` requests."""
        results = {}
        for frame in self.frames():
            if frame.direction == "csms->cp" and frame.kind in ("CALLRESULT", "CALLERROR"):
                results[frame.unique_id] = frame
        out = []
        for call in self.cp_calls(action):
            frame = results.get(call.unique_id)
            if frame is not None:
                out.append(frame.payload or {"__error__": frame.kind})
        return out

    # ---------------------------------------------------------------- waiting
    async def wait_call(self, action: str, timeout: float = 3.0) -> rpc.Call:
        try:
            return await self.csms.wait_call(action, timeout=timeout)
        except rpc.RpcTimeout as exc:
            raise CaseAborted(str(exc)) from exc

    async def collect(self, actions: list[str], window: float) -> list[tuple[str, rpc.Call]]:
        """Collect any of ``actions`` arriving within ``window`` seconds."""
        session = self.csms.session
        if session is None:
            raise CaseAborted("no charge point connected")
        loop = asyncio.get_running_loop()
        deadline = loop.time() + window
        found: list[tuple[str, rpc.Call]] = []
        while True:
            for action in actions:
                queue = session.peer.queue_for(action)
                while not queue.empty():
                    found.append((action, queue.get_nowait()))
            remaining = deadline - loop.time()
            if remaining <= 0:
                break
            await asyncio.sleep(min(0.05, remaining))
        return found

    async def check_no_message(self, actions: list[str], window: float, name: str) -> bool:
        found = await self.collect(actions, window)
        detail = "" if not found else "unexpected: " + ", ".join(f"{a}" for a, _ in found)
        return self.check(name, not found, detail)

    async def settle(self, window: float = 0.3) -> None:
        """Let the charge point finish reacting before reading frames."""
        await asyncio.sleep(window)

    async def wait_until(self, done, timeout: float = 5.0, interval: float = 0.05) -> bool:
        """Wait until `done()` is true, or the deadline passes. Returns the last answer.

        A reusable state is asserted the moment the station has been told to do
        something, and the frame carrying the result arrives a moment later. A fixed
        sleep covers that gap until the machine is loaded, and then the assertion reads
        the frame before the one it is about and reports a station that did nothing
        wrong. Waiting on the condition the assertion is about costs nothing when the
        station is quick, and gives a slow one a budget instead of a stopwatch.
        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while True:
            if done():
                return True
            if loop.time() >= deadline:
                return False
            await asyncio.sleep(interval)

    # ------------------------------------------------------------------- CSMS
    async def send(self, action: str, payload: dict, *, timeout: float = 5.0) -> dict:
        """Send a CSMS request; returns the response payload (or {} on CALLERROR)."""
        try:
            return await self.csms.call(action, payload, timeout=timeout)
        except rpc.CallErrorResponse as exc:
            self.cp.errors.append(f"{action} answered CALLERROR {exc.code}: {exc.description}")
            return {"__error__": exc.code, "__description__": exc.description}
