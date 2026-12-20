"""Part 6 block K - Smart charging (charge-point side).

Only one charge-point-side case exists in this edition: a remote start that
carries a TxProfile.  The station must accept the start and report it as a
remote start; the profile itself is not applied before the transaction exists.
"""

from __future__ import annotations

from dataclasses import replace

from ..case import CaseContext, case
from ..faults import FaultSpec
from . import _common as common

BLOCK = "K"
DOC = "Part 6 (2023-06-30)"


@case(
    id="TC_K_38_CS",
    block=BLOCK,
    table="Table 189",
    title="Remote start transaction with charging profile - Ignore chargingProfile",
    part6=f"{DOC} Table 189, TC_K_38_CS",
    purpose="A remote start that carries a TxProfile is accepted, authorized and reported as a remote start.",
    requirements="F01.FR.12",
    preconditions="State is EVConnectedPreSession",
    assertions=(
        "RequestStartTransactionResponse status is Accepted",
        "an AuthorizeRequest carries the remote idToken",
        "the Started event has triggerReason RemoteStart",
        "transactionInfo.remoteStartId is present",
    ),
    fault=FaultSpec(
        name="remote_start_with_profile_rejected",
        description="Rejects a remote start that carries a TxProfile.",
        expected_case="TC_K_38_CS",
        expected_check="RequestStartTransactionResponse status is Accepted",
    ),
)
async def tc_k_38_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.ev_connected_pre_session(ctx)
    response = await ctx.send(
        "RequestStartTransaction",
        {
            "idToken": {"idToken": ctx.cp.cfg.valid_id_token, "type": "ISO14443"},
            "remoteStartId": 38,
            "evseId": 1,
            "chargingProfile": {
                "id": 1,
                "stackLevel": 0,
                "chargingProfilePurpose": "TxProfile",
                "chargingProfileKind": "Relative",
                "chargingSchedule": [
                    {
                        "id": 1,
                        "chargingRateUnit": "W",
                        "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 6000.0, "numberPhases": 3}],
                    }
                ],
            },
        },
    )
    ctx.check_equal("RequestStartTransactionResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.5)
    ctx.check(
        "an AuthorizeRequest carries the remote idToken",
        any((f.payload or {}).get("idToken", {}).get("idToken") == ctx.cp.cfg.valid_id_token for f in ctx.cp_calls("Authorize")),
        f"AuthorizeRequests={len(ctx.cp_calls('Authorize'))}",
    )
    events = [f.payload or {} for f in ctx.cp_calls("TransactionEvent")]
    started = [e for e in events if e.get("eventType") == "Started"]
    ctx.check_equal("the Started event has triggerReason RemoteStart", (started[-1] if started else {}).get("triggerReason"), "RemoteStart")
    ctx.check(
        "transactionInfo.remoteStartId is present",
        "remoteStartId" in ((started[-1] if started else {}).get("transactionInfo") or {}),
        f"transactionInfo={(started[-1] if started else {}).get('transactionInfo')}",
    )


@case(
    id="TC_K_15_CS",
    block=BLOCK,
    table="Table 96",
    title="Set Charging Profile - Not Supported",
    part6=f"{DOC} Table 96, TC_K_15_CS",
    purpose="A station that does not support smart charging answers the call with a NotSupported error rather "
            "than with a status the CSMS would have to interpret.",
    requirements="N/a",
    preconditions="SmartChargingCtrlr.Enabled is false",
    assertions=("the call is answered with a CALLERROR NotSupported",),
    fault=FaultSpec(
        name="smart_charging_disabled_answers_response",
        description="Answers a response status instead of the NotSupported error.",
        expected_case="TC_K_15_CS",
        expected_check="K15: the call is answered with a CALLERROR NotSupported",
    ),
    configure=lambda config: replace(
        config, variables={("SmartChargingCtrlr", "Enabled"): "false"}
    ),
)
async def tc_k_15_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await ctx.send(
        "SetChargingProfile",
        {
            "evseId": ctx.cp.cfg.evse_id,
            "chargingProfile": {
                "id": 151,
                "stackLevel": 0,
                "chargingProfilePurpose": "TxDefaultProfile",
                "chargingProfileKind": "Absolute",
                "chargingSchedule": [
                    {
                        "id": 1,
                        "chargingRateUnit": "A",
                        "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 16.0, "numberPhases": 3}],
                    }
                ],
            },
        },
    )
    ctx.check_equal(
        "K15: the call is answered with a CALLERROR NotSupported", response.get("__error__"), "NotSupported"
    )


@case(
    id="TC_K_52_CS",
    block=BLOCK,
    table="Table 189",
    title="EMS Control - external charging limit outside a transaction - reported",
    part6=f"{DOC} Table 189, TC_K_52_CS",
    purpose="A limit an external energy management system put on the station is reported when the CSMS asks "
            "for the station's own external-constraint profiles.",
    requirements="K12.FR.01",
    preconditions="an external system has limited the station outside a transaction",
    assertions=(
        "the report request is accepted",
        "the report carries at least one external-constraint profile",
    ),
    fault=FaultSpec(
        name="external_constraints_not_reported_52",
        description="Leaves the station's own external-constraint profiles out of the report.",
        expected_case="TC_K_52_CS",
        expected_check="K52: the report carries at least one external-constraint profile",
        station_switch="external_constraints_not_reported",
    ),
)
async def tc_k_52_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await ctx.cp.generate_external_constraint(8.0)
    await ctx.settle(0.3)
    response = await ctx.send(
        "GetChargingProfiles",
        {
            "requestId": 521,
            "chargingProfile": {"chargingProfilePurpose": "ChargingStationExternalConstraints"},
        },
    )
    ctx.check_equal("K52: the report request is accepted", response.get("status"), "Accepted")
    await ctx.settle(0.6)
    reported = [
        profile
        for payload in ctx.payloads("ReportChargingProfiles")
        if payload.get("requestId") == 521
        for profile in payload.get("chargingProfile") or []
    ]
    ctx.check(
        "K52: the report carries at least one external-constraint profile",
        any(
            profile.get("chargingProfilePurpose") == "ChargingStationExternalConstraints"
            for profile in reported
        ),
        f"profiles={reported}",
    )
