"""OCPP 2.1 block Q - bidirectional power transfer (V2X).

V2X is the part of 2.1 that 2.0.1 does not have at all: the station can discharge
as well as charge, the EV asks for an energy transfer type that says so, and the
charging schedule carries an operation mode (CentralSetpoint and the other
dynamic modes) instead of a plain limit. The cases here are the mandatory block
Q and the V2X side of block K.
"""

from __future__ import annotations

from ..case import CaseContext
from ..cases import _common as common
from ..faults import FaultSpec
from . import case21

BLOCK = "Q"


@case21(
    id="TC_K_101_CS",
    block="K",
    title="Set Charging Profile - Change operation mode",
    purpose="A profile that changes the operation mode reaches the CSMS on the running transaction.",
    requirements="K01.FR.110",
    preconditions="V2XChargingCtrlr.SupportedOperationModes holds more than one mode",
    assertions=(
        "SetChargingProfileResponse status is Accepted",
        "a TransactionEvent Updated follows with triggerReason OperationModeChanged",
        "transactionInfo.operationMode carries the new mode",
    ),
    fault=FaultSpec(
        name="operation_mode_change_not_reported_21",
        description="Changes the operation mode without telling the CSMS.",
        expected_case="TC_K_101_CS",
        expected_check="K101: a TransactionEvent Updated follows with triggerReason OperationModeChanged",
        station_switch="operation_mode_change_not_reported",
    ),
)
async def tc_k_101_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    seen = len(ctx.payloads("TransactionEvent"))
    response = await ctx.send(
        "SetChargingProfile",
        {
            "evseId": ctx.cp.cfg.evse_id,
            "chargingProfile": {
                "id": 101,
                "stackLevel": 0,
                "chargingProfilePurpose": "TxProfile",
                "chargingProfileKind": "Relative",
                "transactionId": ctx.cp.transaction.transaction_id,
                "chargingSchedule": {
                    "id": 1,
                    "chargingRateUnit": "A",
                    "chargingSchedulePeriod": [
                        {"startPeriod": 0, "limit": 6.0, "numberPhases": 3, "operationMode": "CentralSetpoint"}
                    ],
                },
            },
        },
    )
    ctx.check_equal("K101: SetChargingProfileResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.4)
    updates = [
        payload
        for payload in ctx.payloads("TransactionEvent")[seen:]
        if payload.get("triggerReason") == "OperationModeChanged"
    ]
    ctx.check(
        "K101: a TransactionEvent Updated follows with triggerReason OperationModeChanged",
        bool(updates) and all(payload.get("eventType") == "Updated" for payload in updates),
        f"events={[(p.get('eventType'), p.get('triggerReason')) for p in ctx.payloads('TransactionEvent')[seen:]]}",
    )
    ctx.check_equal(
        "K101: transactionInfo.operationMode carries the new mode",
        (updates[0].get("transactionInfo") or {}).get("operationMode") if updates else None,
        "CentralSetpoint",
    )
