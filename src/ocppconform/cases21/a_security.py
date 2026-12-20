"""OCPP 2.1 block A - Security (charge-point side), first cases.

The 2.1 document keeps the 2.0.1 security expectations for basic authentication and
TLS, so these cases drive the same reference station behaviour and assert the same
things. Where the 2.1 document adds a case that 2.0.1 does not have, it is added
here rather than borrowed.
"""

from __future__ import annotations

from dataclasses import replace

from .. import certissue, tls, x509
from ..cases import _common as common
from ..cases.a_edition4 import run_a_12_cs
from ..case import CaseContext
from ..faults import FaultSpec
from ..netprofile import RESERVED_SLOT, leave_slot_usable
from ..tls import ServerOptions
from . import case21
from ._schema_checks import check_station_payloads

BLOCK = "A"

NEW_PASSWORD = "ocppconform-NewPass-2026"

#: How long a station may take to reboot and dial in again. A station that resets on a
#: RemoteReset takes tens of seconds, not the six this suite used to allow.
REBOOT_WINDOW_S = 120.0

#: A case that waits out a reboot has to be allowed to finish after it.
REBOOT_CASE_TIMEOUT_S = REBOOT_WINDOW_S + 60.0

#: The key strength a certificate has to reach, by family; the 2.0.1 rule, because the
#: 2.1 document keeps it. See the note in cases/a_security.py.
MIN_RSA_KEY_BITS = 2048
MIN_EC_KEY_BITS = 256


def key_is_strong(key_type: str, key_bits: int) -> bool:
    """True when a key of this family and length meets the strength the suite requires."""
    if key_type == "RSA":
        return key_bits >= MIN_RSA_KEY_BITS
    if key_type == "EC":
        return key_bits >= MIN_EC_KEY_BITS
    return False

#: TC_A_23_CS configures CertSigningWaitMinimum 1s and CertSigningRepeatTimes 2, so the
#: second retry comes after 1 + 2 seconds: the budget the case waits for that third
#: request, long enough for a loaded machine and bounded so a station that never retries
#: fails instead of hanging the run.
SIGN_RETRY_BUDGET_S = 4.0


def _session_tls(ctx: CaseContext):
    session = ctx.csms.session
    return session.tls if session else None


async def _a05_prepare(csms):
    """A trusted listener beside the untrusted primary one."""
    good = await csms.add_listener(tls_options=ServerOptions())
    bad = csms.listeners[0]
    return {"url": f"{bad.url}/CP001", "fallback_urls": (f"{good.url}/CP001",)}


async def _a06_prepare(csms):
    """A listener that only offers TLS below 1.2, tried before the modern one."""
    legacy = await csms.add_listener(legacy_protocols=True)
    good = csms.listeners[0]
    return {"url": f"{legacy.url}/CP001", "fallback_urls": (f"{good.url}/CP001",)}


@case21(
    id="TC_A_01_CS",
    block=BLOCK,
    title="Basic Authentication - Valid username/password combination",
    purpose="A security profile 1 charging station authenticates the WebSocket upgrade with HTTP Basic credentials.",
    requirements="A00.FR.202, A00.FR.203, A00.FR.204, A00.FR.205, A00.FR.301, A00.FR.302, A00.FR.304",
    preconditions="SecurityCtrlr.BasicAuthPassword configured, security profile 1",
    assertions=(
        "the upgrade request carries an Authorization header using the Basic scheme",
        "Authorization username equals the identity in the URL",
        "BasicAuthPassword is 16 to 40 characters",
        "BasicAuthPassword uses only allowed characters",
    ),
    fault=FaultSpec(
        name="basic_auth_wrong_username",
        description="Connects with an HTTP Basic username that is not the charging station identity in the URL.",
        expected_case="TC_A_01_CS",
        expected_check="Authorization username equals the identity in the URL",
    ),
)
async def tc_a_01_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    session = ctx.csms.session
    if session is None:
        ctx.fail("the charging station connected", "no session")
        return
    auth = session.basic_auth
    ctx.check(
        "the upgrade request carries a Basic Authorization header",
        auth.present and auth.scheme_ok,
        f"Authorization header was {auth.raw!r}",
    )
    ctx.check_equal("Authorization username equals the identity in the URL", auth.username, session.identity)
    ctx.check(
        "BasicAuthPassword is 16 to 40 characters",
        auth.password_length_ok,
        f"password length was {len(auth.password or '')}",
    )
    ctx.check(
        "BasicAuthPassword uses only allowed characters",
        auth.charset_ok,
        "password contains characters outside the identifierString set",
    )
    check_station_payloads(ctx, "tc_a_01_cs")


# ---------------------------------------------------------------------------
# TC_A_04_CS - TLS, valid server certificate
# ---------------------------------------------------------------------------


def _csr_is_acceptable(ctx: CaseContext, label: str) -> bool:
    requests = ctx.cp_calls("SignCertificate")
    if not requests:
        ctx.fail(f"{label}: SignCertificateRequest is sent", "no SignCertificateRequest on the wire")
        return False
    csr_text = (requests[0].payload or {}).get("csr") or ""
    ctx.check_schema("SignCertificateRequest", requests[0].payload or {}, label=f"{label}: SignCertificateRequest matches the 2.0.1 schema")
    try:
        csr = x509.csr_in(csr_text)
    except x509.X509Error as exc:
        ctx.fail(f"{label}: the csr field holds a PEM certificate signing request", str(exc))
        return False
    ctx.check(f"{label}: the csr field holds a PEM certificate signing request", True)
    ctx.check(
        f"{label}: the CSR public key meets the strength the document asks for",
        key_is_strong(csr.key_type, csr.key_bits),
        f"key is {csr.key_type} {csr.key_bits} bits",
    )
    return True

async def _install_root(ctx: CaseContext) -> None:
    """Put the CSMS root this suite's listeners are configured with into the station.

    Against the reference station that is a write to its own store. Against a station that
    dialled in it is InstallCertificate, the only way a CSMS can put a root anywhere - and the
    case needs the station to trust root-ca-1.pem before it can ask it to move to a TLS profile
    whose listener presents a chain from it.

    A station that refuses the install is not failed here: it may already hold that root. What
    is checked is whether it has it afterwards, asked over the wire, and a station that neither
    took it nor holds it skips with that reason rather than going on to fail the TLS reconnect
    for a cause the case could not set up.
    """
    root = x509.first_certificate((tls.CERT_DIR / "root-ca-1.pem").read_text(encoding="utf-8"))
    if not getattr(ctx.cp, "external", False):
        ctx.cp.installed.setdefault("CSMSRootCertificate", []).append(root)
        return
    pem = (tls.CERT_DIR / "root-ca-1.pem").read_text(encoding="utf-8")
    response = await ctx.send(
        "InstallCertificate", {"certificateType": "CSMSRootCertificate", "certificate": pem}
    )
    if response.get("status") == "Accepted":
        return
    listed = await common.installed_certificate_serials(ctx, "CSMSRootCertificate")
    if str(root.serial).upper() in listed:
        return
    ctx.skip(
        f"the station answered {response.get('status')} to InstallCertificate of the CSMS root this "
        "case needs, and does not list it among its CSMS roots: the profile upgrade cannot be set "
        "up against this station"
    )

