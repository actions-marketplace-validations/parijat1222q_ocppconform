"""OCPP 2.0.1 Edition 4 block N - variable monitoring, the report side.

A monitor is a rule the CSMS puts on one device-model variable: tell me when it
goes above this, changes by that, or every so often. Block N has three parts and
this module has the first two: what the station reports about the monitors it
holds (GetMonitoringReport and the NotifyMonitoringReport that follows it), and
the two settings that decide which monitors are in play at all - the monitoring
base and the monitoring level.

The monitors themselves, and the events they raise, are the rest of the block.
"""

from __future__ import annotations

from ..case import CaseContext, case
from ..device_model import Component
from ..faults import FaultSpec
from ..monitoring import CUSTOM, HARD_WIRED, PRECONFIGURED
from . import _common as common

BLOCK = "N"
DOC = "OCPP 2.0.1 Part 6, Edition 4 (2025-12-03)"

AVAILABILITY = "AvailabilityState"


def _n(case_id, title, purpose, requirements, assertions, fault, *, preconditions="", notes=""):
    return case(
        id=case_id,
        block=BLOCK,
        title=title,
        part6=f"{DOC}, {case_id}",
        purpose=purpose,
        requirements=requirements,
        preconditions=preconditions,
        assertions=assertions,
        fault=fault,
        notes=notes,
    )


def _monitor(ctx: CaseContext, component: Component, variable: str, type: str, value: float, severity: int = 5, config: str = CUSTOM):
    """Memory State: a monitor is present on a component and variable."""
    return ctx.cp.monitors.add(component, variable, type, value, severity=severity, config=config)


def _clear_monitors(ctx: CaseContext, component: Component, variable: str) -> None:
    for monitor in ctx.cp.monitors.for_variable(component, variable):
        ctx.cp.monitors.remove(monitor.id)


async def _report(ctx: CaseContext, request_id: int, *, criteria=None, component_variables=None) -> dict:
    payload: dict = {"requestId": request_id}
    if criteria is not None:
        payload["monitoringCriteria"] = criteria
    if component_variables is not None:
        payload["componentVariable"] = component_variables
    response = await ctx.send("GetMonitoringReport", payload)
    await ctx.settle(0.3)
    return response


def _reports(ctx: CaseContext, request_id: int, since: int = 0) -> list[dict]:
    """The NotifyMonitoringReportRequest payloads for one request, in the order sent."""
    return [
        frame.payload or {}
        for frame in ctx.cp_calls("NotifyMonitoringReport")[since:]
        if (frame.payload or {}).get("requestId") == request_id
    ]


def _types(reports: list[dict]) -> list[str]:
    return [
        (monitor.get("variableMonitoring") or [{}])[0].get("type")
        for report in reports
        for monitor in report.get("monitor") or []
    ]


def _components(reports: list[dict]) -> list[str]:
    return [
        (monitor.get("component") or {}).get("name")
        for report in reports
        for monitor in report.get("monitor") or []
    ]


