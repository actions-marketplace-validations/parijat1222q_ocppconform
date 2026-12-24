"""The suite's own harness: a station that dies, a skip, a held port, a lost station.

Split out of tests/test_case_false_pass.py so one slow module does not decide the whole suite
job's time budget. The stations and helpers live in tests/case_false_pass_support.py.
"""

from __future__ import annotations
import asyncio
import socket
import unittest
from dataclasses import replace
from unittest import mock
from ocppconform import x509
from ocppconform.tls import CERT_DIR
from ocppconform.case import CaseContext
from ocppconform.cases import find, l_firmware
from ocppconform.cp import ChargePointConfig, ReferenceChargePoint
from ocppconform.csms import CsmsConfig, MockCSMS
from ocppconform.faults import Faults
from ocppconform.runner import SuiteRunner
from ocppconform.schema import SchemaStore
from ocppconform.trace import utc_now

from tests.case_false_pass_support import (
    run_with,
    BootedOnceStation,
    run_after_boot,
    checks,
    CachedOnlyOfflineStation,
    QuietLastPageStation,
    UpdatedDeauthorizedStation,
    OverCapStation,
    ForgetsOldRootStation,
    StopsOneTransactionStation,
    SilentAfterResetStation,
    EveryConnectorOccupiedStation,
    DeauthorizesTheAcceptedTokenStation,
    AcceptsInvalidOnlyStation,
    SlowFlushStation,
    TopOfTheLadderStation,
    NeverComesBackStation,
    RefusesTheCertificateStation,
    SlowFlashingStation,
    SilentAfterRebootStation,
    OmitsTheStatusStation,
    StoresTheRefusedRootStation,
    AcceptsWithoutListingStation,
    _NoProfileDeclaration,
    UndeclaredProfilesStation,
    DiesAfterTheBootStation,
    LosesTheStartedEventStation,
    PreinstalledManufacturerRootStation,
    KeepsChargingAfterInvalidStation,
    ReportsDataItDoesNotHoldStation,
    ShipsItsOwnManufacturerRootStation,
    OmitsTheReadingContextStation,
    NamesTheEvseAtStartedStation,
    ClockAlignedOnTheTransactionStation,
)


class SimulatedSkipTest(unittest.TestCase):
    """A case that skips in simulated mode is a skip, not an error.

    A skip that comes back as an error is how a real defect gets misfiled: the run
    looks broken instead of saying that the precondition did not hold.
    """

    def test_a_skip_in_simulated_mode_reports_a_skip(self) -> None:
        from ocppconform.case import Case

        async def body(ctx: CaseContext) -> None:
            ctx.skip("precondition not met: nothing to test here")

        case = Case(id="TC_SKIP_TEST_CS", title="skip", part6="", purpose="", run=body)

        async def main():
            return await SuiteRunner(case_timeout=10.0).run_case(case)

        result = asyncio.run(main())
        self.assertEqual("skip", result.status, f"a skip came back as {result.status}: {result.error}")
        self.assertIn("precondition not met", result.error or "")


class PortHoldTest(unittest.TestCase):
    def test_the_port_stays_ours_while_the_listener_is_down(self) -> None:
        """A listener a case takes away has to come back on its own port.

        The station reconnects to the URL it was given, so the port is not free to move.
        While it is down the port is free for anyone to take, and under concurrency another
        suite's ephemeral bind does take it; the reopen then fails with EADDRINUSE and the
        case dies of a port clash instead of testing the station. This binds the port the
        way the other suite would, while the listener is down.
        """

        async def scenario():
            csms = MockCSMS()
            await csms.start()
            listener = csms.listeners[0]
            port = listener.port
            await csms.close_listener(listener)
            thief = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            thief.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                thief.bind(("127.0.0.1", port))
                stolen = True
            except OSError:
                stolen = False
            finally:
                thief.close()
            reopened = await csms.reopen_listener(listener)
            await csms.stop()
            return stolen, reopened.port, port

        stolen, reopened_port, port = asyncio.run(scenario())
        self.assertFalse(
            stolen,
            f"another suite can bind port {port} while the listener is down, so the reopen "
            "can fail with EADDRINUSE for a reason that has nothing to do with the station",
        )
        self.assertEqual(port, reopened_port)