#: How long a station may take to answer TriggerMessage(SignChargingStationCertificate)
#: with a SignCertificateRequest. The request is the station's own, made after it has
#: processed the trigger, so a fixed sleep is a race: a loaded station that answers in a
#: second was reported as never sending a CSR at all.
CSR_WINDOW_S = 5.0


async def _wait_for_csr(ctx: CaseContext, count: int = 1, timeout: float = CSR_WINDOW_S) -> bool:
    """Wait until the station has sent ``count`` SignCertificateRequest(s), or give up."""
    return await ctx.wait_until(lambda: len(ctx.cp_calls("SignCertificate")) >= count, timeout=timeout)


async def _trigger_sign_certificate(ctx: CaseContext, label: str) -> dict:
    response = await ctx.send("TriggerMessage", {"requestedMessage": "SignChargingStationCertificate"})
    ctx.check_equal(f"{label}: TriggerMessageResponse.status is Accepted", response.get("status"), "Accepted")
    # The CSR follows the accepted trigger; wait for it instead of sleeping and hoping.
    await _wait_for_csr(ctx)
    return response


@case21(
    id="TC_A_04_CS",
    block=BLOCK,
    title="TLS - server-side certificate - Valid certificate",
    purpose="A security profile 2 charge point verifies the CSMS server certificate and upgrades over TLS.",
    requirements="A00.FR.309, A00.FR.312, A00.FR.313, A00.FR.319, A00.FR.321, A00.FR.412, A00.FR.422",
    preconditions="security profile 2, CSMS root certificate installed",
    assertions=(
        "the WebSocket upgrade happens inside a TLS session",
        "the negotiated TLS version is 1.2 or above",
        "the negotiated cipher suite is one the document requires",
        "the server certificate names the CSMS host",
        "the boot over TLS is accepted and every connector is reported",
    ),
    csms_tls=ServerOptions(),
    configure=lambda config: replace(config, security_profile=2),
    fault=FaultSpec(
        name="notify_event_missing",
        description="Reports connector status with StatusNotificationRequest but never sends the matching NotifyEventRequest.",
        expected_case="TC_A_04_CS",
        expected_check="Booted: NotifyEventRequest reports the connector AvailabilityState as Available",
    ),
)
async def tc_a_04_cs(ctx: CaseContext) -> None:
    # Table 2 step 9 asks the station to report the current state of every connector, and
    # the tool validations of that step list the NotifyEvent for AvailabilityState, so this
    # case asserts it while the shared Booted state does not.
    await common.booted(ctx, require_availability_event=True)
    info = _session_tls(ctx)
    ctx.check("the WebSocket upgrade happens inside a TLS session", info is not None, "the session is plain ws://")
    if info is None:
        return
    ctx.check(
        "the negotiated TLS version is 1.2 or above",
        info.version in ("TLSv1.2", "TLSv1.3"),
        f"negotiated {info.version}",
    )
    ctx.check(
        "the negotiated cipher suite is one the document requires",
        tls.cipher_family_satisfied(info.cipher),
        f"negotiated {info.cipher}",
    )
    cert = ctx.csms.session.server_certificate if ctx.csms.session else None
    ctx.check(
        "the server certificate names the CSMS host",
        cert is not None and cert.matches_name(ctx.cp.cfg.server_hostname),
        f"certificate names {cert.san if cert else None}",
    )
    check_station_payloads(ctx, "tc_a_04_cs")


# ---------------------------------------------------------------------------
# TC_A_05_CS - TLS, invalid server certificate
# ---------------------------------------------------------------------------



@case21(
    id="TC_A_05_CS",
    block=BLOCK,
    title="TLS - server-side certificate - Invalid certificate",
    purpose="The charge point terminates a connection whose server certificate is invalid, then retries and reports it.",
    requirements="A00.FR.309, A00.FR.310, A00.FR.311, A00.FR.412, A00.FR.413, A00.FR.414",
    preconditions="security profile 2 or 3; first connection attempt meets a certificate the station does not trust",
    assertions=(
        "the first TLS handshake is refused because the server certificate is not trusted",
        "the charge point retries and completes a TLS handshake against the trusted listener",
        "the boot on the second connection is accepted",
        "a SecurityEventNotification with type InvalidCsmsCertificate is sent",
    ),
    csms_tls=ServerOptions(cert="csms-server-unknown.pem", key="csms-server-unknown.key"),
    configure=lambda config: replace(config, security_profile=2),
    prepare=_a05_prepare,
    fault=FaultSpec(
        name="accept_invalid_csms_certificate",
        description="Does not verify the CSMS server certificate, so an unknown certificate is accepted silently.",
        expected_case="TC_A_05_CS",
        expected_check="the first TLS handshake is refused because the server certificate is not trusted",
    ),
)
async def tc_a_05_cs(ctx: CaseContext) -> None:
    # The primary listener presents a certificate signed by a root the station
    # does not have; a second listener presents the trusted one.
    good = ctx.csms.listeners[0]
    ctx.note("first attempt meets an untrusted certificate on the primary listener")
    await common.booted(ctx)

    refusals = list(ctx.cp.tls_failure_log)
    ctx.check(
        "the first TLS handshake is refused because the server certificate is not trusted",
        any(kind == "InvalidCsmsCertificate" for _url, kind, _detail in refusals),
        f"recorded TLS failures={refusals}",
    )
    cert = ctx.csms.session.server_certificate if ctx.csms.session else None
    ctx.check(
        "the charge point retries and completes a TLS handshake against the trusted listener",
        cert is not None and cert.issuer_common_name == "ocppconform Test Root CA 1",
        f"final certificate issuer={getattr(cert, 'issuer_common_name', None)}",
    )
    events = [(f.payload or {}).get("type") for f in ctx.cp_calls("SecurityEventNotification")]
    ctx.check_in(
        "a SecurityEventNotification with type InvalidCsmsCertificate is sent",
        "InvalidCsmsCertificate",
        events,
    )
    check_station_payloads(ctx, "tc_a_05_cs")


# ---------------------------------------------------------------------------
# TC_A_06_CS - TLS version too low
# ---------------------------------------------------------------------------



