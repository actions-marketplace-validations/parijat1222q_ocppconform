"""OCPP 2.1 block O - display messages, carried over from the 2.0.1 Edition 4 list.

The 2.1 document carries the same display-message cases with the same use case ids
and the same requirements, so each 2.1 case runs the 2.0.1 body. A fault name is per
case, so each 2.1 case owns one whose station switch is the 2.0.1 switch: the two
cases are the same defect seen from each document.
"""

from __future__ import annotations

from dataclasses import replace

from ..case import CaseContext
from ..faults import FaultSpec
from ..cases import _common as common
from ..cases import o_display as _twin
from . import case21
from ._schema_checks import check_station_payloads


@case21(
    id='TC_O_01_CS',
    title='Set Display Message - Success',
    block="O",
    purpose='A message the CSMS installs can be read back with its priority and content.',
    requirements='O01.FR.12',
    assertions=(
        'SetDisplayMessageResponse status is Accepted',
        'GetDisplayMessagesResponse status is Accepted',
        'NotifyDisplayMessages carries the message with its priority and content',
    ),
    fault=FaultSpec(
        name='display_message_not_stored_21',
        description='Accepts a display message without keeping it.',
        expected_case='TC_O_01_CS',
        expected_check='O01: the message is reported back',
        station_switch='display_message_not_stored',
    ),
)
async def tc_o_01_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_01_cs(ctx)
    check_station_payloads(ctx, "tc_o_01_cs_21")

@case21(
    id='TC_O_02_CS',
    title='Get all Display Messages - Success',
    block="O",
    purpose='A request without criteria reports every installed message.',
    requirements='O03.FR.01, O03.FR.02, O03.FR.03, O03.FR.04, O03.FR.05',
    assertions=(
        'GetDisplayMessagesResponse status is Accepted',
        'NotifyDisplayMessages carries every installed message',
    ),
    fault=FaultSpec(
        name='display_messages_not_reported_21',
        description='Accepts GetDisplayMessages and never reports the messages.',
        expected_case='TC_O_02_CS',
        expected_check='O02: both messages are reported',
        station_switch='display_messages_not_reported',
    ),
)
async def tc_o_02_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_02_cs(ctx)
    check_station_payloads(ctx, "tc_o_02_cs_21")

@case21(
    id='TC_O_03_CS',
    title='Get all Display Messages - No DisplayMessages configured',
    block="O",
    purpose='A request when nothing is installed answers Unknown and reports nothing.',
    requirements='O03.FR.06',
    assertions=(
        'GetDisplayMessagesResponse status is Unknown',
        'no message is reported',
    ),
    fault=FaultSpec(
        name='get_display_messages_always_accepted_21',
        description='Answers Accepted when the station holds no display message.',
        expected_case='TC_O_03_CS',
        expected_check='O03: GetDisplayMessagesResponse status is Unknown',
        station_switch='get_display_messages_always_accepted',
    ),
)
async def tc_o_03_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_03_cs(ctx)
    check_station_payloads(ctx, "tc_o_03_cs_21")

@case21(
    id='TC_O_04_CS',
    title='Clear Display Message - Success',
    block="O",
    purpose='A cleared message is gone: the next request for it answers Unknown.',
    requirements='O05.FR.01',
    assertions=(
        'ClearDisplayMessageResponse status is Accepted',
        'the next request for it answers Unknown',
    ),
    fault=FaultSpec(
        name='clear_display_message_ignored_21',
        description='Accepts ClearDisplayMessage and keeps the message.',
        expected_case='TC_O_04_CS',
        expected_check='O04: the cleared message is no longer reported',
        station_switch='clear_display_message_ignored',
    ),
)
async def tc_o_04_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_04_cs(ctx)
    check_station_payloads(ctx, "tc_o_04_cs_21")

@case21(
    id='TC_O_05_CS',
    title='Clear Display Message - Unknown Key',
    block="O",
    purpose='Clearing a message the station does not hold answers Unknown.',
    requirements='O05.FR.02',
    assertions=(
        'ClearDisplayMessageResponse status is Unknown',
    ),
    fault=FaultSpec(
        name='clear_unknown_display_message_accepted_21',
        description='Answers Accepted for a display message id it does not hold.',
        expected_case='TC_O_05_CS',
        expected_check='O05: ClearDisplayMessageResponse status is Unknown',
        station_switch='clear_unknown_display_message_accepted',
    ),
)
async def tc_o_05_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_05_cs(ctx)
    check_station_payloads(ctx, "tc_o_05_cs_21")

