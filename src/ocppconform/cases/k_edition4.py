"""OCPP 2.0.1 Edition 4 block K - Smart charging, the charging-profile cases.

These cases are about the profile store: what the station accepts, what it
rejects, and what it still holds afterwards. The schedule arithmetic that a
composite schedule needs is a separate capability and gets its own cases.

Edition 4 added these cases to 2.0.1, so this module is their home: the 2.1 list
reuses the run functions below where the 2.1 text asks for the same thing, and
keeps its own case where it does not.
"""

from __future__ import annotations

from ..case import CaseContext, case
from ..faults import FaultSpec
from . import _common as common

BLOCK = "K"
DOC = "OCPP 2.0.1 Part 6, Edition 4 (2025-12-03)"

def _profile(*, profile_id: int = 1, purpose: str = "TxDefaultProfile", unit: str = "A",
             limit: float = 16.0, stack_level: int = 0, transaction_id: str | None = None) -> dict:
    profile = {
        "id": profile_id,
        "stackLevel": stack_level,
        "chargingProfilePurpose": purpose,
        "chargingProfileKind": "Absolute",
        "chargingSchedule": {
            "id": 1,
            "chargingRateUnit": unit,
            "chargingSchedulePeriod": [{"startPeriod": 0, "limit": limit, "numberPhases": 3}],
        },
    }
    if transaction_id is not None:
        profile["transactionId"] = transaction_id
    return profile


async def run_k_04_cs(ctx: CaseContext) -> None:
    """The case body, shared with the 2.1 list."""
    await common.booted(ctx)
    first = await ctx.send("SetChargingProfile", {"evseId": 0, "csChargingProfiles": _profile(limit=10.0)})
    ctx.check_equal("the first profile is accepted", first.get("status"), "Accepted")
    second = await ctx.send("SetChargingProfile", {"evseId": 0, "csChargingProfiles": _profile(limit=20.0)})
    ctx.check_equal("the replacement is accepted", second.get("status"), "Accepted")
    stored = ctx.cp.charging_profiles
    limit = None
    if 1 in stored:
        schedule = stored[1].get("chargingSchedule") or {}
        if isinstance(schedule, list):
            schedule = schedule[0] if schedule else {}
        periods = schedule.get("chargingSchedulePeriod") or []
        limit = periods[0].get("limit") if periods else None
    ctx.check(
        "the station holds one profile for that id, with the new limit",
        len(stored) == 1 and limit == 20.0,
        f"profiles={list(stored)} limit={limit}",
    )

async def run_k_05_cs(ctx: CaseContext) -> None:
    """The case body, shared with the 2.1 list."""
    await common.booted(ctx)
    await ctx.send("SetChargingProfile", {"evseId": 0, "csChargingProfiles": _profile()})
    cleared = await ctx.send("ClearChargingProfile", {"chargingProfileId": 1})
    ctx.check_equal("the clear is accepted", cleared.get("status"), "Accepted")
    found = await ctx.send(
        "GetChargingProfiles", {"requestId": 5, "chargingProfile": {"chargingProfileId": 1}}
    )
    ctx.check(
        "the station no longer holds the profile",
        found.get("status") == "NoProfiles",
        f"status={found.get('status')} profiles={found.get('chargingProfile')}",
    )

async def run_k_11_cs(ctx: CaseContext) -> None:
    """The case body, shared with the 2.1 list."""
    await common.energy_transfer_started(ctx)
    response = await ctx.send(
        "SetChargingProfile",
        {"evseId": 0, "csChargingProfiles": _profile(purpose="TxProfile", limit=16.0)},
    )
    ctx.check_equal("the profile is rejected", response.get("status"), "Rejected")
    ctx.check("the station stores nothing", not ctx.cp.charging_profiles, f"profiles={list(ctx.cp.charging_profiles)}")

async def run_k_12_cs(ctx: CaseContext) -> None:
    """The case body, shared with the 2.1 list."""
    await common.booted(ctx)
    response = await ctx.send(
        "SetChargingProfile", {"evseId": 0, "csChargingProfiles": _profile(unit="W", limit=6000.0)}
    )
    ctx.check_equal("the profile is rejected", response.get("status"), "Rejected")

async def run_k_14_cs(ctx: CaseContext) -> None:
    """The case body, shared with the 2.1 list."""
    await common.booted(ctx)
    response = await ctx.send(
        "SetChargingProfile",
        {"evseId": max((key[0] for key in ctx.cp.evs), default=1) + 1, "csChargingProfiles": _profile()},
    )
    ctx.check_equal("the profile is rejected", response.get("status"), "Rejected")

