"""OCPP 2.1 mandatory Core cases that the 2.0.1 Edition 4 list already carries.

Every case here has the same use case id, the same requirement list and the same tool
validations in both documents, so each 2.1 case runs the 2.0.1 body. A fault name is per
case, so each 2.1 case owns one whose station switch is the 2.0.1 switch: the two cases are
the same defect seen from each document.
"""

from __future__ import annotations

from ..case import CaseContext
from ..case import CASES as _CASES
from ..faults import FaultSpec
from ..cases import (
    e_transactions as e_transactions,
    f_remote_control as f_remote_control,
    g_availability as g_availability,
    j_meter_values as j_meter_values,
    l_firmware as l_firmware,
    m_certificates as m_certificates,
    n_diagnostics as n_diagnostics,
    p_data_transfer as p_data_transfer,
)
from . import case21
from ._schema_checks import check_station_payloads

#: The 2.0.1 case each 2.1 case here runs; its configure belongs to the case, not the body.
_TWINS = {case.id: case for case in _CASES}


@case21(
    id='TC_E_41_CS',
    title='Retry sending transaction message when failed - Max retry count reached',
    block='E',
    purpose='An unanswered TransactionEvent is retried MessageAttemptsTransactionEvent times, then dropped.',
    requirements='E08.FR.01',
    preconditions='State is Authorized, EVConnectedPreSession',
    assertions=(
        'the station sends the message 3 time(s)',
    ),
    fault=FaultSpec(
        name='no_transaction_retry_21',
        description='Sends a TransactionEvent only once.',
        expected_case='TC_E_41_CS',
        expected_check='the station sends the message 3 time(s)',
        station_switch='no_transaction_retry',
    ),
)
async def tc_e_41_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_41_cs(ctx)
    check_station_payloads(ctx, "tc_e_41_cs_21")

@case21(
    id='TC_E_42_CS',
    title='Retry sending transaction message when failed - Success before the max retry count',
    block='E',
    purpose='A TransactionEvent answered on the second attempt is not retried further.',
    requirements='E08.FR.01',
    preconditions='State is Authorized, EVConnectedPreSession',
    assertions=(
        'the station stops after 2 transmission(s)',
    ),
    fault=FaultSpec(
        name='retry_ignores_success_21',
        description='Keeps retrying a TransactionEvent that was already answered.',
        expected_case='TC_E_42_CS',
        expected_check='the station stops after 2 transmission(s)',
        station_switch='retry_ignores_success',
    ),
)
async def tc_e_42_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_42_cs(ctx)
    check_station_payloads(ctx, "tc_e_42_cs_21")

@case21(
    id='TC_E_50_CS',
    title='Retry sending transaction message when failed - Max retry count reached - CallError',
    block='E',
    purpose='A TransactionEvent answered with a CallError is retried, then dropped.',
    requirements='E08.FR.01',
    preconditions='State is Authorized, EVConnectedPreSession',
    assertions=(
        'the station sends the message 3 time(s)',
    ),
    fault=FaultSpec(
        name='no_transaction_retry_on_call_error_21',
        description='Gives up on a CallError without retrying.',
        expected_case='TC_E_50_CS',
        expected_check='the station sends the message 3 time(s)',
        station_switch='no_transaction_retry_on_call_error',
    ),
)
async def tc_e_50_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_50_cs(ctx)
    check_station_payloads(ctx, "tc_e_50_cs_21")

@case21(
    id='TC_E_51_CS',
    title='Retry sending transaction message when failed - Success before the max retry count - CallError',
    block='E',
    purpose='A TransactionEvent answered with a CallError once, then accepted, is not retried further.',
    requirements='E08.FR.01',
    preconditions='State is Authorized, EVConnectedPreSession',
    assertions=(
        'the station stops after 2 transmission(s)',
    ),
    fault=FaultSpec(
        name='call_error_retry_ignores_success_21',
        description='Keeps retrying after the message was accepted.',
        expected_case='TC_E_51_CS',
        expected_check='the station stops after 2 transmission(s)',
        station_switch='call_error_retry_ignores_success',
    ),
)
async def tc_e_51_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_51_cs(ctx)
    check_station_payloads(ctx, "tc_e_51_cs_21")

@case21(
    id='TC_E_40_CS',
    title='Offline Behaviour - Connection loss during transaction',
    block='E',
    purpose='Events produced during a connection loss are queued, then sent with offline true and their meter values.',
    requirements='E09.FR.01',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'every flushed TransactionEventRequest is marked offline',
        'the flushed events carry meterValues',
    ),
    fault=FaultSpec(
        name='offline_events_not_queued_21',
        description='Drops the events produced while the connection was down.',
        expected_case='TC_E_40_CS',
        expected_check='every event in the flushed batch is marked offline',
        station_switch='offline_events_not_queued',
    ),
    configure=_TWINS['TC_E_40_CS'].configure,
)
async def tc_e_40_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_40_cs(ctx)
    check_station_payloads(ctx, "tc_e_40_cs_21")

@case21(
    id='TC_E_28_CS',
    title='Check Transaction status - TransactionId unknown',
    block='E',
    purpose='An unknown transactionId reports no ongoing transaction and no queued messages.',
    requirements='E07.FR.01',
    assertions=(
        'GetTransactionStatusResponse ongoingIndicator is false',
        'messagesInQueue is false',
    ),
    fault=FaultSpec(
        name='unknown_transaction_reported_ongoing_21',
        description='Reports an unknown transaction as ongoing.',
        expected_case='TC_E_28_CS',
        expected_check='ongoingIndicator is false',
        station_switch='unknown_transaction_reported_ongoing',
    ),
)
async def tc_e_28_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_28_cs(ctx)
    check_station_payloads(ctx, "tc_e_28_cs_21")

@case21(
    id='TC_E_29_CS',
    title='Check Transaction status - Ongoing - with message in queue',
    block='E',
    purpose='An ongoing transaction with queued meter values reports both flags true, then flushes them.',
    requirements='E07.FR.01',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'ongoingIndicator is true',
        'messagesInQueue is true',
        'the flushed events are marked offline and carry meterValues',
    ),
    fault=FaultSpec(
        name='queue_not_reported_21',
        description='Reports messagesInQueue false while the queue is not empty.',
        expected_case='TC_E_29_CS',
        expected_check='messagesInQueue is true',
        station_switch='queue_not_reported',
    ),
    configure=_TWINS['TC_E_29_CS'].configure,
)
async def tc_e_29_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_29_cs(ctx)
    check_station_payloads(ctx, "tc_e_29_cs_21")

@case21(
    id='TC_E_30_CS',
    title='Check Transaction status - Ongoing - without message in queue',
    block='E',
    purpose='An ongoing transaction reports ongoingIndicator true and no queued messages.',
    requirements='E07.FR.01',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'ongoingIndicator is true',
        'messagesInQueue is false',
    ),
    fault=FaultSpec(
        name='ongoing_not_reported_21',
        description='Reports an ongoing transaction as not ongoing.',
        expected_case='TC_E_30_CS',
        expected_check='ongoingIndicator is true',
        station_switch='ongoing_not_reported',
    ),
)
async def tc_e_30_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_30_cs(ctx)
    check_station_payloads(ctx, "tc_e_30_cs_21")