class DeadStationTest(unittest.TestCase):
    def test_a_station_that_dies_is_not_a_pass(self) -> None:
        result = run_with(["TC_B_01_CS"], DiesAfterTheBootStation)
        case = result.cases[0]
        self.assertEqual(
            "fail",
            case.status,
            "the station dropped its connection during the case, so the case cannot be a pass "
            f"(checks={len(case.checks)}, error={case.error!r})",
        )
        self.assertIn("stopped responding", case.error or "")


class LostStationVerdictTest(unittest.TestCase):
    """A run that lost its station is not a pass, and the counts have to say so.

    This holds the verdict, not the loop that produces it: the loop lives in the external
    run path, and the cases there are the ones a station that dials in would run. What is
    pinned here is the rule the loop now follows - the cases the station was not there for
    are errors, and errors are a red run - against the rule it followed before, where they
    were skips and the run said PASS over them.
    """

    def _run(self, statuses: list[str]):
        from ocppconform.case import Case
        from ocppconform.runner import CaseResult, SuiteResult

        cases = [
            CaseResult(
                case=Case(id=f"TC_T_{index:02d}_CS", title="", part6="", purpose="", run=None),
                status=status,
                duration_s=0.0,
            )
            for index, status in enumerate(statuses)
        ]
        return SuiteResult(
            cases=cases,
            started_at="",
            finished_at="",
            duration_s=0.0,
            target="test",
            faults=[],
            case_timeout_s=20.0,
        )

    def test_the_old_shape_was_green_over_cases_that_never_ran(self) -> None:
        self.assertEqual("pass", self._run(["pass", "pass", "skip", "skip"]).verdict)

    def test_the_run_that_lost_its_station_is_red(self) -> None:
        run = self._run(["pass", "pass", "error", "error"])
        self.assertEqual("fail", run.verdict)
        self.assertEqual(2, run.summary["errors"])
        self.assertEqual(0, run.summary["skipped"])


class ExternalStationDiesTest(unittest.TestCase):
    """A station that dials in, answers, and then stops: the run must end red.

    This is the external path - the mode people point at a real charge point - driven by a
    station the suite did not create. It is the only shape that would have caught either
    version of the station-liveness check being wrong: ours judged it by a flag it does not
    carry, and the earlier run-level path marked the rest of the run skipped.
    """

    def test_a_station_that_dies_mid_run_ends_it_red(self) -> None:
        from dataclasses import replace

        from ocppconform.case import Case
        from ocppconform.runner import SuiteRunner

        def trivial(case_id: str, pause: float) -> Case:
            async def run(ctx) -> None:
                await asyncio.sleep(pause)
                ctx.check(f"{case_id}: the station is there", True, "")

            return Case(id=case_id, title=case_id, part6=case_id, purpose="", run=run, block="T")

        cases = [trivial("TC_T_01_CS", 0.4), trivial("TC_T_02_CS", 0.4), trivial("TC_T_03_CS", 0.4)]

        async def scenario():
            probe = socket.socket()
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
            probe.close()
            url = f"ws://127.0.0.1:{port}/CP001"
            runner = SuiteRunner(case_timeout=15)
            station = ReferenceChargePoint(replace(runner.cp_config, security_profile=1))

            async def dial():
                for _ in range(100):
                    try:
                        await station.connect(url)
                        break
                    except Exception:  # noqa: BLE001 - the CSMS may not be listening yet
                        await asyncio.sleep(0.05)
                for _ in range(100):
                    try:
                        await station.boot(reason="PowerUp")
                        return
                    except Exception:  # noqa: BLE001
                        await asyncio.sleep(0.05)

            async def die():
                # Long enough for the first case, then the socket goes and nothing dials again.
                await asyncio.sleep(0.6)
                station._closing = True
                station._online.clear()
                if station.peer is not None:
                    await station.peer.close()

            async def impatient(csms, cp, wait_s: float = 90.0) -> bool:
                # The 90 s allowance is the harness's patience with a station that is
                # rebooting; this one never comes back, so the test does not wait it out.
                return await SuiteRunner._await_station_return(runner, csms, cp, 0.5)

            runner._await_station_return = impatient
            dialling = asyncio.create_task(dial())
            dying = asyncio.create_task(die())
            result = await runner.run_external(cases, url, connect_timeout=10.0)
            await dialling
            await dying
            return result

        result = asyncio.run(scenario())
        statuses = [(case.case.id, case.status) for case in result.cases]
        # Not a pass, and now not a plain "fail" either: a lost station makes the run untrusted,
        # which is the verdict the report refuses to print PASS over and the exit code refuses
        # to turn into 0.
        self.assertEqual("untrusted", result.verdict, f"a run that lost its station cannot be a pass: {statuses}")
        self.assertTrue(result.station_lost, f"the run records that the station went away: {statuses}")
        unrun = [case for case in result.cases if "did not come back" in (case.error or "")]
        self.assertTrue(unrun, f"the cases the station was not there for say so: {statuses}")
        self.assertTrue(
            all(case.status == "error" for case in unrun),
            f"a case the station was not there for is an error, not a skip: {[(c.case.id, c.status) for c in unrun]}",
        )


