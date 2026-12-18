#!/usr/bin/env python3
"""A worked action API for an EVerest stack: the reference a vendor's rig is written against.

Run it beside a station built from everest-core's SIL demo (two EVSEs, one connector
each, OCPP 2.0.1, security profile 1), then point a run at it:

    python3 examples/everest_rig.py &
    ocppconform run --external ws://0.0.0.0:9000/CP001 --wait 240 --actions http://127.0.0.1:9100

It talks to the broker on 127.0.0.1:1883 and needs nothing beyond the standard library.
It is not part of the suite: it is one stack's rig, published so the semantics in
docs/ACTION-API.md have a working example rather than only a table.

An action API for an EVerest charge-point stack, driven over its own MQTT topics.

The suite's action API (docs/ACTION-API.md in ocppconform) asks a rig to do the
things a CSMS cannot: plug a cable, present a card, stop the energy transfer, power
cycle the unit. EVerest exposes the same actions over MQTT, so this is the bridge
between the two: HTTP in, MQTT out, plus a process kill for the cold boot.

What EVerest can do here, and how:
  plug in / out     EvManager's car simulator, everest_external/nodered/<n>/carsim/cmd/
                    execute_charging_session with a simulator script
  suspend / resume  the same, with the car simulator's pause and draw_power_regulated
  idToken           DummyTokenProviderManual, everest_api/dummy_token_provider/cmd/provide
  cold boot         kill the manager process; the supervisor brings the stack back
  parking bay       nothing in this stack models a car driving into a bay: 501, so the
                    suite skips those cases with a reason instead of passing them
"""

from __future__ import annotations

import json
import os
import re
import signal
import struct
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BROKER_HOST = os.environ.get("EVEREST_MQTT_HOST", "127.0.0.1")
BROKER_PORT = int(os.environ.get("EVEREST_MQTT_PORT", "1883"))
CONNECTORS = json.loads(os.environ.get("EVEREST_CONNECTORS", '[{"evse_id": 1, "connector_id": 1}, {"evse_id": 2, "connector_id": 1}]'))
IDENTITY = os.environ.get("EVEREST_IDENTITY", "CP001")
PORT = int(os.environ.get("RIG_PORT", "9100"))

#: The session a plug-in starts: the car waits for the connector to offer power and
#: then draws 16 A, the same script the demo config uses.
PLUG_IN_SCRIPT = "iec_wait_pwr_ready;sleep 3600"
DRAW_SCRIPT = "draw_power_regulated 16,3;sleep 3600"


# --------------------------------------------------------------------------- MQTT
class Mqtt:
    """Just enough MQTT 3.1.1 to publish: CONNECT, then one PUBLISH per message.

    A whole MQTT library would be more code than the four packets this needs, and the
    bridge talks to a broker on loopback with no auth (the demo's mosquitto config).
    """

    def __init__(self, host: str, port: int, client_id: str) -> None:
        self.sock = None
        self.host = host
        self.port = port
        self.client_id = client_id
        self.lock = threading.Lock()
        self.packet_id = 0
        self.connect()

    def connect(self) -> None:
        import socket

        sock = socket.create_connection((self.host, self.port), timeout=5)
        payload = b"\x00\x04MQTT\x04\x02\x00\x3c" + struct.pack("!H", len(self.client_id)) + self.client_id.encode()
        sock.sendall(b"\x10" + _remaining(len(payload)) + payload)
        sock.settimeout(5)
        reply = sock.recv(4)
        if len(reply) < 4 or reply[0] != 0x20 or reply[3] != 0x00:
            raise RuntimeError(f"the broker at {self.host}:{self.port} refused the connection: {reply!r}")
        self.sock = sock

    def publish(self, topic: str, message: str) -> None:
        data = message.encode()
        body = struct.pack("!H", len(topic)) + topic.encode() + data
        packet = b"\x30" + _remaining(len(body)) + body
        with self.lock:
            try:
                self.sock.sendall(packet)
            except OSError:
                # The broker dropped an idle connection; one reconnect is enough.
                self.connect()
                self.sock.sendall(packet)


def _remaining(length: int) -> bytes:
    out = bytearray()
    while True:
        byte = length % 128
        length //= 128
        if length:
            byte |= 0x80
        out.append(byte)
        if not length:
            return bytes(out)


