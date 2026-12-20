"""OCPP 2.1 cases, registered separately from the 2.0.1 and 1.6 lists.

A 2.1 case uses the same case framework and the same reference station as 2.0.1;
what differs is the protocol, the message set and, for some cases, the behaviour.
Keeping the list separate means a 2.1 case can never leak into the 2.0.1 run or
its coverage count.
"""

from __future__ import annotations

from dataclasses import replace

from typing import Awaitable, Callable

from ..case import Case, CaseContext
from ..faults import FaultSpec, register

DOCUMENT21 = "OCPP 2.1 Part 6 - Test Cases, Edition 2 (2025-12-03)"
SOURCE21 = "https://openchargealliance.org/downloads/"

#: 2.1 cases, in registration order.
CASES21: list[Case] = []


def case21(
    *,
    id: str,
    title: str,
    purpose: str,
    block: str = "",
    requirements: str = "",
    preconditions: str = "",
    assertions: tuple[str, ...] = (),
    fault: FaultSpec | None = None,
    configure=None,
    csms_tls=None,
    prepare=None,
    notes: str = "",
    timeout: float | None = None,
    needs_cold_boot: bool = False,
    needs_physical_action: bool = False,
    needs_controlled_boot: bool = False,
    needs_tls_listener: bool = False,
    extension: bool = False,
) -> Callable[[Callable[[CaseContext], Awaitable[None]]], Case]:
    """Register one 2.1 charge-point case, in the 2.1 list only."""

    def decorator(fn: Callable[[CaseContext], Awaitable[None]]) -> Case:
        if fault is not None:
            register(replace(fault, protocol=fault.protocol or "2.1"))
        entry = Case(
            id=id,
            title=title,
            part6=f"{DOCUMENT21} {id}",
            purpose=purpose,
            run=fn,
            block=block,
            table="",
            requirements=requirements,
            preconditions=preconditions,
            assertions=assertions,
            fault=fault,
            configure=configure,
            csms_tls=csms_tls,
            prepare=prepare,
            notes=notes,
            timeout=timeout,
            needs_cold_boot=needs_cold_boot,
            needs_physical_action=needs_physical_action,
            needs_controlled_boot=needs_controlled_boot,
            needs_tls_listener=needs_tls_listener,
            extension=extension,
        )
        entry.protocol = "2.1"  # type: ignore[attr-defined]
        CASES21.append(entry)
        return entry

    return decorator


def all_cases21() -> list[Case]:
    from . import a_security, b_provisioning, c_authorization, c_settlement, e_transactions, i_tariff, k_charging, m_certificates, n_diagnostics, o_display, q_bpt, q_external_control, q_v2x, r_der, s_battery, shared_core_conditional, shared_core_mandatory  # noqa: F401 - importing registers the cases

    return list(CASES21)
