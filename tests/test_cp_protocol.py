"""The reference station dials with the subprotocol its protocol needs.

The 2.1 CSMS advertises only ``ocpp2.1``, and ``ws.accept`` refuses a client that offers
nothing the server speaks - a 400 at the handshake, which is the correct answer to a
mismatch and should stay one. The ``cp`` subcommand dialled with ``ocpp2.0.1`` whatever the
CSMS was, so the external recipe in the README worked against a 2.0.1 CSMS and failed with
that 400 against a 2.1 one. ``cp --protocol 2.1`` is the flag that was missing; the refusal
is what these tests keep honest.
"""

from __future__ import annotations

import asyncio
import unittest

from ocppconform import ws
from ocppconform.cli import build_parser
from ocppconform.cp import ChargePointConfig, ReferenceChargePoint
from ocppconform.cp21 import SUBPROTOCOL21, ChargePoint21Config, ReferenceChargePoint21
from ocppconform.csms21 import MockCSMS21


def _dial(csms, station) -> tuple[str, str]:
    """Connect the station to the CSMS and say what happened, in the station's own words."""

    async def run() -> tuple[str, str]:
        await csms.start()
        try:
            try:
                await station.connect(f"{csms.url}/{station.cfg.identity}")
            except ws.HandshakeError as exc:
                return "refused", str(exc.status)
            session = csms.session
            return "connected", (session.subprotocol if session else "")
        finally:
            await station.close()
            await csms.stop()

    return asyncio.run(run())


class CpProtocolTest(unittest.TestCase):
    def test_a_2_1_station_connects_to_a_2_1_csms(self) -> None:
        outcome, detail = _dial(MockCSMS21(), ReferenceChargePoint21(ChargePoint21Config(identity="CP001")))
        self.assertEqual("connected", outcome, detail)
        self.assertEqual(SUBPROTOCOL21, detail)

    def test_a_2_0_1_station_is_still_refused_by_a_2_1_csms(self) -> None:
        """The refusal is correct behaviour: a station must not be accepted for a protocol it
        does not speak, and a test that made the CSMS lenient would hide a real mismatch."""
        outcome, detail = _dial(MockCSMS21(), ReferenceChargePoint(ChargePointConfig(identity="CP001")))
        self.assertEqual("refused", outcome, detail)
        self.assertEqual("400", detail)

    def test_the_cp_command_takes_the_protocol_and_defaults_to_2_0_1(self) -> None:
        parser = build_parser()
        default = parser.parse_args(["cp", "--url", "ws://127.0.0.1:9000/CP001"])
        self.assertEqual("2.0.1", default.protocol)
        chosen = parser.parse_args(["cp", "--url", "ws://127.0.0.1:9000/CP001", "--protocol", "2.1"])
        self.assertEqual("2.1", chosen.protocol)


if __name__ == "__main__":
    unittest.main()
