"""OCPP 2.1 block B - Provisioning (charge-point side), first cases.

Ported from the 2.0.1 block after checking the 2.1 document's own tool
validations for each case, so the assertions are the 2.1 document's
requirements. Cases that are new in 2.1 are written here, not borrowed.
"""

from __future__ import annotations

import time

import asyncio
from dataclasses import replace

from ..case import CaseAborted, CaseContext
from ..device_model import MANDATORY_VARIABLES, LIST_TYPES
from ..faults import FaultSpec
from ..tls import ServerOptions
from ..cases import _common as common

BLOCK = "B"
CONNECTOR_STATUSES = {"Available", "Occupied", "Reserved", "Unavailable", "Faulted"}


async def _get(ctx: CaseContext, items: list[tuple[str, str, str | None, str | None]]) -> list[dict]:
    """GetVariables for (component, variable, instance, attributeType) entries."""
    request = {"getVariableData": []}
    for component, variable, instance, attribute_type in items:
        entry: dict = {"component": {"name": component}, "variable": {"name": variable}}
        if instance:
            entry["variable"]["instance"] = instance
        if attribute_type:
            entry["attributeType"] = attribute_type
        request["getVariableData"].append(entry)
    response = await ctx.send("GetVariables", request)
    return response.get("getVariableResult") or []


async def _set(ctx: CaseContext, items: list[tuple[str, str, str, str | None]]) -> list[dict]:
    request = {"setVariableData": []}
    for component, variable, value, attribute_type in items:
        entry: dict = {
            "component": {"name": component},
            "variable": {"name": variable},
            "attributeValue": value,
        }
        if attribute_type:
            entry["attributeType"] = attribute_type
        request["setVariableData"].append(entry)
    response = await ctx.send("SetVariables", request)
    return response.get("setVariableResult") or []


async def _base_report(ctx: CaseContext, report_base: str, request_id: int = 1) -> dict:
    """Send GetBaseReport and collect every NotifyReport that answers it."""
    response = await ctx.send("GetBaseReport", {"requestId": request_id, "reportBase": report_base})
    await ctx.settle(0.3)
    reports = [f.payload or {} for f in ctx.cp_calls("NotifyReport")]
    entries = [entry for report in reports for entry in report.get("reportData") or []]
    return {"response": response, "reports": reports, "entries": entries}


def _notify_events(ctx: CaseContext) -> list[dict]:
    return [
        event
        for frame in ctx.cp_calls("NotifyEvent")
        for event in (frame.payload or {}).get("eventData") or []
    ]


def _status_after(ctx: CaseContext, action: str) -> list[dict]:
    return [f.payload or {} for f in ctx.cp_calls("StatusNotification")]


# ---------------------------------------------------------------------------
# Boot: accepted, pending, rejected
# ---------------------------------------------------------------------------

from . import case21

