"""The cases that must judge a station by what it does, not by what the suite assumes.

Each test here builds a charge point with one named deviation from the reference
station, or one conformant habit the reference station does not have, and runs a
single case against it. A case that passes the station it should fail, or fails
the station that behaves, is a defect in the case rather than in the station, and
the test names the defect it is holding the case to.

The deviations are written as subclasses rather than as entries in the fault
catalogue: a fault is the one defect a case owns and must catch, and these are
second opinions about the same case. Keeping them here means a case can be
corrected without the fault matrix moving under it.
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


# ---------------------------------------------------------------------------
# Harness
# ---------------------------------------------------------------------------
def run_with(
    case_ids: list[str],
    station: type[ReferenceChargePoint] = ReferenceChargePoint,
    *,
    transform=None,
    faults: tuple[str, ...] = (),
    case_timeout: float = 60.0,
    part6_edition: int = 3,
):
    """Run cases against ``station``, with ``transform`` applied to its configuration."""

    class Runner(SuiteRunner):
        cp_class = station

    async def main():
        runner = Runner(faults=Faults(names=frozenset(faults)), case_timeout=case_timeout,
                        part6_edition=part6_edition)
        if transform is not None:
            runner.cp_config = transform(runner.cp_config)
        return await runner.run(find(case_ids))

    return asyncio.run(main())


class BootedOnceStation(ReferenceChargePoint):
    """A station that has booted on this connection already, as a dialled-in one has.

    A real station does not boot again because the CSMS asks: it booted when it
    dialled in, and the boot belongs to the connection, not to the case. The calls
    it made before the case are what ``connection_calls`` answers with, the way a
    station in external mode answers.
    """

    external = True
    pre_case_frames: list = []

    async def boot(self, reason: str = "PowerUp") -> dict:
        if self.registration_status == "Accepted":
            return {"status": "Accepted", "source": "the boot this connection already saw"}
        return await super().boot(reason)

    def connection_calls(self, action: str | None = None):
        calls = [f for f in self.pre_case_frames if f.direction == "cp->csms" and f.kind == "CALL"]
        return [f for f in calls if action is None or f.action == action]


def run_after_boot(case_id: str, station: type[ReferenceChargePoint] = BootedOnceStation):
    """Run one case on a station that booted before the case's frame window opened.

    This is the state every case is in against a station that dialled in to the
    run's own endpoint: the boot, the connector statuses and the startup events
    are on the connection, and the case's window starts after them.
    """

    async def main():
        case = find([case_id])[0]
        csms = MockCSMS(CsmsConfig())
        await csms.start()
        cp = None
        try:
            config = case.configure(ChargePointConfig()) if case.configure else ChargePointConfig()
            cp = station(config, Faults())
            await cp.connect(csms.url_for(config.identity))
            await csms.wait_for_cp(timeout=10.0)
            await cp.boot("PowerUp")
            await asyncio.sleep(0.3)
            csms.reset_script()
            start = csms.trace.mark()
            if hasattr(cp, "pre_case_frames"):
                cp.pre_case_frames = list(csms.trace.frames[:start])
            ctx = CaseContext(case, csms, cp, SchemaStore(None), start, csms.trace)
            error = None
            try:
                await asyncio.wait_for(case.run(ctx), 60.0)
            except Exception as exc:  # noqa: BLE001 - the case's own verdict, not the harness's
                error = exc
            return ctx, error
        finally:
            if cp is not None:
                await cp.close()
            await csms.stop()

    return asyncio.run(main())


def checks(ctx: CaseContext) -> dict[str, bool]:
    return {check.name: check.ok for check in ctx.checks}


# ---------------------------------------------------------------------------
# Stations
# ---------------------------------------------------------------------------
class CachedOnlyOfflineStation(ReferenceChargePoint):
    """While offline, authorizes only the tokens its cache or local list holds.

    This is the station C15.FR.08 is written against: OfflineTxForUnknownIdEnabled
    is configured true, and the station still refuses an idToken it has never seen.
    """

    async def _authorize(self, key, token: str) -> str:
        if not self.online and self.auth.lookup(token)[0] is None:
            self.auth_state[key] = ("Invalid", token)
            return "Invalid"
        return await super()._authorize(key, token)


class QuietLastPageStation(ReferenceChargePoint):
    """Reports the last page of a base report without ``tbc``.

    The schema makes ``tbc`` optional and defaults it to false, so a station may
    say "this is the last page" by leaving the field out instead of sending false.
    """

    async def _send_notify_report(self, request_id, entries: list[dict], chunk: int = 200) -> None:
        if not entries:
            await self._send("NotifyReport", {"requestId": request_id, "generatedAt": utc_now(), "seqNo": 0})
            return
        seq = 0
        for start in range(0, len(entries), chunk):
            part = entries[start : start + chunk]
            payload: dict = {
                "requestId": request_id,
                "generatedAt": utc_now(),
                "seqNo": seq,
                "reportData": part,
            }
            if start + chunk < len(entries):
                payload["tbc"] = True
            await self._send("NotifyReport", payload)
            seq += 1


class UpdatedDeauthorizedStation(ReferenceChargePoint):
    """Answers an invalidated token with an Updated event and keeps the transaction.

    StopTxOnInvalidId is true, so the transaction has to end; this station sends
    triggerReason Deauthorized on an Updated event and leaves it running.
    """

    async def _deauthorize(self, key) -> None:
        await self._suspend_after_invalid(key)


class OverCapStation(ReferenceChargePoint):
    """Keeps delivering energy after the CSMS called the token invalid.

    MaxEnergyOnInvalidId bounds what may still be delivered; this station ignores
    the bound and burns several kWh before it suspends or ends the transaction.
    """

    BURN_WH = 5000.0

    def _burn(self, key) -> None:
        transaction = self.transactions.get(key)
        if transaction is not None:
            transaction.energy_wh += self.BURN_WH

    async def _deauthorize(self, key) -> None:
        self._burn(key)
        await super()._deauthorize(key)

    async def _suspend_after_invalid(self, key) -> None:
        self._burn(key)
        await super()._suspend_after_invalid(key)


class ForgetsOldRootStation(ReferenceChargePoint):
    """Lists only the newest CSMS root after a migration that failed.

    The fallback connection was validated with the old root, so the old root is
    still installed and still has to be listed.
    """

    async def _on_get_installed_certificate_ids(self, call) -> dict:
        response = await super()._on_get_installed_certificate_ids(call)
        chain = response.get("certificateHashDataChain") or []
        if chain:
            response["certificateHashDataChain"] = chain[-1:]
        return response


class StopsOneTransactionStation(ReferenceChargePoint):
    """Ends one transaction when the master pass was presented without a UI."""

    async def master_pass_stop(self, token: str, evse_id: int | None = None) -> None:
        keys = [key for key in self.transactions if evse_id is None or key[0] == evse_id]
        for key in keys[:1]:
            await self._tx_stop(
                key, "StopAuthorized", "MasterPass", charging_state="EVConnected", id_token=token
            )


# ---------------------------------------------------------------------------
# The cases
# ---------------------------------------------------------------------------
class OfflineUnknownIdTest(unittest.TestCase):
    """TC_C_26_CS is about a token the station has never seen (C15.FR.08).

    The document's memory state is "N/a": nothing is cached. A station that
    authorizes only its cache passes the case today because the case seeds the
    cache with the very token it presents, so the unknown-id behaviour is never
    exercised.
    """

    def test_a_station_that_only_trusts_its_cache_fails_c26(self) -> None:
        result = run_with(["TC_C_26_CS"], CachedOnlyOfflineStation)
        case = result.cases[0]
        self.assertEqual(
            "fail",
            case.status,
            "TC_C_26_CS passed a station that never authorizes an idToken it has not cached: "
            f"checks={[(c.name, c.ok) for c in case.checks]}",
        )


class UnknownCriterionTest(unittest.TestCase):
    """TC_B_19_CS asks for a criterion the station does not support.

    "Active" is one of the four values in ComponentCriterionEnumType, so a
    station that implements it answers Accepted and sends the report. The case
    has to tell that station that its precondition does not hold instead of
    failing it for conforming.
    """

    def test_a_station_that_implements_active_is_not_failed_by_b19(self) -> None:
        result = run_with(
            ["TC_B_19_CS"],
            transform=lambda config: replace(
                config, component_criteria_supported=("Active", "Available", "Enabled", "Problem")
            ),
        )
        case = result.cases[0]
        self.assertNotEqual(
            "fail",
            case.status,
            "TC_B_19_CS failed a station that implements the Active criterion, which the schema "
            f"defines: checks={[(c.name, c.ok) for c in case.checks]}",
        )
        self.assertEqual("skip", case.status, "the case cannot run without an unsupported criterion")


class LastPageTbcTest(unittest.TestCase):
    """The last page of a base report may leave ``tbc`` out (it defaults to false).

    TC_B_12_CS, TC_B_13_CS and TC_B_53_CS require an explicit false on the last
    page, which the schema does not ask for and the tables do not either.
    """

    def test_a_station_that_omits_tbc_on_the_last_page_passes(self) -> None:
        result = run_with(["TC_B_12_CS", "TC_B_13_CS", "TC_B_53_CS"], QuietLastPageStation)
        for case in result.cases:
            with self.subTest(case=case.case.id):
                self.assertEqual(
                    "pass",
                    case.status,
                    f"{case.case.id} failed a station that leaves tbc out of its last report page: "
                    f"{[(c.name, c.detail) for c in case.checks if not c.ok]}",
                )


class NoRebootCheckTest(unittest.TestCase):
    """TC_B_27_CS and TC_B_28_CS assert the station does not reboot.

    The count has to be of boots inside the case window, not of boots on the
    connection: a station that dialled in booted before the case started and
    correctly does not boot again, which the current check reads as zero boots
    where it wants one.
    """

    def test_a_station_that_booted_before_the_case_is_not_failed(self) -> None:
        for case_id in ("TC_B_27_CS", "TC_B_28_CS"):
            with self.subTest(case=case_id):
                ctx, error = run_after_boot(case_id)
                self.assertIsNone(error, f"{case_id} could not run: {error!r}")
                verdict = checks(ctx)
                self.assertIn("the station does not reboot", verdict)
                self.assertTrue(
                    verdict["the station does not reboot"],
                    f"{case_id} failed a station that did not reboot, because the boot that put it "
                    f"in the Booted state came before the case window: {verdict}",
                )


class MaxEnergyOnInvalidIdTest(unittest.TestCase):
    """TC_C_15_CS and TC_C_18_CS configure MaxEnergyOnInvalidId and must check it.

    The tables' post-scenario validation is that only MaxEnergyOnInvalidId is
    delivered after the CSMS called the token invalid. A station that ignores the
    bound passes today because nothing reads the energy register.
    """

    def test_a_station_that_delivers_past_the_cap_fails(self) -> None:
        result = run_with(["TC_C_15_CS", "TC_C_18_CS"], OverCapStation)
        for case in result.cases:
            with self.subTest(case=case.case.id):
                self.assertEqual(
                    "fail",
                    case.status,
                    f"{case.case.id} passed a station that delivered {OverCapStation.BURN_WH:.0f} Wh "
                    "after the CSMS called the token invalid: "
                    f"checks={[(c.name, c.ok) for c in case.checks]}",
                )


class DeauthorizedEventTypeTest(unittest.TestCase):
    """TC_C_16_CS and TC_C_18_CS require the transaction to end.

    StopTxOnInvalidId is true in both, and the stop points match, so the
    Deauthorized event has to be the Ended one. An Updated event with the same
    triggerReason and a transaction left running passes today.
    """

    def test_an_updated_deauthorized_event_does_not_pass(self) -> None:
        result = run_with(["TC_C_16_CS", "TC_C_18_CS"], UpdatedDeauthorizedStation)
        for case in result.cases:
            with self.subTest(case=case.case.id):
                self.assertEqual(
                    "fail",
                    case.status,
                    f"{case.case.id} passed a station that sent an Updated Deauthorized event and left "
                    f"the transaction running: checks={[(c.name, c.ok) for c in case.checks]}",
                )


class OldRootStillListedTest(unittest.TestCase):
    """TC_B_47_CS requires the old CSMS root to still be listed after the fallback.

    The table names the hash of the configured old root. Checking that some
    serial is installed lets a station that deleted the old root pass.
    """

    def test_a_station_that_dropped_the_old_root_fails_b47(self) -> None:
        result = run_with(["TC_B_47_CS"], ForgetsOldRootStation)
        case = result.cases[0]
        self.assertEqual(
            "fail",
            case.status,
            "TC_B_47_CS passed a station that no longer lists the old CSMS root after the failed "
            f"migration: checks={[(c.name, c.ok, c.detail) for c in case.checks if not c.ok]}",
        )


class MasterPassStopsEveryTransactionTest(unittest.TestCase):
    """TC_C_49_CS stops every transaction with the master pass.

    Step 3 sends a TransactionEventRequest for EVSE 1 and 2 with stoppedReason
    MasterPass. A station that ends one of the two passes a check that only asks
    whether any stop was seen.
    """

    def test_a_station_that_stops_one_transaction_fails_c49(self) -> None:
        result = run_with(["TC_C_49_CS"], StopsOneTransactionStation)
        case = result.cases[0]
        self.assertEqual(
            "fail",
            case.status,
            "TC_C_49_CS passed a station that ended one of two transactions on the master pass: "
            f"checks={[(c.name, c.ok) for c in case.checks]}",
        )


class SecurityErrorAnswerTest(unittest.TestCase):
    """TC_B_30_CS: a CALLRESULT where the document asks for CALLERROR SecurityError fails.

    The case's second check used to look for the answer in the wrong direction and
    could never fail; this pins the behaviour to the check that can.
    """

    def test_a_callresult_instead_of_security_error_fails_b30(self) -> None:
        result = run_with(["TC_B_30_CS"], faults=("no_security_error",))
        case = result.cases[0]
        self.assertEqual("fail", case.status)
        failed = [check.name for check in case.checks if not check.ok]
        self.assertIn("GetBaseReport is answered with CALLERROR SecurityError", failed)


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


class SilentAfterResetStation(ReferenceChargePoint):
    """Reports no connector status once a reset has been handled.

    Everything a case that never takes a mark can see is the setup's own traffic.
    """

    resets = 0

    async def _on_reset(self, call):
        self.resets += 1
        return await super()._on_reset(call)

    async def status_notification(self, *args, **kwargs):
        if self.resets:
            return {}
        return await super().status_notification(*args, **kwargs)


class EveryConnectorOccupiedStation(ReferenceChargePoint):
    """Reports every connector Occupied after a reset, cable or not."""

    resets = 0

    async def _on_reset(self, call):
        self.resets += 1
        return await super()._on_reset(call)

    async def status_notification(self, evse_id, connector_id, status, **kwargs):
        if self.resets:
            status = "Occupied"
        return await super().status_notification(evse_id, connector_id, status, **kwargs)


class DeauthorizesTheAcceptedTokenStation(ReferenceChargePoint):
    """Accepts the token the CSMS accepted, then deauthorizes the transaction."""

    async def present_token(self, token, evse_id=None, connector_id=None):
        status = await super().present_token(token, evse_id, connector_id)
        key = self._key(evse_id, connector_id)
        if status == "Accepted" and self.transactions.get(key) is not None:
            await self._tx_stop(key, "Deauthorized", "DeAuthorized", charging_state="EVConnected")
        return status


class ResetStatusWindowTest(unittest.TestCase):
    """TC_B_21_CS, TC_B_22_CS and TC_B_25_CS read statuses from before the reset.

    None of them takes a mark before the ResetRequest, so the setup's own frames - the
    boot's Available, the plug-in's Occupied - satisfy a check about what the station
    reports after the reset. TC_B_22_CS goes further: its text claims the other
    connectors are reported Available, and the body only looks at connector 1.
    """

    def test_b21_does_not_pass_on_the_setup_statuses(self) -> None:
        result = run_with(["TC_B_21_CS"], SilentAfterResetStation)
        case = result.cases[0]
        self.assertEqual(
            "fail",
            case.status,
            "TC_B_21_CS passed a station that reported nothing after the reset: "
            f"checks={[(c.name, c.ok) for c in case.checks]}",
        )

    def test_b25_does_not_pass_on_the_boot_status(self) -> None:
        result = run_with(["TC_B_25_CS"], SilentAfterResetStation)
        case = result.cases[0]
        self.assertEqual(
            "fail",
            case.status,
            "TC_B_25_CS passed a station that reported nothing after the EVSE reset, on the "
            f"boot-time Available: checks={[(c.name, c.ok) for c in case.checks]}",
        )

    def test_b22_checks_the_other_connector(self) -> None:
        result = run_with(["TC_B_22_CS"], EveryConnectorOccupiedStation)
        case = result.cases[0]
        self.assertEqual(
            "fail",
            case.status,
            "TC_B_22_CS passed a station that reported the other connector Occupied, which its "
            f"own assertion text says it checks: checks={[(c.name, c.ok) for c in case.checks]}",
        )


class AcceptsInvalidOnlyStation(ReferenceChargePoint):
    """Accepts an invalid idToken but not a blocked one."""

    async def _authorize(self, key, token: str) -> str:
        status = await super()._authorize(key, token)
        if status == "Invalid":
            self.auth_state[key] = ("Accepted", token)
            return "Accepted"
        return status


class CableLockCaseTest(unittest.TestCase):
    """TC_C_05_CS is the cable-lock case: an invalid idToken, not a blocked one.

    Its body was TC_C_06_CS's body with a different label, so it presented a blocked
    token and never exercised the invalid token its table names. A station that accepts
    an invalid token passes it today.
    """

    def test_c05_fails_a_station_that_accepts_an_invalid_token(self) -> None:
        result = run_with(["TC_C_05_CS"], AcceptsInvalidOnlyStation)
        case = result.cases[0]
        self.assertEqual(
            "fail",
            case.status,
            "TC_C_05_CS passed a station that accepts an invalid idToken, because the case "
            f"never sent one: checks={[(c.name, c.ok) for c in case.checks]}",
        )


class TransactionStartCursorTest(unittest.TestCase):
    """TC_C_12_CS judges the whole window, so the setup's own events satisfy it.

    A station that starts a transaction when the cable is plugged and then deauthorizes
    the token the CSMS has just accepted passes today, because some TransactionEvent is
    in the window and Updated is accepted as well as Started.
    """

    def test_c12_does_not_pass_on_the_setup_event(self) -> None:
        result = run_with(
            ["TC_C_12_CS"],
            DeauthorizesTheAcceptedTokenStation,
            transform=lambda config: replace(
                config,
                variables={**config.variables, ("TxCtrlr", "TxStartPoint"): "EVConnected"},
            ),
        )
        case = result.cases[0]
        self.assertEqual(
            "fail",
            case.status,
            "TC_C_12_CS passed a station that deauthorized the token the CSMS accepted: "
            f"checks={[(c.name, c.ok, c.detail) for c in case.checks]}",
        )


class SlowFlushStation(ReferenceChargePoint):
    """Boots, then takes two seconds to start flushing the queue it built offline.

    Not a defect in the station: on a busy machine the reconnect, the second boot and the
    flush together take longer than the second and a half these cases used to allow. A
    case has to wait for the flush it asserts on, not for a fixed window that happens to
    be long enough on an idle machine.
    """

    async def flush_outbox(self) -> None:
        await asyncio.sleep(2.0)
        await super().flush_outbox()


class OfflineFlushWaitTest(unittest.TestCase):
    def test_a_slow_flush_is_waited_for(self) -> None:
        for case_id in ("TC_E_29_CS", "TC_E_31_CS", "TC_E_40_CS", "TC_E_43_CS", "TC_E_44_CS"):
            with self.subTest(case=case_id):
                result = run_with([case_id], SlowFlushStation)
                failed = [c for c in result.cases if c.status != "pass"]
                self.assertEqual(
                    "pass",
                    result.cases[0].status,
                    f"{case_id} has to wait for the flush it asserts on: "
                    f"{[(x.name, x.detail[:200]) for c in failed for x in c.checks if not x.ok]}",
                )


class TopOfTheLadderStation(ReferenceChargePoint):
    """A station that is at the top of its retry ladder, and boots slowly when it dials again.

    Both habits are the station's own and neither is a defect. The reconnect ladder is
    RetryBackOffWaitMinimum doubling up to RetryBackOffRepeatTimes, so a station that has
    already tried a few times - which is what it was doing while the listener was away -
    waits the longest gap its policy allows before it dials again. The boot that follows is
    bounded by the CSMS's own patience, not by the case's: cp.py holds it inside
    ``asyncio.wait_for(self.boot(...), 8.0)``, so a station that takes most of that budget
    is still behaving.

    With the policy the offline cases set, that is 9 s to dial (the top gap plus the
    ladder's first rung) and 7 s to boot: 16 s of silence a case has to sit through before
    it can read anything. The flush deadline these cases carried was 10 s, so they failed a
    station that had done nothing wrong - E_40 and E_44 did, on four checks each, and the
    events they read were the live ones that followed the reconnect.
    """

    #: How long the boot after a reconnect takes. Under cp.py's 8 s boot budget.
    boot_delay = 7.0

    def _top_gap(self) -> float:
        model = self.device_model
        wait_min = float(model.get_int("OCPPCommCtrlr", "RetryBackOffWaitMinimum", 1) or 1)
        repeat = int(model.get_int("OCPPCommCtrlr", "RetryBackOffRepeatTimes", 3) or 0)
        jitter = float(model.get_int("OCPPCommCtrlr", "RetryBackOffRandomRange", 0) or 0)
        return wait_min * (2 ** max(repeat, 0)) + jitter

    async def _reconnect_loop(self) -> None:
        await asyncio.sleep(self._top_gap())
        await super()._reconnect_loop()

    async def boot(self, reason: str = "PowerUp") -> dict:
        if self._reconnecting:
            await asyncio.sleep(self.boot_delay)
        return await super().boot(reason)


class NeverComesBackStation(ReferenceChargePoint):
    """Loses the connection and never dials the CSMS again.

    The case cannot say anything about a station that is not there, and it must not say
    three things about the fields it happened to read: the red has to name the silence.
    """

    async def _reconnect_loop(self) -> None:
        return


class OfflineSilenceDeadlineTest(unittest.TestCase):
    def test_a_station_at_the_top_of_its_ladder_is_waited_for(self) -> None:
        for case_id in ("TC_E_40_CS", "TC_E_44_CS"):
            with self.subTest(case=case_id):
                result = run_with([case_id], TopOfTheLadderStation, case_timeout=90.0)
                case = result.cases[0]
                self.assertEqual(
                    "pass",
                    case.status,
                    f"{case_id} has to wait for a station that comes back at the top of its own "
                    "retry ladder and then takes most of the boot budget: "
                    f"{[(c.name, c.detail[:160]) for c in case.checks if not c.ok]}",
                )

    def test_a_station_that_never_comes_back_fails_on_the_silence(self) -> None:
        result = run_with(["TC_E_40_CS"], NeverComesBackStation, case_timeout=90.0)
        case = result.cases[0]
        self.assertEqual("fail", case.status, "a station that never reconnects cannot be a pass")
        failed = [check.name for check in case.checks if not check.ok]
        self.assertIn(
            "the station reconnected to this CSMS after the outage",
            failed,
            f"the red has to name the silence rather than the fields: {failed}",
        )


class RefusesTheCertificateStation(ReferenceChargePoint):
    """A station that does not trust the signing certificate the CSMS offers.

    Conformant: the suite has no firmware trust store, so the certificate in its default
    request is a placeholder, and a rig supplies one its station accepts. A case that
    demands an install from a station that refused the certificate fails real hardware.
    """

    async def _on_update_firmware(self, call):
        self.firmware_status = "DownloadFailed"
        self._spawn(self._send_firmware_status())
        return {"status": "InvalidCertificate"}


class SlowFlashingStation(ReferenceChargePoint):
    """Takes a second over each firmware status, the way a station that really flashes does."""

    async def _send_firmware_status(self) -> None:
        await asyncio.sleep(1.0)
        await super()._send_firmware_status()


class SilentAfterRebootStation(ReferenceChargePoint):
    """Never reports the connector's state again once the firmware has rebooted."""

    async def _send_firmware_status(self) -> None:
        await super()._send_firmware_status()
        if self.firmware_status == "InstallRebooting":
            self._firmware_rebooted = True

    async def status_notification(self, evse_id, connector_id, status, **kwargs):
        if status == "Available" and getattr(self, "_firmware_rebooted", False):
            return {"connectorStatus": status}
        return await super().status_notification(evse_id, connector_id, status, **kwargs)


class FirmwareCaseTest(unittest.TestCase):
    """The firmware deadline is minutes on a rig; these tests give it seconds."""

    def setUp(self) -> None:
        patcher = mock.patch.object(l_firmware, "FIRMWARE_DEADLINE", 8.0)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_station_that_refuses_the_certificate_is_not_failed(self) -> None:
        result = run_with(["TC_L_01_CS"], RefusesTheCertificateStation)
        case = result.cases[0]
        self.assertEqual(
            "pass",
            case.status,
            f"a station that refuses a placeholder certificate is conformant: "
            f"{[(x.name, x.detail[:200]) for x in case.checks if not x.ok]}",
        )

    def test_a_slow_flash_is_waited_for(self) -> None:
        result = run_with(["TC_L_01_CS"], SlowFlashingStation)
        case = result.cases[0]
        self.assertEqual(
            "pass",
            case.status,
            f"a station that flashes for five seconds has to be waited for: "
            f"{[(x.name, x.detail[:200]) for x in case.checks if not x.ok]}",
        )

    def test_a_station_silent_after_the_reboot_fails_l01(self) -> None:
        result = run_with(["TC_L_01_CS"], SilentAfterRebootStation)
        case = result.cases[0]
        self.assertEqual(
            "fail",
            case.status,
            "the boot's own Available is not the report L01 asks for; a station that never "
            "reports the connector back after the firmware reboot has to fail",
        )


class OmitsTheStatusStation(ReferenceChargePoint):
    """Lists the certificates but leaves out GetInstalledCertificateIdsResponse.status."""

    async def _on_get_installed_certificate_ids(self, call):
        response = await super()._on_get_installed_certificate_ids(call)
        response.pop("status", None)
        return response


class StoresTheRefusedRootStation(ReferenceChargePoint):
    """Refuses a certificate and installs it anyway."""

    async def _on_install_certificate(self, call):
        response = await super()._on_install_certificate(call)
        if response.get("status") == "Rejected":
            certificate = x509.first_certificate(call.payload.get("certificate") or "")
            if certificate is not None:
                self.installed.setdefault("CSMSRootCertificate", []).append(certificate)
        return response


class AcceptsWithoutListingStation(ReferenceChargePoint):
    """Accepts a manufacturer root and never lists it."""

    async def _on_get_installed_certificate_ids(self, call):
        response = await super()._on_get_installed_certificate_ids(call)
        response.pop("certificateHashDataChain", None)
        return response


class CertificateCaseTest(unittest.TestCase):
    def test_m20_fails_a_station_that_never_lists_the_certificate(self) -> None:
        result = run_with(["TC_M_20_CS"], AcceptsWithoutListingStation)
        case = result.cases[0]
        self.assertEqual(
            "fail",
            case.status,
            "a station that lists nothing has to fail a check, not raise StopIteration",
        )
        self.assertIn("the installed certificate is listed before the delete",
                      [x.name for x in case.checks if not x.ok])

    def test_m12_fails_a_listing_without_a_status(self) -> None:
        result = run_with(["TC_M_12_CS"], OmitsTheStatusStation)
        case = result.cases[0]
        self.assertEqual(
            "fail",
            case.status,
            "GetInstalledCertificateIdsResponse requires status; a missing one is not Accepted",
        )

    def test_m09_fails_a_station_that_stores_the_refused_root(self) -> None:
        result = run_with(["TC_M_09_CS"], StoresTheRefusedRootStation)
        case = result.cases[0]
        self.assertEqual(
            "fail",
            case.status,
            f"the refused certificate must not end up installed: "
            f"{[(x.name, x.detail[:200]) for x in case.checks if not x.ok]}",
        )


class _NoProfileDeclaration:
    """A station configuration that does not declare which security profiles it supports."""

    def __init__(self, inner):
        object.__setattr__(self, "_inner", inner)

    def __getattr__(self, name):
        if name == "supported_security_profiles":
            raise AttributeError(name)
        return getattr(object.__getattribute__(self, "_inner"), name)

    def __setattr__(self, name, value):
        setattr(object.__getattribute__(self, "_inner"), name, value)


class UndeclaredProfilesStation(ReferenceChargePoint):
    """A station whose configuration says nothing about security profiles, as a rig's may not."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.cfg = _NoProfileDeclaration(self.cfg)


class ApplicabilityTest(unittest.TestCase):
    def test_m18_does_not_skip_a_station_that_declares_no_profiles(self) -> None:
        result = run_with(["TC_M_18_CS"], UndeclaredProfilesStation, part6_edition=4)
        case = result.cases[0]
        self.assertNotEqual(
            "skip",
            case.status,
            "an undeclared capability is not a declaration of security profile 1 only",
        )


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


class DiesAfterTheBootStation(ReferenceChargePoint):
    """Connects, boots, and then drops the socket and never comes back.

    A station that dies mid-run has not been tested: whatever the case managed to check
    before it vanished is a lower bound. A run that reports PASS over it is reporting on a
    station that was not there.
    """

    async def boot(self, reason: str = "PowerUp"):
        response = await super().boot(reason)
        # The socket is gone and the station will not dial again: this is what a station
        # that died looks like from the CSMS side.
        self._closing = True
        self._online.clear()
        if self.peer is not None:
            await self.peer.close()
        return response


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


class LosesTheStartedEventStation(ReferenceChargePoint):
    """Runs the transaction offline and queues everything except the Started event.

    The case knows what the outage was: the cable went in, the token was presented and the
    transfer started while the connection was down. A station that queues one unrelated frame
    and drops the Started event has not shown that it queued the transaction.
    """

    async def _tx_event(self, transaction, event_type, trigger_reason, **kwargs):
        if event_type == "Started" and not self.online:
            return {}
        return await super()._tx_event(transaction, event_type, trigger_reason, **kwargs)


class OfflineQueueContentTest(unittest.TestCase):
    def test_c16_fails_a_station_that_queues_anything_but_the_transaction(self) -> None:
        result = run_with(["TC_C_16_CS"], LosesTheStartedEventStation)
        case = result.cases[0]
        self.assertEqual(
            "fail",
            case.status,
            "the offline transaction's Started event is the evidence the queue holds it; a case "
            "that accepts any marked frame has not distinguished a queue from a stray one: "
            f"{[(x.name, x.detail[:200]) for x in case.checks if not x.ok]}",
        )


class PreinstalledManufacturerRootStation(ReferenceChargePoint):
    """A station that already carries a manufacturer root when the run reaches it.

    A run against a real station is one station for the whole suite: the cases that install
    a manufacturer root leave it behind unless they remove it, and M19 asks the same type
    for NotFound. A station that has run M02 before M19 is the ordinary case, not the
    exceptional one.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        root = x509.first_certificate((CERT_DIR / "root-ca-2.pem").read_text(encoding="utf-8"))
        if root is not None:
            self.installed.setdefault("ManufacturerRootCertificate", []).append(root)


class SharedStationTest(unittest.TestCase):
    def test_m19_passes_a_station_that_already_has_a_manufacturer_root(self) -> None:
        result = run_with(["TC_M_19_CS"], PreinstalledManufacturerRootStation)
        case = result.cases[0]
        self.assertEqual(
            "pass",
            case.status,
            "M19 has to establish its own precondition - nothing installed of that type - "
            f"instead of assuming the station is fresh: "
            f"{[(x.name, x.detail[:200]) for x in case.checks if not x.ok]}",
        )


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
        self.assertEqual("fail", result.verdict, f"a run that lost its station cannot be a pass: {statuses}")
        self.assertTrue(result.station_lost, f"the run records that the station went away: {statuses}")
        unrun = [case for case in result.cases if "did not come back" in (case.error or "")]
        self.assertTrue(unrun, f"the cases the station was not there for say so: {statuses}")
        self.assertTrue(
            all(case.status == "error" for case in unrun),
            f"a case the station was not there for is an error, not a skip: {[(c.case.id, c.status) for c in unrun]}",
        )


class KeepsChargingAfterInvalidStation(ReferenceChargePoint):
    """Keeps the transaction running after the CSMS calls its cached token invalid.

    TC_C_15_CS's table (Table 67) does not ask the station to suspend: its step 2 forbids the
    SuspendedEVSE state in the flushed batch, and its post-scenario validation is only that at
    most MaxEnergyOnInvalidId is delivered. The case required the suspend instead, so it failed
    a station that did what its own table says - a false failure, the mirror of the false passes
    this file is named for.
    """

    async def _suspend_after_invalid(self, key) -> None:
        return


class C15TableTest(unittest.TestCase):
    def test_c15_passes_a_station_that_keeps_charging_after_the_invalid_id(self) -> None:
        result = run_with(["TC_C_15_CS"], KeepsChargingAfterInvalidStation)
        case = result.cases[0]
        self.assertEqual(
            "pass",
            case.status,
            "TC_C_15_CS's table forbids SuspendedEVSE in the flushed batch and never asks for a "
            f"suspend: {[(x.name, x.detail[:200]) for x in case.checks if not x.ok]}",
        )

    def test_c15_fails_a_station_that_flushes_its_queue_unmarked(self) -> None:
        result = run_with(["TC_C_15_CS"], faults=("offline_batch_not_marked_offline",))
        case = result.cases[0]
        self.assertEqual("fail", case.status)
        self.assertIn(
            "C15: the queued events are marked offline",
            [check.name for check in case.checks if not check.ok],
        )


class ReportsDataItDoesNotHoldStation(ReferenceChargePoint):
    """Answers a CustomerInformation request with a record it does not hold.

    TC_N_28_CS is "Accepted + no data", and Table 222's post-scenario validation is that a
    message is sent indicating no data was found. The case checked only that tbc was not true,
    so this station passed it while reporting customer data it never had.
    """

    def _customer_record(self, token: str | None) -> str:
        return f"{token}: 1 transaction(s), 12.5 kWh"


class N28NoDataTest(unittest.TestCase):
    def test_n28_fails_a_station_that_reports_data_it_does_not_hold(self) -> None:
        result = run_with(["TC_N_28_CS"], ReportsDataItDoesNotHoldStation)
        case = result.cases[0]
        self.assertEqual(
            "fail",
            case.status,
            "Table 222 asks for a message that says no data was found: "
            f"{[(x.name, x.detail[:200]) for x in case.checks if not x.ok]}",
        )
        self.assertIn(
            "NotifyCustomerInformationRequest carries no data",
            [check.name for check in case.checks if not check.ok],
        )


class ShipsItsOwnManufacturerRootStation(ReferenceChargePoint):
    """Holds a manufacturer root it was shipped with, as a real station does.

    TC_M_19_CS needs the ManufacturerRootCertificate type to hold nothing. The case used to
    delete every manufacturer root it found to get there, which on a real station removes the
    root it validates manufacturer certificates against, permanently and with nothing putting
    it back.
    """

    def __init__(self, config=None, faults=None) -> None:
        super().__init__(config, faults)
        from ocppconform import tls, x509

        shipped = x509.first_certificate((tls.CERT_DIR / "root-ca-1.pem").read_text(encoding="utf-8"))
        self.installed.setdefault("ManufacturerRootCertificate", []).append(shipped)


class M19KeepsTheStationsRootTest(unittest.TestCase):
    def test_m19_skips_instead_of_deleting_the_stations_own_root(self) -> None:
        result = run_with(["TC_M_19_CS"], ShipsItsOwnManufacturerRootStation)
        case = result.cases[0]
        self.assertEqual(
            "skip",
            case.status,
            "the case must not delete a manufacturer root the station was shipped with: "
            f"status={case.status} error={case.error} "
            f"checks={[(x.name, x.detail[:120]) for x in case.checks]}",
        )


if __name__ == "__main__":
    unittest.main()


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


class OmitsTheReadingContextStation(ReferenceChargePoint):
    """Sends its transaction events' sampled values with no ``context``.

    ``MeterValuesRequest.json`` declares ReadingContextEnumType with
    ``"default": "Sample.Periodic"``, so a sampled value that leaves the field out is a periodic
    reading. That makes the message conformant, and it also means the suite must read the default
    rather than the field: the J block used to read ``get("context")`` raw. The clock-aligned
    MeterValuesRequest keeps its context, so the only thing this station changes is the periodic
    values that travel on the transaction events.
    """

    async def _call(self, action: str, payload: dict, *, queue_when_offline: bool = True) -> dict:
        if action == "TransactionEvent":
            for meter in payload.get("meterValue") or []:
                for value in meter.get("sampledValue") or []:
                    value.pop("context", None)
        return await super()._call(action, payload, queue_when_offline=queue_when_offline)


class ReadingContextDefaultTest(unittest.TestCase):
    def test_j09_passes_a_station_that_leaves_the_context_out(self) -> None:
        result = run_with(["TC_J_09_CS"], OmitsTheReadingContextStation)
        case = result.cases[0]
        self.assertEqual(
            "pass",
            case.status,
            "an omitted context is Sample.Periodic per the schema's default, so the periodic "
            f"values this station sends are the ones the case asks for: "
            f"{[(x.name, x.detail[:200]) for x in case.checks if not x.ok]}",
        )

    def test_j06_fails_a_station_that_leaves_the_context_out(self) -> None:
        result = run_with(
            ["TC_J_06_CS"], OmitsTheReadingContextStation, faults=("periodic_values_without_measurands",)
        )
        case = result.cases[0]
        self.assertEqual(
            "fail",
            case.status,
            "with no context the periodic values this station sends are Sample.Periodic by the "
            "schema's default; a case that read the field raw saw None and passed them: "
            f"{[(x.name, x.detail[:200]) for x in case.checks if x.ok]}",
        )
        self.assertIn(
            "no TransactionEventRequest carries a Sample.Periodic meter value",
            [x.name for x in case.failed_checks],
            "the periodic values are the check that has to catch this station, not a side effect",
        )

    def test_j07_still_fails_a_station_that_leaves_the_context_out(self) -> None:
        result = run_with(["TC_J_07_CS"], OmitsTheReadingContextStation)
        case = result.cases[0]
        self.assertEqual(
            "fail",
            case.status,
            "the default is Sample.Periodic, which is not the Transaction.Begin context the "
            "Started event must carry: the default must not excuse a missing context",
        )


class NamesTheEvseAtStartedStation(ReferenceChargePoint):
    """Always knows its EVSE at Started and puts the Transaction.Begin values there.

    Both editions of TC_J_08_CS validate those values on a later event than Started (Edition 3 on
    the Updated event, Edition 4 on the first request carrying an evse), so a station that names
    the EVSE at Started is not in this case's scenario. The case passed it while it read the
    Started event, which is what made it a copy of TC_J_07_CS.
    """

    async def _maybe_start(self, key, **kwargs):
        if self.cfg.tx_start_evse_unknown:
            self.cfg = replace(self.cfg, tx_start_evse_unknown=False)
        return await super()._maybe_start(key, **kwargs)


class EvseNotKnownCaseTest(unittest.TestCase):
    def test_j08_fails_a_station_that_names_the_evse_at_started(self) -> None:
        result = run_with(["TC_J_08_CS"], NamesTheEvseAtStartedStation)
        case = result.cases[0]
        self.assertEqual(
            "fail",
            case.status,
            "the case validates the event that names the EVSE, so a station that names it at "
            "Started and never sends that event has not shown the behaviour the case is about: "
            f"{[(x.name, x.detail[:200]) for x in case.checks if x.ok]}",
        )


class ClockAlignedOnTheTransactionStation(ReferenceChargePoint):
    """Reports its clock-aligned values on the transaction, not on a MeterValuesRequest.

    TC_J_02_CS's scenario gives the station both paths: steps 1-2 are a MeterValuesRequest, steps
    3-4 a TransactionEventRequest with triggerReason MeterValueClock, and both editions keep both
    sets of tool validations. The case accepted only the first, so a station that took the second
    failed a case the document lets it pass.
    """

    async def _aligned_loop(self, interval: int) -> None:
        self.cfg = replace(self.cfg, clock_aligned_on_transaction_event=True)
        await super()._aligned_loop(interval)


class ClockAlignedPathTest(unittest.TestCase):
    def test_j02_passes_a_station_that_reports_the_values_on_the_transaction(self) -> None:
        result = run_with(["TC_J_02_CS"], ClockAlignedOnTheTransactionStation)
        case = result.cases[0]
        self.assertEqual(
            "pass",
            case.status,
            "the document allows the clock-aligned values on a MeterValueClock transaction event, "
            f"which is the path this station takes: {[(x.name, x.detail[:200]) for x in case.checks if not x.ok]}",
        )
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
