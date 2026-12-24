"""A reference OCPP 2.0.1 charge point used as the system under test.

This is a test double, not a certified implementation.  It speaks the
charge-point side of the protocol so the suite has something to drive, and it
can be told to misbehave through :mod:`ocppconform.faults`.

It is deliberately driven the way the Part 6 document describes a charge point
being driven: physical things happen (a cable is plugged, an idToken is
presented, a parking bay fills up) and the charge point decides which messages
that produces, based on its own configuration - ``TxCtrlr.TxStartPoint``,
``TxCtrlr.TxStopPoint``, ``AuthCtrlr.AuthEnabled`` and the rest of the device
model.  The cases call those physical actions and then assert on the wire.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import random
import re
import ssl
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import faults as faults_mod
from . import ocmf, ocmf_station
from . import pnc, rpc, tls, ws, x509
from .authstore import AuthCache, AuthEntry, AuthStore, LocalAuthList
from .device_model import Component, DeviceModel, normalise, now_iso
from .monitoring import MonitorStore, _component_from_json, default_monitors
from .outbox import Outbox
from .schema import SCHEMA_DIR, SchemaStore

CERT_DIR = Path(__file__).parent / "certs"

#: TxStartPoint / TxStopPoint values from the OCPP 2.0.1 enumeration.
TX_POINTS = (
    "ParkingBayOccupancy",
    "EVConnected",
    "Authorized",
    "DataSigned",
    "PowerPathClosed",
    "EnergyTransfer",
)

CSMS_ACTIONS = (
    "CertificateSigned",
    "NotifyAllowedEnergyTransfer",
    "NotifyWebPaymentStarted",
    "SetDefaultTariff",
    "UpdateDynamicSchedule",
    "ChangeAvailability",
    "ClearCache",
    "ClearChargingProfile",
    "ClearDisplayMessage",
    "CostUpdated",
    "CustomerInformation",
    "DataTransfer",
    "DeleteCertificate",
    "Get15118EVCertificate",
    "GetBaseReport",
    "GetChargingProfiles",
    "GetCompositeSchedule",
    "GetDisplayMessages",
    "GetInstalledCertificateIds",
    "GetLocalListVersion",
    "GetLog",
    "GetMonitoringReport",
    "GetReport",
    "GetTransactionStatus",
    "GetVariables",
    "InstallCertificate",
    "PublishFirmware",
    "ReserveNow",
    "CancelReservation",
    "RequestStartTransaction",
    "RequestStopTransaction",
    "Reset",
    "SendLocalList",
    "SetChargingProfile",
    "SetDisplayMessage",
    "ClearVariableMonitoring",
    "SetMonitoringBase",
    "SetMonitoringLevel",
    "SetNetworkProfile",
    "SetVariableMonitoring",
    "AdjustPeriodicEventStream",
    "AFRRSignal",
    "SetVariables",
    "TriggerMessage",
    "UnlockConnector",
    "UnpublishFirmware",
    "UpdateFirmware",
)


def _snake(action: str) -> str:
    """CamelCase action name -> snake_case handler suffix."""
    out = []
    for index, char in enumerate(action):
        if char.isupper() and index:
            out.append("_")
        out.append(char.lower())
    return "".join(out)


def _snake_action(action: str) -> str:
    """CamelCase action name -> snake_case, keeping an acronym run together.

    ``SetDERControl`` is ``set_der_control``, not ``set_d_e_r_control``: the 2.1
    actions carry acronyms (DER, V2X, EV) that the letter-by-letter rule splits.
    """
    out: list[str] = []
    for index, char in enumerate(action):
        if char.isupper() and index:
            previous = action[index - 1]
            following = action[index + 1] if index + 1 < len(action) else ""
            if not previous.isupper() or (following and following.islower()):
                out.append("_")
        out.append(char.lower())
    return "".join(out)


def _sha256_hex(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _parse_time(value: str | None) -> datetime | None:
    """An OCPP timestamp, or None when it is missing or not a timestamp."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _parse_ocpp_time(text) -> "datetime | None":
    """An OCPP dateTime, or None when it is absent or unreadable."""
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def utc_now(offset_s: float = 0.0) -> str:
    moment = datetime.now(timezone.utc) + timedelta(seconds=offset_s)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def utc_stamp(moment: datetime) -> str:
    """The wire format for an absolute moment, in the same shape as :func:`utc_now`."""
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class ChargePointConfig:
    """Structural facts about the charge point under test."""

    identity: str = "CP001"
    #: The connector status the station reports for every connector when it boots. Available is
    #: what a lab station boots with; Unavailable is what a station reports when it is not ready
    #: to charge, and a suite that wants to exercise the availability cases from that starting
    #: point sets it here rather than leaving it to whatever the previous case left behind.
    boot_connector_status: str | None = None
    #: The idToken the station treats as a master pass. The group idToken that goes with it
    #: comes from the CSMS's AuthorizeResponse; the station no longer holds
    #: AuthCtrlr.MasterPassGroupId, which the OCPP errata removed from the test tool
    #: (2.0.1 Errata 2026-11, section 6.2.8, pages 102-143).
    master_pass_token: str = ""
    #: The OCPP-J subprotocol this station speaks; 2.1 changes it and the message set.
    subprotocol: str = "ocpp2.0.1"
    vendor_name: str = "ocppconform"
    model: str = "ReferenceCP"
    serial_number: str = "SN-0001"
    firmware_version: str = "1.0.0"
    #: Location and signing certificate TC_F_19_CS names in its UpdateFirmware. Both default to
    #: values no station can accept: the simulated suite downloads nothing, and a rig supplies
    #: its own in the configuration.
    firmware_location: str = "ftp://firmware.example/cp.bin"
    firmware_signing_certificate: str = "PLACEHOLDER-not-a-certificate"
    connectors: tuple[tuple[int, int], ...] = ((1, 1), (1, 2))
    #: ConnectorType of each connector, in the order of ``connectors``. A station
    #: offers what it offers; a case that reserves by connector type says which.
    connector_types: tuple[str, ...] = ()
    display_priorities: tuple[str, ...] = ("AlwaysFront", "InFront", "NormalCycle")
    display_formats: tuple[str, ...] = ("ASCII", "UTF8", "URI")
    display_languages: tuple[str, ...] = ("en", "de")
    der_control_types: tuple[str, ...] = ("FixedVar", "LimitMaxDischarge")
    v2x_session: bool = False
    #: The power the EV in this station's V2X session says it can take and give, in watts.
    #: A case compares the needs the station forwards with these numbers; against a real
    #: station the EV is its own and the case can only check that the numbers are there.
    v2x_max_charge_power: int = 10000
    v2x_max_discharge_power: int = 5000
    #: The charging profile purposes this station accepts. A purpose it does not accept is
    #: refused with UnsupportedPurpose, which is what a station without that capability does.
    supported_purposes: tuple[str, ...] = (
        "ChargingStationMaxProfile",
        "TxDefaultProfile",
        "TxProfile",
        "PriorityCharging",
        "LocalGeneration",
    )
    #: The optional smart charging features this station implements. A profile that asks for
    #: one of them and does not get it is an invalid schedule, as the document requires.
    smart_charging_features: tuple[str, ...] = (
        "UseLocalTime",
        "RandomizedDelay",
        "LimitAtSoC",
    )
    #: Whether this station does local cost calculation with tariffs (I01).
    tariff_support: bool = True
    #: Whether a tariff may carry conditions on its prices (I01).
    tariff_conditions_supported: bool = False
    #: Whether the station can process a driver-specific tariff from an authorization (I08).
    driver_tariff_support: bool = True
    #: What the station does with a tariff it cannot process: Deauthorize, UseDefaultTariff, CentralCost.
    tariff_handle_failed: str = "Deauthorize"
    #: Whether this station swaps batteries, and how many charged ones it holds (S01).
    battery_swapping: bool = False
    batteries_available: int = 0
    #: Whether a VAT validation request names the EVSE it was typed at (C07).
    vat_number_evse: bool = True
    #: What a payment terminal authorizes for one transaction (C05).
    payment_max_cost: float = 25.0
    #: How many contract certificate chains the station can hold (M01, ISO 15118-20).
    number_of_supported_ev_certificates: int = 5
    #: What the payment terminal answers when the station settles: Settled, Failed or Rejected.
    payment_settlement_outcome: str = "Settled"
    payment_currency: str = "EUR"
    #: The control mode the EV asks for in a V2X session (K16).
    v2x_control_mode: str = "DynamicControl"
    #: Whether the station can renegotiate the ISO 15118 service when the CSMS rejects its needs (Q01).
    iso15118_renegotiation_supported: bool = True
    #: The display message states this station can show (O01.FR.02).
    display_message_states_supported: tuple[str, ...] = (
        "Charging",
        "Faulted",
        "Idle",
        "Unavailable",
        "Suspended",
    )
    #: Whether the station accepts payment starts from the CSMS for a terminal session (C25).
    web_payments_enabled: bool = False
    #: Whether the station can process customer information requests at all (N09, N10).
    customer_information_supported: bool = True
    #: Whether the station holds a log it can upload when the CSMS asks for one (N01).
    log_upload_available: bool = True
    #: The log destination TC_F_16_CS names in its GetLog. The default is a host that does not
    #: exist, so our own station reports UploadFailure after the Uploading it already sent, and a
    #: rig supplies a URL its station can reach. No constant is acceptable to a real station.
    log_location: str = "ftp://logs.example/CP001"
    #: How long this station takes to upload a log, in seconds. A station that uploads instantly
    #: cannot be caught mid-upload by a trigger, so this is the station's own property and a rig
    #: sets its own; TC_F_16_CS waits a fraction of it rather than assuming a speed.
    log_upload_seconds: float = 0.6
    #: The transfer mode a V2X station asks for, and the mode it asks for when the CSMS named no
    #: allowed modes at all (Q02).
    v2x_requested_mode: str = "DC_BPT"
    v2x_charging_only_request: str = "DC"
    v2x_available_modes: tuple[str, ...] = ("DC", "DC_BPT", "DC_ACDP", "DC_ACDP_BPT")
    #: Whether a V2X transfer needs the CSMS to name the allowed energy transfer modes first (Q02).
    v2x_requires_allowed_modes: bool = False
    #: Operation modes the station accepts in a charging profile period (Q08).
    v2x_operation_modes: tuple[str, ...] = ("ChargingOnly", "CentralSetpoint", "LocalFrequency")
    #: Whether the station always starts a session in charging only, even when the EV asks for V2X (Q02).
    v2x_starts_charging_only: bool = False
    #: Which EV control protocol the EV speaks: ISO15118 or CHAdeMO. Both negotiate a bidirectional
    #: transfer and both send their charging needs, but the reusable state that sets the session up
    #: differs (Q01, Q10; Errata 2026-11 6.2.62, pages 809-878).
    ev_protocol: str = "ISO15118"
    #: Whether NotifyChargingLimit carries the schedule behind the limit (K12).
    notify_charging_limit_with_schedules: bool = True
    #: Whether the station can put its power electronics to sleep on request (Q10).
    evse_sleep_supported: bool = False
    #: The limit, in amps, the station's own external-constraint profile carries when an
    #: external system has handed it one. A station that generates that profile says so
    #: here; a station that does not is a station that never generates one.
    external_constraint_limit: float = 16.0
    # The multiplier a station applies to a setpoint an external control system asks for
    # (Q05). It depends on the site's power electronics, so it is configuration.
    external_setpoint_multiplier: float = 1.0
    v2x_measurands_started: tuple[str, ...] = ("Power.Active.Export", "Current.Export")
    v2x_measurands_updated: tuple[str, ...] = ("Power.Active.Export", "Current.Export", "Voltage")
    v2x_measurands_ended: tuple[str, ...] = ("Power.Active.Export",)
    heartbeat_interval: int = 300
    auto_heartbeat: bool = False
    valid_id_token: str = "04A1B2C3D4E5F6"
    invalid_id_token: str = "BAD00000000000"
    id_token_type: str = "ISO14443"
    evse_id: int = 1
    connector_id: int = 1
    call_timeout: float = 5.0
    basic_auth_password: str = "ocppconform-Test-2026"
    #: The OCSP responder a contract certificate's hash data points at. A station
    #: that checks revocation knows where to ask; the reference station sends the
    #: address and does not call it, and the cases say which part is structural.
    ocsp_responder_url: str = "http://ocsp.ocppconform.invalid"

    # -- security ---------------------------------------------------------
    security_profile: int = 1
    supported_security_profiles: tuple[int, ...] = (1, 2, 3)
    csms_root: str = "root-ca-1.pem"
    client_cert: str | None = None
    client_key: str | None = None
    server_hostname: str = "localhost"
    #: Additional CSMS URLs the charge point may fall back to (network profiles).
    fallback_urls: tuple[str, ...] = ()

    # -- device model overrides -------------------------------------------
    variables: dict[tuple[str, str], str] = field(default_factory=dict)
    #: Values for one instance of a variable, keyed (component, variable, instance):
    #: OCPPCommCtrlr.MessageAttempts is a single variable with a TransactionEvent instance
    #: beside its plain value, and a case that means the instance has to say so.
    variable_instances: dict[tuple[str, str, str], str] = field(default_factory=dict)

    # -- behaviour --------------------------------------------------------
    #: How long the charge point waits for an EV before it gives up, in seconds.
    auto_connect: bool = True
    #: Whether the charge point reconnects on its own after a connection loss.
    auto_reconnect: bool = True
    #: Whether an invalid token on a running transaction suspends the energy flow when
    #: StopTxOnInvalidId is false. Part 6 Edition 3 (TC_C_15_CS, step 2) requires the station
    #: to report transactionInfo.chargingState SuspendedEVSE; Edition 4 (step 3) forbids that
    #: state and the Deauthorized trigger, so the transaction keeps running. One station cannot
    #: do both, so the edition the suite is validating is a station setting: True is Edition 3's
    #: behaviour and the default, False is Edition 4's.
    suspend_on_invalid_id: bool = True
    #: Whether clock-aligned values are reported on the transaction instead of on a
    #: MeterValuesRequest. Part 6's clock-aligned cases let the station choose: TC_J_02_CS steps
    #: 1-2 are a MeterValuesRequest, steps 3-4 a TransactionEventRequest with triggerReason
    #: MeterValueClock, and both editions keep both sets of tool validations. Off is the
    #: MeterValuesRequest the reference station sends by default.
    clock_aligned_on_transaction_event: bool = False
    #: Whether this station learns which EVSE a transaction runs on only after it starts. With
    #: this on and TxCtrlr.TxStartPoint Authorized, a transaction started by an authorization is
    #: announced by a Started event that names no EVSE and carries no meter values, followed by
    #: an Updated event that names the EVSE and carries the Transaction.Begin values - what both
    #: editions of TC_J_08_CS validate. A station that always names the EVSE at Started cannot
    #: exercise the case's own scenario, so the behaviour is a station setting, off by default.
    tx_start_evse_unknown: bool = False
    #: TxCtrlr.ResumptionTimeout: 0 means a transaction is ended when the station restarts,
    #: and None that the station does not support resumption at all.
    tx_resumption_timeout: int | None = 0
    #: TxCtrlr.AllowEnergyTransferResumption: whether the transfer itself resumes.
    allow_energy_transfer_resumption: bool = False
    #: Whether the CSMS may change SecurityCtrlr.Identity. A station that keeps its
    #: identity read-only and one that accepts a rename are both conformant.
    identity_writable: bool = False
    #: Connection slots the station has a NetworkConfiguration component for.
    network_profile_slots: tuple[int, ...] = ()
    #: Base report types this station implements. SummaryInventory is optional in
    #: 2.0.1 and the 2.1 document has a case for each answer, so it is a setting.
    base_reports: tuple[str, ...] = ("ConfigurationInventory", "FullInventory")
    #: Component criteria this station can filter a custom report by.
    component_criteria_supported: tuple[str, ...] = ("Enabled", "Available", "Problem")
    #: The monitoring bases the station can select (N03.FR.02). The schema names three, and
    #: a station that does not implement one answers NotSupported for it.
    monitoring_bases_supported: tuple[str, ...] = ("All", "FactoryDefault", "HardWiredOnly")
    #: The monitoring criteria the station understands (N02.FR.02).
    monitoring_criteria_supported: tuple[str, ...] = (
        "ThresholdMonitoring",
        "DeltaMonitoring",
        "PeriodicMonitoring",
        "TargetDeltaMonitoring",
    )
    #: Whether a security profile may be lowered at all. Downgrading to profile 1 is
    #: refused whatever this says; the 2.1 document has a case for each answer.
    allow_security_profile_downgrade: bool = True
    #: Whether a connection profile may name security profile 1 at all. The 2.1
    #: document has a case for a station that refuses it and one that allows it.
    refuse_security_profile_1: bool = False
    #: Whether ResetRequest with an evseId is supported (TC_B_28_CS/B_29_CS run
    #: the variant of a station that does not support it).
    evse_reset_supported: bool = True
    #: The station's own charging limit per connector, in amps: what a composite schedule
    #: falls back to when no profile lowers it.
    local_limit_amps: float = 32.0


@dataclass
class Reservation:
    """A reservation the CSMS placed on one EVSE.

    The reservation covers the whole EVSE: every connector of it reports
    Reserved, because that is what the EV driver standing at the station sees.
    A reservation with no ``evse_id`` is placed on the EVSE the station picks.
    """

    id: int | None
    evse_id: int
    id_token: str | None = None
    group_id_token: str | None = None
    expiry: str | None = None
    connector_type: str | None = None
    timer: asyncio.Task | None = None


@dataclass
class Transaction:
    transaction_id: str
    evse_id: int
    connector_id: int
    seq_no: int = 0
    charging_state: str = "EVConnected"
    id_token: str | None = None
    remote_start_id: int | None = None
    stopped_reason: str | None = None
    started_offline: bool = False
    energy_wh: float = 0.0
    meter_start: float = 1000.0
    #: The limit the CSMS set on this transaction, if it set one (2.1).
    transaction_limit: dict | None = None
    #: Whether the station has told the CSMS which EVSE this transaction runs on. False only for
    #: a station that starts the transaction before it knows (cfg.tx_start_evse_unknown).
    evse_announced: bool = True

    def to_dict(self) -> dict:
        return {
            "transaction_id": self.transaction_id,
            "evse_id": self.evse_id,
            "connector_id": self.connector_id,
            "seq_no": self.seq_no,
            "charging_state": self.charging_state,
            "id_token": self.id_token,
            "started_offline": self.started_offline,
        }


#: Faults that make the station treat a refused idToken as accepted.
ACCEPT_ANY_TOKEN_FAULTS = (
    "authorize_accepts_invalid",
    "authorize_accepts_blocked",
    "authorize_accepts_invalid_with_cable_lock",
    "authorize_accepts_expired",
    "authorize_accepts_unknown",
)

#: Faults that keep a transaction running although its token was refused.
KEEP_RUNNING_FAULTS = (
    "no_deauthorize_after_offline_invalid",
    "no_deauthorize_with_energy_limit",
    "no_suspend_after_offline_invalid",
    "no_suspend_evse_after_offline_invalid",
    "offline_unknown_id_starts_charging",
)


# ---------------------------------------------------------------------------
# What a connector reset has to clear
# ---------------------------------------------------------------------------
# A conformance run shares one station across every case, so whatever a case leaves on a
# connector is the next case's starting state. The reset is only as complete as the list it
# works from, and a list written from memory goes stale the moment the station grows a field:
# ev_timeout_ended was left out of it and a case three blocks later failed for a session it
# had not started. The lists below are that inventory, they are what reset_connector works
# from, and tests/test_state_inventory.py reads this module and fails when the station grows
# per-connector state that none of them covers.

#: Per-connector state the reset clears, by attribute name. Every entry is keyed by
#: (evse_id, connector_id): a transaction, the authorization the last session left standing,
#: a reservation, a session's cost, a tariff the station refused, a plug retention lock that
#: failed.
RESET_PER_CONNECTOR: tuple[str, ...] = (
    "transactions",
    "auth_state",
    "ev_timeout_ended",
    "reserved",
    "last_reserved_at",
    "cost_state",
    "tariff_refused",
    "tariff_central_cost",
    "csms_cost",
    "lock_problem",
)

#: Per-session side tables, keyed by idToken rather than by connector: the limits a scanned
#: QR code set and the payment a terminal authorised belong to the session that opened them,
#: and the token type is recorded for the transaction it started.
RESET_PER_SESSION: tuple[str, ...] = ("qr_limits", "payments", "token_types")

#: Latches a faulted or suspended session leaves set on the station, which would stop the
#: next session from starting at all. Cleared to False.
RESET_STATION_LATCHES: tuple[str, ...] = ("evse_sleep",)

#: State the reset clears by name, because it is not a plain per-connector container: the EV
#: connection timer is a task that has to be cancelled, the EVSE power is keyed by EVSE, and
#: the driver display holds what the last session cost. Named here so the inventory test sees
#: them; reset_connector clears each one explicitly.
RESET_BY_NAME: tuple[str, ...] = ("_ev_connect_timeouts", "evse_power", "driver_display")

#: Per-connector and per-station state a connector reset deliberately leaves alone, and why.
#: An entry here is a decision, not an oversight: the test requires a reason with each one.
RESET_EXEMPT: dict[str, str] = {
    "connector_status": (
        "the reset reports Available for the connector, which is the status it sets"
    ),
    "reservations": (
        "a reservation is the CSMS's own record: the reset drops the ones for this EVSE and "
        "restore_reservations drops the rest"
    ),
    "reserved_at": (
        "keyed by EVSE, and cleared wholesale by the reset rather than one connector at a time"
    ),
    "_meter_tasks": (
        "the meter loop is stopped by _tx_stop, which the reset runs first"
    ),
    "evs": (
        "the physical world: restore_connectors unplugs the cable and leaves the bay, and "
        "unplug clears the session fields of the EV state"
    ),
    "driver_language": (
        "the language the driver chose at the display, not state a session leaves"
    ),
}


@dataclass
class EVState:
    """What the physical world is doing at one connector."""

    evse_id: int
    connector_id: int
    parked: bool = False
    connected: bool = False
    power_path_closed: bool = False
    data_signed: bool = False
    energy_transfer: bool = False
    suspended_ev: bool = False
    suspended_evse: bool = False
    availability: str = "Available"

    def to_dict(self) -> dict:
        return {
            "evse_id": self.evse_id,
            "connector_id": self.connector_id,
            "parked": self.parked,
            "connected": self.connected,
            "power_path_closed": self.power_path_closed,
            "data_signed": self.data_signed,
            "energy_transfer": self.energy_transfer,
            "suspended_ev": self.suspended_ev,
            "suspended_evse": self.suspended_evse,
            "availability": self.availability,
        }


def _as_list(value):
    """A criterion field the schema types as an array, read as a list either way."""
    if value is None:
        return []
    return list(value) if isinstance(value, (list, tuple)) else [value]


def _one_rate_unit(value: str) -> str:
    """One charging rate unit from a device-model value that may list several.

    SmartChargingCtrlr.RateUnit holds the units the station supports as a list
    ("A,W"); a charging schedule carries exactly one, so the first is taken rather
    than copying the list into a field the schema types as a single enum.
    """
    for part in str(value or "").replace(";", ",").split(","):
        part = part.strip()
        if part in ("A", "W"):
            return part
    return "A"


class ReferenceChargePoint:
    """Charge-point side OCPP 2.0.1 state machine over one WebSocket."""

    #: Actions the CSMS may send to this station. A protocol with more messages
    #: replaces this, so one station implementation serves every version.
    csms_actions: tuple[str, ...] = CSMS_ACTIONS
    #: The document whose schemas this station checks the CSMS's requests against. A
    #: later protocol names its own set.
    schema_directory = SCHEMA_DIR
    #: Whether the station refuses a request its document does not define. A station that
    #: answers a message it cannot parse is not conformant, so this is on unless a protocol's
    #: own cases are not yet written to their schemas.
    validates_inbound_payloads = True
    #: 2.0.1's CertificateHashDataType carries the OCSP responder URL; 2.1 dropped it.
    certificate_hash_has_responder_url: bool = True
    #: Whether the station reports the DER controller component (2.1 only).
    der_variables: bool = False
    #: Device-model variables only this protocol version declares.
    extra_variables: tuple = ()
    #: How ReserveNowRequest names the EVSE. 2.0.1 has a flat ``evseId``; 2.1
    #: replaced it with an ``evse`` object, so the field follows the protocol.
    reserve_now_evse_field: str = "evseId"

    def __init__(self, config: ChargePointConfig | None = None, faults: "faults_mod.Faults" | None = None) -> None:
        self.cfg = config or ChargePointConfig()
        self.faults = faults or faults_mod.Faults()
        #: The message schemas this station holds the CSMS to. The files are read once per
        #: message name, so a station per case costs one parse of each schema it is sent.
        self.schemas = SchemaStore(self.schema_directory)
        self.peer: rpc.RpcPeer | None = None
        self.socket: ws.WebSocket | None = None
        self.url: str | None = None
        self.registration_status: str | None = None
        self.connector_status: dict[tuple[int, int], str] = {}
        self.transactions: dict[tuple[int, int], Transaction] = {}
        #: Connectors whose last session ended by EVConnectionTimeout. The authorization behind
        #: that session was cached from the CSMS and was never joined by an EV, so the next
        #: cable plug must not start a new transaction from it (TC_E_39_CS). A token on the
        #: local authorization list is a standing authorization and still starts, which is what
        #: TC_E_05_CS asserts; a presented token or a remote start clears the mark.
        self.ev_timeout_ended: set[tuple[int, int]] = set()
        #: Reservations by id; a reserved connector stays reserved across a reboot.
        self.reservations: dict[int, Reservation] = {}
        #: When each reservation was placed: monotonic for the wait, ISO for the report (I12.FR.07).
        self.reserved_at: dict[int, tuple[float, str]] = {}
        #: The reservation a session was started from, by connector.
        self.last_reserved_at: dict[tuple[int, int], tuple[float, str]] = {}
        #: Which reservation holds a connector, so a connector's status can be explained.
        self.reserved: dict[tuple[int, int], int] = {}
        self.auth_state: dict[tuple[int, int], tuple[str | None, str | None]] = {}
        self._meter_tasks: dict[tuple[int, int], asyncio.Task] = {}
        self.errors: list[str] = []
        self.events: list[str] = []
        self.device_model = DeviceModel(
            self.cfg.connectors,
            self.cfg.variables,
            instance_overrides=self.cfg.variable_instances,
            network_slots=self.cfg.network_profile_slots,
            connector_types=self.cfg.connector_types,
            der_variables=self.der_variables,
            extra_variables=self.extra_variables,
        )
        # The device model answers some settings only in the light of what the station knows.
        self.device_model.faults = self.faults
        if self.cfg.identity_writable:
            identity = self.device_model.find(Component("SecurityCtrlr"), "Identity")
            if identity is not None:
                identity.mutability = "ReadWrite"
        self.auth = AuthStore(
            LocalAuthList(enabled=self.device_model.get_bool("LocalAuthListCtrlr", "Enabled")),
            AuthCache(
                enabled=self.device_model.get_bool("AuthCacheCtrlr", "Enabled"),
                lifetime=self.device_model.get_int("AuthCacheCtrlr", "LifeTime", 3600),
            ),
        )
        self.group_tokens: dict[str, str] = {}
        #: What the station shows the EV driver: the last message it was given, and the
        #: running or final total cost. A case reads this to see what the driver sees.
        self.driver_display: dict[str, Any] = {}
        #: DisplayMessages the CSMS installed, by id (O01-O05).
        self.display_messages: dict[int, dict] = {}
        #: The language each connector's driver chose (O03).
        self.driver_language: dict[tuple[int, int], str] = {}
        #: The variable monitors the station holds, and the level and base that apply.
        self.monitors = default_monitors(self.cfg.connectors)
        #: The power each EVSE is delivering, which is what a Power monitor watches.
        self.evse_power: dict[int, float] = {}
        self._firmware_task: asyncio.Task | None = None
        self._log_task: asyncio.Task | None = None
        self.outbox = Outbox()
        self.evs: dict[tuple[int, int], EVState] = {
            (e, c): EVState(e, c) for (e, c) in self.cfg.connectors
        }
        #: Certificate store: certificateType -> list of x509.Certificate.
        self.installed: dict[str, list[x509.Certificate]] = {}
        #: Certificate chains, as ISO 15118 installs them: leaf first, then the sub-CAs.
        self.installed_chains: dict[str, list[list[x509.Certificate]]] = {}
        for name in ("CSMSRootCertificate", "ManufacturerRootCertificate"):
            self.installed.setdefault(name, [])
        self.roots: list[x509.Certificate] = []
        if self.cfg.csms_root:
            root_file = CERT_DIR / self.cfg.csms_root
            if root_file.exists():
                self.roots = x509.certificates_in(root_file.read_text(encoding="utf-8"))
        #: A root installed for a network profile the station has not used yet.
        self._pending_root: x509.Certificate | None = None
        #: Contract certificates the station holds, and the EMAIDs they belong to.
        self._contract_store = pnc.ContractCertificateStore()
        #: idToken type per token, so a transaction reports the type it was started with.
        self.token_types: dict[str, str] = {}
        self.own_certificate: x509.Certificate | None = None
        self.sign_certificate_requests: list[float] = []
        #: Which CSR fixture the station last sent, so a case can say what it saw.
        self.last_csr_name: str | None = None
        #: The revocation status the CSMS gave for each certificate, by serial number.
        self.certificate_statuses: dict[str, str] = {}
        #: Whether an ISO 15118 session is running: only then do charging schedules go to the EV.
        self.iso15118_session = False
        self.firmware_status: str = "Idle"
        self.log_status: str = "Idle"
        self.messages_before_registration: list[str] = []
        self.security_events: list[dict] = []
        self.connection_losses: int = 0
        self.tls_failures: list[tuple[str, str, str]] = []
        self.tls_failure_log: list[tuple[str, str, str]] = []
        self._controlled_disconnect = False
        self._reconnecting = False
        self._tasks: set[asyncio.Task] = set()
        #: The EV connection timeout each authorized-without-a-cable session is running on.
        self._ev_connect_timeouts: dict[tuple[int, int], asyncio.Task] = {}
        self._boot_interval: float = float(self.cfg.heartbeat_interval)
        self._online = asyncio.Event()
        self._closing = False
        self._reconnect_task: asyncio.Task | None = None
        self._boot_retry_task: asyncio.Task | None = None
        self._sign_task: asyncio.Task | None = None
        self.transaction_history: list[Transaction] = []
        self.charging_profiles: dict[int, dict] = {}
        #: Profiles that an offline period longer than their maxOfflineDuration invalidated.
        self.invalid_profiles: set = set()
        #: The randomized delay the station drew for a schedule, by profile id (K01.FR.92).
        self.randomized_delays: dict = {}
        #: Whether the station is sleeping the EVSE for the running transaction (Q10).
        self.evse_sleep: bool = False
        #: Tariffs the CSMS installed, by EVSE and then tariff id (I01).
        self.tariffs: dict[int, dict[str, dict]] = {}
        #: Tariffs that were cleared while a transaction was still using them (I01).
        self.tariffs_in_use: dict[int, dict[str, dict]] = {}
        #: Running cost per transaction, and the seconds and energy behind it (I07, I12).
        self.cost_state: dict[tuple[int, int], dict] = {}
        #: Driver-specific tariffs, by EVSE and tariff id, with the tokens they belong to (I08, I09).
        self.driver_tariffs: dict[int, dict[str, dict]] = {}
        #: Sessions whose tariff could not be processed, and sessions priced by the CSMS (I08).
        self.tariff_refused: dict[tuple[int, int], bool] = {}
        self.tariff_central_cost: dict[tuple[int, int], bool] = {}
        self.tariff_problems: list[dict] = []
        #: The running cost the CSMS reported for a session (E16).
        self.csms_cost: dict[tuple[int, int], float] = {}
        #: Periodic event streams, by the monitor that opened them (N08).
        self.streams: dict[int, dict] = {}
        #: Battery swaps the CSMS asked for, by request id (S01).
        self.battery_swaps: dict = {}
        #: How many charged batteries the station holds right now (S01).
        self.battery_batteries: int = self.cfg.batteries_available
        #: The limits a scanned QR code set for its session, by token (C10).
        self.qr_limits: dict[str, dict] = {}
        #: The VAT numbers the driver typed and what the CSMS said about them (C07).
        self.vat_results: dict[str, str | None] = {}
        #: Payment authorizations the terminal opened, by token (C05).
        self.payments: dict[str, dict] = {}
        #: The control mode the EV last asked for, when it asked for one (K16).
        self.ev_control_mode: str | None = None
        #: Transactions running with priority charging on (K21).
        self.priority_charging: set = set()
        #: The state of charge the EV last reported, when it reports one (K01.FR.100).
        self.ev_soc: float | None = None
        #: Charging limits an external system put on the station, by profile id (K12).
        self.external_constraints: dict[int, dict] = {}
        #: The state the station itself is in, which decides which display messages show (O01).
        self.station_state: str = "Available"
        #: The payment start the CSMS announced for a terminal session, when it announced one (C25).
        self.web_payment_started: dict | None = None
        #: The connectors whose plug retention lock has failed, which stops a charge starting on
        #: that connector (G05). Per connector: a station with two of them keeps charging on the
        #: one whose lock is fine.
        self.lock_problem: set[tuple[int, int]] = set()
        #: The setpoint an external control system last asked for (Q05).
        self.external_setpoint: dict | None = None
        #: The charge and discharge limits an external system last applied (Q05).
        self.external_limits: dict | None = None
        #: When each profile was installed, which is where a Relative schedule starts.
        self.profile_installed_at: dict[int, datetime] = {}
        #: The energy transfer modes the CSMS allowed in its Authorize answer, when it named any (Q02).
        self.allowed_energy_transfer: list | None = None
        #: The profile id a single external limit is kept under, so a later one replaces it (Q06).
        self.single_external_limit_id: int | None = None
        #: Whether the station owes itself an external-constraint profile at connect time; the
        #: install is a message, so it happens on connect rather than in the constructor.
        self._external_constraint_pending = self._external_constraint_band()
        #: DER controls the CSMS installed, by controlId (R01, R04).
        self.der_controls: dict[str, dict] = {}
        #: The operation mode the station is running in (2.1, K01.FR.110).
        self.operation_mode: str = "ChargingOnly"
        self._offline_since: float | None = None
        self.network_profiles: dict[int, dict] = {
            1: {
                "ocppCsmsUrl": "",
                "ocppVersion": "OCPP20",
                "securityProfile": self.cfg.security_profile,
                "ocppInterface": "Wired0",
                "messageTimeout": self.device_model.get_int("OCPPCommCtrlr", "MessageTimeout", 30),
            }
        }
        self._pending_priority: str | None = None
        self._sign_pending: str | None = None
        self._sign_wait_minimum: int = 5
        self._sign_repeat_times: int = 1

    # ------------------------------------------------------------------ props
    @property
    def online(self) -> bool:
        return self._online.is_set()

    @property
    def ev(self) -> EVState:
        return self.evs[(self.cfg.evse_id, self.cfg.connector_id)]

    @property
    def external(self) -> bool:
        return False

    def _var(self, component: str, variable: str) -> str:
        return self.device_model.get_value(component, variable)

    def _points(self, component: str, variable: str) -> set[str]:
        return set(self.device_model.get_list(component, variable))

    @property
    def tx_start_points(self) -> set[str]:
        points = self._points("TxCtrlr", "TxStartPoint")
        return points or {"Authorized"}

    @property
    def tx_stop_points(self) -> set[str]:
        points = self._points("TxCtrlr", "TxStopPoint")
        return points or {"Authorized"}

    def _spawn(self, coro, name: str | None = None) -> asyncio.Task:
        task = asyncio.create_task(coro, name=name)
        self._tasks.add(task)

        def _done(finished: asyncio.Task) -> None:
            self._tasks.discard(finished)
            if finished.cancelled():
                return
            exc = finished.exception()
            if exc is not None:
                self.errors.append(f"background task failed: {exc!r}")

        task.add_done_callback(_done)
        return task

    # ------------------------------------------------------------- connection
    def _ssl_context(self) -> ssl.SSLContext | None:
        if self.cfg.security_profile < 2:
            return None
        root = self.cfg.csms_root or None
        root_pem = "".join(cert.pem() for cert in self.roots) if self.roots else None
        if self.faults.on("accept_invalid_csms_certificate"):
            root = None
            root_pem = None
        options = tls.ClientOptions(
            root=root,
            root_pem=root_pem,
            client_cert=self._client_cert() if self.cfg.security_profile >= 3 else None,
            client_key=self._client_key() if self.cfg.security_profile >= 3 else None,
            server_hostname=self.cfg.server_hostname,
        )
        return tls.client_context(options)

    def _client_cert(self) -> str | None:
        if self.faults.on("client_cert_wrong_cn"):
            return "cp-client-wrongcn.pem"
        return self.cfg.client_cert

    def _client_key(self) -> str | None:
        if self.faults.on("client_cert_wrong_cn"):
            return "cp-client-wrongcn.key"
        return self.cfg.client_key

    def _auth_headers(self) -> dict[str, str] | None:
        if self.cfg.security_profile not in (1, 2):
            return None
        if not self.cfg.basic_auth_password:
            return None
        username = self.cfg.identity
        password = self.cfg.basic_auth_password
        if self.faults.on("basic_auth_wrong_username"):
            username = "CP-NOT-THE-IDENTITY"
        if self.faults.on("basic_auth_short_password"):
            password = "short"
        token = base64.b64encode(f"{username}:{password}".encode()).decode()
        return {"Authorization": f"Basic {token}"}

    async def connect(self, url: str | None = None) -> None:
        if getattr(self, "_external_constraint_pending", False):
            self._external_constraint_pending = False
            await self.generate_external_constraint()
        """Open the WebSocket to the CSMS, with TLS and credentials if configured.

        A station may know more than one CSMS address (a second network profile);
        they are tried in order, and a TLS refusal is recorded as the security
        event OCPP 2.0.1 asks for so the case can assert on it later.
        """
        targets = [url or self.url] + [u for u in self.cfg.fallback_urls if u]
        targets = [t for t in targets if t]
        if not targets:
            raise RuntimeError("no CSMS URL configured")
        # Dialling is the station starting again, not the station still going away: close() marks
        # it as closing so its loops stop, and that mark has to go when a socket is opened again.
        # Left set, every background task that checks it stops at once - a boot answered Rejected
        # scheduled a retry that returned without sending, and the station sat registered nowhere
        # for the rest of the run. The rig's power cycle is close() then connect(), so this is the
        # path a power-cycled station takes.
        self._closing = False
        last_error: Exception | None = None
        for target in targets:
            try:
                await self._connect_one(target)
                self.url = target
                return
            except (ssl.SSLError, ssl.SSLCertVerificationError, OSError, ws.WebSocketError) as exc:
                last_error = exc
                kind = self._classify_connection_failure(exc)
                if kind:
                    self.tls_failures.append((target, kind, str(exc)))
                    self.tls_failure_log.append((target, kind, str(exc)))
                self.events.append(f"connection to {target} failed: {exc!r}")
        if last_error is not None:
            raise last_error

    @staticmethod
    def _classify_connection_failure(exc: BaseException) -> str | None:
        """Map a TLS failure onto the SecurityEvent type the specification names."""
        if isinstance(exc, ssl.SSLCertVerificationError):
            return "InvalidCsmsCertificate"
        if isinstance(exc, ssl.SSLError):
            reason = getattr(exc, "reason", "") or str(exc)
            text = reason.upper()
            if "VERSION" in text or "PROTOCOL" in text:
                return "InvalidTLSVersion"
            if "CERTIFICATE" in text:
                return "InvalidCsmsCertificate"
        if isinstance(exc, ws.HandshakeError):
            return None
        return None

    async def _connect_one(self, target: str) -> None:
        self.socket = await ws.connect(
            target,
            subprotocols=(self.cfg.subprotocol,),
            extra_headers=self._auth_headers(),
            ssl_context=self._ssl_context(),
            server_hostname=self.cfg.server_hostname,
            timeout=self.cfg.call_timeout,
        )
        self.peer = rpc.RpcPeer(
            self.socket, name=f"cp:{self.cfg.identity}", call_timeout=self.cfg.call_timeout
        )
        for action in self.csms_actions:
            handler = getattr(self, f"_on_{_snake(action)}", None)
            if handler is None:
                # An action whose name carries an acronym binds under the other spelling.
                handler = getattr(self, f"_on_{_snake_action(action)}", None)
            if handler is not None:
                self.peer.on_call(action, self._checked(action, handler))
        self.peer.start()
        self._online.set()
        self._apply_max_offline_duration()
        if self.socket.tls and self.socket.tls.peer_certificate:
            self.own_certificate = None
        self._spawn(self._watch_connection(), name="cp-connection-watch")

    async def _watch_connection(self) -> None:
        peer = self.peer
        if peer is None:
            return
        await peer.closed.wait()
        if self._closing or self._controlled_disconnect:
            return
        self._online.clear()
        self._offline_since = time.monotonic()
        self.connection_losses += 1
        self.events.append(f"connection lost: {peer.close_reason}")
        if self.cfg.auto_reconnect and not self._closing:
            # A stale loop that is still parked inside its own reconnect must not
            # stop this connection loss from being handled.
            if self._reconnect_task is not None and not self._reconnect_task.done():
                self._reconnect_task.cancel()
            self._reconnect_task = self._spawn(self._reconnect_loop(), name="cp-reconnect")

    async def _reconnect_loop(self) -> None:
        wait_min = float(self.device_model.get_int("OCPPCommCtrlr", "RetryBackOffWaitMinimum", 1) or 1)
        wait_min = max(0.05, wait_min)
        repeat_times = self.device_model.get_int("OCPPCommCtrlr", "RetryBackOffRepeatTimes", 3)
        attempts = 0
        max_attempts = self.device_model.get_int("OCPPCommCtrlr", "NetworkProfileConnectionAttempts", 0)
        while not self._closing and not self.online:
            attempts += 1
            # The first attempt waits too: a station that hammers a dead CSMS is
            # exactly what RetryBackOffWaitMinimum exists to prevent.
            if self.faults.on("no_retry_backoff"):
                await asyncio.sleep(0.01)
            else:
                exponent = min(max(attempts - 1, 0), max(repeat_times, 0))
                await asyncio.sleep(wait_min * (2 ** exponent))
            if max_attempts and attempts > max_attempts * 50:
                return
            try:
                await self.connect(self.url)
                self.events.append(f"reconnected after {attempts} attempt(s)")
                await self._after_reconnect()
                return
            except Exception as exc:  # noqa: BLE001 - retrying is the point
                self.events.append(f"reconnect attempt {attempts} failed: {exc!r}")

    async def _after_reconnect(self) -> None:
        """A real charge point boots again after a reconnect; then it flushes its queue.

        The queued status reports are dropped only once the boot has been accepted,
        because the boot's own status report is what supersedes them. A boot whose
        answer is slow or lost leaves the queue alone, so the status change the
        station saw while offline still reaches the CSMS; and the boot is retried at
        once rather than after the boot interval, since the CSMS is plainly there.
        """
        if self.faults.on("no_reboot_after_reconnect"):
            return
        self._reconnecting = True
        try:
            for _attempt in range(3):
                await asyncio.wait_for(
                    self.boot(reason="PowerUp" if not self.registration_status else "RemoteReset"), timeout=8.0
                )
                if self.registration_status == "Accepted":
                    break
                await asyncio.sleep(0.2)
        except (asyncio.TimeoutError, Exception) as exc:  # noqa: BLE001
            self.events.append(f"boot after reconnect did not complete: {exc!r}")
        finally:
            self._reconnecting = False
        if self.registration_status == "Accepted":
            self._drop_queued(lambda item: item.action in ("StatusNotification", "NotifyEvent"))
        await self.flush_outbox()

    def _drop_queued(self, predicate) -> int:
        kept = [item for item in list(self.outbox._items) if not predicate(item)]
        dropped = len(self.outbox._items) - len(kept)
        self.outbox._items.clear()
        self.outbox._items.extend(kept)
        return dropped

    @property
    def refusals(self) -> list[dict]:
        """Every CALLERROR this station received for a request it sent."""
        peer = getattr(self, "peer", None)
        return list(getattr(peer, "refusals", []) or [])

    def clear_refusals(self) -> None:
        """Forget them, at the same boundary that clears the rest of the station's state."""
        peer = getattr(self, "peer", None)
        if peer is not None:
            peer.refusals.clear()

    async def close(self) -> None:
        self._closing = True
        for task in list(self._tasks):
            task.cancel()
        self._tasks.clear()
        if self.peer:
            await self.peer.close()
        self._online.clear()

    async def disconnect(self, reason: str = "test") -> None:
        """Drop the connection the way a network outage would."""
        if self.peer:
            await self.peer.close()

    async def _reconnect(self, url: str | None = None, boot_reason: str = "RemoteReset") -> None:
        """Close the socket and open a fresh one, as a reboot does."""
        self._controlled_disconnect = True
        try:
            if self.peer is not None:
                await self.peer.close()
            self._online.clear()
            await asyncio.sleep(0.05)
            await self.connect(url or self.url)
            await self.boot(reason=boot_reason)
        finally:
            self._controlled_disconnect = False

    # ---------------------------------------------------------------- sending
    async def _call(self, action: str, payload: dict, *, queue_when_offline: bool = True) -> dict:
        if not self.online or self.peer is None:
            if any(
                self.faults.on(name)
                for name in (
                    "offline_events_not_queued",
                    "offline_transaction_not_queued",
                    "offline_stop_not_queued",
                    "offline_group_stop_not_queued",
                )
            ) and payload.get("eventType") in ("Started", "Ended", "Updated"):
                queue_when_offline = False
            if queue_when_offline:
                self.outbox.put(
                    action,
                    payload,
                    offline=True,
                    transaction_id=(payload.get("transactionInfo") or {}).get("transactionId"),
                )
            return {}
        if self.registration_status != "Accepted" and action != "BootNotification":
            self.messages_before_registration.append(action)
        payload = self.faults.mutate(action, payload)
        try:
            return await self.peer.call(action, payload)
        except rpc.CallErrorResponse as exc:
            self.errors.append(f"{action}: {exc.code} {exc.description}")
            raise
        except rpc.RpcTimeout as exc:
            self.errors.append(f"{action}: timeout ({exc})")
            raise
        except rpc.RpcError as exc:
            self.errors.append(f"{action}: {exc}")
            raise

    async def _send(self, action: str, payload: dict) -> dict:
        """Send and absorb framework errors: used for messages whose loss is not fatal.

        An action the document defines without a Request or a Response is a SEND: it goes
        out as message type 6 and is never answered (Part 4 section 4.1.6). Everything else
        is a CALL that waits for its answer.

        A send that fails because the connection died is queued instead of dropped:
        the station believed it was online when it started, so this is the one case
        where the message would otherwise vanish. It goes out with the next flush.
        """
        if action in self.schemas.one_way_actions():
            # Nothing waits on a SEND, so one that cannot go out now is not queued: a sample
            # that arrives after the fact would be a worse record than one not sent.
            if not self.online or self.peer is None:
                return {}
            await self.peer.send(action, self.faults.mutate(action, payload))
            return {}
        try:
            return await self._call(action, payload)
        except rpc.RpcError:
            if not self.online:
                self.outbox.put(
                    action,
                    payload,
                    offline=True,
                    transaction_id=(payload.get("transactionInfo") or {}).get("transactionId"),
                )
            return {}

    async def _call_with_retry(self, action: str, payload: dict, *, transaction: bool = False) -> dict:
        """Send, retrying the same payload per the configured attempt policy."""
        # The document's model has one MessageAttempts variable with a TransactionEvent
        # instance beside the plain one, not a second variable named for the message.
        instance = "TransactionEvent" if transaction else None
        attempts = self.device_model.get_int("OCPPCommCtrlr", "MessageAttempts", 1, instance=instance)
        interval = self.device_model.get_int("OCPPCommCtrlr", "MessageAttemptInterval", 1, instance=instance)
        message_timeout = self.device_model.get_int("OCPPCommCtrlr", "MessageTimeout", 30)
        if self.faults.on("no_transaction_retry") and transaction:
            attempts = 1
        if self.faults.on("no_transaction_retry_on_call_error") and transaction:
            attempts = 1
        attempts = max(1, attempts)
        interval = max(0.0, interval)
        last_error: Exception | None = None
        for attempt in range(1, attempts + 1):
            if attempt > 1:
                # The document's interval: interval * preceding transmissions.
                wait = interval * (attempt - 1) + (message_timeout if self.faults.on("retry_includes_message_timeout") else 0)
                await asyncio.sleep(wait)
            try:
                response = await self._call(action, payload)
                if self.faults.on("retry_ignores_success") or self.faults.on("call_error_retry_ignores_success"):
                    # Sends the message once more although it was already answered.
                    await self._call(action, payload)
                return response
            except (rpc.RpcTimeout, rpc.CallErrorResponse, rpc.RpcError) as exc:
                last_error = exc
                self.events.append(f"{action}: attempt {attempt}/{attempts} failed ({exc})")
        if last_error is not None:
            self.errors.append(f"{action}: gave up after {attempts} attempts ({last_error})")
        return {}

    async def flush_outbox(self) -> None:
        """Send everything that was queued while the connection was down."""
        while self.online and len(self.outbox) > 0:
            item = self.outbox.peek()
            if item is None:
                return
            if item.action == "TransactionEvent":
                # TransactionEventRequest.offline says the message was *queued* while the
                # station was offline, so it is set where the message comes off the queue,
                # not where it was built. The two are not the same moment: the socket can
                # be dead while the station has not noticed yet, and an event built in
                # that window is queued with the flag missing.
                if not self.faults.on("tx_no_offline_flag"):
                    item.payload["offline"] = True
            try:
                response = await self._call(item.action, item.payload, queue_when_offline=False)
                if item.action == "TransactionEvent":
                    tid = (item.payload.get("transactionInfo") or {}).get("transactionId")
                    transaction = next((t for t in self.transactions.values() if t.transaction_id == tid), None)
                    self._apply_tx_response(item.payload, response or {}, transaction)
            except rpc.RpcError as exc:
                item.attempts += 1
                self.events.append(f"outbox: {item.action} still failing ({exc})")
                await asyncio.sleep(0.05)
                if item.attempts >= 3:
                    self.outbox.pop()
                continue
            self.outbox.pop()

    # ------------------------------------------------------------------- boot
    async def boot(self, reason: str = "PowerUp") -> dict:
        if self.faults.on("der_controls_lost_on_reboot"):
            self.der_controls.clear()
        if self.faults.on("tariffs_lost_on_reboot"):
            self.tariffs.clear()
        if self.faults.on("display_messages_lost_on_reboot"):
            self.display_messages.clear()
        if self.faults.on("cache_lost_on_reboot"):
            self.auth.cache.clear()
        if self.faults.on("profiles_lost_on_reboot"):
            self.charging_profiles.clear()
        if self.faults.on("priority_profile_lost_on_reboot"):
            # The station keeps the others but forgets the priority profile.
            self.charging_profiles = {
                profile_id: profile
                for profile_id, profile in self.charging_profiles.items()
                if profile.get("chargingProfilePurpose") != "PriorityCharging"
            }
        if self.faults.on("charging_profile_max_lost_on_reboot"):
            # The station keeps the others but forgets the station-wide maximum.
            self.charging_profiles = {
                profile_id: profile
                for profile_id, profile in self.charging_profiles.items()
                if profile.get("chargingProfilePurpose") != "ChargingStationMaxProfile"
            }
        if any(
            self.faults.on(name)
            for name in ("evse_unavailable_lost_on_reboot", "connector_unavailable_lost_on_reboot",
                         "station_unavailable_lost_on_reboot")
        ):
            for key in list(self.connector_status):
                self.connector_status[key] = "Available"
        """Send a BootNotificationRequest and follow the status the CSMS returns."""
        if self.cfg.boot_connector_status is not None and not self.connector_status:
            # A station told which status to boot with reports it on its first boot, so a lab
            # station can start from Available and run the cases an Unavailable boot closes
            # off. Only the first boot: a reconnect is not a fresh start, and a case that
            # checks a connector keeps the status it had across one would be broken by it.
            for key in self.cfg.connectors:
                self.connector_status[key] = self.cfg.boot_connector_status
        if self.faults.on("status_before_boot"):
            await self.status_notification(self.cfg.evse_id, self.cfg.connector_id, "Available")
        payload = {
            "reason": reason,
            "chargingStation": {
                "model": self.cfg.model,
                "vendorName": self.cfg.vendor_name,
                "serialNumber": self.cfg.serial_number,
                "firmwareVersion": self.cfg.firmware_version,
            },
        }
        if self.faults.on("boot_missing_reason"):
            payload.pop("reason")
        self.registration_status = None
        try:
            response = await self._call("BootNotification", payload, queue_when_offline=False)
        except rpc.RpcError:
            response = {}
        self.registration_status = response.get("status")
        interval = response.get("interval")
        if isinstance(interval, int) and interval > 0:
            self._boot_interval = float(interval)
        if self.registration_status == "Accepted":
            skip_report = self._reconnecting and (
                self.faults.on("offline_status_not_reported")
                or self.faults.on("offline_status_lost_short_outage")
            )
            if not skip_report:
                await self.report_all_connectors()
            await self.security_event(
                "ResetOrReboot" if reason == "RemoteReset" else "StartupOfTheDevice",
                "reboot" if reason == "RemoteReset" else "PowerUp",
            )
            for _target, kind, detail in self.tls_failures:
                await self.security_event(kind, detail)
            self.tls_failures.clear()
            if self.cfg.auto_heartbeat:
                self._start_heartbeat()
            self._start_display_loop()
            # Clock-aligned meter values are their own schedule, independent of heartbeats.
            self._start_aligned_loop()
            if self.device_model.get_bool("AuthCacheCtrlr", "Enabled"):
                pass
        elif self.registration_status in ("Rejected", "Pending"):
            if self.faults.on("rejected_keeps_talking"):
                await self.status_notification(self.cfg.evse_id, self.cfg.connector_id, "Available")
                self.registration_status = None
                await self.boot()
            else:
                self._schedule_boot_retry(self._boot_interval)
        return response

    def _schedule_boot_retry(self, interval: float) -> None:
        if self._boot_retry_task is not None and not self._boot_retry_task.done():
            self._boot_retry_task.cancel()
        self._boot_retry_task = self._spawn(self._boot_retry(interval), name="cp-boot-retry")

    async def _boot_retry(self, interval: float) -> None:
        await asyncio.sleep(interval)
        if self._closing:
            return
        self.registration_status = None
        await self.boot()

    async def report_all_connectors(self) -> None:
        for evse_id, connector_id in self.cfg.connectors:
            status = self.connector_status.get((evse_id, connector_id), "Available")
            if self.faults.on("reset_forgets_unavailable"):
                status = "Available"
            await self.status_notification(evse_id, connector_id, status, notify=True, force_notify=True)

    # --------------------------------------------------------------- security
    async def security_event(self, event_type: str, tech_info: str = "") -> dict:
        payload = {"type": event_type, "timestamp": utc_now()}
        if self.faults.on("suppress_security_events"):
            self.security_events.append(payload)
            return {}
        if tech_info:
            payload["techInfo"] = tech_info[:255]
        self.security_events.append(payload)
        return await self._send("SecurityEventNotification", payload)

    # ------------------------------------------------------------ status/event
    async def set_station_state(self, state: str) -> None:
        """The station changes state, and the display follows it (O01.FR.02)."""
        self.station_state = state
        key = self._key()
        await self.status_notification(key[0], key[1], state)

    def visible_display_messages(self) -> list[dict]:
        """The messages a display would show in the state the station is in now."""
        if self.faults.on("faulted_message_always_visible"):
            return list(self.display_messages.values())
        return [
            message
            for message in self.display_messages.values()
            if (message.get("state") or "Charging") in ("Charging", self.station_state)
        ]

    async def status_notification(
        self, evse_id: int, connector_id: int, status: str, *, notify: bool = True, force_notify: bool = False
    ) -> dict:
        payload = {
            "timestamp": utc_now(),
            "connectorStatus": status,
            "evseId": evse_id,
            "connectorId": connector_id,
        }
        if self.faults.on("status_bad_connector_status"):
            payload["connectorStatus"] = "Charging"
        previous_connector = self.connector_status.get((evse_id, connector_id))
        previous_evse = self._variable_value(Component("EVSE", evse_id), "AvailabilityState")
        self.connector_status[(evse_id, connector_id)] = status
        # The device model is the store GetVariables answers from, and a connector's
        # AvailabilityState is what the station holds for it. Writing it here keeps the two
        # from saying different things: before this, a connector the station had taken out of
        # service still read Available through GetVariables.
        self.device_model.set_component_value(
            Component("Connector", evse_id, connector_id), "AvailabilityState", status
        )
        state = self.evs.get((evse_id, connector_id))
        if state is not None:
            state.availability = status
        response = await self._send("StatusNotification", payload)
        if previous_connector != status or force_notify:
            await self.check_monitors(
                Component("Connector", evse_id, connector_id), "AvailabilityState", status, previous_connector
            )
            await self.check_monitors(
                Component("EVSE", evse_id), "AvailabilityState", self._variable_value(Component("EVSE", evse_id), "AvailabilityState"), previous_evse
            )
        if notify and status in ("Occupied", "Available", "Unavailable", "Reserved", "Faulted"):
            await self.notify_event(evse_id, connector_id, "Connector", "AvailabilityState", status)
            evse_status = self._variable_value(Component("EVSE", evse_id), "AvailabilityState")
            if (
                (previous_evse != evse_status or force_notify)
                and evse_status is not None
                and not self.faults.on("offline_event_lost")
            ):
                await self.notify_event(evse_id, None, "EVSE", "AvailabilityState", evse_status)
        return response

    def _monitoring_suppresses(self, component: str, evse_id, connector_id, variable: str) -> bool:
        """Whether the monitoring level hides this event (N05.FR.01: severity <= level is reported)."""
        level = self.monitors.level
        if not level:
            return False
        if self.faults.on("monitoring_level_ignored"):
            return False
        monitors = self.monitors.for_variable(Component(component, evse_id, connector_id), variable)
        if not monitors:
            return False
        return not any(monitor.severity <= level for monitor in monitors)

    async def connector_lock_failure(self, evse_id: int | None = None, connector_id: int | None = None) -> None:
        """The connector plug retention lock fails: the station says so and refuses to charge (G05)."""
        key = self._key(evse_id, connector_id)
        self.lock_problem.add(key)
        if self.faults.on("lock_problem_not_reported"):
            return
        await self.notify_event(
            key[0],
            key[1],
            "ConnectorPlugRetentionLock",
            "Problem",
            "true",
            trigger="Delta",
        )

    async def notify_event(
        self,
        evse_id: int | None,
        connector_id: int | None,
        component: str,
        variable: str,
        value: str,
        *,
        trigger: str = "Delta",
        monitoring_id: int | None = None,
        severity: int | None = None,
    ) -> dict:
        # The 2.0.1 EventDataType has no severity and its cause is an event id, not a
        # word; a severity here was the 2.1 shape leaking into a 2.0.1 message.
        event: dict = {
            "eventId": self._next_event_id(),
            "timestamp": utc_now(),
            "trigger": trigger,
            "actualValue": value,
            "component": {"name": component},
            "variable": {"name": variable},
        }
        if evse_id is not None:
            comp_evse: dict = {"id": evse_id}
            if connector_id is not None:
                comp_evse["connectorId"] = connector_id
            event["component"]["evse"] = comp_evse
        if connector_id is not None:
            event["variable"]["instance"] = f"{evse_id}:{connector_id}"
        if monitoring_id is not None:
            event["variableMonitoringId"] = monitoring_id
            monitor = self.monitors.monitors.get(monitoring_id)
            config = monitor.config if monitor is not None else "Custom"
            event["eventNotificationType"] = {
                "HardWired": "HardWiredMonitor",
                "Preconfigured": "PreconfiguredMonitor",
            }.get(config, "CustomMonitor")
        elif not self.faults.on("event_notification_type_missing"):
            # The station's own notifications, not a monitor's.
            event["eventNotificationType"] = "HardWiredNotification"
        monitors = self.monitors.for_variable(Component(component, evse_id, connector_id), variable)
        event_severity = severity if severity is not None else (
            min(monitor.severity for monitor in monitors) if monitors else 1
        )
        if (
            component == "SecurityCtrlr"
            and variable == "BasicAuthPassword"
            and not self.faults.on("write_only_value_reported")
        ):
            # Write-only: the value never leaves the station (N07.FR.10).
            event["actualValue"] = ""
        if self._monitoring_suppresses(component, evse_id, connector_id, variable):
            return {}
        if not self.online:
            queueing_severity = self.device_model.get_int("MonitoringCtrlr", "OfflineQueuingSeverity", 1)
            if int(event_severity or 1) > queueing_severity and not self.faults.on(
                "offline_event_queued_above_severity"
            ):
                # While offline the station keeps only the events the CSMS asked for.
                return {}
            if self.faults.on("offline_event_lost"):
                return {}
        payload = {"generatedAt": utc_now(), "seqNo": 0, "tbc": False, "eventData": [event]}
        if self.faults.on("notify_event_missing"):
            return {}
        return await self._send("NotifyEvent", payload)

    def _next_event_id(self) -> int:
        self._event_id = getattr(self, "_event_id", 0) + 1
        return self._event_id

    # -------------------------------------------------------------- heartbeat
    async def heartbeat(self) -> dict:
        return await self._send("Heartbeat", {})

    def _start_display_loop(self) -> None:
        if any(not t.done() and t.get_name() == "cp-display" for t in self._tasks):
            return
        self._spawn(self._display_loop(), name="cp-display")

    async def _display_loop(self) -> None:
        """A display updates as its messages' start and end times pass."""
        while True:
            await asyncio.sleep(0.2)
            try:
                self.refresh_display()
            except Exception as exc:  # noqa: BLE001
                self.events.append(f"display refresh failed: {exc!r}")

    def _start_heartbeat(self) -> None:
        if any(not t.done() and t.get_name() == "cp-heartbeat" for t in self._tasks):
            return
        self._spawn(self._heartbeat_loop(), name="cp-heartbeat")

    async def _heartbeat_loop(self) -> None:
        last = time.monotonic()
        while True:
            await asyncio.sleep(0.02)
            interval = 0.1 if self.faults.on("heartbeat_too_fast") else self._boot_interval
            if self.registration_status != "Accepted":
                last = time.monotonic()
                continue
            if time.monotonic() - last >= interval:
                last = time.monotonic()
                await self.heartbeat()

    # ------------------------------------------------------------ transaction
    def _key(self, evse_id: int | None = None, connector_id: int | None = None) -> tuple[int, int]:
        key = (evse_id or self.cfg.evse_id, connector_id or self.cfg.connector_id)
        if key not in self.cfg.connectors:
            # A rig asked for a connector this station does not have: say so, rather than let a
            # KeyError reach the action API as a bare "(2, 1)".
            raise LookupError(
                f"this station has no evse {key[0]} connector {key[1]}: "
                f"its connectors are {', '.join(f'{e}:{c}' for e, c in self.cfg.connectors)}"
            )
        return key

    @property
    def transaction(self) -> Transaction | None:
        """The transaction on the default connector (the one most cases use)."""
        return self.transactions.get(self._key())

    @transaction.setter
    def transaction(self, value: Transaction | None) -> None:
        key = self._key()
        if value is None:
            self.transactions.pop(key, None)
        else:
            self.transactions[key] = value

    @property
    def auth_status(self) -> str | None:
        return self.auth_state.get(self._key(), (None, None))[0]

    @auth_status.setter
    def auth_status(self, value: str | None) -> None:
        key = self._key()
        token = self.auth_state.get(key, (None, None))[1]
        self.auth_state[key] = (value, token)

    @property
    def auth_token(self) -> str | None:
        return self.auth_state.get(self._key(), (None, None))[1]

    @auth_token.setter
    def auth_token(self, value: str | None) -> None:
        key = self._key()
        status = self.auth_state.get(key, (None, None))[0]
        self.auth_state[key] = (status, value)

    def _auth_for(self, key: tuple[int, int]) -> tuple[str | None, str | None]:
        return self.auth_state.get(key, (None, None))

    def _tx_start_trigger(self, key: tuple[int, int]) -> str | None:
        """Which start point is satisfied now, and the triggerReason that goes with it."""
        ev = self.evs[key]
        authorised = self._auth_for(key)[0] == "Accepted"
        order = (
            ("ParkingBayOccupancy", ev.parked, "EVDetected"),
            ("EVConnected", ev.connected, "CablePluggedIn"),
            ("Authorized", authorised, "Authorized"),
            ("DataSigned", ev.data_signed, "SignedDataReceived"),
            # OCPP 2.1 Part 2, use case C20 ("TxStartPoint = PowerPathClosed and
            # charging does not start"): the station sends a Started event with
            # "triggerReason = CablePluggedIn". TriggerReasonEnumType has no
            # PowerPathClosed in either document, so that is the value the start
            # point can express.
            ("PowerPathClosed", ev.power_path_closed, "CablePluggedIn"),
            ("EnergyTransfer", ev.energy_transfer, "ChargingStateChanged"),
        )
        if self.faults.on("cable_first_no_start") or self.faults.on("auth_first_no_start"):
            return None
        ignored = {
            "ParkingBayOccupancy": "start_on_parking_bay_ignored",
            "EVConnected": "start_on_ev_connected_ignored",
            "Authorized": "start_on_local_authorize_ignored",
            "DataSigned": "start_on_signed_data_ignored",
            "PowerPathClosed": "start_on_power_path_closed_ignored",
            "EnergyTransfer": "start_on_energy_transfer_ignored",
        }
        for name, satisfied, trigger in order:
            if self.faults.on(ignored[name]):
                continue
            if name in self.tx_start_points and satisfied:
                return trigger
        return None

    def _charging_state_now(self, key: tuple[int, int] | None = None) -> str:
        ev = self.evs[key or self._key()]
        if ev.suspended_ev:
            return "SuspendedEV"
        if ev.suspended_evse:
            return "SuspendedEVSE"
        if ev.energy_transfer:
            return "Charging"
        if ev.connected:
            return "EVConnected"
        return "Idle"

    async def _maybe_start(self, key: tuple[int, int], *, remote_start_id: int | None = None) -> None:
        if self.transactions.get(key) is not None:
            return
        if key in self.ev_timeout_ended and remote_start_id is None:
            # Part 6 gives the two cases different reusable states and the difference is the
            # authorization the station holds: TC_E_05_CS is "State is Authorized (local)" and
            # expects a later session to start, TC_E_39_CS is "State is Authorized" with no
            # local qualifier and admits only a CablePluggedIn triggerReason. A local-list
            # token is standing, so it starts a session; one cached from the CSMS is not, so
            # after an EV connection timeout ended the session the next cable plug does not
            # resurrect it.
            _, token = self._auth_for(key)
            _, source = self.auth.lookup(token or "")
            if source != "local_list":
                return
        if not self.device_model.get_bool("TxCtrlr", "TxBeforeAcceptedEnabled") and self.registration_status != "Accepted":
            return
        trigger = self._tx_start_trigger(key)
        if trigger is None:
            if remote_start_id is None:
                return
            trigger = "RemoteStart"
        if key in self.lock_problem and not self.faults.on("lock_failure_charges_anyway"):
            # A connector whose retention lock has failed does not start a charge (G05.FR.01).
            return
        if self.faults.on("no_event_before_cable") and not self.evs[key].connected:
            return
        status, token = self._auth_for(key)
        if not self._reservation_allows(key, token):
            return
        if self.cfg.v2x_session and not self.faults.on("v2x_charging_needs_missing"):
            # Q01: a V2X session tells the CSMS what the EV asks for before it starts.
            await self.notify_ev_charging_needs(evse_id=key[0], ac=False)
        transaction = Transaction(
            transaction_id=f"TX-{uuid.uuid4().hex[:12].upper()}",
            evse_id=key[0],
            connector_id=key[1],
            id_token=token,
            remote_start_id=remote_start_id,
            started_offline=not self.online,
        )
        if token and token.startswith("QR-"):
            # A QR code the driver scanned may carry the limits of the session (C10).
            limit = self.qr_limits.get(token)
            if self.faults.on("qr_limit_invented"):
                # The defect this case names: a limit nobody asked for.
                limit = limit or {"maxCost": 25.0}
            if limit and not self.faults.on("qr_limit_missing"):
                transaction.transaction_limit = limit
        if token and token.startswith("PAY-") and not self.faults.on("payment_limit_missing"):
            # The terminal's authorization caps what this transaction may cost (C05).
            authorized = (self.payments.get(token) or {}).get("amount")
            # TransactionLimitType is maxCost/maxEnergy/maxTime/maxSoC in 2.1; the currency
            # belongs to the tariff, and a currency field here is rejected by the schema.
            transaction.transaction_limit = {
                "maxCost": authorized if authorized is not None else self.cfg.payment_max_cost,
            }
        self.transactions[key] = transaction
        if remote_start_id is not None:
            trigger = "RemoteStart" if "Authorized" in self.tx_start_points else trigger
        charging_state = self._charging_state_now(key)
        if self.faults.on("tx_started_with_wrong_charging_state"):
            charging_state = "Idle"
        if self.cfg.tx_start_evse_unknown and trigger == "Authorized":
            # The authorization names a driver, not an EVSE: the station starts the transaction
            # without one, and the Transaction.Begin values wait for the event that names it.
            transaction.evse_announced = False
        await self._tx_event(
            transaction,
            "Started",
            trigger,
            charging_state=charging_state,
            id_token=token if status == "Accepted" else None,
            remote_start_id=remote_start_id,
            meter_values=None if not transaction.evse_announced else self._begin_values(transaction),
        )
        if not transaction.evse_announced:
            await self._announce_evse(key)
        self._start_meter_loop(key)
        self._start_cost_loop(key)
        self._start_limit_loop(key)

    def _begin_values(self, transaction: Transaction) -> list[dict] | None:
        """The Transaction.Begin meter values, when this station is configured to send them."""
        if not self.device_model.get_list("SampledDataCtrlr", "TxStartedMeasurands"):
            return None
        if self.faults.on("cable_started_without_begin_values") or self.faults.on("started_without_begin_values"):
            return None
        return self._meter_values(transaction, "Transaction.Begin")

    async def _announce_evse(self, key: tuple[int, int]) -> None:
        """Name the EVSE a transaction started without one runs on, with its Begin values.

        TriggerReasonEnumType has no value for "the transaction now has an EVSE", so the event
        says CablePluggedIn: the cable in the connector this transaction runs on is what ties the
        session to an EVSE. Both editions of TC_J_08_CS validate this event for the
        Transaction.Begin values, which is why they are not on the Started event.
        """
        transaction = self.transactions.get(key)
        if transaction is None:
            return
        transaction.evse_announced = True
        await self._tx_update(
            key,
            "CablePluggedIn",
            self._charging_state_now(key),
            meter_values=self._begin_values(transaction),
        )

    async def _tx_event(
        self,
        transaction: Transaction,
        event_type: str,
        trigger_reason: str,
        *,
        charging_state: str | None = None,
        stopped_reason: str | None = None,
        id_token: str | None = None,
        remote_start_id: int | None = None,
        meter_values: list[dict] | None = None,
        cost_details: dict | None = None,
    ) -> dict:
        if self.faults.on("transaction_events_not_reported"):
            # The station charges and never says so: every TransactionEvent it would have sent
            # is dropped, so the CSMS has no record of the transaction at all. This is the
            # negative control for anything that derives a transaction from the frames - a
            # read built that way must answer "nothing running" here, and a case asserting a
            # running transaction has to fail rather than pass on an empty mapping.
            return {}
        transaction.seq_no += 1
        if charging_state:
            transaction.charging_state = charging_state
        if stopped_reason:
            transaction.stopped_reason = stopped_reason
        transaction_info: dict = {"transactionId": transaction.transaction_id}
        if transaction.charging_state:
            transaction_info["chargingState"] = transaction.charging_state
        if stopped_reason:
            transaction_info["stoppedReason"] = stopped_reason
        if remote_start_id is not None:
            transaction_info["remoteStartId"] = remote_start_id
        evse_sleep: bool | None = None
        if self.faults.on("evse_sleep_claimed_when_unsupported"):
            evse_sleep = True
        elif self.cfg.evse_sleep_supported:
            evse_sleep = self.evse_sleep
        if self.operation_mode != "ChargingOnly" and not self.faults.on("operation_mode_missing_from_tx"):
            transaction_info["operationMode"] = self.operation_mode
        if not self.faults.on("tariff_id_missing_from_tx"):
            tariff_id = self.tariff_id_for(transaction.evse_id)
            if tariff_id:
                transaction_info["tariffId"] = tariff_id
        if getattr(transaction, "omit_limit_once", False):
            transaction.omit_limit_once = False
        elif getattr(transaction, "transaction_limit", None) and not self.faults.on(
            "transaction_limit_missing_from_tx"
        ):
            transaction_info["transactionLimit"] = transaction.transaction_limit
        payload: dict = {
            "eventType": event_type,
            "timestamp": utc_now(),
            "triggerReason": trigger_reason,
            "seqNo": transaction.seq_no,
            "transactionInfo": transaction_info,
            "evse": {"id": transaction.evse_id, "connectorId": transaction.connector_id},
        }
        if not transaction.evse_announced:
            # The station started this transaction without being told which EVSE it runs on, so
            # the Started event names none: evse is optional in TransactionEventRequest, and a
            # station that named one would be claiming an EVSE it had not been told (TC_J_08_CS).
            del payload["evse"]
        if evse_sleep is not None:
            # 2.1 puts evseSleep on the event, not inside transactionInfo: a field in the
            # wrong place is rejected by the schema and ignored by a real CSMS.
            payload["evseSleep"] = evse_sleep
        if id_token:
            if id_token.startswith("PAY-") or id_token.startswith("QR-"):
                # A payment terminal's authorization names the card, not the driver (C05).
                card = self.payments.get(id_token) or {}
                payload["idToken"] = {
                    "idToken": id_token,
                    "type": "DirectPayment",
                    "additionalInfo": [
                        {
                            "additionalIdToken": card.get("card_last4", "0000"),
                            "type": "CardLast4Digits",
                        }
                    ],
                }
            else:
                payload["idToken"] = {
                    "idToken": id_token,
                    "type": (
                        # Used by the Authorized reusable state's proof: the station names the
                        # wrong type for a token it accepts.
                        "Central"
                        if self.faults.on("wrong_id_token_type")
                        else self.token_types.get(id_token, self.cfg.id_token_type)
                    ),
                }
        if meter_values:
            payload["meterValue"] = meter_values
        if event_type == "Started":
            transaction.started_monotonic = time.monotonic()
            state = self.cost_state.get((transaction.evse_id, transaction.connector_id))
            if state is not None:
                state["started"] = payload["timestamp"]
        if cost_details is None and event_type == "Ended" and not self.faults.on("final_cost_details_missing"):
            # The last event of a session carries the final cost and what was used (I12).
            cost_details = self._cost_details(transaction, final=True)
        if cost_details is not None:
            payload["costDetails"] = cost_details
        if self.cfg.v2x_session and not self.faults.on("v2x_measurands_missing"):
            # What an Updated event carries is the station's own SampledDataCtrlr setting when it
            # has one; the V2X list is the fallback for a station that was not configured (Q10).
            updated = tuple(self.device_model.get_list("SampledDataCtrlr", "TxUpdatedMeasurands"))
            configured = {
                "Started": self.cfg.v2x_measurands_started,
                "Updated": self.cfg.v2x_measurands_updated,
                "Ended": self.cfg.v2x_measurands_ended,
            }.get(event_type, ())
            if event_type == "Updated" and updated:
                # What the station was told to report comes first, and the V2X measurands follow:
                # an Updated event in a V2X session carries both (Q01.FR.33, Q10.FR.03).
                configured = tuple(updated) + tuple(m for m in configured if m not in updated)
            # ReadingContextEnum has Transaction.Begin and Transaction.End, not
            # Transaction.Started: a context the schema does not define makes the whole
            # TransactionEvent non-conformant, whatever the reading says.
            reading_context = {
                "Started": "Transaction.Begin",
                "Ended": "Transaction.End",
                "Updated": "Sample.Periodic",
            }.get(event_type, "Other")
            sampled = [
                {"value": 0.0, "measurand": measurand, "context": reading_context}
                for measurand in configured
            ]
            if "Energy.Active.Import.Register" not in configured:
                sampled.append(
                    {
                        "value": float(transaction.energy_wh),
                        "measurand": "Energy.Active.Import.Register",
                        "unitOfMeasure": {"unit": "Wh"},
                    }
                )
            payload.setdefault("meterValue", []).append({"timestamp": utc_now(), "sampledValue": sampled})
        # offline says this message was queued because the station was offline when it was
        # built, not that the transaction began offline: a transaction started during an outage
        # sends its later events online once the connection is back (TC_C_17_CS step 5 asks for
        # the suspending event to be online).
        if not self.online:
            payload["offline"] = True
        if self.faults.on("tx_wrong_trigger") and trigger_reason == "Authorized":
            payload["triggerReason"] = "CablePluggedIn"
        if self.faults.on("tx_seqno_jump") and transaction.seq_no >= 2:
            payload["seqNo"] = transaction.seq_no + 1
        if self.faults.on("tx_missing_stopped_reason") and event_type == "Ended":
            transaction_info.pop("stoppedReason", None)
        if self.faults.on("tx_no_offline_flag"):
            payload.pop("offline", None)
        response = await self._call_with_retry("TransactionEvent", payload, transaction=True)
        self._apply_tx_response(payload, response, transaction)
        return response

    def _apply_tx_response(self, payload: dict, response: dict | None, transaction) -> None:
        """What the station does with a TransactionEventResponse (C11.FR.01, C11.FR.02)."""
        info = (response or {}).get("idTokenInfo") or {}
        body = response or {}
        limit = body.get("transactionLimit")
        if (
            limit
            and not self.faults.on("transaction_limit_not_applied")
            and not self.faults.on("prepaid_max_cost_ignored")
        ):
            # E: the CSMS set a limit on this transaction; the station reports it back.
            transaction.transaction_limit = limit
            transaction.csms_limit = dict(limit)
            if payload.get("triggerReason") != "LimitSet":
                self._spawn(self._report_transaction_limit(transaction), name="cp-tx-limit")
        self._show_message(
            body.get("updatedPersonalMessage"), "TransactionEventResponse", "updated_personal_message_not_displayed"
        )
        self._show_message(info.get("personalMessage"), "TransactionEventResponse", "personal_message_not_displayed")
        # The last transaction event of a session shows the final cost; the ones before
        # it show the running cost. The two cases name the two situations.
        cost_fault = (
            "final_cost_not_displayed" if payload.get("eventType") == "Ended" else "transaction_cost_not_displayed"
        )
        self._show_cost(body.get("totalCost"), "TransactionEventResponse", cost_fault)
        if body.get("totalCost") is not None and transaction is not None:
            # The cost the CSMS reports counts against the limit the transaction holds (E16).
            self.csms_cost[(transaction.evse_id, transaction.connector_id)] = float(body["totalCost"])
            self._spawn(
                self._check_cost_limit((transaction.evse_id, transaction.connector_id)), name="cp-cost-limit"
            )
        status = info.get("status")
        token = (payload.get("idToken") or {}).get("idToken") or (transaction.id_token if transaction else None)
        if status and token and self.auth.cache.enabled and not self.faults.on("cache_not_updated_from_tx_response"):
            self.auth.cache.store(
                AuthEntry(
                    id_token=token,
                    type=self.cfg.id_token_type,
                    status=status,
                    expiry=info.get("cacheExpiryDateTime"),
                    group_id_token=(info.get("groupIdToken") or {}).get("idToken"),
                )
            )
        if self.faults.on("offline_invalid_not_deauthorized"):
            return
        if status and status != "Accepted" and token and payload.get("eventType") != "Ended" and transaction is not None:
            # The CSMS has just called a running transaction's token invalid.
            key = (transaction.evse_id, transaction.connector_id)
            if self.device_model.get_bool("TxCtrlr", "StopTxOnInvalidId"):
                self._spawn(self._deauthorize(key), name=f"deauthorize-{key}")
            elif self.cfg.suspend_on_invalid_id:
                self._spawn(self._suspend_after_invalid(key), name=f"suspend-{key}")

    async def _tx_update(
        self,
        key: tuple[int, int],
        trigger_reason: str,
        charging_state: str | None = None,
        *,
        meter_values: list[dict] | None = None,
        cost_details: dict | None = None,
    ) -> dict:
        transaction = self.transactions.get(key)
        if transaction is None:
            return {}
        return await self._tx_event(
            transaction,
            "Updated",
            trigger_reason,
            charging_state=charging_state,
            meter_values=meter_values,
            cost_details=cost_details,
        )

    async def _report_transaction_limit(self, transaction) -> None:
        await self._tx_event(transaction, "Updated", "LimitSet")

    def _drop_tariffs_in_use(self, evse_id: int) -> None:
        """A cleared tariff stops applying once the transaction that used it ends."""
        self.tariffs_in_use.pop(evse_id, None)

    async def reset_connector(self, evse_id: int, connector_id: int) -> dict:
        """Return one connector to a clean baseline, the way a test harness clears a station.

        A conformance run shares one station across every case, so a case that ends early - a
        check it failed, a station that ignored a stop, a fault it injected - leaves a
        transaction, a reservation or a meter reading behind, and the next case meets a busy
        connector and fails for a reason that is not its own. Other suites solve this with a
        reset on the station they own rather than by reconstructing it from the CSMS's view of
        the wire; this is the station side of that.

        The stop goes out as RemoteStop/Remote because that is what it is: a stop the CSMS
        asked for. A station that is told to stop and does not is a station finding, and the
        caller sees it in the checks that follow rather than here.

        What it clears is the lists at the top of this module, not a list written here: a
        reset that works from memory is only as complete as the last leak somebody found.
        """
        key = (evse_id, connector_id)
        if self.transactions.get(key) is not None:
            await self._tx_stop(key, "RemoteStop", "Remote")
        # A timer an earlier case armed would end this one's session for a reason it did not
        # cause, and it fires on its own schedule rather than at anything this case does.
        self._cancel_ev_connect_timeout(key)
        self.reservations = {
            reservation_id: reservation
            for reservation_id, reservation in self.reservations.items()
            if reservation.evse_id != evse_id
        }
        self.reserved_at.clear()
        # The authorization the last session left standing. A station is not required to
        # forget it - 2.0.1 regulates what may be authorised offline and what the cache holds,
        # not what a connector remembers when a session ends - and no CSMS message reaches it:
        # ClearCache addresses the authorization cache, SendLocalList the local list, and this
        # is neither. A run that shares one station across cases has to clear it the way it
        # clears a transaction, or the next case starts from a connector that has just
        # authorised someone and begins a session nobody asked for.
        for name in RESET_PER_CONNECTOR:
            held = getattr(self, name)
            if isinstance(held, set):
                held.discard(key)
            else:
                held.pop(key, None)
        # A scanned QR code's limits, a terminal's payment authorisation and a token's type
        # belong to the session that opened them, not to the token, so the next case starts
        # without them whatever token it reuses.
        for name in RESET_PER_SESSION:
            getattr(self, name).clear()
        # A failed lock or a sleeping EVSE left set would stop the next session starting at
        # all. The lock is per connector and the per-connector list above clears it; the EVSE
        # sleep is the station's own and is cleared here.
        for name in RESET_STATION_LATCHES:
            setattr(self, name, False)
        # The power a finished session was delivering is what a GetVariables for EVSE.Power
        # would answer in the next case; the cost it left is what the driver display shows.
        self.evse_power.pop(evse_id, None)
        self.driver_display.pop("total_cost", None)
        self.driver_display.pop("cost_source", None)
        await self.status_notification(evse_id, connector_id, "Available", force_notify=True)
        return {
            "evse_id": evse_id,
            "connector_id": connector_id,
            "connectorStatus": "Available",
            "transaction_ended": True,
        }

    async def _tx_stop(
        self,
        key: tuple[int, int],
        trigger_reason: str,
        stopped_reason: str,
        *,
        charging_state: str = "EVConnected",
        id_token: str | None = None,
    ) -> None:
        transaction = self.transactions.get(key)
        if transaction is None:
            return
        self._drop_tariffs_in_use(key[0])
        if not self.faults.on("driver_tariff_kept"):
            # A driver tariff is only good for the session it was taken for (I08, I09).
            self.driver_tariffs.pop(key[0], None)
        await self._tx_event(
            transaction,
            "Ended",
            trigger_reason,
            charging_state=charging_state,
            stopped_reason=stopped_reason,
            id_token=id_token,
            meter_values=self._ended_meter_values(transaction),
        )
        await self._settle_transaction(transaction)
        self.transaction_history.append(transaction)
        self.transactions.pop(key, None)
        self.cost_state.pop(key, None)
        self.tariff_refused.pop(key, None)
        self.tariff_central_cost.pop(key, None)
        self._stop_meter_loop(key)
        # A station that still has the cable plugged in reports Occupied; one
        # whose EV has gone reports Available.  The EVDisconnected state does the
        # final transition.
        status = "Occupied" if self.evs[key].connected else "Available"
        if self.connector_status.get(key) != status:
            await self.status_notification(key[0], key[1], status)

    # ---------------------------------------------------------- meter values
    def _ended_meter_values(self, transaction: Transaction) -> list[dict] | None:
        if self.faults.on("ended_event_without_aligned_values") or self.faults.on("ended_without_sampled_values"):
            return None
        """Meter values for the Ended event: clock-aligned when configured, else sampled."""
        aligned = self.device_model.get_list("AlignedDataCtrlr", "TxEndedMeasurands")
        if aligned:
            reading = transaction.meter_start + transaction.energy_wh
            values = [
                {
                    "value": self._sampled_number(reading),
                    "context": "Sample.Clock",
                    "measurand": measurand,
                    "unitOfMeasure": {"unit": "Wh"},
                }
                for measurand in aligned
            ]
            if self.device_model.get_bool("SampledDataCtrlr", "SignReadings") and not (
                self.faults.on("aligned_ended_values_not_signed") or self.faults.on("sampled_ended_values_not_signed")
            ):
                for value in values:
                    value["signedMeterValue"] = self._signed_meter_value(f"{reading:.1f}")
            return [{"timestamp": utc_now(), "sampledValue": values}]
        if self.device_model.get_list("SampledDataCtrlr", "TxEndedMeasurands"):
            return self._meter_values(transaction, "Transaction.End")
        return None

    def _sampled_number(self, value: float) -> float:
        """A sampled value, in the type both documents' schemas give it: a number."""
        return round(value, 1)

    def _meter_values(self, transaction: Transaction | None, context: str, stamp: str | None = None) -> list[dict]:
        if transaction is None:
            return []
        if context == "Transaction.Begin":
            measurands = self.device_model.get_list("SampledDataCtrlr", "TxStartedMeasurands")
        elif context == "Transaction.End":
            measurands = self.device_model.get_list("SampledDataCtrlr", "TxEndedMeasurands")
        else:
            measurands = self.device_model.get_list("SampledDataCtrlr", "TxUpdatedMeasurands")
        if not measurands and self.faults.on("periodic_values_without_measurands"):
            measurands = ["Energy.Active.Import.Register"]
        if not measurands:
            return []
        values = []
        for measurand in measurands:
            value = transaction.meter_start + transaction.energy_wh
            reading = round(value, 1)
            sampled: dict = {
                "value": reading,
                "context": context,
                "measurand": measurand,
                "unitOfMeasure": {"unit": "Wh"},
            }
            if self.device_model.get_bool("SampledDataCtrlr", "SignReadings") and not self.faults.on(
                "sampled_ended_values_not_signed"
            ):
                sampled["signedMeterValue"] = self._signed_meter_value(f"{value:.1f}")
            values.append(sampled)
        return [{"timestamp": stamp or utc_now(), "sampledValue": values}]

    def _signed_meter_value(self, reading: str) -> dict:
        """A signed OCMF record for one reading.

        The station signs a real record with the fixed test key in :mod:`ocppconform.ocmf_station`
        and puts the matching public key in the message, so a case can verify the signature
        instead of counting four keys. The record's payload is serialised once, and the same
        bytes are signed and sent: re-serialising after signing would break the signature.
        """
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S,000+0000")
        record = ocmf_station.record(
            reading, timestamp=stamp, station=self.cfg.identity
        )
        return {
            "signedMeterData": base64.b64encode(record.encode("utf-8")).decode(),
            "signingMethod": ocmf.DEFAULT_ALGORITHM,
            "encodingMethod": "OCMF",
            "publicKey": ocmf_station.public_key_b64(),
        }

    # ------------------------------------------------------- local cost (I07/I12)
    def _tariff_in_force(self, evse_id: int) -> dict | None:
        tariff_id = self.tariff_id_for(evse_id)
        if not tariff_id:
            return None
        driver = self.driver_tariffs.get(evse_id, {}).get(tariff_id) or self.driver_tariffs.get(0, {}).get(
            tariff_id
        )
        if driver is not None:
            return driver.get("tariff") or {}
        for store in (self.tariffs, self.tariffs_in_use):
            tariff = store.get(evse_id, {}).get(tariff_id)
            if tariff is not None:
                return tariff
            # A tariff set for EVSE 0 applies to every EVSE.
            tariff = store.get(0, {}).get(tariff_id)
            if tariff is not None:
                return tariff
        return None

    @staticmethod
    def _condition_holds(condition: dict, at: datetime, used: dict, evse_id: int) -> bool:
        """Whether one price condition holds, for the conditions this station evaluates."""
        start, end = condition.get("startTimeOfDay"), condition.get("endTimeOfDay")
        if start or end:
            clock = at.timetz().replace(tzinfo=None)
            begin = datetime.strptime(str(start), "%H:%M:%S").time() if start else datetime.min.time()
            finish = datetime.strptime(str(end), "%H:%M:%S").time() if end else datetime.max.time()
            inside = begin <= clock < finish if begin <= finish else not (finish <= clock < begin)
            if not inside:
                return False
        for key, value in condition.items():
            if key in ("startTimeOfDay", "endTimeOfDay"):
                continue
            if key == "dayOfWeek":
                if at.strftime("%A").lower() not in [str(day).lower() for day in value]:
                    return False
            elif key in ("validFromDate", "validToDate"):
                bound = datetime.fromisoformat(str(value)[:10]).replace(tzinfo=timezone.utc)
                if key == "validFromDate" and at < bound:
                    return False
                if key == "validToDate" and at > bound + timedelta(days=1):
                    return False
            elif key in ("minTime", "maxTime"):
                seconds = used.get("charging", 0.0) + used.get("idle", 0.0)
                if key == "minTime" and seconds < float(value):
                    return False
                if key == "maxTime" and seconds > float(value):
                    return False
            elif key in ("minIdleTime", "maxIdleTime"):
                seconds = used.get("idle", 0.0)
                if key == "minIdleTime" and seconds < float(value):
                    return False
                if key == "maxIdleTime" and seconds > float(value):
                    return False
            elif key == "evseIds":
                if evse_id not in [int(item) for item in value]:
                    return False
            elif key in ("minChargingTime", "maxChargingTime"):
                seconds = used.get("charging", 0.0)
                if key == "minChargingTime" and seconds < float(value):
                    return False
                if key == "maxChargingTime" and seconds > float(value):
                    return False
            elif key in ("minEnergy", "maxEnergy"):
                kwh = used.get("energy", 0.0)
                if key == "minEnergy" and kwh < float(value):
                    return False
                if key == "maxEnergy" and kwh > float(value):
                    return False
            else:
                # A condition this station does not evaluate cannot be claimed as met.
                return False
        return True

    def _applicable_price(self, tariff: dict, group: str, at: datetime, used: dict, evse_id: int) -> dict | None:
        """The price of one cost group that applies now: the most specific one that holds."""
        prices = (tariff.get(group) or {}).get("prices") or []
        chosen: tuple[int, dict] | None = None
        for price in prices:
            condition = price.get("conditions") or {}
            if not self._condition_holds(condition, at, used, evse_id):
                continue
            if chosen is None or len(condition) > chosen[0]:
                chosen = (len(condition), price)
        return chosen[1] if chosen else None

    def _accrue_cost(self, transaction: Transaction, state: dict, now: float) -> None:
        tariff = self._tariff_in_force(transaction.evse_id)
        if self.faults.on("tariff_change_not_applied") and tariff is not None:
            # The station keeps pricing with the tariff the session started on.
            tariff = state.setdefault("stale_tariff", tariff)
        elapsed = max(0.0, now - state["last"])
        state["last"] = now
        energy_kwh = max(0.0, (transaction.energy_wh - state["energy_wh"]) / 1000.0)
        state["energy_wh"] = transaction.energy_wh
        if tariff is None:
            return
        at = datetime.now(timezone.utc)
        charging = self._charging_state_now((transaction.evse_id, transaction.connector_id)) == "Charging"
        if charging:
            state["charging"] += elapsed
            meter_task = self._meter_tasks.get((transaction.evse_id, transaction.connector_id))
            if meter_task is None or meter_task.done():
                # Energy is measured continuously; only its reporting runs on an interval (I12).
                power = float(self.device_model.get_int("EVSE", "Power", 22000) or 22000)
                transaction.energy_wh += power * elapsed / 3600.0
        else:
            state["idle"] += elapsed
        used = {"charging": state["charging"], "energy": state["energy"], "idle": state["idle"]}
        prices = {
            group: self._applicable_price(tariff, group, at, used, transaction.evse_id)
            for group in ("energy", "chargingTime", "idleTime")
        }
        if self.faults.on("condition_ignored_when_pricing"):
            # The station prices with the first price of every group, conditions or not.
            for group in ("energy", "chargingTime", "idleTime"):
                prices[group] = ((tariff.get(group) or {}).get("prices") or [None])[0]
        # Every tick is priced at the price that applies to it, so a price change splits the session
        # into periods instead of re-pricing the time that came before (I12).
        stamp = tuple(repr(sorted((price or {}).items())) for price in prices.values())
        if not state["periods"] or state["periods"][-1]["prices"] != stamp:
            state["periods"].append(
                {
                    "start": state["started"] if not state["periods"] else utc_now(),
                    "prices": stamp,
                    "charging": 0.0,
                    "energy": 0.0,
                    "idle": 0.0,
                }
            )
        period = state["periods"][-1]
        period["charging"] += elapsed
        period["energy"] += energy_kwh
        period["idle"] += elapsed if not charging else 0.0
        for group, cost_key in (("energy", "energy"), ("chargingTime", "chargingTime"), ("idleTime", "idleTime")):
            price = prices[group]
            if price is None:
                continue
            if group == "energy":
                state["cost"][cost_key] += float(price.get("priceKwh") or 0.0) * energy_kwh
            elif group == "chargingTime":
                state["cost"][cost_key] += float(price.get("priceMinute") or 0.0) * elapsed / 60.0
            else:
                state["cost"][cost_key] += float(price.get("priceMinute") or 0.0) * (0.0 if charging else elapsed) / 60.0
        state["energy"] = state["energy_wh"] / 1000.0
        self._apply_once_costs(transaction, state, tariff, at, used)
        self._maybe_raise_authorization(transaction, state, tariff)

    @staticmethod
    def _authorized_spend(state: dict, tariff: dict) -> float:
        """What the session has cost so far, with tax, against what the terminal authorized."""
        spent = 0.0
        for name, group in (
            ("fixed", "fixedFee"),
            ("energy", "energy"),
            ("chargingTime", "chargingTime"),
            ("idleTime", "idleTime"),
            ("reservationFixed", "reservationFixed"),
            ("reservationTime", "reservationTime"),
        ):
            if not (tariff.get(group) or {}).get("prices"):
                continue
            rates = (tariff.get(group) or {}).get("taxRates") or []
            spent += state["cost"][name] * (1 + sum(float(rate.get("tax") or 0.0) for rate in rates) / 100.0)
        return spent

    def _maybe_raise_authorization(self, transaction: Transaction, state: dict, tariff: dict) -> None:
        """Ask the terminal for more money when the session nears what it authorized (C21.FR.10)."""
        token = transaction.id_token or ""
        if not token.startswith("PAY-") or self.faults.on("incremental_authorization_ignored"):
            return
        limit = transaction.transaction_limit or {}
        authorized = float(limit.get("maxCost") or 0.0)
        incremental = float(self.device_model.get_value("PaymentCtrlr", "IncrementalAuthorizationAmount", "0") or 0)
        threshold = float(self.device_model.get_value("PaymentCtrlr", "IncrementalAuthorizationThreshold", "0") or 0)
        if not authorized:
            return
        if incremental <= 0:
            # No incremental authorization: the session stops at what the terminal authorized (C21.FR.12).
            if spent_now := self._authorized_spend(state, tariff):
                if spent_now >= authorized and not state.get("cost_limit_reached"):
                    if self.faults.on("cost_limit_not_enforced"):
                        return
                    self.evs[(transaction.evse_id, transaction.connector_id)].suspended_evse = True
                    transaction.omit_limit_once = True
                    state["cost_limit_reached"] = True
            return
        spent = self._authorized_spend(state, tariff)
        if spent <= authorized - threshold:
            return
        raised = round(authorized + incremental, 2)
        transaction.transaction_limit = {**limit, "maxCost": raised}
        record = self.payments.get(token)
        if record is not None:
            record["amount"] = raised
        state["raise_limit"] = raised
        self.events.append(f"authorization raised to {raised:.2f} for {token}")

    def _apply_once_costs(
        self, transaction: Transaction, state: dict, tariff: dict, at: datetime, used: dict
    ) -> None:
        """The parts of a tariff that are owed once per session, not per tick (I12)."""
        fixed = self._applicable_price(tariff, "fixedFee", at, used, transaction.evse_id)
        if fixed is not None and not state["fixed_applied"]:
            state["cost"]["fixed"] = float(fixed.get("priceFixed") or fixed.get("priceFlat") or 0.0)
            state["fixed_applied"] = True
        if not state["reservation_applied"] and not self.faults.on("reservation_cost_ignored"):
            reserved_fixed = self._applicable_price(tariff, "reservationFixed", at, used, transaction.evse_id)
            if reserved_fixed is not None and state.get("reserved_at"):
                state["cost"]["reservationFixed"] = float(reserved_fixed.get("priceFixed") or 0.0)
            reserved_time = self._applicable_price(tariff, "reservationTime", at, used, transaction.evse_id)
            if reserved_time is not None and state.get("reserved_at"):
                state["cost"]["reservationTime"] = (
                    float(reserved_time.get("priceMinute") or 0.0) * state["reservation_minutes"]
                )
            state["reservation_applied"] = True

    def _cost_details(self, transaction: Transaction, *, final: bool = False) -> dict | None:
        """The cost of a session so far, with the tax of every group and the usage behind it (I12)."""
        if self.tariff_central_cost.get((transaction.evse_id, transaction.connector_id)):
            return None
        tariff = self._tariff_in_force(transaction.evse_id)
        state = self.cost_state.get((transaction.evse_id, transaction.connector_id))
        if tariff is None or state is None:
            return None
        # A session shorter than one tick still owes what the tariff charges once (I12).
        self._apply_once_costs(
            transaction,
            state,
            tariff,
            datetime.now(timezone.utc),
            {"charging": state["charging"], "energy": state["energy"], "idle": state["idle"]},
        )
        total: dict = {
            "currency": tariff.get("currency") or self.cfg.payment_currency,
            "typeOfCost": "NormalCost",
        }
        for group, name in (
            ("energy", "energy"),
            ("chargingTime", "chargingTime"),
            ("idleTime", "idleTime"),
            ("fixedFee", "fixed"),
            ("reservationFixed", "reservationFixed"),
            ("reservationTime", "reservationTime"),
        ):
            if not (tariff.get(group) or {}).get("prices"):
                continue
            amount = round(state["cost"][name], 2)
            rates = (tariff.get(group) or {}).get("taxRates") or []
            entry: dict = {
                "exclTax": amount,
                "inclTax": round(amount * (1 + sum(float(rate.get("tax") or 0.0) for rate in rates) / 100.0), 2),
            }
            if rates:
                entry["taxRates"] = [
                    {"type": rate.get("type"), "tax": rate.get("tax")} for rate in rates if rate.get("type")
                ]
            total[name] = entry
        if len(total) == 2:
            return None
        # The report always carries what the session adds up to, next to the groups (E16).
        excl = sum(float((total[name] or {}).get("exclTax") or 0.0) for name in total if name not in ("currency", "typeOfCost"))
        incl = sum(float((total[name] or {}).get("inclTax") or 0.0) for name in total if name not in ("currency", "typeOfCost"))
        total["total"] = {"exclTax": round(excl, 2), "inclTax": round(incl, 2)}
        # A tariff can put a floor and a ceiling on what a session costs (I12.FR.38, I12.FR.39, I12.FR.40).
        subtotal = sum(state["cost"][name] for name in ("energy", "chargingTime", "idleTime", "fixed", "reservationFixed", "reservationTime"))
        clamp: tuple[str, dict] | None = None
        if not self.faults.on("min_max_cost_ignored"):
            min_cost = tariff.get("minCost") or {}
            max_cost = tariff.get("maxCost") or {}
            if min_cost.get("exclTax") is not None and subtotal < float(min_cost["exclTax"]):
                clamp = ("MinCost", min_cost)
            elif max_cost.get("exclTax") is not None and subtotal > float(max_cost["exclTax"]):
                clamp = ("MaxCost", max_cost)
        if clamp is not None:
            kind, price = clamp
            amount = round(float(price.get("exclTax") or 0.0), 2)
            entry: dict = {
                "exclTax": amount,
                "inclTax": round(float(price.get("inclTax") or amount), 2),
            }
            rates = price.get("taxRates") or []
            if rates:
                entry["taxRates"] = [
                    {"type": rate.get("type"), "tax": rate.get("tax")} for rate in rates if rate.get("type")
                ]
            total = {
                "currency": total["currency"],
                "typeOfCost": kind,
                "fixed": entry,
                # `total` is a TotalPriceType, which is the amount and nothing else: the tax
                # breakdown belongs on the price that was charged (`fixed`), and putting it
                # here is a schema violation the 2.1 per-frame sweep catches (TC_I_121_CS).
                "total": {"exclTax": entry["exclTax"], "inclTax": entry["inclTax"]},
            }
        if (tariff.get("reservationTime") or {}).get("prices"):
            total.setdefault("reservationTime", {"exclTax": 0.0, "inclTax": 0.0})
        details: dict = {
            "totalCost": total,
            "totalUsage": {
                "energy": round(state["energy"], 3),
                "chargingTime": round(state["charging"]),
                "idleTime": round(state["idle"]),
            },
        }
        if (tariff.get("reservationTime") or {}).get("prices"):
            # CostDetailsType.totalUsage.reservationTime is an integer number of minutes; a
            # float there is a schema violation the per-frame sweep found on TC_I_120_CS.
            details["totalUsage"]["reservationTime"] = int(round(state.get("reservation_minutes", 0.0)))
        if final:
            periods = []
            for period in state.get("periods") or []:
                dimensions = []
                if (tariff.get("energy") or {}).get("prices"):
                    dimensions.append({"type": "Energy", "volume": round(period["energy"], 3)})
                dimensions.append({"type": "ChargingTime", "volume": round(period["charging"])})
                # The published schema spells this enum value with a capital I.
                dimensions.append({"type": "IdleTIme", "volume": round(period["idle"])})
                periods.append(
                    {
                        "startPeriod": period["start"],
                        "tariffId": tariff.get("tariffId"),
                        "dimensions": dimensions,
                    }
                )
            details["chargingPeriods"] = periods
        return details

    def _start_cost_loop(self, key: tuple[int, int]) -> None:
        enabled = self.device_model.get_value("TariffCostCtrlr", "Enabled", "true", instance="Cost")
        interval = self.device_model.get_int("TariffCostCtrlr", "Interval", 0, instance="Cost")
        running = self.device_model.get_value("TariffCostCtrlr", "Enabled", "false", instance="RunningCost")
        # A station that prices a session does so whether or not it reports the running cost (I12).
        reporting = interval if running.lower() == "true" else 0
        if enabled.lower() != "true" and not self.faults.on("cost_reported_without_cost_enabled"):
            return
        if any(not task.done() and task.get_name() == f"cp-cost-{key[0]}-{key[1]}" for task in self._tasks):
            return
        reservation = self.reserved.get(key)
        reserved = self.reserved_at.get(reservation) if reservation is not None else None
        if reserved is None:
            reserved = self.last_reserved_at.pop(key, None)
        minutes = 0.0
        if reserved is not None:
            minutes = max(0.0, (time.monotonic() - reserved[0]) / 60.0)
        self.cost_state[key] = {
            "reservation_minutes": minutes,
            "reserved_at": reserved[1] if reserved is not None else None,
            "last": time.monotonic(),
            "charging": 0.0,
            "idle": 0.0,
            "energy": 0.0,
            "energy_wh": 0.0,
            "fixed_applied": False,
            "reservation_applied": False,
            "started": utc_now(),
            "periods": [],
            "cost": {
                "energy": 0.0,
                "chargingTime": 0.0,
                "idleTime": 0.0,
                "fixed": 0.0,
                "reservationFixed": 0.0,
                "reservationTime": 0.0,
            },
        }
        self._spawn(self._cost_loop(key, reporting), name=f"cp-cost-{key[0]}-{key[1]}")

    async def _cost_loop(self, key: tuple[int, int], interval: int) -> None:
        """Price the transaction, and report the running cost on the configured interval (I07, I12)."""
        next_send = time.monotonic() + interval if interval else None
        while self.transactions.get(key) is not None:
            await asyncio.sleep(0.2)
            transaction = self.transactions.get(key)
            state = self.cost_state.get(key)
            if transaction is None or state is None:
                return
            self._accrue_cost(transaction, state, time.monotonic())
            if state.pop("raise_limit", None) is not None:
                await self._tx_update(key, "LimitSet", self._charging_state_now(key))
            if state.pop("cost_limit_reached", None) is not None:
                await self._tx_update(key, "CostLimitReached", "SuspendedEVSE")
            if next_send is None or time.monotonic() < next_send:
                continue
            next_send = time.monotonic() + interval
            await self._tx_update(
                key,
                "RunningCost",
                self._charging_state_now(key),
                cost_details=None if self.faults.on("cost_details_missing") else self._cost_details(transaction),
            )

    def _start_meter_loop(self, key: tuple[int, int]) -> None:
        if self.faults.on("periodic_values_without_measurands") and not self.device_model.get_list(
            "SampledDataCtrlr", "TxUpdatedMeasurands"
        ):
            interval = max(1, self.device_model.get_int("SampledDataCtrlr", "TxUpdatedInterval", 60))
            self._spawn(self._meter_loop(key, interval), name=f"cp-meter-{key[0]}-{key[1]}")
            return
        interval = self.device_model.get_int("SampledDataCtrlr", "TxUpdatedInterval", 0)
        if interval <= 0 or not self.device_model.get_list("SampledDataCtrlr", "TxUpdatedMeasurands"):
            return
        task = self._meter_tasks.get(key)
        if task is not None and not task.done():
            return
        self._meter_tasks[key] = self._spawn(self._meter_loop(key, interval), name=f"cp-meter-{key[1]}")

    def _stop_meter_loop(self, key: tuple[int, int]) -> None:
        task = self._meter_tasks.pop(key, None)
        if task is not None and not task.done():
            task.cancel()

    def _restart_aligned_loop(self) -> None:
        """Re-arm the clock-aligned schedule after the CSMS changed its interval or measurands."""
        for task in list(self._tasks):
            if task.get_name() == "cp-aligned":
                task.cancel()
                self._tasks.discard(task)
        self._start_aligned_loop()

    def _start_aligned_loop(self) -> None:
        interval = self.device_model.get_int("AlignedDataCtrlr", "Interval", 0)
        if interval <= 0 or any(task.get_name() == "cp-aligned" for task in self._tasks):
            return
        self._spawn(self._aligned_loop(interval), name="cp-aligned")

    async def _aligned_loop(self, interval: int) -> None:
        """MeterValues with context Sample.Clock, and the matching FiscalMetering events.

        Stamped with the interval each tick belongs to, for the reason given in
        :meth:`_meter_loop`: a loop that wakes late must not read as a station reporting the
        wrong interval.
        """
        loop = asyncio.get_running_loop()
        base = datetime.now(timezone.utc)
        deadline = loop.time() + interval
        index = 1
        while not self._closing:
            await self._tick_sleep(deadline)
            tick_stamp = utc_stamp(base + timedelta(seconds=interval * index))
            deadline += interval
            index += 1
            if self.registration_status != "Accepted":
                continue
            measurands = self.device_model.get_list("AlignedDataCtrlr", "Measurands")
            if not measurands:
                continue
            if self.faults.on("no_clock_aligned_meter_values"):
                continue
            # One timestamp for the whole tick: Part 6's clock-aligned post-scenario requires
            # that the messages carrying one interval's data "must all be the same" timestamp,
            # because otherwise the CSMS reads two messages for one interval as two intervals.
            # Stamping each connector's message separately produced exactly that.
            for evse_id, connector_id in self.cfg.connectors:
                energy_wh = getattr(self.evs.get((evse_id, connector_id)), "energy_wh", 0)
                values = [
                    {"value": self._sampled_number(energy_wh),
                     "context": "Sample.Clock",
                     "measurand": measurand,
                     "unitOfMeasure": {"unit": "Wh"}}
                    for measurand in measurands
                ]
                if self.faults.on("clock_aligned_wrong_context"):
                    for value in values:
                        value["context"] = "Sample.Periodic"
                meter_value = [{"timestamp": tick_stamp, "sampledValue": values}]
                key = (evse_id, connector_id)
                if self.cfg.clock_aligned_on_transaction_event:
                    # The document's other path for the same values: a TransactionEventRequest
                    # with triggerReason MeterValueClock rather than a MeterValuesRequest. This
                    # station reports them there and nowhere else.
                    if self.transactions.get(key) is not None:
                        await self._tx_update(
                            key, "MeterValueClock", self._charging_state_now(key), meter_values=meter_value
                        )
                else:
                    await self._send("MeterValues", {"evseId": evse_id, "meterValue": meter_value})
                await self._notify_fiscal_metering(evse_id, connector_id, measurands)

    async def _notify_fiscal_metering(self, evse_id: int, connector_id: int, measurands: list[str]) -> None:
        if self.faults.on("no_fiscal_metering_notify_event"):
            return
        event_data = [
            {
                "eventId": self._next_event_id(),
                "timestamp": utc_now(),
                "trigger": "Periodic",
                "eventNotificationType": "HardWiredNotification",
                "actualValue": "0",
                "component": {"name": "FiscalMetering", "evse": {"id": evse_id, "connectorId": connector_id}},
                "variable": {"name": "Energy.Active.Import.Register"},
            }
            for _ in measurands
        ]
        await self._send("NotifyEvent", {"generatedAt": utc_now(), "seqNo": 0, "tbc": False, "eventData": event_data})

    async def _tick_sleep(self, deadline: float) -> None:
        """Wait for the next tick of a meter loop.

        The one place a meter loop's lateness enters the station, and it waits for an
        absolute deadline rather than sleeping the interval, so a loop that comes back late
        does not push every later tick further out.
        """
        await asyncio.sleep(max(0.0, deadline - asyncio.get_running_loop().time()))

    async def _meter_loop(self, key: tuple[int, int], interval: int) -> None:
        """Periodic values on the configured cadence, stamped with the interval they report.

        The timestamp is the interval this message belongs to, not the moment the loop got
        round to sending it. Stamping the wake time makes the station's report a function of
        the machine: a loop that comes back a second late turns one configured interval into
        a two-second gap in the timestamps, and TC_J_09_CS reads that - correctly - as a
        station reporting the wrong interval. A real station reports the interval it covers,
        and when the loop fell behind, the ticks it missed go out at once, each with its own
        interval, so consecutive stamps stay exactly one interval apart.
        """
        loop = asyncio.get_running_loop()
        base = datetime.now(timezone.utc)
        deadline = loop.time() + interval
        index = 1
        while self.transactions.get(key) is not None:
            await self._tick_sleep(deadline)
            transaction = self.transactions.get(key)
            if transaction is None:
                return
            stamp = utc_stamp(base + timedelta(seconds=interval * index))
            deadline += interval
            index += 1
            transaction.energy_wh += 10.0
            await self._tx_update(
                key,
                "ChargingStateChanged" if self.faults.on("periodic_values_wrong_trigger") else "MeterValuePeriodic",
                self._charging_state_now(key),
                meter_values=self._meter_values(transaction, "Sample.Periodic", stamp=stamp),
            )

    # ------------------------------------------------------- physical actions
    async def enter_parking_bay(self, evse_id: int | None = None, connector_id: int | None = None) -> None:
        key = self._key(evse_id, connector_id)
        self.evs[key].parked = True
        await self._maybe_start(key)

    async def leave_parking_bay(self, evse_id: int | None = None, connector_id: int | None = None) -> None:
        key = self._key(evse_id, connector_id)
        self.evs[key].parked = False
        if (
            self.transactions.get(key) is not None
            and "ParkingBayOccupancy" in self.tx_stop_points
            and not self.faults.on("parking_bay_stop_point_ignored")
        ):
            await self._tx_stop(key, "EVDeparted", "Local", charging_state="Idle")

    async def plug_in(self, evse_id: int | None = None, connector_id: int | None = None) -> None:
        """The EV is connected to the EVSE."""
        key = self._key(evse_id, connector_id)
        ev = self.evs[key]
        ev.connected = True
        ev.power_path_closed = False
        self._cancel_ev_connect_timeout(key)
        status = "Available" if self.faults.on("occupied_not_reported") else "Occupied"
        if key in self.lock_problem and self.faults.on("lock_failure_reports_faulted"):
            # Used by TC_G_20_CS's proof: with the plug retention lock failed the connector is
            # reported Faulted when the cable goes in, not Occupied.
            status = "Faulted"
        await self.status_notification(key[0], key[1], status)
        if self.transactions.get(key) is None:
            await self._maybe_start(key)
        elif not self.faults.on("suspend_does_not_resume"):
            await self._tx_update(key, "CablePluggedIn", "EVConnected")

    async def unplug(self, evse_id: int | None = None, connector_id: int | None = None) -> None:
        """The EV is disconnected from the EVSE."""
        key = self._key(evse_id, connector_id)
        ev = self.evs[key]
        ev.connected = False
        ev.power_path_closed = False
        ev.energy_transfer = False
        ev.suspended_ev = False
        ev.suspended_evse = False
        # The signed-data start point is about the data this session's EV signed: a cable
        # pulled ends the session, so the next plug-in does not start on a signature that
        # belongs to the session before it.
        ev.data_signed = False
        if self.faults.on("available_not_reported") or self.faults.on("unlock_on_ev_side_disconnect_ignored") or self.faults.on(
            "no_unlock_keeps_connector"
        ):
            await self.status_notification(key[0], key[1], "Occupied")
        elif not (self.faults.on("unlock_on_ev_side_disconnect_ignored") or self.faults.on("no_unlock_keeps_connector")):
            await self.status_notification(key[0], key[1], "Available")
        if self.transactions.get(key) is None:
            return
        stop_points = self.tx_stop_points
        ends_on_disconnect = self.device_model.get_bool("TxCtrlr", "StopTxOnEVSideDisconnect") or bool(
            {"EVConnected", "PowerPathClosed"} & stop_points
        )
        for name in (
            "ev_side_disconnect_keeps_transaction",
            "deauthorized_disconnect_ignored",
            "ev_side_disconnect_not_ended",
            "ev_connected_stop_point_ignored",
        ):
            if self.faults.on(name):
                ends_on_disconnect = False
        if ends_on_disconnect and not self.faults.on("tx_keeps_running_after_ev_disconnect"):
            reason = "Local" if self.faults.on("ev_side_disconnect_no_reason") else "EVDisconnected"
            await self._tx_stop(key, "EVCommunicationLost", reason, charging_state="Idle")
        else:
            await self._tx_update(key, "EVCommunicationLost", "Idle")

    async def close_power_path(self, evse_id: int | None = None, connector_id: int | None = None) -> None:
        key = self._key(evse_id, connector_id)
        self.evs[key].power_path_closed = True
        if self.transactions.get(key) is None:
            await self._maybe_start(key)
        else:
            await self._tx_update(key, "ChargingStateChanged", self._charging_state_now(key))

    async def sign_data(self, evse_id: int | None = None, connector_id: int | None = None) -> None:
        key = self._key(evse_id, connector_id)
        self.evs[key].data_signed = True
        if self.transactions.get(key) is None:
            await self._maybe_start(key)
        else:
            await self._tx_update(key, "SignedDataReceived", self._charging_state_now(key))

    async def start_energy_transfer(self, evse_id: int | None = None, connector_id: int | None = None) -> None:
        key = self._key(evse_id, connector_id)
        if self.tariff_refused.get(key) and not self.faults.on("tariff_failed_energy_delivered"):
            # The tariff this session was authorized with cannot be processed and the station was told
            # to deauthorize: no energy flows (I08.FR.31).
            if self.transactions.get(key) is not None:
                await self._tx_update(key, "ChargingStateChanged", "SuspendedEVSE")
            return
        await self._set_evse_power(key[0], float(self.device_model.get_int("EVSE", "Power", 22000) or 22000))
        self.evs[key].energy_transfer = True
        self.evs[key].power_path_closed = True
        if self.transactions.get(key) is None:
            await self._maybe_start(key)
        else:
            await self._tx_update(key, "ChargingStateChanged", self._charging_state_now(key))

    async def suspend_ev(self, evse_id: int | None = None, connector_id: int | None = None) -> None:
        if self.faults.on("suspend_ev_reports_charging") or self.faults.on("ev_not_ready_reports_charging"):
            return
        key = self._key(evse_id, connector_id)
        self.evs[key].suspended_ev = True
        if self.transactions.get(key) is None:
            return
        if "EnergyTransfer" in self.tx_stop_points:
            # The EV suspending is a stop point of its own when TxStopPoint names
            # EnergyTransfer: the transaction ends with EVConnected and StoppedByEV rather
            # than being reported as suspended. Part 6 Edition 4 requires that Ended event;
            # Edition 3 accepted either branch. Before this, the station always reported
            # ChargingStateChanged/SuspendedEV and kept the transaction open.
            await self._tx_stop(key, "ChargingStateChanged", "StoppedByEV", charging_state="EVConnected")
        else:
            await self._tx_update(key, "ChargingStateChanged", "SuspendedEV")

    async def resume_ev(self, evse_id: int | None = None, connector_id: int | None = None) -> None:
        key = self._key(evse_id, connector_id)
        self.evs[key].suspended_ev = False
        if self.transactions.get(key) is not None:
            await self._tx_update(key, "ChargingStateChanged", self._charging_state_now(key))

    async def suspend_evse(self, evse_id: int | None = None, connector_id: int | None = None) -> None:
        key = self._key(evse_id, connector_id)
        self.evs[key].suspended_evse = True
        if self.transactions.get(key) is not None:
            await self._tx_update(key, "ChargingStateChanged", "SuspendedEVSE")

    async def resume_evse(self, evse_id: int | None = None, connector_id: int | None = None) -> None:
        key = self._key(evse_id, connector_id)
        self.evs[key].suspended_evse = False
        if self.transactions.get(key) is not None:
            await self._tx_update(key, "ChargingStateChanged", self._charging_state_now(key))

    async def ev_connect_timeout(self, evse_id: int | None = None, connector_id: int | None = None) -> None:
        key = self._key(evse_id, connector_id)
        if not self.faults.on("payment_not_released") and any(
            not record.get("cancelled") for record in self.payments.values()
        ):
            # A payment the terminal opened has to be given back when no EV turns up (C06). One
            # the CSMS authorized is settled with the CSMS; one the terminal authorized with the
            # payment provider itself is not the CSMS's business.
            if any(
                not record.get("cancelled") and not record.get("authorized")
                for record in self.payments.values()
            ):
                await self.cancel_payment()
            self._release_open_payments()
        if self.transactions.get(key) is None:
            return
        if "Authorized" in self.tx_stop_points or "ParkingBayOccupancy" not in self.tx_stop_points:
            if any(
                self.faults.on(name)
                for name in (
                    "no_ev_connect_timeout_stop",
                    "deauthorized_timeout_ignored",
                    "suspended_session_never_times_out",
                    "remote_start_no_timeout",
                )
            ):
                return
            transaction = self.transactions.get(key)
            token = transaction.id_token if transaction is not None else None
            transaction_id = transaction.transaction_id if transaction is not None else None
            await self._tx_stop(key, "EVConnectTimeout", "Timeout", charging_state="Idle")
            self.ev_timeout_ended.add(key)
            if token and token.startswith("PAY-") and not self.faults.on("payment_settlement_not_sent"):
                # A paid session that never got an EV is cancelled against its transaction (C06).
                record = self.payments.get(token)
                if record is not None:
                    record["released"] = True
                    record["cancelled"] = True
                await self._send(
                    "NotifySettlement",
                    {
                        "pspRef": token,
                        "status": "Canceled",
                        "settlementAmount": 0.0,
                        "settlementTime": utc_now(),
                        "transactionId": transaction_id,
                    },
                )
        else:
            await self._tx_update(key, "EVConnectTimeout", "Idle")

    # -------------------------------------------------------------- authorize
    async def _on_set_default_tariff(self, call: rpc.Call) -> dict:
        """The CSMS installs a tariff for an EVSE (I01)."""
        self._guard(call.action)
        if not self.cfg.tariff_support and not self.faults.on("tariff_accepted_without_support"):
            raise rpc.CallErrorResponse(
                "NotSupported", "This station does not support local cost calculation"
            )
        payload = call.payload or {}
        tariff = payload.get("tariff") or {}
        tariff_id = tariff.get("tariffId")
        if not tariff_id:
            return {"status": "Rejected", "statusInfo": {"reasonCode": "InvalidTariff"}}
        evse_id = int(payload.get("evseId") or 0)
        if not self.faults.on("tariff_limits_ignored"):
            if not any((tariff.get(group) or {}).get("prices") for group in ("energy", "chargingTime", "idleTime", "fixedFee")):
                # A tariff with no prices at all is not a tariff.
                return {"status": "Rejected", "statusInfo": {"reasonCode": "InvalidValue"}}
            evse_count = max((key[0] for key in self.evs), default=0)
            if evse_id > evse_count:
                return {"status": "Rejected", "statusInfo": {"reasonCode": "UnknownEVSE"}}
            limit = self.device_model.get_int("TariffCostCtrlr", "MaxElements", 3, instance="Tariff")
            for group in ("energy", "chargingTime", "idleTime", "fixedFee"):
                prices = (tariff.get(group) or {}).get("prices") or []
                if len(prices) > limit:
                    return {"status": "TooManyElements"}
            if not self.cfg.tariff_conditions_supported and not self.faults.on(
                "tariff_conditions_accepted"
            ):
                for group in ("energy", "chargingTime", "idleTime", "fixedFee"):
                    prices = (tariff.get(group) or {}).get("prices") or []
                    if any(price.get("conditions") for price in prices):
                        # This station prices without conditions; it cannot honour them.
                        return {"status": "ConditionNotSupported"}
            if not tariff.get("validFrom") and tariff_id in self.tariffs.get(evse_id, {}):
                # Two tariffs with the same id and no validFrom cannot both apply.
                return {"status": "DuplicateTariffId"}
        stored = dict(tariff, evseId=evse_id)
        self.tariffs.setdefault(evse_id, {})[tariff_id] = stored
        return {"status": "Accepted"}

    async def _on_change_transaction_tariff(self, call: rpc.Call) -> dict:
        """The CSMS changes the tariff of a running transaction (I11)."""
        self._guard(call.action)
        payload = call.payload or {}
        tariff = payload.get("tariff") or {}
        transaction_id = payload.get("transactionId")
        transaction = next(
            (item for item in self.transactions.values() if item.transaction_id == transaction_id), None
        )
        if transaction is None:
            return {"status": "TxNotFound"}
        if not tariff.get("tariffId"):
            return {"status": "Rejected"}
        if not self.faults.on("tariff_currency_change_accepted"):
            in_force = self._tariff_in_force(transaction.evse_id) or {}
            currency = in_force.get("currency") or self.device_model.get_value(
                "TariffCostCtrlr", "Currency", self.cfg.payment_currency
            )
            if tariff.get("currency") and currency and tariff["currency"] != currency:
                # The currency of a session cannot change under it (I11.FR.05).
                return {"status": "NoCurrencyChange"}
        if not self.faults.on("transaction_tariff_limits_ignored"):
            limit = self.device_model.get_int("TariffCostCtrlr", "MaxElements", 3, instance="Tariff")
            for group in ("energy", "chargingTime", "idleTime", "fixedFee"):
                if len((tariff.get(group) or {}).get("prices") or []) > limit:
                    return {"status": "TooManyElements"}
            if not any(
                (tariff.get(group) or {}).get("prices")
                for group in ("energy", "chargingTime", "idleTime", "fixedFee")
            ):
                return {"status": "Rejected"}
            if not self.cfg.tariff_conditions_supported and not self.faults.on(
                "transaction_tariff_conditions_accepted"
            ):
                for group in ("energy", "chargingTime", "idleTime", "fixedFee"):
                    prices = (tariff.get(group) or {}).get("prices") or []
                    if any(price.get("conditions") for price in prices):
                        # This station prices without conditions; it cannot honour them (I11.FR.03).
                        return {"status": "ConditionNotSupported"}
        stored = dict(tariff, evseId=transaction.evse_id)
        tokens = [transaction.id_token] if transaction.id_token else []
        self.driver_tariffs.setdefault(transaction.evse_id, {})[tariff["tariffId"]] = {
            "tariff": stored,
            "idTokens": tokens,
        }
        self.events.append(f"transaction tariff {tariff['tariffId']} taken for {transaction_id}")
        if not self.faults.on("tariff_change_not_reported"):
            # The transaction reports the tariff it is now priced with (I11.FR.06).
            key = (transaction.evse_id, transaction.connector_id)
            await self._tx_update(key, "TariffChanged", self._charging_state_now(key))
        return {"status": "Accepted"}

    async def _on_get_tariffs(self, call: rpc.Call) -> dict:
        """The CSMS reads back the tariffs that apply, latest validFrom first (I01)."""
        self._guard(call.action)
        payload = call.payload or {}
        evse_id = int(payload.get("evseId") or 0)
        held = list(self.tariffs.get(evse_id, {}).values())
        held.extend(self.tariffs_in_use.get(evse_id, {}).values())
        drivers = self.driver_tariffs.get(evse_id) or self.driver_tariffs.get(0) or {}
        if not held and not drivers:
            return {"status": "NoTariff"}
        if not self.faults.on("tariff_valid_from_ignored"):
            held.sort(key=lambda item: str(item.get("validFrom") or ""), reverse=True)
        assignments = []
        for tariff in held:
            assignment: dict = {
                "tariffId": tariff.get("tariffId"),
                "tariffKind": "DefaultTariff",
                "evseIds": [evse_id],
                # A TariffAssignmentType names the tariff, it does not carry it: the
                # definition has tariffId, tariffKind, validFrom, evseIds and idTokens, and
                # an extra "tariff" here is a schema violation (I100/I106/I109/I111).
            }
            if tariff.get("validFrom"):
                assignment["validFrom"] = tariff["validFrom"]
            assignments.append(assignment)
        for tariff_id, entry in drivers.items():
            # A driver tariff is reported with the tokens it belongs to, ahead of the defaults (I08).
            assignments.insert(
                0,
                {
                    "tariffId": tariff_id,
                    "tariffKind": "DriverTariff",
                    "idTokens": entry.get("idTokens") or [],
                    "evseIds": [evse_id],
                },
            )
        return {"status": "Accepted", "tariffAssignments": assignments}

    async def _on_clear_tariffs(self, call: rpc.Call) -> dict:
        """The CSMS removes tariffs, by id or all of them (I01)."""
        self._guard(call.action)
        if not self.cfg.tariff_support and not self.faults.on("tariff_accepted_without_support"):
            raise rpc.CallErrorResponse(
                "NotSupported", "This station does not support local cost calculation"
            )
        payload = call.payload or {}
        evse_id = int(payload.get("evseId") or 0)
        if self.faults.on("tariff_clear_silent"):
            self.tariffs.get(evse_id, {}).clear()
            return {"clearTariffsResult": []}
        wanted = list(payload.get("tariffIds") or [])
        held = self.tariffs.get(evse_id, {})
        # A default tariff that is in use is cleared but stays valid where it is used.
        running = {key[0] for key in self.transactions}
        in_use: dict[str, dict] = {}
        for running_evse in running or {evse_id}:
            applied = self.tariff_id_for(running_evse)
            if applied and applied in held:
                in_use[applied] = held[applied]
        if in_use and not self.faults.on("tariff_in_use_cleared"):
            self.tariffs_in_use.setdefault(evse_id, {}).update(in_use)
        results = []
        if not wanted:
            for tariff_id in list(held):
                del held[tariff_id]
                results.append({"tariffId": tariff_id, "status": "Accepted"})
            return {"clearTariffsResult": results}
        for tariff_id in wanted:
            if tariff_id in held:
                del held[tariff_id]
                results.append({"tariffId": tariff_id, "status": "Accepted"})
            else:
                results.append({"tariffId": tariff_id, "status": "NoTariff"})
        return {"clearTariffsResult": results}

    async def charge_battery(self, evse_id: int | None = None, percent_per_second: float = 5.0) -> None:
        """Charge the battery in a slot, reporting the target and the maximum (S02.FR.03, S02.FR.04)."""
        evse_id = evse_id or self.cfg.evse_id
        entry = self.device_model.find(Component("BatteryCartridge", evse_id), "SoC")
        if entry is None:
            return
        target = float(self.device_model.get_int("BatterySwapCtrlr", "TargetSoc", 80))
        maximum = float(self.device_model.get_int("BatterySwapCtrlr", "MaxSoc", 90))
        soc = float(entry.actual() or 0)
        reported_target = False
        while soc < maximum:
            await asyncio.sleep(0.2)
            soc = min(maximum, soc + percent_per_second * 0.2)
            entry.values["Actual"] = str(int(round(soc)))
            if not reported_target and soc >= target:
                reported_target = True
                if not self.faults.on("battery_target_not_reported"):
                    await self.status_notification(evse_id, self.cfg.connector_id, "Available")
                    await self._send(
                        "NotifyEvent",
                        {
                            "generatedAt": utc_now(),
                            "seqNo": 0,
                            "tbc": False,
                            "eventData": [
                                {
                                    "eventId": self._next_event_id(),
                                    "timestamp": utc_now(),
                                    "trigger": "Delta",
                                    "eventNotificationType": "HardWiredNotification",
                                    "actualValue": "Available",
                                    "component": {"name": "Connector"},
                                    "variable": {"name": "AvailabilityState"},
                                }
                            ],
                        },
                    )
        if soc >= maximum:
            key = (evse_id, self.cfg.connector_id)
            if self.transactions.get(key) is not None:
                self.evs[key].energy_transfer = False
                await self._tx_update(key, "EnergyLimitReached", "SuspendedEVSE")

    async def _on_request_battery_swap(self, call: rpc.Call) -> dict:
        """The CSMS asks the station to swap a battery for a driver (S01)."""
        self._guard(call.action)
        payload = call.payload or {}
        if (
            not self.cfg.battery_swapping or self.battery_batteries <= 0
        ) and not self.faults.on("battery_swap_accepted_without_battery"):
            return {"status": "Rejected", "statusInfo": {"reasonCode": "NoBatteryAvailable"}}
        request_id = payload.get("requestId")
        self.battery_swaps[request_id] = {
            "idToken": payload.get("idToken"),
            "battery": f"BAT-{self.battery_batteries:04d}",
        }
        self.battery_batteries -= 1
        if not self.faults.on("battery_swap_status_not_reported"):
            self._spawn(
                self._send(
                    "BatterySwap",
                    {
                        "requestId": request_id,
                        "idToken": payload.get("idToken"),
                        "batteryData": [{"evseId": self.cfg.evse_id, "batteryId": self.battery_swaps[request_id]["battery"]}],
                    },
                ),
                name="cp-battery-swap",
            )
        return {"status": "Accepted"}

    async def _on_notify_web_payment_started(self, call: rpc.Call) -> dict:
        """The CSMS says a payment is starting at the terminal for this EVSE (C25)."""
        self._guard(call.action)
        payload = call.payload or {}
        if (
            not self.cfg.web_payments_enabled or self.faults.on("web_payment_start_rejected")
        ) and not self.faults.on("web_payment_started_accepted_anyway"):
            return {"status": "Rejected"}
        self.web_payment_started = {
            "evseId": payload.get("evseId"),
            "timeout": payload.get("timeout"),
        }
        return {"status": "Accepted"}

    async def present_qr_payment(
        self,
        *,
        max_time: int | None = None,
        max_cost: float | None = None,
        max_energy: int | None = None,
    ) -> str:
        """The driver scans the station's payment QR code (C10).

        The code may carry limits for the session; they become the transaction's limit.
        """
        token = f"QR-{len(self.qr_limits) + 1:04d}"
        limit: dict = {}
        if max_time is not None:
            limit["maxTime"] = max_time
        if max_cost is not None:
            limit["maxCost"] = max_cost
        if max_energy is not None:
            limit["maxEnergy"] = max_energy
        self.qr_limits[token] = limit
        self.auth_state[self._key()] = ("Accepted", token)
        await self._maybe_start(self._key())
        if limit and not self.faults.on("qr_limit_not_reported"):
            transaction = self.transactions.get(self._key())
            if transaction is not None:
                self._spawn(self._report_transaction_limit(transaction), name="cp-qr-limit")
        return token

    async def validate_vat_number(self, number: str, *, evse_id: int | None = None) -> str | None:
        """The driver types a VAT number at the payment terminal; the CSMS validates it (C07)."""
        payload: dict = {"vatNumber": number}
        if evse_id is not None or self.cfg.vat_number_evse:
            payload["evseId"] = evse_id if evse_id is not None else self.cfg.evse_id
        response = await self._send("VatNumberValidation", payload)
        status = (response or {}).get("status")
        self.vat_results[number] = status
        if self.faults.on("vat_result_ignored") and status is not None:
            self.vat_results[number] = "Accepted"
        return status

    async def cancel_payment(self, *, notify: bool = True) -> dict:
        """The driver stops before the EV is connected: the terminal cancels the payment (C06, C19).

        When the CSMS authorized the payment it hears about the cancelation with NotifySettlement,
        naming the payment the terminal opened and leaving the transaction out. A payment the
        terminal authorized on its own is the terminal's business alone, so it is not reported.
        """
        open_payments = [
            (token, record) for token, record in self.payments.items() if not record.get("cancelled")
        ]
        if not open_payments:
            return {}
        token, record = open_payments[-1]
        if self.faults.on("payment_not_released"):
            return {}
        record["released"] = True
        record["cancelled"] = True
        if not notify or self.faults.on("payment_settlement_not_sent") or self.faults.on(
            "cancelation_reported_as_settlement"
        ):
            return {}
        return await self._send(
            "NotifySettlement",
            {"pspRef": token, "status": "Canceled", "settlementAmount": 0.0, "settlementTime": utc_now()},
        )

    def _settlement_settings(self) -> tuple[bool, bool]:
        """Who settles a paid session, and who gives the receipt (C21)."""
        settled = self.device_model.get_value("PaymentCtrlr", "SettlementByCSMS", "false").lower() == "true"
        receipt = self.device_model.get_value("PaymentCtrlr", "ReceiptByCSMS", "false").lower() == "true"
        return settled, receipt

    async def _settle_transaction(self, transaction: Transaction) -> None:
        """Settle a paid session with the payment terminal, and tell the CSMS (C21)."""
        token = transaction.id_token or ""
        if not token.startswith("PAY-"):
            return
        record = self.payments.get(token)
        if record is None or record.get("cancelled"):
            return
        settled_by_csms, receipt_by_csms = self._settlement_settings()
        if settled_by_csms and not self.faults.on("settlement_sent_despite_csms"):
            # The CSMS settles; the station only says what the session cost.
            record["settled_by"] = "CSMS"
            return
        details = self._cost_details(transaction, final=True) or {}
        total = details.get("totalCost") or {}
        amount = 0.0
        if total.get("total"):
            amount = float((total.get("total") or {}).get("inclTax") or 0.0)
        else:
            for group in ("fixed", "energy", "chargingTime", "idleTime", "reservationFixed", "reservationTime"):
                amount += float((total.get(group) or {}).get("inclTax") or 0.0)
        status = self.cfg.payment_settlement_outcome
        if self.faults.on("settlement_fails"):
            status = "Failed"
        if self.faults.on("settlement_outcome_ignored"):
            status = "Settled"
        payload: dict = {
            "transactionId": transaction.transaction_id,
            "pspRef": token,
            "status": status,
            "settlementTime": utc_now(),
            "settlementAmount": round(amount, 2),
        }
        if status == "Settled" and (
            (not receipt_by_csms and not self.faults.on("receipt_url_missing_for_paid_session"))
            or self.faults.on("receipt_url_sent_despite_csms")
        ):
            payload["receiptUrl"] = f"https://receipts.example.invalid/{transaction.transaction_id}"
        record["settled"] = True
        record["settlement_amount"] = payload["settlementAmount"]
        record["settlement_status"] = status
        if self.faults.on("payment_settlement_not_sent"):
            return
        await self._send("NotifySettlement", payload)

    def _release_open_payments(self) -> None:
        """Release what the terminal authorized when the session never starts (C06)."""
        for record in self.payments.values():
            if not record.get("cancelled"):
                record["released"] = True
                record["cancelled"] = True

    async def present_payment_token(
        self, card_last4: str = "4242", amount: float = 50.0, *, direct: bool = False
    ) -> str | None:
        """A card is tapped on the station's payment terminal (C05).

        The terminal authorizes the amount with the CSMS. When the CSMS refuses, the
        terminal releases the amount and cancels the payment.
        """
        key = self._key()
        token = f"PAY-{card_last4}"
        self.payments[token] = {
            "amount": amount,
            "card_last4": card_last4,
            "released": False,
            "cancelled": False,
        }
        if direct:
            # The terminal authorizes with the payment provider itself; the CSMS is not asked.
            self.payments[token]["authorized"] = True
            return "Accepted"
        response = await self._send(
            "Authorize",
            {
                "idToken": {
                    "idToken": token,
                    "type": "DirectPayment",
                    "additionalInfo": [{"additionalIdToken": card_last4, "type": "CardLast4Digits"}],
                }
            },
        )
        status = ((response or {}).get("idTokenInfo") or {}).get("status")
        if status != "Accepted" and not self.faults.on("payment_not_released"):
            self.payments[token]["released"] = True
            self.payments[token]["cancelled"] = True
        if status == "Accepted":
            self.auth_state[key] = ("Accepted", token)
            await self._maybe_start(key)
        return status

    async def present_token(
        self, token: str, evse_id: int | None = None, connector_id: int | None = None
    ) -> str | None:
        """An idToken is presented at the reader; returns the status that decided."""
        key = self._key(evse_id, connector_id)
        self.ev_timeout_ended.discard(key)
        if self.cfg.master_pass_token and token == self.cfg.master_pass_token:
            if not self.faults.on("master_pass_starts_transaction"):
                status = await self._authorize(key, token)
                if token in self.group_tokens:
                    # The CSMS answered with the group idToken it generated for the master
                    # pass; that answer, not a configured variable, is what makes this a
                    # master pass (2.0.1 Errata 2026-11, section 6.2.8, pages 102-143).
                    # A master pass is a stop credential: it never starts a transaction.
                    self.auth_state[key] = ("MasterPass", token)
                    await self.master_pass_stop(token, evse_id)
                return status
            status = await self._authorize(key, token)
            self.auth_state[key] = ("Accepted", token)
            await self._maybe_start(key)
            return status
        status = await self._authorize(key, token)
        if status == "NoCredit" and self.faults.on("no_credit_card_starts_transaction"):
            status = "Accepted"
            self.auth_state[key] = ("Accepted", token)
        reservation = self._reservation_for_key(key)
        if status == "Accepted" and reservation is not None and self._reservation_allows(key, token):
            await self._release_reservation(reservation, fault="reservation_not_cleared_on_authorize")
        transaction = self.transactions.get(key)
        if transaction is not None and status == "Accepted" and transaction.id_token not in (None, token):
            group = self.group_tokens.get(token)
            same_group = group is not None and self.group_tokens.get(transaction.id_token) == group
            if (same_group and not self.faults.on("group_stop_ignored")) or self.faults.on("stop_on_any_token"):
                await self._tx_stop(key, "StopAuthorized", "Local", charging_state="EVConnected")
                return status
        local_stop_suppressed = any(
            self.faults.on(name)
            for name in (
                "local_stop_keeps_transaction",
                "power_path_stop_ignored",
                "energy_transfer_stop_point_ignored",
                "authorized_stop_point_ignored",
            )
        )
        if transaction is not None and self.tx_stop_points and not local_stop_suppressed:
            if status == "Accepted" and transaction.id_token in (None, token):
                await self._tx_stop(key, "StopAuthorized", "Local", charging_state="EVConnected")
                return status
        if status != "Accepted" and transaction is not None and (
            self.faults.on("invalid_group_token_stops") or self.faults.on("cached_invalid_group_stops")
        ):
            await self._tx_stop(key, "StopAuthorized", "Local", charging_state="EVConnected")
            return status
        if status != "Accepted":
            if transaction is not None and transaction.id_token not in (None, token):
                # Another token was refused; the transaction's own token is untouched.
                return status
            if transaction is not None and self.device_model.get_bool("TxCtrlr", "StopTxOnInvalidId"):
                await self._tx_stop(key, "Deauthorized", "DeAuthorized", charging_state="EVConnected")
            return status
        if transaction is None:
            await self._maybe_start(key)
        elif transaction.id_token is None:
            transaction.id_token = token
            await self._tx_update(key, "Authorized", self._charging_state_now(key))
        return status

    # ------------------------------------------------- plug and charge (ISO 15118)
    def _local_iso15118_tokens(self) -> set[str]:
        """EMAIDs the station can rely on offline: the authorization cache and the local list."""
        tokens = set(self.auth.cache.entries)
        tokens |= set(self.auth.local_list.entries)
        return tokens

    @property
    def contract_certificates(self) -> pnc.ContractCertificateStore:
        """The contract certificates the station holds, trusted against the installed MO roots."""
        self._contract_store.mo_roots = list(self.installed.get("MORootCertificate", []))
        return self._contract_store

    def pnc_policy(self) -> pnc.PlugAndCharge:
        """The plug-and-charge policy, read from the device model as it stands now."""
        model = self.device_model
        return pnc.PlugAndCharge(
            self.contract_certificates,
            central_validation_allowed=model.get_bool("ISO15118Ctrlr", "CentralContractValidationAllowed"),
            installation_enabled=model.get_bool("ISO15118Ctrlr", "ContractCertificateInstallationEnabled"),
            contract_validation_offline=model.get_bool("ISO15118Ctrlr", "ContractValidationOffline"),
            local_cache=self._local_iso15118_tokens(),
        )

    def install_contract_certificate(self, pem_text: str) -> str:
        """Install a contract certificate chain, as the ISO 15118 installation does."""
        status = self.pnc_policy().install(pem_text)
        self.events.append(f"contract certificate installation: {status}")
        return status

    def _hash_data_of(self, certificate) -> dict:
        """The CertificateHashDataType of one certificate (OCSP lookup data)."""
        issuer = certificate.issuer.get("2.5.4.3", "")
        return {
            "hashAlgorithm": "SHA256",
            "issuerNameHash": _sha256_hex(issuer),
            "issuerKeyHash": _sha256_hex(f"{issuer}|key"),
            "serialNumber": certificate.serial.upper(),
            "responderURL": self.cfg.ocsp_responder_url,
        }

    def _certificate_hash_data(self, pem_text: str) -> list[dict]:
        """The OCSP lookup data for a presented chain, in the shape AuthorizeRequest takes."""
        try:
            certificate = x509.first_certificate(pem_text)
        except x509.X509Error:
            return []
        return [self._hash_data_of(certificate)]

    def contract_certificate_hash_data(self) -> list[dict]:
        """The hash data of every contract certificate the station holds (N10).

        This is CertificateHashDataType, which 2.1 no longer gives a responderURL; the OCSP
        lookup data an AuthorizeRequest carries is a different type and keeps it.
        """
        data = [self._hash_data_of(entry.certificate) for entry in self.contract_certificates.entries.values()]
        if not self.certificate_hash_has_responder_url:
            for entry in data:
                entry.pop("responderURL", None)
        return data

    async def request_contract_certificate(
        self,
        *,
        action: str = "Install",
        schema_version: str = "ISO15118-2",
        evse_id: int | None = None,
    ) -> dict:
        """The EV asked for a contract certificate; the station asks the CSMS for one.

        The ISO 15118 exchange itself is EXI-encoded and out of reach for this
        suite, so the request carries a stand-in payload and the response is
        read as a base64 encoded PEM chain. What the case can honestly assert is
        the OCPP half: that the station asked, and what it did with the answer.
        """
        if not self.device_model.get_bool("ISO15118Ctrlr", "ContractCertificateInstallationEnabled"):
            self.events.append("contract certificate installation is disabled")
            return {"status": "Failed", "installation": None}
        if self.faults.on("certificate_install_not_forwarded"):
            self.events.append("contract certificate installation: the CSMS is not asked")
            return {"status": "Failed", "installation": None}
        if self.faults.on("certificate_update_sent_as_install"):
            action = "Install"
        request = {"action": action, "evseId": evse_id or self.cfg.evse_id, "schemaVersion": schema_version}
        exi_request = base64.b64encode(json.dumps(request).encode("utf-8")).decode("ascii")
        payload = {"iso15118SchemaVersion": schema_version, "action": action, "exiRequest": exi_request}
        # 2.1 asks the station to say how many chains it can hold. The field is part of the
        # ISO 15118-20 exchange only, so it is sent when the session is a -20 one.
        if schema_version.startswith("ISO15118-20") and not self.faults.on("max_contract_chains_omitted"):
            payload["maximumContractCertificateChains"] = self.cfg.number_of_supported_ev_certificates
        response = await self._send("Get15118EVCertificate", payload)
        status = response.get("status")
        if status != "Accepted" and self.faults.on("certificate_install_failed_accepted"):
            self.events.append("contract certificate installation: the Failed answer is treated as success")
            status = "Accepted"
        installation = None
        if status == "Accepted":
            try:
                pem_text = base64.b64decode(response.get("exiResponse") or "").decode("utf-8")
            except (ValueError, UnicodeDecodeError):
                pem_text = ""
            installation = self.install_contract_certificate(pem_text) if pem_text else pnc.FAILED
        return {"status": status, "installation": installation}

    async def present_contract_certificate(
        self,
        certificate_pem: str | None = None,
        *,
        emaid: str | None = None,
        evse_id: int | None = None,
        connector_id: int | None = None,
    ) -> str | None:
        """The EV presents its contract certificate: the ISO 15118 plug-and-charge start.

        Returns the status that decided, the way ``present_token`` does, or None
        when this station does not do plug and charge at all.
        """
        key = self._key(evse_id, connector_id)
        if not self.device_model.get_bool("ISO15118Ctrlr", "PnCEnabled"):
            self.events.append("plug and charge is disabled: ISO15118Ctrlr.PnCEnabled is false")
            return None
        if certificate_pem is None and emaid is None:
            raise ValueError("present_contract_certificate needs a certificate chain or an EMAID")
        policy = self.pnc_policy()
        if certificate_pem is not None:
            decision = policy.present(certificate_pem, online=self.online)
            emaid = decision.emaid or emaid
        else:
            decision = policy.authorize(emaid, online=self.online)
        if not self.online and self.faults.on("pnc_offline_ignores_cached_emaid"):
            decision = pnc.Decision(pnc.INVALID, "the station refuses the contract certificate it holds")
        if not self.online and self.faults.on("pnc_offline_accepts_when_disallowed"):
            decision = pnc.Decision(pnc.ACCEPTED, "the station authorizes offline although it may not")
        if decision.asks_csms and self.faults.on("pnc_central_validation_refused_locally"):
            decision = pnc.Decision(pnc.INVALID, "the station refuses a chain it should hand to the CSMS")
        if decision.status != pnc.ACCEPTED:
            self.auth_state[key] = (decision.status, emaid)
            self.events.append(f"plug and charge refused {emaid}: {decision.reason}")
            return decision.status
        if emaid is not None:
            self.token_types[emaid] = "eMAID"
        self.iso15118_session = True
        if not self.online or self.faults.on("pnc_starts_without_authorize"):
            # Offline there is nobody to ask; the station decides with what it holds.
            self.auth_state[key] = ("Accepted", emaid)
            await self._start_or_authorize(key, emaid)
            return "Accepted"
        status = await self._authorize_contract(key, emaid, certificate_pem)
        starts_anyway = any(
            self.faults.on(name)
            for name in ("pnc_starts_after_rejection", "pnc_starts_after_certificate_revoked")
        )
        if status != "Accepted" and not starts_anyway:
            self.auth_state[key] = (status, emaid)
            return status
        self.auth_state[key] = ("Accepted", emaid)
        await self._start_or_authorize(key, emaid)
        return status

    async def _start_or_authorize(self, key: tuple[int, int], emaid: str | None) -> None:
        """Start the transaction here, or name the EMAID on one that is already running."""
        transaction = self.transactions.get(key)
        if transaction is None:
            await self._maybe_start(key)
            return
        if transaction.id_token in (None, emaid):
            transaction.id_token = emaid
        await self._tx_update(key, "Authorized", self._charging_state_now(key))

    async def _authorize_contract(self, key: tuple[int, int], emaid: str | None, certificate_pem: str | None) -> str:
        """Ask the CSMS about a contract certificate, and take its answer."""
        payload: dict = {"idToken": {"idToken": emaid, "type": "eMAID"}}
        if certificate_pem:
            hash_data = self._certificate_hash_data(certificate_pem)
            if hash_data:
                payload["iso15118CertificateHashData"] = hash_data
            payload["certificate"] = certificate_pem
        response = await self._send("Authorize", payload)
        self.allowed_energy_transfer = response.get("allowedEnergyTransfer")
        info = response.get("idTokenInfo") or {}
        status = info.get("status") or "Invalid"
        certificate_status = response.get("certificateStatus")
        if certificate_status not in (None, "Accepted"):
            self.events.append(f"the CSMS reported certificateStatus {certificate_status} for {emaid}")
            status = "Invalid"
        self.auth_state[key] = (status, emaid)
        return status

    async def check_certificate_status(self) -> list[dict]:
        """Ask the CSMS for the revocation status of every certificate the station holds."""
        if self.faults.on("certificate_status_not_requested"):
            self.events.append("certificate status: the CSMS is not asked")
            return []
        chains = self.installed_chains.get("V2GCertificateChain") or []
        certificates = [certificate for chain in chains for certificate in chain]
        if not certificates and self.own_certificate is not None:
            certificates = [self.own_certificate]
        results: list[dict] = []
        for certificate in certificates:
            issuer = certificate.issuer.get("2.5.4.3", "")
            payload = {
                "ocspRequestData": {
                    "hashAlgorithm": "SHA256",
                    "issuerNameHash": _sha256_hex(issuer),
                    "issuerKeyHash": _sha256_hex(f"{issuer}|key"),
                    "serialNumber": certificate.serial.upper(),
                    "responderURL": self.cfg.ocsp_responder_url,
                }
            }
            response = await self._send("GetCertificateStatus", payload)
            status = response.get("status") or "Failed"
            if self.faults.on("certificate_status_ignored"):
                status = "Accepted"
            self.certificate_statuses[certificate.serial.upper()] = status
            results.append({"serialNumber": certificate.serial.upper(), "status": status})
        return results

    # ------------------------------------------- 15118 charging schedules (K)
    def _profile_schedule(self, profile: dict) -> dict:
        """The charging schedule inside a charging profile, whichever shape it arrived in."""
        schedule = profile.get("chargingSchedule") or {}
        if isinstance(schedule, list):
            schedule = schedule[0] if schedule else {}
        return schedule

    def _selected_schedule(self, profile: dict) -> tuple[dict, int | None]:
        """The schedule the station picks for the EV, and whether it had a choice (K16).

        When the CSMS offers several schedules the station offers the EV the last one,
        which is the one that stays inside every limit the CSMS sent.
        """
        schedules = profile.get("chargingSchedule")
        if isinstance(schedules, list) and len(schedules) > 1:
            # The last of several schedules stays inside every limit the CSMS sent.
            schedule = schedules[-1]
        else:
            schedule = self._profile_schedule(profile)
        if self.faults.on("scheduled_control_selection_claimed"):
            return schedule, schedule.get("id")
        if self.ev_control_mode == "ScheduledControl":
            # The EV chose from its own needs in that mode; the station does not claim a pick.
            return schedule, None
        if isinstance(schedules, list) and len(schedules) > 1:
            return schedule, schedule.get("id")
        if self.ev_control_mode == "DynamicControl":
            return schedule, schedule.get("id")
        # A single schedule the CSMS set for a session that did not ask for a choice needs
        # no selection: there was nothing to select.
        return schedule, None

    def ev_schedule_for(self, profile: dict, evse_id: int) -> dict:
        """The schedule the station hands the EV: the CSMS limit, at the profile's own rate unit.

        ISO 15118 lets the EV answer with its own schedule, but the station's job is
        to stay inside what the CSMS allowed, and that is what the cases check.
        """
        schedule, selected_id = self._selected_schedule(profile)
        unit = schedule.get("chargingRateUnit") or self.device_model.get_value("SmartChargingCtrlr", "RateUnit", "A")
        # The EV is handed the CSMS schedule as it stands, so the limits it sees are the ones
        # the CSMS set, field for field.
        periods = [dict(period) for period in schedule.get("chargingSchedulePeriod") or []]
        if self.faults.on("ev_schedule_periods_dropped") and len(periods) > 1:
            periods = periods[:1]
        if not periods:
            periods = [{"startPeriod": 0, "limit": self.cfg.local_limit_amps}]
        payload = {
            "evseId": evse_id,
            "timeBase": utc_now(),
            "chargingSchedule": {
                "id": schedule.get("id", 1),
                "chargingRateUnit": _one_rate_unit(unit),
                "chargingSchedulePeriod": periods,
            },
        }
        if (
            selected_id is not None
            and self.cfg.subprotocol.startswith("ocpp2.1")
            and not self.faults.on("selected_schedule_not_reported")
        ):
            payload["selectedChargingScheduleId"] = selected_id
        return payload

    async def send_ev_charging_schedule(self, profile: dict, *, evse_id: int | None = None) -> dict:
        """Hand a schedule to the EV; offline this queues, as every CP->CSMS message does."""
        payload = self.ev_schedule_for(profile, evse_id or self.cfg.evse_id)
        return await self._send("NotifyEVChargingSchedule", payload)

    async def _after_tx_profile(self, profile: dict, evse_id: int | None) -> None:
        """A transaction profile arrived: tell the EV, then report the state it puts the EV in."""
        await self.send_ev_charging_schedule(profile, evse_id=evse_id or self.cfg.evse_id)
        key = self._key()
        if self.transactions.get(key) is not None:
            await self._tx_update(key, "ChargingStateChanged", "Charging")

    async def notify_ev_charging_needs(
        self,
        *,
        evse_id: int | None = None,
        connector_id: int | None = None,
        ac: bool = True,
        renegotiation: bool = False,
        target_energy: int | None = None,
        departure_in_hours: float | None = None,
    ) -> dict:
        """The EV handed the station its charging needs; the station asks the CSMS what it may have."""
        key = self._key(evse_id, connector_id)
        self.iso15118_session = True
        if renegotiation and self.faults.on("renegotiation_not_forwarded"):
            self.events.append("renegotiation: the new charging needs are not forwarded")
            return {}
        if self.cfg.v2x_session:
            self.ev_control_mode = self.cfg.v2x_control_mode
            parameters: dict = {
                "maxChargePower": self.cfg.v2x_max_charge_power,
                "maxDischargePower": self.cfg.v2x_max_discharge_power,
            }
            if target_energy is not None:
                parameters["evTargetEnergyRequest"] = target_energy
            requested = self.cfg.v2x_requested_mode
            if (
                (self.cfg.v2x_requires_allowed_modes or self.cfg.v2x_starts_charging_only)
                and not self.allowed_energy_transfer
                and not self.faults.on("v2x_fallback_ignored")
            ):
                # The CSMS named no allowed modes, so the station asks for plain charging (Q02.FR.04).
                requested = self.cfg.v2x_charging_only_request
            needs = {
                "requestedEnergyTransfer": requested,
                "availableEnergyTransfer": list(self.cfg.v2x_available_modes),
                "controlMode": self.cfg.v2x_control_mode,
                "v2xChargingParameters": parameters,
            }
            if departure_in_hours is not None:
                needs["departureTime"] = (
                    datetime.now(timezone.utc) + timedelta(hours=departure_in_hours)
                ).isoformat().replace("+00:00", "Z")
        elif ac:
            needs: dict = {
                "requestedEnergyTransfer": "AC_single_phase",
                "acChargingParameters": {
                    "energyAmount": 40000,
                    "evMaxCurrent": 16 if renegotiation else 32,
                    "evMinCurrent": 6,
                    "evMaxVoltage": 400,
                },
            }
        else:
            needs = {
                "requestedEnergyTransfer": "DC",
                "dcChargingParameters": {
                    "evMaxCurrent": 200,
                    "evMaxVoltage": 500,
                    "evEnergyCapacity": 60000,
                    "energyAmount": 40000,
                }
            }
        if self.faults.on("v2x_needs_parameters_missing"):
            needs.pop("v2xChargingParameters", None)
        response = await self._send(
            "NotifyEVChargingNeeds",
            {"evseId": key[0], "chargingNeeds": needs, "maxScheduleTuples": 3},
        )
        if response.get("status") != "Accepted" and not self.cfg.iso15118_renegotiation_supported:
            # Without service renegotiation a rejected set of needs ends the transfer (Q01.FR.03).
            await self._tx_stop(key, "AbnormalCondition", "ReqEnergyTransferRejected")
            return response
        if (
            response.get("status") != "Accepted"
            and "v2xChargingParameters" in needs
            and not self.faults.on("no_service_renegotiation")
        ):
            # The CSMS would not take the V2X needs, so the station renegotiates the service with
            # the EV and asks again for plain charging, without a discharge power (Q01.FR.05).
            renegotiated = {
                "requestedEnergyTransfer": self.cfg.v2x_charging_only_request,
                "availableEnergyTransfer": list(self.cfg.v2x_available_modes),
                "controlMode": self.cfg.v2x_control_mode,
                "v2xChargingParameters": {"maxChargePower": needs["v2xChargingParameters"].get("maxChargePower")},
            }
            response = await self._send(
                "NotifyEVChargingNeeds",
                {"evseId": key[0], "chargingNeeds": renegotiated, "maxScheduleTuples": 3},
            )
            needs = renegotiated
        offline_fallback_off = self.faults.on("no_charging_after_rejected_needs") or (
            not self.online and self.faults.on("no_offline_schedule_after_needs")
        )
        if response.get("status") != "Accepted" and not offline_fallback_off:
            # No schedule from the CSMS: the station charges within its own limit and says so.
            local = {
                "chargingSchedule": {
                    "id": 0,
                    "chargingRateUnit": _one_rate_unit(
                        self.device_model.get_value("SmartChargingCtrlr", "RateUnit", "A")
                    ),
                    "chargingSchedulePeriod": [{"startPeriod": 0, "limit": self.cfg.local_limit_amps}],
                }
            }
            await self.send_ev_charging_schedule(local, evse_id=key[0])
            if self.transactions.get(key) is not None:
                await self._tx_update(key, "ChargingStateChanged", "Charging")
        if response.get("status") == "Accepted" and self.cfg.v2x_session:
            # The EV picked its own schedule from the needs it gave, so the station reports the one
            # it will follow rather than one the CSMS set (Errata 2026-11 6.2.59, pages 814/815).
            chosen = {
                "chargingSchedule": {
                    "id": 1,
                    "chargingRateUnit": _one_rate_unit(
                        self.device_model.get_value("SmartChargingCtrlr", "RateUnit", "A")
                    ),
                    "chargingSchedulePeriod": [{"startPeriod": 0, "limit": self.cfg.local_limit_amps}],
                }
            }
            await self.send_ev_charging_schedule(chosen, evse_id=key[0])
        return response

    async def ev_session_stop(self, evse_id: int | None = None, connector_id: int | None = None) -> None:
        """The EV ended the ISO 15118 session: a SessionStopReq with Terminate.

        Whether that ends the transaction is not the EV's decision: it is the
        station's TxStopPoint. With Authorized, PowerPathClosed or EnergyTransfer
        among the stop points the transaction ends; with none of them the station
        only reports that the authorization stopped.
        """
        key = self._key(evse_id, connector_id)
        if self.transactions.get(key) is None:
            return
        ends = bool({"Authorized", "PowerPathClosed", "EnergyTransfer"} & self.tx_stop_points)
        if self.faults.on("session_stop_keeps_transaction"):
            ends = False
        if self.faults.on("session_stop_ends_transaction"):
            ends = True
        if ends:
            await self._tx_stop(key, "StopAuthorized", "StoppedByEV", charging_state="EVConnected")
        else:
            await self._tx_update(key, "StopAuthorized", "EVConnected")

    def _cache_lookup(self, token: str) -> AuthEntry | None:
        """The authorization cache, with the faults that bend its rules."""
        cache = self.auth.cache
        if not cache.enabled:
            return None
        entry = cache.entries.get(token)
        if entry is None:
            return None
        if self.faults.on("cache_serves_expired_entry") or self.faults.on("cache_lifetime_ignored"):
            return entry
        if entry.cached_at is not None and cache.lifetime >= 0:
            if time.monotonic() - entry.cached_at > cache.lifetime:
                cache.entries.pop(token, None)
                return None
        return entry

    async def _authorize(self, key: tuple[int, int], token: str) -> str:
        """Decide an idToken: local list, then cache, then the CSMS."""
        if not self.device_model.get_bool("AuthCtrlr", "AuthEnabled"):
            self.auth_state[key] = ("Accepted", token)
            return "Accepted"
        local_refusal: str | None = None
        local = self.auth.local_list.lookup(token)
        if local is not None and not local.expired():
            if (
                not self.online
                and local.status != "Accepted"
                and self.faults.on("offline_starts_on_refused_list_entry")
            ):
                self.auth_state[key] = ("Accepted", token)
                return "Accepted"
            if local.status == "Accepted" and self.faults.on("local_list_ignored"):
                # The station asks the CSMS although its local list already accepts the token.
                pass
            elif local.status == "Accepted" or not self.online:
                self.auth_state[key] = (local.status, token)
                if local.group_id_token:
                    self.group_tokens[token] = local.group_id_token
                return local.status
            elif self.faults.on("local_list_refusal_settles"):
                self.auth_state[key] = (local.status, token)
                return local.status
            elif (
                self.online
                and self.device_model.get_bool("LocalAuthListCtrlr", "DisablePostAuthorize")
                and not self.faults.on("local_list_post_authorize_ignored")
            ):
                self.auth_state[key] = (local.status, token)
                return local.status
            elif self.faults.on("online_starts_on_refused_list_entry"):
                self.auth_state[key] = ("Accepted", token)
                return "Accepted"
            else:
                # Online, and the list refuses: the list does not settle the token, the CSMS does.
                local_refusal = local.status
        pre = self.device_model.get_bool("AuthCtrlr", "LocalPreAuthorize")
        if self.faults.on("preauthorize_ignored"):
            pre = True
        if self.faults.on("cache_ignored"):
            pre = False
        cached = self._cache_lookup(token) if (pre and local_refusal is None) else None
        refused_by_cache: str | None = None
        if cached is not None and (self.faults.on("cache_serves_expired_entry") or not cached.expired()):
            if cached.group_id_token and not self.faults.on("cached_group_id_ignored"):
                self.group_tokens[token] = cached.group_id_token
            if cached.status == "Accepted":
                self.auth_state[key] = ("Accepted", token)
                self.events.append(f"authorized {token} from cache")
                return "Accepted"
            refused_by_cache = cached.status
            if cached.status == "Invalid" and self.faults.on("cache_skips_authorize_for_invalid"):
                self.auth_state[key] = (cached.status, token)
                return cached.status
            if cached.status == "Blocked" and self.faults.on("cache_skips_authorize_for_blocked"):
                self.auth_state[key] = (cached.status, token)
                return cached.status
            if cached.status == "Expired" and self.faults.on("cache_skips_authorize_for_expired"):
                self.auth_state[key] = (cached.status, token)
                return cached.status
            if self.device_model.get_bool("AuthCacheCtrlr", "DisablePostAuthorize") and not self.faults.on(
                "post_authorize_disable_ignored"
            ):
                self.auth_state[key] = (cached.status, token)
                return cached.status
        if self.faults.on("authorize_ignores_invalid"):
            self.auth_state[key] = ("Accepted", token)
            return "Invalid"
        if not self.online:
            offline_allowed = self.device_model.get_bool("AuthCtrlr", "LocalAuthorizeOffline") or self.device_model.get_bool(
                "AuthCtrlr", "OfflineTxForUnknownIdEnabled"
            )
            self.auth_state[key] = ("Accepted" if offline_allowed else "Invalid", token)
            return self.auth_state[key][0]
        if self.device_model.get_bool("AuthCtrlr", "DisableRemoteAuthorization") and not (
            self.faults.on("ignore_disable_remote_authorization")
            or self.faults.on("disable_remote_authorization_ignored")
        ):
            # The CSMS told this station not to authorize remotely: refuse locally.
            self.auth_state[key] = ("Invalid", token)
            return "Invalid"
        response = await self._send(
            "Authorize",
            {
                "idToken": {
                    "idToken": token,
                    # Used by the Authorized reusable state's proof: the station names a type
                    # for a token the CSMS accepts.
                    "type": "Central" if self.faults.on("wrong_id_token_type") else self.cfg.id_token_type,
                }
            },
        )
        info = response.get("idTokenInfo") or {}
        status = info.get("status") or "Invalid"
        if status != "Accepted" and any(self.faults.on(name) for name in ACCEPT_ANY_TOKEN_FAULTS):
            status = "Accepted"
        if status == "Accepted" and refused_by_cache and self.faults.on("csms_accepted_ignored"):
            status = refused_by_cache
        if status == "Accepted" and local_refusal and self.faults.on("csms_accepted_ignored"):
            status = local_refusal
        self.auth_state[key] = (status, token)
        if status == "Accepted" and response.get("tariff"):
            await self._handle_authorize_tariff(key, token, response["tariff"])
        self._show_message(info.get("personalMessage"), "AuthorizeResponse", "personal_message_not_displayed")
        language = info.get("language1")
        if language and not self.faults.on("driver_language_ignored"):
            # The driver's language preference decides which message text is shown (O03).
            self.driver_language[key] = str(language)
        group = (info.get("groupIdToken") or {}).get("idToken")
        if group and not self.faults.on("group_id_ignored"):
            self.group_tokens[token] = group
        if not self.faults.on("cache_not_updated_from_authorize"):
            self.auth.remember(
                token,
                status,
                expiry=info.get("cacheExpiryDateTime"),
                group_id=group,
                token_type=self.cfg.id_token_type,
            )
        return status

    def _tariff_processable(self, tariff: dict) -> bool:
        """Whether this station can price a session with this tariff at all (I08.FR.30)."""
        if not self.cfg.driver_tariff_support or not tariff.get("tariffId"):
            return False
        if not any(
            (tariff.get(group) or {}).get("prices")
            for group in ("energy", "chargingTime", "idleTime", "fixedFee")
        ):
            return False
        if not self.cfg.tariff_conditions_supported:
            for group in ("energy", "chargingTime", "idleTime", "fixedFee"):
                prices = (tariff.get(group) or {}).get("prices") or []
                if any(price.get("conditions") for price in prices):
                    return False
        return True

    async def _notify_tariff_problem(self) -> None:
        """Tell the CSMS the station cannot use a tariff it was sent (I08.FR.30)."""
        await self._send(
            "NotifyEvent",
            {
                "generatedAt": utc_now(),
                "seqNo": 0,
                "tbc": False,
                "eventData": [
                    {
                        "eventId": self._next_event_id(),
                        "timestamp": utc_now(),
                        "trigger": "Alerting",
                        "eventNotificationType": "HardWiredNotification",
                        "actualValue": "true",
                        "techCode": "UnsupportedParam",
                        "component": {"name": "TariffCostCtrlr"},
                        "variable": {"name": "Problem"},
                    }
                ],
            },
        )

    async def _handle_authorize_tariff(self, key: tuple[int, int], token: str, tariff: dict) -> None:
        """A tariff arrived with the authorization: price with it, or say why not and follow the setting."""
        if self._tariff_processable(tariff):
            self._take_driver_tariff(key, token, tariff)
            return
        self.device_model.set_value("TariffCostCtrlr", "Problem", "true")
        self.tariff_problems.append(
            {"evse_id": key[0], "idToken": token, "tariffId": tariff.get("tariffId")}
        )
        if not self.faults.on("tariff_problem_event_missing"):
            await self._notify_tariff_problem()
        mode = self.device_model.get_value(
            "TariffCostCtrlr", "HandleFailedTariff", self.cfg.tariff_handle_failed, instance="Tariff"
        )
        if mode in ("Deauthorize", "Deauthorized"):
            self.tariff_refused[key] = True
            if self.faults.on("tariff_failed_energy_delivered"):
                return
            evse = self.evs.get(key)
            if evse is not None:
                evse.energy_transfer = False
                evse.power_path_closed = False
            if self.transactions.get(key) is not None:
                await self._tx_update(key, "ChargingStateChanged", "SuspendedEVSE")
            return
        # UseDefaultTariff runs the session on the default tariff; CentralCost leaves the cost to the CSMS.
        self.tariff_central_cost[key] = mode == "CentralCost"

    def _take_driver_tariff(self, key: tuple[int, int], token: str, tariff: dict) -> None:
        """A driver-specific tariff arrives with the authorization that accepts the token (I08, I09)."""
        tariff_id = tariff.get("tariffId")
        if not tariff_id or self.faults.on("driver_tariff_ignored"):
            return
        stored = dict(tariff, evseId=key[0])
        self.driver_tariffs.setdefault(key[0], {})[tariff_id] = {"tariff": stored, "idTokens": [token]}
        self.events.append(f"driver tariff {tariff_id} taken for {token}")

    def _start_limit_loop(self, key: tuple[int, int]) -> None:
        if any(not task.done() and task.get_name() == f"cp-limits-{key[0]}-{key[1]}" for task in self._tasks):
            return
        self._spawn(self._limit_loop(key), name=f"cp-limits-{key[0]}-{key[1]}")

    async def _limit_loop(self, key: tuple[int, int]) -> None:
        """Watch the limits the CSMS put on the transaction (E10, E11, E12)."""
        while self.transactions.get(key) is not None:
            await asyncio.sleep(0.5)
            transaction = self.transactions.get(key)
            if transaction is None:
                return
            limit = transaction.transaction_limit or {}
            if not limit:
                continue
            started = getattr(transaction, "started_monotonic", None)
            if started is None:
                continue
            elapsed = time.monotonic() - started
            reached: tuple[str, str] | None = None
            max_time = limit.get("maxTime")
            max_energy = limit.get("maxEnergy")
            max_cost = limit.get("maxCost")
            if max_time is not None and elapsed >= float(max_time):
                reached = ("TimeLimitReached", "TimeLimit")
            elif max_energy is not None and transaction.energy_wh >= float(max_energy):
                reached = ("EnergyLimitReached", "EnergyLimit")
            elif max_cost is not None:
                await self._check_cost_limit(key)
                if self.transactions.get(key) is not None:
                    state = self.cost_state.get(key)
                    tariff = self._tariff_in_force(transaction.evse_id)
                    if (
                        state is not None
                        and tariff is not None
                        and self._authorized_spend(state, tariff) >= float(max_cost)
                        and transaction.id_token
                        and str(transaction.id_token).startswith("PAY-")
                    ):
                        reached = ("CostLimitReached", "CostLimit")
            if reached is None:
                continue
            if self.faults.on("transaction_limit_not_enforced"):
                continue
            evse = self.evs.get(key)
            if evse is not None:
                evse.energy_transfer = False
            if self.transactions.get(key) is None:
                return
            await self._tx_update(key, reached[0], "SuspendedEVSE")
            return

    async def _deauthorize(self, key: tuple[int, int]) -> None:
        """The CSMS called the token invalid: end the transaction."""
        if any(self.faults.on(name) for name in KEEP_RUNNING_FAULTS):
            return
        transaction = self.transactions.get(key)
        if transaction is None or getattr(transaction, "deauthorized", False):
            return
        transaction.deauthorized = True
        await self._tx_stop(key, "Deauthorized", "DeAuthorized", charging_state="EVConnected")

    async def _suspend_after_invalid(self, key: tuple[int, int]) -> None:
        """StopTxOnInvalidId is false: stop the energy flow, keep the transaction."""
        if any(self.faults.on(name) for name in KEEP_RUNNING_FAULTS):
            return
        transaction = self.transactions.get(key)
        if transaction is None or getattr(transaction, "deauthorized", False):
            return
        transaction.deauthorized = True
        # Part 6 asks for triggerReason ChargingStateChanged on the event that suspends the
        # transaction (TC_C_17_CS step 5, unchanged between Edition 3 and Edition 4): the state
        # change is what is being reported, not a deauthorization, which is the ending event's
        # trigger.
        await self._tx_update(key, "ChargingStateChanged", "SuspendedEVSE")

    async def master_pass_stop(self, token: str, evse_id: int | None = None) -> None:
        """The master pass ends transactions: one EVSE, or all of them without a UI."""
        if self.faults.on("master_pass_no_stop"):
            return
        if self.faults.on("master_pass_stops_all_evse"):
            evse_id = None
        reason = "Local" if self.faults.on("master_pass_wrong_reason") else "MasterPass"
        keys = [key for key in self.transactions if evse_id is None or key[0] == evse_id]
        for key in keys:
            # The event names the token that ended the transaction (C16.FR.03).
            await self._tx_stop(key, "StopAuthorized", reason, charging_state="EVConnected", id_token=token)

    async def stop_local(
        self, token: str | None = None, evse_id: int | None = None, connector_id: int | None = None
    ) -> None:
        """A local stop: the same idToken presented again, or a stop button."""
        key = self._key(evse_id, connector_id)
        if self.transactions.get(key) is None:
            return
        await self._tx_stop(key, "StopAuthorized", "Local", charging_state="EVConnected")

    # ------------------------------------------------------ inbound (CSMS->CP)
    #: While the boot is Pending the CSMS may still read and write configuration.
    PENDING_ALLOWED = frozenset(
        {
            "GetVariables",
            "SetVariables",
            "GetBaseReport",
            "GetReport",
            "SetNetworkProfile",
            "GetLocalListVersion",
            "SendLocalList",
            "ClearCache",
            "GetInstalledCertificateIds",
            "InstallCertificate",
            "DeleteCertificate",
            "CertificateSigned",
            "TriggerMessage",
            "GetLog",
        }
    )

    def _checked(self, action: str, handler):
        """Wrap a handler so a request that is not the document's message is refused.

        A station answers FormationViolation to a request that does not match the message
        schema, and that is the only answer that tells the CSMS its message was wrong
        rather than the request being unacceptable in itself.
        """

        if not self.validates_inbound_payloads:
            return handler

        async def checked(call: rpc.Call) -> dict:
            # The handler keeps its own registration guard, and one that answers a request
            # while the boot is Pending answers before the guard, as the document asks.
            errors = self.schemas.validate(f"{action}Request", call.payload or {})
            if errors:
                raise rpc.CallErrorResponse("FormationViolation", "; ".join(errors[:3]))
            return await handler(call)

        return checked

    def _guard(self, action: str) -> None:
        """Refuse what a station may not answer until the CSMS accepted the boot.

        Rejected means "send nothing but BootNotification", and every request is
        answered SecurityError.  Pending means "no operational traffic", but the
        CSMS may still read and write configuration (TC_B_02_CS).
        """
        status = self.registration_status
        if action == "GetTransactionStatus":
            # A station answers this at any time, including during a reboot.
            return
        if status == "Accepted":
            return
        if status == "Pending" and action in self.PENDING_ALLOWED:
            return
        if self.faults.on("no_security_error"):
            return
        if self.faults.on("rejected_boot_disconnects"):
            # Used by TC_B_30_CS's Edition 4 proof: Edition 4 makes the CSMS's request
            # conditional on the station not disconnecting, so a station that drops the
            # connection after a Rejected boot is behaving as the document allows.
            self._spawn(self.disconnect("boot rejected"), name="cp-rejected-boot-disconnect")
            raise rpc.CallErrorResponse("GenericError", "closing the connection")
        raise rpc.CallErrorResponse("SecurityError", "Charging station is not registered")

    async def _serve_custom_trigger(self, name: str) -> None:
        """Answer a custom trigger with the report it names (F03)."""
        await self._send(
            "NotifyEvent",
            {
                "generatedAt": utc_now(),
                "seqNo": 0,
                "tbc": False,
                "eventData": [
                    {
                        "eventId": self._next_event_id(),
                        "timestamp": utc_now(),
                        "trigger": "Delta",
                        "eventNotificationType": "HardWiredNotification",
                        "actualValue": name,
                        "component": {"name": "CustomizationCtrlr"},
                        "variable": {"name": "CustomTriggers"},
                    }
                ],
            },
        )

    async def _on_trigger_message(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        requested = call.payload.get("requestedMessage")
        supported = {
            "Heartbeat",
            "StatusNotification",
            "BootNotification",
            "MeterValues",
            "TransactionEvent",
            "LogStatusNotification",
            "FirmwareStatusNotification",
            "SignChargingStationCertificate",
            "SignV2GCertificate",
            # ISO 15118-20 renews a separate V2G certificate (OCPP 2.1, errata 2026-11).
            "SignV2G20Certificate",
        }
        if requested == "CustomTrigger":
            # A custom trigger the station reported is served; one it never reported is not (F03).
            offered = self.device_model.get_value("CustomizationCtrlr", "CustomTriggers", "")
            wanted = call.payload.get("customTrigger")
            if not wanted or wanted not in [item.strip() for item in offered.split(",") if item.strip()]:
                if self.faults.on("custom_trigger_unknown_accepted"):
                    return {"status": "Accepted"}
                return {"status": "NotImplemented"}
            if not self.faults.on("custom_trigger_not_served"):
                self._spawn(self._serve_custom_trigger(str(wanted)), name="cp-custom-trigger")
            return {"status": "Accepted"}
        if requested not in supported:
            if self.faults.on("trigger_unknown_accepted") or self.faults.on("trigger_not_implemented_accepted"):
                return {"status": "Accepted"}
            return {"status": "NotImplemented"}
        evse = call.payload.get("evse") or {}
        evse_id = evse.get("id")
        connector_id = evse.get("connectorId")
        evse_specific = requested in ("MeterValues", "TransactionEvent", "StatusNotification")
        if evse_id is not None and not evse_specific:
            evse_id = None
        if evse_id is not None and (evse_id, connector_id or 1) not in self.evs:
            return {"status": "Rejected"}
        quiet = {
            "MeterValues": ("trigger_meter_values_ignored", "trigger_meter_values_all_ignored"),
            "TransactionEvent": ("trigger_transaction_event_ignored", "trigger_transaction_event_all_ignored"),
            "LogStatusNotification": ("trigger_log_status_ignored",),
            "FirmwareStatusNotification": ("trigger_firmware_evse_ignored", "trigger_firmware_idle_ignored"),
            "Heartbeat": ("trigger_heartbeat_ignored",),
            "StatusNotification": ("trigger_status_notification_ignored",),
        }
        if any(self.faults.on(name) for name in quiet.get(requested, ())):
            return {"status": "Accepted"}
        if requested == "Heartbeat":
            if self.faults.on("heartbeat_ignored"):
                return {"status": "Accepted"}
            self._spawn(self.heartbeat(), name="cp-triggered-heartbeat")
            return {"status": "Accepted"}
        if requested == "StatusNotification":
            target = (evse_id or self.cfg.evse_id, connector_id or self.cfg.connector_id)
            status = self.connector_status.get(target, "Available")
            if self.faults.on("trigger_status_notification_stale"):
                status = "Available"
            self._spawn(self.status_notification(target[0], target[1], status), name="cp-triggered-status")
            return {"status": "Accepted"}
        if requested == "BootNotification":
            if self.registration_status == "Accepted" and not (
                self.faults.on("trigger_boot_accepted") or self.faults.on("trigger_boot_accepted_fault")
            ):
                return {"status": "Rejected"}
            self._spawn(self.boot(reason="Triggered"), name="cp-triggered-boot")
            return {"status": "Accepted"}
        if requested == "MeterValues":
            key = self._key(evse_id, connector_id)
            if self.transactions.get(key) is None:
                if self.faults.on("trigger_meter_values_ignored") or self.faults.on("trigger_meter_values_all_ignored"):
                    return {"status": "Accepted"}
                self._spawn(self._send_meter_values_standalone(evse_id), name="cp-triggered-metervalues")
                return {"status": "Accepted"}
            self._spawn(self._triggered_meter_values(key), name="cp-triggered-metervalues")
            return {"status": "Accepted"}
        if requested == "TransactionEvent":
            key = self._key(evse_id, connector_id)
            if self.transactions.get(key) is None:
                return {"status": "Rejected"}
            transaction = self.transactions.get(key)
            meter_values = self._meter_values(transaction, "Trigger") if transaction is not None else None
            self._spawn(
                self._tx_update(key, "Trigger", self._charging_state_now(key), meter_values=meter_values),
                name="cp-triggered-tx",
            )
            return {"status": "Accepted"}
        if requested == "LogStatusNotification":
            if self.faults.on("trigger_log_status_uploading_ignored"):
                self.log_status = "Idle"
            self._spawn(self._send_log_status(), name="cp-triggered-log")
            return {"status": "Accepted"}
        if requested == "FirmwareStatusNotification":
            if self.faults.on("trigger_firmware_downloading_ignored"):
                self.firmware_status = "Idle"
            self._spawn(self._send_firmware_status(), name="cp-triggered-firmware")
            return {"status": "Accepted"}
        self._spawn(self._request_certificate(requested), name="cp-sign-certificate")
        return {"status": "Accepted"}

    async def _triggered_meter_values(self, key: tuple[int, int]) -> None:
        transaction = self.transactions.get(key)
        values = self._meter_values(transaction, "Trigger")
        if not values:
            values = [
                {
                    "timestamp": utc_now(),
                    "sampledValue": [
                        {
                            "value": self._sampled_number(transaction.meter_start) if transaction else self._sampled_number(0.0),
                            "context": "Trigger",
                            "measurand": "Energy.Active.Import.Register",
                            "unitOfMeasure": {"unit": "Wh"},
                        }
                    ],
                }
            ]
        payload = {"evseId": key[0], "meterValue": values}
        if transaction is not None:
            payload["transactionId"] = transaction.transaction_id
        await self._send("MeterValues", payload)

    async def _send_meter_values_standalone(self, evse_id: int | None) -> None:
        payload = {
            "evseId": evse_id or self.cfg.evse_id,
            "meterValue": [
                {
                    "timestamp": utc_now(),
                    "sampledValue": [
                        {
                            "value": self._sampled_number(0.0),
                            "context": "Trigger",
                            "measurand": "Energy.Active.Import.Register",
                            "unitOfMeasure": {"unit": "Wh"},
                        }
                    ],
                }
            ],
        }
        await self._send("MeterValues", payload)

    async def _send_log_status(self) -> None:
        status = "Idle" if self.faults.on("trigger_log_status_uploading_ignored") else self.log_status
        payload = {"status": status, "requestId": getattr(self, "_log_request_id", 1)}
        await self._send("LogStatusNotification", payload)

    async def _send_firmware_status(self) -> None:
        payload: dict = {"status": self.firmware_status}
        request_id = getattr(self, "_firmware_request_id", None)
        if request_id is not None:
            # The schema makes requestId mandatory for a status that belongs to an update,
            # and Edition 4's L_10 asserts the id follows the request that owns the flow.
            payload["requestId"] = request_id
        await self._send("FirmwareStatusNotification", payload)

    async def _on_update_firmware(self, call: rpc.Call) -> dict:
        """UpdateFirmware: the station starts (or restarts) the firmware flow."""
        self._guard(call.action)
        firmware = call.payload.get("firmware") or {}
        if self.faults.on("update_firmware_rejected"):
            return {"status": "Rejected"}
        if (not firmware.get("signingCertificate") or not firmware.get("signature")) and not self.faults.on(
            "firmware_accepts_missing_signature"
        ):
            if self.faults.on("firmware_accepts_missing_signature"):
                pass
            else:
                return {"status": "Rejected"}
        if call.payload.get("requestId") is not None:
            # Recorded before the certificate is judged: the status a refusal produces belongs
            # to this request, and the schema makes requestId mandatory on it.
            self._firmware_request_id = int(call.payload["requestId"])
        if self.faults.on("firmware_bad_certificate") and not (
            self.faults.on("firmware_accepts_bad_certificate") or self.faults.on("firmware_accepts_missing_signature")
        ):
            # Edition 4 (L_05 step 3) requires the security event after the response that
            # refuses the certificate; Edition 3 asked only for the response.
            self._spawn(self._firmware_signing_certificate_refused())
            return {"status": "InvalidCertificate"}
        running = self._firmware_task is not None and not self._firmware_task.done()
        if running:
            if self.faults.on("firmware_claims_cancel_it_cannot_do"):
                return {"status": "AcceptedCanceled"}
            if self.faults.on("firmware_cancel_ignored"):
                return {"status": "Accepted"}
            if self.faults.on("firmware_cannot_cancel"):
                return {"status": "Rejected"}
            self._firmware_task.cancel()
            self._firmware_task = self._spawn(self._firmware_flow(), name="cp-firmware")
            return {"status": "AcceptedCanceled"}
        self._firmware_task = self._spawn(self._firmware_flow(), name="cp-firmware")
        return {"status": "Accepted"}

    def _firmware_plan(self, busy: bool) -> list[str]:
        plan: list[str] = []
        skip_scheduled = self.faults.on("firmware_scheduled_path_broken")
        if not self.faults.on("firmware_skips_download_scheduled") and not skip_scheduled and (
            self.faults.on("firmware_download_scheduled") or (busy and self.faults.on("firmware_waits_for_transaction_download"))
        ):
            plan.append("DownloadScheduled")
        plan.append("Downloading")
        if self.faults.on("firmware_download_failed") and not self.faults.on("firmware_hides_download_failure"):
            plan.append("DownloadFailed")
            return plan
        plan.append("Downloaded")
        if self.faults.on("firmware_stops_after_download"):
            return plan
        if self.faults.on("firmware_invalid_signature") and not self.faults.on("firmware_installs_invalid_signature"):
            plan.append("InvalidSignature")
            return plan
        plan.append("SignatureVerified")
        if not self.faults.on("firmware_skips_install_scheduled") and not skip_scheduled and (
            self.faults.on("firmware_install_scheduled") or (busy and self.faults.on("firmware_waits_for_transaction_install"))
        ):
            plan.append("InstallScheduled")
        plan.append("Installing")
        if self.faults.on("firmware_install_verification_failed"):
            plan.append("InstallVerificationFailed")
            return plan
        no_reboot = self.faults.on("firmware_no_reboot") and not self.faults.on("firmware_reboots_when_it_should_not")
        plan.append("Installed" if no_reboot else "InstallRebooting")
        return plan

    async def _firmware_signing_certificate_refused(self) -> None:
        """What a station sends after refusing an update on its signing certificate.

        The security event is what L_05 Edition 4 requires. The firmware status is what a real
        station reports on the wire as well, and the reference station used to send only the
        event, so a case that expected a status for the refusal was failing a station that was
        modelling the refusal wrongly. FirmwareStatusNotification has no InvalidCertificate in
        its enum - InvalidSignature is the status for a certificate the station will not accept.
        """
        await asyncio.sleep(0.05)
        self.firmware_status = "InvalidSignature"
        await self._send_firmware_status()
        await self.security_event(
            "InvalidFirmwareSigningCertificate", "firmware signing certificate not trusted"
        )

    async def _firmware_unavailable(self) -> bool:
        """Take the connectors out of service for the install; False when a fault suppresses it.

        Edition 4 requires the Unavailable report on every path (L_01 step 9, and step 11
        of the cases that run during a transaction), where Edition 3 only asked about it
        on the scheduled path. The two faults that used to drive it suppress it instead.
        """
        if self.faults.on("firmware_no_unavailable") or self.faults.on("firmware_unavailable_and_schedule_lost"):
            return False
        for evse_id, connector_id in self.cfg.connectors:
            await self.status_notification(evse_id, connector_id, "Unavailable")
        return True

    async def _firmware_flow(self) -> None:
        """Download, verify, install: one FirmwareStatusNotification per step."""
        request_id = getattr(self, "_firmware_request_id", None)
        busy = bool(self.transactions)
        # A transaction is running, so the connector goes out of service before the
        # download is scheduled: that is what L_13 and L_15 assert while it waits.
        unavailable = await self._firmware_unavailable() if busy else False
        plan = self._firmware_plan(busy)
        try:
            await self._firmware_steps(plan, unavailable)
        finally:
            # The id belongs to the update that just ended, so a status triggered with no
            # update ongoing does not carry a stale one. A flow that was cancelled by a
            # second UpdateFirmware must not clear the id that request installed.
            if getattr(self, "_firmware_request_id", None) == request_id:
                self._firmware_request_id = None

    async def _firmware_steps(self, plan: list[str], unavailable: bool) -> None:
        for index, status in enumerate(plan):
            # Downloading waits only when the download itself was scheduled; the
            # installation always waits for the transaction to finish.
            waits = (
                status == "Installing" and self.faults.on("firmware_waits_for_transaction_install")
            ) or (status == "Downloading" and plan[index - 1 : index] == ["DownloadScheduled"])
            if self.faults.on("firmware_downloads_during_transaction") or self.faults.on("firmware_installs_during_transaction"):
                waits = False
            if waits and self.transactions:
                while self.transactions:
                    await asyncio.sleep(0.05)
            if status == "Installing" and not unavailable:
                unavailable = await self._firmware_unavailable()
            if status == "InstallVerificationFailed":
                # Edition 4 (L_08 step 14) has the connector back in service before the
                # failure is reported.
                for evse_id, connector_id in self.cfg.connectors:
                    await self.status_notification(evse_id, connector_id, "Available")
            self.firmware_status = status
            await self._send_firmware_status()
            # A download takes time: the status stays Downloading long enough for
            # a TriggerMessage to report it (TC_F_19_CS).
            await asyncio.sleep(1.0 if status == "Downloading" else 0.05)
            if status in ("DownloadFailed", "InvalidSignature", "InstallVerificationFailed"):
                if status == "InvalidSignature":
                    await self.security_event("InvalidFirmwareSignature", "firmware signature invalid")
                return
        await self.boot(reason="FirmwareUpdate")
        if plan and plan[-1] == "InstallRebooting":
            # Edition 4 (L_01 step 18) has the station report Installed once the reboot is
            # done; Edition 3 stopped at InstallRebooting. Both are on the wire now, so a
            # case of either edition finds what it asserts.
            self.firmware_status = "Installed"
            await self._send_firmware_status()
        await self.security_event("FirmwareUpdated", "firmware installed")
        for evse_id, connector_id in self.cfg.connectors:
            await self.status_notification(evse_id, connector_id, "Available")

    async def _on_request_start_transaction(self, call: rpc.Call) -> dict:
        if self.registration_status == "Pending" and not self.faults.on("pending_accepts_remote_start"):
            # Pending means "not operational yet": the request is refused with a
            # normal CALLRESULT, not with SecurityError (TC_B_02_CS step 12).
            return {"status": "Rejected"}
        self._guard(call.action)
        if self.faults.on("remote_start_with_profile_rejected") and call.payload.get("chargingProfile"):
            return {"status": "Rejected"}
        if self.faults.on("remote_start_with_profile_ignored") and call.payload.get("chargingProfile"):
            # Accepts the request and starts nothing: the defect this case names.
            return {"status": "Accepted"}
        if self.faults.on("remote_start_rejected") or self.faults.on("remote_start_after_cable_ignored"):
            return {"status": "Rejected"}
        if self.faults.on("remote_start_without_authorize_rejected") and not self.device_model.get_bool(
            "AuthCtrlr", "AuthorizeRemoteStart"
        ):
            return {"status": "Rejected"}
        evse_id = call.payload.get("evseId") or self.cfg.evse_id
        key = self._key(evse_id, self.cfg.connector_id)
        if key not in self.evs:
            return {"status": "Rejected"}
        if self.transactions.get(key) is not None:
            return {"status": "Rejected"}
        token = (call.payload.get("idToken") or {}).get("idToken")
        if not self._reservation_allows(key, token):
            return {"status": "Rejected"}
        remote_start_id = call.payload.get("remoteStartId")
        # A station may authorize a remote start it was not asked to authorize. Nothing in the
        # case would see it: with AuthorizeRemoteStart false the case asserted only that the
        # session started, so this is the deviation that proves the negative check is there.
        authorize = self.device_model.get_bool("AuthCtrlr", "AuthorizeRemoteStart") or self.faults.on(
            "remote_start_authorizes_when_not_required"
        )
        if authorize and not self.faults.on("remote_start_skips_authorize"):
            if self.faults.on("remote_start_authorize_async"):
                # Used by TC_F_02_CS's proof: a station may answer the remote start first and
                # authorize afterwards, which is what the case has to wait for rather than
                # reading the Authorize window immediately after the response.
                self._spawn(self._authorize_after_response(key, token), name="cp-remote-authorize")
            else:
                status = await self._authorize(key, token)
                if status != "Accepted":
                    return {"status": "Rejected"}
        else:
            self.auth_state[key] = ("Accepted", token)
        transaction = Transaction(
            transaction_id=f"TX-{uuid.uuid4().hex[:12].upper()}",
            evse_id=key[0],
            connector_id=key[1],
            id_token=token,
            remote_start_id=remote_start_id,
            started_offline=not self.online,
        )
        self.transactions[key] = transaction
        if self.faults.on("remote_start_no_event"):
            return {"status": "Accepted", "transactionId": transaction.transaction_id}
        self._spawn(self._remote_start(key, remote_start_id, token), name="cp-remote-start")
        return {"status": "Accepted", "transactionId": transaction.transaction_id}

    async def _authorize_after_response(self, key: tuple[int, int], token: str) -> None:
        """Authorize a remote start a moment after the station has already answered it."""
        await asyncio.sleep(1.0)
        await self._authorize(key, token)

    async def _remote_start(self, key: tuple[int, int], remote_start_id, token) -> None:
        """Start the session a RequestStartTransaction asked for.

        With the cable already in, that is a session that charges. Without one, a station
        whose TxStartPoint is Authorized starts the transaction on the authorization and
        waits for the EV: the connector stays Available, nothing charges, and a session no
        EV joins ends on TxCtrlr.EVConnectionTimeOut with triggerReason EVConnectTimeout.
        Claiming an EV that is not there would let the station pass a case about a cable
        that never arrives.
        """
        ev = self.evs[key]
        if ev.connected:
            await self.status_notification(key[0], key[1], "Occupied")
        else:
            self._arm_ev_connect_timeout(key)
        transaction = self.transactions.get(key)
        if transaction is None:
            return
        await self._tx_event(
            transaction,
            "Started",
            "Authorized" if self.faults.on("remote_start_wrong_trigger") else "RemoteStart",
            charging_state=self._charging_state_now(key),
            id_token=token,
            remote_start_id=remote_start_id,
        )
        if not ev.connected:
            # The session waits for the cable; plug_in continues it.
            return
        self._start_meter_loop(key)
        self._start_cost_loop(key)
        self._start_limit_loop(key)
        if ev.energy_transfer:
            return
        ev.energy_transfer = True
        ev.power_path_closed = True
        await self._tx_update(key, "ChargingStateChanged", "Charging")

    def _arm_ev_connect_timeout(self, key: tuple[int, int]) -> None:
        """Run the station's own EV connection timer for a session that has no EV yet."""
        previous = self._ev_connect_timeouts.get(key)
        if previous is not None and not previous.done():
            previous.cancel()
        self._ev_connect_timeouts[key] = self._spawn(
            self._ev_connect_timeout_later(key), name="cp-ev-connect-timeout"
        )

    async def _ev_connect_timeout_later(self, key: tuple[int, int]) -> None:
        timeout = self.device_model.get_int("TxCtrlr", "EVConnectionTimeOut", 30)
        try:
            await asyncio.sleep(max(0, timeout))
        except asyncio.CancelledError:
            return
        if self.evs[key].connected:
            return
        await self.ev_connect_timeout(key[0], key[1])

    def _cancel_ev_connect_timeout(self, key: tuple[int, int]) -> None:
        task = self._ev_connect_timeouts.pop(key, None)
        if task is not None and not task.done():
            task.cancel()

    async def _on_request_stop_transaction(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        transaction_id = call.payload.get("transactionId")
        key = next(
            (k for k, tx in self.transactions.items() if transaction_id in (None, tx.transaction_id)), None
        )
        if key is None:
            if self.faults.on("unknown_remote_stop_accepted"):
                return {"status": "Accepted"}
            return {"status": "Rejected"}
        if self.faults.on("remote_stop_ignored") or self.faults.on("authorized_remote_stop_ignored"):
            return {"status": "Rejected"}
        if self.faults.on("remote_stop_keeps_running"):
            return {"status": "Accepted"}
        stopped_reason = "Local" if self.faults.on("remote_stop_wrong_reason") else "Remote"
        self._spawn(self._remote_stop(key, stopped_reason), name="cp-remote-stop")
        return {"status": "Accepted"}

    async def _remote_stop(self, key: tuple[int, int], stopped_reason: str) -> None:
        if self.transactions.get(key) is None:
            return
        await self._tx_stop(key, "RemoteStop", stopped_reason, charging_state="EVConnected")

    async def _on_unlock_connector(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        if self.faults.on("unlock_not_supported"):
            return {"status": "NotSupported"}
        if self.faults.on("unlock_idle_refused") or self.faults.on("unlock_without_cable_refused"):
            return {"status": "Rejected"}
        if self.faults.on("unlock_unknown_connector_accepted"):
            return {"status": "Unlocked"}
        connector_id = call.payload.get("connectorId")
        evse_id = call.payload.get("evseId") or self.cfg.evse_id
        if connector_id is not None and not any(c == connector_id for (_e, c) in self.cfg.connectors):
            return {"status": "UnknownConnector"}
        if self.transactions.get(self._key(evse_id, connector_id)) is not None and not self.faults.on(
            "unlock_while_charging_allowed"
        ):
            return {"status": "OngoingAuthorizedTransaction"}
        if self.faults.on("unlock_on_ev_side_disconnect_ignored") or self.faults.on("no_unlock_keeps_connector"):
            return {"status": "Unlocked"}
        return {"status": "Unlocked"}

    async def _on_reset(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        reset_type = call.payload.get("type")
        evse_id = call.payload.get("evseId")
        if evse_id is not None:
            if not self.cfg.evse_reset_supported and not (
                self.faults.on("evse_reset_unsupported_but_accepted")
                or self.faults.on("evse_reset_unsupported_but_scheduled")
            ):
                return {"status": "Rejected"}
            if self.faults.on("reset_evse_rejected"):
                return {"status": "Rejected"}
            return await self._reset_evse(evse_id, reset_type)
        if self.faults.on("reset_no_reboot"):
            return {"status": "Accepted"}
        active = list(self.transactions)
        if reset_type == "ImmediateAndResume":
            if (self.cfg.tx_resumption_timeout or 0) <= 0 and not self.faults.on(
                "resumption_unsupported_but_accepted"
            ):
                return {"status": "Rejected"}
            if self.faults.on("resumption_ends_transaction"):
                for key in active:
                    await self._tx_stop(key, "ResetCommand", "ImmediateReset", charging_state="EVConnected")
                self._spawn(self._reboot("RemoteReset"), name="cp-reset")
                return {"status": "Accepted"}
            for key in active:
                transaction = self.transactions.get(key)
                if transaction is not None:
                    transaction.charging_state = "SuspendedEVSE"
            self._spawn(self._reboot_and_resume(active), name="cp-reset-resume")
            return {"status": "Accepted"}
        if self.faults.on("reset_on_idle_immediate"):
            reset_type = "Immediate"
        if reset_type == "OnIdle" and active:
            self._spawn(self._reboot_when_idle("ScheduledReset"), name="cp-reset-on-idle")
            return {"status": "Scheduled"}
        if reset_type == "Immediate" and active and not self.faults.on("reset_skips_transaction_end"):
            for key in active:
                await self._tx_stop(key, "ResetCommand", "ImmediateReset", charging_state="EVConnected")
        self._spawn(self._reboot("RemoteReset"), name="cp-reset")
        return {"status": "Accepted"}

    async def _reset_evse(self, evse_id: int, reset_type: str | None) -> dict:
        keys = [(evse_id, connector) for (evse, connector) in self.cfg.connectors if evse == evse_id]
        if not keys:
            return {"status": "Rejected"}
        if self.faults.on("evse_reset_unsupported_but_scheduled"):
            return {"status": "Scheduled"}
        if self.faults.on("reset_evse_immediate"):
            reset_type = "Immediate"
        active = [key for key in keys if self.transactions.get(key) is not None]
        if reset_type == "Immediate" and active and self.faults.on("reset_evse_skips_transaction_end"):
            return {"status": "Accepted"}
        if reset_type == "Immediate" and active:
            for key in active:
                await self._tx_stop(key, "ResetCommand", "ImmediateReset", charging_state="EVConnected")
            await self._restart_evse(evse_id, keys)
            return {"status": "Accepted"}
        if reset_type == "OnIdle" and active:
            self._spawn(self._reset_evse_when_idle(evse_id, keys), name="cp-reset-evse")
            return {"status": "Scheduled"}
        await self._restart_evse(evse_id, keys)
        return {"status": "Accepted"}

    async def _reset_evse_when_idle(self, evse_id: int, keys: list[tuple[int, int]]) -> None:
        while any(self.transactions.get(key) is not None for key in keys):
            await asyncio.sleep(0.02)
        await self._restart_evse(evse_id, keys)

    async def _restart_evse(self, evse_id: int, keys: list[tuple[int, int]]) -> None:
        for key in keys:
            state = self.evs[key]
            state.parked = False
            state.connected = False
            state.power_path_closed = False
            state.energy_transfer = False
            state.suspended_ev = False
            state.suspended_evse = False
        for key in keys:
            await self.status_notification(key[0], key[1], "Available")

    async def _reboot_when_idle(self, reason: str) -> None:
        while self.transactions:
            await asyncio.sleep(0.02)
            if self.faults.on("reset_ignores_second_transaction") and len(self.transactions) == 1:
                break
        await self._reboot(reason)

    async def _reboot(self, reason: str = "RemoteReset") -> None:
        if self.faults.on("reset_no_reboot"):
            return
        self.registration_status = None
        self._forget_local_list_on_reboot()
        self._forget_monitors_on_reboot()
        await asyncio.sleep(0.05)
        try:
            await self._reconnect(boot_reason=reason)
            await self._report_statuses_after_reboot()
        except Exception as exc:  # noqa: BLE001
            self.errors.append(f"reconnect after reset failed: {exc!r}")

    # ------------------------------------------------------------------ monitoring
    async def _on_get_monitoring_report(self, call: rpc.Call) -> dict:
        """Answer a report request and send what it asked for (N02)."""
        self._guard(call.action)
        payload = call.payload or {}
        request_id = payload.get("requestId")
        criteria = list(payload.get("monitoringCriteria") or [])
        if criteria and not self.faults.on("monitoring_report_unknown_criteria_accepted"):
            supported = set(self.cfg.monitoring_criteria_supported)
            if any(value not in supported for value in criteria):
                # A criterion the station does not know is answered NotSupported (N02.FR.02).
                return {"status": "NotSupported", "statusInfo": {"reasonCode": "InvalidValue"}}
        component_variables = payload.get("componentVariable")
        if component_variables and self.faults.on("monitoring_report_ignores_component_filter"):
            component_variables = None
        chosen = self.monitors.select(payload.get("monitoringCriteria"), component_variables)
        if self.faults.on("target_delta_monitor_not_reported"):
            chosen = [monitor for monitor in chosen if not monitor.type.startswith("TargetDelta")]
        if self.faults.on("monitoring_report_ignores_criteria") and payload.get("monitoringCriteria"):
            chosen = sorted(self.monitors.monitors.values(), key=lambda monitor: monitor.id)
        if (
            self.faults.on("report_all_drops_monitors")
            and not payload.get("monitoringCriteria")
            and not payload.get("componentVariable")
        ):
            chosen = [monitor for monitor in chosen if monitor.component.name != "EVSE"]
        if not chosen:
            if self.faults.on("empty_monitoring_report_reported"):
                self._spawn(self._send_monitoring_report(request_id, []), name="cp-monitoring-report")
                return {"status": "Accepted"}
            return {"status": "EmptyResultSet", "statusInfo": {"reasonCode": "NotFound"}}
        self._spawn(self._send_monitoring_report(request_id, chosen), name="cp-monitoring-report")
        return {"status": "Accepted"}

    async def _send_monitoring_report(self, request_id, chosen) -> None:
        chunk = 4
        pages = [chosen[index : index + chunk] for index in range(0, len(chosen), chunk)] or [[]]
        for index, page in enumerate(pages):
            await self._send(
                "NotifyMonitoringReport",
                {
                    "requestId": request_id,
                    "seqNo": index,
                    "generatedAt": utc_now(),
                    "tbc": index + 1 < len(pages),
                    "monitor": [monitor.to_json() for monitor in page],
                },
            )

    async def _on_set_variable_monitoring(self, call: rpc.Call) -> dict:
        """Install, modify or replace monitors (N04)."""
        self._guard(call.action)
        results = []
        for index, data in enumerate((call.payload or {}).get("setMonitoringData") or []):
            if index > 0 and self.faults.on("set_monitor_second_element_fails"):
                component_json = (data or {}).get("component") or {}
                results.append(
                    {
                        "component": component_json,
                        "variable": {"name": ((data or {}).get("variable") or {}).get("name") or ""},
                        "type": (data or {}).get("type"),
                        "severity": (data or {}).get("severity"),
                        "status": "Rejected",
                        "statusInfo": {"reasonCode": "NotSupported"},
                    }
                )
                continue
            if index > 0 and self.faults.on("set_monitor_second_severity_duplicate"):
                component_json = (data or {}).get("component") or {}
                results.append(
                    {
                        "component": component_json,
                        "variable": {"name": ((data or {}).get("variable") or {}).get("name") or ""},
                        "type": (data or {}).get("type"),
                        "severity": (data or {}).get("severity"),
                        "status": "Duplicate",
                        "statusInfo": {"reasonCode": "InvalidValue"},
                    }
                )
                continue
            results.append(self._apply_monitor(data or {}))
        return {"setMonitoringResult": results}

    def _apply_monitor(self, data: dict) -> dict:
        """One setMonitoringData element, answered the way N04 asks for."""
        component_json = data.get("component") or {}
        component = _component_from_json(component_json)
        variable = (data.get("variable") or {}).get("name") or ""
        type_ = data.get("type")
        severity = data.get("severity")
        value = data.get("value")
        result: dict = {
            "component": component_json,
            "variable": {"name": variable},
            "type": type_,
            "severity": severity,
        }

        def refuse(status: str, reason: str) -> dict:
            result.update({"status": status, "statusInfo": {"reasonCode": reason}})
            return result

        if not self.device_model.component_known(component):
            if not self.faults.on("unknown_component_accepted"):
                return refuse("UnknownComponent", "UnknownEVSE" if component.evse_id is not None else "NotFound")
            monitor = self.monitors.add(component, variable, type_, value, severity=severity)
            result["id"] = monitor.id
            result["status"] = "Accepted"
            return result
        if self.faults.on("periodic_monitor_rejected") and (data or {}).get("type") in (
            "Periodic",
            "PeriodicClockAligned",
        ):
            return refuse("Rejected", "NotSupported")
        entry = self.device_model.find(component, variable)
        if entry is None:
            if not self.faults.on("unknown_variable_accepted"):
                return refuse("UnknownVariable", "NotFound")
            monitor = self.monitors.add(component, variable, type_, value, severity=severity)
            result["id"] = monitor.id
            result["status"] = "Accepted"
            return result
        if not entry.supports_monitoring:
            return refuse("Rejected", "NotSupported")
        # A delta monitor works on any value: it reports that the value changed. Only the
        # comparison types need a number (N04).
        threshold_types = (
            "UpperThreshold",
            "LowerThreshold",
            "TargetDeltaAbsolute",
            "TargetDeltaRelative",
        )
        if type_ in threshold_types and entry.actual():
            try:
                float(entry.actual())
            except (TypeError, ValueError):
                if self.faults.on("threshold_on_non_numeric_accepted"):
                    monitor = self.monitors.add(component, variable, type_, value, severity=severity)
                    result["id"] = monitor.id
                    result["status"] = "Accepted"
                    return result
                # The monitor type asks for a comparison the variable cannot take part in (N04).
                return refuse("UnsupportedMonitorType", "InvalidValue")
        if type_ == "Delta" and isinstance(value, (int, float)) and value <= 0 and not self.faults.on(
            "negative_delta_accepted"
        ) and not self.faults.on("mixed_elements_all_accepted"):
            return refuse("Rejected", "ValuePositiveOnly")
        if (
            type_ in ("UpperThreshold", "LowerThreshold")
            and entry.max_limit is not None
            and isinstance(value, (int, float))
            and value > entry.max_limit
            and not self.faults.on("threshold_above_max_accepted")
        ):
            return refuse("Rejected", "ValueOutOfRange")
        monitor_id = data.get("id")
        if monitor_id is not None:
            existing = self.monitors.monitors.get(monitor_id)
            if existing is None:
                return refuse("Rejected", "NotFound")
            if (existing.component != component or existing.variable != variable) and not self.faults.on(
                "monitor_moved_to_other_variable"
            ):
                # An id names one monitor on one variable; it cannot be moved (N39).
                return refuse("Rejected", "InvalidValue")
            existing.component = component
            existing.variable = variable
            existing.type = type_
            if not self.faults.on("monitor_replace_ignored"):
                existing.severity = severity
            existing.value = value
            result["id"] = monitor_id
            result["status"] = "Accepted"
            if not (data or {}).get("periodicEventStream"):
                # The CSMS re-set the monitor without a stream, so the stream goes away and the
                # monitor reports its values the ordinary way again (Errata 2026-11 6.2.54, p749).
                if self.streams.get(monitor_id) is not None:
                    self.streams[monitor_id].pop("open", None)
                    self._spawn(self._close_stream(monitor_id), name="cp-stream-close")
            if not self.faults.on("modified_threshold_not_checked"):
                self._spawn(self._check_monitor_now(existing), name="cp-monitor-check")
            return result
        for monitor in self.monitors.monitors.values():
            if (
                monitor.component == component
                and monitor.variable == variable
                and monitor.type == type_
                and monitor.severity == severity
                and not self.faults.on("duplicate_monitor_accepted")
            ):
                return refuse("Duplicate", "InvalidValue")
        monitor = self.monitors.add(component, variable, type_, value, severity=severity)
        stream = (data or {}).get("periodicEventStream")
        if stream:
            # A periodic monitor can carry its values in a stream of its own (N08).
            self.streams[monitor.id] = {
                "interval": int(stream.get("interval") or 0),
                "values": int(stream.get("values") or 0),
            }
            if not self.faults.on("periodic_event_stream_not_opened"):
                self._spawn(self._open_stream(monitor.id), name="cp-stream-open")
        if type_ == "Periodic":
            self._spawn(self._periodic_monitor(monitor), name="cp-periodic-monitor")
        if self.faults.on("set_monitor_not_installed"):
            self.monitors.remove(monitor.id)
        result["id"] = monitor.id
        result["status"] = "Accepted"
        return result

    async def _open_stream(self, monitor_id: int) -> None:
        """Open the stream that carries a periodic monitor's values (N08.FR.01)."""
        stream = self.streams.get(monitor_id) or {}
        response = await self._send(
            "OpenPeriodicEventStream",
            {
                "constantStreamData": {
                    "id": monitor_id,
                    "variableMonitoringId": monitor_id,
                    "params": {
                        "interval": stream.get("interval", 0),
                        "values": stream.get("values", 0),
                    },
                }
            },
        )
        if (response or {}).get("status") == "Accepted" and stream.get("interval"):
            # The values travel in the stream now, so the monitor stops reporting them as
            # periodic events; a rejected open leaves it reporting them the ordinary way
            # (Errata 2026-11 6.2.54-6.2.55, pages 749-754).
            stream["open"] = True
            self._spawn(self._stream_ticker(monitor_id), name=f"cp-stream-{monitor_id}")

    async def _stream_ticker(self, monitor_id: int) -> None:
        """Send the stream's values every interval, until the stream is closed (N14.FR.03)."""
        while True:
            stream = self.streams.get(monitor_id)
            if not stream or not stream.get("interval"):
                return
            await asyncio.sleep(float(stream["interval"]))
            if monitor_id not in self.streams:
                return
            if self.faults.on("periodic_stream_never_sent"):
                continue
            monitor = self.monitors.monitors.get(monitor_id)
            sample = None
            if monitor is not None:
                entry = self.device_model.find(monitor.component, monitor.variable)
                if entry is not None:
                    sample = entry.actual()
            # NotifyPeriodicEventStreamType: the stream's id, how many samples are still
            # queued, the time the offsets are measured from, and the elements themselves.
            # Each element is a t (seconds after basetime) and a v, the value as a string.
            # The old payload nested a per-monitor object under data and used baseline and
            # timestamp, none of which the document has.
            await self._send(
                "NotifyPeriodicEventStream",
                {
                    "id": monitor_id,
                    "pending": 0,
                    "basetime": utc_now(),
                    "data": [{"t": 0, "v": "" if sample is None else str(sample)}],
                },
            )

    async def _close_stream(self, monitor_id: int) -> None:
        """Close the stream when the monitor behind it goes away (N08.FR.02)."""
        if self.streams.pop(monitor_id, None) is None:
            return
        if self.faults.on("periodic_event_stream_not_closed"):
            return
        await self._send("ClosePeriodicEventStream", {"id": monitor_id})

    def _signal_curve_installed(self) -> bool:
        """Is there a local frequency profile that carries a signal to follow (Q08.FR.11)?"""
        for profile in self.charging_profiles.values():
            periods = (self._profile_schedule(profile) or {}).get("chargingSchedulePeriod") or []
            for period in periods:
                if (period.get("operationMode") or "") != "LocalFrequency":
                    continue
                if period.get("v2xSignalWattCurve"):
                    return True
        return False

    async def _on_afrr_signal(self, call: rpc.Call) -> dict:
        """The CSMS asks the station to follow a frequency signal (Q08.FR.11).

        The signal is only something the EV can follow through a curve the profile carries,
        so a station with no such profile refuses it instead of pretending to act on it.
        """
        self._guard(call.action)
        if not self._signal_curve_installed() and not self.faults.on("afrr_signal_accepted_without_curve"):
            return {"status": "Rejected", "statusInfo": {"reasonCode": "NoSignalWattCurve"}}
        return {"status": "Accepted"}

    async def _on_adjust_periodic_event_stream(self, call: rpc.Call) -> dict:
        """The CSMS changes the interval a stream is sent at (N15.FR.01)."""
        self._guard(call.action)
        stream_id = (call.payload or {}).get("id")
        if self.faults.on("adjust_stream_rejected"):
            return {"status": "Rejected", "statusInfo": {"reasonCode": "NotSupported"}}
        stream = self.streams.get(stream_id)
        if stream is None:
            return {"status": "NotFound"}
        params = ((call.payload or {}).get("params") or {})
        if params.get("interval") is not None and not self.faults.on("adjust_stream_interval_ignored"):
            stream["interval"] = int(params["interval"])
        if params.get("values") is not None:
            stream["values"] = int(params["values"])
        return {"status": "Accepted"}

    async def _on_clear_monitoring(self, call: rpc.Call) -> dict:
        """Remove monitors by id (N06). A hard-wired monitor is not the CSMS's to remove."""
        self._guard(call.action)
        results = []
        for monitor_id in (call.payload or {}).get("id") or []:
            monitor = self.monitors.remove(monitor_id)
            if monitor is None:
                status = "Accepted" if self.faults.on("clear_unknown_monitor_accepted") else "NotFound"
                results.append({"status": status, "id": monitor_id})
                continue
            if self.faults.on("clear_monitoring_ignored"):
                self.monitors.monitors[monitor.id] = monitor
                results.append({"status": "Accepted", "id": monitor_id})
                continue
            if monitor.config == "HardWired" and not self.faults.on("clear_monitoring_removes_hardwired"):
                self.monitors.monitors[monitor.id] = monitor
                results.append({"status": "Rejected", "id": monitor_id, "statusInfo": {"reasonCode": "NotSupported"}})
                continue
            if self.faults.on("cleared_monitor_still_alerts"):
                self.monitors.monitors[monitor.id] = monitor
            results.append({"status": "Accepted", "id": monitor_id})
            await self._close_stream(monitor_id)
        return {"clearMonitoringResult": results}

    async def _on_clear_variable_monitoring(self, call: rpc.Call) -> dict:
        """Remove monitors by id (N06); the document's name for the action."""
        return await self._on_clear_monitoring(call)

    async def _on_set_monitoring_base(self, call: rpc.Call) -> dict:
        """Select a monitoring base; the monitors outside it are removed (N03.FR.05)."""
        self._guard(call.action)
        base = (call.payload or {}).get("monitoringBase")
        if base not in self.cfg.monitoring_bases_supported and not self.faults.on(
            "monitoring_base_unknown_accepted"
        ):
            # An unknown base type is a parameter the station cannot support (N03.FR.02).
            return {"status": "NotSupported", "statusInfo": {"reasonCode": "InvalidValue"}}
        if base == "All" and self.faults.on("monitoring_base_all_rejected"):
            return {"status": "Rejected", "statusInfo": {"reasonCode": "NotSupported"}}
        if self.faults.on("monitoring_base_keeps_custom"):
            self.monitors.base = base
        else:
            self.monitors.apply_base(base, self.faults.on)
        self.device_model.set_value("MonitoringCtrlr", "ActiveMonitoringBase", base)
        return {"status": "Accepted"}

    async def _on_set_monitoring_level(self, call: rpc.Call) -> dict:
        """Set the level above which an event is reported (N05)."""
        self._guard(call.action)
        severity = (call.payload or {}).get("severity")
        if self.faults.on("monitoring_level_out_of_range_accepted"):
            self.monitors.level = severity if isinstance(severity, int) else 0
            return {"status": "Accepted"}
        if not isinstance(severity, int) or isinstance(severity, bool):
            return {"status": "Rejected", "statusInfo": {"reasonCode": "FormatViolation"}}
        if severity > 9:
            return {"status": "Rejected", "statusInfo": {"reasonCode": "ValueTooHigh"}}
        if severity < 0:
            return {"status": "Rejected", "statusInfo": {"reasonCode": "ValueTooLow"}}
        self.monitors.level = severity
        return {"status": "Accepted"}

    async def set_evse_power(self, evse_id: int, power: float) -> None:
        """The EVSE starts or stops delivering power; a Power monitor watches this."""
        await self._set_evse_power(evse_id, power)

    async def _set_evse_power(self, evse_id: int, power: float) -> None:
        """The EVSE delivers power or it does not; a Power monitor watches that."""
        previous = self.evse_power.get(evse_id, 0.0)
        if previous == power:
            return
        self.evse_power[evse_id] = power
        await self.check_monitors(Component("EVSE", evse_id), "Power", power, previous)

    # -------------------------------------------------------------- monitor events
    def _variable_value(self, component: Component, variable: str):
        """The value a monitored variable has right now, as the station holds it."""
        if variable == "AvailabilityState":
            if component.name == "Connector":
                return self.connector_status.get((component.evse_id, component.connector_id))
            if component.name == "EVSE":
                keys = self._evse_keys(component.evse_id) if component.evse_id is not None else []
                statuses = {self.connector_status.get(key) for key in keys}
                if statuses & {"Unavailable", "Faulted"}:
                    return "Unavailable"
                if statuses & {"Occupied", "Charging", "SuspendedEV", "SuspendedEVSE"}:
                    return "Occupied"
                if statuses & {"Reserved"}:
                    return "Reserved"
                return "Available"
            if component.name == "ChargingStation":
                return self.device_model.get_value("ChargingStation", "AvailabilityState", "Available")
        if variable == "Power" and component.name == "EVSE" and component.evse_id is not None:
            return self.evse_power.get(component.evse_id, 0.0)
        return None

    @staticmethod
    def _as_float(value) -> float | None:
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _monitor_fires(self, monitor, new_value, previous_value) -> bool:
        """Whether this monitor is triggered by the change it just saw (N07.FR.01 to N07.FR.06)."""
        new_number = self._as_float(new_value)
        if monitor.type == "UpperThreshold":
            return new_number is not None and new_number > float(monitor.value)
        if monitor.type == "LowerThreshold":
            return new_number is not None and new_number < float(monitor.value)
        if monitor.type == "Delta":
            old_number = self._as_float(previous_value)
            if new_number is not None and old_number is not None:
                return abs(new_number - old_number) >= float(monitor.value)
            return new_value != previous_value
        return False

    async def _raise_monitor_event(self, monitor, value) -> None:
        # A threshold monitor alerts, a delta monitor reports the change, a periodic
        # monitor reports on its interval (N07.FR.01, N07.FR.06, N08.FR.05).
        trigger = {"Delta": "Delta", "Periodic": "Periodic", "PeriodicClockAligned": "Periodic"}.get(
            monitor.type, "Alerting"
        )
        await self.notify_event(
            monitor.component.evse_id,
            monitor.component.connector_id,
            monitor.component.name,
            monitor.variable,
            str(value),
            trigger=trigger,
            monitoring_id=monitor.id,
            severity=monitor.severity,
        )

    async def check_monitors(self, component: Component, variable: str, new_value, previous_value) -> None:
        """Evaluate the monitors on a variable that just changed."""
        if self.faults.on("variable_monitor_not_checked_on_set"):
            return
        if self.faults.on("threshold_event_not_raised"):
            return
        for monitor in self.monitors.for_variable(component, variable):
            if monitor.type in ("Delta", "Periodic", "PeriodicClockAligned") and self.faults.on(
                "delta_event_not_raised"
            ):
                continue
            if monitor.type == "Delta" and self.faults.on("non_numeric_delta_ignored"):
                if not isinstance(new_value, (int, float)) or not isinstance(previous_value, (int, float)):
                    continue
            if self._monitor_fires(monitor, new_value, previous_value):
                await self._raise_monitor_event(monitor, new_value)

    async def _periodic_monitor(self, monitor) -> None:
        """A Periodic monitor reports the value it watches every interval (N08.FR.05)."""
        interval = float(monitor.value or 1)
        if self.faults.on("periodic_monitor_never_fires"):
            return
        while self.monitors.monitors.get(monitor.id) is monitor:
            await asyncio.sleep(min(max(interval, 0.2), 3600))
            if self.monitors.monitors.get(monitor.id) is not monitor:
                return
            if (self.streams.get(monitor.id) or {}).get("open"):
                # Its values go out in the stream; a periodic event as well would report them twice.
                continue
            value = self._variable_value(monitor.component, monitor.variable)
            if value is None:
                continue
            await self.notify_event(
                monitor.component.evse_id,
                monitor.component.connector_id,
                monitor.component.name,
                monitor.variable,
                str(value),
                trigger="Periodic",
                monitoring_id=monitor.id,
                severity=monitor.severity,
            )

    async def _check_monitor_now(self, monitor) -> None:
        """A monitor that was just changed is checked against the value the variable has now (N07.FR.11)."""
        value = self._variable_value(monitor.component, monitor.variable)
        if value is None:
            return
        number = self._as_float(value)
        if monitor.type == "UpperThreshold" and number is not None and number > float(monitor.value):
            await self._raise_monitor_event(monitor, value)
        elif monitor.type == "LowerThreshold" and number is not None and number < float(monitor.value):
            await self._raise_monitor_event(monitor, value)

    # ------------------------------------------------------------- driver display
    def _show_message(self, message: dict | None, source: str, fault: str) -> None:
        """Show a personal message the CSMS sent (I02.FR.01, I03.FR.02)."""
        if not message:
            return
        if self.faults.on(fault):
            return
        self.driver_display["message"] = message.get("content")
        self.driver_display["message_source"] = source

    def _show_cost(self, total: object, source: str, fault: str) -> None:
        """Show a total cost the CSMS sent."""
        if total is None:
            return
        if self.faults.on(fault):
            return
        self.driver_display["total_cost"] = total
        self.driver_display["cost_source"] = source

    async def _on_cost_updated(self, call: rpc.Call) -> dict:
        """The CSMS updates the running total cost; the station shows it and answers with it (I02.FR.02).

        When the station holds a cost limit on the transaction, the cost the CSMS reports is what
        decides whether the limit has been reached (E16).
        """
        self._guard(call.action)
        payload = call.payload or {}
        total = payload.get("totalCost")
        self._show_cost(total, "CostUpdatedRequest", "cost_updated_not_displayed")
        key = self._key()
        if total is not None:
            self.csms_cost[key] = float(total)
        await self._check_cost_limit(key)
        # The response the document defines carries no field of its own: the cost the CSMS
        # sent is shown to the driver, and the answer says nothing more.
        return {}

    async def _check_cost_limit(self, key: tuple[int, int]) -> None:
        """Suspend the session when the cost reaches the limit that applies to it (E16.FR.05)."""
        transaction = self.transactions.get(key)
        if transaction is None:
            return
        limit = (transaction.transaction_limit or {}).get("maxCost")
        if limit is None or self.faults.on("cost_limit_ignored"):
            return
        spent = self.csms_cost.get(key)
        if spent is None:
            state = self.cost_state.get(key)
            tariff = self._tariff_in_force(transaction.evse_id)
            if state is None or tariff is None:
                return
            spent = self._authorized_spend(state, tariff)
        if float(spent) < float(limit):
            return
        evse = self.evs.get(key)
        if evse is not None:
            evse.energy_transfer = False
        transaction.omit_limit_once = True
        await self._tx_update(
            key, "CostLimitReached", "SuspendedEVSE", cost_details=self._cost_details(transaction)
        )

    def set_transaction_limit(
        self,
        max_cost: float | None = None,
        currency: str | None = None,
        *,
        max_energy: float | None = None,
        max_time: float | None = None,
    ) -> None:
        """A limit is entered at the station for the running transaction (E16).

        A limit the CSMS set is a ceiling: the station never reports a higher one, which is what the
        document's case with both actors setting limits asks for.
        """
        transaction = self.transaction
        if transaction is None:
            return
        current = dict(transaction.transaction_limit or {})
        ceiling = dict(getattr(transaction, "csms_limit", None) or {})
        for name, value in (("maxCost", max_cost), ("maxEnergy", max_energy), ("maxTime", max_time)):
            if value is None:
                continue
            wanted = float(value)
            if name in ceiling and not self.faults.on("limit_above_csms_limit_accepted"):
                wanted = min(wanted, float(ceiling[name]))
            current[name] = wanted
        # TransactionLimitType is maxCost/maxEnergy/maxTime/maxSoC, in 2.0.1 and in 2.1: a
        # currency field here is rejected by both schemas. The currency belongs to the
        # tariff, which is where the cost this limit is about is priced.
        del currency
        transaction.transaction_limit = current
        self._spawn(self._report_transaction_limit(transaction), name="cp-tx-limit")

    # ------------------------------------------------------------ reservations
    def _evse_keys(self, evse_id: int) -> list[tuple[int, int]]:
        return [key for key in self.evs if key[0] == evse_id]

    def _reservation_for_key(self, key: tuple[int, int]) -> Reservation | None:
        reservation_id = self.reserved.get(key)
        if reservation_id is None:
            return None
        return self.reservations.get(reservation_id)

    def _reservation_allows(self, key: tuple[int, int], token: str | None) -> bool:
        """A reserved EVSE starts a transaction only for the idToken it was reserved for.

        The group idToken counts too: a token that belongs to the reserved group
        may use the reservation (H03.FR.04).
        """
        reservation = self._reservation_for_key(key)
        if reservation is None or self.faults.on("reservation_ignored_for_start"):
            return True
        allowed: set[str] = set()
        if reservation.id_token:
            allowed.add(reservation.id_token)
        if reservation.group_id_token and not self.faults.on("reservation_group_token_ignored"):
            allowed |= {t for t, group in self.group_tokens.items() if group == reservation.group_id_token}
        return token is not None and token in allowed

    def _matching_keys(self, evse_id: int, connector_type: str | None) -> list[tuple[int, int]]:
        """The connectors of an EVSE a reservation covers: all of them, or those of one type."""
        keys = self._evse_keys(evse_id)
        if connector_type is None:
            return keys
        return [key for key in keys if self._connector_type(key) == connector_type]

    def _reservation_status(
        self, evse_id: int, reservation_id: int | None, connector_type: str | None = None
    ) -> str:
        """What a ReserveNowRequest for this EVSE has to be answered with."""
        keys = self._matching_keys(evse_id, connector_type)
        if any(self.connector_status.get(key) in ("Unavailable", "Faulted") for key in keys):
            if not self.faults.on("unavailable_evse_reserved"):
                return "Unavailable"
        if any(self.transactions.get(key) is not None for key in keys):
            if not self.faults.on("occupied_evse_reserved"):
                return "Occupied"
        held = {self.reserved[key] for key in keys if key in self.reserved}
        if reservation_id is not None and reservation_id in held and self.faults.on("reservation_replace_ignored"):
            return "Occupied"
        if held - {reservation_id}:
            if not self.faults.on("reserved_evse_reserved_again"):
                return "Occupied"
        return "Accepted"

    def _free_evse(self, connector_type: str | None) -> int | None:
        """The EVSE an unspecified reservation goes to: the first one that is free."""
        free = [
            evse_id
            for evse_id in sorted({key[0] for key in self.evs})
            if self._matching_keys(evse_id, connector_type)
            and self._reservation_status(evse_id, None, connector_type) == "Accepted"
        ]
        if not free:
            return None
        if self.faults.on("last_unspecified_reservation_refused") and len(free) == 1:
            return None
        return free[0]

    def _no_free_evse_status(self, connector_type: str | None = None) -> str:
        """Why an unspecified reservation was refused: unavailable, or taken.

        The three switches are the three defects a case here names: a station that
        answers Accepted although there is nothing to reserve.
        """
        statuses = [self.connector_status.get(key) for key in self.evs]
        if statuses and all(status in ("Unavailable", "Faulted") for status in statuses):
            if self.faults.on("unspecified_reservation_ignores_unavailable"):
                return "Accepted"
            return "Unavailable"
        if any(self.transactions.get(key) is not None for key in self.evs):
            if self.faults.on("unspecified_reservation_ignores_occupied"):
                return "Accepted"
            return "Occupied"
        if self.faults.on("unspecified_reservation_ignores_reserved"):
            return "Accepted"
        return "Occupied"

    def _connector_type(self, key: tuple[int, int]) -> str | None:
        entry = self.device_model.find(Component("Connector", key[0], key[1]), "ConnectorType")
        return entry.actual() if entry is not None else None

    def _forget_reservation(self, reservation: Reservation) -> None:
        self.reservations.pop(reservation.id, None)
        timer = reservation.timer
        reservation.timer = None
        if timer is not None and timer is not asyncio.current_task():
            timer.cancel()

    async def _free_connectors(self, reservation: Reservation) -> None:
        for key in self._evse_keys(reservation.evse_id):
            if self.reserved.get(key) == reservation.id:
                del self.reserved[key]
                await self.status_notification(key[0], key[1], "Available")

    async def _release_reservation(self, reservation: Reservation, *, fault: str | None = None) -> None:
        """The reserved driver arrived: the connectors are free again, silently."""
        placed = self.reserved_at.get(reservation.id)
        if placed is not None:
            # The wait that is priced at the start of the session (I12.FR.07).
            for key in self._evse_keys(reservation.evse_id):
                self.last_reserved_at[key] = placed
        self._forget_reservation(reservation)
        if fault is not None and self.faults.on(fault):
            return
        await self._free_connectors(reservation)

    async def _end_reservation(self, reservation: Reservation, update_status: str) -> None:
        """The reservation ended without being used: free the connectors, tell the CSMS why."""
        self._forget_reservation(reservation)
        await self._free_connectors(reservation)
        if not self.faults.on("reservation_not_expired"):
            await self._send(
                "ReservationStatusUpdate",
                {"reservationId": reservation.id, "reservationUpdateStatus": update_status},
            )

    async def _reservation_expiry(self, reservation: Reservation) -> None:
        when = _parse_time(reservation.expiry)
        if when is None:
            return
        delay = (when - datetime.now(timezone.utc)).total_seconds()
        if delay > 0:
            await asyncio.sleep(min(delay, 3600))
        if self.reservations.get(reservation.id) is not reservation:
            return
        reservation.timer = None
        await self._end_reservation(reservation, "Expired")

    async def _on_reserve_now(self, call: rpc.Call) -> dict:
        """A reservation holds an EVSE until its expiry, or until its idToken arrives."""
        self._guard(call.action)
        payload = call.payload or {}
        reservation_id = payload.get("id")
        if not self.device_model.get_bool("ReservationCtrlr", "Enabled") and not self.faults.on(
            "reservation_accepted_when_disabled"
        ):
            return {"status": "Rejected"}
        target = payload.get(self.reserve_now_evse_field)
        if isinstance(target, dict):
            target = target.get("id")
        evse_id = target
        connector_type = payload.get("connectorType")
        if evse_id is None:
            if not self.device_model.get_bool("ReservationCtrlr", "NonEvseSpecific") and not self.faults.on(
                "unspecified_reservation_accepted"
            ):
                return {"status": "Rejected"}
            chosen = self._free_evse(connector_type)
            if chosen is None:
                if connector_type is not None and self.faults.on("connector_type_occupied_accepted"):
                    return {"status": "Accepted"}
                return {"status": self._no_free_evse_status(connector_type)}
            evse_id = chosen
        elif evse_id not in {key[0] for key in self.evs}:
            return {"status": "Rejected"}
        elif connector_type is not None and not any(
            self._connector_type(key) == connector_type for key in self._evse_keys(evse_id)
        ):
            return {"status": "Rejected"}
        status = self._reservation_status(evse_id, reservation_id, connector_type)
        if status != "Accepted":
            return {"status": status}
        if payload.get(self.reserve_now_evse_field) is None and self.faults.on("group_reservation_not_placed"):
            if (payload.get("groupIdToken") or {}).get("idToken"):
                return {"status": "Accepted"}
        previous = self.reservations.get(reservation_id) if reservation_id is not None else None
        if previous is not None:
            self._forget_reservation(previous)
        reservation = Reservation(
            id=reservation_id,
            evse_id=evse_id,
            id_token=(payload.get("idToken") or {}).get("idToken"),
            group_id_token=(payload.get("groupIdToken") or {}).get("idToken"),
            expiry=payload.get("expiryDateTime"),
            connector_type=connector_type,
        )
        self.reservations[reservation.id] = reservation
        self.reserved_at[reservation.id] = (time.monotonic(), utc_now())
        covered = self._matching_keys(evse_id, connector_type)
        for key in covered:
            self.reserved[key] = reservation.id
        silent = payload.get(self.reserve_now_evse_field) is None and self.faults.on(
            "unspecified_reservation_unreported"
        )
        if connector_type is not None and self.faults.on("connector_type_reservation_unreported"):
            silent = True
        if not silent:
            for key in self._evse_keys(evse_id):
                # A connector of another type on the same EVSE is out of use while the
                # reservation lasts, which is what H01.FR.06 asks for.
                status = "Reserved" if key in covered else "Unavailable"
                await self.status_notification(key[0], key[1], status)
        reservation.timer = self._spawn(self._reservation_expiry(reservation), name="cp-reservation-expiry")
        # The response carries no reservation id: 2.0.1 and 2.1 both define only status,
        # statusInfo and customData on ReserveNowResponse. The CSMS already holds the id it
        # sent in the request, and that is the handle it cancels the reservation with.
        return {"status": "Accepted"}

    async def _on_cancel_reservation(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        reservation_id = (call.payload or {}).get("reservationId")
        reservation = self.reservations.get(reservation_id)
        if reservation is None:
            if self.faults.on("cancel_unknown_reservation_accepted"):
                return {"status": "Accepted"}
            return {"status": "Rejected"}
        await self._release_reservation(reservation, fault="cancel_reservation_keeps_status")
        return {"status": "Accepted"}

    def _forget_monitors_on_reboot(self) -> None:
        if self.faults.on("monitors_lost_on_reboot"):
            self.monitors.monitors.clear()

    def _forget_local_list_on_reboot(self) -> None:
        """A real station keeps the Local Authorization List in non-volatile memory.

        The reference station keeps it in the object that survives a simulated
        reboot, which comes to the same thing; this switch is the station that
        does not keep it.
        """
        if self.faults.on("local_list_lost_on_reboot"):
            self.auth.local_list.entries.clear()
            self.auth.local_list.version = 0

    async def _report_statuses_after_reboot(self) -> None:
        """After a reboot the station reports where its connectors actually are."""
        for key, status in list(self.connector_status.items()):
            if self.faults.on("reservation_not_persisted_across_reset") and key in self.reserved:
                status = "Available"
            await self.status_notification(key[0], key[1], status)

    async def power_loss(self, wait_seconds: float = 0.0) -> None:
        """Cut the power and restore it: the station comes back and picks up what it was doing (E17).

        The transactions it was running survive the outage, which is what makes a resumption
        possible at all; whether they are resumed, and how, depends on TxCtrlr's resumption settings.
        """
        keys = list(self.transactions)
        await self.disconnect("power loss")
        await asyncio.sleep(max(0.0, wait_seconds))
        timeout = self.cfg.tx_resumption_timeout
        if timeout is None:
            # This station does not resume transactions at all: it boots and keeps quiet about them.
            await self._reboot_and_resume(keys, boot_reason="PowerUp", resume=False)
            return
        if timeout <= 0 or wait_seconds > timeout:
            # The transaction cannot be picked up again: it is reported ended instead.
            await self._reboot_and_resume(keys, boot_reason="PowerUp", end_reason="PowerLoss")
            return
        await self._reboot_and_resume(keys, boot_reason="PowerUp")

    async def _reboot_and_resume(
        self,
        keys: list[tuple[int, int]],
        boot_reason: str = "RemoteReset",
        *,
        resume: bool = True,
        end_reason: str | None = None,
    ) -> None:
        """Reboot and bring the transactions back, as ImmediateAndResume asks."""
        self.registration_status = None
        self._forget_local_list_on_reboot()
        await asyncio.sleep(0.05)
        try:
            await self._reconnect(boot_reason=boot_reason)
            await self._report_statuses_after_reboot()
        except Exception as exc:  # noqa: BLE001
            self.errors.append(f"reconnect after resume failed: {exc!r}")
            return
        state = "Charging" if self.cfg.allow_energy_transfer_resumption else "SuspendedEVSE"
        if self.faults.on("resumption_ignores_energy_transfer_setting"):
            state = "Charging"
        for key in keys:
            transaction = self.transactions.get(key)
            if transaction is None:
                continue
            if end_reason is not None:
                if not self.faults.on("ended_transaction_not_reported"):
                    await self._tx_stop(key, "AbnormalCondition", end_reason, charging_state="Idle")
                continue
            if not resume:
                if self.faults.on("resumed_without_resumption_support"):
                    await self._tx_update(key, "TxResumed", state)
                continue
            if self.faults.on("resumption_new_transaction"):
                transaction.transaction_id = transaction.transaction_id + 100
            if self.faults.on("resumption_never_reported"):
                continue
            await self._tx_update(key, "TxResumed", charging_state=state)

    async def _on_change_availability(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        # ChangeAvailabilityRequest carries operationalStatus and evse at the top
        # level in 2.0.1 and in 2.1; there is no operationalData wrapper.
        payload = call.payload or {}
        status = payload.get("operationalStatus")
        evse = payload.get("evse") or {}
        evse_id = evse.get("id")
        connector_id = evse.get("connectorId")
        if status is None:
            return {"status": "Rejected"}
        targets = [
            (e, c)
            for (e, c) in self.cfg.connectors
            if (evse_id is None or e == evse_id) and (connector_id is None or c == connector_id)
        ]
        if not targets:
            return {"status": "Rejected"}
        busy = [key for key in targets if self.transactions.get(key) is not None]
        if status == "Inoperative" and busy:
            self._spawn(self._change_after_transaction(targets, status), name="cp-availability-scheduled")
            return {"status": "Scheduled"}
        self._spawn(self._apply_availability(targets, status), name="cp-availability")
        return {"status": "Accepted"}

    async def _change_after_transaction(self, targets, status: str) -> None:
        if any(
            self.faults.on(name)
            for name in ("scheduled_evse_never_applied", "scheduled_station_never_applied", "scheduled_connector_never_applied")
        ):
            return
        while any(self.transactions.get(key) is not None for key in targets):
            await asyncio.sleep(0.02)
        await self._apply_availability(targets, status)

    async def _cancel_reservations_on(self, targets) -> None:
        """An EVSE that goes Inoperative loses its reservation, and the CSMS is told (H01.FR.17)."""
        ended: set[int] = set()
        for key in targets:
            reservation = self._reservation_for_key(key)
            if reservation is None or reservation.id in ended:
                continue
            ended.add(reservation.id)
            if self.faults.on("reservation_not_cancelled_on_unavailable"):
                continue
            await self._end_reservation(reservation, "Removed")

    async def _apply_availability(self, targets, status: str) -> None:
        ignored = ("availability_ignored", "evse_inoperative_not_reported",
                   "connector_inoperative_not_reported", "station_inoperative_not_reported")
        stuck = ("availability_stuck", "evse_operative_not_reported",
                 "connector_operative_not_reported", "station_operative_not_reported")
        if any(self.faults.on(name) for name in ignored) and status == "Inoperative":
            return
        if any(self.faults.on(name) for name in stuck) and status == "Operative":
            return
        if status == "Inoperative":
            await self._cancel_reservations_on(targets)
        connector_status = "Unavailable" if status == "Inoperative" else "Available"
        if status == "Inoperative" and any(
            self.faults.on(name)
            for name in (
                "inoperative_to_inoperative_reports_available",
                "connector_inoperative_to_inoperative_available",
                "station_inoperative_to_inoperative_available",
            )
        ):
            connector_status = "Available"
        if status == "Operative" and any(
            self.faults.on(name)
            for name in (
                "connector_operative_to_operative_unavailable",
                "station_operative_to_operative_unavailable",
                "operative_to_operative_reports_unavailable",
            )
        ):
            connector_status = "Unavailable"
        for evse_id, connector_id in targets:
            if self.faults.on("availability_wrong_connector"):
                evse_id = self.cfg.evse_id
                connector_id = 2 if connector_id == 1 else 1
            await self.status_notification(evse_id, connector_id, connector_status)
        if status == "Inoperative":
            self.device_model.set_value("ChargingStation", "AvailabilityState", "Unavailable")
        else:
            self.device_model.set_value("ChargingStation", "AvailabilityState", "Available")

    # --------------------------------------------------------- device model (B)
    async def _on_get_variables(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        results = self.device_model.get_variables(call.payload)
        if self.faults.on("get_variables_wrong_value"):
            for result in results:
                if result.get("variable", {}).get("name") == "OfflineThreshold":
                    result["attributeValue"] = "60"
        if self.faults.on("get_variables_missing_second"):
            results = results[:1]
        if self.faults.on("der_variable_value_missing"):
            # The DER controller answers, but without the value it is asked for.
            for result in results:
                if (result.get("component") or {}).get("name") == "DCDERCtrlr":
                    result.pop("attributeValue", None)
        for result in results:
            status = result.get("attributeStatus")
            if status == "UnknownComponent" and self.faults.on("get_variables_unknown_component_accepted"):
                result["attributeStatus"] = "Accepted"
                result["attributeValue"] = "300"
            if status == "UnknownVariable" and self.faults.on("get_variables_unknown_variable_accepted"):
                result["attributeStatus"] = "Accepted"
                result["attributeValue"] = "300"
            if status == "NotSupportedAttributeType" and self.faults.on("get_variables_ignores_attribute_type"):
                result["attributeStatus"] = "Accepted"
                result["attributeValue"] = "300"
            if (result.get("attributeStatusInfo") or {}).get("reasonCode") == "TooManyElements" and self.faults.on(
                "get_variables_ignores_items_limit"
            ):
                result["attributeStatus"] = "Accepted"
                result.pop("attributeStatusInfo", None)
                result["attributeValue"] = "300"
        return {"getVariableResult": results}

    async def _on_set_variables(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        before_values = {
            ((item.get("component") or {}).get("name"), (item.get("variable") or {}).get("name")): self.device_model.get_value(
                (item.get("component") or {}).get("name"), (item.get("variable") or {}).get("name")
            )
            for item in call.payload.get("setVariableData") or []
        }
        results = self.device_model.set_variables(call.payload)
        for item, result in zip(call.payload.get("setVariableData") or [], results):
            if result.get("attributeStatus") not in ("Accepted", "RebootRequired"):
                continue
            component_name = (item.get("component") or {}).get("name")
            variable_name = (item.get("variable") or {}).get("name")
            await self.check_monitors(
                _component_from_json(item.get("component") or {}),
                variable_name,
                item.get("attributeValue"),
                before_values.get((component_name, variable_name)),
            )
        if any(
            (item.get("component") or {}).get("name") == "AlignedDataCtrlr"
            and (item.get("variable") or {}).get("name") in ("Interval", "Measurands")
            and result.get("attributeStatus") in ("Accepted", "RebootRequired")
            for item, result in zip(call.payload.get("setVariableData") or [], results)
        ):
            # The clock-aligned schedule is the station's own timer. A station that is told a
            # new interval or a new set of measurands re-arms it, rather than waiting for a
            # reboot that the CSMS never asked for.
            self._restart_aligned_loop()
        for item, result in zip(call.payload.get("setVariableData") or [], results):
            component = (item.get("component") or {}).get("name")
            variable = (item.get("variable") or {}).get("name")
            if component != "NetworkConfiguration" or variable != "SecurityProfile":
                continue
            if result.get("attributeStatus") != "Accepted":
                continue
            try:
                requested = int(item.get("attributeValue"))
            except (TypeError, ValueError):
                continue
            current = int(self.cfg.security_profile)
            accepts = (
                self.faults.on("network_profile_downgrade_accepted")
                or self.faults.on("network_profile_downgrade_accepted_dm")
                or (
                    self.faults.on("network_profile_downgrade_to_profile1_accepted")
                    or self.faults.on("network_profile_downgrade_to_profile1_accepted_dm")
                )
                and requested == 1
            )
            refuses = (requested == 1 and self.cfg.refuse_security_profile_1) or not (
                self.cfg.allow_security_profile_downgrade
            )
            if requested < current and not accepts and refuses:
                result["attributeStatus"] = "Rejected"
                result["attributeStatusInfo"] = {"reasonCode": "NoSecurityDowngrade"}
        if self.faults.on("custom_data_not_stored"):
            for result in results:
                if result.get("attributeStatus") == "Accepted":
                    self.device_model.set_value(
                        (call.payload.get("setVariableData") or [{}])[0].get("component", {}).get("name"),
                        (call.payload.get("setVariableData") or [{}])[0].get("variable", {}).get("name"),
                        "0",
                    )
        priority = self.device_model.get_value("OCPPCommCtrlr", "NetworkConfigurationPriority")
        in_use = {part.strip() for part in (priority or "").split(",") if part.strip()}
        for item, result in zip(call.payload.get("setVariableData") or [], results):
            component_json = item.get("component") or {}
            if component_json.get("name") == "NetworkConfiguration" and result.get("attributeStatus") == "Accepted":
                if self.faults.on("network_slot_variable_not_writable"):
                    result["attributeStatus"] = "Rejected"
                    result["attributeStatusInfo"] = {"reasonCode": "Rejected"}
                    continue
                if component_json.get("instance") in in_use and not self.faults.on(
                    "network_slot_overwrite_accepted"
                ):
                    # A slot the station may still reconnect with is not reconfigured
                    # behind its back.
                    result["attributeStatus"] = "Rejected"
                    result["attributeStatusInfo"] = {"reasonCode": "Rejected"}
        for item, result in zip(call.payload.get("setVariableData") or [], results):
            if result.get("attributeStatus") != "Accepted":
                continue
            component = (item.get("component") or {}).get("name")
            if component == "SecurityCtrlr" and (item.get("variable") or {}).get("name") in (
                "Identity",
                "BasicAuthPassword",
            ) and not self.faults.on("security_identity_kept_in_profile"):
                # The identity lives in one place: setting it here clears the copy the
                # connection slot held.
                active = self.device_model.get_value("OCPPCommCtrlr", "ActiveNetworkProfile")
                slot_component = Component("NetworkConfiguration", None, None, instance=str(active))
                for variable in ("Identity", "BasicAuthPassword"):
                    entry = self.device_model.find(slot_component, variable)
                    if entry is not None:
                        entry.values["Actual"] = ""
            variable = (item.get("variable") or {}).get("name")
            value = item.get("attributeValue")
            if (component, variable) == ("SecurityCtrlr", "BasicAuthPassword"):
                if not self.faults.on("password_short_accepted") and not (16 <= len(str(value)) <= 40):
                    result["attributeStatus"] = "Rejected"
                    result["attributeStatusInfo"] = {"reasonCode": "InvalidValue"}
                    continue
                self.cfg.basic_auth_password = str(value)
                self.device_model.set_value("SecurityCtrlr", "BasicAuthPassword", str(value))
                if self.faults.on("password_change_no_reconnect"):
                    continue
                self._spawn(self._reconnect_with_new_password(), name="cp-reconnect-password")
            elif (component, variable) == ("OCPPCommCtrlr", "NetworkConfigurationPriority"):
                verdict = self._check_network_priority(str(value))
                if verdict is not None:
                    result["attributeStatus"] = "Rejected"
                    result["attributeStatusInfo"] = {"reasonCode": verdict}
                else:
                    # A valid new list is accepted and applied; the 2.1 document's
                    # B_107 case asks for Accepted, and 2.0.1's cases accept either.
                    result["attributeStatus"] = "Accepted"
                    self._pending_priority = str(value)
                    self._spawn(self._apply_network_priority(), name="cp-network-profile")
            elif (component, variable) == ("AuthCacheCtrlr", "Enabled"):
                self.auth.cache.enabled = str(value).lower() == "true"
            elif (component, variable) == ("LocalAuthListCtrlr", "Enabled"):
                self.auth.local_list.enabled = str(value).lower() == "true"
            elif (component, variable) == ("AuthCacheCtrlr", "LifeTime"):
                self.auth.cache.lifetime = int(value)
        if self.faults.on("set_variables_not_applied"):
            for item, result in zip(call.payload.get("setVariableData") or [], results):
                if result.get("attributeStatus") != "Accepted":
                    continue
                component = (item.get("component") or {}).get("name")
                variable = (item.get("variable") or {}).get("name")
                previous = before_values.get((component, variable))
                if previous is not None:
                    self.device_model.set_value(component, variable, previous)
        if self.faults.on("set_variables_second_not_applied"):
            if len(results) > 1 and len(call.payload.get("setVariableData") or []) > 1:
                second = (call.payload.get("setVariableData") or [])[1]
                component = (second.get("component") or {}).get("name")
                variable = (second.get("variable") or {}).get("name")
                self.device_model.set_value(component, variable, "true")
        for result in results:
            status = result.get("attributeStatus")
            if status == "UnknownComponent" and self.faults.on("set_variables_unknown_component_accepted"):
                result["attributeStatus"] = "Accepted"
            if status == "UnknownVariable" and self.faults.on("set_variables_unknown_variable_accepted"):
                result["attributeStatus"] = "Accepted"
            if status == "NotSupportedAttributeType" and self.faults.on("set_variables_ignores_attribute_type"):
                result["attributeStatus"] = "Accepted"
        if self.faults.on("set_variables_readonly_accepted") or self.faults.on("set_variables_accepts_invalid"):
            for result in results:
                if result.get("attributeStatus") == "Rejected":
                    result["attributeStatus"] = "Accepted"
        return {"setVariableResult": results}

    def _check_network_priority(self, value: str) -> str | None:
        """Validate a new NetworkConfigurationPriority; returns a reason code or None."""
        slots = [part.strip() for part in value.split(",") if part.strip()]
        for slot_text in slots:
            try:
                slot = int(slot_text)
            except ValueError:
                return "InvalidValue"
            profile = self.network_profiles.get(slot)
            if profile is None:
                # A slot configured through the NetworkConfiguration component is a
                # slot all the same; one with no configuration at all is invalid.
                entry = self.device_model.find(
                    Component("NetworkConfiguration", None, None, instance=str(slot)), "SecurityProfile"
                )
                if entry is None:
                    return "InvalidNetworkConf"
                profile = {"securityProfile": int(entry.actual() or 1)}
            target_profile = profile.get("securityProfile", 1)
            if target_profile > self.cfg.security_profile:
                if self.faults.on("accept_upgrade_without_root"):
                    continue
                # StatusInfoType.reasonCode is at most 20 characters, so the station's own
                # codes are written to fit it.
                if not self._has_valid_root():
                    return "NoValidCsmsRoot"
                if target_profile >= 3 and not self._has_charging_station_certificate():
                    return "NoValidStationCert"
            if target_profile < self.cfg.security_profile and not self.faults.on("allow_downgrade"):
                return "DowngradeNotAllowed"
        return None

    async def _apply_network_priority(self) -> None:
        """Walk the new priority list, then fall back to the profile that worked.

        A station tries each profile in the order the CSMS gave it, up to
        ``NetworkProfileConnectionAttempts`` times per profile, and returns to
        the previous profile when none of them accepts the connection.
        """
        if self._pending_priority is None:
            return
        await asyncio.sleep(0.05)
        slots = [part.strip() for part in self._pending_priority.split(",") if part.strip()]
        if self.faults.on("no_security_profile_upgrade") or self.faults.on("no_network_profile_migration"):
            return
        previous = {
            "url": self.url,
            "security_profile": self.cfg.security_profile,
            "roots": list(self.roots),
        }
        attempts = max(1, self.device_model.get_int("OCPPCommCtrlr", "NetworkProfileConnectionAttempts", 3))
        backoff = max(0.02, float(self.device_model.get_int("OCPPCommCtrlr", "RetryBackOffWaitMinimum", 1)))
        self._pending_priority = None
        new_root = self._pending_root
        for slot_text in slots:
            try:
                slot = int(slot_text)
            except ValueError:
                continue
            profile = self.network_profiles.get(slot)
            if profile is None:
                continue
            url = profile.get("ocppCsmsUrl") or self.url
            self.cfg.security_profile = int(profile.get("securityProfile", 1))
            for attempt in range(1, attempts + 1):
                if new_root is not None and not self.faults.on("ignore_new_root_on_migration"):
                    self.roots = [new_root]
                try:
                    await self._reconnect(url=url, boot_reason="RemoteReset")
                except Exception as exc:  # noqa: BLE001
                    self.events.append(f"network profile {slot} attempt {attempt} failed: {exc!r}")
                    await asyncio.sleep(backoff)
                    continue
                self.device_model.set_value("SecurityCtrlr", "SecurityProfile", str(self.cfg.security_profile))
                self.device_model.set_value("OCPPCommCtrlr", "NetworkConfigurationPriority", str(slot))
                self.device_model.set_value("OCPPCommCtrlr", "ActiveNetworkProfile", str(slot))
                if new_root is not None:
                    if self.faults.on("keeps_old_root") or self.faults.on("old_root_kept_after_migration"):
                        self.roots = previous["roots"] + [new_root]
                        return
                    # The new root worked: the fallback root is no longer needed.
                    self.roots = [new_root]
                    self.installed["CSMSRootCertificate"] = [new_root]
                    self._pending_root = None
                return
            # B09.FR.03: the attempts on the new profile are spent, so the station
            # falls back to the previous profile rather than sliding down the
            # priority list, which would hide the fallback this table tests.
            break
        if self.faults.on("no_network_profile_fallback"):
            return
        self.cfg.security_profile = previous["security_profile"]
        self.roots = previous["roots"]
        try:
            await self._reconnect(url=previous["url"], boot_reason="RemoteReset")
            self.events.append("fell back to the previous network profile")
        except Exception as exc:  # noqa: BLE001
            self.events.append("fell back to the previous network profile")
            self.errors.append(f"fallback to the previous network profile failed: {exc!r}")
            if not self.faults.on("no_reconnect_after_fallback") and not self._closing:
                self._spawn(self._reconnect_loop(), name="cp-reconnect")
        if self.faults.on("old_root_dropped_on_failed_migration"):
            # Drops the old root although the new one never worked.
            self.roots = []
            self.installed["CSMSRootCertificate"] = []

    def _has_valid_root(self) -> bool:
        if self.faults.on("no_valid_root_certificate"):
            return False
        return any(cert.valid_at() for cert in self.installed.get("CSMSRootCertificate", []))

    def _has_charging_station_certificate(self) -> bool:
        if self.faults.on("ignore_missing_charging_station_certificate"):
            return True
        if self.faults.on("no_valid_charging_station_certificate"):
            return False
        return any(cert.valid_at() for cert in self.installed.get("ChargingStationCertificate", []))

    async def _reconnect_with_new_password(self) -> None:
        await asyncio.sleep(0.05)
        try:
            await self._reconnect(boot_reason="RemoteReset")
        except Exception as exc:  # noqa: BLE001
            self.errors.append(f"reconnect after password change failed: {exc!r}")

    async def _on_get_base_report(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        report_base = call.payload.get("reportBase", "FullInventory")
        request_id = call.payload.get("requestId")
        supported = set(self.cfg.base_reports)
        if self.faults.on("summary_inventory_supported"):
            supported.add("SummaryInventory")
        if report_base not in supported:
            return {"status": "NotSupported"}
        entries = self.device_model.report_data(report_base)
        if self.faults.on("configuration_inventory_includes_readonly") and report_base == "ConfigurationInventory":
            entries = self.device_model.report_data("FullInventory")
        if self.faults.on("base_report_missing_characteristics"):
            for entry in entries:
                entry.pop("variableCharacteristics", None)
        if self.faults.on("base_report_omits_mandatory"):
            entries = [entry for entry in entries if (entry.get("component") or {}).get("name") != "DeviceDataCtrlr"]
        if self.faults.on("base_report_empty"):
            entries = []
        self._spawn(self._send_notify_report(request_id, entries), name="cp-notify-report")
        return {"status": "Accepted"}

    async def _on_get_report(self, call: rpc.Call) -> dict:
        """A custom report: filter the device model, then answer with NotifyReport."""
        self._guard(call.action)
        payload = call.payload or {}
        request_id = payload.get("requestId")
        criteria = list(payload.get("componentCriteria") or [])
        wanted = list(payload.get("componentVariable") or [])
        if not self.faults.on("custom_report_unknown_criteria_accepted"):
            supported = set(self.cfg.component_criteria_supported)
            if any(criterion not in supported for criterion in criteria):
                return {"status": "NotSupported"}
        entries = self.device_model.entries()
        ignores = (
            self.faults.on("custom_report_ignores_criteria")
            or self.faults.on("custom_report_ignores_request")
            or self.faults.on("custom_report_ignores_criteria_with_variable")
        )
        # Both filters apply when a request names both: the criterion narrows the
        # components, then the component and variable pick the entries out of them.
        if criteria and not ignores:
            entries = self._selected_by_criteria(entries, criteria)
        if wanted and not ignores:
            entries = self._selected_by_variable(entries, wanted)
        if self.faults.on("custom_report_omits_evse"):
            entries = [e for e in entries if e.key.component.evse_id is None]
        if self.faults.on("custom_report_instance_ignored") and not any(
            ((item.get("variable") or {}).get("instance") or item.get("variableInstance")) for item in wanted
        ):
            # The fault: one instance is enough when the request named none.
            seen: set = set()
            kept = []
            for entry in entries:
                key = (entry.key.component.name, entry.key.variable)
                if key in seen:
                    continue
                seen.add(key)
                kept.append(entry)
            entries = kept
        self._spawn(
            self._send_notify_report(request_id, self.device_model.report_data_for(entries)),
            name="cp-notify-report",
        )
        return {"status": "Accepted"}

    def _selected_by_variable(self, entries: list, wanted: list[dict]) -> list:
        selected = []
        for entry in entries:
            for item in wanted:
                component = item.get("component") or {}
                variable = item.get("variable") or {}
                if component.get("name") != entry.key.component.name:
                    continue
                if variable.get("name") != entry.key.variable:
                    continue
                evse = (component.get("evse") or {}).get("id")
                if evse is not None and evse != entry.key.component.evse_id:
                    continue
                instance = variable.get("instance") or item.get("variableInstance")
                if (
                    instance is not None
                    and not (self.faults.on("custom_report_instance_ignored") or self.faults.on("custom_report_instance_returns_all"))
                    and instance != entry.key.instance
                ):
                    continue
                selected.append(entry)
                break
        return selected

    def _selected_by_criteria(self, entries: list, criteria: list[str]) -> list:
        selected = []
        for entry in entries:
            for criterion in criteria:
                if criterion == "Enabled" and entry.key.variable == "Enabled" and entry.actual() == "true":
                    selected.append(entry)
                    break
                if (
                    criterion == "Available"
                    and entry.key.variable == "AvailabilityState"
                    and entry.actual() == "Available"
                ):
                    selected.append(entry)
                    break
                if (
                    criterion == "Problem"
                    and entry.key.variable == "AvailabilityState"
                    and entry.actual() == "Faulted"
                ):
                    selected.append(entry)
                    break
        return selected

    async def _send_notify_report(self, request_id, entries: list[dict], chunk: int = 200) -> None:
        if not entries:
            # Nothing matched the selection. reportData is optional but cannot be an empty
            # array (minItems 1), so the report says so by leaving it out.
            await self._send(
                "NotifyReport",
                {"requestId": request_id, "generatedAt": utc_now(), "seqNo": 0, "tbc": False},
            )
            return
        seq = 0
        for start in range(0, len(entries), chunk):
            part = entries[start : start + chunk]
            payload = {
                "requestId": request_id,
                "generatedAt": utc_now(),
                "seqNo": seq,
                "tbc": start + chunk < len(entries),
                "reportData": part,
            }
            if self.faults.on("base_report_tbc_always_true"):
                payload["tbc"] = True
            await self._send("NotifyReport", payload)
            seq += 1

    async def _on_set_network_profile(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        slot = call.payload.get("configurationSlot")
        data = call.payload.get("connectionData") or {}
        if isinstance(data, list):
            # 2.0.1 sends a list of connection data, one per transport.
            data = data[0] if data else {}
        if slot is None or not data:
            return {"status": "Failed"}
        if not self.faults.on("set_network_profile_accepts_invalid_slot") and not (1 <= int(slot) <= 20):
            return {"status": "Rejected", "statusInfo": {"reasonCode": "InvalidValue"}}
        if self.faults.on("set_network_profile_failed"):
            return {"status": "Failed"}
        requested = data.get("securityProfile")
        if requested is not None:
            requested = int(requested)
            current = int(self.cfg.security_profile)
            if requested < current:
                accepts = self.faults.on("network_profile_downgrade_accepted") or (
                    self.faults.on("network_profile_downgrade_to_profile1_accepted") and requested == 1
                )
                # Profile 1 is refused whatever the setting says; anything lower than
                # the current profile is refused unless the station allows downgrades.
                refuses = (requested == 1 and self.cfg.refuse_security_profile_1) or not (
                    self.cfg.allow_security_profile_downgrade
                )
                if not accepts and refuses:
                    return {"status": "Rejected", "statusInfo": {"reasonCode": "NoSecurityDowngrade"}}
        self.network_profiles[slot] = data
        self._write_network_slot(slot, data)
        return {"status": "Accepted"}

    def _write_network_slot(self, slot: int, data: dict) -> None:
        """A configured slot is visible in the device model, as 2.1 requires."""
        component = Component("NetworkConfiguration", None, None, instance=str(slot))
        for variable, key in (
            ("OcppCsmsUrl", "ocppCsmsUrl"),
            ("OcppVersion", "ocppVersion"),
            ("OcppTransport", "ocppTransport"),
            ("OcppInterface", "ocppInterface"),
            ("MessageTimeout", "messageTimeout"),
            ("SecurityProfile", "securityProfile"),
            ("Identity", "identity"),
            ("BasicAuthPassword", "basicAuthPassword"),
        ):
            if key not in data:
                continue
            entry = self.device_model.find(component, variable)
            if entry is not None:
                entry.values["Actual"] = normalise(entry.data_type, data[key])

    # ----------------------------------------------------------------- charging profiles
    def _supported_rate_units(self) -> set[str]:
        declared = self.device_model.get_value("SmartChargingCtrlr", "RateUnit") or "A"
        return {part.strip() for part in str(declared).split(",") if part.strip()}

    def _charging_profile_error(self, evse_id, profile: dict) -> str | dict | None:
        """Why a profile is rejected, or None when it is acceptable.

        A string answer is a bare Rejected/NotSupported; a dict is the whole response
        body, for the rules that name a reason code.
        """

        def invalid_schedule() -> dict:
            return {"status": "Rejected", "statusInfo": {"reasonCode": "InvalidSchedule"}}

        if not self.device_model.get_bool("SmartChargingCtrlr", "Enabled"):
            return "NotSupported"
        if profile.get("customData") and self.faults.on("custom_data_in_profile_rejected"):
            # Vendor data in a profile is not the station's business; a station that chokes on it
            # says so, and says why: a bare Rejected throws away the only diagnostic the CSMS gets.
            return {"status": "Rejected", "statusInfo": {"reasonCode": "InvalidValue"}}
        purpose = profile.get("chargingProfilePurpose")
        schedule = profile.get("chargingSchedule") or {}
        if isinstance(schedule, list):
            schedule = schedule[0] if schedule else {}
        if (
            purpose
            and purpose not in self.cfg.supported_purposes
            and not self.faults.on("unsupported_purpose_accepted")
        ):
            return {"status": "Rejected", "statusInfo": {"reasonCode": "UnsupportedPurpose"}}
        if not self.faults.on("smart_charging_capabilities_ignored"):
            wanted = {
                "UseLocalTime": bool(schedule.get("useLocalTime")),
                "RandomizedDelay": bool(schedule.get("randomizedDelay")),
                "LimitAtSoC": bool(schedule.get("limitAtSoC")),
            }
            for feature, present in wanted.items():
                if present and feature not in self.cfg.smart_charging_features:
                    return invalid_schedule()
        unit = schedule.get("chargingRateUnit")
        if unit and unit not in self._supported_rate_units() and not self.faults.on(
            "unsupported_rate_unit_accepted"
        ):
            return {"status": "Rejected", "statusInfo": {"reasonCode": "UnsupportedParam"}}
        if evse_id is None or evse_id < 0:
            return {"status": "Rejected", "statusInfo": {"reasonCode": "InvalidValue"}}
        evse_count = max((key[0] for key in self.evs), default=0)
        if evse_id > evse_count and not self.faults.on("unknown_evse_profile_accepted"):
            return {"status": "Rejected", "statusInfo": {"reasonCode": "UnknownEVSE"}}
        if purpose == "TxProfile":
            if evse_id == 0 and not self.faults.on("tx_profile_all_evse_accepted"):
                # A TxProfile belongs to one EVSE; all EVSE at once cannot be honoured.
                return "Rejected"
            transaction_id = profile.get("transactionId")
            transaction = self.transactions.get((evse_id, 1)) if evse_id else None
            lenient = self.faults.on("unknown_transaction_profile_accepted") or self.faults.on(
                "tx_profile_all_evse_accepted"
            )
            if transaction is None and not lenient:
                return "Rejected"
            if (
                transaction_id
                and transaction is not None
                and transaction_id != transaction.transaction_id
                and not lenient
            ):
                return "Rejected"
        band = self._external_constraint_band()
        if (
            band
            and profile.get("id") is not None
            and 0 < int(profile["id"]) <= band
            and not self.faults.on("external_constraint_id_band_ignored")
        ):
            # Those ids belong to the profiles the station generates itself (K01.FR.81).
            return {"status": "Rejected", "statusInfo": {"reasonCode": "InvalidProfileId"}}
        if purpose == "ChargingStationMaxProfile" and evse_id != 0:
            return "Rejected"
        if profile.get("chargingProfileKind") == "Recurring" and self.faults.on("recurring_profile_rejected"):
            return "Rejected"
        kind = profile.get("chargingProfileKind")
        if kind == "Dynamic" and not self.faults.on("dynamic_profile_shape_accepted"):
            # A dynamic profile is one schedule with one period, and that period starts at 0:
            # the CSMS moves its limits with UpdateDynamicSchedule, not with more periods.
            if isinstance(profile.get("chargingSchedule"), list) and len(profile["chargingSchedule"]) != 1:
                return "Rejected"
            periods = schedule.get("chargingSchedulePeriod") or []
            if len(periods) != 1:
                return "Rejected"
            if periods and periods[0].get("startPeriod") != 0:
                return "Rejected"
        if (
            profile.get("dynUpdateInterval") is not None
            and kind != "Dynamic"
            and not self.faults.on("dynamic_update_interval_any_kind")
        ):
            # An update interval is a property of a dynamic schedule.
            return "Rejected"
        if not self.faults.on("idle_period_values_accepted"):
            # An Idle period says the EVSE does nothing; a limit, a discharge limit or a setpoint
            # in it is a schedule the CSMS cannot have meant (Q27).
            for period in schedule.get("chargingSchedulePeriod") or []:
                if (period.get("operationMode") or "") != "Idle":
                    continue
                if any(
                    period.get(key) is not None
                    for key in (
                        "limit",
                        "limit_L2",
                        "limit_L3",
                        "dischargeLimit",
                        "dischargeLimit_L2",
                        "dischargeLimit_L3",
                        "setpoint",
                        "setpoint_L2",
                        "setpoint_L3",
                        "setpointReactive",
                        "setpointReactive_L2",
                        "setpointReactive_L3",
                    )
                ):
                    return invalid_schedule()
        # A randomized delay spreads the start of a transaction schedule over time. It means
        # nothing on a station-wide or a local-generation profile, which no transaction follows.
        delay = schedule.get("randomizedDelay")
        if (
            delay
            and purpose not in ("TxProfile", "TxDefaultProfile")
            and not self.faults.on("randomized_delay_any_purpose")
        ):
            return invalid_schedule()
        if purpose == "PriorityCharging" and not self.faults.on("priority_profile_accepted"):
            # A priority profile overrides the running charge for as long as it is set; it
            # carries no duration of its own and it only ever asks for charging.
            periods = schedule.get("chargingSchedulePeriod") or []
            if schedule.get("duration") is not None:
                return invalid_schedule()
            if any(
                (period.get("operationMode") or "ChargingOnly") != "ChargingOnly" for period in periods
            ):
                return invalid_schedule()
        return None

    def _external_constraint_band(self) -> int:
        """How many profile ids the station keeps for its own external constraints (0 = none)."""
        return self.device_model.get_int("SmartChargingCtrlr", "MaxExternalConstraintsId", 0)

    def _next_external_constraint_id(self) -> int:
        band = self._external_constraint_band()
        if band:
            for candidate in range(1, band + 1):
                if candidate not in self.external_constraints:
                    return candidate
        return max(self.external_constraints, default=0) + 1

    async def apply_local_generation(self, limit: float, *, source: str = "EMS") -> int:
        """An external system reports locally available power (K12, K16).

        The station tells the CSMS what changed with NotifyChargingLimit, which carries the
        limit and, when the station is configured to, the schedule behind it.
        """
        profile_id = self._next_local_generation_id()
        schedule = {
            "id": profile_id,
            "chargingRateUnit": "A",
            "chargingSchedulePeriod": [{"startPeriod": 0, "limit": limit, "numberPhases": 3}],
        }
        # 2.1 named a purpose and a flag for a limit a locally connected system imposes;
        # 2.0.1 has neither, and a limit from outside the CSMS is an external constraint.
        modern = self.cfg.subprotocol.startswith("ocpp2.1")
        self.charging_profiles[profile_id] = {
            "id": profile_id,
            "stackLevel": 0,
            "chargingProfilePurpose": "LocalGeneration" if modern else "ChargingStationExternalConstraints",
            "chargingProfileKind": "Absolute",
            "evseId": 0,
            # Where the limit came from, which ReportChargingProfiles has to name.
            "chargingLimitSource": source,
            "chargingSchedule": schedule,
        }
        if not self.faults.on("charging_limit_not_notified"):
            limit: dict = {"chargingLimitSource": source}
            if modern:
                limit["isLocalGeneration"] = True
            payload: dict = {
                "evseId": self.cfg.evse_id,
                "chargingLimit": limit,
            }
            if self.cfg.notify_charging_limit_with_schedules:
                payload["chargingSchedule"] = [schedule]
            self._spawn(self._send("NotifyChargingLimit", payload), name="cp-charging-limit")
        return profile_id

    def tariff_id_for(self, evse_id: int) -> str | None:
        """The tariff that applies on an EVSE: the latest validFrom that has started."""
        # A tariff set for EVSE 0 is the station-wide default; one set for the EVSE wins over it.
        driver = self.driver_tariffs.get(evse_id) or self.driver_tariffs.get(0) or {}
        if driver:
            # A driver tariff applies to the session it was taken for (I08).
            return sorted(driver, key=lambda item: str((driver[item].get("tariff") or {}).get("validFrom") or ""))[-1]
        candidates = dict(self.tariffs.get(0, {}))
        if evse_id != 0:
            candidates.update(self.tariffs.get(evse_id, {}))
        held = [
            tariff
            for tariff in candidates.values()
            if not tariff.get("validFrom") or str(tariff["validFrom"]) <= utc_now()
        ]
        if not held:
            return None
        held.sort(key=lambda item: str(item.get("validFrom") or ""), reverse=True)
        return held[0].get("tariffId")

    def _next_local_generation_id(self) -> int:
        used = [
            profile.get("id")
            for profile in self.charging_profiles.values()
            if profile.get("chargingProfilePurpose") == "LocalGeneration"
        ]
        return max(used, default=0) + 1 if used else 9001

    async def apply_external_limit(self, limit: float) -> int:
        """An external system replaces the limit it imposed (K12, K24).

        A new limit is a new constraint: the station keeps its own profile numbered
        above the old one rather than rewriting the profile the CSMS already saw.
        """
        return await self.generate_external_constraint(limit)

    async def generate_external_constraint(self, limit: float | None = None) -> int:
        """Install the station's own external-constraint profile, as it does when an EMS limits it."""
        profile_id = self._next_external_constraint_id()
        if self.faults.on("external_constraint_reused") and self.external_constraints:
            profile_id = min(self.external_constraints)
        if self.faults.on("station_constraint_id_outside_band"):
            profile_id = self._external_constraint_band() + 1
        self.install_external_constraint(
            profile_id, self.cfg.external_constraint_limit if limit is None else limit
        )
        return profile_id

    def set_external_setpoint(self, active: float, reactive: float | None = None) -> dict:
        """An external control system sets the active and reactive setpoint (Q05).

        The setpoint lands in the periods of every schedule that is driven externally, scaled by
        the multiplier this station applies, so the CSMS reads it back on the next report.
        """
        multiplier = float(self.cfg.external_setpoint_multiplier)
        active_value = round(float(active) * multiplier, 3)
        reactive_value = None if reactive is None else round(float(reactive) * multiplier, 3)
        self.external_setpoint = {"setpoint": active_value, "setpointReactive": reactive_value}
        if self.faults.on("external_setpoint_not_reported"):
            return self.external_setpoint
        for profile in self.charging_profiles.values():
            schedule = profile.get("chargingSchedule") or {}
            if isinstance(schedule, list):
                schedule = schedule[0] if schedule else {}
            for period in schedule.get("chargingSchedulePeriod") or []:
                if (period.get("operationMode") or "") != "ExternalSetpoint":
                    continue
                period["setpoint"] = active_value
                if reactive_value is not None:
                    period["setpointReactive"] = reactive_value
        return self.external_setpoint

    def set_external_limits(self, limit: float, discharge_limit: float | None = None) -> dict:
        """An external system limits charging and discharging locally (Q05).

        The limits land in the periods of every schedule that runs in ExternalLimits mode, scaled
        by this station's multiplier, and the schedule records when it was last updated.
        """
        multiplier = float(self.cfg.external_setpoint_multiplier)
        limit_value = round(float(limit) * multiplier, 3)
        discharge_value = None if discharge_limit is None else round(float(discharge_limit) * multiplier, 3)
        answer = {"limit": limit_value, "dischargeLimit": discharge_value}
        if self.faults.on("external_limits_not_reported"):
            return answer
        stamp = utc_now()
        for profile in self.charging_profiles.values():
            schedule = profile.get("chargingSchedule") or {}
            if isinstance(schedule, list):
                schedule = schedule[0] if schedule else {}
            touched = False
            for period in schedule.get("chargingSchedulePeriod") or []:
                if (period.get("operationMode") or "") != "ExternalLimits":
                    continue
                period["limit"] = limit_value
                if discharge_value is not None:
                    period["dischargeLimit"] = discharge_value
                touched = True
            if touched:
                profile["dynUpdateTime"] = stamp
        self.external_limits = answer
        return answer

    def set_ev_soc(self, value: float | None) -> None:
        """Record the state of charge the EV reported, which a limitAtSoc schedule follows."""
        self.ev_soc = None if value is None else float(value)

    def _randomized_delay(self, profile: dict) -> float:
        """The delay this station drew for the profile, drawn once per schedule (K01.FR.92)."""
        schedule = profile.get("chargingSchedule") or {}
        if isinstance(schedule, list):
            schedule = schedule[0] if schedule else {}
        delay = schedule.get("randomizedDelay")
        if not delay or not self.transactions:
            # A schedule no transaction follows has nothing to spread.
            return 0.0
        if self.faults.on("randomized_delay_out_of_range"):
            return float(delay) * 2
        key = (profile.get("id"), tuple(sorted(tx.transaction_id for tx in self.transactions.values())))
        if self.faults.on("same_random_delay_each_transaction"):
            key = (profile.get("id"), "every transaction")
        if key not in self.randomized_delays:
            earlier = [
                value for other, value in self.randomized_delays.items() if other[0] == profile.get("id")
            ]
            drawn = random.uniform(0.0, float(delay))
            # A delay another transaction already drew would not be a fresh spread.
            for _attempt in range(5):
                if all(abs(drawn - value) > 1.0 for value in earlier):
                    break
                drawn = random.uniform(0.0, float(delay))
            self.randomized_delays[key] = drawn
        return self.randomized_delays[key]

    def _soc_capped_limit(self, profile: dict, value: float, kind: str) -> float:
        """The limit a schedule asks for once the EV reached its limitAtSoc (K01.FR.100)."""
        if kind != "limit" or self.ev_soc is None or self.faults.on("soc_limit_ignored"):
            return value
        schedule = profile.get("chargingSchedule") or {}
        if isinstance(schedule, list):
            schedule = schedule[0] if schedule else {}
        cap = schedule.get("limitAtSoC")
        if not cap:
            return value
        try:
            threshold = float(cap.get("soc"))
            capped = float(cap.get("limit"))
        except (TypeError, ValueError):
            return value
        return capped if self.ev_soc >= threshold else value

    def clock_timezone(self):
        """The zone the clock is set to: TimeOffset first, then TimeZone (K01.FR.90)."""
        offset = str(self.device_model.get_value("ClockCtrlr", "TimeOffset") or "").strip()
        if offset:
            delta = self._offset_delta(offset)
            if delta is not None:
                return timezone(delta)
        zone = str(self.device_model.get_value("ClockCtrlr", "TimeZone") or "").strip()
        if not zone:
            return timezone.utc
        try:
            from zoneinfo import ZoneInfo

            return ZoneInfo(zone)
        except Exception:  # noqa: BLE001 - a zone name this platform does not carry
            delta = self._offset_delta(zone)
            return timezone(delta) if delta is not None else timezone.utc

    @staticmethod
    def _offset_delta(value: str):
        """Read +02:00, -0530, UTC+2:00 and similar clock offset strings."""
        text = value.strip()
        if text.upper().startswith("UTC"):
            text = text[3:]
        if not text or text in ("Z", "z"):
            return timedelta(0)
        match = re.match(r"^([+-])(\d{1,2})(?::?(\d{2}))?$", text)
        if not match:
            return None
        sign = -1 if match.group(1) == "-" else 1
        return timedelta(hours=int(match.group(2)), minutes=int(match.group(3) or 0)) * sign

    def _apply_local_time(self, profile: dict) -> None:
        """Turn a local-time startSchedule into the Zulu instant it names (K01.FR.90)."""
        schedule = profile.get("chargingSchedule") or {}
        if isinstance(schedule, list):
            schedule = schedule[0] if schedule else {}
        if not schedule.get("useLocalTime") or not schedule.get("startSchedule"):
            return
        if self.faults.on("local_time_not_converted") or self.faults.on("time_zone_ignored"):
            return
        try:
            when = datetime.fromisoformat(str(schedule["startSchedule"]).replace("Z", "+00:00"))
        except ValueError:
            return
        if when.tzinfo is None:
            zone = self.clock_timezone()
            if zone is None:
                return
            when = when.replace(tzinfo=zone)
        schedule["startSchedule"] = when.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

    async def apply_single_external_limit(self, limit: float, *, source: str = "EMS", kind: str = "limit") -> int:
        """An external system sends a single charge limit (Q06).

        The station turns the limit into its own ChargingStationExternalConstraints profile, tells
        the CSMS about it, and keeps it so the CSMS can read it back. A later single limit replaces
        that profile rather than adding a second one.
        """
        profile_id = self.single_external_limit_id or self._next_external_constraint_id()
        self.single_external_limit_id = profile_id
        scaled = round(float(limit) * float(self.cfg.external_setpoint_multiplier), 3)
        period = {"startPeriod": 0, "operationMode": "ExternalLimits"}
        # A V2X external system sends a setpoint, a plain one sends a limit (Q06).
        period["setpoint" if kind == "setpoint" else "limit"] = scaled
        schedule = {
            "id": profile_id,
            "chargingRateUnit": "A",
            "chargingSchedulePeriod": [period],
        }
        self.external_constraints[profile_id] = {
            "id": profile_id,
            "stackLevel": 0,
            "chargingProfilePurpose": "ChargingStationExternalConstraints",
            "chargingProfileKind": "Dynamic",
            "evseId": self.cfg.evse_id,
            "dynUpdateTime": utc_now(),
            "chargingSchedule": schedule,
        }
        if not self.faults.on("external_limit_not_notified"):
            self._spawn(
                self._send(
                    "NotifyChargingLimit",
                    {
                        "evseId": self.cfg.evse_id,
                        "chargingLimit": {"chargingLimitSource": source, "isLocalGeneration": False},
                        "chargingSchedule": [schedule],
                    },
                ),
                name="cp-charging-limit",
            )
        return profile_id

    async def apply_external_limit_schedule(
        self, periods: list[dict], *, kind: str = "Absolute", source: str = "EMS"
    ) -> int:
        """An external system sends a whole schedule of limits (Q06).

        The station passes that schedule on to the CSMS and keeps it as its own
        ChargingStationExternalConstraints profile of the same kind, so the two schedules match.
        """
        profile_id = self.single_external_limit_id or self._next_external_constraint_id()
        self.single_external_limit_id = profile_id
        schedule = {
            "id": profile_id,
            "chargingRateUnit": "A",
            "chargingSchedulePeriod": [
                dict(period, operationMode="ExternalLimits") for period in periods
            ],
        }
        self.external_constraints[profile_id] = {
            "id": profile_id,
            "stackLevel": 0,
            "chargingProfilePurpose": "ChargingStationExternalConstraints",
            "chargingProfileKind": kind,
            "evseId": self.cfg.evse_id,
            "dynUpdateTime": utc_now(),
            "chargingSchedule": schedule,
        }
        if not self.faults.on("external_limit_not_notified"):
            self._spawn(
                self._send(
                    "NotifyChargingLimit",
                    {
                        "evseId": self.cfg.evse_id,
                        "chargingLimit": {"chargingLimitSource": source, "isLocalGeneration": False},
                        "chargingSchedule": [schedule],
                    },
                ),
                name="cp-charging-limit",
            )
        return profile_id

    def install_external_constraint(self, profile_id: int, limit: float, *, evse_id: int = 0) -> None:
        """Record a charging limit an external system imposed on the station (K12)."""
        self.external_constraints[profile_id] = {
            "id": profile_id,
            "stackLevel": 0,
            "chargingProfilePurpose": "ChargingStationExternalConstraints",
            "chargingProfileKind": "Absolute",
            "evseId": evse_id,
            "chargingSchedule": {
                "id": profile_id,
                "chargingRateUnit": "A",
                "chargingSchedulePeriod": [{"startPeriod": 0, "limit": limit, "numberPhases": 3}],
            },
        }

    async def _on_use_priority_charging(self, call: rpc.Call) -> dict:
        """Turn priority charging on or off for a running transaction (K21)."""
        self._guard(call.action)
        payload = call.payload or {}
        transaction_id = payload.get("transactionId")
        activate = bool(payload.get("activate"))
        running = [key for key, tx in self.transactions.items() if tx.transaction_id == transaction_id]
        if not running:
            return {"status": "Rejected", "statusInfo": {"reasonCode": "TxNotFound"}}
        if activate and not any(
            profile.get("chargingProfilePurpose") == "PriorityCharging"
            for profile in self.charging_profiles.values()
        ):
            return {"status": "NoProfile", "statusInfo": {"reasonCode": "NotFound"}}
        key = running[0]
        if self.faults.on("priority_charging_not_notified"):
            return {"status": "Accepted"}
        if activate:
            self.priority_charging.add(transaction_id)
        else:
            self.priority_charging.discard(transaction_id)
        self._spawn(
            self._notify_priority_charging(transaction_id, activate), name="cp-priority-charging"
        )
        return {"status": "Accepted"}

    def has_priority_profile(self) -> bool:
        return any(
            profile.get("chargingProfilePurpose") == "PriorityCharging"
            for profile in self.charging_profiles.values()
        )

    async def request_priority_charging(self, activate: bool = True) -> bool:
        """The driver asks for priority charging at the station itself (K22).

        Returns False when the station has no priority profile to switch to; the driver
        is told so, and no notification leaves the station.
        """
        running = [
            (key, tx) for key, tx in self.transactions.items() if tx.transaction_id
        ]
        if not running:
            return False
        _key, transaction = running[0]
        if not self.has_priority_profile():
            self.driver_display["message"] = "Priority charging is not possible right now"
            return False
        if activate:
            self.priority_charging.add(transaction.transaction_id)
        else:
            self.priority_charging.discard(transaction.transaction_id)
        if not self.faults.on("priority_charging_not_notified"):
            self._spawn(
                self._notify_priority_charging(transaction.transaction_id, activate),
                name="cp-priority-charging",
            )
        return True

    async def _notify_priority_charging(self, transaction_id: str, activated: bool) -> dict:
        return await self._send(
            "NotifyPriorityCharging", {"transactionId": transaction_id, "activated": activated}
        )

    async def _on_notify_allowed_energy_transfer(self, call: rpc.Call) -> dict:
        """The CSMS names the energy transfer modes it allows for this session (Q02)."""
        self._guard(call.action)
        payload = call.payload or {}
        allowed = [str(mode) for mode in payload.get("allowedEnergyTransfer") or []]
        self.allowed_energy_transfer = allowed
        bidirectional = any(mode.endswith("_BPT") for mode in allowed)
        if bidirectional and not self.faults.on("allowed_energy_transfer_ignored"):
            # The station may now ask the CSMS for the transfer it actually wants.
            self._spawn(self.notify_ev_charging_needs(), name="cp-ev-needs")
        return {"status": "Accepted"}

    async def _on_set_charging_profile(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        payload = call.payload or {}
        evse_id = payload.get("evseId")
        # Both editions carry the profile in chargingProfile: schemas/ and schemas21/ each
        # require it on SetChargingProfileRequest. csChargingProfiles is the 1.6 name and
        # belongs to cp16.py's own handler; reading it here let a 1.6-shaped request be
        # accepted by a 2.0.1 or 2.1 station, which is exactly what a conformance station
        # must not do.
        profile = payload.get("chargingProfile") or {}
        error = self._charging_profile_error(evse_id, profile)
        if error == "NotSupported" and not self.faults.on("smart_charging_disabled_answers_response"):
            # A station without smart charging answers the call itself, not a status (K15).
            raise rpc.CallErrorResponse("NotSupported", "Smart charging is not supported by this station")
        if error:
            # A rule that answers with a bare status loses its reason on the way out, and the
            # CSMS is left with "Rejected" and nothing to act on. Every rule in
            # _charging_profile_error names a reasonCode now; this keeps the shape for any
            # that does not, and says so rather than dropping the only diagnostic there is.
            if isinstance(error, dict):
                return error
            return {"status": error, "statusInfo": {"reasonCode": error}}
        if not self.faults.on("local_frequency_profile_accepted"):
            frequency_error = self._local_frequency_error(profile)
            if frequency_error is not None:
                return frequency_error
        if not self.faults.on("local_load_balancing_profile_accepted"):
            balancing_error = self._local_load_balancing_error(profile)
            if balancing_error is not None:
                return balancing_error
        profile_id = profile.get("id")
        if profile_id is None:
            return {"status": "Rejected"}
        schedule = self._profile_schedule(profile)
        periods = (schedule or {}).get("chargingSchedulePeriod") or []
        requested_mode = (periods[0] if periods else {}).get("operationMode")
        if requested_mode and requested_mode != self.operation_mode and not self.faults.on(
            "operation_mode_change_not_reported"
        ):
            # K01.FR.110: a changed operation mode reaches the CSMS on the running transaction.
            self.operation_mode = requested_mode
            for key in list(self.transactions):
                self._spawn(
                    self._tx_update(key, "OperationModeChanged"), name="cp-operation-mode"
                )
        self._apply_local_time(profile)
        wants_sleep = any(
            period.get("evseSleep") and (period.get("operationMode") or "") == "Idle" for period in periods
        )
        if wants_sleep and self.cfg.evse_sleep_supported and not self.faults.on("evse_sleep_not_entered"):
            self.evse_sleep = True
        self.invalid_profiles.discard(profile_id)
        has_mode = any(period.get("operationMode") for period in periods)
        if has_mode or profile.get("chargingProfileKind") == "Dynamic":
            # A dynamic schedule records when its limits were last updated (2.1).
            profile["dynUpdateTime"] = utc_now()
        if has_mode and not self.faults.on("dynamic_pull_skipped"):
            # Where the CSMS drives the setpoint, the station asks for the current one rather
            # than waiting to be told (K24). A setpoint or limit the CSMS pushed itself is
            # what the profile says, and is left alone.
            self._spawn(self.pull_dynamic_schedule_update(profile_id), name="cp-dynamic-pull")
        self._fill_external_periods(profile)
        # A profile with the same id replaces the old one.
        if self.faults.on("charging_profile_replace_appends"):
            profile_id = max(self.charging_profiles, default=0) + 1
        self.charging_profiles[profile_id] = dict(profile, evseId=evse_id)
        self.profile_installed_at[profile_id] = datetime.now(timezone.utc)
        if profile.get("chargingProfilePurpose") == "TxProfile" and not self.faults.on("no_schedule_after_tx_profile"):
            self._spawn(self._after_tx_profile(profile, evse_id), name="cp-ev-schedule")
        return {"status": "Accepted"}

    def _local_frequency_error(self, profile: dict) -> dict | None:
        """A LocalFrequency period carries a frequency curve and no power limit (Q08).

        The curve is what the EV follows, so a period without a baseline or without two
        curve points is refused as NoFreqWattCurve. A period that also carries a limit,
        a discharge limit or a setpoint is refused as InvalidSchedule: two ways of saying
        how much power to take cannot both be in force.
        """
        periods = (self._profile_schedule(profile) or {}).get("chargingSchedulePeriod") or []
        forbidden = (
            "limit",
            "limit_L2",
            "limit_L3",
            "dischargeLimit",
            "dischargeLimit_L2",
            "dischargeLimit_L3",
            "setpoint",
            "setpoint_L2",
            "setpoint_L3",
            "setpointReactive",
            "setpointReactive_L2",
            "setpointReactive_L3",
        )
        for period in periods:
            if (period.get("operationMode") or "") != "LocalFrequency":
                continue
            curve = period.get("v2xFreqWattCurve") or []
            if period.get("v2xBaseline") is None or len(curve) < 2:
                return {"status": "Rejected", "statusInfo": {"reasonCode": "NoFreqWattCurve"}}
            if any(period.get(field) is not None for field in forbidden):
                return {"status": "Rejected", "statusInfo": {"reasonCode": "InvalidSchedule"}}
        return None

    def _local_load_balancing_error(self, profile: dict) -> dict | None:
        """A LocalLoadBalancing period needs every threshold the station balances against (Q09).

        The station cannot balance against a threshold it does not have, so a profile that asks
        for local load balancing while one of the four configured values is empty is refused
        as MissingDevModelInfo rather than silently ignored.
        """
        periods = (self._profile_schedule(profile) or {}).get("chargingSchedulePeriod") or []
        for period in periods:
            if (period.get("operationMode") or "") != "LocalLoadBalancing":
                continue
            if "LocalLoadBalancing" not in self.cfg.v2x_operation_modes:
                # The station does not do local load balancing at all, so it says so (Q09.FR.01).
                if self.faults.on("unsupported_load_balancing_accepted"):
                    continue
                return {"status": "Rejected", "statusInfo": {"reasonCode": "UnsupportedParam"}}
            for instance in ("UpperThreshold", "LowerThreshold", "UpperOffset", "LowerOffset"):
                value = self.device_model.get_value("V2XChargingCtrlr", "V2XLocalLoadBalancing", instance=instance)
                if value in (None, ""):
                    return {"status": "Rejected", "statusInfo": {"reasonCode": "MissingDevModelInfo"}}
        return None

    def _fill_external_periods(self, profile: dict) -> None:
        """Fill the periods an external system drives with the values it currently imposes (Q05)."""
        schedule = profile.get("chargingSchedule") or {}
        if isinstance(schedule, list):
            schedule = schedule[0] if schedule else {}
        for period in schedule.get("chargingSchedulePeriod") or []:
            mode = period.get("operationMode") or ""
            if mode == "ExternalLimits" and period.get("limit") is None and self.external_limits:
                period["limit"] = self.external_limits.get("limit")
                if self.external_limits.get("dischargeLimit") is not None:
                    period["dischargeLimit"] = self.external_limits["dischargeLimit"]
            elif mode == "ExternalSetpoint" and period.get("setpoint") is None and self.external_setpoint:
                period["setpoint"] = self.external_setpoint.get("setpoint")
                if self.external_setpoint.get("setpointReactive") is not None:
                    period["setpointReactive"] = self.external_setpoint["setpointReactive"]

    async def pull_dynamic_schedule_update(self, profile_id: int) -> dict:
        """Ask the CSMS for the current setpoint of a dynamic schedule (K28.FR.08)."""
        response = await self._send("PullDynamicScheduleUpdate", {"chargingProfileId": profile_id})
        profile = self.charging_profiles.get(profile_id)
        if profile is None or response.get("status") != "Accepted":
            return response
        if self.faults.on("dynamic_schedule_pull_ignored"):
            return response
        update = response.get("scheduleUpdate") or {}
        schedule = profile.get("chargingSchedule") or {}
        if isinstance(schedule, list):
            schedule = schedule[0] if schedule else {}
        periods = schedule.get("chargingSchedulePeriod") or []
        mode = periods[0].get("operationMode") if periods else None
        if periods and update.get("limit") is not None and mode in (None, "CentralSetpoint"):
            periods[0]["limit"] = update["limit"]
        # A V2X schedule is driven by a setpoint rather than a limit (Q07).
        for field in ("setpoint", "setpointReactive", "dischargeLimit"):
            if periods and update.get(field) is not None:
                periods[0][field] = update[field]
        if not self.faults.on("dyn_update_time_not_reported"):
            profile["dynUpdateTime"] = utc_now()
        return response

    async def _on_update_dynamic_schedule(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        payload = call.payload or {}
        profile_id = payload.get("chargingProfileId")
        profile = self.charging_profiles.get(profile_id)
        if profile is None:
            return {"status": "Rejected"}
        schedule = profile.get("chargingSchedule") or {}
        if isinstance(schedule, list):
            schedule = schedule[0] if schedule else {}
        dynamic = profile.get("chargingProfileKind") == "Dynamic" or any(
            period.get("operationMode") for period in (schedule.get("chargingSchedulePeriod") or [])
        )
        if not dynamic:
            # There is no dynamic schedule here for the CSMS to update.
            return {"status": "Rejected"}
        if self.faults.on("dynamic_schedule_update_ignored"):
            return {"status": "Accepted"}
        update = payload.get("scheduleUpdate") or {}
        schedule = profile.get("chargingSchedule") or {}
        if isinstance(schedule, list):
            schedule = schedule[0] if schedule else {}
        periods = schedule.get("chargingSchedulePeriod") or []
        mode = periods[0].get("operationMode") if periods else None
        if periods and update.get("limit") is not None and mode in (None, "CentralSetpoint"):
            periods[0]["limit"] = update["limit"]
        # A V2X schedule is driven by a setpoint rather than a limit (Q07).
        for field in ("setpoint", "setpointReactive", "dischargeLimit"):
            if periods and update.get(field) is not None:
                periods[0][field] = update[field]
        if not self.faults.on("dyn_update_time_not_reported"):
            profile["dynUpdateTime"] = utc_now()
        return {"status": "Accepted"}

    async def _on_clear_charging_profile(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        payload = call.payload or {}
        if self.faults.on("clear_ends_transaction"):
            for key, transaction in list(self.transactions.items()):
                await self._tx_stop(key, "StopAuthorized", "Local", charging_state="EVConnected")
        profile_id = payload.get("chargingProfileId")
        if profile_id is not None:
            present = profile_id in self.charging_profiles
            if not self.faults.on("charging_profile_clear_ignored"):
                self.charging_profiles.pop(profile_id, None)
            if not present and not self.faults.on("clear_profile_unknown_accepted"):
                return {"status": "Unknown"}
            return {"status": "Accepted"}
        criteria = payload.get("chargingProfileCriteria") or {}
        removed = 0
        if self.faults.on("clear_criteria_match_too_much"):
            criteria = {"chargingProfilePurpose": criteria.get("chargingProfilePurpose")}
        for stored_id, profile in list(self.charging_profiles.items()):
            if criteria.get("evseId") is not None and profile.get("evseId") != criteria["evseId"]:
                continue
            if criteria.get("stackLevel") is not None and profile.get("stackLevel") != criteria["stackLevel"]:
                continue
            if criteria.get("chargingProfilePurpose") and profile.get("chargingProfilePurpose") != criteria[
                "chargingProfilePurpose"
            ]:
                continue
            self.charging_profiles.pop(stored_id, None)
            removed += 1
            if self.faults.on("clear_criteria_partial"):
                # Only the first matching profile goes, which a report then reveals.
                break
        if removed or self.faults.on("clear_profile_unknown_accepted"):
            return {"status": "Accepted"}
        return {"status": "Unknown"}

    async def _on_get_charging_profiles(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        payload = call.payload or {}
        criteria = payload.get("chargingProfile") or {}
        found = []
        held = list(self.charging_profiles.values())
        if not self.faults.on("external_constraints_not_reported"):
            held.extend(self.external_constraints.values())
        for profile in held:
            if (
                criteria.get("chargingProfileId") is not None
                and profile.get("id") not in _as_list(criteria["chargingProfileId"])
                and not self.faults.on("charging_profile_id_filter_ignored")
            ):
                continue
            if (
                criteria.get("stackLevel") is not None
                and profile.get("stackLevel") != criteria["stackLevel"]
                and not self.faults.on("charging_profile_stack_filter_ignored")
                and not self.faults.on("charging_profile_combined_filter_ignored")
            ):
                continue
            if (
                criteria.get("chargingProfilePurpose")
                and profile.get("chargingProfilePurpose") != criteria["chargingProfilePurpose"]
                and not self.faults.on("charging_profile_purpose_filter_ignored")
            ):
                continue
            if (
                criteria.get("chargingLimitSource")
                and (profile.get("chargingLimitSource") or "CSO")
                not in _as_list(criteria["chargingLimitSource"])
                and not self.faults.on("charging_limit_source_filter_ignored")
            ):
                continue
            if criteria.get("evseId") is not None and profile.get("evseId") != criteria["evseId"]:
                continue
            found.append(profile)
        if not found:
            return {"status": "NoProfiles"}
        if not self.faults.on("charging_profiles_not_reported"):
            # The station answers first and then pushes the profiles back, one call per EVSE.
            asyncio.create_task(self._report_charging_profiles(int(payload.get("requestId") or 0), found))
        return {"status": "Accepted"}

    async def _report_charging_profiles(self, request_id: int, profiles: list[dict]) -> None:
        if self.faults.on("charging_profiles_reported_for_one_evse_only") and len(profiles) > 1:
            profiles = profiles[:1]
        by_evse: dict[int, list[dict]] = {}
        for profile in profiles:
            by_evse.setdefault(int(profile.get("evseId") or 0), []).append(profile)
        for evse_id, items in by_evse.items():
            entries = []
            for profile in items:
                schedule = profile.get("chargingSchedule")
                if isinstance(schedule, dict):
                    schedule = [schedule]
                # Everything the profile carries goes back, except the two fields that
                # belong to the request in 2.1; the schedule becomes an array.
                entry = {
                    key: value
                    for key, value in profile.items()
                    if key not in ("evseId", "chargingLimitSource")
                }
                entry["chargingSchedule"] = schedule or []
                entries.append(entry)
            source = items[0].get("chargingLimitSource") or "CSO"
            await self._send(
                "ReportChargingProfiles",
                {
                    "requestId": request_id,
                    "evseId": evse_id,
                    "chargingLimitSource": source,
                    "chargingProfile": entries,
                    "tbc": False,
                },
            )

    def _profile_window(self, profile: dict, start: datetime) -> tuple[float, float]:
        """When the profile applies, as offsets in seconds from the schedule start."""

        def offset(value) -> float | None:
            if not value:
                return None
            try:
                when = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            except ValueError:
                return None
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            return (when - start).total_seconds()

        schedule = profile.get("chargingSchedule") or {}
        if isinstance(schedule, list):
            schedule = schedule[0] if schedule else {}
        begin = offset(profile.get("validFrom"))
        end = offset(profile.get("validTo"))
        if end is None:
            end = float("inf")
        if begin is None:
            # A Relative or Dynamic schedule starts when the station installed it; the others
            # start with the schedule the CSMS sent.
            begin = 0.0
            if profile.get("chargingProfileKind") in ("Relative", "Dynamic"):
                installed = self.profile_installed_at.get(profile.get("id"))
                if installed is not None:
                    begin = (installed - start).total_seconds()
        duration = schedule.get("duration")
        if duration and not self.faults.on("schedule_duration_ignored"):
            # A schedule stops applying when its own duration has run out (Q05.FR.07).
            end = min(end, begin + float(duration))
        if (
            profile.get("chargingProfileKind") == "Absolute"
            and schedule.get("startSchedule")
            and not self.faults.on("start_schedule_ignored")
        ):
            schedule_start = offset(schedule.get("startSchedule"))
            if schedule_start is not None:
                begin = max(begin, schedule_start)
        return begin, end

    def _profile_periods(self, profile: dict, start: datetime) -> list[tuple[float, float, str, dict]]:
        """(offset seconds, limit) pairs for one profile, relative to the schedule start."""
        schedule = profile.get("chargingSchedule") or {}
        if isinstance(schedule, list):
            schedule = schedule[0] if schedule else {}
        base = 0.0
        if (
            profile.get("chargingProfileKind") == "Absolute"
            and schedule.get("startSchedule")
            and not self.faults.on("start_schedule_ignored")
        ):
            try:
                when = datetime.fromisoformat(str(schedule["startSchedule"]).replace("Z", "+00:00"))
                if when.tzinfo is None:
                    when = when.replace(tzinfo=timezone.utc)
                # A schedule that began in the past keeps its remaining periods: they move
                # forward by the elapsed time rather than staying at their own offsets.
                base = (when - start).total_seconds()
            except ValueError:
                base = 0.0
        if (
            schedule.get("randomizedDelay")
            and self.faults.on("randomized_delay_applied_without_transaction")
            and not self.transactions
        ):
            base += float(schedule["randomizedDelay"])
        delay = self._randomized_delay(profile)
        periods = []
        for period in schedule.get("chargingSchedulePeriod") or []:
            offset = base + float(period.get("startPeriod") or 0)
            if delay and float(period.get("startPeriod") or 0) > 0:
                # The first period keeps its start and lasts the drawn delay longer.
                offset += delay
            # A V2X schedule carries a setpoint, negative when the EV discharges; a
            # plain one carries a limit.
            if period.get("setpoint") is not None:
                periods.append((offset, float(period.get("setpoint") or 0.0), "setpoint", period))
            else:
                periods.append((offset, float(period.get("limit") or 0.0), "limit", period))
        return periods or [(0.0, 0.0, "limit", {})]

    def _apply_max_offline_duration(self) -> None:
        """A profile that may not outlive an offline period is invalid once it has (K01.FR.101)."""
        if self._offline_since is None:
            return
        offline_for = time.monotonic() - self._offline_since
        self._offline_since = None
        if self.faults.on("max_offline_duration_ignored"):
            return
        for profile_id, profile in self.charging_profiles.items():
            limit = profile.get("maxOfflineDuration")
            if not profile.get("invalidAfterOfflineDuration") or limit is None:
                continue
            if offline_for >= float(limit):
                self.invalid_profiles.add(profile_id)
                self.events.append(
                    f"profile {profile_id} invalid: offline for {offline_for:.1f}s, maxOfflineDuration {limit}"
                )

    @staticmethod
    def _external_control_mode(profile: dict, value: float, kind: str) -> bool:
        """Whether this schedule runs in a control mode that supersedes plain charging.

        That covers the modes a locally connected system drives (ExternalLimits, ExternalSetpoint)
        and the ones the CSMS drives for V2X (CentralFrequency and the rest of the V2X modes): in
        both, a higher stack level is the authority for as long as its schedule applies.
        """
        schedule = profile.get("chargingSchedule") or {}
        if isinstance(schedule, list):
            schedule = schedule[0] if schedule else {}
        modes = {
            (period.get("operationMode") or "ChargingOnly")
            for period in schedule.get("chargingSchedulePeriod") or []
        }
        return bool(modes - {"ChargingOnly"})

    def composite_schedule(self, evse_id: int, duration: int, unit: str) -> dict:
        """The schedule a charge on this EVSE would follow: the lowest limit that applies."""
        applicable = [
            profile
            for profile in self.charging_profiles.values()
            if profile.get("evseId") in (0, evse_id)
            and profile.get("chargingProfilePurpose")
            in ("ChargingStationMaxProfile", "TxDefaultProfile", "TxProfile")
            and profile.get("id") not in self.invalid_profiles
        ]
        # Every valid profile contributes and the lowest limit wins at each step,
        # whatever its stack level (TC_K_40_CS, TC_K_39_CS).
        start = datetime.now(timezone.utc)
        if not applicable:
            return {
                "evseId": evse_id,
                "duration": duration,
                "scheduleStart": start.isoformat().replace("+00:00", "Z"),
                "chargingRateUnit": unit,
                "chargingSchedulePeriod": [{"startPeriod": 0, "limit": self.cfg.local_limit_amps}],
            }
        if self.faults.on("profile_ignored_for_running_transaction") and self.transactions.get((evse_id, 1)) is not None:
            applicable = [p for p in applicable if p.get("chargingProfilePurpose") != "TxDefaultProfile"]
        if self.faults.on("max_profile_not_applied"):
            applicable = [p for p in applicable if p.get("chargingProfilePurpose") != "ChargingStationMaxProfile"]
        if self.faults.on("tx_profile_not_applied"):
            applicable = [p for p in applicable if p.get("chargingProfilePurpose") != "TxProfile"]
        if any(
            tx.transaction_id in self.priority_charging for tx in self.transactions.values()
        ) and not self.faults.on("priority_profile_not_applied"):
            # Priority charging replaces the transaction's own default while it is on (K22).
            priority = [
                profile
                for profile in self.charging_profiles.values()
                if profile.get("chargingProfilePurpose") == "PriorityCharging"
                and profile.get("evseId") in (0, evse_id)
            ]
            applicable = [
                profile
                for profile in applicable
                if profile.get("chargingProfilePurpose") == "ChargingStationMaxProfile"
            ] + priority
        if self.faults.on("composite_ignores_stacking") and len(applicable) > 1:
            applicable = [max(applicable, key=lambda profile: profile.get("stackLevel") or 0)]
        windows = {id(profile): self._profile_window(profile, start) for profile in applicable}
        boundaries = {0.0}
        for profile in applicable:
            begin, end = windows[id(profile)]
            if 0 <= begin < duration:
                boundaries.add(begin)
            if 0 <= end < duration:
                boundaries.add(end)
            for offset, _value, _kind, _period in self._profile_periods(profile, start):
                if 0 <= offset < duration:
                    boundaries.add(offset)
        periods = []
        for offset in sorted(boundaries):
            # Within one purpose the profile with the highest stack level wins; a purpose that
            # has no profile applying here simply does not contribute (Q05.FR.07, TC_Q_113).
            by_purpose: dict[str, list[tuple[int, float, str, bool, dict]]] = {}
            for profile in applicable:
                begin, end = windows[id(profile)]
                if self.faults.on("validity_window_ignored"):
                    begin, end = 0.0, float("inf")
                if not (begin <= offset < end):
                    continue
                active: tuple[float, str, dict] | None = None
                for period_offset, value, kind, raw in self._profile_periods(profile, start):
                    if period_offset <= offset:
                        active = (value, kind, raw)
                    else:
                        break
                if active is not None:
                    purpose = profile.get("chargingProfilePurpose") or ""
                    external = self._external_control_mode(profile, active[0], active[1])
                    by_purpose.setdefault(purpose, []).append(
                        (
                            int(profile.get("stackLevel") or 0),
                            self._soc_capped_limit(profile, active[0], active[1]),
                            active[1],
                            external,
                            active[2],
                        )
                    )
            candidates: list[tuple[float, str, dict]] = []
            for entries in by_purpose.values():
                # A schedule that hands control to a locally connected system supersedes the
                # lower stack levels of its purpose for as long as it applies (TC_Q_113); plain
                # limits stack by taking the lowest one at each step (TC_K_40).
                external = [entry for entry in entries if entry[3]]
                if external:
                    _level, limit, kind, _external, period = max(external, key=lambda entry: entry[0])
                    candidates.append((limit, kind, period))
                else:
                    candidates.extend((limit, kind, period) for _level, limit, kind, _external, period in entries)
            values = [(limit, kind) for limit, kind, _period in candidates]
            chosen_period: dict = {}
            if not values:
                chosen, kind = self.cfg.local_limit_amps, "limit"
            elif self.faults.on("composite_uses_highest_limit"):
                chosen, kind = max(values)
                chosen_period = max(candidates, key=lambda entry: entry[0])[2]
            else:
                chosen, kind = min(values)
                chosen_period = min(candidates, key=lambda entry: entry[0])[2]
            if kind == "setpoint" and self.faults.on("v2x_setpoint_not_reported"):
                periods.append({"startPeriod": int(offset), "limit": chosen})
            else:
                period: dict = {"startPeriod": int(offset), kind: chosen}
                if getattr(self, "schedule_operation_mode", False):
                    # 2.1 carries the mode each period runs in, and the discharge limit it allows.
                    period["operationMode"] = chosen_period.get("operationMode") or "ChargingOnly"
                    if chosen_period.get("dischargeLimit") is not None:
                        period["dischargeLimit"] = chosen_period["dischargeLimit"]
                periods.append(period)
        return {
            "evseId": evse_id,
            "duration": duration,
            "scheduleStart": start.isoformat().replace("+00:00", "Z"),
            "chargingRateUnit": unit,
            "chargingSchedulePeriod": periods,
        }

    async def _on_get_composite_schedule(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        payload = call.payload or {}
        evse_id = payload.get("evseId", 0)
        evse_count = max((key[0] for key in self.evs), default=0)
        if evse_id > evse_count and not self.faults.on("composite_schedule_unknown_evse_accepted"):
            return {"status": "Rejected"}
        duration = int(payload.get("duration") or 0)
        unit = payload.get("chargingRateUnit")
        if not unit:
            # A station that declares more than one rate unit answers in the first one it offers.
            supported = sorted(self._supported_rate_units())
            unit = "A" if "A" in supported else (supported[0] if supported else "A")
        if unit not in self._supported_rate_units() and not self.faults.on(
            "composite_schedule_unsupported_unit_accepted"
        ):
            return {"status": "Rejected"}
        if self.faults.on("composite_schedule_without_profiles_rejected") and not self.charging_profiles:
            # The defect this case names: no profile installed means no answer.
            return {"status": "Rejected"}
        return {"status": "Accepted", "schedule": self.composite_schedule(evse_id, duration, unit)}

    async def _on_send_local_list(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        if self.faults.on("send_local_list_failed"):
            return {"status": "Failed"}
        return self.auth.local_list.apply(call.payload, self.faults.on)

    async def _on_get_local_list_version(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        if self.faults.on("get_local_list_version_zero"):
            return {"versionNumber": 0}
        # A disabled local list has no version to report, whatever it still holds.
        if not self.auth.local_list.enabled and not self.faults.on("local_list_version_ignores_disabled"):
            return {"versionNumber": 0}
        return {"versionNumber": self.auth.local_list.version}

    async def _on_clear_cache(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        if not self.device_model.get_bool("AuthCacheCtrlr", "Enabled") and not self.faults.on(
            "clear_cache_accepted_when_disabled"
        ):
            return {"status": "Rejected"}
        if self.faults.on("clear_cache_failed"):
            return {"status": "Rejected"}
        if not self.faults.on("clear_cache_keeps_entries"):
            self.auth.cache.clear()
        return {"status": "Accepted"}

    # -------------------------------------------------------- certificates (A)
    async def _request_certificate(self, requested: str) -> None:
        if requested == "SignV2G20Certificate":
            certificate_type = "V2G20Certificate"
        elif requested == "SignV2GCertificate":
            certificate_type = "V2GCertificate"
        else:
            certificate_type = "ChargingStationCertificate"
        self._sign_wait_minimum = self.device_model.get_int("SecurityCtrlr", "CertSigningWaitMinimum", 5)
        self._sign_repeat_times = self.device_model.get_int("SecurityCtrlr", "CertSigningRepeatTimes", 1)
        self._sign_pending = certificate_type
        if self.faults.on("sign_certificate_no_csr"):
            return
        await self._send_sign_certificate(certificate_type)
        if self._sign_task is not None and not self._sign_task.done():
            self._sign_task.cancel()
        self._sign_task = self._spawn(self._sign_retry_loop(certificate_type), name="cp-sign-retry")

    async def _send_sign_certificate(self, certificate_type: str) -> dict:
        csr_name = "cp-renewal-csr.pem"
        if certificate_type == "V2G20Certificate":
            # ISO 15118-20: an elliptic curve key, and the request identifies itself so the
            # CSMS can answer the renewal it was asked for.
            csr_name = "cp-v2g-csr.pem"
        elif certificate_type == "V2GCertificate" and not self.faults.on("v2g_csr_without_secc_id"):
            # ISO 15118 wants an elliptic curve key, and the SECC id in the common
            # name when the station has one; the fixture is generated that way.
            csr_name = "cp-v2g-csr.pem"
        csr = (CERT_DIR / csr_name).read_text(encoding="utf-8")
        self.last_csr_name = csr_name
        self.sign_certificate_requests.append(time.monotonic())
        payload: dict = {"csr": csr, "certificateType": certificate_type}
        if certificate_type == "V2G20Certificate" and not self.faults.on("v2g20_sign_certificate_without_request_id"):
            self._certificate_request_id = getattr(self, "_certificate_request_id", 0) + 1
            payload["requestId"] = self._certificate_request_id
        response = await self._send("SignCertificate", payload)
        if response.get("status") == "Rejected" and not self.faults.on("retry_after_rejected_sign_certificate"):
            self._sign_pending = None
        return response

    async def _sign_retry_loop(self, certificate_type: str) -> None:
        if self.faults.on("no_sign_certificate_retry"):
            return
        attempt = 0
        while self._sign_pending == certificate_type and attempt < self._sign_repeat_times:
            attempt += 1
            await asyncio.sleep(max(0.05, self._sign_wait_minimum) * (2 ** (attempt - 1)))
            if self._sign_pending != certificate_type:
                return
            await self._send_sign_certificate(certificate_type)

    async def _on_certificate_signed(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        chain_text = call.payload.get("certificateChain") or ""
        certificate_type = call.payload.get("certificateType") or self._sign_pending or "ChargingStationCertificate"
        try:
            chain = x509.certificates_in(chain_text)
        except x509.X509Error as exc:
            await self.security_event("InvalidChargingStationCertificate", str(exc))
            return {"status": "Rejected"}
        if not chain:
            await self.security_event("InvalidChargingStationCertificate", "empty certificate chain")
            return {"status": "Rejected"}
        check = x509.verify_chain(chain, self.roots)
        if not check.ok and not self.faults.on("accept_invalid_certificate_signed"):
            await self.security_event("InvalidChargingStationCertificate", check.reason)
            return {"status": "Rejected"}
        if certificate_type in ("V2GCertificate", "V2G20Certificate"):
            self.installed.setdefault(certificate_type, []).append(chain[0])
            # The chain is what ISO 15118 installed: the leaf and everything under it.
            self.installed_chains.setdefault("V2GCertificateChain", []).append(chain)
        else:
            self.installed.setdefault("ChargingStationCertificate", []).append(chain[0])
            self.own_certificate = chain[0]
        self._sign_pending = None
        return {"status": "Accepted"}

    async def _on_install_certificate(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        certificate_type = call.payload.get("certificateType") or "CSMSRootCertificate"
        try:
            cert = x509.first_certificate(call.payload.get("certificate") or "")
        except x509.X509Error:
            if self.faults.on("install_invalid_certificate_accepted"):
                return {"status": "Accepted"}
            return {"status": "Rejected", "statusInfo": {"reasonCode": "InvalidCertificate"}}
        if self.device_model.get_bool("SecurityCtrlr", "AdditionalRootCertificateCheck") and not self.faults.on(
            "additional_root_check_skipped"
        ):
            if not cert.is_ca or not cert.valid_at():
                return {"status": "Rejected", "statusInfo": {"reasonCode": "InvalidCertificate"}}
        if self.faults.on("install_certificate_rejected"):
            return {"status": "Rejected"}
        not_stored = any(
            self.faults.on(name) and certificate_type == kind
            for name, kind in (
                ("install_csms_root_not_stored", "CSMSRootCertificate"),
                ("install_manufacturer_root_not_stored", "ManufacturerRootCertificate"),
                ("install_v2g_root_not_stored", "V2GRootCertificate"),
                ("install_mo_root_not_stored", "MORootCertificate"),
            )
        )
        if not not_stored:
            self.installed.setdefault(certificate_type, []).append(cert)
        if certificate_type == "CSMSRootCertificate":
            self._pending_root = cert
        return {"status": "Accepted"}

    async def _on_get_installed_certificate_ids(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        # The 2.0.1 schema types certificateType as an array, and omitting it asks for every
        # type. A bare string is what an older caller sends, and is read as one type.
        requested_types = call.payload.get("certificateType")
        requested = (
            {requested_types} if isinstance(requested_types, str) else set(requested_types or [])
        )
        chains = []
        sources = {key: list(value) for key, value in self.installed.items()}
        # The configured roots and the installed ones are the same list to a caller.
        merged = {cert.serial.upper(): cert for cert in list(self.roots) + sources.get("CSMSRootCertificate", [])}
        sources["CSMSRootCertificate"] = list(merged.values())
        if self.faults.on("csms_root_not_listed"):
            sources.pop("CSMSRootCertificate", None)
        if self.faults.on("manufacturer_root_not_listed"):
            sources.pop("ManufacturerRootCertificate", None)
        if self.faults.on("oem_root_not_listed"):
            sources.pop("OEMRootCertificate", None)
        if self.faults.on("both_roots_not_listed"):
            sources.pop("ManufacturerRootCertificate", None)
        if self.faults.on("all_types_incomplete"):
            for key in list(sources):
                if key != "CSMSRootCertificate":
                    sources.pop(key, None)
        if not requested or "V2GCertificateChain" in requested:
            for chain in self.installed_chains.get("V2GCertificateChain", []):
                leaf, children = chain[0], chain[1:]
                entry: dict = {
                    "certificateType": "V2GCertificateChain",
                    "certificateHashData": {
                        "hashAlgorithm": "SHA256",
                        "issuerNameHash": _sha256_hex(leaf.issuer.get("2.5.4.3", "")),
                        "issuerKeyHash": _sha256_hex(leaf.issuer.get("2.5.4.3", "") + "key"),
                        "serialNumber": leaf.serial.upper(),
                    },
                }
                if children and not self.faults.on("v2g_chain_listed_without_children"):
                    entry["childCertificateHashData"] = [
                        {
                            "hashAlgorithm": "SHA256",
                            "issuerNameHash": _sha256_hex(child.issuer.get("2.5.4.3", "")),
                            "issuerKeyHash": _sha256_hex(child.issuer.get("2.5.4.3", "") + "key"),
                            "serialNumber": child.serial.upper(),
                        }
                        for child in children
                    ]
                chains.append(entry)
        for certificate_type, certs in sources.items():
            if requested and certificate_type not in requested:
                continue
            for cert in certs:
                chains.append(
                    {
                        "certificateType": certificate_type,
                        "certificateHashData": {
                            "hashAlgorithm": "SHA256",
                            "issuerNameHash": _sha256_hex(cert.issuer.get("2.5.4.3", "")),
                            "issuerKeyHash": _sha256_hex(cert.issuer.get("2.5.4.3", "") + "key"),
                            "serialNumber": cert.serial.upper(),
                        },
                    }
                )
        if self.faults.on("installed_ids_wrong_type"):
            for chain in chains:
                chain["certificateType"] = "CSMSRootCertificate"
        if self.faults.on("installed_ids_omits_mo_root"):
            chains = [chain for chain in chains if chain.get("certificateType") != "MORootCertificate"]
        if not chains:
            if self.faults.on("not_found_with_empty_chain"):
                return {"status": "Accepted", "certificateHashDataChain": []}
            return {"status": "NotFound"}
        return {"status": "Accepted", "certificateHashDataChain": chains}

    async def _on_delete_certificate(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        wanted = call.payload.get("certificateHashData") or {}
        serial = str(wanted.get("serialNumber", "")).upper()
        if self.faults.on("delete_unknown_certificate_accepted"):
            return {"status": "Accepted"}
        for certificate_type, certs in self.installed.items():
            if self.faults.on("delete_certificate_not_removed") and any(c.serial.upper() == serial for c in certs):
                return {"status": "Accepted"}
            remaining = [cert for cert in certs if cert.serial.upper() != serial]
            if len(remaining) != len(certs):
                if self.faults.on("delete_certificate_failed"):
                    return {"status": "Failed"}
                self.installed[certificate_type] = remaining
                return {"status": "Accepted"}
        if self.faults.on("station_certificate_deleted") and any(
            cert.serial.upper() == serial for cert in self.roots
        ):
            self.roots = []
            self.installed["CSMSRootCertificate"] = []
            return {"status": "Accepted"}
        if any(cert.serial.upper() == serial for cert in self.roots):
            # M04.FR.06: the certificate the station needs to stay connected is not deleted,
            # and the answer says so - Failed, not NotFound, which would claim the station does
            # not hold a certificate it is using right now.
            return {"status": "Failed"}
        return {"status": "NotFound"}

    # -------------------------------------------------- customer information (N)
    def _customer_record(self, token: str | None) -> str:
        rows = [t for t in self.transaction_history if token in (None, t.id_token)]
        return ";".join(f"{t.transaction_id}:{t.energy_wh:.0f}Wh" for t in rows)

    async def _on_customer_information(self, call: rpc.Call) -> dict:
        """The one action for a customer's data: report it, clear it, or both (N09, N10).

        ``report`` asks for what the station holds, ``clear`` removes it, and a request may
        ask for both, which is why the document has one action and not two.
        """
        payload = call.payload or {}
        if payload.get("clear"):
            return await self._clear_customer_information(call)
        if payload.get("customerCertificate") is not None:
            # Report only, for a certificate: the same path with nothing to clear.
            return await self._clear_customer_information(call)
        return await self._report_customer_information(call)

    @staticmethod
    def _customer_reference(payload: dict) -> str | None:
        """Which customer the request names: an idToken, a certificate, or its own identifier."""
        token = (payload.get("idToken") or {}).get("idToken")
        if token:
            return token
        return payload.get("customerIdentifier")

    async def _report_customer_information(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        if not self.cfg.customer_information_supported and not self.faults.on(
            "customer_information_processed_anyway"
        ):
            # The station cannot process the request and says so rather than pretending: N09.FR.03
            # names Rejected, not Invalid, and Table 380 has the OCTT answer Rejected.
            return {"status": "Rejected"}
        request_id = call.payload.get("requestId")
        token = self._customer_reference(call.payload)
        data = "" if self.faults.on("customer_information_empty") else self._customer_record(token)
        if not (self.faults.on("no_data_notification_missing") and not data):
            self._spawn(self._notify_customer_information(request_id, data), name="cp-customer-information")
        return {"status": "Accepted"}

    async def _notify_customer_information(self, request_id, data: str) -> None:
        await self._send(
            "NotifyCustomerInformation",
            # seqNo and generatedAt are required on this notification in both documents.
            {"requestId": request_id, "data": data, "seqNo": 0, "generatedAt": utc_now(), "tbc": False},
        )

    def _matching_certificates(self, criteria: dict) -> list[str]:
        """The EMAIDs of the held contract certificates the request's hash data names."""
        serial = (criteria or {}).get("serialNumber")
        issuer_hash = (criteria or {}).get("issuerNameHash")
        matches = []
        for emaid, entry in self.contract_certificates.entries.items():
            hash_data = self._hash_data_of(entry.certificate)
            if serial is not None and hash_data["serialNumber"] != str(serial).upper():
                continue
            if issuer_hash is not None and hash_data["issuerNameHash"] != issuer_hash:
                continue
            matches.append(emaid)
        return matches

    def _forget_certificates(self, emaids: list[str]) -> None:
        if self.faults.on("customer_certificate_not_cleared"):
            return
        for emaid in emaids:
            self.contract_certificates.entries.pop(emaid, None)

    async def _clear_customer_information(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        if not self.cfg.customer_information_supported and not self.faults.on(
            "customer_information_processed_anyway"
        ):
            # A request the station cannot process is answered Rejected (N10.FR.05).
            return {"status": "Rejected"}
        report = bool(call.payload.get("report"))
        request_id = call.payload.get("requestId")
        token = self._customer_reference(call.payload)
        certificate = call.payload.get("customerCertificate")
        if certificate is not None:
            # N10.FR.09: report what the station holds for the certificate, then drop it.
            matches = self._matching_certificates(certificate)
            data = ";".join(
                f"{emaid}:{self._hash_data_of(self.contract_certificates.entries[emaid].certificate)['serialNumber']}"
                for emaid in matches
            )
            if bool(call.payload.get("clear")):
                self._forget_certificates(matches)
            silent = self.faults.on("clear_customer_information_silent") or (
                self.faults.on("clear_report_missing") and data
            )
            if (report and not silent) or self.faults.on("clear_without_report_notifies"):
                self._spawn(
                    self._notify_customer_information(request_id, data), name="cp-clear-customer-certificate"
                )
            return {"status": "Accepted"}
        data = self._customer_record(token)
        if not self.faults.on("clear_keeps_data"):
            self.transaction_history = [t for t in self.transaction_history if token not in (None, t.id_token)]
        silent = (
            self.faults.on("clear_customer_information_silent")
            or (self.faults.on("clear_report_missing") and data)
            or (self.faults.on("clear_no_data_notification_missing") and not data)
        )
        if (report and not silent) or self.faults.on("clear_without_report_notifies"):
            self._spawn(self._notify_customer_information(request_id, data), name="cp-clear-customer-information")
        return {"status": "Accepted"}

    # ------------------------------------------------------------ logging (N)
    # -------------------------------------------------- display messages (O)
    async def _on_set_display_message(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        message = (call.payload or {}).get("message") or {}
        message_id = message.get("id")
        if message_id is None:
            return {"status": "Rejected"}
        state = message.get("state")
        if (
            state
            and state not in self.cfg.display_message_states_supported
            and not self.faults.on("display_unsupported_state_accepted")
        ):
            # A state this station cannot show is refused by name (O01.FR.02).
            return {"status": "NotSupportedState"}
        priority = message.get("priority")
        if (
            self.faults.on("display_second_alwaysfront_rejected")
            and priority == "AlwaysFront"
            and any(stored.get("priority") == "AlwaysFront" for stored in self.display_messages.values())
        ):
            return {"status": "Rejected"}
        if (
            self.faults.on("display_multiple_infront_rejected")
            and priority == "InFront"
            and any(stored.get("priority") == "InFront" for stored in self.display_messages.values())
        ):
            return {"status": "Rejected"}
        if (
            self.faults.on("display_transaction_multiple_infront_rejected")
            and priority == "InFront"
            and message.get("transactionId") is not None
            and any(
                stored.get("priority") == "InFront"
                and stored.get("transactionId") == message.get("transactionId")
                for stored in self.display_messages.values()
            )
        ):
            return {"status": "Rejected"}
        if (
            self.faults.on("display_transaction_second_alwaysfront_rejected")
            and priority == "AlwaysFront"
            and message.get("transactionId") is not None
            and any(
                stored.get("priority") == "AlwaysFront"
                and stored.get("transactionId") == message.get("transactionId")
                for stored in self.display_messages.values()
            )
        ):
            return {"status": "Rejected"}
        if (
            priority is not None
            and priority not in self.cfg.display_priorities
            and not self.faults.on("display_unsupported_priority_accepted")
        ):
            # O01.FR.01: the station answers for what its display can do.
            return {"status": "NotSupportedPriority"}
        content = message.get("message")
        items = content if isinstance(content, list) else [content or {}]
        for item in list(items) + list(message.get("messageExtra") or []):
            language = (item or {}).get("language")
            if language and language not in self.cfg.display_languages and not self.faults.on(
                "display_unsupported_language_accepted"
            ):
                # O01.FR.18: a message in a language the display cannot show is refused.
                return {"status": "LanguageNotSupported"}
        message_format = (items[0] if items else {}).get("format")
        if (
            message_format is not None
            and message_format not in self.cfg.display_formats
            and not self.faults.on("display_unsupported_format_accepted")
        ):
            return {"status": "NotSupportedMessageFormat"}
        if self.faults.on("display_message_not_stored"):
            return {"status": "Accepted"}
        transaction_id = message.get("transactionId")
        if transaction_id is not None:
            running = {transaction.transaction_id for transaction in self.transactions.values()}
            if transaction_id not in running and not self.faults.on("display_message_unknown_transaction_accepted"):
                # O02.FR.01: a message for a transaction the station does not run is refused.
                return {
                    "status": "Rejected",
                    "statusInfo": {"reasonCode": "UnknownTransaction", "additionalInfo": transaction_id},
                }
        if self.faults.on("display_message_transaction_ignored"):
            message.pop("transactionId", None)
        if message_id in self.display_messages and self.faults.on("display_message_replace_appends"):
            # The old message stays; the replacement is dropped.
            return {"status": "Accepted"}
        self.display_messages[message_id] = message
        self._apply_driver_language(message)
        self.refresh_display()
        return {"status": "Accepted"}

    def _apply_driver_language(self, message: dict) -> None:
        """Show a message in the language the driver chose, when the CSMS sent it (O03.FR.05)."""
        language = self.driver_language.get(self._key())
        extras = message.get("messageExtra") or []
        if not language or not extras:
            return
        chosen = next(
            (extra for extra in extras if str(extra.get("language") or "").lower() == str(language).lower()),
            None,
        )
        if chosen is None or self.faults.on("display_language_preference_ignored"):
            return
        content = message.get("message")
        # 2.1 carries one MessageContentType; 2.0.1 and 1.6 carry a list.
        entries = content if isinstance(content, list) else ([content] if content else [])
        if entries:
            entries[0]["content"] = chosen.get("content")
            entries[0]["language"] = chosen.get("language")

    # ------------------------------------------------- display: time and screen
    def _display_now(self):
        return datetime.now(timezone.utc)

    def _display_message_is_due(self, message: dict, now) -> bool:
        """Whether a message is inside its validity window (O01.FR.06, O01.FR.07)."""
        start = _parse_ocpp_time(message.get("startDateTime"))
        end = _parse_ocpp_time(message.get("endDateTime"))
        if self.faults.on("display_message_ignores_start_time"):
            start = None
        if message.get("transactionId") is not None and self.faults.on("display_transaction_start_time_ignored"):
            start = None
        if start is not None and start > now:
            return False
        if end is not None and end <= now:
            return False
        return True

    def _prune_display_messages(self) -> int:
        """Drop messages whose end time has passed; the station removes out-dated messages."""
        if self.faults.on("display_expired_message_kept"):
            return 0
        now = self._display_now()
        if self.faults.on("display_transaction_end_time_kept"):
            # A message bound to a transaction outlives its end time.
            return 0
        expired = [
            message_id
            for message_id, message in self.display_messages.items()
            if (end := _parse_ocpp_time(message.get("endDateTime"))) is not None and end <= now
        ]
        for message_id in expired:
            self.display_messages.pop(message_id, None)
        return len(expired)

    def display_state(self) -> str:
        """The charging state a state-bound display message waits for."""
        if self.transactions:
            return "Charging"
        if any(status == "Unavailable" for status in self.connector_status.values()):
            return "Unavailable"
        return "Idle"

    def _display_state_applies(self, message: dict) -> bool:
        state = message.get("state")
        if not state:
            return True
        if any(
            self.faults.on(name)
            for name in (
                "display_charging_state_ignored",
                "display_idle_state_ignored",
                "display_unavailable_state_ignored",
            )
        ):
            return True
        return state == self.display_state()

    def refresh_display(self) -> None:
        """Show the highest-priority message that is due, most recent first."""
        self._prune_display_messages()
        now = self._display_now()
        due = [
            message
            for message in self.display_messages.values()
            if self._display_message_is_due(message, now)
            and self._display_state_applies(message)
            and not self.faults.on("display_message_not_shown")
        ]
        if not due:
            self.driver_display.pop("message", None)
            self.driver_display.pop("message_source", None)
            return
        order = {priority: index for index, priority in enumerate(self.cfg.display_priorities)}
        # A lower index is a more prominent priority; within one priority the newest wins.
        chosen = sorted(
            due,
            key=lambda message: (order.get(message.get("priority"), len(order)), -int(message.get("id") or 0)),
        )[0]
        content = chosen.get("message")
        if isinstance(content, list):
            content = content[0] if content else {}
        self.driver_display["message"] = (content or {}).get("content")
        self.driver_display["message_source"] = "csms"

    async def _on_get_display_messages(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        payload = call.payload or {}
        self._prune_display_messages()
        wanted = payload.get("id") or []
        priorities = payload.get("priority") or []
        states = payload.get("state") or []
        if self.faults.on("get_display_messages_ignores_id"):
            wanted = []
        if self.faults.on("get_display_messages_ignores_priority"):
            priorities = []
        if self.faults.on("get_display_messages_ignores_state"):
            states = []
        if wanted and self.faults.on("display_state_filter_ignored_with_id"):
            states = []
        if wanted and self.faults.on("display_priority_filter_ignored_with_id"):
            priorities = []
        found = [
            message for message_id, message in sorted(self.display_messages.items())
            if (not wanted or message_id in wanted)
            and (not priorities or message.get("priority") in priorities)
            and (not states or message.get("state") in states)
        ]
        if not found and wanted and self.faults.on("get_unknown_display_message_accepted"):
            return {"status": "Accepted"}
        if not found and not self.display_messages and self.faults.on("get_display_messages_empty_accepted"):
            return {"status": "Accepted"}
        if not found:
            if self.faults.on("get_display_messages_always_accepted"):
                return {"status": "Accepted"}
            return {"status": "Unknown"}
        if not self.faults.on("display_messages_not_reported"):
            self._spawn(
                self._notify_display_messages(payload.get("requestId"), found), name="cp-notify-display"
            )
        return {"status": "Accepted"}

    async def _notify_display_messages(self, request_id, messages: list[dict]) -> None:
        await self._send(
            "NotifyDisplayMessages",
            {"requestId": int(request_id or 0), "tbc": False, "messageInfo": messages},
        )

    async def _on_clear_display_message(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        message_id = (call.payload or {}).get("id")
        if message_id not in self.display_messages:
            if self.faults.on("clear_unknown_display_message_accepted"):
                return {"status": "Accepted"}
            return {"status": "Unknown"}
        if not self.faults.on("clear_display_message_ignored"):
            self.display_messages.pop(message_id, None)
            self.refresh_display()
        return {"status": "Accepted"}

    # ------------------------------------------------------------ DER control (R)
    @staticmethod
    def _der_field(control_type: str) -> str:
        """The ReportDERControl field a control of this type is reported under."""
        return {
            "FixedVar": "fixedVar",
            "FixedPFAbsorb": "fixedPFAbsorb",
            "FixedPFInject": "fixedPFInject",
            "LimitMaxDischarge": "limitMaxDischarge",
            "EnterService": "enterService",
            "FreqDroop": "freqDroop",
            "Gradients": "gradient",
        }.get(control_type, "curve")

    def _der_superseded(self, control: dict) -> list[str]:
        """The controls a new one replaces: same type and default-ness, lower priority number."""
        superseded = []
        for control_id, existing in self.der_controls.items():
            if control_id == control["controlId"]:
                continue
            if existing["controlType"] != control["controlType"]:
                continue
            if existing["isDefault"] != control["isDefault"]:
                continue
            if (existing.get("priority") or 0) >= (control.get("priority") or 0):
                continue
            superseded.append(control_id)
        return superseded

    def _der_is_due(self, control: dict) -> bool:
        """Whether a control applies now: no start time, or one that has passed."""
        start = _parse_ocpp_time(control.get("startTime"))
        return start is None or start <= self._display_now()

    async def _notify_der_alarm(self, control_type: str, *, alarm_ended: bool) -> None:
        """Report a grid event the station sees while a DER control applies (R05)."""
        payload: dict = {
            "controlType": control_type,
            "gridEventFault": "OverVoltage",
            "timestamp": utc_now(),
        }
        if alarm_ended:
            payload["alarmEnded"] = True
        await self._send("NotifyDERAlarm", payload)

    async def _notify_der_start_stop(self, control_id: str, started: bool, superseded: list[str]) -> None:
        if self.faults.on("der_start_not_notified"):
            return
        payload: dict = {"controlId": control_id, "started": started, "timestamp": utc_now()}
        if superseded:
            payload["supersededIds"] = superseded
        await self._send("NotifyDERStartStop", payload)

    async def _on_set_der_control(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        payload = call.payload or {}
        control_type = payload.get("controlType")
        if control_type not in self.cfg.der_control_types and not self.faults.on(
            "der_unsupported_control_accepted"
        ):
            return {"status": "NotSupported"}
        control = dict(payload)
        # 2.1 carries the priority inside the setting object; 1.6 and the station's own
        # bookkeeping use one at the top level, so lift it out of the setting.
        if "priority" not in control:
            for key in ("limitMaxDischarge", "fixedVar", "fixedPFInject", "fixedPFAbsorb", "curve", "gradient"):
                setting = control.get(key)
                if isinstance(setting, dict) and setting.get("priority") is not None:
                    control["priority"] = setting["priority"]
                    break
        superseded = self._der_superseded(control)
        if self.faults.on("der_supersede_not_reported"):
            superseded = []
        # A control that is running with a higher priority number supersedes the new one
        # instead of being replaced by it (R04.FR.20).
        active = [
            control_id
            for control_id, existing in self.der_controls.items()
            if existing["controlType"] == control["controlType"]
            and not existing["isDefault"]
            and not existing.get("isSuperseded")
            and existing.get("started")
            and (existing.get("priority") or 0) > (control.get("priority") or 0)
        ]
        if active and not self.faults.on("der_active_superseded_by_new"):
            new_is_superseded = True
        else:
            new_is_superseded = False
            for control_id in superseded:
                self.der_controls[control_id]["isSuperseded"] = True
                if self.der_controls[control_id].get("started"):
                    self.der_controls[control_id]["started"] = False
        stored = dict(control, isSuperseded=new_is_superseded)
        if not self.faults.on("der_control_not_stored"):
            self.der_controls[control["controlId"]] = stored
        if not control["isDefault"] and self._der_is_due(control) and not self.faults.on("der_alarm_missing"):
            self._spawn(
                self._notify_der_alarm(control["controlType"], alarm_ended=False), name="cp-der-alarm"
            )
        response: dict = {"status": "Accepted"}
        if new_is_superseded:
            response["supersededIds"] = [control["controlId"]]
        elif superseded:
            response["supersededIds"] = superseded
        if not control["isDefault"] and self._der_is_due(control):
            if new_is_superseded:
                self._spawn(
                    self._notify_der_start_stop(control["controlId"], False, active),
                    name="cp-der-startstop",
                )
            else:
                stored["started"] = True
                self._spawn(
                    self._notify_der_start_stop(control["controlId"], True, superseded),
                    name="cp-der-startstop",
                )
        return response

    async def _on_clear_der_control(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        payload = call.payload or {}
        control_type = payload.get("controlType")
        if control_type is not None and control_type not in self.cfg.der_control_types:
            return {"status": "NotSupported"}
        control_id = payload.get("controlId")
        is_default = payload.get("isDefault")
        matches = [
            key
            for key, control in self.der_controls.items()
            if (control_id is None or key == control_id)
            and (control_type is None or control["controlType"] == control_type)
            and (is_default is None or control["isDefault"] == is_default)
        ]
        if not matches:
            # Clearing everything of one default-ness is Accepted even when there is
            # nothing to clear; naming a control that is not held is NotFound (R04.FR.05).
            if control_id is None and control_type is None:
                return {"status": "Accepted"}
            return {"status": "NotFound"}
        cleared_types = {self.der_controls[key]["controlType"] for key in matches if key in self.der_controls}
        if not self.faults.on("der_clear_keeps_controls"):
            for key in matches:
                self.der_controls.pop(key, None)
        for control_type in cleared_types:
            if not self.faults.on("der_alarm_missing"):
                self._spawn(self._notify_der_alarm(control_type, alarm_ended=True), name="cp-der-alarm")
        return {"status": "Accepted"}

    async def _on_get_der_control(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        payload = call.payload or {}
        control_type = payload.get("controlType")
        if control_type is not None and control_type not in self.cfg.der_control_types:
            return {"status": "NotSupported"}
        control_id = payload.get("controlId")
        is_default = payload.get("isDefault")
        matches = [
            control
            for key, control in sorted(self.der_controls.items())
            if (control_id is None or key == control_id)
            and (control_type is None or control["controlType"] == control_type)
            and (is_default is None or control["isDefault"] == is_default)
        ]
        if not matches:
            return {"status": "NotFound"}
        if not self.faults.on("der_report_missing"):
            self._spawn(
                self._report_der_controls(int(payload.get("requestId") or 0), matches),
                name="cp-report-der",
            )
        return {"status": "Accepted"}

    async def _report_der_controls(self, request_id: int, controls: list[dict]) -> None:
        payload: dict = {"requestId": request_id, "tbc": False}
        for control in controls:
            field = self._der_field(control["controlType"])
            entry = {
                "id": control["controlId"],
                "isDefault": control["isDefault"],
                "isSuperseded": bool(control.get("isSuperseded")),
                field: control.get(field) or {},
            }
            payload.setdefault(field, []).append(entry)
        await self._send("ReportDERControl", payload)

    async def _on_get_log(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        request_id = call.payload.get("requestId", 1)
        log_type = call.payload.get("logType", "DiagnosticsLog")
        if not self.cfg.log_upload_available and not self.faults.on("log_request_accepted_without_data"):
            # With no log to upload the request is rejected rather than left hanging (N01.FR.05).
            return {"status": "Rejected"}
        if self.faults.on("get_log_rejected"):
            return {"status": "Rejected"}
        filename = f"cp-{log_type.lower()}-{request_id}.log"
        running_upload = self._log_task is not None and not self._log_task.done()
        if running_upload and self.faults.on("second_log_request_not_canceled"):
            running_upload = False
        if running_upload:
            if self.faults.on("log_cancel_ignored"):
                return {"status": "Rejected"}
            previous = getattr(self, "_log_request_id", 1)
            self._spawn(
                self._send("LogStatusNotification", {"status": "AcceptedCanceled", "requestId": previous}),
                name="cp-log-canceled",
            )
        self._log_request_id = request_id
        self._log_location = ((call.payload.get("log") or {}).get("remoteLocation") or "")
        self.log_status = "Uploading"
        self._log_task = self._spawn(self._upload_log(log_type), name="cp-log-upload")
        return {"status": "AcceptedCanceled" if running_upload else "Accepted", "filename": filename}

    @staticmethod
    def _log_location_is_usable(location: str) -> bool:
        """Whether a log destination is a URL the station could upload to."""
        if not location or "://" not in location:
            return False
        rest = location.split("://", 1)[1]
        host = rest.split("/", 1)[0].rsplit("@", 1)[-1].split(":", 1)[0]
        return bool(host)

    async def _upload_log(self, log_type: str) -> None:
        request_id = getattr(self, "_log_request_id", 1)
        self.log_status = "Uploading"
        if not (self.faults.on("log_upload_never_reports") or self.faults.on("security_log_upload_never_reports")):
            await self._send("LogStatusNotification", {"status": "Uploading", "requestId": request_id})
        upload_seconds = self.cfg.log_upload_seconds
        if self.faults.on("log_upload_slow"):
            upload_seconds = max(upload_seconds, 0.6)
        await asyncio.sleep(upload_seconds)
        location = getattr(self, "_log_location", "")
        if not self._log_location_is_usable(location) and not self.faults.on("log_upload_failure_hidden"):
            # A location the station cannot upload to is reported as a failed upload.
            self.log_status = "UploadFailure"
            await self._send("LogStatusNotification", {"status": "UploadFailure", "requestId": request_id})
            return
        if self.faults.on("log_upload_failure_hidden"):
            self.log_status = "Uploaded"
            await self._send("LogStatusNotification", {"status": "Uploaded", "requestId": request_id})
            return
        if self.faults.on("log_upload_failed"):
            self.log_status = "UploadFailure"
            await self._send("LogStatusNotification", {"status": "UploadFailure", "requestId": request_id})
            return
        self.log_status = "Uploaded"
        await self._send("LogStatusNotification", {"status": "Uploaded", "requestId": request_id})

    # ---------------------------------------------------- transaction status (E)
    async def _on_get_transaction_status(self, call: rpc.Call) -> dict:
        self._guard(call.action)
        transaction_id = call.payload.get("transactionId")
        response: dict = {}
        if transaction_id is not None:
            ongoing = any(tx.transaction_id == transaction_id for tx in self.transactions.values())
            if self.faults.on("get_transaction_status_wrong_ongoing"):
                ongoing = not ongoing
            if self.faults.on("unknown_transaction_reported_ongoing") and not ongoing:
                ongoing = True
            if self.faults.on("ongoing_not_reported") and ongoing:
                ongoing = False
            if self.faults.on("ended_reported_ongoing"):
                ongoing = True
            response["ongoingIndicator"] = ongoing
            queued = self.outbox.has_transaction_messages(transaction_id)
            if self.faults.on("queue_not_reported") or self.faults.on("ended_queue_not_reported"):
                queued = False
            response["messagesInQueue"] = queued
        else:
            if self.faults.on("no_transaction_id_reports_ongoing"):
                response["ongoingIndicator"] = True
            queued = self.outbox.has_transaction_messages(None)
            if self.faults.on("no_transaction_id_queue_not_reported"):
                queued = False
            response["messagesInQueue"] = queued
        return response

    # ------------------------------------------------------------- data transfer
    async def _on_data_transfer(self, call: rpc.Call) -> dict:
        if self.faults.on("unknown_vendor_data_transfer_accepted"):
            return {"status": "Accepted"}
        self._guard(call.action)
        vendor_id = call.payload.get("vendorId")
        if vendor_id == "org.openchargealliance.octt":
            return {"status": "UnknownMessageId"}
        if self.faults.on("datatransfer_accepted"):
            return {"status": "Accepted"}
        return {"status": "UnknownVendorId"}

