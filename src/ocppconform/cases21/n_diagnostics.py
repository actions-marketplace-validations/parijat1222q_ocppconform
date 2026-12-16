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