async def run_k_16_cs(ctx: CaseContext) -> None:
    """The case body, shared with the 2.1 list."""
    await common.energy_transfer_started(ctx)
    response = await ctx.send(
        "SetChargingProfile",
        {
            "evseId": ctx.cp.cfg.evse_id,
            "csChargingProfiles": _profile(purpose="TxProfile", transaction_id="UNKNOWN-TRANSACTION-ID"),
        },
    )
    ctx.check_equal("the profile is rejected", response.get("status"), "Rejected")

async def run_k_02_cs(ctx: CaseContext) -> None:
    """The case body, shared with the 2.1 list."""
    await common.booted(ctx)
    await ctx.cp.enter_parking_bay()
    await ctx.cp.plug_in()
    response = await ctx.send(
        "SetChargingProfile",
        {
            "evseId": ctx.cp.cfg.evse_id,
            "csChargingProfiles": _profile(purpose="TxProfile", transaction_id="UNKNOWN-TRANSACTION-ID"),
        },
    )
    ctx.check_equal("the profile is rejected", response.get("status"), "Rejected")
    ctx.check("the station stores nothing", not ctx.cp.charging_profiles, f"profiles={list(ctx.cp.charging_profiles)}")

async def run_k_07_cs(ctx: CaseContext) -> None:
    """The case body, shared with the 2.1 list."""
    await common.booted(ctx)
    response = await ctx.send(
        "ClearChargingProfile",
        {"chargingProfileCriteria": {"chargingProfilePurpose": "ChargingStationMaxProfile", "stackLevel": 0}},
    )
    ctx.check_equal("the clear answers Unknown", response.get("status"), "Unknown")

async def run_k_08_cs(ctx: CaseContext) -> None:
    """The case body, shared with the 2.1 list."""
    await common.booted(ctx)
    response = await ctx.send("ClearChargingProfile", {"chargingProfileId": 424242})
    ctx.check_equal("the clear answers Unknown", response.get("status"), "Unknown")

@case(
    id="TC_K_04_CS",
    block=BLOCK,
    title="Replace charging profile - With chargingProfileId",
    part6=f"{DOC}, TC_K_04_CS",
    purpose="A second profile with the same id replaces the first, and the station reports Accepted.",
    requirements="K01.FR.02",
    preconditions="a TxDefaultProfile with that id is installed",
    assertions=(
        "the first profile is accepted",
        "the replacement is accepted",
        "the station holds one profile for that id, with the new limit",
    ),
    fault=FaultSpec(
        name="profile_replace_appends_21",
        description="Keeps the old profile and adds the new one instead of replacing it.",
        expected_case="TC_K_04_CS",
        expected_check="the station holds one profile for that id, with the new limit",
        station_switch="charging_profile_replace_appends",
    ),
)
async def tc_k_04_cs(ctx: CaseContext) -> None:
    await run_k_04_cs(ctx)

@case(
    id="TC_K_05_CS",
    block=BLOCK,
    title="Clear Charging Profile - With chargingProfileId",
    part6=f"{DOC}, TC_K_05_CS",
    purpose="Clearing by profile id is accepted, and a later request for that id finds no profile.",
    requirements="K01.FR.02",
    preconditions="a TxDefaultProfile with that id is installed",
    assertions=(
        "the clear is accepted",
        "the station no longer holds the profile",
    ),
    fault=FaultSpec(
        name="clear_profile_ignored_21",
        description="Answers Accepted to a clear and keeps the profile.",
        expected_case="TC_K_05_CS",
        expected_check="the station no longer holds the profile",
        station_switch="charging_profile_clear_ignored",
    ),
)
async def tc_k_05_cs(ctx: CaseContext) -> None:
    await run_k_05_cs(ctx)

@case(
    id="TC_K_11_CS",
    block=BLOCK,
    title="Set Charging Profile - Unable to set TxProfile on all EVSE at once",
    part6=f"{DOC}, TC_K_11_CS",
    purpose="A TxProfile for evseId 0 is rejected: a transaction profile belongs to one EVSE.",
    requirements="K01.FR.02",
    preconditions="a transaction is running on one EVSE",
    assertions=("the profile is rejected", "the station stores nothing"),
    fault=FaultSpec(
        name="tx_profile_all_evse_accepted_21",
        description="Accepts a TxProfile addressed to all EVSE at once.",
        expected_case="TC_K_11_CS",
        expected_check="the profile is rejected",
        station_switch="tx_profile_all_evse_accepted",
    ),
)
async def tc_k_11_cs(ctx: CaseContext) -> None:
    await run_k_11_cs(ctx)

