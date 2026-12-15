"""OCPP 2.0.1 Edition 4 block E - transactions, the ISO 15118 session end.

TC_E_46_CS is about who decides what a SessionStopReq means. The EV can end its
ISO 15118 session, but whether that ends the transaction is the station's
TxStopPoint: with Authorized, PowerPathClosed or EnergyTransfer among the stop
points the transaction ends, and without them the station only reports that the
authorization stopped. The case runs both configurations, because the document
states both branches of the same case.

Edition 4 added the case to 2.0.1, so this module is its home and the 2.1 list
reuses the body.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from ..case import CaseContext, case
from ..faults import FaultSpec
from . import _common as common

BLOCK = "E"
DOC = "OCPP 2.0.1 Part 6, Edition 4 (2025-12-03)"
CERTS = Path(__file__).resolve().parent.parent / "certs"
EMAID = "DE-8AC-1234567"


def _pem(name: str) -> str:
    return (CERTS / f"{name}.pem").read_text(encoding="utf-8")


def _config(tx_stop: str, tx_start: str = "Authorized"):
    return lambda config: replace(
        config,
        variables={
            ("TxCtrlr", "TxStopPoint"): tx_stop,
            ("TxCtrlr", "TxStartPoint"): tx_start,
            ("ISO15118Ctrlr", "PnCEnabled"): "true",
            ("ISO15118Ctrlr", "CentralContractValidationAllowed"): "false",
            ("AuthCtrlr", "AuthEnabled"): "true",
        },
    )


async def _authorized_15118(ctx: CaseContext) -> None:
    """Reusable state Authorized15118: the EV's contract certificate is accepted."""
    response = await ctx.send(
        "InstallCertificate", {"certificateType": "MORootCertificate", "certificate": _pem("mo-root")}
    )
    ctx.check_equal("setup: the MORootCertificate is installed", response.get("status"), "Accepted")
    ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": "Accepted"}, "certificateStatus": "Accepted"})
    status = await ctx.cp.present_contract_certificate(_pem("contract-cert-valid"))
    ctx.check_equal("Authorized15118: the station accepts the contract certificate", status, "Accepted")


def _last_tx(ctx: CaseContext) -> dict:
    events = common.tx_events(ctx)
    return events[-1] if events else {}


async def run_e_46_cs(ctx: CaseContext) -> None:
    """The EV ends the session, with and without a stop point that ends the transaction."""
    await common.booted(ctx)
    await common.ev_connected_pre_session(ctx)
    await _authorized_15118(ctx)
    await ctx.cp.start_energy_transfer()

    # Branch 1: TxStopPoint contains Authorized, so the session end ends the transaction.
    await ctx.cp.ev_session_stop()
    event = _last_tx(ctx)
    ctx.check_equal("E46: the TransactionEventRequest ends the transaction", event.get("eventType"), "Ended")
    ctx.check_equal("E46: the event names StopAuthorized", event.get("triggerReason"), "StopAuthorized")
    ctx.check_equal(
        "E46: the stopped reason is StoppedByEV",
        (event.get("transactionInfo") or {}).get("stoppedReason"),
        "StoppedByEV",
    )
    ctx.check_equal(
        "E46: the charging state is EVConnected",
        (event.get("transactionInfo") or {}).get("chargingState"),
        "EVConnected",
    )
    ctx.check("E46: the station holds no transaction afterwards", ctx.cp.transaction is None, "the transaction is still open")

    # Branch 2: no stop point that ends a transaction, so the session end only reports.
    await ctx.cp.unplug()
    await ctx.settle(0.2)
    applied = await common.set_variables(ctx, [("TxCtrlr", "TxStopPoint", "ParkingBayOccupancy")])
    ctx.check_equal(
        "setup: TxStopPoint no longer names a point that ends a transaction",
        (applied[0] if applied else {}).get("attributeStatus"),
        "Accepted",
    )
    await common.ev_connected_pre_session(ctx)
    await ctx.cp.present_contract_certificate(_pem("contract-cert-valid"))
    await ctx.cp.start_energy_transfer()
    before = len(ctx.cp_calls("TransactionEvent"))
    await ctx.cp.ev_session_stop()
    event = _last_tx(ctx)
    ctx.check_equal("E46: the TransactionEventRequest only updates the transaction", event.get("eventType"), "Updated")
    ctx.check_equal("E46: the update names StopAuthorized", event.get("triggerReason"), "StopAuthorized")
    ctx.check_equal(
        "E46: the update reports the charging state EVConnected",
        (event.get("transactionInfo") or {}).get("chargingState"),
        "EVConnected",
    )
    ctx.check(
        "E46: the transaction stays open when no configured stop point ends it",
        ctx.cp.transaction is not None,
        f"transaction={ctx.cp.transaction.to_dict() if ctx.cp.transaction else None} "
        f"events={[e.get('eventType') for e in common.tx_events(ctx, before)]}",
    )


@case(
    id="TC_E_46_CS",
    block=BLOCK,
    title="End of charging process 15118",
    part6=f"{DOC}, TC_E_46_CS",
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
        name="session_stop_keeps_transaction",
        description="Reports the EV's session end as an update even where TxStopPoint ends the transaction.",
        expected_case="TC_E_46_CS",
        expected_check="E46: the TransactionEventRequest ends the transaction",
    ),
    configure=_config("Authorized,PowerPathClosed,EnergyTransfer"),
    notes="Both branches of the document's tool validation run in this case: TxStopPoint with Authorized, "
    "PowerPathClosed and EnergyTransfer first, then changed to ParkingBayOccupancy for the second branch.",
)
async def tc_e_46_cs(ctx: CaseContext) -> None:
    await run_e_46_cs(ctx)
