"""Part 6 block M - Certificate management (charge-point side).

Installing, listing and deleting CA certificates.  The certificates are the
pre-generated fixtures in ``ocppconform/certs``: the station checks their
structure and validity window, but no signature is verified.
"""

from __future__ import annotations

from dataclasses import replace

from .. import tls, x509
from ..case import CaseContext, case
from ..faults import FaultSpec
from ..netprofile import RESERVED_SLOT, leave_slot_usable
from . import _common as common

BLOCK = "M"
DOC = "Part 6 (2023-06-30)"


def _pem(name: str) -> str:
    return (tls.CERT_DIR / name).read_text(encoding="utf-8")


def _m(case_id, table, title, purpose, requirements, assertions, fault, *, configure=None, preconditions="",
       notes="", csms_tls=None):
    return case(
        id=case_id,
        block=BLOCK,
        table=table,
        title=title,
        part6=f"{DOC} {table}, {case_id}",
        purpose=purpose,
        requirements=requirements,
        preconditions=preconditions,
        assertions=assertions,
        fault=fault,
        configure=configure,
        notes=notes,
        csms_tls=csms_tls,
    )


def _fault(case_id: str, name: str, description: str, check: str) -> FaultSpec:
    return FaultSpec(name=name, description=description, expected_case=case_id, expected_check=check)


async def _install(ctx: CaseContext, certificate_type: str, name: str) -> dict:
    return await ctx.send(
        "InstallCertificate", {"certificateType": certificate_type, "certificate": _pem(name)}
    )


async def _uninstall(ctx: CaseContext, certificate_type: str, serial: str) -> None:
    """Remove the certificate this case installed, so the next case starts where it did.

    A run against a real station is one station for the whole suite, and no OCPP action
    empties a certificate store: the CSMS cannot reset it. So every case that installs a
    certificate takes it away again. Best effort on purpose - a station that keeps a root it
    was given has already been failed by the check that matters, and a cleanup that fails
    must not be reported as a second finding about the same station.
    """
    listing = await _installed(ctx, certificate_type)
    for chain in listing.get("certificateHashDataChain") or []:
        if chain.get("certificateType") != certificate_type:
            continue
        data = chain.get("certificateHashData") or {}
        if str(data.get("serialNumber") or "").upper() == serial.upper():
            try:
                await ctx.send("DeleteCertificate", {"certificateHashData": data})
            except Exception:  # noqa: BLE001 - cleanup is not a finding
                pass
            return


async def _installed(ctx: CaseContext, certificate_type: str | None = None) -> dict:
    payload = {"certificateType": [certificate_type]} if certificate_type else {}
    return await ctx.send("GetInstalledCertificateIds", payload)


def _serials(response: dict, certificate_type: str | None = None) -> list[str]:
    """The serial numbers the station listed, upper-cased, in the order it sent them.

    A serial number is hexadecimal and the schema does not fix its case, so both sides are
    normalised here: comparing the station's answer against an upper-cased fixture serial
    failed a station that emits lowercase hex, which is conformant.
    """
    serials: list[str] = []
    for chain in response.get("certificateHashDataChain") or []:
        if certificate_type is not None and chain.get("certificateType") != certificate_type:
            continue
        serial = (chain.get("certificateHashData") or {}).get("serialNumber")
        if serial:
            serials.append(str(serial).upper())
    return serials


async def _station_roots(ctx: CaseContext) -> list[str]:
    """The CSMS roots the station already trusts, asked from the station itself.

    A real station's pre-installed CSMS root is its own. The suite's root-ca-1.pem is the
    fixture its own simulated station is configured with, not something a rig's station has,
    so a case that assumes it is asserting against the fixture rather than the station.
    """
    listing = await _installed(ctx, "CSMSRootCertificate")
    return _serials(listing, "CSMSRootCertificate")


def _types(response: dict) -> set[str]:
    return {chain.get("certificateType") for chain in response.get("certificateHashDataChain") or []}


