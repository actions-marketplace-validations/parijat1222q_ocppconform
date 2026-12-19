"""OCPP 2.1 block E - transactions, the ISO 15118 session end.

The 2.1 document asks for what the Edition 4 2.0.1 case asks for, so the body
lives once, in ``cases/e_edition4.py``, and this list keeps its own identity and
its own fault name.
"""

from __future__ import annotations

from ..case import CaseContext
from ..cases import _common as common
from ..cases.e_edition4 import _config, run_e_46_cs
from ..faults import FaultSpec
from . import case21
from ._schema_checks import check_station_payloads

BLOCK = "E"


@case21(
    id="TC_E_46_CS",
    block=BLOCK,
    title="End of charging process 15118",
    purpose="The EV ending its ISO 15118 session ends the transaction only where TxStopPoint says so.",
    requirements="E15.FR.04, E15.FR.05",
    preconditions="EVConnectedPreSession, Authorized15118, EnergyTransferStarted",
    assertions=(
        "the TransactionEventRequest ends the transaction",
        "the event names StopAuthorized",
        "the stopped reason is StoppedByEV",
        "the charging state is EVConnected",
        "the TransactionEventRequest only updates the transaction",
        "the transaction stays open when no configured stop point ends it",
    ),
    fault=FaultSpec(
        name="session_stop_keeps_transaction_21",
        description="Reports the EV's session end as an update even where TxStopPoint ends the transaction.",
        expected_case="TC_E_46_CS",
        expected_check="E46: the TransactionEventRequest ends the transaction",
        station_switch="session_stop_keeps_transaction",
    ),
    configure=_config("Authorized,PowerPathClosed,EnergyTransfer"),
    notes="Both branches of the document's tool validation run in this case, as in the 2.0.1 case.",
)
async def tc_e_46_cs(ctx: CaseContext) -> None:
    await run_e_46_cs(ctx)
    check_station_payloads(ctx, "tc_e_46_cs")


@case21(
    id="TC_E_100_CS",
    block="E",
    title="Transactions with fixed cost, energy or time - CSMS specifies energy limit",
    purpose="A transaction limit the CSMS sets is reported back on the transaction it applies to.",
    requirements="E (transaction limits, 2.1)",
    assertions=(
        "the Started event carries no transaction limit",
        "an Updated event with triggerReason LimitSet carries the energy limit",
        "the limit is the one the CSMS set",
    ),
    fault=FaultSpec(
        name="transaction_limit_not_applied_21",
        description="Ignores a transaction limit the CSMS sets.",
        expected_case="TC_E_100_CS",
        expected_check="E100: an Updated event with triggerReason LimitSet carries the energy limit",
        station_switch="transaction_limit_not_applied",
    ),
)
async def tc_e_100_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    ctx.csms.set_default("TransactionEvent", {"transactionLimit": {"maxEnergy": 2000}})
    await common.energy_transfer_started(ctx)
    started = [
        payload
        for payload in ctx.payloads("TransactionEvent")
        if payload.get("eventType") == "Started"
    ]
    ctx.check(
        "E100: the Started event carries no transaction limit",
        bool(started) and not (started[0].get("transactionInfo") or {}).get("transactionLimit"),
        f"started={started[:1]}",
    )
    limit_events = [
        payload
        for payload in ctx.payloads("TransactionEvent")
        if payload.get("triggerReason") == "LimitSet"
    ]
    ctx.check(
        "E100: an Updated event with triggerReason LimitSet carries the energy limit",
        bool(limit_events)
        and (limit_events[0].get("transactionInfo") or {}).get("transactionLimit", {}).get("maxEnergy") == 2000,
        f"events={[p.get('triggerReason') for p in ctx.payloads('TransactionEvent')]}",
    )
    limit = (limit_events[0].get("transactionInfo") or {}).get("transactionLimit", {}) if limit_events else {}
    ctx.check_equal("E100: the limit is the one the CSMS set", limit.get("maxEnergy"), 2000)
    check_station_payloads(ctx, "tc_e_100_cs_21")
