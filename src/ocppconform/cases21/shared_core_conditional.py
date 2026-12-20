"""OCPP 2.1 conditional Core cases that the 2.0.1 Edition 4 list already carries.

Each of these has the same use case id, the same requirement list and the same tool
validations in both documents, so the 2.1 case runs the 2.0.1 body. A fault name is per
case, so each 2.1 case owns one whose station switch is the 2.0.1 switch. The four cases
whose validations text differed between the documents were compared line by line: three of
them (TC_F_27, TC_N_56, TC_I_07) differ only in a page header the extraction carried into
the text, so they are here. TC_N_01 differs in substance - the 2.1 validations are longer -
and is not here until that is understood. The reservation cases needed a change in the 2.0.1 body
first: 2.1 sends a ReserveNow for an EVSE as an `evse` object where 2.0.1 sends an
`evseId`, so the body now builds that part with `common.reserve_target`, which asks the
station which shape it speaks. TC_M_30 and M_31 are still absent: their messages differ
in the same way and are not ported yet.
"""

from __future__ import annotations

from dataclasses import replace

from ..case import CaseContext
from ..case import CASES as _CASES
from ..faults import FaultSpec
from ..cases import _common as common
from ..cases import (
    c_authorization as c_authorization,
    d_local_list as d_local_list,
    e_transactions as e_transactions,
    f_remote_control as f_remote_control,
    g_availability as g_availability,
    h_reservation as h_reservation,
    i_tariff as i_tariff,
    j_meter_values as j_meter_values,
    k_charging_profiles as k_charging_profiles,
    k_edition4 as k_edition4,
    l_firmware as l_firmware,
    m_certificates as m_certificates,
    n_diagnostics as n_diagnostics,
    n_monitoring as n_monitoring,
    o_display as o_display,
    p_custom_data as p_custom_data,
)
from . import case21
from ._schema_checks import check_station_payloads

#: The 2.0.1 case each 2.1 case here runs; its configure belongs to the case, not the body.
_TWINS = {case.id: case for case in _CASES}


@case21(
    id='TC_E_38_CS',
    title='Local start transaction - EV not ready',
    block='E',
    purpose='An EV that is not ready leaves the transaction in chargingState SuspendedEV.',
    requirements='E02.FR.01',
    preconditions='State is Authorized',
    assertions=(
        'an Updated event reports chargingState SuspendedEV',
    ),
    fault=FaultSpec(
        name='ev_not_ready_reports_charging_21',
        description='Reports Charging although the EV is not ready.',
        expected_case='TC_E_38_CS',
        expected_check='an Updated event reports chargingState SuspendedEV',
        station_switch='ev_not_ready_reports_charging',
    ),
)
async def tc_e_38_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_38_cs(ctx)
    check_station_payloads(ctx, "tc_e_38_cs_21")

@case21(
    id='TC_C_56_CS',
    title='Local start transaction - Authorization Unknown',
    block='C',
    purpose='An unknown idToken starts nothing.',
    requirements='C01.FR.02',
    preconditions='EVConnectedPreSession',
    assertions=(
        'the AuthorizeRequest carries the unknown idToken',
        'no TransactionEventRequest follows the refused authorization',
    ),
    fault=FaultSpec(
        name='authorize_accepts_unknown_21',
        description='Starts a transaction after AuthorizeResponse returned status Unknown.',
        expected_case='TC_C_56_CS',
        expected_check='no TransactionEventRequest follows the refused authorization',
        station_switch='authorize_accepts_unknown',
    ),
)
async def tc_c_56_cs_21(ctx: CaseContext) -> None:
    await c_authorization.tc_c_56_cs(ctx)
    check_station_payloads(ctx, "tc_c_56_cs_21")

@case21(
    id='TC_E_06_CS',
    title='Local Stop Transaction - Accepted',
    block='E',
    purpose='A local stop ends the transaction and frees the connector.',
    requirements='E04.FR.01',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'the Ended event has triggerReason StopAuthorized and stoppedReason Local',
        'the connector reports Available',
    ),
    fault=FaultSpec(
        name='local_stop_keeps_transaction_21',
        description='Keeps the transaction open after a local stop.',
        expected_case='TC_E_06_CS',
        expected_check='triggerReason is StopAuthorized',
        station_switch='local_stop_keeps_transaction',
    ),
)
async def tc_e_06_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_06_cs(ctx)
    check_station_payloads(ctx, "tc_e_06_cs_21")

@case21(
    id='TC_C_39_CS',
    title='Authorization by GroupId - Success',
    block='C',
    purpose='A second idToken in the same group may stop the session.',
    requirements='C04.FR.01',
    preconditions='EVConnectedPreSession',
    assertions=(
        'the first token starts the transaction',
        'the second token in the group stops it',
    ),
    fault=FaultSpec(
        name='group_id_ignored_21',
        description='Ignores the groupIdToken of an AuthorizeResponse, so a group token cannot stop the session.',
        expected_case='TC_C_39_CS',
        expected_check='the second token in the group stops the transaction',
        station_switch='group_id_ignored',
    ),
)
async def tc_c_39_cs_21(ctx: CaseContext) -> None:
    await c_authorization.tc_c_39_cs(ctx)
    check_station_payloads(ctx, "tc_c_39_cs_21")

@case21(
    id='TC_C_45_CS',
    title='Authorization by GroupId - Master pass - Not able to start transaction',
    block='C',
    purpose='The master pass authorizes but never starts a transaction.',
    requirements='C04.FR.02',
    assertions=(
        'no transaction starts on the master pass',
    ),
    fault=FaultSpec(
        name='master_pass_starts_transaction_21',
        description='Starts a transaction when the master pass is presented.',
        expected_case='TC_C_45_CS',
        expected_check='no transaction starts on the master pass',
        station_switch='master_pass_starts_transaction',
    ),
    configure=_TWINS['TC_C_45_CS'].configure,
)
async def tc_c_45_cs_21(ctx: CaseContext) -> None:
    await c_authorization.tc_c_45_cs(ctx)
    check_station_payloads(ctx, "tc_c_45_cs_21")

@case21(
    id='TC_C_42_CS',
    title='Authorization by GroupId - Not stopped by GroupId',
    block='C',
    purpose='An invalid token in the group does not stop the session.',
    requirements='C04.FR.01',
    preconditions='EVConnectedPreSession',
    assertions=(
        'the invalid group token is refused',
        'the transaction keeps running',
    ),
    fault=FaultSpec(
        name='invalid_group_token_stops_42_21',
        description='Stops the transaction when an invalid token that carries the same group idToken is presented.',
        expected_case='TC_C_42_CS',
        expected_check='the transaction keeps running',
        station_switch='invalid_group_token_stops',
    ),
    configure=_TWINS['TC_C_42_CS'].configure,
)
async def tc_c_42_cs_21(ctx: CaseContext) -> None:
    await c_authorization.tc_c_42_cs(ctx)
    check_station_payloads(ctx, "tc_c_42_cs_21")

@case21(
    id='TC_C_26_CS',
    title='Offline Authorization - Unknown Id',
    block='C',
    purpose='An unknown token used offline starts a transaction that the CSMS then calls invalid.',
    requirements='C11.FR.02',
    assertions=(
        'the queued events are marked offline',
        'one event reports chargingState SuspendedEVSE',
    ),
    fault=FaultSpec(
        name='offline_unknown_id_starts_charging_21',
        description='Starts charging for an unknown idToken used while offline.',
        expected_case='TC_C_26_CS',
        expected_check='C26: the transaction is suspended instead of ended',
        station_switch='offline_unknown_id_starts_charging',
    ),
    configure=_TWINS['TC_C_26_CS'].configure,
)
async def tc_c_26_cs_21(ctx: CaseContext) -> None:
    await c_authorization.tc_c_26_cs(ctx)
    check_station_payloads(ctx, "tc_c_26_cs_21")

@case21(
    id='TC_C_47_CS',
    title='Stop Transaction with a Master Pass - All transactions',
    block='C',
    purpose='The master pass stops every transaction.',
    requirements='C04.FR.02',
    assertions=(
        'every transaction ends with stoppedReason MasterPass',
        'both EVSEs are free again',
    ),
    fault=FaultSpec(
        name='master_pass_wrong_reason_21',
        description='Ends a master-pass stop with stoppedReason Local instead of MasterPass.',
        expected_case='TC_C_47_CS',
        expected_check='the stop carries stoppedReason MasterPass',
        station_switch='master_pass_wrong_reason',
    ),
    configure=_TWINS['TC_C_47_CS'].configure,
)
async def tc_c_47_cs_21(ctx: CaseContext) -> None:
    await c_authorization.tc_c_47_cs(ctx)
    check_station_payloads(ctx, "tc_c_47_cs_21")

@case21(
    id='TC_C_48_CS',
    title='Stop Transaction with a Master Pass - Specific transaction',
    block='C',
    purpose='The master pass stops only the selected transaction.',
    requirements='C04.FR.02',
    assertions=(
        'the selected transaction ends with stoppedReason MasterPass',
        'the other EVSE keeps charging',
    ),
    fault=FaultSpec(
        name='master_pass_stops_all_evse_21',
        description='Stops every transaction when the master pass was used to stop one.',
        expected_case='TC_C_48_CS',
        expected_check='the other EVSE keeps charging',
        station_switch='master_pass_stops_all_evse',
    ),
    configure=_TWINS['TC_C_48_CS'].configure,
)
async def tc_c_48_cs_21(ctx: CaseContext) -> None:
    await c_authorization.tc_c_48_cs(ctx)
    check_station_payloads(ctx, "tc_c_48_cs_21")

@case21(
    id='TC_C_49_CS',
    title='Stop Transaction with a Master Pass - Without UI',
    block='C',
    purpose='Without a UI the master pass stops every transaction.',
    requirements='C04.FR.02',
    assertions=(
        'every transaction ends with stoppedReason MasterPass',
    ),
    fault=FaultSpec(
        name='master_pass_no_stop_21',
        description='Answers the master pass but stops nothing.',
        expected_case='TC_C_49_CS',
        expected_check='C49: the stop carries stoppedReason MasterPass',
        station_switch='master_pass_no_stop',
    ),
    configure=_TWINS['TC_C_49_CS'].configure,
)
async def tc_c_49_cs_21(ctx: CaseContext) -> None:
    await c_authorization.tc_c_49_cs(ctx)
    check_station_payloads(ctx, "tc_c_49_cs_21")

@case21(
    id='TC_C_32_CS',
    title='Store Authorization Data in the Authorization Cache - Persistent over reboot',
    block='C',
    purpose='A cache entry survives a reboot and still authorizes locally.',
    requirements='C11.FR.01',
    assertions=(
        'the cached token authorizes after a reboot',
        'no AuthorizeRequest is sent',
    ),
    fault=FaultSpec(
        name='cache_lost_on_reboot_21',
        description='Forgets the authorization cache when it reboots.',
        expected_case='TC_C_32_CS',
        expected_check='no AuthorizeRequest is sent',
        station_switch='cache_lost_on_reboot',
    ),
    configure=_TWINS['TC_C_32_CS'].configure,
)
async def tc_c_32_cs_21(ctx: CaseContext) -> None:
    await c_authorization.tc_c_32_cs(ctx)
    check_station_payloads(ctx, "tc_c_32_cs_21")

@case21(
    id='TC_C_33_CS',
    title='Store Authorization Data in the Authorization Cache - Update on AuthorizeResponse',
    block='C',
    purpose='An accepted AuthorizeResponse fills the cache, so the next presentation is local.',
    requirements='C11.FR.01',
    assertions=(
        'the first presentation asks the CSMS',
        'the second presentation does not',
    ),
    fault=FaultSpec(
        name='cache_not_updated_from_authorize_21',
        description='Does not store an accepted token in the authorization cache.',
        expected_case='TC_C_33_CS',
        expected_check='the second presentation does not',
        station_switch='cache_not_updated_from_authorize',
    ),
    configure=_TWINS['TC_C_33_CS'].configure,
)
async def tc_c_33_cs_21(ctx: CaseContext) -> None:
    await c_authorization.tc_c_33_cs(ctx)
    check_station_payloads(ctx, "tc_c_33_cs_21")

@case21(
    id='TC_C_34_CS',
    title='Store Authorization Data in the Authorization Cache - Update on TransactionResponse',
    block='C',
    purpose='A TransactionEventResponse that rejects the token updates the cache.',
    requirements='C11.FR.01',
    preconditions='IdTokenCached, EVConnectedPreSession',
    assertions=(
        'the first presentation starts from the cache',
        'after the CSMS rejects it, the next presentation asks the CSMS',
    ),
    fault=FaultSpec(
        name='cache_not_updated_from_tx_response_21',
        description='Ignores the idTokenInfo.status of a TransactionEventResponse when updating the cache.',
        expected_case='TC_C_34_CS',
        expected_check='after the CSMS rejects it, the next presentation asks the CSMS',
        station_switch='cache_not_updated_from_tx_response',
    ),
    configure=_TWINS['TC_C_34_CS'].configure,
)
async def tc_c_34_cs_21(ctx: CaseContext) -> None:
    await c_authorization.tc_c_34_cs(ctx)
    check_station_payloads(ctx, "tc_c_34_cs_21")

@case21(
    id='TC_C_36_CS',
    title='Store Authorization Data in the Authorization Cache - LocalPreAuthorize = false',
    block='C',
    purpose='With LocalPreAuthorize false the cache is not consulted before the CSMS.',
    requirements='C11.FR.03',
    preconditions='IdTokenCached',
    assertions=(
        'an AuthorizeRequest is sent for a cached token',
    ),
    fault=FaultSpec(
        name='preauthorize_ignored_21',
        description='Consults the authorization cache even though LocalPreAuthorize is false.',
        expected_case='TC_C_36_CS',
        expected_check='Authorized: AuthorizeRequest carries the configured idToken',
        station_switch='preauthorize_ignored',
    ),
    configure=_TWINS['TC_C_36_CS'].configure,
)
async def tc_c_36_cs_21(ctx: CaseContext) -> None:
    await c_authorization.tc_c_36_cs(ctx)
    check_station_payloads(ctx, "tc_c_36_cs_21")

@case21(
    id='TC_C_46_CS',
    title='Store Authorization Data in the Authorization Cache - AuthCacheLifeTime',
    block='C',
    purpose='A cache entry stops being used once AuthCacheCtrlr.LifeTime has passed.',
    requirements='C11.FR.05',
    assertions=(
        'the cache entry is used while it is fresh',
        'after LifeTime it is not',
    ),
    fault=FaultSpec(
        name='cache_lifetime_ignored_21',
        description='Keeps using an authorization cache entry after AuthCacheCtrlr.LifeTime has passed.',
        expected_case='TC_C_46_CS',
        expected_check='after LifeTime it is not',
        station_switch='cache_lifetime_ignored',
    ),
    configure=_TWINS['TC_C_46_CS'].configure,
)
async def tc_c_46_cs_21(ctx: CaseContext) -> None:
    await c_authorization.tc_c_46_cs(ctx)
    check_station_payloads(ctx, "tc_c_46_cs_21")

@case21(
    id='TC_C_37_CS',
    title='Clear Authorization Data in Authorization Cache - Accepted',
    block='C',
    purpose='ClearCache empties the cache, so the next presentation asks the CSMS.',
    requirements='C11.FR.07',
    preconditions='IdTokenCached',
    assertions=(
        'ClearCacheResponse status is Accepted',
        'the next presentation sends an AuthorizeRequest',
    ),
    fault=FaultSpec(
        name='clear_cache_keeps_entries_21',
        description='Answers ClearCache Accepted but keeps the cache entries.',
        expected_case='TC_C_37_CS',
        expected_check='the next presentation sends an AuthorizeRequest',
        station_switch='clear_cache_keeps_entries',
    ),
    configure=_TWINS['TC_C_37_CS'].configure,
)
async def tc_c_37_cs_21(ctx: CaseContext) -> None:
    await c_authorization.tc_c_37_cs(ctx)
    check_station_payloads(ctx, "tc_c_37_cs_21")

@case21(
    id='TC_C_38_CS',
    title='Clear Authorization Data in Authorization Cache - Rejected',
    block='C',
    purpose='ClearCache is refused when caching is disabled.',
    requirements='C11.FR.07',
    assertions=(
        'ClearCacheResponse status is Rejected',
    ),
    fault=FaultSpec(
        name='clear_cache_accepted_when_disabled_21',
        description='Accepts ClearCache although the authorization cache is disabled.',
        expected_case='TC_C_38_CS',
        expected_check='ClearCacheResponse status is Rejected',
        station_switch='clear_cache_accepted_when_disabled',
    ),
    configure=_TWINS['TC_C_38_CS'].configure,
    notes=(
        'Errata 2026-11 6.2.15 (page 147) removed the IdTokenCached memory state from this case, because '
        'there is nothing to cache while the authorization cache is disabled. The case never seeded the '
        'cache, so it already ran the state the document now describes.',
    ),
)
async def tc_c_38_cs_21(ctx: CaseContext) -> None:
    await c_authorization.tc_c_38_cs(ctx)
    check_station_payloads(ctx, "tc_c_38_cs_21")

@case21(
    id='TC_C_41_CS',
    title='Authorization by GroupId - Success with Authorization Cache',
    block='C',
    purpose='Two cached tokens of one group: the second stops the session.',
    requirements='C04.FR.01, C11.FR.02',
    preconditions='IdTokenCached for both tokens, EVConnectedPreSession',
    assertions=(
        'both presentations are served from the cache',
        'the second token stops the transaction',
    ),
    fault=FaultSpec(
        name='cached_group_id_ignored_21',
        description='Ignores the group of cached tokens, so a group token cannot stop the session.',
        expected_case='TC_C_41_CS',
        expected_check='the second token in the group stops the transaction',
        station_switch='cached_group_id_ignored',
    ),
    configure=_TWINS['TC_C_41_CS'].configure,
)
async def tc_c_41_cs_21(ctx: CaseContext) -> None:
    await c_authorization.tc_c_41_cs(ctx)
    check_station_payloads(ctx, "tc_c_41_cs_21")

@case21(
    id='TC_C_44_CS',
    title='Authorization by GroupId - Invalid status with Authorization Cache',
    block='C',
    purpose='A cached invalid token is still refused and does not stop the session.',
    requirements='C04.FR.01, C11.FR.02',
    preconditions='IdTokenCached for both tokens, EVConnectedPreSession',
    assertions=(
        'an AuthorizeRequest is sent for the cached invalid token',
        'the transaction keeps running',
    ),
    fault=FaultSpec(
        name='cached_invalid_group_stops_21',
        description='Stops the transaction when a cached Invalid token of the same group is presented.',
        expected_case='TC_C_44_CS',
        expected_check='the transaction keeps running',
        station_switch='cached_invalid_group_stops',
    ),
    configure=_TWINS['TC_C_44_CS'].configure,
)
async def tc_c_44_cs_21(ctx: CaseContext) -> None:
    await c_authorization.tc_c_44_cs(ctx)
    check_station_payloads(ctx, "tc_c_44_cs_21")

@case21(
    id='TC_C_57_CS',
    title='Authorization through authorization cache - AuthCacheDisablePostAuthorize',
    block='C',
    purpose='With DisablePostAuthorize a cached invalid token is refused without asking the CSMS.',
    requirements='C11.FR.06',
    preconditions='IdTokenCached (invalid), EVConnectedPreSession',
    assertions=(
        'no AuthorizeRequest is sent',
        'the authorization is refused',
    ),
    fault=FaultSpec(
        name='post_authorize_disable_ignored_21',
        description='Still asks the CSMS about a cached invalid token when DisablePostAuthorize is true.',
        expected_case='TC_C_57_CS',
        expected_check='no AuthorizeRequest is sent',
        station_switch='post_authorize_disable_ignored',
    ),
    configure=_TWINS['TC_C_57_CS'].configure,
)
async def tc_c_57_cs_21(ctx: CaseContext) -> None:
    await c_authorization.tc_c_57_cs(ctx)
    check_station_payloads(ctx, "tc_c_57_cs_21")

@case21(
    id='TC_E_03_CS',
    title='Local start transaction - Cable plugin first - Success',
    block='E',
    purpose='Cable first: authorization then energy transfer start the session.',
    requirements='E02.FR.01',
    preconditions='State is EVConnectedPreSession',
    assertions=(
        'the cable is plugged before the idToken is presented',
        'the transaction starts and reaches chargingState Charging',
    ),
    fault=FaultSpec(
        name='cable_first_no_start_21',
        description='Never starts the session when the cable was plugged first.',
        expected_case='TC_E_03_CS',
        expected_check='the transaction reaches chargingState Charging',
        station_switch='cable_first_no_start',
    ),
)
async def tc_e_03_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_03_cs(ctx)
    check_station_payloads(ctx, "tc_e_03_cs_21")