@case21(
    id="TC_A_06_CS",
    block=BLOCK,
    title="TLS - server-side certificate - TLS version too low",
    purpose="The charge point refuses a TLS session below 1.2, retries, and reports InvalidTLSVersion.",
    requirements="A00.FR.314, A00.FR.316, A00.FR.416, A00.FR.417, A00.FR.419",
    preconditions="security profile 2 or 3; the first listener only offers TLS below 1.2",
    assertions=(
        "the charge point offers TLS 1.2 or above in its ClientHello",
        "the handshake against the legacy listener fails",
        "the charge point retries and completes TLS against the modern listener",
        "a SecurityEventNotification with type InvalidTLSVersion is sent",
    ),
    csms_tls=ServerOptions(),
    configure=lambda config: replace(config, security_profile=2),
    prepare=_a06_prepare,
    fault=FaultSpec(
        name="suppress_security_events",
        description="Never sends SecurityEventNotificationRequest, so a refused TLS version goes unreported.",
        expected_case="TC_A_06_CS",
        expected_check="a SecurityEventNotification with type InvalidTLSVersion is sent",
    ),
)
async def tc_a_06_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    legacy = next((item for item in ctx.csms.listeners if item.legacy), None)
    hellos = legacy.alert_server.hellos if legacy and legacy.alert_server else []
    ctx.check(
        "the charge point offers TLS 1.2 or above in its ClientHello",
        bool(hellos) and hellos[0].offers_tls_12_or_above,
        f"offered versions={hellos[0].versions if hellos else None}",
    )
    ctx.check(
        "the handshake against the legacy listener fails",
        any(kind == "InvalidTLSVersion" for _url, kind, _detail in ctx.cp.tls_failure_log),
        f"recorded TLS failures={ctx.cp.tls_failure_log}",
    )
    events = [(f.payload or {}).get("type") for f in ctx.cp_calls("SecurityEventNotification")]
    ctx.check_in(
        "a SecurityEventNotification with type InvalidTLSVersion is sent",
        "InvalidTLSVersion",
        events,
    )
    info = _session_tls(ctx)
    ctx.check(
        "the charge point retries and completes TLS against the modern listener",
        info is not None and info.version in ("TLSv1.2", "TLSv1.3"),
        f"final session TLS={getattr(info, 'version', None)}",
    )
    check_station_payloads(ctx, "tc_a_06_cs")


# ---------------------------------------------------------------------------
# TC_A_07_CS - TLS client certificate
# ---------------------------------------------------------------------------



@case21(
    id="TC_A_07_CS",
    block=BLOCK,
    title="TLS - Client-side certificate - valid certificate",
    purpose="A security profile 3 charge point presents a client certificate the CSMS accepts.",
    requirements="A00.FR.401, A00.FR.402, A00.FR.415, A00.FR.416, A00.FR.422, A00.FR.502, A00.FR.503",
    preconditions="security profile 3, a ChargingStationCertificate installed",
    assertions=(
        "the TLS handshake completes with a client certificate presented",
        "the client certificate commonName is the charging station serial number",
        "the client certificate key meets the strength the document asks for",
        "the client certificate is inside its validity window",
        "the boot on that connection is accepted",
    ),
    csms_tls=ServerOptions(require_client_cert=True, client_ca="root-ca-1.pem"),
    configure=lambda config: replace(
        config, security_profile=3, client_cert="cp-client.pem", client_key="cp-client.key"
    ),
    fault=FaultSpec(
        name="client_cert_wrong_cn",
        description="Presents a client certificate whose commonName is not the charging station serial number.",
        expected_case="TC_A_07_CS",
        expected_check="the client certificate commonName is the charging station serial number",
    ),
)
async def tc_a_07_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    session = ctx.csms.session
    cert = session.client_certificate if session else None
    ctx.check(
        "the TLS handshake completes with a client certificate presented",
        cert is not None,
        "the CSMS received no client certificate",
    )
    if cert is None:
        return
    ctx.check_equal(
        "the client certificate commonName is the charging station serial number",
        cert.common_name,
        ctx.cp.cfg.identity,
    )
    ctx.check(
        "the client certificate key meets the strength the document asks for",
        key_is_strong(cert.key_type, cert.key_bits),
        f"key is {cert.key_type} {cert.key_bits} bits",
    )
    ctx.check("the client certificate is inside its validity window", cert.valid_at(), f"valid until {cert.not_after}")
    check_station_payloads(ctx, "tc_a_07_cs")


# ---------------------------------------------------------------------------
# TC_A_09_CS - new BasicAuthPassword accepted
# ---------------------------------------------------------------------------



@case21(
    id="TC_A_09_CS",
    block=BLOCK,
    title="Update Charging Station Password for HTTP Basic Authentication - Accepted",
    purpose="The charge point stores a new BasicAuthPassword and reconnects with it.",
    requirements="A01.FR.01, A01.FR.11, A01.FR.12, B01.FR.01",
    preconditions="security profile 1 or 2",
    assertions=(
        "SetVariablesResponse.attributeStatus is Accepted or RebootRequired",
        "the charge point opens a new WebSocket upgrade",
        "the new upgrade authenticates with the new password",
        "the username is still the identity in the URL",
        "the boot on the new connection is accepted",
    ),
    timeout=REBOOT_CASE_TIMEOUT_S,
    fault=FaultSpec(
        name="password_change_no_reconnect",
        description="Accepts the new BasicAuthPassword but keeps the old connection instead of reconnecting with it.",
        expected_case="TC_A_09_CS",
        expected_check="the charge point opens a new WebSocket upgrade",
    ),
)
async def tc_a_09_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    before = ctx.csms.connection_count
    results = await common.set_variables(ctx, [("SecurityCtrlr", "BasicAuthPassword", NEW_PASSWORD)])
    status = results[0].get("attributeStatus") if results else None
    ctx.check(
        "SetVariablesResponse.attributeStatus is Accepted or RebootRequired",
        status in ("Accepted", "RebootRequired"),
        f"attributeStatus={status}",
    )
    if status == "RebootRequired":
        # A station that answers RebootRequired will not use the new password until it
        # reboots, and waiting for a reboot nobody asked for is not a step of the case:
        # the station is told to reset, and the reconnect is what is measured.
        ctx.note("the station answered RebootRequired, so a Reset is sent before the reconnect is expected")
        answer = await ctx.send("Reset", {"type": "Immediate"})
        if answer.get("status") != "Accepted":
            ctx.note(f"the station answered Reset with {answer.get('status')!r}")
    try:
        session = await ctx.csms.wait_for_cp(timeout=REBOOT_WINDOW_S, after=before)
    except Exception:  # noqa: BLE001 - reported as a check below
        session = None
    ctx.check(
        "the charge point opens a new WebSocket upgrade",
        session is not None,
        f"no reconnect within {REBOOT_WINDOW_S:g}s",
    )
    if session is None:
        return
    ctx.check_equal("the new upgrade authenticates with the new password", session.basic_auth.password, NEW_PASSWORD)
    ctx.check_equal("the username is still the identity in the URL", session.basic_auth.username, session.identity)
    await ctx.settle(0.3)
    ctx.check_equal("the boot on the new connection is accepted", ctx.cp.registration_status, "Accepted")
    check_station_payloads(ctx, "tc_a_09_cs")


