"""The 1.6 case framework: context, checks and registration.

A 1.6 case drives the reference station and records named checks, exactly as a
2.0.1 case does. The difference is the peer and the message set, so this module
provides the context a 1.6 case works with while reusing the same ``Case`` and
``Check`` types, which keeps one report, one JUnit file and one coverage table.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field, replace
from typing import Any, Awaitable, Callable

from .case import Case, Check
from .cp16 import ChargePoint16Config, ReferenceChargePoint16
from .schema import SCHEMA16_DIR, SchemaStore
from .csms16 import Csms16Config, MockCSMS16
from .faults import FaultSpec, register

DOCUMENT16 = "OCPP 1.6 Test case document OCTT, 2025-04"
SOURCE16 = "https://openchargealliance.org/wp-content/uploads/2025/09/CompliancyTestTool-TestCaseDocument.pdf"

#: 1.6 cases, in registration order.
CASES16: list[Case] = []


class Case16Failed(AssertionError):
    """A precondition the case cannot work around; the case is reported as an error."""


@dataclass
class Case16Context:
    """What a 1.6 case is given: a connected station, a scriptable CSMS, and checks."""

    cp: ReferenceChargePoint16
    csms: MockCSMS16
    case: Case
    checks: list[Check] = field(default_factory=list)
    started: float = field(default_factory=time.perf_counter)
    #: The 1.6J message schemas every payload in this case is checked against.
    schemas: SchemaStore = field(default_factory=lambda: SchemaStore(SCHEMA16_DIR))
    #: The suite's own HTTP server, so a case can hand the station a firmware location it can
    #: actually fetch and an upload URL that goes somewhere. None means no server was started
    #: (a case driven directly by a test), and a case then falls back to a URL nobody serves.
    files: Any = None

    def firmware_url(self, image: bytes, name: str = "fw.bin") -> str:
        """The location a firmware case hands the station, served by this run's own server.

        Without a server the URL still has to be one a station can parse, so the old
        example.invalid placeholder is returned: a case then tests the statuses a station
        reports, and cannot claim anything about a fetch it could not serve.
        """
        if self.files is None:
            return "http://example.invalid/fw.bin"
        return self.files.add(name, image, content_type="application/octet-stream")

    # ---------------------------------------------------------------- checks
    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.checks.append(Check(name=name, ok=bool(ok), detail=detail))
        return bool(ok)

    def check_equal(self, name: str, actual: Any, expected: Any) -> bool:
        detail = "" if actual == expected else f"expected {expected!r}, got {actual!r}"
        return self.check(name, actual == expected, detail)

    def check_in(self, name: str, actual: Any, allowed: tuple[Any, ...]) -> bool:
        detail = "" if actual in allowed else f"expected one of {allowed!r}, got {actual!r}"
        return self.check(name, actual in allowed, detail)

    # ------------------------------------------------------------------ time
    async def settle(self, seconds: float) -> None:
        await asyncio.sleep(seconds)

    # -------------------------------------------------------------- plumbing
    async def wait_for_cp_call(self, action: str, count: int = 1, timeout: float = 10.0) -> list[dict[str, Any]]:
        """Wait until the station has sent at least ``count`` of ``action``.

        A fixed settle is the reference station's timing, not a station's. A real one takes
        as long as it takes to reboot, so a case that assumes 0.3s fails a station that is
        merely slower than the one it was written against. This waits for the message the
        case asserts on, and gives up after ``timeout`` so a station that never sends it
        still reaches its checks and fails them honestly.
        """
        deadline = asyncio.get_running_loop().time() + timeout
        while True:
            calls = self.cp_calls(action)
            if len(calls) >= count:
                return calls
            if asyncio.get_running_loop().time() >= deadline:
                return calls
            await asyncio.sleep(0.05)

    async def send(self, action: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Send a CSMS-initiated request and return the station's answer."""
        return await self.csms.request(action, payload or {})

    def cp_calls(self, action: str) -> list[dict[str, Any]]:
        return self.cp.sent(action)

    def csms_calls(self, action: str) -> list[dict[str, Any]]:
        return self.csms.calls_of(action)

    def last_cp_call(self, action: str) -> dict[str, Any] | None:
        found = self.cp.sent(action)
        return found[-1] if found else None

    def last_csms_call(self, action: str) -> dict[str, Any] | None:
        return self.csms.last(action)


def case16(
    *,
    id: str,
    title: str,
    purpose: str,
    run: Callable[[Case16Context], Awaitable[None]] | None = None,
    section: str = "",
    requirements: str = "",
    preconditions: str = "",
    assertions: tuple[str, ...] = (),
    fault: FaultSpec | None = None,
    cp_config: Callable[[ChargePoint16Config], None] | None = None,
    csms_config: Callable[[Csms16Config], None] | None = None,
    csms_tls: object = None,
    notes: str = "",
) -> Case:
    """Register one 1.6 charge-point case."""
    entry = Case(
        id=id,
        title=title,
        part6=f"{DOCUMENT16} {id}",
        purpose=purpose,
        run=run,  # type: ignore[arg-type] - the 1.6 runner passes a Case16Context
        block=section,
        table="",
        requirements=requirements,
        preconditions=preconditions,
        assertions=assertions,
        fault=fault,
        notes=notes,
    )
    entry.protocol = "1.6"
    entry.cp16_config = cp_config
    entry.csms16_config = csms_config
    entry.csms16_tls = csms_tls
    if fault is not None:
        register(replace(fault, protocol=fault.protocol or "1.6"))
    CASES16.append(entry)
    if run is not None:
        return entry

    def decorator(func: Callable[[Case16Context], Awaitable[None]]) -> Case:
        entry.run = func  # type: ignore[assignment]
        return entry

    return decorator  # type: ignore[return-value]


def find16(ids: list[str] | None = None) -> list[Case]:
    if not ids:
        return list(CASES16)
    wanted = set(ids)
    return [case for case in CASES16 if case.id in wanted]
