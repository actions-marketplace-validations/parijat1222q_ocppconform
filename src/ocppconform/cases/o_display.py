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


@case(
    id="TC_O_05_CS",
    block=BLOCK,
    table="Table 234",
    title="Clear Display Message - Unknown Key",
    part6=f"{DOC} Table 234, TC_O_05_CS",
    purpose="Clearing a message the station does not hold answers Unknown.",
    requirements="O05.FR.02",
    assertions=("ClearDisplayMessageResponse status is Unknown",),
    fault=FaultSpec(
        name="clear_unknown_display_message_accepted",
        description="Answers Accepted for a display message id it does not hold.",
        expected_case="TC_O_05_CS",
        expected_check="O05: ClearDisplayMessageResponse status is Unknown",
    ),
)
async def run_o_05_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await ctx.send("ClearDisplayMessage", {"id": 4242})
    ctx.check_equal("O05: ClearDisplayMessageResponse status is Unknown", response.get("status"), "Unknown")


@case(
    id="TC_O_06_CS",
    block=BLOCK,
    table="Table 231",
    title="Set Display Message - Specific transaction - Success",
    part6=f"{DOC} Table 231, TC_O_06_CS",
    purpose="A message tied to a transaction is accepted and shown while that transaction runs.",
    requirements="O02.FR.02, O02.FR.14",
    preconditions="a transaction is in energy transfer",
    assertions=(
        "SetDisplayMessageResponse status is Accepted",
        "the station keeps the message with its transaction id",
        "the driver display shows the message",
    ),
    fault=FaultSpec(
        name="display_message_transaction_ignored",
        description="Drops the transaction id from an installed display message.",
        expected_case="TC_O_06_CS",
        expected_check="O06: the station keeps the message with its transaction id",
    ),
)
async def run_o_06_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    transaction_id = ctx.cp.transaction.transaction_id
    message = _message(6, "Normal", "Charging in progress")
    message["transactionId"] = transaction_id
    response = await ctx.send("SetDisplayMessage", {"message": message})
    ctx.check_equal("O06: SetDisplayMessageResponse status is Accepted", response.get("status"), "Accepted")
    stored = ctx.cp.display_messages.get(6) or {}
    ctx.check_equal(
        "O06: the station keeps the message with its transaction id", stored.get("transactionId"), transaction_id
    )
    ctx.check(
        "O06: the driver display shows the message",
        ctx.cp.driver_display.get("message") == "Charging in progress",
        f"display={ctx.cp.driver_display}",
    )