# ---------------------------------------------------------------------------
# TC_A_10_CS - new BasicAuthPassword rejected
# ---------------------------------------------------------------------------



@case21(
    id="TC_A_10_CS",
    block=BLOCK,
    title="Update Charging Station Password for HTTP Basic Authentication - Rejected",
    purpose="A password shorter than the specification allows is rejected and the old password keeps working.",
    requirements="A01.FR.01, A01.FR.11, A01.FR.12",
    preconditions="security profile 1 or 2",
    assertions=(
        "SetVariablesResponse.attributeStatus is Rejected for a 10-character password",
        "the charge point reconnects after a reset",
        "the new connection still uses the password the station was configured with",
        "the boot on that connection is accepted",
    ),
    timeout=REBOOT_CASE_TIMEOUT_S,
    fault=FaultSpec(
        name="password_short_accepted",
        description="Accepts a BasicAuthPassword shorter than the 16 characters the specification requires.",
        expected_case="TC_A_10_CS",
        expected_check="SetVariablesResponse.attributeStatus is Rejected for a 10-character password",
    ),
)
async def tc_a_10_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    # The password is the station's own, not the suite's default: the only place it is
    # visible here is the connection the station just made.
    first_session = ctx.csms.session
    old_password = first_session.basic_auth.password if first_session is not None else None
    if not old_password:
        ctx.skip(
            "the station connected without HTTP Basic credentials, so there is no password "
            "to compare the new connection against"
        )
    before = ctx.csms.connection_count
    results = await common.set_variables(ctx, [("SecurityCtrlr", "BasicAuthPassword", "short-pass")])
    status = results[0].get("attributeStatus") if results else None
    ctx.check_equal("SetVariablesResponse.attributeStatus is Rejected for a 10-character password", status, "Rejected")

    await ctx.send("Reset", {"type": "Immediate"})
    try:
        session = await ctx.csms.wait_for_cp(timeout=REBOOT_WINDOW_S, after=before)
    except Exception:  # noqa: BLE001
        session = None
    ctx.check(
        "the charge point reconnects after a reset",
        session is not None,
        f"no reconnect within {REBOOT_WINDOW_S:g}s",
    )
    if session is None:
        return
    ctx.check_equal(
        "the new connection still uses the password the station was configured with",
        session.basic_auth.password,
        old_password,
    )
    await ctx.settle(0.3)
    ctx.check_equal("the boot on that connection is accepted", ctx.cp.registration_status, "Accepted")
    check_station_payloads(ctx, "tc_a_10_cs")


# ---------------------------------------------------------------------------
# Certificate renewal (A11, A14, A15, A23)
# ---------------------------------------------------------------------------
def _csr_is_acceptable(ctx: CaseContext, label: str) -> bool:
    requests = ctx.cp_calls("SignCertificate")
    if not requests:
        ctx.fail(f"{label}: SignCertificateRequest is sent", "no SignCertificateRequest on the wire")
        return False
    csr_text = (requests[0].payload or {}).get("csr") or ""
    ctx.check_schema("SignCertificateRequest", requests[0].payload or {}, label=f"{label}: SignCertificateRequest matches the 2.0.1 schema")
    try:
        csr = x509.csr_in(csr_text)
    except x509.X509Error as exc:
        ctx.fail(f"{label}: the csr field holds a PEM certificate signing request", str(exc))
        return False
    ctx.check(f"{label}: the csr field holds a PEM certificate signing request", True)
    ctx.check(
        f"{label}: the CSR public key meets the strength the document asks for",
        key_is_strong(csr.key_type, csr.key_bits),
        f"key is {csr.key_type} {csr.key_bits} bits",
    )
    return True


#: How long a station may take to answer TriggerMessage(SignChargingStationCertificate)
#: with a SignCertificateRequest. The request is the station's own, made after it has
#: processed the trigger, so a fixed sleep is a race: a loaded station that answers in a
#: second was reported as never sending a CSR at all.
CSR_WINDOW_S = 5.0


async def _wait_for_csr(ctx: CaseContext, count: int = 1, timeout: float = CSR_WINDOW_S) -> bool:
    """Wait until the station has sent ``count`` SignCertificateRequest(s), or give up."""
    return await ctx.wait_until(lambda: len(ctx.cp_calls("SignCertificate")) >= count, timeout=timeout)


async def _trigger_sign_certificate(ctx: CaseContext, label: str) -> dict:
    response = await ctx.send("TriggerMessage", {"requestedMessage": "SignChargingStationCertificate"})
    ctx.check_equal(f"{label}: TriggerMessageResponse.status is Accepted", response.get("status"), "Accepted")
    # The CSR follows the accepted trigger; wait for it instead of sleeping and hoping.
    await _wait_for_csr(ctx)
    return response



def _signed_chain(ctx: CaseContext, label: str) -> str | None:
    """A chain for the CSR the station sent, signed by the root the case installed.

    A station checks that the certificate answers the request it made, and a conformant
    one rejects a chain whose key is not the CSR's key. The fixtures ship a certificate
    for the reference station's own CSR, so sending one of those answers a request no real
    station made; the suite signs what actually arrived instead.
    """
    requests = ctx.cp_calls("SignCertificate")
    csr_text = (requests[-1].payload or {}).get("csr") if requests else None
    if not csr_text:
        ctx.fail(f"{label}: the CSR the station sent is answered", "no SignCertificateRequest on the wire")
        return None
    ca_certificate = (tls.CERT_DIR / "root-ca-1.pem").read_text(encoding="utf-8")
    ca_key = (tls.CERT_DIR / "root-ca-1.key").read_text(encoding="utf-8")
    try:
        chain = certissue.certificate_for_csr(csr_text, ca_certificate, ca_key)
        csr_key = certissue.csr_parts(csr_text)[1]
    except (x509.X509Error, ValueError) as exc:
        ctx.skip(f"{label}: the suite could not issue a certificate for the station's CSR: {exc}")
        return None
    leaf = x509.first_certificate(chain)
    ctx.check(
        f"{label}: the certificate answers the CSR the station sent",
        leaf.spki == csr_key,
        f"the certificate holds a {leaf.key_type} key of {leaf.key_bits} bits that is not the CSR's",
    )
    return chain


