"""The reset, security, firmware, monitoring and meter-value cases' station behaviours.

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


class AnswersInvalidStation(ReferenceChargePoint):
    """Answers a CustomerInformation request it cannot process with status Invalid.

    N09.FR.03 names Rejected, and Table 380, which documents this scenario from the CSMS side,
    has the station answer Rejected. TC_N_29_CS asserted Invalid, so this station passed a case
    it should have failed - the station's own code said so too: the comment named N09.FR.03 and
    the line below it returned Invalid.
    """

    async def _report_customer_information(self, call) -> dict:
        response = await super()._report_customer_information(call)
        if response.get("status") == "Rejected":
            return {"status": "Invalid"}
        return response


class N29RejectedStatusTest(unittest.TestCase):
    def test_n29_fails_a_station_that_answers_invalid(self) -> None:
        result = run_with(["TC_N_29_CS"], AnswersInvalidStation, part6_edition=4)
        case = result.cases[0]
        self.assertEqual(
            "fail",
            case.status,
            "N09.FR.03 names status Rejected, not Invalid: "
            f"{[(x.name, x.detail[:200]) for x in case.checks if not x.ok]}",
        )
        self.assertIn(
            "CustomerInformationResponse status is Rejected",
            [check.name for check in case.checks if not check.ok],
        )


class AnswersNotFoundStation(ReferenceChargePoint):
    """Answers NotFound when asked to delete the certificate it is connected with.

    M04.FR.06 names one status for that scenario: "Charging Station SHALL respond with
    DeleteCertificateReponse with status = Failed." TC_M_23_CS accepted NotFound as well,
    which is what the reference station answered, so the case and the station agreed on a
    status the requirement does not name and nothing failed.
    """

    async def _on_delete_certificate(self, call) -> dict:
        response = await super()._on_delete_certificate(call)
        if response.get("status") == "Failed":
            return {"status": "NotFound"}
        return response


class M23FailedStatusTest(unittest.TestCase):
    def test_m23_fails_a_station_that_answers_not_found(self) -> None:
        result = run_with(["TC_M_23_CS"], AnswersNotFoundStation, part6_edition=4)
        case = result.cases[0]
        self.assertEqual(
            "fail",
            case.status,
            "M04.FR.06 names status Failed for this scenario: "
            f"{[(x.name, x.detail[:200]) for x in case.checks if not x.ok]}",
        )
        self.assertIn(
            "DeleteCertificateResponse status is Failed",
            [check.name for check in case.checks if not check.ok],
        )