@case(
    id="TC_K_12_CS",
    block=BLOCK,
    title="Set Charging Profile - ChargerRateUnit Rejected",
    part6=f"{DOC}, TC_K_12_CS",
    purpose="A charging rate unit the station does not declare is rejected.",
    requirements="K01.FR.02",
    preconditions="the station declares the amp rate unit and not the watt one",
    assertions=("the profile is rejected",),
    fault=FaultSpec(
        name="unsupported_rate_unit_accepted_21",
        description="Accepts a profile whose charging rate unit it does not support.",
        expected_case="TC_K_12_CS",
        expected_check="the profile is rejected",
        station_switch="unsupported_rate_unit_accepted",
    ),
)
async def tc_k_12_cs(ctx: CaseContext) -> None:
    await run_k_12_cs(ctx)

@case(
    id="TC_K_14_CS",
    block=BLOCK,
    title="Set Charging Profile - Unexisting EVSEid",
    part6=f"{DOC}, TC_K_14_CS",
    purpose="A profile addressed to an EVSE the station does not have is rejected.",
    requirements="K01.FR.02",
    preconditions="the station has fewer EVSE than the one addressed",
    assertions=("the profile is rejected",),
    fault=FaultSpec(
        name="unknown_evse_profile_accepted_21",
        description="Accepts a profile for an EVSE that does not exist.",
        expected_case="TC_K_14_CS",
        expected_check="the profile is rejected",
        station_switch="unknown_evse_profile_accepted",
    ),
)
async def tc_k_14_cs(ctx: CaseContext) -> None:
    await run_k_14_cs(ctx)

@case(
    id="TC_K_16_CS",
    block=BLOCK,
    title="Set Charging Profile - Unknown transactionId",
    part6=f"{DOC}, TC_K_16_CS",
    purpose="A TxProfile that names a transaction the station does not know is rejected.",
    requirements="K01.FR.02",
    preconditions="a transaction is running on one EVSE",
    assertions=("the profile is rejected",),
    fault=FaultSpec(
        name="unknown_transaction_profile_accepted_21",
        description="Accepts a TxProfile that names a transaction it does not know.",
        expected_case="TC_K_16_CS",
        expected_check="the profile is rejected",
        station_switch="unknown_transaction_profile_accepted",
    ),
)
async def tc_k_16_cs(ctx: CaseContext) -> None:
    await run_k_16_cs(ctx)

@case(
    id="TC_K_02_CS",
    block=BLOCK,
    title="Set Charging Profile - TxProfile without ongoing transaction on the EVSE",
    part6=f"{DOC}, TC_K_02_CS",
    purpose="A TxProfile that names a transaction the station does not have is rejected when no "
            "transaction runs on that EVSE.",
    requirements="K01.FR.02",
    preconditions="no transaction runs on the addressed EVSE",
    assertions=("the profile is rejected", "the station stores nothing"),
    fault=FaultSpec(
        name="tx_profile_without_transaction_accepted_21",
        description="Accepts a TxProfile although no transaction runs on the EVSE.",
        expected_case="TC_K_02_CS",
        expected_check="the profile is rejected",
        station_switch="unknown_transaction_profile_accepted",
    ),
)
async def tc_k_02_cs(ctx: CaseContext) -> None:
    await run_k_02_cs(ctx)

@case(
    id="TC_K_07_CS",
    block=BLOCK,
    title="Clear Charging Profile - With unknown stackLevel/purpose",
    part6=f"{DOC}, TC_K_07_CS",
    purpose="A clear whose criteria match no installed profile answers Unknown.",
    requirements="K01.FR.02",
    preconditions="no ChargingStationMaxProfile is installed",
    assertions=("the clear answers Unknown",),
    fault=FaultSpec(
        name="clear_unknown_profile_accepted_stack_21",
        description="Answers Accepted when no profile matched the criteria.",
        expected_case="TC_K_07_CS",
        expected_check="the clear answers Unknown",
        station_switch="clear_profile_unknown_accepted",
    ),
)
async def tc_k_07_cs(ctx: CaseContext) -> None:
    await run_k_07_cs(ctx)

@case(
    id="TC_K_08_CS",
    block=BLOCK,
    title="Clear Charging Profile - Without previous charging profile",
    part6=f"{DOC}, TC_K_08_CS",
    purpose="A clear for a profile id the station never stored answers Unknown.",
    requirements="K01.FR.02",
    preconditions="no profile with that id was installed",
    assertions=("the clear answers Unknown",),
    fault=FaultSpec(
        name="clear_unknown_profile_accepted_id_21",
        description="Answers Accepted for a profile id it never stored.",
        expected_case="TC_K_08_CS",
        expected_check="the clear answers Unknown",
        station_switch="clear_profile_unknown_accepted",
    ),
)
async def tc_k_08_cs(ctx: CaseContext) -> None:
    await run_k_08_cs(ctx)


