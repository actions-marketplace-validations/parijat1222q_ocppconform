"""OCPP 2.1 block M - certificate management, the ISO 15118 roots.

The 2.1 document asks for what the Edition 4 2.0.1 cases ask for here, so the
bodies live once, in ``cases/m_edition4.py``, and this list keeps its own
identity and its own fault names.
"""

from __future__ import annotations

from ..case import CaseContext
from ..cases import _common as common
from ..case import CASES as _CASES
from ..cases.m_certificates import tc_m_23_cs as _run_m_23_cs
from ..cases.m_certificates import tc_m_30_cs as _run_m_30_cs
from ..cases.m_certificates import tc_m_31_cs as _run_m_31_cs
from ..cases.m_edition4 import (
    _install_then_list,
    _list_after_memory_state,
    run_certificate_installation_cs,
    run_certificate_status_cs,
    run_m_15_cs,
)
from ..faults import FaultSpec
from . import case21
from ._schema_checks import check_station_payloads

BLOCK = "M"


@case21(
    id="TC_M_03_CS",
    block=BLOCK,
    title="Install CA certificate - V2GRootCertificate",
    purpose="A V2G root certificate is installed and then listed with its hash data.",
    requirements="M05.FR.01, M05.FR.02",
    assertions=(
        "InstallCertificateResponse status is Accepted",
        "GetInstalledCertificateIdsResponse status is Accepted",
        "GetInstalledCertificateIds lists the installed V2GRootCertificate",
    ),
    fault=FaultSpec(
        name="install_v2g_root_not_stored_21",
        description="Accepts a V2G root certificate but does not store it.",
        expected_case="TC_M_03_CS",
        expected_check="M03: GetInstalledCertificateIds lists the installed V2GRootCertificate",
        station_switch="install_v2g_root_not_stored",
    ),
)
async def tc_m_03_cs(ctx: CaseContext) -> None:
    await _install_then_list(ctx, "M03", "V2GRootCertificate", "root-ca-2.pem")
    check_station_payloads(ctx, "tc_m_03_cs")


@case21(
    id="TC_M_04_CS",
    block=BLOCK,
    title="Install CA certificate - MORootCertificate",
    purpose="A mobility operator root certificate is installed and then listed with its hash data.",
    requirements="M05.FR.01, M05.FR.02",
    assertions=(
        "InstallCertificateResponse status is Accepted",
        "GetInstalledCertificateIdsResponse status is Accepted",
        "GetInstalledCertificateIds lists the installed MORootCertificate",
    ),
    fault=FaultSpec(
        name="install_mo_root_not_stored_21",
        description="Accepts a mobility operator root certificate but does not store it.",
        expected_case="TC_M_04_CS",
        expected_check="M04: GetInstalledCertificateIds lists the installed MORootCertificate",
        station_switch="install_mo_root_not_stored",
    ),
)
async def tc_m_04_cs(ctx: CaseContext) -> None:
    await _install_then_list(ctx, "M04", "MORootCertificate", "mo-root.pem")
    check_station_payloads(ctx, "tc_m_04_cs")


@case21(
    id="TC_M_14_CS",
    block=BLOCK,
    title="Retrieve certificates from Charging Station - V2GRootCertificate",
    purpose="A station holding a V2G root reports it, with the hash data the CSMS matches it by.",
    requirements="M03.FR.01, M03.FR.03, M03.FR.04",
    preconditions="CertificateInstalled for certificateType V2GRootCertificate",
    assertions=(
        "GetInstalledCertificateIdsResponse status is Accepted",
        "the listing names certificateType V2GRootCertificate",
        "the hash data carries the certificate serial number",
        "the hash data names the hash algorithm",
    ),
    fault=FaultSpec(
        name="installed_ids_wrong_type_21",
        description="Reports an installed certificate under the wrong certificateType.",
        expected_case="TC_M_14_CS",
        expected_check="M14: the listing names certificateType V2GRootCertificate",
        station_switch="installed_ids_wrong_type",
    ),
)
async def tc_m_14_cs(ctx: CaseContext) -> None:
    await _list_after_memory_state(ctx, "M14", "V2GRootCertificate", "root-ca-2.pem")
    check_station_payloads(ctx, "tc_m_14_cs")