@case21(
    id='TC_O_06_CS',
    title='Set Display Message - Specific transaction - Success',
    block="O",
    purpose='A message tied to a transaction is accepted and shown while that transaction runs.',
    requirements='O02.FR.02, O02.FR.14',
    preconditions='a transaction is in energy transfer',
    assertions=(
        'SetDisplayMessageResponse status is Accepted',
        'the station keeps the message with its transaction id',
        'the driver display shows the message',
    ),
    fault=FaultSpec(
        name='display_message_transaction_ignored_21',
        description='Drops the transaction id from an installed display message.',
        expected_case='TC_O_06_CS',
        expected_check='O06: the station keeps the message with its transaction id',
        station_switch='display_message_transaction_ignored',
    ),
)
async def tc_o_06_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_06_cs(ctx)
    check_station_payloads(ctx, "tc_o_06_cs_21")

@case21(
    id='TC_O_07_CS',
    title='Get a Specific Display Message - Id',
    block="O",
    purpose='A request that names one id reports that message and no other.',
    requirements='O04.FR.01, O04.FR.03, O04.FR.04, O04.FR.05, O04.FR.06',
    assertions=(
        'GetDisplayMessagesResponse status is Accepted',
        'only the requested message is reported',
    ),
    fault=FaultSpec(
        name='get_display_messages_ignores_id_21',
        description='Reports every message although the request names one id.',
        expected_case='TC_O_07_CS',
        expected_check='O07: only the requested message is reported',
        station_switch='get_display_messages_ignores_id',
    ),
)
async def tc_o_07_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_07_cs(ctx)
    check_station_payloads(ctx, "tc_o_07_cs_21")

@case21(
    id='TC_O_08_CS',
    title='Get a Specific Display Message - Priority',
    block="O",
    purpose='A request that names a priority reports the messages of that priority and no other.',
    requirements='O04.FR.01, O04.FR.03, O04.FR.04, O04.FR.05, O04.FR.06',
    assertions=(
        'GetDisplayMessagesResponse status is Accepted',
        'only the messages of the requested priority are reported',
    ),
    fault=FaultSpec(
        name='get_display_messages_ignores_priority_21',
        description='Reports every message although the request names a priority.',
        expected_case='TC_O_08_CS',
        expected_check='O08: only the messages of the requested priority are reported',
        station_switch='get_display_messages_ignores_priority',
    ),
)
async def tc_o_08_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_08_cs(ctx)
    check_station_payloads(ctx, "tc_o_08_cs_21")

@case21(
    id='TC_O_09_CS',
    title='Get a Specific Display Message - State',
    block="O",
    purpose='A request that names a message state reports the messages in that state and no other.',
    requirements='O04.FR.01, O04.FR.03, O04.FR.04, O04.FR.05, O04.FR.06',
    assertions=(
        'GetDisplayMessagesResponse status is Accepted',
        'only the messages in the requested state are reported',
    ),
    fault=FaultSpec(
        name='get_display_messages_ignores_state_21',
        description='Reports every message although the request names a state.',
        expected_case='TC_O_09_CS',
        expected_check='O09: only the messages in the requested state are reported',
        station_switch='get_display_messages_ignores_state',
    ),
)
async def tc_o_09_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_09_cs(ctx)
    check_station_payloads(ctx, "tc_o_09_cs_21")

@case21(
    id='TC_O_10_CS',
    title='Set Display Message - Specific transaction - UnknownTransaction',
    block="O",
    purpose='A message for a transaction the station is not running is refused.',
    requirements='O02.FR.01',
    assertions=(
        'SetDisplayMessageResponse status is Rejected',
        'the station holds no such message',
    ),
    fault=FaultSpec(
        name='display_message_unknown_transaction_accepted_21',
        description='Accepts a display message for a transaction it is not running.',
        expected_case='TC_O_10_CS',
        expected_check='O10: SetDisplayMessageResponse status is Rejected',
        station_switch='display_message_unknown_transaction_accepted',
    ),
)
async def tc_o_10_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_10_cs(ctx)
    check_station_payloads(ctx, "tc_o_10_cs_21")

