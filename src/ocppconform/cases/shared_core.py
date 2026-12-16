"""Core cases that both documents carry, registered for 2.0.1 as well as 2.1.

These twenty-one cases are conditional rows of the Part 5 Core profile, and the
2.0.1 Edition 4 document and the 2.1 document ask for the same behaviour in each.
The bodies were written for the 2.1 list first, so they live in ``cases21`` and
this module registers them in the 2.0.1 list with their own fault names: a fault
name is per case, and a 2.0.1 case cannot borrow a 2.1 one. Both names point at
the same station switch, so the two cases are the same defect seen twice.
"""

from __future__ import annotations

from ..case import CaseContext, case
from ..faults import FaultSpec
from ..cases21 import b_provisioning as _b21, c_authorization as _c21

DOC = "OCPP 2.0.1 Part 6, Edition 4 (2025-12-03)"


@case(
    id="TC_B_14_CS",
    block="B",
    title='Get Base Report - SummaryInventory',
    part6=f"{DOC}, TC_B_14_CS",
    purpose='A station that implements the optional SummaryInventory report answers that request with the report.',
    requirements='B07.FR.01, B07.FR.03, B07.FR.04, B07.FR.09, B07.FR.10, B07.FR.12',
    preconditions='the station implements SummaryInventory',
    assertions=('GetBaseReportResponse status is Accepted', 'a NotifyReportRequest follows with the report data'),
    fault=FaultSpec(
        name="summary_inventory_reported_empty_201",
        description='Accepts a SummaryInventory request but sends an empty report.',
        expected_case="TC_B_14_CS",
        expected_check='the SummaryInventory report carries report data',
        station_switch="summary_inventory_reported_empty",
    ),
    configure=_b21.tc_b_14_cs.configure,
    notes='TC_B_15_CS is the same request against a station without the optional report, which is why the support is configuration and not a constant.',
)
async def tc_b_14_cs_201(ctx: CaseContext) -> None:
    await _b21.tc_b_14_cs.run(ctx)

@case(
    id="TC_B_16_CS",
    block="B",
    title='Get Custom Report - with component criteria',
    part6=f"{DOC}, TC_B_16_CS",
    purpose='A custom report filtered by the Enabled criterion reports exactly the components that are enabled.',
    requirements='B08.FR.01, B08.FR.03, B08.FR.04, B08.FR.07, B08.FR.09, B08.FR.10, B08.FR.12, B08.FR.13, B08.FR.14',
    preconditions='',
    assertions=('GetReportResponse.status is Accepted', 'only components whose Enabled variable is true are reported', 'every enabled component is reported'),
    fault=FaultSpec(
        name="custom_report_ignores_criteria_201",
        description='Answers a custom report request with the whole device model.',
        expected_case="TC_B_16_CS",
        expected_check='only components whose Enabled variable is true are reported',
        station_switch="custom_report_ignores_criteria",
    ),
)
async def tc_b_16_cs_201(ctx: CaseContext) -> None:
    await _b21.tc_b_16_cs.run(ctx)

@case(
    id="TC_B_17_CS",
    block="B",
    title='Get Custom Report - with component/variable',
    part6=f"{DOC}, TC_B_17_CS",
    purpose='A custom report for AvailabilityState of EVSE 1 reports that variable for that EVSE.',
    requirements='B08.FR.01, B08.FR.03, B08.FR.04, B08.FR.11, B08.FR.12, B08.FR.14',
    preconditions='',
    assertions=('GetReportResponse.status is Accepted', 'the report carries AvailabilityState of EVSE 1'),
    fault=FaultSpec(
        name="custom_report_ignores_request_201",
        description='Answers a custom report request with the whole device model.',
        expected_case="TC_B_17_CS",
        expected_check='the report carries only what was asked for',
        station_switch="custom_report_ignores_request",
    ),
)
async def tc_b_17_cs_201(ctx: CaseContext) -> None:
    await _b21.tc_b_17_cs.run(ctx)