@case21(
    id="TC_M_16_CS",
    block=BLOCK,
    title="Retrieve certificates from Charging Station - MORootCertificate",
    purpose="A station holding a mobility operator root reports it, with its hash data.",
    requirements="M03.FR.01, M03.FR.03, M03.FR.04",
    preconditions="CertificateInstalled for certificateType MORootCertificate",
    assertions=(
        "GetInstalledCertificateIdsResponse status is Accepted",
        "the listing names certificateType MORootCertificate",
        "the hash data carries the certificate serial number",
    ),
    fault=FaultSpec(
        name="installed_ids_omits_mo_root_21",
        description="Leaves a stored mobility operator root out of the listing.",
        expected_case="TC_M_16_CS",
        expected_check="M16: the listing names certificateType MORootCertificate",
        station_switch="installed_ids_omits_mo_root",
    ),
)
async def tc_m_16_cs(ctx: CaseContext) -> None:
    await _list_after_memory_state(ctx, "M16", "MORootCertificate", "mo-root.pem")
    check_station_payloads(ctx, "tc_m_16_cs")


@case21(
    id="TC_M_15_CS",
    block=BLOCK,
    title="Retrieve certificates from Charging Station - V2GCertificateChain",
    purpose="A station holding a V2G certificate chain reports the leaf and the certificates under it.",
    requirements="M03.FR.01, M03.FR.03, M03.FR.04, M03.FR.05",
    preconditions="RenewV2GChargingStationCertificate",
    assertions=(
        "GetInstalledCertificateIdsResponse status is Accepted",
        "the listing names certificateType V2GCertificateChain",
        "the chain lists the certificates below the leaf in childCertificateHashData",
    ),
    fault=FaultSpec(
        name="v2g_chain_listed_without_children_21",
        description="Reports a V2G chain as a bare leaf, with no childCertificateHashData.",
        expected_case="TC_M_15_CS",
        expected_check="M15: the chain lists the certificates below the leaf in childCertificateHashData",
        station_switch="v2g_chain_listed_without_children",
    ),
)
async def tc_m_15_cs(ctx: CaseContext) -> None:
    await run_m_15_cs(ctx)
    check_station_payloads(ctx, "tc_m_15_cs")


@case21(
    id="TC_M_26_CS",
    block=BLOCK,
    title="Certificate Installation EV - ISO15118-2 - Success",
    purpose="The EV asks to install a contract certificate, the station forwards the request, and the EV then authorizes.",
    requirements="M01.FR.01",
    preconditions="EVConnectedPreSession, V2GRootCertificate and MORootCertificate installed",
    assertions=(
        "the station sends a Get15118EVCertificateRequest",
        "the request asks the CSMS for action Install",
        "the station installs the contract certificate",
        "an AuthorizeRequest follows the installation",
    ),
    fault=FaultSpec(
        name="certificate_install_not_forwarded_21",
        description="Handles the EV's installation request itself instead of forwarding it to the CSMS.",
        expected_case="TC_M_26_CS",
        expected_check="M26: the station sends a Get15118EVCertificateRequest",
        station_switch="certificate_install_not_forwarded",
    ),
)
async def tc_m_26_cs(ctx: CaseContext) -> None:
    await run_certificate_installation_cs(ctx, label="M26", action="Install", accepted=True)
    check_station_payloads(ctx, "tc_m_26_cs")


@case21(
    id="TC_M_27_CS",
    block=BLOCK,
    title="Certificate Installation EV - Failed",
    purpose="A Failed answer to the installation request authorizes nothing.",
    requirements="M01.FR.01, M01.FR.02",
    preconditions="EVConnectedPreSession, V2GRootCertificate and MORootCertificate installed",
    assertions=(
        "the station sends a Get15118EVCertificateRequest",
        "the request asks the CSMS for action Install",
        "the station reports the Failed answer",
        "no AuthorizeRequest follows a Failed certificate installation",
    ),
    fault=FaultSpec(
        name="certificate_install_failed_accepted_21",
        description="Reports a Failed certificate installation as accepted.",
        expected_case="TC_M_27_CS",
        expected_check="M27: the station reports the Failed answer",
        station_switch="certificate_install_failed_accepted",
    ),
)
async def tc_m_27_cs(ctx: CaseContext) -> None:
    await run_certificate_installation_cs(ctx, label="M27", action="Install", accepted=False)
    check_station_payloads(ctx, "tc_m_27_cs")