@case21(
    id='TC_O_11_CS',
    title='Get a Specific Display Message - Unknown parameters',
    block="O",
    purpose='A request for an id the station does not hold answers Unknown.',
    requirements='O04.FR.02',
    assertions=(
        'GetDisplayMessagesResponse status is Unknown',
        'no message is reported',
    ),
    fault=FaultSpec(
        name='get_unknown_display_message_accepted_21',
        description='Answers Accepted for a display message id it does not hold.',
        expected_case='TC_O_11_CS',
        expected_check='O11: GetDisplayMessagesResponse status is Unknown',
        station_switch='get_unknown_display_message_accepted',
    ),
)
async def tc_o_11_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_11_cs(ctx)
    check_station_payloads(ctx, "tc_o_11_cs_21")

@case21(
    id='TC_O_12_CS',
    title='Set Display Message - Replace DisplayMessage',
    block="O",
    purpose='A message with an id the station already holds replaces it.',
    requirements='O06.FR.01',
    assertions=(
        'the replacement is accepted',
        'the station holds the new content under that id',
    ),
    fault=FaultSpec(
        name='display_message_replace_appends_21',
        description='Keeps the old message when a replacement with the same id arrives.',
        expected_case='TC_O_12_CS',
        expected_check='O12: the station holds the new content',
        station_switch='display_message_replace_appends',
    ),
)
async def tc_o_12_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_12_cs(ctx)
    check_station_payloads(ctx, "tc_o_12_cs_21")

@case21(
    id='TC_O_13_CS',
    title='Set Display Message - Display message at StartTime',
    block="O",
    purpose='A message with a start time in the future is kept, and reaches the display when that time comes.',
    requirements='O01.FR.06',
    assertions=(
        'SetDisplayMessageResponse status is Accepted',
        'the message is not on the display before its start time',
        'the message reaches the display once its start time has passed',
    ),
    fault=FaultSpec(
        name='display_message_ignores_start_time_21',
        description='Shows a message before its start time.',
        expected_case='TC_O_13_CS',
        expected_check='O13: the message is not on the display before its start time',
        station_switch='display_message_ignores_start_time',
    ),
)
async def tc_o_13_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_13_cs(ctx)
    check_station_payloads(ctx, "tc_o_13_cs_21")

@case21(
    id='TC_O_14_CS',
    title='Set Display Message - Remove message after EndTime',
    block="O",
    purpose="A message whose end time has passed is gone from the display and from the station's store.",
    requirements='O01.FR.07',
    assertions=(
        'SetDisplayMessageResponse status is Accepted',
        'the message is on the display while it is valid',
        'the message is gone after its end time',
    ),
    fault=FaultSpec(
        name='display_expired_message_kept_21',
        description='Keeps a message whose end time has passed.',
        expected_case='TC_O_14_CS',
        expected_check='O14: the message is gone after its end time',
        station_switch='display_expired_message_kept',
    ),
)
async def tc_o_14_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_14_cs(ctx)
    check_station_payloads(ctx, "tc_o_14_cs_21")

@case21(
    id='TC_O_17_CS',
    title='Set Display Message - NotSupportedPriority',
    block="O",
    purpose='A priority the display does not support is answered NotSupportedPriority and nothing is stored.',
    requirements='O01.FR.01, O02.FR.03',
    assertions=(
        'SetDisplayMessageResponse status is NotSupportedPriority',
        'the station holds no such message',
    ),
    fault=FaultSpec(
        name='display_unsupported_priority_accepted_21',
        description='Accepts a display message priority the display does not support.',
        expected_case='TC_O_17_CS',
        expected_check='O17: SetDisplayMessageResponse status is NotSupportedPriority',
        station_switch='display_unsupported_priority_accepted',
    ),
    # The schema names three priorities; the station advertises two, so NormalCycle is the
    # one it does not support, which is what the case is about.
    configure=lambda config: replace(config, display_priorities=('AlwaysFront', 'InFront')),
)
async def tc_o_17_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_17_cs(ctx)
    check_station_payloads(ctx, "tc_o_17_cs_21")

