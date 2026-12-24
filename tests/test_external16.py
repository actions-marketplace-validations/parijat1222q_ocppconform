"""The 1.6 external driver, against a station that really dials in.

The station here is the suite's reference station, but the driver does not know that: it
only has a CSMS with a live socket and, in these tests, no rig. That is enough to pin the
two things that matter most about external mode - what the driver reads from the frames it
saw, and what it refuses to pretend it can do.
"""

from __future__ import annotations

import unittest

import asyncio

from ocppconform.cp16 import ChargePoint16Config, ReferenceChargePoint16
from ocppconform.csms16 import Csms16Config, MockCSMS16
from ocppconform.external import ActionUnavailable, StationInternal
from ocppconform.external16 import ExternalChargePoint16
from ocppconform.runner16 import run_external16


class External16DriverTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.csms = MockCSMS16(Csms16Config())
        await self.csms.start()
        self.station = ReferenceChargePoint16(ChargePoint16Config())
        await self.station.connect(self.csms.url)
        self.driver = ExternalChargePoint16(ChargePoint16Config(), self.csms)

    async def asyncTearDown(self) -> None:
        await self.station.close()
        await self.csms.stop()

    async def test_a_case_waits_for_the_boot_the_station_sent(self) -> None:
        self.assertIsNone(self.driver.connect_error)
        self.assertIsInstance(self.driver, ExternalChargePoint16)
        self.driver.boot  # the attribute exists, so a case can await it
        # The station boots on its own; the driver reports what arrived.
        boot = await self.station.boot()
        self.assertEqual(boot.get("status"), "Accepted")
        self.assertEqual(len(self.driver.sent("BootNotification")), 1)

    async def test_transactions_and_connector_status_are_read_from_the_frames(self) -> None:
        await self.station.boot()
        await self.station.plug_in(connector_id=1)
        started = await self.station.begin_session(connector_id=1, meter_start=0)
        self.assertIn(int(started.get("transactionId") or 0), self.driver.transactions)
        self.assertEqual(self.driver.connector_status.get(1), "Charging")
        await self.station.stop_transaction(int(started.get("transactionId") or 0), reason="Local")
        self.assertEqual(self.driver.transactions, {})

    async def test_a_physical_action_without_a_rig_is_refused_not_faked(self) -> None:
        with self.assertRaises(ActionUnavailable) as caught:
            await self.driver.begin_session(connector_id=1)
        self.assertIn("action API", str(caught.exception))

    async def test_a_connector_state_only_a_rig_can_produce_is_refused_at_once(self) -> None:
        # Before this, the wait sat out the whole case timeout and the case was reported as
        # an error rather than as a case that could not be asked here.
        import time

        for status in ("Preparing", "SuspendedEV", "SuspendedEVSE", "Faulted"):
            started = time.perf_counter()
            with self.assertRaises(ActionUnavailable) as caught:
                await self.driver.status_notification(1, status)
            elapsed = time.perf_counter() - started
            self.assertIn("action API", str(caught.exception), status)
            self.assertLess(elapsed, 1.0, f"{status} waited {elapsed:.1f}s instead of refusing")

    async def test_a_dropped_station_is_noticed_on_the_real_csms(self) -> None:
        # A stub CSMS cannot show this: the link event is the real one, and the bug was that
        # the real CSMS never cleared it. Connect a real station, drop it, and the driver has
        # to see that it is gone rather than wait out its notice window and return.
        await self.station.boot()
        await self.csms.wait_for_calls("BootNotification", count=1, timeout=10)
        self.assertTrue(self.csms.connected.is_set())
        await self.station.close()
        for _ in range(100):
            if not self.csms.connected.is_set():
                break
            await asyncio.sleep(0.02)
        self.assertFalse(self.csms.connected.is_set(), "a closed socket is a link that is gone")
        self.assertIsNone(self.csms.session, "nothing is connected to send to")
        with self.assertRaises(ActionUnavailable):
            await self.driver.wait_for_connection(timeout=0.5)

    async def test_a_request_waits_for_a_station_that_is_dialling_back_in(self) -> None:
        # The other half: clearing the link must not make every request after a reboot fail.
        # A station that comes back within the call timeout is waited for, not refused.
        await self.station.boot()
        await self.csms.wait_for_calls("BootNotification", count=1, timeout=10)
        await self.station.close()
        for _ in range(100):
            if self.csms.session is None:
                break
            await asyncio.sleep(0.02)

        async def come_back() -> None:
            await asyncio.sleep(0.2)
            again = ReferenceChargePoint16(ChargePoint16Config())
            await again.connect(self.csms.url)
            await again.boot()
            self._again = again

        task = asyncio.create_task(come_back())
        answer = await self.csms.request("ChangeConfiguration", {"key": "HeartbeatInterval", "value": "30"}, wait=5.0)
        await task
        self.assertIsInstance(answer, dict)
        await self._again.close()

    async def test_the_station_s_own_state_is_reported_as_unavailable(self) -> None:
        for name in ("outbox", "security_events", "unlock_events", "socket"):
            with self.assertRaises(StationInternal):
                getattr(self.driver, name)
        self.assertFalse(self.driver.faults.on("any_fault_at_all"))