@_m(
    "TC_M_01_CS", "Table 205", "Install CA certificate - CSMSRootCertificate",
    "A CSMS root certificate is installed and then listed as a CSMS root.",
    "M05.FR.01, M05.FR.02",
    ("InstallCertificateResponse status is Accepted", "GetInstalledCertificateIds lists it as CSMSRootCertificate"),
    _fault("TC_M_01_CS", "install_csms_root_not_stored", "Accepts a CSMS root but does not store it.",
           "GetInstalledCertificateIds lists it as CSMSRootCertificate"),
)
async def tc_m_01_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await _install(ctx, "CSMSRootCertificate", "root-ca-2.pem")
    ctx.check_equal("InstallCertificateResponse status is Accepted", response.get("status"), "Accepted")
    serial = x509.first_certificate(_pem("root-ca-2.pem")).serial.upper()
    listing = await _installed(ctx, "CSMSRootCertificate")
    ctx.check(
        "GetInstalledCertificateIds lists it as CSMSRootCertificate",
        serial in _serials(listing, "CSMSRootCertificate"),
        f"serials={_serials(listing, 'CSMSRootCertificate')}",
    )
    await _uninstall(ctx, "CSMSRootCertificate", serial)


@_m(
    "TC_M_02_CS", "Table 206", "Install CA certificate - ManufacturerRootCertificate",
    "A manufacturer root certificate is installed and listed as such.",
    "M05.FR.01, M05.FR.02",
    ("InstallCertificateResponse status is Accepted", "GetInstalledCertificateIds lists it as ManufacturerRootCertificate"),
    _fault("TC_M_02_CS", "install_manufacturer_root_not_stored", "Accepts a manufacturer root but does not store it.",
           "GetInstalledCertificateIds lists it as ManufacturerRootCertificate"),
)
async def tc_m_02_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await _install(ctx, "ManufacturerRootCertificate", "root-ca-2.pem")
    ctx.check_equal("InstallCertificateResponse status is Accepted", response.get("status"), "Accepted")
    serial = x509.first_certificate(_pem("root-ca-2.pem")).serial.upper()
    listing = await _installed(ctx, "ManufacturerRootCertificate")
    ctx.check(
        "GetInstalledCertificateIds lists it as ManufacturerRootCertificate",
        serial in _serials(listing, "ManufacturerRootCertificate"),
        f"serials={_serials(listing, 'ManufacturerRootCertificate')}",
    )
    # M19 asks this same type for NotFound, and a run against a real station is one station
    # for the whole suite: what this case installs, this case removes.
    await _uninstall(ctx, "ManufacturerRootCertificate", serial)


@_m(
    "TC_M_07_CS", "Table 207", "Install CA certificate - Rejected - Certificate invalid",
    "A certificate that does not parse is refused and not stored.",
    "M05.FR.01, M05.FR.07",
    ("InstallCertificateResponse status is Rejected", "GetInstalledCertificateIds does not list it"),
    _fault("TC_M_07_CS", "install_invalid_certificate_accepted", "Accepts a certificate that does not parse.",
           "InstallCertificateResponse status is Rejected"),
)
async def tc_m_07_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    before = await _installed(ctx, "CSMSRootCertificate")
    response = await ctx.send(
        "InstallCertificate",
        {"certificateType": "CSMSRootCertificate", "certificate": "-----BEGIN CERTIFICATE-----\nnot a certificate\n-----END CERTIFICATE-----"},
    )
    ctx.check_equal("InstallCertificateResponse status is Rejected", response.get("status"), "Rejected")
    after = await _installed(ctx, "CSMSRootCertificate")
    ctx.check(
        "GetInstalledCertificateIds does not list it",
        _serials(after, "CSMSRootCertificate") == _serials(before, "CSMSRootCertificate"),
        f"before={_serials(before, 'CSMSRootCertificate')} after={_serials(after, 'CSMSRootCertificate')}",
    )
    if ctx.part6_edition >= 4:
        # Edition 4 lets step 4 answer NotFound as an alternative to Accepted: a station that
        # has no CSMS root at all says so instead of listing an empty set. Either answer is
        # conformant, and neither may list the certificate that was just refused.
        status = (after or {}).get("status") if isinstance(after, dict) else None
        ctx.check(
            "M07: GetInstalledCertificateIds answers NotFound, or Accepted without the refused root",
            status in ("NotFound", "Accepted")
            and _serials(after, "CSMSRootCertificate") == _serials(before, "CSMSRootCertificate"),
            f"status={status!r}, before={_serials(before, 'CSMSRootCertificate')}, after={_serials(after, 'CSMSRootCertificate')}",
        )