@case21(
    id='TC_E_04_CS',
    title='Local start transaction - Authorization first - Success',
    block='E',
    purpose='Authorization first: the transaction waits for the cable, then charges.',
    requirements='E02.FR.01',
    preconditions='State is ParkingBayOccupied (optional)',
    assertions=(
        'the idToken is accepted before the cable is plugged',
        'the session reaches chargingState Charging',
    ),
    fault=FaultSpec(
        name='auth_first_no_start_21',
        description='Never starts the session when the idToken came first.',
        expected_case='TC_E_04_CS',
        expected_check='the session reaches chargingState Charging',
        station_switch='auth_first_no_start',
    ),
)
async def tc_e_04_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_04_cs(ctx)
    check_station_payloads(ctx, "tc_e_04_cs_21")

@case21(
    id='TC_E_05_CS',
    title='Local start transaction - Authorization first - Cable plugin timeout',
    block='E',
    purpose='Authorization first with no cable ends the transaction on the connection timeout, then a new session works.',
    requirements='E02.FR.02',
    preconditions='State is Authorized (local)',
    assertions=(
        'the ended event has triggerReason EVConnectTimeout and stoppedReason Timeout',
        'a later session still starts and charges',
    ),
    fault=FaultSpec(
        name='no_ev_connect_timeout_stop_21',
        description='Leaves the transaction open when the EV connection times out.',
        expected_case='TC_E_05_CS',
        expected_check='triggerReason is EVConnectTimeout',
        station_switch='no_ev_connect_timeout_stop',
    ),
    configure=_TWINS['TC_E_05_CS'].configure,
)
async def tc_e_05_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_05_cs(ctx)
    check_station_payloads(ctx, "tc_e_05_cs_21")

@case21(
    id='TC_E_52_CS',
    title='Local start transaction - Authorization first - DisableRemoteAuthorization',
    block='E',
    purpose='With DisableRemoteAuthorization the station refuses locally without asking the CSMS.',
    requirements='E02.FR.01',
    preconditions='No valid idToken in cache or local list',
    assertions=(
        'no AuthorizeRequest is sent',
        'the authorization is refused',
    ),
    fault=FaultSpec(
        name='disable_remote_authorization_ignored_21',
        description='Asks the CSMS although DisableRemoteAuthorization is true.',
        expected_case='TC_E_52_CS',
        expected_check='no AuthorizeRequest is sent',
        station_switch='disable_remote_authorization_ignored',
    ),
    configure=_TWINS['TC_E_52_CS'].configure,
)
async def tc_e_52_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_52_cs(ctx)
    check_station_payloads(ctx, "tc_e_52_cs_21")

@case21(
    id='TC_E_09_CS',
    title='Start transaction options - EVConnected',
    block='E',
    purpose='With TxStartPoint EVConnected the transaction starts when the cable is plugged in.',
    requirements='E01.FR.01',
    preconditions='State is ParkingBayOccupied',
    assertions=(
        'a TransactionEventRequest with eventType Started is sent',
        'its triggerReason is CablePluggedIn',
        'transactionInfo.chargingState is EVConnected',
    ),
    fault=FaultSpec(
        name='start_on_ev_connected_ignored_21',
        description='Never starts the transaction when the cable is plugged in.',
        expected_case='TC_E_09_CS',
        expected_check='its triggerReason is CablePluggedIn',
        station_switch='start_on_ev_connected_ignored',
    ),
    configure=_TWINS['TC_E_09_CS'].configure,
)
async def tc_e_09_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_09_cs(ctx)
    check_station_payloads(ctx, "tc_e_09_cs_21")

@case21(
    id='TC_E_10_CS',
    title='Start transaction options - Authorized - Local',
    block='E',
    purpose='With TxStartPoint Authorized presenting a valid idToken starts the transaction.',
    requirements='E01.FR.01',
    assertions=(
        'an AuthorizeRequest carries the valid idToken',
        'the Started event has triggerReason Authorized',
        'the Started event carries the idToken',
    ),
    fault=FaultSpec(
        name='start_on_local_authorize_ignored_21',
        description='Does not start the transaction when a local authorization is accepted.',
        expected_case='TC_E_10_CS',
        expected_check='the Started event has triggerReason Authorized',
        station_switch='start_on_local_authorize_ignored',
    ),
    configure=_TWINS['TC_E_10_CS'].configure,
)
async def tc_e_10_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_10_cs(ctx)
    check_station_payloads(ctx, "tc_e_10_cs_21")

@case21(
    id='TC_E_13_CS',
    title='Start transaction options - Authorized - Remote',
    block='E',
    purpose='A RequestStartTransaction starts the transaction with triggerReason RemoteStart.',
    requirements='E01.FR.01',
    assertions=(
        'RequestStartTransactionResponse status is Accepted',
        'the Started event has triggerReason RemoteStart',
        'transactionInfo.remoteStartId is present',
    ),
    fault=FaultSpec(
        name='remote_start_wrong_trigger_21',
        description='Reports a remote start with triggerReason Authorized.',
        expected_case='TC_E_13_CS',
        expected_check='the Started event has triggerReason RemoteStart',
        station_switch='remote_start_wrong_trigger',
    ),
    configure=_TWINS['TC_E_13_CS'].configure,
)
async def tc_e_13_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_13_cs(ctx)
    check_station_payloads(ctx, "tc_e_13_cs_21")

@case21(
    id='TC_E_11_CS',
    title='Start transaction options - DataSigned',
    block='E',
    purpose='With TxStartPoint DataSigned a signed meter value starts the transaction.',
    requirements='E01.FR.01',
    preconditions='State is Authorized',
    assertions=(
        'the Started event has triggerReason SignedDataReceived',
        'it carries a signed meter value',
    ),
    fault=FaultSpec(
        name='start_on_signed_data_ignored_21',
        description='Never starts the transaction when signed data arrives.',
        expected_case='TC_E_11_CS',
        expected_check='the Started event has triggerReason SignedDataReceived',
        station_switch='start_on_signed_data_ignored',
    ),
    configure=_TWINS['TC_E_11_CS'].configure,
)
async def tc_e_11_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_11_cs(ctx)
    check_station_payloads(ctx, "tc_e_11_cs_21")

@case21(
    id='TC_E_01_CS',
    title='Start transaction options - PowerPathClosed',
    block='E',
    purpose='With TxStartPoint PowerPathClosed the transaction starts when the power path closes.',
    requirements='E01.FR.01',
    preconditions='EVConnectedPreSession',
    assertions=(
        'a TransactionEventRequest with eventType Started is sent',
        'its triggerReason is CablePluggedIn',
    ),
    fault=FaultSpec(
        name='start_on_power_path_closed_ignored_21',
        description='Starts the transaction before the power path closes.',
        expected_case='TC_E_01_CS',
        expected_check='its triggerReason is CablePluggedIn',
        station_switch='start_on_power_path_closed_ignored',
    ),
    configure=_TWINS['TC_E_01_CS'].configure,
)
async def tc_e_01_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_01_cs(ctx)
    check_station_payloads(ctx, "tc_e_01_cs_21")

@case21(
    id='TC_E_02_CS',
    title='Start transaction options - EnergyTransfer',
    block='E',
    purpose='With TxStartPoint EnergyTransfer the transaction starts when energy flows.',
    requirements='E01.FR.01',
    preconditions='State is Authorized',
    assertions=(
        'a TransactionEventRequest with eventType Started is sent',
        'transactionInfo.chargingState is Charging',
        'idToken is the configured valid idToken',
        'evse and evse.connectorId are provided',
    ),
    fault=FaultSpec(
        name='start_on_energy_transfer_ignored_21',
        description='Never starts the transaction when energy transfer begins.',
        expected_case='TC_E_02_CS',
        expected_check='transactionInfo.chargingState is Charging',
        station_switch='start_on_energy_transfer_ignored',
    ),
    configure=_TWINS['TC_E_02_CS'].configure,
)
async def tc_e_02_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_02_cs(ctx)
    check_station_payloads(ctx, "tc_e_02_cs_21")

@case21(
    id='TC_E_12_CS',
    title='Start transaction options - ParkingBayOccupied',
    block='E',
    purpose='With TxStartPoint ParkingBayOccupancy driving into the bay starts the transaction.',
    requirements='E01.FR.01',
    assertions=(
        'a TransactionEventRequest with eventType Started is sent',
        'its triggerReason is EVDetected',
    ),
    fault=FaultSpec(
        name='start_on_parking_bay_ignored_21',
        description='Never starts the transaction when the EV enters the bay.',
        expected_case='TC_E_12_CS',
        expected_check='its triggerReason is EVDetected',
        station_switch='start_on_parking_bay_ignored',
    ),
    configure=_TWINS['TC_E_12_CS'].configure,
)
async def tc_e_12_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_12_cs(ctx)
    check_station_payloads(ctx, "tc_e_12_cs_21")

@case21(
    id='TC_E_14_CS',
    title='Stop transaction options - EVDisconnected - Charging Station side',
    block='E',
    purpose='With TxStopPoint EVConnected unplugging ends the session and frees the connector.',
    requirements='E05.FR.01',
    preconditions='State is EVConnectedPostSession',
    assertions=(
        'the connector reports Available',
        'the Ended event has triggerReason EVCommunicationLost and chargingState Idle',
    ),
    fault=FaultSpec(
        name='ev_connected_stop_point_ignored_21',
        description='Keeps the session open after the cable is removed.',
        expected_case='TC_E_14_CS',
        expected_check='triggerReason is EVCommunicationLost',
        station_switch='ev_connected_stop_point_ignored',
    ),
    configure=_TWINS['TC_E_14_CS'].configure,
)
async def tc_e_14_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_14_cs(ctx)
    check_station_payloads(ctx, "tc_e_14_cs_21")

@case21(
    id='TC_E_20_CS',
    title='Stop transaction options - EVDisconnected - EV side (IEC 61851-1 EV)',
    block='E',
    purpose='An EV-side disconnect ends the session with stoppedReason EVDisconnected.',
    requirements='E05.FR.01',
    preconditions='State is EnergyTransferSuspended',
    assertions=(
        'the Ended event has triggerReason EVCommunicationLost, chargingState Idle and stoppedReason EVDisconnected',
    ),
    fault=FaultSpec(
        name='ev_side_disconnect_not_ended_21',
        description='Leaves the session open on an EV-side disconnect.',
        expected_case='TC_E_20_CS',
        expected_check='triggerReason is EVCommunicationLost',
        station_switch='ev_side_disconnect_not_ended',
    ),
    configure=_TWINS['TC_E_20_CS'].configure,
)
async def tc_e_20_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_20_cs(ctx)
    check_station_payloads(ctx, "tc_e_20_cs_21")

@case21(
    id='TC_E_54_CS',
    title='Stop transaction options - EVDisconnected - EV side (other EV)',
    block='E',
    purpose='An EV-side disconnect ends the session with stoppedReason StoppedByEV or EVDisconnected.',
    requirements='E05.FR.01',
    preconditions='State is EnergyTransferSuspended',
    assertions=(
        'the Ended event has triggerReason EVCommunicationLost and chargingState Idle',
    ),
    fault=FaultSpec(
        name='ev_side_disconnect_no_reason_21',
        description='Ends the session without an EV-side stoppedReason.',
        expected_case='TC_E_54_CS',
        expected_check='stoppedReason is StoppedByEV or EVDisconnected',
        station_switch='ev_side_disconnect_no_reason',
    ),
    configure=_TWINS['TC_E_54_CS'].configure,
)
async def tc_e_54_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_54_cs(ctx)
    check_station_payloads(ctx, "tc_e_54_cs_21")

@case21(
    id='TC_E_15_CS',
    title='Stop transaction options - StopAuthorized - Local',
    block='E',
    purpose='With TxStopPoint Authorized a presented idToken ends the session with stoppedReason Local.',
    requirements='E05.FR.01',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'the Ended event has triggerReason StopAuthorized and stoppedReason Local',
    ),
    fault=FaultSpec(
        name='authorized_stop_point_ignored_21',
        description='Ignores a local stop while TxStopPoint is Authorized.',
        expected_case='TC_E_15_CS',
        expected_check='triggerReason is StopAuthorized',
        station_switch='authorized_stop_point_ignored',
    ),
    configure=_TWINS['TC_E_15_CS'].configure,
)
async def tc_e_15_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_15_cs(ctx)
    check_station_payloads(ctx, "tc_e_15_cs_21")

@case21(
    id='TC_E_21_CS',
    title='Stop transaction options - StopAuthorized - Remote',
    block='E',
    purpose='With TxStopPoint Authorized a remote stop ends the session with stoppedReason Remote.',
    requirements='E05.FR.01',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'RequestStopTransactionResponse status is Accepted',
        'the Ended event has triggerReason RemoteStop and stoppedReason Remote',
    ),
    fault=FaultSpec(
        name='authorized_remote_stop_ignored_21',
        description='Ignores RequestStopTransaction while TxStopPoint is Authorized.',
        expected_case='TC_E_21_CS',
        expected_check='triggerReason is RemoteStop',
        station_switch='authorized_remote_stop_ignored',
    ),
    configure=_TWINS['TC_E_21_CS'].configure,
)
async def tc_e_21_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_21_cs(ctx)
    check_station_payloads(ctx, "tc_e_21_cs_21")

@case21(
    id='TC_E_16_CS',
    title='Stop transaction options - Deauthorized - Invalid idToken',
    block='E',
    purpose='A queued offline event answered with idTokenInfo Invalid deauthorizes the transaction.',
    requirements='E05.FR.02',
    preconditions='State is StartOfflineTransaction',
    assertions=(
        'the queued event is marked offline',
        'the Ended event has triggerReason Deauthorized and stoppedReason DeAuthorized',
    ),
    fault=FaultSpec(
        name='offline_invalid_not_deauthorized_21',
        description='Leaves the transaction running when the CSMS calls the token invalid.',
        expected_case='TC_E_16_CS',
        expected_check='triggerReason is Deauthorized',
        station_switch='offline_invalid_not_deauthorized',
    ),
    configure=_TWINS['TC_E_16_CS'].configure,
)
async def tc_e_16_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_16_cs(ctx)
    check_station_payloads(ctx, "tc_e_16_cs_21")

@case21(
    id='TC_E_17_CS',
    title='Stop transaction options - Deauthorized - EV side disconnect',
    block='E',
    purpose='With StopTxOnEVSideDisconnect true an EV-side disconnect ends the session.',
    requirements='E05.FR.02',
    preconditions='State is EnergyTransferSuspended',
    assertions=(
        'the Ended event has triggerReason EVCommunicationLost, chargingState Idle and stoppedReason EVDisconnected',
    ),
    fault=FaultSpec(
        name='deauthorized_disconnect_ignored_21',
        description='Keeps the session open when the EV side disconnects.',
        expected_case='TC_E_17_CS',
        expected_check='triggerReason is EVCommunicationLost',
        station_switch='deauthorized_disconnect_ignored',
    ),
    configure=_TWINS['TC_E_17_CS'].configure,
)
async def tc_e_17_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_17_cs(ctx)
    check_station_payloads(ctx, "tc_e_17_cs_21")

@case21(
    id='TC_E_39_CS',
    title='Stop transaction options - Deauthorized - timeout',
    block='E',
    purpose='An authorized session with no EV ends on the EV connection timeout.',
    requirements='E05.FR.02',
    preconditions='State is Authorized (local)',
    assertions=(
        'the Ended event has triggerReason EVConnectTimeout and stoppedReason Timeout',
    ),
    fault=FaultSpec(
        name='deauthorized_timeout_ignored_21',
        description='Leaves the session open after the EV connection timeout.',
        expected_case='TC_E_39_CS',
        expected_check='triggerReason is EVConnectTimeout',
        station_switch='deauthorized_timeout_ignored',
    ),
    configure=_TWINS['TC_E_39_CS'].configure,
)
async def tc_e_39_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_39_cs(ctx)
    check_station_payloads(ctx, "tc_e_39_cs_21")

@case21(
    id='TC_E_07_CS',
    title='Stop transaction options - PowerPathClosed - Local stop',
    block='E',
    purpose='With TxStopPoint PowerPathClosed a local stop ends the session.',
    requirements='E05.FR.01',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'the Ended event has triggerReason StopAuthorized',
    ),
    fault=FaultSpec(
        name='power_path_stop_ignored_21',
        description='Ignores a local stop while TxStopPoint is PowerPathClosed.',
        expected_case='TC_E_07_CS',
        expected_check='triggerReason is StopAuthorized',
        station_switch='power_path_stop_ignored',
    ),
    configure=_TWINS['TC_E_07_CS'].configure,
)
async def tc_e_07_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_07_cs(ctx)
    check_station_payloads(ctx, "tc_e_07_cs_21")

@case21(
    id='TC_E_35_CS',
    title='Stop transaction options - PowerPathClosed - Remote stop',
    block='E',
    purpose='A RequestStopTransaction ends the session with stoppedReason Remote.',
    requirements='E05.FR.01',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'RequestStopTransactionResponse status is Accepted',
        'the Ended event has triggerReason RemoteStop and stoppedReason Remote',
    ),
    fault=FaultSpec(
        name='remote_stop_ignored_21',
        description='Ignores a RequestStopTransaction.',
        expected_case='TC_E_35_CS',
        expected_check='RequestStopTransactionResponse status is Accepted',
        station_switch='remote_stop_ignored',
    ),
    configure=_TWINS['TC_E_35_CS'].configure,
)
async def tc_e_35_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_35_cs(ctx)
    check_station_payloads(ctx, "tc_e_35_cs_21")

@case21(
    id='TC_E_37_CS',
    title='Stop transaction options - PowerPathClosed - EV side disconnect',
    block='E',
    purpose='With StopTxOnEVSideDisconnect false an EV-side disconnect still ends the session.',
    requirements='E05.FR.01',
    preconditions='State is EnergyTransferSuspended',
    assertions=(
        'the Ended event has triggerReason EVCommunicationLost, chargingState Idle and stoppedReason EVDisconnected',
    ),
    fault=FaultSpec(
        name='ev_side_disconnect_keeps_transaction_21',
        description='Keeps the session open when the EV side disconnects.',
        expected_case='TC_E_37_CS',
        expected_check='triggerReason is EVCommunicationLost',
        station_switch='ev_side_disconnect_keeps_transaction',
    ),
    configure=_TWINS['TC_E_37_CS'].configure,
)
async def tc_e_37_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_37_cs(ctx)
    check_station_payloads(ctx, "tc_e_37_cs_21")

@case21(
    id='TC_E_08_CS',
    title='Stop transaction options - EnergyTransfer stopped - StopAuthorized',
    block='E',
    purpose='With TxStopPoint EnergyTransfer a StopAuthorized ends the session.',
    requirements='E05.FR.01',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'the Ended event has triggerReason StopAuthorized',
    ),
    fault=FaultSpec(
        name='energy_transfer_stop_point_ignored_21',
        description='Ignores StopAuthorized while TxStopPoint is EnergyTransfer.',
        expected_case='TC_E_08_CS',
        expected_check='triggerReason is StopAuthorized',
        station_switch='energy_transfer_stop_point_ignored',
    ),
    configure=_TWINS['TC_E_08_CS'].configure,
)
async def tc_e_08_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_08_cs(ctx)
    check_station_payloads(ctx, "tc_e_08_cs_21")

@case21(
    id='TC_E_22_CS',
    title='Stop transaction options - EnergyTransfer stopped - SuspendedEV',
    block='E',
    purpose='With TxStopPoint EnergyTransfer the EV suspending ends or suspends the session.',
    requirements='E05.FR.01',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'an event reports chargingState SuspendedEV or stoppedReason StoppedByEV',
    ),
    fault=FaultSpec(
        name='suspend_ev_reports_charging_21',
        description='Keeps charging when the EV suspends the energy transfer.',
        expected_case='TC_E_22_CS',
        expected_check='an event reports chargingState SuspendedEV or stoppedReason StoppedByEV',
        station_switch='suspend_ev_reports_charging',
    ),
    configure=_TWINS['TC_E_22_CS'].configure,
)
async def tc_e_22_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_22_cs(ctx)
    check_station_payloads(ctx, "tc_e_22_cs_21")

