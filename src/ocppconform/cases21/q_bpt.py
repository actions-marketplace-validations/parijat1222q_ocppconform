"""OCPP 2.1 block Q - bidirectional power transfer, ISO 15118-20 V2X (Q01)."""

from __future__ import annotations

from dataclasses import replace

from ..case import CaseContext
from ..cases import _common as common
from ..faults import FaultSpec
from . import case21

BLOCK = "Q"


def _v2x_station():
    """A station that offers a V2X session and takes its control mode from the EV."""

    def configure(config):
        return replace(
            config,
            v2x_session=True,
            v2x_control_mode="ScheduledControl",
            variables={
                ("ISO15118Ctrlr", "PnCEnabled"): "true",
                ("ISO15118Ctrlr", "CentralContractValidationAllowed"): "false",
                ("TxCtrlr", "TxStartPoint"): "Authorized",
                ("SmartChargingCtrlr", "RateUnit"): "A",
            },
        )

    return configure


@case21(
    id="TC_Q_101_CS",
    block=BLOCK,
    title="V2X Authorisation - ISO15118-20 - processing charging needs",
    purpose=(
        "In a V2X session the station forwards the EV's bidirectional charging needs with the power it can take "
        "and give, takes the transaction profile the CSMS answers with, and hands it to the EV."
    ),
    requirements="Q01.FR.03, Q01.FR.06, K17.FR.10",
    preconditions="an EV that supports the V2X power transfer loop is connected",
    assertions=(
        "the needs the station forwards ask for a bidirectional transfer",
        "the needs carry the V2X charging parameters",
        "the transaction profile the CSMS answers with is accepted and handed to the EV",
    ),
    fault=FaultSpec(
        name="v2x_needs_parameters_missing_21",
        description="Forwards the EV's needs without the V2X charging parameters.",
        expected_case="TC_Q_101_CS",
        expected_check="TC_Q_101: the needs carry the V2X charging parameters",
        station_switch="v2x_needs_parameters_missing",
    ),
    configure=_v2x_station(),
)
async def tc_q_101_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    await ctx.cp.notify_ev_charging_needs()
    await ctx.settle(0.5)
    frames = [frame.payload or {} for frame in ctx.cp_calls("NotifyEVChargingNeeds")]
    needs = (frames[-1].get("chargingNeeds") or {}) if frames else {}
    ctx.check(
        "TC_Q_101: the needs the station forwards ask for a bidirectional transfer",
        needs.get("requestedEnergyTransfer") in ("AC_BPT", "DC_BPT")
        and {"DC", "DC_BPT"}.issubset(set(needs.get("availableEnergyTransfer") or []))
        and needs.get("controlMode") == "ScheduledControl",
        f"needs={needs}",
    )
    parameters = needs.get("v2xChargingParameters") or {}
    ctx.check(
        "TC_Q_101: the needs carry the V2X charging parameters",
        parameters.get("maxChargePower") == 10000 and parameters.get("maxDischargePower") == 5000,
        f"v2xChargingParameters={parameters}",
    )
    profile = await ctx.send(
        "SetChargingProfile",
        {
            "evseId": ctx.cp.cfg.evse_id,
            "chargingProfile": {
                "id": 1011,
                "stackLevel": 0,
                "chargingProfilePurpose": "TxProfile",
                "chargingProfileKind": "Relative",
                "transactionId": ctx.cp.transaction.transaction_id,
                "chargingSchedule": [
                    {
                        "id": 1,
                        "chargingRateUnit": "A",
                        "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 10.0, "numberPhases": 3}],
                    }
                ],
            },
        },
    )
    ctx.check_equal("TC_Q_101: the transaction profile is accepted", profile.get("status"), "Accepted")
    await ctx.settle(0.5)
    schedules = [frame.payload or {} for frame in ctx.cp_calls("NotifyEVChargingSchedule")]
    ctx.check(
        "TC_Q_101: the transaction profile the CSMS answers with is accepted and handed to the EV",
        bool(schedules) and (schedules[-1].get("evseId") == ctx.cp.cfg.evse_id),
        f"schedules={schedules}",
    )


@case21(
    id="TC_Q_103_CS",
    block=BLOCK,
    title="V2X Authorisation - ISO15118-20 - charging needs rejected",
    purpose=(
        "A station that cannot renegotiate the ISO 15118 service ends the transaction when the CSMS rejects the "
        "EV's charging needs, and says why."
    ),
    requirements="Q01.FR.03, Q01.FR.06",
    preconditions="the station does not support ISO 15118 service renegotiation",
    assertions=(
        "the needs the station forwards ask for a bidirectional transfer",
        "the transaction ends as an abnormal condition",
        "the transaction names a rejected energy transfer as the reason it stopped",
    ),
    fault=FaultSpec(
        name="rejected_needs_transaction_kept_21",
        description="Keeps the transaction running when the CSMS rejects the EV's charging needs.",
        expected_case="TC_Q_103_CS",
        expected_check="TC_Q_103: the transaction ends as an abnormal condition",
        station_switch="rejected_needs_transaction_kept",
    ),
    configure=lambda config: replace(
        config,
        v2x_session=True,
        v2x_control_mode="ScheduledControl",
        iso15118_renegotiation_supported=False,
        variables={
            ("ISO15118Ctrlr", "PnCEnabled"): "true",
            ("TxCtrlr", "TxStartPoint"): "Authorized",
            ("SmartChargingCtrlr", "RateUnit"): "A",
        },
    ),
)
async def tc_q_103_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    transaction = ctx.cp.transaction
    if transaction is None:
        from ..case import CaseAborted

        raise CaseAborted("no running transaction to end")
    ctx.csms.override_next("NotifyEVChargingNeeds", {"status": "Rejected"})
    if ctx.cp.faults.on("rejected_needs_transaction_kept"):
        ctx.cp.cfg.iso15118_renegotiation_supported = True
    await ctx.cp.notify_ev_charging_needs()
    await ctx.settle(0.6)
    frames = [frame.payload or {} for frame in ctx.cp_calls("NotifyEVChargingNeeds")]
    needs = (frames[-1].get("chargingNeeds") or {}) if frames else {}
    ctx.check(
        "TC_Q_103: the needs the station forwards ask for a bidirectional transfer",
        needs.get("requestedEnergyTransfer") in ("AC_BPT", "DC_BPT")
        and needs.get("controlMode") is not None
        and bool(needs.get("v2xChargingParameters")),
        f"needs={needs}",
    )
    events = [event for event in common.tx_events(ctx) if event.get("eventType") == "Ended"]
    ended = events[-1] if events else {}
    info = ended.get("transactionInfo") or {}
    ctx.check(
        "TC_Q_103: the transaction ends as an abnormal condition",
        ended.get("triggerReason") == "AbnormalCondition" and info.get("transactionId") == transaction.transaction_id,
        f"ended={ended}",
    )
    ctx.check_equal(
        "TC_Q_103: the transaction names a rejected energy transfer as the reason it stopped",
        info.get("stoppedReason"),
        "ReqEnergyTransferRejected",
    )