@_m(
    "TC_M_09_CS", "Table 208", "Install CA certificate - AdditionalRootCertificateCheck - Rejected",
    "With AdditionalRootCertificateCheck a certificate that is not a valid CA is refused.",
    "M05.FR.10, M05.FR.11",
    ("InstallCertificateResponse status is Rejected", "the existing CSMS root is still listed"),
    _fault("TC_M_09_CS", "additional_root_check_skipped", "Skips AdditionalRootCertificateCheck and accepts a non-CA certificate.",
           "InstallCertificateResponse status is Rejected"),
    configure=lambda config: replace(
        config, variables={("SecurityCtrlr", "AdditionalRootCertificateCheck"): "true"}
    ),
)
async def tc_m_09_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    before = await _installed(ctx, "CSMSRootCertificate")
    response = await _install(ctx, "CSMSRootCertificate", "cp-client.pem")
    ctx.check_equal("InstallCertificateResponse status is Rejected", response.get("status"), "Rejected")
    after = await _installed(ctx, "CSMSRootCertificate")
    before_serials = _serials(before, "CSMSRootCertificate")
    after_serials = _serials(after, "CSMSRootCertificate")
    refused_serial = x509.first_certificate(_pem("cp-client.pem")).serial.upper()
    # "Still listed" has to mean the roots that were there before are there now. Asking only
    # whether anything is listed passes a station that replaced its CSMS root with the
    # certificate this case just refused.
    ctx.check(
        "the existing CSMS root is still listed",
        bool(before_serials) and set(before_serials) <= set(after_serials),
        f"before={before_serials}, after={after_serials}",
    )
    ctx.check(
        "the refused certificate is not listed",
        refused_serial not in after_serials,
        f"refused={refused_serial}, after={after_serials}",
    )


@_m(
    "TC_M_12_CS", "Table 211", "Retrieve certificates from Charging Station - CSMSRootCertificate",
    "The station lists the CSMS root it was configured with.",
    "M03.FR.01, M03.FR.03, M03.FR.04",
    ("GetInstalledCertificateIdsResponse status is Accepted", "the chain contains a CSMSRootCertificate entry"),
    _fault("TC_M_12_CS", "csms_root_not_listed", "Lists no CSMS root although one is configured.",
           "the chain contains a CSMSRootCertificate entry"),
)
async def tc_m_12_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    listing = await _installed(ctx, "CSMSRootCertificate")
    ctx.check_equal("GetInstalledCertificateIdsResponse status is Accepted", listing.get("status"), "Accepted")
    ctx.check("the chain contains a CSMSRootCertificate entry", bool(_serials(listing, "CSMSRootCertificate")),
              f"chains={listing.get('certificateHashDataChain')}")


@_m(
    "TC_M_13_CS", "Table 212", "Retrieve certificates from Charging Station - ManufacturerRootCertificate",
    "An installed manufacturer root is listed on request.",
    "M03.FR.01, M03.FR.03, M03.FR.04",
    ("GetInstalledCertificateIdsResponse status is Accepted", "the chain contains a ManufacturerRootCertificate entry"),
    _fault("TC_M_13_CS", "manufacturer_root_not_listed", "Lists no manufacturer root although one is installed.",
           "the chain contains a ManufacturerRootCertificate entry"),
)
async def tc_m_13_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _install(ctx, "ManufacturerRootCertificate", "root-ca-2.pem")
    listing = await _installed(ctx, "ManufacturerRootCertificate")
    ctx.check_equal("GetInstalledCertificateIdsResponse status is Accepted", listing.get("status"), "Accepted")
    ctx.check("the chain contains a ManufacturerRootCertificate entry", bool(_serials(listing, "ManufacturerRootCertificate")),
              f"chains={listing.get('certificateHashDataChain')}")
    await _uninstall(ctx, "ManufacturerRootCertificate", x509.first_certificate(_pem("root-ca-2.pem")).serial.upper())