@case21(
    id='TC_O_19_CS',
    title='Set Display Message - NotSupportedMessageFormat',
    block="O",
    purpose='A message format the display does not support is answered NotSupportedMessageFormat.',
    requirements='O01.FR.03, O02.FR.05',
    assertions=(
        'SetDisplayMessageResponse status is NotSupportedMessageFormat',
        'the station holds no such message',
    ),
    fault=FaultSpec(
        name='display_unsupported_format_accepted_21',
        description='Accepts a display message format the display does not support.',
        expected_case='TC_O_19_CS',
        expected_check='O19: SetDisplayMessageResponse status is NotSupportedMessageFormat',
        station_switch='display_unsupported_format_accepted',
    ),
)
async def tc_o_19_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_19_cs(ctx)
    check_station_payloads(ctx, "tc_o_19_cs_21")

@case21(
    id='TC_O_20_CS',
    title='Set Display Message - Persistent over reboot',
    block="O",
    purpose='A display message the CSMS installed is still there after the station reboots.',
    requirements='O01.FR.10',
    assertions=(
        'SetDisplayMessageResponse status is Accepted',
        'the message is reported again after the reboot',
    ),
    fault=FaultSpec(
        name='display_messages_lost_on_reboot_21',
        description='Keeps display messages in volatile memory and loses them on a reboot.',
        expected_case='TC_O_20_CS',
        expected_check='O20: the message is reported again after the reboot',
        station_switch='display_messages_lost_on_reboot',
    ),
)
async def tc_o_20_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_20_cs(ctx)
    check_station_payloads(ctx, "tc_o_20_cs_21")

@case21(
    id='TC_O_22_CS',
    title='Set Display Message - Multiple In front priority',
    block="O",
    purpose='Two InFront messages are both kept, and the display shows the newer one.',
    requirements='O01.FR.14',
    assertions=(
        'both InFront messages are accepted',
        'both are reported back',
        'the display shows the newer one',
    ),
    fault=FaultSpec(
        name='display_multiple_infront_rejected_21',
        description='Refuses a second message with InFront priority.',
        expected_case='TC_O_22_CS',
        expected_check='O22: both InFront messages are accepted',
        station_switch='display_multiple_infront_rejected',
    ),
)
async def tc_o_22_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_22_cs(ctx)
    check_station_payloads(ctx, "tc_o_22_cs_21")

@case21(
    id='TC_O_24_CS',
    title='Set Display Message - Second Alwaysfront priority',
    block="O",
    purpose='Two AlwaysFront messages are both kept, and the display shows the newer one.',
    requirements='O01.FR.16',
    assertions=(
        'both AlwaysFront messages are accepted',
        'both are reported back',
        'the display shows the newer one',
    ),
    fault=FaultSpec(
        name='display_second_alwaysfront_rejected_21',
        description='Refuses a second message with AlwaysFront priority.',
        expected_case='TC_O_24_CS',
        expected_check='O24: both AlwaysFront messages are accepted',
        station_switch='display_second_alwaysfront_rejected',
    ),
)
async def tc_o_24_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_24_cs(ctx)
    check_station_payloads(ctx, "tc_o_24_cs_21")

@case21(
    id='TC_O_27_CS',
    title='Set Display Message - Specific transaction - Display message at StartTime',
    block="O",
    purpose='A transaction-bound message with a future start time reaches the display when that time comes.',
    requirements='O02.FR.06',
    preconditions='a transaction is in energy transfer',
    assertions=(
        'SetDisplayMessageResponse status is Accepted',
        'the message is not on the display before its start time',
        'the message reaches the display once its start time has passed',
    ),
    fault=FaultSpec(
        name='display_transaction_start_time_ignored_21',
        description='Shows a transaction-bound message before its start time.',
        expected_case='TC_O_27_CS',
        expected_check='O27: the message is not on the display before its start time',
        station_switch='display_transaction_start_time_ignored',
    ),
)
async def tc_o_27_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_27_cs(ctx)
    check_station_payloads(ctx, "tc_o_27_cs_21")