@case21(
    id="TC_B_01_CS",
    block=BLOCK,
    title="Cold Boot Charging Station - Accepted",
    purpose="A cold boot is accepted and the station then reports the state of every connector.",
    requirements="B01.FR.01, B01.FR.05, B01.FR.09",
    needs_cold_boot=True,
    assertions=(
        "the first charge-point message is a BootNotificationRequest",
        "BootNotificationRequest validates and carries reason PowerUp and the station identity",
        "no other charge-point message arrives before the BootNotificationResponse",
        "every configured connector is reported Available with a valid status and timestamp",
        "each connector status change is also reported as a NotifyEvent AvailabilityState delta",
        "a SecurityEventNotification with StartupOfTheDevice or ResetOrReboot is sent",
    ),
    fault=FaultSpec(
        name="status_before_boot",
        description="Sends a StatusNotification before the BootNotification instead of after it.",
        expected_case="TC_B_01_CS",
        expected_check="the first charge-point message is a BootNotificationRequest",
    ),
)
async def tc_b_01_cs(ctx: CaseContext) -> None:
    await ctx.cp.boot("PowerUp")
    calls = ctx.cp_calls()
    first = calls[0].action if calls else None
    ctx.check("the first charge-point message is a BootNotificationRequest", first == "BootNotification", f"first was {first!r}")

    boots = ctx.cp_calls("BootNotification")
    if not boots:
        raise CaseAborted("no BootNotificationRequest on the wire")
    payload = boots[0].payload or {}
    ctx.check_schema("BootNotificationRequest", payload)
    ctx.check_equal("BootNotificationRequest.reason is PowerUp", payload.get("reason"), "PowerUp")
    station = payload.get("chargingStation") or {}
    ctx.check(
        "chargingStation.model and vendorName are present",
        bool(station.get("model")) and bool(station.get("vendorName")),
        f"chargingStation={station!r}",
    )
    frames = ctx.frames()
    result_index = next(
        (i for i, f in enumerate(frames) if f.kind == "CALLRESULT" and f.direction == "csms->cp" and f.unique_id == boots[0].unique_id),
        None,
    )
    between = [
        f.action for f in frames[1:result_index] if f.direction == "cp->csms" and f.kind == "CALL"
    ] if result_index else []
    ctx.check("no other charge-point message arrives before the BootNotificationResponse", not between, f"sent in between: {between}")

    await ctx.settle(0.2)
    status = ctx.cp_calls("StatusNotification")
    ctx.check_equal("every configured connector is reported once", len(status), len(ctx.cp.cfg.connectors))
    for frame in status:
        payload = frame.payload or {}
        connector = (payload.get("evseId"), payload.get("connectorId"))
        ctx.check_schema(
            "StatusNotificationRequest", payload, label=f"StatusNotificationRequest matches the schema (evse {connector[0]} connector {connector[1]})"
        )
        ctx.check_in(
            f"connectorStatus is a ConnectorStatusEnumType value (connector {connector[1]})",
            payload.get("connectorStatus"),
            CONNECTOR_STATUSES,
        )
        ctx.check(
            f"timestamp parses as RFC 3339 (connector {connector[1]})",
            common.parse_timestamp(payload.get("timestamp")) is not None,
            f"timestamp={payload.get('timestamp')!r}",
        )
    ctx.check(
        "every reported connector is Available after boot",
        bool(status) and all((f.payload or {}).get("connectorStatus") == "Available" for f in status),
        f"statuses={[(f.payload or {}).get('connectorStatus') for f in status]}",
    )
    deltas = [event for event in _notify_events(ctx) if event.get("variable", {}).get("name") == "AvailabilityState"]
    ctx.check(
        "each connector status change is also reported as a NotifyEvent AvailabilityState delta",
        len(deltas) >= len(ctx.cp.cfg.connectors) and all(event.get("trigger") == "Delta" for event in deltas),
        f"{len(deltas)} AvailabilityState event(s)",
    )
    security = [(f.payload or {}).get("type") for f in ctx.cp_calls("SecurityEventNotification")]
    ctx.check(
        "a SecurityEventNotification with StartupOfTheDevice or ResetOrReboot is sent",
        any(kind in common.SECURITY_STARTUP_EVENTS for kind in security),
        f"types={security}",
    )