@case(
    id="TC_B_18_CS",
    block="B",
    title='Get Custom Report - with component criteria and component/variable',
    part6=f"{DOC}, TC_B_18_CS",
    purpose='A request that names both a component criterion and a component and variable honours both.',
    requirements='B08.FR.01, B08.FR.03, B08.FR.04, B08.FR.05, B08.FR.11, B08.FR.12, B08.FR.14, B08.FR.15',
    preconditions='',
    assertions=('the selection of an available component returns a value', 'the selection of a component with a problem returns nothing', 'no report entry is outside the selection'),
    fault=FaultSpec(
        name="custom_report_ignores_criteria_with_variable_201",
        description='Ignores the component criteria when a component and variable are also named.',
        expected_case="TC_B_18_CS",
        expected_check='the selection of a component with a problem returns nothing',
        station_switch="custom_report_ignores_criteria_with_variable",
    ),
)
async def tc_b_18_cs_201(ctx: CaseContext) -> None:
    await _b21.tc_b_18_cs.run(ctx)

@case(
    id="TC_B_24_CS",
    block="B",
    title='Reset Charging Station - Reserved persists reset',
    part6=f"{DOC}, TC_B_24_CS",
    purpose='A reserved connector still reports Reserved after the station reboots.',
    requirements='B11.FR.01, B11.FR.03, B11.FR.04, B11.FR.05, B01.FR.03',
    preconditions='a connector is reserved',
    assertions=('the reservation is accepted and the connector reports Reserved', 'ResetResponse.status is Accepted', 'the station boots with reason RemoteReset', 'the connector still reports Reserved after the reboot'),
    fault=FaultSpec(
        name="reservation_not_persisted_across_reset_201",
        description='Forgets a reservation across a reboot and reports the connector Available.',
        expected_case="TC_B_24_CS",
        expected_check='the connector still reports Reserved after the reboot',
        station_switch="reservation_not_persisted_across_reset",
    ),
    configure=_b21.tc_b_24_cs.configure,
)
async def tc_b_24_cs_201(ctx: CaseContext) -> None:
    await _b21.tc_b_24_cs.run(ctx)

@case(
    id="TC_B_54_CS",
    block="B",
    title='Get Custom Report - with component/variable, but no instance',
    part6=f"{DOC}, TC_B_54_CS",
    purpose='Without an instance, the report carries every instance of the variable.',
    requirements='B08.FR.01, B08.FR.03, B08.FR.04, B08.FR.11, B08.FR.12, B08.FR.14',
    preconditions='',
    assertions=('GetReportResponse.status is Accepted', 'every instance of the variable is reported'),
    fault=FaultSpec(
        name="custom_report_instance_ignored_201",
        description='Reports one instance of the variable when no instance was asked for.',
        expected_case="TC_B_54_CS",
        expected_check='every instance of the variable is reported',
        station_switch="custom_report_instance_ignored",
    ),
)
async def tc_b_54_cs_201(ctx: CaseContext) -> None:
    await _b21.tc_b_54_cs.run(ctx)

@case(
    id="TC_B_55_CS",
    block="B",
    title='Get Custom Report - with component/variable/instance',
    part6=f"{DOC}, TC_B_55_CS",
    purpose='With an instance given, the report carries that instance only.',
    requirements='B08.FR.01, B08.FR.03, B08.FR.04, B08.FR.11, B08.FR.12, B08.FR.14',
    preconditions='',
    assertions=('GetReportResponse.status is Accepted', 'only the instance that was asked for is reported'),
    fault=FaultSpec(
        name="custom_report_instance_returns_all_201",
        description='Reports every instance of the variable when one instance was asked for.',
        expected_case="TC_B_55_CS",
        expected_check='only the instance that was asked for is reported',
        station_switch="custom_report_instance_returns_all",
    ),
)
async def tc_b_55_cs_201(ctx: CaseContext) -> None:
    await _b21.tc_b_55_cs.run(ctx)

@case(
    id="TC_B_56_CS",
    block="B",
    title='Get Custom Report - with component/variable, but no evseId',
    part6=f"{DOC}, TC_B_56_CS",
    purpose='Without an EVSE id, the report carries the variable for every EVSE.',
    requirements='B08.FR.01, B08.FR.03, B08.FR.04, B08.FR.11, B08.FR.12, B08.FR.14',
    preconditions='',
    assertions=('GetReportResponse.status is Accepted', 'the variable is reported for every EVSE'),
    fault=FaultSpec(
        name="custom_report_omits_evse_201",
        description='Leaves the EVSE-level variables out when no EVSE was named.',
        expected_case="TC_B_56_CS",
        expected_check='the variable is reported for every EVSE',
        station_switch="custom_report_omits_evse",
    ),
    notes="The reference station has one EVSE, so with one EVSE 'every EVSE' is one entry; the case says that rather than implying more.",
)
async def tc_b_56_cs_201(ctx: CaseContext) -> None:
    await _b21.tc_b_56_cs.run(ctx)