class LogUploadIsTheStationsOwnTest(unittest.TestCase):
    """TC_F_16_CS names the station's log location and waits on the station's own upload time.

    The case used to replace ctx.cp.faults, which does nothing on a station the suite did not
    create, and to name ftp://logs.example/CP001, which no station can reach. Both are the
    station's own properties now: station.log_location and station.log_upload_seconds, which a
    rig sets in its configuration.
    """

    def test_the_log_location_and_upload_time_come_from_the_configuration(self) -> None:
        from ocppconform.config import load

        cfg = load(
            overrides={
                "station.log_location": "ftp://rig.example/cp.log",
                "station.log_upload_seconds": 1.25,
            }
        )
        station = cfg.cp_config()
        self.assertEqual("ftp://rig.example/cp.log", station.log_location)
        self.assertEqual(1.25, station.log_upload_seconds)


class SeedingDoesNotAssumeAnEmptyStationTest(unittest.TestCase):
    """Two cases that assumed the station arrived with nothing already on it."""

    def test_seeding_reads_the_version_the_station_already_holds(self) -> None:
        import asyncio

        from ocppconform.cases.d_local_list import _seed

        class _Ctx:
            def __init__(self, version: int) -> None:
                self.version = version
                self.sent: list[tuple] = []

            async def send(self, action, payload=None):
                self.sent.append((action, payload))
                if action == "GetLocalListVersion":
                    return {"versionNumber": self.version}
                return {"status": "Accepted"}

            def check_equal(self, *args, **kwargs) -> None:
                pass

        ctx = _Ctx(17)
        asyncio.run(_seed(ctx, 5, ["TOKEN_A"]))
        seeds = [payload for action, payload in ctx.sent if action == "SendLocalList"]
        self.assertTrue(seeds, "the seed never sent a SendLocalList")
        self.assertGreater(
            seeds[0]["versionNumber"],
            17,
            "the seed asked for a version the station already had, which D01.FR.06 refuses",
        )

    def test_a_differential_case_runs_against_a_station_at_a_higher_version(self) -> None:
        import asyncio

        from ocppconform.cases import all_cases
        from ocppconform.cp import ReferenceChargePoint
        from ocppconform.runner import SuiteRunner

        class _OperatorListStation(ReferenceChargePoint):
            """A station whose operator left the local list at version 17."""

            def __init__(self, *args, **kwargs) -> None:
                super().__init__(*args, **kwargs)
                self.auth.local_list.version = 17

        runner = SuiteRunner()
        runner.cp_class = _OperatorListStation  # type: ignore[assignment]
        case = next(c for c in all_cases() if c.id == "TC_D_02_CS")
        result = asyncio.run(runner.run_case(case))
        self.assertEqual(
            "pass",
            result.status,
            "a Differential update at the seeded version plus one is valid whatever version the "
            f"station arrived with: {result.error or [c.name for c in result.checks if not c.ok]}",
        )

    def test_k31_accepts_a_station_that_also_holds_its_operators_profiles(self) -> None:
        import asyncio

        from ocppconform.cases import all_cases
        from ocppconform.cp import ReferenceChargePoint
        from ocppconform.runner import SuiteRunner

        class _OperatorProfileStation(ReferenceChargePoint):
            """A station that already holds a profile on a third EVSE before the case installs."""

            def __init__(self, *args, **kwargs) -> None:
                super().__init__(*args, **kwargs)
                self.charging_profiles[99] = {
                    "id": 99,
                    "evseId": 2,
                    "stackLevel": 0,
                    "chargingProfilePurpose": "TxDefaultProfile",
                    "chargingProfileKind": "Absolute",
                    "chargingSchedule": [
                        {
                            "id": 1,
                            "chargingRateUnit": "W",
                            "chargingSchedulePeriod": [{"startPeriod": 0, "limit": 4000.0}],
                        }
                    ],
                }

        runner = SuiteRunner()
        runner.cp_class = _OperatorProfileStation  # type: ignore[assignment]
        case = next(c for c in all_cases() if c.id == "TC_K_31_CS")
        result = asyncio.run(runner.run_case(case))
        self.assertEqual("pass", result.status, result.error or [c.name for c in result.checks if not c.ok])


