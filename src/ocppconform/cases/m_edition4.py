"""OCPP 2.0.1 Edition 4 block M - certificate management, the ISO 15118 roots.

These four cases are the memory states M_03 and M_04 execute, written out: a V2G
or mobility operator root is installed, and then it has to be listed with the
hash data the CSMS can match it by. The certificate checks are structural - the
station parses the certificate and keeps it, and the listing reports its serial
and issuer hashes - which is what the document's validations ask for.

Edition 4 added these cases to 2.0.1, so this module is their home and the 2.1
list reuses the bodies.
"""

from __future__ import annotations

import base64

from .. import pnc, tls, x509
from ..case import CaseContext, case
from ..faults import FaultSpec
from . import _common as common

BLOCK = "M"
DOC = "OCPP 2.0.1 Part 6, Edition 4 (2025-12-03)"
#: The EMAID the contract certificate fixtures carry.
EMAID = "DE-8AC-1234567"


def _pem(name: str) -> str:
    return (tls.CERT_DIR / name).read_text(encoding="utf-8")


def _serial(name: str) -> str:
    return x509.first_certificate(_pem(name)).serial.upper()


async def _install(ctx: CaseContext, certificate_type: str, name: str) -> dict:
    return await ctx.send("InstallCertificate", {"certificateType": certificate_type, "certificate": _pem(name)})


async def _installed(ctx: CaseContext, certificate_type: str) -> dict:
    return await ctx.send("GetInstalledCertificateIds", {"certificateType": [certificate_type]})


def _chain_for(response: dict, certificate_type: str) -> dict | None:
    for chain in response.get("certificateHashDataChain") or []:
        if chain.get("certificateType") == certificate_type:
            return chain
    return None


def _serials(response: dict, certificate_type: str) -> list[str]:
    return [
        (chain.get("certificateHashData") or {}).get("serialNumber")
        for chain in response.get("certificateHashDataChain") or []
        if chain.get("certificateType") == certificate_type
    ]


async def _install_then_list(ctx: CaseContext, label: str, certificate_type: str, fixture: str) -> None:
    """The two reusable states a M_03 or M_04 case is made of."""
    await common.booted(ctx)
    installed = await _install(ctx, certificate_type, fixture)
    ctx.check_equal(f"{label}: InstallCertificateResponse status is Accepted", installed.get("status"), "Accepted")
    serial = _serial(fixture)
    listing = await _installed(ctx, certificate_type)
    ctx.check_equal(f"{label}: GetInstalledCertificateIdsResponse status is Accepted", listing.get("status"), "Accepted")
    ctx.check(
        f"{label}: GetInstalledCertificateIds lists the installed {certificate_type}",
        serial in _serials(listing, certificate_type),
        f"serials={_serials(listing, certificate_type)} expected={serial}",
    )


async def _list_after_memory_state(ctx: CaseContext, label: str, certificate_type: str, fixture: str) -> None:
    """The M_14 and M_16 shape: the certificate is in memory, the case lists it."""
    await common.booted(ctx)
    installed = await _install(ctx, certificate_type, fixture)
    ctx.check_equal(f"setup: the {certificate_type} is installed", installed.get("status"), "Accepted")
    listing = await _installed(ctx, certificate_type)
    ctx.check_equal(f"{label}: GetInstalledCertificateIdsResponse status is Accepted", listing.get("status"), "Accepted")
    chain = _chain_for(listing, certificate_type)
    ctx.check(
        f"{label}: the listing names certificateType {certificate_type}",
        chain is not None,
        f"types={[c.get('certificateType') for c in listing.get('certificateHashDataChain') or []]}",
    )
    if chain is None:
        return
    hash_data = chain.get("certificateHashData") or {}
    ctx.check_equal(
        f"{label}: the hash data carries the certificate serial number",
        hash_data.get("serialNumber"),
        _serial(fixture),
    )
    ctx.check(
        f"{label}: the hash data names the hash algorithm",
        hash_data.get("hashAlgorithm") == "SHA256",
        f"hashAlgorithm={hash_data.get('hashAlgorithm')}",
    )


