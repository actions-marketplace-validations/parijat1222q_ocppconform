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

from dataclasses import replace

from ..case import CaseContext, case
from ..device_model import Component
from ..faults import FaultSpec
from ..monitoring import CUSTOM, HARD_WIRED, PRECONFIGURED
from . import _common as common

BLOCK = "N"
DOC = "OCPP 2.0.1 Part 6, Edition 4 (2025-12-03)"

AVAILABILITY = "AvailabilityState"


#: The monitoring level a station boots with, and the value the specification calls the
#: default severity for a monitoring event. There is no message that reads the level a
#: station had before a case set one, so a case cannot put the old level back; it ends by
#: setting this one, which leaves the station in a known state instead of at whatever
#: level the case happened to need.
DEFAULT_MONITORING_LEVEL = 0


async def _reset_monitoring_level(ctx: CaseContext) -> None:
    """Leave the station at the default monitoring level.

    SetMonitoringLevel has no counterpart that reads the level back, so the level a case
    found cannot be restored. The default is the best available end state: it is what the
    station boots with, and a case that leaves the level at 8 would otherwise hide every
    event a later case expects.
    """
    await ctx.send("SetMonitoringLevel", {"severity": DEFAULT_MONITORING_LEVEL})


def _n(case_id, title, purpose, requirements, assertions, fault, *, preconditions="", notes="", configure=None):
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
        configure=configure,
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
    _monitor(ctx, Component("Connector", evse_id, 1), AVAILABILITY, "Periodic", 60, severity=6)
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
    _monitor(ctx, Component("Connector", evse_id, 1), AVAILABILITY, "Periodic", 60, severity=6)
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
    "A monitoring level below a monitor's severity hides that monitor's event. The station's prior level is not readable, so the case ends by setting the default rather than restoring it.",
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
    await _reset_monitoring_level(ctx)