@case21(
    id='TC_E_19_CS',
    title='Stop transaction options - ParkingBayUnoccupied',
    block='E',
    purpose='With TxStopPoint ParkingBayOccupied leaving the bay ends the session.',
    requirements='E05.FR.01',
    preconditions='State is EVDisconnected',
    assertions=(
        'the Ended event has triggerReason EVDeparted and stoppedReason Local',
    ),
    fault=FaultSpec(
        name='parking_bay_stop_point_ignored_21',
        description='Keeps the session open after the EV leaves the bay.',
        expected_case='TC_E_19_CS',
        expected_check='triggerReason is EVDeparted',
        station_switch='parking_bay_stop_point_ignored',
    ),
    configure=_TWINS['TC_E_19_CS'].configure,
)
async def tc_e_19_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_19_cs(ctx)
    check_station_payloads(ctx, "tc_e_19_cs_21")

@case21(
    id='TC_E_24_CS',
    title='Disconnect cable on EV-side - UnlockOnEVSideDisconnect is true',
    block='E',
    purpose='With UnlockOnEVSideDisconnect the EV-side disconnect ends the session and frees the connector.',
    requirements='E06.FR.01',
    preconditions='State is EnergyTransferSuspended',
    assertions=(
        'the Ended event has triggerReason EVCommunicationLost and chargingState Idle',
        'the connector reports Available',
    ),
    fault=FaultSpec(
        name='unlock_on_ev_side_disconnect_ignored_21',
        description='Keeps the connector occupied after an EV-side disconnect.',
        expected_case='TC_E_24_CS',
        expected_check='the connector reports Available after the cable is released',
        station_switch='unlock_on_ev_side_disconnect_ignored',
    ),
    configure=_TWINS['TC_E_24_CS'].configure,
)
async def tc_e_24_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_24_cs(ctx)
    check_station_payloads(ctx, "tc_e_24_cs_21")

@case21(
    id='TC_E_25_CS',
    title='Disconnect cable on EV-side - UnlockOnEVSideDisconnect is false',
    block='E',
    purpose='Without UnlockOnEVSideDisconnect the session ends and the connector is released at the station side.',
    requirements='E06.FR.01',
    preconditions='State is EnergyTransferSuspended',
    assertions=(
        'the Ended event has triggerReason EVCommunicationLost and chargingState Idle',
        'the connector reports Available',
    ),
    fault=FaultSpec(
        name='no_unlock_keeps_connector_21',
        description='Keeps the connector occupied after the station side is released.',
        expected_case='TC_E_25_CS',
        expected_check='the connector reports Available after the cable is released',
        station_switch='no_unlock_keeps_connector',
    ),
    configure=_TWINS['TC_E_25_CS'].configure,
)
async def tc_e_25_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_25_cs(ctx)
    check_station_payloads(ctx, "tc_e_25_cs_21")

@case21(
    id='TC_E_26_CS',
    title='Disconnect cable on EV-side - Suspend transaction',
    block='E',
    purpose='With StopTxOnEVSideDisconnect false the session is suspended and resumes when the EV returns.',
    requirements='E06.FR.02',
    preconditions='State is EnergyTransferSuspended',
    assertions=(
        'the event has triggerReason EVCommunicationLost and chargingState Idle',
        'the connector reports Available',
        'a later event reports chargingState Charging',
    ),
    fault=FaultSpec(
        name='suspend_does_not_resume_21',
        description='Never resumes the session when the EV reconnects.',
        expected_case='TC_E_26_CS',
        expected_check='the reconnected cable is reported',
        station_switch='suspend_does_not_resume',
    ),
    configure=_TWINS['TC_E_26_CS'].configure,
)
async def tc_e_26_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_26_cs(ctx)
    check_station_payloads(ctx, "tc_e_26_cs_21")

@case21(
    id='TC_E_27_CS',
    title='Disconnect cable on EV-side - Suspend transaction - Fixed cable connection timeout',
    block='E',
    purpose='A suspended session that is not resumed ends on the EV connection timeout.',
    requirements='E06.FR.02',
    preconditions='State is EnergyTransferSuspended',
    assertions=(
        'the event has triggerReason EVCommunicationLost',
        'the session ends with triggerReason EVConnectTimeout and stoppedReason Timeout',
    ),
    fault=FaultSpec(
        name='suspended_session_never_times_out_21',
        description='Leaves the suspended session open forever.',
        expected_case='TC_E_27_CS',
        expected_check='triggerReason is EVConnectTimeout',
        station_switch='suspended_session_never_times_out',
    ),
    configure=_TWINS['TC_E_27_CS'].configure,
)
async def tc_e_27_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_27_cs(ctx)
    check_station_payloads(ctx, "tc_e_27_cs_21")

@case21(
    id='TC_E_43_CS',
    title='Offline Behaviour - Transaction during offline period',
    block='E',
    purpose='A whole transaction that happens offline is queued and flushed with offline true.',
    requirements='E09.FR.01',
    assertions=(
        'every flushed event is marked offline',
        'a Started and an Ended event are among them',
    ),
    fault=FaultSpec(
        name='offline_transaction_not_queued_21',
        description='Loses a transaction that happened entirely offline.',
        expected_case='TC_E_43_CS',
        expected_check='a Started and an Ended event are among them',
        station_switch='offline_transaction_not_queued',
    ),
    configure=_TWINS['TC_E_43_CS'].configure,
)
async def tc_e_43_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_43_cs(ctx)
    check_station_payloads(ctx, "tc_e_43_cs_21")

@case21(
    id='TC_E_44_CS',
    title='Offline Behaviour - Stop transaction during offline period',
    block='E',
    purpose='A stop that happens offline is queued and flushed with offline true.',
    requirements='E09.FR.01',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'every flushed event is marked offline',
        'an Ended event is among them',
    ),
    fault=FaultSpec(
        name='offline_stop_not_queued_21',
        description='Loses the stop that happened offline.',
        expected_case='TC_E_44_CS',
        expected_check='an Ended event is among them',
        station_switch='offline_stop_not_queued',
    ),
    configure=_TWINS['TC_E_44_CS'].configure,
)
async def tc_e_44_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_44_cs(ctx)
    check_station_payloads(ctx, "tc_e_44_cs_21")

@case21(
    id='TC_E_45_CS',
    title='Offline Behaviour - Stop transaction during offline period - Same GroupId',
    block='E',
    purpose='A stop made with another idToken of the same group, while offline, is queued with offline true.',
    requirements='E09.FR.01',
    preconditions='State is EnergyTransferStarted with a GroupIdToken',
    assertions=(
        'every flushed event is marked offline',
        'an Ended event is among them',
    ),
    fault=FaultSpec(
        name='offline_group_stop_not_queued_21',
        description='Loses an offline stop made with a group idToken.',
        expected_case='TC_E_45_CS',
        expected_check='an Ended event is among them',
        station_switch='offline_group_stop_not_queued',
    ),
    configure=_TWINS['TC_E_45_CS'].configure,
)
async def tc_e_45_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_45_cs(ctx)
    check_station_payloads(ctx, "tc_e_45_cs_21")

@case21(
    id='TC_E_31_CS',
    title='Check Transaction status - Ended - with message in queue',
    block='E',
    purpose='A transaction stopped offline reports ongoingIndicator false with messages still queued.',
    requirements='E07.FR.01',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'ongoingIndicator is false',
        'messagesInQueue is true',
        'an Ended event is flushed with offline true',
    ),
    fault=FaultSpec(
        name='ended_queue_not_reported_21',
        description='Reports messagesInQueue false although the stop is still queued.',
        expected_case='TC_E_31_CS',
        expected_check='messagesInQueue is true',
        station_switch='ended_queue_not_reported',
    ),
    configure=_TWINS['TC_E_31_CS'].configure,
)
async def tc_e_31_cs_21(ctx: CaseContext) -> None:
    await e_transactions.tc_e_31_cs(ctx)
    check_station_payloads(ctx, "tc_e_31_cs_21")

@case21(
    id='TC_F_01_CS',
    title='Remote start transaction - Cable plugin first',
    block='F',
    purpose='With the cable already in, a RequestStartTransaction starts and charges the session.',
    requirements='F01.FR.01',
    preconditions='State is EVConnectedPreSession',
    assertions=(
        'RequestStartTransactionResponse status is Accepted',
        'the Started event has triggerReason RemoteStart',
        'the transaction reaches chargingState Charging',
    ),
    fault=FaultSpec(
        name='remote_start_after_cable_ignored_21',
        description='Refuses a remote start when the cable is already plugged.',
        expected_case='TC_F_01_CS',
        expected_check='RequestStartTransactionResponse status is Accepted',
        station_switch='remote_start_after_cable_ignored',
    ),
    configure=_TWINS['TC_F_01_CS'].configure,
)
async def tc_f_01_cs_21(ctx: CaseContext) -> None:
    await f_remote_control.tc_f_01_cs(ctx)
    check_station_payloads(ctx, "tc_f_01_cs_21")

@case21(
    id='TC_F_02_CS',
    title='Remote start transaction - Remote start first - AuthorizeRemoteStart is true',
    block='F',
    purpose='With AuthorizeRemoteStart the station authorizes the remote idToken at the CSMS.',
    requirements='F01.FR.01',
    preconditions='State is ParkingBayOccupied (optional)',
    assertions=(
        'RequestStartTransactionResponse status is Accepted',
        'an AuthorizeRequest is sent',
        'the Started event has triggerReason RemoteStart',
        'the session charges once the cable is in',
    ),
    fault=FaultSpec(
        name='remote_start_skips_authorize_21',
        description='Starts the session without authorizing the remote idToken.',
        expected_case='TC_F_02_CS',
        expected_check='an AuthorizeRequest is sent for the remote idToken',
        station_switch='remote_start_skips_authorize',
    ),
    configure=_TWINS['TC_F_02_CS'].configure,
)
async def tc_f_02_cs_21(ctx: CaseContext) -> None:
    await f_remote_control.tc_f_02_cs(ctx)
    check_station_payloads(ctx, "tc_f_02_cs_21")

@case21(
    id='TC_F_03_CS',
    title='Remote start transaction - Remote start first - AuthorizeRemoteStart is false',
    block='F',
    purpose='Without AuthorizeRemoteStart the remote start is trusted and the session charges.',
    requirements='F01.FR.01',
    preconditions='State is ParkingBayOccupied (optional)',
    assertions=(
        'RequestStartTransactionResponse status is Accepted',
        'the Started event has triggerReason RemoteStart',
        'no AuthorizeRequest is sent for the remote idToken',
        'the session charges once the cable is in',
    ),
    fault=FaultSpec(
        name='remote_start_without_authorize_rejected_21',
        description='Refuses a remote start when AuthorizeRemoteStart is false.',
        expected_case='TC_F_03_CS',
        expected_check='RequestStartTransactionResponse status is Accepted',
        station_switch='remote_start_without_authorize_rejected',
    ),
    configure=_TWINS['TC_F_03_CS'].configure,
)
async def tc_f_03_cs_21(ctx: CaseContext) -> None:
    await f_remote_control.tc_f_03_cs(ctx)
    check_station_payloads(ctx, "tc_f_03_cs_21")

@case21(
    id='TC_F_04_CS',
    title='Remote start transaction - Remote start first - Cable plugin timeout',
    block='F',
    purpose='A remote start with no cable ends on the EV connection timeout, then a new remote start works.',
    requirements='F01.FR.02',
    preconditions='State is Authorized (remote)',
    assertions=(
        'the Ended event has triggerReason EVConnectTimeout',
        'a later remote start is still accepted',
    ),
    fault=FaultSpec(
        name='remote_start_no_timeout_21',
        description='Leaves the remote-started session open after the cable timeout.',
        expected_case='TC_F_04_CS',
        expected_check='triggerReason is EVConnectTimeout',
        station_switch='remote_start_no_timeout',
    ),
    configure=_TWINS['TC_F_04_CS'].configure,
)
async def tc_f_04_cs_21(ctx: CaseContext) -> None:
    await f_remote_control.tc_f_04_cs(ctx)
    check_station_payloads(ctx, "tc_f_04_cs_21")

@case21(
    id='TC_F_05_CS',
    title='Remote unlock Connector - With ongoing transaction',
    block='F',
    purpose='Unlocking during a transaction is refused with OngoingAuthorizedTransaction.',
    requirements='F02.FR.01',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'UnlockConnectorResponse status is OngoingAuthorizedTransaction',
    ),
    fault=FaultSpec(
        name='unlock_while_charging_allowed_21',
        description='Unlocks the connector while a transaction is running.',
        expected_case='TC_F_05_CS',
        expected_check='UnlockConnectorResponse status is OngoingAuthorizedTransaction',
        station_switch='unlock_while_charging_allowed',
    ),
)
async def tc_f_05_cs_21(ctx: CaseContext) -> None:
    await f_remote_control.tc_f_05_cs(ctx)
    check_station_payloads(ctx, "tc_f_05_cs_21")

@case21(
    id='TC_F_06_CS',
    title='Remote unlock Connector - Without ongoing transaction - Accepted',
    block='F',
    purpose='Unlocking an idle connector with a cable reports Unlocked.',
    requirements='F02.FR.01',
    preconditions='Cable connected, no transaction',
    assertions=(
        'UnlockConnectorResponse status is Unlocked',
    ),
    fault=FaultSpec(
        name='unlock_idle_refused_21',
        description='Refuses to unlock an idle connector.',
        expected_case='TC_F_06_CS',
        expected_check='UnlockConnectorResponse status is Unlocked',
        station_switch='unlock_idle_refused',
    ),
)
async def tc_f_06_cs_21(ctx: CaseContext) -> None:
    await f_remote_control.tc_f_06_cs(ctx)
    check_station_payloads(ctx, "tc_f_06_cs_21")

@case21(
    id='TC_F_07_CS',
    title='Remote unlock Connector - Without ongoing transaction - No cable connected',
    block='F',
    purpose='Unlocking a connector with no cable reports Unlocked.',
    requirements='F02.FR.01',
    preconditions='No cable connected',
    assertions=(
        'UnlockConnectorResponse status is Unlocked',
    ),
    fault=FaultSpec(
        name='unlock_without_cable_refused_21',
        description='Refuses to unlock a connector with no cable.',
        expected_case='TC_F_07_CS',
        expected_check='UnlockConnectorResponse status is Unlocked',
        station_switch='unlock_without_cable_refused',
    ),
)
async def tc_f_07_cs_21(ctx: CaseContext) -> None:
    await f_remote_control.tc_f_07_cs(ctx)
    check_station_payloads(ctx, "tc_f_07_cs_21")

@case21(
    id='TC_F_10_CS',
    title='Remote unlock Connector - UnknownConnector',
    block='F',
    purpose='Unlocking a connector that does not exist reports UnknownConnector.',
    requirements='F02.FR.01',
    assertions=(
        'UnlockConnectorResponse status is UnknownConnector',
    ),
    fault=FaultSpec(
        name='unlock_unknown_connector_accepted_21',
        description='Accepts an unlock for a connector that does not exist.',
        expected_case='TC_F_10_CS',
        expected_check='UnlockConnectorResponse status is UnknownConnector',
        station_switch='unlock_unknown_connector_accepted',
    ),
)
async def tc_f_10_cs_21(ctx: CaseContext) -> None:
    await f_remote_control.tc_f_10_cs(ctx)
    check_station_payloads(ctx, "tc_f_10_cs_21")

@case21(
    id='TC_F_11_CS',
    title='Trigger message - MeterValues - Specific EVSE',
    block='F',
    purpose='A TriggerMessage for MeterValues on one EVSE produces a MeterValuesRequest with context Trigger.',
    requirements='F04.FR.01',
    assertions=(
        'TriggerMessageResponse status is Accepted',
        'a MeterValuesRequest for that EVSE has context Trigger',
    ),
    fault=FaultSpec(
        name='trigger_meter_values_ignored_21',
        description='Answers the trigger but sends no MeterValuesRequest.',
        expected_case='TC_F_11_CS',
        expected_check='a MeterValuesRequest for that EVSE has context Trigger',
        station_switch='trigger_meter_values_ignored',
    ),
)
async def tc_f_11_cs_21(ctx: CaseContext) -> None:
    await f_remote_control.tc_f_11_cs(ctx)
    check_station_payloads(ctx, "tc_f_11_cs_21")

@case21(
    id='TC_F_12_CS',
    title='Trigger message - MeterValues - All EVSE',
    block='F',
    purpose='A TriggerMessage for MeterValues without an EVSE covers every EVSE with context Trigger.',
    requirements='F04.FR.01',
    assertions=(
        'TriggerMessageResponse status is Accepted',
        'a MeterValuesRequest carries context Trigger',
    ),
    fault=FaultSpec(
        name='trigger_meter_values_all_ignored_21',
        description='Answers the trigger for all EVSEs but sends nothing.',
        expected_case='TC_F_12_CS',
        expected_check='a MeterValuesRequest carries context Trigger',
        station_switch='trigger_meter_values_all_ignored',
    ),
)
async def tc_f_12_cs_21(ctx: CaseContext) -> None:
    await f_remote_control.tc_f_12_cs(ctx)
    check_station_payloads(ctx, "tc_f_12_cs_21")

@case21(
    id='TC_F_13_CS',
    title='Trigger message - TransactionEvent - Specific EVSE',
    block='F',
    purpose='A TriggerMessage for TransactionEvent on one EVSE reports Charging with a Trigger meter value.',
    requirements='F04.FR.01',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'TriggerMessageResponse status is Accepted',
        'a TransactionEventRequest has triggerReason Trigger',
        'it reports chargingState Charging and a meter value with context Trigger',
    ),
    fault=FaultSpec(
        name='trigger_transaction_event_ignored_21',
        description='Answers the trigger but sends no TransactionEventRequest.',
        expected_case='TC_F_13_CS',
        expected_check='a TransactionEventRequest has triggerReason Trigger',
        station_switch='trigger_transaction_event_ignored',
    ),
)
async def tc_f_13_cs_21(ctx: CaseContext) -> None:
    await f_remote_control.tc_f_13_cs(ctx)
    check_station_payloads(ctx, "tc_f_13_cs_21")

@case21(
    id='TC_F_14_CS',
    title='Trigger message - TransactionEvent - All EVSE',
    block='F',
    purpose='A TriggerMessage for TransactionEvent without an EVSE covers every transaction.',
    requirements='F04.FR.01',
    preconditions='State is EnergyTransferStarted for all EVSE',
    assertions=(
        'TriggerMessageResponse status is Accepted',
        'a TransactionEventRequest has triggerReason Trigger',
    ),
    fault=FaultSpec(
        name='trigger_transaction_event_all_ignored_21',
        description='Answers the trigger for all EVSEs but sends nothing.',
        expected_case='TC_F_14_CS',
        expected_check='a TransactionEventRequest has triggerReason Trigger',
        station_switch='trigger_transaction_event_all_ignored',
    ),
)
async def tc_f_14_cs_21(ctx: CaseContext) -> None:
    await f_remote_control.tc_f_14_cs(ctx)
    check_station_payloads(ctx, "tc_f_14_cs_21")

@case21(
    id='TC_F_15_CS',
    title='Trigger message - LogStatusNotification - Idle',
    block='F',
    purpose='A TriggerMessage for LogStatusNotification reports Idle when no upload is running.',
    requirements='F04.FR.01',
    assertions=(
        'TriggerMessageResponse status is Accepted',
        'LogStatusNotificationRequest status is Idle',
    ),
    fault=FaultSpec(
        name='trigger_log_status_ignored_21',
        description='Answers the trigger but sends no LogStatusNotificationRequest.',
        expected_case='TC_F_15_CS',
        expected_check='LogStatusNotificationRequest status is Idle',
        station_switch='trigger_log_status_ignored',
    ),
)
async def tc_f_15_cs_21(ctx: CaseContext) -> None:
    await f_remote_control.tc_f_15_cs(ctx)
    check_station_payloads(ctx, "tc_f_15_cs_21")

@case21(
    id='TC_F_16_CS',
    title='Trigger message - LogStatusNotification - Uploading',
    block='F',
    purpose='While a log upload is running the trigger repeats status Uploading.',
    requirements='F04.FR.01',
    assertions=(
        'GetLogResponse status is Accepted',
        'LogStatusNotificationRequest status is Uploading',
    ),
    fault=FaultSpec(
        name='trigger_log_status_uploading_ignored_21',
        description='Reports Idle while an upload is running.',
        expected_case='TC_F_16_CS',
        expected_check='LogStatusNotificationRequest status is Uploading',
        station_switch='trigger_log_status_uploading_ignored',
    ),
)
async def tc_f_16_cs_21(ctx: CaseContext) -> None:
    await f_remote_control.tc_f_16_cs(ctx)
    check_station_payloads(ctx, "tc_f_16_cs_21")

