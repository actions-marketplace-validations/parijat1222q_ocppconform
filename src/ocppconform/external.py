"""Driving a real charge point that dials in to the mock CSMS.

In external mode the charge point under test is somebody else's: it connects to
the mock CSMS over a real socket.  The suite cannot press its buttons, so the
driver only does what a CSMS can do - send messages - and the cases that need a
physical action (plugging a cable, presenting a card) are skipped instead of
faked.
"""

from __future__ import annotations

import asyncio

from . import rpc
from .cp import ChargePointConfig
from .csms import MockCSMS
from .device_model import DeviceModel
from .trace import FrameRecord


class ActionUnavailable(RuntimeError):
    """A case asked for something only a physical charge point can do."""


class ExternalChargePoint:
    """CSMS-side driver for a charge point that is already connected."""

    def __init__(self, config: ChargePointConfig, csms: MockCSMS) -> None:
        self.cfg = config
        self.csms = csms
        self.registration_status: str | None = None
        self.errors: list[str] = []
        self.external = True
        #: The station's device model is not visible from a CSMS, so the cases read the one
        #: the configuration declares. Anything the configuration does not say is the
        #: default the suite documents, not a guess about this station.
        self.device_model = DeviceModel(
            config.connectors,
            config.variables,
            network_slots=config.network_profile_slots,
            connector_types=config.connector_types,
        )

    # ------------------------------------------------------------- lifecycle
    async def connect(self, url: str | None = None) -> None:
        return None

    async def close(self) -> None:
        return None

    def connection_calls(self, action: str | None = None) -> list[FrameRecord]:
        """Every request the station sent on this connection, including before the case.

        The per-case trace window starts when the case does, and a station that dialled in
        sent its boot, its connector status and its startup events before that. The session
        keeps the calls it answered, which is the record a case against a real station needs.
        """
        session = self.csms.session
        calls = list(getattr(session, "calls", []) or [])
        frames: list[FrameRecord] = []
        for position, call in enumerate(calls):
            if action and call.action != action:
                continue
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
        return frames

    # ------------------------------------------------------------------- boot
    async def boot(self, reason: str = "PowerUp") -> dict:
        session = self.csms.session
        if session is None:
            raise ActionUnavailable("no charge point connected")
        queue = session.peer.queue_for("BootNotification")
        floor = len(self.csms.trace.frames)
        call = self._boot_already_seen(floor)
        if call is not None:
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
            try:
                if refused:
                    raise asyncio.TimeoutError
                call = await asyncio.wait_for(queue.get(), 10.0)
            except asyncio.TimeoutError:
                # A station that is already registered may answer TriggerMessage with
                # Rejected, which the specification allows: there is nothing for it to boot
                # again for. The boot it sent when it dialled in is the one this connection
                # has, so that is the boot the case can assert on.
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

    async def connectors_operative(self) -> None:
        """Put the connectors back to Operative between cases, the way a lab would.

        A case that ends with a connector Unavailable leaves the station that way, and the
        next case's boot then reports Unavailable for a connector it expects Available.
        Best effort: a station that refuses ChangeAvailability is left as it is, and the
        case that depends on it says so.
        """
        for evse_id in range(1, max(1, self.cfg.connectors) + 1):
            try:
                await self.csms.call(
                    "ChangeAvailability",
                    {"operationalStatus": "Operative", "evse": {"id": evse_id}},
                    timeout=3,
                )
            except Exception:
                continue

    # --------------------------------------------------------- CSMS-driven bits
    async def heartbeat(self) -> dict:
        return await self.csms.call("TriggerMessage", {"requestedMessage": "Heartbeat"}, timeout=5)

    async def status_notification(self, evse_id: int, connector_id: int, status: str) -> dict:
        return await self.csms.call(
            "TriggerMessage",
            {"requestedMessage": "StatusNotification", "evse": {"id": evse_id, "connectorId": connector_id}},
            timeout=5,
        )

    # ------------------------------------------------- physical actions: no
    @property
    def ev(self):
        raise ActionUnavailable(
            "the case needs the station's EV state (cable, state of charge, charging), "
            "which a CSMS cannot see and cannot drive"
        )

    async def enter_parking_bay(self, evse_id: int = 1) -> None:
        raise ActionUnavailable("driving into a parking bay is a physical action")

    async def leave_parking_bay(self, evse_id: int = 1) -> None:
        raise ActionUnavailable("driving out of a parking bay is a physical action")

    async def plug_in(self) -> None:
        raise ActionUnavailable("plugging a cable into the charge point is a physical action")

    async def plug_out(self) -> None:
        raise ActionUnavailable("removing a cable from the charge point is a physical action")

    async def present_token(self, token: str) -> str | None:
        raise ActionUnavailable("presenting an idToken at the charge point is a physical action")

    async def stop_local(self, token: str | None = None) -> None:
        raise ActionUnavailable("stopping at the charge point is a physical action")
