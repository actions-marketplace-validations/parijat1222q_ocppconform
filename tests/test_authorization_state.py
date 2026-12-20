"""Whether the connector is authorised: asked of the station, and counted when it cannot be.

The reusable state EnergyTransferStarted decides whether to present a token by asking whether
the connector already holds an authorization. That question used to be answered from
``auth_status``, the last AuthorizeRequest the whole connection carried, so every case after the
first one that authorised anybody skipped the presentation and started on the previous case's
authorization. In external mode nobody noticed, because the station kept that authorization; the
connector reset clearing it is what turned TC_F_09_CS from a latent false pass into a failure.

These tests pin the three answers the state now takes: the station's own state through the rig,
the suite's own station's state directly, and - only when the rig will not report it - the old
connection-wide reading, counted and named so a rig without the field cannot look like one with
it.
"""

from __future__ import annotations

import asyncio
import threading
import types
import unittest
from unittest import mock

from ocppconform import actions
from ocppconform.cases import _common as common
from ocppconform.cp import ChargePointConfig, ReferenceChargePoint, Transaction
from ocppconform.external import ActionUnavailable, ExternalChargePoint


class RigReportsTheAuthorizationTest(unittest.TestCase):
    def setUp(self):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(timeout=5)
        self.loop.close()

    def rig(self, station):
        server = actions.ActionServer(station, self.loop)
        server.start()
        self.addCleanup(server.stop)
        return actions.ActionClient(server.url)

    def test_the_rig_reports_what_each_connector_holds(self):
        station = ReferenceChargePoint(ChargePointConfig())
        station.auth_state[(1, 1)] = ("Accepted", "PARI-1")
        client = self.rig(station)
        state = asyncio.run(client.state())
        self.assertEqual(
            state["authorizations"]["1/1"], {"status": "Accepted", "token": "PARI-1"}
        )
        # Only what the station holds: a connector with no authorization is not invented here.
        self.assertNotIn("1/2", state["authorizations"])

    def test_a_rig_that_does_not_report_it_says_so_by_leaving_it_out(self):
        class Quiet:
            cfg = ChargePointConfig()

            async def state(self):
                return {"connectors": [], "identity": "CP001"}

        station = _external_station(actions=Quiet())
        self.assertIsNone(asyncio.run(station.connector_authorization(1, 1)))

    def test_the_driver_reads_the_station_through_the_rig(self):
        held = ReferenceChargePoint(ChargePointConfig())
        held.auth_state[(1, 1)] = ("Accepted", "PARI-1")
        station = _external_station(actions=self.rig(held))
        self.assertEqual(
            asyncio.run(station.connector_authorization(1, 1)), ("Accepted", "PARI-1")
        )
        self.assertEqual(asyncio.run(station.connector_authorization(1, 2)), (None, None))


class TheReusableStateAsksTheStationTest(unittest.TestCase):
    def test_the_suites_own_station_answers_from_its_own_state(self):
        station = ReferenceChargePoint(ChargePointConfig())
        ctx = _context(station)
        self.assertFalse(asyncio.run(common.connector_authorized(ctx)))
        station.auth_state[(1, 1)] = ("Accepted", "PARI-1")
        self.assertTrue(asyncio.run(common.connector_authorized(ctx)))

    def test_a_rig_that_will_not_say_skips_the_case_and_says_why(self):
        station = _external_station(actions=_QuietRig())
        with mock.patch.object(type(station), "auth_status", property(lambda self: "Accepted")):
            ctx = _context(station)
            with self.assertRaises(ActionUnavailable) as caught:
                asyncio.run(common.connector_authorized(ctx))
        self.assertIn("does not report it", str(caught.exception))
        self.assertIn("authorizations", str(caught.exception))
        self.assertEqual(station.authorization_fallbacks, 1)
        self.assertTrue(
            any("skipped rather than deciding" in line for line in station.events),
            f"the skip was not named in the run: {station.events}",
        )

    def test_the_suites_own_station_answers_even_when_nothing_is_authorised(self):
        station = ReferenceChargePoint(ChargePointConfig())
        self.assertFalse(asyncio.run(common.connector_authorized(_context(station))))


class _QuietRig:
    """A rig that drives the station but does not report its authorization state."""

    async def state(self):
        return {"connectors": [{"evse_id": 1, "connector_id": 1}], "identity": "CP001"}


def _external_station(*, actions):
    station = ExternalChargePoint(
        ChargePointConfig(),
        csms=types.SimpleNamespace(trace=types.SimpleNamespace(frames=[])),
    )
    station.actions = actions
    station.connection_calls = lambda action: []
    return station


def _context(station):
    return types.SimpleNamespace(cp=station, cp_calls=lambda action: [], csms=None)


if __name__ == "__main__":
    unittest.main()