@case21(
    id='TC_E_32_CS',
    title='Check Transaction status - Ended - without message in queue',
    block='E',
    purpose='An ended transaction reports ongoingIndicator false and no queued messages.',
    requirements='E07.FR.01',
    preconditions='State is EnergyTransferStarted, ParkingBayUnoccupied',
    assertions=(
        'ongoingIndicator is false',
        'messagesInQueue is false',
    ),
    fault=FaultSpec(
        name='ended_reported_ongoing_21',
        description='Reports an ended transaction as ongoing.',
        expected_case='TC_E_32_CS',
        expected_check='ongoingIndicator is false',
        station_switch='ended_reported_ongoing',
    ),
)
async def tc_e_32_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_32_cs(ctx)
    check_station_payloads(ctx, "tc_e_32_cs_21")

@case21(
    id='TC_E_33_CS',
    title='Check Transaction status - Without transactionId - with message in queue',
    block='E',
    purpose='Without a transactionId a non-empty queue reports messagesInQueue true and no ongoingIndicator.',
    requirements='E07.FR.02',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'ongoingIndicator is omitted',
        'messagesInQueue is true',
    ),
    fault=FaultSpec(
        name='no_transaction_id_queue_not_reported_21',
        description='Reports messagesInQueue false while the queue is not empty.',
        expected_case='TC_E_33_CS',
        expected_check='messagesInQueue is true',
        station_switch='no_transaction_id_queue_not_reported',
    ),
    configure=_TWINS['TC_E_33_CS'].configure,
)
async def tc_e_33_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_33_cs(ctx)
    check_station_payloads(ctx, "tc_e_33_cs_21")

@case21(
    id='TC_E_34_CS',
    title='Check Transaction status - Without transactionId - without message in queue',
    block='E',
    purpose='Without a transactionId the ongoingIndicator is omitted and messagesInQueue is false.',
    requirements='E07.FR.02',
    assertions=(
        'ongoingIndicator is omitted',
        'messagesInQueue is false',
    ),
    fault=FaultSpec(
        name='no_transaction_id_reports_ongoing_21',
        description='Sends an ongoingIndicator when no transactionId was given.',
        expected_case='TC_E_34_CS',
        expected_check='ongoingIndicator is omitted',
        station_switch='no_transaction_id_reports_ongoing',
    ),
)
async def tc_e_34_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_34_cs(ctx)
    check_station_payloads(ctx, "tc_e_34_cs_21")

@case21(
    id='TC_F_08_CS',
    title='Remote stop transaction - Success',
    block='F',
    purpose='A RequestStopTransaction ends the session with stoppedReason Remote.',
    requirements='F03.FR.01',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'RequestStopTransactionResponse status is Accepted',
        'the Ended event has triggerReason RemoteStop and stoppedReason Remote',
    ),
    fault=FaultSpec(
        name='remote_stop_keeps_running_21',
        description='Leaves the session running after a remote stop.',
        expected_case='TC_F_08_CS',
        expected_check='triggerReason is RemoteStop',
        station_switch='remote_stop_keeps_running',
    ),
)
async def tc_f_08_cs_21(ctx: CaseContext) -> None:
    await f_remote_control.tc_f_08_cs(ctx)
    check_station_payloads(ctx, "tc_f_08_cs_21")

@case21(
    id='TC_F_09_CS',
    title='Remote stop transaction - Rejected',
    block='F',
    purpose='A stop for an unknown transaction is rejected.',
    requirements='F03.FR.01',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'RequestStopTransactionResponse status is Rejected',
    ),
    fault=FaultSpec(
        name='unknown_remote_stop_accepted_21',
        description='Accepts a remote stop for a transaction it does not know.',
        expected_case='TC_F_09_CS',
        expected_check='RequestStopTransactionResponse status is Rejected',
        station_switch='unknown_remote_stop_accepted',
    ),
)
async def tc_f_09_cs_21(ctx: CaseContext) -> None:
    await f_remote_control.tc_f_09_cs(ctx)
    check_station_payloads(ctx, "tc_f_09_cs_21")

@case21(
    id='TC_F_20_CS',
    title='Trigger message - Heartbeat',
    block='F',
    purpose='A TriggerMessage for Heartbeat produces a HeartbeatRequest.',
    requirements='F04.FR.01',
    assertions=(
        'TriggerMessageResponse status is Accepted',
        'a HeartbeatRequest is sent',
    ),
    fault=FaultSpec(
        name='trigger_heartbeat_ignored_21',
        description='Answers the trigger but sends no HeartbeatRequest.',
        expected_case='TC_F_20_CS',
        expected_check='a HeartbeatRequest is sent',
        station_switch='trigger_heartbeat_ignored',
    ),
)
async def tc_f_20_cs_21(ctx: CaseContext) -> None:
    await f_remote_control.tc_f_20_cs(ctx)
    check_station_payloads(ctx, "tc_f_20_cs_21")

@case21(
    id='TC_G_01_CS',
    title='Connector status Notification - Available to Occupied',
    block='G',
    purpose='Plugging in reports the connector Occupied.',
    requirements='G01.FR.01',
    assertions=(
        'StatusNotificationRequest reports Occupied',
        'NotifyEventRequest reports AvailabilityState Occupied',
    ),
    fault=FaultSpec(
        name='occupied_not_reported_21',
        description='Keeps reporting Available after the cable is plugged in.',
        expected_case='TC_G_01_CS',
        expected_check='StatusNotificationRequest reports Occupied',
        station_switch='occupied_not_reported',
    ),
)
async def tc_g_01_cs_21(ctx: CaseContext) -> None:
    await g_availability.tc_g_01_cs(ctx)
    check_station_payloads(ctx, "tc_g_01_cs_21")

@case21(
    id='TC_G_02_CS',
    title='Connector status Notification - Occupied to Available',
    block='G',
    purpose='Unplugging reports the connector Available again.',
    requirements='G01.FR.01',
    preconditions='State is EVConnectedPreSession',
    assertions=(
        'StatusNotificationRequest reports Available',
        'NotifyEventRequest reports AvailabilityState Available',
    ),
    fault=FaultSpec(
        name='available_not_reported_21',
        description='Keeps reporting Occupied after the cable is removed.',
        expected_case='TC_G_02_CS',
        expected_check='StatusNotificationRequest reports Available',
        station_switch='available_not_reported',
    ),
)
async def tc_g_02_cs_21(ctx: CaseContext) -> None:
    await g_availability.tc_g_02_cs(ctx)
    check_station_payloads(ctx, "tc_g_02_cs_21")