@case21(
    id="TC_A_11_CS",
    block=BLOCK,
    title="Update Charging Station Certificate by request of CSMS - Success",
    purpose="TriggerMessage(SignChargingStationCertificate) leads to a CSR, and a valid chain is installed.",
    requirements="A02.FR.02, A02.FR.03, A02.FR.06, A02.FR.08, A02.FR.09, F06.FR.04, F06.FR.05, F06.FR.10",
    preconditions="security profile 3",
    assertions=(
        "TriggerMessageResponse.status is Accepted",
        "SignCertificateRequest follows with a PEM CSR whose key meets the strength the document asks for",
        "the certificate answers the CSR the station sent",
        "CertificateSignedResponse.status is Accepted for a chain from the installed root",
        "the certificate is stored as ChargingStationCertificate",
    ),
    csms_tls=ServerOptions(require_client_cert=True, client_ca="root-ca-1.pem"),
    configure=lambda config: replace(
        config, security_profile=3, client_cert="cp-client.pem", client_key="cp-client.key"
    ),
    fault=FaultSpec(
        name="sign_certificate_no_csr",
        description="Answers TriggerMessage(SignChargingStationCertificate) Accepted but never sends SignCertificateRequest.",
        expected_case="TC_A_11_CS",
        expected_check="SignCertificateRequest is sent",
    ),
)
async def tc_a_11_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _trigger_sign_certificate(ctx, "A11")
    if not _csr_is_acceptable(ctx, "A11"):
        return
    chain = _signed_chain(ctx, "A11")
    if chain is None:
        return
    response = await ctx.send(
        "CertificateSigned", {"certificateChain": chain, "certificateType": "ChargingStationCertificate"}
    )
    ctx.check_equal("CertificateSignedResponse.status is Accepted", response.get("status"), "Accepted")
    ctx.check(
        "the certificate is stored as ChargingStationCertificate",
        any(cert.common_name == ctx.cp.cfg.identity for cert in ctx.cp.installed.get("ChargingStationCertificate", [])),
        f"installed={[c.common_name for c in ctx.cp.installed.get('ChargingStationCertificate', [])]}",
    )
    check_station_payloads(ctx, "tc_a_11_cs")



@case21(
    id="TC_A_14_CS",
    block=BLOCK,
    title="Update Charging Station Certificate by request of CSMS - Invalid certificate",
    purpose="A certificate chain that does not come from the installed root is rejected and reported.",
    requirements="A02.FR.07, A03.FR.07",
    preconditions="security profile 3",
    assertions=(
        "TriggerMessageResponse.status is Accepted",
        "SignCertificateRequest carries a PEM CSR",
        "CertificateSignedResponse.status is Rejected",
        "a SecurityEventNotification with type InvalidChargingStationCertificate is sent",
    ),
    csms_tls=ServerOptions(require_client_cert=True, client_ca="root-ca-1.pem"),
    configure=lambda config: replace(
        config, security_profile=3, client_cert="cp-client.pem", client_key="cp-client.key"
    ),
    fault=FaultSpec(
        name="accept_invalid_certificate_signed",
        description="Installs a certificate chain whose root is not installed instead of rejecting it.",
        expected_case="TC_A_14_CS",
        expected_check="CertificateSignedResponse.status is Rejected",
    ),
)
async def tc_a_14_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _trigger_sign_certificate(ctx, "A14")
    if not _csr_is_acceptable(ctx, "A14"):
        return
    chain = (tls.CERT_DIR / "chain-untrusted.pem").read_text(encoding="utf-8")
    response = await ctx.send(
        "CertificateSigned", {"certificateChain": chain, "certificateType": "ChargingStationCertificate"}
    )
    ctx.check_equal("CertificateSignedResponse.status is Rejected", response.get("status"), "Rejected")
    events = [(f.payload or {}).get("type") for f in ctx.cp_calls("SecurityEventNotification")]
    ctx.check_in(
        "a SecurityEventNotification with type InvalidChargingStationCertificate is sent",
        "InvalidChargingStationCertificate",
        events,
    )
    check_station_payloads(ctx, "tc_a_14_cs")



@case21(
    id="TC_A_15_CS",
    block=BLOCK,
    title="Update Charging Station Certificate by request of CSMS - SignCertificateRequest Rejected",
    purpose="When the CSMS rejects the CSR the charge point stops asking for a certificate.",
    requirements="N/a (the document lists none for this case)",
    preconditions="security profile 3",
    assertions=(
        "TriggerMessageResponse.status is Accepted",
        "SignCertificateRequest carries a PEM CSR",
        "no further SignCertificateRequest is sent after the CSMS rejects the CSR",
        "no certificate is installed",
    ),
    csms_tls=ServerOptions(require_client_cert=True, client_ca="root-ca-1.pem"),
    configure=lambda config: replace(
        config,
        security_profile=3,
        client_cert="cp-client.pem",
        client_key="cp-client.key",
        variables={("SecurityCtrlr", "CertSigningWaitMinimum"): "1", ("SecurityCtrlr", "CertSigningRepeatTimes"): "1"},
    ),
    fault=FaultSpec(
        name="retry_after_rejected_sign_certificate",
        description="Keeps resending SignCertificateRequest after the CSMS answered Rejected.",
        expected_case="TC_A_15_CS",
        expected_check="no further SignCertificateRequest is sent after the CSMS rejects the CSR",
    ),
)
async def tc_a_15_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    ctx.csms.set_default("SignCertificate", {"status": "Rejected"})
    await _trigger_sign_certificate(ctx, "A15")
    await ctx.settle(0.3)
    if not _csr_is_acceptable(ctx, "A15"):
        return
    before = len(ctx.cp_calls("SignCertificate"))
    await ctx.settle(1.4)
    after = len(ctx.cp_calls("SignCertificate"))
    ctx.check_equal("no further SignCertificateRequest is sent after the CSMS rejects the CSR", after, before)
    ctx.check(
        "no certificate is installed",
        not ctx.cp.installed.get("ChargingStationCertificate"),
        f"installed={[c.common_name for c in ctx.cp.installed.get('ChargingStationCertificate', [])]}",
    )
    check_station_payloads(ctx, "tc_a_15_cs")



def _station_identity(ctx: CaseContext) -> str:
    """The identity the station connected with, or the configured one before it has.

    A profile this suite installs points the station at a URL, and that URL has to name the
    station itself: "/CP001" is the reference station's identity, and a station with any
    other identity would be told to reconnect as somebody else.
    """
    session = ctx.csms.session
    if session is not None and session.identity:
        return session.identity
    return ctx.cp.cfg.identity


async def _network_slots(ctx: CaseContext) -> tuple[int, int]:
    """The network configuration slot in use, and the one this suite may write.

    A case that installs a profile writes the slot this suite reserves (see
    :mod:`ocppconform.netprofile`), never slot 2: there is no message that reads a profile
    back, so anything written to a station's own spare slot is permanent, and slot 2 is the
    alternate or backup CSMS profile on many real charge points. The priority still names
    the active slot as well, because a case that changes the priority is asking the station
    to reconfigure what it is running on. The active slot is read from the station, with the
    device model's default of 1 as the fallback for a station that will not say.
    """
    reported = await common.get_variable(ctx, "OCPPCommCtrlr", "ActiveNetworkProfile")
    try:
        active = int((reported or {}).get("attributeValue") or 1)
    except (TypeError, ValueError):
        active = 1
    reserved = RESERVED_SLOT if active != RESERVED_SLOT else RESERVED_SLOT - 1
    return active, reserved


