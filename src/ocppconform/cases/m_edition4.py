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

from .. import tls, x509
from ..case import CaseContext, case
from ..faults import FaultSpec
from . import _common as common

BLOCK = "M"
DOC = "OCPP 2.0.1 Part 6, Edition 4 (2025-12-03)"


def _pem(name: str) -> str:
    return (tls.CERT_DIR / name).read_text(encoding="utf-8")


def _serial(name: str) -> str:
    return x509.first_certificate(_pem(name)).serial.upper()


async def _install(ctx: CaseContext, certificate_type: str, name: str) -> dict:
    return await ctx.send("InstallCertificate", {"certificateType": certificate_type, "certificate": _pem(name)})


async def _installed(ctx: CaseContext, certificate_type: str) -> dict:
    return await ctx.send("GetInstalledCertificateIds", {"certificateType": certificate_type})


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
