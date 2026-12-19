"""OCPP 2.0.1 Edition 4 block I - Tariff and Cost, the part the driver sees.

These three cases are about the display, not about the money: the CSMS sends a
message or a running total, and the station has to put it in front of the EV
driver. There are three ways the CSMS can send one - a personal message with the
authorization answer, an updated personal message or a total cost with a
transaction event answer, and a CostUpdatedRequest during the session - and the
station has to show each of them.

What the driver sees is the station's own state, so the cases read it there as
well as checking the messages on the wire.
"""

from __future__ import annotations

from ..case import CaseContext, case
from ..faults import FaultSpec
from . import _common as common

BLOCK = "I"
DOC = "OCPP 2.0.1 Part 6, Edition 4 (2025-12-03)"

COST = "Cost: 1.00 EUR"
UPDATED = "Cost: 2.00 EUR"
FINAL = "Cost: 3.50 EUR"


def _i(case_id, title, purpose, requirements, assertions, fault, *, preconditions="", notes=""):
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


def _message(content: str) -> dict:
    return {"format": "ASCII", "content": content}


def _shown(ctx: CaseContext) -> dict:
    """What the station shows the driver, read from the station."""
    return dict(ctx.cp.driver_display)


def _started_event(ctx: CaseContext) -> dict:
    for event in common.tx_events(ctx):
        if event.get("eventType") == "Started":
            return event
    return {}


@_i(
    "TC_I_01_CS",
    "Show EV Driver running total cost during charging - costUpdatedRequest",
    "The station shows the personal message that comes with the authorization answer, the updated one that "
    "comes with a transaction event answer, and the running total a CostUpdatedRequest carries.",
    "I02.FR.02",
    (
        "the AuthorizeRequest carries the configured idToken",
        "the TransactionEventRequest carries triggerReason Authorized and eventType Started",
        "the station shows the personal message from the AuthorizeResponse",
        "the station shows the updated personal message from the TransactionEventResponse",
        "the station shows the running total from the CostUpdatedRequest",
        "CostUpdatedResponse is the response the document defines",
    ),
    FaultSpec(
        name="personal_message_not_displayed",
        description="Accepts the personal message in the AuthorizeResponse and shows the driver nothing.",
        expected_case="TC_I_01_CS",
        expected_check="I01: the station shows the personal message from the AuthorizeResponse",
    ),
    preconditions="the station supports Tariff Information",
)
async def run_i_01_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.ev_connected_pre_session(ctx)
    ctx.csms.set_default(
        "Authorize",
        {"idTokenInfo": {"status": "Accepted", "personalMessage": _message(COST)}},
    )
    ctx.csms.set_default("TransactionEvent", {"idTokenInfo": {"status": "Accepted"}})
    await common.authorized(ctx)
    authorize = ctx.cp_calls("Authorize")
    ctx.check(
        "I01: the AuthorizeRequest carries the configured idToken",
        bool(authorize) and (authorize[-1].payload or {}).get("idToken", {}).get("idToken") == ctx.cp.cfg.valid_id_token,
        f"AuthorizeRequest={authorize[-1].payload if authorize else None}",
    )
    ctx.check_equal(
        "I01: the station shows the personal message from the AuthorizeResponse", _shown(ctx).get("message"), COST
    )
    started = _started_event(ctx)
    ctx.check(
        "I01: the TransactionEventRequest carries triggerReason Authorized and eventType Started",
        started.get("triggerReason") == "Authorized",
        f"started={started.get('triggerReason')} events={[e.get('eventType') for e in common.tx_events(ctx)]}",
    )
    # The next transaction event is answered with an updated personal message, which is
    # the way the CSMS changes what the driver sees during the session.
    ctx.csms.set_default(
        "TransactionEvent",
        {"idTokenInfo": {"status": "Accepted"}, "updatedPersonalMessage": _message(UPDATED)},
    )
    await common.energy_transfer_started(ctx)
    ctx.check_equal(
        "I01: the station shows the updated personal message from the TransactionEventResponse",
        _shown(ctx).get("message"),
        UPDATED,
    )
    response = await ctx.send(
        "CostUpdated", {"totalCost": 2.5, "transactionId": ctx.cp.transaction.transaction_id}
    )
    ctx.check_schema(
        "CostUpdatedResponse", response, label="I01: CostUpdatedResponse is the response the document defines"
    )
    ctx.check_equal("I01: the station shows the running total from the CostUpdatedRequest", _shown(ctx).get("total_cost"), 2.5)


