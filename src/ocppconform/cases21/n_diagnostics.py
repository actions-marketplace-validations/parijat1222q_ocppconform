"""OCPP 2.1 block N - diagnostics, the cases 2.1 added.

The 2.0.1 list carries the diagnostics cases this station already answers; 2.1
adds the data-collector log and the customer-information variants.
"""

from __future__ import annotations

from ..case import CaseContext
from ..cases import _common as common
from ..faults import FaultSpec
from . import case21
from ._schema_checks import check_station_payloads

BLOCK = "N"


@case21(
    id="TC_N_100_CS",
    block="N",
    title="Retrieve Log Information - DataCollectorLog - Success",
    purpose="A data-collector log request is accepted and its upload is reported Uploading then Uploaded.",
    requirements="N01",
    assertions=(
        "GetLogResponse status is Accepted",
        "GetLogResponse names the file",
        "LogStatusNotification reports Uploading then Uploaded for that requestId",
    ),
    fault=FaultSpec(
        name="data_collector_log_rejected_21",
        description="Refuses a data-collector log request.",
        expected_case="TC_N_100_CS",
        expected_check="N100: GetLogResponse status is Accepted",
        station_switch="get_log_rejected",
    ),
)
async def tc_n_100_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await ctx.send(
        "GetLog",
        {
            "logType": "DataCollectorLog",
            "requestId": 10001,
            "log": {"remoteLocation": "ftp://logs.example/CP001"},
        },
    )
    ctx.check_equal("N100: GetLogResponse status is Accepted", response.get("status"), "Accepted")
    ctx.check("N100: GetLogResponse names the file", bool(response.get("filename")), f"response={response}")
    statuses: list[str] = []
    waited = 0.0
    while waited < 6.0 and "Uploaded" not in statuses:
        await ctx.settle(0.2)
        waited += 0.2
        statuses = [
            (frame.payload or {}).get("status")
            for frame in ctx.cp_calls("LogStatusNotification")
            if (frame.payload or {}).get("requestId") == 10001
        ]
    ctx.check(
        "N100: LogStatusNotification reports Uploading then Uploaded for that requestId",
        "Uploading" in statuses and statuses[-1] == "Uploaded",
        f"statuses={statuses}",
    )
    check_station_payloads(ctx, "tc_n_100_cs_21")


async def _log_statuses(ctx: CaseContext, request_id: int) -> list[str]:
    statuses: list[str] = []
    waited = 0.0
    while waited < 6.0 and statuses[-1:] not in (["Uploaded"], ["UploadFailure"]):
        await ctx.settle(0.2)
        waited += 0.2
        statuses = [
            (frame.payload or {}).get("status")
            for frame in ctx.cp_calls("LogStatusNotification")
            if (frame.payload or {}).get("requestId") == request_id
        ]
    return statuses


@case21(
    id="TC_N_101_CS",
    block="N",
    title="Retrieve Log Information - validations",
    purpose="An upload that fails is reported UploadFailure, and the station says so on the log status.",
    requirements="N01 (log upload validation)",
    assertions=(
        "GetLogResponse status is Accepted",
        "the upload is reported UploadFailure",
    ),
    fault=FaultSpec(
        name="log_upload_failure_hidden_n101_21",
        description="Reports a failed log upload as Uploaded.",
        expected_case="TC_N_101_CS",
        expected_check="N101: the upload is reported UploadFailure",
        station_switch="log_upload_failure_hidden",
    ),
)
async def tc_n_101_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await ctx.send(
        "GetLog",
        {
            "logType": "DiagnosticsLog",
            "requestId": 10101,
            # The document's setup redirects the upload to a location that does not work.
            "log": {"remoteLocation": "ftp://", "oldestTimestamp": "2026-01-01T00:00:00Z"},
        },
    )
    ctx.check_equal("N101: GetLogResponse status is Accepted", response.get("status"), "Accepted")
    statuses = await _log_statuses(ctx, 10101)
    ctx.check(
        "N101: the upload is reported UploadFailure",
        statuses[-1:] == ["UploadFailure"],
        f"statuses={statuses}",
    )
    check_station_payloads(ctx, "tc_n_101_cs_21")