async def run_k_39_cs(ctx: CaseContext) -> None:
    """The case body, shared with the 2.1 list."""
    await common.booted(ctx)
    response = await ctx.send("GetCompositeSchedule", {"evseId": 0, "duration": 300})
    ctx.check_equal("the request is accepted", response.get("status"), "Accepted")
    schedule = response.get("schedule") or {}
    ctx.check_equal("the schedule is for evseId 0", schedule.get("evseId"), 0)
    ctx.check_equal("the schedule lasts the requested 300 seconds", schedule.get("duration"), 300)
    ctx.check(
        "the schedule starts at period 0",
        [period.get("startPeriod") for period in schedule.get("chargingSchedulePeriod") or []] == [0],
        f"periods={schedule.get('chargingSchedulePeriod')}",
    )


@case(
    id="TC_K_39_CS",
    block=BLOCK,
    title="Get Composite Schedule - No ChargingProfile installed",
    part6=f"{DOC}, TC_K_39_CS",
    purpose="With no profile installed the station still answers with a schedule: its own limit from "
            "period 0 for the requested duration.",
    requirements="K05.FR.01",
    preconditions="no charging profile is installed",
    assertions=(
        "the request is accepted",
        "the schedule lasts the requested 300 seconds",
        "the schedule starts at period 0",
    ),
    fault=FaultSpec(
        name="composite_schedule_without_profiles_rejected",
        description="Rejects a composite schedule request because no profile is installed.",
        expected_case="TC_K_39_CS",
        expected_check="the request is accepted",
        station_switch="composite_schedule_without_profiles_rejected",
    ),
)
async def tc_k_39_cs(ctx: CaseContext) -> None:
    await run_k_39_cs(ctx)


async def run_k_40_cs(ctx: CaseContext) -> None:
    """The case body, shared with the 2.1 list."""
    await common.booted(ctx)
    base = _profile(profile_id=1, limit=12.0, stack_level=0)
    base["chargingSchedule"]["chargingSchedulePeriod"] = [
        {"startPeriod": 0, "limit": 12.0, "numberPhases": 3},
        {"startPeriod": 150, "limit": 8.0, "numberPhases": 3},
    ]
    higher = _profile(profile_id=2, limit=7.0, stack_level=1)
    higher["chargingSchedule"]["chargingSchedulePeriod"] = [
        {"startPeriod": 0, "limit": 7.0, "numberPhases": 3},
        {"startPeriod": 100, "limit": 9.0, "numberPhases": 3},
    ]
    for profile in (base, higher):
        response = await ctx.send("SetChargingProfile", {"evseId": 1, "csChargingProfiles": profile})
        ctx.check_equal("each profile is accepted", response.get("status"), "Accepted")
    response = await ctx.send("GetCompositeSchedule", {"evseId": 1, "duration": 350})
    ctx.check_equal("the composite request is accepted", response.get("status"), "Accepted")
    periods = (response.get("schedule") or {}).get("chargingSchedulePeriod") or []
    got = [(period.get("startPeriod"), period.get("limit")) for period in periods]
    ctx.check(
        "the composite takes the lowest limit that applies at each step",
        got == [(0, 7.0), (100, 9.0), (150, 8.0)],
        f"periods={got}",
    )


@case(
    id="TC_K_40_CS",
    block=BLOCK,
    title="Get Composite Schedule - Stacking ChargingProfiles",
    part6=f"{DOC}, TC_K_40_CS",
    purpose="Two profiles with different stack levels stack: at every step the lower limit wins, "
            "whichever profile it comes from.",
    requirements="K05.FR.02",
    preconditions="a stackLevel 0 and a stackLevel 1 TxDefaultProfile are installed on the EVSE",
    assertions=(
        "each profile is accepted",
        "the composite request is accepted",
        "the composite takes the lowest limit that applies at each step",
    ),
    fault=FaultSpec(
        name="composite_ignores_stacking",
        description="Returns only the highest stack level instead of the lower of the two limits.",
        expected_case="TC_K_40_CS",
        expected_check="the composite takes the lowest limit that applies at each step",
        station_switch="composite_ignores_stacking",
    ),
)
async def tc_k_40_cs(ctx: CaseContext) -> None:
    await run_k_40_cs(ctx)