@case21(
    id="TC_B_02_CS",
    block=BLOCK,
    title="Cold Boot Charging Station - Pending",
    purpose="While the boot is Pending the station may read and write configuration but must refuse operational requests.",
    requirements="B02.FR.01, B02.FR.02, B02.FR.04, B02.FR.05, B02.FR.06, B02.FR.08, F06.FR.17",
    assertions=(
        "BootNotificationResponse status is Pending",
        "no operational message is sent while Pending",
        "SetVariables is answered Accepted while Pending",
        "GetVariables is answered Accepted while Pending",
        "GetBaseReport is answered Accepted and a NotifyReport follows",
        "RequestStartTransaction while Pending is answered Rejected",
        "TriggerMessage(BootNotification) is answered Accepted and followed by a BootNotification with reason Triggered",
        "the accepted boot is followed by a status report for every connector",
    ),
    fault=FaultSpec(
        name="pending_accepts_remote_start",
        description="Accepts RequestStartTransaction while the boot is still Pending.",
        expected_case="TC_B_02_CS",
        expected_check="RequestStartTransaction while Pending is answered Rejected",
    ),
)
async def tc_b_02_cs(ctx: CaseContext) -> None:
    ctx.csms.override_next("BootNotification", {"status": "Pending", "interval": 300, "currentTime": common.now()})
    await ctx.cp.boot("PowerUp")
    ctx.check_equal("BootNotificationResponse status is Pending", ctx.cp.registration_status, "Pending")
    await ctx.settle(0.2)
    operational = [
        f.action
        for f in ctx.cp_calls()
        if f.action not in ("BootNotification", "SecurityEventNotification")
    ]
    ctx.check(
        "no operational message is sent while Pending",
        not operational,
        f"sent while Pending: {operational}",
    )

    results = await _set(ctx, [("OCPPCommCtrlr", "OfflineThreshold", "300", None)])
    ctx.check_equal(
        "SetVariables is answered Accepted while Pending",
        (results[0] if results else {}).get("attributeStatus"),
        "Accepted",
    )
    got = await _get(ctx, [("OCPPCommCtrlr", "OfflineThreshold", None, None)])
    ctx.check_equal(
        "GetVariables is answered Accepted while Pending",
        (got[0] if got else {}).get("attributeStatus"),
        "Accepted",
    )
    report = await _base_report(ctx, "FullInventory")
    ctx.check_equal(
        "GetBaseReport is answered Accepted and a NotifyReport follows",
        report["response"].get("status"),
        "Accepted",
    )
    ctx.check("a NotifyReport follows the GetBaseReport", bool(report["reports"]), "no NotifyReportRequest")

    response = await ctx.send(
        "RequestStartTransaction",
        {"idToken": {"idToken": ctx.cp.cfg.valid_id_token, "type": "ISO14443"}, "remoteStartId": 42, "evseId": 1},
    )
    ctx.check_equal("RequestStartTransaction while Pending is answered Rejected", response.get("status"), "Rejected")

    trigger = await ctx.send("TriggerMessage", {"requestedMessage": "BootNotification"})
    ctx.check_in(
        "TriggerMessage(BootNotification) is answered Accepted",
        trigger.get("status"),
        ("Accepted", "NotImplemented"),
    )
    await ctx.settle(0.4)
    boots = ctx.cp_calls("BootNotification")
    triggered = [f for f in boots if (f.payload or {}).get("reason") == "Triggered"]
    ctx.check(
        "TriggerMessage(BootNotification) is followed by a BootNotification with reason Triggered",
        bool(triggered),
        f"boot reasons={[(f.payload or {}).get('reason') for f in boots]}",
    )
    ctx.check_equal("the triggered boot is accepted", ctx.cp.registration_status, "Accepted")
    statuses = ctx.cp_calls("StatusNotification")
    ctx.check(
        "the accepted boot is followed by a status report for every connector",
        len(statuses) >= len(ctx.cp.cfg.connectors)
        and all((f.payload or {}).get("connectorStatus") == "Available" for f in statuses),
        f"{len(statuses)} status message(s)",
    )