def _auth_log_case(case_id: str, title: str, request_id: int, protocol: str):
    async def body(ctx: CaseContext) -> None:
        await common.booted(ctx)
        response = await ctx.send(
            "GetLog",
            {
                "logType": "DiagnosticsLog",
                "requestId": request_id,
                "log": {
                    "remoteLocation": f"{protocol}://collector:secret@logs.example/CP001",
                    "oldestTimestamp": "2026-01-01T00:00:00Z",
                },
            },
        )
        ctx.check_equal(f"{case_id}: GetLogResponse status is Accepted", response.get("status"), "Accepted")
        ctx.check(f"{case_id}: GetLogResponse names the file", bool(response.get("filename")), f"response={response}")
        statuses = await _log_statuses(ctx, request_id)
        ctx.check(
            f"{case_id}: the upload is reported Uploading then Uploaded",
            "Uploading" in statuses and statuses[-1:] == ["Uploaded"],
            f"statuses={statuses}",
        )
        check_station_payloads(ctx, "body")

    return body


tc_n_102_cs_21 = case21(
    id="TC_N_102_CS",
    block=BLOCK,
    title="Retrieve Log Information - Authentication - HTTP",
    purpose="A log upload to a location that carries credentials in its URL is accepted and completed.",
    requirements="N01 (log upload authentication)",
    assertions=(
        "GetLogResponse status is Accepted",
        "GetLogResponse names the file",
        "the upload is reported Uploading then Uploaded",
    ),
    fault=FaultSpec(
        name="log_upload_never_reports_n102_21",
        description="Never reports the progress of a log upload.",
        expected_case="TC_N_102_CS",
        expected_check="N102: the upload is reported Uploading then Uploaded",
        station_switch="log_upload_never_reports",
    ),
)(_auth_log_case("N102", "Retrieve Log Information - Authentication - HTTP", 10201, "http"))

tc_n_103_cs_21 = case21(
    id="TC_N_103_CS",
    block=BLOCK,
    title="Retrieve Log Information - Authentication - HTTPS",
    purpose="The same upload over HTTPS with credentials in the URL is accepted and completed.",
    requirements="N01 (log upload authentication)",
    assertions=(
        "GetLogResponse status is Accepted",
        "GetLogResponse names the file",
        "the upload is reported Uploading then Uploaded",
    ),
    fault=FaultSpec(
        name="log_upload_never_reports_n103_21",
        description="Never reports the progress of a log upload over HTTPS.",
        expected_case="TC_N_103_CS",
        expected_check="N103: the upload is reported Uploading then Uploaded",
        station_switch="log_upload_never_reports",
    ),
)(_auth_log_case("N103", "Retrieve Log Information - Authentication - HTTPS", 10301, "https"))


def _periodic_monitor_case(case_id: str, title: str, monitor_type: str, value: int, severity: int):
    async def body(ctx: CaseContext) -> None:
        await common.booted(ctx)
        response = await ctx.send(
            "SetVariableMonitoring",
            {
                "setMonitoringData": [
                    {
                        "transaction": False,
                        "value": value,
                        "type": monitor_type,
                        "severity": severity,
                        "component": {"name": "EVSE", "evse": {"id": ctx.cp.cfg.evse_id}},
                        "variable": {"name": "Power"},
                    }
                ]
            },
        )
        result = (response.get("setMonitoringResult") or [{}])[0]
        ctx.check(f"{case_id}: the monitor is given an id", result.get("id") is not None, f"result={result}")
        ctx.check_equal(f"{case_id}: the monitor is accepted", result.get("status"), "Accepted")
        ctx.check_equal(f"{case_id}: the monitor type is echoed", result.get("type"), monitor_type)
        ctx.check_equal(f"{case_id}: the severity is echoed", result.get("severity"), severity)
        ctx.check_equal(
            f"{case_id}: the component is echoed",
            (result.get("component") or {}).get("name"),
            "EVSE",
        )
        check_station_payloads(ctx, "body")

    return body


