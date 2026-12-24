"""The action API: how a case asks for something only hands can do.

A CSMS can send messages and read the answers. It cannot plug a cable, present a card,
move an EV into a bay, or power cycle the unit, so a case that needs one of those is
skipped against a station that is somebody else's. The OCA's own test procedure solves
this the same way for a Charging Station software stack as the device under test: the
vendor implements a small API the lab drives to perform those actions (§6.1.3 of the
2.0.1 Test Procedure v3.2.1). That document's wire format is not public, so this is an
equivalent of its *semantics*, not a copy of its format:

    GET  /state                          what the rig knows: connectors, EV, bay
    POST /cold-boot                      power cycle the unit
    POST /connectors/{evse}/{connector}/plug-in
    POST /connectors/{evse}/{connector}/plug-out
    POST /tokens                         present an idToken: {"token": "..."}
    POST /connectors/{evse}/{connector}/suspend
    POST /connectors/{evse}/{connector}/resume
    POST /parking-bay/{evse}/enter
    POST /parking-bay/{evse}/leave

Every action answers 200 with a JSON body (``{"done": true, ...}``) when it happened, and
4xx with ``{"error": "..."}`` when it did not. A rig that cannot do one action answers
501 for it and the case skips with that reason, which is the same contract the suite
already keeps for a station it cannot drive.
"""

from __future__ import annotations

import asyncio
import json
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


class ActionFailed(RuntimeError):
    """The rig refused an action, or could not do it."""


class ActionNotSupported(ActionFailed):
    """The rig says it cannot do this action at all; the case skips with the reason."""


@dataclass
class ActionClient:
    """Calls the rig's action API."""

    base_url: str
    timeout: float = 10.0

    async def _call(self, method: str, path: str, payload: dict | None = None) -> dict:
        """Call the rig without blocking the loop.

        The HTTP client underneath is urllib, which blocks. Run in the loop's own thread it
        holds the loop for the length of the request, and a per-case budget cannot fire
        while it does: asyncio can only cancel at an await point. Off the loop, a case
        waiting on a rig that never answers is cut by its own budget.
        """
        return await asyncio.to_thread(self._call_blocking, method, path, payload)

    def _call_blocking(self, method: str, path: str, payload: dict | None = None) -> dict:
        url = self.base_url.rstrip("/") + path
        data = json.dumps(payload).encode() if payload is not None else None
        request = urllib.request.Request(url, data=data, method=method)
        if data is not None:
            request.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = response.read().decode() or "{}"
                return json.loads(body)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")
            try:
                message = json.loads(detail).get("error", detail)
            except ValueError:
                message = detail
            if exc.code == 501:
                raise ActionNotSupported(message or f"{path} is not supported by the rig") from None
            raise ActionFailed(message or f"{path} failed with {exc.code}") from None
        except urllib.error.URLError as exc:
            raise ActionFailed(f"the action API at {self.base_url} is unreachable: {exc.reason}") from None

    # ------------------------------------------------------------- actions
    async def state(self) -> dict:
        return await self._call("GET", "/state")

    async def events(self) -> list[str]:
        """The station's own event log, as the rig can report it."""
        answer = await self._call("GET", "/events")
        return list((answer or {}).get("events") or [])

    async def cold_boot(self) -> dict:
        return await self._call("POST", "/cold-boot")

    async def plug_in(self, evse_id: int, connector_id: int) -> dict:
        return await self._call("POST", f"/connectors/{evse_id}/{connector_id}/plug-in")

    async def plug_out(self, evse_id: int, connector_id: int) -> dict:
        return await self._call("POST", f"/connectors/{evse_id}/{connector_id}/plug-out")

    async def unplug(self, evse_id: int, connector_id: int) -> dict:
        return await self._call("POST", f"/connectors/{evse_id}/{connector_id}/unplug")

    async def disconnect(self) -> dict:
        return await self._call("POST", "/disconnect")

    async def stuck_lock(self, connector_ids: list[int]) -> dict:
        """Set which connector locks cannot be released; an empty list clears them."""
        return await self._call("POST", "/stuck-lock", {"connectorIds": list(connector_ids)})

    async def local_generation(self, limit: float) -> dict:
        return await self._call("POST", "/local-generation", {"limit": limit})

    async def external_constraint(self, limit: float) -> dict:
        return await self._call("POST", "/external-constraint", {"limit": limit})

    async def present_token(self, token: str, connector_id: int = 1) -> dict:
        # Which connector the tag was presented at matters: a tag at a connector with a cable
        # in starts that connector's session, and a station with two of them cannot guess.
        return await self._call("POST", "/tokens", {"token": token, "connectorId": int(connector_id)})

    async def reset_connector(self, evse_id: int, connector_id: int) -> dict:
        return await self._call("POST", f"/connectors/{evse_id}/{connector_id}/reset")

    async def start_energy_transfer(self, evse_id: int, connector_id: int) -> dict:
        return await self._call("POST", f"/connectors/{evse_id}/{connector_id}/start-energy-transfer")

    async def suspend_charging(self, evse_id: int, connector_id: int) -> dict:
        return await self._call("POST", f"/connectors/{evse_id}/{connector_id}/suspend")

    async def resume_charging(self, evse_id: int, connector_id: int) -> dict:
        return await self._call("POST", f"/connectors/{evse_id}/{connector_id}/resume")

    async def enter_parking_bay(self, evse_id: int) -> dict:
        return await self._call("POST", f"/parking-bay/{evse_id}/enter")

    async def leave_parking_bay(self, evse_id: int) -> dict:
        return await self._call("POST", f"/parking-bay/{evse_id}/leave")