class ConnectorAvailabilityIsOneStoreTest(unittest.TestCase):
    """A connector taken out of service reads Unavailable through GetVariables too.

    The station kept the status on the wire and the device model separately, and nothing
    wrote Connector.AvailabilityState: GetVariables answered the default "Available" for a
    connector the station had just reported Unavailable. Any case that asks the station what
    it holds, rather than reading the status it sent, was told the opposite of the truth.
    """

    def test_a_connector_out_of_service_reads_unavailable_through_get_variables(self) -> None:
        import asyncio

        from ocppconform.config import ChargePointConfig
        from ocppconform.cp import ReferenceChargePoint
        from ocppconform.csms import MockCSMS

        async def scenario() -> tuple:
            csms = MockCSMS()
            await csms.start()
            cp = ReferenceChargePoint(ChargePointConfig(identity="CP001"), None)
            try:
                await cp.connect(csms.url + "/CP001")
                await cp.boot("PowerUp")
                await asyncio.sleep(0.3)
                await cp.status_notification(1, 1, "Unavailable")
                await asyncio.sleep(0.2)
                answer = cp.device_model.get_variables(
                    {
                        "getVariableData": [
                            {
                                "component": {"name": "Connector", "evse": {"id": 1, "connectorId": 1}},
                                "variable": {"name": "AvailabilityState"},
                            }
                        ]
                    }
                )
                return answer[0].get("attributeValue"), cp.connector_status[(1, 1)]
            finally:
                await cp.close()
                await csms.stop()

        held, reported = asyncio.run(scenario())
        self.assertEqual("Unavailable", reported)
        self.assertEqual(
            "Unavailable",
            held,
            "the device model still says the connector is Available while the station reported it Unavailable",
        )


class EveryStationMessageIsRecordedTest(unittest.TestCase):
    """The record of what the station sent holds messages no handler was registered for.

    Session.calls used to be filled by the per-action handler, so an action this CSMS had no
    handler for - NotifyDisplayMessages, NotifyCustomerInformation - was answered without ever
    reaching the record. Every wire-derived substitute is built on that record, so a substitute
    reading it would have seen nothing where the station had spoken.
    """

    def test_a_message_with_no_registered_handler_still_reaches_the_record(self) -> None:
        import asyncio

        from ocppconform.config import ChargePointConfig
        from ocppconform.cp import ReferenceChargePoint
        from ocppconform.csms import MockCSMS

        async def scenario() -> list[str]:
            csms = MockCSMS()
            await csms.start()
            cp = ReferenceChargePoint(ChargePointConfig(identity="CP001"), None)
            try:
                await cp.connect(csms.url + "/CP001")
                await cp.boot("PowerUp")
                await asyncio.sleep(0.3)
                try:
                    await cp._notify_display_messages(7, [{"id": 1, "priority": "NormalCycle"}])
                except Exception:  # noqa: BLE001 - the answer is not what this test is about
                    pass
                await asyncio.sleep(0.2)
                return sorted({call.action for call in csms.session.calls})
            finally:
                await cp.close()
                await csms.stop()

        recorded = asyncio.run(scenario())
        self.assertIn(
            "NotifyDisplayMessages",
            recorded,
            f"the station sent it and the record does not have it: {recorded}",
        )