@_i(
    "TC_I_07_CS",
    "Show EV Driver running total cost during charging - transactionEventResponse",
    "The station shows the running total that comes with a transaction event answer, and the updated personal "
    "message that comes with it.",
    "I02.FR.02",
    (
        "the station shows the updated personal message from the TransactionEventResponse",
        "the station shows the running total from the TransactionEventResponse",
    ),
    FaultSpec(
        name="transaction_cost_not_displayed",
        description="Accepts the total cost in a TransactionEventResponse and shows the driver nothing.",
        expected_case="TC_I_07_CS",
        expected_check="I07: the station shows the running total from the TransactionEventResponse",
    ),
    preconditions="the station supports Tariff Information",
    notes="The document's step 8 puts the total cost in a TransactionEventRequest the test system sends, "
    "which the CSMS never sends: the total cost is the CSMS's answer to a transaction event. The case "
    "sends it where the message set has it, in the TransactionEventResponse.",
)
async def run_i_07_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.ev_connected_pre_session(ctx)
    ctx.csms.set_default(
        "TransactionEvent",
        {
            "idTokenInfo": {"status": "Accepted"},
            "updatedPersonalMessage": _message(UPDATED),
            "totalCost": 4.25,
        },
    )
    await common.authorized(ctx)
    await common.energy_transfer_started(ctx)
    ctx.check_equal(
        "I07: the station shows the updated personal message from the TransactionEventResponse",
        _shown(ctx).get("message"),
        UPDATED,
    )
    ctx.check_equal(
        "I07: the station shows the running total from the TransactionEventResponse", _shown(ctx).get("total_cost"), 4.25
    )


@_i(
    "TC_I_02_CS",
    "Show EV Driver Final Total Cost After Charging",
    "When the transaction ends, the station shows the final total cost the CSMS answers the last transaction "
    "event with.",
    "I03.FR.01, I03.FR.03",
    (
        "the transaction ends with a TransactionEventRequest eventType Ended",
        "the station shows the final total cost from the TransactionEventResponse",
        "the station shows the same final total cost after the cable is removed",
    ),
    FaultSpec(
        name="final_cost_not_displayed",
        description="Ends the transaction and shows no final total cost to the driver.",
        expected_case="TC_I_02_CS",
        expected_check="I02: the station shows the final total cost from the TransactionEventResponse",
    ),
    preconditions="the station supports Tariff Information",
)
async def run_i_02_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    ctx.csms.set_default(
        "TransactionEvent",
        {"idTokenInfo": {"status": "Accepted"}, "totalCost": 3.5},
    )
    await common.stop_authorized(ctx)
    ended = [e for e in common.tx_events(ctx) if e.get("eventType") == "Ended"]
    ctx.check(
        "I02: the transaction ends with a TransactionEventRequest eventType Ended",
        bool(ended),
        f"eventTypes={[e.get('eventType') for e in common.tx_events(ctx)]}",
    )
    ctx.check_equal(
        "I02: the station shows the final total cost from the TransactionEventResponse", _shown(ctx).get("total_cost"), 3.5
    )
    await common.ev_disconnected(ctx)
    ctx.check_equal(
        "I02: the station shows the same final total cost after the cable is removed", _shown(ctx).get("total_cost"), 3.5
    )