# --------------------------------------------------------------------------- rig
class Rig:
    def __init__(self) -> None:
        self.mqtt = Mqtt(BROKER_HOST, BROKER_PORT, f"ocppconform-rig-{os.getpid()}")
        self.plugged: dict[int, bool] = {}

    # ---- actions
    def carsim(self, connector_id: int, command: str, topic: str = "execute_charging_session") -> None:
        self.mqtt.publish(
            f"everest_external/nodered/{connector_id}/carsim/cmd/{topic}",
            command,
        )

    def plug_in(self, evse_id: int, connector_id: int) -> dict:
        # The car simulator runs one session at a time and refuses a second, so a
        # plug-in first ends whatever session is still running. That is also what a
        # person does: the previous car leaves before the next one arrives.
        self.carsim(connector_id, "unplug", topic="modify_charging_session")
        # Ending a session takes a few seconds in this stack (the module logs
        # "Finished simulation" when it is done), and a start before that is refused.
        time.sleep(float(os.environ.get("RIG_PLUG_SETTLE_S", "5")))
        self.carsim(connector_id, PLUG_IN_SCRIPT)
        self.plugged[connector_id] = True
        return {"connector": {"evse_id": evse_id, "connector_id": connector_id}, "state": "plugged-in"}

    def plug_out(self, evse_id: int, connector_id: int) -> dict:
        self.carsim(connector_id, "unplug", topic="modify_charging_session")
        self.plugged[connector_id] = False
        return {"connector": {"evse_id": evse_id, "connector_id": connector_id}, "state": "unplugged"}

    def suspend(self, evse_id: int, connector_id: int) -> dict:
        self.carsim(connector_id, "pause", topic="modify_charging_session")
        return {"connector": {"evse_id": evse_id, "connector_id": connector_id}, "state": "suspended"}

    def resume(self, evse_id: int, connector_id: int) -> dict:
        self.carsim(connector_id, DRAW_SCRIPT, topic="modify_charging_session")
        return {"connector": {"evse_id": evse_id, "connector_id": connector_id}, "state": "charging"}

    def token(self, value: str) -> dict:
        # The token type the demo's reader would present. The station decides; this
        # bridge cannot read that decision back, so it reports no status rather than
        # inventing one.
        self.mqtt.publish(
            "everest_api/dummy_token_provider/cmd/provide",
            json.dumps(
                {
                    "id_token": {"value": value, "type": "ISO14443"},
                    "authorization_type": "Direct",
                    # Name the connectors: the auth module routes a provided token to the
                    # connectors it is given, and a token with none can be dropped before it
                    # ever reaches the station's OCPP layer.
                    "connectors": [1, 2],
                }
            ),
        )
        return {"token": value, "presented": True}

    def cold_boot(self) -> dict:
        """Power cycle the unit: the manager exits and the supervisor starts it again."""
        killed = []
        for pid in _manager_pids():
            try:
                os.kill(pid, signal.SIGTERM)
                killed.append(pid)
            except OSError:
                pass
        if not killed:
            raise RuntimeError("no manager process to power cycle; is the station running under the supervisor?")
        time.sleep(1.0)
        return {"killed": killed, "restarted": True}


def _manager_pids() -> list[int]:
    out = subprocess.run(["pgrep", "-f", "dist/bin/manager"], capture_output=True, text=True)
    return [int(line) for line in out.stdout.split() if line.strip().isdigit()]


RIG = None


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # keep the run's output clean
        sys.stderr.write("rig: " + (fmt % args) + "\n")

    def _reply(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        if self.path.rstrip("/") == "/state":
            self._reply(200, {"connectors": CONNECTORS, "identity": IDENTITY})
        else:
            self._reply(404, {"error": f"no such path {self.path}"})

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            body = {}
        path = self.path.rstrip("/")
        try:
            connector = re.fullmatch(r"/connectors/(\d+)/(\d+)/(plug-in|plug-out|suspend|resume)", path)
            bay = re.fullmatch(r"/parking-bay/(\d+)/(enter|leave)", path)
            if path == "/cold-boot":
                self._reply(200, RIG.cold_boot())
            elif connector:
                evse_id, connector_id, action = int(connector.group(1)), int(connector.group(2)), connector.group(3)
                handler = {
                    "plug-in": RIG.plug_in,
                    "plug-out": RIG.plug_out,
                    "suspend": RIG.suspend,
                    "resume": RIG.resume,
                }[action]
                self._reply(200, handler(evse_id, connector_id))
            elif path == "/tokens":
                token = (body or {}).get("token")
                if not token:
                    self._reply(400, {"error": "a token is required"})
                else:
                    self._reply(200, RIG.token(token))
            elif bay:
                self._reply(501, {"error": "this stack has no parking bay to drive into"})
            else:
                self._reply(404, {"error": f"no such path {self.path}"})
        except Exception as exc:  # noqa: BLE001 - the rig answers, it does not crash
            self._reply(500, {"error": f"{type(exc).__name__}: {exc}"})


def main() -> int:
    global RIG
    RIG = Rig()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"everest rig on http://127.0.0.1:{PORT} for {IDENTITY}, connectors {CONNECTORS}", flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