async def run_k_47_cs(ctx: CaseContext) -> None:
    """The case body, shared with the 2.1 list."""
    await common.booted(ctx)
    evse = max((key[0] for key in ctx.cp.evs), default=1) + 1
    response = await ctx.send("GetCompositeSchedule", {"evseId": evse, "duration": 300})
    ctx.check_equal("the request is rejected", response.get("status"), "Rejected")
    ctx.check("no schedule is returned", not response.get("schedule"), f"schedule={response.get('schedule')}")


@case(
    id="TC_K_47_CS",
    block=BLOCK,
    title="Get Composite Schedule - Unknown EVSEId",
    part6=f"{DOC}, TC_K_47_CS",
    purpose="A composite schedule for an EVSE the station does not have is rejected, with no schedule.",
    requirements="K05.FR.01",
    preconditions="the station has fewer EVSE than the one addressed",
    assertions=("the request is rejected", "no schedule is returned"),
    fault=FaultSpec(
        name="composite_schedule_unknown_evse_accepted",
        description="Answers with a schedule for an EVSE that does not exist.",
        expected_case="TC_K_47_CS",
        expected_check="the request is rejected",
        station_switch="composite_schedule_unknown_evse_accepted",
    ),
)
async def tc_k_47_cs(ctx: CaseContext) -> None:
    await run_k_47_cs(ctx)


def _reports(ctx: CaseContext) -> list[dict]:
    return [frame.payload or {} for frame in ctx.cp_calls("ReportChargingProfiles")]


async def _install(ctx: CaseContext, *, profile_id: int, evse_id: int, purpose: str = "TxDefaultProfile",
                   stack_level: int = 0, limit: float = 16.0) -> None:
    profile = _profile(profile_id=profile_id, purpose=purpose, limit=limit, stack_level=stack_level)
    response = await ctx.send("SetChargingProfile", {"evseId": evse_id, "csChargingProfiles": profile})
    assert response.get("status") == "Accepted", response


async def run_k_01_cs(ctx: CaseContext) -> None:
    """The case body, shared with the 2.1 list."""
    await common.booted(ctx)
    await _install(ctx, profile_id=1, evse_id=1)
    response = await ctx.send("GetChargingProfiles", {"requestId": 101, "chargingProfile": {"evseId": 1}})
    ctx.check_equal("the request is accepted", response.get("status"), "Accepted")
    await ctx.settle(0.5)
    reports = _reports(ctx)
    ctx.check("the station reports the profiles it holds", bool(reports), "no ReportChargingProfiles was sent")
    if reports:
        reported = reports[0]
        ctx.check_equal("the report carries the request id", reported.get("requestId"), 101)
        ctx.check_equal("the report names the EVSE", reported.get("evseId"), 1)
        ids = [profile.get("id") for profile in reported.get("chargingProfile") or []]
        ctx.check("the report carries the installed profile", ids == [1], f"ids={ids}")


@case(
    id="TC_K_01_CS",
    block=BLOCK,
    title="Set Charging Profile - TxDefaultProfile - Specific EVSE",
    part6=f"{DOC}, TC_K_01_CS",
    purpose="A TxDefaultProfile for one EVSE is accepted, and the station reports it back when the "
            "CSMS asks for the profiles of that EVSE.",
    requirements="K01.FR.02",
    preconditions="no profile is installed on the EVSE",
    assertions=(
        "the request is accepted",
        "the station reports the profiles it holds",
        "the report carries the installed profile",
    ),
    fault=FaultSpec(
        name="charging_profiles_not_reported",
        description="Answers GetChargingProfiles and never sends the profiles back.",
        expected_case="TC_K_01_CS",
        expected_check="the station reports the profiles it holds",
        station_switch="charging_profiles_not_reported",
    ),
)
async def tc_k_01_cs(ctx: CaseContext) -> None:
    await run_k_01_cs(ctx)


async def run_k_10_cs(ctx: CaseContext) -> None:
    """The case body, shared with the 2.1 list."""
    await common.booted(ctx)
    await _install(ctx, profile_id=2, evse_id=0)
    response = await ctx.send("GetChargingProfiles", {"requestId": 110, "chargingProfile": {"evseId": 0}})
    ctx.check_equal("the request is accepted", response.get("status"), "Accepted")
    await ctx.settle(0.5)
    reports = _reports(ctx)
    ctx.check("the station reports the profiles it holds", bool(reports), "no ReportChargingProfiles was sent")
    if reports:
        ctx.check_equal("the report names evseId 0", reports[0].get("evseId"), 0)