@case(
    id="TC_M_03_CS",
    block=BLOCK,
    title="Install CA certificate - V2GRootCertificate",
    part6=f"{DOC}, TC_M_03_CS",
    purpose="A V2G root certificate is installed and then listed with its hash data.",
    requirements="M05.FR.01, M05.FR.02",
    assertions=(
        "InstallCertificateResponse status is Accepted",
        "GetInstalledCertificateIdsResponse status is Accepted",
        "GetInstalledCertificateIds lists the installed V2GRootCertificate",
    ),
    fault=FaultSpec(
        name="install_v2g_root_not_stored",
        description="Accepts a V2G root certificate but does not store it.",
        expected_case="TC_M_03_CS",
        expected_check="M03: GetInstalledCertificateIds lists the installed V2GRootCertificate",
    ),
)
async def tc_m_03_cs(ctx: CaseContext) -> None:
    await _install_then_list(ctx, "M03", "V2GRootCertificate", "root-ca-2.pem")


@case(
    id="TC_M_04_CS",
    block=BLOCK,
    title="Install CA certificate - MORootCertificate",
    part6=f"{DOC}, TC_M_04_CS",
    purpose="A mobility operator root certificate is installed and then listed with its hash data.",
    requirements="M05.FR.01, M05.FR.02",
    assertions=(
        "InstallCertificateResponse status is Accepted",
        "GetInstalledCertificateIdsResponse status is Accepted",
        "GetInstalledCertificateIds lists the installed MORootCertificate",
    ),
    fault=FaultSpec(
        name="install_mo_root_not_stored",
        description="Accepts a mobility operator root certificate but does not store it.",
        expected_case="TC_M_04_CS",
        expected_check="M04: GetInstalledCertificateIds lists the installed MORootCertificate",
    ),
)
async def tc_m_04_cs(ctx: CaseContext) -> None:
    await _install_then_list(ctx, "M04", "MORootCertificate", "mo-root.pem")


@case(
    id="TC_M_14_CS",
    block=BLOCK,
    title="Retrieve certificates from Charging Station - V2GRootCertificate",
    part6=f"{DOC}, TC_M_14_CS",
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
        name="installed_ids_wrong_type",
        description="Reports an installed certificate under the wrong certificateType.",
        expected_case="TC_M_14_CS",
        expected_check="M14: the listing names certificateType V2GRootCertificate",
    ),
)
async def tc_m_14_cs(ctx: CaseContext) -> None:
    await _list_after_memory_state(ctx, "M14", "V2GRootCertificate", "root-ca-2.pem")


@case(
    id="TC_M_16_CS",
    block=BLOCK,
    title="Retrieve certificates from Charging Station - MORootCertificate",
    part6=f"{DOC}, TC_M_16_CS",
    purpose="A station holding a mobility operator root reports it, with its hash data.",
    requirements="M03.FR.01, M03.FR.03, M03.FR.04",
    preconditions="CertificateInstalled for certificateType MORootCertificate",
    assertions=(
        "GetInstalledCertificateIdsResponse status is Accepted",
        "the listing names certificateType MORootCertificate",
        "the hash data carries the certificate serial number",
    ),
    fault=FaultSpec(
        name="installed_ids_omits_mo_root",
        description="Leaves a stored mobility operator root out of the listing.",
        expected_case="TC_M_16_CS",
        expected_check="M16: the listing names certificateType MORootCertificate",
    ),
)
async def tc_m_16_cs(ctx: CaseContext) -> None:
    await _list_after_memory_state(ctx, "M16", "MORootCertificate", "mo-root.pem")