@case(
    id="TC_C_21_CS",
    block="C",
    title='Offline authorization through local authorization list - Accepted',
    part6=f"{DOC}, TC_C_21_CS",
    purpose='A token the local list holds as accepted starts the charge while the station is offline, and the queued event says so when the station reconnects.',
    requirements='C13.FR.02',
    preconditions='the station has a local authorization list holding the token as accepted and is offline',
    assertions=('the charge starts while the station is offline', 'the queued events are marked offline'),
    fault=FaultSpec(
        name="offline_local_list_event_not_queued_201",
        description='Starts the charge offline but does not queue the transaction events.',
        expected_case="TC_C_21_CS",
        expected_check='the queued events are marked offline',
        station_switch="offline_transaction_not_queued",
    ),
    configure=_c21.tc_c_21_cs.configure,
)
async def tc_c_21_cs_201(ctx: CaseContext) -> None:
    await _c21.tc_c_21_cs.run(ctx)

@case(
    id="TC_C_22_CS",
    block="C",
    title='Offline authorization through local authorization list - Invalid',
    part6=f"{DOC}, TC_C_22_CS",
    purpose='A token the local list holds as invalid starts nothing while the station is offline, and nothing after it reconnects.',
    requirements='C13.FR.02',
    preconditions='the station has a local authorization list holding the token as invalid and is offline',
    assertions=('no transaction starts while the station is offline', 'no transaction starts after the reconnect either'),
    fault=FaultSpec(
        name="offline_starts_on_invalid_list_entry_21_201",
        description='Starts a charge offline on a local list entry that says invalid.',
        expected_case="TC_C_22_CS",
        expected_check='C22: no transaction starts while the station is offline',
        station_switch="offline_starts_on_refused_list_entry",
    ),
    configure=_c21.tc_c_22_cs.configure,
)
async def tc_c_22_cs_201(ctx: CaseContext) -> None:
    await _c21.tc_c_22_cs.run(ctx)

@case(
    id="TC_C_23_CS",
    block="C",
    title='Offline authorization through local authorization list - Blocked',
    part6=f"{DOC}, TC_C_23_CS",
    purpose='A token the local list holds as blocked starts nothing while the station is offline, and nothing after it reconnects.',
    requirements='C13.FR.02',
    preconditions='the station has a local authorization list holding the token as blocked and is offline',
    assertions=('no transaction starts while the station is offline', 'no transaction starts after the reconnect either'),
    fault=FaultSpec(
        name="offline_starts_on_blocked_list_entry_21_201",
        description='Starts a charge offline on a local list entry that says blocked.',
        expected_case="TC_C_23_CS",
        expected_check='C23: no transaction starts while the station is offline',
        station_switch="offline_starts_on_refused_list_entry",
    ),
    configure=_c21.tc_c_23_cs.configure,
)
async def tc_c_23_cs_201(ctx: CaseContext) -> None:
    await _c21.tc_c_23_cs.run(ctx)

@case(
    id="TC_C_24_CS",
    block="C",
    title='Offline authorization through local authorization list - Expired',
    part6=f"{DOC}, TC_C_24_CS",
    purpose='A token the local list holds as expired starts nothing while the station is offline, and nothing after it reconnects.',
    requirements='C13.FR.02',
    preconditions='the station has a local authorization list holding the token as expired and is offline',
    assertions=('no transaction starts while the station is offline', 'no transaction starts after the reconnect either'),
    fault=FaultSpec(
        name="offline_starts_on_expired_list_entry_21_201",
        description='Starts a charge offline on a local list entry that says expired.',
        expected_case="TC_C_24_CS",
        expected_check='C24: no transaction starts while the station is offline',
        station_switch="offline_starts_on_refused_list_entry",
    ),
    configure=_c21.tc_c_24_cs.configure,
)
async def tc_c_24_cs_201(ctx: CaseContext) -> None:
    await _c21.tc_c_24_cs.run(ctx)