@case21(
    id="TC_A_19_CS",
    block=BLOCK,
    title="Upgrade Charging Station Security Profile - Accepted",
    purpose="With a CSMS root installed, the station moves to the next security profile and reconnects with it.",
    requirements="A05.FR.04, A05.FR.05, A05.FR.06",
    preconditions="security profile 1, CertificateInstalled (CSMS root)",
    assertions=(
        "SetNetworkProfileResponse.status is Accepted",
        "SetVariablesResponse.attributeStatus is Accepted or RebootRequired",
        "the charge point reconnects over TLS (security profile 2)",
        "SecurityCtrlr.SecurityProfile reads back as 2",
        "NetworkConfigurationPriority no longer contains the old slot",
    ),
    fault=FaultSpec(
        name="no_security_profile_upgrade",
        description="Accepts the new network profile and priority but keeps reconnecting with the old security profile.",
        expected_case="TC_A_19_CS",
        expected_check="the charge point reconnects over TLS (security profile 2)",
    ),
)
async def tc_a_19_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _install_root(ctx)
    tls_listener = await ctx.csms.add_listener(tls_options=ServerOptions())
    identity = _station_identity(ctx)
    active_slot, new_slot = await _network_slots(ctx)
    before = ctx.csms.connection_count
    profile = {
        "configurationSlot": new_slot,
        "connectionData": {
            "ocppTransport": "JSON",
            "messageTimeout": 30,
            "ocppCsmsUrl": f"{tls_listener.url}/{identity}",
            "securityProfile": 2,
            "ocppInterface": "Wired0",
            "ocppVersion": "OCPP20",
        },
    }
    response = await ctx.send("SetNetworkProfile", profile)
    ctx.check_equal("SetNetworkProfileResponse.status is Accepted", response.get("status"), "Accepted")
    results = await common.set_variables(ctx, [("OCPPCommCtrlr", "NetworkConfigurationPriority", f"{new_slot},{active_slot}")])
    status = results[0].get("attributeStatus") if results else None
    ctx.check(
        "SetVariablesResponse.attributeStatus is Accepted or RebootRequired",
        status in ("Accepted", "RebootRequired"),
        f"attributeStatus={status}",
    )
    try:
        session = await ctx.csms.wait_for_cp(timeout=8.0, after=before)
    except Exception:  # noqa: BLE001
        session = None
    ctx.check(
        "the charge point reconnects over TLS (security profile 2)",
        session is not None and session.tls is not None and session.tls.version in ("TLSv1.2", "TLSv1.3"),
        f"session TLS={getattr(getattr(session, 'tls', None), 'version', None)}",
    )
    await ctx.settle(0.4)
    profile_value = await common.get_variable(ctx, "SecurityCtrlr", "SecurityProfile")
    ctx.check_equal(
        "SecurityCtrlr.SecurityProfile reads back as 2",
        (profile_value or {}).get("attributeValue"),
        "2",
    )
    priority = await common.get_variable(ctx, "OCPPCommCtrlr", "NetworkConfigurationPriority")
    value = (priority or {}).get("attributeValue") or ""
    ctx.check(
        "NetworkConfigurationPriority no longer contains the old slot",
        str(active_slot) not in [part.strip() for part in value.split(",")],
        f"NetworkConfigurationPriority={value!r}",
    )
    check_station_payloads(ctx, "tc_a_19_cs")
    # The slot this case wrote cannot be read back, so it cannot be restored; leave it
    # pointing at the CSMS the station is connected to rather than at a listener that is gone.
    await leave_slot_usable(ctx)



@case21(
    id="TC_A_20_CS",
    block=BLOCK,
    title="Upgrade Charging Station Security Profile - No valid CSMSRootCertificate installed",
    purpose="Without a valid CSMS root the station refuses to make a higher security profile active.",
    requirements="A05.FR.02",
    preconditions="security profile 1, no CSMSRootCertificate installed, second slot on security profile 2",
    assertions=(
        "SetNetworkProfileResponse.status is Accepted",
        "SetVariablesResponse.attributeStatus is Rejected for the new priority",
        "the charge point keeps its current connection",
    ),
    fault=FaultSpec(
        name="accept_upgrade_without_root",
        description="Reports a valid CSMS root certificate when none is installed, so the upgrade is accepted.",
        expected_case="TC_A_20_CS",
        expected_check="SetVariablesResponse.attributeStatus is Rejected for the new priority",
    ),
)
async def tc_a_20_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    tls_listener = await ctx.csms.add_listener(tls_options=ServerOptions())
    identity = _station_identity(ctx)
    active_slot, new_slot = await _network_slots(ctx)
    before = ctx.csms.connection_count
    response = await ctx.send(
        "SetNetworkProfile",
        {
            "configurationSlot": new_slot,
            "connectionData": {
                "ocppTransport": "JSON",
                "messageTimeout": 30,
                "ocppCsmsUrl": f"{tls_listener.url}/{identity}",
                "securityProfile": 2,
                "ocppInterface": "Wired0",
                "ocppVersion": "OCPP20",
            },
        },
    )
    ctx.check_equal("SetNetworkProfileResponse.status is Accepted", response.get("status"), "Accepted")
    results = await common.set_variables(ctx, [("OCPPCommCtrlr", "NetworkConfigurationPriority", f"{new_slot},{active_slot}")])
    status = results[0].get("attributeStatus") if results else None
    ctx.check_equal("SetVariablesResponse.attributeStatus is Rejected for the new priority", status, "Rejected")
    await ctx.settle(0.4)
    ctx.check_equal(
        "the charge point keeps its current connection",
        ctx.csms.connection_count,
        before,
    )
    check_station_payloads(ctx, "tc_a_20_cs")
    # The slot this case wrote cannot be read back, so it cannot be restored; leave it
    # pointing at the CSMS the station is connected to rather than at a listener that is gone.
    await leave_slot_usable(ctx)