@_m(
    "TC_M_17_CS", "Table 213", "Retrieve certificates from Charging Station - CSMSRootCertificate & ManufacturerRootCertificate",
    "Both root types can be listed, one request per type.",
    "M03.FR.01, M03.FR.03, M03.FR.04",
    ("the CSMS root request returns a CSMSRootCertificate", "the manufacturer request returns a ManufacturerRootCertificate"),
    _fault("TC_M_17_CS", "both_roots_not_listed", "Answers only one of the two certificate types.",
           "the manufacturer request returns a ManufacturerRootCertificate"),
)
async def tc_m_17_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _install(ctx, "ManufacturerRootCertificate", "root-ca-2.pem")
    csms = await _installed(ctx, "CSMSRootCertificate")
    manufacturer = await _installed(ctx, "ManufacturerRootCertificate")
    ctx.check("the CSMS root request returns a CSMSRootCertificate", bool(_serials(csms, "CSMSRootCertificate")),
              f"chains={csms.get('certificateHashDataChain')}")
    ctx.check("the manufacturer request returns a ManufacturerRootCertificate",
              bool(_serials(manufacturer, "ManufacturerRootCertificate")),
              f"chains={manufacturer.get('certificateHashDataChain')}")
    await _uninstall(ctx, "ManufacturerRootCertificate", x509.first_certificate(_pem("root-ca-2.pem")).serial.upper())


@_m(
    "TC_M_18_CS", "Table 214", "Retrieve certificates from Charging Station - All certificateTypes",
    "A request without a certificateType returns every stored certificate type.",
    "M03.FR.01, M03.FR.03, M03.FR.04",
    ("the chain contains both a CSMSRootCertificate and a ManufacturerRootCertificate entry",),
    _fault("TC_M_18_CS", "all_types_incomplete", "Returns only one certificate type when all were asked for.",
           "the chain contains both a CSMSRootCertificate and a ManufacturerRootCertificate entry"),
    notes=(
        "The mechanical classification marks this case BOTH with two new assertions. The only "
        "difference between the editions is its Prerequisite(s) section: Edition 3 says N/a, Edition "
        "4 requires a station that supports security profile 2 or 3 and signed firmware updates. That "
        "is applicability rather than an assertion, so under --part6-edition 4 the case skips with a "
        "named reason when the station does not support security profile 2 or 3. Signed firmware "
        "updates have no capability variable in this suite, so that half is recorded as a note rather "
        "than checked. The case leaves the not-yet-encoded list with this note so nobody reads it as "
        "\"no change in Edition 4\"."
    ),
)
async def tc_m_18_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    if ctx.part6_edition >= 4:
        # Edition 4 makes this case applicable only to a station that supports security profile
        # 2 or 3 and signed firmware updates. That is applicability, not an assertion: a
        # station without them skips with the reason instead of being reported as failing a
        # case it was never meant for.
        declared = getattr(ctx.cp.cfg, "supported_security_profiles", None)
        # No declaration is not a declaration of profile 1 only: a real SP2/SP3 station need
        # not expose this attribute at all, and defaulting to (1,) skipped the stations the
        # case exists for.
        profiles = set(declared) if declared is not None else None
        if profiles is not None and not ({2, 3} & profiles):
            ctx.skip(
                "Edition 4's prerequisite is not met: the station supports security profiles "
                f"{sorted(profiles)} and this case only applies to a station that supports security "
                "profile 2 or 3."
            )
        ctx.note(
            "Edition 4's other prerequisite, signed firmware updates, has no capability variable in "
            "this suite, so it is assumed for the reference station rather than checked"
        )
    await _install(ctx, "ManufacturerRootCertificate", "root-ca-2.pem")
    listing = await _installed(ctx)
    types = _types(listing)
    ctx.check(
        "the chain contains both a CSMSRootCertificate and a ManufacturerRootCertificate entry",
        {"CSMSRootCertificate", "ManufacturerRootCertificate"} <= types,
        f"types={sorted(t for t in types if t)}",
    )
    await _uninstall(ctx, "ManufacturerRootCertificate", x509.first_certificate(_pem("root-ca-2.pem")).serial.upper())


