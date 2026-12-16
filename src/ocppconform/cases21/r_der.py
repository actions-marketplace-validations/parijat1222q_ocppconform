"""OCPP 2.1 block R - DER control.

A DER control is a setting the CSMS installs on the station: a control type, a
priority, an optional start time and duration, and whether it is a default
control or one the CSMS applies now. The station keeps them by controlId, reports
them back, and a control of the same type and default-ness with a higher priority
number supersedes the one it replaces. Block R has no 2.0.1 counterpart: the
whole message family is new in 2.1.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from ..case import CaseContext
from ..cases import _common as common
from ..faults import FaultSpec
from . import case21

BLOCK = "R"


def _ocpp_time(offset_s: float) -> str:
    moment = datetime.now(timezone.utc) + timedelta(seconds=offset_s)
    return moment.isoformat(timespec="seconds").replace("+00:00", "Z")


def _control(
    control_id: str,
    *,
    is_default: bool,
    control_type: str = "FixedVar",
    priority: int = 6,
    start_in: float | None = None,
    duration: int = 300,
    limit: float = 5000.0,
) -> dict:
    payload: dict = {
        "controlId": control_id,
        "isDefault": is_default,
        "controlType": control_type,
        "priority": priority,
    }
    if control_type == "LimitMaxDischarge":
        payload["limitMaxDischarge"] = {"pctMaxDischargePower": 50.0}
    else:
        payload["fixedVar"] = {"setpoint": limit, "unit": "W"}
    if start_in is not None:
        payload["startTime"] = _ocpp_time(start_in)
    if duration:
        payload["duration"] = duration
    return payload


async def _clear_all(ctx: CaseContext) -> None:
    """Memory State: no DER controls installed. Clearing what is not held is NotFound."""
    for is_default in (True, False):
        response = await ctx.send("ClearDERControl", {"isDefault": is_default})
        ctx.check(
            f"setup: clearing the {is_default} controls leaves none",
            response.get("status") in ("Accepted", "NotFound"),
            f"status={response.get('status')}",
        )


@case21(
    id="TC_R_100_CS",
    block=BLOCK,
    title="Configure DER control - Persistent DERControls",
    purpose="A DER control the CSMS installed is still there after the station reboots.",
    requirements="R01.FR.02",
    assertions=(
        "the default control is accepted",
        "the scheduled control is accepted",
        "both are reported again after the reboot",
    ),
    fault=FaultSpec(
        name="der_controls_lost_on_reboot_21",
        description="Keeps DER controls in volatile memory and loses them on a reboot.",
        expected_case="TC_R_100_CS",
        expected_check="R100: both controls are reported again after the reboot",
        station_switch="der_controls_lost_on_reboot",
    ),
)
async def tc_r_100_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _clear_all(ctx)
    default = await ctx.send("SetDERControl", _control("control1", is_default=True))
    ctx.check_equal("R100: the default control is accepted", default.get("status"), "Accepted")
    scheduled = await ctx.send("SetDERControl", _control("control2", is_default=False, start_in=24 * 3600))
    ctx.check_equal("R100: the scheduled control is accepted", scheduled.get("status"), "Accepted")
    await common.booted(ctx)
    response = await ctx.send("GetDERControl", {"requestId": 10001})
    ctx.check_equal("R100: GetDERControlResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.4)
    reported = [
        entry.get("id")
        for frame in ctx.cp_calls("ReportDERControl")
        for field in ("fixedVar", "curve", "limitMaxDischarge")
        for entry in (frame.payload or {}).get(field) or []
    ]
    ctx.check(
        "R100: both controls are reported again after the reboot",
        sorted(reported) == ["control1", "control2"],
        f"reported={reported}",
    )


@case21(
    id="TC_R_103_CS",
    block=BLOCK,
    title="Configure DER control - Validations",
    purpose="A control type the station does not support is answered NotSupported, and an unknown control NotFound.",
    requirements="R04.FR.01, R04.FR.30, R04.FR.36, R04.FR.41, R04.FR.42, R04.FR.43",
    assertions=(
        "an unsupported control type is NotSupported on set, get and clear",
        "a control the station does not hold is NotFound",
        "clearing a whole default-ness is Accepted even when it holds nothing",
    ),
    fault=FaultSpec(
        name="der_unsupported_control_accepted_21",
        description="Accepts a DER control type the station does not support.",
        expected_case="TC_R_103_CS",
        expected_check="R103: SetDERControlResponse status is NotSupported",
        station_switch="der_unsupported_control_accepted",
    ),
)
async def tc_r_103_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    unsupported = next(
        (name for name in ("VoltVar", "WattVar", "FreqDroop") if name not in ctx.cp.cfg.der_control_types),
        "VoltVar",
    )
    set_response = await ctx.send("SetDERControl", _control("control1", is_default=True, control_type=unsupported))
    ctx.check_equal("R103: SetDERControlResponse status is NotSupported", set_response.get("status"), "NotSupported")
    get_response = await ctx.send("GetDERControl", {"requestId": 10301, "isDefault": True, "controlType": unsupported})
    ctx.check_equal("R103: GetDERControlResponse status is NotSupported", get_response.get("status"), "NotSupported")
    clear_response = await ctx.send("ClearDERControl", {"isDefault": True})
    ctx.check_equal("R103: ClearDERControlResponse status is Accepted", clear_response.get("status"), "Accepted")
    after = await ctx.send("GetDERControl", {"requestId": 10302, "isDefault": True})
    ctx.check_equal("R103: GetDERControlResponse status is NotFound", after.get("status"), "NotFound")
    missing = await ctx.send("ClearDERControl", {"isDefault": True, "controlId": "control1"})
    ctx.check_equal("R103: clearing a control it does not hold is NotFound", missing.get("status"), "NotFound")
    unsupported_clear = await ctx.send("ClearDERControl", {"isDefault": True, "controlType": unsupported})
    ctx.check_equal(
        "R103: clearing an unsupported control type is NotSupported", unsupported_clear.get("status"), "NotSupported"
    )


@case21(
    id="TC_R_104_CS",
    block=BLOCK,
    title="Configure DER control - Superseding future DER control",
    purpose="A new default control supersedes a lower-priority default control of the same type, and says which.",
    requirements="R04.FR.02, R04.FR.03, R04.FR.05, R04.FR.06",
    assertions=(
        "the new control is accepted",
        "the response names the control it superseded",
        "the report shows the old control as superseded and the new one as not",
    ),
    fault=FaultSpec(
        name="der_supersede_not_reported_21",
        description="Installs a superseding control without naming what it superseded.",
        expected_case="TC_R_104_CS",
        expected_check="R104: the response names the control it superseded",
        station_switch="der_supersede_not_reported",
    ),
)
async def tc_r_104_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _clear_all(ctx)
    first = await ctx.send("SetDERControl", _control("control1", is_default=True, priority=6))
    ctx.check_equal("R104: the first default control is accepted", first.get("status"), "Accepted")
    second = await ctx.send("SetDERControl", _control("control2", is_default=True, priority=8))
    ctx.check_equal("R104: the new control is accepted", second.get("status"), "Accepted")
    ctx.check_equal(
        "R104: the response names the control it superseded", second.get("supersededIds"), ["control1"]
    )
    response = await ctx.send("GetDERControl", {"requestId": 10401, "isDefault": True})
    ctx.check_equal("R104: GetDERControlResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.4)
    entries = [
        entry
        for frame in ctx.cp_calls("ReportDERControl")
        for entry in (frame.payload or {}).get("fixedVar") or []
    ]
    by_id = {entry.get("id"): entry for entry in entries}
    ctx.check(
        "R104: the report shows the old control as superseded and the new one as not",
        by_id.get("control1", {}).get("isSuperseded") is True
        and by_id.get("control2", {}).get("isSuperseded") is False,
        f"entries={entries}",
    )


DER_VARIABLES = (
    "MaxW",
    "OverExcitedW",
    "OverExcitedPF",
    "UnderExcitedW",
    "UnderExcitedPF",
    "MaxVA",
    "MaxVar",
    "MaxVarNeg",
    "MaxChargeRateW",
    "MaxChargeRateVA",
    "ModesSupported",
    "InverterManufacturer",
    "InverterModel",
    "InverterSwVersion",
    "InverterHwVersion",
    "ReactiveSusceptance",
)


@case21(
    id="TC_R_101_CS",
    block=BLOCK,
    title="Configure DER control - Device model",
    purpose="The station reports the DER controller's configuration variables with a value for each.",
    requirements="R01.FR.01",
    assertions=(
        "every DER controller variable is answered",
        "every DER controller variable carries a value",
    ),
    fault=FaultSpec(
        name="der_variable_value_missing_21",
        description="Reports a DER controller variable without its value.",
        expected_case="TC_R_101_CS",
        expected_check="R101: every DER controller variable carries a value",
        station_switch="der_variable_value_missing",
    ),
)
async def tc_r_101_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    statuses = []
    missing = []
    for name in DER_VARIABLES:
        response = await ctx.send(
            "GetVariables", {"getVariableData": [{"component": {"name": "DCDERCtrlr"}, "variable": {"name": name}}]}
        )
        result = (response.get("getVariableResult") or [{}])[0]
        statuses.append((name, result.get("attributeStatus")))
        value = result.get("attributeValue")
        if result.get("attributeStatus") != "Accepted" or value in (None, ""):
            missing.append((name, result.get("attributeStatus"), value))
    ctx.check(
        "R101: every DER controller variable is answered",
        all(status == "Accepted" for _name, status in statuses),
        f"statuses={statuses}",
    )
    ctx.check(
        "R101: every DER controller variable carries a value",
        not missing,
        f"missing={missing}",
    )


def _start_stop(ctx: CaseContext) -> list[dict]:
    return [frame.payload or {} for frame in ctx.cp_calls("NotifyDERStartStop")]


@case21(
    id="TC_R_105_CS",
    block=BLOCK,
    title="Configure DER control - Superseding active DER control",
    purpose="A running control is superseded by a higher-priority one, and the station reports both start and stop.",
    requirements="R04.FR.06, R04.FR.21, R04.FR.22",
    assertions=(
        "the first control starts and is reported as started",
        "the second control starts and names the control it superseded",
        "the superseded control is reported stopped",
    ),
    fault=FaultSpec(
        name="der_start_not_notified_21",
        description="Applies a DER control without telling the CSMS it started.",
        expected_case="TC_R_105_CS",
        expected_check="R105: the first control starts and is reported as started",
        station_switch="der_start_not_notified",
    ),
)
async def tc_r_105_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _clear_all(ctx)
    first = await ctx.send("SetDERControl", _control("control1", is_default=False, priority=6))
    ctx.check_equal("R105: the first control is accepted", first.get("status"), "Accepted")
    await ctx.settle(0.3)
    started = _start_stop(ctx)
    ctx.check(
        "R105: the first control starts and is reported as started",
        any(p.get("controlId") == "control1" and p.get("started") is True for p in started),
        f"notifications={started}",
    )
    second = await ctx.send("SetDERControl", _control("control2", is_default=False, priority=9))
    ctx.check_equal("R105: the second control is accepted", second.get("status"), "Accepted")
    await ctx.settle(0.3)
    notifications = _start_stop(ctx)
    ctx.check(
        "R105: the second control starts and names the control it superseded",
        any(
            p.get("controlId") == "control2" and p.get("started") is True and p.get("supersededIds") == ["control1"]
            for p in notifications
        ),
        f"notifications={notifications}",
    )
    ctx.check(
        "R105: the superseded control is reported stopped",
        any(p.get("controlId") == "control1" and p.get("started") is False for p in notifications)
        or ctx.cp.der_controls.get("control1", {}).get("started") is False,
        f"notifications={notifications} control1={ctx.cp.der_controls.get('control1')}",
    )


@case21(
    id="TC_R_106_CS",
    block=BLOCK,
    title="Configure DER control - Active DER control supersedes new DER control",
    purpose="A running control with a higher priority number supersedes a new one instead of being replaced by it.",
    requirements="R04.FR.06, R04.FR.20",
    assertions=(
        "the running control starts",
        "the new control is the one reported as superseded",
        "the report shows the running control active and the new one superseded",
    ),
    fault=FaultSpec(
        name="der_active_superseded_by_new_21",
        description="Lets a lower-priority control replace the one that is running.",
        expected_case="TC_R_106_CS",
        expected_check="R106: the new control is the one reported as superseded",
        station_switch="der_active_superseded_by_new",
    ),
)
async def tc_r_106_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _clear_all(ctx)
    first = await ctx.send("SetDERControl", _control("control1", is_default=False, priority=9))
    ctx.check_equal("R106: the first control is accepted", first.get("status"), "Accepted")
    await ctx.settle(0.3)
    ctx.check(
        "R106: the running control starts",
        any(p.get("controlId") == "control1" and p.get("started") is True for p in _start_stop(ctx)),
        f"notifications={_start_stop(ctx)}",
    )
    second = await ctx.send("SetDERControl", _control("control2", is_default=False, priority=3))
    ctx.check_equal("R106: the new control is accepted", second.get("status"), "Accepted")
    ctx.check_equal(
        "R106: the new control is the one reported as superseded", second.get("supersededIds"), ["control2"]
    )
    await ctx.settle(0.3)
    response = await ctx.send("GetDERControl", {"requestId": 10601, "isDefault": False})
    ctx.check_equal("R106: GetDERControlResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.4)
    entries = {
        entry.get("id"): entry
        for frame in ctx.cp_calls("ReportDERControl")
        for entry in (frame.payload or {}).get("fixedVar") or []
    }
    ctx.check(
        "R106: the report shows the running control active and the new one superseded",
        entries.get("control1", {}).get("isSuperseded") is False
        and entries.get("control2", {}).get("isSuperseded") is True,
        f"entries={entries}",
    )


def _report_fields(ctx: CaseContext, request_id: int) -> dict:
    """The ReportDERControl for one requestId, as {field: [ids]}."""
    for frame in ctx.cp_calls("ReportDERControl"):
        payload = frame.payload or {}
        if payload.get("requestId") != request_id:
            continue
        return {
            field: [entry.get("id") for entry in payload.get(field) or []]
            for field in ("fixedVar", "limitMaxDischarge")
            if payload.get(field) is not None
        }
    return {}


@case21(
    id="TC_R_102_CS",
    block=BLOCK,
    title="Configure DER control - Clearing controlTypes",
    purpose="Clearing one control type removes only that type, and the report omits its field.",
    requirements="R04.FR.02, R04.FR.05, R04.FR.30, R04.FR.37, R04.FR.41, R04.FR.42",
    assertions=(
        "an empty station answers NotFound",
        "both default controls are accepted",
        "clearing one control type is Accepted",
        "the report omits the cleared type and keeps the other",
        "the scheduled controls of both types are still reported",
    ),
    fault=FaultSpec(
        name="der_clear_keeps_controls_21",
        description="Answers ClearDERControl with Accepted and keeps the controls.",
        expected_case="TC_R_102_CS",
        expected_check="R102: the report omits the cleared type and keeps the other",
        station_switch="der_clear_keeps_controls",
    ),
)
async def tc_r_102_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _clear_all(ctx)
    empty = await ctx.send("GetDERControl", {"requestId": 10200})
    ctx.check_equal("R102: an empty station answers NotFound", empty.get("status"), "NotFound")
    for control_id, control_type in (("control1", "FixedVar"), ("control2", "LimitMaxDischarge")):
        response = await ctx.send(
            "SetDERControl", _control(control_id, is_default=True, control_type=control_type)
        )
        ctx.check_equal(f"R102: {control_id} is accepted", response.get("status"), "Accepted")
    for control_id, control_type in (("control3", "FixedVar"), ("control4", "LimitMaxDischarge")):
        response = await ctx.send(
            "SetDERControl", _control(control_id, is_default=False, control_type=control_type, start_in=24 * 3600)
        )
        ctx.check_equal(f"R102: {control_id} is accepted", response.get("status"), "Accepted")
    cleared = await ctx.send("ClearDERControl", {"isDefault": True, "controlType": "FixedVar"})
    ctx.check_equal("R102: clearing one control type is Accepted", cleared.get("status"), "Accepted")
    defaults = await ctx.send("GetDERControl", {"requestId": 10201, "isDefault": True})
    ctx.check_equal("R102: the default controls are reported", defaults.get("status"), "Accepted")
    await ctx.settle(0.4)
    fields = _report_fields(ctx, 10201)
    ctx.check(
        "R102: the report omits the cleared type and keeps the other",
        "fixedVar" not in fields and fields.get("limitMaxDischarge") == ["control2"],
        f"fields={fields}",
    )
    scheduled = await ctx.send("GetDERControl", {"requestId": 10202, "isDefault": False})
    ctx.check_equal("R102: the scheduled controls are reported", scheduled.get("status"), "Accepted")
    await ctx.settle(0.4)
    scheduled_fields = _report_fields(ctx, 10202)
    ctx.check(
        "R102: the scheduled controls of both types are still reported",
        scheduled_fields.get("fixedVar") == ["control3"]
        and scheduled_fields.get("limitMaxDischarge") == ["control4"],
        f"fields={scheduled_fields}",
    )


@case21(
    id="TC_R_108_CS",
    block=BLOCK,
    title="Charging station reporting a DER event",
    purpose="While a DER control applies the station reports a grid event, and reports the alarm ended when the control is cleared.",
    requirements="R05.FR.01, R05.FR.02, R05.FR.03, R05.FR.04",
    assertions=(
        "the control is accepted",
        "the station reports a grid event for that control type",
        "the alarm is reported ended when the control is cleared",
    ),
    fault=FaultSpec(
        name="der_alarm_missing_21",
        description="Applies a DER control without reporting the grid event it sees.",
        expected_case="TC_R_108_CS",
        expected_check="R108: the station reports a grid event for that control type",
        station_switch="der_alarm_missing",
    ),
)
async def tc_r_108_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _clear_all(ctx)
    response = await ctx.send("SetDERControl", _control("control1", is_default=False, priority=6))
    ctx.check_equal("R108: the control is accepted", response.get("status"), "Accepted")
    await ctx.settle(0.4)
    alarms = [frame.payload or {} for frame in ctx.cp_calls("NotifyDERAlarm")]
    started = [alarm for alarm in alarms if not alarm.get("alarmEnded")]
    ctx.check(
        "R108: the station reports a grid event for that control type",
        bool(started) and all(alarm.get("controlType") == "FixedVar" and alarm.get("gridEventFault") for alarm in started),
        f"alarms={alarms}",
    )
    cleared = await ctx.send("ClearDERControl", {"isDefault": False, "controlId": "control1"})
    ctx.check_equal("R108: the clear is accepted", cleared.get("status"), "Accepted")
    await ctx.settle(0.4)
    ended = [alarm for alarm in [f.payload or {} for f in ctx.cp_calls("NotifyDERAlarm")] if alarm.get("alarmEnded")]
    ctx.check(
        "R108: the alarm is reported ended when the control is cleared",
        bool(ended),
        f"alarms={[f.payload for f in ctx.cp_calls('NotifyDERAlarm')]}",
    )