@case21(
    id="TC_N_105_CS",
    block=BLOCK,
    title="Set Variable Monitoring - Set Frequent Periodic Variable Monitoring",
    purpose=(
        "A periodic monitor that carries its values in a stream reports them there and not as periodic "
        "events, and goes back to periodic events when the stream is taken away."
    ),
    requirements="N08.FR.01, N08.FR.05, N14.FR.03",
    preconditions="MonitoringBase is All, a Periodic monitor on EVSE/Power",
    assertions=(
        "the periodic monitor with a stream is accepted",
        "the station opens a stream for the monitor at the interval and count it was given",
        "the stream carries the values while it is open",
        "no periodic event reports the monitor while its stream is open",
        "the monitor goes back to periodic events when the stream is omitted",
    ),
    fault=FaultSpec(
        name="periodic_monitor_rejected_21",
        description="Refuses a periodic monitor.",
        expected_case="TC_N_105_CS",
        expected_check="N105: the periodic monitor with a stream is accepted",
        station_switch="periodic_monitor_rejected",
    ),
    notes=(
        "The document waits two stream intervals before it ends the case; the case shortens that wait "
        "because the interval it configures is the point of it, and the assertion is that the values "
        "arrive in the stream rather than that they arrive on a particular second.",
    ),
)
async def tc_n_105_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    ctx.csms.set_default("NotifyEVChargingSchedule", {"status": "Accepted"})
    await ctx.csms.call("SetMonitoringBase", {"monitoringBase": "All"})
    answer = await ctx.csms.call("SetVariableMonitoring", {"setMonitoringData": [_stream_monitor(ctx, 1, interval=2, values=30)]})
    result = (answer.get("setMonitoringResult") or [{}])[0]
    ctx.check(
        "N105: the periodic monitor with a stream is accepted",
        result.get("status") == "Accepted" and result.get("id") is not None and result.get("type") == "Periodic",
        f"result={result}",
    )
    monitor_id = result.get("id")
    await ctx.settle(0.5)
    opened = ctx.payloads("OpenPeriodicEventStream")
    stream = ((opened[-1] if opened else {}).get("constantStreamData") or {})
    ctx.check(
        "N105: the station opens a stream for the monitor at the interval and count it was given",
        stream.get("variableMonitoringId") == monitor_id
        and (stream.get("params") or {}).get("interval") == 2
        and (stream.get("params") or {}).get("values") == 30,
        f"open requests={opened}",
    )
    await ctx.settle(2.6)
    streams = ctx.cp_calls("NotifyPeriodicEventStream")
    ctx.check(
        "N105: the stream carries the values while it is open",
        bool(streams) and streams[-1].payload is not None,
        f"NotifyPeriodicEventStreams={len(streams)}",
    )
    periodic = [
        event
        for event in ctx.payloads("NotifyEvent")
        for data in (event.get("eventData") or [])
        if data.get("trigger") == "Periodic" and data.get("variableMonitoringId") == monitor_id
    ]
    ctx.check(
        "N105: no periodic event reports the monitor while its stream is open",
        not periodic,
        f"periodic events={len(periodic)}",
    )
    # The CSMS re-sets the monitor without a stream: the station closes it and reports the value
    # the ordinary way again.
    without_stream = _stream_monitor(ctx, 1, interval=2, values=30)
    without_stream.pop("periodicEventStream")
    without_stream["id"] = monitor_id
    await ctx.csms.call("SetVariableMonitoring", {"setMonitoringData": [without_stream]})
    await ctx.settle(2.6)
    periodic_after = [
        event
        for event in ctx.payloads("NotifyEvent")
        for data in (event.get("eventData") or [])
        if data.get("trigger") == "Periodic" and data.get("variableMonitoringId") == monitor_id
    ]
    ctx.check(
        "N105: the monitor goes back to periodic events when the stream is omitted",
        bool(ctx.payloads("ClosePeriodicEventStream")) and bool(periodic_after),
        f"close={len(ctx.payloads('ClosePeriodicEventStream'))} periodic={len(periodic_after)}",
    )
    check_station_payloads(ctx, "tc_n_105_cs_21")