async def _renew_v2g_certificate(ctx: CaseContext) -> None:
    """Memory state RenewV2GChargingStationCertificate: the station holds a V2G chain."""
    await common.booted(ctx)
    await _install(ctx, "V2GRootCertificate", "root-ca-1.pem")
    trigger = await ctx.send("TriggerMessage", {"requestedMessage": "SignV2GCertificate"})
    ctx.check_equal("setup: TriggerMessageResponse.status is Accepted", trigger.get("status"), "Accepted")
    await ctx.settle(0.4)
    signed = await ctx.send(
        "CertificateSigned",
        {"certificateChain": _pem("chain-valid.pem"), "certificateType": "V2GCertificate"},
    )
    ctx.check_equal("setup: CertificateSignedResponse.status is Accepted", signed.get("status"), "Accepted")


async def run_m_15_cs(ctx: CaseContext) -> None:
    """The station reports an installed V2G chain, with the certificates under the leaf."""
    await _renew_v2g_certificate(ctx)
    listing = await _installed(ctx, "V2GCertificateChain")
    ctx.check_equal("M15: GetInstalledCertificateIdsResponse status is Accepted", listing.get("status"), "Accepted")
    chain = _chain_for(listing, "V2GCertificateChain")
    ctx.check(
        "M15: the listing names certificateType V2GCertificateChain",
        chain is not None,
        f"types={[c.get('certificateType') for c in listing.get('certificateHashDataChain') or []]}",
    )
    if chain is None:
        return
    children = chain.get("childCertificateHashData") or []
    ctx.check(
        "M15: the chain lists the certificates below the leaf in childCertificateHashData",
        bool(children) and all((child or {}).get("serialNumber") for child in children),
        f"childCertificateHashData={children}",
    )


@case(
    id="TC_M_15_CS",
    block=BLOCK,
    title="Retrieve certificates from Charging Station - V2GCertificateChain",
    part6=f"{DOC}, TC_M_15_CS",
    purpose="A station holding a V2G certificate chain reports the leaf and the certificates under it.",
    requirements="M03.FR.01, M03.FR.03, M03.FR.04, M03.FR.05",
    preconditions="RenewV2GChargingStationCertificate",
    assertions=(
        "GetInstalledCertificateIdsResponse status is Accepted",
        "the listing names certificateType V2GCertificateChain",
        "the chain lists the certificates below the leaf in childCertificateHashData",
    ),
    fault=FaultSpec(
        name="v2g_chain_listed_without_children",
        description="Reports a V2G chain as a bare leaf, with no childCertificateHashData.",
        expected_case="TC_M_15_CS",
        expected_check="M15: the chain lists the certificates below the leaf in childCertificateHashData",
    ),
)
async def tc_m_15_cs(ctx: CaseContext) -> None:
    await run_m_15_cs(ctx)


async def _iso15118_memory_state(ctx: CaseContext) -> None:
    """Memory State: a V2G root and a mobility operator root are installed."""
    for certificate_type, fixture in (("V2GRootCertificate", "root-ca-1.pem"), ("MORootCertificate", "mo-root.pem")):
        response = await _install(ctx, certificate_type, fixture)
        ctx.check_equal(f"setup: the {certificate_type} is installed", response.get("status"), "Accepted")


def _accepted_install_response() -> dict:
    """A certificate installation response: a base64 encoded chain for the EV."""
    return {
        "status": "Accepted",
        "exiResponse": base64.b64encode(_pem("contract-cert-valid.pem").encode("utf-8")).decode("ascii"),
    }