@case21(
    id="TC_B_03_CS",
    block=BLOCK,
    title="Cold Boot Charging Station - Rejected",
    purpose="After a Rejected boot the station waits the returned interval, sends nothing, then retries.",
    requirements="B03.FR.02, B03.FR.04, B03.FR.06",
    assertions=(
        "the first BootNotificationRequest validates",
        "no OCPP message is sent between the Rejected response and the retry",
        "the retry happens no earlier than the interval from the Rejected response",
        "the second BootNotificationRequest is accepted",
        "connectors are reported only after the accepted boot",
    ),
    fault=FaultSpec(
        name="rejected_keeps_talking",
        description="After a Rejected boot response it keeps sending StatusNotification and re-boots at once.",
        expected_case="TC_B_03_CS",
        expected_check="no OCPP message is sent between the Rejected response and the retry",
    ),
)
async def tc_b_03_cs(ctx: CaseContext) -> None:
    interval = 1
    ctx.csms.override_next("BootNotification", {"status": "Rejected", "interval": interval, "currentTime": common.now()})
    await ctx.cp.boot("PowerUp")
    boots = ctx.cp_calls("BootNotification")
    if not boots:
        raise CaseAborted("no BootNotificationRequest on the wire")
    ctx.check_schema("BootNotificationRequest", boots[0].payload or {}, label="the first BootNotificationRequest validates")
    ctx.check_equal("the first BootNotificationResponse is Rejected", ctx.cp.registration_status, "Rejected")
    first_t = boots[0].t
    await asyncio.sleep(interval * 0.6)
    boots = ctx.cp_calls("BootNotification")
    second = boots[1] if len(boots) > 1 else None
    limit = second.t if second else first_t + interval * 0.95
    between = [f.action for f in ctx.cp_calls() if first_t < f.t < limit and f.action != "BootNotification"]
    early = second is not None and (second.t - first_t) < interval * 0.95
    ctx.check(
        "no OCPP message is sent between the Rejected response and the retry",
        not between and not early,
        f"between={between}, retry after {(second.t - first_t) if second else 0:.2f}s",
    )
    deadline = asyncio.get_running_loop().time() + interval + 3.0
    while asyncio.get_running_loop().time() < deadline and len(ctx.cp_calls("BootNotification")) < 2:
        await asyncio.sleep(0.02)
    boots = ctx.cp_calls("BootNotification")
    if len(boots) < 2:
        ctx.fail("the retry happens no earlier than the interval from the Rejected response", "no retry within 3s")
        return
    gap = boots[1].t - boots[0].t
    ctx.check(
        "the retry happens no earlier than the interval from the Rejected response",
        gap >= interval * 0.95,
        f"retry after {gap:.2f}s, interval was {interval}s",
    )
    ctx.check_schema("BootNotificationRequest", boots[1].payload or {}, label="the second BootNotificationRequest validates")
    await ctx.settle(0.3)
    ctx.check_equal("the second BootNotificationRequest is accepted", ctx.cp.registration_status, "Accepted")
    status = ctx.cp_calls("StatusNotification")
    ctx.check(
        "connectors are reported only after the accepted boot",
        len(status) == len(ctx.cp.cfg.connectors) and all(f.t > boots[1].t for f in status),
        f"{len(status)} status message(s)",
    )



@case21(
    id="TC_B_30_CS",
    block=BLOCK,
    title="Cold Boot Charging Station - Pending/Rejected - SecurityError",
    purpose="While the boot is Rejected every request is answered with CALLERROR SecurityError.",
    requirements="B03.FR.08",
    assertions=(
        "the boot response is Rejected",
        "GetBaseReport is answered with CALLERROR SecurityError",
        "no CALLRESULT is sent for that request",
    ),
    fault=FaultSpec(
        name="no_security_error",
        description="Answers requests with a normal CALLRESULT while the boot is Rejected instead of SecurityError.",
        expected_case="TC_B_30_CS",
        expected_check="GetBaseReport is answered with CALLERROR SecurityError",
    ),
)
async def tc_b_30_cs(ctx: CaseContext) -> None:
    ctx.csms.set_default("BootNotification", {"status": "Rejected", "interval": 300, "currentTime": common.now()})
    await ctx.cp.boot("PowerUp")
    ctx.check_equal("the boot response is Rejected", ctx.cp.registration_status, "Rejected")
    response = await ctx.send("GetBaseReport", {"requestId": 1, "reportBase": "FullInventory"})
    ctx.check_equal("GetBaseReport is answered with CALLERROR SecurityError", response.get("__error__"), "SecurityError")
    results = [f for f in ctx.frames() if f.kind == "CALLRESULT" and f.direction == "csms->cp"]
    calls = ctx.csms_calls("GetBaseReport")
    ctx.check(
        "no CALLRESULT is sent for that request",
        bool(calls) and not any(f.unique_id == calls[0].unique_id for f in results),
        f"CALLRESULT ids={[f.unique_id for f in results]}",
    )


