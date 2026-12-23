"""Block C: the authorization cases against the answers a real station gives.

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


class FastLadderStation(TopOfTheLadderStation):
    """The same station, with its ladder and its boot scaled down to fractions of a second.

    What the case asserts is that it waits for a station which comes back at the top of its
    own retry ladder and then takes most of the boot budget before it answers. The length of
    that ladder is the case's policy, not the subject: the station still climbs the whole
    ladder and still spends its boot delay, scaled, so the assertion is unchanged and the
    test stops costing the wall-clock length of the policy. The case's silence budget is
    computed from the same policy and stays in the seconds, so the case still waits longer
    than the station takes - which is the thing being proven.
    """

    ladder_scale = 0.05
    boot_delay = 0.35


class OfflineSilenceDeadlineTest(unittest.TestCase):
    def test_a_station_at_the_top_of_its_ladder_is_waited_for(self) -> None:
        for case_id in ("TC_E_40_CS", "TC_E_44_CS"):
            with self.subTest(case=case_id):
                result = run_with([case_id], FastLadderStation, case_timeout=30.0)
                case = result.cases[0]
                self.assertEqual(
                    "pass",
                    case.status,
                    f"{case_id} has to wait for a station that comes back at the top of its own "
                    "retry ladder and then takes most of the boot budget: "
                    f"{[(c.name, c.detail[:160]) for c in case.checks if not c.ok]}",
                )

    def test_a_station_that_never_comes_back_fails_on_the_silence(self) -> None:
        result = run_with(["TC_E_40_CS"], NeverComesBackStation, case_timeout=60.0)
        case = result.cases[0]
        self.assertEqual("fail", case.status, "a station that never reconnects cannot be a pass")
        failed = [check.name for check in case.checks if not check.ok]
        self.assertIn(
            "the station reconnected to this CSMS after the outage",
            failed,
            f"the red has to name the silence rather than the fields: {failed}",
        )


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


class C15TableTest(unittest.TestCase):
    def test_c15_passes_a_station_that_keeps_charging_after_the_invalid_id(self) -> None:
        result = run_with(["TC_C_15_CS"], KeepsChargingAfterInvalidStation)
        case = result.cases[0]
        # The cap check cannot be measured when the station reports no register, and the case
        # notes that rather than skipping: the other checks do not depend on it, and a skip
        # would swallow a station fault the case exists to catch.
        self.assertEqual(
            "pass",
            case.status,
            "TC_C_15_CS's table forbids SuspendedEVSE in the flushed batch and never asks for a "
            f"suspend: {[(x.name, x.detail[:200]) for x in case.checks if not x.ok]}",
        )
        self.assertTrue(
            any(
                check.name.startswith("note: the energy cap could not be measured")
                for check in case.checks
            ),
            f"the case does not say why the cap went unmeasured: {[c.name for c in case.checks]}",
        )

    def test_c15_fails_a_station_that_flushes_its_queue_unmarked(self) -> None:
        result = run_with(["TC_C_15_CS"], faults=("offline_batch_not_marked_offline",))
        case = result.cases[0]
        self.assertEqual("fail", case.status)
        self.assertIn(
            "C15: the queued events are marked offline",
            [check.name for check in case.checks if not check.ok],
        )


class QueuesNothingStation(ReferenceChargePoint):
    """Loses the transaction events it queued while offline instead of flushing them.

    TC_C_16_CS plugs in, presents a token and starts a transfer during the outage, so a station
    that queued nothing has not done what the scenario asks. Before this check the case could
    not say so: the batch was defined by the offline mark, so an empty queue and a queue that
    was flushed without the mark produced the same failure.
    """

    async def flush_outbox(self) -> None:
        self._drop_queued(lambda item: item.action == "TransactionEvent")
        await super().flush_outbox()


class OfflineBatchTest(unittest.TestCase):
    def test_c16_fails_a_station_that_queues_nothing(self) -> None:
        result = run_with(["TC_C_16_CS"], QueuesNothingStation)
        failed = [check.name for check in result.cases[0].checks if not check.ok]
        self.assertIn("C16: the station queued the events its offline transaction produced", failed)
        self.assertNotIn(
            "C16: the queued events are marked offline",
            failed,
            "an empty batch is not a batch of unmarked events, and the two failures must differ",
        )

    def test_c15_fails_a_station_that_flushes_its_queue_unmarked(self) -> None:
        result = run_with(["TC_C_15_CS"], faults=("offline_batch_not_marked_offline",))
        failed = [check.name for check in result.cases[0].checks if not check.ok]
        self.assertIn("C15: the queued events are marked offline", failed)
        self.assertNotIn(
            "C15: the station queued the events its offline transaction produced",
            failed,
            "the batch was not empty; it was unmarked",
        )
