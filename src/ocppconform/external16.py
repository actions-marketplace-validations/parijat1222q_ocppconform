"""Driving a real OCPP 1.6 charge point that dials in to the mock CSMS.

In external mode the station is somebody else's. The suite can send it messages and, where
the lab has a rig, ask for physical actions; it cannot read the station's memory. So this
driver answers a case from three sources, and says so plainly when a case asks for
something none of them can give:

- the rig, for physical actions: a cable in or out, a tag presented, the connection
  dropped, a connector reset;
- this CSMS's own record of the connection, for everything the station *told* us:
  transactions, connector status, and the reservations and charging profiles we sent;
- messages the CSMS can send, for configuration and installed certificates.

What is left - the fault injection the matrix uses, the outbox, the socket, the station's
own security and unlock events - exists only in the reference station. A case that needs
one raises :class:`StationInternal`, which the runner reports as a skip with the reason,
never as a pass: a case that could not check what it is named for must not go green.
"""

from __future__ import annotations

import asyncio
from typing import Any

from .cp16 import ChargePoint16Config
from .csms16 import MockCSMS16
from .actions import ActionNotSupported
from .external import ActionUnavailable, StationInternal
from .faults import Faults

#: How long a case waits for the station to do something the rig asked for.
DEFAULT_WAIT_S = 15.0

#: Connector states that only something physical at the station can produce, and the action
#: that produces each. A case that waits for one of these is asking the rig for it: without
#: a rig it has to be told so at once, because waiting out the case timeout reports a case
#: that could not be asked as a broken one.
RIG_STATUS: dict[str, str] = {
    "Preparing": "plugging a cable into the charge point",
    "SuspendedEV": "the EV pausing the charge",
    "SuspendedEVSE": "the station suspending the connector itself",
    "Faulted": "a fault at the connector",
}


class Transaction16:
    """An open transaction, in the shape a case reads one on the reference station.

    A case does ``transaction.transaction_id``, so a plain dict here would be an
    AttributeError from the driver instead of an answer.
    """

    def __init__(self, payload: dict[str, Any], response: dict[str, Any]) -> None:
        self.connector_id = int(payload.get("connectorId") or 1)
        self.id_tag = payload.get("idTag")
        self.meter_start = payload.get("meterStart")
        self.transaction_id = int(response.get("transactionId") or 0)
        self.timestamp = payload.get("timestamp")

    # The reference station spells them the way a case reaches for them, which in Python
    # is the same name; the aliases below cover the payload's own spelling too.
    @property
    def connectorId(self) -> int:
        return self.connector_id

    @property
    def idTag(self):
        return self.id_tag

    @property
    def meterStart(self):
        return self.meter_start

    @property
    def transactionId(self) -> int:
        return self.transaction_id

    def __repr__(self) -> str:
        return f"Transaction16({self.transaction_id} on connector {self.connector_id})"


