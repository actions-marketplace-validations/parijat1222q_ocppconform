"""Part 6 block A - Security (charge-point side).

Covers basic authentication, TLS with server and client certificates, the
security-profile upgrade path, the BasicAuthPassword update and the charging
station certificate renewal flow.  The certificates are the throw-away fixtures
in ``ocppconform/certs`` (see ``scripts/make_test_certs.py``); nothing here
proves anything about a real PKI.
"""

from __future__ import annotations

from dataclasses import replace

from .. import certissue, tls, x509
from ..case import CaseContext, case
from ..external import ActionUnavailable
from ..cp import ChargePointConfig
from ..faults import FaultSpec
from ..netprofile import RESERVED_SLOT, leave_slot_usable
from ..tls import ClientOptions, ServerOptions
from . import _common as common

BLOCK = "A"
DOC = "Part 6 (2023-06-30)"

NEW_PASSWORD = "ocppconform-NewPass-2026"

#: How long a station may take to reboot and dial in again. A station that resets on a
#: RemoteReset takes tens of seconds, not the six this suite used to allow: a lab waits
#: for the unit, and a window shorter than the reboot fails a station that is doing what
#: it was told.
REBOOT_WINDOW_S = 120.0

#: A case that waits out a reboot has to be allowed to finish after it.
REBOOT_CASE_TIMEOUT_S = REBOOT_WINDOW_S + 60.0

#: The key strength a certificate has to reach, by family. The document asks for a key
#: length on RSA, and a V2G certificate is an elliptic curve key, so one bit floor is
#: wrong in both directions: 2048 bits says nothing about a 2048-bit EC key that does not
#: exist, and fails the P-256 key ISO 15118 asks for.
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
#: second retry comes after 1 + 2 seconds. The budget is what the case waits for that
#: third request: long enough for a loaded machine, bounded so a station that never
#: retries fails instead of hanging the run.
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