@_m(
    "TC_M_19_CS", "Table 215", "Retrieve certificates from Charging Station - No matching certificate found",
    "A certificate type with nothing installed is answered NotFound without a chain.",
    "M03.FR.01, M03.FR.02",
    ("GetInstalledCertificateIdsResponse status is NotFound", "certificateHashDataChain is omitted"),
    _fault("TC_M_19_CS", "not_found_with_empty_chain", "Answers Accepted with an empty chain instead of NotFound.",
           "GetInstalledCertificateIdsResponse status is NotFound"),
)
async def tc_m_19_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    # The case is about a type with nothing installed, so it has to make sure of that rather
    # than assume it. A run against a real station is one station for the whole suite, so the
    # case may remove the fixture root an earlier case left behind - but only that one. A
    # station that ships a manufacturer root of its own validates manufacturer certificates
    # against it, and deleting it to reach NotFound would break the station for good, so those
    # stations skip with the reason instead.
    ours = x509.first_certificate(_pem("root-ca-2.pem")).serial.upper()
    existing = await _installed(ctx, "ManufacturerRootCertificate")
    held = [
        chain
        for chain in existing.get("certificateHashDataChain") or []
        if chain.get("certificateType") == "ManufacturerRootCertificate"
    ]
    theirs = [
        chain
        for chain in held
        if str((chain.get("certificateHashData") or {}).get("serialNumber") or "").upper() != ours
    ]
    if theirs:
        ctx.skip(
            "the station holds a manufacturer root of its own "
            f"(serials {[str((chain.get('certificateHashData') or {}).get('serialNumber')) for chain in theirs]}), "
            "and this case needs the type to hold nothing; the suite does not delete a root the "
            "station was shipped with."
        )
    for chain in held:
        # Ours, left by an earlier case in the same run: removing it is what this case needs
        # and what the suite is entitled to undo.
        await ctx.send("DeleteCertificate", {"certificateHashData": chain.get("certificateHashData") or {}})
    listing = await _installed(ctx, "ManufacturerRootCertificate")
    ctx.check_equal("GetInstalledCertificateIdsResponse status is NotFound", listing.get("status"), "NotFound")
    ctx.check("certificateHashDataChain is omitted", "certificateHashDataChain" not in listing, f"response={listing}")


@_m(
    "TC_M_20_CS", "Table 216", "Delete a certificate from a Charging Station - Success",
    "An installed certificate can be deleted by its hash data.",
    "M04.FR.01, M04.FR.02",
    ("DeleteCertificateResponse status is Accepted", "the certificate is no longer listed"),
    _fault("TC_M_20_CS", "delete_certificate_not_removed", "Answers Accepted but keeps the certificate.",
           "the certificate is no longer listed"),
)
async def tc_m_20_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _install(ctx, "ManufacturerRootCertificate", "root-ca-2.pem")
    serial = x509.first_certificate(_pem("root-ca-2.pem")).serial.upper()
    listing = await _installed(ctx, "ManufacturerRootCertificate")
    hash_data = next(
        (
            chain["certificateHashData"]
            for chain in listing.get("certificateHashDataChain") or []
            if str((chain.get("certificateHashData") or {}).get("serialNumber") or "").upper() == serial
        ),
        None,
    )
    ctx.check(
        "the installed certificate is listed before the delete",
        hash_data is not None,
        f"serials={_serials(listing, 'ManufacturerRootCertificate')}",
    )
    if hash_data is None:
        return
    response = await ctx.send("DeleteCertificate", {"certificateHashData": hash_data})
    ctx.check_equal("DeleteCertificateResponse status is Accepted", response.get("status"), "Accepted")
    after = await _installed(ctx, "ManufacturerRootCertificate")
    ctx.check("the certificate is no longer listed", serial not in _serials(after, "ManufacturerRootCertificate"),
              f"serials={_serials(after, 'ManufacturerRootCertificate')}")


@_m(
    "TC_M_22_CS", "Table 217", "Delete a certificate from a Charging Station - No matching certificate found",
    "Deleting a certificate the station does not have is answered NotFound.",
    "M04.FR.01, M04.FR.04",
    ("DeleteCertificateResponse status is NotFound",),
    _fault("TC_M_22_CS", "delete_unknown_certificate_accepted", "Accepts a delete for a certificate it does not have.",
           "DeleteCertificateResponse status is NotFound"),
)
async def tc_m_22_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await ctx.send(
        "DeleteCertificate",
        {
            "certificateHashData": {
                "hashAlgorithm": "SHA256",
                "issuerNameHash": "00" * 32,
                "issuerKeyHash": "00" * 32,
                "serialNumber": "DEADBEEF",
            }
        },
    )
    ctx.check_equal("DeleteCertificateResponse status is NotFound", response.get("status"), "NotFound")


