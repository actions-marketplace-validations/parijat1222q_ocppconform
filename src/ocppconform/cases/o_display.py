"""Part 6 block O - Display message (charge-point side).

The CSMS installs messages on the station's display, asks which ones are
installed, and removes them. A message carries a priority, an optional display
component, an optional validity window and, when it belongs to a transaction, a
transaction id. The station keeps them in ``display_messages`` by id.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone

from ..case import CaseContext, case
from ..faults import FaultSpec
from . import _common as common

BLOCK = "O"
DOC = "OCPP 2.0.1 Part 6, Edition 4 (2025-12-03)"



def _normal_priority(ctx) -> str:
    """The display priority this list calls "normal".

    The message schema names it NormalCycle, in both editions, and a station's own
    capability list says which priorities it supports: the first one that is neither
    AlwaysFront nor InFront is the one a normal message goes out with.
    """
    for name in ctx.cp.cfg.display_priorities:
        if name not in ("AlwaysFront", "InFront"):
            return name
    return "NormalCycle"

def _message(message_id: int = 1, priority: str = "", content: str = "Welcome", ctx=None) -> dict:
    return {
        "id": message_id,
        "priority": priority or _normal_priority(ctx),
        "message": {"format": "ASCII", "content": content},
    }


async def _installed(ctx: CaseContext, message_id: int = 1) -> None:
    """Memory State: one display message is installed."""
    response = await ctx.send("SetDisplayMessage", {"message": _message(message_id, ctx=ctx)})
    ctx.check_equal(f"setup: display message {message_id} is accepted", response.get("status"), "Accepted")


async def _held(ctx: CaseContext) -> dict[int, dict]:
    """The display messages the station holds, read the way this run can read them.

    The suite's own station keeps them in ``display_messages``. A charge point under test
    in external mode is somebody else's memory, so the CSMS asks it with
    GetDisplayMessages and reads the NotifyDisplayMessages that answers. Both readings
    answer the same question, so the assertion over them does not change.
    """
    if getattr(ctx.cp, "external", False):
        return await ctx.cp.reported_display_messages()
    return ctx.cp.display_messages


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
    set_response = await ctx.send("SetDisplayMessage", {"message": _message(1, _normal_priority(ctx), "Welcome")})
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
            and message.get("priority") == _normal_priority(ctx)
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
    message = _message(6, _normal_priority(ctx), "Charging in progress")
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
    for message_id, priority in ((1, _normal_priority(ctx)), (2, "InFront"), (3, _normal_priority(ctx))):
        response = await ctx.send(
            "SetDisplayMessage", {"message": _message(message_id, priority, f"message {message_id}")}
        )
        ctx.check_equal(f"setup: message {message_id} is accepted", response.get("status"), "Accepted")
    response = await ctx.send("GetDisplayMessages", {"requestId": 108, "priority": _normal_priority(ctx)})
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
        message = _message(message_id, _normal_priority(ctx), f"message {message_id}")
        message["state"] = state
        response = await ctx.send("SetDisplayMessage", {"message": message})
        ctx.check_equal(f"setup: message {message_id} is accepted", response.get("status"), "Accepted")
    response = await ctx.send("GetDisplayMessages", {"requestId": 109, "state": "Faulted"})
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
    message = _message(10, _normal_priority(ctx), "Not yours")
    message["transactionId"] = "unknown-transaction-10"
    response = await ctx.send("SetDisplayMessage", {"message": message})
    ctx.check_equal("O10: SetDisplayMessageResponse status is Rejected", response.get("status"), "Rejected")
    held = await _held(ctx)
    ctx.check("O10: the station holds no such message", 10 not in held, f"held={sorted(held)}")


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
    replacement = _message(1, _normal_priority(ctx), "The message was replaced")
    response = await ctx.send("SetDisplayMessage", {"message": replacement})
    ctx.check_equal("O12: the replacement is accepted", response.get("status"), "Accepted")
    stored = ctx.cp.display_messages.get(1) or {}
    ctx.check_equal(
        "O12: the station holds the new content", (stored.get("message") or {}).get("content"), "The message was replaced"
    )


def _ocpp_time(offset_s: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=offset_s)).isoformat(timespec="seconds").replace("+00:00", "Z")


@case(
    id="TC_O_13_CS",
    block=BLOCK,
    table="Table 231",
    title="Set Display Message - Display message at StartTime",
    part6=f"{DOC} Table 231, TC_O_13_CS",
    purpose="A message with a start time in the future is kept, and reaches the display when that time comes.",
    requirements="O01.FR.06",
    assertions=(
        "SetDisplayMessageResponse status is Accepted",
        "the message is not on the display before its start time",
        "the message reaches the display once its start time has passed",
    ),
    fault=FaultSpec(
        name="display_message_ignores_start_time",
        description="Shows a message before its start time.",
        expected_case="TC_O_13_CS",
        expected_check="O13: the message is not on the display before its start time",
    ),
)
async def run_o_13_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    message = _message(13, _normal_priority(ctx), "Starts later")
    message["startDateTime"] = _ocpp_time(2)
    response = await ctx.send("SetDisplayMessage", {"message": message})
    ctx.check_equal("O13: SetDisplayMessageResponse status is Accepted", response.get("status"), "Accepted")
    ctx.check(
        "O13: the message is not on the display before its start time",
        ctx.cp.driver_display.get("message") != "Starts later",
        f"display={ctx.cp.driver_display}",
    )
    waited = 0.0
    while waited < 6.0 and ctx.cp.driver_display.get("message") != "Starts later":
        await ctx.settle(0.2)
        waited += 0.2
    ctx.check(
        "O13: the message reaches the display once its start time has passed",
        ctx.cp.driver_display.get("message") == "Starts later",
        f"display={ctx.cp.driver_display} waited={waited:.1f}s",
    )


@case(
    id="TC_O_14_CS",
    block=BLOCK,
    table="Table 231",
    title="Set Display Message - Remove message after EndTime",
    part6=f"{DOC} Table 231, TC_O_14_CS",
    purpose="A message whose end time has passed is gone from the display and from the station's store.",
    requirements="O01.FR.07",
    assertions=(
        "SetDisplayMessageResponse status is Accepted",
        "the message is on the display while it is valid",
        "the message is gone after its end time",
    ),
    fault=FaultSpec(
        name="display_expired_message_kept",
        description="Keeps a message whose end time has passed.",
        expected_case="TC_O_14_CS",
        expected_check="O14: the message is gone after its end time",
    ),
)
async def run_o_14_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    message = _message(14, _normal_priority(ctx), "Ends soon")
    message["endDateTime"] = _ocpp_time(1)
    response = await ctx.send("SetDisplayMessage", {"message": message})
    ctx.check_equal("O14: SetDisplayMessageResponse status is Accepted", response.get("status"), "Accepted")
    ctx.check(
        "O14: the message is on the display while it is valid",
        ctx.cp.driver_display.get("message") == "Ends soon",
        f"display={ctx.cp.driver_display}",
    )
    waited = 0.0
    while waited < 6.0 and 14 in ctx.cp.display_messages:
        await ctx.settle(0.2)
        waited += 0.2
    report = await ctx.send("GetDisplayMessages", {"requestId": 114, "id": [14]})
    ctx.check_equal("O14: the message is gone after its end time", report.get("status"), "Unknown")
    ctx.check(
        "O14: the display no longer shows it",
        ctx.cp.driver_display.get("message") != "Ends soon",
        f"display={ctx.cp.driver_display}",
    )


@case(
    id="TC_O_17_CS",
    block=BLOCK,
    table="Table 231",
    title="Set Display Message - NotSupportedPriority",
    part6=f"{DOC} Table 231, TC_O_17_CS",
    purpose="A priority the display does not support is answered NotSupportedPriority and nothing is stored.",
    requirements="O01.FR.01, O02.FR.03",
    assertions=("SetDisplayMessageResponse status is NotSupportedPriority", "the station holds no such message"),
    fault=FaultSpec(
        name="display_unsupported_priority_accepted",
        description="Accepts a display message priority the display does not support.",
        expected_case="TC_O_17_CS",
        expected_check="O17: SetDisplayMessageResponse status is NotSupportedPriority",
    ),
    # A priority the display does not support has to be one the message schema allows:
    # the schema defines three, so the station is configured to advertise two of them and
    # the third is the one it must refuse. A value outside the enum would be answered
    # FormationViolation by a conformant station, which is a different answer than the one
    # this case asserts.
    configure=lambda config: replace(config, display_priorities=("AlwaysFront", "InFront")),
)
async def run_o_17_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    unsupported = "NormalCycle"
    response = await ctx.send("SetDisplayMessage", {"message": _message(17, unsupported, "Unsupported priority")})
    ctx.check_equal(
        "O17: SetDisplayMessageResponse status is NotSupportedPriority", response.get("status"), "NotSupportedPriority"
    )
    ctx.check("O17: the station holds no such message", 17 not in ctx.cp.display_messages, f"held={sorted(ctx.cp.display_messages)}")


@case(
    id="TC_O_19_CS",
    block=BLOCK,
    table="Table 231",
    title="Set Display Message - NotSupportedMessageFormat",
    part6=f"{DOC} Table 231, TC_O_19_CS",
    purpose="A message format the display does not support is answered NotSupportedMessageFormat.",
    requirements="O01.FR.03, O02.FR.05",
    assertions=("SetDisplayMessageResponse status is NotSupportedMessageFormat", "the station holds no such message"),
    fault=FaultSpec(
        name="display_unsupported_format_accepted",
        description="Accepts a display message format the display does not support.",
        expected_case="TC_O_19_CS",
        expected_check="O19: SetDisplayMessageResponse status is NotSupportedMessageFormat",
    ),
)
async def run_o_19_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    # The schema names four formats; this display shows three of them, so HTML is a format
    # it does not support, which is what the case is about.
    unsupported = next(
        (fmt for fmt in ("HTML", "URI", "ASCII", "UTF8") if fmt not in ctx.cp.cfg.display_formats), "HTML"
    )
    message = _message(19, _normal_priority(ctx), "Unsupported format")
    message["message"]["format"] = unsupported
    response = await ctx.send("SetDisplayMessage", {"message": message})
    ctx.check_equal(
        "O19: SetDisplayMessageResponse status is NotSupportedMessageFormat",
        response.get("status"),
        "NotSupportedMessageFormat",
    )
    ctx.check("O19: the station holds no such message", 19 not in ctx.cp.display_messages, f"held={sorted(ctx.cp.display_messages)}")


@case(
    id="TC_O_20_CS",
    block=BLOCK,
    table="Table 231",
    title="Set Display Message - Persistent over reboot",
    part6=f"{DOC} Table 231, TC_O_20_CS",
    purpose="A display message the CSMS installed is still there after the station reboots.",
    requirements="O01.FR.10",
    assertions=(
        "SetDisplayMessageResponse status is Accepted",
        "the message is reported again after the reboot",
    ),
    fault=FaultSpec(
        name="display_messages_lost_on_reboot",
        description="Keeps display messages in volatile memory and loses them on a reboot.",
        expected_case="TC_O_20_CS",
        expected_check="O20: the message is reported again after the reboot",
    ),
)
async def run_o_20_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _installed(ctx, 20)
    await common.booted(ctx)
    response = await ctx.send("GetDisplayMessages", {"requestId": 120, "id": [20]})
    ctx.check_equal("O20: GetDisplayMessagesResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.3)
    messages = [message for report in _notified(ctx, 120) for message in report.get("messageInfo") or []]
    ctx.check(
        "O20: the message is reported again after the reboot",
        [message.get("id") for message in messages] == [20],
        f"ids={[message.get('id') for message in messages]}",
    )


@case(
    id="TC_O_22_CS",
    block=BLOCK,
    table="Table 231",
    title="Set Display Message - Multiple In front priority",
    part6=f"{DOC} Table 231, TC_O_22_CS",
    purpose="Two InFront messages are both kept, and the display shows the newer one.",
    requirements="O01.FR.14",
    assertions=(
        "both InFront messages are accepted",
        "both are reported back",
        "the display shows the newer one",
    ),
    fault=FaultSpec(
        name="display_multiple_infront_rejected",
        description="Refuses a second message with InFront priority.",
        expected_case="TC_O_22_CS",
        expected_check="O22: both InFront messages are accepted",
    ),
)
async def run_o_22_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    first = await ctx.send("SetDisplayMessage", {"message": _message(21, "InFront", "first in front")})
    second = await ctx.send("SetDisplayMessage", {"message": _message(22, "InFront", "second in front")})
    ctx.check(
        "O22: both InFront messages are accepted",
        first.get("status") == "Accepted" and second.get("status") == "Accepted",
        f"statuses={first.get('status')}, {second.get('status')}",
    )
    response = await ctx.send("GetDisplayMessages", {"requestId": 122, "priority": "InFront"})
    ctx.check_equal("O22: GetDisplayMessagesResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.3)
    messages = [message for report in _notified(ctx, 122) for message in report.get("messageInfo") or []]
    ids = sorted(message.get("id") for message in messages)
    ctx.check("O22: both are reported back", ids == [21, 22], f"ids={ids}")
    ctx.check_equal("O22: the display shows the newer one", ctx.cp.driver_display.get("message"), "second in front")


def _transaction_message(ctx: CaseContext, message_id: int, priority: str, content: str) -> dict:
    message = _message(message_id, priority, content)
    message["transactionId"] = ctx.cp.transaction.transaction_id
    return message


@case(
    id="TC_O_24_CS",
    block=BLOCK,
    table="Table 231",
    title="Set Display Message - Second Alwaysfront priority",
    part6=f"{DOC} Table 231, TC_O_24_CS",
    purpose="Two AlwaysFront messages are both kept, and the display shows the newer one.",
    requirements="O01.FR.16",
    assertions=(
        "both AlwaysFront messages are accepted",
        "both are reported back",
        "the display shows the newer one",
    ),
    fault=FaultSpec(
        name="display_second_alwaysfront_rejected",
        description="Refuses a second message with AlwaysFront priority.",
        expected_case="TC_O_24_CS",
        expected_check="O24: both AlwaysFront messages are accepted",
    ),
)
async def run_o_24_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    first = await ctx.send("SetDisplayMessage", {"message": _message(31, "AlwaysFront", "first always front")})
    second = await ctx.send("SetDisplayMessage", {"message": _message(32, "AlwaysFront", "second always front")})
    ctx.check(
        "O24: both AlwaysFront messages are accepted",
        first.get("status") == "Accepted" and second.get("status") == "Accepted",
        f"statuses={first.get('status')}, {second.get('status')}",
    )
    response = await ctx.send("GetDisplayMessages", {"requestId": 124, "priority": "AlwaysFront"})
    ctx.check_equal("O24: GetDisplayMessagesResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.3)
    messages = [message for report in _notified(ctx, 124) for message in report.get("messageInfo") or []]
    ids = sorted(message.get("id") for message in messages)
    ctx.check("O24: both are reported back", ids == [31, 32], f"ids={ids}")
    ctx.check_equal("O24: the display shows the newer one", ctx.cp.driver_display.get("message"), "second always front")


@case(
    id="TC_O_27_CS",
    block=BLOCK,
    table="Table 231",
    title="Set Display Message - Specific transaction - Display message at StartTime",
    part6=f"{DOC} Table 231, TC_O_27_CS",
    purpose="A transaction-bound message with a future start time reaches the display when that time comes.",
    requirements="O02.FR.06",
    preconditions="a transaction is in energy transfer",
    assertions=(
        "SetDisplayMessageResponse status is Accepted",
        "the message is not on the display before its start time",
        "the message reaches the display once its start time has passed",
    ),
    fault=FaultSpec(
        name="display_transaction_start_time_ignored",
        description="Shows a transaction-bound message before its start time.",
        expected_case="TC_O_27_CS",
        expected_check="O27: the message is not on the display before its start time",
    ),
)
async def run_o_27_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    message = _transaction_message(ctx, 27, _normal_priority(ctx), "transaction starts later")
    message["startDateTime"] = _ocpp_time(2)
    response = await ctx.send("SetDisplayMessage", {"message": message})
    ctx.check_equal("O27: SetDisplayMessageResponse status is Accepted", response.get("status"), "Accepted")
    ctx.check(
        "O27: the message is not on the display before its start time",
        ctx.cp.driver_display.get("message") != "transaction starts later",
        f"display={ctx.cp.driver_display}",
    )
    waited = 0.0
    while waited < 6.0 and ctx.cp.driver_display.get("message") != "transaction starts later":
        await ctx.settle(0.2)
        waited += 0.2
    ctx.check(
        "O27: the message reaches the display once its start time has passed",
        ctx.cp.driver_display.get("message") == "transaction starts later",
        f"display={ctx.cp.driver_display} waited={waited:.1f}s",
    )


@case(
    id="TC_O_28_CS",
    block=BLOCK,
    table="Table 231",
    title="Set Display Message - Specific transaction - Remove message after EndTime",
    part6=f"{DOC} Table 231, TC_O_28_CS",
    purpose="A transaction-bound message whose end time has passed is gone from the store and the display.",
    requirements="O02.FR.07",
    preconditions="a transaction is in energy transfer",
    assertions=(
        "SetDisplayMessageResponse status is Accepted",
        "the message is gone after its end time",
    ),
    fault=FaultSpec(
        name="display_transaction_end_time_kept",
        description="Keeps a transaction-bound message after its end time.",
        expected_case="TC_O_28_CS",
        expected_check="O28: the message is gone after its end time",
    ),
)
async def run_o_28_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    message = _transaction_message(ctx, 28, _normal_priority(ctx), "transaction ends soon")
    message["endDateTime"] = _ocpp_time(1)
    response = await ctx.send("SetDisplayMessage", {"message": message})
    ctx.check_equal("O28: SetDisplayMessageResponse status is Accepted", response.get("status"), "Accepted")
    waited = 0.0
    while waited < 6.0 and 28 in ctx.cp.display_messages:
        await ctx.settle(0.2)
        waited += 0.2
    report = await ctx.send("GetDisplayMessages", {"requestId": 128, "id": [28]})
    ctx.check_equal("O28: the message is gone after its end time", report.get("status"), "Unknown")
    ctx.check(
        "O28: the display no longer shows it",
        ctx.cp.driver_display.get("message") != "transaction ends soon",
        f"display={ctx.cp.driver_display}",
    )


@case(
    id="TC_O_30_CS",
    block=BLOCK,
    table="Table 231",
    title="Set Display Message - Specific transaction - Multiple In front priority",
    part6=f"{DOC} Table 231, TC_O_30_CS",
    purpose="Two InFront messages for one transaction are both kept, and the display shows the newer one.",
    requirements="O02.FR.16",
    preconditions="a transaction is in energy transfer",
    assertions=(
        "both transaction InFront messages are accepted",
        "both are reported back",
        "the display shows the newer one",
    ),
    fault=FaultSpec(
        name="display_transaction_multiple_infront_rejected",
        description="Refuses a second InFront message for the same transaction.",
        expected_case="TC_O_30_CS",
        expected_check="O30: both transaction InFront messages are accepted",
    ),
)
async def run_o_30_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    first = await ctx.send("SetDisplayMessage", {"message": _transaction_message(ctx, 33, "InFront", "first for the tx")})
    second = await ctx.send("SetDisplayMessage", {"message": _transaction_message(ctx, 34, "InFront", "second for the tx")})
    ctx.check(
        "O30: both transaction InFront messages are accepted",
        first.get("status") == "Accepted" and second.get("status") == "Accepted",
        f"statuses={first.get('status')}, {second.get('status')}",
    )
    response = await ctx.send("GetDisplayMessages", {"requestId": 130, "priority": "InFront"})
    ctx.check_equal("O30: GetDisplayMessagesResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.3)
    messages = [message for report in _notified(ctx, 130) for message in report.get("messageInfo") or []]
    ids = sorted(message.get("id") for message in messages)
    ctx.check("O30: both are reported back", ids == [33, 34], f"ids={ids}")
    ctx.check_equal("O30: the display shows the newer one", ctx.cp.driver_display.get("message"), "second for the tx")


@case(
    id="TC_O_32_CS",
    block=BLOCK,
    table="Table 231",
    title="Set Display Message - Specific transaction - Second Alwaysfront priority",
    part6=f"{DOC} Table 231, TC_O_32_CS",
    purpose="Two AlwaysFront messages for one transaction are both kept, and the display shows the newer one.",
    requirements="O02.FR.18",
    preconditions="a transaction is in energy transfer",
    assertions=(
        "both transaction AlwaysFront messages are accepted",
        "both are reported back",
        "the display shows the newer one",
    ),
    fault=FaultSpec(
        name="display_transaction_second_alwaysfront_rejected",
        description="Refuses a second AlwaysFront message for the same transaction.",
        expected_case="TC_O_32_CS",
        expected_check="O32: both transaction AlwaysFront messages are accepted",
    ),
)
async def run_o_32_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    first = await ctx.send(
        "SetDisplayMessage", {"message": _transaction_message(ctx, 35, "AlwaysFront", "first front for the tx")}
    )
    second = await ctx.send(
        "SetDisplayMessage", {"message": _transaction_message(ctx, 36, "AlwaysFront", "second front for the tx")}
    )
    ctx.check(
        "O32: both transaction AlwaysFront messages are accepted",
        first.get("status") == "Accepted" and second.get("status") == "Accepted",
        f"statuses={first.get('status')}, {second.get('status')}",
    )
    response = await ctx.send("GetDisplayMessages", {"requestId": 132, "priority": "AlwaysFront"})
    ctx.check_equal("O32: GetDisplayMessagesResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.3)
    messages = [message for report in _notified(ctx, 132) for message in report.get("messageInfo") or []]
    ids = sorted(message.get("id") for message in messages)
    ctx.check("O32: both are reported back", ids == [35, 36], f"ids={ids}")
    ctx.check_equal("O32: the display shows the newer one", ctx.cp.driver_display.get("message"), "second front for the tx")


@case(
    id="TC_O_33_CS",
    block=BLOCK,
    table="Table 233",
    title="Get a Specific Display Message - No DisplayMessages configured",
    part6=f"{DOC} Table 233, TC_O_33_CS",
    purpose="A request for one id when the station holds no message at all answers Unknown.",
    requirements="O04.FR.07",
    assertions=("GetDisplayMessagesResponse status is Unknown", "no message is reported"),
    fault=FaultSpec(
        name="get_display_messages_empty_accepted",
        description="Answers Accepted when it holds no display message at all.",
        expected_case="TC_O_33_CS",
        expected_check="O33: GetDisplayMessagesResponse status is Unknown",
    ),
)
async def run_o_33_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await ctx.send("GetDisplayMessages", {"requestId": 133, "id": [7]})
    ctx.check_equal("O33: GetDisplayMessagesResponse status is Unknown", response.get("status"), "Unknown")
    await ctx.settle(0.2)
    ctx.check("O33: no message is reported", not _notified(ctx, 133), f"reports={_notified(ctx, 133)}")


@case(
    id="TC_O_34_CS",
    block=BLOCK,
    table="Table 233",
    title="Get a Specific Display Message - Known Id, but not matching State",
    part6=f"{DOC} Table 233, TC_O_34_CS",
    purpose="An id whose message is in another state is not reported: the answer is Unknown.",
    requirements="O04.FR.02",
    assertions=("GetDisplayMessagesResponse status is Unknown", "no message is reported"),
    fault=FaultSpec(
        name="display_state_filter_ignored_with_id",
        description="Ignores the state criterion when the request also names an id.",
        expected_case="TC_O_34_CS",
        expected_check="O34: GetDisplayMessagesResponse status is Unknown",
    ),
)
async def run_o_34_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    message = _message(34, _normal_priority(ctx), "charging only")
    message["state"] = "Charging"
    response = await ctx.send("SetDisplayMessage", {"message": message})
    ctx.check_equal("setup: the message is accepted", response.get("status"), "Accepted")
    report = await ctx.send("GetDisplayMessages", {"requestId": 134, "id": [34], "state": "Idle"})
    ctx.check_equal("O34: GetDisplayMessagesResponse status is Unknown", report.get("status"), "Unknown")
    await ctx.settle(0.2)
    ctx.check("O34: no message is reported", not _notified(ctx, 134), f"reports={_notified(ctx, 134)}")


@case(
    id="TC_O_35_CS",
    block=BLOCK,
    table="Table 233",
    title="Get a Specific Display Message - Known Id, but not matching Priority",
    part6=f"{DOC} Table 233, TC_O_35_CS",
    purpose="An id whose message has another priority is not reported: the answer is Unknown.",
    requirements="O04.FR.02",
    assertions=("GetDisplayMessagesResponse status is Unknown", "no message is reported"),
    fault=FaultSpec(
        name="display_priority_filter_ignored_with_id",
        description="Ignores the priority criterion when the request also names an id.",
        expected_case="TC_O_35_CS",
        expected_check="O35: GetDisplayMessagesResponse status is Unknown",
    ),
)
async def run_o_35_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _installed(ctx, 35)
    report = await ctx.send("GetDisplayMessages", {"requestId": 135, "id": [35], "priority": "AlwaysFront"})
    ctx.check_equal("O35: GetDisplayMessagesResponse status is Unknown", report.get("status"), "Unknown")
    await ctx.settle(0.2)
    ctx.check("O35: no message is reported", not _notified(ctx, 135), f"reports={_notified(ctx, 135)}")


async def _state_message(ctx: CaseContext, message_id: int, state: str, content: str) -> None:
    message = _message(message_id, _normal_priority(ctx), content)
    message["state"] = state
    response = await ctx.send("SetDisplayMessage", {"message": message})
    ctx.check_equal(f"setup: the {state} message is accepted", response.get("status"), "Accepted")


@case(
    id="TC_O_36_CS",
    block=BLOCK,
    table="Table 231",
    title="Set Display Message - State Charging",
    part6=f"{DOC} Table 231, TC_O_36_CS",
    purpose="A message bound to the Charging state waits for a transaction and shows while one runs.",
    requirements="O01 (state-bound display messages)",
    assertions=(
        "the message is not on the display while the station is idle",
        "the message is on the display while the station is charging",
    ),
    fault=FaultSpec(
        name="display_charging_state_ignored",
        description="Shows a Charging-state message while the station is not charging.",
        expected_case="TC_O_36_CS",
        expected_check="O36: the message is not on the display while the station is idle",
    ),
)
async def run_o_36_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _state_message(ctx, 36, "Charging", "charging only")
    ctx.check(
        "O36: the message is not on the display while the station is idle",
        ctx.cp.driver_display.get("message") != "charging only",
        f"display={ctx.cp.driver_display} state={ctx.cp.display_state()}",
    )
    await common.energy_transfer_started(ctx)
    await ctx.settle(0.4)
    ctx.check_equal("O36: the message is on the display while the station is charging", ctx.cp.driver_display.get("message"), "charging only")


@case(
    id="TC_O_37_CS",
    block=BLOCK,
    table="Table 231",
    title="Set Display Message - State Idle",
    part6=f"{DOC} Table 231, TC_O_37_CS",
    purpose="A message bound to the Idle state shows while the station is idle and hides while it charges.",
    requirements="O01 (state-bound display messages)",
    assertions=(
        "the message is on the display while the station is idle",
        "the message is gone once the station is charging",
    ),
    fault=FaultSpec(
        name="display_idle_state_ignored",
        description="Keeps an Idle-state message on the display while the station is charging.",
        expected_case="TC_O_37_CS",
        expected_check="O37: the message is gone once the station is charging",
    ),
)
async def run_o_37_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _state_message(ctx, 37, "Idle", "idle only")
    ctx.check_equal("O37: the message is on the display while the station is idle", ctx.cp.driver_display.get("message"), "idle only")
    await common.energy_transfer_started(ctx)
    await ctx.settle(0.4)
    ctx.check(
        "O37: the message is gone once the station is charging",
        ctx.cp.driver_display.get("message") != "idle only",
        f"display={ctx.cp.driver_display} state={ctx.cp.display_state()}",
    )


@case(
    id="TC_O_38_CS",
    block=BLOCK,
    table="Table 231",
    title="Set Display Message - State Unavailable",
    part6=f"{DOC} Table 231, TC_O_38_CS",
    purpose="A message bound to the Unavailable state shows only while the connector is inoperative.",
    requirements="O01 (state-bound display messages)",
    assertions=(
        "the message is not on the display while the station is operative",
        "the message is on the display while the connector is inoperative",
        "the message is gone once the connector is operative again",
    ),
    fault=FaultSpec(
        name="display_unavailable_state_ignored",
        description="Shows an Unavailable-state message while the connector is operative.",
        expected_case="TC_O_38_CS",
        expected_check="O38: the message is not on the display while the station is operative",
    ),
)
async def run_o_38_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _state_message(ctx, 38, "Unavailable", "out of service")
    ctx.check(
        "O38: the message is not on the display while the station is operative",
        ctx.cp.driver_display.get("message") != "out of service",
        f"display={ctx.cp.driver_display} state={ctx.cp.display_state()}",
    )
    await ctx.send("ChangeAvailability", {"operationalStatus": "Inoperative", "evse": {"id": 1, "connectorId": 1}})
    await ctx.settle(0.5)
    ctx.check_equal(
        "O38: the message is on the display while the connector is inoperative",
        ctx.cp.driver_display.get("message"),
        "out of service",
    )
    await ctx.send("ChangeAvailability", {"operationalStatus": "Operative", "evse": {"id": 1, "connectorId": 1}})
    await ctx.settle(0.5)
    ctx.check(
        "O38: the message is gone once the connector is operative again",
        ctx.cp.driver_display.get("message") != "out of service",
        f"display={ctx.cp.driver_display} state={ctx.cp.display_state()}",
    )


@case(
    id="TC_O_18_CS",
    block=BLOCK,
    table="Table 250",
    title="Set Display Message - NotSupportedState",
    part6=f"{DOC} Table 250, TC_O_18_CS",
    purpose="A message whose state the station cannot show is refused by name, so the CSMS knows to try another state.",
    requirements="O01.FR.02, O02.FR.04",
    preconditions="the CSMS names a state the station does not support",
    assertions=("SetDisplayMessageResponse status is NotSupportedState",),
    fault=FaultSpec(
        name="display_unsupported_state_accepted",
        description="Accepts a message whose state the station cannot show.",
        expected_case="TC_O_18_CS",
        expected_check="O18: SetDisplayMessageResponse status is NotSupportedState",
    ),
    # The schema names four states; this display shows three of them, so Unavailable is a
    # state it cannot show, which is what the case is about.
    configure=lambda config: replace(
        config, display_message_states_supported=("Charging", "Faulted", "Idle")
    ),
)
async def tc_o_18_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    if "Unavailable" in getattr(ctx.cp.cfg, "display_message_states_supported", ()):
        ctx.skip(
            "the case needs a display that cannot show the Unavailable state; this one can, and a "
            "CSMS cannot take that capability away"
        )
    response = await ctx.send(
        "SetDisplayMessage",
        {
            "message": {
                "id": 1801,
                "priority": "InFront",
                "state": "Unavailable",
                "message": {"format": "UTF8", "content": "Not a state this station shows"},
            }
        },
    )
    ctx.check_equal(
        "O18: SetDisplayMessageResponse status is NotSupportedState",
        response.get("status"),
        "NotSupportedState",
    )


@case(
    id="TC_O_39_CS",
    block=BLOCK,
    table="Table 271",
    title="Set Display Message - State Faulted",
    part6=f"{DOC} Table 271, TC_O_39_CS",
    purpose="A message that belongs to the faulted state shows while the station is faulted and stops showing "
            "once it is available again, and the station keeps it either way.",
    requirements="N/a",
    preconditions="the station can be put into the faulted state",
    assertions=(
        "the message is accepted",
        "the message shows while the station is faulted",
        "the message stops showing once the station is available again",
    ),
    fault=FaultSpec(
        name="faulted_message_always_visible",
        description="Keeps a faulted-state message on the display after the station is available again.",
        expected_case="TC_O_39_CS",
        expected_check="O39: the message stops showing once the station is available again",
        station_switch="faulted_message_always_visible",
    ),
)
async def tc_o_39_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await ctx.cp.set_station_state("Faulted")
    response = await ctx.send(
        "SetDisplayMessage",
        {
            "message": {
                "id": 3901,
                "priority": "InFront",
                "state": "Faulted",
                "message": {"format": "UTF8", "content": "The station is in a faulted state"},
            }
        },
    )
    ctx.check_equal("O39: the message is accepted", response.get("status"), "Accepted")
    shown = [message.get("id") for message in ctx.cp.visible_display_messages()]
    ctx.check("O39: the message shows while the station is faulted", 3901 in shown, f"shown={shown}")
    await ctx.cp.set_station_state("Available")
    await ctx.settle(0.3)
    shown = [message.get("id") for message in ctx.cp.visible_display_messages()]
    ctx.check(
        "O39: the message stops showing once the station is available again", 3901 not in shown, f"shown={shown}"
    )
