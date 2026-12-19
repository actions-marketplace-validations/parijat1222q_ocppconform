"""Block A's Edition 4 assertions are made, and each case passes under Edition 4.

A case whose Edition 4 assertion is not written is skipped by the runner, so a test that
only asserted "pass" would pass over a skip. Each test names the check Edition 4 added,
which is what fails before the assertion is written.
"""

from __future__ import annotations

import unittest


class Edition4SecurityTest(unittest.TestCase):
    def run_case(self, case_id: str, edition: int):
        import asyncio

        from ocppconform.cases import all_cases
        from ocppconform.runner import SuiteRunner

        case = next(case for case in all_cases() if case.id == case_id)
        runner = SuiteRunner(case_timeout=40, part6_edition=edition)
        return asyncio.run(runner.run_case(case))

    def assert_passes(self, case_id: str, edition: int, *checks: str):
        result = self.run_case(case_id, edition)
        names = [check.name for check in result.checks]
        for name in checks:
            self.assertIn(name, names, f"{case_id} under Edition {edition}")
        self.assertEqual("pass", result.status, [c.name for c in result.failed_checks])

    def test_a01_edition4_asserts_the_password_is_sent_exactly_as_configured(self) -> None:
        self.assert_passes(
            "TC_A_01_CS",
            4,
            "A01: BasicAuthPassword is sent exactly as configured, case included",
        )

    def test_a07_passes_under_edition4_because_edition4_adds_no_assertion(self) -> None:
        # The classification calls this case STATION, but the two editions' blocks are
        # identical apart from the OCTT-to-Test-System rename, so there is no Edition 4
        # check to name. Under Edition 4 the case used to be skipped for that reason.
        self.assert_passes(
            "TC_A_07_CS",
            4,
            "the client certificate is inside its validity window",
        )

    def test_a20_edition4_accepts_a_rejected_new_slot(self) -> None:
        self.assert_passes(
            "TC_A_20_CS",
            4,
            "A20: SetNetworkProfileResponse.status is Accepted or Rejected",
            "SetVariablesResponse.attributeStatus is Rejected for the new priority",
        )

    def test_a23_edition4_answers_every_accepted_csr(self) -> None:
        self.assert_passes(
            "TC_A_23_CS",
            4,
            "A23: every CertificateSignedResponse status is Accepted or Rejected",
            "A23: at least one CertificateSignedResponse is Accepted",
        )

    def test_a19_edition4_refuses_the_downgrade_and_reconnects_on_profile_two(self) -> None:
        self.assert_passes(
            "TC_A_19_CS",
            4,
            "A19: the station does not reconnect using security profile 1",
            "A19: the station reconnects once security profile 2 is served again",
        )
