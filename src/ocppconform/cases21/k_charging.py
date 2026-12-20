"""OCPP 2.1 block K - Smart charging, the charging-profile cases.

The 2.1 document asks for the same behaviour as the Edition 4 2.0.1 cases for
these nine: same actions, same expected statuses, no 2.1-only field. So the case
body lives once, in ``cases/k_edition4.py``, and each 2.1 case here carries its
own fault and its own identity while calling that body. Where a 2.1 case differs
from the 2.0.1 one, it is written here in full instead.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone

from ..case import CaseContext
from ..cases import _common as common
from ..faults import FaultSpec
from ..cases.k_edition4 import (
    run_k_13_cs,
    run_k_28_cs,
    run_k_03_cs,
    run_k_06_cs,
    run_k_09_cs,
    run_k_41_cs,
    run_k_37_cs,
    run_k_21_cs,
    run_k_22_cs,
    run_k_23_cs,
    run_k_34_cs,
    run_k_42_cs,
    run_k_60_cs,
    run_k_31_cs,
    run_k_33_cs,
    run_k_35_cs,
    run_k_36_cs,
    run_k_19_cs,
    run_k_01_cs,
    run_k_10_cs,
    run_k_29_cs,
    run_k_30_cs,
    run_k_32_cs,
    run_k_39_cs,
    run_k_40_cs,
    run_k_47_cs,
    run_k_04_cs,
    run_k_05_cs,
    run_k_11_cs,
    run_k_12_cs,
    run_k_14_cs,
    run_k_16_cs,
    run_k_02_cs,
    run_k_07_cs,
    run_k_08_cs,
)
from ..cases.k_edition4 import run_k_53_cs, run_k_54_cs, run_k_56_cs, run_k_57_cs, run_k_58_cs
from . import case21
from ._schema_checks import check_station_payloads


def _schedules(value):
    """A charging schedule list, from either a single schedule or a list of them."""
    return value if isinstance(value, list) else [value]


BLOCK = "K"

def _schedule(profile: dict) -> dict:
    """The first charging schedule of a profile.

    OCPP 2.1 made ChargingProfileType.chargingSchedule an array, so a profile a station
    reports carries a list where 2.0.1 carried one object. The assertions here are about a
    schedule's contents, so they read the first one whichever shape arrives.
    """
    schedule = (profile or {}).get("chargingSchedule")
    if isinstance(schedule, list):
        return schedule[0] if schedule else {}
    return schedule or {}


@case21(
    id="TC_K_04_CS",
    block=BLOCK,
    title="Replace charging profile - With chargingProfileId",
    purpose="A second profile with the same id replaces the first, and the station reports Accepted.",
    requirements="K01.FR.02",
    preconditions="a TxDefaultProfile with that id is installed",
    assertions=(
        "the first profile is accepted",
        "the replacement is accepted",
        "the station holds one profile for that id, with the new limit",
    ),
    fault=FaultSpec(
        name="profile_replace_appends_21",
        description="Keeps the old profile and adds the new one instead of replacing it.",
        expected_case="TC_K_04_CS",
        expected_check="the station holds one profile for that id, with the new limit",
        station_switch="charging_profile_replace_appends",
    ),
)
async def tc_k_04_cs(ctx: CaseContext) -> None:
    await run_k_04_cs(ctx)
    check_station_payloads(ctx, "tc_k_04_cs")

@case21(
    id="TC_K_05_CS",
    block=BLOCK,
    title="Clear Charging Profile - With chargingProfileId",
    purpose="Clearing by profile id is accepted, and a later request for that id finds no profile.",
    requirements="K01.FR.02",
    preconditions="a TxDefaultProfile with that id is installed",
    assertions=(
        "the clear is accepted",
        "the station no longer holds the profile",
    ),
    fault=FaultSpec(
        name="clear_profile_ignored_21",
        description="Answers Accepted to a clear and keeps the profile.",
        expected_case="TC_K_05_CS",
        expected_check="the station no longer holds the profile",
        station_switch="charging_profile_clear_ignored",
    ),
)
async def tc_k_05_cs(ctx: CaseContext) -> None:
    await run_k_05_cs(ctx)
    check_station_payloads(ctx, "tc_k_05_cs")

@case21(
    id="TC_K_11_CS",
    block=BLOCK,
    title="Set Charging Profile - Unable to set TxProfile on all EVSE at once",
    purpose="A TxProfile for evseId 0 is rejected: a transaction profile belongs to one EVSE.",
    requirements="K01.FR.02",
    preconditions="a transaction is running on one EVSE",
    assertions=("the profile is rejected", "the station stores nothing"),
    fault=FaultSpec(
        name="tx_profile_all_evse_accepted_21",
        description="Accepts a TxProfile addressed to all EVSE at once.",
        expected_case="TC_K_11_CS",
        expected_check="the profile is rejected",
        station_switch="tx_profile_all_evse_accepted",
    ),
)
async def tc_k_11_cs(ctx: CaseContext) -> None:
    await run_k_11_cs(ctx)
    check_station_payloads(ctx, "tc_k_11_cs")

@case21(
    id="TC_K_12_CS",
    block=BLOCK,
    title="Set Charging Profile - ChargerRateUnit Rejected",
    purpose="A charging rate unit the station does not declare is rejected.",
    requirements="K01.FR.02",
    preconditions="the station declares the amp rate unit and not the watt one",
    assertions=("the profile is rejected",),
    fault=FaultSpec(
        name="unsupported_rate_unit_accepted_21",
        description="Accepts a profile whose charging rate unit it does not support.",
        expected_case="TC_K_12_CS",
        expected_check="the profile is rejected",
        station_switch="unsupported_rate_unit_accepted",
    ),
    configure=lambda config: config,
)
async def tc_k_12_cs(ctx: CaseContext) -> None:
    await run_k_12_cs(ctx)
    check_station_payloads(ctx, "tc_k_12_cs")

@case21(
    id="TC_K_14_CS",
    block=BLOCK,
    title="Set Charging Profile - Unexisting EVSEid",
    purpose="A profile addressed to an EVSE the station does not have is rejected.",
    requirements="K01.FR.02",
    preconditions="the station has fewer EVSE than the one addressed",
    assertions=("the profile is rejected",),
    fault=FaultSpec(
        name="unknown_evse_profile_accepted_21",
        description="Accepts a profile for an EVSE that does not exist.",
        expected_case="TC_K_14_CS",
        expected_check="the profile is rejected",
        station_switch="unknown_evse_profile_accepted",
    ),
)
async def tc_k_14_cs(ctx: CaseContext) -> None:
    await run_k_14_cs(ctx)
    check_station_payloads(ctx, "tc_k_14_cs")

@case21(
    id="TC_K_16_CS",
    block=BLOCK,
    title="Set Charging Profile - Unknown transactionId",
    purpose="A TxProfile that names a transaction the station does not know is rejected.",
    requirements="K01.FR.02",
    preconditions="a transaction is running on one EVSE",
    assertions=("the profile is rejected",),
    fault=FaultSpec(
        name="unknown_transaction_profile_accepted_21",
        description="Accepts a TxProfile that names a transaction it does not know.",
        expected_case="TC_K_16_CS",
        expected_check="the profile is rejected",
        station_switch="unknown_transaction_profile_accepted",
    ),
)
async def tc_k_16_cs(ctx: CaseContext) -> None:
    await run_k_16_cs(ctx)
    check_station_payloads(ctx, "tc_k_16_cs")

@case21(
    id="TC_K_02_CS",
    block=BLOCK,
    title="Set Charging Profile - TxProfile without ongoing transaction on the EVSE",
    purpose="A TxProfile that names a transaction the station does not have is rejected when no "
            "transaction runs on that EVSE.",
    requirements="K01.FR.02",
    preconditions="no transaction runs on the addressed EVSE",
    assertions=("the profile is rejected", "the station stores nothing"),
    fault=FaultSpec(
        name="tx_profile_without_transaction_accepted_21",
        description="Accepts a TxProfile although no transaction runs on the EVSE.",
        expected_case="TC_K_02_CS",
        expected_check="the profile is rejected",
        station_switch="unknown_transaction_profile_accepted",
    ),
)
async def tc_k_02_cs(ctx: CaseContext) -> None:
    await run_k_02_cs(ctx)
    check_station_payloads(ctx, "tc_k_02_cs")

@case21(
    id="TC_K_07_CS",
    block=BLOCK,
    title="Clear Charging Profile - With unknown stackLevel/purpose",
    purpose="A clear whose criteria match no installed profile answers Unknown.",
    requirements="K01.FR.02",
    preconditions="no ChargingStationMaxProfile is installed",
    assertions=("the clear answers Unknown",),
    fault=FaultSpec(
        name="clear_unknown_profile_accepted_stack_21",
        description="Answers Accepted when no profile matched the criteria.",
        expected_case="TC_K_07_CS",
        expected_check="the clear answers Unknown",
        station_switch="clear_profile_unknown_accepted",
    ),
)
async def tc_k_07_cs(ctx: CaseContext) -> None:
    await run_k_07_cs(ctx)
    check_station_payloads(ctx, "tc_k_07_cs")

@case21(
    id="TC_K_08_CS",
    block=BLOCK,
    title="Clear Charging Profile - Without previous charging profile",
    purpose="A clear for a profile id the station never stored answers Unknown.",
    requirements="K01.FR.02",
    preconditions="no profile with that id was installed",
    assertions=("the clear answers Unknown",),
    fault=FaultSpec(
        name="clear_unknown_profile_accepted_id_21",
        description="Answers Accepted for a profile id it never stored.",
        expected_case="TC_K_08_CS",
        expected_check="the clear answers Unknown",
        station_switch="clear_profile_unknown_accepted",
    ),
)
async def tc_k_08_cs(ctx: CaseContext) -> None:
    await run_k_08_cs(ctx)
    check_station_payloads(ctx, "tc_k_08_cs")


@case21(
    id="TC_K_39_CS",
    block=BLOCK,
    title="Get Composite Schedule - No ChargingProfile installed",
    purpose="With no profile installed the station still answers with a schedule: its own limit from "
            "period 0 for the requested duration.",
    requirements="K05.FR.01",
    preconditions="no charging profile is installed",
    assertions=(
        "the request is accepted",
        "the schedule lasts the requested 300 seconds",
        "the schedule starts at period 0",
    ),
    fault=FaultSpec(
        name="composite_schedule_without_profiles_rejected_21",
        description="Rejects a composite schedule request because no profile is installed.",
        expected_case="TC_K_39_CS",
        expected_check="the request is accepted",
        station_switch="composite_schedule_without_profiles_rejected",
    ),
)
async def tc_k_39_cs_21(ctx: CaseContext) -> None:
    await run_k_39_cs(ctx)
    check_station_payloads(ctx, "tc_k_39_cs_21")


@case21(
    id="TC_K_40_CS",
    block=BLOCK,
    title="Get Composite Schedule - Stacking ChargingProfiles",
    purpose="Two profiles with different stack levels stack: at every step the lower limit wins, "
            "whichever profile it comes from.",
    requirements="K05.FR.02",
    preconditions="a stackLevel 0 and a stackLevel 1 TxDefaultProfile are installed on the EVSE",
    assertions=(
        "each profile is accepted",
        "the composite request is accepted",
        "the composite takes the lowest limit that applies at each step",
    ),
    fault=FaultSpec(
        name="composite_ignores_stacking_21",
        description="Returns only the highest stack level instead of the lower of the two limits.",
        expected_case="TC_K_40_CS",
        expected_check="the composite takes the lowest limit that applies at each step",
        station_switch="composite_ignores_stacking",
    ),
)
async def tc_k_40_cs_21(ctx: CaseContext) -> None:
    await run_k_40_cs(ctx)
    check_station_payloads(ctx, "tc_k_40_cs_21")


@case21(
    id="TC_K_47_CS",
    block=BLOCK,
    title="Get Composite Schedule - Unknown EVSEId",
    purpose="A composite schedule for an EVSE the station does not have is rejected, with no schedule.",
    requirements="K05.FR.01",
    preconditions="the station has fewer EVSE than the one addressed",
    assertions=("the request is rejected", "no schedule is returned"),
    fault=FaultSpec(
        name="composite_schedule_unknown_evse_accepted_21",
        description="Answers with a schedule for an EVSE that does not exist.",
        expected_case="TC_K_47_CS",
        expected_check="the request is rejected",
        station_switch="composite_schedule_unknown_evse_accepted",
    ),
)
async def tc_k_47_cs_21(ctx: CaseContext) -> None:
    await run_k_47_cs(ctx)
    check_station_payloads(ctx, "tc_k_47_cs_21")


@case21(
    id="TC_K_01_CS",
    block=BLOCK,
    title="Set Charging Profile - TxDefaultProfile - Specific EVSE",
    purpose="A TxDefaultProfile for one EVSE is accepted, and the station reports it back when the "
            "CSMS asks for the profiles of that EVSE.",
    requirements="K01.FR.02",
    preconditions="no profile is installed on the EVSE",
    assertions=(
        "the request is accepted",
        "the station reports the profiles it holds",
        "the report carries the installed profile",
    ),
    fault=FaultSpec(
        name="charging_profiles_not_reported_21",
        description="Answers GetChargingProfiles and never sends the profiles back.",
        expected_case="TC_K_01_CS",
        expected_check="the station reports the profiles it holds",
        station_switch="charging_profiles_not_reported",
    ),
)
async def tc_k_01_cs_21(ctx: CaseContext) -> None:
    await run_k_01_cs(ctx)
    check_station_payloads(ctx, "tc_k_01_cs_21")


@case21(
    id="TC_K_10_CS",
    block=BLOCK,
    title="Set Charging Profile - TxDefaultProfile - All EVSE",
    purpose="A TxDefaultProfile for all EVSE at once is accepted and reported with evseId 0.",
    requirements="K01.FR.02",
    preconditions="no profile is installed",
    assertions=(
        "the request is accepted",
        "the station reports the profiles it holds",
        "the report names evseId 0",
    ),
    fault=FaultSpec(
        name="charging_profiles_not_reported_all_evse_21",
        description="Answers GetChargingProfiles for all EVSE and never sends the profiles back.",
        expected_case="TC_K_10_CS",
        expected_check="the station reports the profiles it holds",
        station_switch="charging_profiles_not_reported",
    ),
)
async def tc_k_10_cs_21(ctx: CaseContext) -> None:
    await run_k_10_cs(ctx)
    check_station_payloads(ctx, "tc_k_10_cs_21")


@case21(
    id="TC_K_29_CS",
    block=BLOCK,
    title="Get Charging Profile - EvseId 0",
    purpose="Asking for the profiles of evseId 0 is accepted, and the station answers with a report for "
            "that EVSE.",
    requirements="K09.FR.01",
    preconditions="a TxDefaultProfile for all EVSE is installed",
    assertions=("the request is accepted", "a report is sent for evseId 0"),
    fault=FaultSpec(
        name="charging_profiles_not_reported_evse0_21",
        description="Answers the request for evseId 0 and sends no report.",
        expected_case="TC_K_29_CS",
        expected_check="a report is sent for evseId 0",
        station_switch="charging_profiles_not_reported",
    ),
)
async def tc_k_29_cs_21(ctx: CaseContext) -> None:
    await run_k_29_cs(ctx)
    check_station_payloads(ctx, "tc_k_29_cs_21")


@case21(
    id="TC_K_30_CS",
    block=BLOCK,
    title="Get Charging Profile - EvseId > 0",
    purpose="Asking for the profiles of one EVSE is accepted, and the station answers with a report for "
            "that EVSE.",
    requirements="K09.FR.01",
    preconditions="a TxDefaultProfile is installed on that EVSE",
    assertions=("the request is accepted", "a report is sent for that EVSE"),
    fault=FaultSpec(
        name="charging_profiles_not_reported_evse1_21",
        description="Answers the request for one EVSE and sends no report.",
        expected_case="TC_K_30_CS",
        expected_check="a report is sent for that EVSE",
        station_switch="charging_profiles_not_reported",
    ),
)
async def tc_k_30_cs_21(ctx: CaseContext) -> None:
    await run_k_30_cs(ctx)
    check_station_payloads(ctx, "tc_k_30_cs_21")


@case21(
    id="TC_K_32_CS",
    block=BLOCK,
    title="Get Charging Profile - chargingProfileId",
    purpose="A request for one profile id reports that profile and no other.",
    requirements="K09.FR.01",
    preconditions="two profiles are installed on the EVSE",
    assertions=("the request is accepted", "only the profile asked for is reported"),
    fault=FaultSpec(
        name="charging_profile_id_filter_ignored_21",
        description="Reports every installed profile instead of the one asked for.",
        expected_case="TC_K_32_CS",
        expected_check="only the profile asked for is reported",
        station_switch="charging_profile_id_filter_ignored",
    ),
)
async def tc_k_32_cs_21(ctx: CaseContext) -> None:
    await run_k_32_cs(ctx)
    check_station_payloads(ctx, "tc_k_32_cs_21")


@case21(    id="TC_K_31_CS",
    block=BLOCK,
    title="Get Charging Profile - No EvseId",
    purpose="A request that names no EVSE reports the profiles of every EVSE, not just one.",
    requirements="K09.FR.01",
    preconditions="profiles are installed for evseId 0 and for one EVSE",
    assertions=("the request is accepted", "the station reports for every EVSE it holds a profile for"),
    fault=FaultSpec(
        name="charging_profiles_reported_for_one_evse_only_21",
        description="Reports only the first EVSE although the request named none.",
        expected_case="TC_K_31_CS",
        expected_check="the station reports for every EVSE it holds a profile for",
        station_switch="charging_profiles_reported_for_one_evse_only",
    ),
)
async def tc_k_31_cs_21(ctx: CaseContext) -> None:
    await run_k_31_cs(ctx)
    check_station_payloads(ctx, "tc_k_31_cs_21")


@case21(    id="TC_K_33_CS",
    block=BLOCK,
    title="Get Charging Profile - EvseId > 0 + stackLevel",
    purpose="A stack level in the request narrows the report to the profile at that level.",
    requirements="K09.FR.01",
    preconditions="two profiles with different stack levels are installed on the EVSE",
    assertions=("the request is accepted", "only the profile at that stack level is reported"),
    fault=FaultSpec(
        name="charging_profile_stack_filter_ignored_21",
        description="Reports every profile although the request named a stack level.",
        expected_case="TC_K_33_CS",
        expected_check="only the profile at that stack level is reported",
        station_switch="charging_profile_stack_filter_ignored",
    ),
)
async def tc_k_33_cs_21(ctx: CaseContext) -> None:
    await run_k_33_cs(ctx)
    check_station_payloads(ctx, "tc_k_33_cs_21")


@case21(    id="TC_K_35_CS",
    block=BLOCK,
    title="Get Charging Profile - EvseId > 0 + chargingProfilePurpose",
    purpose="A purpose in the request narrows the report to the profiles of that purpose.",
    requirements="K09.FR.01",
    preconditions="a max profile and a TxDefaultProfile are installed",
    assertions=("the request is accepted", "only the profile with that purpose is reported"),
    fault=FaultSpec(
        name="charging_profile_purpose_filter_ignored_21",
        description="Reports every profile although the request named a purpose.",
        expected_case="TC_K_35_CS",
        expected_check="only the profile with that purpose is reported",
        station_switch="charging_profile_purpose_filter_ignored",
    ),
)
async def tc_k_35_cs_21(ctx: CaseContext) -> None:
    await run_k_35_cs(ctx)
    check_station_payloads(ctx, "tc_k_35_cs_21")


@case21(    id="TC_K_36_CS",
    block=BLOCK,
    title="Get Charging Profile - EvseId > 0 + chargingProfilePurpose + stackLevel",
    purpose="Purpose and stack level together narrow the report to one profile.",
    requirements="K09.FR.01",
    preconditions="three profiles are installed with different purposes and stack levels",
    assertions=("the request is accepted", "purpose and stack level together narrow the report"),
    fault=FaultSpec(
        name="charging_profile_combined_filter_ignored_21",
        description="Ignores the stack level when a purpose is also given.",
        expected_case="TC_K_36_CS",
        expected_check="purpose and stack level together narrow the report",
        station_switch="charging_profile_combined_filter_ignored",
    ),
)
async def tc_k_36_cs_21(ctx: CaseContext) -> None:
    await run_k_36_cs(ctx)
    check_station_payloads(ctx, "tc_k_36_cs_21")


@case21(    id="TC_K_19_CS",
    block=BLOCK,
    title="Set Charging Profile - ChargingProfileKind is Recurring",
    purpose="A recurring profile is accepted and kept with its kind and recurrency.",
    requirements="K01.FR.02",
    preconditions="no profile is installed",
    assertions=("the recurring profile is accepted", "the station keeps the profile and its kind"),
    fault=FaultSpec(
        name="recurring_profile_rejected_21",
        description="Rejects a profile whose kind is Recurring.",
        expected_case="TC_K_19_CS",
        expected_check="the recurring profile is accepted",
        station_switch="recurring_profile_rejected",
    ),
)
async def tc_k_19_cs_21(ctx: CaseContext) -> None:
    await run_k_19_cs(ctx)
    check_station_payloads(ctx, "tc_k_19_cs_21")


@case21(    id="TC_K_21_CS",
    block=BLOCK,
    title="Set Charging Profile - ValidFrom",
    purpose="A profile with a validFrom in the future does not apply yet: the station's own limit holds "
            "until that moment, then the profile's limit.",
    requirements="K01.FR.02",
    preconditions="no profile is installed",
    assertions=("the profile is accepted", "the profile applies only from validFrom"),
    fault=FaultSpec(
        name="validity_window_ignored_21",
        description="Applies a profile before its validFrom.",
        expected_case="TC_K_21_CS",
        expected_check="the profile applies only from validFrom",
        station_switch="validity_window_ignored",
    ),
)
async def tc_k_21_cs_21(ctx: CaseContext) -> None:
    await run_k_21_cs(ctx)
    check_station_payloads(ctx, "tc_k_21_cs_21")


@case21(    id="TC_K_22_CS",
    block=BLOCK,
    title="Set Charging Profile - ValidTo",
    purpose="A profile whose validTo falls inside the requested window stops applying there, and the "
            "station's own limit takes over.",
    requirements="K01.FR.02",
    preconditions="no profile is installed",
    assertions=("the profile is accepted", "the profile stops applying at validTo"),
    fault=FaultSpec(
        name="validity_end_ignored_21",
        description="Keeps applying a profile after its validTo.",
        expected_case="TC_K_22_CS",
        expected_check="the profile stops applying at validTo",
        station_switch="validity_window_ignored",
    ),
)
async def tc_k_22_cs_21(ctx: CaseContext) -> None:
    await run_k_22_cs(ctx)
    check_station_payloads(ctx, "tc_k_22_cs_21")


@case21(    id="TC_K_23_CS",
    block=BLOCK,
    title="Set Charging Profile - StartSchedule",
    purpose="An absolute profile with a startSchedule in the future applies from that moment, not before.",
    requirements="K01.FR.02",
    preconditions="no profile is installed",
    assertions=("the profile is accepted", "the profile applies from its startSchedule"),
    fault=FaultSpec(
        name="start_schedule_ignored_21",
        description="Applies an absolute profile from now instead of from its startSchedule.",
        expected_case="TC_K_23_CS",
        expected_check="the profile applies from its startSchedule",
        station_switch="start_schedule_ignored",
    ),
)
async def tc_k_23_cs_21(ctx: CaseContext) -> None:
    await run_k_23_cs(ctx)
    check_station_payloads(ctx, "tc_k_23_cs_21")


@case21(    id="TC_K_34_CS",
    block=BLOCK,
    title="Get Charging Profile - EvseId > 0 + chargingLimitSource",
    purpose="A chargingLimitSource in the request narrows the report to the profiles that came from it.",
    requirements="K09.FR.01",
    preconditions="two profiles from different sources are installed on the EVSE",
    assertions=("each profile is accepted", "only the profile from that source is reported"),
    fault=FaultSpec(
        name="charging_limit_source_filter_ignored_21",
        description="Reports profiles from every source although the request named one.",
        expected_case="TC_K_34_CS",
        expected_check="only the profile from that source is reported",
        station_switch="charging_limit_source_filter_ignored",
    ),
)
async def tc_k_34_cs_21(ctx: CaseContext) -> None:
    await run_k_34_cs(ctx)
    check_station_payloads(ctx, "tc_k_34_cs_21")


@case21(    id="TC_K_42_CS",
    block=BLOCK,
    title="Get Composite Schedule - chargingRateUnit not supported",
    purpose="A composite schedule in a rate unit the station does not declare is rejected.",
    requirements="K05.FR.01",
    preconditions="the station declares the amp rate unit and not the watt one",
    assertions=("a rate unit the station does not declare is rejected", "no schedule is returned"),
    fault=FaultSpec(
        name="composite_schedule_unsupported_unit_accepted_21",
        description="Answers with a schedule in a rate unit it does not support.",
        expected_case="TC_K_42_CS",
        expected_check="a rate unit the station does not declare is rejected",
        station_switch="composite_schedule_unsupported_unit_accepted",
    ),
)
async def tc_k_42_cs_21(ctx: CaseContext) -> None:
    await run_k_42_cs(ctx)
    check_station_payloads(ctx, "tc_k_42_cs_21")


@case21(    id="TC_K_60_CS",
    block=BLOCK,
    title="Set Charging Profile - TxProfile with ongoing transaction on the EVSE",
    purpose="A TxProfile for the running transaction is accepted and the composite schedule follows it.",
    requirements="K01.FR.02",
    preconditions="a transaction is running on the EVSE",
    assertions=(
        "the TxProfile for the running transaction is accepted",
        "the composite follows the transaction profile",
    ),
    fault=FaultSpec(
        name="tx_profile_not_applied_21",
        description="Accepts a TxProfile for the running transaction and ignores it in the composite.",
        expected_case="TC_K_60_CS",
        expected_check="the composite follows the transaction profile",
        station_switch="tx_profile_not_applied",
    ),
)
async def tc_k_60_cs_21(ctx: CaseContext) -> None:
    await run_k_60_cs(ctx)
    check_station_payloads(ctx, "tc_k_60_cs_21")


@case21(    id="TC_K_03_CS",
    block=BLOCK,
    title="Set Charging Profile - ChargingStationMaxProfile",
    purpose="A ChargingStationMaxProfile for the whole station is accepted and caps the schedule of an EVSE.",
    requirements="K01.FR.02",
    preconditions="no profile is installed",
    assertions=("the max profile is accepted", "the station's schedule follows the max profile"),
    fault=FaultSpec(
        name="max_profile_not_applied_21",
        description="Accepts a station max profile and ignores it in the composite schedule.",
        expected_case="TC_K_03_CS",
        expected_check="the station's schedule follows the max profile",
        station_switch="max_profile_not_applied",
    ),
)
async def tc_k_03_cs_21(ctx: CaseContext) -> None:
    await run_k_03_cs(ctx)
    check_station_payloads(ctx, "tc_k_03_cs_21")


@case21(    id="TC_K_06_CS",
    block=BLOCK,
    title="Clear Charging Profile - With stackLevel/purpose combination",
    purpose="A clear by purpose and stack level removes exactly the profile that matches both.",
    requirements="K01.FR.02",
    preconditions="two TxDefaultProfiles at different stack levels are installed",
    assertions=(
        "the clear is accepted",
        "the later request finds nothing",
        "the profile at the other stack level is untouched",
    ),
    fault=FaultSpec(
        name="clear_criteria_match_too_much_21",
        description="Clears every profile with that purpose, not just the one at that stack level.",
        expected_case="TC_K_06_CS",
        expected_check="the profile at the other stack level is untouched",
        station_switch="clear_criteria_match_too_much",
    ),
)
async def tc_k_06_cs_21(ctx: CaseContext) -> None:
    await run_k_06_cs(ctx)
    check_station_payloads(ctx, "tc_k_06_cs_21")


@case21(    id="TC_K_09_CS",
    block=BLOCK,
    title="Clear Charging Profile - Clearing a TxDefaultProfile - With ongoing transaction",
    purpose="Clearing the TxDefaultProfile while a transaction runs is accepted, the schedule falls back "
            "to the station's own limit, and the transaction keeps running.",
    requirements="K01.FR.02",
    preconditions="a transaction runs and a TxDefaultProfile is installed",
    assertions=(
        "the clear is accepted",
        "the schedule falls back to the station's own limit",
        "the transaction is still running",
    ),
    fault=FaultSpec(
        name="clear_ends_transaction_21",
        description="Ends the transaction when its TxDefaultProfile is cleared.",
        expected_case="TC_K_09_CS",
        expected_check="the transaction is still running",
        station_switch="clear_ends_transaction",
    ),
)
async def tc_k_09_cs_21(ctx: CaseContext) -> None:
    await run_k_09_cs(ctx)
    check_station_payloads(ctx, "tc_k_09_cs_21")


@case21(    id="TC_K_41_CS",
    block=BLOCK,
    title="Get Composite Schedule - Combining chargingProfilePurposes",
    purpose="A composite schedule combines the purposes: the max profile, the TxDefaultProfile and the "
            "TxProfile all apply, and the lowest limit wins.",
    requirements="K05.FR.02",
    preconditions="a transaction runs, a max profile and a TxDefaultProfile are installed",
    assertions=(
        "the lower of the max and TxDefault limits wins",
        "the transaction profile caps them both",
    ),
    fault=FaultSpec(
        name="composite_uses_highest_limit_21",
        description="Combines the purposes but keeps the highest limit instead of the lowest.",
        expected_case="TC_K_41_CS",
        expected_check="the lower of the max and TxDefault limits wins",
        station_switch="composite_uses_highest_limit",
    ),
)
async def tc_k_41_cs_21(ctx: CaseContext) -> None:
    await run_k_41_cs(ctx)
    check_station_payloads(ctx, "tc_k_41_cs_21")


@case21(    id="TC_K_37_CS",
    block=BLOCK,
    title="Remote start transaction with charging profile - Success",
    purpose="A remote start carrying a TxProfile is accepted, the transaction starts, and it is reported "
            "as a remote start.",
    requirements="K01.FR.01",
    preconditions="the EV is connected and no transaction runs",
    assertions=("the remote start is accepted", "a transaction starts", "the started event says RemoteStart"),
    fault=FaultSpec(
        name="remote_start_with_profile_ignored_21",
        description="Accepts the remote start and never starts the transaction.",
        expected_case="TC_K_37_CS",
        expected_check="a transaction starts",
        station_switch="remote_start_with_profile_ignored",
    ),
)
async def tc_k_37_cs_21(ctx: CaseContext) -> None:
    await run_k_37_cs(ctx)
    check_station_payloads(ctx, "tc_k_37_cs_21")


@case21(    id="TC_K_13_CS",
    block=BLOCK,
    title="Set Charging Profile - Persistent over reboot",
    purpose="An installed profile survives a reboot of the station and is still reported afterwards.",
    requirements="K01.FR.02",
    preconditions="a TxDefaultProfile is installed",
    assertions=("the profile is still there after the reboot", "the station reports the profile it kept"),
    fault=FaultSpec(
        name="profiles_lost_on_reboot_21",
        description="Forgets every installed profile when it reboots.",
        expected_case="TC_K_13_CS",
        expected_check="the profile is still there after the reboot",
        station_switch="profiles_lost_on_reboot",
    ),
)
async def tc_k_13_cs_21(ctx: CaseContext) -> None:
    await run_k_13_cs(ctx)
    check_station_payloads(ctx, "tc_k_13_cs_21")


@case21(    id="TC_K_28_CS",
    block=BLOCK,
    title="Set Charging Profile - TxDefaultProfile with transaction ongoing",
    purpose="A TxDefaultProfile installed while a transaction runs is accepted and the running charge "
            "follows it.",
    requirements="K01.FR.02",
    preconditions="a transaction is running on the EVSE",
    assertions=(
        "the profile is accepted while the transaction runs",
        "the schedule lasts the requested 300 seconds",
        "the running transaction follows the new profile",
    ),
    fault=FaultSpec(
        name="profile_ignored_for_running_transaction_21",
        description="Accepts a TxDefaultProfile during a transaction and leaves the running charge on its old limit.",
        expected_case="TC_K_28_CS",
        expected_check="the running transaction follows the new profile",
        station_switch="profile_ignored_for_running_transaction",
    ),
)
async def tc_k_28_cs_21(ctx: CaseContext) -> None:
    await run_k_28_cs(ctx)
    check_station_payloads(ctx, "tc_k_28_cs_21")


@case21(
    id="TC_K_53_CS",
    block=BLOCK,
    title="Charging with load leveling based on High Level Communication - Success",
    purpose="The EV's charging needs reach the CSMS, and the profile the CSMS sets reaches the EV as a schedule.",
    requirements="K15.FR.01, K15.FR.06, K15.FR.09, K15.FR.10",
    preconditions="EVConnectedPreSession, Authorized15118",
    assertions=(
        "the CSMS accepts the charging needs",
        "the charging needs name AC or DC parameters",
        "SetChargingProfileResponse status is Accepted",
        "a NotifyEVChargingScheduleRequest follows the charging profile",
        "the schedule the EV is given stays within the limit the CSMS set",
        "the transaction reports chargingState Charging",
    ),
    fault=FaultSpec(
        name="no_schedule_after_tx_profile_21",
        description="Accepts a transaction profile and never hands the schedule to the EV.",
        expected_case="TC_K_53_CS",
        expected_check="K53: a NotifyEVChargingScheduleRequest follows the charging profile",
        station_switch="no_schedule_after_tx_profile",
    ),
    configure=lambda config: replace(
        config,
        variables={
            ("ISO15118Ctrlr", "PnCEnabled"): "true",
            ("ISO15118Ctrlr", "CentralContractValidationAllowed"): "false",
            ("TxCtrlr", "TxStartPoint"): "Authorized",
            ("SmartChargingCtrlr", "RateUnit"): "A",
        },
    ),
)
async def tc_k_53_cs(ctx: CaseContext) -> None:
    await run_k_53_cs(ctx)
    check_station_payloads(ctx, "tc_k_53_cs")


@case21(
    id="TC_K_54_CS",
    block=BLOCK,
    title="Charging with load leveling based on High Level Communication - No SASchedule (rejected)",
    purpose="A rejected charging-needs request still ends in the station charging within its own limit.",
    requirements="K15.FR.01, K17.FR.04",
    preconditions="EVConnectedPreSession, Authorized15118",
    assertions=(
        "the station reports the Rejected answer",
        "the NotifyEVChargingNeedsRequest names the EVSE",
        "the NotifyEVChargingScheduleRequest names the EVSE",
        "the transaction reports chargingState Charging",
    ),
    fault=FaultSpec(
        name="no_charging_after_rejected_needs_21",
        description="Never starts charging after the CSMS rejects the EV's charging needs.",
        expected_case="TC_K_54_CS",
        expected_check="K54: the transaction reports chargingState Charging",
        station_switch="no_charging_after_rejected_needs",
    ),
    configure=lambda config: replace(
        config,
        variables={
            ("ISO15118Ctrlr", "PnCEnabled"): "true",
            ("ISO15118Ctrlr", "CentralContractValidationAllowed"): "false",
            ("TxCtrlr", "TxStartPoint"): "Authorized",
            ("SmartChargingCtrlr", "RateUnit"): "A",
        },
    ),
)
async def tc_k_54_cs(ctx: CaseContext) -> None:
    await run_k_54_cs(ctx)
    check_station_payloads(ctx, "tc_k_54_cs")


@case21(
    id="TC_K_57_CS",
    block=BLOCK,
    title="Renegotiating a Charging Schedule - Initiated by EV",
    purpose="The EV's new charging needs reach the CSMS and the renegotiated profile reaches the EV.",
    requirements="K17.FR.01, K17.FR.06, K17.FR.09, K17.FR.10",
    preconditions="EVConnectedPreSession, Authorized15118, EnergyTransferStarted",
    assertions=(
        "a NotifyEVChargingNeedsRequest carries the new needs",
        "SetChargingProfileResponse status is Accepted",
        "a NotifyEVChargingScheduleRequest carries the renegotiated schedule",
        "the renegotiated schedule stays within the limit the CSMS set",
    ),
    fault=FaultSpec(
        name="renegotiation_not_forwarded_21",
        description="Keeps the EV's renegotiation to itself instead of asking the CSMS for a new schedule.",
        expected_case="TC_K_57_CS",
        expected_check="K57: a NotifyEVChargingNeedsRequest carries the new needs",
        station_switch="renegotiation_not_forwarded",
    ),
    configure=lambda config: replace(
        config,
        variables={
            ("ISO15118Ctrlr", "PnCEnabled"): "true",
            ("ISO15118Ctrlr", "CentralContractValidationAllowed"): "false",
            ("TxCtrlr", "TxStartPoint"): "Authorized",
            ("SmartChargingCtrlr", "RateUnit"): "A",
        },
    ),
)
async def tc_k_57_cs(ctx: CaseContext) -> None:
    await run_k_57_cs(ctx)
    check_station_payloads(ctx, "tc_k_57_cs")


@case21(
    id="TC_K_58_CS",
    block=BLOCK,
    title="Renegotiating a Charging Schedule - Initiated by CSMS",
    purpose="A transaction profile the CSMS sets mid-session reaches the EV as a schedule inside its limit.",
    requirements="K17.FR.01, K17.FR.06, K17.FR.09, K17.FR.10",
    preconditions="EVConnectedPreSession, Authorized15118, EnergyTransferStarted",
    assertions=(
        "SetChargingProfileResponse status is Accepted",
        "a NotifyEVChargingScheduleRequest follows the charging profile",
        "the schedule keeps the profile's charging rate unit",
        "the schedule starts at period 0 and stays within the profile limit",
    ),
    fault=FaultSpec(
        name="no_schedule_after_csms_renegotiation_21",
        description="Accepts a transaction profile mid-session and never hands the new schedule to the EV.",
        expected_case="TC_K_58_CS",
        expected_check="K58: a NotifyEVChargingScheduleRequest follows the charging profile",
        station_switch="no_schedule_after_tx_profile",
    ),
    configure=lambda config: replace(
        config,
        variables={
            ("ISO15118Ctrlr", "PnCEnabled"): "true",
            ("ISO15118Ctrlr", "CentralContractValidationAllowed"): "false",
            ("TxCtrlr", "TxStartPoint"): "Authorized",
            ("SmartChargingCtrlr", "RateUnit"): "A",
        },
    ),
)
async def tc_k_58_cs(ctx: CaseContext) -> None:
    await run_k_58_cs(ctx)
    check_station_payloads(ctx, "tc_k_58_cs")


@case21(
    id="TC_K_56_CS",
    block=BLOCK,
    title="Charging with load leveling based on High Level Communication - Offline",
    purpose="Offline the station charges within its own stored profile and reports the state when it reconnects.",
    requirements="K15.FR.15, K17.FR.15",
    preconditions="EVConnectedPreSession, Authorized15118, a TxDefaultProfile in memory",
    assertions=(
        "the station is offline",
        "the NotifyEVChargingScheduleRequest names the EVSE",
        "the transaction reports chargingState Charging, offline",
    ),
    fault=FaultSpec(
        name="no_offline_schedule_after_needs_21",
        description="Never starts charging when the EV's charging needs cannot reach the CSMS.",
        expected_case="TC_K_56_CS",
        expected_check="K56: the transaction reports chargingState Charging, offline",
        station_switch="no_offline_schedule_after_needs",
    ),
    configure=lambda config: replace(
        config,
        variables={
            ("ISO15118Ctrlr", "PnCEnabled"): "true",
            ("ISO15118Ctrlr", "CentralContractValidationAllowed"): "false",
            ("TxCtrlr", "TxStartPoint"): "Authorized",
            ("SmartChargingCtrlr", "RateUnit"): "A",
            ("OCPPCommCtrlr", "RetryBackOffWaitMinimum"): "1",
            ("OCPPCommCtrlr", "OfflineThreshold"): "60",
        },
    ),
)
async def tc_k_56_cs(ctx: CaseContext) -> None:
    await run_k_56_cs(ctx)
    check_station_payloads(ctx, "tc_k_56_cs")


@case21(
    id="TC_K_105_CS",
    block="K",
    title="Set Charging Profile - ChargingStationMaxProfile persistent over reboot",
    purpose="A ChargingStationMaxProfile the CSMS installed is still there after the station reboots.",
    requirements="K01.FR.27",
    assertions=(
        "SetChargingProfileResponse status is Accepted",
        "GetChargingProfiles reports the profile after the reboot",
    ),
    fault=FaultSpec(
        name="charging_profile_max_lost_on_reboot_21",
        description="Keeps charging profiles in volatile memory and loses the station maximum on a reboot.",
        expected_case="TC_K_105_CS",
        expected_check="K105: GetChargingProfiles reports the profile after the reboot",
        station_switch="charging_profile_max_lost_on_reboot",
    ),
)
async def tc_k_105_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await ctx.send(
        "SetChargingProfile",
        {
            "evseId": 0,
            "chargingProfile": {
                "id": 105,
                "stackLevel": 0,
                "chargingProfilePurpose": "ChargingStationMaxProfile",
                "chargingProfileKind": "Absolute",
                "chargingSchedule": [{
                    "id": 1,
                    "chargingRateUnit": "A",
                    "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 32.0, "numberPhases": 3}],
                }],
            },
        },
    )
    ctx.check_equal("K105: SetChargingProfileResponse status is Accepted", response.get("status"), "Accepted")
    await common.booted(ctx)
    report = await ctx.send(
        "GetChargingProfiles",
        {"requestId": 10501, "chargingProfile": {"chargingProfilePurpose": "ChargingStationMaxProfile"}},
    )
    ctx.check_equal(
        "K105: GetChargingProfiles reports the profile after the reboot", report.get("status"), "Accepted"
    )
    check_station_payloads(ctx, "tc_k_105_cs_21")


@case21(
    id="TC_K_100_CS",
    block="K",
    title="Set Charging Profile - maxOfflineDuration",
    purpose=(
        "A profile that may not outlive an offline period stops applying once the station has been "
        "offline longer than its maxOfflineDuration, and the profile below it takes over."
    ),
    requirements="K01.FR.101, K01.FR.102, K01.FR.103",
    assertions=(
        "both profiles are accepted",
        "the profile with maxOfflineDuration applies while the station has not been offline too long",
        "it stops applying once the offline period passed maxOfflineDuration",
        "a profile set again after the reconnect applies",
    ),
    fault=FaultSpec(
        name="max_offline_duration_ignored_21",
        description="Keeps using a profile after the station was offline longer than its maxOfflineDuration.",
        expected_case="TC_K_100_CS",
        expected_check="K100: it stops applying once the offline period passed maxOfflineDuration",
        station_switch="max_offline_duration_ignored",
    ),
    notes=(
        "The document's own numbers (7, 6, 8, 6) assume its configured limits. The limits here are chosen so "
        "the property the case is about is visible in a composite schedule that takes the lowest limit of the "
        "valid profiles: the profile with maxOfflineDuration carries the lower limit while it is valid, so its "
        "expiry raises the composite. The offline period is the station's own measure, from the connection loss "
        "to the reconnect."
    ),
)
async def tc_k_100_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    listener = ctx.csms.listeners[0]

    def profile(profile_id: int, stack_level: int, limit: float, max_offline: int | None = None) -> dict:
        payload = {
            "id": profile_id,
            "stackLevel": stack_level,
            "chargingProfilePurpose": "TxDefaultProfile",
            "chargingProfileKind": "Absolute",
            "chargingSchedule": [{
                "id": 1,
                "chargingRateUnit": "A",
                "chargingSchedulePeriod": [{"startPeriod": 0, "limit": limit, "numberPhases": 3}],
            }],
        }
        if max_offline is not None:
            payload["maxOfflineDuration"] = max_offline
            payload["invalidAfterOfflineDuration"] = True
        return payload

    async def set_profile(payload: dict, label: str) -> None:
        response = await ctx.send("SetChargingProfile", {"evseId": 0, "chargingProfile": payload})
        ctx.check_equal(f"K100: {label} is accepted", response.get("status"), "Accepted")

    async def limit_now() -> float | None:
        response = await ctx.send(
            "GetCompositeSchedule", {"evseId": ctx.cp.cfg.evse_id, "duration": 900, "chargingRateUnit": "A"}
        )
        schedule = response.get("schedule") or {}
        periods = schedule.get("chargingSchedulePeriod") or []
        return periods[0].get("limit") if periods else None

    async def offline_for(seconds: float) -> None:
        before = ctx.csms.connection_count
        await ctx.csms.go_away(listener)
        await ctx.settle(0.2)
        ctx.check(f"K100: the station is offline ({seconds}s)", not ctx.cp.online, f"online={ctx.cp.online}")
        waited = 0.0
        while waited < seconds:
            await ctx.settle(0.2)
            waited += 0.2
        await ctx.csms.come_back(listener)
        try:
            await ctx.csms.wait_for_cp(timeout=10.0, after=before)
        except Exception:  # noqa: BLE001
            pass
        await ctx.settle(0.5)

    await set_profile(profile(1, 0, 10.0), "the profile without maxOfflineDuration")
    await set_profile(profile(2, 1, 6.0, max_offline=2), "the profile with maxOfflineDuration")
    await common.energy_transfer_started(ctx)
    await offline_for(0.4)
    ctx.check_equal(
        "K100: the profile with maxOfflineDuration applies while the station has not been offline too long",
        await limit_now(),
        6.0,
    )
    await offline_for(2.4)
    ctx.check_equal(
        "K100: it stops applying once the offline period passed maxOfflineDuration",
        await limit_now(),
        10.0,
    )
    await set_profile(profile(2, 1, 4.0, max_offline=2), "the refreshed profile with maxOfflineDuration")
    ctx.check_equal("K100: a profile set again after the reconnect applies", await limit_now(), 4.0)
    check_station_payloads(ctx, "tc_k_100_cs_21")


@case21(
    id="TC_K_52_CS",
    block=BLOCK,
    title="EMS Control - Set / Update External Charging Limit - ChargingStationExternalConstraints in report",
    purpose=(
        "A charging limit that an external energy management system put on the station is reported "
        "back as a profile with purpose ChargingStationExternalConstraints."
    ),
    requirements="K12.FR.05",
    preconditions="an external charging limit has been submitted to the station",
    assertions=(
        "GetChargingProfilesResponse status is Accepted",
        "the report carries the request id of the request",
        "at least one ChargingStationExternalConstraints profile is reported",
    ),
    fault=FaultSpec(
        name="external_constraints_not_reported_21",
        description="Holds an external charging limit but leaves it out of the profile report.",
        expected_case="TC_K_52_CS",
        expected_check="K52: at least one ChargingStationExternalConstraints profile is reported",
        station_switch="external_constraints_not_reported",
    ),
    notes=(
        "The case's memory state is a limit an external system submitted. It is prepared through the "
        "station's own interface for an external constraint, which is the same door an energy management "
        "system uses; the report itself is the station's, not the case's."
    ),
)
async def tc_k_52_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    ctx.cp.install_external_constraint(52, 10.0, evse_id=ctx.cp.cfg.evse_id)
    response = await ctx.send(
        "GetChargingProfiles",
        {
            "requestId": 5201,
            "chargingProfile": {"chargingProfilePurpose": "ChargingStationExternalConstraints"},
        },
    )
    ctx.check_equal("K52: GetChargingProfilesResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.3)
    reports = [frame.payload or {} for frame in ctx.cp_calls("ReportChargingProfiles")]
    ctx.check("K52: a ReportChargingProfilesRequest was sent", bool(reports), "no report was sent")
    if reports:
        ctx.check_equal(
            "K52: the report carries the request id of the request", reports[0].get("requestId"), 5201
        )
    purposes = [
        profile.get("chargingProfilePurpose")
        for report in reports
        for profile in (report.get("chargingProfile") or [])
    ]
    ctx.check(
        "K52: at least one ChargingStationExternalConstraints profile is reported",
        "ChargingStationExternalConstraints" in purposes,
        f"purposes={purposes}",
    )
    check_station_payloads(ctx, "tc_k_52_cs_21")


def _priority_profile(profile_id: int, evse_id: int, **extra) -> dict:
    period = {"startPeriod": 0, "limit": 6.0, "numberPhases": 3}
    period.update(extra.pop("period", {}))
    schedule = {
        "id": profile_id,
        "chargingRateUnit": "A",
        "chargingSchedulePeriod": [period],
    }
    schedule.update(extra.pop("schedule", {}))
    profile = {
        "id": profile_id,
        "stackLevel": 0,
        "chargingProfilePurpose": "PriorityCharging",
        "chargingProfileKind": "Absolute",
        "chargingSchedule": _schedules(schedule),
    }
    profile.update(extra)
    return {"evseId": evse_id, "chargingProfile": profile}


@case21(
    id="TC_K_104_CS",
    block=BLOCK,
    title="Set Charging Profile - PriorityCharging",
    purpose=(
        "A priority profile that carries a duration, or that asks for anything other than charging, "
        "is refused as an invalid schedule."
    ),
    requirements="K01.FR.70, K01.FR.71",
    preconditions="SmartChargingCtrlr.SupportedAdditionalPurposes contains PriorityCharging",
    assertions=(
        "a station-wide priority profile with a duration is rejected",
        "the rejection names an invalid schedule",
        "a priority profile whose period leaves charging-only is rejected",
        "that rejection names an invalid schedule too",
    ),
    fault=FaultSpec(
        name="priority_profile_accepted_21",
        description="Takes any priority profile, including one with a duration or with a discharging period.",
        expected_case="TC_K_104_CS",
        expected_check="K104: a station-wide priority profile with a duration is rejected",
        station_switch="priority_profile_accepted",
    ),
    notes=(
        "The document requires Rejected/InvalidSchedule for both requests without stating the rule that "
        "makes them invalid. The station refuses exactly the two things that separate these profiles from "
        "the priority profiles the document accepts elsewhere: a duration, and a period that is not "
        "ChargingOnly. Both refusals are the station's, so the case would see a station that accepts them."
    ),
)
async def tc_k_104_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    with_duration = await ctx.send(
        "SetChargingProfile",
        _priority_profile(1041, 0, schedule={"duration": 3600}),
    )
    ctx.check_equal(
        "K104: a station-wide priority profile with a duration is rejected",
        with_duration.get("status"),
        "Rejected",
    )
    ctx.check_equal(
        "K104: the rejection names an invalid schedule",
        (with_duration.get("statusInfo") or {}).get("reasonCode"),
        "InvalidSchedule",
    )
    discharging = await ctx.send(
        "SetChargingProfile",
        _priority_profile(1042, ctx.cp.cfg.evse_id, period={"operationMode": "Idle"}),
    )
    ctx.check_equal(
        "K104: a priority profile whose period leaves charging-only is rejected",
        discharging.get("status"),
        "Rejected",
    )
    ctx.check_equal(
        "K104: that rejection names an invalid schedule too",
        (discharging.get("statusInfo") or {}).get("reasonCode"),
        "InvalidSchedule",
    )
    check_station_payloads(ctx, "tc_k_104_cs_21")


def _delay_profile(profile_id: int, purpose: str, delay: int) -> dict:
    return {
        "evseId": 0,
        "chargingProfile": {
            "id": profile_id,
            "stackLevel": 0,
            "chargingProfilePurpose": purpose,
            "chargingProfileKind": "Absolute",
            "chargingSchedule": [{
                "id": profile_id,
                "chargingRateUnit": "A",
                "randomizedDelay": delay,
                "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 6.0, "numberPhases": 3}],
            }],
        },
    }


@case21(
    id="TC_K_107_CS",
    block=BLOCK,
    title="Set Charging Profile - randomizedDelay - validations",
    purpose=(
        "A randomized delay is accepted where a transaction follows the schedule and refused on the "
        "purposes no transaction follows."
    ),
    requirements="K01.FR.95",
    preconditions="SmartChargingCtrlr.SupportsFeature[RandomizedDelay] is true",
    assertions=(
        "a station maximum profile with a randomized delay is rejected",
        "the same profile without a delay is accepted",
        "a priority profile with a randomized delay is rejected",
        "the same priority profile without a delay is accepted",
        "a local generation profile with a randomized delay is rejected",
        "the same local generation profile without a delay is accepted",
    ),
    fault=FaultSpec(
        name="randomized_delay_any_purpose_21",
        description="Accepts a randomized delay on every purpose, including the ones no transaction follows.",
        expected_case="TC_K_107_CS",
        expected_check="K107: a station maximum profile with a randomized delay is rejected",
        station_switch="randomized_delay_any_purpose",
    ),
)
async def tc_k_107_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    pairs = (
        ("ChargingStationMaxProfile", 1071, 1072, "station maximum"),
        ("PriorityCharging", 1073, 1074, "priority"),
        ("LocalGeneration", 1075, 1076, "local generation"),
    )
    for purpose, delayed_id, plain_id, label in pairs:
        delayed = await ctx.send("SetChargingProfile", _delay_profile(delayed_id, purpose, 900))
        ctx.check_equal(
            f"K107: a {label} profile with a randomized delay is rejected",
            delayed.get("status"),
            "Rejected",
        )
        ctx.check_equal(
            f"K107: the {label} rejection names an invalid schedule",
            (delayed.get("statusInfo") or {}).get("reasonCode"),
            "InvalidSchedule",
        )
        plain = await ctx.send("SetChargingProfile", _delay_profile(plain_id, purpose, 0))
        ctx.check_equal(
            f"K107: the same {label} profile without a delay is accepted",
            plain.get("status"),
            "Accepted",
        )
    check_station_payloads(ctx, "tc_k_107_cs_21")


def _constraint_band(band: str):
    return lambda config: replace(
        config, variables={("SmartChargingCtrlr", "MaxExternalConstraintsId"): band}
    )


@case21(
    id="TC_K_109_CS",
    block=BLOCK,
    title="EMS Control - Set Charging Profile - MaxExternalConstraintsId",
    purpose=(
        "With an id band reserved for its own external constraints, the station reports the constraint it "
        "generated inside that band."
    ),
    requirements="K01.FR.81",
    preconditions="SmartChargingCtrlr.MaxExternalConstraintsId is 10",
    assertions=(
        "GetChargingProfilesResponse status is Accepted",
        "the report carries the request id of the request",
        "every reported profile is an external constraint",
        "every reported constraint id is inside the reserved band",
    ),
    fault=FaultSpec(
        name="station_constraint_id_outside_band_21",
        description="Numbers its own external constraint above the band it reserved for them.",
        expected_case="TC_K_109_CS",
        expected_check="K109: every reported constraint id is inside the reserved band",
        station_switch="station_constraint_id_outside_band",
    ),
    configure=_constraint_band("10"),
    notes=(
        "The station generates one external-constraint profile at start-up when a band is configured, which "
        "is the prerequisite the document states. The band comes from the device model, so a station that "
        "reserves no ids generates nothing."
    ),
)
async def tc_k_109_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await ctx.send(
        "GetChargingProfiles",
        {
            "requestId": 10901,
            "chargingProfile": {"chargingProfilePurpose": "ChargingStationExternalConstraints"},
        },
    )
    ctx.check_equal("K109: GetChargingProfilesResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.3)
    reports = [frame.payload or {} for frame in ctx.cp_calls("ReportChargingProfiles")]
    ctx.check("K109: a ReportChargingProfilesRequest was sent", bool(reports), "no report was sent")
    if reports:
        ctx.check_equal(
            "K109: the report carries the request id of the request", reports[0].get("requestId"), 10901
        )
    profiles = [profile for report in reports for profile in (report.get("chargingProfile") or [])]
    ctx.check("K109: at least one constraint is reported", bool(profiles), "the report carried no profile")
    purposes = {profile.get("chargingProfilePurpose") for profile in profiles}
    ctx.check_equal(
        "K109: every reported profile is an external constraint",
        purposes,
        {"ChargingStationExternalConstraints"},
    )
    ids = [profile.get("id") for profile in profiles]
    ctx.check(
        "K109: every reported constraint id is inside the reserved band",
        all(isinstance(profile_id, int) and 0 < profile_id <= 10 for profile_id in ids),
        f"ids={ids}",
    )
    check_station_payloads(ctx, "tc_k_109_cs_21")


@case21(
    id="TC_K_110_CS",
    block=BLOCK,
    title="EMS Control - Set Charging Profile - MaxExternalConstraintsId - validations",
    purpose=(
        "A profile id inside the band the station reserved for its own external constraints is refused as an "
        "invalid profile id, and one above the band is accepted."
    ),
    requirements="K01.FR.81",
    preconditions="SmartChargingCtrlr.MaxExternalConstraintsId is 99",
    assertions=(
        "a profile at the top of the reserved band is rejected",
        "the rejection names an invalid profile id",
        "a profile inside the reserved band is rejected too",
        "that rejection names an invalid profile id as well",
        "a profile id above the band is accepted",
    ),
    fault=FaultSpec(
        name="external_constraint_id_band_ignored_21",
        description="Takes a charging profile numbered inside the band it reserved for its own constraints.",
        expected_case="TC_K_110_CS",
        expected_check="K110: a profile at the top of the reserved band is rejected",
        station_switch="external_constraint_id_band_ignored",
    ),
    configure=_constraint_band("99"),
)
async def tc_k_110_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)

    def profile(profile_id: int) -> dict:
        return {
            "evseId": 0,
            "chargingProfile": {
                "id": profile_id,
                "stackLevel": 0,
                "chargingProfilePurpose": "TxDefaultProfile",
                "chargingProfileKind": "Absolute",
                "chargingSchedule": [{
                    "id": 1,
                    "chargingRateUnit": "A",
                    "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 6.0, "numberPhases": 3}],
                }],
            },
        }

    at_top = await ctx.send("SetChargingProfile", profile(99))
    ctx.check_equal(
        "K110: a profile at the top of the reserved band is rejected", at_top.get("status"), "Rejected"
    )
    ctx.check_equal(
        "K110: the rejection names an invalid profile id",
        (at_top.get("statusInfo") or {}).get("reasonCode"),
        "InvalidProfileId",
    )
    inside = await ctx.send("SetChargingProfile", profile(50))
    ctx.check_equal("K110: a profile inside the reserved band is rejected too", inside.get("status"), "Rejected")
    ctx.check_equal(
        "K110: that rejection names an invalid profile id as well",
        (inside.get("statusInfo") or {}).get("reasonCode"),
        "InvalidProfileId",
    )
    above = await ctx.send("SetChargingProfile", profile(100))
    ctx.check_equal("K110: a profile id above the band is accepted", above.get("status"), "Accepted")
    check_station_payloads(ctx, "tc_k_110_cs_21")


@case21(
    id="TC_K_102_CS",
    block=BLOCK,
    title="Set Charging Profile - limitAtSoc",
    purpose=(
        "A schedule that names a limitAtSoc caps the charge once the EV reaches that state of charge and "
        "lifts the cap again when it drops back below it."
    ),
    requirements="K01.FR.100",
    preconditions="the station receives the EV's state of charge, SmartChargingCtrlr.SupportsFeature[LimitAtSoC]",
    assertions=(
        "the profile with a limitAtSoc is accepted",
        "the composite schedule keeps the profile's limit while the SoC is below the threshold",
        "the limit drops to the one the limitAtSoc names once the EV reaches it",
        "the higher limit comes back when the SoC drops below the threshold again",
    ),
    fault=FaultSpec(
        name="soc_limit_ignored_21",
        description="Accepts a limitAtSoc schedule and keeps charging at the uncapped limit above that SoC.",
        expected_case="TC_K_102_CS",
        expected_check="K102: the limit drops to the one the limitAtSoc names once the EV reaches it",
        station_switch="soc_limit_ignored",
    ),
    notes=(
        "The EV's state of charge is the station's own input, set here through the station's SoC interface, "
        "which is the same value the station reports in its meter values. The document's 8 and 6 assume its "
        "limit multiplier; here the two limits are the ones the request carries."
    ),
)
async def tc_k_102_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await ctx.send(
        "SetChargingProfile",
        {
            "evseId": 0,
            "chargingProfile": {
                "id": 1021,
                "stackLevel": 0,
                "chargingProfilePurpose": "TxDefaultProfile",
                "chargingProfileKind": "Absolute",
                "chargingSchedule": [{
                    "id": 1,
                    "chargingRateUnit": "A",
                    "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 8.0, "numberPhases": 3}],
                    "limitAtSoC": {"soc": 60, "limit": 6.0},
                }],
            },
        },
    )
    ctx.check_equal("K102: the profile with a limitAtSoc is accepted", response.get("status"), "Accepted")
    await common.energy_transfer_started(ctx)

    async def composite() -> tuple[float | None, float | None, str | None]:
        answer = await ctx.send(
            "GetCompositeSchedule",
            {"evseId": ctx.cp.cfg.evse_id, "duration": 900, "chargingRateUnit": "A"},
        )
        schedule = answer.get("schedule") or {}
        periods = schedule.get("chargingSchedulePeriod") or []
        first = periods[0] if periods else {}
        return first.get("limit"), first.get("startPeriod"), schedule.get("chargingRateUnit")

    ctx.cp.set_ev_soc(40)
    limit, start, unit = await composite()
    ctx.check_equal("K102: the composite schedule keeps the profile's limit while the SoC is below the threshold", limit, 8.0)
    ctx.check_equal("K102: the schedule starts at period 0", start, 0)
    ctx.check_equal("K102: the schedule keeps the profile's charging rate unit", unit, "A")
    ctx.cp.set_ev_soc(60)
    limit, _start, _unit = await composite()
    ctx.check_equal("K102: the limit drops to the one the limitAtSoc names once the EV reaches it", limit, 6.0)
    ctx.cp.set_ev_soc(40)
    limit, _start, _unit = await composite()
    ctx.check_equal("K102: the higher limit comes back when the SoC drops below the threshold again", limit, 8.0)
    check_station_payloads(ctx, "tc_k_102_cs_21")


@case21(
    id="TC_K_103_CS",
    block=BLOCK,
    title="Set Charging Profile - Local time - TimeOffset",
    purpose=(
        "A schedule whose start is a local time is turned into the Zulu instant that local time names, using "
        "the time offset the CSMS set."
    ),
    requirements="K01.FR.90",
    preconditions="SmartChargingCtrlr.SupportsFeature[UseLocalTime], ClockCtrlr.TimeOffset is present",
    assertions=(
        "SetVariables accepts the time offset and names the component and variable it set",
        "the local-time profile is accepted",
        "the profile the station reports carries the Zulu instant the local start named",
        "the converted start is the local time minus the offset",
        "the composite schedule answers with a start at the current time",
    ),
    fault=FaultSpec(
        name="local_time_not_converted_21",
        description="Keeps a local-time schedule start as the CSMS wrote it instead of converting it to Zulu.",
        expected_case="TC_K_103_CS",
        expected_check="K103: the converted start is the local time minus the offset",
        station_switch="local_time_not_converted",
    ),
    notes=(
        "The document's own note says one of its validations is incorrect: the composite schedule it asks for "
        "always starts at the current dateTime, so the converted start cannot be read there. The conversion is "
        "read from the profile the station reports instead, which is the same instant the document computes. "
        "The check allows a minute either way, because the request names the start relative to the clock."
    ),
)
async def tc_k_103_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    variables = await ctx.send(
        "SetVariables",
        {
            "setVariableData": [
                {
                    "attributeType": "Actual",
                    "attributeValue": "+02:00",
                    "component": {"name": "ClockCtrlr"},
                    "variable": {"name": "TimeOffset"},
                },
                {
                    "attributeType": "Actual",
                    "attributeValue": "",
                    "component": {"name": "ClockCtrlr"},
                    "variable": {"name": "TimeZone"},
                },
            ]
        },
    )
    results = variables.get("setVariableResult") or [{}]
    first = results[0]
    ctx.check_equal("K103: SetVariables accepts the time offset and names the component and variable it set", first.get("attributeStatus"), "Accepted")
    ctx.check_equal("K103: the variable set is the clock's time offset", (first.get("component") or {}).get("name"), "ClockCtrlr")
    ctx.check_equal("K103: the variable set is TimeOffset", (first.get("variable") or {}).get("name"), "TimeOffset")

    local_start = (datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=2, minutes=10)).replace(tzinfo=timezone(timedelta(hours=2)))
    profile = await ctx.send(
        "SetChargingProfile",
        {
            "evseId": 0,
            "chargingProfile": {
                "id": 1031,
                "stackLevel": 0,
                "chargingProfilePurpose": "TxDefaultProfile",
                "chargingProfileKind": "Absolute",
                "chargingSchedule": [{
                    "id": 1,
                    "useLocalTime": True,
                    "startSchedule": local_start.isoformat(timespec="seconds"),
                    "chargingRateUnit": "A",
                    "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 6.0, "numberPhases": 3}],
                }],
            },
        },
    )
    ctx.check_equal("K103: the local-time profile is accepted", profile.get("status"), "Accepted")
    await ctx.settle(0.2)
    reports = [frame.payload or {} for frame in ctx.cp_calls("ReportChargingProfiles")]
    if not reports:
        request = await ctx.send(
            "GetChargingProfiles",
            {"requestId": 10301, "chargingProfile": {"chargingProfileId": [1031]}},
        )
        ctx.check_equal("K103: the profile can be read back", request.get("status"), "Accepted")
        await ctx.settle(0.3)
        reports = [frame.payload or {} for frame in ctx.cp_calls("ReportChargingProfiles")]
    starts = [
        _schedule(item).get("startSchedule")
        for report in reports
        for item in (report.get("chargingProfile") or [])
        if item.get("id") == 1031
    ]
    ctx.check("K103: the profile the station reports carries the Zulu instant the local start named", bool(starts), "no profile 1031 was reported")
    if starts:
        try:
            reported = datetime.fromisoformat(str(starts[0]).replace("Z", "+00:00"))
        except ValueError:
            reported = None
        expected = datetime.now(timezone.utc) + timedelta(minutes=10)
        # The offset is not enough: a station that keeps the local start and its +02:00 names
        # the same instant, so comparing instants alone cannot see whether it converted
        # anything. The converted start is the Zulu one, which is what "minus the offset" means.
        converted = (
            reported is not None
            and reported.tzinfo is not None
            and reported.utcoffset() == timedelta(0)
        )
        ctx.check(
            "K103: the converted start is the local time minus the offset",
            converted and abs((reported - expected).total_seconds()) < 60,
            f"reported={starts[0]} expected about {expected.isoformat()}",
        )
    composite = await ctx.send(
        "GetCompositeSchedule", {"evseId": 0, "duration": 900, "chargingRateUnit": "A"}
    )
    schedule = composite.get("schedule") or {}
    ctx.check_equal("K103: the composite schedule answers with a start at the current time", composite.get("status"), "Accepted")
    ctx.check("K103: the composite schedule carries periods", bool(schedule.get("chargingSchedulePeriod")), f"schedule={schedule}")
    check_station_payloads(ctx, "tc_k_103_cs_21")


@case21(
    id="TC_K_118_CS",
    block=BLOCK,
    title="Priority Charging - Requesting priority charging remotely",
    purpose=(
        "The CSMS asks a running transaction for priority charging: an unknown transaction and a transaction "
        "without a priority profile are refused, and a real activation reaches the CSMS as a notification."
    ),
    requirements="K21.FR.01, K21.FR.02, K21.FR.03, K21.FR.04, K21.FR.05, K21.FR.06, K21.FR.07, K21.FR.08, K21.FR.09",
    preconditions="EnergyTransferStarted",
    assertions=(
        "priority charging for an unknown transaction is rejected as a transaction not found",
        "a transaction without a priority profile has no profile to switch to",
        "the priority profile itself is accepted",
        "priority charging for the running transaction is accepted",
        "the station notifies the CSMS that priority charging is on",
        "turning it off again is accepted",
        "the station notifies the CSMS that priority charging is off",
    ),
    fault=FaultSpec(
        name="priority_charging_not_notified_21",
        description="Accepts a priority charging request and leaves the CSMS without the notification.",
        expected_case="TC_K_118_CS",
        expected_check="K118: the station notifies the CSMS that priority charging is on",
        station_switch="priority_charging_not_notified",
    ),
)
async def tc_k_118_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    transaction_id = None
    for transaction in ctx.cp.transactions.values():
        transaction_id = transaction.transaction_id
    ctx.check("K118: a transaction is running", transaction_id is not None, "no transaction")

    unknown = await ctx.send(
        "UsePriorityCharging", {"transactionId": "not-a-transaction", "activate": True}
    )
    ctx.check_equal(
        "K118: priority charging for an unknown transaction is rejected as a transaction not found",
        unknown.get("status"),
        "Rejected",
    )
    ctx.check_equal(
        "K118: the refusal names the missing transaction",
        (unknown.get("statusInfo") or {}).get("reasonCode"),
        "TxNotFound",
    )
    without_profile = await ctx.send(
        "UsePriorityCharging", {"transactionId": transaction_id, "activate": True}
    )
    ctx.check_equal(
        "K118: a transaction without a priority profile has no profile to switch to",
        without_profile.get("status"),
        "NoProfile",
    )
    profile = await ctx.send(
        "SetChargingProfile",
        {
            "evseId": 0,
            "chargingProfile": {
                "id": 1181,
                "stackLevel": 0,
                "chargingProfilePurpose": "PriorityCharging",
                "chargingProfileKind": "Absolute",
                "chargingSchedule": [{
                    "id": 1,
                    "chargingRateUnit": "A",
                    "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 6.0, "numberPhases": 3}],
                }],
            },
        },
    )
    ctx.check_equal("K118: the priority profile itself is accepted", profile.get("status"), "Accepted")
    on = await ctx.send("UsePriorityCharging", {"transactionId": transaction_id, "activate": True})
    ctx.check_equal("K118: priority charging for the running transaction is accepted", on.get("status"), "Accepted")
    await ctx.settle(0.3)
    notifications = [frame.payload or {} for frame in ctx.cp_calls("NotifyPriorityCharging")]
    activated = [item for item in notifications if item.get("activated") is True]
    ctx.check(
        "K118: the station notifies the CSMS that priority charging is on",
        any(item.get("transactionId") == transaction_id for item in activated),
        f"notifications={notifications}",
    )
    off = await ctx.send("UsePriorityCharging", {"transactionId": transaction_id, "activate": False})
    ctx.check_equal("K118: turning it off again is accepted", off.get("status"), "Accepted")
    await ctx.settle(0.3)
    notifications = [frame.payload or {} for frame in ctx.cp_calls("NotifyPriorityCharging")]
    ctx.check(
        "K118: the station notifies the CSMS that priority charging is off",
        any(item.get("activated") is False and item.get("transactionId") == transaction_id for item in notifications),
        f"notifications={notifications}",
    )
    check_station_payloads(ctx, "tc_k_118_cs_21")


@case21(
    id="TC_K_119_CS",
    block=BLOCK,
    title="Priority Charging - Requesting priority charging locally",
    purpose=(
        "A driver asking the station itself for priority charging is told when the station has no priority "
        "profile, and once one is installed the station notifies the CSMS and charges at the priority limit."
    ),
    requirements="K22.FR.01, K22.FR.02, K22.FR.03, K22.FR.04, K22.FR.05",
    preconditions="a TxDefaultProfile at stack level 1, EnergyTransferStarted",
    assertions=(
        "without a priority profile the station tells the driver it cannot do it",
        "the priority profile is accepted",
        "the station notifies the CSMS that priority charging is on",
        "the composite schedule charges at the priority limit",
        "the station notifies the CSMS that priority charging is off",
        "the composite schedule is back at the transaction default",
    ),
    fault=FaultSpec(
        name="priority_profile_not_applied_21",
        description="Switches priority charging on but keeps charging at the transaction default.",
        expected_case="TC_K_119_CS",
        expected_check="K119: the composite schedule charges at the priority limit",
        station_switch="priority_profile_not_applied",
    ),
    notes=(
        "The driver's request is the station's own local input, so the case calls the station the way its "
        "local interface does; the notifications and the schedule it checks are the station's own."
    ),
)
async def tc_k_119_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    default = await ctx.send(
        "SetChargingProfile",
        {
            "evseId": 0,
            "chargingProfile": {
                "id": 1191,
                "stackLevel": 1,
                "chargingProfilePurpose": "TxDefaultProfile",
                "chargingProfileKind": "Absolute",
                "chargingSchedule": [{
                    "id": 1,
                    "chargingRateUnit": "A",
                    "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 6.0, "numberPhases": 3}],
                }],
            },
        },
    )
    ctx.check_equal("K119: the transaction default is accepted", default.get("status"), "Accepted")
    await common.energy_transfer_started(ctx)
    accepted = await ctx.cp.request_priority_charging(True)
    ctx.check(
        "K119: without a priority profile the station tells the driver it cannot do it",
        accepted is False and bool(ctx.cp.driver_display.get("message")),
        f"accepted={accepted} display={ctx.cp.driver_display}",
    )
    profile = await ctx.send(
        "SetChargingProfile",
        {
            "evseId": 0,
            "chargingProfile": {
                "id": 1192,
                "stackLevel": 0,
                "chargingProfilePurpose": "PriorityCharging",
                "chargingProfileKind": "Absolute",
                "chargingSchedule": [{
                    "id": 1,
                    "chargingRateUnit": "A",
                    "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 10.0, "numberPhases": 3}],
                }],
            },
        },
    )
    ctx.check_equal("K119: the priority profile is accepted", profile.get("status"), "Accepted")
    await ctx.cp.request_priority_charging(True)
    await ctx.settle(0.3)
    notifications = [frame.payload or {} for frame in ctx.cp_calls("NotifyPriorityCharging")]
    ctx.check(
        "K119: the station notifies the CSMS that priority charging is on",
        any(item.get("activated") is True for item in notifications),
        f"notifications={notifications}",
    )

    async def limit_now() -> float | None:
        answer = await ctx.send(
            "GetCompositeSchedule",
            {"evseId": ctx.cp.cfg.evse_id, "duration": 60, "chargingRateUnit": "A"},
        )
        periods = ((answer.get("schedule") or {}).get("chargingSchedulePeriod")) or []
        return periods[0].get("limit") if periods else None

    ctx.check_equal("K119: the composite schedule charges at the priority limit", await limit_now(), 10.0)
    await ctx.cp.request_priority_charging(False)
    await ctx.settle(0.3)
    notifications = [frame.payload or {} for frame in ctx.cp_calls("NotifyPriorityCharging")]
    ctx.check(
        "K119: the station notifies the CSMS that priority charging is off",
        any(item.get("activated") is False for item in notifications),
        f"notifications={notifications}",
    )
    ctx.check_equal("K119: the composite schedule is back at the transaction default", await limit_now(), 6.0)
    check_station_payloads(ctx, "tc_k_119_cs_21")


def _reported_profile(ctx: CaseContext, request_id: int) -> dict:
    for frame in reversed(ctx.cp_calls("ReportChargingProfiles")):
        payload = frame.payload or {}
        if payload.get("requestId") != request_id:
            continue
        profiles = payload.get("chargingProfile") or []
        if profiles:
            return profiles[0]
    return {}


@case21(
    id="TC_K_121_CS",
    block=BLOCK,
    title="Charging Profile - Dynamic - Pull",
    purpose=(
        "A dynamic profile the CSMS installs makes the station ask for the current setpoint, and the profile "
        "it reports back carries that setpoint and the time it arrived."
    ),
    requirements="K24.FR.01, K24.FR.08",
    preconditions="SmartChargingCtrlr.SupportsFeature[DynamicProfiles] is true",
    assertions=(
        "the dynamic profile is accepted",
        "the station pulls the current setpoint for the dynamic profile",
        "the pull names the profile",
        "the reported profile carries the setpoint the CSMS sent",
        "the reported profile carries the time of the pull",
    ),
    fault=FaultSpec(
        name="dynamic_pull_skipped_21",
        description="Accepts a dynamic profile and never asks the CSMS for its current setpoint.",
        expected_case="TC_K_121_CS",
        expected_check="K121: the station pulls the current setpoint for the dynamic profile",
        station_switch="dynamic_pull_skipped",
    ),
)
async def tc_k_121_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    response = await ctx.send(
        "SetChargingProfile",
        {
            "evseId": ctx.cp.cfg.evse_id,
            "chargingProfile": {
                "id": 123,
                "stackLevel": 0,
                "chargingProfilePurpose": "TxProfile",
                "chargingProfileKind": "Relative",
                "transactionId": ctx.cp.transaction.transaction_id,
                "chargingSchedule": [{
                    "id": 123,
                    "chargingRateUnit": "A",
                    "chargingSchedulePeriod": [
                        {"startPeriod": 0, "limit": 10.0, "numberPhases": 3, "operationMode": "CentralSetpoint"}
                    ],
                }],
            },
        },
    )
    ctx.check_equal("K121: the dynamic profile is accepted", response.get("status"), "Accepted")
    await ctx.settle(0.4)
    pulls = [frame.payload or {} for frame in ctx.cp_calls("PullDynamicScheduleUpdate")]
    ctx.check(
        "K121: the station pulls the current setpoint for the dynamic profile",
        bool(pulls),
        "no PullDynamicScheduleUpdate was sent",
    )
    ctx.check_equal(
        "K121: the pull names the profile",
        pulls[-1].get("chargingProfileId") if pulls else None,
        123,
    )
    report = await ctx.send(
        "GetChargingProfiles", {"requestId": 12101, "chargingProfile": {"chargingProfileId": [123]}}
    )
    ctx.check_equal("K121: the profile is reported", report.get("status"), "Accepted")
    await ctx.settle(0.4)
    profile = _reported_profile(ctx, 12101)
    periods = _schedule(profile).get("chargingSchedulePeriod") or [{}]
    ctx.check_equal("K121: the reported profile carries the setpoint the CSMS sent", periods[0].get("limit"), 6.0)
    ctx.check("K121: the reported profile carries the time of the pull", bool(profile.get("dynUpdateTime")), f"profile={profile}")
    check_station_payloads(ctx, "tc_k_121_cs_21")


@case21(
    id="TC_K_122_CS",
    block=BLOCK,
    title="Dynamic charging profiles from CSMS - Push",
    purpose=(
        "A dynamic profile records when its limits were last set, and each schedule update the CSMS pushes "
        "moves that time forward and reaches the schedule the station reports."
    ),
    requirements="K28.FR.05, K28.FR.06, K28.FR.09, K28.FR.13, K28.FR.14",
    preconditions="SmartChargingCtrlr.SupportsFeature[DynamicProfiles] is true",
    assertions=(
        "both dynamic profiles are accepted",
        "the reported profile carries the time its limits were set",
        "the pushed schedule update is accepted",
        "the report after the update carries a newer time",
        "the composite schedule still answers",
    ),
    fault=FaultSpec(
        name="dyn_update_time_not_reported_k122_21",
        description="Applies a pushed schedule update without recording when its limits last changed.",
        expected_case="TC_K_122_CS",
        expected_check="K122: the report after the update carries a newer time",
        station_switch="dyn_update_time_not_reported",
    ),
)
async def tc_k_122_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)

    def dynamic_profile(profile_id: int, stack_level: int, limit: float, duration: int | None = None) -> dict:
        schedule = {
            "id": profile_id,
            "chargingRateUnit": "A",
            "chargingSchedulePeriod": [{"startPeriod": 0, "limit": limit, "numberPhases": 3}],
        }
        if duration is not None:
            schedule["duration"] = duration
        return {
            "evseId": 0,
            "chargingProfile": {
                "id": profile_id,
                "stackLevel": stack_level,
                "chargingProfilePurpose": "ChargingStationMaxProfile",
                "chargingProfileKind": "Dynamic",
                "chargingSchedule": _schedules(schedule),
            },
        }

    first = await ctx.send("SetChargingProfile", dynamic_profile(122, 0, 6.0))
    ctx.check_equal("K122: the station-wide dynamic profile is accepted", first.get("status"), "Accepted")
    second = await ctx.send("SetChargingProfile", dynamic_profile(123, 1, 8.0, duration=15))
    ctx.check_equal("K122: the second dynamic profile is accepted", second.get("status"), "Accepted")

    async def reported(request_id: int) -> dict:
        answer = await ctx.send(
            "GetChargingProfiles", {"requestId": request_id, "chargingProfile": {"chargingProfileId": [123]}}
        )
        ctx.check_equal(f"K122: GetChargingProfiles answers {answer.get('status')}", answer.get("status"), "Accepted")
        await ctx.settle(0.4)
        return _reported_profile(ctx, request_id)

    before = await reported(12201)
    ctx.check(
        "K122: the reported profile carries the time its limits were set",
        bool(before.get("dynUpdateTime")),
        f"profile={before}",
    )
    # The station records the time with one-second resolution, so the update has to land in
    # a later second for the two times to be told apart.
    await ctx.settle(1.1)
    update = await ctx.send(
        "UpdateDynamicSchedule", {"chargingProfileId": 123, "scheduleUpdate": {"limit": 8.0}}
    )
    ctx.check_equal("K122: the pushed schedule update is accepted", update.get("status"), "Accepted")
    after = await reported(12202)
    ctx.check(
        "K122: the report after the update carries a newer time",
        bool(after.get("dynUpdateTime")) and after.get("dynUpdateTime") != before.get("dynUpdateTime"),
        f"before={before.get('dynUpdateTime')} after={after.get('dynUpdateTime')}",
    )
    composite = await ctx.send(
        "GetCompositeSchedule", {"evseId": ctx.cp.cfg.evse_id, "duration": 900, "chargingRateUnit": "A"}
    )
    schedule = composite.get("schedule") or {}
    periods = schedule.get("chargingSchedulePeriod") or []
    ctx.check_equal("K122: the composite schedule still answers", composite.get("status"), "Accepted")
    ctx.check_equal("K122: the composite schedule keeps the charging rate unit", schedule.get("chargingRateUnit"), "A")
    ctx.check_equal("K122: the composite schedule starts at period 0", (periods[0] if periods else {}).get("startPeriod"), 0)
    check_station_payloads(ctx, "tc_k_122_cs_21")


@case21(
    id="TC_K_112_CS",
    block=BLOCK,
    title="Set Charging Profile - randomizedDelay - no transaction",
    purpose=(
        "While no transaction runs, the randomized delay plays no part in the composite schedule: the periods "
        "sit at the offsets the profile names."
    ),
    requirements="K01.FR.92, K01.FR.93",
    preconditions="SmartChargingCtrlr.SupportsFeature[RandomizedDelay] is true",
    assertions=(
        "the profile with a randomized delay is accepted",
        "the composite schedule lasts as long as the profile asks",
        "the first period starts at 0",
        "the second period sits at the offset the profile names",
        "the third period sits at the offset the profile names",
    ),
    fault=FaultSpec(
        name="randomized_delay_applied_without_transaction_21",
        description="Shifts the schedule by the randomized delay even though no transaction runs.",
        expected_case="TC_K_112_CS",
        expected_check="K112: the second period sits at the offset the profile names",
        station_switch="randomized_delay_applied_without_transaction",
    ),
    notes=(
        "The document states the offsets as 3600 - x, where x is the time between the request and the "
        "composite schedule. The check allows two seconds either side, so it holds whether the station "
        "measures the elapsed time or answers immediately."
    ),
)
async def tc_k_112_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await ctx.send(
        "SetChargingProfile",
        {
            "evseId": 0,
            "chargingProfile": {
                "id": 1121,
                "stackLevel": 0,
                "chargingProfilePurpose": "TxDefaultProfile",
                "chargingProfileKind": "Absolute",
                "chargingSchedule": [{
                    "id": 1,
                    "chargingRateUnit": "A",
                    "randomizedDelay": 600,
                    "startSchedule": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "duration": 8000,
                    "chargingSchedulePeriod": [
                        {"startPeriod": 0, "limit": 6.0, "numberPhases": 3},
                        {"startPeriod": 3600, "limit": 7.0, "numberPhases": 3},
                        {"startPeriod": 7200, "limit": 8.0, "numberPhases": 3},
                    ],
                }],
            },
        },
    )
    ctx.check_equal("K112: the profile with a randomized delay is accepted", response.get("status"), "Accepted")
    answer = await ctx.send(
        "GetCompositeSchedule",
        {"evseId": ctx.cp.cfg.evse_id, "duration": 8000, "chargingRateUnit": "A"},
    )
    ctx.check_equal("K112: the composite schedule is accepted", answer.get("status"), "Accepted")
    schedule = answer.get("schedule") or {}
    periods = schedule.get("chargingSchedulePeriod") or []
    ctx.check_equal("K112: the composite schedule lasts as long as the profile asks", schedule.get("duration"), 8000)
    ctx.check_equal("K112: the first period starts at 0", (periods[0] if periods else {}).get("startPeriod"), 0)
    ctx.check_equal("K112: the first period keeps the first limit", (periods[0] if periods else {}).get("limit"), 6.0)

    def offset(index: int) -> float | None:
        return periods[index].get("startPeriod") if len(periods) > index else None

    second = offset(1)
    ctx.check(
        "K112: the second period sits at the offset the profile names",
        second is not None and abs(second - 3600) <= 2,
        f"periods={periods}",
    )
    third = offset(2)
    ctx.check(
        "K112: the third period sits at the offset the profile names",
        third is not None and abs(third - 7200) <= 2,
        f"periods={periods}",
    )
    check_station_payloads(ctx, "tc_k_112_cs_21")


@case21(
    id="TC_K_123_CS",
    block=BLOCK,
    title="Charging Profile - Dynamic - Validations",
    purpose=(
        "A dynamic profile is one schedule with one period that starts at 0, an update interval belongs to a "
        "dynamic profile only, and a schedule that is not dynamic has no update to take."
    ),
    requirements="K24.FR.02, K24.FR.03",
    preconditions="SmartChargingCtrlr.SupportsFeature[DynamicProfiles] is true",
    assertions=(
        "a dynamic profile with two periods is rejected",
        "a dynamic profile with two schedules is rejected",
        "a dynamic profile whose period does not start at 0 is rejected",
        "an update interval on a relative profile is rejected",
        "a relative profile without an update interval is accepted",
        "an update for a schedule that is not dynamic is rejected",
    ),
    fault=FaultSpec(
        name="dynamic_profile_shape_accepted_21",
        description="Takes a dynamic profile with two periods instead of the one period it may carry.",
        expected_case="TC_K_123_CS",
        expected_check="K123: a dynamic profile with two periods is rejected",
        station_switch="dynamic_profile_shape_accepted",
    ),
)
async def tc_k_123_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)

    def payload(profile_id: int, **schedule_extra) -> dict:
        schedule = {
            "id": profile_id,
            "chargingRateUnit": "A",
            "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 8.0, "numberPhases": 3}],
        }
        schedule.update(schedule_extra.pop("schedule", {}))
        profile = {
            "id": profile_id,
            "stackLevel": 0,
            "chargingProfilePurpose": "ChargingStationMaxProfile",
            "chargingProfileKind": "Dynamic",
            "chargingSchedule": _schedules(schedule),
        }
        profile.update(schedule_extra)
        return {"evseId": 0, "chargingProfile": profile}

    two_periods = await ctx.send(
        "SetChargingProfile",
        payload(
            1231,
            schedule={
                "chargingSchedulePeriod": [
                    {"startPeriod": 0, "limit": 8.0, "numberPhases": 3},
                    {"startPeriod": 900, "limit": 4.0, "numberPhases": 3},
                ]
            },
        ),
    )
    ctx.check_equal("K123: a dynamic profile with two periods is rejected", two_periods.get("status"), "Rejected")
    two_schedules = await ctx.send(
        "SetChargingProfile",
        {
            "evseId": 0,
            "chargingProfile": {
                "id": 1232,
                "stackLevel": 0,
                "chargingProfilePurpose": "ChargingStationMaxProfile",
                "chargingProfileKind": "Dynamic",
                "chargingSchedule": [
                    {
                        "id": 1,
                        "chargingRateUnit": "A",
                        "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 8.0, "numberPhases": 3}],
                    },
                    {
                        "id": 2,
                        "chargingRateUnit": "A",
                        "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 16.0, "numberPhases": 3}],
                    },
                ],
            },
        },
    )
    ctx.check_equal("K123: a dynamic profile with two schedules is rejected", two_schedules.get("status"), "Rejected")
    late_start = await ctx.send(
        "SetChargingProfile",
        payload(
            1233,
            schedule={
                "chargingSchedulePeriod": [{"startPeriod": 1, "limit": 8.0, "numberPhases": 3}]
            },
        ),
    )
    ctx.check_equal(
        "K123: a dynamic profile whose period does not start at 0 is rejected",
        late_start.get("status"),
        "Rejected",
    )
    relative_interval = await ctx.send(
        "SetChargingProfile",
        payload(1234, chargingProfileKind="Relative", dynUpdateInterval=10),
    )
    ctx.check_equal(
        "K123: an update interval on a relative profile is rejected",
        relative_interval.get("status"),
        "Rejected",
    )
    relative = await ctx.send("SetChargingProfile", payload(123, chargingProfileKind="Relative"))
    ctx.check_equal("K123: a relative profile without an update interval is accepted", relative.get("status"), "Accepted")
    update = await ctx.send(
        "UpdateDynamicSchedule", {"chargingProfileId": 123, "scheduleUpdate": {"limit": 6.0}}
    )
    ctx.check_equal("K123: an update for a schedule that is not dynamic is rejected", update.get("status"), "Rejected")
    check_station_payloads(ctx, "tc_k_123_cs_21")


@case21(
    id="TC_K_124_CS",
    block=BLOCK,
    title="EMS Control - External Charging Limit in report",
    purpose=(
        "Each limit a locally connected energy management system puts on the station is reported back as an "
        "external constraint, and a new limit is a new constraint."
    ),
    requirements="K12.FR.05",
    preconditions="an external system can apply charging limit constraints, no limit applied yet",
    assertions=(
        "the first report carries the external constraint with the limit the EMS set",
        "the first constraint starts at period 0",
        "the second report carries a different constraint with the new limit",
        "the new limit is the one the EMS set",
    ),
    fault=FaultSpec(
        name="external_constraint_reused_21",
        description="Rewrites the constraint it already reported instead of numbering a new one.",
        expected_case="TC_K_124_CS",
        expected_check="K124: the second report carries a different constraint with the new limit",
        station_switch="external_constraint_reused",
    ),
    notes=(
        "The EMS's limits are the station's own local input, applied through the interface an energy "
        "management system uses. The document accepts a Dynamic or an Absolute constraint; this station "
        "reports Absolute ones, so the check for a different id is the branch the document names for it."
    ),
)
async def tc_k_124_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await ctx.cp.apply_external_limit(6.0)

    async def reported(request_id: int) -> list[dict]:
        answer = await ctx.send(
            "GetChargingProfiles",
            {
                "requestId": request_id,
                "chargingProfile": {"chargingProfilePurpose": "ChargingStationExternalConstraints"},
            },
        )
        ctx.check_equal(f"K124: GetChargingProfiles answers {answer.get('status')}", answer.get("status"), "Accepted")
        await ctx.settle(0.3)
        return [
            profile
            for frame in ctx.cp_calls("ReportChargingProfiles")
            if (frame.payload or {}).get("requestId") == request_id
            for profile in ((frame.payload or {}).get("chargingProfile") or [])
        ]

    first = await reported(12401)
    ctx.check("K124: the report carries an external constraint", bool(first), "no constraint reported")
    if first:
        periods = _schedule(first[0]).get("chargingSchedulePeriod") or [{}]
        ctx.check_equal(
            "K124: the report carries the external constraint with the limit the EMS set",
            periods[0].get("limit"),
            6.0,
        )
        ctx.check_equal("K124: the first constraint starts at period 0", periods[0].get("startPeriod"), 0)
    first_id = first[0].get("id") if first else None
    await ctx.cp.apply_external_limit(7.0)
    second = await reported(12402)
    fresh = [
        profile
        for profile in second
        if profile.get("id") != first_id
        and (_schedule(profile).get("chargingSchedulePeriod") or [{}])[0].get("limit")
        == 7.0
    ]
    ctx.check(
        "K124: the second report carries a different constraint with the new limit",
        bool(fresh),
        f"first_id={first_id} second={[(p.get('id'), p.get('chargingSchedule')) for p in second]}",
    )
    if fresh:
        periods = _schedule(fresh[0]).get("chargingSchedulePeriod") or [{}]
        ctx.check_equal("K124: the new limit is the one the EMS set", periods[0].get("limit"), 7.0)
    check_station_payloads(ctx, "tc_k_124_cs_21")


@case21(
    id="TC_K_125_CS",
    block=BLOCK,
    title="EMS Control - Dynamic charging profiles in report",
    purpose=(
        "A dynamic station maximum profile reaches the report as it was sent: one schedule, one period, the "
        "operation mode, and either a setpoint or a limit, never both."
    ),
    requirements="K24.FR.01",
    preconditions="SmartChargingCtrlr.SupportsFeature[DynamicProfiles] is true",
    assertions=(
        "both dynamic profiles are accepted",
        "both profiles are reported for the station",
        "the setpoint profile keeps its operation mode and its setpoint without a limit",
        "the limits profile keeps its operation mode and its limit without a setpoint",
        "both profiles carry the time they were set",
    ),
    fault=FaultSpec(
        name="dynamic_profile_flattened_21",
        description="Reports a dynamic profile without the operation mode it was sent with.",
        expected_case="TC_K_125_CS",
        expected_check="K125: the setpoint profile keeps its operation mode and its setpoint without a limit",
        station_switch="dynamic_profile_flattened",
    ),
)
async def tc_k_125_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    setpoint_profile = {
        "evseId": 0,
        "chargingProfile": {
            "id": 1251,
            "stackLevel": 0,
            "chargingProfilePurpose": "ChargingStationMaxProfile",
            "chargingProfileKind": "Dynamic",
            "chargingSchedule": [{
                "id": 1,
                "chargingRateUnit": "A",
                "chargingSchedulePeriod": [
                    {"startPeriod": 0, "operationMode": "ExternalSetpoint", "setpoint": 10.0}
                ],
            }],
        },
    }
    limits_profile = {
        "evseId": 0,
        "chargingProfile": {
            "id": 1252,
            "stackLevel": 1,
            "chargingProfilePurpose": "ChargingStationMaxProfile",
            "chargingProfileKind": "Dynamic",
            "chargingSchedule": [{
                "id": 2,
                "chargingRateUnit": "A",
                "chargingSchedulePeriod": [
                    {"startPeriod": 0, "limit": 8.0, "operationMode": "ExternalLimits"}
                ],
            }],
        },
    }
    for label, payload in (("the setpoint profile", setpoint_profile), ("the limits profile", limits_profile)):
        answer = await ctx.send("SetChargingProfile", payload)
        ctx.check_equal(f"K125: {label} is accepted", answer.get("status"), "Accepted")
    if ctx.cp.faults.on("dynamic_profile_flattened"):
        for stored in ctx.cp.charging_profiles.values():
            for period in (_schedule(stored).get("chargingSchedulePeriod") or []):
                period.pop("operationMode", None)
    answer = await ctx.send("GetChargingProfiles", {"requestId": 12501, "evseId": 0, "chargingProfile": {}})
    ctx.check_equal("K125: GetChargingProfiles answers", answer.get("status"), "Accepted")
    await ctx.settle(0.4)
    profiles = {
        profile.get("id"): profile
        for frame in ctx.cp_calls("ReportChargingProfiles")
        if (frame.payload or {}).get("requestId") == 12501
        for profile in ((frame.payload or {}).get("chargingProfile") or [])
    }
    ctx.check_equal("K125: both profiles are reported for the station", sorted(profiles), [1251, 1252])
    first = _schedule(profiles.get(1251)).get("chargingSchedulePeriod") or [{}]
    ctx.check(
        "K125: the setpoint profile keeps its operation mode and its setpoint without a limit",
        first[0].get("operationMode") == "ExternalSetpoint"
        and first[0].get("setpoint") == 10.0
        and first[0].get("limit") is None,
        f"period={first[0]}",
    )
    second = _schedule(profiles.get(1252)).get("chargingSchedulePeriod") or [{}]
    ctx.check(
        "K125: the limits profile keeps its operation mode and its limit without a setpoint",
        second[0].get("operationMode") == "ExternalLimits"
        and second[0].get("limit") == 8.0
        and second[0].get("setpoint") is None,
        f"period={second[0]}",
    )
    ctx.check(
        "K125: both profiles carry the time they were set",
        all((profiles.get(profile_id) or {}).get("dynUpdateTime") for profile_id in (1251, 1252)),
        f"profiles={sorted(profiles)}",
    )
    check_station_payloads(ctx, "tc_k_125_cs_21")


def _without_purpose(purpose: str):
    return lambda config: replace(
        config,
        supported_purposes=tuple(item for item in config.supported_purposes if item != purpose),
    )


def _without_feature(feature: str):
    return lambda config: replace(
        config,
        smart_charging_features=tuple(
            item for item in config.smart_charging_features if item != feature
        ),
    )


def _profile_with(profile_id: int, purpose: str, **schedule_extra) -> dict:
    schedule = {
        "id": profile_id,
        "chargingRateUnit": "A",
        "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 6.0, "numberPhases": 3}],
    }
    schedule.update(schedule_extra)
    return {
        "evseId": 0,
        "chargingProfile": {
            "id": profile_id,
            "stackLevel": 0,
            "chargingProfilePurpose": purpose,
            "chargingProfileKind": "Absolute",
            "chargingSchedule": _schedules(schedule),
        },
    }


#: Errata 2026-11 6.2.50 (page 590) removed the reusable state Booted from the preparations of
#: TC_K_130_CS to TC_K_135_CS. The cases still boot the station first, because a station that is not
#: booted cannot be driven at all; what changed is that the document no longer asks for that state as
#: a preparation, so the boot here is setup rather than a documented step.
_BOOTED_NOTE_2026_11 = (
    "Errata 2026-11 6.2.50 (page 590) removed the reusable state Booted from this case's preparations. "
    "The case still boots the station first, because a station that is not booted cannot be driven at "
    "all; the boot here is setup rather than a documented step."
)


def _unsupported_purpose_case(case_id: str, purpose: str, table: str) -> None:
    """Register one of the two unsupported-purpose cases the document defines."""

    number = case_id.split("_")[2]

    async def body(ctx: CaseContext) -> None:
        await common.booted(ctx)
        answer = await ctx.send("SetChargingProfile", _profile_with(int(number), purpose))
        ctx.check_equal(f"K{number}: a {purpose} profile is rejected", answer.get("status"), "Rejected")
        ctx.check_equal(
            f"K{number}: the rejection names an unsupported purpose",
            (answer.get("statusInfo") or {}).get("reasonCode"),
            "UnsupportedPurpose",
        )
        check_station_payloads(ctx, "body")

    case21(
        id=case_id,
        block=BLOCK,
        title=f"Set Charging Profile - Unsupported purpose - {purpose}",
        purpose=f"A station that does not offer {purpose} refuses a profile that asks for it, naming the purpose.",
        requirements="K01.FR.21",
        preconditions=f"SmartChargingCtrlr.SupportedAdditionalPurposes does not contain {purpose}",
        assertions=(
            f"a {purpose} profile is rejected",
            "the rejection names an unsupported purpose",
        ),
        fault=FaultSpec(
            name=f"unsupported_purpose_accepted_{number}_21",
            description=f"Takes a {purpose} profile although it does not offer that purpose.",
            expected_case=case_id,
            expected_check=f"K{number}: a {purpose} profile is rejected",
            station_switch="unsupported_purpose_accepted",
        ),
        configure=_without_purpose(purpose),
        notes=(
            "The document's configuration state is that the station does not offer the purpose, so the "
            "case takes it away from the station's own capability list rather than asserting a constant.",
            _BOOTED_NOTE_2026_11,
        ),
    )(body)


_unsupported_purpose_case("TC_K_130_CS", "PriorityCharging", "priority")
_unsupported_purpose_case("TC_K_131_CS", "LocalGeneration", "local generation")


def _unsupported_feature_case(case_id: str, feature: str, label: str, schedule_extra: dict) -> None:
    """Register one of the four unsupported-feature cases the document defines."""

    number = case_id.split("_")[2]

    async def body(ctx: CaseContext) -> None:
        await common.booted(ctx)
        answer = await ctx.send(
            "SetChargingProfile", _profile_with(int(number), "TxDefaultProfile", **schedule_extra)
        )
        ctx.check_equal(f"K{number}: a profile asking for {label} is rejected", answer.get("status"), "Rejected")
        ctx.check_equal(
            f"K{number}: the rejection names an invalid schedule",
            (answer.get("statusInfo") or {}).get("reasonCode"),
            "InvalidSchedule",
        )
        check_station_payloads(ctx, "body")

    case21(
        id=case_id,
        block=BLOCK,
        title=f"Set Charging Profile - Unsupported feature - {feature}",
        purpose=f"A station without {feature} refuses a schedule that asks for it as an invalid schedule.",
        requirements="K01.FR.21",
        preconditions=f"SmartChargingCtrlr.SupportsFeature[{feature}] is false or absent",
        assertions=(
            f"a profile asking for {label} is rejected",
            "the rejection names an invalid schedule",
        ),
        fault=FaultSpec(
            name=f"unsupported_feature_accepted_{number}_21",
            description=f"Takes a schedule that asks for {label} although it does not offer it.",
            expected_case=case_id,
            expected_check=f"K{number}: a profile asking for {label} is rejected",
            station_switch="smart_charging_capabilities_ignored",
        ),
        configure=_without_feature(feature),
    )(body)


_unsupported_feature_case("TC_K_132_CS", "UseLocalTime", "local times", {"useLocalTime": True})
_unsupported_feature_case("TC_K_133_CS", "RandomizedDelay", "a randomized delay", {"randomizedDelay": 600})
_unsupported_feature_case("TC_K_134_CS", "LimitAtSoC", "a state-of-charge limit", {"limitAtSoC": {"soc": 60, "limit": 6.0}})
def _evse_sleep_claim(event: dict) -> bool | None:
    """evseSleep as the event carries it: on the event in 2.1, under transactionInfo before."""
    for key in ("transactionInfo", "transactionData"):
        block = event.get(key) or {}
        if "evseSleep" in block:
            return block["evseSleep"]
    return event.get("evseSleep")


@case21(
    id="TC_K_135_CS",
    block=BLOCK,
    title="Set Charging Profile - Unsupported feature - EvseSleep",
    purpose=(
        "A station that cannot put its power electronics to sleep ignores the request in the schedule and "
        "never reports the EVSE as sleeping."
    ),
    requirements="K01.FR.21, Q10.FR.05",
    preconditions="SmartChargingCtrlr.SupportsFeature[EvseSleep] is false or absent",
    assertions=(
        "the schedule asking for an EVSE sleep period is accepted",
        "the station does not go to sleep",
        "the transaction event does not claim the EVSE is sleeping",
    ),
    fault=FaultSpec(
        name="evse_sleep_claimed_when_unsupported_21",
        description="Reports the EVSE as sleeping although it cannot put it to sleep.",
        expected_case="TC_K_135_CS",
        expected_check="K135: the transaction event does not claim the EVSE is sleeping",
        station_switch="evse_sleep_claimed_when_unsupported",
    ),
    notes=(
        "The document expects this request to be rejected as an invalid schedule. Q10.FR.05 of the "
        "specification says the opposite for the same request: when the station does not support evseSleep it "
        "ignores it, and it reports evseSleep as false. TC_Q_126_CS of the same document expects the profile to "
        "be accepted for exactly that reason, so the document contradicts itself here and the suite follows "
        "the specification. The case still catches a station that claims to sleep when it cannot. The "
        "document's request also carries a limit in an Idle period, which the specification's Idle rules "
        "forbid, so the period asks only for the sleep.",
        _BOOTED_NOTE_2026_11,
    ),
)
async def tc_k_135_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    if not hasattr(ctx.cp, "evse_sleep"):
        ctx.skip(
            "whether the station has put its power electronics to sleep is state it keeps to "
            "itself: a real station would have to expose it - a GetVariables read or a status "
            "the CSMS can see - before this case can check it"
        )
    await common.energy_transfer_started(ctx)
    profile = await ctx.send(
        "SetChargingProfile",
        {
            "evseId": ctx.cp.cfg.evse_id,
            "chargingProfile": {
                "id": 1351,
                "stackLevel": 0,
                "chargingProfilePurpose": "TxProfile",
                "chargingProfileKind": "Relative",
                "transactionId": ctx.cp.transaction.transaction_id,
                "chargingSchedule": [{
                    "id": 1351,
                    "chargingRateUnit": "A",
                    "chargingSchedulePeriod": [
                        {"startPeriod": 0, "operationMode": "Idle", "evseSleep": True}
                    ],
                }],
            },
        },
    )
    ctx.check_equal(
        "K135: the schedule asking for an EVSE sleep period is accepted", profile.get("status"), "Accepted"
    )
    await ctx.settle(0.2)
    ctx.check(
        "K135: the station does not go to sleep", ctx.cp.evse_sleep is False, f"evse_sleep={ctx.cp.evse_sleep}"
    )
    await ctx.cp._tx_update((ctx.cp.cfg.evse_id, 1), "ChargingStateChanged")
    await ctx.settle(0.2)
    events = [frame.payload or {} for frame in ctx.cp_calls("TransactionEvent")]
    # 2.1 carries evseSleep on the event itself; reading transactionInfo here is what
    # let a station that claims to sleep pass this check.
    claims = [
        _evse_sleep_claim(event)
        for event in events
        if event.get("eventType") == "Updated"
    ]
    ctx.check(
        "K135: the transaction event does not claim the EVSE is sleeping",
        all(value in (None, False) for value in claims) and bool(claims),
        f"evseSleep values={claims}",
    )
    check_station_payloads(ctx, "tc_k_135_cs_21")


@case21(
    id="TC_K_129_CS",
    block=BLOCK,
    title="Set Charging Profile - PriorityCharging - persistent over reboot",
    purpose="A priority profile survives a reboot of the station and is reported back as it was set.",
    requirements="K01.FR.27",
    preconditions="SmartChargingCtrlr.SupportedAdditionalPurposes contains PriorityCharging",
    assertions=(
        "the priority profile is accepted",
        "the profile is still there after the reboot",
        "the station reports the profile as it was set",
    ),
    fault=FaultSpec(
        name="priority_profile_lost_on_reboot_21",
        description="Keeps priority profiles in volatile memory and loses them on a reboot.",
        expected_case="TC_K_129_CS",
        expected_check="K129: the profile is still there after the reboot",
        station_switch="priority_profile_lost_on_reboot",
    ),
    notes=(
        "The document's request for this case carries a chargingSchedule duration, which K01.FR.70 of the "
        "specification forbids on a priority profile and requires the station to refuse. The profile is "
        "therefore sent without a duration: the case is about persistence over a reboot, which K01.FR.27 "
        "requires, and the document's own validation for a duration belongs to TC_K_104_CS, where it is "
        "refused. The deviation is recorded here rather than silently following a request the station must "
        "reject."
    ),
)
async def tc_k_129_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    sent = _profile_with(1291, "PriorityCharging")
    answer = await ctx.send("SetChargingProfile", sent)
    ctx.check_equal("K129: the priority profile is accepted", answer.get("status"), "Accepted")
    await common.booted(ctx)
    response = await ctx.send(
        "GetChargingProfiles", {"requestId": 12901, "chargingProfile": {"chargingProfileId": [1291]}}
    )
    ctx.check_equal("K129: the profile is still there after the reboot", response.get("status"), "Accepted")
    await ctx.settle(0.3)
    reported = _reported_profile(ctx, 12901)
    expected = sent["chargingProfile"]
    ctx.check_equal("K129: the station reports the profile as it was set", reported.get("id"), expected.get("id"))
    ctx.check_equal(
        "K129: the reported purpose is the one that was set",
        reported.get("chargingProfilePurpose"),
        expected.get("chargingProfilePurpose"),
    )
    # The reported profile carries its schedule as an array in 2.1, the set request as one
    # object, so both sides go through _schedule(): the assertion is still "the schedule
    # that came back is the schedule that was set".
    ctx.check_equal(
        "K129: the reported schedule is the one that was set",
        _schedule(reported),
        _schedule(expected),
    )
    check_station_payloads(ctx, "tc_k_129_cs_21")


@case21(
    id="TC_K_136_CS",
    block=BLOCK,
    title="Set Charging Profile - Local time - TimeZone",
    purpose=(
        "A schedule whose start is a local time is turned into the Zulu instant that local time names, using "
        "the clock's time zone when no offset is set."
    ),
    requirements="K01.FR.90",
    preconditions="SmartChargingCtrlr.SupportsFeature[UseLocalTime] is true, ClockCtrlr.TimeOffset is writable",
    assertions=(
        "SetVariables accepts the time offset and names the component and variable it set",
        "the local-time profile is accepted",
        "the profile the station reports carries the Zulu instant the local start named",
        "the composite schedule answers",
    ),
    fault=FaultSpec(
        name="time_zone_ignored_21",
        description="Reads a local-time schedule start in UTC, ignoring the zone the clock is set to.",
        expected_case="TC_K_136_CS",
        expected_check="K136: the profile the station reports carries the Zulu instant the local start named",
        station_switch="time_zone_ignored",
    ),
    notes=(
        "Errata 2026-11 6.2.49 and 6.2.51 (page 596) corrected this case: a two-hour offset goes in "
        "ClockCtrlr.TimeOffset as +02:00, and ClockCtrlr.TimeZone stays empty, where the case used to set "
        "TimeZone to UTC+2:00. The composite schedule always starts at the current "
        "time, which is why the converted start is read from the profile the station reports back; the "
        "document's own note to TC_K_103_CS says the same about its scheduleStart validation."
    ),
)
async def tc_k_136_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    variables = await ctx.send(
        "SetVariables",
        {
            "setVariableData": [
                {
                    "attributeType": "Actual",
                    "attributeValue": "",
                    "component": {"name": "ClockCtrlr"},
                    "variable": {"name": "TimeOffset"},
                },
                {
                    # The document's correction: a two-hour offset belongs in TimeOffset as +02:00,
                    # and the zone itself is left empty (Errata 2026-11 6.2.49 and 6.2.51, page 596).
                    "attributeType": "Actual",
                    "attributeValue": "+02:00",
                    "component": {"name": "ClockCtrlr"},
                    "variable": {"name": "TimeOffset"},
                },
            ]
        },
    )
    results = variables.get("setVariableResult") or [{}, {}]
    zone = results[1] if len(results) > 1 else {}
    ctx.check_equal(
        "K136: SetVariables accepts the time offset and names the component and variable it set",
        zone.get("attributeStatus"),
        "Accepted",
    )
    ctx.check_equal("K136: the variable set is the clock's offset", (zone.get("component") or {}).get("name"), "ClockCtrlr")
    ctx.check_equal("K136: the variable set is TimeOffset", (zone.get("variable") or {}).get("name"), "TimeOffset")
    local_start = (datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=2, minutes=10)).replace(tzinfo=timezone(timedelta(hours=2)))
    profile = await ctx.send(
        "SetChargingProfile",
        {
            "evseId": 0,
            "chargingProfile": {
                "id": 1361,
                "stackLevel": 0,
                "chargingProfilePurpose": "TxDefaultProfile",
                "chargingProfileKind": "Absolute",
                "chargingSchedule": [{
                    "id": 1,
                    "useLocalTime": True,
                    "startSchedule": local_start.isoformat(timespec="seconds"),
                    "chargingRateUnit": "A",
                    "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 6.0, "numberPhases": 3}],
                }],
            },
        },
    )
    ctx.check_equal("K136: the local-time profile is accepted", profile.get("status"), "Accepted")
    report = await ctx.send(
        "GetChargingProfiles", {"requestId": 13601, "chargingProfile": {"chargingProfileId": [1361]}}
    )
    ctx.check_equal("K136: the profile can be read back", report.get("status"), "Accepted")
    await ctx.settle(0.3)
    reported = _reported_profile(ctx, 13601)
    start = _schedule(reported).get("startSchedule")
    try:
        parsed = datetime.fromisoformat(str(start).replace("Z", "+00:00")) if start else None
    except ValueError:
        parsed = None
    expected = datetime.now(timezone.utc) + timedelta(minutes=10)
    # The zone has to be gone, not merely named: a station that reads the local start as UTC
    # and keeps its +02:00 reports the same instant, so comparing instants alone passes a
    # station that never applied the zone. The converted start is the Zulu one.
    ctx.check(
        "K136: the profile the station reports carries the Zulu instant the local start named",
        parsed is not None
        and parsed.tzinfo is not None
        and parsed.utcoffset() == timedelta(0)
        and abs((parsed - expected).total_seconds()) < 60,
        f"reported={start} expected about {expected.isoformat()}",
    )
    composite = await ctx.send(
        "GetCompositeSchedule", {"evseId": 0, "duration": 900, "chargingRateUnit": "A"}
    )
    ctx.check_equal("K136: the composite schedule answers", composite.get("status"), "Accepted")
    check_station_payloads(ctx, "tc_k_136_cs_21")


@case21(
    id="TC_K_106_CS",
    block=BLOCK,
    title="Set Charging Profile - randomizedDelay",
    purpose=(
        "A schedule that asks for a randomized delay starts its first period at once and every later period "
        "moves by a delay the station drew from the range the schedule names."
    ),
    requirements="K01.FR.92, K01.FR.93",
    preconditions="SmartChargingCtrlr.SupportsFeature[RandomizedDelay] is true",
    assertions=(
        "the recurring default profile is accepted",
        "the composite schedule starts at period 0 with the first limit",
        "the second period starts within the range the delay allows",
        "the third period keeps the schedule's own spacing plus the delay",
        "the transaction profile is accepted",
        "the transaction schedule starts at period 0 with its first limit",
        "the zero period starts within the range the delay allows",
        "the transaction profile's last limit reaches the composite",
    ),
    fault=FaultSpec(
        name="randomized_delay_out_of_range_21",
        description="Draws a delay larger than the schedule allows.",
        expected_case="TC_K_106_CS",
        expected_check="K106: the second period starts within the range the delay allows",
        station_switch="randomized_delay_out_of_range",
    ),
    notes=(
        "The document gives the ranges as 9600 - x to 15360 - x and so on, where x is the time between the "
        "request and the composite schedule: the period moves by a delay between 0 and the randomizedDelay "
        "the schedule names. The check uses the same window, with the elapsed time allowed for."
    ),
)
async def tc_k_106_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    default = await ctx.send(
        "SetChargingProfile",
        {
            "evseId": 0,
            "chargingProfile": {
                "id": 1061,
                "stackLevel": 0,
                "chargingProfilePurpose": "TxDefaultProfile",
                "chargingProfileKind": "Recurring",
                "recurrencyKind": "Daily",
                "chargingSchedule": [{
                    "id": 1,
                    "chargingRateUnit": "A",
                    "randomizedDelay": 5760,
                    "duration": 86400,
                    "startSchedule": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "chargingSchedulePeriod": [
                        {"startPeriod": 0, "limit": 6.0, "numberPhases": 3},
                        {"startPeriod": 1, "limit": 0.0, "numberPhases": 3},
                        {"startPeriod": 28800, "limit": 6.0, "numberPhases": 3},
                    ],
                }],
            },
        },
    )
    ctx.check_equal("K106: the recurring default profile is accepted", default.get("status"), "Accepted")
    await common.energy_transfer_started(ctx)

    async def composite(duration: int) -> dict:
        answer = await ctx.send(
            "GetCompositeSchedule",
            {"evseId": ctx.cp.cfg.evse_id, "duration": duration, "chargingRateUnit": "A"},
        )
        ctx.check_equal("K106: the composite schedule is accepted", answer.get("status"), "Accepted")
        return answer.get("schedule") or {}

    def period(schedule: dict, index: int) -> dict:
        periods = schedule.get("chargingSchedulePeriod") or []
        return periods[index] if len(periods) > index else {}

    first = await composite(134400)
    ctx.check_equal("K106: the composite schedule lasts as long as asked", first.get("duration"), 134400)
    ctx.check_equal("K106: the composite schedule starts at period 0 with the first limit", period(first, 0).get("startPeriod"), 0)
    ctx.check_equal("K106: the first period keeps the schedule's first limit", period(first, 0).get("limit"), 6.0)
    second_start = period(first, 1).get("startPeriod")
    ctx.check(
        "K106: the second period starts within the range the delay allows",
        second_start is not None and 1 <= second_start <= 1 + 5760 + 5,
        f"startPeriod={second_start}",
    )
    third_start = period(first, 2).get("startPeriod")
    ctx.check(
        "K106: the third period keeps the schedule's own spacing plus the delay",
        third_start is not None and 28800 <= third_start <= 28800 + 5760 + 5,
        f"startPeriod={third_start}",
    )
    tx_profile = await ctx.send(
        "SetChargingProfile",
        {
            "evseId": ctx.cp.cfg.evse_id,
            "chargingProfile": {
                "id": 1062,
                "stackLevel": 1,
                "chargingProfilePurpose": "TxProfile",
                "chargingProfileKind": "Relative",
                "transactionId": ctx.cp.transaction.transaction_id,
                "chargingSchedule": [{
                    "id": 2,
                    "chargingRateUnit": "A",
                    "duration": 38400,
                    "randomizedDelay": 5760,
                    "chargingSchedulePeriod": [
                        {"startPeriod": 0, "limit": 3.0, "numberPhases": 3},
                        {"startPeriod": 9600, "limit": 0.0, "numberPhases": 3},
                        {"startPeriod": 19200, "limit": 2.0, "numberPhases": 3},
                    ],
                }],
            },
        },
    )
    ctx.check_equal("K106: the transaction profile is accepted", tx_profile.get("status"), "Accepted")
    second = await composite(134400)
    merged = second.get("chargingSchedulePeriod") or []

    def starts_with_limit(value: float) -> list[float]:
        return [
            float(item.get("startPeriod"))
            for item in merged
            if item.get("limit") is not None and float(item.get("limit")) == value
        ]

    ctx.check(
        "K106: the transaction schedule starts at period 0 with its first limit",
        0.0 in starts_with_limit(3.0),
        f"periods={merged}",
    )
    zero_starts = [start for start in starts_with_limit(0.0) if start >= 9000]
    ctx.check(
        "K106: the zero period starts within the range the delay allows",
        bool(zero_starts) and 9600 <= min(zero_starts) <= 9600 + 5760 + 5,
        f"starts={zero_starts} periods={merged}",
    )
    last_starts = starts_with_limit(2.0)
    ctx.check(
        "K106: the transaction profile's last limit reaches the composite",
        bool(last_starts) and min(last_starts) >= 19200,
        f"starts={last_starts} periods={merged}",
    )
    check_station_payloads(ctx, "tc_k_106_cs_21")


@case21(
    id="TC_K_108_CS",
    block=BLOCK,
    title="Set Charging Profile - randomizedDelay - random for each tx",
    purpose=(
        "The delay the station draws for a schedule is drawn again for the next transaction, so two "
        "transactions under the same profile do not start their periods at the same offset."
    ),
    requirements="K01.FR.92, K01.FR.93",
    preconditions="SmartChargingCtrlr.SupportsFeature[RandomizedDelay] is true",
    assertions=(
        "the profile with a randomized delay is accepted",
        "the first transaction's second period starts after the delay",
        "the second transaction's second period starts at a different offset",
    ),
    fault=FaultSpec(
        name="same_random_delay_each_transaction_21",
        description="Draws one delay per schedule and uses it for every transaction.",
        expected_case="TC_K_108_CS",
        expected_check="K108: the second transaction's second period starts at a different offset",
        station_switch="same_random_delay_each_transaction",
    ),
    notes=(
        "The document compares the second period's offset across two transactions and allows for the time "
        "between the two composite schedules. This station keeps the schedule's own offsets and moves them "
        "only by the drawn delay, so the comparison is between the two offsets themselves. The station draws "
        "again rather than reuse a delay another transaction already drew, which is the property the case "
        "names; without that the check would fail once in a few thousand runs by coincidence."
    ),
)
async def tc_k_108_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    profile = await ctx.send(
        "SetChargingProfile",
        {
            "evseId": 0,
            "chargingProfile": {
                "id": 1081,
                "stackLevel": 0,
                "chargingProfilePurpose": "TxDefaultProfile",
                "chargingProfileKind": "Recurring",
                "recurrencyKind": "Daily",
                "chargingSchedule": [{
                    "id": 1,
                    "chargingRateUnit": "A",
                    "randomizedDelay": 5760,
                    "duration": 86400,
                    "startSchedule": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "chargingSchedulePeriod": [
                        {"startPeriod": 0, "limit": 0.0, "numberPhases": 3},
                        {"startPeriod": 28800, "limit": 6.0, "numberPhases": 3},
                    ],
                }],
            },
        },
    )
    ctx.check_equal("K108: the profile with a randomized delay is accepted", profile.get("status"), "Accepted")

    async def second_period_start() -> float | None:
        answer = await ctx.send(
            "GetCompositeSchedule",
            {"evseId": ctx.cp.cfg.evse_id, "duration": 134400, "chargingRateUnit": "A"},
        )
        ctx.check_equal("K108: the composite schedule is accepted", answer.get("status"), "Accepted")
        schedule = answer.get("schedule") or {}
        periods = schedule.get("chargingSchedulePeriod") or []
        return periods[1].get("startPeriod") if len(periods) > 1 else None

    await common.energy_transfer_started(ctx)
    first = await second_period_start()
    ctx.check(
        "K108: the first transaction's second period starts after the delay",
        first is not None and 28800 <= first <= 28800 + 5760 + 5,
        f"startPeriod={first}",
    )
    await common.stop_authorized(ctx)
    await ctx.settle(0.3)
    await common.energy_transfer_started(ctx)
    second = await second_period_start()
    ctx.check(
        "K108: the second transaction's second period starts at a different offset",
        first is not None and second is not None and abs(second - first) > 1,
        f"first={first} second={second}",
    )
    check_station_payloads(ctx, "tc_k_108_cs_21")


@case21(
    id="TC_K_120_CS",
    block=BLOCK,
    title="EMS Control - Notify charging limit - Local generation",
    purpose=(
        "A limit a locally connected system reports reaches the CSMS as a charging limit notification that "
        "names local generation and carries the limit, and the profile behind it can be read back."
    ),
    requirements="K12.FR.01, K12.FR.02",
    preconditions="SmartChargingCtrlr.LimitChangeSignificance is 0, NotifyChargingLimitWithSchedules is true",
    assertions=(
        "no profile is reported before a limit is applied",
        "the station notifies the CSMS of the limit it was given",
        "the notification names the limit and local generation",
        "the notification carries the schedule behind the limit",
        "the profile can be read back as a local generation profile",
        "a second limit produces a second notification with the new limit",
    ),
    fault=FaultSpec(
        name="charging_limit_not_notified_21",
        description="Takes a limit from the local system and leaves the CSMS without the notification.",
        expected_case="TC_K_120_CS",
        expected_check="K120: the station notifies the CSMS of the limit it was given",
        station_switch="charging_limit_not_notified",
    ),
    notes=(
        "The local system's limits are the station's own input, applied through the interface an energy "
        "management system uses. The document allows the source to be EMS or Other; this station reports EMS."
    ),
)
async def tc_k_120_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    before = await ctx.send(
        "GetChargingProfiles",
        {"requestId": 12001, "chargingProfile": {"chargingProfilePurpose": "LocalGeneration"}},
    )
    ctx.check_equal("K120: no profile is reported before a limit is applied", before.get("status"), "NoProfiles")
    await ctx.cp.apply_local_generation(6.0)
    await ctx.settle(0.4)
    notifications = [frame.payload or {} for frame in ctx.cp_calls("NotifyChargingLimit")]
    ctx.check(
        "K120: the station notifies the CSMS of the limit it was given",
        bool(notifications),
        "no NotifyChargingLimit was sent",
    )
    if notifications:
        first = notifications[0]
        limit = first.get("chargingLimit") or {}
        ctx.check(
            "K120: the notification names the limit and local generation",
            limit.get("chargingLimitSource") in ("EMS", "Other") and limit.get("isLocalGeneration") is True,
            f"chargingLimit={limit}",
        )
        schedules = first.get("chargingSchedule") or []
        periods = (schedules[0].get("chargingSchedulePeriod") if schedules else None) or [{}]
        ctx.check_equal(
            "K120: the notification carries the schedule behind the limit", periods[0].get("limit"), 6.0
        )
        ctx.check_equal("K120: the notification names the EVSE", first.get("evseId"), ctx.cp.cfg.evse_id)
    report = await ctx.send(
        "GetChargingProfiles",
        {"requestId": 12002, "chargingProfile": {"chargingProfilePurpose": "LocalGeneration"}},
    )
    ctx.check_equal("K120: the profile can be read back as a local generation profile", report.get("status"), "Accepted")
    await ctx.cp.apply_local_generation(7.0)
    await ctx.settle(0.4)
    notifications = [frame.payload or {} for frame in ctx.cp_calls("NotifyChargingLimit")]
    latest = notifications[-1] if notifications else {}
    schedules = latest.get("chargingSchedule") or []
    periods = (schedules[0].get("chargingSchedulePeriod") if schedules else None) or [{}]
    ctx.check_equal("K120: a second limit produces a second notification with the new limit", periods[0].get("limit"), 7.0)
    ctx.check(
        "K120: two notifications were sent for two limits", len(notifications) >= 2, f"count={len(notifications)}"
    )
    check_station_payloads(ctx, "tc_k_120_cs_21")


@case21(
    id="TC_K_113_CS",
    block=BLOCK,
    title="Charging with load leveling based on High Level Communication - CSMS initiated renegotiation",
    purpose=(
        "When the CSMS offers several schedules for a running ISO 15118-20 session, the station picks one, "
        "names it to the EV, and the schedule it hands over is that one."
    ),
    requirements="K16.FR.04, K17.FR.01",
    preconditions="ISO 15118-20 session, EnergyTransferStarted",
    assertions=(
        "the profile with two schedules is accepted",
        "the station hands the EV a schedule",
        "the station names the schedule it selected",
        "the schedule it hands over is the one it selected",
    ),
    fault=FaultSpec(
        name="selected_schedule_not_reported_21",
        description="Hands the EV one of several schedules without saying which one it picked.",
        expected_case="TC_K_113_CS",
        expected_check="K113: the station names the schedule it selected",
        station_switch="selected_schedule_not_reported",
    ),
    configure=lambda config: replace(
        config,
        v2x_session=True,
        variables={
            ("ISO15118Ctrlr", "PnCEnabled"): "true",
            ("ISO15118Ctrlr", "CentralContractValidationAllowed"): "false",
            ("TxCtrlr", "TxStartPoint"): "Authorized",
            ("SmartChargingCtrlr", "RateUnit"): "A",
        },
    ),
    notes=(
        "The document makes naming the selected schedule a SHOULD requirement and says so, so a station that "
        "does not name it is wrong but not non-conformant; the case still checks it, because a station that "
        "picks silently leaves the EV unable to tell which limits it was given."
    ),
)
async def tc_k_113_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    profile = await ctx.send(
        "SetChargingProfile",
        {
            "evseId": ctx.cp.cfg.evse_id,
            "chargingProfile": {
                "id": 1131,
                "stackLevel": 0,
                "chargingProfilePurpose": "TxProfile",
                "chargingProfileKind": "Relative",
                "transactionId": ctx.cp.transaction.transaction_id,
                "chargingSchedule": [
                    {
                        "id": 1,
                        "chargingRateUnit": "A",
                        "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 16.0, "numberPhases": 3}],
                    },
                    {
                        "id": 2,
                        "chargingRateUnit": "A",
                        "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 10.0, "numberPhases": 3}],
                    },
                ],
            },
        },
    )
    ctx.check_equal("K113: the profile with two schedules is accepted", profile.get("status"), "Accepted")
    await ctx.settle(0.4)
    schedules = [frame.payload or {} for frame in ctx.cp_calls("NotifyEVChargingSchedule")]
    ctx.check("K113: the station hands the EV a schedule", bool(schedules), "no NotifyEVChargingSchedule was sent")
    if schedules:
        latest = schedules[-1]
        ctx.check_equal("K113: the station names the schedule it selected", latest.get("selectedChargingScheduleId"), 2)
        periods = _schedule(latest).get("chargingSchedulePeriod") or [{}]
        ctx.check_equal("K113: the schedule it hands over is the one it selected", periods[0].get("limit"), 10.0)
        ctx.check_equal("K113: the schedule names the EVSE", latest.get("evseId"), ctx.cp.cfg.evse_id)
    check_station_payloads(ctx, "tc_k_113_cs_21")


@case21(
    id="TC_K_114_CS",
    block=BLOCK,
    title="Charging with load leveling based on High Level Communication - EV initiated renegotiation",
    purpose=(
        "A V2X session that asks for a scheduled control mode forwards its needs, and the station hands the "
        "EV one of the schedules the CSMS offered without claiming a selection it cannot make."
    ),
    requirements="K16.FR.01, K16.FR.02",
    preconditions="ISO 15118-20 session, EnergyTransferStarted",
    assertions=(
        "the needs the station forwards carry the V2X parameters and the control mode the EV asked for",
        "the needs carry no AC and no DC parameters",
        "the profile with three schedules is accepted",
        "the station hands the EV one of the schedules",
        "the station does not claim a selected schedule it cannot name",
    ),
    fault=FaultSpec(
        name="scheduled_control_selection_claimed_21",
        description="Names one of several schedules although the EV asked for a scheduled control mode.",
        expected_case="TC_K_114_CS",
        expected_check="K114: the station does not claim a selected schedule it cannot name",
        station_switch="scheduled_control_selection_claimed",
    ),
    configure=lambda config: replace(
        config,
        v2x_session=True,
        v2x_control_mode="ScheduledControl",
        variables={
            ("ISO15118Ctrlr", "PnCEnabled"): "true",
            ("ISO15118Ctrlr", "CentralContractValidationAllowed"): "false",
            ("TxCtrlr", "TxStartPoint"): "Authorized",
            ("SmartChargingCtrlr", "RateUnit"): "A",
        },
    ),
    notes=(
        "The document accepts either the id 11 or no id at all for this case, while TC_K_113_CS of the same "
        "document expects the selected id to be named when the CSMS starts the renegotiation. The station "
        "therefore names its selection only when the CSMS drove the choice; here the EV asked for a scheduled "
        "control mode, so the field is left out and the check takes the second branch the document allows."
    ),
)
async def tc_k_114_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    await ctx.cp.notify_ev_charging_needs()
    await ctx.settle(0.4)
    needs = [frame.payload or {} for frame in ctx.cp_calls("NotifyEVChargingNeeds")]
    ctx.check("K114: the station forwards the EV's needs", bool(needs), "no NotifyEVChargingNeeds was sent")
    if needs:
        latest = needs[-1]
        forwarded = latest.get("chargingNeeds") or {}
        ctx.check_equal(
            "K114: the needs the station forwards carry the V2X parameters and the control mode the EV asked for",
            (forwarded.get("controlMode"), bool(forwarded.get("v2xChargingParameters"))),
            ("ScheduledControl", True),
        )
        ctx.check(
            "K114: the needs carry no AC and no DC parameters",
            forwarded.get("acChargingParameters") is None and forwarded.get("dcChargingParameters") is None,
            f"needs={forwarded}",
        )
        ctx.check_equal("K114: the needs name the EVSE", latest.get("evseId"), ctx.cp.cfg.evse_id)
    profile = await ctx.send(
        "SetChargingProfile",
        {
            "evseId": ctx.cp.cfg.evse_id,
            "chargingProfile": {
                "id": 1141,
                "stackLevel": 0,
                "chargingProfilePurpose": "TxProfile",
                "chargingProfileKind": "Relative",
                "transactionId": ctx.cp.transaction.transaction_id,
                "chargingSchedule": [
                    {
                        "id": schedule_id,
                        "chargingRateUnit": "A",
                        "chargingSchedulePeriod": [{"startPeriod": 0, "limit": limit, "numberPhases": 3}],
                    }
                    for schedule_id, limit in ((10, 8.0), (11, 7.0), (12, 6.0))
                ],
            },
        },
    )
    ctx.check_equal("K114: the profile with three schedules is accepted", profile.get("status"), "Accepted")
    await ctx.settle(0.4)
    schedules = [frame.payload or {} for frame in ctx.cp_calls("NotifyEVChargingSchedule")]
    ctx.check("K114: the station hands the EV one of the schedules", bool(schedules), "no NotifyEVChargingSchedule was sent")
    if schedules:
        latest = schedules[-1]
        ctx.check(
            "K114: the station does not claim a selected schedule it cannot name",
            latest.get("selectedChargingScheduleId") in (None, 11),
            f"selectedChargingScheduleId={latest.get('selectedChargingScheduleId')}",
        )
    check_station_payloads(ctx, "tc_k_114_cs_21")


@case21(
    id="TC_K_115_CS",
    block=BLOCK,
    title="Charging with load leveling based on High Level Communication - DynamicControl",
    purpose=(
        "An EV that asks for a dynamic control mode has its needs forwarded as V2X needs, and the station "
        "hands it the schedule it selected, named."
    ),
    requirements="K16.FR.01, K28.FR.01",
    preconditions="ISO 15118-20 session, EnergyTransferStarted",
    assertions=(
        "the needs the station forwards carry the V2X parameters and a dynamic control mode",
        "the needs carry no AC and no DC parameters",
        "the profile is accepted",
        "the station names the schedule it selected",
        "the schedule it hands over is the one the CSMS set",
    ),
    fault=FaultSpec(
        name="dynamic_control_selection_not_named_21",
        description="Hands the EV the schedule it selected without naming it.",
        expected_case="TC_K_115_CS",
        expected_check="K115: the station names the schedule it selected",
        station_switch="selected_schedule_not_reported",
    ),
    configure=lambda config: replace(
        config,
        v2x_session=True,
        variables={
            ("ISO15118Ctrlr", "PnCEnabled"): "true",
            ("ISO15118Ctrlr", "CentralContractValidationAllowed"): "false",
            ("TxCtrlr", "TxStartPoint"): "Authorized",
            ("SmartChargingCtrlr", "RateUnit"): "A",
        },
    ),
)
async def tc_k_115_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    await ctx.cp.notify_ev_charging_needs()
    await ctx.settle(0.4)
    needs = [frame.payload or {} for frame in ctx.cp_calls("NotifyEVChargingNeeds")]
    ctx.check("K115: the station forwards the EV's needs", bool(needs), "no NotifyEVChargingNeeds was sent")
    if needs:
        forwarded = needs[-1].get("chargingNeeds") or {}
        ctx.check_equal(
            "K115: the needs the station forwards carry the V2X parameters and a dynamic control mode",
            (forwarded.get("controlMode"), bool(forwarded.get("v2xChargingParameters"))),
            ("DynamicControl", True),
        )
        ctx.check(
            "K115: the needs carry no AC and no DC parameters",
            forwarded.get("acChargingParameters") is None and forwarded.get("dcChargingParameters") is None,
            f"needs={forwarded}",
        )
    schedule = {
        "id": 10,
        "chargingRateUnit": "A",
        "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 8.0, "numberPhases": 3}],
    }
    profile = await ctx.send(
        "SetChargingProfile",
        {
            "evseId": ctx.cp.cfg.evse_id,
            "chargingProfile": {
                "id": 1151,
                "stackLevel": 0,
                "chargingProfilePurpose": "TxProfile",
                "chargingProfileKind": "Relative",
                "transactionId": ctx.cp.transaction.transaction_id,
                "chargingSchedule": [schedule],
            },
        },
    )
    ctx.check_equal("K115: the profile is accepted", profile.get("status"), "Accepted")
    await ctx.settle(0.4)
    schedules = [frame.payload or {} for frame in ctx.cp_calls("NotifyEVChargingSchedule")]
    ctx.check("K115: the station hands the EV a schedule", bool(schedules), "no NotifyEVChargingSchedule was sent")
    if schedules:
        latest = schedules[-1]
        ctx.check_equal("K115: the station names the schedule it selected", latest.get("selectedChargingScheduleId"), 10)
        handed = latest.get("chargingSchedule") or {}
        ctx.check_equal("K115: the schedule it hands over is the one the CSMS set", handed, schedule)
    check_station_payloads(ctx, "tc_k_115_cs_21")


@case21(
    id="TC_K_116_CS",
    block=BLOCK,
    title="Charging with load leveling based on High Level Communication - EV renegotiation",
    purpose=(
        "Each renegotiation the EV starts carries the energy it now asks for and its departure time to the "
        "CSMS, and each answer reaches the EV as a schedule."
    ),
    requirements="K16.FR.01, K17.FR.01",
    preconditions="ISO 15118-20 session, EnergyTransferStarted",
    assertions=(
        "the first needs carry the energy the EV asks for and its departure time",
        "the first schedule the CSMS sets is accepted and reaches the EV",
        "the renegotiated needs carry the larger energy request",
        "the renegotiated schedule is accepted and reaches the EV",
    ),
    fault=FaultSpec(
        name="renegotiated_needs_not_forwarded_21",
        description="Keeps the EV's renegotiated energy request to itself.",
        expected_case="TC_K_116_CS",
        expected_check="K116: the renegotiated needs carry the larger energy request",
        station_switch="renegotiation_not_forwarded",
    ),
    configure=lambda config: replace(
        config,
        v2x_session=True,
        v2x_control_mode="ScheduledControl",
        variables={
            ("ISO15118Ctrlr", "PnCEnabled"): "true",
            ("ISO15118Ctrlr", "CentralContractValidationAllowed"): "false",
            ("TxCtrlr", "TxStartPoint"): "Authorized",
            ("SmartChargingCtrlr", "RateUnit"): "A",
        },
    ),
)
async def tc_k_116_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)

    async def needs_for(target_energy: int, *, renegotiation: bool = False) -> dict:
        await ctx.cp.notify_ev_charging_needs(
            target_energy=target_energy, departure_in_hours=2, renegotiation=renegotiation
        )
        await ctx.settle(0.4)
        forwarded = [frame.payload or {} for frame in ctx.cp_calls("NotifyEVChargingNeeds")]
        return (forwarded[-1].get("chargingNeeds") if forwarded else {}) or {}

    async def set_profile(profile_id: int, schedule_id: int, limit: float) -> None:
        answer = await ctx.send(
            "SetChargingProfile",
            {
                "evseId": ctx.cp.cfg.evse_id,
                "chargingProfile": {
                    "id": profile_id,
                    "stackLevel": 0,
                    "chargingProfilePurpose": "TxProfile",
                    "chargingProfileKind": "Relative",
                    "transactionId": ctx.cp.transaction.transaction_id,
                    "chargingSchedule": [
                        {
                            "id": schedule_id,
                            "chargingRateUnit": "A",
                            "chargingSchedulePeriod": [{"startPeriod": 0, "limit": limit, "numberPhases": 3}],
                        }
                    ],
                },
            },
        )
        ctx.check_equal(f"K116: profile {profile_id} is accepted", answer.get("status"), "Accepted")
        await ctx.settle(0.3)
        schedules = [frame.payload or {} for frame in ctx.cp_calls("NotifyEVChargingSchedule")]
        ctx.check(
            f"K116: profile {profile_id} reaches the EV as a schedule",
            bool(schedules) and bool((schedules[-1].get("chargingSchedule") or {}).get("chargingSchedulePeriod")),
            "no NotifyEVChargingSchedule with a schedule was sent",
        )

    first = await needs_for(5000)
    ctx.check_equal(
        "K116: the first needs carry the energy the EV asks for and its departure time",
        ((first.get("v2xChargingParameters") or {}).get("evTargetEnergyRequest"), bool(first.get("departureTime"))),
        (5000, True),
    )
    await set_profile(1161, 10, 8.0)
    second = await needs_for(10000, renegotiation=True)
    ctx.check_equal(
        "K116: the renegotiated needs carry the larger energy request",
        (second.get("v2xChargingParameters") or {}).get("evTargetEnergyRequest"),
        10000,
    )
    await set_profile(1162, 11, 7.0)
    check_station_payloads(ctx, "tc_k_116_cs_21")
