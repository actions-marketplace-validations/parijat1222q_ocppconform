"""What a restore is allowed to delete.

A restore that clears everything because it cannot tell what the suite installed from what
the station arrived with is not a restore: it strips a real station of its factory
certificates and its operator's charging profiles, and the run after it fails on a station
the suite has changed. These tests pin what may be deleted: the difference the run made,
and nothing else.
"""

from __future__ import annotations

import asyncio
import types
import unittest

from ocppconform import external, rpc
from ocppconform.cp import ChargePointConfig


class FakeCSMS:
    """A station that lists certificates and answers the clear messages."""

    def __init__(self, chains=None, start_chains=None) -> None:
        self.sent: list[tuple[str, dict]] = []
        self.trace = types.SimpleNamespace(frames=[])
        self.chains = chains or []
        #: What GetInstalledCertificateIds answers the first time it is asked, which is the
        #: snapshot the run takes before any case installs anything.
        self.start_chains = start_chains if start_chains is not None else self.chains
        self._asked = 0

    def frame(self, action: str, payload: dict, direction: str = "csms->cp") -> None:
        self.trace.frames.append(
            types.SimpleNamespace(direction=direction, kind="CALL", action=action, payload=payload, unique_id=action)
        )

    async def call(self, action: str, payload: dict, timeout: float | None = None) -> dict:
        self.sent.append((action, payload))
        if action == "GetInstalledCertificateIds":
            self._asked += 1
            chains = self.start_chains if self._asked == 1 else self.chains
            return {"certificateHashDataChain": chains}
        if action in ("DeleteCertificate", "ClearChargingProfile", "SetNetworkProfile"):
            return {"status": "Accepted"}
        if action == "UnlockConnector":
            return {"status": "Unlocked"}
        raise AssertionError(f"unexpected call {action}")


def _chain(serial: str) -> dict:
    return {"certificateType": "CSMSRootCertificate", "certificateHashData": {"serialNumber": serial}}


def station(csms: FakeCSMS) -> external.ExternalChargePoint:
    return external.ExternalChargePoint(ChargePointConfig(), csms)  # type: ignore[arg-type]


class CertificateRestoreTest(unittest.IsolatedAsyncioTestCase):
    async def test_only_the_certificates_the_run_installed_are_deleted(self) -> None:
        csms = FakeCSMS(
            start_chains=[_chain("FACTORY")],
            chains=[_chain("FACTORY"), _chain("SUITE1")],
        )
        cp = station(csms)
        csms.frame("InstallCertificate", {"certificateType": "CSMSRootCertificate", "certificate": "pem"})
        await cp._snapshot_installed_certificates()
        await cp.restore_certificates()
        deleted = [payload["certificateHashData"]["serialNumber"] for a, payload in csms.sent if a == "DeleteCertificate"]
        self.assertEqual(deleted, ["SUITE1"], "a factory root is not the suite's to delete")

    async def test_a_station_that_will_not_list_leaves_everything_alone(self) -> None:
        csms = FakeCSMS(start_chains=None, chains=[_chain("FACTORY")])

        async def refuse(action, payload, timeout=None):
            csms.sent.append((action, payload))
            raise rpc.CallErrorResponse("NotSupported", "no certificate store")

        csms.call = refuse  # type: ignore[assignment]
        cp = station(csms)
        csms.frame("InstallCertificate", {"certificateType": "CSMSRootCertificate", "certificate": "pem"})
        await cp._snapshot_installed_certificates()
        await cp.restore_certificates()
        self.assertEqual([a for a, _ in csms.sent if a == "DeleteCertificate"], [])
        self.assertTrue(any("nothing was deleted" in error for error in cp.errors))


class ChargingProfileRestoreTest(unittest.IsolatedAsyncioTestCase):
    async def test_only_the_profile_ids_the_run_set_are_cleared(self) -> None:
        csms = FakeCSMS()
        cp = station(csms)
        csms.frame("SetChargingProfile", {"evseId": 1, "chargingProfile": {"id": 105}})
        csms.frame("SetChargingProfile", {"evseId": 1, "chargingProfile": {"id": 106}})
        await cp.restore_charging_profiles()
        cleared = [payload for action, payload in csms.sent if action == "ClearChargingProfile"]
        self.assertEqual(cleared, [{"chargingProfileId": 105}, {"chargingProfileId": 106}])
        self.assertNotIn({}, cleared, "an empty ClearChargingProfile means every profile the station holds")

    async def test_a_run_that_set_no_profile_clears_nothing(self) -> None:
        csms = FakeCSMS()
        cp = station(csms)
        await cp.restore_charging_profiles()
        self.assertEqual([a for a, _ in csms.sent if a == "ClearChargingProfile"], [])