@case(
    id="TC_C_25_CS",
    block="C",
    title='Offline authorization through local authorization list - Local Authorization List > Authorization Cache',
    part6=f"{DOC}, TC_C_25_CS",
    purpose='The local list beats the cache: a token the cache holds as accepted but the list holds as invalid starts nothing while the station is offline.',
    requirements='C13_FR_01, C14_FR_01',
    preconditions='the cache holds the token as accepted, the local list holds it as invalid, and the station is offline',
    assertions=('no transaction starts while the station is offline', 'no transaction starts after the reconnect either'),
    fault=FaultSpec(
        name="offline_cache_beats_list_21_201",
        description='Starts a charge offline on a cache entry the local list overrules.',
        expected_case="TC_C_25_CS",
        expected_check='C25: no transaction starts while the station is offline',
        station_switch="offline_starts_on_refused_list_entry",
    ),
    configure=_c21.tc_c_25_cs.configure,
)
async def tc_c_25_cs_201(ctx: CaseContext) -> None:
    await _c21.tc_c_25_cs.run(ctx)

@case(
    id="TC_C_27_CS",
    block="C",
    title='Online authorization through local authorization list - Accepted',
    part6=f"{DOC}, TC_C_27_CS",
    purpose='A token the local list holds as accepted is authorized without asking the CSMS, and the charge starts.',
    requirements='C14_FR_02',
    preconditions='the station is online and its local list holds the token as accepted',
    assertions=('no AuthorizeRequest is sent for a token the local list accepts', 'energy transfer is started'),
    fault=FaultSpec(
        name="local_list_ignored_21_201",
        description='Asks the CSMS although the local list already accepts the token.',
        expected_case="TC_C_27_CS",
        expected_check='no AuthorizeRequest is sent for a token the local list accepts',
        station_switch="local_list_ignored",
    ),
    configure=_c21.tc_c_27_cs.configure,
)
async def tc_c_27_cs_201(ctx: CaseContext) -> None:
    await _c21.tc_c_27_cs.run(ctx)

@case(
    id="TC_C_28_CS",
    block="C",
    title='Online authorization through local authorization list - Invalid',
    part6=f"{DOC}, TC_C_28_CS",
    purpose='A token the local list holds as invalid starts nothing while the station is online.',
    requirements='C14_FR_03',
    preconditions='the station is online and its local list holds the token as invalid',
    assertions=('no transaction starts',),
    fault=FaultSpec(
        name="online_starts_on_invalid_list_entry_21_201",
        description='Starts a charge on a local list entry that says invalid.',
        expected_case="TC_C_28_CS",
        expected_check='C28: no transaction starts',
        station_switch="online_starts_on_refused_list_entry",
    ),
    configure=_c21.tc_c_28_cs.configure,
)
async def tc_c_28_cs_201(ctx: CaseContext) -> None:
    await _c21.tc_c_28_cs.run(ctx)

@case(
    id="TC_C_29_CS",
    block="C",
    title='Online authorization through local authorization list - Blocked',
    part6=f"{DOC}, TC_C_29_CS",
    purpose='A token the local list holds as blocked starts nothing while the station is online.',
    requirements='C14_FR_03',
    preconditions='the station is online and its local list holds the token as blocked',
    assertions=('no transaction starts',),
    fault=FaultSpec(
        name="online_starts_on_blocked_list_entry_21_201",
        description='Starts a charge on a local list entry that says blocked.',
        expected_case="TC_C_29_CS",
        expected_check='C29: no transaction starts',
        station_switch="online_starts_on_refused_list_entry",
    ),
    configure=_c21.tc_c_29_cs.configure,
)
async def tc_c_29_cs_201(ctx: CaseContext) -> None:
    await _c21.tc_c_29_cs.run(ctx)

@case(
    id="TC_C_30_CS",
    block="C",
    title='Online authorization through local authorization list - Expired',
    part6=f"{DOC}, TC_C_30_CS",
    purpose='A token the local list holds as expired starts nothing while the station is online.',
    requirements='C14_FR_03',
    preconditions='the station is online and its local list holds the token as expired',
    assertions=('no transaction starts',),
    fault=FaultSpec(
        name="online_starts_on_expired_list_entry_21_201",
        description='Starts a charge on a local list entry that says expired.',
        expected_case="TC_C_30_CS",
        expected_check='C30: no transaction starts',
        station_switch="online_starts_on_refused_list_entry",
    ),
    configure=_c21.tc_c_30_cs.configure,
)
async def tc_c_30_cs_201(ctx: CaseContext) -> None:
    await _c21.tc_c_30_cs.run(ctx)