@case21(
    id='TC_G_03_CS',
    title='Change Availability EVSE - Operative to inoperative',
    block='G',
    purpose='Making an EVSE inoperative reports every connector of that EVSE Unavailable.',
    requirements='G02.FR.01',
    assertions=(
        'ChangeAvailabilityResponse status is Accepted',
        'every connector of that EVSE reports Unavailable',
    ),
    fault=FaultSpec(
        name='evse_inoperative_not_reported_21',
        description='Leaves the connectors of the EVSE Available.',
        expected_case='TC_G_03_CS',
        expected_check='every connector of that EVSE reports Unavailable',
        station_switch='evse_inoperative_not_reported',
    ),
    configure=_TWINS['TC_G_03_CS'].configure,
)
async def tc_g_03_cs_21(ctx: CaseContext) -> None:
    await g_availability.tc_g_03_cs(ctx)
    check_station_payloads(ctx, "tc_g_03_cs_21")

@case21(
    id='TC_G_09_CS',
    title='Change Availability EVSE - Operative to operative',
    block='G',
    purpose='An EVSE that is already operative is answered Accepted without a status change.',
    requirements='G02.FR.01',
    assertions=(
        'ChangeAvailabilityResponse status is Accepted',
        'no connector is reported Unavailable',
    ),
    fault=FaultSpec(
        name='operative_to_operative_reports_unavailable_21',
        description='Reports a connector Unavailable although nothing changed.',
        expected_case='TC_G_09_CS',
        expected_check='no connector is reported Unavailable',
        station_switch='operative_to_operative_reports_unavailable',
    ),
)
async def tc_g_09_cs_21(ctx: CaseContext) -> None:
    await g_availability.tc_g_09_cs(ctx)
    check_station_payloads(ctx, "tc_g_09_cs_21")

@case21(
    id='TC_G_04_CS',
    title='Change Availability EVSE - Inoperative to operative',
    block='G',
    purpose='Making an EVSE operative again reports its connectors Available.',
    requirements='G02.FR.01',
    preconditions='Unavailable for EVSE 1',
    assertions=(
        'ChangeAvailabilityResponse status is Accepted',
        'every connector of that EVSE reports Available',
    ),
    fault=FaultSpec(
        name='evse_operative_not_reported_21',
        description='Leaves the connectors Unavailable.',
        expected_case='TC_G_04_CS',
        expected_check='every connector of that EVSE reports Available',
        station_switch='evse_operative_not_reported',
    ),
    configure=_TWINS['TC_G_04_CS'].configure,
)
async def tc_g_04_cs_21(ctx: CaseContext) -> None:
    await g_availability.tc_g_04_cs(ctx)
    check_station_payloads(ctx, "tc_g_04_cs_21")

@case21(
    id='TC_G_10_CS',
    title='Change Availability EVSE - Inoperative to inoperative',
    block='G',
    purpose='An EVSE that is already inoperative stays Unavailable and is answered Accepted.',
    requirements='G02.FR.01',
    preconditions='State is Unavailable for EVSE 1',
    assertions=(
        'ChangeAvailabilityResponse status is Accepted',
        'the connectors stay Unavailable',
    ),
    fault=FaultSpec(
        name='inoperative_to_inoperative_reports_available_21',
        description='Reports a connector Available although it stays inoperative.',
        expected_case='TC_G_10_CS',
        expected_check='the connectors stay Unavailable',
        station_switch='inoperative_to_inoperative_reports_available',
    ),
)
async def tc_g_10_cs_21(ctx: CaseContext) -> None:
    await g_availability.tc_g_10_cs(ctx)
    check_station_payloads(ctx, "tc_g_10_cs_21")

@case21(
    id='TC_G_11_CS',
    title='Change Availability EVSE - With ongoing transaction',
    block='G',
    purpose='Making a busy EVSE inoperative is Scheduled, then applied once the transaction ends.',
    requirements='G02.FR.02',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'ChangeAvailabilityResponse status is Scheduled',
        'the connector is reported Unavailable once the transaction has ended',
    ),
    fault=FaultSpec(
        name='scheduled_evse_never_applied_21',
        description='Answers Scheduled but never reports the connector Unavailable.',
        expected_case='TC_G_11_CS',
        expected_check='the connector is reported Unavailable once the transaction has ended',
        station_switch='scheduled_evse_never_applied',
    ),
)
async def tc_g_11_cs_21(ctx: CaseContext) -> None:
    await g_availability.tc_g_11_cs(ctx)
    check_station_payloads(ctx, "tc_g_11_cs_21")

@case21(
    id='TC_G_18_CS',
    title='Change Availability EVSE - state persists across reboot',
    block='G',
    purpose='An EVSE made inoperative is still Unavailable after a reboot.',
    requirements='G02.FR.03',
    preconditions='state is Unavailable',
    assertions=(
        'the connectors report Unavailable again after the reboot',
    ),
    fault=FaultSpec(
        name='evse_unavailable_lost_on_reboot_21',
        description='Forgets the inoperative EVSE across a reboot.',
        expected_case='TC_G_18_CS',
        expected_check='the connectors report Unavailable again after the reboot',
        station_switch='evse_unavailable_lost_on_reboot',
    ),
    configure=_TWINS['TC_G_18_CS'].configure,
)
async def tc_g_18_cs_21(ctx: CaseContext) -> None:
    await g_availability.tc_g_18_cs(ctx)
    check_station_payloads(ctx, "tc_g_18_cs_21")

@case21(
    id='TC_G_05_CS',
    title='Change Availability Charging Station - Operative to inoperative',
    block='G',
    purpose='Making the whole station inoperative reports every connector Unavailable.',
    requirements='G02.FR.01',
    assertions=(
        'ChangeAvailabilityResponse status is Accepted',
        'every connector reports Unavailable',
    ),
    fault=FaultSpec(
        name='station_inoperative_not_reported_21',
        description='Leaves connectors Available after the station was made inoperative.',
        expected_case='TC_G_05_CS',
        expected_check='every connector reports Unavailable',
        station_switch='station_inoperative_not_reported',
    ),
    configure=_TWINS['TC_G_05_CS'].configure,
)
async def tc_g_05_cs_21(ctx: CaseContext) -> None:
    await g_availability.tc_g_05_cs(ctx)
    check_station_payloads(ctx, "tc_g_05_cs_21")

@case21(
    id='TC_G_12_CS',
    title='Change Availability Charging Station - Operative to operative',
    block='G',
    purpose='An operative station answered Operative stays Available.',
    requirements='G02.FR.01',
    assertions=(
        'ChangeAvailabilityResponse status is Accepted',
        'no connector is reported Unavailable',
    ),
    fault=FaultSpec(
        name='station_operative_to_operative_unavailable_21',
        description='Reports a connector Unavailable although nothing changed.',
        expected_case='TC_G_12_CS',
        expected_check='no connector is reported Unavailable',
        station_switch='station_operative_to_operative_unavailable',
    ),
)
async def tc_g_12_cs_21(ctx: CaseContext) -> None:
    await g_availability.tc_g_12_cs(ctx)
    check_station_payloads(ctx, "tc_g_12_cs_21")