class _StubCSMS:
    """A CSMS that has already seen a boot and knows whether its link is up."""

    def __init__(self) -> None:
        self.connected = asyncio.Event()
        self.calls = [{"action": "BootNotification", "payload": {"status": "Accepted"}}]

    async def wait_for_calls(self, action, count=1, timeout=5.0):
        if len(self.calls) >= count:
            return self.calls[:count]
        await asyncio.sleep(timeout)
        raise TimeoutError(f"no {action}")


class _RecordingRig:
    """A rig that records what it was asked for and causes nothing on the wire."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, int, int]] = []

    async def plug_in(self, evse_id: int, connector_id: int) -> dict:
        self.calls.append(("plug_in", evse_id, connector_id))
        return {"done": True}

    async def suspend_charging(self, evse_id: int, connector_id: int) -> dict:
        self.calls.append(("suspend_charging", evse_id, connector_id))
        return {"done": True}

    async def stuck_lock(self, connector_ids) -> dict:
        self.calls.append(("stuck_lock", tuple(connector_ids)))
        return {"stuck": list(connector_ids)}


class _RefusingRig:
    """A rig that plugs the cable in and refuses every tag."""

    def __init__(self, station) -> None:
        self.station = station
        self.calls: list[str] = []

    async def plug_in(self, evse_id: int, connector_id: int) -> dict:
        self.calls.append("plug_in")
        await self.station.status_notification(connector_id, "Preparing")
        return {"done": True}

    async def present_token(self, token: str, connector_id: int = 1) -> dict:
        self.calls.append("present_token")
        return {"done": False, "authorized": False}


class External16RigTest(unittest.IsolatedAsyncioTestCase):
    """A case that waits for a connector state is asking the rig for it, not just for a rig."""

    async def asyncSetUp(self) -> None:
        self.csms = MockCSMS16(Csms16Config())
        await self.csms.start()
        self.station = ReferenceChargePoint16(ChargePoint16Config())
        await self.station.connect(self.csms.url)
        self.rig = _RecordingRig()
        self.driver = ExternalChargePoint16(ChargePoint16Config(), self.csms, rig=self.rig)
        # The recording rig causes no notification, so every wait here is cut by the driver's
        # own budget rather than sitting out the default.
        self.driver.case_budget = 2.0

    async def asyncTearDown(self) -> None:
        await self.station.close()
        await self.csms.stop()

    async def test_a_connector_state_is_asked_for_on_the_rig(self) -> None:
        with self.assertRaises(ActionUnavailable):
            await self.driver.status_notification(1, "Preparing")
        self.assertEqual(self.rig.calls, [("plug_in", 1, 1)], "the cable is what prepares a connector")
        self.rig.calls.clear()
        with self.assertRaises(ActionUnavailable):
            await self.driver.status_notification(1, "SuspendedEV")
        self.assertEqual(self.rig.calls, [("suspend_charging", 1, 1)], "a pause is what suspends one")

    async def test_a_state_the_rig_cannot_cause_is_refused_without_asking(self) -> None:
        for status in ("Faulted", "SuspendedEVSE"):
            with self.assertRaises(ActionUnavailable) as caught:
                await self.driver.status_notification(1, status)
            self.assertIn("action API", str(caught.exception), status)
        self.assertEqual(self.rig.calls, [], "nothing was asked for that the rig cannot do")

    async def test_a_tag_the_station_refuses_does_not_wait_for_a_transaction(self) -> None:
        # A case that checks no transaction started reads an empty answer. Waiting for a
        # StartTransaction the station has already refused turned that case into a timeout.
        rig = _RefusingRig(self.station)
        driver = ExternalChargePoint16(ChargePoint16Config(), self.csms, rig=rig)
        driver.case_budget = 2.0
        answer = await driver.begin_session(1)
        self.assertEqual(answer, {}, "a refused tag has no transaction to report")
        self.assertEqual(rig.calls, ["plug_in", "present_token"])

    async def test_a_lock_failure_is_set_on_the_rig_and_the_fault_is_waited_for(self) -> None:
        with self.assertRaises(ActionUnavailable):
            await self.driver.lock_failure(1)
        self.assertEqual(self.rig.calls, [("stuck_lock", (1,))], "the lock is a unit condition, set on the rig")

    async def test_a_connector_already_in_the_state_answers_without_a_rig_call(self) -> None:
        await self.station.boot()
        await self.station.status_notification(1, "Available")
        answer = await self.driver.status_notification(1, "Available")
        self.assertEqual(answer.get("status"), "Available")
        self.assertEqual(self.rig.calls, [], "a state the connector is already in needs no action")


class External16ReconnectTest(unittest.IsolatedAsyncioTestCase):
    """A reconnect waits for the station to be back, not for a boot that already happened."""

    async def test_reconnect_waits_for_the_station_to_come_back(self) -> None:
        stub = _StubCSMS()
        driver = ExternalChargePoint16(ChargePoint16Config(), stub)
        # The boot this run already saw is on the record; the link is down.
        stub.connected.clear()
        waiting = asyncio.create_task(driver.reconnect())
        await asyncio.sleep(0.3)
        self.assertFalse(
            waiting.done(),
            "reconnect() returned while the station was still gone: it waited for a boot the "
            "run had already seen",
        )
        stub.connected.set()
        await asyncio.wait_for(waiting, timeout=3.0)

    async def test_a_reconnect_that_never_comes_back_says_so(self) -> None:
        stub = _StubCSMS()
        driver = ExternalChargePoint16(ChargePoint16Config(), stub)
        stub.connected.clear()
        with self.assertRaises(ActionUnavailable) as caught:
            await driver.wait_for_connection(timeout=0.5)
        self.assertIn("did not reconnect", str(caught.exception))


class External16RunTest(unittest.IsolatedAsyncioTestCase):
    """A whole external run, with the reference station standing in for somebody else's."""

    async def test_a_run_against_a_dialled_in_station_completes(self) -> None:
        import socket

        from ocppconform.runner16 import register_all
        from ocppconform.cp16 import ReferenceChargePoint16 as Station

        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        url = f"ws://127.0.0.1:{port}/CP001"
        picked = [case for case in register_all() if case.id in ("TC_001_CS", "TC_002_CS")]
        self.assertEqual(len(picked), 2, "the two cases this test drives")

        run = asyncio.create_task(run_external16(picked, url, connect_timeout=20, case_timeout=20))
        station = Station(ChargePoint16Config())
        for _ in range(200):
            try:
                await station.connect(url)
                break
            except OSError:
                await asyncio.sleep(0.05)
        result = await asyncio.wait_for(run, timeout=60)
        await station.close()
        self.assertEqual(result.mode, "external")
        self.assertEqual(result.ocpp_version, "1.6")
        self.assertEqual(len(result.cases), 2)
        # Without a rig, a case that needs a cable or a tag cannot be run: it must say so.
        statuses = {case.case.id: case.status for case in result.cases}
        self.assertEqual(set(statuses), {"TC_001_CS", "TC_002_CS"})
        self.assertTrue(
            all(status in ("pass", "skip", "fail", "error") for status in statuses.values()),
            statuses,
        )
        for case in result.cases:
            if case.status == "skip":
                # Whatever the reason, it must name the thing that could not be asked for.
                # Whatever the reason, it has to name what could not be asked for. A case
                # that scripts the CSMS's own answers is one of those: one CSMS serves the
                # whole external run, so its answers cannot change between cases.
                self.assertTrue(
                    "action API" in (case.error or "")
                    or "does not expose" in (case.error or "")
                    or "scripts the CSMS" in (case.error or ""),
                    case.error,
                )


if __name__ == "__main__":
    unittest.main()