@case(
    id="TC_C_31_CS",
    block="C",
    title='Online authorization through local authorization list - Invalid & Accepted',
    part6=f"{DOC}, TC_C_31_CS",
    purpose='A local list entry that says invalid does not settle the token while the station is online: the station asks the CSMS, which accepts, and the charge starts.',
    requirements='C14_FR_03',
    preconditions='the station is online, its local list holds the token as invalid, and the CSMS accepts it',
    assertions=('the station asks the CSMS although its local list refuses', 'energy transfer is started'),
    fault=FaultSpec(
        name="local_list_refusal_settles_21_201",
        description='Refuses the token on the local list entry without asking the CSMS.',
        expected_case="TC_C_31_CS",
        expected_check='the station asks the CSMS although its local list refuses',
        station_switch="local_list_refusal_settles",
    ),
    configure=_c21.tc_c_31_cs.configure,
)
async def tc_c_31_cs_201(ctx: CaseContext) -> None:
    await _c21.tc_c_31_cs.run(ctx)

@case(
    id="TC_C_40_CS",
    block="C",
    title='Authorization by GroupId - Success with Local Authorization List',
    part6=f"{DOC}, TC_C_40_CS",
    purpose='Two tokens share a group id: the second one, known from the cache, stops the charge the first one started.',
    requirements='C09_FR_02, C09_FR_03, C09_FR_07',
    preconditions='one token of the group is in the local list, another is in the cache, and a charge runs',
    assertions=('the transaction stops with reason StopAuthorized', 'no AuthorizeRequest is needed for a token the cache knows'),
    fault=FaultSpec(
        name="group_stop_ignored_21_201",
        description='Keeps the charge running when another token of the same group is presented.',
        expected_case="TC_C_40_CS",
        expected_check='the transaction stops with reason StopAuthorized',
        station_switch="group_stop_ignored",
    ),
    configure=_c21.tc_c_40_cs.configure,
)
async def tc_c_40_cs_201(ctx: CaseContext) -> None:
    await _c21.tc_c_40_cs.run(ctx)

@case(
    id="TC_C_43_CS",
    block="C",
    title='Authorization by GroupId - Invalid status with Local Authorization List',
    part6=f"{DOC}, TC_C_43_CS",
    purpose='A second token of the same group that the list holds as invalid is checked with the CSMS, which refuses it, and the running charge is not stopped by it.',
    requirements='C09_FR_02, C09_FR_03, C09_FR_07',
    preconditions='two tokens share a group id in the local list and one of them is invalid',
    assertions=('the station asks the CSMS about the refused token', 'the transaction keeps running'),
    fault=FaultSpec(
        name="invalid_group_token_stops_21_201",
        description='Stops the running charge on a same-group token the CSMS refused.',
        expected_case="TC_C_43_CS",
        expected_check='the transaction keeps running',
        station_switch="invalid_group_token_stops",
    ),
    configure=_c21.tc_c_43_cs.configure,
)
async def tc_c_43_cs_201(ctx: CaseContext) -> None:
    await _c21.tc_c_43_cs.run(ctx)

@case(
    id="TC_C_58_CS",
    block="C",
    title='Online authorization through local authorization list - LocalAuthListDisablePostAuthorize',
    part6=f"{DOC}, TC_C_58_CS",
    purpose='With LocalAuthListCtrlr.DisablePostAuthorize the station does not ask the CSMS about a token its local list holds as invalid, and nothing starts.',
    requirements='C14_FR_03',
    preconditions='the station is online, the list holds the token as invalid, and post-authorize is disabled',
    assertions=('no AuthorizeRequest is sent', 'no transaction starts'),
    fault=FaultSpec(
        name="local_list_post_authorize_ignored_21_201",
        description='Still asks the CSMS about a token its local list refuses when post-authorize is disabled.',
        expected_case="TC_C_58_CS",
        expected_check='no AuthorizeRequest is sent',
        station_switch="local_list_post_authorize_ignored",
    ),
    configure=_c21.tc_c_58_cs.configure,
)
async def tc_c_58_cs_201(ctx: CaseContext) -> None:
    await _c21.tc_c_58_cs.run(ctx)
