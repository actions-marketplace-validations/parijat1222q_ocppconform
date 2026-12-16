"""OCPP 2.1 block Q - external V2X control (Q05)."""

from __future__ import annotations

from ..case import CaseContext
from ..cases import _common as common
from ..faults import FaultSpec
from . import case21

BLOCK = "Q"


def _external_control_config():
    """The station of these cases: an EMS is connected locally and may limit the charge."""

    def configure(config):
        return config

    return configure


def _dynamic_profile(profile_id: int, limit: float) -> dict:
    return {
        "id": profile_id,
        "stackLevel": 0,
        "chargingProfilePurpose": "TxDefaultProfile",
        "chargingProfileKind": "Dynamic",
        "chargingSchedule": [
            {
                "id": 1,
                "chargingRateUnit": "A",
                "chargingSchedulePeriod": [
                    {"startPeriod": 0, "limit": limit, "operationMode": "ExternalSetpoint"}
                ],
            }
        ],
    }


async def _reported_profiles(ctx: CaseContext, request_id: int, evse_id: int) -> list[dict]:
    await ctx.csms.call(
        "GetChargingProfiles",
        {
            "requestId": request_id,
            "evseId": evse_id,
            "chargingProfile": {"chargingProfilePurpose": "TxDefaultProfile"},
        },
    )
    await ctx.settle(0.6)
    profiles: list[dict] = []
    for payload in ctx.payloads("ReportChargingProfiles"):
        if payload.get("requestId") != request_id:
            continue
        for profile in payload.get("chargingProfile") or []:
            profiles.append(profile)
    return profiles


def _periods(profiles: list[dict]) -> list[dict]:
    periods: list[dict] = []
    for profile in profiles:
        schedule = profile.get("chargingSchedule") or {}
        if isinstance(schedule, list):
            schedule = schedule[0] if schedule else {}
        periods.extend(schedule.get("chargingSchedulePeriod") or [])
    return periods


@case21(
    id="TC_Q_111_CS",
    block=BLOCK,
    title="External V2X control - with a charging profile from CSMS - setpoint",
    purpose=(
        "The CSMS installs a dynamic profile whose periods are driven by an external control system, and the "
        "station reports the setpoint that system asks for."
    ),
    requirements="Q05.FR.01, Q05.FR.03, Q05.FR.05",
    preconditions="an external control system is connected locally and may set the setpoint",
    assertions=(
        "the dynamic profile with an external setpoint is accepted",
        "the profile is reported back with its id and stack level",
        "the station reports the setpoint the external system set",
    ),
    fault=FaultSpec(
        name="external_setpoint_not_reported_21",
        description="Takes the external setpoint but never writes it into the schedule it reports.",
        expected_case="TC_Q_111_CS",
        expected_check="TC_Q_111: the station reports the setpoint the external system set",
        station_switch="external_setpoint_not_reported",
    ),
)
async def tc_q_111_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    evse_id = ctx.cp.cfg.evse_id
    answer = await ctx.csms.call(
        "SetChargingProfile", {"evseId": evse_id, "chargingProfile": _dynamic_profile(11, 16.0)}
    )
    ctx.check_equal("TC_Q_111: the dynamic profile with an external setpoint is accepted", answer.get("status"), "Accepted")
    first = await _reported_profiles(ctx, 3, evse_id)
    ctx.check(
        "TC_Q_111: the profile is reported back with its id and stack level",
        any(item.get("id") == 11 and item.get("stackLevel") == 0 for item in first),
        f"profiles={first}",
    )
    multiplier = float(ctx.cp.cfg.external_setpoint_multiplier)
    ctx.cp.set_external_setpoint(-6.0, -8.0)
    second = await _reported_profiles(ctx, 4, evse_id)
    periods = _periods(second)
    wanted_active = round(-6.0 * multiplier, 3)
    wanted_reactive = round(-8.0 * multiplier, 3)
    ctx.check(
        "TC_Q_111: the station reports the setpoint the external system set",
        any(
            period.get("setpoint") == wanted_active and period.get("setpointReactive") == wanted_reactive
            for period in periods
        ),
        f"wanted setpoint={wanted_active} setpointReactive={wanted_reactive} periods={periods}",
    )