@case(
    id="TC_K_10_CS",
    block=BLOCK,
    title="Set Charging Profile - TxDefaultProfile - All EVSE",
    part6=f"{DOC}, TC_K_10_CS",
    purpose="A TxDefaultProfile for all EVSE at once is accepted and reported with evseId 0.",
    requirements="K01.FR.02",
    preconditions="no profile is installed",
    assertions=(
        "the request is accepted",
        "the station reports the profiles it holds",
        "the report names evseId 0",
    ),
    fault=FaultSpec(
        name="charging_profiles_not_reported_all_evse",
        description="Answers GetChargingProfiles for all EVSE and never sends the profiles back.",
        expected_case="TC_K_10_CS",
        expected_check="the station reports the profiles it holds",
        station_switch="charging_profiles_not_reported",
    ),
)
async def tc_k_10_cs(ctx: CaseContext) -> None:
    await run_k_10_cs(ctx)


async def run_k_29_cs(ctx: CaseContext) -> None:
    """The case body, shared with the 2.1 list."""
    await common.booted(ctx)
    await _install(ctx, profile_id=3, evse_id=0)
    response = await ctx.send("GetChargingProfiles", {"requestId": 129, "chargingProfile": {"evseId": 0}})
    ctx.check_equal("the request is accepted", response.get("status"), "Accepted")
    await ctx.settle(0.5)
    reports = _reports(ctx)
    ctx.check("a report is sent for evseId 0", any(r.get("evseId") == 0 for r in reports), f"reports={reports}")


@case(
    id="TC_K_29_CS",
    block=BLOCK,
    title="Get Charging Profile - EvseId 0",
    part6=f"{DOC}, TC_K_29_CS",
    purpose="Asking for the profiles of evseId 0 is accepted, and the station answers with a report for "
            "that EVSE.",
    requirements="K09.FR.01",
    preconditions="a TxDefaultProfile for all EVSE is installed",
    assertions=("the request is accepted", "a report is sent for evseId 0"),
    fault=FaultSpec(
        name="charging_profiles_not_reported_evse0",
        description="Answers the request for evseId 0 and sends no report.",
        expected_case="TC_K_29_CS",
        expected_check="a report is sent for evseId 0",
        station_switch="charging_profiles_not_reported",
    ),
)
async def tc_k_29_cs(ctx: CaseContext) -> None:
    await run_k_29_cs(ctx)


async def run_k_30_cs(ctx: CaseContext) -> None:
    """The case body, shared with the 2.1 list."""
    await common.booted(ctx)
    await _install(ctx, profile_id=4, evse_id=1)
    response = await ctx.send("GetChargingProfiles", {"requestId": 130, "chargingProfile": {"evseId": 1}})
    ctx.check_equal("the request is accepted", response.get("status"), "Accepted")
    await ctx.settle(0.5)
    reports = _reports(ctx)
    ctx.check("a report is sent for that EVSE", any(r.get("evseId") == 1 for r in reports), f"reports={reports}")


@case(
    id="TC_K_30_CS",
    block=BLOCK,
    title="Get Charging Profile - EvseId > 0",
    part6=f"{DOC}, TC_K_30_CS",
    purpose="Asking for the profiles of one EVSE is accepted, and the station answers with a report for "
            "that EVSE.",
    requirements="K09.FR.01",
    preconditions="a TxDefaultProfile is installed on that EVSE",
    assertions=("the request is accepted", "a report is sent for that EVSE"),
    fault=FaultSpec(
        name="charging_profiles_not_reported_evse1",
        description="Answers the request for one EVSE and sends no report.",
        expected_case="TC_K_30_CS",
        expected_check="a report is sent for that EVSE",
        station_switch="charging_profiles_not_reported",
    ),
)
async def tc_k_30_cs(ctx: CaseContext) -> None:
    await run_k_30_cs(ctx)


async def run_k_32_cs(ctx: CaseContext) -> None:
    """The case body, shared with the 2.1 list."""
    await common.booted(ctx)
    await _install(ctx, profile_id=5, evse_id=1)
    await _install(ctx, profile_id=6, evse_id=1, limit=20.0)
    response = await ctx.send("GetChargingProfiles", {"requestId": 132, "chargingProfile": {"chargingProfileId": 6}})
    ctx.check_equal("the request is accepted", response.get("status"), "Accepted")
    await ctx.settle(0.5)
    reports = _reports(ctx)
    ids = [profile.get("id") for report in reports for profile in report.get("chargingProfile") or []]
    ctx.check("only the profile asked for is reported", ids == [6], f"ids={ids}")