class TheCsmsAcceptsWhatAStationMaySendTest(unittest.TestCase):
    """A station's NotifyDisplayMessages is answered, not refused.

    The CSMS answered it with CALLERROR NotImplemented, which is the test system refusing a
    message the document requires it to accept: a conformant station that installs display
    messages and reports them was failed for doing the right thing. The assertion is a
    CALLRESULT rather than merely "no error", because a station that is left unanswered is the
    other way this goes wrong.
    """

    def test_notify_display_messages_is_answered_with_a_call_result(self) -> None:
        import asyncio

        from ocppconform.config import ChargePointConfig
        from ocppconform.cp import ReferenceChargePoint
        from ocppconform.csms import MockCSMS

        async def scenario() -> str:
            csms = MockCSMS()
            await csms.start()
            cp = ReferenceChargePoint(ChargePointConfig(identity="CP001"), None)
            try:
                await cp.connect(csms.url + "/CP001")
                await cp.boot("PowerUp")
                await asyncio.sleep(0.3)
                try:
                    await cp._notify_display_messages(7, [{"id": 1, "priority": "NormalCycle"}])
                except Exception as exc:  # noqa: BLE001 - the answer is the point of the test
                    return f"the station was refused: {type(exc).__name__}: {exc}"
                return "answered"
            finally:
                await cp.close()
                await csms.stop()

        self.assertEqual("answered", asyncio.run(scenario()))


class NoStationMessageReachesTheFallbackTest(unittest.TestCase):
    """Every action a station may send gets an answer, not the NotImplemented fallback.

    _handle ends with a CallErrorResponse for anything it does not script, and thirteen actions
    had fallen into that set unnoticed: the CSMS was refusing messages the document requires it
    to accept, and nothing on the case side could see it because the CALLERROR goes back to the
    station's send. This table fails on the fourteenth.
    """

    def test_no_action_a_station_may_send_falls_through_to_not_implemented(self) -> None:
        import asyncio

        from ocppconform import rpc
        from ocppconform.config import ChargePointConfig
        from ocppconform.cp import ReferenceChargePoint
        from ocppconform.csms import CHARGING_STATION_ACTIONS, MockCSMS

        async def scenario() -> list[tuple[str, str]]:
            csms = MockCSMS()
            await csms.start()
            cp = ReferenceChargePoint(ChargePointConfig(identity="CP001"), None)
            refused: list[tuple[str, str]] = []
            try:
                await cp.connect(csms.url + "/CP001")
                await cp.boot("PowerUp")
                await asyncio.sleep(0.3)
                session = csms.session
                for action in CHARGING_STATION_ACTIONS:
                    try:
                        answer = await session._handle(rpc.Call(f"probe-{action}", action, {}))
                    except rpc.CallErrorResponse as exc:
                        refused.append((action, exc.code))
                        continue
                    if isinstance(answer, rpc.CallErrorResponse):
                        refused.append((action, answer.code))
                return refused
            finally:
                await cp.close()
                await csms.stop()

        refused = asyncio.run(scenario())
        self.assertEqual(
            [],
            refused,
            "the CSMS refuses messages a station may send: "
            + ", ".join(f"{action} ({code})" for action, code in refused),
        )


class ARefusedRequestFailsTheCaseTest(unittest.TestCase):
    """A case in which the CSMS refused something the station sent fails, and names it.

    The refusal goes back to the station's send and raises inside whatever task sent it, so
    nothing on the case side used to notice: thirteen required messages were refused while the
    suite stayed green. The case now fails with the action and the code.
    """

    def test_a_refused_request_fails_the_case_and_names_the_action(self) -> None:
        import asyncio

        from ocppconform.cases import all_cases
        from ocppconform.csms import MockCSMS
        from ocppconform.runner import SuiteRunner

        async def scenario():
            runner = SuiteRunner()
            case = next(c for c in all_cases() if c.id == "TC_A_01_CS")
            original = runner.csms_class

            def refusing(*args, **kwargs):
                csms = original(*args, **kwargs)

                async def refuse_the_status_report(*_args, **_kwargs) -> None:
                    # Once the station has booted there is a session, and the next thing it
                    # sends is a status report: refusing that is refusing a message the
                    # document requires the CSMS to answer. The handler raises, which is a
                    # refusal nobody injected: an injected fault is exempt by design.
                    from ocppconform import rpc

                    raise rpc.CallErrorResponse("InternalError", "handler exploded")

                csms.on_next("BootNotification", refuse_the_status_report)
                return csms

            runner.csms_class = refusing  # type: ignore[assignment]
            return await runner.run_case(case)

        result = asyncio.run(scenario())
        named = [c for c in result.checks if c.name == "the CSMS answers every request the station sends"]
        detail = named[0].detail if named else (result.error or "")
        self.assertIn(
            "BootNotification",
            detail,
            f"the refusal was not named: status={result.status} error={result.error} checks={[c.name for c in result.checks]}",
        )
        self.assertIn("InternalError", detail)
        self.assertIn(result.status, ("fail", "error"))