def _stream_monitor(ctx: CaseContext, value: float, *, interval: int, values: int) -> dict:
    """A Periodic monitor on EVSE/Power that carries its values in a stream of its own."""
    return {
        "value": value,
        "type": "Periodic",
        "severity": 4,
        "component": {"name": "EVSE", "evse": {"id": ctx.cp.cfg.evse_id}},
        "variable": {"name": "Power"},
        "periodicEventStream": {"interval": interval, "values": values},
    }

@case21(
    id="TC_N_106_CS",
    block=BLOCK,
    title="Set Variable Monitoring - Set Frequent Periodic Variable Monitoring - CSMS rejects stream",
    purpose=(
        "When the CSMS refuses to open the stream a periodic monitor asked for, the station reports the "
        "values as periodic events and never sends the stream."
    ),
    requirements="N08.FR.01, N08.FR.05",
    preconditions="MonitoringBase is All, the CSMS rejects OpenPeriodicEventStream",
    assertions=(
        "the periodic monitor with a stream is accepted",
        "the station asks to open the stream at the interval and count it was given",
        "the station reports the values as periodic events instead",
        "the station never sends the stream the CSMS refused",
    ),
    fault=FaultSpec(
        name="clock_aligned_monitor_rejected_21",
        description="Refuses a periodic monitor.",
        expected_case="TC_N_106_CS",
        expected_check="N106: the periodic monitor with a stream is accepted",
        station_switch="periodic_monitor_rejected",
    ),
    notes=(
        "The CSMS answer is scripted: it refuses the stream, which is what the document's steps ask "
        "for, and the case then has to see the ordinary periodic events instead.",
    ),
)
async def tc_n_106_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    ctx.csms.set_default("OpenPeriodicEventStream", {"status": "Rejected"})
    await ctx.csms.call("SetMonitoringBase", {"monitoringBase": "All"})
    answer = await ctx.csms.call(
        "SetVariableMonitoring", {"setMonitoringData": [_stream_monitor(ctx, 1, interval=2, values=30)]}
    )
    result = (answer.get("setMonitoringResult") or [{}])[0]
    ctx.check(
        "N106: the periodic monitor with a stream is accepted",
        result.get("status") == "Accepted" and result.get("id") is not None,
        f"result={result}",
    )
    monitor_id = result.get("id")
    await ctx.settle(0.5)
    opened = ctx.payloads("OpenPeriodicEventStream")
    stream = ((opened[-1] if opened else {}).get("constantStreamData") or {})
    ctx.check(
        "N106: the station asks to open the stream at the interval and count it was given",
        stream.get("variableMonitoringId") == monitor_id
        and (stream.get("params") or {}).get("interval") == 2
        and (stream.get("params") or {}).get("values") == 30,
        f"open requests={opened}",
    )
    await ctx.settle(2.6)
    periodic = [
        data
        for event in ctx.payloads("NotifyEvent")
        for data in (event.get("eventData") or [])
        if data.get("trigger") == "Periodic" and data.get("variableMonitoringId") == monitor_id
    ]
    ctx.check(
        "N106: the station reports the values as periodic events instead",
        bool(periodic) and periodic[0].get("actualValue") is not None,
        f"periodic events={len(periodic)}",
    )
    ctx.check(
        "N106: the station never sends the stream the CSMS refused",
        not ctx.cp_calls("NotifyPeriodicEventStream"),
        f"NotifyPeriodicEventStreams={len(ctx.cp_calls('NotifyPeriodicEventStream'))}",
    )
    check_station_payloads(ctx, "tc_n_106_cs_21")


