"""Block M's Edition 4 assertions are made, and each case passes under Edition 4.

A case whose Edition 4 assertion is not written is skipped by the runner, so a test that
only asserted "pass" would pass over a skip. Each test names the check Edition 4 added,
which is what fails before the assertion is written.
"""

from __future__ import annotations

import asyncio
import unittest


class Edition4CertificateTest(unittest.TestCase):
    def run_case(self, case_id: str, edition: int):
        from ocppconform.cases import all_cases
        from ocppconform.runner import SuiteRunner

        case = next(case for case in all_cases() if case.id == case_id)
        runner = SuiteRunner(case_timeout=60, part6_edition=edition)
        return asyncio.run(runner.run_case(case))

    def assert_passes(self, case_id: str, edition: int, *checks: str):
        result = self.run_case(case_id, edition)
        names = [check.name for check in result.checks]
        for name in checks:
            self.assertIn(name, names, f"{case_id} under Edition {edition}")
        self.assertEqual("pass", result.status, [c.name for c in result.failed_checks])

    def test_m07_edition4_accepts_notfound_from_get_installed(self) -> None:
        self.assert_passes(
            "TC_M_07_CS",
            4,
            "M07: GetInstalledCertificateIds answers NotFound, or Accepted without the refused root",
        )

    def test_m18_edition4_applies_its_prerequisites(self) -> None:
        # Edition 4 makes this case applicable only to a station supporting security profile 2
        # or 3; the reference station supports all three, so it runs rather than skipping.
        self.assert_passes(
            "TC_M_18_CS",
            4,
            "the chain contains both a CSMSRootCertificate and a ManufacturerRootCertificate entry",
        )