@case21(
    id='TC_G_06_CS',
    title='Change Availability Charging Station - Inoperative to operative',
    block='G',
    purpose='Making the station operative again reports every connector Available.',
    requirements='G02.FR.01',
    preconditions='State is Unavailable',
    assertions=(
        'ChangeAvailabilityResponse status is Accepted',
        'every connector reports Available',
    ),
    fault=FaultSpec(
        name='station_operative_not_reported_21',
        description='Leaves connectors Unavailable after the station was made operative.',
        expected_case='TC_G_06_CS',
        expected_check='every connector reports Available',
        station_switch='station_operative_not_reported',
    ),
    configure=_TWINS['TC_G_06_CS'].configure,
)
async def tc_g_06_cs_21(ctx: CaseContext) -> None:
    await g_availability.tc_g_06_cs(ctx)
    check_station_payloads(ctx, "tc_g_06_cs_21")

@case21(
    id='TC_G_13_CS',
    title='Change Availability Charging Station - Inoperative to inoperative',
    block='G',
    purpose='A station that is already inoperative stays Unavailable and is answered Accepted.',
    requirements='G02.FR.01',
    preconditions='State is Unavailable',
    assertions=(
        'ChangeAvailabilityResponse status is Accepted',
        'the connectors stay Unavailable',
    ),
    fault=FaultSpec(
        name='station_inoperative_to_inoperative_available_21',
        description='Reports a connector Available although it stays inoperative.',
        expected_case='TC_G_13_CS',
        expected_check='the connectors stay Unavailable',
        station_switch='station_inoperative_to_inoperative_available',
    ),
)
async def tc_g_13_cs_21(ctx: CaseContext) -> None:
    await g_availability.tc_g_13_cs(ctx)
    check_station_payloads(ctx, "tc_g_13_cs_21")

@case21(
    id='TC_G_21_CS',
    title='Change Availability Charging Station - state persists across reboot',
    block='G',
    purpose='A station made inoperative is still Unavailable after a reboot.',
    requirements='G02.FR.03',
    preconditions='State is Unavailable',
    assertions=(
        'the connectors report Unavailable again after the reboot',
    ),
    fault=FaultSpec(
        name='station_unavailable_lost_on_reboot_21',
        description='Forgets the inoperative station across a reboot.',
        expected_case='TC_G_21_CS',
        expected_check='the connectors report Unavailable again after the reboot',
        station_switch='station_unavailable_lost_on_reboot',
    ),
    configure=_TWINS['TC_G_21_CS'].configure,
)
async def tc_g_21_cs_21(ctx: CaseContext) -> None:
    await g_availability.tc_g_21_cs(ctx)
    check_station_payloads(ctx, "tc_g_21_cs_21")

@case21(
    id='TC_G_14_CS',
    title='Change Availability Charging Station - With ongoing transaction',
    block='G',
    purpose='Making the whole station inoperative while busy is Scheduled, then applied.',
    requirements='G02.FR.02',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'ChangeAvailabilityResponse status is Scheduled',
        'the connector is reported Unavailable once the transaction has ended',
    ),
    fault=FaultSpec(
        name='scheduled_station_never_applied_21',
        description='Answers Scheduled but never reports the connectors Unavailable.',
        expected_case='TC_G_14_CS',
        expected_check='the connector is reported Unavailable once the transaction has ended',
        station_switch='scheduled_station_never_applied',
    ),
)
async def tc_g_14_cs_21(ctx: CaseContext) -> None:
    await g_availability.tc_g_14_cs(ctx)
    check_station_payloads(ctx, "tc_g_14_cs_21")

@case21(
    id='TC_G_07_CS',
    title='Change Availability Connector - Operative to inoperative',
    block='G',
    purpose='Making one connector inoperative reports that connector Unavailable.',
    requirements='G02.FR.01',
    assertions=(
        'ChangeAvailabilityResponse status is Accepted',
        'that connector reports Unavailable',
    ),
    fault=FaultSpec(
        name='connector_inoperative_not_reported_21',
        description='Leaves the connector Available.',
        expected_case='TC_G_07_CS',
        expected_check='that connector reports Unavailable',
        station_switch='connector_inoperative_not_reported',
    ),
    configure=_TWINS['TC_G_07_CS'].configure,
)
async def tc_g_07_cs_21(ctx: CaseContext) -> None:
    await g_availability.tc_g_07_cs(ctx)
    check_station_payloads(ctx, "tc_g_07_cs_21")

@case21(
    id='TC_G_15_CS',
    title='Change Availability Connector - Operative to operative',
    block='G',
    purpose='An operative connector answered Operative stays Available.',
    requirements='G02.FR.01',
    assertions=(
        'ChangeAvailabilityResponse status is Accepted',
        'no connector is reported Unavailable',
    ),
    fault=FaultSpec(
        name='connector_operative_to_operative_unavailable_21',
        description='Reports the connector Unavailable although nothing changed.',
        expected_case='TC_G_15_CS',
        expected_check='no connector is reported Unavailable',
        station_switch='connector_operative_to_operative_unavailable',
    ),
)
async def tc_g_15_cs_21(ctx: CaseContext) -> None:
    await g_availability.tc_g_15_cs(ctx)
    check_station_payloads(ctx, "tc_g_15_cs_21")

@case21(
    id='TC_G_08_CS',
    title='Change Availability Connector - Inoperative to operative',
    block='G',
    purpose='Making one connector operative again reports it Available.',
    requirements='G02.FR.01',
    preconditions='Unavailable for connector 1',
    assertions=(
        'ChangeAvailabilityResponse status is Accepted',
        'that connector reports Available',
    ),
    fault=FaultSpec(
        name='connector_operative_not_reported_21',
        description='Leaves the connector Unavailable.',
        expected_case='TC_G_08_CS',
        expected_check='that connector reports Available',
        station_switch='connector_operative_not_reported',
    ),
    configure=_TWINS['TC_G_08_CS'].configure,
)
async def tc_g_08_cs_21(ctx: CaseContext) -> None:
    await g_availability.tc_g_08_cs(ctx)
    check_station_payloads(ctx, "tc_g_08_cs_21")

@case21(
    id='TC_G_16_CS',
    title='Change Availability Connector - Inoperative to inoperative',
    block='G',
    purpose='An inoperative connector stays Unavailable and is answered Accepted.',
    requirements='G02.FR.01',
    preconditions='State is Unavailable',
    assertions=(
        'ChangeAvailabilityResponse status is Accepted',
        'the connector stays Unavailable',
    ),
    fault=FaultSpec(
        name='connector_inoperative_to_inoperative_available_21',
        description='Reports the connector Available although it stays inoperative.',
        expected_case='TC_G_16_CS',
        expected_check='the connector stays Unavailable',
        station_switch='connector_inoperative_to_inoperative_available',
    ),
)
async def tc_g_16_cs_21(ctx: CaseContext) -> None:
    await g_availability.tc_g_16_cs(ctx)
    check_station_payloads(ctx, "tc_g_16_cs_21")