class _Configuration16:
    """The station's configuration keys, read and changed over the wire.

    A case sets a key as if the station were the suite's own. A station that dials in is
    changed the way 1.6 changes one - ChangeConfiguration - so a write is queued and sent
    before the next thing the driver asks the station to do. Reads come from the last
    GetConfiguration, which the run refreshes at the start of every case.
    """

    def __init__(self, driver: "ExternalChargePoint16") -> None:
        self._driver = driver
        self._values: dict[str, str] = {}

    def __getitem__(self, key: str) -> str:
        return self._values[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self._values.get(key, default)

    def __contains__(self, key: str) -> bool:
        return key in self._values

    def items(self):
        return self._values.items()

    def __setitem__(self, key: str, value: Any) -> None:
        self._values[key] = str(value)
        self._driver._pending_config[key] = str(value)

    def __delitem__(self, key: str) -> None:
        raise StationInternal(
            f"removing the configuration key {key!r} is not something a CSMS can ask a "
            "station for in 1.6, so this case cannot be run here"
        )


class ExternalChargePoint16:
    """The 1.6 station interface, over a station that is not ours."""

    external = True

    def __init__(
        self,
        config: ChargePoint16Config | None = None,
        csms: MockCSMS16 | None = None,
        rig: Any = None,
        faults: Faults | None = None,
    ) -> None:
        self.cfg = config or ChargePoint16Config()
        self.csms = csms
        self._rig_client = rig
        # The matrix injects faults into the reference station; there is nothing to inject
        # into here, so every fault reads as off and no case silently believes one is on.
        self.faults = faults or Faults()
        self.errors: list[str] = []
        self.notes: list[str] = []
        self.connect_error: Exception | None = None
        self.inbound: list[dict[str, Any]] = []
        #: Keys a case set that the station has not been told about yet.
        self._pending_config: dict[str, str] = {}
        #: What the station answered GetConfiguration with, plus what the case set.
        self.configuration = _Configuration16(self)
        #: How many of the station's boots this case has already read.
        self._boots_read = 0
        #: Where this case's own frames start in the CSMS's record of the run.
        self.case_start = 0
        #: Where this case's own requests start: the CSMS records what it sent separately
        #: from what the station sent, so one index cannot scope both.
        self.requests_start = 0
        #: The budget the runner gave this case. A wait inside the case has to end before
        #: the budget does, or the case is reported as one that hung rather than as one that
        #: asked for something the station never did.
        self.case_budget: float | None = None

    # -------------------------------------------------------- configuration
    async def refresh_configuration(self) -> None:
        """Read the station's keys, then set up the ones this case asks for.

        A case's own ``cp16_config`` carries the station setup it needs - the authorization
        cache on, a short ConnectionTimeOut. On a station that dials in, that setup is
        ChangeConfiguration, and a station that refuses it has not been set up at all: the
        case skips with the key named rather than running against a station it did not ask
        for.
        """
        if self.csms is None:
            raise ActionUnavailable("no CSMS connection to ask the station for its configuration")
        if getattr(self.cfg, "fixed_cable", False):
            # Whether the cable is fixed is a property of the hardware in front of the case,
            # and no CSMS message sets or reads it. A case that needs one cannot be run here.
            raise ActionUnavailable(
                "this case needs a station with a fixed cable, which is a property of the "
                "unit and not something a CSMS can set on a station that dials in"
            )
        answer = await self.csms.request("GetConfiguration", {})
        self.configuration._values = {
            str(entry.get("key")): str(entry.get("value"))
            for entry in (answer or {}).get("configurationKey") or []
        }
        # The setup this case asks for, where the station has the key at all. A key it does
        # not report cannot be set on it, and that is noted rather than pretended. Only what
        # the case changed is pushed: the rest is the reference station's own defaults, which
        # say nothing about a station that dials in.
        baseline = ChargePoint16Config().configuration
        for key, value in (self.cfg.configuration or {}).items():
            if baseline.get(key) == value:
                continue
            if key not in self.configuration._values:
                self.notes.append(f"the station reports no {key} key, so the case's {value} could not be set")
                continue
            if self.configuration._values[key] != str(value):
                self.configuration[key] = value
        await self._flush_configuration()
        await self._set_stuck_locks()

    async def _set_stuck_locks(self) -> None:
        """Tell the station which of its connector locks cannot be released.

        A stuck lock is a unit condition, not a configuration key, so it goes to the rig rather
        than over the wire. It is pushed for every case, including the empty set, because the
        rig keeps it: a case that wants a working lock must not inherit the last case's stuck
        one.
        """
        stuck = getattr(self.cfg, "stuck_connector", None)
        wanted = [] if stuck is None else ([stuck] if isinstance(stuck, int) else list(stuck))
        if self._rig_client is None:
            if wanted:
                raise ActionUnavailable(
                    "this case needs a connector whose lock cannot be released, which is a "
                    "unit condition the rig has to set, and this run has no action API"
                )
            return
        try:
            await self._rig_client.stuck_lock(wanted)
        except ActionNotSupported:
            # A rig that has no such action is a station whose locks all work: there is
            # nothing to set, and only a case that needs a stuck lock is not run.
            if wanted:
                raise ActionUnavailable(
                    "this case needs a connector whose lock cannot be released, and this "
                    "station's rig has no way to make one stuck"
                ) from None

    async def _flush_configuration(self) -> None:
        while self._pending_config:
            key, value = next(iter(self._pending_config.items()))
            if self.csms is None:
                raise ActionUnavailable(f"no CSMS connection to set {key} on the station")
            answer = await self.csms.request("ChangeConfiguration", {"key": key, "value": value})
            status = (answer or {}).get("status")
            if status != "Accepted":
                raise ActionUnavailable(
                    f"the station answered {status!r} to ChangeConfiguration {key}={value}, "
                    "so this case cannot run against it as it is configured"
                )
            self._pending_config.pop(key)

    # ------------------------------------------------------------- the rig
    def _rig(self, what: str) -> Any:
        if self._rig_client is None:
            raise ActionUnavailable(
                f"{what} is a physical action, and this run has no action API to perform it: "
                "start the station's rig and pass --actions URL"
            )
        return self._rig_client

    async def plug_in(self, connector_id: int = 1, meter_start: int = 0) -> dict[str, Any]:
        await self._flush_configuration()
        await self.wait_until_online()
        rig = self._rig("plugging a cable into the charge point")
        seen = len(self.sent("StatusNotification"))
        await rig.plug_in(1, connector_id)
        return await self._wait_for(
            "StatusNotification", lambda call: True, what="the connector to report its status", since=seen
        )

    async def plug_out(self, connector_id: int = 1) -> None:
        await self._flush_configuration()
        rig = self._rig("removing a cable from the charge point")
        await rig.plug_out(1, connector_id)

    async def unplug(self, connector_id: int = 1) -> None:
        await self._flush_configuration()
        rig = self._rig("removing a cable from the charge point")
        await rig.unplug(1, connector_id)

    async def present_token(self, token: str | None = None, connector_id: int = 1) -> dict[str, Any]:
        await self._flush_configuration()
        await self.wait_until_online()
        rig = self._rig("presenting a tag at the charge point")
        answer = await rig.present_token(token or self.cfg.id_tag, connector_id)
        return answer if isinstance(answer, dict) else {}

    async def wait_until_online(self, timeout: float = 5.0) -> None:
        """Wait for a station that dropped the link to come back before asking it for more.

        A case that dropped the connection leaves the station dialling in again; a rig action
        sent into that gap lands on a station that is not listening, which reads as a fault
        and is only the reconnect.
        """
        if self._rig_client is None:
            return
        deadline = asyncio.get_running_loop().time() + timeout
        while not await self.station_online():
            if asyncio.get_running_loop().time() >= deadline:
                raise ActionUnavailable(f"the station did not reconnect within {timeout:g}s")
            await asyncio.sleep(0.05)

    async def station_online(self) -> bool:
        """Whether the station's link is up, as far as the rig can say."""
        if self._rig_client is None:
            return True
        try:
            state = await self._rig_client.state()
        except Exception:  # noqa: BLE001 - a rig that cannot say is not evidence of a drop
            return True
        return bool((state or {}).get("online", True))

    async def authorize(self, token: str | None = None) -> dict[str, Any]:
        """A tag read at the station is a physical act, so it goes through the rig."""
        return await self.present_token(token or self.cfg.id_tag)

    async def start_after_authorization(
        self, connector_id: int = 1, id_tag: str | None = None, meter_start: int = 0
    ) -> dict[str, Any]:
        """The tag is authorized first and the cable goes in afterwards."""
        seen = len(self.sent("StartTransaction"))
        await self.present_token(id_tag or self.cfg.id_tag, connector_id)
        await self.plug_in(connector_id)
        payload = await self._wait_for(
            "StartTransaction",
            lambda call: int(call.get("connectorId") or 0) == int(connector_id),
            what=f"a transaction on connector {connector_id}",
            since=seen,
        )
        transaction_id = None
        for transaction in self.transactions.values():
            if transaction.connector_id == int(connector_id):
                transaction_id = transaction.transaction_id
        return {"transactionId": transaction_id, "payload": payload}

    async def disconnect_network(self) -> None:
        await self._flush_configuration()
        rig = self._rig("dropping the station's connection")
        await rig.disconnect()

    async def reconnect(self, *, boot: bool = True) -> None:
        # The station reconnects on its own; the run waits for it rather than telling it to.
        await self.wait_for_connection()

    async def ev_disconnected(self, connector_id: int = 1, meter_stop: int = 900) -> None:
        """The EV side stops taking energy with the cable still in.

        What the station does next is configuration: StopTransactionOnEVSideDisconnect decides
        whether the transaction ends. The rig's pause is the EV side stopping, and the
        station's own answer to it is what the case reads.
        """
        await self._flush_configuration()
        await self.wait_until_online()
        rig = self._rig("the EV side disconnecting")
        await rig.suspend_charging(1, connector_id)

    async def remote_stop(self, transaction_id: int, meter_stop: int = 950) -> dict[str, Any]:
        """The CSMS stops the transaction; the station reports Finishing and then Available.

        The reference station does this in process. Here the stop has to go over the wire, so
        the driver asks the CSMS to send it and waits for the StopTransaction the station sends
        back, which is the same thing a case is reading.
        """
        await self._flush_configuration()
        seen = len(self.sent("StopTransaction"))
        await self.csms.request("RemoteStopTransaction", {"transactionId": int(transaction_id)})
        return await self._wait_for(
            "StopTransaction", lambda call: True, what="the StopTransaction for a remote stop", since=seen
        )

    async def lock_failure(self, connector_id: int = 1) -> None:
        """Make the connector's lock physically fail, and wait for the station to say so.

        The lock is a unit condition, so it is set on the rig; the station then tries to lock
        the connector it is about to use and reports Faulted with ConnectorLockFailure, which
        is the state the case reads.
        """
        await self._flush_configuration()
        await self.wait_until_online()
        rig = self._rig("a connector lock that cannot be released")
        seen = len(self.sent("StatusNotification"))
        await rig.stuck_lock([int(connector_id)])
        await self._wait_for(
            "StatusNotification",
            lambda call: int(call.get("connectorId") or 0) == int(connector_id)
            and str(call.get("status") or "") == "Faulted",
            what=f"connector {connector_id} to report Faulted when its lock fails",
            since=seen,
        )

    async def reset_connector(self, evse_id: int, connector_id: int) -> None:
        await self._flush_configuration()
        rig = self._rig("resetting a connector between cases")
        await rig.reset_connector(evse_id, connector_id)

    # ------------------------------------------------------ what it told us
    def sent(self, action: str) -> list[dict[str, Any]]:
        """Every ``action`` the station sent **in this case**, as the reference station
        reports them: the whole call, with the payload under ``payload``.

        Two things matter here. A case reads ``call["payload"]`` off this list, so returning
        bare payloads made every case that looked at what the station said fail with a
        KeyError from the driver. And the CSMS is one for the whole run, so without a scope a
        case reads the frames of the cases before it - a case that looks at ``stops[0]``
        finds an earlier case's stop and passes or fails for the wrong reason.
        """
        return [call for call in self._all_sent(action) if self._index_of(call) >= self.case_start]

    def _all_sent(self, action: str) -> list[dict[str, Any]]:
        """Every ``action`` the station sent on this connection, whatever the case."""
        if self.csms is None:
            return []
        return list(self.csms.calls_of(action))

    def _index_of(self, call: dict[str, Any]) -> int:
        calls = list(getattr(self.csms, "calls", []) or [])
        for position, candidate in enumerate(calls):
            if candidate is call:
                return position
        return 0

    @property
    def calls(self) -> list[dict[str, Any]]:
        return list(getattr(self.csms, "calls", []) or [])

    @property
    def case_calls(self) -> list[dict[str, Any]]:
        """The frames the station sent during this case, and none of the ones before it.

        The CSMS serves the whole run, so a check that reads ``calls`` validates every
        earlier case's frames again: one bad frame at connection start then fails every
        case after it, and a case that passes is passing on someone else's message.
        """
        return [call for call in self.calls if self._index_of(call) >= self.case_start]

    @property
    def transactions(self) -> dict[int, Transaction16]:
        """Open transactions, read from the frames rather than from station memory."""
        open_transactions: dict[int, Transaction16] = {}
        for call in self.calls:
            payload = call.get("payload") or {}
            response = call.get("response") or {}
            if call["action"] == "StartTransaction":
                transaction = Transaction16(payload, response)
                open_transactions[transaction.transaction_id] = transaction
            elif call["action"] == "StopTransaction":
                open_transactions.pop(int(payload.get("transactionId") or 0), None)
        return open_transactions

    @property
    def connector_status(self) -> dict[int, str]:
        """The last status each connector reported."""
        status: dict[int, str] = {}
        # The station's state, not this case's traffic: a case that reads it after a quiet
        # step would otherwise find nothing and call the station's silence a wrong state.
        for call in self._all_sent("StatusNotification"):
            payload = call.get("payload") or {}
            status[int(payload.get("connectorId") or 0)] = str(payload.get("status") or "")
        return status

    @property
    def charging_profiles(self) -> list[dict[str, Any]]:
        """The profiles this case set and the station accepted, as the profiles themselves.

        A case reads a profile's own fields - its purpose, its id, its stack level - so what
        comes back is the ``csChargingProfiles`` the CSMS sent, not the request that carried
        it: returning the request left every field the cases look at as None, and five
        smart-charging cases failed on a driver shape rather than on the station.

        A profile has an identity: setting one with a chargingProfileId the station already
        holds replaces it, and ClearChargingProfile removes the ones its filters name. The
        store is this case's own, for the same reason the frames are: one CSMS serves the
        whole run, and a profile an earlier case left behind is not this case's profile.
        """
        if self.csms is None:
            return []
        held: dict[int, dict[str, Any]] = {}
        connectors: dict[int, int] = {}
        for position, call in enumerate(getattr(self.csms, "requests", [])):
            if position < self.requests_start:
                continue
            action = call.get("action")
            payload = call.get("payload") or {}
            answer = call.get("response") or {}
            if answer.get("status") != "Accepted":
                continue
            if action == "SetChargingProfile":
                profile = payload.get("csChargingProfiles") or payload.get("cs_charging_profiles")
                if not isinstance(profile, dict):
                    continue
                profile_id = profile.get("chargingProfileId") or profile.get("charging_profile_id")
                if profile_id is None:
                    continue
                held[int(profile_id)] = dict(profile)
                connectors[int(profile_id)] = int(payload.get("connectorId") or payload.get("connector_id") or 0)
            elif action == "RemoteStartTransaction":
                # A remote start may carry the profile for the transaction it asks for; an
                # accepted start is the station taking that profile too.
                profile = payload.get("chargingProfile") or payload.get("charging_profile")
                if not isinstance(profile, dict):
                    continue
                profile_id = profile.get("chargingProfileId") or profile.get("charging_profile_id")
                if profile_id is None:
                    continue
                held[int(profile_id)] = dict(profile)
                connectors[int(profile_id)] = int(payload.get("connectorId") or payload.get("connector_id") or 0)
            elif action == "ClearChargingProfile":
                wanted_id = payload.get("id")
                wanted_connector = payload.get("connectorId") or payload.get("connector_id")
                wanted_purpose = payload.get("chargingProfilePurpose") or payload.get("charging_profile_purpose")
                wanted_stack = payload.get("stackLevel") or payload.get("stack_level")
                for profile_id in list(held):
                    profile = held[profile_id]
                    if wanted_id is not None and int(profile_id) != int(wanted_id):
                        continue
                    if wanted_connector is not None and connectors.get(profile_id) != int(wanted_connector):
                        continue
                    if wanted_purpose is not None and profile.get("chargingProfilePurpose") != wanted_purpose:
                        continue
                    if wanted_stack is not None and int(profile.get("stackLevel") or 0) != int(wanted_stack):
                        continue
                    held.pop(profile_id, None)
                    connectors.pop(profile_id, None)
        # A station applies the lowest stack level first, so that is the order a case reads.
        return sorted(held.values(), key=lambda profile: int(profile.get("stackLevel") or 0))

    @property
    def reservations(self) -> dict[int, dict[str, Any]]:
        held: dict[int, dict[str, Any]] = {}
        if self.csms is None:
            return held
        for position, call in enumerate(getattr(self.csms, "requests", [])):
            if position < self.requests_start:
                continue
            payload = call.get("payload") or {}
            if call.get("action") == "ReserveNow" and (call.get("response") or {}).get("status") == "Accepted":
                held[int(payload.get("reservationId") or 0)] = dict(payload)
            elif call.get("action") == "CancelReservation":
                held.pop(int(payload.get("reservationId") or 0), None)
        # A reservation a session carried is used up by that session: the station reports it
        # in the StartTransaction, and the CSMS's own view has to follow or it keeps a
        # reservation the station no longer holds.
        for call in self.sent("StartTransaction"):
            used = (call.get("payload") or {}).get("reservationId")
            if used is not None:
                held.pop(int(used), None)
        return held

    # ----------------------------------------------------- what we can send
    async def read_configuration(self) -> dict[str, str]:
        await self._flush_configuration()
        """The station's configuration, from GetConfiguration."""
        if self.csms is None:
            raise ActionUnavailable("no CSMS connection to ask the station for its configuration")
        answer = await self.csms.request("GetConfiguration", {})
        found: dict[str, str] = {}
        for entry in (answer or {}).get("configurationKey") or []:
            found[str(entry.get("key"))] = str(entry.get("value"))
        return found

    async def read_certificates(self) -> list[dict[str, Any]]:
        await self._flush_configuration()
        if self.csms is None:
            raise ActionUnavailable("no CSMS connection to ask the station for its certificates")
        answer = await self.csms.request("GetInstalledCertificateIds", {})
        return list((answer or {}).get("certificateHashData") or [])

    # ------------------------------------------------------------ waiting
    async def _wait_for(
        self,
        action: str,
        matches,
        *,
        what: str = "",
        timeout: float = DEFAULT_WAIT_S,
        since: int | None = None,
        whole_connection: bool = False,
    ) -> dict[str, Any]:
        """Wait for a message the station has not sent yet.

        ``since`` is the count of that message already on the wire before the action that
        makes the station send it. A rig action that reports its own result - plugging a
        cable in is reported by a StatusNotification the station sends as it does it - has
        answered by the time the action returns, so counting from after the call waits for
        a message that has already gone by.
        """
        if self.case_budget is not None:
            timeout = min(timeout, max(1.0, self.case_budget - 1.0))
        view = self._all_sent if whole_connection else self.sent
        seen = len(view(action)) if since is None else since
        deadline = asyncio.get_running_loop().time() + timeout
        while True:
            for call in view(action)[seen:]:
                payload = call.get("payload") or {}
                if matches(payload):
                    return payload
            if asyncio.get_running_loop().time() >= deadline:
                raise ActionUnavailable(
                    f"the station did not send {action} within {timeout:g}s"
                    + (f" ({what})" if what else "")
                )
            await asyncio.sleep(0.05)

    async def wait_for_connection(self, timeout: float = 60.0) -> None:
        """Wait for the station to be on the wire again.

        The station's first BootNotification is on this run from the start, so waiting for
        one of them returned at once and a case carried on against a station that was still
        offline. What a reconnect means is a live link, and the CSMS knows when it has one:
        it clears its event when the socket goes and sets it when a station dials back in.
        """
        if self.csms is None:
            raise ActionUnavailable("this run has no CSMS to wait on")
        connected = getattr(self.csms, "connected", None)
        if connected is None:
            # A CSMS that does not report its link: the best it can say is that a boot
            # arrived, which is what this used to wait for.
            await self.csms.wait_for_calls("BootNotification", count=1, timeout=timeout)
            return
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        # The drop reaches the CSMS on its own read loop, so give it a moment to notice
        # before deciding the link never went away at all.
        notice = loop.time() + min(2.0, timeout)
        while connected.is_set() and loop.time() < notice:
            await asyncio.sleep(0.02)
        while not connected.is_set():
            if loop.time() >= deadline:
                raise ActionUnavailable(f"the station did not reconnect within {timeout:g}s")
            await asyncio.sleep(0.02)

    async def boot(self) -> dict[str, Any]:
        """The station boots itself; a case gets the boot it sent, in order.

        The connection's own boot arrives before the first case runs, so waiting for the
        next one would wait for ever. Each call takes the next boot that has not been read
        yet, and a case that power cycles the unit gets the new boot the rig produced.
        """
        await self._flush_configuration()
        boots = self._all_sent("BootNotification")
        if len(boots) > self._boots_read:
            payload = boots[self._boots_read]
            self._boots_read += 1
        else:
            payload = await self._wait_for(
                "BootNotification", lambda call: True, what="the station's boot", whole_connection=True
            )
            self._boots_read = len(self._all_sent("BootNotification"))
        self.inbound.append({"action": "BootNotification", "payload": payload})
        return payload
    async def status_notification(self, connector_id: int, status: str, error_code: str = "NoError") -> dict[str, Any]:
        # A connector only reaches these states when a cable, an EV or a fault makes it. With
        # no rig the case is unanswerable, and saying that now is the honest answer; with one,
        # the wait below is for the status the rig action produced.
        # A connector that is already in the state the case asks for has answered: waiting
        # for a second notification of the same state waits for something a station has no
        # reason to send again.
        # The count is taken before the scan, not after it: a notification that arrives between
        # the two would be counted as already seen and then never read, and the wait sat out
        # its budget for a message the station had already sent.
        seen = len(self.sent("StatusNotification"))
        current = None
        for call in self._all_sent("StatusNotification"):
            payload = call.get("payload") or {}
            if int(payload.get("connectorId") or 0) == int(connector_id):
                current = payload
        if current is not None and str(current.get("status") or "") == status:
            return current
        await self.wait_until_online()
        physical = RIG_STATUS.get(status)
        if physical is not None:
            # Getting the rig client and asking it nothing left every case that needs a
            # cable, a pause or a fault waiting out its budget for a notification nobody had
            # caused. The rig is what puts the connector in the state; ask it.
            await self._make_status(self._rig(physical), connector_id, status)
        return await self._wait_for(
            "StatusNotification",
            lambda call: int(call.get("connectorId") or 0) == int(connector_id)
            and str(call.get("status") or "") == status,
            what=f"connector {connector_id} to report {status}",
            since=seen,
        )

    async def connection_timeout(self, connector_id: int = 1, seconds: float = 0.2) -> None:
        """The connector frees itself when ConnectionTimeOut passes with no session.

        The timer belongs to the station: nothing a CSMS can send makes a connector leave
        Preparing, so the driver waits for the notification instead of causing one. A station
        that never frees the connector is one this case cannot run against, and the wait says
        so with the state it last reported.
        """
        try:
            await self._wait_for(
                "StatusNotification",
                lambda call: int(call.get("connectorId") or 0) == int(connector_id)
                and str(call.get("status") or "") == "Available",
                what=f"connector {connector_id} to report Available once ConnectionTimeOut ({seconds:g}s) passed",
                timeout=max(5.0, seconds + 5.0),
            )
        except ActionUnavailable as exc:
            # The station's own last word is what makes this readable: a connector that went
            # to Charging instead never reached the timeout, and that is a different thing
            # from a station that sat in Preparing and ignored it.
            last = None
            for call in self.sent("StatusNotification"):
                payload = call.get("payload") or {}
                if int(payload.get("connectorId") or 0) == int(connector_id):
                    last = str(payload.get("status") or "")
            raise ActionUnavailable(
                f"{exc}: the connector last reported {last or 'nothing'}, so the timeout this "
                "case configures never applied"
            ) from None

    async def _make_status(self, rig: Any, connector_id: int, status: str) -> None:
        """Ask the rig for the physical thing that puts this connector in this state.

        A connector reaches a state because something happened to it, so a case that waits
        for one is asking the rig for that thing. Where the action API has no way to cause
        it, the case is told at once: waiting out its budget would report a case that could
        not be asked as one that misbehaved.
        """
        if status == "Preparing":
            await rig.plug_in(1, connector_id)
            return
        if status == "SuspendedEV":
            await rig.suspend_charging(1, connector_id)
            return
        raise ActionUnavailable(
            f"a connector reporting {status} is not something this run's action API can cause: "
            "it can plug a cable in, pull it out and pause the charge, and nothing else puts a "
            "connector in that state"
        )

    async def begin_session(
        self, connector_id: int = 1, meter_start: int = 0, id_tag: str | None = None
    ) -> dict[str, Any]:
        """A session starts the way a real one does: a cable, then a tag."""
        await self.plug_in(connector_id)
        seen = len(self.sent("StartTransaction"))
        answer = await self.present_token(id_tag or self.cfg.id_tag, connector_id)
        if answer.get("already"):
            # A session was already running on this connector: the case gets that transaction
            # rather than an empty answer, because there is one and a case that reads its id
            # is reading the right one.
            for transaction in self.transactions.values():
                if int(transaction.connector_id) == int(connector_id):
                    return {"transactionId": transaction.transaction_id, "payload": {}}
            return {}
        if answer.get("done") is False:
            # The station did not start a session: a tag it refused, or one that does not
            # belong at this connector. A case that checks no transaction started reads an
            # empty answer, and waiting for a StartTransaction that is never coming turned
            # that case into a timeout instead of an answer.
            return {}
        payload = await self._wait_for(
            "StartTransaction",
            lambda call: int(call.get("connectorId") or 0) == int(connector_id),
            what=f"a transaction on connector {connector_id}",
            since=seen,
        )
        # The answer names the transaction, and that is what a case stops it with.
        transaction_id = None
        for transaction in self.transactions.values():
            if transaction.connector_id == int(connector_id):
                transaction_id = transaction.transaction_id
        return {"transactionId": transaction_id, "payload": payload}

    async def stop_transaction(
        self,
        transaction_id: int,
        meter_stop: int = 1000,
        id_tag: str | None = None,
        reason: str = "Local",
    ) -> dict[str, Any]:
        """A session stops the way a real one does: the cable comes out.

        The reference station takes the transaction id; the connector is whichever one the
        frames say is running it, so a case written against the reference station reads the
        same here.
        """
        transaction = self.transactions.get(int(transaction_id))
        connector_id = transaction.connector_id if transaction is not None else 1
        seen = len(self.sent("StopTransaction"))
        await self.plug_out(connector_id)
        if not await self.station_online():
            # A station that has lost the link holds what it has to say until it is back:
            # waiting here would wait for a message the station is right not to send yet.
            return {"queued": True, "transactionId": transaction_id}
        return await self._wait_for(
            "StopTransaction",
            lambda call: int(call.get("transactionId") or 0) == int(transaction_id),
            what=f"transaction {transaction_id} to stop",
            since=seen,
        )

    # The names a case reads on the reference station as plain state stay plain state here:
    # `configuration` and `certificates` are dicts and lists on the reference station, so a
    # method with those names would be silently wrong - a case that assigns into one would
    # fail with a TypeError from the driver instead of being told it cannot be asked. They
    # are read through read_configuration() and read_certificates(), and the bare names fall
    # through to StationInternal like every other internal.

    # ------------------------------------------------------------ missing
    def __getattr__(self, name: str) -> Any:
        raise StationInternal(
            f"{name!r} is part of the reference station's own state, which a station that "
            "dials in does not expose: this case cannot check what it is named for here"
        )