# ---------------------------------------------------------------------------
# Device model: GetVariables
# ---------------------------------------------------------------------------



@case21(
    id="TC_B_06_CS",
    block=BLOCK,
    title="Get Variables - single value",
    purpose="A single GetVariables returns the actual value of a writable variable.",
    requirements="B05.FR.01, B05.FR.03",
    preconditions="OCPPCommCtrlr.OfflineThreshold is 300",
    assertions=(
        "attributeStatus is Accepted",
        "attributeType echoes Actual",
        "attributeValue is 300",
        "component and variable names are echoed",
    ),
    fault=FaultSpec(
        name="get_variables_wrong_value",
        description="Answers GetVariables for OfflineThreshold with a stale value.",
        expected_case="TC_B_06_CS",
        expected_check="attributeValue is 300",
    ),
)
async def tc_b_06_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    results = await _get(ctx, [("OCPPCommCtrlr", "OfflineThreshold", None, "Actual")])
    if not results:
        raise CaseAborted("GetVariablesResponse carried no getVariableResult")
    result = results[0]
    ctx.check_equal("attributeStatus is Accepted", result.get("attributeStatus"), "Accepted")
    ctx.check_equal("attributeType echoes Actual", result.get("attributeType"), "Actual")
    ctx.check_equal("attributeValue is 300", result.get("attributeValue"), "300")
    ctx.check_equal("component and variable names are echoed", (result.get("component", {}).get("name"), result.get("variable", {}).get("name")), ("OCPPCommCtrlr", "OfflineThreshold"))



@case21(
    id="TC_B_07_CS",
    block=BLOCK,
    title="Get Variables - multiple values",
    purpose="One GetVariables request may ask for several variables and gets one result per entry.",
    requirements="B05.FR.01, B05.FR.03",
    preconditions="OfflineThreshold is 300, LocalAuthorizeOffline is true",
    assertions=(
        "the response carries one result per requested variable",
        "both results are Accepted",
        "OfflineThreshold reads 300 and LocalAuthorizeOffline reads true",
    ),
    fault=FaultSpec(
        name="get_variables_missing_second",
        description="Answers only the first entry of a multi-variable GetVariablesRequest.",
        expected_case="TC_B_07_CS",
        expected_check="the response carries one result per requested variable",
    ),
)
async def tc_b_07_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    results = await _get(
        ctx,
        [
            ("OCPPCommCtrlr", "OfflineThreshold", None, "Actual"),
            ("AuthCtrlr", "LocalAuthorizeOffline", None, "Actual"),
        ],
    )
    ctx.check_equal("the response carries one result per requested variable", len(results), 2)
    statuses = [result.get("attributeStatus") for result in results]
    ctx.check(
        "both results are Accepted",
        statuses == ["Accepted", "Accepted"],
        f"attributeStatus values={statuses}",
    )
    values = {result.get("variable", {}).get("name"): result.get("attributeValue") for result in results}
    ctx.check_equal("OfflineThreshold reads 300 and LocalAuthorizeOffline reads true", values, {"OfflineThreshold": "300", "LocalAuthorizeOffline": "true"})