def _external_limits_profile(profile_id: int, limit: float, discharge_limit: float) -> dict:
    return {
        "id": profile_id,
        "stackLevel": 0,
        "chargingProfilePurpose": "TxDefaultProfile",
        "chargingProfileKind": "Dynamic",
        "chargingSchedule": [
            {
                "id": 1,
                "chargingRateUnit": "A",
                "chargingSchedulePeriod": [
                    {
                        "startPeriod": 0,
                        "limit": limit,
                        "dischargeLimit": discharge_limit,
                        "operationMode": "ExternalLimits",
                    }
                ],
            }
        ],
    }


@case21(
    id="TC_Q_112_CS",
    block=BLOCK,
    title="External V2X control - with a charging profile from CSMS - limit",
    purpose=(
        "An external system limits charging and discharging locally, and the station reports those limits to the "
        "CSMS together with the time it last updated the schedule."
    ),
    requirements="Q05.FR.02, Q05.FR.04, Q05.FR.06",
    preconditions="an external control system is connected locally and may limit the charge",
    assertions=(
        "the dynamic profile running on external limits is accepted",
        "the station reports the charge and discharge limits the external system set",
        "the station reports the updated limits and a newer update time after the external system changes them",
    ),
    fault=FaultSpec(
        name="external_limits_not_reported_21",
        description="Takes the external limits but keeps reporting the limits the CSMS installed.",
        expected_case="TC_Q_112_CS",
        expected_check="TC_Q_112: the station reports the updated limits and a newer update time",
        station_switch="external_limits_not_reported",
    ),
)
async def tc_q_112_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    evse_id = ctx.cp.cfg.evse_id
    multiplier = float(ctx.cp.cfg.external_setpoint_multiplier)
    limit = round(7.0 * multiplier, 3)
    discharge = round(-6.0 * multiplier, 3)
    answer = await ctx.csms.call(
        "SetChargingProfile",
        {"evseId": evse_id, "chargingProfile": _external_limits_profile(12, limit, discharge)},
    )
    ctx.check_equal("TC_Q_112: the dynamic profile running on external limits is accepted", answer.get("status"), "Accepted")
    first = await _reported_profiles(ctx, 5, evse_id)
    first_periods = _periods(first)
    ctx.check(
        "TC_Q_112: the station reports the charge and discharge limits the external system set",
        any(
            period.get("operationMode") == "ExternalLimits"
            and period.get("limit") == limit
            and period.get("dischargeLimit") == discharge
            for period in first_periods
        ),
        f"wanted limit={limit} dischargeLimit={discharge} periods={first_periods}",
    )
    first_stamp = next((item.get("dynUpdateTime") for item in first if item.get("id") == 12), None)
    ctx.check("TC_Q_112: the reported profile carries the time it was last updated", bool(first_stamp), f"dynUpdateTime={first_stamp}")
    new_limit = round(8.0 * multiplier, 3)
    ctx.cp.set_external_limits(8.0, 0.0)
    second = await _reported_profiles(ctx, 6, evse_id)
    second_periods = _periods(second)
    second_stamp = next((item.get("dynUpdateTime") for item in second if item.get("id") == 12), None)
    ctx.check(
        "TC_Q_112: the station reports the updated limits and a newer update time",
        any(period.get("limit") == new_limit and period.get("dischargeLimit") == 0 for period in second_periods)
        and bool(second_stamp)
        and str(second_stamp) >= str(first_stamp),
        f"wanted limit={new_limit} periods={second_periods} dynUpdateTime={first_stamp}->{second_stamp}",
    )


