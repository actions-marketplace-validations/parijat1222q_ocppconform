"""Part 6 block P - Data transfer and custom data (charge-point side)."""

from __future__ import annotations

from ..case import CaseContext, case
from ..faults import FaultSpec
from . import _common as common

BLOCK = "P"
DOC = "Part 6 (2023-06-30)"


@case(
    id="TC_P_01_CS",
    block=BLOCK,
    table="Table 229",
    title="Data Transfer to the Charging Station - Unknown VendorId / Unknown MessageId",
    part6=f"{DOC} Table 229, TC_P_01_CS",
    purpose="A vendor the station does not implement is refused with one of the Unknown/Rejected statuses.",
    requirements="P01.FR.05, P01.FR.06",
    assertions=("DataTransferResponse status is UnknownVendorId, UnknownMessageId or Rejected",),
    fault=FaultSpec(
        name="unknown_vendor_data_transfer_accepted",
        description="Accepts a DataTransfer for a vendor it does not implement.",
        expected_case="TC_P_01_CS",
        expected_check="DataTransferResponse status is UnknownVendorId, UnknownMessageId or Rejected",
    ),
)
async def tc_p_01_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await ctx.send("DataTransfer", {"vendorId": "org.openchargealliance.octt", "messageId": "test"})
    ctx.check_in(
        "DataTransferResponse status is UnknownVendorId, UnknownMessageId or Rejected",
        response.get("status"),
        ("UnknownVendorId", "UnknownMessageId", "Rejected"),
    )


@case(
    id="TC_P_03_CS",
    block=BLOCK,
    table="Table 230",
    title="CustomData - Receive custom data",
    part6=f"{DOC} Table 230, TC_P_03_CS",
    purpose="A value written with SetVariables can be read back with GetVariables.",
    requirements="N/a",
    assertions=(
        "SetVariablesResponse reports Accepted for OfflineThreshold",
        "GetVariablesResponse returns 200 for OfflineThreshold",
    ),
    fault=FaultSpec(
        name="custom_data_not_stored",
        description="Accepts SetVariables but does not store the value.",
        expected_case="TC_P_03_CS",
        expected_check="GetVariablesResponse returns 200 for OfflineThreshold",
    ),
)
async def tc_p_03_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    set_response = await ctx.send(
        "SetVariables",
        {
            "setVariableData": [
                {
                    "attributeValue": "200",
                    "attributeType": "Actual",
                    "component": {"name": "OCPPCommCtrlr"},
                    "variable": {"name": "OfflineThreshold"},
                }
            ]
        },
    )
    results = set_response.get("setVariableResult") or [{}]
    ctx.check_equal("SetVariablesResponse reports Accepted for OfflineThreshold", results[0].get("attributeStatus"), "Accepted")
    get_response = await ctx.send(
        "GetVariables",
        {
            "getVariableData": [
                {
                    "attributeType": "Actual",
                    "component": {"name": "OCPPCommCtrlr"},
                    "variable": {"name": "OfflineThreshold"},
                }
            ]
        },
    )
    got = (get_response.get("getVariableResult") or [{}])[0]
    ctx.check_equal("GetVariablesResponse returns 200 for OfflineThreshold", got.get("attributeValue"), "200")
