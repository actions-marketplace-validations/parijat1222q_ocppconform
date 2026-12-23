"""Driving a real charge point that dials in to the mock CSMS.

In external mode the charge point under test is somebody else's: it connects to
the mock CSMS over a real socket.  The suite cannot press its buttons, so the
driver only does what a CSMS can do - send messages - and the cases that need a
physical action (plugging a cable, presenting a card) are skipped instead of
faked.
"""

from __future__ import annotations

import asyncio
import inspect

from . import rpc
from .cp import ChargePointConfig
from .csms import MockCSMS
from .device_model import DeviceModel
from .netprofile import RESERVED_SLOT
from .trace import FrameRecord

#: How long the suite asks a station's EV connection timer to be, and how much slack it
#: gives the station to notice. The case's own timeout still bounds the whole thing.
EV_TIMEOUT_TARGET_S = 5.0
EV_TIMEOUT_MARGIN_S = 8.0
#: A station that will not let its timer be shortened is waited out only up to this long.
EV_TIMEOUT_MAX_WAIT_S = 30.0
#: How long the driver waits for the NotifyDisplayMessages that answers its GetDisplayMessages.
DISPLAY_REPORT_TIMEOUT_S = 5.0
#: The first requestId the driver's own GetDisplayMessages uses. A case numbers its own from 1
#: and the report is matched by requestId, so the driver's must start clear of the cases'.
DISPLAY_REQUEST_ID_BASE = 900_000


class ActionUnavailable(RuntimeError):
    """A case asked for something only a physical charge point can do."""


class StationInternal(ActionUnavailable, AttributeError):
    """A case reached a member that only the suite's own station has.

    It is an ActionUnavailable, so the runner reports a skip with this reason instead of
    blaming the station with an error, and an AttributeError as well, so the ordinary
    attribute probes (`getattr(cp, name, default)`, `hasattr`) keep working on the
    driver instead of raising out of a default lookup.
    """


class _RigProxy:
    """The action client, with the station told what it is waiting for.

    A case that times out waiting on the rig has to say so: the failure message names the
    action, not just the budget. The station keeps that name while the call is in flight and
    clears it when the call returns, so the runner reads a live answer rather than a guess.
    """

    def __init__(self, station: "ExternalChargePoint", what: str) -> None:
        self._station = station
        self._what = what

    def __getattr__(self, name: str):
        target = getattr(self._station.actions, name)
        if not callable(target):
            return target

        async def call(*args, **kwargs):
            self._station.waiting_on = self._what
            try:
                result = target(*args, **kwargs)
                if inspect.isawaitable(result):
                    result = await result
            except asyncio.CancelledError:
                # The case ran out of budget here. Leave the name in place: it is what the
                # failure message reports, and clearing it on the way out would erase the
                # only account of what the case was waiting for.
                raise
            self._station.waiting_on = None
            return result

        return call