@case21(
    id='TC_F_17_CS',
    title='Trigger message - FirmwareStatusNotification - Specific EVSE not relevant',
    block='F',
    purpose='An EVSE in the trigger does not change the firmware status: it is still Idle.',
    requirements='F04.FR.01',
    assertions=(
        'TriggerMessageResponse status is Accepted',
        'FirmwareStatusNotificationRequest status is Idle',
    ),
    fault=FaultSpec(
        name='trigger_firmware_evse_ignored_21',
        description='Answers the trigger but sends no FirmwareStatusNotificationRequest.',
        expected_case='TC_F_17_CS',
        expected_check='FirmwareStatusNotificationRequest status is Idle',
        station_switch='trigger_firmware_evse_ignored',
    ),
)
async def tc_f_17_cs_21(ctx: CaseContext) -> None:
    await f_remote_control.tc_f_17_cs(ctx)
    check_station_payloads(ctx, "tc_f_17_cs_21")

@case21(
    id='TC_F_18_CS',
    title='Trigger message - FirmwareStatusNotification - Idle',
    block='F',
    purpose='Without a firmware update the trigger reports Idle.',
    requirements='F04.FR.01',
    assertions=(
        'TriggerMessageResponse status is Accepted',
        'FirmwareStatusNotificationRequest status is Idle',
    ),
    fault=FaultSpec(
        name='trigger_firmware_idle_ignored_21',
        description='Answers the trigger but sends no FirmwareStatusNotificationRequest.',
        expected_case='TC_F_18_CS',
        expected_check='FirmwareStatusNotificationRequest status is Idle',
        station_switch='trigger_firmware_idle_ignored',
    ),
)
async def tc_f_18_cs_21(ctx: CaseContext) -> None:
    await f_remote_control.tc_f_18_cs(ctx)
    check_station_payloads(ctx, "tc_f_18_cs_21")

@case21(
    id='TC_F_19_CS',
    title='Trigger message - FirmwareStatusNotification - Downloading',
    block='F',
    purpose='While a firmware download is running the trigger repeats status Downloading.',
    requirements='F04.FR.01',
    assertions=(
        'UpdateFirmware is answered Accepted, Rejected or InvalidCertificate',
        'a station that accepted the update does not report Idle',
    ),
    fault=FaultSpec(
        name='trigger_firmware_downloading_ignored_21',
        description='Reports Idle while a download is running.',
        expected_case='TC_F_19_CS',
        expected_check='a station that accepted the update does not report Idle',
        station_switch='trigger_firmware_downloading_ignored',
    ),
)
async def tc_f_19_cs_21(ctx: CaseContext) -> None:
    await f_remote_control.tc_f_19_cs(ctx)
    check_station_payloads(ctx, "tc_f_19_cs_21")

@case21(
    id='TC_F_23_CS',
    title='Trigger message - StatusNotification - Specific EVSE - Available',
    block='F',
    purpose="A StatusNotification trigger reports the connector's current Available state.",
    requirements='F04.FR.01',
    assertions=(
        'TriggerMessageResponse status is Accepted',
        'StatusNotificationRequest reports Available',
    ),
    fault=FaultSpec(
        name='trigger_status_notification_ignored_21',
        description='Answers the trigger but sends no StatusNotificationRequest.',
        expected_case='TC_F_23_CS',
        expected_check='StatusNotificationRequest reports Available',
        station_switch='trigger_status_notification_ignored',
    ),
)
async def tc_f_23_cs_21(ctx: CaseContext) -> None:
    await f_remote_control.tc_f_23_cs(ctx)
    check_station_payloads(ctx, "tc_f_23_cs_21")

@case21(
    id='TC_F_24_CS',
    title='Trigger message - StatusNotification - Specific EVSE - Occupied',
    block='F',
    purpose='With a cable in, the StatusNotification trigger reports Occupied.',
    requirements='F04.FR.01',
    preconditions='State is EVConnectedPreSession',
    assertions=(
        'TriggerMessageResponse status is Accepted',
        'StatusNotificationRequest reports Occupied',
    ),
    fault=FaultSpec(
        name='trigger_status_notification_stale_21',
        description='Reports Available although the connector is occupied.',
        expected_case='TC_F_24_CS',
        expected_check='StatusNotificationRequest reports Occupied',
        station_switch='trigger_status_notification_stale',
    ),
)
async def tc_f_24_cs_21(ctx: CaseContext) -> None:
    await f_remote_control.tc_f_24_cs(ctx)
    check_station_payloads(ctx, "tc_f_24_cs_21")

@case21(
    id='TC_F_26_CS',
    title='Trigger message - BootNotification - Rejected',
    block='F',
    purpose='A BootNotification trigger is rejected while the station is registered.',
    requirements='F04.FR.01',
    assertions=(
        'TriggerMessageResponse status is Rejected',
    ),
    fault=FaultSpec(
        name='trigger_boot_accepted_21',
        description='Accepts a BootNotification trigger.',
        expected_case='TC_F_26_CS',
        expected_check='TriggerMessageResponse status is Rejected',
        station_switch='trigger_boot_accepted',
    ),
)
async def tc_f_26_cs_21(ctx: CaseContext) -> None:
    await f_remote_control.tc_f_26_cs(ctx)
    check_station_payloads(ctx, "tc_f_26_cs_21")

@case21(
    id='TC_J_04_CS',
    title='Clock-aligned Meter Values - Signed',
    block='J',
    purpose='With SignReadings the clock-aligned meter values in the Ended event are signed.',
    requirements='J01.FR.02',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'the Ended event carries meterValue',
        'the sampled values carry a signedMeterValue block',
    ),
    fault=FaultSpec(
        name='aligned_ended_values_not_signed_21',
        description='Leaves the signedMeterValue out of the clock-aligned Ended values.',
        expected_case='TC_J_04_CS',
        expected_check='the sampled values carry a signedMeterValue block',
        station_switch='aligned_ended_values_not_signed',
    ),
    configure=_TWINS['TC_J_04_CS'].configure,
)
async def tc_j_04_cs_21(ctx: CaseContext) -> None:
    await j_meter_values.tc_j_04_cs(ctx)
    check_station_payloads(ctx, "tc_j_04_cs_21")

@case21(
    id='TC_J_06_CS',
    title='Clock-aligned Meter Values - No Meter Values during transaction',
    block='J',
    purpose='With no sampled measurands configured the transaction carries no periodic values, but clock-aligned ones continue.',
    requirements='J01.FR.01',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'no TransactionEventRequest carries a Sample.Periodic meter value',
        'clock-aligned meter values keep arriving',
    ),
    fault=FaultSpec(
        name='periodic_values_without_measurands_21',
        description='Sends periodic meter values although none are configured.',
        expected_case='TC_J_06_CS',
        expected_check='no TransactionEventRequest carries a Sample.Periodic meter value',
        station_switch='periodic_values_without_measurands',
    ),
    configure=_TWINS['TC_J_06_CS'].configure,
)
async def tc_j_06_cs_21(ctx: CaseContext) -> None:
    await j_meter_values.tc_j_06_cs(ctx)
    check_station_payloads(ctx, "tc_j_06_cs_21")

@case21(
    id='TC_J_08_CS',
    title='Sampled Meter Values - Context Transaction.Begin - EVSE not known',
    block='J',
    purpose='A transaction started at the cable carries Transaction.Begin values too.',
    requirements='J02.FR.01',
    preconditions='State is EVConnectedPreSession',
    assertions=(
        'the Started event carries meterValue with context Transaction.Begin',
    ),
    fault=FaultSpec(
        name='cable_started_without_begin_values_21',
        description='Starts a transaction without an EVSE and never reports the Transaction.Begin values.',
        expected_case='TC_J_08_CS',
        expected_check='the Updated event carries meterValue with context Transaction.Begin',
        station_switch='cable_started_without_begin_values',
    ),
    configure=_TWINS['TC_J_08_CS'].configure,
)
async def tc_j_08_cs_21(ctx: CaseContext) -> None:
    await j_meter_values.tc_j_08_cs(ctx)
    check_station_payloads(ctx, "tc_j_08_cs_21")

@case21(
    id='TC_J_11_CS',
    title='Sampled Meter Values - Signed',
    block='J',
    purpose='With SignReadings the sampled Transaction.End meter values are signed.',
    requirements='J02.FR.03',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'the Ended event carries meterValue',
        'the sampled values carry a signedMeterValue block',
    ),
    fault=FaultSpec(
        name='sampled_ended_values_not_signed_21',
        description='Leaves the signedMeterValue out of the sampled Ended values.',
        expected_case='TC_J_11_CS',
        expected_check='the sampled values carry a signedMeterValue block',
        station_switch='sampled_ended_values_not_signed',
    ),
    configure=_TWINS['TC_J_11_CS'].configure,
)
async def tc_j_11_cs_21(ctx: CaseContext) -> None:
    await j_meter_values.tc_j_11_cs(ctx)
    check_station_payloads(ctx, "tc_j_11_cs_21")

@case21(
    id='TC_K_38_CS',
    title='Remote start transaction with charging profile - Ignore chargingProfile',
    block='K',
    purpose='A remote start that carries a TxProfile is accepted, authorized and reported as a remote start.',
    requirements='K01.FR.01',
    preconditions='State is EVConnectedPreSession',
    assertions=(
        'RequestStartTransactionResponse status is Accepted',
        'an AuthorizeRequest carries the remote idToken',
        'the Started event has triggerReason RemoteStart',
        'transactionInfo.remoteStartId is present',
    ),
    fault=FaultSpec(
        name='remote_start_with_profile_rejected_21',
        description='Rejects a remote start that carries a TxProfile.',
        expected_case='TC_K_38_CS',
        expected_check='RequestStartTransactionResponse status is Accepted',
        station_switch='remote_start_with_profile_rejected',
    ),
)
async def tc_k_38_cs_21(ctx: CaseContext) -> None:
    await k_charging_profiles.tc_k_38_cs(ctx)
    check_station_payloads(ctx, "tc_k_38_cs_21")

@case21(
    id='TC_L_10_CS',
    title='Secure Firmware Update - AcceptedCanceled',
    block='L',
    purpose='A second UpdateFirmware while downloading cancels the first and is answered AcceptedCanceled.',
    requirements='L01.FR.03',
    assertions=(
        'the second UpdateFirmwareResponse status is AcceptedCanceled',
        'the flow completes with InstallRebooting',
    ),
    fault=FaultSpec(
        name='firmware_cancel_ignored_21',
        description='Accepts a second update without cancelling the first.',
        expected_case='TC_L_10_CS',
        expected_check='the second UpdateFirmwareResponse status is AcceptedCanceled',
        station_switch='firmware_cancel_ignored',
    ),
)
async def tc_l_10_cs_21(ctx: CaseContext) -> None:
    await l_firmware.tc_l_10_cs(ctx)
    check_station_payloads(ctx, "tc_l_10_cs_21")

@case21(
    id='TC_L_11_CS',
    title='Secure Firmware Update - Unable to cancel',
    block='L',
    purpose='A station that cannot cancel answers the second request Rejected and finishes the first update.',
    requirements='L01.FR.03',
    assertions=(
        'the second UpdateFirmwareResponse status is Rejected',
        'the first update still completes',
    ),
    fault=FaultSpec(
        name='firmware_claims_cancel_it_cannot_do_21',
        description='Answers AcceptedCanceled although it cannot cancel.',
        expected_case='TC_L_11_CS',
        expected_check='the second UpdateFirmwareResponse status is Rejected',
        station_switch='firmware_claims_cancel_it_cannot_do',
    ),
)
async def tc_l_11_cs_21(ctx: CaseContext) -> None:
    await l_firmware.tc_l_11_cs(ctx)
    check_station_payloads(ctx, "tc_l_11_cs_21")

@case21(
    id='TC_L_12_CS',
    title='Secure Firmware Update - download scheduled during a transaction',
    block='L',
    purpose='During a transaction the download is scheduled and runs once the transaction ends.',
    requirements='L01.FR.04',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'the status notifications include DownloadScheduled',
        'no download starts before the transaction has ended',
        'the update completes once the transaction has ended',
    ),
    fault=FaultSpec(
        name='firmware_downloads_during_transaction_21',
        description='Downloads and installs while the EV is charging.',
        expected_case='TC_L_12_CS',
        expected_check='no download starts before the transaction has ended',
        station_switch='firmware_downloads_during_transaction',
    ),
)
async def tc_l_12_cs_21(ctx: CaseContext) -> None:
    await l_firmware.tc_l_12_cs(ctx)
    check_station_payloads(ctx, "tc_l_12_cs_21")

@case21(
    id='TC_L_13_CS',
    title='Secure Firmware Update - connector made unavailable during a transaction',
    block='L',
    purpose='The station may take the connector out of service before the update.',
    requirements='L01.FR.04',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'the status notifications include DownloadScheduled',
        'the connectors report Unavailable during the update',
    ),
    fault=FaultSpec(
        name='firmware_no_unavailable_21',
        description='Keeps the connector Available while it installs firmware.',
        expected_case='TC_L_13_CS',
        expected_check='the connectors report Unavailable during the update',
        station_switch='firmware_no_unavailable',
    ),
)
async def tc_l_13_cs_21(ctx: CaseContext) -> None:
    await l_firmware.tc_l_13_cs(ctx)
    check_station_payloads(ctx, "tc_l_13_cs_21")

@case21(
    id='TC_L_14_CS',
    title='Secure Firmware Update - install scheduled during a transaction',
    block='L',
    purpose='During a transaction the download runs and the install waits: InstallScheduled then Installing.',
    requirements='L01.FR.04',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'the status notifications include InstallScheduled before Installing',
        'no install starts before the transaction has ended',
        'the update completes after the transaction',
    ),
    fault=FaultSpec(
        name='firmware_installs_during_transaction_21',
        description='Installs the firmware while the EV is charging.',
        expected_case='TC_L_14_CS',
        expected_check='no install starts before the transaction has ended',
        station_switch='firmware_installs_during_transaction',
    ),
)
async def tc_l_14_cs_21(ctx: CaseContext) -> None:
    await l_firmware.tc_l_14_cs(ctx)
    check_station_payloads(ctx, "tc_l_14_cs_21")

@case21(
    id='TC_L_15_CS',
    title='Secure Firmware Update - unavailable and install scheduled during a transaction',
    block='L',
    purpose='The station can take the connector out of service, then schedule the install.',
    requirements='L01.FR.04',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'the connectors report Unavailable',
        'the connectors report Unavailable',
    ),
    fault=FaultSpec(
        name='firmware_unavailable_and_schedule_lost_21',
        description='Loses the Unavailable report or the scheduled install.',
        expected_case='TC_L_15_CS',
        expected_check='the connectors report Unavailable',
        station_switch='firmware_unavailable_and_schedule_lost',
    ),
)
async def tc_l_15_cs_21(ctx: CaseContext) -> None:
    await l_firmware.tc_l_15_cs(ctx)
    check_station_payloads(ctx, "tc_l_15_cs_21")

@case21(
    id='TC_L_16_CS',
    title='Secure Firmware Update - Able to update firmware with ongoing transaction',
    block='L',
    purpose='A station that can update without a reboot ends at Installed.',
    requirements='L01.FR.04',
    preconditions='State is EnergyTransferStarted',
    assertions=(
        'the status notifications end with Installed',
        'no InstallRebooting is reported',
    ),
    fault=FaultSpec(
        name='firmware_reboots_when_it_should_not_21',
        description='Reboots although it can install without one.',
        expected_case='TC_L_16_CS',
        expected_check='the status notifications end with Installed',
        station_switch='firmware_reboots_when_it_should_not',
    ),
)
async def tc_l_16_cs_21(ctx: CaseContext) -> None:
    await l_firmware.tc_l_16_cs(ctx)
    check_station_payloads(ctx, "tc_l_16_cs_21")

@case21(
    id='TC_M_09_CS',
    title='Install CA certificate - AdditionalRootCertificateCheck - Rejected',
    block='M',
    purpose='With AdditionalRootCertificateCheck a certificate that is not a valid CA is refused.',
    requirements='M01.FR.03',
    assertions=(
        'InstallCertificateResponse status is Rejected',
        'the existing CSMS root is still listed',
    ),
    fault=FaultSpec(
        name='additional_root_check_skipped_21',
        description='Skips AdditionalRootCertificateCheck and accepts a non-CA certificate.',
        expected_case='TC_M_09_CS',
        expected_check='InstallCertificateResponse status is Rejected',
        station_switch='additional_root_check_skipped',
    ),
    configure=_TWINS['TC_M_09_CS'].configure,
)
async def tc_m_09_cs_21(ctx: CaseContext) -> None:
    await m_certificates.tc_m_09_cs(ctx)
    check_station_payloads(ctx, "tc_m_09_cs_21")



@case21(
    id='TC_N_36_CS',
    title='Retrieve Log Information - Second Request',
    block='N',
    purpose='A second log request while one is uploading cancels the first.',
    requirements='N01.FR.03',
    assertions=(
        'the second GetLogResponse status is AcceptedCanceled',
        'LogStatusNotification reports AcceptedCanceled for the first requestId',
    ),
    fault=FaultSpec(
        name='second_log_request_not_canceled_21',
        description='Starts a second upload without cancelling the first.',
        expected_case='TC_N_36_CS',
        expected_check='the second GetLogResponse status is AcceptedCanceled',
        station_switch='second_log_request_not_canceled',
    ),
)
async def tc_n_36_cs_21(ctx: CaseContext) -> None:
    await n_diagnostics.tc_n_36_cs(ctx)
    check_station_payloads(ctx, "tc_n_36_cs_21")

@case21(
    id='TC_N_27_CS',
    title='Get Customer Information - Accepted + data',
    block='N',
    purpose='The station reports the customer data it holds for the idToken.',
    requirements='N02.FR.01',
    preconditions='A transaction has taken place',
    assertions=(
        'CustomerInformationResponse status is Accepted',
        'NotifyCustomerInformationRequest carries data',
    ),
    fault=FaultSpec(
        name='customer_information_empty_21',
        description='Reports no data although the station has some.',
        expected_case='TC_N_27_CS',
        expected_check='NotifyCustomerInformationRequest carries data',
        station_switch='customer_information_empty',
    ),
)
async def tc_n_27_cs_21(ctx: CaseContext) -> None:
    await n_diagnostics.tc_n_27_cs(ctx)
    check_station_payloads(ctx, "tc_n_27_cs_21")

@case21(
    id='TC_N_28_CS',
    title='Get Customer Information - Accepted + no data',
    block='N',
    purpose='With nothing stored the station still reports, with tbc not true.',
    requirements='N02.FR.01',
    assertions=(
        'CustomerInformationResponse status is Accepted',
        'NotifyCustomerInformationRequest has tbc not true',
    ),
    fault=FaultSpec(
        name='no_data_notification_missing_21',
        description='Sends no notification when there is no data.',
        expected_case='TC_N_28_CS',
        expected_check='NotifyCustomerInformationRequest has tbc not true',
        station_switch='no_data_notification_missing',
    ),
)
async def tc_n_28_cs_21(ctx: CaseContext) -> None:
    await n_diagnostics.tc_n_28_cs(ctx)
    check_station_payloads(ctx, "tc_n_28_cs_21")

@case21(
    id='TC_N_30_CS',
    title='Clear Customer Information - Clear and report + data',
    block='N',
    purpose='Clearing with report sends the data that is being removed. The request sets clear true, so on a station that stores customer records this deletes them, and nothing in the suite puts them back.',
    requirements='N03.FR.01',
    preconditions='A transaction has taken place',
    assertions=(
        'ClearCustomerInformationResponse status is Accepted',
        'NotifyCustomerInformationRequest carries the data that was cleared',
    ),
    fault=FaultSpec(
        name='clear_report_missing_21',
        description='Clears the data without reporting what was removed.',
        expected_case='TC_N_30_CS',
        expected_check='NotifyCustomerInformationRequest carries the data that was cleared',
        station_switch='clear_report_missing',
    ),
)
async def tc_n_30_cs_21(ctx: CaseContext) -> None:
    await n_diagnostics.tc_n_30_cs(ctx)
    check_station_payloads(ctx, "tc_n_30_cs_21")