@case21(
    id='TC_O_28_CS',
    title='Set Display Message - Specific transaction - Remove message after EndTime',
    block="O",
    purpose='A transaction-bound message whose end time has passed is gone from the store and the display.',
    requirements='O02.FR.07',
    preconditions='a transaction is in energy transfer',
    assertions=(
        'SetDisplayMessageResponse status is Accepted',
        'the message is gone after its end time',
    ),
    fault=FaultSpec(
        name='display_transaction_end_time_kept_21',
        description='Keeps a transaction-bound message after its end time.',
        expected_case='TC_O_28_CS',
        expected_check='O28: the message is gone after its end time',
        station_switch='display_transaction_end_time_kept',
    ),
)
async def tc_o_28_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_28_cs(ctx)
    check_station_payloads(ctx, "tc_o_28_cs_21")

@case21(
    id='TC_O_30_CS',
    title='Set Display Message - Specific transaction - Multiple In front priority',
    block="O",
    purpose='Two InFront messages for one transaction are both kept, and the display shows the newer one.',
    requirements='O02.FR.16',
    preconditions='a transaction is in energy transfer',
    assertions=(
        'both transaction InFront messages are accepted',
        'both are reported back',
        'the display shows the newer one',
    ),
    fault=FaultSpec(
        name='display_transaction_multiple_infront_rejected_21',
        description='Refuses a second InFront message for the same transaction.',
        expected_case='TC_O_30_CS',
        expected_check='O30: both transaction InFront messages are accepted',
        station_switch='display_transaction_multiple_infront_rejected',
    ),
)
async def tc_o_30_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_30_cs(ctx)
    check_station_payloads(ctx, "tc_o_30_cs_21")

@case21(
    id='TC_O_32_CS',
    title='Set Display Message - Specific transaction - Second Alwaysfront priority',
    block="O",
    purpose='Two AlwaysFront messages for one transaction are both kept, and the display shows the newer one.',
    requirements='O02.FR.18',
    preconditions='a transaction is in energy transfer',
    assertions=(
        'both transaction AlwaysFront messages are accepted',
        'both are reported back',
        'the display shows the newer one',
    ),
    fault=FaultSpec(
        name='display_transaction_second_alwaysfront_rejected_21',
        description='Refuses a second AlwaysFront message for the same transaction.',
        expected_case='TC_O_32_CS',
        expected_check='O32: both transaction AlwaysFront messages are accepted',
        station_switch='display_transaction_second_alwaysfront_rejected',
    ),
)
async def tc_o_32_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_32_cs(ctx)
    check_station_payloads(ctx, "tc_o_32_cs_21")

@case21(
    id='TC_O_33_CS',
    title='Get a Specific Display Message - No DisplayMessages configured',
    block="O",
    purpose='A request for one id when the station holds no message at all answers Unknown.',
    requirements='O04.FR.07',
    assertions=(
        'GetDisplayMessagesResponse status is Unknown',
        'no message is reported',
    ),
    fault=FaultSpec(
        name='get_display_messages_empty_accepted_21',
        description='Answers Accepted when it holds no display message at all.',
        expected_case='TC_O_33_CS',
        expected_check='O33: GetDisplayMessagesResponse status is Unknown',
        station_switch='get_display_messages_empty_accepted',
    ),
)
async def tc_o_33_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_33_cs(ctx)
    check_station_payloads(ctx, "tc_o_33_cs_21")

@case21(
    id='TC_O_34_CS',
    title='Get a Specific Display Message - Known Id, but not matching State',
    block="O",
    purpose='An id whose message is in another state is not reported: the answer is Unknown.',
    requirements='O04.FR.02',
    assertions=(
        'GetDisplayMessagesResponse status is Unknown',
        'no message is reported',
    ),
    fault=FaultSpec(
        name='display_state_filter_ignored_with_id_21',
        description='Ignores the state criterion when the request also names an id.',
        expected_case='TC_O_34_CS',
        expected_check='O34: GetDisplayMessagesResponse status is Unknown',
        station_switch='display_state_filter_ignored_with_id',
    ),
)
async def tc_o_34_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_34_cs(ctx)
    check_station_payloads(ctx, "tc_o_34_cs_21")

@case21(
    id='TC_O_35_CS',
    title='Get a Specific Display Message - Known Id, but not matching Priority',
    block="O",
    purpose='An id whose message has another priority is not reported: the answer is Unknown.',
    requirements='O04.FR.02',
    assertions=(
        'GetDisplayMessagesResponse status is Unknown',
        'no message is reported',
    ),
    fault=FaultSpec(
        name='display_priority_filter_ignored_with_id_21',
        description='Ignores the priority criterion when the request also names an id.',
        expected_case='TC_O_35_CS',
        expected_check='O35: GetDisplayMessagesResponse status is Unknown',
        station_switch='display_priority_filter_ignored_with_id',
    ),
)
async def tc_o_35_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_35_cs(ctx)
    check_station_payloads(ctx, "tc_o_35_cs_21")