@case21(
    id="TC_A_21_CS",
    block=BLOCK,
    title="Upgrade Charging Station Security Profile - No valid ChargingStationCertificate installed",
    purpose="Without a ChargingStationCertificate the station refuses to activate security profile 3.",
    requirements="A05.FR.03",
    preconditions="CSMS root installed, no ChargingStationCertificate, second slot on security profile 3",
    assertions=(
        "SetNetworkProfileResponse.status is Accepted",
        "SetVariablesResponse.attributeStatus is Rejected for the security profile 3 slot",
        "the charge point keeps its current connection",
    ),
    fault=FaultSpec(
        name="ignore_missing_charging_station_certificate",
        description="Claims a valid ChargingStationCertificate it does not have, so security profile 3 is activated.",
        expected_case="TC_A_21_CS",
        expected_check="SetVariablesResponse.attributeStatus is Rejected for the security profile 3 slot",
    ),
)
async def tc_a_21_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _install_root(ctx)
    tls_listener = await ctx.csms.add_listener(
        tls_options=ServerOptions(require_client_cert=True, client_ca="root-ca-1.pem")
    )
    identity = _station_identity(ctx)
    active_slot, new_slot = await _network_slots(ctx)
    before = ctx.csms.connection_count
    response = await ctx.send(
        "SetNetworkProfile",
        {
            "configurationSlot": new_slot,
            "connectionData": {
                "ocppTransport": "JSON",
                "messageTimeout": 30,
                "ocppCsmsUrl": f"{tls_listener.url}/{identity}",
                "securityProfile": 3,
                "ocppInterface": "Wired0",
                "ocppVersion": "OCPP20",
            },
        },
    )
    ctx.check_equal("SetNetworkProfileResponse.status is Accepted", response.get("status"), "Accepted")
    results = await common.set_variables(ctx, [("OCPPCommCtrlr", "NetworkConfigurationPriority", f"{new_slot},{active_slot}")])
    status = results[0].get("attributeStatus") if results else None
    ctx.check_equal(
        "SetVariablesResponse.attributeStatus is Rejected for the security profile 3 slot", status, "Rejected"
    )
    await ctx.settle(0.4)
    ctx.check_equal("the charge point keeps its current connection", ctx.csms.connection_count, before)
    check_station_payloads(ctx, "tc_a_21_cs")
    # The slot this case wrote cannot be read back, so it cannot be restored; leave it
    # pointing at the CSMS the station is connected to rather than at a listener that is gone.
    await leave_slot_usable(ctx)



@case21(
    id="TC_A_22_CS",
    block=BLOCK,
    title="Upgrade Charging Station Security Profile - Downgrade security profile - Rejected",
    purpose="A security profile downgrade is refused.",
    requirements="B09.FR.04",
    preconditions="security profile 2 active, second slot configured for security profile 1",
    assertions=(
        "SetNetworkProfileResponse.status is Accepted",
        "SetVariablesResponse.attributeStatus is Rejected for a lower security profile",
        "the charge point keeps its current connection",
    ),
    csms_tls=ServerOptions(),
    configure=lambda config: replace(config, security_profile=2),
    fault=FaultSpec(
        name="allow_downgrade",
        description="Accepts a NetworkConfigurationPriority that points at a lower security profile.",
        expected_case="TC_A_22_CS",
        expected_check="SetVariablesResponse.attributeStatus is Rejected for a lower security profile",
    ),
)
async def tc_a_22_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    plain = await ctx.csms.add_listener()
    identity = _station_identity(ctx)
    active_slot, new_slot = await _network_slots(ctx)
    before = ctx.csms.connection_count
    response = await ctx.send(
        "SetNetworkProfile",
        {
            "configurationSlot": new_slot,
            "connectionData": {
                "ocppTransport": "JSON",
                "messageTimeout": 30,
                "ocppCsmsUrl": f"{plain.url}/{identity}",
                "securityProfile": 1,
                "ocppInterface": "Wired0",
                "ocppVersion": "OCPP20",
            },
        },
    )
    ctx.check_equal("SetNetworkProfileResponse.status is Accepted", response.get("status"), "Accepted")
    results = await common.set_variables(ctx, [("OCPPCommCtrlr", "NetworkConfigurationPriority", f"{new_slot},{active_slot}")])
    status = results[0].get("attributeStatus") if results else None
    ctx.check_equal("SetVariablesResponse.attributeStatus is Rejected for a lower security profile", status, "Rejected")
    await ctx.settle(0.4)
    ctx.check_equal("the charge point keeps its current connection", ctx.csms.connection_count, before)
    check_station_payloads(ctx, "tc_a_22_cs")
    # The slot this case wrote cannot be read back, so it cannot be restored; leave it
    # pointing at the CSMS the station is connected to rather than at a listener that is gone.
    await leave_slot_usable(ctx)



@case21(
    id="TC_A_23_CS",
    block=BLOCK,
    title="Update Charging Station Certificate by request of CSMS - CertificateSignedRequest timeout",
    purpose="Without a CertificateSignedRequest the charge point resends the CSR, waiting longer each time.",
    requirements="A02.FR.17, A02.FR.18",
    preconditions="CertSigningWaitMinimum configured, CertSigningRepeatTimes 1",
    assertions=(
        "TriggerMessageResponse.status is Accepted",
        "the first SignCertificateRequest is followed by a retry after CertSigningWaitMinimum",
        "a third SignCertificateRequest follows the second wait",
        "the second wait is twice the first",
        "the certificate answers the CSR the station sent",
        "CertificateSignedResponse.status is Accepted once the CSMS finally answers",
    ),
    csms_tls=ServerOptions(require_client_cert=True, client_ca="root-ca-1.pem"),
    configure=lambda config: replace(
        config,
        security_profile=3,
        client_cert="cp-client.pem",
        client_key="cp-client.key",
        variables={("SecurityCtrlr", "CertSigningWaitMinimum"): "1", ("SecurityCtrlr", "CertSigningRepeatTimes"): "2"},
    ),
    fault=FaultSpec(
        name="no_sign_certificate_retry",
        description="Never resends SignCertificateRequest when CertificateSignedRequest does not arrive.",
        expected_case="TC_A_23_CS",
        expected_check="the first SignCertificateRequest is followed by a retry after CertSigningWaitMinimum",
    ),
)
async def tc_a_23_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _trigger_sign_certificate(ctx, "A23")
    # CertSigningRepeatTimes is 2 and the wait doubles, so the third request is the one
    # that shows the schedule: wait for it, or for the budget to run out.
    await ctx.wait_until(
        lambda: len(ctx.cp_calls("SignCertificate")) >= 3,
        timeout=SIGN_RETRY_BUDGET_S,
    )
    requests = ctx.cp_calls("SignCertificate")
    ctx.check(
        "the first SignCertificateRequest is followed by a retry after CertSigningWaitMinimum",
        len(requests) >= 2,
        f"{len(requests)} SignCertificateRequest(s) seen",
    )
    ctx.check(
        "a third SignCertificateRequest follows the second wait",
        len(requests) >= 3,
        f"{len(requests)} SignCertificateRequest(s) seen, CertSigningRepeatTimes is 2",
    )
    if len(requests) >= 3:
        first_gap = requests[1].t - requests[0].t
        second_gap = requests[2].t - requests[1].t
        ctx.check(
            "the second wait is twice the first",
            first_gap >= 0.9 and second_gap >= 1.8 and second_gap > first_gap * 1.5,
            f"first wait {first_gap:.2f}s, second wait {second_gap:.2f}s, CertSigningWaitMinimum is 1s",
        )
    chain = _signed_chain(ctx, "A23")
    if chain is None:
        return
    response = await ctx.send(
        "CertificateSigned", {"certificateChain": chain, "certificateType": "ChargingStationCertificate"}
    )
    ctx.check_equal(
        "CertificateSignedResponse.status is Accepted once the CSMS finally answers",
        response.get("status"),
        "Accepted",
    )
    check_station_payloads(ctx, "tc_a_23_cs")