@case21(
    id='TC_N_31_CS',
    title='Clear Customer Information - Clear and report + no data',
    block='N',
    purpose='Clearing with report and nothing stored still sends a message saying there is no data. The request sets clear true, so on a station that stores customer records this deletes them, and nothing in the suite puts them back.',
    requirements='N03.FR.01',
    assertions=(
        'ClearCustomerInformationResponse status is Accepted',
        'a NotifyCustomerInformationRequest is sent with no data',
    ),
    fault=FaultSpec(
        name='clear_no_data_notification_missing_21',
        description='Sends nothing when there was no data to clear.',
        expected_case='TC_N_31_CS',
        expected_check='a NotifyCustomerInformationRequest is sent with no data',
        station_switch='clear_no_data_notification_missing',
    ),
)
async def tc_n_31_cs_21(ctx: CaseContext) -> None:
    await n_diagnostics.tc_n_31_cs(ctx)
    check_station_payloads(ctx, "tc_n_31_cs_21")

@case21(
    id='TC_N_62_CS',
    title='Clear Customer Information - Clear and report - customerIdentifier',
    block='N',
    purpose='Clearing by customerIdentifier reports the data and leaves nothing to report afterwards. The request sets clear true, so on a station that stores customer records this deletes them, and nothing in the suite puts them back.',
    requirements='N03.FR.01',
    preconditions='A transaction has taken place',
    assertions=(
        'ClearCustomerInformationResponse status is Accepted',
        'the report carries data',
        'a later GetCustomerInformation reports no data',
    ),
    fault=FaultSpec(
        name='clear_keeps_data_21',
        description='Answers Accepted but keeps the customer data.',
        expected_case='TC_N_62_CS',
        expected_check='a later CustomerInformation request reports no data',
        station_switch='clear_keeps_data',
    ),
)
async def tc_n_62_cs_21(ctx: CaseContext) -> None:
    await n_diagnostics.tc_n_62_cs(ctx)
    check_station_payloads(ctx, "tc_n_62_cs_21")

@case21(
    id='TC_D_01_CS',
    title='Send Local Authorization List - Full',
    block='D',
    purpose='A Full update replaces the list and takes the version it was sent, even when that version is lower than the one the station already had.',
    requirements='D01_FR_02, D01_FR_15',
    preconditions='the station implements the Local Authorization List',
    assertions=(
        'a Full update with a lower version number is accepted',
        'GetLocalListVersion returns the version that was sent',
        'the list holds only the token the Full update carried',
    ),
    fault=FaultSpec(
        name='local_list_full_update_keeps_version_21',
        description='Replaces the list on a Full update but keeps the higher version number it already had.',
        expected_case='TC_D_01_CS',
        expected_check='D01: GetLocalListVersion returns the version that was sent',
        station_switch='local_list_full_update_keeps_version',
    ),
    configure=_TWINS['TC_D_01_CS'].configure,
)
async def run_d_01_cs_21(ctx: CaseContext) -> None:
    await d_local_list.run_d_01_cs(ctx)
    check_station_payloads(ctx, "run_d_01_cs_21")

@case21(
    id='TC_D_02_CS',
    title='Send Local Authorization List - Differential Update',
    block='D',
    purpose='A Differential update adds its entries to the list the station already holds and stamps the new version.',
    requirements='D01_FR_02, D01_FR_16',
    preconditions='the station implements the Local Authorization List',
    assertions=(
        'the differential update is accepted',
        'GetLocalListVersion returns the version that was sent',
        'the token from the differential update is in the list',
        'the entry the list already held is still there',
    ),
    fault=FaultSpec(
        name='local_list_differential_replaces_list_21',
        description='Treats a Differential update as a Full one and drops the entries it already held.',
        expected_case='TC_D_02_CS',
        expected_check='D02: the entry the list already held is still there',
        station_switch='local_list_differential_replaces_list',
    ),
    configure=_TWINS['TC_D_02_CS'].configure,
)
async def run_d_02_cs_21(ctx: CaseContext) -> None:
    await d_local_list.run_d_02_cs(ctx)
    check_station_payloads(ctx, "run_d_02_cs_21")

@case21(
    id='TC_D_03_CS',
    title='Send Local Authorization List - Differential Remove',
    block='D',
    purpose='In a Differential update an entry with no idTokenInfo removes that token and leaves the rest alone.',
    requirements='D01_FR_02, D01_FR_17',
    preconditions='the station implements the Local Authorization List',
    assertions=(
        'the differential update is accepted',
        'GetLocalListVersion returns the version that was sent',
        'the token sent without idTokenInfo is removed',
        'the other entry is still in the list',
    ),
    fault=FaultSpec(
        name='local_list_removal_ignored_21',
        description='Adds an entry without idTokenInfo to the list instead of removing the token.',
        expected_case='TC_D_03_CS',
        expected_check='D03: the token sent without idTokenInfo is removed',
        station_switch='local_list_removal_ignored',
    ),
    configure=_TWINS['TC_D_03_CS'].configure,
)
async def run_d_03_cs_21(ctx: CaseContext) -> None:
    await d_local_list.run_d_03_cs(ctx)
    check_station_payloads(ctx, "run_d_03_cs_21")

@case21(
    id='TC_D_04_CS',
    title='Send Local Authorization List - Full with empty list',
    block='D',
    purpose="A Full update that carries no list empties the station's list and leaves the version where it was.",
    requirements='D01_FR_02, D01_FR_04',
    preconditions='the station implements the Local Authorization List',
    assertions=(
        'the empty Full update is accepted',
        'the version number is unchanged',
        'the list is empty',
    ),
    fault=FaultSpec(
        name='local_list_full_empty_ignored_21',
        description='Keeps the entries a Full update with an empty list should have removed.',
        expected_case='TC_D_04_CS',
        expected_check='D04: the list is empty',
        station_switch='local_list_full_empty_ignored',
    ),
    configure=_TWINS['TC_D_04_CS'].configure,
)
async def run_d_04_cs_21(ctx: CaseContext) -> None:
    await d_local_list.run_d_04_cs(ctx)
    check_station_payloads(ctx, "run_d_04_cs_21")

@case21(
    id='TC_D_05_CS',
    title='Send Local Authorization List - Differential with empty list',
    block='D',
    purpose='A Differential update that carries no list changes nothing but the version number.',
    requirements='D01_FR_02, D01_FR_05',
    preconditions='the station implements the Local Authorization List',
    assertions=(
        'the empty differential update is accepted',
        'GetLocalListVersion returns the version that was sent',
        'the entries are still in the list',
    ),
    fault=FaultSpec(
        name='local_list_differential_empty_clears_21',
        description='Empties the list when a differential update carries no entries.',
        expected_case='TC_D_05_CS',
        expected_check='D05: the entries are still in the list',
        station_switch='local_list_differential_empty_clears',
    ),
    configure=_TWINS['TC_D_05_CS'].configure,
)
async def run_d_05_cs_21(ctx: CaseContext) -> None:
    await d_local_list.run_d_05_cs(ctx)
    check_station_payloads(ctx, "run_d_05_cs_21")

@case21(
    id='TC_D_06_CS',
    title='Send Local Authorization List - VersionMismatch',
    block='D',
    purpose="A Differential update whose version is lower than the station's is refused, and nothing changes.",
    requirements='D01_FR_19',
    preconditions='the station implements the Local Authorization List and holds a list at version 5',
    assertions=(
        'the response status is VersionMismatch',
        'the version number is unchanged',
        'the token in the refused update is not in the list',
    ),
    fault=FaultSpec(
        name='local_list_version_mismatch_accepted_21',
        description='Accepts a differential update whose version number is lower than the current one.',
        expected_case='TC_D_06_CS',
        expected_check='D06: the response status is VersionMismatch',
        station_switch='local_list_version_mismatch_accepted',
    ),
    configure=_TWINS['TC_D_06_CS'].configure,
)
async def run_d_06_cs_21(ctx: CaseContext) -> None:
    await d_local_list.run_d_06_cs(ctx)
    check_station_payloads(ctx, "run_d_06_cs_21")

@case21(
    id='TC_D_07_CS',
    title='Send Local Authorization List - Persistent over reboot',
    block='D',
    purpose='The list and its version live in non-volatile memory: both are still there after a reboot.',
    requirements='D01_FR_10',
    preconditions='the station implements the Local Authorization List and stores it in non-volatile memory',
    assertions=(
        'ResetResponse.status is Accepted',
        'the station boots with reason RemoteReset',
        'GetLocalListVersion still reports the version the list had before the reboot',
        'the entries are still in the list after the reboot',
    ),
    fault=FaultSpec(
        name='local_list_lost_on_reboot_21',
        description='Keeps the list in volatile memory and loses it on a reboot.',
        expected_case='TC_D_07_CS',
        expected_check='D07: GetLocalListVersion still reports the version the list had before the reboot',
        station_switch='local_list_lost_on_reboot',
    ),
    configure=_TWINS['TC_D_07_CS'].configure,
)
async def run_d_07_cs_21(ctx: CaseContext) -> None:
    await d_local_list.run_d_07_cs(ctx)
    check_station_payloads(ctx, "run_d_07_cs_21")

@case21(
    id='TC_D_08_CS',
    title='Get Local List Version - Success',
    block='D',
    purpose='GetLocalListVersion answers with the version of the list the station holds.',
    requirements='D02_FR_01',
    preconditions='the station implements the Local Authorization List',
    assertions=(
        'GetLocalListVersion returns the version of the list the station holds',
    ),
    fault=FaultSpec(
        name='get_local_list_version_zero_21',
        description='Answers GetLocalListVersion with version 0 whatever list it holds.',
        expected_case='TC_D_08_CS',
        expected_check='D08: GetLocalListVersion returns the version of the list the station holds',
        station_switch='get_local_list_version_zero',
    ),
    configure=_TWINS['TC_D_08_CS'].configure,
)
async def run_d_08_cs_21(ctx: CaseContext) -> None:
    await d_local_list.run_d_08_cs(ctx)
    check_station_payloads(ctx, "run_d_08_cs_21")

@case21(
    id='TC_D_10_CS',
    title='Get Local List Version - Function disabled',
    block='D',
    purpose='With LocalAuthListCtrlr.Enabled false the station reports version 0, not the version it still remembers.',
    requirements='D02_FR_03',
    preconditions='the station implements the Local Authorization List',
    assertions=(
        'setup: the local list is disabled',
        'GetLocalListVersion returns 0 while the local list is disabled',
    ),
    fault=FaultSpec(
        name='local_list_version_ignores_disabled_21',
        description='Reports the stored list version while the local list is disabled.',
        expected_case='TC_D_10_CS',
        expected_check='D10: GetLocalListVersion returns 0 while the local list is disabled',
        station_switch='local_list_version_ignores_disabled',
    ),
    configure=_TWINS['TC_D_10_CS'].configure,
)
async def run_d_10_cs_21(ctx: CaseContext) -> None:
    await d_local_list.run_d_10_cs(ctx)
    check_station_payloads(ctx, "run_d_10_cs_21")

@case21(
    id='TC_H_01_CS',
    title='Reserve a specific EVSE - Accepted - Valid idToken',
    block='H',
    purpose='The EVSE is reserved for an idToken; when that driver authorizes, the connector goes back to Available and the transaction starts.',
    requirements='H01.FR.15, H03.FR.01, H03.FR.09, H03.FR.10',
    preconditions='the station implements ReservationCtrlr with ReservationAvailable true',
    assertions=(
        'the reserved EVSE is reported Reserved',
        'the connector reports Available once the reserved driver authorized',
        'a NotifyEvent reports AvailabilityState Available with trigger Delta',
        'the transaction reaches chargingState Charging',
    ),
    fault=FaultSpec(
        name='reservation_not_cleared_on_authorize_21',
        description='Keeps the connector Reserved after the idToken the EVSE was reserved for arrives.',
        expected_case='TC_H_01_CS',
        expected_check='H01: the connector reports Available once the reserved driver authorized',
        station_switch='reservation_not_cleared_on_authorize',
    ),
    configure=_TWINS['TC_H_01_CS'].configure,
)
async def run_h_01_cs_21(ctx: CaseContext) -> None:
    await h_reservation.run_h_01_cs(ctx)
    check_station_payloads(ctx, "run_h_01_cs_21")

@case21(
    id='TC_H_02_CS',
    title='Reserve a specific EVSE - Accepted - Different idToken',
    block='H',
    purpose='A reserved EVSE starts nothing for another idToken, whether that token comes from the reader or from RequestStartTransaction.',
    requirements='H03.FR.01, F01.FR.22',
    preconditions='the station implements ReservationCtrlr with ReservationAvailable true, and starts on EVConnected',
    assertions=(
        'no TransactionEventRequest starts a session for the other idToken',
        'no TransactionEventRequest reports chargingState Charging',
        'RequestStartTransaction with the other idToken is Rejected',
    ),
    fault=FaultSpec(
        name='reservation_ignored_for_start_21',
        description='Starts a transaction on a reserved EVSE for an idToken the reservation was not made for.',
        expected_case='TC_H_02_CS',
        expected_check='H02: no TransactionEventRequest starts a session for the other idToken',
        station_switch='reservation_ignored_for_start',
    ),
    configure=_TWINS['TC_H_02_CS'].configure,
)
async def run_h_02_cs_21(ctx: CaseContext) -> None:
    await h_reservation.run_h_02_cs(ctx)
    check_station_payloads(ctx, "run_h_02_cs_21")




@case21(
    id='TC_H_07_CS',
    title='Reserve a specific EVSE - Reservation Ended / not used',
    block='H',
    purpose='A reservation whose idToken never arrives ends at its expiry: the connector is free again and the station tells the CSMS the reservation Expired.',
    requirements='H04.FR.01, H04.FR.02, H04.FR.03',
    preconditions='the station implements ReservationCtrlr with ReservationAvailable true',
    assertions=(
        'the connector reports Available after the reservation expired',
        'a NotifyEvent reports AvailabilityState Available after the reservation expired',
        'a ReservationStatusUpdateRequest reports the reservation Expired',
        'the transaction reaches chargingState Charging afterwards',
    ),
    fault=FaultSpec(
        name='reservation_not_expired_21',
        description='Ends the reservation on time but never reports it to the CSMS.',
        expected_case='TC_H_07_CS',
        expected_check='H07: a ReservationStatusUpdateRequest reports the reservation Expired',
        station_switch='reservation_not_expired',
    ),
    configure=_TWINS['TC_H_07_CS'].configure,
)
async def run_h_07_cs_21(ctx: CaseContext) -> None:
    await h_reservation.run_h_07_cs(ctx)
    check_station_payloads(ctx, "run_h_07_cs_21")

@case21(
    id='TC_H_22_CS',
    title='Reserve a specific EVSE - Configured to Reject',
    block='H',
    purpose='A station that is configured not to take reservations answers Rejected.',
    requirements='H01.FR.01',
    preconditions='the station is configured not to accept reservations',
    assertions=(
        'ReserveNow is Rejected while ReservationCtrlr.Enabled is false',
        'no reservation is held',
    ),
    fault=FaultSpec(
        name='reservation_accepted_when_disabled_21',
        description='Accepts a reservation while ReservationCtrlr.Enabled is false.',
        expected_case='TC_H_22_CS',
        expected_check='H22: ReserveNow is Rejected while ReservationCtrlr.Enabled is false',
        station_switch='reservation_accepted_when_disabled',
    ),
    configure=_TWINS['TC_H_22_CS'].configure,
)
async def run_h_22_cs_21(ctx: CaseContext) -> None:
    await h_reservation.run_h_22_cs(ctx)
    check_station_payloads(ctx, "run_h_22_cs_21")



@case21(
    id='TC_H_08_CS',
    title='Reserve an unspecified EVSE - Accepted',
    block='H',
    purpose='A station that may reserve an EVSE the CSMS did not name places the reservation on its free EVSE, reports it Reserved, and lets that driver charge when they arrive.',
    requirements='H01.FR.04, H01.FR.07, H01.FR.15, H03.FR.03',
    preconditions='ReservationNonEvseSpecific is true',
    assertions=(
        'the unspecified reservation is accepted',
        'the connector reports Reserved',
        'a NotifyEvent reports AvailabilityState Reserved',
        'the transaction reaches chargingState Charging when the reserved driver arrives',
    ),
    fault=FaultSpec(
        name='unspecified_reservation_unreported_21',
        description='Accepts a reservation without a named EVSE but leaves the connector Available.',
        expected_case='TC_H_08_CS',
        expected_check='H08: the connector reports Reserved',
        station_switch='unspecified_reservation_unreported',
    ),
    configure=_TWINS['TC_H_08_CS'].configure,
)
async def run_h_08_cs_21(ctx: CaseContext) -> None:
    await h_reservation.run_h_08_cs(ctx)
    check_station_payloads(ctx, "run_h_08_cs_21")

@case21(
    id='TC_H_09_CS',
    title='Reserve an unspecified EVSE - Occupied - EVSE Reserved',
    block='H',
    purpose='When every EVSE is already reserved, an unspecified reservation is answered Occupied.',
    requirements='H01.FR.11',
    preconditions='ReservationNonEvseSpecific is true',
    assertions=(
        'every EVSE is reserved',
        'the unspecified reservation is answered Occupied',
    ),
    fault=FaultSpec(
        name='unspecified_reservation_ignores_reserved_21',
        description='Accepts an unspecified reservation although every EVSE is already reserved.',
        expected_case='TC_H_09_CS',
        expected_check='H09: the unspecified reservation is answered Occupied',
        station_switch='unspecified_reservation_ignores_reserved',
    ),
    configure=_TWINS['TC_H_09_CS'].configure,
)
async def run_h_09_cs_21(ctx: CaseContext) -> None:
    await h_reservation.run_h_09_cs(ctx)
    check_station_payloads(ctx, "run_h_09_cs_21")

@case21(
    id='TC_H_10_CS',
    title='Reserve an unspecified EVSE - Occupied - EVSE Occupied',
    block='H',
    purpose='When every EVSE has a transaction on it, an unspecified reservation is answered Occupied.',
    requirements='H01.FR.13',
    preconditions='ReservationNonEvseSpecific is true',
    assertions=(
        'the transaction is running',
        'the unspecified reservation is answered Occupied',
    ),
    fault=FaultSpec(
        name='unspecified_reservation_ignores_occupied_21',
        description='Accepts an unspecified reservation although every EVSE is charging.',
        expected_case='TC_H_10_CS',
        expected_check='H10: the unspecified reservation is answered Occupied',
        station_switch='unspecified_reservation_ignores_occupied',
    ),
    configure=_TWINS['TC_H_10_CS'].configure,
)
async def run_h_10_cs_21(ctx: CaseContext) -> None:
    await h_reservation.run_h_10_cs(ctx)
    check_station_payloads(ctx, "run_h_10_cs_21")

@case21(
    id='TC_H_12_CS',
    title='Reserve an unspecified EVSE - Unavailable',
    block='H',
    purpose='When the station is Inoperative, an unspecified reservation is answered Unavailable.',
    requirements='H01.FR.14',
    preconditions='ReservationNonEvseSpecific is true',
    assertions=(
        'the station is Inoperative',
        'the unspecified reservation is answered Unavailable',
    ),
    fault=FaultSpec(
        name='unspecified_reservation_ignores_unavailable_21',
        description='Accepts an unspecified reservation on a station whose connectors are all Unavailable.',
        expected_case='TC_H_12_CS',
        expected_check='H12: the unspecified reservation is answered Unavailable',
        station_switch='unspecified_reservation_ignores_unavailable',
    ),
    configure=_TWINS['TC_H_12_CS'].configure,
)
async def run_h_12_cs_21(ctx: CaseContext) -> None:
    await h_reservation.run_h_12_cs(ctx)
    check_station_payloads(ctx, "run_h_12_cs_21")

@case21(
    id='TC_H_13_CS',
    title='Reserve an unspecified EVSE - Rejected',
    block='H',
    purpose='A station that cannot reserve an EVSE the CSMS did not name answers Rejected.',
    requirements='H01.FR.19',
    preconditions='ReservationNonEvseSpecific is false or not implemented',
    assertions=(
        'ReserveNow without an evseId is Rejected',
        'no reservation is held',
    ),
    fault=FaultSpec(
        name='unspecified_reservation_accepted_21',
        description='Accepts a reservation that names no EVSE although ReservationNonEvseSpecific is false.',
        expected_case='TC_H_13_CS',
        expected_check='H13: ReserveNow without an evseId is Rejected',
        station_switch='unspecified_reservation_accepted',
    ),
    configure=_TWINS['TC_H_13_CS'].configure,
)
async def run_h_13_cs_21(ctx: CaseContext) -> None:
    await h_reservation.run_h_13_cs(ctx)
    check_station_payloads(ctx, "run_h_13_cs_21")