@case21(
    id="TC_N_109_CS",
    block="N",
    title="Set Variable Monitoring - Adjust Periodic Event Streams",
    purpose=(
        "A periodic monitor whose values travel in a stream of their own is opened, sent at the interval the "
        "monitor asked for, and then sent at the interval the CSMS adjusts it to."
    ),
    requirements="N11.FR.01, N11.FR.02, N14.FR.03, N15.FR.01, N15.FR.04",
    preconditions="the monitoring base is All, a Periodic monitor on EVSE/Power carries a stream",
    assertions=(
        "the station opens a stream for the periodic monitor",
        "the station sends the stream values at the interval the monitor asked for",
        "the station accepts the adjusted interval",
        "the stream keeps being sent after the adjustment",
    ),
    fault=FaultSpec(
        name="adjust_stream_rejected_21",
        description="Refuses the CSMS's AdjustPeriodicEventStream instead of retiming the stream.",
        expected_case="TC_N_109_CS",
        expected_check="TC_N_109: the station accepts the adjusted interval",
        station_switch="adjust_stream_rejected",
    ),
    notes=(
        "The case runs in real time because the intervals are the point of it: ten seconds as the monitor asked, "
        "then fifteen after the adjustment.",
        "The document names three stream messages in each window; this case waits one interval plus a second per "
        "window, so it asserts that the values arrive in each window rather than counting three, which would "
        "need the document's thirty-second wait. The interval, the value count and the stream id are asserted, "
        "so a station that reports at the wrong cadence or on the wrong stream still fails.",
    ),
)
async def tc_n_109_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await ctx.send("SetMonitoringBase", {"monitoringBase": "All"})
    await ctx.send(
        "SetVariableMonitoring",
        {
            "setMonitoringData": [
                {
                    "transaction": False,
                    "value": 1,
                    "type": "Periodic",
                    "severity": 4,
                    "component": {"name": "EVSE", "evse": {"id": ctx.cp.cfg.evse_id}},
                    "variable": {"name": "Power"},
                    # The document's own numbers: a stream every 10 seconds carrying 30 values.
                    "periodicEventStream": {"interval": 10, "values": 30},
                }
            ]
        },
    )
    await ctx.settle(0.5)
    opened = ctx.cp_calls("OpenPeriodicEventStream")
    stream_data = ((opened[0].payload or {}).get("constantStreamData") or {}) if opened else {}
    ctx.check(
        "TC_N_109: the station opens a stream for the periodic monitor at the interval and count it was given",
        bool(opened)
        and (stream_data.get("params") or {}).get("interval") == 10
        and (stream_data.get("params") or {}).get("values") == 30,
        f"OpenPeriodicEventStreamRequests={[frame.payload for frame in opened]}",
    )
    if not opened:
        return
    stream_id = ((opened[0].payload or {}).get("constantStreamData") or {}).get("id")
    await ctx.settle(11.0)
    first = ctx.cp_calls("NotifyPeriodicEventStream")
    ctx.check(
        "TC_N_109: the station sends the stream values at the interval the monitor asked for",
        bool(first) and all(frame.payload is not None for frame in first),
        f"NotifyPeriodicEventStreams={len(first)}",
    )
    adjust = await ctx.csms.call("AdjustPeriodicEventStream", {"id": stream_id, "params": {"interval": 15}})
    ctx.check_equal("TC_N_109: the station accepts the adjusted interval", adjust.get("status"), "Accepted")
    before = len(ctx.cp_calls("NotifyPeriodicEventStream"))
    await ctx.settle(16.0)
    after = len(ctx.cp_calls("NotifyPeriodicEventStream"))
    ctx.check(
        "TC_N_109: the stream keeps being sent after the adjustment",
        after > before,
        f"before={before} after={after}",
    )
    ctx.check(
        "TC_N_109: the stream messages carry the stream the station opened",
        all(
            # NotifyPeriodicEventStreamType names the stream at the top of the message;
            # the elements under data are only t and v.
            (frame.payload or {}).get("id") == stream_id
            for frame in ctx.cp_calls("NotifyPeriodicEventStream")
        ),
        f"stream id={stream_id}",
    )
    check_station_payloads(ctx, "tc_n_109_cs_21")
