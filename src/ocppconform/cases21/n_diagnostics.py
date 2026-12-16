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