@case21(
    id='TC_H_14_CS',
    title='Reserve an unspecified EVSE - Amount of EVSEs available equals the amount of reservations',
    block='H',
    purpose='Reserving every EVSE one unspecified reservation at a time is accepted each time, and leaves every connector Reserved.',
    requirements='H01.FR.20',
    preconditions='ReservationNonEvseSpecific is true',
    assertions=(
        'every unspecified reservation is accepted',
        'every connector of the station reports Reserved',
    ),
    fault=FaultSpec(
        name='last_unspecified_reservation_refused_21',
        description="Refuses the unspecified reservation that would fill the station's last free EVSE.",
        expected_case='TC_H_14_CS',
        expected_check='H14: every unspecified reservation is accepted',
        station_switch='last_unspecified_reservation_refused',
    ),
    configure=_TWINS['TC_H_14_CS'].configure,
)
async def run_h_14_cs_21(ctx: CaseContext) -> None:
    await h_reservation.run_h_14_cs(ctx)
    check_station_payloads(ctx, "run_h_14_cs_21")

@case21(
    id='TC_H_24_CS',
    title='Reserve an unspecified EVSE - GroupIdToken',
    block='H',
    purpose='An unspecified reservation with a group idToken takes the last free EVSE, and a token of that group may use it.',
    requirements='H03.FR.06',
    preconditions='ReservationNonEvseSpecific is true, and all EVSEs but one are reserved',
    assertions=(
        'the unspecified reservation with a group idToken is accepted',
        'the last free EVSE reports Reserved',
        'the transaction reaches chargingState Charging for a token of the group',
    ),
    fault=FaultSpec(
        name='group_reservation_not_placed_21',
        description='Accepts an unspecified reservation with a group idToken but reserves no EVSE.',
        expected_case='TC_H_24_CS',
        expected_check='H24: the last free EVSE reports Reserved',
        station_switch='group_reservation_not_placed',
    ),
    configure=_TWINS['TC_H_24_CS'].configure,
)
async def run_h_24_cs_21(ctx: CaseContext) -> None:
    await h_reservation.run_h_24_cs(ctx)
    check_station_payloads(ctx, "run_h_24_cs_21")

@case21(
    id='TC_H_15_CS',
    title='Reserve a connector with a specific type - Success',
    block='H',
    purpose='A reservation that names a connector type takes the connector of that type, and the connector of the other type on the same EVSE is out of use while it lasts.',
    requirements='H01.FR.06, H01.FR.09, H01.FR.15, H03.FR.02',
    preconditions='the station supports reserving a connector of a specific ConnectorType',
    assertions=(
        'the reservation for the connector type is accepted',
        'the connector of that type reports Reserved',
        'the connector of the other type reports Unavailable',
        'the transaction reaches chargingState Charging when the reserved driver arrives',
    ),
    fault=FaultSpec(
        name='connector_type_reservation_unreported_21',
        description='Accepts a reservation for a connector type without reporting the connector Reserved.',
        expected_case='TC_H_15_CS',
        expected_check='H15: the connector of that type reports Reserved',
        station_switch='connector_type_reservation_unreported',
    ),
    configure=_TWINS['TC_H_15_CS'].configure,
)
async def run_h_15_cs_21(ctx: CaseContext) -> None:
    await h_reservation.run_h_15_cs(ctx)
    check_station_payloads(ctx, "run_h_15_cs_21")

@case21(
    id='TC_H_16_CS',
    title='Reserve a connector with a specific type - Amount of available connectors of a type equals the amount of reservations',
    block='H',
    purpose='A reservation for a connector type when every connector of that type is already reserved is answered Occupied.',
    requirements='H01.FR.11',
    preconditions='the station supports reserving a connector of a specific ConnectorType',
    assertions=(
        'the first reservation for the connector type is accepted',
        'the second reservation for the same connector type is answered Occupied',
    ),
    fault=FaultSpec(
        name='connector_type_occupied_accepted_21',
        description='Accepts a reservation for a connector type although every connector of that type is taken.',
        expected_case='TC_H_16_CS',
        expected_check='H16: the second reservation for the same connector type is answered Occupied',
        station_switch='connector_type_occupied_accepted',
    ),
    configure=_TWINS['TC_H_16_CS'].configure,
)
async def run_h_16_cs_21(ctx: CaseContext) -> None:
    await h_reservation.run_h_16_cs(ctx)
    check_station_payloads(ctx, "run_h_16_cs_21")

@case21(
    id='TC_H_17_CS',
    title='Cancel reservation of an EVSE - Success',
    block='H',
    purpose='CancelReservation ends the reservation and the connectors go back to Available.',
    requirements='H02.FR.02',
    preconditions='the station implements ReservationCtrlr with ReservationAvailable true',
    assertions=(
        'CancelReservationResponse.status is Accepted',
        'the connector reports Available after the cancellation',
        'no reservation is held',
    ),
    fault=FaultSpec(
        name='cancel_reservation_keeps_status_21',
        description='Answers CancelReservation with Accepted but leaves the connector Reserved.',
        expected_case='TC_H_17_CS',
        expected_check='H17: the connector reports Available after the cancellation',
        station_switch='cancel_reservation_keeps_status',
    ),
    configure=_TWINS['TC_H_17_CS'].configure,
)
async def run_h_17_cs_21(ctx: CaseContext) -> None:
    await h_reservation.run_h_17_cs(ctx)
    check_station_payloads(ctx, "run_h_17_cs_21")

@case21(
    id='TC_H_18_CS',
    title='Cancel reservation of an EVSE - Rejected',
    block='H',
    purpose='A CancelReservation that matches no reservation is Rejected.',
    requirements='H02.FR.01',
    preconditions='the station implements ReservationCtrlr with ReservationAvailable true',
    assertions=(
        'CancelReservation for an unknown reservationId is Rejected',
    ),
    fault=FaultSpec(
        name='cancel_unknown_reservation_accepted_21',
        description='Accepts a CancelReservation that matches no reservation.',
        expected_case='TC_H_18_CS',
        expected_check='H18: CancelReservation for an unknown reservationId is Rejected',
        station_switch='cancel_unknown_reservation_accepted',
    ),
    configure=_TWINS['TC_H_18_CS'].configure,
)
async def run_h_18_cs_21(ctx: CaseContext) -> None:
    await h_reservation.run_h_18_cs(ctx)
    check_station_payloads(ctx, "run_h_18_cs_21")

@case21(
    id='TC_H_21_CS',
    title='Charging Station cancels reservation when Unavailable',
    block='H',
    purpose='An EVSE that the CSMS sets Inoperative loses its reservation, and the station reports it Removed.',
    requirements='H01.FR.17',
    preconditions='the station implements ReservationCtrlr with ReservationAvailable true',
    assertions=(
        'ChangeAvailabilityResponse.status is Accepted',
        'every connector of the EVSE reports Unavailable',
        'a ReservationStatusUpdateRequest reports the reservation Removed',
        'every connector of the EVSE reports Available again when it is set Operative',
        'the transaction reaches chargingState Charging afterwards',
    ),
    fault=FaultSpec(
        name='reservation_not_cancelled_on_unavailable_21',
        description='Keeps a reservation on an EVSE that was set Inoperative, and never reports it.',
        expected_case='TC_H_21_CS',
        expected_check='H21: a ReservationStatusUpdateRequest reports the reservation Removed',
        station_switch='reservation_not_cancelled_on_unavailable',
    ),
    configure=_TWINS['TC_H_21_CS'].configure,
)
async def run_h_21_cs_21(ctx: CaseContext) -> None:
    await h_reservation.run_h_21_cs(ctx)
    check_station_payloads(ctx, "run_h_21_cs_21")

@case21(
    id='TC_N_02_CS',
    title='Get Monitoring Report - with component/variable',
    block='N',
    purpose='A report that names components and variables carries the monitors of exactly those, including every monitor of a named EVSE.',
    requirements='N02.FR.01, N02.FR.03, N02.FR.04, N02.FR.05, N02.FR.08, N02.FR.09',
    preconditions='the station implements device model monitoring',
    assertions=(
        'the report request is accepted',
        'a Delta monitor for AvailabilityState is reported for the ChargingStation',
        'a Delta monitor for AvailabilityState is reported for the EVSE',
        'nothing outside the named components is reported',
    ),
    fault=FaultSpec(
        name='monitoring_report_ignores_component_filter_21',
        description='Reports monitors outside the components and variables the request named.',
        expected_case='TC_N_02_CS',
        expected_check='N02: nothing outside the named components is reported',
        station_switch='monitoring_report_ignores_component_filter',
    ),
)
async def run_n_02_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_02_cs(ctx)
    check_station_payloads(ctx, "run_n_02_cs_21")

@case21(
    id='TC_N_03_CS',
    title='Get Monitoring Report - with component criteria and component/variable',
    block='N',
    purpose='Component criteria and a component list together select the monitors that satisfy both, and a selection that matches nothing is answered EmptyResultSet with no report.',
    requirements='N02.FR.01, N02.FR.03, N02.FR.04, N02.FR.05, N02.FR.09, N02.FR.10, N02.FR.13',
    preconditions='the station implements device model monitoring',
    assertions=(
        'a selection that matches no monitor is answered EmptyResultSet',
        'no report is sent for that selection',
        'the selection that matches is accepted',
        'the reported monitors are Delta monitors of the named components',
    ),
    fault=FaultSpec(
        name='empty_monitoring_report_reported_21',
        description='Answers a selection that matches nothing with Accepted and an empty report.',
        expected_case='TC_N_03_CS',
        expected_check='N03: a selection that matches no monitor is answered EmptyResultSet',
        station_switch='empty_monitoring_report_reported',
    ),
)
async def run_n_03_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_03_cs(ctx)
    check_station_payloads(ctx, "run_n_03_cs_21")

@case21(
    id='TC_N_47_CS',
    title='Get Monitoring report - Report all',
    block='N',
    purpose='A report request with no criteria and no component list carries every monitor the station holds.',
    requirements='N02.FR.01, N02.FR.11',
    preconditions='the station implements device model monitoring',
    assertions=(
        'the report request is accepted',
        'the report carries the Delta monitor for AvailabilityState of the ChargingStation',
        'the report carries the Delta monitor for AvailabilityState of the EVSE',
        'the report answers with the requestId it was asked with',
    ),
    fault=FaultSpec(
        name='report_all_drops_monitors_21',
        description='Leaves a monitor out of a report that asked for all of them.',
        expected_case='TC_N_47_CS',
        expected_check='N47: the report carries the Delta monitor for AvailabilityState of the EVSE',
        station_switch='report_all_drops_monitors',
    ),
)
async def run_n_47_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_47_cs(ctx)
    check_station_payloads(ctx, "run_n_47_cs_21")

@case21(
    id='TC_N_05_CS',
    title='Set Monitoring Base - success',
    block='N',
    purpose='All three monitoring bases are accepted.',
    requirements='N03.FR.01, N03.FR.03, N03.FR.04, N03.FR.05',
    preconditions='the station implements device model monitoring',
    assertions=(
        'monitoringBase All is accepted',
        'monitoringBase FactoryDefault is accepted',
        'monitoringBase HardWiredOnly is accepted',
    ),
    fault=FaultSpec(
        name='monitoring_base_all_rejected_21',
        description='Refuses the monitoring base All.',
        expected_case='TC_N_05_CS',
        expected_check='N05: monitoringBase All is accepted',
        station_switch='monitoring_base_all_rejected',
    ),
)
async def run_n_05_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_05_cs(ctx)
    check_station_payloads(ctx, "run_n_05_cs_21")

@case21(
    id='TC_N_06_CS',
    title='Set Monitoring Base - test removal custom monitors',
    block='N',
    purpose='Selecting HardWiredOnly removes the monitors that are not hard-wired, so a report that carried one before carries nothing after.',
    requirements='N03.FR.01, N03.FR.05',
    preconditions='the station implements device model monitoring',
    assertions=(
        'the monitor is reported before the base changes',
        'SetMonitoringBaseResponse.status is Accepted',
        'the monitor is gone after the base changed to HardWiredOnly',
    ),
    fault=FaultSpec(
        name='monitoring_base_keeps_custom_21',
        description='Keeps the custom and preconfigured monitors when the base is set to HardWiredOnly.',
        expected_case='TC_N_06_CS',
        expected_check='N06: the monitor is gone after the base changed to HardWiredOnly',
        station_switch='monitoring_base_keeps_custom',
    ),
)
async def run_n_06_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_06_cs(ctx)
    check_station_payloads(ctx, "run_n_06_cs_21")

@case21(
    id='TC_N_08_CS',
    title='Set Variable Monitoring - one setMonitoringData element',
    block='N',
    purpose='One monitor is installed, answered with its id, and the station reports it afterwards.',
    requirements='N04.FR.01, N04.FR.02, N04.FR.08, N04.FR.11',
    preconditions='the station implements device model monitoring',
    assertions=(
        'the monitor is accepted with an id',
        'the answer echoes the monitor that was asked for',
        'the station reports the monitor afterwards',
    ),
    fault=FaultSpec(
        name='set_monitor_not_installed_21',
        description='Answers SetVariableMonitoring with Accepted and keeps no monitor.',
        expected_case='TC_N_08_CS',
        expected_check='N08: the station reports the monitor afterwards',
        station_switch='set_monitor_not_installed',
    ),
)
async def run_n_08_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_08_cs(ctx)
    check_station_payloads(ctx, "run_n_08_cs_21")

@case21(
    id='TC_N_09_CS',
    title='Set Variable Monitoring - Multiple elements on different components',
    block='N',
    purpose='Two monitors on different components in one request are both installed.',
    requirements='N04.FR.01, N04.FR.02, N04.FR.09',
    preconditions='the station implements device model monitoring',
    assertions=(
        'both monitors are accepted',
        'each answer carries its own id',
    ),
    fault=FaultSpec(
        name='set_monitor_second_element_fails_21',
        description='Installs only the first monitor of a request that carries two.',
        expected_case='TC_N_09_CS',
        expected_check='N09: both monitors are accepted',
        station_switch='set_monitor_second_element_fails',
    ),
)
async def run_n_09_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_09_cs(ctx)
    check_station_payloads(ctx, "run_n_09_cs_21")

@case21(
    id='TC_N_10_CS',
    title='Set Variable Monitoring - Multiple monitors on the same component',
    block='N',
    purpose='Two monitors on the same component and variable with different severities are both installed.',
    requirements='N04.FR.01, N04.FR.09',
    preconditions='the station implements device model monitoring',
    assertions=(
        'both monitors are accepted',
        'the station holds both severities',
    ),
    fault=FaultSpec(
        name='set_monitor_second_severity_duplicate_21',
        description='Treats a second monitor with a different severity as a duplicate.',
        expected_case='TC_N_10_CS',
        expected_check='N10: both monitors are accepted',
        station_switch='set_monitor_second_severity_duplicate',
    ),
)
async def run_n_10_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_10_cs(ctx)
    check_station_payloads(ctx, "run_n_10_cs_21")

@case21(
    id='TC_N_11_CS',
    title='Set Variable Monitoring - Unknown component',
    block='N',
    purpose='A monitor on an EVSE that does not exist, or on a component that does not exist, is refused and no id is returned for it.',
    requirements='N04.FR.03',
    preconditions='the station implements device model monitoring',
    assertions=(
        'a monitor on an unknown EVSE is refused',
        'a monitor on an unknown component is refused',
        'neither answer carries an id',
    ),
    fault=FaultSpec(
        name='unknown_component_accepted_21',
        description='Installs a monitor on a component the station does not have.',
        expected_case='TC_N_11_CS',
        expected_check='N11: a monitor on an unknown EVSE is refused',
        station_switch='unknown_component_accepted',
    ),
)
async def run_n_11_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_11_cs(ctx)
    check_station_payloads(ctx, "run_n_11_cs_21")

@case21(
    id='TC_N_12_CS',
    title='Set Variable Monitoring - Value out of range - Delta monitor',
    block='N',
    purpose='A Delta monitor with a negative value is refused.',
    requirements='N04.FR.14',
    preconditions='the station implements device model monitoring',
    assertions=(
        'a negative Delta value is refused as out of range',
    ),
    fault=FaultSpec(
        name='negative_delta_accepted_21',
        description='Installs a Delta monitor whose value is negative.',
        expected_case='TC_N_12_CS',
        expected_check='N12: a negative Delta value is refused as out of range',
        station_switch='negative_delta_accepted',
    ),
)
async def run_n_12_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_12_cs(ctx)
    check_station_payloads(ctx, "run_n_12_cs_21")

@case21(
    id='TC_N_13_CS',
    title='Set Variable Monitoring - Value out of range - Threshold monitor',
    block='N',
    purpose="An UpperThreshold above the variable's maxLimit is refused.",
    requirements='N04.FR.06',
    preconditions='the station implements device model monitoring',
    assertions=(
        "a threshold above the variable's maxLimit is refused as out of range",
    ),
    fault=FaultSpec(
        name='threshold_above_max_accepted_21',
        description="Installs an UpperThreshold above the variable's maxLimit.",
        expected_case='TC_N_13_CS',
        expected_check="N13: a threshold above the variable's maxLimit is refused as out of range",
        station_switch='threshold_above_max_accepted',
    ),
)
async def run_n_13_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_13_cs(ctx)
    check_station_payloads(ctx, "run_n_13_cs_21")

@case21(
    id='TC_N_15_CS',
    title='Set Variable Monitoring - Duplicate Variable type/severity combination',
    block='N',
    purpose='The first of two identical monitors is installed and the second is answered Duplicate.',
    requirements='N04.FR.10',
    preconditions='the station implements device model monitoring',
    assertions=(
        'the first monitor is accepted with an id',
        'the identical second monitor is answered Duplicate',
    ),
    fault=FaultSpec(
        name='duplicate_monitor_accepted_21',
        description='Installs two monitors with the same type and severity on one variable.',
        expected_case='TC_N_15_CS',
        expected_check='N15: the identical second monitor is answered Duplicate',
        station_switch='duplicate_monitor_accepted',
    ),
)
async def run_n_15_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_15_cs(ctx)
    check_station_payloads(ctx, "run_n_15_cs_21")

@case21(
    id='TC_N_24_CS',
    title='Set Variable Monitoring - Periodic event',
    block='N',
    purpose='A Periodic monitor reports the value it watches every interval.',
    requirements='N04.FR.01, N04.FR.08, N08.FR.05, N08.FR.06',
    preconditions='the station implements device model monitoring',
    assertions=(
        'the periodic monitor is accepted',
        'a NotifyEvent with trigger Periodic follows',
        'the event names the monitor that raised it',
    ),
    fault=FaultSpec(
        name='periodic_monitor_never_fires_21',
        description='Installs a periodic monitor and never sends the periodic event.',
        expected_case='TC_N_24_CS',
        expected_check='N24: a NotifyEvent with trigger Periodic follows',
        station_switch='periodic_monitor_never_fires',
    ),
)
async def run_n_24_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_24_cs(ctx)
    check_station_payloads(ctx, "run_n_24_cs_21")

@case21(
    id='TC_N_37_CS',
    title='Set Variable Monitoring - Unknown Variable',
    block='N',
    purpose='A monitor on a variable the component does not have is answered UnknownVariable.',
    requirements='N04.FR.04',
    preconditions='the station implements device model monitoring',
    assertions=(
        'the monitor is answered UnknownVariable',
        'the answer echoes the monitor that was asked for',
    ),
    fault=FaultSpec(
        name='unknown_variable_accepted_21',
        description='Installs a monitor on a variable the component does not have.',
        expected_case='TC_N_37_CS',
        expected_check='N37: the monitor is answered UnknownVariable',
        station_switch='unknown_variable_accepted',
    ),
)
async def run_n_37_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_37_cs(ctx)
    check_station_payloads(ctx, "run_n_37_cs_21")

@case21(
    id='TC_N_39_CS',
    title='Set Variable Monitoring - Component/Variable combination does NOT correspond',
    block='N',
    purpose='A monitor is installed on a non-numeric variable, and a request that names that id with another variable is refused: an id names one monitor on one variable.',
    requirements='N04.FR.16',
    preconditions='the station implements device model monitoring',
    assertions=(
        'the monitor on the non-numeric variable is accepted',
        'moving that monitor to another variable by id is refused',
        'the report still carries the monitor where it was installed',
    ),
    fault=FaultSpec(
        name='monitor_moved_to_other_variable_21',
        description='Moves a monitor to another variable because the request carried its id.',
        expected_case='TC_N_39_CS',
        expected_check='N39: moving that monitor to another variable by id is refused',
        station_switch='monitor_moved_to_other_variable',
    ),
)
async def run_n_39_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_39_cs(ctx)
    check_station_payloads(ctx, "run_n_39_cs_21")

