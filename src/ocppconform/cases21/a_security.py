"""OCPP 2.1 block A - Security (charge-point side), first cases.

The 2.1 document keeps the 2.0.1 security expectations for basic authentication and
TLS, so these cases drive the same reference station behaviour and assert the same
things. Where the 2.1 document adds a case that 2.0.1 does not have, it is added
here rather than borrowed.
"""

from __future__ import annotations

from dataclasses import replace

from .. import tls
from ..cases import _common as common
from ..case import CaseContext
from ..faults import FaultSpec
from ..tls import ServerOptions
from . import case21

BLOCK = "A"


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


# ---------------------------------------------------------------------------
# TC_A_04_CS - TLS, valid server certificate
# ---------------------------------------------------------------------------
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
    await common.booted(ctx)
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
        "the client certificate key is at least 2048 bits",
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
        "the client certificate key is at least 2048 bits",
        cert.key_bits >= 2048,
        f"key is {cert.key_type} {cert.key_bits} bits",
    )
    ctx.check("the client certificate is inside its validity window", cert.valid_at(), f"valid until {cert.not_after}")
