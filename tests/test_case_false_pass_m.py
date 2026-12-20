"""Block M: the certificate cases against a station that keeps, forgets or ships its own roots.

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


class ApplicabilityTest(unittest.TestCase):
    def test_m18_does_not_skip_a_station_that_declares_no_profiles(self) -> None:
        result = run_with(["TC_M_18_CS"], UndeclaredProfilesStation, part6_edition=4)
        case = result.cases[0]
        self.assertNotEqual(
            "skip",
            case.status,
            "an undeclared capability is not a declaration of security profile 1 only",
        )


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