if __name__ == "__main__":
    unittest.main()


class LockAndProfileRestoreTest(unittest.IsolatedAsyncioTestCase):
    """The two states the CSMS cannot read back, and what the restore does about them."""

    async def test_every_configured_connector_is_unlocked(self) -> None:
        csms = FakeCSMS()
        cp = station(csms)
        await cp.restore_locks()
        asked = [payload for action, payload in csms.sent if action == "UnlockConnector"]
        self.assertEqual(
            asked,
            [{"evseId": 1, "connectorId": 1}, {"evseId": 1, "connectorId": 2}],
            "a connector left locked by an earlier case is what the next case trips over",
        )
        self.assertEqual(cp.errors, [])

    async def test_a_station_that_holds_the_connector_is_recorded(self) -> None:
        csms = FakeCSMS()

        async def hold(action, payload, timeout=None):
            csms.sent.append((action, payload))
            return {"status": "OngoingAuthorizedTransaction"}

        csms.call = hold  # type: ignore[assignment]
        cp = station(csms)
        await cp.restore_locks()
        self.assertEqual(len(cp.errors), 2)
        self.assertIn("OngoingAuthorizedTransaction", cp.errors[0])

    async def test_the_reserved_slot_is_pointed_at_the_live_csms(self) -> None:
        csms = FakeCSMS()
        csms.url = "ws://127.0.0.1:9000"
        cp = station(csms)
        await cp.restore_network_profile()
        written = [payload for action, payload in csms.sent if action == "SetNetworkProfile"]
        self.assertEqual(len(written), 1)
        self.assertEqual(written[0]["configurationSlot"], 20)
        self.assertEqual(written[0]["connectionData"]["ocppCsmsUrl"], "ws://127.0.0.1:9000/CP001")
        self.assertEqual(cp.errors, [])

    async def test_a_csms_that_does_not_listen_writes_nothing(self) -> None:
        csms = FakeCSMS()
        cp = station(csms)
        await cp.restore_network_profile()
        self.assertEqual([a for a, _ in csms.sent if a == "SetNetworkProfile"], [])


class RestoreFailureTest(unittest.TestCase):
    """A restore that raises is reported on the run, not collected into a list nobody reads.

    The declared connector status was dead for a whole round because the restore raised on
    every external case and the exception went into a per-case list. These tests pin the two
    halves of the fix: the failures come back named, and the run carries them.
    """

    def test_every_failing_step_is_named(self):
        from ocppconform import runner

        class Station:
            errors: list = []

            def __getattr__(self, name):
                async def step() -> None:
                    if name == "restore_reservations":
                        raise TypeError("' > ' not supported between instances of 'tuple' and 'int'")
                return step

        suite = runner.SuiteRunner.__new__(runner.SuiteRunner)
        failures = asyncio.run(suite._restore_station(Station()))
        self.assertEqual(len(failures), 1)
        self.assertIn("reservations", failures[0])
        self.assertIn("TypeError", failures[0])

    def test_a_clean_restore_says_nothing(self):
        from ocppconform import runner

        class Station:
            errors: list = []

            def __getattr__(self, name):
                async def step() -> None:
                    return None
                return step

        suite = runner.SuiteRunner.__new__(runner.SuiteRunner)
        self.assertEqual(asyncio.run(suite._restore_station(Station())), [])