class _Handler(BaseHTTPRequestHandler):
    """The reference rig: turns an HTTP call into a method on the station it wraps."""

    station = None  # set by ActionServer
    loop = None

    def log_message(self, fmt, *args):  # keep the suite's output clean
        return

    def _reply(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _run(self, coro_factory) -> None:
        loop = type(self).loop
        try:
            future = asyncio.run_coroutine_threadsafe(coro_factory(), loop)
            result = future.result(timeout=30)
            # A station method that answers with a bare string is reporting the decision it
            # made - present_token returns the status that settled the token - so the rig
            # names it instead of dropping it. A case that reads a local refusal, which is one
            # the CSMS never sees because no AuthorizeRequest was sent, has nothing else to go
            # on.
            if isinstance(result, str):
                result = {"status": result}
            self._reply(200, {"done": True, **(result if isinstance(result, dict) else {})})
        except NotImplementedError as exc:
            self._reply(501, {"error": str(exc) or "this rig cannot do that action"})
        except Exception as exc:  # noqa: BLE001 - the rig reports what went wrong
            self._reply(400, {"error": str(exc)})

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        return json.loads(self.rfile.read(length).decode() or "{}")

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler's name
        if self.path == "/events":
            # What the station itself recorded, for the checks that read the station's own
            # account of what it did. A CSMS cannot see those events, so a run against a real
            # station has to ask the rig for them.
            station = type(self).station
            self._reply(200, {"events": list(getattr(station, "events", []))})
            return
        if self.path == "/state":
            station = type(self).station
            self._reply(
                200,
                {
                    "connectors": [
                        {"evse_id": evse, "connector_id": connector}
                        for evse, connector in getattr(station.cfg, "connectors", ())
                    ],
                    "identity": getattr(station.cfg, "identity", ""),
                    # What each connector is authorised for right now. No OCPP message reports
                    # it and a CSMS cannot see it, so the rig is the only side that can answer:
                    # a case that needs the station authorised has to know whether it is. A rig
                    # that does not report this leaves the key out, and the case layer says so
                    # in the run rather than answering from the connection's last
                    # AuthorizeRequest, which belongs to whoever presented a token last.
                    "authorizations": {
                        f"{evse}/{connector}": {"status": status, "token": token}
                        for (evse, connector), (status, token) in (
                            getattr(station, "auth_state", None) or {}
                        ).items()
                    },
                },
            )
        else:
            self._reply(404, {"error": f"no action at {self.path}"})

    def do_POST(self) -> None:  # noqa: N802
        parts = [part for part in self.path.split("/") if part]
        station = type(self).station
        if parts == ["cold-boot"]:
            async def cold_boot():
                # A power cycle for the reference station: drop the socket, dial again and
                # boot. A rig does whatever its hardware needs and answers the same way.
                await station.close()
                await station.connect()
                return await station.boot("PowerUp")

            self._run(cold_boot)
            return
        if len(parts) == 4 and parts[0] == "connectors" and parts[3] == "reset":
            evse_id, connector_id = int(parts[1]), int(parts[2])
            self._run(lambda: station.reset_connector(evse_id, connector_id))
            return
        if parts == ["tokens"]:
            token = str(self._body().get("token") or "")
            if not token:
                self._reply(400, {"error": "a token is required"})
                return
            self._run(lambda: station.present_token(token))
            return
        if len(parts) == 4 and parts[0] == "connectors":
            evse_id, connector_id, action = int(parts[1]), int(parts[2]), parts[3]
            if action == "plug-in":
                self._run(lambda: station.plug_in(evse_id, connector_id))
                return
            if action == "plug-out":
                self._run(lambda: station.unplug(evse_id, connector_id))
                return
            if action == "start-energy-transfer":
                self._run(lambda: station.start_energy_transfer(evse_id, connector_id))
                return
            if action == "unplug":
                self._run(lambda: station.unplug(evse_id, connector_id))
                return
            if action == "suspend":
                # The EV stops taking energy, so the state is SuspendedEV: Part 2 defines
                # SuspendedEV as "the EVSE is offering energy but the EV is not taking any" and
                # SuspendedEVSE as "the EVSE is not offering energy". Suspending the EVSE here
                # made every case that asks for the EV side report the other actor's state.
                self._run(lambda: station.suspend_ev(evse_id, connector_id))
                return
            if action == "resume":
                self._run(lambda: station.resume_evse(evse_id, connector_id))
                return
        if parts == ["disconnect"]:
            self._run(lambda: station.disconnect())
            return
        if parts == ["local-generation"]:
            limit = self._body().get("limit")
            if limit is None:
                self._reply(400, {"error": "a limit in watts is required"})
                return
            self._run(lambda: station.apply_local_generation(float(limit)))
            return
        if parts == ["external-constraint"]:
            limit = self._body().get("limit")
            if limit is None:
                self._reply(400, {"error": "a limit in watts is required"})
                return
            self._run(lambda: station.generate_external_constraint(float(limit)))
            return
        if len(parts) == 3 and parts[0] == "parking-bay":
            evse_id, action = int(parts[1]), parts[2]
            if action == "enter":
                self._run(lambda: station.enter_parking_bay(evse_id))
                return
            if action == "leave":
                self._run(lambda: station.leave_parking_bay(evse_id))
                return
        self._reply(404, {"error": f"no action at {self.path}"})


class ActionServer:
    """A rig for the suite's own reference station, and the worked example for a real one.

    It runs in a thread and hands each call to the station's event loop, so the actions
    happen on the same loop that owns the WebSocket. A vendor's rig replaces this class
    with whatever drives their hardware; the contract it has to answer is in the module
    docstring.
    """

    def __init__(self, station, loop, host: str = "127.0.0.1", port: int = 0) -> None:
        handler = type("BoundHandler", (_Handler,), {"station": station, "loop": loop})
        self.server = ThreadingHTTPServer((host, port), handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        host, port = self.server.server_address[:2]
        return f"http://{host}:{port}"

    def __enter__(self) -> "ActionServer":
        self.thread.start()
        return self

    def __exit__(self, *exc_info) -> None:
        self.server.shutdown()
        self.server.server_close()

    def start(self) -> "ActionServer":
        self.thread.start()
        return self

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()