@case21(
    id="TC_M_28_CS",
    block=BLOCK,
    title="Certificate Update EV - Success",
    purpose="The EV asks to update its contract certificate, and the station forwards the update, not an install.",
    requirements="M02.FR.01",
    preconditions="EVConnectedPreSession, V2GRootCertificate and MORootCertificate installed",
    assertions=(
        "the station sends a Get15118EVCertificateRequest",
        "the request asks the CSMS for action Update",
        "the station installs the updated contract certificate",
        "an AuthorizeRequest follows the installation",
    ),
    fault=FaultSpec(
        name="certificate_update_sent_as_install_21",
        description="Forwards an update request as an installation request.",
        expected_case="TC_M_28_CS",
        expected_check="M28: the request asks the CSMS for action Update",
        station_switch="certificate_update_sent_as_install",
    ),
)
async def tc_m_28_cs(ctx: CaseContext) -> None:
    await run_certificate_installation_cs(ctx, label="M28", action="Update", accepted=True)
    check_station_payloads(ctx, "tc_m_28_cs")


@case21(
    id="TC_M_29_CS",
    block=BLOCK,
    title="Certificate Update EV - Failed",
    purpose="A Failed answer to the update request authorizes nothing.",
    requirements="M02.FR.01",
    preconditions="EVConnectedPreSession, V2GRootCertificate and MORootCertificate installed",
    assertions=(
        "the station sends a Get15118EVCertificateRequest",
        "the request asks the CSMS for action Update",
        "the station reports the Failed answer",
        "no AuthorizeRequest follows a Failed certificate installation",
    ),
    fault=FaultSpec(
        name="certificate_update_failed_accepted_21",
        description="Reports a Failed certificate update as accepted.",
        expected_case="TC_M_29_CS",
        expected_check="M29: the station reports the Failed answer",
        station_switch="certificate_install_failed_accepted",
    ),
)
async def tc_m_29_cs(ctx: CaseContext) -> None:
    await run_certificate_installation_cs(ctx, label="M29", action="Update", accepted=False)
    check_station_payloads(ctx, "tc_m_29_cs")


@case21(
    id="TC_M_24_CS",
    block=BLOCK,
    title="Get Charging Station Certificate status - Success",
    purpose="The station asks the CSMS for the status of its V2G certificate chain and keeps the answer.",
    requirements="M06.FR.06, M06.FR.07",
    preconditions="RenewV2GChargingStationCertificate",
    assertions=(
        "the station asks the CSMS for the status of each certificate it holds",
        "every request names a certificate serial number",
        "the station records the Accepted status for every certificate",
    ),
    fault=FaultSpec(
        name="certificate_status_not_requested_21",
        description="Never asks the CSMS for the status of its certificates.",
        expected_case="TC_M_24_CS",
        expected_check="M24: the station asks the CSMS for the status of each certificate it holds",
        station_switch="certificate_status_not_requested",
    ),
)
async def tc_m_24_cs(ctx: CaseContext) -> None:
    await run_certificate_status_cs(ctx, label="M24", accepted=True)
    check_station_payloads(ctx, "tc_m_24_cs")


@case21(
    id="TC_M_25_CS",
    block=BLOCK,
    title="Get Charging Station Certificate status - Rejected",
    purpose="A Failed certificate status is recorded as failed and does not break the session.",
    requirements="M06.FR.04",
    preconditions="RenewV2GChargingStationCertificate",
    assertions=(
        "the station asks the CSMS for the status of each certificate it holds",
        "the station records the Failed answer it was given",
        "the station stays connected after a Failed certificate status",
    ),
    fault=FaultSpec(
        name="certificate_status_ignored_21",
        description="Records a Failed certificate status as accepted.",
        expected_case="TC_M_25_CS",
        expected_check="M25: the station records the Failed answer it was given",
        station_switch="certificate_status_ignored",
    ),
)
async def tc_m_25_cs(ctx: CaseContext) -> None:
    await run_certificate_status_cs(ctx, label="M25", accepted=False)
    check_station_payloads(ctx, "tc_m_25_cs")