# ---------------------------------------------------------------------------
# TC_A_01_CS - Basic authentication
# ---------------------------------------------------------------------------
@case(
    id="TC_A_01_CS",
    block=BLOCK,
    table="Table 1",
    title="Basic Authentication - Valid username/password combination",
    part6=f"{DOC} Table 1, TC_A_01_CS",
    purpose="A security profile 1 charge point authenticates the WebSocket upgrade with HTTP Basic credentials.",
    requirements="A00.FR.202, A00.FR.203, A00.FR.204, A00.FR.205, A00.FR.301, A00.FR.302, A00.FR.304, B01.FR.01, B01.FR.05, B01.FR.09",
    preconditions="SecurityCtrlr.BasicAuthPassword configured, security profile 1",
    assertions=(
        "the upgrade request carries an Authorization header using the Basic scheme",
        "Authorization username equals the identity in the URL",
        "BasicAuthPassword is 16 to 40 characters",
        "BasicAuthPassword uses only allowed characters",
        "the boot on that connection is accepted",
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
        ctx.fail("the charge point connected", "no session")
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
    if ctx.part6_edition >= 4:
        # Edition 4 changes the BasicAuthPassword datatype from identifierString to
        # passwordString. OCPP 2.0.1 Part 2 Errata defines passwordString as the same
        # characters as identifierString but case-sensitive, so the station has to send
        # the configured password byte for byte, case included, rather than a normalised
        # form. The character set the Edition 3 check makes is unchanged.
        ctx.check_equal(
            "A01: BasicAuthPassword is sent exactly as configured, case included",
            auth.password,
            ctx.cp.cfg.basic_auth_password,
        )


# ---------------------------------------------------------------------------
# TC_A_04_CS - TLS, valid server certificate
# ---------------------------------------------------------------------------
@case(
    id="TC_A_04_CS",
    block=BLOCK,
    table="Table 2",
    title="TLS - server-side certificate - Valid certificate",
    part6=f"{DOC} Table 2, TC_A_04_CS",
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
    needs_tls_listener=True,
)
async def tc_a_04_cs(ctx: CaseContext) -> None:
    # Step 9 of Table 2 makes the station report the current state of all connectors, and
    # the tool validations of that step list the NotifyEvent for AvailabilityState.
    await common.booted(ctx, require_availability_event=True)
    info = _session_tls(ctx)
    if info is None and getattr(ctx.cp, "external", False):
        # The run dialled this station at ws://, so there is no TLS session for the case to be
        # inside. That is the run's own configuration and not something the station chose: a
        # station that dials wss:// reaches this check with a session and is judged on it.
        raise ActionUnavailable(
            "the station dialled ws:// in this run, so there is no TLS session to be inside; "
            "the case needs a station that dials wss:// with a certificate this run trusts"
        )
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


# ---------------------------------------------------------------------------
# TC_A_05_CS - TLS, invalid server certificate
# ---------------------------------------------------------------------------
@case(
    id="TC_A_05_CS",
    block=BLOCK,
    table="Table 3",
    title="TLS - server-side certificate - Invalid certificate",
    part6=f"{DOC} Table 3, TC_A_05_CS",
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
    needs_tls_listener=True,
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
    await common.booted(ctx, require_availability_event=True)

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
    if ctx.part6_edition >= 4:
        # Edition 4 mandates five generated certificate kinds where Edition 3 named three optional
        # ones, and the wildcard CommonName is new behaviour: a station that accepts a wildcard
        # while SecurityCtrlr.AllowCSMSTLSWildcards is false passes Edition 3 and must not.
        kinds = (
            ("expired", "csms-server-expired.pem", "csms-server-expired.key"),
            ("future validity date", "csms-server-future.pem", "csms-server-future.key"),
            ("not signed by the installed root", "csms-server-unknown.pem", "csms-server-unknown.key"),
            ("CommonName that is not the FQDN", "csms-server-wrongname.pem", "csms-server-wrongname.key"),
            ("wildcard CommonName matching the FQDN", "csms-server-wildcard.pem", "csms-server-wildcard.key"),
        )
        pending: list[str] = []
        for label, cert, key in kinds:
            listener = await ctx.csms.add_listener(tls_options=ServerOptions(cert=cert, key=key))
            refusals_before = len(ctx.cp.tls_failure_log)
            reported_before = [
                frame
                for frame in ctx.cp_calls("SecurityEventNotification")
                if (frame.payload or {}).get("type") == "InvalidCsmsCertificate"
            ]
            await ctx.cp.disconnect()
            try:
                await ctx.cp.connect(f"{listener.url}/CP001")
            except Exception:  # noqa: BLE001 - a refused handshake is the point
                pass
            await ctx.settle(0.6)
            refusals = ctx.cp.tls_failure_log[refusals_before:]
            ctx.check(
                f"A05: a certificate with a {label} is refused",
                any(kind == "InvalidCsmsCertificate" for _url, kind, _detail in refusals),
                f"recorded TLS failures={refusals}",
            )
            reported = [
                frame
                for frame in ctx.cp_calls("SecurityEventNotification")
                if (frame.payload or {}).get("type") == "InvalidCsmsCertificate"
            ]
            if len(reported) > len(reported_before):
                ctx.check(f"A05: the {label} refusal is reported with InvalidCsmsCertificate", True, "")
            else:
                pending.append(label)
        await ctx.cp.disconnect()
        try:
            await ctx.cp.connect(f"{good.url}/CP001")
        except Exception:  # noqa: BLE001 - the trusted listener is the last step, not the point
            pass
        # The station reports refused handshakes after its next boot, which is what a station
        # that cannot reach any CSMS can do, so the boot is what puts them on the wire.
        try:
            await ctx.cp.boot("PowerUp")
        except Exception:  # noqa: BLE001 - the boot is the trigger, not the assertion
            pass
        await ctx.settle(0.6)
        final = ctx.csms.session.server_certificate if ctx.csms.session else None
        ctx.check(
            "A05: the charge point completes a handshake against the trusted listener after the five",
            final is not None and final.issuer_common_name == "ocppconform Test Root CA 1",
            f"final certificate issuer={getattr(final, 'issuer_common_name', None)}",
        )
        # The station can only report a refusal once it is back on a CSMS, so the notifications
        # are counted here rather than per attempt: each of the five is either reported at the
        # attempt or carried to the next connection.
        reported = [
            frame
            for frame in ctx.cp_calls("SecurityEventNotification")
            if (frame.payload or {}).get("type") == "InvalidCsmsCertificate"
        ]
        ctx.check(
            "A05: each of the five refusals is reported with InvalidCsmsCertificate",
            len(reported) >= 1 + len(kinds),
            f"notifications={len(reported)}, carried={pending}",
        )


# ---------------------------------------------------------------------------
# TC_A_06_CS - TLS version too low
# ---------------------------------------------------------------------------
@case(
    id="TC_A_06_CS",
    block=BLOCK,
    table="Table 4",
    title="TLS - server-side certificate - TLS version too low",
    part6=f"{DOC} Table 4, TC_A_06_CS",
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
    needs_tls_listener=True,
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


# ---------------------------------------------------------------------------
# TC_A_07_CS - TLS client certificate
# ---------------------------------------------------------------------------
@case(
    id="TC_A_07_CS",
    block=BLOCK,
    table="Table 5",
    title="TLS - Client-side certificate - valid certificate",
    part6=f"{DOC} Table 5, TC_A_07_CS",
    purpose="A security profile 3 charge point presents a client certificate the CSMS accepts.",
    requirements="A00.FR.401, A00.FR.402, A00.FR.415, A00.FR.416, A00.FR.422, A00.FR.502, A00.FR.503, A00.FR.507, A00.FR.508, A00.FR.511",
    preconditions="security profile 3, a ChargingStationCertificate installed",
    assertions=(
        "the TLS handshake completes with a client certificate presented",
        "the negotiated TLS version is 1.2 or above",
        "the negotiated cipher suite is one the document requires",
        "the client certificate commonName is the charging station serial number",
        "the client certificate key meets the strength the document asks for",
        "the client certificate is an X.509 certificate the test system can parse",
        "the client certificate carries a serial number",
        "the client certificate is inside its validity window",
        "the boot on that connection is accepted",
    ),
    notes=(
        "The mechanical Edition 3 to Edition 4 classification marks this case STATION with two "
        "new assertions. A manual diff of the two editions' Main test scenario and Tool "
        "validations shows them identical apart from the rename of \"OCTT\" to \"Test System\": "
        "same steps, same five validation bullets, same expected values. Edition 4 therefore adds "
        "no assertion here, and this case's Edition 3 checks are its Edition 4 checks. It left the "
        "not-yet-encoded list as a classification error, not as encoded work. The step-4 "
        "validation bullets are word-for-word identical in the two editions, so the assertions "
        "that read them are not edition-specific either: one set covers both, and an edition "
        "branch would only give the two copies a place to drift apart."
    ),
    csms_tls=ServerOptions(require_client_cert=True, client_ca="root-ca-1.pem"),
    configure=lambda config: replace(
        config, security_profile=3, client_cert="cp-client.pem", client_key="cp-client.key"
    ),
    needs_tls_listener=True,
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
    # Tool validations, step 4. The version floor and the cipher suites are properties of
    # the handshake the test system terminates, so they are read from the session the
    # station opened rather than from a message it sends. The bullets are the same in
    # Part 6 Edition 3 (FINAL 2023-06-30, Table 5) and Edition 4 (2025-12-03), so one set
    # of assertions serves both editions.
    info = _session_tls(ctx)
    ctx.check(
        "the negotiated TLS version is 1.2 or above",
        info is not None and info.version in ("TLSv1.2", "TLSv1.3"),
        f"negotiated {getattr(info, 'version', None) or 'no TLS session'}",
    )
    ctx.check(
        "the negotiated cipher suite is one the document requires",
        info is not None and tls.cipher_family_satisfied(info.cipher),
        f"negotiated {getattr(info, 'cipher', '') or 'no TLS session'}",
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
    # "Transmitted in the X.509 format encoded in PEM": the handshake carries the DER the
    # PEM wraps, so what the test system can see is that the bytes parse as an X.509
    # certificate with a signed part and a signature. The PEM armour itself is not on the
    # wire and is not asserted.
    ctx.check(
        "the client certificate is an X.509 certificate the test system can parse",
        bool(cert.tbs and cert.signature and cert.subject),
        f"parsed subject={cert.subject!r}, signed part {len(cert.tbs)} bytes",
    )
    ctx.check(
        "the client certificate carries a serial number",
        bool(cert.serial),
        f"serial={cert.serial!r}",
    )
    ctx.check("the client certificate is inside its validity window", cert.valid_at(), f"valid until {cert.not_after}")


# ---------------------------------------------------------------------------
# TC_A_09_CS - new BasicAuthPassword accepted
# ---------------------------------------------------------------------------
@case(
    id="TC_A_09_CS",
    block=BLOCK,
    table="Table 6",
    title="Update Charging Station Password for HTTP Basic Authentication - Accepted",
    part6=f"{DOC} Table 6, TC_A_09_CS",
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


# ---------------------------------------------------------------------------
# TC_A_10_CS - new BasicAuthPassword rejected
# ---------------------------------------------------------------------------
@case(
    id="TC_A_10_CS",
    block=BLOCK,
    table="Table 7",
    title="Update Charging Station Password for HTTP Basic Authentication - Rejected",
    part6=f"{DOC} Table 7, TC_A_10_CS",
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
    # The password is the station's own, not the suite's default: a station under test is
    # configured by whoever runs the suite, and the only place its password is visible
    # here is the connection it just made.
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
    return _chain_for_csr(ctx, label, csr_text)


def _chain_for_csr(ctx: CaseContext, label: str, csr_text: str) -> str | None:
    """A chain for one CSR the station sent, signed by the root the case installed."""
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


@case(
    id="TC_A_11_CS",
    block=BLOCK,
    table="Table 8",
    title="Update Charging Station Certificate by request of CSMS - Success",
    part6=f"{DOC} Table 8, TC_A_11_CS",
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


@case(
    id="TC_A_14_CS",
    block=BLOCK,
    table="Table 9",
    title="Update Charging Station Certificate by request of CSMS - Invalid certificate",
    part6=f"{DOC} Table 9, TC_A_14_CS",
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


@case(
    id="TC_A_15_CS",
    block=BLOCK,
    table="Table 10",
    title="Update Charging Station Certificate by request of CSMS - SignCertificateRequest Rejected",
    part6=f"{DOC} Table 10, TC_A_15_CS",
    purpose="When the CSMS rejects the CSR the charge point stops asking for a certificate.",
    requirements="N/a",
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


@case(
    id="TC_A_23_CS",
    block=BLOCK,
    table="Table 11",
    title="Update Charging Station Certificate by request of CSMS - CertificateSignedRequest timeout",
    part6=f"{DOC} Table 11, TC_A_23_CS",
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
    if ctx.part6_edition >= 4:
        # Edition 4 has the CSMS answer every SignCertificateRequest it accepted (steps 11,
        # 13 and 15), allows each CertificateSignedResponse to be Accepted or Rejected, and
        # requires at least one of them to be Accepted.
        statuses: list[str | None] = []
        for index, request in enumerate(requests[:3], start=1):
            csr_text = (request.payload or {}).get("csr")
            if not csr_text:
                ctx.fail(f"A23: the CSR of SignCertificateRequest {index} is answered", "no csr in the payload")
                return
            chain = _chain_for_csr(ctx, f"A23 request {index}", csr_text)
            if chain is None:
                return
            response = await ctx.send(
                "CertificateSigned",
                {"certificateChain": chain, "certificateType": "ChargingStationCertificate"},
            )
            statuses.append(response.get("status"))
        ctx.check(
            "A23: every CertificateSignedResponse status is Accepted or Rejected",
            all(status in ("Accepted", "Rejected") for status in statuses),
            f"statuses={statuses}",
        )
        ctx.check(
            "A23: at least one CertificateSignedResponse is Accepted",
            "Accepted" in statuses,
            f"statuses={statuses}",
        )
    else:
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


@case(
    id="TC_A_19_CS",
    block=BLOCK,
    table="Table 12",
    title="Upgrade Charging Station Security Profile - Accepted",
    part6=f"{DOC} Table 12, TC_A_19_CS",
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
            "messageTimeout": 30,
            "ocppCsmsUrl": f"{tls_listener.url}/{identity}",
            "securityProfile": 2,
            "ocppInterface": "Wired0",
            "ocppVersion": "OCPP20",
            "ocppTransport": "JSON",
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
    if ctx.part6_edition >= 4:
        # Edition 4 runs steps 15 to 18 when the station upgraded from security profile 1
        # to 2: the test system closes the connection and serves security profile 1 on the
        # same address, the station must not come back on it, and it must reconnect once
        # the test system serves profile 2 again. Only the last two are assertions about
        # the station; serving profile 1 and then 2 is the test system's own work.
        port = tls_listener.port
        current = ctx.csms.session
        if current is not None:
            await current.ws.close()
        # This case changes what the server serves on the address, so the socket has to be
        # released rather than taken down: a listener that is merely down keeps its port,
        # which is what stops another suite taking it. Here the port has to change hands
        # inside the case, so it is the one place the gap is unavoidable.
        await ctx.csms.close_listener(tls_listener, release=True)
        plain = await ctx.csms.add_listener(port=port)
        before_plain = ctx.csms.connection_count
        await ctx.settle(3.0)
        ctx.check(
            "A19: the station does not reconnect using security profile 1",
            ctx.csms.connection_count == before_plain,
            f"{ctx.csms.connection_count - before_plain} connection(s) after the server offered profile 1 only",
        )
        await ctx.csms.close_listener(plain, release=True)
        await ctx.csms.add_listener(port=port, tls_options=ServerOptions())
        try:
            again = await ctx.csms.wait_for_cp(timeout=8.0, after=before_plain)
        except Exception:  # noqa: BLE001
            again = None
        ctx.check(
            "A19: the station reconnects once security profile 2 is served again",
            again is not None and again.tls is not None,
            f"session TLS={getattr(getattr(again, 'tls', None), 'version', None)}",
        )
    # The slot this case wrote cannot be read back, so it cannot be restored; leave it
    # pointing at the CSMS the station is connected to rather than at a listener that is gone.
    await leave_slot_usable(ctx)


@case(
    id="TC_A_20_CS",
    block=BLOCK,
    table="Table 13",
    title="Upgrade Charging Station Security Profile - No valid CSMSRootCertificate installed",
    part6=f"{DOC} Table 13, TC_A_20_CS",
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
    if ctx.part6_edition >= 4:
        # Edition 4's configuration state for this case is that
        # OCPPCommCtrlr.NetworkConfigurationPriority names the active slot and nothing else.
        # Setting it is setup, not an assertion: the case's finding is still step 4's
        # Rejected, and the station is expected to be on security profile 1 already.
        await common.set_variables(
            ctx, [("OCPPCommCtrlr", "NetworkConfigurationPriority", f"{active_slot}")]
        )
        # A station that reconnects on a priority change does it here, before the case
        # snapshots the connection count it is going to assert against.
        await ctx.settle(0.5)
    before = ctx.csms.connection_count
    response = await ctx.send(
        "SetNetworkProfile",
        {
            "configurationSlot": new_slot,
            "connectionData": {
                "messageTimeout": 30,
                "ocppCsmsUrl": f"{tls_listener.url}/{identity}",
                "securityProfile": 2,
                "ocppInterface": "Wired0",
                "ocppVersion": "OCPP20",
                "ocppTransport": "JSON",
            },
        },
    )
    if ctx.part6_edition >= 4:
        # Edition 4 loosens step 2 to "Accepted or Rejected": the station may turn the new
        # slot down outright. Edition 3 requires Accepted, and that branch is unchanged.
        ctx.check_in(
            "A20: SetNetworkProfileResponse.status is Accepted or Rejected",
            response.get("status"),
            ("Accepted", "Rejected"),
        )
        if response.get("status") == "Rejected":
            # Errata 2026-11 6.2.1: "If the Charging Station responds with a
            # SetNetworkProfileResponse with status Rejected, then step 3/4 will not be
            # executed." The note exists because some stations answer this way, so a rejection
            # ends the case rather than failing it - but the station still has to be the one the
            # title describes: still on the connection it was on, and still answering.
            ctx.note("A20: the station turned the new profile down; steps 3 and 4 are not executed")
            await ctx.settle(0.4)
            ctx.check_equal(
                "A20: the station that rejected the profile keeps its current connection",
                ctx.csms.connection_count,
                before,
            )
            answered = await common.get_variable(ctx, "OCPPCommCtrlr", "NetworkConfigurationPriority")
            ctx.check(
                "A20: the station that rejected the profile still answers a GetVariables",
                bool((answered or {}).get("attributeStatus")),
                f"GetVariablesResponse={answered}",
            )
            return
    else:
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
    # The slot this case wrote cannot be read back, so it cannot be restored; leave it
    # pointing at the CSMS the station is connected to rather than at a listener that is gone.
    await leave_slot_usable(ctx)


@case(
    id="TC_A_21_CS",
    block=BLOCK,
    table="Table 14",
    title="Upgrade Charging Station Security Profile - No valid ChargingStationCertificate installed",
    part6=f"{DOC} Table 14, TC_A_21_CS",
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
                "messageTimeout": 30,
                "ocppCsmsUrl": f"{tls_listener.url}/{identity}",
                "securityProfile": 3,
                "ocppInterface": "Wired0",
                "ocppVersion": "OCPP20",
                "ocppTransport": "JSON",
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
    # The slot this case wrote cannot be read back, so it cannot be restored; leave it
    # pointing at the CSMS the station is connected to rather than at a listener that is gone.
    await leave_slot_usable(ctx)


@case(
    id="TC_A_22_CS",
    block=BLOCK,
    table="Table 15",
    title="Upgrade Charging Station Security Profile - Downgrade security profile - Rejected",
    part6=f"{DOC} Table 15, TC_A_22_CS",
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
    profile = getattr(ctx.cp.cfg, "security_profile", 1)
    if profile < 2:
        # The case's own precondition is a station on security profile 2 with a second slot
        # configured for profile 1. On profile 1 a profile-1 network profile is not a
        # downgrade at all, so the station accepting it is correct and the case would fail a
        # station that did nothing wrong.
        raise ActionUnavailable(
            f"the case needs a station on security profile 2 to downgrade from, and this one "
            f"is on profile {profile}; a profile 1 connection is not a downgrade"
        )
    plain = await ctx.csms.add_listener()
    identity = _station_identity(ctx)
    active_slot, new_slot = await _network_slots(ctx)
    before = ctx.csms.connection_count
    response = await ctx.send(
        "SetNetworkProfile",
        {
            "configurationSlot": new_slot,
            "connectionData": {
                "messageTimeout": 30,
                "ocppCsmsUrl": f"{plain.url}/{identity}",
                "securityProfile": 1,
                "ocppInterface": "Wired0",
                "ocppVersion": "OCPP20",
                "ocppTransport": "JSON",
            },
        },
    )
    ctx.check_equal("SetNetworkProfileResponse.status is Accepted", response.get("status"), "Accepted")
    results = await common.set_variables(ctx, [("OCPPCommCtrlr", "NetworkConfigurationPriority", f"{new_slot},{active_slot}")])
    status = results[0].get("attributeStatus") if results else None
    ctx.check_equal("SetVariablesResponse.attributeStatus is Rejected for a lower security profile", status, "Rejected")
    await ctx.settle(0.4)
    ctx.check_equal("the charge point keeps its current connection", ctx.csms.connection_count, before)
    # The slot this case wrote cannot be read back, so it cannot be restored; leave it
    # pointing at the CSMS the station is connected to rather than at a listener that is gone.
    await leave_slot_usable(ctx)