async def run_certificate_installation_cs(ctx: CaseContext, *, label: str, action: str, accepted: bool) -> None:
    """The EV asks to install or update its contract certificate; the station forwards it."""
    await common.booted(ctx)
    await _iso15118_memory_state(ctx)
    await common.ev_connected_pre_session(ctx)
    if accepted:
        ctx.csms.set_default("Get15118EVCertificate", _accepted_install_response())
        ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": "Accepted"}, "certificateStatus": "Accepted"})
    else:
        # The response requires exiResponse whatever the status says, so a refused
        # exchange answers with an empty one.
        ctx.csms.set_default("Get15118EVCertificate", {"status": "Failed", "exiResponse": ""})
    result = await ctx.cp.request_contract_certificate(action=action)
    calls = ctx.cp_calls("Get15118EVCertificate")
    ctx.check(
        f"{label}: the station sends a Get15118EVCertificateRequest",
        bool(calls),
        f"Get15118EVCertificateRequests={[f.payload for f in calls]}",
    )
    if calls:
        payload = calls[-1].payload or {}
        ctx.check_schema(
            "Get15118EVCertificateRequest", payload, label=f"{label}: the Get15118EVCertificateRequest matches the 2.0.1 schema"
        )
        ctx.check_equal(f"{label}: the request asks the CSMS for action {action}", payload.get("action"), action)
    if accepted:
        ctx.check_equal(f"{label}: the station reports the Accepted answer", result.get("status"), "Accepted")
        ctx.check_equal(f"{label}: the station installs the contract certificate", result.get("installation"), pnc.ACCEPTED)
        before = len(ctx.cp_calls("Authorize"))
        await ctx.cp.present_contract_certificate(emaid=EMAID)
        ctx.check(
            f"{label}: an AuthorizeRequest follows the installation",
            len(ctx.cp_calls("Authorize")) > before,
            f"AuthorizeRequests={[f.payload for f in ctx.cp_calls('Authorize')]}",
        )
    else:
        ctx.check_equal(f"{label}: the station reports the Failed answer", result.get("status"), "Failed")
        await ctx.settle(0.3)
        ctx.check(
            f"{label}: no AuthorizeRequest follows a Failed certificate installation",
            not ctx.cp_calls("Authorize"),
            f"AuthorizeRequests={[f.payload for f in ctx.cp_calls('Authorize')]}",
        )


@case(
    id="TC_M_26_CS",
    block=BLOCK,
    title="Certificate Installation EV - ISO15118-2 - Success",
    part6=f"{DOC}, TC_M_26_CS",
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
        name="certificate_install_not_forwarded",
        description="Handles the EV's installation request itself instead of forwarding it to the CSMS.",
        expected_case="TC_M_26_CS",
        expected_check="M26: the station sends a Get15118EVCertificateRequest",
    ),
)
async def tc_m_26_cs(ctx: CaseContext) -> None:
    await run_certificate_installation_cs(ctx, label="M26", action="Install", accepted=True)


@case(
    id="TC_M_27_CS",
    block=BLOCK,
    title="Certificate Installation EV - Failed",
    part6=f"{DOC}, TC_M_27_CS",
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
        name="certificate_install_failed_accepted",
        description="Reports a Failed certificate installation as accepted.",
        expected_case="TC_M_27_CS",
        expected_check="M27: the station reports the Failed answer",
    ),
)
async def tc_m_27_cs(ctx: CaseContext) -> None:
    await run_certificate_installation_cs(ctx, label="M27", action="Install", accepted=False)


@case(
    id="TC_M_28_CS",
    block=BLOCK,
    title="Certificate Update EV - Success",
    part6=f"{DOC}, TC_M_28_CS",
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
        name="certificate_update_sent_as_install",
        description="Forwards an update request as an installation request.",
        expected_case="TC_M_28_CS",
        expected_check="M28: the request asks the CSMS for action Update",
    ),
)
async def tc_m_28_cs(ctx: CaseContext) -> None:
    await run_certificate_installation_cs(ctx, label="M28", action="Update", accepted=True)


@case(
    id="TC_M_29_CS",
    block=BLOCK,
    title="Certificate Update EV - Failed",
    part6=f"{DOC}, TC_M_29_CS",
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
        name="certificate_update_failed_accepted",
        description="Reports a Failed certificate update as accepted.",
        expected_case="TC_M_29_CS",
        expected_check="M29: the station reports the Failed answer",
        station_switch="certificate_install_failed_accepted",
    ),
)
async def tc_m_29_cs(ctx: CaseContext) -> None:
    await run_certificate_installation_cs(ctx, label="M29", action="Update", accepted=False)