@case21(
    id='TC_G_17_CS',
    title='Change Availability Connector - With ongoing transaction',
    block='G',
    purpose='Making a busy connector inoperative is Scheduled, then applied to that connector.',
    requirements='G02.FR.02',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'ChangeAvailabilityResponse status is Scheduled',
        'that connector is reported Unavailable once the transaction has ended',
    ),
    fault=FaultSpec(
        name='scheduled_connector_never_applied_21',
        description='Answers Scheduled but never reports the connector Unavailable.',
        expected_case='TC_G_17_CS',
        expected_check='G17: the connector is reported Unavailable once the transaction has ended',
        station_switch='scheduled_connector_never_applied',
    ),
)
async def tc_g_17_cs_21(ctx: CaseContext) -> None:
    await g_availability.tc_g_17_cs(ctx)
    check_station_payloads(ctx, "tc_g_17_cs_21")

@case21(
    id='TC_G_19_CS',
    title='Change Availability Connector - state persists across reboot',
    block='G',
    purpose='A connector made inoperative is still Unavailable after a reboot.',
    requirements='G02.FR.03',
    preconditions='state is Unavailable',
    assertions=(
        'the connectors report Unavailable again after the reboot',
        'the boot sends a StartupOfTheDevice or ResetOrReboot security event',
    ),
    fault=FaultSpec(
        name='connector_unavailable_lost_on_reboot_21',
        description='Forgets the inoperative connector across a reboot.',
        expected_case='TC_G_19_CS',
        expected_check='the connectors report Unavailable again after the reboot',
        station_switch='connector_unavailable_lost_on_reboot',
    ),
)
async def tc_g_19_cs_21(ctx: CaseContext) -> None:
    await g_availability.tc_g_19_cs(ctx)
    check_station_payloads(ctx, "tc_g_19_cs_21")

@case21(
    id='TC_J_01_CS',
    title='Clock-aligned Meter Values - No transaction ongoing',
    block='J',
    purpose='With no transaction the station still sends clock-aligned meter values and FiscalMetering events.',
    requirements='J01.FR.01',
    assertions=(
        'a MeterValuesRequest carries context Sample.Clock',
        'a NotifyEventRequest reports component FiscalMetering with trigger Periodic',
    ),
    fault=FaultSpec(
        name='no_clock_aligned_meter_values_21',
        description='Sends no clock-aligned meter values when no transaction runs.',
        expected_case='TC_J_01_CS',
        expected_check='a MeterValuesRequest carries context Sample.Clock',
        station_switch='no_clock_aligned_meter_values',
    ),
    configure=_TWINS['TC_J_01_CS'].configure,
)
async def tc_j_01_cs_21(ctx: CaseContext) -> None:
    await j_meter_values.tc_j_01_cs(ctx)
    check_station_payloads(ctx, "tc_j_01_cs_21")

@case21(
    id='TC_J_02_CS',
    title='Clock-aligned Meter Values - Transaction ongoing',
    block='J',
    purpose='Clock-aligned meter values keep arriving during a transaction.',
    requirements='J01.FR.01',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'a MeterValuesRequest or a MeterValueClock transaction event carries context Sample.Clock during the transaction',
    ),
    fault=FaultSpec(
        name='clock_aligned_wrong_context_21',
        description='Sends clock-aligned values with the wrong context.',
        expected_case='TC_J_02_CS',
        expected_check='a MeterValuesRequest or a MeterValueClock transaction event carries context Sample.Clock during the transaction',
        station_switch='clock_aligned_wrong_context',
    ),
    configure=_TWINS['TC_J_02_CS'].configure,
)
async def tc_j_02_cs_21(ctx: CaseContext) -> None:
    await j_meter_values.tc_j_02_cs(ctx)
    check_station_payloads(ctx, "tc_j_02_cs_21")

@case21(
    id='TC_J_03_CS',
    title='Clock-aligned Meter Values - EventType Ended',
    block='J',
    purpose='The Ended event carries clock-aligned meter values.',
    requirements='J01.FR.02',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'the Ended event carries meterValue',
        'its sampled values have context Sample.Clock',
    ),
    fault=FaultSpec(
        name='ended_event_without_aligned_values_21',
        description='Ends the transaction without clock-aligned meter values.',
        expected_case='TC_J_03_CS',
        expected_check='the Ended event carries meterValue',
        station_switch='ended_event_without_aligned_values',
    ),
    configure=_TWINS['TC_J_03_CS'].configure,
)
async def tc_j_03_cs_21(ctx: CaseContext) -> None:
    await j_meter_values.tc_j_03_cs(ctx)
    check_station_payloads(ctx, "tc_j_03_cs_21")

@case21(
    id='TC_J_07_CS',
    title='Sampled Meter Values - EventType Started - EVSE known',
    block='J',
    purpose='The Started event carries the Transaction.Begin meter values.',
    requirements='J02.FR.01',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'the Started event carries meterValue',
        'its sampled values have context Transaction.Begin',
    ),
    fault=FaultSpec(
        name='started_without_begin_values_21',
        description='Starts the transaction without Transaction.Begin meter values.',
        expected_case='TC_J_07_CS',
        expected_check='the Started event carries meterValue',
        station_switch='started_without_begin_values',
    ),
    configure=_TWINS['TC_J_07_CS'].configure,
)
async def tc_j_07_cs_21(ctx: CaseContext) -> None:
    await j_meter_values.tc_j_07_cs(ctx)
    check_station_payloads(ctx, "tc_j_07_cs_21")

@case21(
    id='TC_J_09_CS',
    title='Sampled Meter Values - EventType Updated',
    block='J',
    purpose='Periodic meter values arrive on the transaction with triggerReason MeterValuePeriodic.',
    requirements='J02.FR.02',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'an Updated event has triggerReason MeterValuePeriodic',
        'its sampled values have context Sample.Periodic',
    ),
    fault=FaultSpec(
        name='periodic_values_wrong_trigger_21',
        description='Reports periodic meter values with the wrong triggerReason.',
        expected_case='TC_J_09_CS',
        expected_check='an Updated event has triggerReason MeterValuePeriodic',
        station_switch='periodic_values_wrong_trigger',
    ),
    configure=_TWINS['TC_J_09_CS'].configure,
)
async def tc_j_09_cs_21(ctx: CaseContext) -> None:
    await j_meter_values.tc_j_09_cs(ctx)
    check_station_payloads(ctx, "tc_j_09_cs_21")

@case21(
    id='TC_J_10_CS',
    title='Sampled Meter Values - EventType Ended',
    block='J',
    purpose='The Ended event carries Transaction.End meter values.',
    requirements='J02.FR.03',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'the Ended event carries meterValue',
        'one sampled value has context Transaction.End',
    ),
    fault=FaultSpec(
        name='ended_without_sampled_values_21',
        description='Ends the transaction without Transaction.End meter values.',
        expected_case='TC_J_10_CS',
        expected_check='one sampled value has context Transaction.End',
        station_switch='ended_without_sampled_values',
    ),
    configure=_TWINS['TC_J_10_CS'].configure,
)
async def tc_j_10_cs_21(ctx: CaseContext) -> None:
    await j_meter_values.tc_j_10_cs(ctx)
    check_station_payloads(ctx, "tc_j_10_cs_21")