class RestoreIsReportedTest(unittest.TestCase):
    """A broken restore cannot look like a working run.

    Injected failures, so these do not depend on a station: one restore step raises, and
    the run has to say so by name and exit 4. A clean run says nothing and exits 0.
    """

    def test_a_failing_restore_is_named_and_exits_four(self):
        import io
        from contextlib import redirect_stdout

        from ocppconform import cli, runner

        class Station:
            errors: list = []

            def __getattr__(self, name):
                async def step() -> None:
                    if name == "restore_connectors":
                        raise RuntimeError("the station would not take ChangeAvailability")
                return step

        suite = runner.SuiteRunner.__new__(runner.SuiteRunner)
        result = types.SimpleNamespace(cases=[], restore_failures=[])
        result.restore_failures = asyncio.run(suite._restore_station(Station()))
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli._report_restore_failures(result)
        self.assertEqual(code, 4)
        printed = out.getvalue()
        self.assertIn("connectors", printed)
        self.assertIn("ChangeAvailability", printed)

    def test_a_clean_restore_says_nothing_and_exits_zero(self):
        import io
        from contextlib import redirect_stdout

        from ocppconform import cli, runner

        class Station:
            errors: list = []

            def __getattr__(self, name):
                async def step() -> None:
                    return None
                return step

        suite = runner.SuiteRunner.__new__(runner.SuiteRunner)
        result = types.SimpleNamespace(cases=[], restore_failures=[])
        result.restore_failures = asyncio.run(suite._restore_station(Station()))
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli._report_restore_failures(result)
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue(), "")

    def test_a_setup_that_raises_fails_the_case_it_was_setting_up(self):
        from ocppconform import runner

        class Station:
            async def set_connector_status(self, status: str) -> bool:
                raise TypeError("' > ' not supported between instances of 'tuple' and 'int'")

        case = types.SimpleNamespace(boot_connector_status="Available")
        with self.assertRaises(runner._SetupFailed) as caught:
            asyncio.run(runner._set_declared_connector_status(Station(), case))
        self.assertIn("Available", str(caught.exception))
        self.assertIn("TypeError", str(caught.exception))

    def test_a_setup_that_works_does_not_raise(self):
        from ocppconform import runner

        class Station:
            async def set_connector_status(self, status: str) -> bool:
                return True

        case = types.SimpleNamespace(boot_connector_status="Available")
        asyncio.run(runner._set_declared_connector_status(Station(), case))


class RestoreStatusTest(unittest.TestCase):
    """A restore step that answers a refusal has not succeeded, even though nothing raised."""

    def test_a_step_that_notes_a_problem_fails_the_restore(self):
        from ocppconform import runner

        class Station:
            def __init__(self) -> None:
                self.errors: list[str] = []

            def __getattr__(self, name):
                async def step() -> None:
                    if name == "restore_configuration":
                        # What ClearCache answering Rejected records today.
                        self.errors.append(
                            "authorization cache restore: the station answered Rejected to "
                            "ClearCache with AuthCacheCtrlr.Enabled=true"
                        )
                return step

        suite = runner.SuiteRunner.__new__(runner.SuiteRunner)
        failures = asyncio.run(suite._restore_station(Station()))
        self.assertEqual(len(failures), 1)
        self.assertIn("device model", failures[0])
        self.assertIn("Rejected", failures[0])


class ConnectorResetTest(unittest.TestCase):
    """The rig can put one connector back to a clean baseline between cases.

    A transaction or a reservation an earlier case leaves is state the CSMS cannot see and
    cannot clear from its own record. The station is the only side that knows, so the reset is
    asked for through the rig - the same shape as the connector status and the EV state.
    """

    def test_a_reset_ends_the_transaction_and_returns_the_connector_to_available(self):
        from ocppconform.cp import ChargePointConfig, ReferenceChargePoint, Transaction

        async def scenario():
            cp = ReferenceChargePoint(ChargePointConfig(identity="CP001"))
            cp.transactions[(1, 1)] = Transaction(transaction_id="TX-1", evse_id=1, connector_id=1)
            cp.auth_state[(1, 1)] = ("Accepted", cp.cfg.valid_id_token)
            answer = await cp.reset_connector(1, 1)
            return cp, answer

        cp, answer = asyncio.run(scenario())
        self.assertNotIn((1, 1), cp.transactions)
        self.assertIsNone(cp.auth_status, "the authorization the session left is still standing")
        self.assertEqual(cp.connector_status.get((1, 1)), "Available")
        self.assertEqual(answer.get("connectorStatus"), "Available")

    def test_the_reset_is_a_restore_step(self):
        from ocppconform import runner

        class Station:
            def __init__(self) -> None:
                self.errors: list[str] = []
                self.called: list[str] = []

            def __getattr__(self, name):
                async def step() -> None:
                    self.called.append(name)
                return step

        station = Station()
        suite = runner.SuiteRunner.__new__(runner.SuiteRunner)
        asyncio.run(suite._restore_station(station))
        self.assertIn("reset_connectors", station.called)