@case21(
    id="TC_Q_113_CS",
    block=BLOCK,
    title="External V2X control - with a charging profile from CSMS - duration expired",
    purpose=(
        "An external system's limits govern the charge while their schedule lasts, and the profile underneath "
        "takes over again once that schedule's duration has run out."
    ),
    requirements="Q05.FR.07",
    preconditions="an external control system is connected locally and may limit the charge",
    assertions=(
        "both profiles are accepted",
        "the composite schedule shows the external limits while their schedule lasts",
        "the composite schedule falls back to the profile underneath once the schedule has expired",
    ),
    fault=FaultSpec(
        name="schedule_duration_ignored_21",
        description="Keeps applying a schedule after its own duration has run out.",
        expected_case="TC_Q_113_CS",
        expected_check="TC_Q_113: the composite schedule falls back to the profile underneath once the schedule has expired",
        station_switch="schedule_duration_ignored",
    ),
    timeout=120.0,
    notes=(
        "The document waits 35 seconds, longer than the 30-second duration, and asks for the composite schedule "
        "before and after; the two answers differ in operationMode, limit and dischargeLimit."
    ),
)
async def tc_q_113_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    evse_id = ctx.cp.cfg.evse_id
    multiplier = float(ctx.cp.cfg.external_setpoint_multiplier)
    # The external system limits the charge before the CSMS installs the profile that follows it.
    ctx.cp.set_external_limits(10.0, 0.0)
    base = {
        "id": 21,
        "stackLevel": 0,
        "chargingProfilePurpose": "TxDefaultProfile",
        "chargingProfileKind": "Relative",
        "chargingSchedule": [
            {
                "id": 1,
                "chargingRateUnit": "A",
                "chargingSchedulePeriod": [
                    {"startPeriod": 0, "limit": round(6.0 * multiplier, 3), "operationMode": "ChargingOnly"}
                ],
            }
        ],
    }
    external = {
        "id": 22,
        "stackLevel": 1,
        "chargingProfilePurpose": "TxDefaultProfile",
        "chargingProfileKind": "Dynamic",
        "chargingSchedule": [
            {
                "id": 1,
                "duration": 30,
                "chargingRateUnit": "A",
                "chargingSchedulePeriod": [{"startPeriod": 0, "operationMode": "ExternalLimits"}],
            }
        ],
    }
    for profile, label in ((base, "the profile underneath"), (external, "the external-limit profile")):
        answer = await ctx.csms.call("SetChargingProfile", {"evseId": evse_id, "chargingProfile": profile})
        ctx.check_equal(f"TC_Q_113: {label} is accepted", answer.get("status"), "Accepted")
    first = await ctx.csms.call("GetCompositeSchedule", {"evseId": evse_id, "duration": 20})
    first_period = ((first.get("schedule") or {}).get("chargingSchedulePeriod") or [{}])[0]
    ctx.check(
        "TC_Q_113: the composite schedule shows the external limits while their schedule lasts",
        first.get("status") == "Accepted"
        and first_period.get("operationMode") == "ExternalLimits"
        and first_period.get("limit") == round(10.0 * multiplier, 3)
        and first_period.get("dischargeLimit") == 0,
        f"period={first_period}",
    )
    await ctx.settle(35.0)
    second = await ctx.csms.call("GetCompositeSchedule", {"evseId": evse_id, "duration": 20})
    second_period = ((second.get("schedule") or {}).get("chargingSchedulePeriod") or [{}])[0]
    ctx.check(
        "TC_Q_113: the composite schedule falls back to the profile underneath once the schedule has expired",
        second.get("status") == "Accepted"
        and second_period.get("operationMode") == "ChargingOnly"
        and second_period.get("limit") == round(6.0 * multiplier, 3)
        and second_period.get("dischargeLimit") in (0, None),
        f"period={second_period}",
    )


async def _profiles_of_purpose(ctx: CaseContext, request_id: int, evse_id: int, purpose: str) -> list[dict]:
    await ctx.csms.call(
        "GetChargingProfiles",
        {"requestId": request_id, "evseId": evse_id, "chargingProfile": {"chargingProfilePurpose": purpose}},
    )
    await ctx.settle(0.6)
    profiles: list[dict] = []
    for payload in ctx.payloads("ReportChargingProfiles"):
        if payload.get("requestId") != request_id:
            continue
        profiles.extend(payload.get("chargingProfile") or [])
    return profiles


