"""OCPP 2.1 block N - diagnostics, the cases 2.1 added.

The 2.0.1 list carries the diagnostics cases this station already answers; 2.1
adds the data-collector log and the customer-information variants.
"""

from __future__ import annotations

from ..case import CaseContext
from ..cases import _common as common
from ..faults import FaultSpec
from . import case21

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

    return body


tc_n_105_cs_21 = case21(
    id="TC_N_105_CS",
    block=BLOCK,
    title="Set Variable Monitoring - Set Frequent Periodic Variable Monitoring",
    purpose="A one-second periodic monitor is accepted and the station echoes what it was asked for.",
    requirements="N05 (periodic monitoring)",
    assertions=(
        "the monitor is given an id",
        "the monitor is accepted",
        "the monitor type is echoed",
        "the severity is echoed",
        "the component is echoed",
    ),
    fault=FaultSpec(
        name="periodic_monitor_rejected_21",
        description="Refuses a periodic monitor.",
        expected_case="TC_N_105_CS",
        expected_check="N105: the monitor is accepted",
        station_switch="periodic_monitor_rejected",
    ),
)(_periodic_monitor_case("N105", "frequent periodic", "Periodic", 1, 5))

tc_n_106_cs_21 = case21(
    id="TC_N_106_CS",
    block=BLOCK,
    title="Set Variable Monitoring - Set Frequent Periodic Variable Monitoring (clock aligned)",
    purpose="A clock-aligned periodic monitor is accepted and the station echoes what it was asked for.",
    requirements="N05 (periodic monitoring)",
    assertions=(
        "the monitor is given an id",
        "the monitor is accepted",
        "the monitor type is echoed",
        "the severity is echoed",
        "the component is echoed",
    ),
    fault=FaultSpec(
        name="clock_aligned_monitor_rejected_21",
        description="Refuses a clock-aligned periodic monitor.",
        expected_case="TC_N_106_CS",
        expected_check="N106: the monitor is accepted",
        station_switch="periodic_monitor_rejected",
    ),
)(_periodic_monitor_case("N106", "clock aligned periodic", "PeriodicClockAligned", 900, 5))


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
        "then fifteen after the adjustment."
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
                    "periodicEventStream": {"interval": 10, "values": 1},
                }
            ]
        },
    )
    await ctx.settle(0.5)
    opened = ctx.cp_calls("OpenPeriodicEventStream")
    ctx.check(
        "TC_N_109: the station opens a stream for the periodic monitor",
        bool(opened),
        f"OpenPeriodicEventStreamRequests={[frame.payload for frame in opened]}",
    )
    if not opened:
        return
    stream_id = ((opened[0].payload or {}).get("constantStreamData") or {}).get("id")
    await ctx.settle(11.0)
    first = ctx.cp_calls("NotifyPeriodicEventStream")
    ctx.check(
        "TC_N_109: the station sends the stream values at the interval the monitor asked for",
        bool(first),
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
