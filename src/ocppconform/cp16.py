"""A reference OCPP 1.6J charge point, and the peer the 1.6 cases drive.

The transport is the same OCPP-J framing the 2.0.1 suite uses, so this module
reuses ``ws`` and ``rpc`` and adds only what 1.6 needs: the flat 1.6 message set,
the connector state machine, and the configuration keys the 1.6 document names
(``StopTransactionOnEVSideDisconnect``, ``UnlockConnectorOnEVSideDisconnect``,
``ConnectionTimeOut``, ``MeterValueSampleInterval``, ``HeartbeatInterval`` and the
rest) as real state a case can read and change.

Physical events are driven by the case, exactly as in the 2.0.1 station: plug in,
present a tag, start energy, stop. Nothing here pretends a human touched the
hardware; the case says what the physical world did.
"""

from __future__ import annotations

import asyncio
import ssl
from dataclasses import dataclass, field
from typing import Any

from . import rpc, tls, ws
from .faults import Faults

OCPP16_SUBPROTOCOL = "ocpp1.6"

#: Actions a 1.6 CSMS may send to the charge point.
CSMS_ACTIONS_16 = (
    "CancelReservation",
    "ChangeAvailability",
    "ChangeConfiguration",
    "ClearCache",
    "ClearChargingProfile",
    "DataTransfer",
    "GetCompositeSchedule",
    "GetConfiguration",
    "GetDiagnostics",
    "GetLocalListVersion",
    "GetLog",
    "InstallCertificate",
    "DeleteCertificate",
    "GetInstalledCertificateIds",
    "CertificateSigned",
    "RemoteStartTransaction",
    "RemoteStopTransaction",
    "ReserveNow",
    "Reset",
    "SendLocalList",
    "SetChargingProfile",
    "TriggerMessage",
    "UnlockConnector",
    "UpdateFirmware",
)


def _snake(action: str) -> str:
    out = []
    for index, char in enumerate(action):
        if char.isupper() and index:
            out.append("_")
        out.append(char.lower())
    return "".join(out)


@dataclass
class ChargePoint16Config:
    """The facts about the station under test that 1.6 cases depend on."""

    identity: str = "CP001"
    vendor: str = "ocppconform"
    model: str = "ReferenceCP16"
    serial_number: str = "SN-16-0001"
    firmware_version: str = "1.6.0"
    iccid: str = "8901234567890123456"
    imsi: str = "310150123456789"
    meter_type: str = "AC"
    meter_serial: str = "MS-16-0001"
    #: Connector ids the station offers, connector 0 being the station itself.
    connectors: tuple[int, ...] = (1, 2)
    id_tag: str = "TAG-16-0001"
    parent_id_tag: str = "PARENT-16"
    invalid_id_tag: str = "TAG-16-BAD0"
    heartbeat_interval: int = 300
    meter_value_sample_interval: int = 60
    call_timeout: float = 5.0
    auto_heartbeat: bool = False
    #: A fixed cable cannot be released: UnlockConnector answers NotSupported.
    fixed_cable: bool = False
    #: A connector whose lock cannot be released, for the unlock-failure case.
    stuck_connector: int | None = None
    #: Whether the firmware download fails, and whether the installation fails.
    firmware_download_fails: bool = False
    firmware_install_fails: bool = False
    #: Whether the diagnostics upload fails.
    diagnostics_upload_fails: bool = False
    #: Security profile the station connects with, and the password it presents.
    security_profile: int = 1
    basic_auth_password: str = "ocppconform-Test-2016"
    #: TLS material for profiles 2 and 3.
    csms_root: str = "root-ca-1.pem"
    client_cert: str | None = None
    client_key: str | None = None
    server_hostname: str = "localhost"
    #: Firmware bytes and the SHA-256 hex digest a signed update must match.
    firmware_bytes: bytes = b"ocppconform firmware image"
    firmware_signature: str = ""
    #: Vendors, and per-vendor message ids, this station accepts in DataTransfer.
    known_vendors: tuple[str, ...] = ()
    known_messages: dict[str, tuple[str, ...]] = field(default_factory=dict)
    #: The configuration keys the station answers GetConfiguration with. A case may
    #: change any of them through ChangeConfiguration or by editing this mapping.
    configuration: dict[str, str] = field(
        default_factory=lambda: {
            "HeartbeatInterval": "300",
            "MeterValueSampleInterval": "60",
            "ConnectionTimeOut": "60",
            "StopTransactionOnEVSideDisconnect": "true",
            "UnlockConnectorOnEVSideDisconnect": "true",
            "LocalAuthorizeOffline": "true",
            "LocalPreAuthorize": "false",
            "NumberOfConnectors": "2",
            "SupportedFeatureProfiles": "Core,RemoteTrigger",
            "AuthorizationCacheEnabled": "false",
            "MeterValuesSampledData": "Energy.Active.Import.Register",
            "ClockAlignedDataInterval": "1",
            "StopTransactionOnPowerLoss": "true",
            "StopTransactionOnInvalidId": "false",
            "MaxEnergyOnInvalidId": "0",
            "LocalAuthListEnabled": "true",
            "LocalAuthListMaxLength": "20",
            "BasicAuthPassword": "ocppconform-Test-2016",
            "AuthorizeRemoteTxRequests": "true",
        }
    )
    #: Keys the station reports as read-only.
    readonly_keys: tuple[str, ...] = ("NumberOfConnectors", "SupportedFeatureProfiles")


@dataclass
class Transaction16:
    transaction_id: int
    connector_id: int
    id_tag: str
    meter_start: int
    reservation_id: int | None = None
    meter_stop: int | None = None
    stopped_reason: str | None = None