@case21(
    id="TC_Q_114_CS",
    block=BLOCK,
    title="External V2X control - with a charging profile from an External System - dynamic external limits",
    purpose=(
        "An external system sends a single charge limit, the station tells the CSMS about it and keeps it as its "
        "own external-constraints profile, and a second limit replaces the first."
    ),
    requirements="Q06.FR.02, Q06.FR.05, Q06.FR.07, Q06.FR.11",
    preconditions="an external control system is connected locally and can send a single charge limit",
    assertions=(
        "the station reports the first limit to the CSMS as an EMS limit",
        "the station reports an external-constraints profile carrying that limit",
        "the second limit replaces the first in both the report and the profile",
    ),
    fault=FaultSpec(
        name="external_limit_not_notified_21",
        description="Takes the external single limit without telling the CSMS about it.",
        expected_case="TC_Q_114_CS",
        expected_check="TC_Q_114: the station reports the first limit to the CSMS as an EMS limit",
        station_switch="external_limit_not_notified",
    ),
)
async def tc_q_114_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    evse_id = ctx.cp.cfg.evse_id
    multiplier = float(ctx.cp.cfg.external_setpoint_multiplier)

    def notified_limits() -> list[float]:
        values = []
        for payload in ctx.payloads("NotifyChargingLimit"):
            limit = payload.get("chargingLimit") or {}
            schedules = payload.get("chargingSchedule") or []
            periods = (schedules[0] or {}).get("chargingSchedulePeriod") or [] if schedules else []
            if limit.get("chargingLimitSource") != "EMS" or limit.get("isLocalGeneration") is not False:
                continue
            if len(periods) == 1 and periods[0].get("startPeriod") == 0:
                values.append(float(periods[0].get("limit")))
        return values

    await ctx.cp.apply_single_external_limit(8.0)
    await ctx.settle(0.8)
    first_limit = round(8.0 * multiplier, 3)
    ctx.check(
        "TC_Q_114: the station reports the first limit to the CSMS as an EMS limit",
        first_limit in notified_limits(),
        f"notified={notified_limits()} wanted={first_limit}",
    )
    first = await _profiles_of_purpose(ctx, 21, evse_id, "ChargingStationExternalConstraints")
    first_profile = next((item for item in first if item.get("chargingProfilePurpose") == "ChargingStationExternalConstraints"), {})
    first_schedule = first_profile.get("chargingSchedule") or {}
    if isinstance(first_schedule, list):
        first_schedule = first_schedule[0] if first_schedule else {}
    first_periods = first_schedule.get("chargingSchedulePeriod") or []
    ctx.check(
        "TC_Q_114: the station reports an external-constraints profile carrying that limit",
        first_profile.get("chargingProfileKind") == "Dynamic"
        and bool(first_profile.get("dynUpdateTime"))
        and len(first_periods) == 1
        and first_periods[0].get("startPeriod") == 0
        and first_periods[0].get("limit") == first_limit
        and first_periods[0].get("operationMode") == "ExternalLimits",
        f"profile={first_profile}",
    )
    first_stamp = str(first_profile.get("dynUpdateTime"))
    await ctx.cp.apply_single_external_limit(10.0)
    await ctx.settle(0.8)
    second_limit = round(10.0 * multiplier, 3)
    second = await _profiles_of_purpose(ctx, 22, evse_id, "ChargingStationExternalConstraints")
    second_profile = next(
        (item for item in second if item.get("chargingProfilePurpose") == "ChargingStationExternalConstraints"), {}
    )
    second_schedule = second_profile.get("chargingSchedule") or {}
    if isinstance(second_schedule, list):
        second_schedule = second_schedule[0] if second_schedule else {}
    second_periods = second_schedule.get("chargingSchedulePeriod") or []
    ctx.check(
        "TC_Q_114: the second limit replaces the first in both the report and the profile",
        second_limit in notified_limits()
        and len(second_periods) == 1
        and second_periods[0].get("limit") == second_limit
        and str(second_profile.get("dynUpdateTime")) >= first_stamp
        and len(
            [
                item
                for item in second
                if item.get("chargingProfilePurpose") == "ChargingStationExternalConstraints"
            ]
        )
        == 1,
        f"notified={notified_limits()} profile={second_profile} count={len(second)}",
    )