@case21(
    id='TC_N_40_CS',
    title='Set Variable Monitoring - Replace Variable Monitor',
    block='N',
    purpose="A request that names a monitor's id replaces that monitor, and the report shows the new severity.",
    requirements='N04.FR.12',
    preconditions='the station implements device model monitoring',
    assertions=(
        'the replacement is accepted',
        'the report shows the monitor with its new severity',
    ),
    fault=FaultSpec(
        name='monitor_replace_ignored_21',
        description='Answers Accepted for a replacement and keeps the old severity.',
        expected_case='TC_N_40_CS',
        expected_check='N40: the report shows the monitor with its new severity',
        station_switch='monitor_replace_ignored',
    ),
)
async def run_n_40_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_40_cs(ctx)
    check_station_payloads(ctx, "run_n_40_cs_21")

@case21(
    id='TC_N_41_CS',
    title='Set Variable Monitoring - Return to FactoryDefault',
    block='N',
    purpose='A preconfigured monitor that the CSMS changed comes back as it was when the base is set to FactoryDefault.',
    requirements='N03.FR.04, N04.FR.15',
    preconditions='a preconfigured monitor exists',
    assertions=(
        'the station holds a preconfigured monitor',
        'the change to that monitor is accepted',
        'FactoryDefault brings the monitor back as it was configured',
    ),
    fault=FaultSpec(
        name='factory_default_keeps_modified_21',
        description="Keeps the CSMS's change to a preconfigured monitor when the base returns to FactoryDefault.",
        expected_case='TC_N_41_CS',
        expected_check='N41: FactoryDefault brings the monitor back as it was configured',
        station_switch='factory_default_keeps_modified',
    ),
)
async def run_n_41_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_41_cs(ctx)
    check_station_payloads(ctx, "run_n_41_cs_21")

@case21(
    id='TC_N_43_CS',
    title='Set Variable Monitoring - First and third element valid, the second out of range',
    block='N',
    purpose='In one request the out-of-range element is refused and the two valid ones are installed.',
    requirements='N04.FR.01, N04.FR.14',
    preconditions='the station implements device model monitoring',
    assertions=(
        'the first element is accepted',
        'the out-of-range element is refused',
        'the third element is accepted',
    ),
    fault=FaultSpec(
        name='mixed_elements_all_accepted_21',
        description='Installs every element of a request although one is out of range.',
        expected_case='TC_N_43_CS',
        expected_check='N43: the out-of-range element is refused',
        station_switch='mixed_elements_all_accepted',
    ),
)
async def run_n_43_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_43_cs(ctx)
    check_station_payloads(ctx, "run_n_43_cs_21")

@case21(
    id='TC_N_51_CS',
    title='Set Variable Monitoring - Modifying a VariableMonitor and trigger',
    block='N',
    purpose="Changing a monitor's threshold to a value the variable already exceeds raises the event at once.",
    requirements='N07.FR.11',
    preconditions='the station implements device model monitoring',
    assertions=(
        'the monitor is installed with a value the variable does not exceed',
        'the changed threshold is accepted',
        'an Alerting event follows the change',
    ),
    fault=FaultSpec(
        name='modified_threshold_not_checked_21',
        description="Changes a monitor's threshold without checking the value the variable has now.",
        expected_case='TC_N_51_CS',
        expected_check='N51: an Alerting event follows the change',
        station_switch='modified_threshold_not_checked',
    ),
)
async def run_n_51_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_51_cs(ctx)
    check_station_payloads(ctx, "run_n_51_cs_21")

@case21(
    id='TC_N_52_CS',
    title='Set Variable Monitoring - Removing a VariableMonitor',
    block='N',
    purpose='A monitor that raised an event can be cleared, and after that it raises nothing.',
    requirements='N07.FR.12',
    preconditions='the station implements device model monitoring',
    assertions=(
        'the monitor raises an Alerting event before it is cleared',
        'ClearMonitoring accepts the monitor',
        'the cleared monitor raises nothing afterwards',
    ),
    fault=FaultSpec(
        name='cleared_monitor_still_alerts_21',
        description='Keeps alerting for a monitor the CSMS cleared.',
        expected_case='TC_N_52_CS',
        expected_check='N52: the cleared monitor raises nothing afterwards',
        station_switch='cleared_monitor_still_alerts',
    ),
)
async def run_n_52_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_52_cs(ctx)
    check_station_payloads(ctx, "run_n_52_cs_21")

@case21(
    id='TC_N_16_CS',
    title='Set Monitoring Level - Success',
    block='N',
    purpose="A monitoring level below a monitor's severity hides that monitor's event.",
    requirements='N05.FR.01, N05.FR.03',
    preconditions='the station implements device model monitoring',
    assertions=(
        'the monitor is active on the EVSE availability with severity 8',
        'SetMonitoringLevelResponse.status is Accepted',
        'no NotifyEvent reports the EVSE availability while the level is below its severity',
    ),
    fault=FaultSpec(
        name='monitoring_level_ignored_21',
        description='Reports an event whose severity is above the monitoring level.',
        expected_case='TC_N_16_CS',
        expected_check='N16: no NotifyEvent reports the EVSE availability while the level is below its severity',
        station_switch='monitoring_level_ignored',
    ),
)
async def run_n_16_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_16_cs(ctx)
    check_station_payloads(ctx, "run_n_16_cs_21")

@case21(
    id='TC_N_17_CS',
    title='Set Monitoring Level - Out of range',
    block='N',
    purpose=(
        'A severity above 9 is refused with ValueTooHigh. The 2.1 schema gives severity a '
        'minimum of 0, so the negative half of the 2.0.1 case is not asserted here: it is not '
        'representable on the wire. The station\'s prior level is not readable, so the case '
        'ends by setting the default rather than restoring it.'
    ),
    requirements='N05.FR.02',
    preconditions='the station implements device model monitoring',
    # 2.1's severity has a minimum of 0, so the negative half of this case is not
    # representable on the wire and is not asserted here; see the body below.
    assertions=(
        'severity 10 is rejected as too high',
    ),
    fault=FaultSpec(
        name='monitoring_level_out_of_range_accepted_21',
        description='Accepts a monitoring level outside the range the message allows.',
        expected_case='TC_N_17_CS',
        expected_check='N17: severity 10 is rejected as too high',
        station_switch='monitoring_level_out_of_range_accepted',
    ),
)
async def run_n_17_cs_21(ctx: CaseContext) -> None:
    """Only the too-high half of N_17 runs here.

    2.1's SetMonitoringLevelRequest gives severity a minimum of 0, so a negative level
    cannot be put on the wire at all: there is nothing for the station to refuse, and the
    frame would be refused by the schema before the station saw it. The 2.0.1 case keeps
    both halves, where the schema has no minimum.
    """
    await common.booted(ctx)
    high = await ctx.send("SetMonitoringLevel", {"severity": 10})
    ctx.check_equal("N17: severity 10 is rejected as too high", high.get("status"), "Rejected")
    ctx.check(
        "N17: the refusal of severity 10 carries an out-of-range reason",
        (high.get("statusInfo") or {}).get("reasonCode") in (None, "ValueOutOfRange", "ValueTooHigh"),
        f"statusInfo={high.get('statusInfo')}",
    )
    check_station_payloads(ctx, "run_n_17_cs_21")
    # SetMonitoringLevel has no message that reads the level back, so the level this case
    # found cannot be restored. The default is the best available end state: it is what the
    # station boots with, and leaving the level where a case put it would hide events a
    # later case expects.
    await ctx.send("SetMonitoringLevel", {"severity": 0})

@case21(
    id='TC_N_18_CS',
    title='Clear Monitoring - Success',
    block='N',
    purpose='A monitor that exists is removed and the station no longer reports it.',
    requirements='N06.FR.01',
    preconditions='the station implements device model monitoring',
    assertions=(
        'ClearMonitoring answers Accepted for the monitor',
        'the station no longer reports the monitor',
    ),
    fault=FaultSpec(
        name='clear_monitoring_ignored_21',
        description='Answers ClearMonitoring with Accepted and keeps the monitor.',
        expected_case='TC_N_18_CS',
        expected_check='N18: the station no longer reports the monitor',
        station_switch='clear_monitoring_ignored',
    ),
)
async def run_n_18_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_18_cs(ctx)
    check_station_payloads(ctx, "run_n_18_cs_21")

@case21(
    id='TC_N_19_CS',
    title='Clear Monitoring - Not found',
    block='N',
    purpose='A monitor id the station does not hold is answered NotFound.',
    requirements='N06.FR.02',
    preconditions='the station implements device model monitoring',
    assertions=(
        'an unknown monitor id is answered NotFound',
    ),
    fault=FaultSpec(
        name='clear_unknown_monitor_accepted_21',
        description='Answers Accepted for a monitor id the station does not hold.',
        expected_case='TC_N_19_CS',
        expected_check='N19: an unknown monitor id is answered NotFound',
        station_switch='clear_unknown_monitor_accepted',
    ),
)
async def run_n_19_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_19_cs(ctx)
    check_station_payloads(ctx, "run_n_19_cs_21")

@case21(
    id='TC_N_44_CS',
    title='Clear Monitoring - Rejected',
    block='N',
    purpose="A hard-wired monitor is not the CSMS's to remove, and ClearMonitoring says so.",
    requirements='N06.FR.02',
    preconditions='the station implements device model monitoring',
    assertions=(
        'the station holds the hard-wired monitor',
        'ClearMonitoring is rejected for it',
        'the station still holds it',
    ),
    fault=FaultSpec(
        name='clear_monitoring_removes_hardwired_21',
        description='Removes a hard-wired monitor when the CSMS asks.',
        expected_case='TC_N_44_CS',
        expected_check='N44: ClearVariableMonitoring is rejected for it',
        station_switch='clear_monitoring_removes_hardwired',
    ),
)
async def run_n_44_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_44_cs(ctx)
    check_station_payloads(ctx, "run_n_44_cs_21")

@case21(
    id='TC_N_20_CS',
    title='Alert Event - Threshold value exceeded',
    block='N',
    purpose='A Power monitor with an upper threshold raises an Alerting event when the station starts delivering power above it.',
    requirements='N07.FR.01, N07.FR.02, N07.FR.07',
    preconditions='the station implements device model monitoring',
    assertions=(
        'the monitor is installed with its severity',
        'an Alerting event reports the value above the threshold',
        'the event names the monitor that raised it',
    ),
    fault=FaultSpec(
        name='threshold_event_not_raised_21',
        description='Never raises an Alerting event for a monitor whose threshold is exceeded.',
        expected_case='TC_N_20_CS',
        expected_check='N20: an Alerting event reports the value above the threshold',
        station_switch='threshold_event_not_raised',
    ),
)
async def run_n_20_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_20_cs(ctx)
    check_station_payloads(ctx, "run_n_20_cs_21")

@case21(
    id='TC_N_21_CS',
    title='Alert Event - Caused by hardwired trigger',
    block='N',
    purpose="The notification the station raises for its own availability carries the type the message set gives it, and a hard-wired monitor's alert carries the hard-wired monitor type.",
    requirements='N07.FR.05',
    preconditions='the station implements device model monitoring',
    assertions=(
        'the NotifyEventRequest matches the schema',
        "the station's own availability notification is a HardWiredNotification",
        'an alert from a hard-wired monitor is a HardWiredMonitor',
    ),
    fault=FaultSpec(
        name='event_notification_type_missing_21',
        description='Sends a NotifyEventRequest without the eventNotificationType the message requires.',
        expected_case='TC_N_21_CS',
        expected_check='N21: the NotifyEventRequest matches the schema',
        station_switch='event_notification_type_missing',
    ),
)
async def run_n_21_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_21_cs(ctx)
    check_station_payloads(ctx, "run_n_21_cs_21")

@case21(
    id='TC_N_45_CS',
    title='Alert Event - Delta value exceeded',
    block='N',
    purpose='A delta monitor reports the change with trigger Delta, naming the monitor that saw it.',
    requirements='N07.FR.06, N07.FR.07, N07.FR.18, N07.FR.19',
    preconditions='the station implements device model monitoring',
    assertions=(
        'the delta monitor is accepted',
        'a NotifyEvent with trigger Delta reports the change',
        'the event names the monitor that raised it',
    ),
    fault=FaultSpec(
        name='delta_event_not_raised_21',
        description='Never reports a change a delta monitor should have caught.',
        expected_case='TC_N_45_CS',
        expected_check='N45: a NotifyEvent with trigger Delta reports the change',
        station_switch='delta_event_not_raised',
    ),
)
async def run_n_45_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_45_cs(ctx)
    check_station_payloads(ctx, "run_n_45_cs_21")

@case21(
    id='TC_N_48_CS',
    title='Alert Event - Variable monitoring on write only',
    block='N',
    purpose='A monitor on a write-only variable reports that it changed without reporting the value.',
    requirements='N07.FR.10',
    preconditions='the station can monitor SecurityCtrlr.BasicAuthPassword',
    assertions=(
        'SetVariables on the write-only variable is accepted',
        'a NotifyEvent reports the change with an empty actualValue',
    ),
    fault=FaultSpec(
        name='write_only_value_reported_21',
        description='Puts the value of a write-only variable in the event.',
        expected_case='TC_N_48_CS',
        expected_check='N48: a NotifyEvent reports the change with an empty actualValue',
        station_switch='write_only_value_reported',
    ),
    configure=_TWINS['TC_N_48_CS'].configure,
)
async def run_n_48_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_48_cs(ctx)
    check_station_payloads(ctx, "run_n_48_cs_21")

@case21(
    id='TC_N_53_CS',
    title='Alert Event - Persistent over reboot',
    block='N',
    purpose='A monitor the CSMS installed is still there after the station reboots.',
    requirements='N07.FR.13',
    preconditions='the station implements device model monitoring',
    assertions=(
        'the monitor is installed',
        'the station reports the monitor after the reboot',
    ),
    fault=FaultSpec(
        name='monitors_lost_on_reboot_21',
        description='Keeps the monitors in volatile memory and loses them on a reboot.',
        expected_case='TC_N_53_CS',
        expected_check='N53: the station reports the monitor after the reboot',
        station_switch='monitors_lost_on_reboot',
    ),
)
async def run_n_53_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_53_cs(ctx)
    check_station_payloads(ctx, "run_n_53_cs_21")

@case21(
    id='TC_N_22_CS',
    title='Offline Notification - OfflineMonitoringEventQueuingSeverity set equal or lower',
    block='N',
    purpose='An availability event raised while the station is offline, with a severity the queueing setting keeps, reaches the CSMS after the reconnect.',
    requirements='N07.FR.04',
    preconditions="MonitoringCtrlr.OfflineQueuingSeverity is at or above the monitor's severity",
    assertions=(
        'the station is offline',
        'an EVSE availability event arrives after the reconnect',
    ),
    fault=FaultSpec(
        name='offline_event_lost_21',
        description='Loses the availability event it saw while offline and never reports it.',
        expected_case='TC_N_22_CS',
        expected_check='N22: an EVSE availability event arrives after the reconnect',
        station_switch='offline_event_lost',
    ),
    configure=_TWINS['TC_N_22_CS'].configure,
)
async def run_n_22_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_22_cs(ctx)
    check_station_payloads(ctx, "run_n_22_cs_21")

@case21(
    id='TC_N_23_CS',
    title='Offline Notification - OfflineMonitoringEventQueuingSeverity set higher than severityLevel of the monitor',
    block='N',
    purpose='An event above the offline queuing severity is not queued and does not arrive after the reconnect.',
    requirements='N07.FR.04',
    preconditions='MonitoringCtrlr.OfflineQueuingSeverity is below the severity of the monitor',
    assertions=(
        'the station is offline',
        'the station does not queue the availability event while offline',
        'the station reports the new state in a StatusNotification after the reconnect',
    ),
    fault=FaultSpec(
        name='offline_event_queued_above_severity_21',
        description='Queues an event whose severity is above the offline queuing severity.',
        expected_case='TC_N_23_CS',
        expected_check='N23: the station does not queue the availability event while offline',
        station_switch='offline_event_queued_above_severity',
    ),
)
async def run_n_23_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_23_cs(ctx)
    check_station_payloads(ctx, "run_n_23_cs_21")

@case21(
    id='TC_I_01_CS',
    title='Show EV Driver running total cost during charging - costUpdatedRequest',
    block='I',
    purpose='The station shows the personal message that comes with the authorization answer, the updated one that comes with a transaction event answer, and the running total a CostUpdatedRequest carries.',
    requirements='I02.FR.02',
    preconditions='the station supports Tariff Information',
    assertions=(
        'the AuthorizeRequest carries the configured idToken',
        'the TransactionEventRequest carries triggerReason Authorized and eventType Started',
        'the station shows the personal message from the AuthorizeResponse',
        'the station shows the updated personal message from the TransactionEventResponse',
        'the station shows the running total from the CostUpdatedRequest',
        'CostUpdatedResponse carries the total cost the station was sent',
    ),
    fault=FaultSpec(
        name='personal_message_not_displayed_21',
        description='Accepts the personal message in the AuthorizeResponse and shows the driver nothing.',
        expected_case='TC_I_01_CS',
        expected_check='I01: the station shows the personal message from the AuthorizeResponse',
        station_switch='personal_message_not_displayed',
    ),
)
async def run_i_01_cs_21(ctx: CaseContext) -> None:
    await i_tariff.run_i_01_cs(ctx)
    check_station_payloads(ctx, "run_i_01_cs_21")

@case21(
    id='TC_I_02_CS',
    title='Show EV Driver Final Total Cost After Charging',
    block='I',
    purpose='When the transaction ends, the station shows the final total cost the CSMS answers the last transaction event with.',
    requirements='I03.FR.01, I03.FR.03',
    preconditions='the station supports Tariff Information',
    assertions=(
        'the transaction ends with a TransactionEventRequest eventType Ended',
        'the station shows the final total cost from the TransactionEventResponse',
        'the station shows the same final total cost after the cable is removed',
    ),
    fault=FaultSpec(
        name='final_cost_not_displayed_21',
        description='Ends the transaction and shows no final total cost to the driver.',
        expected_case='TC_I_02_CS',
        expected_check='I02: the station shows the final total cost from the TransactionEventResponse',
        station_switch='final_cost_not_displayed',
    ),
)
async def run_i_02_cs_21(ctx: CaseContext) -> None:
    await i_tariff.run_i_02_cs(ctx)
    check_station_payloads(ctx, "run_i_02_cs_21")

@case21(
    id='TC_K_24_CS',
    title='Clear Charging Profile - With stackLevel/purpose combination for multiple profiles',
    block='K',
    purpose='A clear request that names only a purpose and a stack level removes every profile that matches them, on every EVSE, and the report that follows shows nothing left.',
    requirements='K10.FR.04',
    preconditions='the station has two EVSEs, each with a profile of the same purpose and stack level',
    assertions=(
        'both profiles are accepted',
        'ClearChargingProfile is Accepted',
        'GetChargingProfiles reports NoProfiles',
    ),
    fault=FaultSpec(
        name='clear_criteria_partial_21',
        description='Clears only the first profile that matches the criteria.',
        expected_case='TC_K_24_CS',
        expected_check='K24: GetChargingProfiles reports NoProfiles',
        station_switch='clear_criteria_partial',
    ),
    configure=_TWINS['TC_K_24_CS'].configure,
)
async def run_k_24_cs_21(ctx: CaseContext) -> None:
    await k_edition4.run_k_24_cs(ctx)
    check_station_payloads(ctx, "run_k_24_cs_21")

@case21(
    id='TC_N_63_CS',
    title='Clear Customer Information - Clear and report - customerCertificate',
    block='N',
    purpose='A request that names a contract certificate reports it, clears it, and the next report carries nothing.',
    requirements='N10.FR.09',
    preconditions='the station holds a contract certificate from a plug and charge session',
    assertions=(
        'the first report carries the certificate data',
        'the second report carries no data',
    ),
    fault=FaultSpec(
        name='customer_certificate_not_cleared_21',
        description='Reports the customer certificate but leaves it in the station.',
        expected_case='TC_N_63_CS',
        expected_check='N63: the second report carries no data',
        station_switch='customer_certificate_not_cleared',
    ),
    # The 2.0.1 list no longer registers this case (customerCertificate is 2.1 only), so its
    # configuration lives here rather than in the twin it used to borrow.
    configure=lambda config: replace(
        config,
        variables={
            ('ISO15118Ctrlr', 'PnCEnabled'): 'true',
            ('ISO15118Ctrlr', 'CentralContractValidationAllowed'): 'false',
            ('ISO15118Ctrlr', 'V2GCertificateInstallationEnabled'): 'true',
            ('ISO15118Ctrlr', 'ContractCertificateInstallationEnabled'): 'true',
            ('AuthCtrlr', 'AuthEnabled'): 'true',
            ('AuthCtrlr', 'DisableRemoteAuthorization'): 'false',
        },
    ),
)
async def run_n_63_cs_21(ctx: CaseContext) -> None:
    await n_diagnostics.run_n_63_cs(ctx)
    check_station_payloads(ctx, "run_n_63_cs_21")