@case(
    id="TC_O_07_CS",
    block=BLOCK,
    table="Table 233",
    title="Get a Specific Display Message - Id",
    part6=f"{DOC} Table 233, TC_O_07_CS",
    purpose="A request that names one id reports that message and no other.",
    requirements="O04.FR.01, O04.FR.03, O04.FR.04, O04.FR.05, O04.FR.06",
    assertions=(
        "GetDisplayMessagesResponse status is Accepted",
        "only the requested message is reported",
    ),
    fault=FaultSpec(
        name="get_display_messages_ignores_id",
        description="Reports every message although the request names one id.",
        expected_case="TC_O_07_CS",
        expected_check="O07: only the requested message is reported",
    ),
)
async def run_o_07_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _installed(ctx, 1)
    await _installed(ctx, 2)
    response = await ctx.send("GetDisplayMessages", {"requestId": 107, "id": [2]})
    ctx.check_equal("O07: GetDisplayMessagesResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.3)
    messages = [message for report in _notified(ctx, 107) for message in report.get("messageInfo") or []]
    ctx.check(
        "O07: only the requested message is reported",
        [message.get("id") for message in messages] == [2],
        f"ids={[message.get('id') for message in messages]}",
    )


@case(
    id="TC_O_08_CS",
    block=BLOCK,
    table="Table 233",
    title="Get a Specific Display Message - Priority",
    part6=f"{DOC} Table 233, TC_O_08_CS",
    purpose="A request that names a priority reports the messages of that priority and no other.",
    requirements="O04.FR.01, O04.FR.03, O04.FR.04, O04.FR.05, O04.FR.06",
    assertions=(
        "GetDisplayMessagesResponse status is Accepted",
        "only the messages of the requested priority are reported",
    ),
    fault=FaultSpec(
        name="get_display_messages_ignores_priority",
        description="Reports every message although the request names a priority.",
        expected_case="TC_O_08_CS",
        expected_check="O08: only the messages of the requested priority are reported",
    ),
)
async def run_o_08_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    for message_id, priority in ((1, "Normal"), (2, "InFront"), (3, "Normal")):
        response = await ctx.send(
            "SetDisplayMessage", {"message": _message(message_id, priority, f"message {message_id}")}
        )
        ctx.check_equal(f"setup: message {message_id} is accepted", response.get("status"), "Accepted")
    response = await ctx.send("GetDisplayMessages", {"requestId": 108, "priority": ["Normal"]})
    ctx.check_equal("O08: GetDisplayMessagesResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.3)
    messages = [message for report in _notified(ctx, 108) for message in report.get("messageInfo") or []]
    ids = sorted(message.get("id") for message in messages)
    ctx.check(
        "O08: only the messages of the requested priority are reported", ids == [1, 3], f"ids={ids}"
    )


@case(
    id="TC_O_09_CS",
    block=BLOCK,
    table="Table 233",
    title="Get a Specific Display Message - State",
    part6=f"{DOC} Table 233, TC_O_09_CS",
    purpose="A request that names a message state reports the messages in that state and no other.",
    requirements="O04.FR.01, O04.FR.03, O04.FR.04, O04.FR.05, O04.FR.06",
    assertions=(
        "GetDisplayMessagesResponse status is Accepted",
        "only the messages in the requested state are reported",
    ),
    fault=FaultSpec(
        name="get_display_messages_ignores_state",
        description="Reports every message although the request names a state.",
        expected_case="TC_O_09_CS",
        expected_check="O09: only the messages in the requested state are reported",
    ),
)
async def run_o_09_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    for message_id, state in ((1, "Charging"), (2, "Faulted")):
        message = _message(message_id, "Normal", f"message {message_id}")
        message["state"] = state
        response = await ctx.send("SetDisplayMessage", {"message": message})
        ctx.check_equal(f"setup: message {message_id} is accepted", response.get("status"), "Accepted")
    response = await ctx.send("GetDisplayMessages", {"requestId": 109, "state": ["Faulted"]})
    ctx.check_equal("O09: GetDisplayMessagesResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.3)
    messages = [message for report in _notified(ctx, 109) for message in report.get("messageInfo") or []]
    ids = [message.get("id") for message in messages]
    ctx.check("O09: only the messages in the requested state are reported", ids == [2], f"ids={ids}")


@case(
    id="TC_O_10_CS",
    block=BLOCK,
    table="Table 231",
    title="Set Display Message - Specific transaction - UnknownTransaction",
    part6=f"{DOC} Table 231, TC_O_10_CS",
    purpose="A message for a transaction the station is not running is refused.",
    requirements="O02.FR.01",
    assertions=("SetDisplayMessageResponse status is Rejected", "the station holds no such message"),
    fault=FaultSpec(
        name="display_message_unknown_transaction_accepted",
        description="Accepts a display message for a transaction it is not running.",
        expected_case="TC_O_10_CS",
        expected_check="O10: SetDisplayMessageResponse status is Rejected",
    ),
)
async def run_o_10_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    message = _message(10, "Normal", "Not yours")
    message["transactionId"] = "unknown-transaction-10"
    response = await ctx.send("SetDisplayMessage", {"message": message})
    ctx.check_equal("O10: SetDisplayMessageResponse status is Rejected", response.get("status"), "Rejected")
    ctx.check("O10: the station holds no such message", 10 not in ctx.cp.display_messages, f"held={sorted(ctx.cp.display_messages)}")


@case(
    id="TC_O_11_CS",
    block=BLOCK,
    table="Table 233",
    title="Get a Specific Display Message - Unknown parameters",
    part6=f"{DOC} Table 233, TC_O_11_CS",
    purpose="A request for an id the station does not hold answers Unknown.",
    requirements="O04.FR.02",
    assertions=("GetDisplayMessagesResponse status is Unknown", "no message is reported"),
    fault=FaultSpec(
        name="get_unknown_display_message_accepted",
        description="Answers Accepted for a display message id it does not hold.",
        expected_case="TC_O_11_CS",
        expected_check="O11: GetDisplayMessagesResponse status is Unknown",
    ),
)
async def run_o_11_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _installed(ctx, 1)
    response = await ctx.send("GetDisplayMessages", {"requestId": 111, "id": [999]})
    ctx.check_equal("O11: GetDisplayMessagesResponse status is Unknown", response.get("status"), "Unknown")
    await ctx.settle(0.2)
    ctx.check("O11: no message is reported", not _notified(ctx, 111), f"reports={_notified(ctx, 111)}")


@case(
    id="TC_O_12_CS",
    block=BLOCK,
    table="Table 235",
    title="Set Display Message - Replace DisplayMessage",
    part6=f"{DOC} Table 235, TC_O_12_CS",
    purpose="A message with an id the station already holds replaces it.",
    requirements="O06.FR.01",
    assertions=(
        "the replacement is accepted",
        "the station holds the new content under that id",
    ),
    fault=FaultSpec(
        name="display_message_replace_appends",
        description="Keeps the old message when a replacement with the same id arrives.",
        expected_case="TC_O_12_CS",
        expected_check="O12: the station holds the new content",
    ),
)
async def run_o_12_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _installed(ctx, 1)
    replacement = _message(1, "Normal", "The message was replaced")
    response = await ctx.send("SetDisplayMessage", {"message": replacement})
    ctx.check_equal("O12: the replacement is accepted", response.get("status"), "Accepted")
    stored = ctx.cp.display_messages.get(1) or {}
    ctx.check_equal(
        "O12: the station holds the new content", (stored.get("message") or {}).get("content"), "The message was replaced"
    )