class ExternalChargePoint:
    """CSMS-side driver for a charge point that is already connected."""

    def __init__(self, config: ChargePointConfig, csms: MockCSMS, actions=None) -> None:
        self.cfg = config
        self.csms = csms
        self._registration_status: str | None = None
        self.errors: list[str] = []
        #: What the driver did to the station on the run's behalf, for the report. The
        #: reference station has the same list; a case against somebody else's station still
        #: needs an account of the restores, and this is it.
        self.events: list[str] = []
        #: How far into the rig's own event log this run has mirrored.
        self._events_mirrored = 0
        self._closing = False
        self._event_mirror: asyncio.Task | None = None
        #: The certificate serials the station held before the run installed anything. The
        #: restore deletes only what is not here, so a factory root is never the suite's to
        #: delete. None means the station would not say, and then nothing is deleted.
        self.certificates_at_start: set[str] | None = None
        #: The boot this run has seen, kept for the lifetime of the run. A station boots
        #: once per process, not once per connection, so a reconnect must not lose it.
        self.boot_call: rpc.Call | None = None
        #: The physical action the case is waiting for right now, if any. The runner reads it
        #: when a case runs out of budget, so the failure says what it was waiting for.
        self.waiting_on: str | None = None
        #: Every inbound call this run has seen, across reconnects.
        self._all_calls: list[rpc.Call] = []
        self._seen_ids: set[str] = set()
        #: TLS handshake refusals the CSMS itself watched. An external station connects to
        #: this run's own endpoint, so the suite never presents it a listener to refuse;
        #: the cases that need one are skipped before they read this.
        self.tls_failure_log: list[tuple[str, str, str]] = []
        #: The station's local authorization list version when the run started. OCPP has no
        #: message that reads the entries, so the version is the only starting point a restore
        #: can have; None means the station would not say, and the restore reports that rather
        #: than assuming the list was untouched.
        self.local_list_version_at_start: int | None = None
        self.external = True
        #: How many display-message reports this run has asked for, so each requestId is its own.
        self._display_request_seq = 0
        #: How many times a case asked the station whether the connector was authorised and
        #: the rig could not say, so the connection's last AuthorizeRequest answered instead.
        #: The runner reports the cases this happened in; a rig that does not report the
        #: station's authorization state is a named limit, not a silent one.
        self.authorization_fallbacks = 0
        #: The rig's action API, when the station under test has one. Without it the cases
        #: that need hands are skipped; with it they run, which is the difference between
        #: "works on the cases that need no hardware" and "works on the list".
        self.actions = actions
        #: Device-model values this case changed on the station, newest last, so the
        #: station is left as the case found it.
        #: (component, variable[, instance]) -> the value it held before this case.
        self._changed_variables: list[tuple[tuple, str | None]] = []
        #: The CSMS answers a case scripted, and a scripted answer is global: it outlives the
        #: case that set it unless the restore takes it back. Snapshotted here so the restore
        #: puts back what the case found rather than what the case left.
        self._defaults_snapshot: dict | None = None
        #: The station's device model is not visible from a CSMS, so the cases read the one
        #: the configuration declares. Anything the configuration does not say is the
        #: default the suite documents, not a guess about this station.
        self.device_model = DeviceModel(
            config.connectors,
            config.variables,
            network_slots=config.network_profile_slots,
            connector_types=config.connector_types,
            der_variables=getattr(config, "der_variables", False),
            # The variables only one edition declares: a 2.1 station reports PaymentCtrlr,
            # tariff and DER values that the 2.0.1 list does not carry, and a device model
            # built without them answers a 2.1 case from the wrong document.
            extra_variables=getattr(config, "extra_variables", ()),
        )

    #: Station state a CSMS cannot see. A case that reads one of these gets a skip that
    #: names it, instead of an AttributeError that reads like the suite falling over. Each
    #: name is a real member of the reference charge point, so a case that uses it is a case
    #: that needs to look inside the station.
    STATION_INTERNAL = frozenset(
        {
            "auth",
            "monitors",
            "faults",
            "installed",
            "evs",
            "events",
            "install_contract_certificate",
            "connector_lock_failure",
            "generate_external_constraint",
            "set_station_state",
            # Private members a case reaches for the station's own transaction state. They are
            # listed here so the answer is the same named skip as every other internal read,
            # rather than an AttributeError that reads like the suite falling over.
            "_key",
            "_tx_update",
        }
    )

    #: The reason for a member whose generic one would be vague. "Not visible to a CSMS" invites
    #: the reader to look for a substitute, and for some of these there is none: the message has
    #: to say that, or the next person spends an afternoon building one that cannot exist.
    STATION_INTERNAL_REASONS = {
        "_key": (
            "the case indexes the station's own transaction state by the station's key (EVSE, "
            "connector), which a CSMS never sees: a real station reports the transaction, not "
            "the key the case looks it up by"
        ),
        "_tx_update": (
            "the case drives the station's own transaction state machine to make it report a "
            "state, and a real station runs that machine itself: no message makes a station "
            "report a state it is not in"
        ),
        "installed": (
            "the case reads the station's installed certificates, and a CSMS can only ask for "
            "roots and V2G certificate chains: GetInstalledCertificateIds has no "
            "ChargingStationCertificate type, so which station certificate is installed cannot be "
            "read from the CSMS side at all"
        ),
    }

    def __getattr__(self, name: str):
        # A member listed as station-internal answers with a skip, whether or not its name is
        # private: `_key` and `_tx_update` are private members of the reference station, and a
        # case that reaches one has met a limitation, not a crash.
        if name in type(self).STATION_INTERNAL:
            specific = type(self).STATION_INTERNAL_REASONS.get(name)
            if specific:
                raise StationInternal(specific)
            raise StationInternal(
                f"the case reads the station's own {name!r}, which lives inside the charge point "
                "and is not visible to a CSMS"
            )
        # Other underscore names are the interpreter's and the libraries': a probe for one of
        # those is not a case reading the station, so it stays an ordinary AttributeError.
        if name.startswith("_"):
            raise AttributeError(name)
        raise StationInternal(
            f"the case reaches the station's own {name!r}, which only the suite's reference station "
            "has; a real charge point does not expose it to a CSMS, so the case cannot run here"
        )

    # ------------------------------------------------------------- lifecycle
    async def connect(self, url: str | None = None) -> None:
        return None

    async def start_event_mirror(self) -> None:
        """Begin copying the station's own event log, for the checks that read it."""
        if self.actions is not None and self._event_mirror is None:
            self._event_mirror = asyncio.create_task(self._mirror_station_events())

    async def close(self) -> None:
        # A case that changed the station's settings puts them back, whatever happened.
        if self._event_mirror is not None:
            self._event_mirror.cancel()
            self._event_mirror = None
        await self.restore_configuration()

    def connection_calls(self, action: str | None = None) -> list[FrameRecord]:
        """Every request the station sent on this connection, including before the case.

        The per-case trace window starts when the case does, and a station that dialled in
        sent its boot, its connector status and its startup events before that. The session
        keeps the calls it answered, which is the record a case against a real station needs.
        """
        session = self.csms.session
        calls = list(getattr(session, "calls", []) or [])
        # Keep every call this run has seen. A station that reconnects starts a new session
        # with an empty record, and the boot, the connector statuses and the startup events
        # it already sent are still the record of what this station did.
        for call in calls:
            if call.unique_id not in self._seen_ids:
                self._seen_ids.add(call.unique_id)
                self._all_calls.append(call)
        calls = list(self._all_calls)
        frames: list[FrameRecord] = []
        seen: set[str] = set()
        for position, call in enumerate(calls):
            if action and call.action != action:
                continue
            seen.add(call.unique_id)
            frames.append(
                FrameRecord(
                    index=position,
                    t=0.0,
                    at="",
                    direction="cp->csms",
                    kind="CALL",
                    action=call.action,
                    unique_id=call.unique_id,
                    payload=call.payload,
                )
            )
        # A station boots once per process. If it reconnected, or the current session's
        # record no longer carries the boot, the boot this run saw is still the boot the
        # reusable Booted state is about.
        if self.boot_call is not None and action in (None, "BootNotification"):
            if self.boot_call.unique_id not in seen:
                frames.insert(
                    0,
                    FrameRecord(
                        index=-1,
                        t=0.0,
                        at="",
                        direction="cp->csms",
                        kind="CALL",
                        action=self.boot_call.action,
                        unique_id=self.boot_call.unique_id,
                        payload=self.boot_call.payload,
                    ),
                )
        return frames

    @property
    def registration_status(self) -> str | None:
        """The answer the CSMS gave to the last boot this connection sent.

        Read from the connection instead of remembered: a case that triggers a boot, or powers
        the station on again, asks about the boot that has just happened, and a stored string
        would still be describing the one before it.
        """
        call = self._boot_on_connection()
        if call is not None:
            status = self._response_status(call)
            if status is not None:
                return status
        return self._registration_status

    @registration_status.setter
    def registration_status(self, value: str | None) -> None:
        self._registration_status = value

    # ------------------------------------------------------------------- boot
    async def await_connection_boot(self, timeout: float = 20.0) -> bool:
        """Wait for the station's own BootNotification before driving it.

        A CSMS sees the socket open before the station has sent its boot, and a station
        that is still booting answers a TriggerMessage for BootNotification with Accepted
        and then boots twice. Waiting for the boot the station sends anyway is both
        cheaper and closer to what a lab does: it does not poke a station that is
        mid-boot. Returns True when a boot arrived on this connection.
        """
        session = self.csms.session
        if session is None:
            return False
        existing = self._boot_on_connection()
        if existing is not None:
            self.registration_status = self._response_status(existing)
            return True
        try:
            call = await asyncio.wait_for(session.peer.queue_for("BootNotification").get(), timeout)
        except asyncio.TimeoutError:
            return False
        if not isinstance(call, rpc.Call):
            return False
        self.boot_call = call
        self.registration_status = self._response_status(call)
        await asyncio.sleep(0.2)
        await self._snapshot_installed_certificates()
        return True

    async def _snapshot_installed_certificates(self) -> None:
        """Remember the certificates the station arrived with, before any case installs one.

        A certificate cannot be told from another by asking later which the suite installed:
        GetInstalledCertificateIds lists what the station holds, whoever put it there. What
        can be told is the difference between that list at the start of the run and the same
        list at the end, and that difference is what the restore is allowed to delete.
        """
        try:
            response = await self.csms.call("GetInstalledCertificateIds", {}, timeout=5)
        except Exception as exc:  # noqa: BLE001 - a station that will not list is a reason
            self.errors.append(f"certificate snapshot: {type(exc).__name__}: {exc}")
            return
        serials = set()
        for chain in (response or {}).get("certificateHashDataChain") or []:
            serial = ((chain.get("certificateHashData") or {}).get("serialNumber") or "").upper()
            if serial:
                serials.add(serial)
        self.certificates_at_start = serials

    async def boot(self, reason: str = "PowerUp") -> dict:
        session = self.csms.session
        if session is None:
            raise ActionUnavailable("no charge point connected")
        if self.registration_status == "Accepted" and self.boot_call is not None:
            # Registered earlier in this run. A reconnect is a reconnect, not a reboot:
            # the station booted once and the CSMS keeps that boot and its answer.
            return {"status": "Accepted", "source": "the boot this run already saw"}
        queue = session.peer.queue_for("BootNotification")
        floor = len(self.csms.trace.frames)
        call = self._boot_already_seen(floor)
        if call is not None:
            self.boot_call = call
            self.registration_status = self._response_status(call)
            return {"status": self.registration_status}
        try:
            call = await asyncio.wait_for(queue.get(), 0.3)
        except asyncio.TimeoutError:
            # A lab would power cycle the unit; the closest a CSMS can do is ask
            # for a BootNotification, which makes the charge point boot again.
            response: dict | None = None
            try:
                response = await self.csms.call(
                    "TriggerMessage", {"requestedMessage": "BootNotification"}, timeout=5
                )
            except rpc.CallErrorResponse as exc:
                self.errors.append(f"TriggerMessage failed: {exc.code}")
            refused = isinstance(response, dict) and response.get("status") not in (None, "Accepted")
            if refused:
                # A station refuses to boot again only when it has nothing to boot for:
                # Rejected is a registered station saying so, not a failed registration.
                # Record it as registered instead of hunting for a boot frame that this
                # connection, after a reconnect, will never carry.
                self.registration_status = "Accepted"
                return {"status": self.registration_status, "source": "TriggerMessage Rejected"}
            try:
                if refused:
                    raise asyncio.TimeoutError
                call = await asyncio.wait_for(queue.get(), 10.0)
            except asyncio.TimeoutError:
                # A station that is already registered may answer TriggerMessage with
                # Rejected, which the specification allows: there is nothing for it to boot
                # again for. The boot it sent when it dialled in is the one this connection
                # has, so that is the boot the case can assert on.
                # A boot frame from an earlier case must never answer this case's question:
                # the run's own boot on this connection is the only one that is about the
                # station as it stands, and a case that has just been told Rejected would
                # otherwise read the answer the case before it earned.
                connect_boot = self._boot_on_connection()
                if connect_boot is None:
                    raise ActionUnavailable("the charge point sent no BootNotificationRequest") from None
                # The response itself is outside this case's trace window, so the CSMS's own
                # configured answer is the record of what it told the station.
                self.registration_status = self._response_status(connect_boot) or self.csms.cfg.boot_status
                return {"status": self.registration_status}
        self.registration_status = self._response_status(call)
        # The CSMS sees the response before the station has finished processing
        # it; give it a moment before sending the next request.
        await asyncio.sleep(0.15)
        return {"status": self.registration_status}

    def _boot_on_connection(self) -> rpc.Call | None:
        """The last boot this connection sent, whenever it arrived.

        The session keeps every inbound call it answered, so this survives the per-case
        trace window: the boot a station sends when it dials in happens before any case runs.
        """
        session = self.csms.session
        for call in reversed(getattr(session, "calls", []) or []):
            if call.action == "BootNotification":
                return call
        return None

    def _boot_already_seen(self, floor: int) -> rpc.Call | None:
        """Only a boot that arrived since this call counts; older boots are stale."""
        for frame in reversed(self.csms.trace.frames):
            if frame.index <= floor:
                break
            if frame.direction == "cp->csms" and frame.kind == "CALL" and frame.action == "BootNotification":
                return rpc.Call(frame.unique_id, "BootNotification", frame.payload or {})
        return None

    def _response_status(self, call: rpc.Call) -> str | None:
        for frame in reversed(self.csms.trace.frames):
            if frame.kind == "CALLRESULT" and frame.unique_id == call.unique_id:
                return (frame.payload or {}).get("status")
        return None

    async def ensure_registered(self, timeout: float = 6.0) -> None:
        """Bring the charge point back to a registered state between cases.

        A previous case may have left it Rejected (TC_B_30_CS); in that state the
        specification only allows it to send BootNotification, so wait for its
        retry rather than fighting it.
        """
        if self.registration_status == "Accepted":
            return
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while loop.time() < deadline:
            try:
                await self.csms.call("TriggerMessage", {"requestedMessage": "BootNotification"}, timeout=2)
            except Exception:
                pass
            try:
                await self.boot()
            except ActionUnavailable:
                pass
            if self.registration_status == "Accepted":
                break
            await asyncio.sleep(0.2)
        await self.connectors_operative()

    def _evse_ids(self) -> list[int]:
        """The EVSE ids this station offers, read from the connector pairs in the configuration.

        ``station.connectors`` is a list of EVSE/connector pairs, not a count, so the ids have
        to be taken from the pairs: taking ``max()`` of the list raises TypeError and the
        restore then silently does nothing, which is how a case inherited the connector state
        of the case before it.
        """
        ids: set[int] = set()
        for pair in list(self.cfg.connectors or []):
            if isinstance(pair, (list, tuple)) and pair:
                ids.add(int(pair[0]))
            elif isinstance(pair, int):
                ids.add(pair)
        return sorted(ids) or [1]

    async def set_connector_status(self, status: str) -> bool:
        """Put the station's connectors into the status a case declared it needs.

        A case that checks what a station does with an Unavailable connector has to be given
        one; a case that checks a cable coming back Occupied has to be given an Available one.
        ChangeAvailability is the only way a CSMS can ask, and the station answers with a
        StatusNotification the case can then read.
        """
        operational = "Operative" if status == "Available" else "Inoperative"
        accepted = False
        for evse_id in self._evse_ids():
            try:
                answer = await self.csms.call(
                    "ChangeAvailability",
                    {"operationalStatus": operational, "evse": {"id": evse_id}},
                    timeout=3,
                )
            except Exception:  # noqa: BLE001 - a station that will not take it says so below
                continue
            accepted = accepted or (answer or {}).get("status") in ("Accepted", "Scheduled")
        return accepted

    async def connectors_operative(self) -> None:
        """Put the connectors back to Operative between cases, the way a lab would.

        A case that ends with a connector Unavailable leaves the station that way, and the
        next case's boot then reports Unavailable for a connector it expects Available.
        Best effort: a station that refuses ChangeAvailability is left as it is, and the
        case that depends on it says so.
        """
        for evse_id in self._evse_ids():
            for _attempt in range(2):
                try:
                    answer = await self.csms.call(
                        "ChangeAvailability",
                        {"operationalStatus": "Operative", "evse": {"id": evse_id}},
                        timeout=3,
                    )
                except Exception:
                    break
                # Scheduled means the station will do it; Accepted means it has. Anything
                # else is a station that will not take the restore, and a second ask is the
                # only way to tell a slow station from a refusing one.
                if (answer or {}).get("status") in ("Accepted", "Scheduled"):
                    break

    # --------------------------------------------------------- CSMS-driven bits
    async def heartbeat(self) -> dict:
        return await self.csms.call("TriggerMessage", {"requestedMessage": "Heartbeat"}, timeout=5)

    async def status_notification(self, evse_id: int, connector_id: int, status: str) -> dict:
        return await self.csms.call(
            "TriggerMessage",
            {"requestedMessage": "StatusNotification", "evse": {"id": evse_id, "connectorId": connector_id}},
            timeout=5,
        )

    # ------------------------------------------------- physical actions
    def _rig(self, what: str):
        if self.actions is None:
            raise ActionUnavailable(
                f"{what} is a physical action, and this run has no action API to perform it: "
                "start the station's rig and pass --actions URL"
            )
        return _RigProxy(self, what)

    @property
    def ev(self):
        raise ActionUnavailable(
            "the case needs the station's EV state (cable, state of charge, charging), "
            "which a CSMS cannot see; an action API can drive those actions but not read "
            "the state a case asserts on"
        )

    async def cold_boot(self) -> dict:
        rig = self._rig("a cold boot")
        # The answer to the boot this causes is the one a controlled-boot case judges, so the
        # run's first boot is forgotten here: registration_status means "the answer to the boot
        # the station has just made", and a case that has set the CSMS to answer Pending or
        # Rejected reads it from this.
        self.boot_call = None
        self.registration_status = None
        floor = len(self.csms.trace.frames)
        await rig.cold_boot()
        deadline = asyncio.get_running_loop().time() + 20.0
        while asyncio.get_running_loop().time() < deadline:
            # Only a boot that arrived after the power cycle counts: the run's first boot is on
            # the same trace, and it was answered before the case set the CSMS's answer.
            call = self._boot_already_seen(floor)
            status = self._response_status(call) if call is not None else None
            if status is not None:
                self.boot_call = call
                self.registration_status = status
                return {"status": status}
            await asyncio.sleep(0.05)
        raise ActionUnavailable("the station did not boot on the connection the power cycle made")

    async def restore_registration(self) -> None:
        """Put a station whose boot was refused back to Accepted, through the rig.

        A case can leave the station registered as Pending or Rejected - TC_B_30_CS is about
        exactly that - and no CSMS message puts it back: a station told its registration was
        refused answers the CSMS's requests with CALLERROR, including the TriggerMessage that
        would ask it to boot again. The next case then meets a station that refuses everything
        and its own boot check fails on a verdict the case before it earned. The rig is the
        station's control API, so the power cycle is asked for there.

        Without a rig nothing can be asked: a harness cannot power-cycle a station it did not
        start. The step says so in the run rather than pretending the station came back, and
        the cases that need a registered station report what they met.
        """
        if self.registration_status in (None, "Accepted"):
            return
        if self.actions is None:
            self.events.append(
                "registration restore: the station is "
                f"{self.registration_status!r} after the case and there is no action API to "
                "power-cycle it, so the next case meets it as it stands"
            )
            return
        # The answer this case scripted is not the answer to the restore's boot; the next case
        # clears the script anyway, so it is cleared here rather than one case late.
        self.csms.reset_script()
        answer = await self.cold_boot()
        status = answer.get("status")
        self.events.append(f"registration restore: the power cycle was answered {status!r}")
        if status != "Accepted":
            self.errors.append(
                "registration restore: the station answered "
                f"{status!r} to the boot the power cycle caused"
            )

    async def enter_parking_bay(
        self, evse_id: int | None = None, connector_id: int | None = None
    ) -> None:
        rig = self._rig("driving into a parking bay")
        await rig.enter_parking_bay(evse_id or 1)

    async def leave_parking_bay(
        self, evse_id: int | None = None, connector_id: int | None = None
    ) -> None:
        rig = self._rig("driving out of a parking bay")
        await rig.leave_parking_bay(evse_id or 1)

    @property
    def roots(self):
        raise ActionUnavailable(
            "the case reads the root certificates the station has installed, which a CSMS "
            "cannot see"
        )

    async def reset_connectors(self) -> None:
        """Put every connector back to a clean baseline through the rig, between cases.

        A transaction or a reservation left by an earlier case is state the CSMS cannot see
        and cannot clear from its own record: the station is the only side that knows. The rig
        is the station's own control API, so the reset is asked for there - the same shape as
        the connector status and the EV state, and the same rule: anything a case can leave
        behind belongs in the restore, whether or not the case meant to leave it.
        """
        rig = self._rig("resetting a connector between cases")
        for evse_id, connector_id in list(self.cfg.connectors or []):
            await rig.reset_connector(int(evse_id), int(connector_id))

    async def plug_in(self, evse_id: int | None = None, connector_id: int | None = None) -> None:
        rig = self._rig("plugging a cable into the charge point")
        await rig.plug_in(evse_id or 1, connector_id or 1)

    async def plug_out(self, evse_id: int | None = None, connector_id: int | None = None) -> None:
        rig = self._rig("removing a cable from the charge point")
        await rig.plug_out(evse_id or 1, connector_id or 1)

    async def present_token(
        self, token: str, evse_id: int | None = None, connector_id: int | None = None
    ) -> str | None:
        rig = self._rig("presenting an idToken at the charge point")
        # Only what this presentation caused counts. The connection record reaches back
        # before the case, so a stale AuthorizeRequest for the same token - the setup's own
        # authorization, for instance - would answer for a station that never asked the
        # CSMS this time, which is a pass the case has not earned.
        seen_before = {call.unique_id for call in self.connection_calls("Authorize")}
        answer = await rig.present_token(token)
        status = answer.get("status") if isinstance(answer, dict) else None
        if status:
            return status
        # A rig can present the token without being able to read the decision it caused.
        # The CSMS knows its own answer, so read that: the station's AuthorizeRequest for
        # this token and the response this CSMS gave it. That is the CSMS's own record,
        # not a guess about what the station decided.
        return await self._authorize_status(token, timeout=3.0, seen_before=seen_before)

    async def _authorize_status(
        self, token: str, timeout: float = 3.0, *, seen_before: frozenset[str] | set[str] = frozenset()
    ) -> str | None:
        """The status this CSMS answered the station's AuthorizeRequest for ``token``.

        ``seen_before`` is the set of AuthorizeRequest ids the connection already carried
        when the token was presented: one of those was caused by something else, and its
        answer says nothing about this call.
        """
        deadline = asyncio.get_running_loop().time() + timeout
        while True:
            unique_ids: list[str] = []
            for frame in self.connection_calls("Authorize"):
                if frame.unique_id in seen_before:
                    continue
                # OCPP 2.0.1 spells the idToken's value "idToken" inside the idToken object.
                id_token = (frame.payload or {}).get("idToken") or {}
                value = id_token.get("idToken") or id_token.get("value")
                if isinstance(value, str) and value.lower() == token.lower():
                    unique_ids.append(frame.unique_id)
            for frame in self.csms.trace.frames:
                if frame.kind in ("CALLRESULT", "CALLERROR") and frame.unique_id in unique_ids:
                    status = (frame.payload or {}).get("idTokenInfo", {}).get("status")
                    if status:
                        return status
            if asyncio.get_running_loop().time() >= deadline:
                return None
            await asyncio.sleep(0.1)

    async def unplug(self, evse_id: int | None = None, connector_id: int | None = None) -> None:
        """The EV is disconnected from the EVSE."""
        rig = self._rig("removing a cable from the charge point")
        await rig.unplug(evse_id or 1, connector_id or 1)

    async def disconnect(self, reason: str = "test") -> None:
        """The connection drops the way a network outage would; the cable stays in."""
        rig = self._rig("dropping the charge point's connection")
        await rig.disconnect()

    async def apply_local_generation(self, limit: float, *, source: str = "EMS") -> int:
        """An external system reports the power available locally."""
        rig = self._rig("reporting locally available power to the charge point")
        return int((await rig.local_generation(float(limit))).get("profiles", 0))

    async def generate_external_constraint(self, limit: float | None = None) -> int:
        """Install the station's external-constraint profile, as an EMS limit would."""
        rig = self._rig("reporting an external constraint to the charge point")
        return int((await rig.external_constraint(float(limit or 0))).get("profiles", 0))

    async def start_energy_transfer(
        self, evse_id: int | None = None, connector_id: int | None = None
    ) -> None:
        """The EV starts transferring energy on that connector."""
        rig = self._rig("starting energy transfer on the charge point")
        await rig.start_energy_transfer(evse_id or 1, connector_id or 1)

    async def suspend_evse(self, evse_id: int | None = None, connector_id: int | None = None) -> None:
        """The EVSE stops delivering power, the way the EV or the grid would stop it."""
        rig = self._rig("suspending power on the charge point")
        await rig.suspend_charging(evse_id or 1, connector_id or 1)

    async def resume_evse(self, evse_id: int | None = None, connector_id: int | None = None) -> None:
        """The EVSE delivers power again."""
        rig = self._rig("resuming power on the charge point")
        await rig.resume_charging(evse_id or 1, connector_id or 1)

    async def connector_authorization(
        self, evse_id: int, connector_id: int
    ) -> tuple[str | None, str | None] | None:
        """What the station holds as this connector's authorization, or None if it will not say.

        The question a case actually has is about the station: is this connector authorised
        now. A CSMS cannot see that - no OCPP message reports it - and ``auth_status`` below is
        not it either: that is the last AuthorizeRequest the whole connection carried, so after
        the first case that authorised anybody it answers "Accepted" for every case after it.
        The rig is the station's control API, so this asks there, and the answer is the
        station's own state rather than a reading of the wire.

        None means the rig does not report it. A caller that gets None has to say so and count
        it: a silent fallback to the connection-wide reading is the defect this replaces.
        """
        if self.actions is None:
            return None
        try:
            answer = await self.actions.state()
        except Exception as exc:  # noqa: BLE001 - a rig that cannot answer says so below
            self.events.append(f"authorization state: the rig could not be asked: {exc}")
            return None
        if not isinstance(answer, dict) or "authorizations" not in answer:
            return None
        held = (answer.get("authorizations") or {}).get(f"{evse_id}/{connector_id}")
        if not isinstance(held, dict):
            return (None, None)
        return (held.get("status"), held.get("token"))

    @property
    def auth_status(self) -> str | None:
        """The status this CSMS answered the station's last AuthorizeRequest with.

        Read from the frames the connection carried: the station's most recent AuthorizeRequest
        and the CALLRESULT or CALLERROR that answered it. None when the connection has carried no
        AuthorizeRequest, or when the last one is still unanswered, or when the answer is a
        CALLERROR - a value invented here would be believed by every case that goes through
        common.energy_transfer_started, and those are most of the transaction block.
        """
        requests = self.connection_calls("Authorize")
        if not requests:
            return None
        last = requests[-1]
        for frame in self.csms.trace.frames:
            if frame.unique_id != last.unique_id:
                continue
            if frame.kind == "CALLERROR":
                return None
            if frame.kind == "CALLRESULT":
                info = (frame.payload or {}).get("idTokenInfo") or {}
                status = info.get("status")
                return status if isinstance(status, str) else None
        return None

    async def reported_display_messages(self) -> dict[int, dict]:
        """Ask the station which display messages it holds, and return what it reports.

        A CSMS cannot read a station's display memory. It sends GetDisplayMessages, the
        station answers with a status, and - when it holds anything that matches - sends a
        NotifyDisplayMessages carrying the messages. The response has no message list of its
        own in either edition, so the report is that notification, matched by requestId.

        An empty dict means the station reported holding nothing, which is what a case that
        expects a message to have been refused reads. A station that answers Accepted and
        then reports nothing has said nothing at all, and that raises: a case must not
        conclude a message was refused because the station stayed quiet.
        """
        request_id = self._next_display_request_id()
        # The frame is read from the trace, which carries every message the station sent
        # whether or not a handler answered it.
        mark = len(self.csms.trace.frames)
        try:
            response = await self.csms.call(
                "GetDisplayMessages", {"requestId": request_id}, timeout=DISPLAY_REPORT_TIMEOUT_S
            )
        except rpc.CallErrorResponse as exc:
            if exc.code in ("NotImplemented", "NotSupported"):
                raise ActionUnavailable(
                    "the station does not answer GetDisplayMessages, so the suite cannot ask it "
                    f"which display messages it holds ({exc.code}: {exc.description})"
                ) from exc
            raise
        if response.get("status") != "Accepted":
            return {}
        deadline = asyncio.get_running_loop().time() + DISPLAY_REPORT_TIMEOUT_S
        while True:
            for frame in self.csms.trace.frames[mark:]:
                if frame.direction != "cp->csms" or frame.action != "NotifyDisplayMessages":
                    continue
                payload = frame.payload or {}
                if payload.get("requestId") != request_id:
                    continue
                # messageInfo is the field both documents name; a station that sends the
                # list under "messages" is still reporting, and the case's own schema check
                # is where that spelling is judged.
                reported = payload.get("messageInfo") or payload.get("messages") or []
                return {
                    message["id"]: message
                    for message in reported
                    if isinstance(message, dict) and isinstance(message.get("id"), int)
                }
            if asyncio.get_running_loop().time() >= deadline:
                raise RuntimeError(
                    "the station answered GetDisplayMessages Accepted and sent no "
                    f"NotifyDisplayMessages for requestId {request_id}, so the suite cannot tell "
                    "which display messages it holds"
                )
            await asyncio.sleep(0.05)

    def _next_display_request_id(self) -> int:
        """A requestId no case uses, so the report the driver reads is the answer to its own."""
        self._display_request_seq += 1
        return DISPLAY_REQUEST_ID_BASE + self._display_request_seq

    async def stop_local(
        self,
        token: str | None = None,
        evse_id: int | None = None,
        connector_id: int | None = None,
    ) -> None:
        raise ActionUnavailable(
            "stopping at the charge point is a physical action the action API does not cover "
            "yet; it is in the OCA procedure's list and belongs in the next version of it"
        )

    async def suspend_ev(self, evse_id: int | None = None, connector_id: int | None = None) -> None:
        rig = self._rig("suspending charging on the EV side")
        await rig.suspend_charging(evse_id or 1, connector_id or 1)

    async def resume_ev(self, evse_id: int | None = None, connector_id: int | None = None) -> None:
        rig = self._rig("resuming charging on the EV side")
        await rig.resume_charging(evse_id or 1, connector_id or 1)

    async def ev_connect_timeout(self, evse_id: int | None = None, connector_id: int | None = None) -> None:
        """Give the station its EV connection timeout, the way a lab waits it out.

        The reference station fires the timer on demand. A real station fires it when
        ``TxCtrlr.EVConnectionTimeOut`` expires after an authorization with no cable, and a
        CSMS cannot fire it: it can only give the station the time. So this shortens the
        timer with SetVariables when the station allows that, waits for the station to send
        the TransactionEvent that ends the session, and puts the timer back afterwards.

        It does not decide anything: the case checks the event it expects. If the station
        will not report or accept the timer, this raises ActionUnavailable and the case
        skips with that reason rather than waiting an unknown length of time.
        """
        original = await self._ev_connection_timeout_seconds()
        restore = False
        if original is None or original > EV_TIMEOUT_TARGET_S:
            if await self._set_ev_connection_timeout(EV_TIMEOUT_TARGET_S):
                restore = original is not None
                wait = EV_TIMEOUT_TARGET_S
            elif original is not None and original <= EV_TIMEOUT_MAX_WAIT_S:
                # The station will not let its timer be shortened, but its own value fits in
                # a case, so wait for that instead.
                wait = original
            else:
                raise ActionUnavailable(
                    "the station will not report or accept TxCtrlr.EVConnectionTimeOut, so the suite "
                    "cannot tell how long its EV connection timeout is; a laboratory sets it before "
                    "the run"
                )
        else:
            wait = original
        try:
            deadline = asyncio.get_running_loop().time() + wait + EV_TIMEOUT_MARGIN_S
            while asyncio.get_running_loop().time() < deadline:
                if self._ended_on_ev_connect_timeout():
                    return
                await asyncio.sleep(0.25)
        finally:
            if restore and original is not None:
                await self._set_ev_connection_timeout(original)

    def _ended_on_ev_connect_timeout(self) -> bool:
        """Whether this case's station reported the EV connection timeout.

        The case's own window, not the connection's: a timeout an earlier case caused is
        not this station ending this case's session.
        """
        trace = getattr(self.csms, "trace", None)
        since = getattr(trace, "since", None)
        if callable(since):
            frames = [
                frame
                for frame in since(getattr(self, "case_mark", 0))
                if frame.direction == "cp->csms" and frame.kind == "CALL" and frame.action == "TransactionEvent"
            ]
        else:
            # A CSMS double without a trace: the connection record is all there is.
            frames = self.connection_calls("TransactionEvent")
        return any((frame.payload or {}).get("triggerReason") == "EVConnectTimeout" for frame in frames)

    async def _read_variable(self, component: str, variable: str, instance: str | None = None) -> str | None:
        """A device-model value as the station reports it, or None when it will not say."""
        wanted: dict = {"name": variable}
        if instance is not None:
            wanted["instance"] = instance
        try:
            answer = await self.csms.call(
                "GetVariables",
                {"getVariableData": [{"component": {"name": component}, "variable": wanted}]},
                timeout=5,
            )
        except rpc.CallErrorResponse as exc:
            # The station answered, and said no. The value it had stays unknown, so the
            # report says so instead of pretending there was nothing to put back.
            self.errors.append(f"could not read {component}.{variable}: CALLERROR {exc.code}")
            return None
        except Exception:  # noqa: BLE001 - a station that will not answer is a reason, not a crash
            return None
        for result in (answer or {}).get("getVariableResult") or []:
            if result.get("attributeStatus") != "Accepted":
                continue
            value = result.get("attributeValue")
            return None if value is None else str(value)
        return None

    async def _set_variable(
        self, component: str, variable: str, value: str, instance: str | None = None
    ) -> tuple[bool, str]:
        """Ask the station to use a value. (accepted, the status it gave)."""
        wanted: dict = {"name": variable}
        if instance is not None:
            # The document's variable object carries the instance: MessageAttempts with
            # instance TransactionEvent is a different value from the plain one. It is not
            # an attributeType, which is only Actual, Target, MinSet or MaxSet.
            wanted["instance"] = instance
        try:
            answer = await self.csms.call(
                "SetVariables",
                {
                    "setVariableData": [
                        {
                            "attributeValue": value,
                            "component": {"name": component},
                            "variable": wanted,
                        }
                    ]
                },
                timeout=5,
            )
        except rpc.CallErrorResponse as exc:
            # A CALLERROR is the station's own answer, and its code is what the report
            # should name: "RpcError" told the reader nothing about why the case could not run.
            return False, f"CALLERROR {exc.code}" + (f" ({exc.description})" if exc.description else "")
        except Exception as exc:  # noqa: BLE001
            return False, type(exc).__name__
        for result in (answer or {}).get("setVariableResult") or []:
            status = str(result.get("attributeStatus") or "no status")
            if status in ("Accepted", "RebootRequired"):
                return True, status
            return False, status
        return False, "no result"

    @staticmethod
    def _variable_of(key: tuple) -> dict:
        """The VariableType of one (component, variable[, instance]) key."""
        wanted: dict = {"name": key[1]}
        if len(key) > 2 and key[2] is not None:
            wanted["instance"] = key[2]
        return wanted

    async def _read_variables(self, keys) -> dict[tuple, str | None]:
        """The values to put back, in one GetVariables."""
        data = [
            {"component": {"name": key[0]}, "variable": self._variable_of(key)}
            for key in keys
        ]
        if not data:
            # A GetVariablesRequest with an empty getVariableData is not a legal message, and the
            # schema sweep says so. Nothing to read means nothing to send: three cases errored on
            # this against a station that had left no variables to put back.
            return {}
        try:
            answer = await self.csms.call("GetVariables", {"getVariableData": data}, timeout=5)
        except rpc.CallErrorResponse as exc:
            for key in keys:
                self.errors.append(f"could not read {key[0]}.{key[1]}: CALLERROR {exc.code}")
            return {}
        except Exception:  # noqa: BLE001 - a station that will not answer is a reason, not a crash
            return {}
        out: dict[tuple, str | None] = {}
        results = (answer or {}).get("getVariableResult") or []
        for key, result in zip(keys, results):
            if result.get("attributeStatus") != "Accepted":
                continue
            value = result.get("attributeValue")
            out[key] = None if value is None else str(value)
        return out

    async def _set_variables(self, wanted: dict[tuple, str]) -> tuple[dict[tuple, bool], dict[tuple, str]]:
        """Ask for every value in one SetVariables. (accepted by key, the status it gave)."""
        if not wanted:
            # The other half of the empty-request guard in _read_variables: a case whose
            # configure hook changes something that is not a device-model variable has
            # nothing to read and nothing to write, and an empty setVariableData is the same
            # illegal message the read side was already kept from sending.
            return {}, {}
        # A station declares how many items one SetVariables may carry (DeviceDataCtrlr.
        # ItemsPerMessage, 10 by default in the reference station). A case can configure more
        # than that, and one oversized request makes the station reject everything past the
        # limit - which reads as "the station will not take values it declares writable".
        limit = 10
        items = list(wanted.items())
        accepted: dict[tuple, bool] = {}
        statuses: dict[tuple, str] = {}
        for start in range(0, len(items), limit):
            batch = items[start:start + limit]
            data = [
                {
                    "attributeValue": value,
                    "component": {"name": key[0]},
                    "variable": self._variable_of(key),
                }
                for key, value in batch
            ]
            try:
                answer = await self.csms.call("SetVariables", {"setVariableData": data}, timeout=5)
            except rpc.CallErrorResponse as exc:
                status = f"CALLERROR {exc.code}" + (f" ({exc.description})" if exc.description else "")
                for key, _ in batch:
                    statuses[key] = status
                continue
            except Exception as exc:  # noqa: BLE001
                for key, _ in batch:
                    statuses[key] = type(exc).__name__
                continue
            results = (answer or {}).get("setVariableResult") or []
            for (key, _), result in zip(batch, results):
                statuses[key] = str(result.get("attributeStatus") or "no status")
        for key in wanted:
            statuses.setdefault(key, "no result")
            accepted[key] = statuses[key] in ("Accepted", "RebootRequired")
        return accepted, statuses

    async def _ev_connection_timeout_seconds(self) -> float | None:
        """``TxCtrlr.EVConnectionTimeOut`` as the station reports it, or None."""
        value = await self._read_variable("TxCtrlr", "EVConnectionTimeOut")
        if value is None:
            return None
        try:
            return max(1.0, float(value))
        except ValueError:
            return None

    async def _set_ev_connection_timeout(self, seconds: float) -> bool:
        """Ask the station to use this timeout. True when it accepted."""
        accepted, _ = await self._set_variable("TxCtrlr", "EVConnectionTimeOut", str(int(seconds)))
        return accepted

    #: The variables that let a station decide an authorization itself. Turning them off for
    #: a case is reversible with SetVariables, unlike emptying a local authorization list,
    #: which OCPP cannot read back.
    LOCAL_AUTHORIZATION_VARIABLES = ("LocalPreAuthorize", "LocalAuthorizeOffline")

    async def _turn_off_local_authorization(self) -> bool:
        """Make the CSMS the decider by setting the station's own authorization off.

        Returns True when the station has at least one of these variables, so the case can
        go ahead: no list is touched, and restore_configuration puts the station's own values
        back when the case ends.
        """
        found = False
        for variable in self.LOCAL_AUTHORIZATION_VARIABLES:
            current = await self._read_variable("AuthCtrlr", variable)
            if current is None:
                continue
            found = True
            if current.strip().lower() != "true":
                continue
            accepted, _status = await self._set_variable("AuthCtrlr", variable, "false")
            if accepted:
                self._changed_variables.append((("AuthCtrlr", variable), current))
        return found

    async def prepare_authorization(self) -> None:
        """Make the station ask the CSMS, when the run asked for that.

        A station that authorizes from its own cache or its local authorization list never
        sends an AuthorizeRequest, so a case written for CSMS authorization cannot run
        against it. Clearing that is a change to somebody else's station, so it happens only
        behind the run's own flag, and only when the suite can see that nothing is lost:

        - the local authorization list is read with GetLocalListVersion first. That message
          returns a version number and nothing else: OCPP 2.0.1 has no message that reads the
          entries of a local authorization list, so a list with anything in it cannot be put
          back by anyone, by this suite or by a laboratory's own tool. A station holding one
          therefore skips, naming the version, rather than being quietly emptied.
        - the authorization cache is cleared with ClearCache. A cache is not readable either,
          but it holds nothing of its own: it refills from the next AuthorizeResponse, so
          clearing it loses no configuration.
        """
        if await self._turn_off_local_authorization():
            # The station's own authorization is off for this case and goes back afterwards.
            # Nothing was emptied, and no list had to be readable for that to work.
            return
        version = await self._local_list_version()
        if version is None:
            raise ActionUnavailable(
                "the run asked to clear the station's authorization before this case, and the "
                "station did not answer GetLocalListVersion, so the suite cannot tell whether it "
                "holds a local authorization list it would not be able to put back"
            )
        if version:
            raise ActionUnavailable(
                f"the station holds a local authorization list (version {version}), and OCPP has no "
                "message that reads its entries, so the suite cannot restore it after clearing it. "
                "Clear the list before the run, or run without --clear-auth-cache"
            )
        status = await self._clear_cache()
        if status != "Accepted":
            raise ActionUnavailable(
                f"the station did not accept ClearCache ({status}), so it may keep answering from "
                "its own authorization cache and a case written for CSMS authorization cannot run"
            )

    async def _local_list_version(self) -> int | None:
        """The station's local authorization list version, or None when it will not say."""
        try:
            answer = await self.csms.call("GetLocalListVersion", {}, timeout=5)
        except Exception:  # noqa: BLE001
            return None
        version = (answer or {}).get("versionNumber")
        return version if isinstance(version, int) else None

    async def _clear_cache(self) -> str:
        """ClearCache, and the status the station answered with."""
        try:
            answer = await self.csms.call("ClearCache", {}, timeout=5)
        except Exception as exc:  # noqa: BLE001
            return type(exc).__name__
        return str((answer or {}).get("status") or "no status")

    async def _mirror_station_events(self) -> None:
        """Copy the station's own event log into this run, so a check can read it.

        A case that asserts on what the station recorded - "the station tried the new profile
        twice", "it fell back" - reads ``ctx.cp.events``. Against a real station those events
        live on the station, and the rig is the only way to ask for them.
        """
        while not self._closing:
            if self.actions is not None:
                try:
                    station_events = await self.actions.events()
                except Exception:  # noqa: BLE001 - a rig that cannot answer is not a case failure
                    station_events = []
                if len(station_events) > self._events_mirrored:
                    self.events.extend(station_events[self._events_mirrored:])
                    self._events_mirrored = len(station_events)
            await asyncio.sleep(0.1)

    async def apply_case_configuration(self, wanted: dict[tuple, str]) -> None:
        """Set the device-model values a case declares, on a station that is not the suite's.

        The reference station is configured in process, before it starts. A real station
        has to be asked with SetVariables, and it may refuse: a variable it does not have,
        or one it keeps read-only. Either way the case cannot run as written, so it skips
        with the variable named instead of failing on a setting the suite could not make.

        A station that authorizes locally is a good example of the same thing: it is
        behaving as it was configured, and a case written for CSMS authorization cannot
        be made to fit it from the CSMS side.
        """
        # One read and one write, whatever the case configures: a case can ask for forty
        # values, and forty round trips in each direction is how a run that ends in a skip
        # came to take half a minute before it decided to skip. The messages are the same;
        # only the batching is new.
        before = await self._read_variables(wanted)
        accepted, statuses = await self._set_variables(wanted)
        refusals: list[str] = []
        for key, value in wanted.items():
            if accepted.get(key):
                self._changed_variables.append((key, before.get(key)))
                # The station took the value, so the model the cases read has to carry it: a
                # case that sets AlignedDataCtrlr.Interval and then checks the timestamps
                # against it was reading the value the suite declared, not the one it set.
                self.device_model.set_value(key[0], key[1], value)
            else:
                component, variable = key[0], key[1]
                refusals.append(f"{component}.{variable} = {value!r} ({statuses.get(key, 'no status')})")
        if refusals:
            await self.restore_configuration()
            raise ActionUnavailable(
                "this case needs device-model values the station will not take: "
                + ", ".join(refusals)
                + ". The station keeps its own configuration, so the case cannot run as written "
                "here; a laboratory sets these before the run."
            )

    async def restore_display_messages(self) -> None:
        """Clear the display messages an earlier case installed.

        A display message outlives the case that set it: the next case that asks for every
        message gets the ones nobody meant to leave, and a case that expects none at all
        fails for a reason it did not cause. The CSMS knows the ids it set, so it clears
        those; a station that has already forgotten one answers Rejected, which is ignored.
        """
        for message_id in self._display_message_ids():
            try:
                await self.csms.call("ClearDisplayMessage", {"id": message_id}, timeout=5)
            except Exception as exc:  # noqa: BLE001 - a restore must never fail the run
                self.errors.append(f"display message restore: {type(exc).__name__}: {exc}")

    def _display_message_ids(self) -> list[int]:
        ids: list[int] = []
        for frame in getattr(self.csms.trace, "frames", []):
            if frame.direction == "csms->cp" and frame.kind == "CALL" and frame.action == "SetDisplayMessage":
                message_id = ((frame.payload or {}).get("message") or {}).get("id")
                if isinstance(message_id, int) and message_id not in ids:
                    ids.append(message_id)
        return ids

    async def restore_variable_monitors(self) -> None:
        """Put the station's monitors back to the set it was born with.

        A monitor a case installs changes what a report of every monitor contains, and a
        case that selects another monitoring base drops monitors it did not mean to lose -
        including the station's own availability monitors. The specification's way back is
        SetMonitoringBase FactoryDefault: the station removes the monitors outside that base
        and restores the ones it shipped with.
        """
        try:
            await self.csms.call("SetMonitoringBase", {"monitoringBase": "FactoryDefault"}, timeout=5)
        except Exception as exc:  # noqa: BLE001 - a restore must never fail the run
            self.errors.append(f"monitor restore: {type(exc).__name__}: {exc}")

    async def restore_reservations(self) -> None:
        """Cancel the reservations an earlier case made.

        A reservation outlives the case that made it and makes the connector it holds
        unavailable to the next case: a case that expects an empty connector meets one that
        is already reserved, and the station answers Occupied for a reservation nobody
        meant to leave. A lab clears the unit between cases; a CSMS cancels what it made.
        """
        for reservation_id in self._reservation_ids():
            try:
                await self.csms.call("CancelReservation", {"reservationId": reservation_id}, timeout=5)
            except Exception as exc:  # noqa: BLE001 - a restore must never fail the run
                self.errors.append(f"reservation restore: {type(exc).__name__}: {exc}")

    def _reservation_ids(self) -> list[int]:
        """Every reservation id this connection's CSMS asked for, oldest first.

        The id comes from the ReserveNow request, not the response: ReserveNowResponse
        defines only status, statusInfo and customData, so the station cannot answer with
        the id, and the CSMS is the one that chose it.
        """
        ids: list[int] = []
        for frame in getattr(self.csms.trace, "frames", []):
            if frame.direction != "csms->cp" or frame.kind != "CALL" or frame.action != "ReserveNow":
                continue
            reservation_id = (frame.payload or {}).get("id")
            if isinstance(reservation_id, int) and reservation_id not in ids:
                ids.append(reservation_id)
        return ids

    async def restore_certificates(self) -> None:
        """Delete the certificates an earlier case installed.

        A certificate a case installs stays installed, so the next case that asks the
        station what it holds gets a list it did not start with, and a case asserting that
        nothing is installed fails for a reason it did not cause. Only a run that installed
        a certificate is cleaned up: the station's own provisioned certificates are not the
        suite's to delete, and a run that installed none leaves them alone.
        """
        if not self._certificates_installed_this_run():
            return
        if self.certificates_at_start is None:
            # The station would not list its certificates when the run started, so there is
            # no way to tell its own roots from the ones a case installed. Deleting the lot
            # would strip a real station of its factory CSMS and manufacturer roots, which
            # is worse than leaving a test certificate behind.
            self.errors.append(
                "certificate restore: the station would not list its certificates at the start of "
                "the run, so the suite cannot tell its own from the ones a case installed; nothing "
                "was deleted"
            )
            return
        try:
            response = await self.csms.call("GetInstalledCertificateIds", {}, timeout=5)
        except Exception as exc:  # noqa: BLE001 - a restore must never fail the run
            self.errors.append(f"certificate restore: {type(exc).__name__}: {exc}")
            return
        for chain in (response or {}).get("certificateHashDataChain") or []:
            hash_data = chain.get("certificateHashData") or {}
            if not hash_data:
                continue
            serial = (hash_data.get("serialNumber") or "").upper()
            if not serial or serial in self.certificates_at_start:
                # The station arrived with this one: it is not the suite's to delete.
                continue
            try:
                await self.csms.call("DeleteCertificate", {"certificateHashData": hash_data}, timeout=5)
            except Exception as exc:  # noqa: BLE001
                self.errors.append(f"certificate restore: {type(exc).__name__}: {exc}")

    def _certificates_installed_this_run(self) -> bool:
        """Whether this run sent an InstallCertificate at all."""
        for frame in getattr(self.csms.trace, "frames", []):
            if (
                frame.direction == "csms->cp"
                and frame.kind == "CALL"
                and frame.action == "InstallCertificate"
            ):
                return True
        return False

    async def restore_charging_profiles(self) -> None:
        """Clear the charging profiles an earlier case installed.

        A profile outlives the case that set it: the station applies it to the next case's
        session, which then meets a limit or a schedule nobody asked for and fails a check
        it did not cause. A lab clears the unit between cases; a CSMS does the same with
        ClearChargingProfile and no criteria, which the specification defines as every
        profile the station holds.
        """
        ids = self._charging_profile_ids()
        if not ids:
            return
        for profile_id in ids:
            try:
                response = await self.csms.call(
                    "ClearChargingProfile", {"chargingProfileId": profile_id}, timeout=5
                )
            except Exception as exc:  # noqa: BLE001 - a restore must never fail the run
                self.errors.append(f"charging profile restore: {type(exc).__name__}: {exc}")
                continue
            status = (response or {}).get("status")
            if status not in (None, "Accepted", "Unknown"):
                self.errors.append(
                    f"charging profile restore: the station answered {status} to ClearChargingProfile "
                    f"for profile {profile_id}"
                )

    def _charging_profile_ids(self) -> list[int]:
        """Every charging profile id this run set, oldest first.

        ClearChargingProfile with no criteria means every profile the station holds, which
        includes the operator's own TxDefaultProfile and any site power cap: clearing those
        silently removes the profile that limits a real installation's load. So the ids come
        from the SetChargingProfile requests this run sent, the same way the display
        messages do, and nothing else is touched.
        """
        ids: list[int] = []
        for frame in getattr(self.csms.trace, "frames", []):
            if frame.direction != "csms->cp" or frame.kind != "CALL" or frame.action != "SetChargingProfile":
                continue
            profile = (frame.payload or {}).get("chargingProfile") or {}
            profile_id = profile.get("id")
            if isinstance(profile_id, int) and profile_id not in ids:
                ids.append(profile_id)
        return ids

    async def restore_locks(self) -> None:
        """Unlock every connector a case may have left locked, between cases.

        A plug-retention case, a remote-unlock case or a fault that keeps a connector held
        can leave a lock behind, and the next case then meets a connector that will not take
        a cable - a failure it did not cause, on a station that is behaving. The station's
        lock is not readable over OCPP, so the CSMS asks for an unlock on every connector it
        is configured with. Unlocked, UnknownConnector and NotSupported are answers that
        leave nothing to do; anything else is recorded rather than failing the run.
        """
        for evse_id, connector_id in list(self.cfg.connectors or []):
            try:
                response = await self.csms.call(
                    "UnlockConnector",
                    {"evseId": int(evse_id), "connectorId": int(connector_id)},
                    timeout=5,
                )
            except Exception as exc:  # noqa: BLE001 - a restore must never fail the run
                self.errors.append(f"connector lock restore: {type(exc).__name__}: {exc}")
                continue
            status = (response or {}).get("status")
            if status not in (None, "Unlocked", "UnknownConnector", "NotSupported"):
                self.errors.append(
                    f"connector lock restore: the station answered {status} to UnlockConnector "
                    f"for EVSE {evse_id} connector {connector_id}"
                )

    async def restore_network_profile(self) -> None:
        """Point the suite's own network slot back at the CSMS the station is talking to.

        Neither edition has a message that reads a slot back, so what the slot held before
        the run cannot be put back - that is why the suite writes only one reserved slot and
        nothing else (see :mod:`ocppconform.netprofile`). What a restore can still do is
        undo the case that failed before its own cleanup: a slot left pointing at a listener
        that stopped answering is a dead failover, and the reserved slot is written back to
        the live CSMS, which is the end state the cases themselves leave.
        """
        base = str(getattr(self.csms, "url", None) or "").rstrip("/")
        if not base:
            # A harness CSMS that answers messages without listening has no URL to write.
            return
        try:
            response = await self.csms.call(
                "SetNetworkProfile",
                {
                    "configurationSlot": RESERVED_SLOT,
                    "connectionData": {
                        "ocppTransport": "JSON",
                        "messageTimeout": 30,
                        "ocppCsmsUrl": f"{base}/{self.cfg.identity}",
                        "securityProfile": int(self.cfg.security_profile),
                        "ocppInterface": "Wired0",
                        "ocppVersion": "OCPP20",
                    },
                },
                timeout=5,
            )
        except Exception as exc:  # noqa: BLE001 - a restore must never fail the run
            self.errors.append(f"network profile restore: {type(exc).__name__}: {exc}")
            return
        status = (response or {}).get("status")
        if status not in (None, "Accepted", "NotSupported"):
            self.errors.append(
                f"network profile restore: the station answered {status} to SetNetworkProfile "
                f"for the reserved slot {RESERVED_SLOT}"
            )

    async def restore_transactions(self, timeout: float = 10.0) -> None:
        """End a transaction an earlier case left running, the way a lab clears the unit.

        One connection carries the whole run. A case that ends early - a check it failed, a
        station that ignored a stop, a fault the case injected - leaves its transaction open
        on the station, and every case after it meets a busy connector: ChangeAvailability
        answers Scheduled instead of Accepted, the connector never reports Available, and a
        case about availability fails for a reason it did not cause. A CSMS cannot see the
        station's transaction table, but it does have its own record of the TransactionEvents
        this connection carried, so the ones that started and never ended are the ones to
        stop. What the station refuses to stop is recorded in ``errors`` rather than failing
        the run: the next case's own checks are where the station is judged.
        """
        for transaction_id in self._open_transactions():
            try:
                await self.csms.call(
                    "RequestStopTransaction", {"transactionId": transaction_id}, timeout=5
                )
            except Exception as exc:  # noqa: BLE001 - a restore must never fail the run
                self.errors.append(
                    f"transaction restore: RequestStopTransaction for {transaction_id} failed: "
                    f"{type(exc).__name__}: {exc}"
                )
                continue
            deadline = asyncio.get_running_loop().time() + timeout
            while asyncio.get_running_loop().time() < deadline:
                if transaction_id not in self._open_transactions():
                    break
                await asyncio.sleep(0.1)
            else:
                self.errors.append(
                    f"transaction restore: the station did not end transaction {transaction_id}"
                )

    def _open_transactions(self) -> list[str]:
        """The transactions this connection saw start and never saw end, oldest first."""
        return [transaction.transaction_id for transaction in self.transactions.values()]

    @property
    def transactions(self) -> dict[tuple[int, int], "Transaction"]:
        """The transactions running now, as the frames this connection carried describe them.

        A CSMS cannot read a station's transaction table. What it has is the TransactionEvents
        the station sent: a transaction that started and has not ended is running, and that is
        the whole of what a CSMS knows. The fields come from the frames, so the object is the
        station's own report of itself, not a guess - and what the frames do not carry (the
        energy register, whether the station announced its EVSE) is left at the default rather
        than invented.

        A station that never reports its transactions leaves this empty, which is the honest
        answer for a CSMS: it is why a case that asserts a transaction is running must fail
        against such a station rather than pass on an empty mapping.
        """
        from .cp import Transaction

        running: dict[tuple[int, int], Transaction] = {}
        for call in self.connection_calls("TransactionEvent"):
            payload = call.payload or {}
            info = payload.get("transactionInfo") or {}
            transaction_id = info.get("transactionId")
            if not isinstance(transaction_id, str):
                continue
            evse = info.get("evse") or {}
            evse_id = evse.get("id") if isinstance(evse, dict) else None
            connector_id = info.get("connectorId")
            key = (
                int(evse_id) if isinstance(evse_id, int) else self.cfg.evse_id,
                int(connector_id) if isinstance(connector_id, int) else self.cfg.connector_id,
            )
            if payload.get("eventType") == "Ended":
                running.pop(key, None)
                continue
            token = (payload.get("idToken") or {}).get("idToken")
            running[key] = Transaction(
                transaction_id=transaction_id,
                evse_id=key[0],
                connector_id=key[1],
                seq_no=int(payload.get("seqNo") or 0),
                charging_state=str(info.get("chargingState") or "EVConnected"),
                id_token=token if isinstance(token, str) else None,
                remote_start_id=info.get("remoteStartId"),
                stopped_reason=info.get("stoppedReason"),
            )
        return running

    @property
    def transaction(self) -> "Transaction | None":
        """The transaction on this station's default connector, or None."""
        return self.transactions.get((self.cfg.evse_id, self.cfg.connector_id))

    async def snapshot_local_list_version(self) -> None:
        """Record the station's local authorization list version before any case runs.

        Taken once, at the start of the run: a case that writes the list would otherwise move
        the number the restore compares against. A station that will not answer leaves this
        None, and the restore then says it cannot tell whether the list was changed rather
        than assuming it was not.
        """
        if self.local_list_version_at_start is not None:
            return
        self.local_list_version_at_start = await self._local_list_version()

    async def restore_local_list(self) -> None:
        """Put the station's local authorization list back to what the run found.

        OCPP has no message that reads the entries of a local authorization list:
        GetLocalListVersion returns a version number and nothing else. So this works from the
        two things a CSMS can see - the version the station reports and the SendLocalList
        requests this connection sent - and it records what it could not put back instead of
        leaving it unsaid. A list left modified without a word is a failure the next case gets
        blamed for.
        """
        sent = [
            frame.payload or {}
            for frame in getattr(self.csms.trace, "frames", [])
            if frame.direction == "csms->cp" and frame.kind == "CALL" and frame.action == "SendLocalList"
        ]
        if not sent:
            return
        start = self.local_list_version_at_start
        if start is None:
            self.errors.append(
                "local list restore: the station did not report its local authorization list "
                "version at the start of the run, so the suite cannot tell whether a case "
                "changed the list; a case after this one may be running against a list the "
                "suite wrote"
            )
            return
        now = await self._local_list_version()
        if now is None:
            self.errors.append(
                "local list restore: the station did not answer GetLocalListVersion after a case "
                "wrote its local authorization list, so nothing was restored and a case after "
                "this one may be running against a list the suite wrote"
            )
            return
        replaced = any(payload.get("updateType") == "Full" for payload in sent)
        if start == 0:
            # The station held no list when the run started, so an empty Full puts it back:
            # the one case where the entries do not have to be read to be restored.
            if not replaced and now == 0:
                return
            await self._write_local_list(now + 1, "Full", [], "the station started with an empty list")
            return
        if replaced:
            self.errors.append(
                f"local list restore: the station held a local authorization list at version {start} "
                f"when the run started (it reports {now} now) and a case replaced it with a Full "
                "update. OCPP has no message that reads the entries, so they cannot be put back: "
                "every case after this one runs against the suite's list, not the station's"
            )
            return
        removed = [
            {"idToken": entry["idToken"]}
            for payload in sent
            if payload.get("updateType") == "Differential"
            for entry in payload.get("localAuthorizationList") or []
            if entry.get("idToken") and "idTokenInfo" in entry
        ]
        if not removed:
            return
        await self._write_local_list(now + 1, "Differential", removed, "the tokens this run added")

    async def _write_local_list(
        self, version: int, update_type: str, entries: list[dict], why: str
    ) -> None:
        """Send one SendLocalList and record what the station did with it."""
        payload: dict = {"versionNumber": version, "updateType": update_type}
        if entries:
            payload["localAuthorizationList"] = entries
        try:
            response = await self.csms.call("SendLocalList", payload, timeout=5)
        except Exception as exc:  # noqa: BLE001 - a restore must never fail the run
            self.errors.append(f"local list restore: SendLocalList failed: {type(exc).__name__}: {exc}")
            return
        status = (response or {}).get("status")
        if status != "Accepted":
            self.errors.append(
                f"local list restore: the station answered {status} to the SendLocalList that would "
                f"have put back {why}"
            )

    async def restore_connectors(self) -> None:
        """Put every connector back in service after a case, whatever the case left behind.

        One connection carries the whole run, so a case that takes a connector out of
        service - ChangeAvailability, a reservation, a transaction that never ended - would
        otherwise hand that state to every case after it. A CSMS cannot read a connector's
        state, so this asks the station to report it, makes the ones that are not Available
        operative again, and asks once more. What it cannot restore is recorded in
        ``errors`` for the report rather than failing the run: the next case's own checks
        are the place a station that will not come back is judged.
        """
        wanted = list(self.cfg.connectors)
        if not wanted:
            return
        # The EV state too: a case that plugged a cable in and never took it out leaves the
        # next case looking at an Occupied connector it did not ask for, which turns a case
        # that would have run into a skip. Unplug every connector and leave every bay, then
        # let the case's own declaration set the status it needs.
        if self.actions is not None:
            for evse_id, connector_id in wanted:
                try:
                    await self.actions.unplug(evse_id, connector_id)
                except Exception:  # noqa: BLE001 - a rig without a cable to pull says so
                    pass
            for evse_id, _connector_id in wanted:
                try:
                    await self.actions.leave_parking_bay(evse_id)
                except Exception:  # noqa: BLE001
                    pass
        try:
            for evse_id, connector_id in wanted:
                await self.csms.call(
                    "TriggerMessage",
                    {
                        "requestedMessage": "StatusNotification",
                        "evse": {"id": evse_id, "connectorId": connector_id},
                    },
                    timeout=5,
                )
            await asyncio.sleep(0.3)
            states = self._connector_states()
            out_of_service = [
                (evse_id, connector_id)
                for evse_id, connector_id in wanted
                if states.get((evse_id, connector_id)) not in (None, "Available")
            ]
            # Recorded rather than printed: a run that skips 187 cases on a connector's status
            # has to say what the restore saw and what it did, or the skip text is the only
            # account of it and it blames an earlier case without evidence.
            self.events.append(f"connector restore: statuses read {sorted(states.items())}")
            self.events.append(
                "connector restore: the station holds "
                f"{sorted((await self._read_connector_availability()).items())} before the restore"
            )
            if not out_of_service:
                return
            for evse_id, connector_id in out_of_service:
                await self.csms.call(
                    "ChangeAvailability",
                    {
                        "operationalStatus": "Operative",
                        "evse": {"id": evse_id, "connectorId": connector_id},
                    },
                    timeout=5,
                )
            await asyncio.sleep(0.3)
            after = self._connector_states()
            self.events.append(
                "connector restore: after ChangeAvailability Operative on "
                f"{out_of_service} the station reported {sorted(after.items())}"
            )
            held = await self._read_connector_availability()
            self.events.append(
                f"connector restore: the station holds {sorted(held.items())} after the Operative"
            )
            still = {
                key: state
                for key, state in self._connector_states().items()
                if key in out_of_service and state not in (None, "Available")
            }
            if still:
                self.errors.append(
                    "connector restore: the station did not report these connectors Available again: "
                    + ", ".join(f"evse {evse} connector {connector} ({state})" for (evse, connector), state in still.items())
                )
        except Exception as exc:  # noqa: BLE001 - a restore must never fail the run
            self.errors.append(f"connector restore: {type(exc).__name__}: {exc}")

    async def _read_connector_availability(self) -> dict[tuple[int, int], str | None]:
        """Connector.AvailabilityState per connector, as the station's device model reports it.

        The status notifications say what the station sent; this says what it holds. The two
        disagreeing is a station that keeps two stores, and the boot reading the one the
        restore did not write is the difference a run of skips turns on.
        """
        data = [
            {
                "component": {"name": "Connector", "evse": {"id": evse_id, "connectorId": connector_id}},
                "variable": {"name": "AvailabilityState"},
            }
            for evse_id, connector_id in self.cfg.connectors
        ]
        if not data:
            return {}
        try:
            answer = await self.csms.call("GetVariables", {"getVariableData": data}, timeout=5)
        except Exception:  # noqa: BLE001 - a station that will not answer says nothing
            return {}
        out: dict[tuple[int, int], str | None] = {}
        for result in (answer or {}).get("getVariableResult") or []:
            component = result.get("component") or {}
            evse = component.get("evse") or {}
            key = (int(evse.get("id", 0)), int(evse.get("connectorId", 0)))
            out[key] = result.get("attributeValue")
        return out

    def connector_states(self) -> dict[tuple[int, int], str]:
        """The last status each connector reported on this connection.

        A case that needs a connector in a particular state cannot read the station's own
        table, but the statuses the station sent are the CSMS's record of it, and they
        outlive the case that caused them.
        """
        return self._connector_states()

    def _connector_states(self) -> dict[tuple[int, int], str]:
        """The last status each connector reported on this connection."""
        states: dict[tuple[int, int], str] = {}
        for frame in self.connection_calls("StatusNotification"):
            payload = frame.payload or {}
            evse = payload.get("evse") or {}
            # StatusNotification carries evseId and connectorId at the top level; a few
            # stations wrap them, so both shapes are read.
            key = (
                int(evse.get("id", payload.get("evseId", 0))),
                int(evse.get("connectorId", payload.get("connectorId", 0))),
            )
            status = payload.get("connectorStatus")
            if status:
                states[key] = status
        return states

    def remember_defaults(self) -> None:
        """Take the CSMS's scripted answers as the case found them."""
        try:
            session = self.csms._session()
        except Exception:  # noqa: BLE001 - a CSMS that cannot be asked has nothing to restore
            self._defaults_snapshot = None
            return
        self._defaults_snapshot = dict(session.defaults)

    def restore_defaults(self) -> None:
        """Put the CSMS's scripted answers back, so the next case is not told this one's story.

        A default is global - set_default keeps it on the CSMS and not on the case - so a case
        that answers Authorize a particular way changes what the next case is told unless this
        runs. That is the same leak as the connector status and the EV state, one layer up: a
        case that leaves the CSMS scripted leaves the run describing a CSMS nobody asked for.
        """
        if self._defaults_snapshot is None:
            return
        try:
            session = self.csms._session()
        except Exception:  # noqa: BLE001
            return
        session.defaults.clear()
        session.defaults.update(self._defaults_snapshot)
        self.csms.global_defaults.clear()
        self.csms.global_defaults.update(self._defaults_snapshot)

    async def restore_configuration(self) -> None:
        """Put back every value this case changed on the station."""
        self.restore_defaults()
        # ClearCache on every case, not only the one that primed the cache. An entry in the
        # station's authorization cache is state, and it is not always this suite's priming that
        # put it there: TC_E_43_CS leaves the station with an authorization that TC_F_01_CS then
        # starts a transaction on before the cable is plugged, which is how a case that never
        # touched the cache inherited one. Same rule as the connector status - anything global a
        # case can cause to change belongs here, because the next thing that changes it may not
        # be the thing the guard was written for.
        #
        # Not behind --clear-auth-cache: that flag says what a case may assume about the cache
        # at the start. A station that answers Rejected has caching switched off, which is a
        # clean cache too.
        # Whether a Rejected answer is innocent depends on whether the cache is on: a station
        # with caching switched off has nothing to clear, but one that is caching and refuses
        # to clear is holding an entry the next case will inherit. Read the switch, because
        # the answer alone cannot tell those two apart - that assumption is what let TC_E_43_CS
        # leave an authorization behind while the restore called the clear a success.
        cache_enabled = await self._read_variable("AuthCacheCtrlr", "Enabled")
        try:
            status = await self._clear_cache()
        except Exception as exc:  # noqa: BLE001 - a restore that fails is reported, not raised
            self.errors.append(f"authorization cache restore: ClearCache failed: {exc}")
        else:
            refused_with_cache_on = status == "Rejected" and (cache_enabled or "").lower() in ("true", "1")
            if status not in ("Accepted", "Rejected") or refused_with_cache_on:
                self.errors.append(
                    f"authorization cache restore: the station answered {status} to ClearCache "
                    f"with AuthCacheCtrlr.Enabled={cache_enabled}, so whatever the last case left "
                    "in its cache is still there"
                )
        while self._changed_variables:
            key, before = self._changed_variables.pop()
            component, variable = key[0], key[1]
            instance = key[2] if len(key) > 2 else None
            if before is None:
                # The station would not say what the value was before the case changed it,
                # so it cannot be put back. Leaving that unsaid is how a station ends a run
                # different from how it started without the report mentioning it.
                self.errors.append(
                    f"configuration restore: {component}.{variable} was unreadable before the case "
                    f"changed it, so the value the case set is still on the station"
                )
                continue
            await self._set_variable(component, variable, before, instance)
            # The model this run reads has to go back too: it is the only view of the station
            # a CSMS has, and a value left there is one case's configuration deciding the next
            # case's verdict - the same leak the local authorization list had.
            self.device_model.set_value(component, variable, before, instance)