class ReferenceChargePoint16:
    """A charge point that speaks 1.6J and can be driven step by step."""

    def __init__(self, config: ChargePoint16Config | None = None, *, faults: Faults | None = None) -> None:
        self.cfg = config or ChargePoint16Config()
        self.faults = faults or Faults()
        self.socket: ws.WebSocket | None = None
        self.peer: rpc.RpcPeer | None = None
        self.url: str | None = None
        self.online = asyncio.Event()
        #: Every CALL this station sent, in order, with the answer it got.
        self.calls: list[dict[str, Any]] = []
        #: Every CALL the CSMS sent, in order.
        self.inbound: list[dict[str, Any]] = []
        self.connector_status: dict[int, str] = {cid: "Available" for cid in self.cfg.connectors}
        self.transactions: dict[int, Transaction16] = {}
        self.next_transaction_id = 1
        self.authorization_cache: dict[str, str] = {}
        self.local_auth_list: dict[str, str] = {}
        self.local_auth_version = 0
        #: Whether this station keeps a local authorization list at all.
        self.local_auth_supported = True
        self.reservations: dict[int, dict[str, Any]] = {}
        #: Connectors this station has released since it started, for the unlock cases.
        self.unlock_events: list[int] = []
        #: Security events the station recorded locally (1.6 has no message to send them in).
        self.security_events: list[dict[str, Any]] = []
        #: Certificates this station holds, keyed by certificate type.
        self.certificates: dict[str, str] = {}
        #: Messages the station could not send while offline, in order.
        self.outbox: list[tuple[str, dict[str, Any]]] = []
        #: RemoteStartTransaction requests waiting for a cable, per connector.
        self.pending_remote: dict[int, dict[str, Any]] = {}
        self.charging_profiles: list[dict[str, Any]] = []
        self.configuration = dict(self.cfg.configuration)
        #: The profile the station is configured with, as the CSMS would read it back.
        self.configuration.setdefault("SecurityProfile", str(self.cfg.security_profile))
        #: A higher profile the CSMS asked for, which takes effect at the next reset.
        self.pending_security_profile: int | None = None
        self.registration_status: str | None = None
        self.boot_interval: float | None = None
        self._heartbeat_task: asyncio.Task | None = None
        #: Called once when the CSMS answers Pending, before the station retries.
        self.on_pending: Any = None
        self._closing = False

    # ------------------------------------------------------------- connection
    def url_for_profile(self, target: str) -> str:
        """The scheme the configured security profile requires.

        Profiles 2 and 3 are TLS, so a station that has just moved up connects to the
        same host and port with wss. A lower profile is never downgraded here: 1.6
        does not allow going back, and the station rejects that request.
        """
        scheme, separator, rest = target.partition("://")
        if not separator or self.cfg.security_profile not in (2, 3):
            return target
        return f"wss://{rest}"

    async def connect(self, url: str | None = None) -> None:
        target = url or self.url
        if target is None:
            raise ValueError("no URL to connect to")
        target = self.url_for_profile(target)
        self.url = target
        try:
            self.socket = await ws.connect(
                target,
                subprotocols=(OCPP16_SUBPROTOCOL,),
                extra_headers=self._auth_headers(),
                ssl_context=self._ssl_context(),
                server_hostname=self.cfg.server_hostname,
                timeout=self.cfg.call_timeout,
            )
        except ssl.SSLCertVerificationError as exc:
            # The station keeps the event even though it cannot connect: that is the point
            # of the security-event cases.
            self.record_security_event("InvalidCsmsCertificate", str(exc))
            raise
        except ssl.SSLError as exc:
            self.record_security_event("InvalidTLSVersion", str(exc))
            raise
        self.peer = rpc.RpcPeer(self.socket, name=f"cp16:{self.cfg.identity}", call_timeout=self.cfg.call_timeout)
        for action in CSMS_ACTIONS_16:
            handler = getattr(self, f"_on_{_snake(action)}", None)
            if handler is not None:
                self.peer.on_call(action, handler)
        self.peer.start()
        self.online.set()

    def _ssl_context(self):
        """Profiles 2 and 3 speak TLS; profile 3 also presents a client certificate."""
        if self.cfg.security_profile not in (2, 3):
            return None
        if self.faults.on("plain_ws_on_profile_2"):
            return None
        options = tls.ClientOptions(
            root=self.cfg.csms_root,
            client_cert=self.cfg.client_cert if self.cfg.security_profile == 3 else None,
            client_key=self.cfg.client_key if self.cfg.security_profile == 3 else None,
            server_hostname=self.cfg.server_hostname,
        )
        if self.faults.on("no_client_certificate") and self.cfg.security_profile == 3:
            options = tls.ClientOptions(root=options.root, client_cert=None, client_key=None)
        if self.faults.on("untrusted_csms_accepted") or self.faults.on("tls_skip_server_verification"):
            options = tls.ClientOptions(root=None, client_cert=options.client_cert, client_key=options.client_key)
        return tls.client_context(options)

    def _auth_headers(self) -> dict[str, str] | None:
        """Basic authentication, which 1.6 profiles 1 and 2 put in the handshake."""
        if self.cfg.security_profile not in (1, 2) or not self.cfg.basic_auth_password:
            return None
        import base64

        username = self.cfg.identity
        if self.faults.on("basic_auth_wrong_username"):
            username = "CP-NOT-THE-IDENTITY"
        if self.faults.on("basic_auth_wrong_password"):
            password = "wrong-password"
        else:
            password = self.cfg.basic_auth_password
        token = base64.b64encode(f"{username}:{password}".encode()).decode()
        return {"Authorization": f"Basic {token}"}

    async def close(self) -> None:
        self._closing = True
        if self._heartbeat_task is not None:
            self._heartbeat_task.cancel()
        if self.peer is not None:
            await self.peer.close()
        if self.socket is not None:
            await self.socket.close()
        self.online.clear()

    async def call(self, action: str, payload: dict[str, Any] | None = None, *, queue_offline: bool = True) -> dict[str, Any]:
        payload = payload or {}
        if self.peer is None or not self.online.is_set():
            if not queue_offline:
                raise RuntimeError("charge point is not connected")
            self.outbox.append((action, payload))
            self.calls.append({"action": action, "payload": payload, "response": None, "queued": True})
            return {}
        try:
            response = await self.peer.call(action, payload)
        except rpc.RpcError as exc:
            self.calls.append({"action": action, "payload": payload, "response": None, "error": str(exc)})
            raise
        self.calls.append({"action": action, "payload": payload, "response": response})
        return response

    async def disconnect_network(self) -> None:
        """The link to the CSMS drops. The station keeps running and queues what it cannot send."""
        if self.peer is not None:
            await self.peer.close()
        if self.socket is not None:
            await self.socket.close()
        self.peer = None
        self.socket = None
        self.online.clear()

    async def reconnect_with_retry(self, *, attempts: int = 5, interval: float = 0.2) -> list[str]:
        """Keep trying to come back, and return why each attempt failed.

        A station that has to wait for the CSMS to come up on a new profile retries;
        the errors are the evidence that it never got on the wire at the old one.
        """
        errors: list[str] = []
        for attempt in range(attempts):
            try:
                await self.reconnect()
                return errors
            except Exception as exc:  # noqa: BLE001 - a refused attempt is a finding, not a crash
                errors.append(f"{type(exc).__name__}: {exc}")
                if attempt + 1 < attempts:
                    await asyncio.sleep(interval)
        return errors

    async def reconnect(self, *, boot: bool = True) -> None:
        """Come back: boot again, then send what was queued while offline."""
        await self.connect()
        if boot:
            await self.boot()
        await self.flush_outbox()
        # A station that comes back reports where its connectors actually are.
        for connector, status in self.connector_status.items():
            await self.status_notification(connector, status)

    async def flush_outbox(self) -> None:
        queued, self.outbox = self.outbox, []
        if self.faults.on("drop_offline_queue"):
            return
        for action, payload in queued:
            response = await self.call(action, payload)
            if action == "StartTransaction":
                await self._apply_start_answer(payload, response)

    async def _apply_start_answer(self, payload: dict[str, Any], response: dict[str, Any]) -> None:
        """The CSMS answers a StartTransaction that was queued while the station was offline."""
        status = (response or {}).get("idTagInfo", {}).get("status")
        transaction = None
        for candidate in self.transactions.values():
            if candidate.meter_stop is None and candidate.id_tag == payload.get("idTag"):
                transaction = candidate
                break
        if transaction is None:
            return
        if status == "Accepted":
            return
        stop_on_invalid = str(self.configuration.get("StopTransactionOnInvalidId", "false")).lower() == "true"
        stops = stop_on_invalid and not self.faults.on("keep_running_on_invalid")
        if self.faults.on("stop_on_invalid_when_disabled"):
            stops = True
        if stops:
            await self.stop_transaction(transaction.transaction_id, meter_stop=888, reason="DeAuthorized")
            await self.status_notification(transaction.connector_id, "Available")
        else:
            self.connector_status[transaction.connector_id] = "SuspendedEVSE"
            await self.status_notification(transaction.connector_id, "SuspendedEVSE")

    def sent(self, action: str) -> list[dict[str, Any]]:
        return [call for call in self.calls if call["action"] == action]

    # ------------------------------------------------------------ station side
    async def boot(self) -> dict[str, Any]:
        response = await self.call(
            "BootNotification",
            {
                "chargePointVendor": self.cfg.vendor,
                "chargePointModel": self.cfg.model,
                "chargePointSerialNumber": self.cfg.serial_number,
                "chargeBoxSerialNumber": self.cfg.serial_number,
                "firmwareVersion": self.cfg.firmware_version,
                "iccid": self.cfg.iccid,
                "imsi": self.cfg.imsi,
                "meterType": self.cfg.meter_type,
                "meterSerialNumber": self.cfg.meter_serial,
            },
        )
        self.registration_status = response.get("status")
        interval = response.get("interval")
        if isinstance(interval, int) and interval > 0:
            self.boot_interval = float(interval)
        if self.cfg.auto_heartbeat and self.registration_status == "Accepted":
            self.start_heartbeat()
        return response

    async def boot_with_retry(self, *, attempts: int = 3, interval: float = 0.2) -> dict[str, Any]:
        """Boot, and if the CSMS does not accept, try again after the interval.

        A 1.6 station that is answered ``Rejected`` or ``Pending`` has to retry; the
        document's first case checks exactly that.
        """
        response = await self.boot()
        tries = 1
        while response.get("status") != "Accepted" and tries < attempts:
            if self.faults.on("no_boot_retry_after_rejected"):
                return response
            if self.faults.on("no_boot_retry_after_pending") and response.get("status") == "Pending":
                return response
            if response.get("status") == "Pending" and self.on_pending is not None:
                await self.on_pending()
            await asyncio.sleep(interval)
            response = await self.boot()
            tries += 1
        if response.get("status") == "Accepted" and not self.faults.on("no_status_after_boot"):
            await self.status_notification(0, "Available")
        return response

    def start_heartbeat(self) -> None:
        if self._heartbeat_task is not None and not self._heartbeat_task.done():
            return
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop(), name="cp16-heartbeat")

    async def _heartbeat_loop(self) -> None:
        interval = self.boot_interval or float(self.configuration.get("HeartbeatInterval", 300))
        while not self._closing:
            await asyncio.sleep(interval)
            if self.online.is_set():
                await self.call("Heartbeat", {})

    async def heartbeat(self) -> dict[str, Any]:
        return await self.call("Heartbeat", {})

    async def status_notification(self, connector_id: int, status: str, error_code: str = "NoError") -> dict[str, Any]:
        self.connector_status[connector_id] = status
        return await self.call(
            "StatusNotification",
            {
                "connectorId": connector_id,
                "errorCode": error_code,
                "status": status,
                "timestamp": _timestamp(),
            },
        )

    async def authorize(self, id_tag: str | None = None) -> dict[str, Any]:
        return await self.call("Authorize", {"idTag": id_tag or self.cfg.id_tag})

    async def begin_session(
        self, connector_id: int = 1, id_tag: str | None = None, meter_start: int = 0
    ) -> dict[str, Any]:
        """Plug in, present a tag, authorize and start: the station's own sequence.

        Cases drive this rather than the individual calls when what they check is the
        order of the messages, so a fault that removes a step is a station defect
        rather than a case edit.
        """
        await self.status_notification(connector_id, "Preparing")
        tag = id_tag or self.cfg.id_tag
        reservation = self.reservation_for(connector_id)
        reserved_for = str(reservation.get("idTag")) if reservation else None
        cache_enabled = str(self.configuration.get("AuthorizationCacheEnabled", "false")).lower() == "true"
        pre_authorize = str(self.configuration.get("LocalPreAuthorize", "false")).lower() == "true"
        cached = cache_enabled and pre_authorize and tag in self.authorization_cache
        if cached and self.faults.on("authorize_ignores_cache"):
            cached = False
        local_known = self.local_auth_list.get(tag) == "Accepted"
        if local_known and self.faults.on("authorize_ignores_local_list"):
            local_known = False
        if local_known:
            cached = True
        if not cached and not self.faults.on("start_without_authorize"):
            answer = await self.authorize(tag)
            if cache_enabled and answer.get("idTagInfo", {}).get("status") == "Accepted":
                self.authorization_cache[tag] = "Accepted"
        if reserved_for is not None and reserved_for != tag and not self.faults.on("start_ignores_reservation"):
            # The reservation may have been made for the parent tag of the one presented.
            answer = await self.authorize(tag)
            parent = (answer.get("idTagInfo") or {}).get("parentIdTag")
            if parent != reserved_for:
                return {}
        reservation_id = int(reservation.get("reservationId", 0)) if reservation else None
        if reservation_id is not None and self.faults.on("start_without_reservation_id"):
            reservation_id = None
        response = await self.start_transaction(
            connector_id, id_tag=tag, meter_start=meter_start, reservation_id=reservation_id
        )
        if reservation is not None and not self.faults.on("start_without_reservation_id"):
            self.reservations.pop(reservation_id, None)
        if response.get("transactionId") and not self.faults.on("no_charging_status_after_start"):
            await self.status_notification(connector_id, "Charging")
        return response

    async def start_after_authorization(
        self, connector_id: int = 1, id_tag: str | None = None, meter_start: int = 0
    ) -> dict[str, Any]:
        """The cable goes in after the tag was authorized: start, then report Charging."""
        response = await self.start_transaction(connector_id, id_tag=id_tag, meter_start=meter_start)
        if response.get("transactionId") and not self.faults.on("no_charging_status_after_start"):
            await self.status_notification(connector_id, "Charging")
        return response

    async def connection_timeout(self, connector_id: int = 1, seconds: float = 0.2) -> None:
        """The EV never starts: after ConnectionTimeOut the connector goes back to Available."""
        await asyncio.sleep(seconds)
        if self.faults.on("no_available_after_connection_timeout"):
            return
        await self.status_notification(connector_id, "Available")

    async def start_transaction(
        self,
        connector_id: int = 1,
        id_tag: str | None = None,
        meter_start: int = 0,
        reservation_id: int | None = None,
    ) -> dict[str, Any]:
        payload = {
            "connectorId": connector_id,
            "idTag": id_tag or self.cfg.id_tag,
            "meterStart": meter_start,
            "timestamp": _timestamp(),
        }
        if reservation_id is not None:
            payload["reservationId"] = reservation_id
        if self.peer is None or not self.online.is_set():
            # Offline: the station still starts the session locally and reports it later.
            transaction_id = self.next_transaction_id
            self.next_transaction_id += 1
            self.transactions[transaction_id] = Transaction16(
                transaction_id=transaction_id,
                connector_id=connector_id,
                id_tag=payload["idTag"],
                meter_start=meter_start,
                reservation_id=reservation_id,
            )
            self.connector_status[connector_id] = "Charging"
            self.outbox.append(("StartTransaction", payload))
            self.calls.append({"action": "StartTransaction", "payload": payload, "response": None, "queued": True})
            return {"transactionId": transaction_id, "idTagInfo": {"status": "Accepted"}}
        response = await self.call("StartTransaction", payload)
        transaction_id = response.get("transactionId")
        if isinstance(transaction_id, int) and transaction_id > 0 and transaction_id not in self.transactions:
            self.next_transaction_id = max(self.next_transaction_id, transaction_id + 1)
            self.transactions[transaction_id] = Transaction16(
                transaction_id=transaction_id,
                connector_id=connector_id,
                id_tag=payload["idTag"],
                meter_start=meter_start,
                reservation_id=reservation_id,
            )
            self.connector_status[connector_id] = "Charging"
        return response

    async def stop_transaction(
        self,
        transaction_id: int,
        meter_stop: int = 1000,
        id_tag: str | None = None,
        reason: str = "Local",
    ) -> dict[str, Any]:
        transaction = self.transactions.get(transaction_id)
        payload: dict[str, Any] = {
            "transactionId": transaction_id,
            "meterStop": meter_stop,
            "timestamp": _timestamp(),
            "reason": reason,
        }
        tag = id_tag or (transaction.id_tag if transaction else self.cfg.id_tag)
        if tag:
            payload["idTag"] = tag
        response = await self.call("StopTransaction", payload)
        if transaction is not None:
            transaction.meter_stop = meter_stop
            transaction.stopped_reason = reason
            self.connector_status[transaction.connector_id] = "Available"
        return response

    def _transaction_on(self, connector_id: int) -> Transaction16 | None:
        for transaction in self.transactions.values():
            if transaction.connector_id == connector_id and transaction.meter_stop is None:
                return transaction
        return None

    async def ev_disconnected(self, connector_id: int = 1, meter_stop: int = 900) -> None:
        """The cable is pulled at the EV side while a transaction is running.

        What the station does next is configuration, not preference:
        StopTransactionOnEVSideDisconnect decides whether the transaction ends, and
        UnlockConnectorOnEVSideDisconnect decides whether the connector is released.
        """
        stop_on_disconnect = str(self.configuration.get("StopTransactionOnEVSideDisconnect", "true")).lower() == "true"
        unlock = str(self.configuration.get("UnlockConnectorOnEVSideDisconnect", "true")).lower() == "true"
        transaction = self._transaction_on(connector_id)
        if stop_on_disconnect and transaction is not None and not self.faults.on("no_stop_on_ev_disconnect"):
            await self.stop_transaction(transaction.transaction_id, meter_stop=meter_stop, reason="EVDisconnected")
            await self.status_notification(connector_id, "Finishing")
        await self.status_notification(connector_id, "Available" if (stop_on_disconnect or unlock) else "SuspendedEV")
        if unlock and not self.faults.on("no_unlock_on_ev_disconnect"):
            self.unlock_events.append(connector_id)
            self.connector_status[connector_id] = "Available"
        elif not unlock and self.faults.on("unlock_when_configured_not_to"):
            self.unlock_events.append(connector_id)
        if self.faults.on("stop_on_ev_disconnect_when_disabled"):
            transaction = self._transaction_on(connector_id)
            if transaction is not None:
                await self.stop_transaction(transaction.transaction_id, meter_stop=meter_stop, reason="EVDisconnected")

    async def remote_stop(self, transaction_id: int, meter_stop: int = 950) -> dict[str, Any]:
        """The CSMS stops the transaction: stop it, report Finishing, then Available."""
        transaction = self.transactions.get(transaction_id)
        response = await self.stop_transaction(transaction_id, meter_stop=meter_stop, reason="Remote")
        if transaction is not None:
            await self.status_notification(transaction.connector_id, "Finishing")
            await self.status_notification(transaction.connector_id, "Available")
        return response

    async def swipe_tag(self, tag: str, connector_id: int = 1, meter_stop: int = 900) -> str:
        """A card is presented while a transaction is running.

        Returns ``stopped``, ``authorized-then-stopped`` or ``ignored``, which is what
        the stop-transaction cases check: the station must only stop for the tag that
        started the transaction, or one sharing its parent tag.
        """
        transaction = self._transaction_on(connector_id)
        if transaction is None:
            return "ignored"
        if self.faults.on("stop_with_any_tag"):
            await self.stop_transaction(transaction.transaction_id, meter_stop=meter_stop, reason="Local")
            await self.status_notification(connector_id, "Finishing")
            return "stopped"
        if tag == transaction.id_tag:
            await self.stop_transaction(transaction.transaction_id, meter_stop=meter_stop, reason="Local", id_tag=tag)
            await self.status_notification(connector_id, "Finishing")
            return "stopped"
        if self.faults.on("ignore_parent_id_tag"):
            return "ignored"
        answer = await self.authorize(tag)
        info = answer.get("idTagInfo", {}) or {}
        if info.get("status") == "Accepted" and info.get("parentIdTag") == self.cfg.parent_id_tag:
            await self.stop_transaction(transaction.transaction_id, meter_stop=meter_stop, reason="Local", id_tag=tag)
            await self.status_notification(connector_id, "Finishing")
            return "authorized-then-stopped"
        return "ignored"

    async def meter_values(self, transaction_id: int, connector_id: int, energy_wh: float) -> dict[str, Any]:
        return await self.call(
            "MeterValues",
            {
                "connectorId": connector_id,
                "transactionId": transaction_id,
                "meterValue": [
                    {
                        "timestamp": _timestamp(),
                        "sampledValue": [{"value": f"{energy_wh:.1f}", "measurand": "Energy.Active.Import.Register", "unit": "Wh"}],
                    }
                ],
            },
        )

    async def sampled_meter_values(
        self, transaction_id: int, connector_id: int = 1, count: int = 3, interval: float = 0.1
    ) -> list[dict[str, Any]]:
        """MeterValues the station sends periodically while a transaction runs."""
        sent = []
        for index in range(count):
            context = "Sample.Clock" if self.faults.on("meter_values_wrong_context") else "Sample.Periodic"
            payload = {
                "connectorId": connector_id,
                "transactionId": transaction_id,
                "meterValue": [
                    {
                        "timestamp": _timestamp(),
                        "sampledValue": [
                            {
                                "value": f"{100.0 + index * 10:.1f}",
                                "context": context,
                                "measurand": "Energy.Active.Import.Register",
                                "unit": "Wh",
                                "format": "Raw",
                            }
                        ],
                    }
                ],
            }
            sent.append(await self.call("MeterValues", payload))
            await asyncio.sleep(interval)
        return sent

    async def clock_aligned_meter_values(
        self, transaction_id: int, connector_id: int = 1, count: int = 3, interval: int = 1
    ) -> list[dict[str, Any]]:
        """MeterValues aligned to the wall clock, as ClockAlignedDataInterval asks."""
        from datetime import datetime, timedelta, timezone

        sent = []
        for index in range(count):
            now = datetime.now(timezone.utc)
            # Round down to the interval boundary the configuration names.
            aligned = now.replace(microsecond=0, second=(now.second // interval) * interval)
            if self.faults.on("clock_aligned_not_aligned"):
                # One second past a boundary is never a boundary for any interval above
                # one, so the fault cannot accidentally look aligned on a fast machine.
                stamp = aligned + timedelta(seconds=1)
            else:
                stamp = aligned
            payload = {
                "connectorId": connector_id,
                "transactionId": transaction_id,
                "meterValue": [
                    {
                        "timestamp": stamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "sampledValue": [
                            {
                                "value": f"{100.0 + index:.1f}",
                                "context": "Sample.Clock",
                                "measurand": "Energy.Active.Import.Register",
                                "unit": "Wh",
                            }
                        ],
                    }
                ],
            }
            sent.append(await self.call("MeterValues", payload))
            await asyncio.sleep(interval)
        return sent

    def record_security_event(self, event_type: str, info: str = "") -> None:
        self.security_events.append({"type": event_type, "info": info})

    async def get_log(self, log_type: str = "SecurityLog") -> list[dict[str, Any]]:
        """The 1.6 log upload sequence: Idle, Uploading, Uploaded."""
        sent = [await self.call("LogStatusNotification", {"status": "Idle", "requestId": 1})]
        sent.append(await self.call("LogStatusNotification", {"status": "Uploading", "requestId": 1}))
        await asyncio.sleep(0.02)
        if self.faults.on("log_upload_failed"):
            sent.append(await self.call("LogStatusNotification", {"status": "UploadFailure", "requestId": 1}))
        else:
            sent.append(await self.call("LogStatusNotification", {"status": "Uploaded", "requestId": 1}))
        return sent

    async def secure_firmware_update(self, location: str, signature: str = "") -> list[dict[str, Any]]:
        """Firmware with a signature: the digest must match the one the station was configured with."""
        import hashlib

        expected = self.cfg.firmware_signature
        actual = hashlib.sha256(self.cfg.firmware_bytes).hexdigest() if self.cfg.firmware_bytes else ""
        valid = bool(signature) and bool(expected) and signature == expected == actual
        if self.faults.on("accept_invalid_signature") or self.faults.on("install_with_wrong_digest"):
            valid = True
        if self.faults.on("reject_valid_signature"):
            valid = False
        if not valid:
            await self.call("FirmwareStatusNotification", {"status": "DownloadFailed"})
            self.record_security_event("InvalidFirmwareSignature", location)
            return []
        return await self.firmware_update(location)

    async def report_fault(self, connector_id: int = 1, error_code: str = "GroundFailure") -> None:
        """Something is wrong with a connector: report Faulted with the error code."""
        self.connector_status[connector_id] = "Faulted"
        await self.status_notification(connector_id, "Faulted", error_code=error_code)

    async def firmware_update(self, location: str, retrieve_date: str = "") -> list[dict[str, Any]]:
        """The 1.6 firmware sequence: Downloading, Downloaded, Installing, Installed."""
        sent = []
        for status in ("Downloading", "Downloaded", "Installing", "Installed"):
            download_fails = self.cfg.firmware_download_fails or self.faults.on("firmware_download_failed")
            if download_fails and not self.faults.on("download_failure_reported_installed") and status == "Downloaded":
                sent.append(await self.call("FirmwareStatusNotification", {"status": "DownloadFailed"}))
                return sent
            install_fails = (
                self.cfg.firmware_install_fails
                or self.faults.on("firmware_install_failed")
                or self.faults.on("no_firmware_installed")
            ) and not self.faults.on("install_failure_reported_installed")
            if install_fails and status == "Installed":
                sent.append(await self.call("FirmwareStatusNotification", {"status": "InstallationFailed"}))
                return sent
            sent.append(await self.call("FirmwareStatusNotification", {"status": status}))
            await asyncio.sleep(0.02)
        return sent

    async def diagnostics_upload(self, location: str = "http://example.invalid/diag.log") -> list[dict[str, Any]]:
        """The 1.6 diagnostics sequence: Uploading, then Uploaded or UploadFailed."""
        sent = [await self.call("DiagnosticsStatusNotification", {"status": "Uploading"})]
        await asyncio.sleep(0.02)
        upload_fails = self.cfg.diagnostics_upload_fails or self.faults.on("diagnostics_upload_failed")
        if upload_fails and not self.faults.on("upload_failure_reported_uploaded"):
            sent.append(await self.call("DiagnosticsStatusNotification", {"status": "UploadFailed"}))
        else:
            sent.append(await self.call("DiagnosticsStatusNotification", {"status": "Uploaded"}))
        return sent

    async def data_transfer(self, vendor_id: str, message_id: str | None = None, data: str | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {"vendorId": vendor_id}
        if message_id is not None:
            payload["messageId"] = message_id
        if data is not None:
            payload["data"] = data
        return await self.call("DataTransfer", payload)

    # ------------------------------------------------------------- CSMS -> CP
    async def _on_remote_start_transaction(self, call: rpc.Call) -> dict[str, Any]:
        payload = call.payload or {}
        connector = int(payload.get("connectorId", 1))
        self.inbound.append({"action": call.action, "payload": payload})
        reservation = self.reservation_for(connector)
        if reservation is not None and str(reservation.get("idTag")) != str(payload.get("idTag")):
            if not self.faults.on("remote_start_ignores_reservation"):
                # A child tag of the reserved parent may use the reservation (2.21.15), and the
                # only way to know its parent is to ask the CSMS.
                info = await self.authorize(str(payload.get("idTag")))
                parent = (info.get("idTagInfo") or {}).get("parentIdTag")
                if parent != str(reservation.get("idTag")):
                    return {"status": "Rejected"}
                payload = dict(payload, parentIdTag=parent)
        if reservation is not None:
            child_of_parent = str(reservation.get("idTag")) != str(payload.get("idTag"))
            if child_of_parent and self.faults.on("parent_tag_ignores_reservation_remote"):
                # The fault: a child tag's remote session forgets the parent's reservation.
                pass
            else:
                payload = dict(payload, reservationId=int(reservation.get("reservationId", 0)))
        profile = payload.get("chargingProfile")
        if isinstance(profile, dict) and "chargingSchedule" not in profile:
            if not self.faults.on("accept_unusable_remote_profile"):
                return {"status": "Rejected"}
        if isinstance(profile, dict) and str(profile.get("chargingProfilePurpose") or "") == "TxProfile":
            # A TxProfile belongs to one transaction. One that names a transaction this
            # connector is not running cannot be used, and a remote start carrying it is a
            # request the station cannot honour.
            named = profile.get("transactionId")
            running = self._transaction_on(connector)
            current = running.get("transactionId") if isinstance(running, dict) else None
            if named is not None and (current is None or int(named) != int(current)):
                if not self.faults.on("accept_unusable_remote_profile"):
                    return {"status": "Rejected"}
        if isinstance(profile, dict):
            if self.faults.on("remote_start_drops_profile"):
                profile = None
            else:
                self.charging_profiles.append({"connectorId": connector, **profile})
        if connector == 0 and not self.faults.on("accept_remote_start_connector_zero"):
            return {"status": "Rejected"}
        if self._transaction_on(connector) is not None:
            if self.faults.on("accept_remote_start_when_busy"):
                return {"status": "Accepted"}
            return {"status": "Rejected"}
        self.pending_remote[connector] = payload
        if not self.faults.on("no_preparing_on_remote_start"):
            await self.status_notification(connector, "Preparing")
        # With AuthorizeRemoteTxRequests the tag is authorized when the CSMS asks for the
        # remote start, not when the cable arrives (2.11.1).
        wants_authorize = str(self.configuration.get("AuthorizeRemoteTxRequests", "false")).lower() == "true"
        tag = str(payload.get("idTag") or self.cfg.id_tag)
        if wants_authorize and not self._pre_authorized(tag):
            response = await self.authorize(tag)
            status = (response.get("idTagInfo") or {}).get("status")
            self.pending_remote[connector] = dict(payload, authorized=True, authorize_status=status)
        return {"status": "Accepted"}

    def _pre_authorized(self, tag: str) -> bool:
        """Does the station already hold this tag well enough to skip an Authorize.req?"""
        cache_enabled = str(self.configuration.get("AuthorizationCacheEnabled", "false")).lower() == "true"
        pre_authorize = str(self.configuration.get("LocalPreAuthorize", "false")).lower() == "true"
        if cache_enabled and pre_authorize and tag in self.authorization_cache:
            return not self.faults.on("remote_start_authorizes_cached_tag")
        list_enabled = str(self.configuration.get("LocalAuthListEnabled", "false")).lower() == "true"
        if list_enabled and pre_authorize and self.local_auth_list.get(tag) == "Accepted":
            return not self.faults.on("remote_start_authorizes_local_tag")
        return False

    async def plug_in(self, connector_id: int = 1, meter_start: int = 0) -> dict[str, Any]:
        """The cable goes in. A pending RemoteStartTransaction is what starts the session."""
        pending = self.pending_remote.pop(connector_id, None)
        if pending is None:
            return await self.begin_session(connector_id, meter_start=meter_start)
        tag = str(pending.get("idTag") or self.cfg.id_tag)
        if pending.get("authorize_status") not in (None, "Accepted"):
            if not self.faults.on("start_with_invalid_tag"):
                # The tag was refused when the CSMS asked for the remote start: the cable goes in,
                # the connector says so, and no transaction starts.
                await self.status_notification(connector_id, "Preparing")
                return {}
        reservation_id = pending.get("reservationId")
        wants_authorize = str(self.configuration.get("AuthorizeRemoteTxRequests", "false")).lower() == "true"
        # A tag the station already holds and is allowed to pre-authorize needs no Authorize.req,
        # even for a remote start (2.4.2).
        cache_enabled = str(self.configuration.get("AuthorizationCacheEnabled", "false")).lower() == "true"
        pre_authorize = str(self.configuration.get("LocalPreAuthorize", "false")).lower() == "true"
        cached = cache_enabled and pre_authorize and tag in self.authorization_cache
        if cached and self.faults.on("remote_start_authorizes_cached_tag"):
            cached = False
        # A tag the CSMS put in the local authorization list needs no Authorize.req either (2.18.4).
        list_enabled = str(self.configuration.get("LocalAuthListEnabled", "false")).lower() == "true"
        local_known = list_enabled and pre_authorize and self.local_auth_list.get(tag) == "Accepted"
        if local_known and self.faults.on("remote_start_authorizes_local_tag"):
            local_known = False
        if wants_authorize and not cached and not local_known and not pending.get("authorized"):
            await self.authorize(tag)
        if self.faults.on("no_start_after_remote_start"):
            return {}
        if reservation_id is not None:
            if self.faults.on("remote_start_without_reservation_id"):
                reservation_id = None
            else:
                self.reservations.pop(int(reservation_id), None)
        response = await self.start_transaction(
            connector_id, id_tag=tag, meter_start=meter_start, reservation_id=reservation_id
        )
        if response.get("transactionId") and not self.faults.on("no_charging_status_after_start"):
            await self.status_notification(connector_id, "Charging")
        return response

    async def power_loss(self, *, stop_before_down: bool, meter_stop: int = 777) -> None:
        """The station loses power with a transaction running, and comes back.

        ``stop_before_down`` is the configured StopTransactionOnPowerLoss behaviour:
        true means the transaction is stopped and reported before the station goes
        down, false means the station boots first and reports the stop afterwards.
        """
        running = [t for t in self.transactions.values() if t.meter_stop is None]
        suppresses = self.faults.on("no_stop_after_power_loss") or self.faults.on("no_stop_after_power_loss_late")
        if stop_before_down:
            for transaction in running:
                if not suppresses:
                    await self.stop_transaction(transaction.transaction_id, meter_stop=meter_stop, reason="PowerLoss")
                    await self.status_notification(transaction.connector_id, "Finishing")
            await self.boot()
        else:
            await self.boot()
            for transaction in running:
                if not suppresses:
                    await self.stop_transaction(transaction.transaction_id, meter_stop=meter_stop, reason="PowerLoss")
                    await self.status_notification(transaction.connector_id, "Finishing")
        for connector, status in self.connector_status.items():
            # A connector that was taken out of service stays out of service.
            await self.status_notification(connector, "Unavailable" if status == "Unavailable" else "Available")

    async def lock_failure(self, connector_id: int = 1) -> None:
        """The connector cannot be locked: report Faulted with the reason, start nothing."""
        self.pending_remote.pop(connector_id, None)
        if self.faults.on("start_despite_lock_failure"):
            await self.start_after_authorization(connector_id)
            return
        self.connector_status[connector_id] = "Faulted"
        await self.status_notification(connector_id, "Faulted", error_code="ConnectorLockFailure")

    async def remote_start_timeout(self, connector_id: int = 1, seconds: float = 0.3) -> None:
        """No cable arrives in time: the reservation from RemoteStartTransaction lapses."""
        await asyncio.sleep(seconds)
        self.pending_remote.pop(connector_id, None)
        if self.faults.on("no_available_after_remote_start_timeout"):
            return
        await self.status_notification(connector_id, "Available")

    async def _on_remote_stop_transaction(self, call: rpc.Call) -> dict[str, Any]:
        payload = call.payload or {}
        transaction_id = int(payload.get("transactionId", 0))
        self.inbound.append({"action": call.action, "payload": payload})
        if transaction_id not in self.transactions:
            if self.faults.on("accept_unknown_transaction_id"):
                return {"status": "Accepted"}
            return {"status": "Rejected"}
        if not self.faults.on("no_stop_on_remote_stop"):
            asyncio.get_running_loop().create_task(self.remote_stop(transaction_id))
        return {"status": "Accepted"}

    async def _on_reset(self, call: rpc.Call) -> dict[str, Any]:
        payload = call.payload or {}
        self.inbound.append({"action": call.action, "payload": payload})
        reset_type = str(payload.get("type", "Soft"))
        asyncio.get_running_loop().create_task(self.perform_reset(reset_type))
        return {"status": "Accepted"}

    async def perform_reset(self, reset_type: str = "Soft") -> None:
        """Stop what is running, take the connectors out of service, boot, come back."""
        reason = "HardReset" if reset_type == "Hard" else "SoftReset"
        fault = "no_stop_on_hard_reset" if reset_type == "Hard" else "no_stop_on_soft_reset"
        for transaction in [t for t in self.transactions.values() if t.meter_stop is None]:
            if not self.faults.on(fault):
                await self.stop_transaction(transaction.transaction_id, meter_stop=999, reason=reason)
                await self.status_notification(transaction.connector_id, "Finishing")
        for connector in self.connector_status:
            await self.status_notification(connector, "Unavailable")
        if self.pending_security_profile is not None:
            # The station only speaks the new profile after the reboot it asked for.
            self.cfg.security_profile = self.pending_security_profile
            self.configuration["SecurityProfile"] = str(self.pending_security_profile)
            self.pending_security_profile = None
        if self.faults.on("no_boot_after_reset"):
            return
        await self.boot()
        if self.faults.on("no_available_after_soft_reset") and reset_type == "Soft":
            return
        for connector in self.connector_status:
            await self.status_notification(connector, "Available")

    async def _on_unlock_connector(self, call: rpc.Call) -> dict[str, Any]:
        payload = call.payload or {}
        connector = int(payload.get("connectorId", 1))
        self.inbound.append({"action": call.action, "payload": payload})
        if connector not in self.connector_status:
            if self.faults.on("unlock_unknown_connector"):
                return {"status": "Unlocked"}
            return {"status": "NotSupported"}
        if self.cfg.stuck_connector == connector and not self.faults.on("unlock_reports_unlocked"):
            return {"status": "UnlockFailed"}
        fixed_cable_fault = self.faults.on("unlock_fixed_cable") or self.faults.on("unlock_fixed_cable_with_session")
        if self.cfg.fixed_cable and not fixed_cable_fault:
            return {"status": "NotSupported"}
        if self.faults.on("unlock_reports_unlocked"):
            self.unlock_events.append(connector)
            return {"status": "Unlocked"}
        if self.faults.on("unlock_lock_failure"):
            return {"status": "UnlockFailed"}
        transaction = self._transaction_on(connector)
        if transaction is not None and not self.faults.on("no_stop_on_unlock"):
            asyncio.get_running_loop().create_task(self._unlock_with_session(connector, transaction.transaction_id))
        elif transaction is None and self.faults.on("unlock_refused_without_session"):
            return {"status": "NotSupported"}
        self.unlock_events.append(connector)
        return {"status": "Unlocked"}

    async def _unlock_with_session(self, connector_id: int, transaction_id: int) -> None:
        await self.stop_transaction(transaction_id, meter_stop=990, reason="UnlockCommand")
        await self.status_notification(connector_id, "Finishing")
        await self.status_notification(connector_id, "Available")

    async def _on_change_availability(self, call: rpc.Call) -> dict[str, Any]:
        payload = call.payload or {}
        connector = int(payload.get("connectorId", 0))
        status = "Unavailable" if payload.get("type") == "Inoperative" else "Available"
        self.inbound.append({"action": call.action, "payload": payload})
        targets = list(self.connector_status) if connector == 0 else [connector]
        for target in targets:
            if target in self.connector_status:
                self.connector_status[target] = status
        return {"status": "Accepted"}

    async def _on_change_configuration(self, call: rpc.Call) -> dict[str, Any]:
        payload = call.payload or {}
        key = str(payload.get("key", ""))
        value = str(payload.get("value", ""))
        self.inbound.append({"action": call.action, "payload": payload})
        if key in self.cfg.readonly_keys:
            return {"status": "NotSupported"}
        if key == "BasicAuthPassword":
            if self.faults.on("password_update_not_applied"):
                return {"status": "Accepted"}
            self.cfg.basic_auth_password = value
            self.configuration[key] = value
            return {"status": "Accepted"}
        if key == "HeartbeatInterval" and not str(value).isdigit():
            if self.faults.on("accept_invalid_config_value"):
                return {"status": "Accepted"}
            return {"status": "Rejected"}
        if key == "SecurityProfile":
            return self._change_security_profile(value)
        if key not in self.configuration:
            if self.faults.on("accept_unknown_config_key"):
                self.configuration[key] = value
                return {"status": "Accepted"}
            return {"status": "NotSupported"}
        if not self.faults.on("change_config_not_persisted"):
            self.configuration[key] = value
        return {"status": "Accepted"}

    def _change_security_profile(self, value: str) -> dict[str, Any]:
        """A profile may go up, never down; a rise takes effect at the next reset."""
        try:
            requested = int(value)
        except ValueError:
            return {"status": "Rejected"}
        current = int(self.configuration.get("SecurityProfile", self.cfg.security_profile))
        if requested < current:
            if self.faults.on("security_profile_downgrade_accepted"):
                self.cfg.security_profile = requested
                self.configuration["SecurityProfile"] = str(requested)
                return {"status": "Accepted"}
            return {"status": "Rejected"}
        if requested == current:
            return {"status": "Accepted"}
        if self.faults.on("security_profile_not_upgraded"):
            # The station says yes and then comes back on the profile it had.
            return {"status": "Accepted"}
        self.pending_security_profile = requested
        return {"status": "RebootRequired"}

    async def _on_get_configuration(self, call: rpc.Call) -> dict[str, Any]:
        payload = call.payload or {}
        keys = payload.get("key") or []
        self.inbound.append({"action": call.action, "payload": payload})
        # The fault hides one key from the answer; it must not change the station's
        # own configuration, or a later request would silently agree with the fault.
        visible = {k: v for k, v in self.configuration.items() if not (
            self.faults.on("config_missing_required_key") and k == "SupportedFeatureProfiles")}
        if keys:
            unknown = [key for key in keys if key not in visible]
            known = [{"key": key, "readonly": key in self.cfg.readonly_keys, "value": self.configuration[key]} for key in keys if key in self.configuration]
            response: dict[str, Any] = {"configurationKey": known}
            if unknown:
                response["unknownKey"] = unknown
            return response
        return {
            "configurationKey": [
                {"key": key, "readonly": key in self.cfg.readonly_keys, "value": value}
                for key, value in visible.items()
            ]
        }

    async def _on_get_diagnostics(self, call: rpc.Call) -> dict[str, Any]:
        payload = call.payload or {}
        self.inbound.append({"action": call.action, "payload": payload})
        location = str(payload.get("location", ""))
        if location:
            asyncio.get_running_loop().create_task(self.diagnostics_upload(location))
        return {"fileName": "diagnostics.log"}

    async def _on_update_firmware(self, call: rpc.Call) -> dict[str, Any]:
        payload = call.payload or {}
        self.inbound.append({"action": call.action, "payload": payload})
        asyncio.get_running_loop().create_task(
            self.firmware_update(str(payload.get("location", "")), str(payload.get("retrieveDate", "")))
        )
        return {}

    async def _on_trigger_message(self, call: rpc.Call) -> dict[str, Any]:
        payload = call.payload or {}
        requested = str(payload.get("requestedMessage", ""))
        connector = int(payload.get("connectorId", 1))
        self.inbound.append({"action": call.action, "payload": payload})
        if self.faults.on("trigger_accepted_not_sent"):
            return {"status": "Accepted"}
        if requested == "BootNotification":
            await self.boot()
            return {"status": "Accepted"}
        if requested == "Heartbeat":
            await self.heartbeat()
            return {"status": "Accepted"}
        if requested == "StatusNotification":
            await self.status_notification(connector, self.connector_status.get(connector, "Available"))
            return {"status": "Accepted"}
        if requested == "MeterValues":
            if self._transaction_on(connector) is None and not self.faults.on("trigger_accepts_impossible"):
                return {"status": "Rejected"}
            await self.meter_values(0, connector, 0.0)
            return {"status": "Accepted"}
        return {"status": "NotImplemented"}

    async def _on_set_charging_profile(self, call: rpc.Call) -> dict[str, Any]:
        payload = call.payload or {}
        self.inbound.append({"action": call.action, "payload": payload})
        profile = payload.get("csChargingProfiles")
        connector = int(payload.get("connectorId", 0))
        if not isinstance(profile, dict):
            return {"status": "Rejected"}
        purpose = str(profile.get("chargingProfilePurpose", "TxDefaultProfile"))
        if purpose == "TxProfile":
            running = self._transaction_on(connector or 1)
            if running is None and not self.faults.on("accept_tx_profile_without_transaction"):
                return {"status": "Rejected"}
            wanted = payload.get("transactionId", profile.get("transactionId"))
            if running is not None and wanted is not None and int(wanted) != running.transaction_id:
                if not self.faults.on("accept_mismatched_tx_profile"):
                    return {"status": "Rejected"}
        reject_names = ("reject_valid_charging_profile", "reject_valid_tx_profile",
                        "reject_default_profile_during_transaction")
        if any(self.faults.on(name) for name in reject_names):
            return {"status": "Rejected"}
        if self.faults.on("stacking_ignores_stack_level"):
            self.charging_profiles.append({"connectorId": connector, **profile})
            return {"status": "Accepted"}
        self.charging_profiles.append({"connectorId": connector, **profile})
        self.charging_profiles.sort(key=lambda item: int(item.get("stackLevel", 0)))
        return {"status": "Accepted"}

    async def _on_clear_charging_profile(self, call: rpc.Call) -> dict[str, Any]:
        payload = call.payload or {}
        self.inbound.append({"action": call.action, "payload": payload})
        if self.faults.on("clear_profile_does_nothing"):
            return {"status": "Accepted"}
        self.charging_profiles.clear()
        return {"status": "Accepted"}

    async def _on_get_composite_schedule(self, call: rpc.Call) -> dict[str, Any]:
        payload = call.payload or {}
        self.inbound.append({"action": call.action, "payload": payload})
        connector = int(payload.get("connectorId", 1))
        profiles = [p for p in self.charging_profiles if int(p.get("connectorId", 0)) in (0, connector)]
        if not profiles:
            return {"status": "Rejected"}
        # GetCompositeScheduleResponse carries one ChargingSchedule, not a list of profiles:
        # the point of the message is the schedule that results from all the profiles that
        # apply, which is why it is called composite.
        periods: list[dict[str, Any]] = []
        unit = "A"
        for profile in profiles:
            inner = profile.get("chargingSchedule") or {}
            unit = inner.get("chargingRateUnit", unit)
            for period in inner.get("chargingSchedulePeriod") or []:
                periods.append(dict(period))
        if self.faults.on("composite_schedule_ignores_profiles"):
            # An answer that leaves the profiles out: a schedule that carries none of them.
            periods = [{"startPeriod": 0, "limit": 6.0}]
        periods.sort(key=lambda period: period.get("startPeriod", 0))
        return {
            "status": "Accepted",
            "connectorId": connector,
            "scheduleStart": _timestamp(),
            "chargingSchedule": {
                "startSchedule": _timestamp(),
                "chargingRateUnit": unit,
                "chargingSchedulePeriod": periods,
            },
        }

    async def _on_send_local_list(self, call: rpc.Call) -> dict[str, Any]:
        payload = call.payload or {}
        self.inbound.append({"action": call.action, "payload": payload})
        if not self.local_auth_supported and not self.faults.on("local_list_claims_supported"):
            return {"status": "NotSupported"}
        entries = payload.get("localAuthorizationList") or []
        limit = int(self.configuration.get("LocalAuthListMaxLength", "20"))
        if len(entries) > limit and not self.faults.on("accept_oversized_list"):
            return {"status": "Failed"}
        version = int(payload.get("listVersion", 0))
        if self.local_auth_supported and version < self.local_auth_version:
            if self.faults.on("accept_stale_list_version"):
                pass
            else:
                return {"status": "VersionMismatch"}
        update_type = str(payload.get("updateType", "Full"))
        entries = payload.get("localAuthorizationList") or []
        if update_type == "Full":
            self.local_auth_list = {}
        for entry in entries:
            tag = entry.get("idTag")
            if tag:
                self.local_auth_list[str(tag)] = str(entry.get("idTagInfo", {}).get("status", "Accepted"))
        # The station's version is the one the CSMS named, not a counter of its own.
        self.local_auth_version = version if update_type == "Full" else max(self.local_auth_version, version)
        return {"status": "Accepted"}

    async def _on_get_local_list_version(self, call: rpc.Call) -> dict[str, Any]:
        self.inbound.append({"action": call.action, "payload": call.payload or {}})
        if not self.local_auth_supported and not self.faults.on("local_list_claims_supported"):
            return {"listVersion": -1}
        return {"listVersion": self.local_auth_version}

    async def _on_reserve_now(self, call: rpc.Call) -> dict[str, Any]:
        payload = call.payload or {}
        self.inbound.append({"action": call.action, "payload": payload})
        reservation_id = int(payload.get("reservationId", 0))
        connector = int(payload.get("connectorId", 0))
        if reservation_id in self.reservations:
            return {"status": "Occupied"}
        targets = list(self.connector_status) if connector == 0 else [connector]
        if connector != 0 and connector not in self.connector_status:
            if self.faults.on("reserve_unknown_connector"):
                self.reservations[reservation_id] = payload
                return {"status": "Accepted"}
            return {"status": "Rejected"}
        if any(self._transaction_on(target) is not None for target in targets):
            if self.faults.on("reserve_occupied_connector") or self.faults.on("station_reserve_occupied"):
                self.reservations[reservation_id] = payload
                return {"status": "Accepted"}
            return {"status": "Occupied"}
        if any(self.connector_status.get(target) == "Unavailable" for target in targets):
            if self.faults.on("reserve_unavailable_connector") or self.faults.on("station_reserve_unavailable"):
                self.reservations[reservation_id] = payload
                return {"status": "Accepted"}
            return {"status": "Rejected"}
        if any(self.connector_status.get(target) == "Faulted" for target in targets):
            if self.faults.on("station_reserve_faulted"):
                self.reservations[reservation_id] = payload
                return {"status": "Accepted"}
            return {"status": "Rejected"}
        self.reservations[reservation_id] = payload
        for target in targets:
            self.connector_status[target] = "Reserved"
            await self.status_notification(target, "Reserved")
        return {"status": "Accepted"}

    def reservation_for(self, connector_id: int) -> dict[str, Any] | None:
        for payload in self.reservations.values():
            connector = int(payload.get("connectorId", 0))
            if connector in (0, connector_id):
                return payload
        return None

    async def expire_reservation(self, reservation_id: int) -> None:
        """The reservation lapses: the connector goes back to Available."""
        payload = self.reservations.pop(reservation_id, None)
        if payload is None:
            return
        connector = int(payload.get("connectorId", 0)) or 1
        if self.faults.on("reservation_never_expires"):
            return
        if connector in self.connector_status:
            self.connector_status[connector] = "Available"
            await self.status_notification(connector, "Available")

    async def _on_cancel_reservation(self, call: rpc.Call) -> dict[str, Any]:
        payload = call.payload or {}
        self.inbound.append({"action": call.action, "payload": payload})
        reservation_id = int(payload.get("reservationId", 0))
        if reservation_id not in self.reservations:
            return {"status": "Rejected"}
        del self.reservations[reservation_id]
        return {"status": "Accepted"}

    async def _on_clear_cache(self, call: rpc.Call) -> dict[str, Any]:
        self.inbound.append({"action": call.action, "payload": call.payload or {}})
        if self.faults.on("clear_cache_rejected"):
            return {"status": "Rejected"}
        if not self.faults.on("clear_cache_no_effect"):
            self.authorization_cache.clear()
        return {"status": "Accepted"}

    async def install_certificate(self, certificate: str, certificate_type: str) -> dict[str, Any]:
        """Install a root or station certificate; the type decides where it goes."""
        if self.faults.on("certificate_install_fails") or self.faults.on("certificate_install_fails_cs"):
            return {"status": "Failed"}
        self.certificates[certificate_type] = certificate
        return {"status": "Accepted"}

    async def delete_certificate(self, certificate_type: str, certificate_hash: str = "") -> dict[str, Any]:
        if self.faults.on("certificate_delete_fails"):
            return {"status": "Failed"}
        if certificate_type not in self.certificates:
            return {"status": "NotFound"}
        del self.certificates[certificate_type]
        return {"status": "Accepted"}

    async def _on_install_certificate(self, call: rpc.Call) -> dict[str, Any]:
        payload = call.payload or {}
        self.inbound.append({"action": call.action, "payload": payload})
        return await self.install_certificate(
            str(payload.get("certificate", "")), str(payload.get("certificateType", "CentralSystemRootCertificate"))
        )

    async def _on_delete_certificate(self, call: rpc.Call) -> dict[str, Any]:
        payload = call.payload or {}
        self.inbound.append({"action": call.action, "payload": payload})
        # DeleteCertificate names the certificate by its hash data, as the security extension
        # defines it; there is no certificateType and no certificateId in the request.
        criteria = payload.get("certificateHashData") or {}
        return await self.delete_certificate(
            str(criteria.get("certificateType", "CentralSystemRootCertificate")),
            str(criteria.get("issuerNameHash", "")),
        )

    async def _on_get_installed_certificate_ids(self, call: rpc.Call) -> dict[str, Any]:
        payload = call.payload or {}
        self.inbound.append({"action": call.action, "payload": payload})
        wanted = str((payload.get("certificateType") or "CentralSystemRootCertificate"))
        if wanted not in self.certificates:
            return {"status": "NotFound"}
        # The answer lists certificate hash data, one entry per installed certificate of that
        # type: a hash algorithm, the issuer's name and key hashes, and the serial number.
        # certificateType is the request's field, not the answer's.
        return {
            "status": "Accepted",
            "certificateHashData": [
                {
                    "hashAlgorithm": "SHA256",
                    "issuerNameHash": "configured",
                    "issuerKeyHash": "configured",
                    "serialNumber": "01",
                }
            ],
        }

    async def _on_certificate_signed(self, call: rpc.Call) -> dict[str, Any]:
        payload = call.payload or {}
        self.inbound.append({"action": call.action, "payload": payload})
        chain = str(payload.get("certificateChain", ""))
        if not chain and not self.faults.on("accept_empty_certificate_chain"):
            return {"status": "Rejected"}
        self.certificates["ChargingStationCertificate"] = chain
        return {"status": "Accepted"}

    async def _on_get_log(self, call: rpc.Call) -> dict[str, Any]:
        payload = call.payload or {}
        self.inbound.append({"action": call.action, "payload": payload})
        asyncio.get_running_loop().create_task(self.get_log(str(payload.get("logType", "SecurityLog"))))
        return {"status": "Accepted", "filename": "security.log"}

    async def _on_data_transfer(self, call: rpc.Call) -> dict[str, Any]:
        payload = call.payload or {}
        self.inbound.append({"action": call.action, "payload": payload})
        if self.faults.on("data_transfer_always_accepted"):
            return {"status": "Accepted"}
        vendor = str(payload.get("vendorId", ""))
        if vendor not in self.cfg.known_vendors:
            return {"status": "UnknownVendorId"}
        message_id = payload.get("messageId")
        if message_id is not None and message_id not in self.cfg.known_messages.get(vendor, ()):
            return {"status": "UnknownMessageId"}
        return {"status": "Accepted"}


def _timestamp() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