@case21(
    id='TC_O_36_CS',
    title='Set Display Message - State Charging',
    block="O",
    purpose='A message bound to the Charging state waits for a transaction and shows while one runs.',
    requirements='O01 (state-bound display messages)',
    assertions=(
        'the message is not on the display while the station is idle',
        'the message is on the display while the station is charging',
    ),
    fault=FaultSpec(
        name='display_charging_state_ignored_21',
        description='Shows a Charging-state message while the station is not charging.',
        expected_case='TC_O_36_CS',
        expected_check='O36: the message is not on the display while the station is idle',
        station_switch='display_charging_state_ignored',
    ),
)
async def tc_o_36_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_36_cs(ctx)
    check_station_payloads(ctx, "tc_o_36_cs_21")

@case21(
    id='TC_O_37_CS',
    title='Set Display Message - State Idle',
    block="O",
    purpose='A message bound to the Idle state shows while the station is idle and hides while it charges.',
    requirements='O01 (state-bound display messages)',
    assertions=(
        'the message is on the display while the station is idle',
        'the message is gone once the station is charging',
    ),
    fault=FaultSpec(
        name='display_idle_state_ignored_21',
        description='Keeps an Idle-state message on the display while the station is charging.',
        expected_case='TC_O_37_CS',
        expected_check='O37: the message is gone once the station is charging',
        station_switch='display_idle_state_ignored',
    ),
)
async def tc_o_37_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_37_cs(ctx)
    check_station_payloads(ctx, "tc_o_37_cs_21")

@case21(
    id='TC_O_38_CS',
    title='Set Display Message - State Unavailable',
    block="O",
    purpose='A message bound to the Unavailable state shows only while the connector is inoperative.',
    requirements='O01 (state-bound display messages)',
    assertions=(
        'the message is not on the display while the station is operative',
        'the message is on the display while the connector is inoperative',
        'the message is gone once the connector is operative again',
    ),
    fault=FaultSpec(
        name='display_unavailable_state_ignored_21',
        description='Shows an Unavailable-state message while the connector is operative.',
        expected_case='TC_O_38_CS',
        expected_check='O38: the message is not on the display while the station is operative',
        station_switch='display_unavailable_state_ignored',
    ),
)
async def tc_o_38_cs_21(ctx: CaseContext) -> None:
    await _twin.run_o_38_cs(ctx)
    check_station_payloads(ctx, "tc_o_38_cs_21")


@case21(
    id="TC_O_100_CS",
    block="O",
    title="Set Display Message - unsupported language",
    purpose="A message in a language the display cannot show is answered LanguageNotSupported.",
    requirements="O01.FR.18",
    assertions=("SetDisplayMessageResponse status is LanguageNotSupported", "the station holds no such message"),
    fault=FaultSpec(
        name="display_unsupported_language_accepted_21",
        description="Accepts a display message in a language the display cannot show.",
        expected_case="TC_O_100_CS",
        expected_check="O100: SetDisplayMessageResponse status is LanguageNotSupported",
        station_switch="display_unsupported_language_accepted",
    ),
)
async def tc_o_100_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    unsupported = next(
        (code for code in ("fr", "es", "nl") if code not in ctx.cp.cfg.display_languages), "fr"
    )
    response = await ctx.send(
        "SetDisplayMessage",
        {
            "message": {
                "id": 100,
                "priority": "NormalCycle",
                "message": {"language": ctx.cp.cfg.display_languages[0], "format": "ASCII", "content": "supported"},
                "messageExtra": [{"language": unsupported, "format": "ASCII", "content": "not supported"}],
            }
        },
    )
    ctx.check_equal(
        "O100: SetDisplayMessageResponse status is LanguageNotSupported", response.get("status"), "LanguageNotSupported"
    )
    ctx.check(
        "O100: the station holds no such message", 100 not in ctx.cp.display_messages, f"held={sorted(ctx.cp.display_messages)}"
    )
    check_station_payloads(ctx, "tc_o_100_cs_21")