@case21(
    id="TC_M_23_CS",
    block=BLOCK,
    title="Delete a certificate from a Charging Station - Unable to delete the Charging Station Certificate",
    purpose="A certificate the station needs to stay connected is not deleted, and the station says so.",
    requirements="M04.FR.01, M04.FR.06",
    assertions=("DeleteCertificateResponse status is NotFound or Failed", "the CSMS root is still listed"),
    fault=FaultSpec(
        name="station_certificate_deleted_21",
        description="Deletes the certificate it uses to talk to the CSMS.",
        expected_case="TC_M_23_CS",
        expected_check="the CSMS root is still listed",
        station_switch="station_certificate_deleted",
    ),
    notes=(
        "The 2.0.1 Edition 4 document carries the same case under requirement M03.FR.02; the requirement "
        "ids differ between the two documents, the behaviour asked for does not."
    ),
)
async def tc_m_23_cs_21(ctx: CaseContext) -> None:
    await _run_m_23_cs(ctx)
    check_station_payloads(ctx, "tc_m_23_cs_21")


#: The TLS handshake these two cases turn on is the same in both documents, so the
#: 2.1 registrations reuse the 2.0.1 case's configure and server options.
_M_30_TWIN = {case.id: case for case in _CASES}["TC_M_30_CS"]
_M_31_TWIN = {case.id: case for case in _CASES}["TC_M_31_CS"]


@case21(
    id="TC_M_30_CS",
    block=BLOCK,
    title="Install CA certificate - AdditionalRootCertificateCheck - Reconnect using new CSMS Root - Success",
    purpose="After a reset the station reconnects with the new CSMS root and drops the old one.",
    requirements="M01.FR.04",
    assertions=(
        "the station is registered again after the migration",
        "the old CSMS root is no longer listed",
        "the new CSMS root is listed",
    ),
    fault=FaultSpec(
        name="old_root_kept_after_migration_21",
        description="Keeps trusting the old CSMS root after a successful migration.",
        expected_case="TC_M_30_CS",
        expected_check="the old CSMS root is no longer listed",
        station_switch="old_root_kept_after_migration",
    ),
    configure=_M_30_TWIN.configure,
    csms_tls=_M_30_TWIN.csms_tls,
)
async def tc_m_30_cs_21(ctx: CaseContext) -> None:
    await _run_m_30_cs(ctx)
    check_station_payloads(ctx, "tc_m_30_cs_21")


@case21(
    id="TC_M_31_CS",
    block=BLOCK,
    title="Install CA certificate - AdditionalRootCertificateCheck - Reconnect using new CSMS Root - Fallback mechanism",
    purpose="When the new root does not work the station falls back and keeps the old root installed.",
    requirements="M01.FR.04",
    assertions=("the station falls back to the previous profile", "the old CSMS root is still listed"),
    fault=FaultSpec(
        name="old_root_dropped_on_failed_migration_21",
        description="Drops the old CSMS root although the new one never worked.",
        expected_case="TC_M_31_CS",
        expected_check="the old CSMS root is still listed",
        station_switch="old_root_dropped_on_failed_migration",
    ),
    configure=_M_31_TWIN.configure,
    csms_tls=_M_31_TWIN.csms_tls,
)
async def tc_m_31_cs_21(ctx: CaseContext) -> None:
    await _run_m_31_cs(ctx)
    check_station_payloads(ctx, "tc_m_31_cs_21")


