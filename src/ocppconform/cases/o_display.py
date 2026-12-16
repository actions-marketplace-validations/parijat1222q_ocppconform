"""Part 6 block O - Display message (charge-point side).

The CSMS installs messages on the station's display, asks which ones are
installed, and removes them. A message carries a priority, an optional display
component, an optional validity window and, when it belongs to a transaction, a
transaction id. The station keeps them in ``display_messages`` by id.
"""

from __future__ import annotations

from ..case import CaseContext, case
from ..faults import FaultSpec
from . import _common as common

BLOCK = "O"
DOC = "OCPP 2.0.1 Part 6, Edition 4 (2025-12-03)"


def _message(message_id: int = 1, priority: str = "Normal", content: str = "Welcome") -> dict:
    return {
        "id": message_id,
        "priority": priority,
        "message": {"format": "ASCII", "content": content},
    }


async def _installed(ctx: CaseContext, message_id: int = 1) -> None:
    """Memory State: one display message is installed."""
    response = await ctx.send("SetDisplayMessage", {"message": _message(message_id)})
    ctx.check_equal(f"setup: display message {message_id} is accepted", response.get("status"), "Accepted")


def _notified(ctx: CaseContext, request_id: int) -> list[dict]:
    return [
        frame.payload or {}
        for frame in ctx.cp_calls("NotifyDisplayMessages")
        if (frame.payload or {}).get("requestId") == request_id
    ]


@case(
    id="TC_O_01_CS",
    block=BLOCK,
    table="Table 231",
    title="Set Display Message - Success",
    part6=f"{DOC} Table 231, TC_O_01_CS",
    purpose="A message the CSMS installs can be read back with its priority and content.",
    requirements="O01.FR.12",
    assertions=(
        "SetDisplayMessageResponse status is Accepted",
        "GetDisplayMessagesResponse status is Accepted",
        "NotifyDisplayMessages carries the message with its priority and content",
    ),
    fault=FaultSpec(
        name="display_message_not_stored",
        description="Accepts a display message without keeping it.",
        expected_case="TC_O_01_CS",
        expected_check="O01: the message is reported back",
    ),
)
async def run_o_01_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    set_response = await ctx.send("SetDisplayMessage", {"message": _message(1, "Normal", "Welcome")})
    ctx.check_equal("O01: SetDisplayMessageResponse status is Accepted", set_response.get("status"), "Accepted")
    get_response = await ctx.send("GetDisplayMessages", {"requestId": 101, "id": [1]})
    ctx.check_equal(
        "O01: GetDisplayMessagesResponse status is Accepted", get_response.get("status"), "Accepted"
    )
    await ctx.settle(0.3)
    reports = _notified(ctx, 101)
    messages = [message for report in reports for message in report.get("messageInfo") or []]
    ctx.check(
        "O01: the message is reported back",
        any(
            message.get("id") == 1
            and message.get("priority") == "Normal"
            and (message.get("message") or {}).get("content") == "Welcome"
            for message in messages
        ),
        f"messages={messages}",
    )


@case(
    id="TC_O_02_CS",
    block=BLOCK,
    table="Table 232",
    title="Get all Display Messages - Success",
    part6=f"{DOC} Table 232, TC_O_02_CS",
    purpose="A request without criteria reports every installed message.",
    requirements="O03.FR.01, O03.FR.02, O03.FR.03, O03.FR.04, O03.FR.05",
    assertions=(
        "GetDisplayMessagesResponse status is Accepted",
        "NotifyDisplayMessages carries every installed message",
    ),
    fault=FaultSpec(
        name="display_messages_not_reported",
        description="Accepts GetDisplayMessages and never reports the messages.",
        expected_case="TC_O_02_CS",
        expected_check="O02: both messages are reported",
    ),
)
async def run_o_02_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _installed(ctx, 1)
    await _installed(ctx, 2)
    response = await ctx.send("GetDisplayMessages", {"requestId": 102})
    ctx.check_equal(
        "O02: GetDisplayMessagesResponse status is Accepted", response.get("status"), "Accepted"
    )
    await ctx.settle(0.3)
    messages = [message for report in _notified(ctx, 102) for message in report.get("messageInfo") or []]
    ids = sorted(message.get("id") for message in messages)
    ctx.check("O02: both messages are reported", ids == [1, 2], f"ids={ids}")


@case(
    id="TC_O_03_CS",
    block=BLOCK,
    table="Table 232",
    title="Get all Display Messages - No DisplayMessages configured",
    part6=f"{DOC} Table 232, TC_O_03_CS",
    purpose="A request when nothing is installed answers Unknown and reports nothing.",
    requirements="O03.FR.06",
    assertions=("GetDisplayMessagesResponse status is Unknown", "no message is reported"),
    fault=FaultSpec(
        name="get_display_messages_always_accepted",
        description="Answers Accepted when the station holds no display message.",
        expected_case="TC_O_03_CS",
        expected_check="O03: GetDisplayMessagesResponse status is Unknown",
    ),
)
async def run_o_03_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await ctx.send("GetDisplayMessages", {"requestId": 103})
    ctx.check_equal("O03: GetDisplayMessagesResponse status is Unknown", response.get("status"), "Unknown")
    await ctx.settle(0.2)
    ctx.check(
        "O03: no message is reported",
        not _notified(ctx, 103),
        f"reports={_notified(ctx, 103)}",
    )


@case(
    id="TC_O_04_CS",
    block=BLOCK,
    table="Table 234",
    title="Clear Display Message - Success",
    part6=f"{DOC} Table 234, TC_O_04_CS",
    purpose="A cleared message is gone: the next request for it answers Unknown.",
    requirements="O05.FR.01",
    assertions=("ClearDisplayMessageResponse status is Accepted", "the next request for it answers Unknown"),
    fault=FaultSpec(
        name="clear_display_message_ignored",
        description="Accepts ClearDisplayMessage and keeps the message.",
        expected_case="TC_O_04_CS",
        expected_check="O04: the cleared message is no longer reported",
    ),
)
async def run_o_04_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _installed(ctx, 1)
    cleared = await ctx.send("ClearDisplayMessage", {"id": 1})
    ctx.check_equal("O04: ClearDisplayMessageResponse status is Accepted", cleared.get("status"), "Accepted")
    response = await ctx.send("GetDisplayMessages", {"requestId": 104, "id": [1]})
    ctx.check_equal(
        "O04: the cleared message is no longer reported", response.get("status"), "Unknown"
    )