@case(
    id="TC_K_32_CS",
    block=BLOCK,
    title="Get Charging Profile - chargingProfileId",
    part6=f"{DOC}, TC_K_32_CS",
    purpose="A request for one profile id reports that profile and no other.",
    requirements="K09.FR.01",
    preconditions="two profiles are installed on the EVSE",
    assertions=("the request is accepted", "only the profile asked for is reported"),
    fault=FaultSpec(
        name="charging_profile_id_filter_ignored",
        description="Reports every installed profile instead of the one asked for.",
        expected_case="TC_K_32_CS",
        expected_check="only the profile asked for is reported",
        station_switch="charging_profile_id_filter_ignored",
    ),
)
async def tc_k_32_cs(ctx: CaseContext) -> None:
    await run_k_32_cs(ctx)


async def run_k_31_cs(ctx: CaseContext) -> None:
    """The case body, shared with the 2.1 list."""
    await common.booted(ctx)
    await _install(ctx, profile_id=11, evse_id=0)
    await _install(ctx, profile_id=12, evse_id=1)
    response = await ctx.send("GetChargingProfiles", {"requestId": 131, "chargingProfile": {}})
    ctx.check_equal("the request is accepted", response.get("status"), "Accepted")
    await ctx.settle(0.6)
    evses = sorted({report.get("evseId") for report in _reports(ctx)})
    ctx.check("the station reports for every EVSE it holds a profile for", evses == [0, 1], f"evseIds={evses}")


@case(
    id="TC_K_31_CS",
    block=BLOCK,
    title="Get Charging Profile - No EvseId",
    part6=f"{DOC}, TC_K_31_CS",
    purpose="A request that names no EVSE reports the profiles of every EVSE, not just one.",
    requirements="K09.FR.01",
    preconditions="profiles are installed for evseId 0 and for one EVSE",
    assertions=("the request is accepted", "the station reports for every EVSE it holds a profile for"),
    fault=FaultSpec(
        name="charging_profiles_reported_for_one_evse_only",
        description="Reports only the first EVSE although the request named none.",
        expected_case="TC_K_31_CS",
        expected_check="the station reports for every EVSE it holds a profile for",
        station_switch="charging_profiles_reported_for_one_evse_only",
    ),
)
async def tc_k_31_cs(ctx: CaseContext) -> None:
    await run_k_31_cs(ctx)


async def run_k_33_cs(ctx: CaseContext) -> None:
    """The case body, shared with the 2.1 list."""
    await common.booted(ctx)
    await _install(ctx, profile_id=21, evse_id=1, stack_level=0, limit=16.0)
    await _install(ctx, profile_id=22, evse_id=1, stack_level=1, limit=8.0)
    response = await ctx.send(
        "GetChargingProfiles", {"requestId": 133, "chargingProfile": {"evseId": 1, "stackLevel": 1}}
    )
    ctx.check_equal("the request is accepted", response.get("status"), "Accepted")
    await ctx.settle(0.6)
    ids = [profile.get("id") for report in _reports(ctx) for profile in report.get("chargingProfile") or []]
    ctx.check("only the profile at that stack level is reported", ids == [22], f"ids={ids}")


@case(
    id="TC_K_33_CS",
    block=BLOCK,
    title="Get Charging Profile - EvseId > 0 + stackLevel",
    part6=f"{DOC}, TC_K_33_CS",
    purpose="A stack level in the request narrows the report to the profile at that level.",
    requirements="K09.FR.01",
    preconditions="two profiles with different stack levels are installed on the EVSE",
    assertions=("the request is accepted", "only the profile at that stack level is reported"),
    fault=FaultSpec(
        name="charging_profile_stack_filter_ignored",
        description="Reports every profile although the request named a stack level.",
        expected_case="TC_K_33_CS",
        expected_check="only the profile at that stack level is reported",
        station_switch="charging_profile_stack_filter_ignored",
    ),
)
async def tc_k_33_cs(ctx: CaseContext) -> None:
    await run_k_33_cs(ctx)


async def run_k_35_cs(ctx: CaseContext) -> None:
    """The case body, shared with the 2.1 list."""
    await common.booted(ctx)
    await _install(ctx, profile_id=31, evse_id=0, purpose="ChargingStationMaxProfile", limit=32.0)
    await _install(ctx, profile_id=32, evse_id=0, purpose="TxDefaultProfile", limit=16.0)
    response = await ctx.send(
        "GetChargingProfiles",
        {"requestId": 135, "chargingProfile": {"chargingProfilePurpose": "ChargingStationMaxProfile"}},
    )
    ctx.check_equal("the request is accepted", response.get("status"), "Accepted")
    await ctx.settle(0.6)
    ids = [profile.get("id") for report in _reports(ctx) for profile in report.get("chargingProfile") or []]
    ctx.check("only the profile with that purpose is reported", ids == [31], f"ids={ids}")


