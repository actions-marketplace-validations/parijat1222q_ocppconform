"""The action API, tested against the suite's own reference station as the rig."""

from __future__ import annotations

import asyncio
import threading
import unittest

from ocppconform import actions
from ocppconform.cp import ChargePointConfig, ReferenceChargePoint


class ActionApiTest(unittest.TestCase):
    def setUp(self):
        # The rig hands each call to the station's own loop, so the loop runs for the test.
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

    def test_the_rig_answers_state_and_drives_the_station(self):
        asyncio.run(self._test_the_rig_answers_state_and_drives_the_station())

    async def _test_the_rig_answers_state_and_drives_the_station(self):
        station = ReferenceChargePoint(ChargePointConfig())
        client = self.rig(station)
        state = await client.state()
        self.assertEqual(
            state["connectors"],
            [{"evse_id": 1, "connector_id": 1}, {"evse_id": 1, "connector_id": 2}],
        )
        await client.enter_parking_bay(1)
        await client.plug_in(1, 1)
        self.assertTrue(station.evs[(1, 1)].parked)
        self.assertTrue(station.evs[(1, 1)].connected)
        await client.plug_out(1, 1)
        self.assertFalse(station.evs[(1, 1)].connected)
        await client.leave_parking_bay(1)
        self.assertFalse(station.evs[(1, 1)].parked)

    def test_a_rig_that_cannot_do_an_action_says_so(self):
        asyncio.run(self._test_a_rig_that_cannot_do_an_action_says_so())

    async def _test_a_rig_that_cannot_do_an_action_says_so(self):
        class Limited:
            cfg = ChargePointConfig()

            async def plug_in(self, *_args):
                raise NotImplementedError("this rig has no cable to plug")

        client = self.rig(Limited())
        with self.assertRaises(actions.ActionNotSupported):
            await client.plug_in(1, 1)

    def test_an_unreachable_rig_is_reported_as_a_failure_not_a_skip(self):
        asyncio.run(self._test_an_unreachable_rig_is_reported_as_a_failure_not_a_skip())

    async def _test_an_unreachable_rig_is_reported_as_a_failure_not_a_skip(self):
        client = actions.ActionClient("http://127.0.0.1:9", timeout=1.0)
        with self.assertRaises(actions.ActionFailed):
            await client.cold_boot()


if __name__ == "__main__":
    unittest.main()


class ARigThatCannotDoOneAction(unittest.TestCase):
    """A rig that answers 501 for an action makes the case skip, not error.

    ACTION-API.md promises this: a rig that cannot do an action at all says so, and the
    case skips with that reason. Reporting it as an error would blame the station for
    what the rig cannot do. The EVerest bridge is exactly this rig: it has no parking
    bay, and a run against it reported 12 parking-bay cases as errors before this.
    """

    def test_the_case_skips_with_the_rigs_reason(self):
        from ocppconform import runner
        from ocppconform.case import Case

        async def needs_a_bay(ctx):
            raise actions.ActionNotSupported("this stack has no parking bay to drive into")

        case = Case(
            id="TC_X_01_CS",
            title="a case that needs a parking bay",
            part6="test",
            purpose="test",
            run=needs_a_bay,
        )
        result = asyncio.run(runner.SuiteRunner().run_case(case))
        self.assertEqual(result.status, "skip")
        self.assertIn("no parking bay", result.error or "")
