"""What the 1.6 external run does when the station is not there, and when it refuses a restore.

Three things a 1.6 external run used to do quietly, each of which made the report say something
it had not measured: it ran the whole sweep against a station that never dialled in, it skipped a
case's configuration push that the station refused without saying so, and it counted a restore
step as done when the station answered Rejected. The run now says all three out loud.
"""

from __future__ import annotations

import socket
import unittest

from ocppconform.external import ActionUnavailable
from ocppconform.runner16 import _keys_to_restore16, _restore_station16, register_all, run_external16


def _free_url() -> str:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    return f"ws://127.0.0.1:{port}/CP001"


class NoStationTest(unittest.IsolatedAsyncioTestCase):
    async def test_a_station_that_never_dials_in_stops_the_sweep_and_says_why(self) -> None:
        picked = [case for case in register_all() if case.id in ("TC_001_CS", "TC_002_CS", "TC_003_CS")]
        self.assertEqual(len(picked), 3, "the three cases this test drives")

        result = await run_external16(picked, _free_url(), connect_timeout=0.5, case_timeout=5)

        self.assertTrue(result.station_lost)
        self.assertEqual(len(result.cases), 3)
        for case in result.cases:
            self.assertEqual(case.status, "error", case.case.id)
            self.assertIn("never dialled in", case.error or "")
        # Not a pass, and not a hundred setup failures either: the run is not evidence.
        self.assertEqual(result.verdict, "untrusted")


class _RefusingSetupCSMS:
    """A CSMS whose GetConfiguration reports a key and whose ChangeConfiguration is refused."""

    def __init__(self, status: str = "Rejected") -> None:
        self.status = status
        self.sent: list[tuple[str, dict]] = []

    async def request(self, action: str, payload: dict):
        self.sent.append((action, payload))
        if action == "GetConfiguration":
            return {"configurationKey": [{"key": "HeartbeatInterval", "value": "300", "readonly": False}]}
        return {"status": self.status}


class SetupPushTest(unittest.IsolatedAsyncioTestCase):
    async def test_a_refused_configuration_setup_is_refused_by_name(self) -> None:
        from ocppconform.cp16 import ChargePoint16Config
        from ocppconform.external16 import ExternalChargePoint16

        cfg = ChargePoint16Config()
        cfg.configuration["HeartbeatInterval"] = "120"
        csms = _RefusingSetupCSMS()
        cp = ExternalChargePoint16(cfg, csms)
        with self.assertRaises(ActionUnavailable) as caught:
            await cp.refresh_configuration()
        message = str(caught.exception)
        self.assertIn("Rejected", message)
        self.assertIn("HeartbeatInterval", message)
        # Pushed once: the run no longer sends the same key over the wire twice.
        pushes = [call for call in csms.sent if call[0] == "ChangeConfiguration"]
        self.assertEqual(len(pushes), 1, pushes)

    async def test_an_accepted_configuration_setup_says_nothing(self) -> None:
        from ocppconform.cp16 import ChargePoint16Config
        from ocppconform.external16 import ExternalChargePoint16

        cfg = ChargePoint16Config()
        cfg.configuration["HeartbeatInterval"] = "120"
        csms = _RefusingSetupCSMS(status="Accepted")
        cp = ExternalChargePoint16(cfg, csms)
        await cp.refresh_configuration()
        pushes = [call for call in csms.sent if call[0] == "ChangeConfiguration"]
        self.assertEqual(len(pushes), 1, pushes)


def await_restore(station) -> list[str]:
    import asyncio

    return asyncio.run(_restore_station16(station))


class _StubStation:
    """A driver with the state a restore reads, and a CSMS that answers as the test says."""

    def __init__(self, answers: dict[str, dict]) -> None:
        self.csms = self
        self.answers = answers
        self.calls: list[dict] = []
        self.transactions: dict[int, object] = {}
        self.reservations: list[int] = []
        self.connector_status: dict[int, str] = {}
        self.unplugged: list[int] = []

    def _rig(self, _what: str):
        raise ActionUnavailable("this test has no rig")

    async def unplug(self, connector_id: int) -> None:
        self.unplugged.append(connector_id)

    async def request(self, action: str, payload: dict):
        self.calls.append({"action": action, "payload": payload})
        return self.answers.get(action, {"status": "Accepted"})

    def calls_of(self, action: str) -> list[dict]:
        return [call for call in self.calls if call["action"] == action]

    async def wait_for_calls(self, action: str, count: int = 1, timeout: float = 5.0):
        found = self.calls_of(action)
        if len(found) >= count:
            return found
        raise TimeoutError(f"{len(found)} of {count} {action} call(s) arrived within {timeout}s")


class RestoreTest(unittest.IsolatedAsyncioTestCase):
    async def test_a_rejected_restore_step_is_a_failure_not_silence(self) -> None:
        station = _StubStation(
            {
                "GetLocalListVersion": {"listVersion": 3},
                "SendLocalList": {"status": "Rejected"},
                "ChangeAvailability": {"status": "Rejected"},
                "ClearChargingProfile": {"status": "Rejected"},
                "ClearCache": {"status": "NotSupported"},
            }
        )
        failures = await _restore_station16(station)
        joined = " | ".join(failures)
        self.assertIn("local authorization list", joined)
        self.assertIn("back in service", joined)
        self.assertIn("charging profiles", joined)
        self.assertIn("authorization cache", joined)

    async def test_a_clean_restore_reports_nothing_and_clears_profiles_and_cache(self) -> None:
        station = _StubStation({})
        failures = await _restore_station16(station)
        self.assertEqual(failures, [])
        actions = [call["action"] for call in station.calls]
        self.assertIn("ClearChargingProfile", actions)
        self.assertIn("ClearCache", actions)
        self.assertIn("ChangeAvailability", actions)


if __name__ == "__main__":
    unittest.main()


class _Case:
    """A case whose cp16_config sets one key away from the suite's defaults."""

    id = "TC_T_01_CS"

    @staticmethod
    def cp16_config(config) -> None:
        config.configuration["HeartbeatInterval"] = "120"


class RestoreKeysTest(unittest.TestCase):
    """A key the station never reported is not one the run can put back.

    The sweep found this the hard way: a case asked for StopTransactionOnPowerLoss, the station
    did not report it, and the restore loop raised KeyError on baseline[key] and ended the run.
    """

    def test_a_key_the_station_does_not_report_is_left_out(self) -> None:
        keys = _keys_to_restore16(_Case(), {"HeartbeatInterval": "300"})
        self.assertEqual(keys, ["HeartbeatInterval"])

    def test_a_key_already_at_the_baseline_is_left_out(self) -> None:
        self.assertEqual(_keys_to_restore16(_Case(), {"HeartbeatInterval": "120"}), [])