@case21(
    id='TC_L_01_CS',
    title='Secure Firmware Update - Installation successful',
    block='L',
    purpose='A firmware update downloads, verifies, installs, reboots and reports the new firmware.',
    requirements='L01.FR.01',
    assertions=(
        'the status notifications run Downloading, Downloaded, SignatureVerified, Installing, InstallRebooting',
        'the reboot reports reason FirmwareUpdate',
        'a SecurityEventNotification type FirmwareUpdated is sent',
        'the connectors report Available again',
    ),
    fault=FaultSpec(
        name='firmware_stops_after_download_21',
        description='Never installs the firmware it downloaded.',
        expected_case='TC_L_01_CS',
        expected_check='the firmware status notifications follow',
        station_switch='firmware_stops_after_download',
    ),
)
async def tc_l_01_cs_21(ctx: CaseContext) -> None:
    await l_firmware.tc_l_01_cs(ctx)
    check_station_payloads(ctx, "tc_l_01_cs_21")

@case21(
    id='TC_L_02_CS',
    title='Secure Firmware Update - InstallScheduled',
    block='L',
    purpose='The station may schedule the installation: InstallScheduled then Installing.',
    requirements='L01.FR.01',
    assertions=(
        'the status notifications include InstallScheduled before Installing',
    ),
    fault=FaultSpec(
        name='firmware_skips_install_scheduled_21',
        description='Installs without reporting InstallScheduled.',
        expected_case='TC_L_02_CS',
        expected_check="L02: the firmware status notifications follow ['Downloading', 'Downloaded', 'SignatureVerified', 'InstallScheduled', 'Installing', 'InstallRebooting']",
        station_switch='firmware_skips_install_scheduled',
    ),
    configure=_TWINS['TC_L_02_CS'].configure,
)
async def tc_l_02_cs_21(ctx: CaseContext) -> None:
    await l_firmware.tc_l_02_cs(ctx)
    check_station_payloads(ctx, "tc_l_02_cs_21")

@case21(
    id='TC_L_03_CS',
    title='Secure Firmware Update - DownloadScheduled',
    block='L',
    purpose='The station may schedule the download: DownloadScheduled then Downloading.',
    requirements='L01.FR.01',
    assertions=(
        'the status notifications include DownloadScheduled before Downloading',
    ),
    fault=FaultSpec(
        name='firmware_skips_download_scheduled_21',
        description='Downloads without reporting DownloadScheduled.',
        expected_case='TC_L_03_CS',
        expected_check="L03: the firmware status notifications follow ['DownloadScheduled', 'Downloading', 'Downloaded', 'SignatureVerified', 'Installing', 'InstallRebooting']",
        station_switch='firmware_skips_download_scheduled',
    ),
)
async def tc_l_03_cs_21(ctx: CaseContext) -> None:
    await l_firmware.tc_l_03_cs(ctx)
    check_station_payloads(ctx, "tc_l_03_cs_21")

@case21(
    id='TC_L_05_CS',
    title='Secure Firmware Update - InvalidCertificate',
    block='L',
    purpose='A firmware signing certificate the station does not trust is refused.',
    requirements='L01.FR.02',
    assertions=(
        'UpdateFirmwareResponse status is InvalidCertificate or RevokedCertificate',
    ),
    fault=FaultSpec(
        name='firmware_accepts_bad_certificate_21',
        description='Accepts a firmware update whose signing certificate is not trusted.',
        expected_case='TC_L_05_CS',
        expected_check='UpdateFirmwareResponse status is InvalidCertificate or RevokedCertificate',
        station_switch='firmware_accepts_bad_certificate',
    ),
)
async def tc_l_05_cs_21(ctx: CaseContext) -> None:
    await l_firmware.tc_l_05_cs(ctx)
    check_station_payloads(ctx, "tc_l_05_cs_21")

@case21(
    id='TC_L_06_CS',
    title='Secure Firmware Update - InvalidSignature',
    block='L',
    purpose='A firmware image whose signature does not verify is not installed.',
    requirements='L01.FR.02',
    assertions=(
        'the status notifications report InvalidSignature after Downloaded',
        'a SecurityEventNotification type InvalidFirmwareSignature is sent',
    ),
    fault=FaultSpec(
        name='firmware_installs_invalid_signature_21',
        description='Installs firmware whose signature does not verify.',
        expected_case='TC_L_06_CS',
        expected_check="L06: the firmware status notifications follow ['Downloading', 'Downloaded', 'InvalidSignature']",
        station_switch='firmware_installs_invalid_signature',
    ),
)
async def tc_l_06_cs_21(ctx: CaseContext) -> None:
    await l_firmware.tc_l_06_cs(ctx)
    check_station_payloads(ctx, "tc_l_06_cs_21")

@case21(
    id='TC_L_07_CS',
    title='Secure Firmware Update - DownloadFailed',
    block='L',
    purpose='A download that fails is reported and nothing is installed.',
    requirements='L01.FR.02',
    assertions=(
        'the status notifications report DownloadFailed',
        'no Installing status follows',
    ),
    fault=FaultSpec(
        name='firmware_hides_download_failure_21',
        description='Reports Downloaded although the download failed.',
        expected_case='TC_L_07_CS',
        expected_check="L07: the firmware status notifications follow ['Downloading', 'DownloadFailed']",
        station_switch='firmware_hides_download_failure',
    ),
)
async def tc_l_07_cs_21(ctx: CaseContext) -> None:
    await l_firmware.tc_l_07_cs(ctx)
    check_station_payloads(ctx, "tc_l_07_cs_21")

@case21(
    id='TC_L_08_CS',
    title='Secure Firmware Update - InstallVerificationFailed or InstallationFailed',
    block='L',
    purpose='The scheduled download path still ends in a full install.',
    requirements='L01.FR.01',
    assertions=(
        'the status notifications include DownloadScheduled and InstallRebooting',
    ),
    fault=FaultSpec(
        name='firmware_scheduled_path_broken_21',
        description='Loses the scheduled download path.',
        expected_case='TC_L_08_CS',
        expected_check="L08: the firmware status notifications follow ['DownloadScheduled', 'Downloading', 'Downloaded', 'SignatureVerified', 'Installing', 'InstallRebooting']",
        station_switch='firmware_scheduled_path_broken',
    ),
)
async def tc_l_08_cs_21(ctx: CaseContext) -> None:
    await l_firmware.tc_l_08_cs(ctx)
    check_station_payloads(ctx, "tc_l_08_cs_21")

@case21(
    id='TC_L_18_CS',
    title='Secure Firmware Update - Missing firmware signing certificate and signature',
    block='L',
    purpose='An update without a signing certificate and signature is refused.',
    requirements='L01.FR.02',
    assertions=(
        'UpdateFirmwareResponse status is Rejected or InvalidCertificate',
    ),
    fault=FaultSpec(
        name='firmware_accepts_missing_signature_21',
        description='Accepts an update with no signing certificate and no signature.',
        expected_case='TC_L_18_CS',
        expected_check='UpdateFirmwareResponse status is Rejected or InvalidCertificate',
        station_switch='firmware_accepts_missing_signature',
    ),
)
async def tc_l_18_cs_21(ctx: CaseContext) -> None:
    await l_firmware.tc_l_18_cs(ctx)
    check_station_payloads(ctx, "tc_l_18_cs_21")