@case21(
    id="TC_M_100_CS",
    block=BLOCK,
    title="Certificate Installation EV - ISO 15118-20",
    purpose=(
        "Over an ISO 15118-20 session the station forwards each certificate the EV installs, says how many "
        "chains it can hold, and updates an existing contract instead of adding another."
    ),
    requirements="M01.FR.01, M01.FR.04",
    preconditions="the station supports ISO 15118-20, V2G and MO roots installed, EVConnectedPreSession",
    assertions=(
        "the station forwards each certificate the EV installs",
        "the first two requests install and the third updates",
        "every request says how many chains the station can hold",
        "the station accepts every installation the CSMS confirms",
    ),
    fault=FaultSpec(
        name="max_contract_chains_omitted_21",
        description="Leaves maximumContractCertificateChains out of the ISO 15118-20 certificate request.",
        expected_case="TC_M_100_CS",
        expected_check="TC_M_100: every request says how many chains the station can hold",
        station_switch="max_contract_chains_omitted",
    ),
    notes=(
        "The ISO 15118-20 exchange itself is EXI encoded and out of reach for this suite, so the case drives "
        "the OCPP half: the requests the station sends and what it does with the answers. maximumContractCertificateChains "
        "is defined by the 2.1 message set and not by the 2.0.1 schema the suite validates against, so it is "
        "asserted directly rather than through the schema.",
        "Errata 2026-11 6.2.52 (pages 664/665) reduces this case to two installations and then an "
        "update; the case already sends exactly that - two Install requests and one Update, with "
        "maximumContractCertificateChains on each - so the reduction needed no change here.",
    ),
)
async def tc_m_100_cs_21(ctx: CaseContext) -> None:
    from ..cases.m_edition4 import _accepted_install_response, _iso15118_memory_state

    await common.booted(ctx)
    await _iso15118_memory_state(ctx)
    await common.ev_connected_pre_session(ctx)
    ctx.csms.set_default("Get15118EVCertificate", _accepted_install_response())
    results = []
    for action in ("Install", "Install", "Update"):
        results.append(await ctx.cp.request_contract_certificate(action=action, schema_version="ISO15118-20"))
    calls = [frame.payload or {} for frame in ctx.cp_calls("Get15118EVCertificate")]
    ctx.check(
        "TC_M_100: the station forwards each certificate the EV installs",
        len(calls) == 3,
        f"Get15118EVCertificateRequests={calls}",
    )
    ctx.check_equal(
        "TC_M_100: the first two requests install and the third updates",
        [call.get("action") for call in calls],
        ["Install", "Install", "Update"],
    )
    chains = [call.get("maximumContractCertificateChains") for call in calls]
    ctx.check(
        "TC_M_100: every request says how many chains the station can hold",
        bool(chains) and all(value == ctx.cp.cfg.number_of_supported_ev_certificates for value in chains),
        f"maximumContractCertificateChains={chains}",
    )
    ctx.check(
        "TC_M_100: the station accepts every installation the CSMS confirms",
        len(results) == 3 and all(result.get("status") == "Accepted" for result in results),
        f"results={results}",
    )
    check_station_payloads(ctx, "tc_m_100_cs_21")


@case21(
    id="TC_M_101_CS",
    block=BLOCK,
    title="Install CA certificate - OEMRootCertificate",
    purpose=(
        "A root CA the CSMS installs as an OEM root is stored and appears in the station's certificate list, "
        "which is what an ISO 15118-20 session validates against."
    ),
    requirements="M05.FR.01, M05.FR.02",
    preconditions="the station supports ISO 15118-20",
    assertions=(
        "the station accepts the OEM root the CSMS installs",
        "the station lists the OEM root it installed",
    ),
    fault=FaultSpec(
        name="oem_root_not_listed_21",
        description="Stores the OEM root the CSMS installs but leaves it out of the certificate list.",
        expected_case="TC_M_101_CS",
        expected_check="TC_M_101: GetInstalledCertificateIds lists the installed OEMRootCertificate",
        station_switch="oem_root_not_listed",
    ),
    notes=(
        "SecurityCtrlr.AdditionalRootCertificateCheck is false in the default configuration, so a CA root "
        "stands in for a vendor specific OEM root; with the check enabled a custom OEM root would be needed.",
        "Errata 2026-11 6.2.53 (page 666) removed the document's own note about "
        "AdditionalRootCertificateCheck. The condition still holds for this station - the setting decides "
        "whether an OEM root has to be custom - so the case keeps saying so, and this note records that the "
        "document no longer does.",
    ),
)
async def tc_m_101_cs_21(ctx: CaseContext) -> None:
    await _install_then_list(ctx, "TC_M_101", "OEMRootCertificate", "mo-root.pem")
    check_station_payloads(ctx, "tc_m_101_cs_21")