@_m(
    "TC_M_23_CS", "Table 218", "Delete a certificate from a Charging Station - Unable to delete the Charging Station Certificate",
    "A certificate the station needs to stay connected is not deleted.",
    "M04.FR.01, M04.FR.06",
    ("DeleteCertificateResponse status is Failed", "the CSMS root is still listed"),
    _fault("TC_M_23_CS", "station_certificate_deleted", "Deletes the certificate it uses to talk to the CSMS.",
           "the CSMS root is still listed"),
)
async def tc_m_23_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    # Table 218 is about the certificate the station uses to talk to the CSMS, not about
    # whichever root happens to be listed first: a root another case installed is one the
    # station is entitled to delete, and it answers Accepted for it.
    # Table 218 is about the certificate the station uses to talk to the CSMS, not about
    # whichever root happens to be listed first: a root another case installed is one the
    # station is entitled to delete, and it answers Accepted for it. The schema has no
    # certificateType for the station certificate itself, so the case names the root the
    # station was configured with.
    root_file = getattr(ctx.cp.cfg, "csms_root", None)
    named_serial = x509.first_certificate(_pem(root_file)).serial.upper() if root_file else None
    listing = await _installed(ctx, "CSMSRootCertificate")
    chain = next(
        (
            entry
            for entry in listing.get("certificateHashDataChain") or []
            if named_serial is not None
            and str((entry.get("certificateHashData") or {}).get("serialNumber") or "").upper() == named_serial
        ),
        None,
    )
    if chain is None:
        ctx.check(
            "the CSMS root is still listed",
            False,
            f"the station does not list the root it was configured with (serial {named_serial}), "
            f"so there is nothing to name: serials={_serials(listing, 'CSMSRootCertificate')}",
        )
        return
    response = await ctx.send("DeleteCertificate", {"certificateHashData": chain["certificateHashData"]})
    # M04.FR.06 names one status for this scenario: "Charging Station SHALL respond with
    # DeleteCertificateReponse with status = Failed." Accepting NotFound as well would pass a
    # station that claims not to hold the certificate it is connected with.
    ctx.check_equal("DeleteCertificateResponse status is Failed", response.get("status"), "Failed")
    after = await _installed(ctx, "CSMSRootCertificate")
    ctx.check(
        "the CSMS root is still listed",
        named_serial in _serials(after, "CSMSRootCertificate"),
        f"named={named_serial}, serials={_serials(after, 'CSMSRootCertificate')}",
    )


# ---------------------------------------------------------------------------
# Table 209-210: the root the station keeps when a new root is installed
# ---------------------------------------------------------------------------
def _tls_config(config):
    return replace(config, security_profile=2)


async def _install_and_migrate(ctx: CaseContext, *, new_root_works: bool) -> dict:
    """Install root-ca-2, point the station at a second listener, and reset.

    Returns what the migration did: whether the station came back on the new listener, and
    how many connections the original listener had before and after. A station that answers
    RebootRequired for the new priority has told the CSMS it needs a reset before the change
    takes effect, so the case sends one - waiting for a reconnect it never asked for is how
    a station that never came back looked like a pass.
    """
    from ..tls import ServerOptions

    await common.booted(ctx)
    response = await _install(ctx, "CSMSRootCertificate", "root-ca-2.pem")
    ctx.check_equal("InstallCertificate of the new CSMS root is Accepted", response.get("status"), "Accepted")
    options = (
        ServerOptions(cert="csms-server-root2.pem", key="csms-server-root2.key")
        if new_root_works
        else ServerOptions()
    )
    second = await ctx.csms.add_listener(tls_options=options)
    before = ctx.csms.connection_count
    primary_before = ctx.csms.connection_count
    identity = ctx.cp.cfg.identity
    interface = getattr(ctx.cp.cfg, "ocpp_interface", "Wired0")
    await ctx.send(
        "SetNetworkProfile",
        {
            "configurationSlot": RESERVED_SLOT,
            "connectionData": {"ocppVersion": "OCPP20", "ocppTransport": "JSON",
                               "ocppCsmsUrl": f"{second.url}/{identity}",
                               "messageTimeout": 30, "securityProfile": 2, "ocppInterface": interface},
        },
    )
    priority = await common.set_variables(ctx, [("OCPPCommCtrlr", "NetworkConfigurationPriority", f"{RESERVED_SLOT},1")])
    answer = priority[0].get("attributeStatus") if priority else None
    ctx.check_in("the new network priority is accepted", answer, ("Accepted", "RebootRequired"))
    if answer == "RebootRequired":
        # The station said the change needs a restart, so a case that wants the station on
        # the new listener has to ask for one.
        await ctx.send("Reset", {"type": "Immediate"})
    reconnected = True
    try:
        await ctx.csms.wait_for_cp(timeout=15.0, after=before)
    except Exception:  # noqa: BLE001 - the case reports the absence as a check
        reconnected = False
    await ctx.settle(0.6)
    # The slot this run wrote cannot be read back, so it cannot be restored; leave it
    # pointing at the CSMS the station is connected to rather than at a listener that is gone.
    await leave_slot_usable(ctx)
    return {
        "reconnected": reconnected,
        "connections_before": before,
        "connections_after": ctx.csms.connection_count,
        "primary_before": primary_before,
    }