@case21(
    id='TC_M_12_CS',
    title='Retrieve certificates from Charging Station - CSMSRootCertificate',
    block='M',
    purpose='The station lists the CSMS root it was configured with.',
    requirements='M02.FR.01',
    assertions=(
        'GetInstalledCertificateIdsResponse status is Accepted',
        'the chain contains a CSMSRootCertificate entry',
    ),
    fault=FaultSpec(
        name='csms_root_not_listed_21',
        description='Lists no CSMS root although one is configured.',
        expected_case='TC_M_12_CS',
        expected_check='the chain contains a CSMSRootCertificate entry',
        station_switch='csms_root_not_listed',
    ),
)
async def tc_m_12_cs_21(ctx: CaseContext) -> None:
    await m_certificates.tc_m_12_cs(ctx)
    check_station_payloads(ctx, "tc_m_12_cs_21")

@case21(
    id='TC_M_13_CS',
    title='Retrieve certificates from Charging Station - ManufacturerRootCertificate',
    block='M',
    purpose='An installed manufacturer root is listed on request.',
    requirements='M02.FR.01',
    assertions=(
        'GetInstalledCertificateIdsResponse status is Accepted',
        'the chain contains a ManufacturerRootCertificate entry',
    ),
    fault=FaultSpec(
        name='manufacturer_root_not_listed_21',
        description='Lists no manufacturer root although one is installed.',
        expected_case='TC_M_13_CS',
        expected_check='the chain contains a ManufacturerRootCertificate entry',
        station_switch='manufacturer_root_not_listed',
    ),
)
async def tc_m_13_cs_21(ctx: CaseContext) -> None:
    await m_certificates.tc_m_13_cs(ctx)
    check_station_payloads(ctx, "tc_m_13_cs_21")

@case21(
    id='TC_M_17_CS',
    title='Retrieve certificates from Charging Station - CSMSRootCertificate & ManufacturerRootCertificate',
    block='M',
    purpose='Both root types can be listed, one request per type.',
    requirements='M02.FR.01',
    assertions=(
        'the CSMS root request returns a CSMSRootCertificate',
        'the manufacturer request returns a ManufacturerRootCertificate',
    ),
    fault=FaultSpec(
        name='both_roots_not_listed_21',
        description='Answers only one of the two certificate types.',
        expected_case='TC_M_17_CS',
        expected_check='the manufacturer request returns a ManufacturerRootCertificate',
        station_switch='both_roots_not_listed',
    ),
)
async def tc_m_17_cs_21(ctx: CaseContext) -> None:
    await m_certificates.tc_m_17_cs(ctx)
    check_station_payloads(ctx, "tc_m_17_cs_21")

@case21(
    id='TC_M_18_CS',
    title='Retrieve certificates from Charging Station - All certificateTypes',
    block='M',
    purpose='A request without a certificateType returns every stored certificate type.',
    requirements='M02.FR.01',
    assertions=(
        'the chain contains both a CSMSRootCertificate and a ManufacturerRootCertificate entry',
    ),
    fault=FaultSpec(
        name='all_types_incomplete_21',
        description='Returns only one certificate type when all were asked for.',
        expected_case='TC_M_18_CS',
        expected_check='the chain contains both a CSMSRootCertificate and a ManufacturerRootCertificate entry',
        station_switch='all_types_incomplete',
    ),
)
async def tc_m_18_cs_21(ctx: CaseContext) -> None:
    await m_certificates.tc_m_18_cs(ctx)
    check_station_payloads(ctx, "tc_m_18_cs_21")

@case21(
    id='TC_M_19_CS',
    title='Retrieve certificates from Charging Station - No matching certificate found',
    block='M',
    purpose='A certificate type with nothing installed is answered NotFound without a chain.',
    requirements='M02.FR.02',
    assertions=(
        'GetInstalledCertificateIdsResponse status is NotFound',
        'certificateHashDataChain is omitted',
    ),
    fault=FaultSpec(
        name='not_found_with_empty_chain_21',
        description='Answers Accepted with an empty chain instead of NotFound.',
        expected_case='TC_M_19_CS',
        expected_check='GetInstalledCertificateIdsResponse status is NotFound',
        station_switch='not_found_with_empty_chain',
    ),
)
async def tc_m_19_cs_21(ctx: CaseContext) -> None:
    await m_certificates.tc_m_19_cs(ctx)
    check_station_payloads(ctx, "tc_m_19_cs_21")

@case21(
    id='TC_M_20_CS',
    title='Delete a certificate from a Charging Station - Success',
    block='M',
    purpose='An installed certificate can be deleted by its hash data.',
    requirements='M03.FR.01',
    assertions=(
        'DeleteCertificateResponse status is Accepted',
        'the certificate is no longer listed',
    ),
    fault=FaultSpec(
        name='delete_certificate_not_removed_21',
        description='Answers Accepted but keeps the certificate.',
        expected_case='TC_M_20_CS',
        expected_check='the certificate is no longer listed',
        station_switch='delete_certificate_not_removed',
    ),
)
async def tc_m_20_cs_21(ctx: CaseContext) -> None:
    await m_certificates.tc_m_20_cs(ctx)
    check_station_payloads(ctx, "tc_m_20_cs_21")

@case21(
    id='TC_M_22_CS',
    title='Delete a certificate from a Charging Station - No matching certificate found',
    block='M',
    purpose='Deleting a certificate the station does not have is answered NotFound.',
    requirements='M03.FR.01',
    assertions=(
        'DeleteCertificateResponse status is NotFound',
    ),
    fault=FaultSpec(
        name='delete_unknown_certificate_accepted_21',
        description='Accepts a delete for a certificate it does not have.',
        expected_case='TC_M_22_CS',
        expected_check='DeleteCertificateResponse status is NotFound',
        station_switch='delete_unknown_certificate_accepted',
    ),
)
async def tc_m_22_cs_21(ctx: CaseContext) -> None:
    await m_certificates.tc_m_22_cs(ctx)
    check_station_payloads(ctx, "tc_m_22_cs_21")

@case21(
    id='TC_M_01_CS',
    title='Install CA certificate - CSMSRootCertificate',
    block='M',
    purpose='A CSMS root certificate is installed and then listed as a CSMS root.',
    requirements='M01.FR.01',
    assertions=(
        'InstallCertificateResponse status is Accepted',
        'GetInstalledCertificateIds lists it as CSMSRootCertificate',
    ),
    fault=FaultSpec(
        name='install_csms_root_not_stored_21',
        description='Accepts a CSMS root but does not store it.',
        expected_case='TC_M_01_CS',
        expected_check='GetInstalledCertificateIds lists it as CSMSRootCertificate',
        station_switch='install_csms_root_not_stored',
    ),
)
async def tc_m_01_cs_21(ctx: CaseContext) -> None:
    await m_certificates.tc_m_01_cs(ctx)
    check_station_payloads(ctx, "tc_m_01_cs_21")