async def run_certificate_status_cs(ctx: CaseContext, *, label: str, accepted: bool) -> None:
    """The station asks the CSMS about the revocation status of its certificates."""
    await _renew_v2g_certificate(ctx)
    if accepted:
        ctx.csms.set_default(
            "GetCertificateStatus",
            {"status": "Accepted", "ocspResult": base64.b64encode(b"ocsp-response-placeholder").decode("ascii")},
        )
    else:
        ctx.csms.set_default("GetCertificateStatus", {"status": "Failed"})
    results = await ctx.cp.check_certificate_status()
    calls = ctx.cp_calls("GetCertificateStatus")
    ctx.check(
        f"{label}: the station asks the CSMS for the status of each certificate it holds",
        bool(calls) and len(calls) == len(results) and len(results) >= 2,
        f"{len(calls)} GetCertificateStatusRequest(s) for {len(results)} certificate(s)",
    )
    if calls:
        ctx.check_schema(
            "GetCertificateStatusRequest",
            calls[-1].payload or {},
            label=f"{label}: the GetCertificateStatusRequest matches the 2.0.1 schema",
        )
        serials = [
            ((frame.payload or {}).get("ocspRequestData") or {}).get("serialNumber") for frame in calls
        ]
        ctx.check(
            f"{label}: every request names a certificate serial number",
            all(serials),
            f"serialNumbers={serials}",
        )
    if accepted:
        ctx.check(
            f"{label}: the station records the Accepted status for every certificate",
            bool(results) and all(item["status"] == "Accepted" for item in results),
            f"statuses={results}",
        )
    else:
        ctx.check(
            f"{label}: the station records the Failed answer it was given",
            bool(results) and all(item["status"] == "Failed" for item in results),
            f"statuses={results} cp_statuses={ctx.cp.certificate_statuses}",
        )
        ctx.check(
            f"{label}: the station stays connected after a Failed certificate status",
            ctx.cp.online,
            f"online={ctx.cp.online} errors={ctx.cp.errors[-3:]}",
        )


@case(
    id="TC_M_24_CS",
    block=BLOCK,
    title="Get Charging Station Certificate status - Success",
    part6=f"{DOC}, TC_M_24_CS",
    purpose="The station asks the CSMS for the status of its V2G certificate chain and keeps the answer.",
    requirements="M06.FR.06, M06.FR.07",
    preconditions="RenewV2GChargingStationCertificate",
    assertions=(
        "the station asks the CSMS for the status of each certificate it holds",
        "every request names a certificate serial number",
        "the station records the Accepted status for every certificate",
    ),
    fault=FaultSpec(
        name="certificate_status_not_requested",
        description="Never asks the CSMS for the status of its certificates.",
        expected_case="TC_M_24_CS",
        expected_check="M24: the station asks the CSMS for the status of each certificate it holds",
    ),
)
async def tc_m_24_cs(ctx: CaseContext) -> None:
    await run_certificate_status_cs(ctx, label="M24", accepted=True)


@case(
    id="TC_M_25_CS",
    block=BLOCK,
    title="Get Charging Station Certificate status - Rejected",
    part6=f"{DOC}, TC_M_25_CS",
    purpose="A Failed certificate status is recorded as failed and does not break the session.",
    requirements="M06.FR.04",
    preconditions="RenewV2GChargingStationCertificate",
    assertions=(
        "the station asks the CSMS for the status of each certificate it holds",
        "the station records the Failed answer it was given",
        "the station stays connected after a Failed certificate status",
    ),
    fault=FaultSpec(
        name="certificate_status_ignored",
        description="Records a Failed certificate status as accepted.",
        expected_case="TC_M_25_CS",
        expected_check="M25: the station records the Failed answer it was given",
    ),
)
async def tc_m_25_cs(ctx: CaseContext) -> None:
    await run_certificate_status_cs(ctx, label="M25", accepted=False)