@case21(
    id='TC_H_03_CS',
    title='Reserve a specific EVSE - Occupied - EVSE Reserved',
    block='H',
    purpose='An EVSE that is already reserved is answered Occupied.',
    requirements='H01.FR.11',
    preconditions='the station implements ReservationCtrlr with ReservationAvailable true',
    assertions=(
        'the first reservation is accepted',
        'the second reservation of the same EVSE is answered Occupied',
    ),
    fault=FaultSpec(
        name='reserved_evse_reserved_again_21',
        description='Accepts a second reservation of an EVSE that is already reserved.',
        expected_case='TC_H_03_CS',
        expected_check='H03: the second reservation of the same EVSE is answered Occupied',
        station_switch='reserved_evse_reserved_again',
    ),
    configure=_TWINS['TC_H_03_CS'].configure,
)
async def run_h_03_cs_21(ctx: CaseContext) -> None:
    await h_reservation.run_h_03_cs(ctx)
    check_station_payloads(ctx, "run_h_03_cs_21")

@case21(
    id='TC_H_04_CS',
    title='Reserve a specific EVSE - Occupied - EVSE Occupied',
    block='H',
    purpose='An EVSE with a transaction on it is answered Occupied.',
    requirements='H01.FR.13',
    preconditions='the station implements ReservationCtrlr with ReservationAvailable true',
    assertions=(
        'the transaction is running',
        'the reservation of the occupied EVSE is answered Occupied',
    ),
    fault=FaultSpec(
        name='occupied_evse_reserved_21',
        description='Accepts a reservation of an EVSE that is charging.',
        expected_case='TC_H_04_CS',
        expected_check='H04: the reservation of the occupied EVSE is answered Occupied',
        station_switch='occupied_evse_reserved',
    ),
    configure=_TWINS['TC_H_04_CS'].configure,
)
async def run_h_04_cs_21(ctx: CaseContext) -> None:
    await h_reservation.run_h_04_cs(ctx)
    check_station_payloads(ctx, "run_h_04_cs_21")

@case21(
    id='TC_H_06_CS',
    title='Reserve a specific EVSE - Unavailable',
    block='H',
    purpose='An EVSE that was set Inoperative is answered Unavailable.',
    requirements='H01.FR.14',
    preconditions='the station implements ReservationCtrlr with ReservationAvailable true',
    assertions=(
        'ChangeAvailabilityResponse.status is Accepted',
        'every connector of the EVSE reports Unavailable',
        'the reservation of the unavailable EVSE is answered Unavailable',
    ),
    fault=FaultSpec(
        name='unavailable_evse_reserved_21',
        description='Accepts a reservation of an EVSE that is inoperative.',
        expected_case='TC_H_06_CS',
        expected_check='H06: the reservation of the unavailable EVSE is answered Unavailable',
        station_switch='unavailable_evse_reserved',
    ),
    configure=_TWINS['TC_H_06_CS'].configure,
)
async def run_h_06_cs_21(ctx: CaseContext) -> None:
    await h_reservation.run_h_06_cs(ctx)
    check_station_payloads(ctx, "run_h_06_cs_21")

@case21(
    id='TC_H_19_CS',
    title='Reserve a specific EVSE - Use a reserved EVSE with GroupId',
    block='H',
    purpose='An idToken that belongs to the group the EVSE was reserved for may use the reservation.',
    requirements='H01.FR.15, H03.FR.04, H03.FR.08',
    preconditions='the station implements ReservationCtrlr with ReservationAvailable true',
    assertions=(
        'the reservation carries the group idToken',
        'the connector reports Available once a token of the reserved group authorized',
        'the transaction reaches chargingState Charging',
    ),
    fault=FaultSpec(
        name='reservation_group_token_ignored_21',
        description='Refuses a token that belongs to the group the EVSE was reserved for.',
        expected_case='TC_H_19_CS',
        expected_check='H19: the transaction reaches chargingState Charging',
        station_switch='reservation_group_token_ignored',
    ),
    configure=_TWINS['TC_H_19_CS'].configure,
)
async def run_h_19_cs_21(ctx: CaseContext) -> None:
    await h_reservation.run_h_19_cs(ctx)
    check_station_payloads(ctx, "run_h_19_cs_21")

@case21(
    id='TC_H_23_CS',
    title='Reserve a specific EVSE - Replace reservation',
    block='H',
    purpose='A ReserveNow that carries the id of a reservation that is already there replaces it, and the new idToken may use the EVSE.',
    requirements='H01.FR.02',
    preconditions='the station implements ReservationCtrlr with ReservationAvailable true',
    assertions=(
        'the replacement is accepted',
        'the EVSE is still reported Reserved',
        'the transaction reaches chargingState Charging for the new idToken',
    ),
    fault=FaultSpec(
        name='reservation_replace_ignored_21',
        description='Answers Occupied when the CSMS replaces an existing reservation with the same id.',
        expected_case='TC_H_23_CS',
        expected_check='H23: the replacement is accepted',
        station_switch='reservation_replace_ignored',
    ),
    configure=_TWINS['TC_H_23_CS'].configure,
)
async def run_h_23_cs_21(ctx: CaseContext) -> None:
    await h_reservation.run_h_23_cs(ctx)
    check_station_payloads(ctx, "run_h_23_cs_21")

@case21(
    id='TC_F_27_CS',
    title='Trigger message - NotImplemented',
    block='F',
    purpose='A message the station does not implement is answered NotImplemented.',
    requirements='F04.FR.01',
    assertions=(
        'TriggerMessageResponse status is NotImplemented',
    ),
    fault=FaultSpec(
        name='trigger_not_implemented_accepted_21',
        description='Accepts a trigger for a message it cannot send.',
        expected_case='TC_F_27_CS',
        expected_check='TriggerMessageResponse status is NotImplemented',
        station_switch='trigger_not_implemented_accepted',
    ),
)
async def tc_f_27_cs_21(ctx: CaseContext) -> None:
    await f_remote_control.tc_f_27_cs(ctx)
    check_station_payloads(ctx, "tc_f_27_cs_21")

@case21(
    id='TC_N_56_CS',
    title='Alert Event - Delta value NOT numeric exceeded',
    block='N',
    purpose='A delta monitor on a non-numeric variable reports any change of it.',
    requirements='N07.FR.06, N07.FR.07, N07.FR.18, N07.FR.19',
    preconditions='the station implements device model monitoring',
    assertions=(
        'the monitor on the non-numeric variable is accepted',
        'a NotifyEvent reports the change of a non-numeric variable',
    ),
    fault=FaultSpec(
        name='non_numeric_delta_ignored_21',
        description='Ignores a change of a non-numeric variable that a delta monitor watches.',
        expected_case='TC_N_56_CS',
        expected_check='N56: a NotifyEvent reports the change of a non-numeric variable',
        station_switch='non_numeric_delta_ignored',
    ),
)
async def run_n_56_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_56_cs(ctx)
    check_station_payloads(ctx, "run_n_56_cs_21")

@case21(
    id='TC_I_07_CS',
    title='Show EV Driver running total cost during charging - transactionEventResponse',
    block='I',
    purpose='The station shows the running total that comes with a transaction event answer, and the updated personal message that comes with it.',
    requirements='I02.FR.02',
    preconditions='the station supports Tariff Information',
    assertions=(
        'the station shows the updated personal message from the TransactionEventResponse',
        'the station shows the running total from the TransactionEventResponse',
    ),
    fault=FaultSpec(
        name='transaction_cost_not_displayed_21',
        description='Accepts the total cost in a TransactionEventResponse and shows the driver nothing.',
        expected_case='TC_I_07_CS',
        expected_check='I07: the station shows the running total from the TransactionEventResponse',
        station_switch='transaction_cost_not_displayed',
    ),
)
async def run_i_07_cs_21(ctx: CaseContext) -> None:
    await i_tariff.run_i_07_cs(ctx)
    check_station_payloads(ctx, "run_i_07_cs_21")

@case21(
    id='TC_N_29_CS',
    title='Get Customer Information - Not Accepted',
    block='N',
    purpose='A station that cannot process customer information requests says so instead of answering Accepted.',
    requirements='N09.FR.03',
    preconditions='the station is in a state where it cannot process customer information requests',
    assertions=('CustomerInformationResponse status is Rejected',),
    fault=FaultSpec(
        name='customer_information_invalid_ignored_21',
        description='Answers Accepted although it cannot process the request.',
        expected_case='TC_N_29_CS',
        expected_check='CustomerInformationResponse status is Rejected',
        station_switch='customer_information_processed_anyway',
    ),
    configure=_TWINS['TC_N_29_CS'].configure,
)
async def run_n_29_cs_21(ctx: CaseContext) -> None:
    await n_diagnostics.tc_n_29_cs(ctx)
    check_station_payloads(ctx, "run_n_29_cs_21")

@case21(
    id='TC_N_33_CS',
    title='Clear Customer Information - Invalid',
    block='N',
    purpose='A station that cannot process customer information requests answers a clear request Invalid.',
    requirements='N10.FR.01, N10.FR.05',
    preconditions='the station is in a state where it cannot process customer information requests',
    assertions=('CustomerInformationResponse status is Rejected',),
    fault=FaultSpec(
        name='clear_customer_information_invalid_ignored_21',
        description='Answers Accepted to a clear request it cannot process.',
        expected_case='TC_N_33_CS',
        expected_check='CustomerInformationResponse status is Rejected',
        station_switch='customer_information_processed_anyway',
    ),
    configure=_TWINS['TC_N_33_CS'].configure,
)
async def run_n_33_cs_21(ctx: CaseContext) -> None:
    await n_diagnostics.tc_n_33_cs(ctx)
    check_station_payloads(ctx, "run_n_33_cs_21")

@case21(
    id='TC_N_34_CS',
    title='Retrieve Log Information - Rejected',
    block='N',
    purpose='With no log to upload the station rejects the request rather than accepting one it cannot serve.',
    requirements='N01.FR.05',
    preconditions='no log information is available',
    assertions=('GetLogResponse status is Rejected',),
    fault=FaultSpec(
        name='log_request_accepted_without_data_21',
        description='Accepts a log request although it has no log to upload.',
        expected_case='TC_N_34_CS',
        expected_check='GetLogResponse status is Rejected',
        station_switch='log_request_accepted_without_data',
    ),
    configure=_TWINS['TC_N_34_CS'].configure,
)
async def run_n_34_cs_21(ctx: CaseContext) -> None:
    await n_diagnostics.tc_n_34_cs(ctx)
    check_station_payloads(ctx, "run_n_34_cs_21")

@case21(
    id='TC_N_04_CS',
    title='Get Monitoring Report - for unknown component criteria',
    block='N',
    purpose='A report request whose monitoring criteria name something the station does not know is answered NotSupported.',
    requirements='N02.FR.02',
    assertions=('GetMonitoringReportResponse status is NotSupported',),
    fault=FaultSpec(
        name='monitoring_report_unknown_criteria_accepted_21',
        description='Answers a report request that names an unknown criterion.',
        expected_case='TC_N_04_CS',
        expected_check='N04: GetMonitoringReportResponse status is NotSupported',
        station_switch='monitoring_report_unknown_criteria_accepted',
    ),
    configure=lambda config: replace(
        config, monitoring_criteria_supported=('ThresholdMonitoring', 'DeltaMonitoring')
    ),
)
async def run_n_04_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_04_cs(ctx)
    check_station_payloads(ctx, "run_n_04_cs_21")

@case21(
    id='TC_N_07_CS',
    title='Set Monitoring Base - for unknown base type',
    block='N',
    purpose='A base type the station does not know is answered NotSupported, with a reason code the CSMS can act on.',
    requirements='N03.FR.02',
    assertions=(
        'SetMonitoringBaseResponse status is NotSupported',
        'the reason code names the invalid value',
    ),
    fault=FaultSpec(
        name='monitoring_base_unknown_accepted_21',
        description='Accepts a monitoring base type that does not exist.',
        expected_case='TC_N_07_CS',
        expected_check='N07: SetMonitoringBaseResponse status is NotSupported',
        station_switch='monitoring_base_unknown_accepted',
    ),
    configure=lambda config: replace(config, monitoring_bases_supported=('All', 'HardWiredOnly')),
)
async def run_n_07_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_07_cs(ctx)
    check_station_payloads(ctx, "run_n_07_cs_21")

@case21(
    id='TC_O_18_CS',
    title='Set Display Message - NotSupportedState',
    block='O',
    purpose='A message whose state the station cannot show is refused by name, so the CSMS knows to try another state.',
    requirements='O01.FR.02, O02.FR.04',
    preconditions='the CSMS names a state the station does not support',
    assertions=('SetDisplayMessageResponse status is NotSupportedState',),
    fault=FaultSpec(
        name='display_unsupported_state_accepted_21',
        description='Accepts a message whose state the station cannot show.',
        expected_case='TC_O_18_CS',
        expected_check='O18: SetDisplayMessageResponse status is NotSupportedState',
        station_switch='display_unsupported_state_accepted',
    ),
    # The schema names four states; the station advertises three.
    configure=lambda config: replace(
        config, display_message_states_supported=('Charging', 'Faulted', 'Idle')
    ),
)
async def run_o_18_cs_21(ctx: CaseContext) -> None:
    await o_display.tc_o_18_cs(ctx)
    check_station_payloads(ctx, "run_o_18_cs_21")

@case21(
    id='TC_P_04_CS',
    title='Able to receive customData - ChargingProfile',
    block='P',
    purpose='A charging profile that carries vendor data the station does not use is still accepted and kept.',
    requirements='N/a',
    preconditions='the station supports smart charging',
    assertions=(
        'the profile with custom data is accepted',
        'the station reports the profile it was given',
    ),
    fault=FaultSpec(
        name='custom_data_in_profile_rejected_21',
        description='Rejects a profile only because it carries vendor data.',
        expected_case='TC_P_04_CS',
        expected_check='P04: the profile with custom data is accepted',
        station_switch='custom_data_in_profile_rejected',
    ),
)
async def run_p_04_cs_21(ctx: CaseContext) -> None:
    await p_custom_data.tc_p_04_cs(ctx)
    check_station_payloads(ctx, "run_p_04_cs_21")

@case21(
    id='TC_K_15_CS',
    title='Set Charging Profile - Not Supported',
    block='K',
    purpose='A station that does not support smart charging answers the call with a NotSupported error rather than a status.',
    requirements='N/a',
    preconditions='SmartChargingCtrlr.Enabled is false',
    assertions=('the call is answered with a CALLERROR NotSupported',),
    fault=FaultSpec(
        name='smart_charging_disabled_answers_response_21',
        description='Answers a response status instead of the NotSupported error.',
        expected_case='TC_K_15_CS',
        expected_check='K15: the call is answered with a CALLERROR NotSupported',
        station_switch='smart_charging_disabled_answers_response',
    ),
    configure=_TWINS['TC_K_15_CS'].configure,
)
async def run_k_15_cs_21(ctx: CaseContext) -> None:
    await k_charging_profiles.tc_k_15_cs(ctx)
    check_station_payloads(ctx, "run_k_15_cs_21")

@case21(
    id='TC_C_14_CS',
    title='Authorization through authorization cache - GroupID equal to MasterPassGroupId',
    block='C',
    purpose='A token whose group is the master pass group stops the running transaction, and the event says why.',
    requirements='C12.FR.09, C16.FR.03',
    preconditions='the master pass group id is configured and the token is in the authorization cache',
    assertions=(
        'the running transaction is stopped',
        'the stop names the master pass token',
        'the transaction ends with stoppedReason MasterPass',
    ),
    fault=FaultSpec(
        name='master_pass_group_stop_ignored_21',
        description='Ignores a token whose group is the master pass group while a transaction runs.',
        expected_case='TC_C_14_CS',
        expected_check='C14: the running transaction is stopped',
        station_switch='master_pass_no_stop',
    ),
    configure=_TWINS['TC_C_14_CS'].configure,
    notes=(
        'The document asks for triggerReason StopAuthorized on the stopping event; the station reports '
        'MasterPass, which the message schema defines for this event, so the case accepts either and asserts '
        'the token and stopped reason the document names.'
    ),
)
async def run_c_14_cs_21(ctx: CaseContext) -> None:
    await c_authorization.tc_c_14_cs(ctx)
    check_station_payloads(ctx, "run_c_14_cs_21")

@case21(
    id='TC_G_20_CS',
    title='Connector status Notification - Lock Failure',
    block='G',
    purpose='A failed connector plug retention lock is reported as a problem on that variable, and the station does not start a charge through it.',
    requirements='G05.FR.01, G05.FR.02',
    preconditions='the connector lock fails before the driver is authorized',
    assertions=(
        'the station reports the lock problem as an event',
        'the event names the lock component and variable with the value true',
        'no charge starts through that connector',
    ),
    fault=FaultSpec(
        name='lock_failure_charges_anyway_21',
        description='Starts a charge although the connector lock has failed.',
        expected_case='TC_G_20_CS',
        expected_check='G20: no charge starts through that connector',
        station_switch='lock_failure_charges_anyway',
    ),
)
async def run_g_20_cs_21(ctx: CaseContext) -> None:
    await g_availability.tc_g_20_cs(ctx)
    check_station_payloads(ctx, "run_g_20_cs_21")

@case21(
    id='TC_N_61_CS',
    title='Alert Event - Variable monitoring on numeric',
    block='N',
    purpose='A threshold monitor on a numeric variable stays quiet inside the threshold and alerts once the value passes it.',
    requirements='N07.FR.10',
    preconditions='the station implements device model monitoring',
    assertions=(
        'the monitor is installed',
        'a value inside the threshold raises no event',
        'a value past the threshold raises an Alerting event carrying it',
    ),
    fault=FaultSpec(
        name='variable_monitor_not_checked_on_set_21',
        description='Changes a monitored variable without checking the monitor it exceeds.',
        expected_case='TC_N_61_CS',
        expected_check='N61: a value past the threshold raises an Alerting event carrying it',
        station_switch='variable_monitor_not_checked_on_set',
    ),
)
async def run_n_61_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_61_cs(ctx)
    check_station_payloads(ctx, "run_n_61_cs_21")

@case21(
    id='TC_O_39_CS',
    title='Set Display Message - State Faulted',
    block='O',
    purpose='A message that belongs to the faulted state shows while the station is faulted and stops showing once it is available again.',
    requirements='N/a',
    preconditions='the station can be put into the faulted state',
    assertions=(
        'the message is accepted',
        'the message shows while the station is faulted',
        'the message stops showing once the station is available again',
    ),
    fault=FaultSpec(
        name='faulted_message_always_visible_21',
        description='Keeps a faulted-state message on the display after the station is available again.',
        expected_case='TC_O_39_CS',
        expected_check='O39: the message stops showing once the station is available again',
        station_switch='faulted_message_always_visible',
    ),
)
async def run_o_39_cs_21(ctx: CaseContext) -> None:
    await o_display.tc_o_39_cs(ctx)
    check_station_payloads(ctx, "run_o_39_cs_21")

@case21(
    id='TC_N_38_CS',
    title='Set Variable Monitoring - Not supported MonitorType',
    block='N',
    purpose='A threshold monitor on a variable the station cannot compare numbers with is refused with UnsupportedMonitorType.',
    requirements='N04.FR.02',
    preconditions='the station implements device model monitoring',
    assertions=(
        'the monitor is not installed',
        'the answer names the monitor type and the variable that was refused',
    ),
    fault=FaultSpec(
        name='threshold_on_non_numeric_accepted_21',
        description='Installs a threshold monitor on a value that is not a number.',
        expected_case='TC_N_38_CS',
        expected_check='N38: the monitor is not installed',
        station_switch='threshold_on_non_numeric_accepted',
    ),
)
async def run_n_38_cs_21(ctx: CaseContext) -> None:
    await n_monitoring.run_n_38_cs(ctx)
    check_station_payloads(ctx, "run_n_38_cs_21")