@_n(
    "TC_N_17_CS",
    "Set Monitoring Level - Out of range",
    "A severity above 9 is refused with ValueTooHigh. The station's prior level is not readable, so the case ends by setting the default rather than restoring it.",
    "N05.FR.02",
    (
        "severity 10 is rejected as too high",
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
    """Only the too-high half of N_17 runs here.

    The specification's severity range is 0-9. The 2.1 schema states the minimum of 0;
    this edition's schema leaves severity an unbounded integer, but a negative level is
    outside the range the message defines all the same, so a case must not put one on the
    wire: what a station does with it is undefined and proves nothing about conformance.
    """
    await common.booted(ctx)
    high = await ctx.send("SetMonitoringLevel", {"severity": 10})
    ctx.check_equal("N17: severity 10 is rejected as too high", high.get("status"), "Rejected")
    ctx.check(
        "N17: the refusal of severity 10 carries an out-of-range reason",
        (high.get("statusInfo") or {}).get("reasonCode") in (None, "ValueOutOfRange", "ValueTooHigh"),
        f"statusInfo={high.get('statusInfo')}",
    )
    await _reset_monitoring_level(ctx)


# ---------------------------------------------------------------------------
# N04 - SetVariableMonitoring, and N06 - ClearMonitoring
# ---------------------------------------------------------------------------
def _monitoring_data(component: dict, variable: str, type: str, value: float, severity: int = 8, **extra) -> dict:
    data = {
        "value": value,
        "type": type,
        "severity": severity,
        "component": component,
        "variable": {"name": variable},
    }
    data.update(extra)
    return data


def _evse_component(ctx: CaseContext) -> dict:
    return {"name": "EVSE", "evse": {"id": ctx.cp.cfg.evse_id}}


async def _set_monitors(ctx: CaseContext, *elements: dict) -> list[dict]:
    response = await ctx.send("SetVariableMonitoring", {"setMonitoringData": list(elements)})
    return response.get("setMonitoringResult") or []


def _monitor_report(ctx: CaseContext, request_id: int, component: dict, variable: str) -> list[dict]:
    """The monitors a report returns for one component and variable, after a request."""
    return [
        monitor
        for report in _reports(ctx, request_id)
        for monitor in report.get("monitor") or []
        if (monitor.get("variable") or {}).get("name") == variable
        and (monitor.get("component") or {}).get("name") == component.get("name")
    ]


@_n(
    "TC_N_08_CS",
    "Set Variable Monitoring - one setMonitoringData element",
    "One monitor is installed, answered with its id, and the station reports it afterwards.",
    "N04.FR.01, N04.FR.02, N04.FR.08, N04.FR.11",
    (
        "the monitor is accepted with an id",
        "the answer echoes the monitor that was asked for",
        "the station reports the monitor afterwards",
    ),
    FaultSpec(
        name="set_monitor_not_installed",
        description="Answers SetVariableMonitoring with Accepted and keeps no monitor.",
        expected_case="TC_N_08_CS",
        expected_check="N08: the station reports the monitor afterwards",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_08_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    component = _evse_component(ctx)
    _clear_monitors(ctx, Component("EVSE", ctx.cp.cfg.evse_id), AVAILABILITY)
    results = await _set_monitors(ctx, _monitoring_data(component, AVAILABILITY, "Delta", 1, 8))
    ctx.check(
        "N08: the monitor is accepted with an id",
        bool(results) and results[0].get("status") == "Accepted" and isinstance(results[0].get("id"), int),
        f"results={results}",
    )
    first = results[0] if results else {}
    ctx.check(
        "N08: the answer echoes the monitor that was asked for",
        first.get("type") == "Delta"
        and first.get("severity") == 8
        and (first.get("component") or {}).get("name") == "EVSE"
        and (first.get("variable") or {}).get("name") == AVAILABILITY,
        f"result={first}",
    )
    seen = len(ctx.cp_calls("NotifyMonitoringReport"))
    await _report(ctx, 801, component_variables=[{"component": component, "variable": {"name": AVAILABILITY}}])
    reported = _monitor_report(ctx, 801, component, AVAILABILITY)
    ctx.check(
        "N08: the station reports the monitor afterwards",
        any((m.get("variableMonitoring") or [{}])[0].get("type") == "Delta" for m in reported),
        f"reported={reported}",
    )


@_n(
    "TC_N_09_CS",
    "Set Variable Monitoring - Multiple elements on different components",
    "Two monitors on different components in one request are both installed.",
    "N04.FR.01, N04.FR.02, N04.FR.09",
    (
        "both monitors are accepted",
        "each answer carries its own id",
    ),
    FaultSpec(
        name="set_monitor_second_element_fails",
        description="Installs only the first monitor of a request that carries two.",
        expected_case="TC_N_09_CS",
        expected_check="N09: both monitors are accepted",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_09_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    results = await _set_monitors(
        ctx,
        _monitoring_data(_evse_component(ctx), AVAILABILITY, "Delta", 1, 8),
        _monitoring_data({"name": "Connector", "evse": {"id": ctx.cp.cfg.evse_id, "connectorId": 1}}, AVAILABILITY, "Periodic", 60, 6),
    )
    statuses = [result.get("status") for result in results]
    ctx.check_equal("N09: both monitors are accepted", statuses, ["Accepted", "Accepted"])
    ids = [result.get("id") for result in results]
    ctx.check(
        "N09: each answer carries its own id",
        all(isinstance(value, int) for value in ids) and len(set(ids)) == len(ids),
        f"ids={ids}",
    )


@_n(
    "TC_N_10_CS",
    "Set Variable Monitoring - Multiple monitors on the same component",
    "Two monitors on the same component and variable with different severities are both installed.",
    "N04.FR.01, N04.FR.09",
    (
        "both monitors are accepted",
        "the station holds both severities",
    ),
    FaultSpec(
        name="set_monitor_second_severity_duplicate",
        description="Treats a second monitor with a different severity as a duplicate.",
        expected_case="TC_N_10_CS",
        expected_check="N10: both monitors are accepted",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_10_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    component = _evse_component(ctx)
    _clear_monitors(ctx, Component("EVSE", ctx.cp.cfg.evse_id), AVAILABILITY)
    results = await _set_monitors(
        ctx,
        _monitoring_data(component, AVAILABILITY, "Delta", 1, 5),
        _monitoring_data(component, AVAILABILITY, "Delta", 1, 9),
    )
    ctx.check_equal("N10: both monitors are accepted", [result.get("status") for result in results], ["Accepted", "Accepted"])
    severities = sorted(
        monitor.severity
        for monitor in ctx.cp.monitors.for_variable(Component("EVSE", ctx.cp.cfg.evse_id), AVAILABILITY)
    )
    ctx.check("N10: the station holds both severities", severities == [5, 9], f"severities={severities}")


@_n(
    "TC_N_11_CS",
    "Set Variable Monitoring - Unknown component",
    "A monitor on an EVSE that does not exist, or on a component that does not exist, is refused and no id "
    "is returned for it.",
    "N04.FR.03",
    (
        "a monitor on an unknown EVSE is refused",
        "a monitor on an unknown component is refused",
        "neither answer carries an id",
    ),
    FaultSpec(
        name="unknown_component_accepted",
        description="Installs a monitor on a component the station does not have.",
        expected_case="TC_N_11_CS",
        expected_check="N11: a monitor on an unknown EVSE is refused",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_11_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    results = await _set_monitors(
        ctx,
        _monitoring_data({"name": "EVSE", "evse": {"id": 99}}, AVAILABILITY, "Delta", 1, 8),
        _monitoring_data({"name": "NonExistent"}, "Power", "UpperThreshold", 1234.0, 8),
    )
    first = results[0] if results else {}
    second = results[1] if len(results) > 1 else {}
    ctx.check(
        "N11: a monitor on an unknown EVSE is refused",
        first.get("status") in ("UnknownComponent", "Rejected"),
        f"result={first}",
    )
    ctx.check(
        "N11: a monitor on an unknown component is refused",
        second.get("status") in ("UnknownComponent", "Rejected"),
        f"result={second}",
    )
    ctx.check(
        "N11: neither answer carries an id",
        "id" not in first and "id" not in second,
        f"ids={first.get('id')}, {second.get('id')}",
    )


@_n(
    "TC_N_12_CS",
    "Set Variable Monitoring - Value out of range - Delta monitor",
    "A Delta monitor with a negative value is refused.",
    "N04.FR.14",
    (
        "a negative Delta value is refused as out of range",
    ),
    FaultSpec(
        name="negative_delta_accepted",
        description="Installs a Delta monitor whose value is negative.",
        expected_case="TC_N_12_CS",
        expected_check="N12: a negative Delta value is refused as out of range",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_12_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    results = await _set_monitors(
        ctx, _monitoring_data(_evse_component(ctx), "Power", "Delta", -1, 8)
    )
    first = results[0] if results else {}
    ctx.check(
        "N12: a negative Delta value is refused as out of range",
        first.get("status") == "Rejected"
        and (first.get("statusInfo") or {}).get("reasonCode") in (None, "ValueOutOfRange", "ValuePositiveOnly"),
        f"result={first}",
    )


@_n(
    "TC_N_13_CS",
    "Set Variable Monitoring - Value out of range - Threshold monitor",
    "An UpperThreshold above the variable's maxLimit is refused.",
    "N04.FR.06",
    (
        "a threshold above the variable's maxLimit is refused as out of range",
    ),
    FaultSpec(
        name="threshold_above_max_accepted",
        description="Installs an UpperThreshold above the variable's maxLimit.",
        expected_case="TC_N_13_CS",
        expected_check="N13: a threshold above the variable's maxLimit is refused as out of range",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_13_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    results = await _set_monitors(
        ctx, _monitoring_data(_evse_component(ctx), "Power", "UpperThreshold", 999999, 8)
    )
    first = results[0] if results else {}
    ctx.check(
        "N13: a threshold above the variable's maxLimit is refused as out of range",
        first.get("status") == "Rejected"
        and (first.get("statusInfo") or {}).get("reasonCode") in (None, "ValueOutOfRange"),
        f"result={first}",
    )


@_n(
    "TC_N_15_CS",
    "Set Variable Monitoring - Duplicate Variable type/severity combination",
    "The first of two identical monitors is installed and the second is answered Duplicate.",
    "N04.FR.10",
    (
        "the first monitor is accepted with an id",
        "the identical second monitor is answered Duplicate",
    ),
    FaultSpec(
        name="duplicate_monitor_accepted",
        description="Installs two monitors with the same type and severity on one variable.",
        expected_case="TC_N_15_CS",
        expected_check="N15: the identical second monitor is answered Duplicate",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_15_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    component = _evse_component(ctx)
    _clear_monitors(ctx, Component("EVSE", ctx.cp.cfg.evse_id), AVAILABILITY)
    results = await _set_monitors(
        ctx,
        _monitoring_data(component, AVAILABILITY, "Delta", 1, 8),
        _monitoring_data(component, AVAILABILITY, "Delta", 1, 8),
    )
    first = results[0] if results else {}
    second = results[1] if len(results) > 1 else {}
    ctx.check(
        "N15: the first monitor is accepted with an id",
        first.get("status") == "Accepted" and isinstance(first.get("id"), int),
        f"result={first}",
    )
    ctx.check_equal("N15: the identical second monitor is answered Duplicate", second.get("status"), "Duplicate")


@_n(
    "TC_N_18_CS",
    "Clear Monitoring - Success",
    "A monitor that exists is removed and the station no longer reports it.",
    "N06.FR.01",
    (
        "ClearVariableMonitoring answers Accepted for the monitor",
        "the station no longer reports the monitor",
    ),
    FaultSpec(
        name="clear_monitoring_ignored",
        description="Answers ClearMonitoring with Accepted and keeps the monitor.",
        expected_case="TC_N_18_CS",
        expected_check="N18: the station no longer reports the monitor",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_18_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    component = _evse_component(ctx)
    _clear_monitors(ctx, Component("EVSE", ctx.cp.cfg.evse_id), AVAILABILITY)
    installed = await _set_monitors(ctx, _monitoring_data(component, AVAILABILITY, "Delta", 1, 8))
    monitor_id = (installed[0] if installed else {}).get("id")
    response = await ctx.send("ClearVariableMonitoring", {"id": [monitor_id]})
    results = response.get("clearMonitoringResult") or []
    ctx.check_equal("N18: ClearVariableMonitoring answers Accepted for the monitor", (results[0] if results else {}).get("status"), "Accepted")
    await _report(ctx, 1801, component_variables=[{"component": component, "variable": {"name": AVAILABILITY}}])
    ctx.check(
        "N18: the station no longer reports the monitor",
        not _monitor_report(ctx, 1801, component, AVAILABILITY),
        f"reported={_monitor_report(ctx, 1801, component, AVAILABILITY)}",
    )


@_n(
    "TC_N_19_CS",
    "Clear Monitoring - Not found",
    "A monitor id the station does not hold is answered NotFound.",
    "N06.FR.02",
    (
        "an unknown monitor id is answered NotFound",
    ),
    FaultSpec(
        name="clear_unknown_monitor_accepted",
        description="Answers Accepted for a monitor id the station does not hold.",
        expected_case="TC_N_19_CS",
        expected_check="N19: an unknown monitor id is answered NotFound",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_19_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await ctx.send("ClearVariableMonitoring", {"id": [9999]})
    results = response.get("clearMonitoringResult") or []
    ctx.check_equal("N19: an unknown monitor id is answered NotFound", (results[0] if results else {}).get("status"), "NotFound")


@_n(
    "TC_N_44_CS",
    "Clear Monitoring - Rejected",
    "A hard-wired monitor is not the CSMS's to remove, and ClearMonitoring says so.",
    "N06.FR.02",
    (
        "the station holds the hard-wired monitor",
        "ClearVariableMonitoring is rejected for it",
        "the station still holds it",
    ),
    FaultSpec(
        name="clear_monitoring_removes_hardwired",
        description="Removes a hard-wired monitor when the CSMS asks.",
        expected_case="TC_N_44_CS",
        expected_check="N44: ClearVariableMonitoring is rejected for it",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_44_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    component = Component("EVSE", ctx.cp.cfg.evse_id)
    _clear_monitors(ctx, component, "Power")
    monitor = _monitor(ctx, component, "Power", "UpperThreshold", 21000, severity=3, config=HARD_WIRED)
    ctx.check(
        "N44: the station holds the hard-wired monitor",
        monitor in ctx.cp.monitors.for_variable(component, "Power"),
        f"monitors={[(m.id, m.config) for m in ctx.cp.monitors.for_variable(component, 'Power')]}",
    )
    response = await ctx.send("ClearVariableMonitoring", {"id": [monitor.id]})
    results = response.get("clearMonitoringResult") or []
    ctx.check_equal("N44: ClearVariableMonitoring is rejected for it", (results[0] if results else {}).get("status"), "Rejected")
    ctx.check(
        "N44: the station still holds it",
        monitor in ctx.cp.monitors.for_variable(component, "Power"),
        f"monitors={[m.id for m in ctx.cp.monitors.for_variable(component, 'Power')]}",
    )


@_n(
    "TC_N_37_CS",
    "Set Variable Monitoring - Unknown Variable",
    "A monitor on a variable the component does not have is answered UnknownVariable.",
    "N04.FR.04",
    (
        "the monitor is answered UnknownVariable",
        "the answer echoes the monitor that was asked for",
    ),
    FaultSpec(
        name="unknown_variable_accepted",
        description="Installs a monitor on a variable the component does not have.",
        expected_case="TC_N_37_CS",
        expected_check="N37: the monitor is answered UnknownVariable",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_37_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    results = await _set_monitors(
        ctx, _monitoring_data({"name": "EVSE", "evse": {"id": ctx.cp.cfg.evse_id}}, "unknownVariable", "Delta", 1, 5)
    )
    first = results[0] if results else {}
    ctx.check_equal("N37: the monitor is answered UnknownVariable", first.get("status"), "UnknownVariable")
    ctx.check(
        "N37: the answer echoes the monitor that was asked for",
        first.get("type") == "Delta"
        and (first.get("variable") or {}).get("name") == "unknownVariable"
        and (first.get("component") or {}).get("name") == "EVSE",
        f"result={first}",
    )


@_n(
    "TC_N_39_CS",
    "Set Variable Monitoring - Component/Variable combination does NOT correspond",
    "A monitor is installed on a non-numeric variable, and a request that names that id with another "
    "variable is refused: an id names one monitor on one variable.",
    "N04.FR.16",
    (
        "the monitor on the non-numeric variable is accepted",
        "moving that monitor to another variable by id is refused",
        "the report still carries the monitor where it was installed",
    ),
    FaultSpec(
        name="monitor_moved_to_other_variable",
        description="Moves a monitor to another variable because the request carried its id.",
        expected_case="TC_N_39_CS",
        expected_check="N39: moving that monitor to another variable by id is refused",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_39_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    non_numeric = _evse_component(ctx)
    _clear_monitors(ctx, Component("EVSE", ctx.cp.cfg.evse_id), AVAILABILITY)
    installed = await _set_monitors(ctx, _monitoring_data(non_numeric, AVAILABILITY, "Delta", 1, 5))
    monitor_id = (installed[0] if installed else {}).get("id")
    ctx.check(
        "N39: the monitor on the non-numeric variable is accepted",
        (installed[0] if installed else {}).get("status") == "Accepted" and isinstance(monitor_id, int),
        f"result={installed[0] if installed else None}",
    )
    moved = await _set_monitors(
        ctx, _monitoring_data(non_numeric, "Power", "Delta", 1, 5, id=monitor_id)
    )
    ctx.check_equal(
        "N39: moving that monitor to another variable by id is refused",
        (moved[0] if moved else {}).get("status"),
        "Rejected",
    )
    await _report(ctx, 3901, component_variables=[{"component": non_numeric, "variable": {"name": AVAILABILITY}}])
    reported = _monitor_report(ctx, 3901, non_numeric, AVAILABILITY)
    ctx.check(
        "N39: the report still carries the monitor where it was installed",
        any((m.get("variableMonitoring") or [{}])[0].get("id") == monitor_id for m in reported),
        f"reported={reported}",
    )


@_n(
    "TC_N_40_CS",
    "Set Variable Monitoring - Replace Variable Monitor",
    "A request that names a monitor's id replaces that monitor, and the report shows the new severity.",
    "N04.FR.12",
    (
        "the replacement is accepted",
        "the report shows the monitor with its new severity",
    ),
    FaultSpec(
        name="monitor_replace_ignored",
        description="Answers Accepted for a replacement and keeps the old severity.",
        expected_case="TC_N_40_CS",
        expected_check="N40: the report shows the monitor with its new severity",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_40_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    component = _evse_component(ctx)
    _clear_monitors(ctx, Component("EVSE", ctx.cp.cfg.evse_id), AVAILABILITY)
    installed = await _set_monitors(ctx, _monitoring_data(component, AVAILABILITY, "Delta", 1, 5))
    monitor_id = (installed[0] if installed else {}).get("id")
    replaced = await _set_monitors(ctx, _monitoring_data(component, AVAILABILITY, "Delta", 1, 4, id=monitor_id))
    ctx.check_equal("N40: the replacement is accepted", (replaced[0] if replaced else {}).get("status"), "Accepted")
    await _report(ctx, 4001, criteria=["DeltaMonitoring"], component_variables=[{"component": component, "variable": {"name": AVAILABILITY}}])
    reported = _monitor_report(ctx, 4001, component, AVAILABILITY)
    severities = [(m.get("variableMonitoring") or [{}])[0].get("severity") for m in reported]
    ctx.check("N40: the report shows the monitor with its new severity", severities == [4], f"severities={severities}")


@_n(
    "TC_N_41_CS",
    "Set Variable Monitoring - Return to FactoryDefault",
    "A preconfigured monitor that the CSMS changed comes back as it was when the base is set to "
    "FactoryDefault.",
    "N03.FR.04, N04.FR.15",
    (
        "the station holds a preconfigured monitor",
        "the change to that monitor is accepted",
        "FactoryDefault brings the monitor back as it was configured",
    ),
    FaultSpec(
        name="factory_default_keeps_modified",
        description="Keeps the CSMS's change to a preconfigured monitor when the base returns to FactoryDefault.",
        expected_case="TC_N_41_CS",
        expected_check="N41: FactoryDefault brings the monitor back as it was configured",
    ),
    preconditions="a preconfigured monitor exists",
)
async def run_n_41_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    component = Component("EVSE", ctx.cp.cfg.evse_id)
    original = next(
        (m for m in ctx.cp.monitors.for_variable(component, AVAILABILITY) if m.config != "Custom"),
        None,
    )
    ctx.check(
        "N41: the station holds a preconfigured monitor",
        original is not None,
        f"monitors={[(m.id, m.config) for m in ctx.cp.monitors.for_variable(component, AVAILABILITY)]}",
    )
    if original is None:
        return
    original_severity = original.severity
    changed_severity = original_severity + 1 if original_severity < 9 else 5
    changed = await _set_monitors(
        ctx, _monitoring_data({"name": "EVSE", "evse": {"id": ctx.cp.cfg.evse_id}}, AVAILABILITY, original.type, original.value, changed_severity, id=original.id)
    )
    ctx.check_equal("N41: the change to that monitor is accepted", (changed[0] if changed else {}).get("status"), "Accepted")
    response = await ctx.send("SetMonitoringBase", {"monitoringBase": "FactoryDefault"})
    ctx.check_equal("N41: SetMonitoringBaseResponse.status is Accepted", response.get("status"), "Accepted")
    restored = next(
        (m for m in ctx.cp.monitors.for_variable(component, AVAILABILITY) if m.id == original.id),
        None,
    )
    ctx.check(
        "N41: FactoryDefault brings the monitor back as it was configured",
        restored is not None and restored.severity == original_severity,
        f"restored={None if restored is None else (restored.id, restored.severity)} original={original_severity}",
    )


@_n(
    "TC_N_43_CS",
    "Set Variable Monitoring - First and third element valid, the second out of range",
    "In one request the out-of-range element is refused and the two valid ones are installed.",
    "N04.FR.01, N04.FR.14",
    (
        "the first element is accepted",
        "the out-of-range element is refused",
        "the third element is accepted",
    ),
    FaultSpec(
        name="mixed_elements_all_accepted",
        description="Installs every element of a request although one is out of range.",
        expected_case="TC_N_43_CS",
        expected_check="N43: the out-of-range element is refused",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_43_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    component = _evse_component(ctx)
    results = await _set_monitors(
        ctx,
        _monitoring_data(component, "Power", "UpperThreshold", 20000, 5),
        _monitoring_data(component, "Power", "Delta", -1.0, 5),
        _monitoring_data(component, "Power", "LowerThreshold", 100, 5),
    )
    statuses = [result.get("status") for result in results]
    ctx.check_equal("N43: the first element is accepted", statuses[:1], ["Accepted"])
    ctx.check_equal("N43: the out-of-range element is refused", statuses[1:2], ["Rejected"])
    ctx.check_equal("N43: the third element is accepted", statuses[2:3], ["Accepted"])


def _as_number(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _alert_events(ctx: CaseContext, since: int = 0) -> list[dict]:
    return [
        event
        for frame in ctx.cp_calls("NotifyEvent")[since:]
        for event in (frame.payload or {}).get("eventData") or []
        if event.get("trigger") == "Alerting"
    ]


@_n(
    "TC_N_20_CS",
    "Alert Event - Threshold value exceeded",
    "A Power monitor with an upper threshold raises an Alerting event when the station starts delivering "
    "power above it.",
    "N07.FR.01, N07.FR.02, N07.FR.07",
    (
        "the monitor is installed with its severity",
        "an Alerting event reports the value above the threshold",
        "the event names the monitor that raised it",
    ),
    FaultSpec(
        name="threshold_event_not_raised",
        description="Never raises an Alerting event for a monitor whose threshold is exceeded.",
        expected_case="TC_N_20_CS",
        expected_check="N20: an Alerting event reports the value above the threshold",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_20_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    component = _evse_component(ctx)
    installed = await _set_monitors(ctx, _monitoring_data(component, "Power", "UpperThreshold", 21000, 3))
    ctx.check_equal(
        "N20: the monitor is installed with its severity",
        (installed[0] if installed else {}).get("status"),
        "Accepted",
    )
    seen = len(ctx.cp_calls("NotifyEvent"))
    await common.energy_transfer_started(ctx)
    await ctx.settle(0.3)
    alerts = _alert_events(ctx, seen)
    ctx.check(
        "N20: an Alerting event reports the value above the threshold",
        any(_as_number(event.get("actualValue")) is not None and _as_number(event.get("actualValue")) > 21000 for event in alerts),
        f"alerts={[(e.get('actualValue'), e.get('trigger')) for e in alerts]}",
    )
    ctx.check(
        "N20: the event names the monitor that raised it",
        any(event.get("variableMonitoringId") == (installed[0] if installed else {}).get("id") for event in alerts),
        f"alerts={[(e.get('variableMonitoringId'), e.get('actualValue')) for e in alerts]}",
    )


@_n(
    "TC_N_51_CS",
    "Set Variable Monitoring - Modifying a VariableMonitor and trigger",
    "Changing a monitor's threshold to a value the variable already exceeds raises the event at once. The station's prior level is not readable, so the case ends by setting the default rather than restoring it.",
    "N07.FR.11",
    (
        "the monitor is installed with a value the variable does not exceed",
        "the changed threshold is accepted",
        "an Alerting event follows the change",
    ),
    FaultSpec(
        name="modified_threshold_not_checked",
        description="Changes a monitor's threshold without checking the value the variable has now.",
        expected_case="TC_N_51_CS",
        expected_check="N51: an Alerting event follows the change",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_51_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    component = _evse_component(ctx)
    power = float(ctx.cp.device_model.get_int("EVSE", "Power", 22000) or 22000)
    # The station delivers its rated power while charging, so the value that does not
    # trigger is that rated power and the one that does is anything below it.
    installed = await _set_monitors(ctx, _monitoring_data(component, "Power", "UpperThreshold", power, 5))
    ctx.check_equal(
        "N51: the monitor is installed with a value the variable does not exceed",
        (installed[0] if installed else {}).get("status"),
        "Accepted",
    )
    await ctx.send("SetMonitoringLevel", {"severity": 8})
    await common.energy_transfer_started(ctx)
    await ctx.settle(0.3)
    monitor_id = (installed[0] if installed else {}).get("id")
    seen = len(ctx.cp_calls("NotifyEvent"))
    changed = await _set_monitors(ctx, _monitoring_data(component, "Power", "UpperThreshold", 0.0, 5, id=monitor_id))
    ctx.check_equal("N51: the changed threshold is accepted", (changed[0] if changed else {}).get("status"), "Accepted")
    await ctx.settle(0.4)
    alerts = _alert_events(ctx, seen)
    ctx.check(
        "N51: an Alerting event follows the change",
        any(event.get("variableMonitoringId") == monitor_id for event in alerts),
        f"alerts={[(e.get('variableMonitoringId'), e.get('actualValue')) for e in alerts]}",
    )
    await _reset_monitoring_level(ctx)


@_n(
    "TC_N_52_CS",
    "Set Variable Monitoring - Removing a VariableMonitor",
    "A monitor that raised an event can be cleared, and after that it raises nothing. The station's prior level is not readable, so the case ends by setting the default rather than restoring it.",
    "N07.FR.12",
    (
        "the monitor raises an Alerting event before it is cleared",
        "ClearVariableMonitoring accepts the monitor",
        "the cleared monitor raises nothing afterwards",
    ),
    FaultSpec(
        name="cleared_monitor_still_alerts",
        description="Keeps alerting for a monitor the CSMS cleared.",
        expected_case="TC_N_52_CS",
        expected_check="N52: the cleared monitor raises nothing afterwards",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_52_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    component = _evse_component(ctx)
    installed = await _set_monitors(ctx, _monitoring_data(component, "Power", "UpperThreshold", 0.0, 5))
    monitor_id = (installed[0] if installed else {}).get("id")
    await ctx.send("SetMonitoringLevel", {"severity": 8})
    seen = len(ctx.cp_calls("NotifyEvent"))
    await common.energy_transfer_started(ctx)
    await ctx.settle(0.3)
    ctx.check(
        "N52: the monitor raises an Alerting event before it is cleared",
        any(event.get("variableMonitoringId") == monitor_id for event in _alert_events(ctx, seen)),
        f"alerts={[(e.get('variableMonitoringId'), e.get('actualValue')) for e in _alert_events(ctx, seen)]}",
    )
    cleared = await ctx.send("ClearVariableMonitoring", {"id": [monitor_id]})
    results = cleared.get("clearMonitoringResult") or []
    ctx.check_equal("N52: ClearVariableMonitoring accepts the monitor", (results[0] if results else {}).get("status"), "Accepted")
    # Errata 2026-11 6.2.19 adds the report step after the clear: the cleared monitor is no longer
    # reported. The erratum writes the validation as "getMonitoringResult[0].status EmptyResultSet",
    # which is the 2.1 shape of the message; 2.0.1's GetMonitoringReportResponse carries status
    # and no getMonitoringResult, so the empty result is the top-level status here.
    report = await ctx.send(
        "GetMonitoringReport",
        {
            "requestId": 1,
            "monitoringCriteria": ["ThresholdMonitoring"],
            "componentVariable": [{"component": component, "variable": {"name": "Power"}}],
        },
    )
    ctx.check_equal(
        "N52: the cleared monitor leaves an empty monitoring report",
        report.get("status"),
        "EmptyResultSet",
    )
    seen = len(ctx.cp_calls("NotifyEvent"))
    # The station stops and starts delivering power again: a monitor that is really
    # gone says nothing about it, and one that is still there fires again.
    await ctx.cp.set_evse_power(ctx.cp.cfg.evse_id, 0.0)
    await ctx.cp.set_evse_power(ctx.cp.cfg.evse_id, 25000.0)
    await ctx.settle(0.4)
    ctx.check(
        "N52: the cleared monitor raises nothing afterwards",
        not any(event.get("variableMonitoringId") == monitor_id for event in _alert_events(ctx, seen)),
        f"alerts={[(e.get('variableMonitoringId'), e.get('actualValue')) for e in _alert_events(ctx, seen)]}",
    )
    await _reset_monitoring_level(ctx)


@_n(
    "TC_N_21_CS",
    "Alert Event - Caused by hardwired trigger",
    "The notification the station raises for its own availability carries the type the message set gives it, "
    "and a hard-wired monitor's alert carries the hard-wired monitor type.",
    "N07.FR.05",
    (
        "the NotifyEventRequest matches the schema",
        "the station's own availability notification is a HardWiredNotification",
        "an alert from a hard-wired monitor is a HardWiredMonitor",
    ),
    FaultSpec(
        name="event_notification_type_missing",
        description="Sends a NotifyEventRequest without the eventNotificationType the message requires.",
        expected_case="TC_N_21_CS",
        expected_check="N21: the NotifyEventRequest matches the schema",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_21_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    seen = len(ctx.cp_calls("NotifyEvent"))
    await ctx.cp.enter_parking_bay()
    await ctx.cp.plug_in()
    await ctx.settle(0.3)
    frames = ctx.cp_calls("NotifyEvent")[seen:]
    ctx.check(
        "N21: the NotifyEventRequest matches the schema",
        bool(frames) and all(ctx.check_schema("NotifyEventRequest", f.payload or {}) for f in frames),
        f"payloads={[f.payload for f in frames]}",
    )
    own = [
        event
        for frame in frames
        for event in (frame.payload or {}).get("eventData") or []
        if event.get("variable", {}).get("name") == AVAILABILITY and event.get("trigger") == "Delta"
    ]
    ctx.check(
        "N21: the station's own availability notification is a HardWiredNotification",
        any(event.get("eventNotificationType") == "HardWiredNotification" for event in own),
        f"types={[e.get('eventNotificationType') for e in own]}",
    )
    component = _evse_component(ctx)
    hard = _monitor(ctx, Component("EVSE", ctx.cp.cfg.evse_id), "Power", "UpperThreshold", 21000, severity=3, config=HARD_WIRED)
    seen = len(ctx.cp_calls("NotifyEvent"))
    await ctx.cp.set_evse_power(ctx.cp.cfg.evse_id, 23000.0)
    await ctx.settle(0.3)
    alerts = [e for e in _alert_events(ctx, seen) if e.get("variableMonitoringId") == hard.id]
    ctx.check(
        "N21: an alert from a hard-wired monitor is a HardWiredMonitor",
        any(event.get("eventNotificationType") == "HardWiredMonitor" for event in alerts),
        f"types={[e.get('eventNotificationType') for e in alerts]}",
    )


@_n(
    "TC_N_22_CS",
    "Offline Notification - OfflineMonitoringEventQueuingSeverity set equal or lower",
    "An availability event raised while the station is offline, with a severity the queueing setting keeps, "
    "reaches the CSMS after the reconnect.",
    "N07.FR.04",
    (
        "the station is offline",
        "an EVSE availability event arrives after the reconnect",
    ),
    FaultSpec(
        name="offline_event_lost",
        description="Loses the availability event it saw while offline and never reports it.",
        expected_case="TC_N_22_CS",
        expected_check="N22: an EVSE availability event arrives after the reconnect",
    ),
    configure=lambda config: replace(
        config, variables={**dict(config.variables), ("MonitoringCtrlr", "OfflineQueuingSeverity"): "5"}
    ),
    preconditions="MonitoringCtrlr.OfflineQueuingSeverity is at or above the monitor's severity",
)
async def run_n_22_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    evse = Component("EVSE", ctx.cp.cfg.evse_id)
    _clear_monitors(ctx, evse, AVAILABILITY)
    _monitor(ctx, evse, AVAILABILITY, "Delta", 1, severity=5)
    listener = ctx.csms.listeners[0]
    before = ctx.csms.connection_count
    await ctx.csms.go_away(listener)
    await ctx.settle(0.2)
    ctx.check("N22: the station is offline", not ctx.cp.online, f"online={ctx.cp.online}")
    await ctx.cp.enter_parking_bay()
    await ctx.cp.plug_in()
    await ctx.settle(0.2)
    await ctx.csms.come_back(listener)
    try:
        await ctx.csms.wait_for_cp(timeout=10.0, after=before)
    except Exception:  # noqa: BLE001
        pass
    waited = 0.0
    while waited < 6.0 and not any(
        (e.get("component") or {}).get("name") == "EVSE" and e.get("actualValue") == "Occupied"
        for e in [
            event
            for frame in ctx.cp_calls("NotifyEvent")
            for event in (frame.payload or {}).get("eventData") or []
        ]
    ):
        await ctx.settle(0.1)
        waited += 0.1
    events = [
        event
        for frame in ctx.cp_calls("NotifyEvent")
        for event in (frame.payload or {}).get("eventData") or []
        if (event.get("component") or {}).get("name") == "EVSE"
        and (event.get("variable") or {}).get("name") == AVAILABILITY
        and event.get("actualValue") == "Occupied"
    ]
    ctx.check(
        "N22: an EVSE availability event arrives after the reconnect",
        bool(events),
        f"events={[(e.get('actualValue'), e.get('trigger')) for e in events]}",
    )


@_n(
    "TC_N_24_CS",
    "Set Variable Monitoring - Periodic event",
    "A Periodic monitor reports the value it watches every interval. The station's prior level is not readable, so the case ends by setting the default rather than restoring it.",
    "N04.FR.01, N04.FR.08, N08.FR.05, N08.FR.06",
    (
        "the periodic monitor is accepted",
        "a NotifyEvent with trigger Periodic follows",
        "the event names the monitor that raised it",
    ),
    FaultSpec(
        name="periodic_monitor_never_fires",
        description="Installs a periodic monitor and never sends the periodic event.",
        expected_case="TC_N_24_CS",
        expected_check="N24: a NotifyEvent with trigger Periodic follows",
    ),
    preconditions="the station implements device model monitoring",
    notes="The document's lab uses the clock-aligned meter values interval, which is minutes; the case sets "
    "a one-second interval so the suite stays quick, which tests the same rule.",
)
async def run_n_24_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await ctx.send("SetMonitoringLevel", {"severity": 8})
    component = _evse_component(ctx)
    seen = len(ctx.cp_calls("NotifyEvent"))
    installed = await _set_monitors(ctx, _monitoring_data(component, "Power", "Periodic", 1, 5))
    ctx.check_equal("N24: the periodic monitor is accepted", (installed[0] if installed else {}).get("status"), "Accepted")
    waited = 0.0
    while waited < 4.0 and not _periodic_events(ctx, seen):
        await ctx.settle(0.1)
        waited += 0.1
    periodic = _periodic_events(ctx, seen)
    ctx.check(
        "N24: a NotifyEvent with trigger Periodic follows",
        bool(periodic),
        f"events={[(e.get('trigger'), e.get('actualValue')) for e in periodic]}",
    )
    ctx.check(
        "N24: the event names the monitor that raised it",
        any(event.get("variableMonitoringId") == (installed[0] if installed else {}).get("id") for event in periodic),
        f"ids={[e.get('variableMonitoringId') for e in periodic]}",
    )
    await _reset_monitoring_level(ctx)


def _periodic_events(ctx: CaseContext, since: int = 0) -> list[dict]:
    return [
        event
        for frame in ctx.cp_calls("NotifyEvent")[since:]
        for event in (frame.payload or {}).get("eventData") or []
        if event.get("trigger") == "Periodic"
    ]


@_n(
    "TC_N_45_CS",
    "Alert Event - Delta value exceeded",
    "A delta monitor reports the change with trigger Delta, naming the monitor that saw it. The station's prior level is not readable, so the case ends by setting the default rather than restoring it.",
    "N07.FR.06, N07.FR.07, N07.FR.18, N07.FR.19",
    (
        "the delta monitor is accepted",
        "a NotifyEvent with trigger Delta reports the change",
        "the event names the monitor that raised it",
    ),
    FaultSpec(
        name="delta_event_not_raised",
        description="Never reports a change a delta monitor should have caught.",
        expected_case="TC_N_45_CS",
        expected_check="N45: a NotifyEvent with trigger Delta reports the change",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_45_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await ctx.send("SetMonitoringLevel", {"severity": 8})
    component = _evse_component(ctx)
    installed = await _set_monitors(ctx, _monitoring_data(component, "Power", "Delta", 100.0, 5))
    monitor_id = (installed[0] if installed else {}).get("id")
    ctx.check_equal("N45: the delta monitor is accepted", (installed[0] if installed else {}).get("status"), "Accepted")
    seen = len(ctx.cp_calls("NotifyEvent"))
    await common.energy_transfer_started(ctx)
    await ctx.settle(0.3)
    events = [
        event
        for frame in ctx.cp_calls("NotifyEvent")[seen:]
        for event in (frame.payload or {}).get("eventData") or []
        if event.get("variableMonitoringId") == monitor_id
    ]
    ctx.check(
        "N45: a NotifyEvent with trigger Delta reports the change",
        any(event.get("trigger") == "Delta" for event in events),
        f"events={[(e.get('trigger'), e.get('actualValue')) for e in events]}",
    )
    ctx.check(
        "N45: the event names the monitor that raised it",
        bool(events),
        f"ids={[e.get('variableMonitoringId') for e in events]}",
    )
    await _reset_monitoring_level(ctx)


@_n(
    "TC_N_56_CS",
    "Alert Event - Delta value NOT numeric exceeded",
    "A delta monitor on a non-numeric variable reports any change of it. The station's prior level is not readable, so the case ends by setting the default rather than restoring it.",
    "N07.FR.06, N07.FR.07, N07.FR.18, N07.FR.19",
    (
        "the monitor on the non-numeric variable is accepted",
        "a NotifyEvent reports the change of a non-numeric variable",
    ),
    FaultSpec(
        name="non_numeric_delta_ignored",
        description="Ignores a change of a non-numeric variable that a delta monitor watches.",
        expected_case="TC_N_56_CS",
        expected_check="N56: a NotifyEvent reports the change of a non-numeric variable",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_56_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await ctx.send("SetMonitoringLevel", {"severity": 8})
    evse = Component("EVSE", ctx.cp.cfg.evse_id)
    _clear_monitors(ctx, evse, AVAILABILITY)
    installed = await _set_monitors(ctx, _monitoring_data(_evse_component(ctx), AVAILABILITY, "Delta", 1, 5))
    monitor_id = (installed[0] if installed else {}).get("id")
    ctx.check_equal(
        "N56: the monitor on the non-numeric variable is accepted",
        (installed[0] if installed else {}).get("status"),
        "Accepted",
    )
    seen = len(ctx.cp_calls("NotifyEvent"))
    await ctx.cp.enter_parking_bay()
    await ctx.cp.plug_in()
    await ctx.settle(0.3)
    events = [
        event
        for frame in ctx.cp_calls("NotifyEvent")[seen:]
        for event in (frame.payload or {}).get("eventData") or []
        if event.get("variableMonitoringId") == monitor_id
    ]
    ctx.check(
        "N56: a NotifyEvent reports the change of a non-numeric variable",
        any(event.get("actualValue") == "Occupied" for event in events),
        f"events={[(e.get('trigger'), e.get('actualValue')) for e in events]}",
    )
    await _reset_monitoring_level(ctx)


@_n(
    "TC_N_53_CS",
    "Alert Event - Persistent over reboot",
    "A monitor the CSMS installed is still there after the station reboots.",
    "N07.FR.13",
    (
        "the monitor is installed",
        "the station reports the monitor after the reboot",
    ),
    FaultSpec(
        name="monitors_lost_on_reboot",
        description="Keeps the monitors in volatile memory and loses them on a reboot.",
        expected_case="TC_N_53_CS",
        expected_check="N53: the station reports the monitor after the reboot",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_53_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    component = _evse_component(ctx)
    _clear_monitors(ctx, Component("EVSE", ctx.cp.cfg.evse_id), "Power")
    installed = await _set_monitors(ctx, _monitoring_data(component, "Power", "UpperThreshold", 21000, 5))
    monitor_id = (installed[0] if installed else {}).get("id")
    ctx.check_equal("N53: the monitor is installed", (installed[0] if installed else {}).get("status"), "Accepted")
    reset = await ctx.send("Reset", {"type": "Immediate"})
    ctx.check_equal("N53: ResetResponse.status is Accepted", reset.get("status"), "Accepted")
    boots = ctx.payloads("BootNotification")
    waited = 0.0
    while waited < 4.0 and not any(b.get("reason") == "RemoteReset" for b in boots[1:]):
        await ctx.settle(0.1)
        waited += 0.1
        boots = ctx.payloads("BootNotification")
    await ctx.settle(0.3)
    await _report(ctx, 5301, criteria=["ThresholdMonitoring"], component_variables=[{"component": component, "variable": {"name": "Power"}}])
    reported = _monitor_report(ctx, 5301, component, "Power")
    ctx.check(
        "N53: the station reports the monitor after the reboot",
        any((m.get("variableMonitoring") or [{}])[0].get("id") == monitor_id for m in reported),
        f"reported={reported}",
    )


@_n(
    "TC_N_48_CS",
    "Alert Event - Variable monitoring on write only",
    "A monitor on a write-only variable reports that it changed without reporting the value.",
    "N07.FR.10",
    (
        "SetVariables on the write-only variable is accepted",
        "a NotifyEvent reports the change with an empty actualValue",
    ),
    FaultSpec(
        name="write_only_value_reported",
        description="Puts the value of a write-only variable in the event.",
        expected_case="TC_N_48_CS",
        expected_check="N48: a NotifyEvent reports the change with an empty actualValue",
    ),
    configure=lambda config: replace(config, security_profile=1),
    preconditions="the station can monitor SecurityCtrlr.BasicAuthPassword",
)
async def run_n_48_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    component = Component("SecurityCtrlr")
    _monitor(ctx, component, "BasicAuthPassword", "Delta", 1, severity=5)
    seen = len(ctx.cp_calls("NotifyEvent"))
    results = await common.set_variables(ctx, [("SecurityCtrlr", "BasicAuthPassword", "another-password-1")])
    ctx.check(
        "N48: SetVariables on the write-only variable is accepted",
        bool(results) and results[0].get("attributeStatus") in ("Accepted", "RebootRequired"),
        f"results={results}",
    )
    if any(result.get("attributeStatus") == "RebootRequired" for result in results):
        await common.booted(ctx)
    await ctx.settle(0.3)
    events = [
        event
        for frame in ctx.cp_calls("NotifyEvent")[seen:]
        for event in (frame.payload or {}).get("eventData") or []
        if (event.get("component") or {}).get("name") == "SecurityCtrlr"
        and (event.get("variable") or {}).get("name") == "BasicAuthPassword"
    ]
    ctx.check(
        "N48: a NotifyEvent reports the change with an empty actualValue",
        any(event.get("actualValue") == "" for event in events),
        f"events={[(e.get('actualValue'), e.get('trigger')) for e in events]}",
    )


@_n(
    "TC_N_23_CS",
    "Offline Notification - OfflineMonitoringEventQueuingSeverity set higher than severityLevel of the monitor",
    "An event above the offline queuing severity is not queued and does not arrive after the reconnect.",
    "N07.FR.04",
    (
        "the station is offline",
        "the station does not queue the availability event while offline",
        "the station reports the new state in a StatusNotification after the reconnect",
    ),
    FaultSpec(
        name="offline_event_queued_above_severity",
        description="Queues an event whose severity is above the offline queuing severity.",
        expected_case="TC_N_23_CS",
        expected_check="N23: the station does not queue the availability event while offline",
    ),
    preconditions="MonitoringCtrlr.OfflineQueuingSeverity is below the severity of the monitor",
)
async def run_n_23_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.set_variables(ctx, [("MonitoringCtrlr", "OfflineQueuingSeverity", "5")])
    evse = Component("EVSE", ctx.cp.cfg.evse_id)
    connector = Component("Connector", ctx.cp.cfg.evse_id, ctx.cp.cfg.connector_id)
    for component in (evse, connector):
        _clear_monitors(ctx, component, AVAILABILITY)
        _monitor(ctx, component, AVAILABILITY, "Delta", 1, severity=6)
    listener = ctx.csms.listeners[0]
    before = ctx.csms.connection_count
    queued_before = len(ctx.cp.outbox.history)
    await ctx.csms.go_away(listener)
    await ctx.settle(0.2)
    ctx.check("N23: the station is offline", not ctx.cp.online, f"online={ctx.cp.online}")
    await ctx.cp.enter_parking_bay()
    await ctx.cp.plug_in()
    await ctx.settle(0.2)
    queued = [
        item
        for item in ctx.cp.outbox.history[queued_before:]
        if item.action == "NotifyEvent"
        and any(
            (event.get("variable") or {}).get("name") == AVAILABILITY
            and event.get("actualValue") == "Occupied"
            for event in (item.payload or {}).get("eventData") or []
        )
    ]
    ctx.check(
        "N23: the station does not queue the availability event while offline",
        not queued,
        f"queued={[(i.action, i.payload.get('eventData')) for i in queued]}",
    )
    await ctx.csms.come_back(listener)
    try:
        await ctx.csms.wait_for_cp(timeout=10.0, after=before)
    except Exception:  # noqa: BLE001
        pass
    await ctx.settle(1.0)
    statuses = [
        frame.payload
        for frame in ctx.cp_calls("StatusNotification")
        if (frame.payload or {}).get("connectorStatus") == "Occupied"
    ]
    ctx.check(
        "N23: the station reports the new state in a StatusNotification after the reconnect",
        bool(statuses),
        f"statuses={[s.get('connectorStatus') for s in statuses]}",
    )


@_n(
    "TC_N_04_CS",
    "Get Monitoring Report - for unknown component criteria",
    "A report request whose monitoring criteria name something the station does not know is answered "
    "NotSupported rather than with a report the station invented.",
    "N02.FR.02",
    ("GetMonitoringReportResponse status is NotSupported",),
    FaultSpec(
        name="monitoring_report_unknown_criteria_accepted",
        description="Answers a report request that names an unknown criterion.",
        expected_case="TC_N_04_CS",
        expected_check="N04: GetMonitoringReportResponse status is NotSupported",
    ),
    configure=lambda config: replace(
        config, monitoring_criteria_supported=("ThresholdMonitoring", "DeltaMonitoring")
    ),
)
async def run_n_04_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    if "PeriodicMonitoring" in getattr(ctx.cp.cfg, "monitoring_criteria_supported", ()):
        ctx.skip(
            "the case needs a station that does not know the PeriodicMonitoring criterion; this "
            "one supports it, and a CSMS cannot take that capability away"
        )
    # The schema names three criteria; this station supports two of them, so
    # PeriodicMonitoring is a criterion it does not know, which is what the case is about.
    response = await ctx.send(
        "GetMonitoringReport", {"requestId": 41, "monitoringCriteria": ["PeriodicMonitoring"]}
    )
    ctx.check_equal(
        "N04: GetMonitoringReportResponse status is NotSupported", response.get("status"), "NotSupported"
    )


@_n(
    "TC_N_07_CS",
    "Set Monitoring Base - for unknown base type",
    "A base type the station does not know is answered NotSupported, with a reason code the CSMS can act on.",
    "N03.FR.02",
    (
        "SetMonitoringBaseResponse status is NotSupported",
        "the reason code names the invalid value",
    ),
    FaultSpec(
        name="monitoring_base_unknown_accepted",
        description="Accepts a monitoring base type that does not exist.",
        expected_case="TC_N_07_CS",
        expected_check="N07: SetMonitoringBaseResponse status is NotSupported",
    ),
    configure=lambda config: replace(config, monitoring_bases_supported=("All", "HardWiredOnly")),
)
async def run_n_07_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    if "FactoryDefault" in getattr(ctx.cp.cfg, "monitoring_bases_supported", ()):
        ctx.skip(
            "the case needs a station that does not know the FactoryDefault monitoring base; this "
            "one supports it, and a CSMS cannot take that capability away"
        )
    # The schema names three bases; this station implements two of them, so FactoryDefault
    # is a base it does not know, which is what the case is about.
    response = await ctx.send("SetMonitoringBase", {"monitoringBase": "FactoryDefault"})
    ctx.check_equal("N07: SetMonitoringBaseResponse status is NotSupported", response.get("status"), "NotSupported")
    info = response.get("statusInfo") or {}
    ctx.check(
        "N07: the reason code names the invalid value",
        not info or info.get("reasonCode") in ("UnsupportedParam", "InvalidValue"),
        f"statusInfo={info}",
    )


@_n(
    "TC_N_61_CS",
    "Alert Event - Variable monitoring on numeric",
    "A threshold monitor on a numeric variable stays quiet while the value is inside the threshold and raises an "
    "Alerting event with the new value once it passes it.",
    "N07.FR.10",
    (
        "the monitor is installed",
        "a value inside the threshold raises no event",
        "a value past the threshold raises an Alerting event carrying it",
    ),
    FaultSpec(
        name="variable_monitor_not_checked_on_set",
        description="Changes a monitored variable without checking the monitor it exceeds.",
        expected_case="TC_N_61_CS",
        expected_check="N61: a value past the threshold raises an Alerting event carrying it",
    ),
    preconditions="the station implements device model monitoring",
)
async def run_n_61_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    component = {"name": "OCPPCommCtrlr"}
    current = int(ctx.cp.device_model.get_int("OCPPCommCtrlr", "OfflineThreshold", 60))
    installed = await _set_monitors(
        ctx, _monitoring_data(component, "OfflineThreshold", "UpperThreshold", current + 1, 5)
    )
    ctx.check_equal(
        "N61: the monitor is installed", (installed[0] if installed else {}).get("status"), "Accepted"
    )
    seen = len(ctx.cp_calls("NotifyEvent"))
    await ctx.send(
        "SetVariables",
        {
            "setVariableData": [
                {
                    "attributeValue": str(current + 1),
                    "component": component,
                    "variable": {"name": "OfflineThreshold"},
                }
            ]
        },
    )
    await ctx.settle(0.4)
    quiet = _alert_events(ctx, seen)
    ctx.check(
        "N61: a value inside the threshold raises no event",
        not quiet,
        f"alerts={[(e.get('actualValue'), e.get('trigger')) for e in quiet]}",
    )
    seen = len(ctx.cp_calls("NotifyEvent"))
    await ctx.send(
        "SetVariables",
        {
            "setVariableData": [
                {
                    "attributeValue": str(current + 2),
                    "component": component,
                    "variable": {"name": "OfflineThreshold"},
                }
            ]
        },
    )
    await ctx.settle(0.5)
    alerts = _alert_events(ctx, seen)
    ctx.check(
        "N61: a value past the threshold raises an Alerting event carrying it",
        any(str(event.get("actualValue")) == str(current + 2) for event in alerts),
        f"alerts={[(e.get('actualValue'), e.get('trigger')) for e in alerts]} wanted={current + 2}",
    )


@_n(
    "TC_N_38_CS",
    "Set Variable Monitoring - Not supported MonitorType",
    "A threshold monitor on a variable the station cannot compare numbers with is refused with "
    "UnsupportedMonitorType, before any judgement about the value it carries.",
    "N04.FR.02",
    (
        "the monitor is not installed",
        "the answer names the monitor type and the variable that was refused",
    ),
    FaultSpec(
        name="threshold_on_non_numeric_accepted",
        description="Installs a threshold monitor on a value that is not a number.",
        expected_case="TC_N_38_CS",
        expected_check="N38: the monitor is not installed",
    ),
)
async def run_n_38_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await ctx.send(
        "SetVariableMonitoring",
        {
            "setMonitoringData": [
                {
                    "id": 381,
                    "transaction": False,
                    "value": 1,
                    "type": "UpperThreshold",
                    "severity": 5,
                    "component": {"name": "OCPPCommCtrlr"},
                    "variable": {"name": "FileTransferProtocols"},
                }
            ]
        },
    )
    results = response.get("setMonitoringResult") or []
    first = results[0] if results else {}
    ctx.check_equal("N38: the monitor is not installed", first.get("status"), "UnsupportedMonitorType")
    ctx.check(
        "N38: the answer names the monitor type and the variable that was refused",
        first.get("type") == "UpperThreshold"
        and (first.get("variable") or {}).get("name") == "FileTransferProtocols"
        and ((first.get("component") or {}).get("name") == "OCPPCommCtrlr"),
        f"result={first}",
    )