@case21(
    id='TC_M_02_CS',
    title='Install CA certificate - ManufacturerRootCertificate',
    block='M',
    purpose='A manufacturer root certificate is installed and listed as such.',
    requirements='M01.FR.01',
    assertions=(
        'InstallCertificateResponse status is Accepted',
        'GetInstalledCertificateIds lists it as ManufacturerRootCertificate',
    ),
    fault=FaultSpec(
        name='install_manufacturer_root_not_stored_21',
        description='Accepts a manufacturer root but does not store it.',
        expected_case='TC_M_02_CS',
        expected_check='GetInstalledCertificateIds lists it as ManufacturerRootCertificate',
        station_switch='install_manufacturer_root_not_stored',
    ),
)
async def tc_m_02_cs_21(ctx: CaseContext) -> None:
    await m_certificates.tc_m_02_cs(ctx)
    check_station_payloads(ctx, "tc_m_02_cs_21")

@case21(
    id='TC_M_07_CS',
    title='Install CA certificate - Rejected - Certificate invalid',
    block='M',
    purpose='A certificate that does not parse is refused and not stored.',
    requirements='M01.FR.02',
    assertions=(
        'InstallCertificateResponse status is Rejected',
        'GetInstalledCertificateIds does not list it',
    ),
    fault=FaultSpec(
        name='install_invalid_certificate_accepted_21',
        description='Accepts a certificate that does not parse.',
        expected_case='TC_M_07_CS',
        expected_check='InstallCertificateResponse status is Rejected',
        station_switch='install_invalid_certificate_accepted',
    ),
)
async def tc_m_07_cs_21(ctx: CaseContext) -> None:
    await m_certificates.tc_m_07_cs(ctx)
    check_station_payloads(ctx, "tc_m_07_cs_21")

@case21(
    id='TC_N_25_CS',
    title='Retrieve Log Information - Diagnostics Log - Success',
    block='N',
    purpose='A diagnostics log upload reports Uploading then Uploaded with the request id.',
    requirements='N01.FR.01',
    assertions=(
        'GetLogResponse status is Accepted with a filename',
        'LogStatusNotification reports Uploading then Uploaded for that requestId',
    ),
    fault=FaultSpec(
        name='log_upload_never_reports_21',
        description='Accepts the log request but never reports the upload.',
        expected_case='TC_N_25_CS',
        expected_check='LogStatusNotification reports Uploading then Uploaded for that requestId',
        station_switch='log_upload_never_reports',
    ),
)
async def tc_n_25_cs_21(ctx: CaseContext) -> None:
    await n_diagnostics.tc_n_25_cs(ctx)
    check_station_payloads(ctx, "tc_n_25_cs_21")

@case21(
    id='TC_N_26_CS',
    title='Retrieve Log Information - Diagnostics Log - Upload failed',
    block='N',
    purpose='A failed upload is reported with one of the failure statuses.',
    requirements='N01.FR.02',
    assertions=(
        'LogStatusNotification reports Uploading',
        'then UploadFailure, BadMessage, NotSupportedOperation or PermissionDenied',
    ),
    fault=FaultSpec(
        name='log_upload_failure_hidden_21',
        description='Reports Uploaded although the upload failed.',
        expected_case='TC_N_26_CS',
        expected_check='then UploadFailure, BadMessage, NotSupportedOperation or PermissionDenied',
        station_switch='log_upload_failure_hidden',
    ),
)
async def tc_n_26_cs_21(ctx: CaseContext) -> None:
    await n_diagnostics.tc_n_26_cs(ctx)
    check_station_payloads(ctx, "tc_n_26_cs_21")

@case21(
    id='TC_N_35_CS',
    title='Retrieve Log Information - Security Log - Success',
    block='N',
    purpose='A security log upload reports Uploading then Uploaded.',
    requirements='N01.FR.01',
    assertions=(
        'GetLogResponse status is Accepted',
        'LogStatusNotification reports Uploading then Uploaded for that requestId',
    ),
    fault=FaultSpec(
        name='security_log_upload_never_reports_21',
        description='Never reports the security log upload.',
        expected_case='TC_N_35_CS',
        expected_check='LogStatusNotification reports Uploading then Uploaded for that requestId',
        station_switch='security_log_upload_never_reports',
    ),
)
async def tc_n_35_cs_21(ctx: CaseContext) -> None:
    await n_diagnostics.tc_n_35_cs(ctx)
    check_station_payloads(ctx, "tc_n_35_cs_21")

@case21(
    id='TC_N_32_CS',
    title='Clear Customer Information - Clear and no report',
    block='N',
    purpose='Clearing without report sends no notification. The request sets clear true, so on a station that stores customer records this deletes them, and nothing in the suite puts them back.',
    requirements='N03.FR.01',
    preconditions='A transaction has taken place',
    assertions=(
        'ClearCustomerInformationResponse status is Accepted',
        'no NotifyCustomerInformationRequest is sent',
    ),
    fault=FaultSpec(
        name='clear_without_report_notifies_21',
        description='Reports data although report was false.',
        expected_case='TC_N_32_CS',
        expected_check='no NotifyCustomerInformationRequest is sent',
        station_switch='clear_without_report_notifies',
    ),
)
async def tc_n_32_cs_21(ctx: CaseContext) -> None:
    await n_diagnostics.tc_n_32_cs(ctx)
    check_station_payloads(ctx, "tc_n_32_cs_21")

@case21(
    id='TC_P_01_CS',
    title='Data Transfer to the Charging Station - Unknown VendorId / Unknown MessageId',
    block='P',
    purpose='A vendor the station does not implement is refused with one of the Unknown/Rejected statuses.',
    requirements='P01.FR.01',
    assertions=(
        'DataTransferResponse status is UnknownVendorId, UnknownMessageId or Rejected',
    ),
    fault=FaultSpec(
        name='unknown_vendor_data_transfer_accepted_21',
        description='Accepts a DataTransfer for a vendor it does not implement.',
        expected_case='TC_P_01_CS',
        expected_check='DataTransferResponse status is UnknownVendorId, UnknownMessageId or Rejected',
        station_switch='unknown_vendor_data_transfer_accepted',
    ),
)
async def tc_p_01_cs_21(ctx: CaseContext) -> None:
    await p_data_transfer.tc_p_01_cs(ctx)
    check_station_payloads(ctx, "tc_p_01_cs_21")

@case21(
    id='TC_P_03_CS',
    title='CustomData - Receive custom data',
    block='P',
    purpose='A value written with SetVariables can be read back with GetVariables.',
    requirements='P02.FR.01',
    assertions=(
        'SetVariablesResponse reports Accepted for OfflineThreshold',
        'GetVariablesResponse returns 200 for OfflineThreshold',
    ),
    fault=FaultSpec(
        name='custom_data_not_stored_21',
        description='Accepts SetVariables but does not store the value.',
        expected_case='TC_P_03_CS',
        expected_check='GetVariablesResponse returns 200 for OfflineThreshold',
        station_switch='custom_data_not_stored',
    ),
)
async def tc_p_03_cs_21(ctx: CaseContext) -> None:
    await p_data_transfer.tc_p_03_cs(ctx)
    check_station_payloads(ctx, "tc_p_03_cs_21")