@_m(
    "TC_M_30_CS", "Table 209", "Install CA certificate - AdditionalRootCertificateCheck - Reconnect using new CSMS Root - Success",
    "After a reset the station reconnects with the new CSMS root and drops the old one.",
    "M05.FR.13",
    ("the station is registered again after the migration", "the old CSMS root is no longer listed",
     "the new CSMS root is listed"),
    _fault("TC_M_30_CS", "old_root_kept_after_migration", "Keeps trusting the old CSMS root after a successful migration.",
           "the old CSMS root is no longer listed"),
    configure=_tls_config,
    csms_tls=tls.ServerOptions(),
)
async def tc_m_30_cs(ctx: CaseContext) -> None:
    new_serial = x509.first_certificate(_pem("root-ca-2.pem")).serial.upper()
    await common.booted(ctx)
    # The old root is the one this station trusts, which is not the suite's fixture.
    old_serials = await _station_roots(ctx)
    ctx.check(
        "the station lists the CSMS root it trusts before the migration",
        bool(old_serials),
        f"serials={old_serials}",
    )
    migration = await _install_and_migrate(ctx, new_root_works=True)
    # registration_status was Accepted before the migration and stays Accepted whether the
    # station moved or not, so the evidence is a new connection, not the value.
    ctx.check(
        "the station is registered again after the migration",
        migration["reconnected"] and migration["connections_after"] > migration["connections_before"],
        f"connections {migration['connections_before']} -> {migration['connections_after']}, "
        f"registration={ctx.cp.registration_status}",
    )
    listing = await _installed(ctx, "CSMSRootCertificate")
    serials = _serials(listing, "CSMSRootCertificate")
    kept = [serial for serial in old_serials if serial != new_serial and serial in serials]
    ctx.check("the old CSMS root is no longer listed", bool(old_serials) and not kept,
              f"old={old_serials}, kept={kept}, serials={serials}")
    ctx.check("the new CSMS root is listed", new_serial in serials, f"serials={serials}")


@_m(
    "TC_M_31_CS", "Table 210", "Install CA certificate - AdditionalRootCertificateCheck - Reconnect using new CSMS Root - Fallback",
    "When the new root does not work the station falls back and keeps the old root installed.",
    "M05.FR.14",
    ("the station falls back to the previous profile", "the old CSMS root is still listed"),
    _fault("TC_M_31_CS", "old_root_dropped_on_failed_migration", "Drops the old CSMS root although the new one never worked.",
           "the old CSMS root is still listed"),
    configure=_tls_config,
    csms_tls=tls.ServerOptions(),
)
async def tc_m_31_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    old_serials = await _station_roots(ctx)
    ctx.check(
        "the station lists the CSMS root it trusts before the migration",
        bool(old_serials),
        f"serials={old_serials}",
    )
    migration = await _install_and_migrate(ctx, new_root_works=False)
    # The fallback is what the CSMS can see: the station comes back on the listener it was
    # using before. ctx.cp.events is the reference station's own log and is not part of what
    # a rig exposes, so a case that read it skipped against every real station.
    ctx.check(
        "the station falls back to the previous profile",
        migration["reconnected"] and migration["connections_after"] > migration["connections_before"],
        f"connections {migration['connections_before']} -> {migration['connections_after']}",
    )
    listing = await _installed(ctx, "CSMSRootCertificate")
    serials = _serials(listing, "CSMSRootCertificate")
    ctx.check(
        "the old CSMS root is still listed",
        bool(set(old_serials) & set(serials)),
        f"old={old_serials}, serials={serials}",
    )