@case(
    id="TC_K_35_CS",
    block=BLOCK,
    title="Get Charging Profile - EvseId > 0 + chargingProfilePurpose",
    part6=f"{DOC}, TC_K_35_CS",
    purpose="A purpose in the request narrows the report to the profiles of that purpose.",
    requirements="K09.FR.01",
    preconditions="a max profile and a TxDefaultProfile are installed",
    assertions=("the request is accepted", "only the profile with that purpose is reported"),
    fault=FaultSpec(
        name="charging_profile_purpose_filter_ignored",
        description="Reports every profile although the request named a purpose.",
        expected_case="TC_K_35_CS",
        expected_check="only the profile with that purpose is reported",
        station_switch="charging_profile_purpose_filter_ignored",
    ),
)
async def tc_k_35_cs(ctx: CaseContext) -> None:
    await run_k_35_cs(ctx)


async def run_k_36_cs(ctx: CaseContext) -> None:
    """The case body, shared with the 2.1 list."""
    await common.booted(ctx)
    await _install(ctx, profile_id=41, evse_id=0, purpose="TxDefaultProfile", stack_level=0, limit=16.0)
    await _install(ctx, profile_id=42, evse_id=0, purpose="TxDefaultProfile", stack_level=1, limit=8.0)
    await _install(ctx, profile_id=43, evse_id=0, purpose="ChargingStationMaxProfile", limit=32.0)
    response = await ctx.send(
        "GetChargingProfiles",
        {
            "requestId": 136,
            "chargingProfile": {"chargingProfilePurpose": "TxDefaultProfile", "stackLevel": 1},
        },
    )
    ctx.check_equal("the request is accepted", response.get("status"), "Accepted")
    await ctx.settle(0.6)
    ids = [profile.get("id") for report in _reports(ctx) for profile in report.get("chargingProfile") or []]
    ctx.check("purpose and stack level together narrow the report", ids == [42], f"ids={ids}")


@case(
    id="TC_K_36_CS",
    block=BLOCK,
    title="Get Charging Profile - EvseId > 0 + chargingProfilePurpose + stackLevel",
    part6=f"{DOC}, TC_K_36_CS",
    purpose="Purpose and stack level together narrow the report to one profile.",
    requirements="K09.FR.01",
    preconditions="three profiles are installed with different purposes and stack levels",
    assertions=("the request is accepted", "purpose and stack level together narrow the report"),
    fault=FaultSpec(
        name="charging_profile_combined_filter_ignored",
        description="Ignores the stack level when a purpose is also given.",
        expected_case="TC_K_36_CS",
        expected_check="purpose and stack level together narrow the report",
        station_switch="charging_profile_combined_filter_ignored",
    ),
)
async def tc_k_36_cs(ctx: CaseContext) -> None:
    await run_k_36_cs(ctx)


async def run_k_19_cs(ctx: CaseContext) -> None:
    """The case body, shared with the 2.1 list."""
    await common.booted(ctx)
    profile = _profile(profile_id=51, purpose="TxDefaultProfile", limit=16.0)
    profile["chargingProfileKind"] = "Recurring"
    profile["recurrencyKind"] = "Daily"
    response = await ctx.send("SetChargingProfile", {"evseId": 0, "csChargingProfiles": profile})
    ctx.check_equal("the recurring profile is accepted", response.get("status"), "Accepted")
    ctx.check(
        "the station keeps the profile and its kind",
        (ctx.cp.charging_profiles.get(51) or {}).get("chargingProfileKind") == "Recurring",
        f"stored={ctx.cp.charging_profiles.get(51)}",
    )


@case(
    id="TC_K_19_CS",
    block=BLOCK,
    title="Set Charging Profile - ChargingProfileKind is Recurring",
    part6=f"{DOC}, TC_K_19_CS",
    purpose="A recurring profile is accepted and kept with its kind and recurrency.",
    requirements="K01.FR.02",
    preconditions="no profile is installed",
    assertions=("the recurring profile is accepted", "the station keeps the profile and its kind"),
    fault=FaultSpec(
        name="recurring_profile_rejected",
        description="Rejects a profile whose kind is Recurring.",
        expected_case="TC_K_19_CS",
        expected_check="the recurring profile is accepted",
        station_switch="recurring_profile_rejected",
    ),
)
async def tc_k_19_cs(ctx: CaseContext) -> None:
    await run_k_19_cs(ctx)
