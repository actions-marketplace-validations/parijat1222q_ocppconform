"""OCPP 2.0.1 Edition 4 block C - authorization with ISO 15118 contract certificates.

Plug and charge moves the credential from a card to a certificate the EV carries:
the station validates the contract certificate chain against a mobility operator
root, and then either decides itself (local validation) or hands the decision to
the CSMS (central validation). Offline the station can only trust what it already
holds, which is why the offline cases turn on the authorization cache and on
``ISO15118Ctrlr.ContractValidationOffline``.

Edition 4 added these cases to 2.0.1, so this module is their home: the 2.1 list
reuses the run functions below, because the 2.1 text asks for the same thing.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from .. import pnc
from ..authstore import AuthEntry
from ..case import CaseContext, case
from ..faults import FaultSpec
from . import _common as common

BLOCK = "C"
DOC = "OCPP 2.0.1 Part 6, Edition 4 (2025-12-03)"
CERTS = Path(__file__).resolve().parent.parent / "certs"
EMAID = "DE-8AC-1234567"


def _pem(name: str) -> str:
    return (CERTS / f"{name}.pem").read_text(encoding="utf-8")


async def _memory_state(ctx: CaseContext) -> None:
    """Memory State: a V2G root and a mobility operator root are installed."""
    for certificate_type, name in (("V2GRootCertificate", "root-ca-1"), ("MORootCertificate", "mo-root")):
        response = await ctx.send(
            "InstallCertificate", {"certificateType": certificate_type, "certificate": _pem(name)}
        )
        ctx.check_equal(f"setup: the {certificate_type} is installed", response.get("status"), "Accepted")


def _pnc_config(*, central: bool, offline_validation: bool, tx_start: str = "Authorized"):
    """The ISO15118Ctrlr configuration a case needs, as a device-model override."""
    return lambda config: replace(
        config,
        variables={
            ("ISO15118Ctrlr", "PnCEnabled"): "true",
            ("ISO15118Ctrlr", "CentralContractValidationAllowed"): "true" if central else "false",
            ("ISO15118Ctrlr", "ContractCertificateInstallationEnabled"): "true",
            ("ISO15118Ctrlr", "V2GCertificateInstallationEnabled"): "true",
            ("ISO15118Ctrlr", "ContractValidationOffline"): "true" if offline_validation else "false",
            ("TxCtrlr", "TxStartPoint"): tx_start,
            ("AuthCtrlr", "AuthEnabled"): "true",
            ("AuthCtrlr", "DisableRemoteAuthorization"): "false",
            ("AuthCacheCtrlr", "Enabled"): "true",
            ("AuthCtrlr", "OfflineTxForUnknownIdEnabled"): "false",
            ("OCPPCommCtrlr", "RetryBackOffWaitMinimum"): "1",
            ("OCPPCommCtrlr", "RetryBackOffRandomRange"): "0",
            ("OCPPCommCtrlr", "OfflineThreshold"): "60",
        },
    )


def _tx(ctx: CaseContext, since: int = 0) -> list[dict]:
    return [f.payload or {} for f in ctx.cp_calls("TransactionEvent")][since:]


def _authorize_payload(ctx: CaseContext) -> dict:
    calls = ctx.cp_calls("Authorize")
    return (calls[-1].payload or {}) if calls else {}


async def run_c_50_cs(ctx: CaseContext) -> None:
    """Local validation accepts a contract certificate, and the transaction starts."""
    await common.booted(ctx)
    await _memory_state(ctx)
    ctx.check_equal(
        "setup: the station holds the contract certificate",
        ctx.cp.install_contract_certificate(_pem("contract-cert-valid")),
        pnc.ACCEPTED,
    )
    await common.ev_connected_pre_session(ctx)
    ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": "Accepted"}, "certificateStatus": "Accepted"})
    status = await ctx.cp.present_contract_certificate(_pem("contract-cert-valid"))
    ctx.check_equal("C50: the station accepts the contract certificate", status, "Accepted")
    payload = _authorize_payload(ctx)
    ctx.check(
        "C50: an AuthorizeRequest carries the EMAID as an eMAID idToken",
        (payload.get("idToken") or {}).get("idToken") == EMAID
        and (payload.get("idToken") or {}).get("type") == "eMAID",
        f"AuthorizeRequest={payload.get('idToken')}",
    )
    ctx.check_schema("AuthorizeRequest", payload, label="C50: the AuthorizeRequest matches the 2.0.1 schema")
    ctx.check(
        "C50: the AuthorizeRequest carries the contract certificate hash data",
        bool(payload.get("iso15118CertificateHashData")),
        f"iso15118CertificateHashData={payload.get('iso15118CertificateHashData')}",
    )
    events = _tx(ctx)
    ctx.check(
        "C50: a TransactionEventRequest reports the transaction started, triggerReason Authorized",
        any(event.get("triggerReason") == "Authorized" for event in events),
        f"triggerReasons={[event.get('triggerReason') for event in events]}",
    )
    await common.energy_transfer_started(ctx)
    ctx.check(
        "C50: the transaction reaches chargingState Charging",
        any((event.get("transactionInfo") or {}).get("chargingState") == "Charging" for event in _tx(ctx)),
        f"chargingStates={[(e.get('transactionInfo') or {}).get('chargingState') for e in _tx(ctx)]}",
    )


async def run_c_51_cs(ctx: CaseContext) -> None:
    """The CSMS refuses the contract certificate, and nothing starts."""
    await common.booted(ctx)
    await _memory_state(ctx)
    await common.ev_connected_pre_session(ctx)
    ctx.csms.set_default(
        "Authorize", {"idTokenInfo": {"status": "Invalid"}, "certificateStatus": "ContractCancelled"}
    )
    before = len(ctx.cp_calls("TransactionEvent"))
    status = await ctx.cp.present_contract_certificate(_pem("contract-cert-valid"))
    ctx.check_equal("C51: the station reports the refused contract certificate", status, "Invalid")
    payload = _authorize_payload(ctx)
    ctx.check(
        "C51: an AuthorizeRequest carries the EMAID as an eMAID idToken",
        (payload.get("idToken") or {}).get("idToken") == EMAID
        and (payload.get("idToken") or {}).get("type") == "eMAID",
        f"AuthorizeRequest={payload.get('idToken')}",
    )
    ctx.check(
        "C51: the AuthorizeRequest carries the contract certificate hash data",
        bool(payload.get("iso15118CertificateHashData")),
        f"iso15118CertificateHashData={payload.get('iso15118CertificateHashData')}",
    )
    await ctx.settle(0.4)
    events = _tx(ctx, before)
    ctx.check(
        "C51: no TransactionEventRequest follows the refused contract certificate",
        not any(
            event.get("triggerReason") == "Authorized"
            or (event.get("transactionInfo") or {}).get("chargingState") == "Charging"
            for event in events
        ),
        f"events={[(e.get('triggerReason'), (e.get('transactionInfo') or {}).get('chargingState')) for e in events]}",
    )
    ctx.check(
        "C51: the station holds no transaction",
        ctx.cp.transaction is None,
        f"transaction={ctx.cp.transaction.to_dict() if ctx.cp.transaction else None}",
    )


async def _offline_plug_in(ctx: CaseContext) -> int:
    """Close the connection, plug the EV in, and return the connection count before it."""
    listener = ctx.csms.listeners[0]
    before = ctx.csms.connection_count
    await ctx.csms.go_away(listener)
    await ctx.settle(0.2)
    await ctx.cp.enter_parking_bay()
    await ctx.cp.plug_in()
    return before


async def _reconnect(ctx: CaseContext, before: int) -> None:
    listener = ctx.csms.listeners[0]
    await ctx.csms.come_back(listener)
    try:
        await ctx.csms.wait_for_cp(timeout=10.0, after=before)
    except Exception:  # noqa: BLE001 - the station may already be back
        pass
    await ctx.settle(1.5)


def _seed_iso15118_cache(ctx: CaseContext) -> None:
    """Memory State IdTokenCached15118: the EMAID is in the authorization cache."""
    ctx.cp.auth.cache.enabled = True
    ctx.cp.auth.cache.store(AuthEntry(id_token=EMAID, type="eMAID", status="Accepted"))


async def run_c_54_cs(ctx: CaseContext) -> None:
    """Offline, with ContractValidationOffline true, a cached EMAID still charges."""
    await common.booted(ctx)
    await _memory_state(ctx)
    _seed_iso15118_cache(ctx)
    before = await _offline_plug_in(ctx)
    status = await ctx.cp.present_contract_certificate(_pem("contract-cert-valid"))
    ctx.check_equal("C54: the station authorizes the cached EMAID offline", status, "Accepted")
    await ctx.settle(0.3)
    await _reconnect(ctx, before)
    events = _tx(ctx)
    plugged = [event for event in events if event.get("triggerReason") == "CablePluggedIn"]
    ctx.check(
        "C54: a TransactionEventRequest reports the cable plugged in, offline",
        bool(plugged)
        and plugged[-1].get("offline") is True
        and (plugged[-1].get("transactionInfo") or {}).get("chargingState") == "EVConnected",
        f"events={[(e.get('triggerReason'), e.get('offline'), (e.get('transactionInfo') or {}).get('chargingState')) for e in events]}",
    )
    authorized = [event for event in events if event.get("triggerReason") == "Authorized"]
    ctx.check(
        "C54: a TransactionEventRequest reports the EMAID authorized, offline",
        bool(authorized) and authorized[-1].get("offline") is True,
        f"events={[(e.get('triggerReason'), e.get('offline')) for e in events]}",
    )
    ctx.check(
        "C54: no AuthorizeRequest is sent while the station is offline",
        not ctx.cp_calls("Authorize"),
        f"AuthorizeRequests={[f.payload for f in ctx.cp_calls('Authorize')]}",
    )


async def run_c_55_cs(ctx: CaseContext) -> None:
    """Offline, with ContractValidationOffline false, the same cached EMAID does not charge."""
    await common.booted(ctx)
    await _memory_state(ctx)
    _seed_iso15118_cache(ctx)
    before = await _offline_plug_in(ctx)
    status = await ctx.cp.present_contract_certificate(_pem("contract-cert-valid"))
    ctx.check_equal("C55: the station refuses the contract certificate offline", status, "Invalid")
    await ctx.settle(0.3)
    await _reconnect(ctx, before)
    events = _tx(ctx)
    plugged = [event for event in events if event.get("triggerReason") == "CablePluggedIn"]
    ctx.check(
        "C55: a TransactionEventRequest reports the cable plugged in, offline",
        bool(plugged)
        and plugged[-1].get("offline") is True
        and (plugged[-1].get("transactionInfo") or {}).get("chargingState") == "EVConnected",
        f"events={[(e.get('triggerReason'), e.get('offline'), (e.get('transactionInfo') or {}).get('chargingState')) for e in events]}",
    )
    ctx.check(
        "C55: no TransactionEventRequest reports the EMAID authorized or the transaction charging",
        not any(
            event.get("triggerReason") == "Authorized"
            or (event.get("transactionInfo") or {}).get("chargingState") == "Charging"
            for event in events
        ),
        f"events={[(e.get('triggerReason'), (e.get('transactionInfo') or {}).get('chargingState')) for e in events]}",
    )
    ctx.check(
        "C55: the station holds no authorization for the EMAID",
        ctx.cp.auth_status != "Accepted",
        f"auth_status={ctx.cp.auth_status}",
    )


async def run_c_52_cs(ctx: CaseContext) -> None:
    """The station cannot check the chain itself, hands it to the CSMS, and charges."""
    await common.booted(ctx)
    # Memory State: only the V2G root. The mobility operator root is deliberately absent.
    response = await ctx.send(
        "InstallCertificate", {"certificateType": "V2GRootCertificate", "certificate": _pem("root-ca-1")}
    )
    ctx.check_equal("setup: the V2GRootCertificate is installed", response.get("status"), "Accepted")
    ctx.check(
        "setup: the station holds no mobility operator root",
        not ctx.cp.installed.get("MORootCertificate"),
        f"MORootCertificate={len(ctx.cp.installed.get('MORootCertificate') or [])}",
    )
    await common.ev_connected_pre_session(ctx)
    ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": "Accepted"}, "certificateStatus": "Accepted"})
    status = await ctx.cp.present_contract_certificate(_pem("contract-cert-valid"))
    ctx.check_equal("C52: the station accepts the contract certificate", status, "Accepted")
    payload = _authorize_payload(ctx)
    ctx.check(
        "C52: an AuthorizeRequest carries the EMAID as an eMAID idToken",
        (payload.get("idToken") or {}).get("idToken") == EMAID
        and (payload.get("idToken") or {}).get("type") == "eMAID",
        f"AuthorizeRequest={payload.get('idToken')}",
    )
    ctx.check_schema("AuthorizeRequest", payload, label="C52: the AuthorizeRequest matches the 2.0.1 schema")
    ctx.check(
        "C52: the AuthorizeRequest carries the contract certificate for the CSMS to validate",
        bool(payload.get("certificate")),
        f"certificate={'present' if payload.get('certificate') else 'absent'}",
    )
    events = _tx(ctx)
    ctx.check(
        "C52: a TransactionEventRequest reports the transaction started, triggerReason Authorized",
        any(event.get("triggerReason") == "Authorized" for event in events),
        f"triggerReasons={[event.get('triggerReason') for event in events]}",
    )
    await common.energy_transfer_started(ctx)


async def run_c_53_cs(ctx: CaseContext) -> None:
    """Central validation reports the certificate revoked, and nothing starts."""
    await common.booted(ctx)
    response = await ctx.send(
        "InstallCertificate", {"certificateType": "V2GRootCertificate", "certificate": _pem("root-ca-1")}
    )
    ctx.check_equal("setup: the V2GRootCertificate is installed", response.get("status"), "Accepted")
    await common.ev_connected_pre_session(ctx)
    ctx.csms.set_default(
        "Authorize", {"idTokenInfo": {"status": "Invalid"}, "certificateStatus": "CertificateRevoked"}
    )
    before = len(ctx.cp_calls("TransactionEvent"))
    status = await ctx.cp.present_contract_certificate(_pem("contract-cert-valid"))
    ctx.check_equal("C53: the station reports the refused contract certificate", status, "Invalid")
    payload = _authorize_payload(ctx)
    ctx.check(
        "C53: an AuthorizeRequest carries the contract certificate for the CSMS to validate",
        bool(payload.get("certificate")),
        f"certificate={'present' if payload.get('certificate') else 'absent'}",
    )
    await ctx.settle(0.4)
    events = _tx(ctx, before)
    ctx.check(
        "C53: no TransactionEventRequest follows the refused contract certificate",
        not any(
            event.get("triggerReason") == "Authorized"
            or (event.get("transactionInfo") or {}).get("chargingState") == "Charging"
            for event in events
        ),
        f"events={[(e.get('triggerReason'), (e.get('transactionInfo') or {}).get('chargingState')) for e in events]}",
    )
    ctx.check(
        "C53: the station holds no transaction",
        ctx.cp.transaction is None,
        f"transaction={ctx.cp.transaction.to_dict() if ctx.cp.transaction else None}",
    )


@case(
    id="TC_C_50_CS",
    block=BLOCK,
    title="Authorization using Contract Certificates 15118 - Online - Local contract certificate validation - Accepted",
    part6=f"{DOC}, TC_C_50_CS",
    purpose="A station that validates a contract certificate itself starts the transaction after the CSMS accepts it.",
    requirements="C07.FR.01, C07.FR.02",
    preconditions="EVConnectedPreSession, V2GRootCertificate and MORootCertificate installed",
    assertions=(
        "an AuthorizeRequest carries the EMAID as an eMAID idToken",
        "the AuthorizeRequest carries the contract certificate hash data",
        "a TransactionEventRequest reports the transaction started, triggerReason Authorized",
        "the transaction reaches chargingState Charging",
    ),
    fault=FaultSpec(
        name="pnc_starts_without_authorize",
        description="Starts the transaction on the presented contract certificate without asking the CSMS.",
        expected_case="TC_C_50_CS",
        expected_check="C50: an AuthorizeRequest carries the EMAID as an eMAID idToken",
    ),
    configure=_pnc_config(central=False, offline_validation=True),
    notes="The chain checks are structural: parse, validity window, issuing mobility operator root, EMAID present.",
)
async def tc_c_50_cs(ctx: CaseContext) -> None:
    await run_c_50_cs(ctx)


@case(
    id="TC_C_51_CS",
    block=BLOCK,
    title="Authorization using Contract Certificates 15118 - Online - Local contract certificate validation - Rejected",
    part6=f"{DOC}, TC_C_51_CS",
    purpose="A contract certificate the CSMS calls invalid starts nothing.",
    requirements="C07.FR.01, C07.FR.02",
    preconditions="EVConnectedPreSession, V2GRootCertificate and MORootCertificate installed",
    assertions=(
        "an AuthorizeRequest carries the EMAID as an eMAID idToken",
        "no TransactionEventRequest follows the refused contract certificate",
        "the station holds no transaction",
    ),
    fault=FaultSpec(
        name="pnc_starts_after_rejection",
        description="Starts the transaction although the CSMS refused the contract certificate.",
        expected_case="TC_C_51_CS",
        expected_check="C51: no TransactionEventRequest follows the refused contract certificate",
    ),
    configure=_pnc_config(central=False, offline_validation=True),
)
async def tc_c_51_cs(ctx: CaseContext) -> None:
    await run_c_51_cs(ctx)


@case(
    id="TC_C_54_CS",
    block=BLOCK,
    title="Authorization using Contract Certificates 15118 - Offline - ContractValidationOffline is true",
    part6=f"{DOC}, TC_C_54_CS",
    purpose="Offline, the station authorizes a contract certificate whose EMAID it has cached.",
    requirements="C07.FR.08, C07.FR.09, C07.FR.10, C07.FR.11, C07.FR.12",
    preconditions="IdTokenCached15118, V2GRootCertificate and MORootCertificate installed",
    assertions=(
        "a TransactionEventRequest reports the cable plugged in, offline",
        "a TransactionEventRequest reports the EMAID authorized, offline",
        "no AuthorizeRequest is sent while the station is offline",
    ),
    fault=FaultSpec(
        name="pnc_offline_ignores_cached_emaid",
        description="Refuses a contract certificate whose EMAID is in the authorization cache while offline.",
        expected_case="TC_C_54_CS",
        expected_check="C54: a TransactionEventRequest reports the EMAID authorized, offline",
    ),
    configure=_pnc_config(central=False, offline_validation=True, tx_start="EVConnected,Authorized"),
    notes="The transaction starts on EVConnected, so the plug-in event and the authorization are two events, as the case describes.",
)
async def tc_c_54_cs(ctx: CaseContext) -> None:
    await run_c_54_cs(ctx)


@case(
    id="TC_C_55_CS",
    block=BLOCK,
    title="Authorization using Contract Certificates 15118 - Offline - ContractValidationOffline is false",
    part6=f"{DOC}, TC_C_55_CS",
    purpose="Offline, a station configured not to validate contract certificates starts nothing.",
    requirements="C07.FR.07",
    preconditions="IdTokenCached15118, V2GRootCertificate and MORootCertificate installed",
    assertions=(
        "a TransactionEventRequest reports the cable plugged in, offline",
        "no TransactionEventRequest reports the EMAID authorized or the transaction charging",
        "the station holds no authorization for the EMAID",
    ),
    fault=FaultSpec(
        name="pnc_offline_accepts_when_disallowed",
        description="Authorizes a contract certificate offline although ContractValidationOffline is false.",
        expected_case="TC_C_55_CS",
        expected_check="C55: no TransactionEventRequest reports the EMAID authorized or the transaction charging",
    ),
    configure=_pnc_config(central=False, offline_validation=False, tx_start="EVConnected,Authorized"),
)
async def tc_c_55_cs(ctx: CaseContext) -> None:
    await run_c_55_cs(ctx)


@case(
    id="TC_C_52_CS",
    block=BLOCK,
    title="Authorization using Contract Certificates 15118 - Online - Central contract certificate validation - Accepted",
    part6=f"{DOC}, TC_C_52_CS",
    purpose="A station that cannot check the chain itself hands the certificate to the CSMS and charges on its answer.",
    requirements="C07.FR.01, C07.FR.02, C07.FR.06",
    preconditions="EVConnectedPreSession, V2GRootCertificate installed and no MORootCertificate",
    assertions=(
        "an AuthorizeRequest carries the EMAID as an eMAID idToken",
        "the AuthorizeRequest carries the contract certificate for the CSMS to validate",
        "a TransactionEventRequest reports the transaction started, triggerReason Authorized",
    ),
    fault=FaultSpec(
        name="pnc_central_validation_refused_locally",
        description="Refuses a chain it cannot check itself instead of handing it to the CSMS.",
        expected_case="TC_C_52_CS",
        expected_check="C52: an AuthorizeRequest carries the EMAID as an eMAID idToken",
    ),
    configure=_pnc_config(central=True, offline_validation=True),
)
async def tc_c_52_cs(ctx: CaseContext) -> None:
    await run_c_52_cs(ctx)


@case(
    id="TC_C_53_CS",
    block=BLOCK,
    title="Authorization using Contract Certificates 15118 - Online - Central contract validation fails",
    part6=f"{DOC}, TC_C_53_CS",
    purpose="A certificate the CSMS calls revoked starts nothing.",
    requirements="C07.FR.01, C07.FR.02, C07.FR.06",
    preconditions="EVConnectedPreSession, V2GRootCertificate installed and no MORootCertificate",
    assertions=(
        "an AuthorizeRequest carries the contract certificate for the CSMS to validate",
        "no TransactionEventRequest follows the refused contract certificate",
        "the station holds no transaction",
    ),
    fault=FaultSpec(
        name="pnc_starts_after_certificate_revoked",
        description="Starts the transaction although the CSMS reported the contract certificate revoked.",
        expected_case="TC_C_53_CS",
        expected_check="C53: no TransactionEventRequest follows the refused contract certificate",
    ),
    configure=_pnc_config(central=True, offline_validation=True),
)
async def tc_c_53_cs(ctx: CaseContext) -> None:
    await run_c_53_cs(ctx)