@case21(
    id="TC_A_112_CS",
    block=BLOCK,
    title="Update Charging Station Certificate by request of CSMS - Success - V2G Certificate -20",
    purpose=(
        "The station renews its ISO 15118-20 V2G certificate: it asks for one when the CSMS says "
        "SignV2G20Certificate, names the request, and keeps the certificate it is given."
    ),
    requirements="A02.FR.02, A02.FR.03, A02.FR.06, A02.FR.13, A02.FR.15, F06.FR.04, F06.FR.05, F06.FR.10",
    preconditions="the station supports ISO 15118-20",
    assertions=(
        "TriggerMessageResponse.status is Accepted",
        "a SignCertificateRequest follows with certificateType V2G20Certificate",
        "the request carries a requestId",
        "the csr field holds a PEM certificate signing request",
        "CertificateSignedResponse.status is Accepted",
        "the station keeps the renewed certificate as a V2G20Certificate",
    ),
    fault=FaultSpec(
        name="v2g20_sign_certificate_without_request_id_21",
        description="Asks for the ISO 15118-20 certificate without the requestId the document requires.",
        expected_case="TC_A_112_CS",
        expected_check="A112: the request carries a requestId",
        station_switch="v2g20_sign_certificate_without_request_id",
    ),
    notes=(
        "The document (OCPP 2.1 Part 6, TC_A_112_CS, errata 2026-11 page 28) has the station send "
        "certificateType V2G20Certificate and a requestId. The schema set this suite validates against "
        "is the OCPP 2.0.1 one, whose CertificateSigningUseEnumType is ChargingStationCertificate or "
        "V2GCertificate and whose SignCertificateRequest has no requestId. The published 2.1 Part 3 "
        "schemas define both - the enum carries V2G20Certificate and the request carries requestId - "
        "so there is no contradiction in the document here; the case simply cannot check this message "
        "against the 2.0.1 set, and asserts the two fields directly instead."
    ),
)
async def tc_a_112_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    trigger = await ctx.send("TriggerMessage", {"requestedMessage": "SignV2G20Certificate"})
    ctx.check_equal("A112: TriggerMessageResponse.status is Accepted", trigger.get("status"), "Accepted")
    await ctx.settle(0.4)

    requests = ctx.cp_calls("SignCertificate")
    ctx.check(
        "A112: a SignCertificateRequest follows with certificateType V2G20Certificate",
        bool(requests) and (requests[-1].payload or {}).get("certificateType") == "V2G20Certificate",
        f"certificateTypes={[(f.payload or {}).get('certificateType') for f in requests]}",
    )
    if not requests:
        return
    payload = requests[-1].payload or {}
    ctx.check(
        "A112: the request carries a requestId",
        payload.get("requestId") not in (None, "", 0),
        f"requestId={payload.get('requestId')!r}",
    )
    try:
        x509.csr_in(payload.get("csr") or "")
    except x509.X509Error as exc:
        ctx.fail("A112: the csr field holds a PEM certificate signing request", str(exc))
        return
    ctx.check("A112: the csr field holds a PEM certificate signing request", True)

    chain = (tls.CERT_DIR / "chain-valid.pem").read_text(encoding="utf-8")
    signed = await ctx.send(
        "CertificateSigned", {"certificateChain": chain, "certificateType": "V2G20Certificate"}
    )
    ctx.check_equal("A112: CertificateSignedResponse.status is Accepted", signed.get("status"), "Accepted")
    installed = ctx.cp.installed.get("V2G20Certificate") or []
    ctx.check(
        "A112: the station keeps the renewed certificate as a V2G20Certificate",
        bool(installed),
        f"V2G20Certificate={[cert.common_name for cert in installed]}",
    )
    check_station_payloads(ctx, "tc_a_112_cs")


# ---------------------------------------------------------------------------
# Security profile upgrade (A19 to A22)
# ---------------------------------------------------------------------------
async def _install_root(ctx: CaseContext) -> None:
    """Put the CSMS root this suite's listeners are configured with into the station.

    Against the reference station that is a write to its own store. Against a station that
    dialled in it is InstallCertificate, the only way a CSMS can put a root anywhere - and the
    case needs the station to trust root-ca-1.pem before it can ask it to move to a TLS profile
    whose listener presents a chain from it.

    A station that refuses the install is not failed here: it may already hold that root. What
    is checked is whether it has it afterwards, asked over the wire, and a station that neither
    took it nor holds it skips with that reason rather than going on to fail the TLS reconnect
    for a cause the case could not set up.
    """
    root = x509.first_certificate((tls.CERT_DIR / "root-ca-1.pem").read_text(encoding="utf-8"))
    if not getattr(ctx.cp, "external", False):
        ctx.cp.installed.setdefault("CSMSRootCertificate", []).append(root)
        return
    pem = (tls.CERT_DIR / "root-ca-1.pem").read_text(encoding="utf-8")
    response = await ctx.send(
        "InstallCertificate", {"certificateType": "CSMSRootCertificate", "certificate": pem}
    )
    if response.get("status") == "Accepted":
        return
    listed = await common.installed_certificate_serials(ctx, "CSMSRootCertificate")
    if str(root.serial).upper() in listed:
        return
    ctx.skip(
        f"the station answered {response.get('status')} to InstallCertificate of the CSMS root this "
        "case needs, and does not list it among its CSMS roots: the profile upgrade cannot be set "
        "up against this station"
    )


@case21(
    id="TC_A_12_CS",
    block=BLOCK,
    title="Update Charging Station Certificate by request of CSMS - Success - V2G Certificate",
    purpose="The station renews its V2G certificate: a SECC id in the CSR, then a chain it accepts.",
    requirements="A02.FR.02, A02.FR.03, A02.FR.06, A02.FR.13, A02.FR.15, F06.FR.04, F06.FR.05, F06.FR.10",
    preconditions="the station reports ISO15118Ctrlr.SeccId",
    assertions=(
        "the station reports its ISO15118Ctrlr.SeccId in the report",
        "TriggerMessageResponse.status is Accepted",
        "a SignCertificateRequest follows with certificateType V2GCertificate",
        "the CSR key is elliptic curve, at least 256 bits",
        "the CSR names the SECC id in its common name",
        "CertificateSignedResponse.status is Accepted",
        "the station keeps the renewed certificate as a V2G certificate",
    ),
    fault=FaultSpec(
        name="v2g_csr_without_secc_id_21",
        description="Answers a V2G certificate request with the station CSR instead of one naming the SECC id.",
        expected_case="TC_A_12_CS",
        expected_check="A12: the CSR names the SECC id in its common name",
        station_switch="v2g_csr_without_secc_id",
    ),
    notes="The reference station has one SECC id, so the document's repeat over every reported seccId runs once.",
)
async def tc_a_12_cs(ctx: CaseContext) -> None:
    await run_a_12_cs(ctx)
    check_station_payloads(ctx, "tc_a_12_cs")