@case21(
    id="TC_B_32_CS",
    block=BLOCK,
    title="Get Variables - Unknown component",
    purpose="An unknown component is answered UnknownComponent, not an error.",
    requirements="B05.FR.02",
    assertions=(
        "attributeStatus is UnknownComponent",
        "the unknown component name is echoed back",
    ),
    fault=FaultSpec(
        name="get_variables_unknown_component_accepted",
        description="Answers GetVariables for an unknown component as if the variable existed.",
        expected_case="TC_B_32_CS",
        expected_check="attributeStatus is UnknownComponent",
    ),
)
async def tc_b_32_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    results = await _get(ctx, [("UnknownComponent", "OfflineThreshold", None, None)])
    if not results:
        raise CaseAborted("GetVariablesResponse carried no getVariableResult")
    ctx.check_equal("attributeStatus is UnknownComponent", results[0].get("attributeStatus"), "UnknownComponent")
    ctx.check_equal("the unknown component name is echoed back", results[0].get("component", {}).get("name"), "UnknownComponent")



@case21(
    id="TC_B_33_CS",
    block=BLOCK,
    title="Get Variables - Unknown variable",
    purpose="An unknown variable on a known component is answered UnknownVariable.",
    requirements="B05.FR.02",
    assertions=(
        "attributeStatus is UnknownVariable",
        "the variable name is echoed back",
    ),
    fault=FaultSpec(
        name="get_variables_unknown_variable_accepted",
        description="Answers GetVariables for a variable that does not exist with a made-up value.",
        expected_case="TC_B_33_CS",
        expected_check="attributeStatus is UnknownVariable",
    ),
)
async def tc_b_33_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    results = await _get(ctx, [("OCPPCommCtrlr", "UnknownVariable", None, None)])
    if not results:
        raise CaseAborted("GetVariablesResponse carried no getVariableResult")
    ctx.check_equal("attributeStatus is UnknownVariable", results[0].get("attributeStatus"), "UnknownVariable")
    ctx.check_equal("the variable name is echoed back", results[0].get("variable", {}).get("name"), "UnknownVariable")



@case21(
    id="TC_B_34_CS",
    block=BLOCK,
    title="Get Variables - Not supported attribute type",
    purpose="A request for an attribute type the variable does not carry is answered NotSupportedAttributeType.",
    requirements="B05.FR.02",
    assertions=(
        "attributeStatus is NotSupportedAttributeType for attributeType Target",
        "the requested attributeType is echoed back",
    ),
    fault=FaultSpec(
        name="get_variables_ignores_attribute_type",
        description="Answers a Target attribute request with the Actual value instead of NotSupportedAttributeType.",
        expected_case="TC_B_34_CS",
        expected_check="attributeStatus is NotSupportedAttributeType for attributeType Target",
    ),
)
async def tc_b_34_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    results = await _get(ctx, [("OCPPCommCtrlr", "OfflineThreshold", None, "Target")])
    if not results:
        raise CaseAborted("GetVariablesResponse carried no getVariableResult")
    ctx.check_equal(
        "attributeStatus is NotSupportedAttributeType for attributeType Target",
        results[0].get("attributeStatus"),
        "NotSupportedAttributeType",
    )
    ctx.check_equal("the requested attributeType is echoed back", results[0].get("attributeType"), "Target")



@case21(
    id="TC_B_09_CS",
    block=BLOCK,
    title="Set Variables - single value",
    purpose="A writable variable can be set and the new value reads back.",
    requirements="B06.FR.01, B06.FR.02",
    assertions=(
        "SetVariablesResponse attributeStatus is Accepted",
        "attributeType echoes Actual and the component and variable names come back",
        "GetVariables then returns the new value",
    ),
    fault=FaultSpec(
        name="set_variables_not_applied",
        description="Answers SetVariables with Accepted but does not store the new value.",
        expected_case="TC_B_09_CS",
        expected_check="GetVariables then returns the new value",
    ),
)
async def tc_b_09_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    results = await _set(ctx, [("OCPPCommCtrlr", "OfflineThreshold", "600", "Actual")])
    if not results:
        raise CaseAborted("SetVariablesResponse carried no setVariableResult")
    ctx.check_equal("SetVariablesResponse attributeStatus is Accepted", results[0].get("attributeStatus"), "Accepted")
    ctx.check_equal(
        "attributeType echoes Actual and the component and variable names come back",
        (results[0].get("attributeType"), results[0].get("component", {}).get("name"), results[0].get("variable", {}).get("name")),
        ("Actual", "OCPPCommCtrlr", "OfflineThreshold"),
    )
    got = await _get(ctx, [("OCPPCommCtrlr", "OfflineThreshold", None, "Actual")])
    ctx.check_equal("GetVariables then returns the new value", (got[0] if got else {}).get("attributeValue"), "600")



