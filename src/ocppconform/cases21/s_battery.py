"""OCPP 2.1 block S - Battery swapping (charge-point side).

The station is asked for a swap and answers with the batteries it actually has; a swap
it cannot make is refused with the reason the document names.
"""

from __future__ import annotations

from dataclasses import replace

from ..case import CaseContext
from ..cases import _common as common
from ..faults import FaultSpec
from . import case21

BLOCK = "S"


@case21(
    id="TC_S_102_CS",
    block=BLOCK,
    title="Battery swap - no battery available",
    purpose=(
        "A station that has no charged battery refuses the swap the CSMS asked for and says why."
    ),
    requirements="S01.FR.02",
    preconditions="BatterySwapCtrlr.Available is true, no battery is available for swapping",
    assertions=(
        "the swap is rejected",
        "the refusal names the missing battery",
        "the station reports no swap",
    ),
    fault=FaultSpec(
        name="battery_swap_accepted_without_battery_21",
        description="Accepts a swap it has no battery for.",
        expected_case="TC_S_102_CS",
        expected_check="TC_S_102: the swap is rejected",
        station_switch="battery_swap_accepted_without_battery",
    ),
    configure=lambda config: replace(config, battery_swapping=True, batteries_available=0),
    notes=(
        "The station's stock of charged batteries is configuration: the document's precondition is that not "
        "enough batteries are available, so the case gives the station none rather than asserting a constant."
    ),
)
async def tc_s_102_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    answer = await ctx.csms.call(
        "RequestBatterySwap",
        {"requestId": 10201, "idToken": {"idToken": ctx.cp.cfg.valid_id_token, "type": "ISO14443"}},
    )
    ctx.check_equal("TC_S_102: the swap is rejected", (answer or {}).get("status"), "Rejected")
    ctx.check_equal(
        "TC_S_102: the refusal names the missing battery",
        ((answer or {}).get("statusInfo") or {}).get("reasonCode"),
        "NoBatteryAvailable",
    )
    await ctx.settle(0.2)
    ctx.check(
        "TC_S_102: the station reports no swap",
        not ctx.cp_calls("BatterySwap"),
        f"swaps={len(ctx.cp_calls('BatterySwap'))}",
    )


@case21(
    id="TC_S_104_CS",
    block="S",
    title="Battery Swap - Charging - Variables validation",
    purpose=(
        "The station reports the battery swap settings in its inventory and refuses a target state of charge above "
        "the maximum, or a maximum below the target."
    ),
    requirements="S01.FR.01, S01.FR.02",
    preconditions="BatterySwapCtrlr.Available is true, TargetSoc 80, MaxSoc 90",
    assertions=(
        "the full inventory report is accepted",
        "the report carries the transaction settings",
        "a target above the maximum is refused",
        "a maximum below the target is refused",
        "a target below the maximum is accepted",
        "a maximum equal to the target is accepted",
    ),
    fault=FaultSpec(
        name="battery_soc_limits_ignored_21",
        description="Takes a battery state-of-charge setting that contradicts the other one.",
        expected_case="TC_S_104_CS",
        expected_check="TC_S_104: a target above the maximum is refused",
        station_switch="battery_soc_limits_ignored",
    ),
)
async def tc_s_104_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    model = ctx.cp.device_model
    model.set_value("BatterySwapCtrlr", "TargetSoc", "80")
    model.set_value("BatterySwapCtrlr", "MaxSoc", "90")
    answer = await ctx.csms.call("GetBaseReport", {"requestId": 5, "reportBase": "FullInventory"})
    ctx.check_equal("TC_S_104: the full inventory report is accepted", answer.get("status"), "Accepted")
    await ctx.settle(0.8)
    reports = ctx.payloads("NotifyReport")
    components = {
        (entry.get("component") or {}).get("name")
        for payload in reports
        for entry in payload.get("reportData") or []
    }
    ctx.check(
        "TC_S_104: the report carries the transaction settings",
        "TxCtrlr" in components and "BatterySwapCtrlr" in components,
        f"components={sorted(components)}",
    )

    async def set_variable(name: str, value: str) -> str:
        reply = await ctx.csms.call(
            "SetVariables",
            {
                "setVariableData": [
                    {
                        "component": {"name": "BatterySwapCtrlr"},
                        "variable": {"name": name},
                        "attributeValue": value,
                    }
                ]
            },
        )
        return str(((reply.get("setVariableResult") or [{}])[0]).get("attributeStatus"))

    ctx.check_equal(
        "TC_S_104: a target above the maximum is refused", await set_variable("TargetSoc", "91"), "Rejected"
    )
    ctx.check_equal(
        "TC_S_104: a maximum below the target is refused", await set_variable("MaxSoc", "79"), "Rejected"
    )
    ctx.check_equal(
        "TC_S_104: a target below the maximum is accepted", await set_variable("TargetSoc", "79"), "Accepted"
    )
    ctx.check_equal(
        "TC_S_104: a maximum equal to the target is accepted", await set_variable("MaxSoc", "79"), "Accepted"
    )
