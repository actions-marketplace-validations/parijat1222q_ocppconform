"""Running OCPP 1.6J cases: a fresh mock CSMS and a fresh station per case."""

from __future__ import annotations

import time
import traceback
from typing import Any

from .case import Case
from .runner import CaseResult
from .case16 import Case16Context, Case16Failed, CASES16
from . import tls
from .cp16 import ChargePoint16Config, ReferenceChargePoint16
from .csms16 import Csms16Config, MockCSMS16
from .faults import Faults


async def run_case16(case: Case, *, case_timeout: float = 60.0, faults: Faults | None = None) -> CaseResult:
    """Run one 1.6 case in isolation and return its result."""
    import asyncio

    cp_config = ChargePoint16Config()
    csms_config = Csms16Config()
    if getattr(case, "cp16_config", None):
        case.cp16_config(cp_config)
    if getattr(case, "csms16_config", None):
        case.csms16_config(csms_config)
    # A case runs clean unless the fault matrix hands in the fault it declares.
    faults = faults or Faults()

    tls_options = None
    if getattr(case, "csms16_tls", None):
        tls_options = tls.ServerOptions(
            cert="csms-server-root2.pem" if getattr(case, "csms16_tls", None) == "untrusted" else "csms-server.pem",
            key="csms-server-root2.key" if getattr(case, "csms16_tls", None) == "untrusted" else "csms-server.key",
            client_ca="root-ca-1.pem",
            require_client_cert=getattr(case, "csms16_tls", None) == "client",
        )
    csms = MockCSMS16(csms_config, tls_options=tls_options)
    cp = ReferenceChargePoint16(cp_config, faults=faults)
    started = time.perf_counter()
    ctx = Case16Context(cp=cp, csms=csms, case=case)
    status = "pass"
    error: str | None = None
    try:
        await csms.start()
        try:
            await cp.connect(csms.url)
        except Exception as exc:  # noqa: BLE001 - a refused handshake is a finding, not a crash
            # The case still runs: a station that cannot get on the wire is exactly what
            # the security cases are meant to catch, and its checks should say so.
            cp.connect_error = exc
        await asyncio.wait_for(case.run(ctx), timeout=case_timeout)
        # Every payload the case carried, against the 1.6J schemas: a station that sends a
        # message the document does not define should not pass because the case happened to
        # check something else about it.
        from .cases16.schema_checks import check_payloads

        check_payloads(ctx)
    except asyncio.TimeoutError:
        status = "error"
        error = f"the case did not finish within {case_timeout:g}s"
    except Case16Failed as exc:
        status = "error"
        error = f"precondition not met: {exc}"
    except Exception as exc:  # noqa: BLE001 - a case failure is data, not a crash
        status = "error"
        error = f"{type(exc).__name__}: {exc}"
        traceback.print_exc()
    finally:
        try:
            await cp.close()
        finally:
            await csms.stop()
    duration = time.perf_counter() - started
    if status == "pass" and any(not check.ok for check in ctx.checks):
        status = "fail"
    return CaseResult(case=case, status=status, duration_s=duration, checks=ctx.checks, error=error)


async def run16(
    cases: list[Case], *, case_timeout: float = 60.0, on_case=None, faults: Faults | None = None
) -> list[CaseResult]:
    results = []
    for case in cases:
        result = await run_case16(case, case_timeout=case_timeout, faults=faults)
        results.append(result)
        if on_case:
            on_case(result)
    return results


def register_all() -> list[Case]:
    """Import the 1.6 case modules so their registrations run."""
    from . import cases16  # noqa: F401 - importing registers the cases

    return list(CASES16)


def find16(patterns: list[str] | None) -> list[Case]:
    """The 1.6 cases a ``--case`` filter selects, by exact id or id prefix.

    A scoped run must run what was asked for and nothing else: before this existed, a
    ``--case`` on a 1.6 run was accepted and then ignored, so the report looked scoped and
    was not.
    """
    cases = register_all()
    wanted = [pattern for pattern in (patterns or []) if pattern]
    if not wanted:
        return cases
    return [
        case
        for case in cases
        if any(case.id == pattern or case.id.startswith(pattern) for pattern in wanted)
    ]


def _noop(*_args: Any, **_kwargs: Any) -> None:  # pragma: no cover - placeholder
    return None