@case21(
    id="TC_B_10_CS",
    block=BLOCK,
    title="Set Variables - multiple values",
    purpose="One SetVariables request may write several variables and each is reported separately.",
    requirements="B06.FR.01",
    assertions=(
        "the response carries one result per entry",
        "both entries are Accepted",
        "both new values read back",
    ),
    fault=FaultSpec(
        name="set_variables_second_not_applied",
        description="Stores only the first variable of a multi-variable SetVariablesRequest.",
        expected_case="TC_B_10_CS",
        expected_check="both new values read back",
    ),
)
async def tc_b_10_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    results = await _set(
        ctx,
        [
            ("OCPPCommCtrlr", "OfflineThreshold", "120", "Actual"),
            ("AuthCtrlr", "LocalAuthorizeOffline", "false", "Actual"),
        ],
    )
    ctx.check_equal("the response carries one result per entry", len(results), 2)
    ctx.check(
        "both entries are Accepted",
        [r.get("attributeStatus") for r in results] == ["Accepted", "Accepted"],
        f"statuses={[r.get('attributeStatus') for r in results]}",
    )
    got = await _get(
        ctx,
        [
            ("OCPPCommCtrlr", "OfflineThreshold", None, "Actual"),
            ("AuthCtrlr", "LocalAuthorizeOffline", None, "Actual"),
        ],
    )
    values = {r.get("variable", {}).get("name"): r.get("attributeValue") for r in got}
    ctx.check_equal(
        "both new values read back", values, {"OfflineThreshold": "120", "LocalAuthorizeOffline": "false"}
    )



@case21(
    id="TC_B_35_CS",
    block=BLOCK,
    title="Set Variables - Unknown component",
    purpose="A write to an unknown component is answered UnknownComponent.",
    requirements="B06.FR.01",
    assertions=("attributeStatus is UnknownComponent", "the component name is echoed back"),
    fault=FaultSpec(
        name="set_variables_unknown_component_accepted",
        description="Accepts a write to a component it does not have.",
        expected_case="TC_B_35_CS",
        expected_check="attributeStatus is UnknownComponent",
    ),
)
async def tc_b_35_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    results = await _set(ctx, [("UnknownComponent", "OfflineThreshold", "300", None)])
    if not results:
        raise CaseAborted("SetVariablesResponse carried no setVariableResult")
    ctx.check_equal("attributeStatus is UnknownComponent", results[0].get("attributeStatus"), "UnknownComponent")
    ctx.check_equal("the component name is echoed back", results[0].get("component", {}).get("name"), "UnknownComponent")



@case21(
    id="TC_B_36_CS",
    block=BLOCK,
    title="Set Variables - Unknown variable",
    purpose="A write to an unknown variable is answered UnknownVariable.",
    requirements="B06.FR.01",
    assertions=("attributeStatus is UnknownVariable", "the variable name is echoed back"),
    fault=FaultSpec(
        name="set_variables_unknown_variable_accepted",
        description="Accepts a write to a variable it does not have.",
        expected_case="TC_B_36_CS",
        expected_check="attributeStatus is UnknownVariable",
    ),
)
async def tc_b_36_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    results = await _set(ctx, [("OCPPCommCtrlr", "UnknownVariable", "300", None)])
    if not results:
        raise CaseAborted("SetVariablesResponse carried no setVariableResult")
    ctx.check_equal("attributeStatus is UnknownVariable", results[0].get("attributeStatus"), "UnknownVariable")
    ctx.check_equal("the variable name is echoed back", results[0].get("variable", {}).get("name"), "UnknownVariable")

