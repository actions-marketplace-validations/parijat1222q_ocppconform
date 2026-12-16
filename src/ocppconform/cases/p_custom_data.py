"""Part 6 block P - customData (the station must tolerate vendor data it does not use)."""

from __future__ import annotations

from ..case import CaseContext, case
from ..faults import FaultSpec
from . import _common as common

BLOCK = "P"
DOC = "OCPP 2.0.1 Part 6, Edition 4 (2025-12-03)"


@case(
    id="TC_P_04_CS",
    block=BLOCK,
    table="Table 274",
    title="Able to receive customData - ChargingProfile",
    part6=f"{DOC} Table 274, TC_P_04_CS",
    purpose="A charging profile that carries vendor data the station does not use is still accepted and kept.",
    requirements="N/a",
    preconditions="the station supports smart charging",
    assertions=(
        "the profile with custom data is accepted",
        "the station reports the profile it was given",
    ),
    fault=FaultSpec(
        name="custom_data_in_profile_rejected",
        description="Rejects a profile only because it carries vendor data.",
        expected_case="TC_P_04_CS",
        expected_check="P04: the profile with custom data is accepted",
    ),
)
async def tc_p_04_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    evse_id = ctx.cp.cfg.evse_id
    response = await ctx.send(
        "SetChargingProfile",
        {
            "evseId": evse_id,
            "chargingProfile": {
                "id": 401,
                "stackLevel": 0,
                "chargingProfilePurpose": "TxDefaultProfile",
                "chargingProfileKind": "Absolute",
                "customData": {"vendorId": "org.example", "note": "vendor data the station does not use"},
                "chargingSchedule": [
                    {
                        "id": 1,
                        "duration": 3600,
                        "chargingRateUnit": "A",
                        "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 16.0, "numberPhases": 3}],
                    }
                ],
            },
        },
    )
    ctx.check_equal("P04: the profile with custom data is accepted", response.get("status"), "Accepted")
    await ctx.settle(0.4)
    await ctx.send(
        "GetChargingProfiles",
        {"requestId": 401, "evseId": evse_id, "chargingProfile": {"chargingProfilePurpose": "TxDefaultProfile"}},
    )
    await ctx.settle(0.6)
    reported = [
        profile
        for payload in ctx.payloads("ReportChargingProfiles")
        if payload.get("requestId") == 401
        for profile in payload.get("chargingProfile") or []
    ]
    ctx.check(
        "P04: the station reports the profile it was given",
        any(profile.get("id") == 401 for profile in reported),
        f"profiles={reported}",
    )
