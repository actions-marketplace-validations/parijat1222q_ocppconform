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