@_n(
    "TC_N_01_CS",
    "Get Monitoring Report - with monitoringCriteria",
    "A report filtered by monitoring criteria carries only the monitor types the criteria name, and the "
    "pages are numbered from zero.",
    "N02.FR.01, N02.FR.03, N02.FR.04, N02.FR.05, N02.FR.06, N02.FR.09, N02.FR.12, N02.FR.13, N02.FR.14",
    (
        "the report request is accepted",
        "only monitors of the threshold types are reported for ThresholdMonitoring",
        "only monitors of the delta and threshold types are reported for both criteria",
        "only monitors of the delta and periodic types are reported for the last request",
        "the pages are numbered from zero and the last one has tbc false",
    ),
    FaultSpec(
        name="monitoring_report_ignores_criteria",
        description="Reports every monitor whatever the monitoringCriteria asked for.",
        expected_case="TC_N_01_CS",
        expected_check="N01: only monitors of the threshold types are reported for ThresholdMonitoring",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_01_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    power = Component("EVSE", ctx.cp.cfg.evse_id)
    _monitor(ctx, power, "Power", "UpperThreshold", 20000, severity=4)
    _monitor(ctx, power, "Power", "LowerThreshold", 100, severity=4)
    _monitor(ctx, Component("ChargingStation"), "AvailabilityState", "Delta", 1, severity=5)
    _monitor(ctx, power, "Power", "PeriodicClockAligned", 900, severity=6)
    seen = len(ctx.cp_calls("NotifyMonitoringReport"))

    first = await _report(ctx, 101, criteria=["ThresholdMonitoring"])
    ctx.check_equal("N01: the report request is accepted", first.get("status"), "Accepted")
    reports = _reports(ctx, 101, seen)
    ctx.check(
        "N01: only monitors of the threshold types are reported for ThresholdMonitoring",
        bool(reports) and set(_types(reports)) <= {"UpperThreshold", "LowerThreshold"},
        f"types={_types(reports)}",
    )
    seq_nos = [report.get("seqNo") for report in reports]
    ctx.check(
        "N01: the pages are numbered from zero and the last one has tbc false",
        seq_nos == list(range(len(reports))) and reports[-1].get("tbc") in (None, False),
        f"seqNos={seq_nos} tbc={[report.get('tbc') for report in reports]}",
    )

    seen = len(ctx.cp_calls("NotifyMonitoringReport"))
    second = await _report(ctx, 102, criteria=["ThresholdMonitoring", "DeltaMonitoring"])
    ctx.check_equal("N01: the report request is accepted", second.get("status"), "Accepted")
    types = _types(_reports(ctx, 102, seen))
    ctx.check(
        "N01: only monitors of the delta and threshold types are reported for both criteria",
        bool(types) and set(types) <= {"UpperThreshold", "LowerThreshold", "Delta"},
        f"types={types}",
    )

    seen = len(ctx.cp_calls("NotifyMonitoringReport"))
    third = await _report(ctx, 103, criteria=["DeltaMonitoring", "PeriodicMonitoring"])
    ctx.check_equal("N01: the report request is accepted", third.get("status"), "Accepted")
    types = _types(_reports(ctx, 103, seen))
    ctx.check(
        "N01: only monitors of the delta and periodic types are reported for the last request",
        bool(types) and set(types) <= {"Delta", "Periodic", "PeriodicClockAligned"},
        f"types={types}",
    )


@_n(
    "TC_N_02_CS",
    "Get Monitoring Report - with component/variable",
    "A report that names components and variables carries the monitors of exactly those, including every "
    "monitor of a named EVSE.",
    "N02.FR.01, N02.FR.03, N02.FR.04, N02.FR.05, N02.FR.08, N02.FR.09",
    (
        "the report request is accepted",
        "a Delta monitor for AvailabilityState is reported for the ChargingStation",
        "a Delta monitor for AvailabilityState is reported for the EVSE",
        "nothing outside the named components is reported",
    ),
    FaultSpec(
        name="monitoring_report_ignores_component_filter",
        description="Reports monitors outside the components and variables the request named.",
        expected_case="TC_N_02_CS",
        expected_check="N02: nothing outside the named components is reported",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_02_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    evse_id = ctx.cp.cfg.evse_id
    _monitor(ctx, Component("EVSE", evse_id), "Power", "UpperThreshold", 21000, severity=3)
    # A monitor outside the selection: ChargingStation.Power is not the variable the
    # request names, so a station that ignores the filter reports it and is caught.
    _monitor(ctx, Component("ChargingStation"), "Power", "Periodic", 60, severity=6)
    seen = len(ctx.cp_calls("NotifyMonitoringReport"))
    response = await _report(
        ctx,
        201,
        component_variables=[
            {"component": {"name": "ChargingStation"}, "variable": {"name": AVAILABILITY}},
            {"component": {"name": "EVSE", "evse": {"id": evse_id}}},
        ],
    )
    ctx.check_equal("N02: the report request is accepted", response.get("status"), "Accepted")
    reports = _reports(ctx, 201, seen)
    monitors = [monitor for report in reports for monitor in report.get("monitor") or []]
    delta = [
        monitor
        for monitor in monitors
        if monitor.get("variable", {}).get("name") == AVAILABILITY
        and (monitor.get("variableMonitoring") or [{}])[0].get("type") == "Delta"
    ]
    names = {(monitor.get("component") or {}).get("name") for monitor in delta}
    ctx.check("N02: a Delta monitor for AvailabilityState is reported for the ChargingStation", "ChargingStation" in names, f"names={names}")
    ctx.check("N02: a Delta monitor for AvailabilityState is reported for the EVSE", "EVSE" in names, f"names={names}")
    outside = [
        monitor
        for monitor in monitors
        if not (
            ((monitor.get("component") or {}).get("name") == "ChargingStation"
             and (monitor.get("variable") or {}).get("name") == AVAILABILITY)
            or ((monitor.get("component") or {}).get("name") == "EVSE"
                and ((monitor.get("component") or {}).get("evse") or {}).get("id") == evse_id)
        )
    ]
    ctx.check(
        "N02: nothing outside the named components is reported",
        not outside,
        f"outside={[(m.get('component'), m.get('variable')) for m in outside]}",
    )


@_n(
    "TC_N_03_CS",
    "Get Monitoring Report - with component criteria and component/variable",
    "Component criteria and a component list together select the monitors that satisfy both, and a "
    "selection that matches nothing is answered EmptyResultSet with no report.",
    "N02.FR.01, N02.FR.03, N02.FR.04, N02.FR.05, N02.FR.09, N02.FR.10, N02.FR.13",
    (
        "a selection that matches no monitor is answered EmptyResultSet",
        "no report is sent for that selection",
        "the selection that matches is accepted",
        "the reported monitors are Delta monitors of the named components",
    ),
    FaultSpec(
        name="empty_monitoring_report_reported",
        description="Answers a selection that matches nothing with Accepted and an empty report.",
        expected_case="TC_N_03_CS",
        expected_check="N03: a selection that matches no monitor is answered EmptyResultSet",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_03_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    evse_id = ctx.cp.cfg.evse_id
    _monitor(ctx, Component("ChargingStation"), "Power", "Periodic", 60, severity=6)
    selection = [
        {"component": {"name": "ChargingStation"}, "variable": {"name": AVAILABILITY}},
        {"component": {"name": "EVSE", "evse": {"id": evse_id}}, "variable": {"name": AVAILABILITY}},
    ]
    seen = len(ctx.cp_calls("NotifyMonitoringReport"))
    first = await _report(ctx, 301, criteria=["ThresholdMonitoring"], component_variables=selection)
    ctx.check_equal("N03: a selection that matches no monitor is answered EmptyResultSet", first.get("status"), "EmptyResultSet")
    ctx.check("N03: no report is sent for that selection", not _reports(ctx, 301, seen), f"reports={_reports(ctx, 301, seen)}")

    seen = len(ctx.cp_calls("NotifyMonitoringReport"))
    second = await _report(ctx, 302, criteria=["DeltaMonitoring"], component_variables=selection)
    ctx.check_equal("N03: the selection that matches is accepted", second.get("status"), "Accepted")
    monitors = [monitor for report in _reports(ctx, 302, seen) for monitor in report.get("monitor") or []]
    ctx.check(
        "N03: the reported monitors are Delta monitors of the named components",
        bool(monitors)
        and all((m.get("variableMonitoring") or [{}])[0].get("type") == "Delta" for m in monitors)
        and {m.get("component", {}).get("name") for m in monitors} <= {"ChargingStation", "EVSE"},
        f"monitors={[(m.get('component', {}).get('name'), (m.get('variableMonitoring') or [{}])[0].get('type')) for m in monitors]}",
    )


@_n(
    "TC_N_47_CS",
    "Get Monitoring report - Report all",
    "A report request with no criteria and no component list carries every monitor the station holds.",
    "N02.FR.01, N02.FR.11",
    (
        "the report request is accepted",
        "the report carries the Delta monitor for AvailabilityState of the ChargingStation",
        "the report carries the Delta monitor for AvailabilityState of the EVSE",
        "the report answers with the requestId it was asked with",
    ),
    FaultSpec(
        name="report_all_drops_monitors",
        description="Leaves a monitor out of a report that asked for all of them.",
        expected_case="TC_N_47_CS",
        expected_check="N47: the report carries the Delta monitor for AvailabilityState of the EVSE",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_47_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    seen = len(ctx.cp_calls("NotifyMonitoringReport"))
    response = await _report(ctx, 471)
    ctx.check_equal("N47: the report request is accepted", response.get("status"), "Accepted")
    reports = _reports(ctx, 471, seen)
    monitors = [monitor for report in reports for monitor in report.get("monitor") or []]
    by_component = {}
    for monitor in monitors:
        if monitor.get("variable", {}).get("name") == AVAILABILITY:
            by_component[(monitor.get("component") or {}).get("name")] = (monitor.get("variableMonitoring") or [{}])[0].get("type")
    ctx.check(
        "N47: the report carries the Delta monitor for AvailabilityState of the ChargingStation",
        by_component.get("ChargingStation") == "Delta",
        f"reported={by_component}",
    )
    ctx.check(
        "N47: the report carries the Delta monitor for AvailabilityState of the EVSE",
        by_component.get("EVSE") == "Delta",
        f"reported={by_component}",
    )
    ctx.check(
        "N47: the report answers with the requestId it was asked with",
        bool(reports) and all(report.get("requestId") == 471 for report in reports),
        f"requestIds={[report.get('requestId') for report in reports]}",
    )


@_n(
    "TC_N_05_CS",
    "Set Monitoring Base - success",
    "All three monitoring bases are accepted.",
    "N03.FR.01, N03.FR.03, N03.FR.04, N03.FR.05",
    (
        "monitoringBase All is accepted",
        "monitoringBase FactoryDefault is accepted",
        "monitoringBase HardWiredOnly is accepted",
    ),
    FaultSpec(
        name="monitoring_base_all_rejected",
        description="Refuses the monitoring base All.",
        expected_case="TC_N_05_CS",
        expected_check="N05: monitoringBase All is accepted",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_05_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    all_response = await ctx.send("SetMonitoringBase", {"monitoringBase": "All"})
    ctx.check_equal("N05: monitoringBase All is accepted", all_response.get("status"), "Accepted")
    factory = await ctx.send("SetMonitoringBase", {"monitoringBase": "FactoryDefault"})
    ctx.check_equal("N05: monitoringBase FactoryDefault is accepted", factory.get("status"), "Accepted")
    hard = await ctx.send("SetMonitoringBase", {"monitoringBase": "HardWiredOnly"})
    ctx.check_equal("N05: monitoringBase HardWiredOnly is accepted", hard.get("status"), "Accepted")


@_n(
    "TC_N_06_CS",
    "Set Monitoring Base - test removal custom monitors",
    "Selecting HardWiredOnly removes the monitors that are not hard-wired, so a report that carried one "
    "before carries nothing after.",
    "N03.FR.01, N03.FR.05",
    (
        "the monitor is reported before the base changes",
        "SetMonitoringBaseResponse.status is Accepted",
        "the monitor is gone after the base changed to HardWiredOnly",
    ),
    FaultSpec(
        name="monitoring_base_keeps_custom",
        description="Keeps the custom and preconfigured monitors when the base is set to HardWiredOnly.",
        expected_case="TC_N_06_CS",
        expected_check="N06: the monitor is gone after the base changed to HardWiredOnly",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_06_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    station = Component("ChargingStation")
    _clear_monitors(ctx, station, AVAILABILITY)
    _monitor(ctx, station, AVAILABILITY, "Delta", 1, severity=5, config=CUSTOM)
    seen = len(ctx.cp_calls("NotifyMonitoringReport"))
    before = await _report(ctx, 601, component_variables=[{"component": {"name": "ChargingStation"}, "variable": {"name": AVAILABILITY}}])
    ctx.check_equal("N06: the monitor is reported before the base changes", before.get("status"), "Accepted")
    response = await ctx.send("SetMonitoringBase", {"monitoringBase": "HardWiredOnly"})
    ctx.check_equal("N06: SetMonitoringBaseResponse.status is Accepted", response.get("status"), "Accepted")
    after = await _report(ctx, 602, component_variables=[{"component": {"name": "ChargingStation"}, "variable": {"name": AVAILABILITY}}])
    ctx.check_equal("N06: the monitor is gone after the base changed to HardWiredOnly", after.get("status"), "EmptyResultSet")


@_n(
    "TC_N_16_CS",
    "Set Monitoring Level - Success",
    "A monitoring level below a monitor's severity hides that monitor's event.",
    "N05.FR.01, N05.FR.03",
    (
        "the monitor is active on the EVSE availability with severity 8",
        "SetMonitoringLevelResponse.status is Accepted",
        "no NotifyEvent reports the EVSE availability while the level is below its severity",
    ),
    FaultSpec(
        name="monitoring_level_ignored",
        description="Reports an event whose severity is above the monitoring level.",
        expected_case="TC_N_16_CS",
        expected_check="N16: no NotifyEvent reports the EVSE availability while the level is below its severity",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_16_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    # The station reports availability on the Connector component, so that is where the
    # monitor has to be for its events to be the ones the level filters.
    connector = Component("Connector", ctx.cp.cfg.evse_id, ctx.cp.cfg.connector_id)
    _clear_monitors(ctx, connector, AVAILABILITY)
    monitor = _monitor(ctx, connector, AVAILABILITY, "Delta", 1, severity=8)
    ctx.check(
        "N16: the monitor is active on the EVSE availability with severity 8",
        monitor.severity == 8 and monitor in ctx.cp.monitors.for_variable(connector, AVAILABILITY),
        f"monitors={[(m.id, m.severity) for m in ctx.cp.monitors.for_variable(connector, AVAILABILITY)]}",
    )
    response = await ctx.send("SetMonitoringLevel", {"severity": 7})
    ctx.check_equal("N16: SetMonitoringLevelResponse.status is Accepted", response.get("status"), "Accepted")
    seen = len(ctx.cp_calls("NotifyEvent"))
    await ctx.cp.enter_parking_bay()
    await ctx.cp.plug_in()
    await ctx.settle(0.4)
    evse_events = [
        event
        for frame in ctx.cp_calls("NotifyEvent")[seen:]
        for event in (frame.payload or {}).get("eventData") or []
        if (event.get("component") or {}).get("name") == "Connector"
        and (event.get("variable") or {}).get("name") == AVAILABILITY
    ]
    ctx.check(
        "N16: no NotifyEvent reports the EVSE availability while the level is below its severity",
        not evse_events,
        f"events={[(e.get('actualValue'), e.get('severity')) for e in evse_events]}",
    )


@_n(
    "TC_N_17_CS",
    "Set Monitoring Level - Out of range",
    "A severity above 9 is refused with ValueTooHigh and a negative one with ValueTooLow.",
    "N05.FR.02",
    (
        "severity 10 is rejected as too high",
        "severity -1 is rejected as too low",
    ),
    FaultSpec(
        name="monitoring_level_out_of_range_accepted",
        description="Accepts a monitoring level outside the range the message allows.",
        expected_case="TC_N_17_CS",
        expected_check="N17: severity 10 is rejected as too high",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_17_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    high = await ctx.send("SetMonitoringLevel", {"severity": 10})
    ctx.check_equal("N17: severity 10 is rejected as too high", high.get("status"), "Rejected")
    ctx.check(
        "N17: the refusal of severity 10 carries an out-of-range reason",
        (high.get("statusInfo") or {}).get("reasonCode") in (None, "ValueOutOfRange", "ValueTooHigh"),
        f"statusInfo={high.get('statusInfo')}",
    )
    low = await ctx.send("SetMonitoringLevel", {"severity": -1})
    ctx.check_equal("N17: severity -1 is rejected as too low", low.get("status"), "Rejected")
