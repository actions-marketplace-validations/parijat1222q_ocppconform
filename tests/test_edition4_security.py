"""Block A's Edition 4 assertions are made, and each case passes under Edition 4.

A case whose Edition 4 assertion is not written is skipped by the runner, so a test that
only asserted "pass" would pass over a skip. Each test names the check Edition 4 added,
which is what fails before the assertion is written.
"""

from __future__ import annotations

import unittest


def run_with_station(case_id: str, station, edition: int):
    """Run one case against a station that answers differently from the reference one."""
    import asyncio

    from ocppconform.cases import find
    from ocppconform.runner import SuiteRunner

    class Runner(SuiteRunner):
        cp_class = station

    return asyncio.run(Runner(case_timeout=40, part6_edition=edition).run(find([case_id])))


from ocppconform.cp import ReferenceChargePoint


class RejectsTheNetworkProfileStation(ReferenceChargePoint):
    """A station that turns the new network profile down instead of storing it.

    Errata 2026-11 6.2.1: "If the Charging Station responds with a SetNetworkProfileResponse with
    status Rejected, then step 3/4 will not be executed." The note exists because some stations
    answer this way, so the case has to say what happens then rather than only accept Accepted.
    """

    async def _on_set_network_profile(self, call):
        return {"status": "Rejected"}

    def _check_network_priority(self, value):
        # Having turned the profile down, this station has no reason to refuse the priority that
        # points at it: the erratum is what says steps 3 and 4 are not executed at all.
        return None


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


    def test_a05_edition4_refuses_all_five_certificate_kinds(self) -> None:
        self.assert_passes(
            "TC_A_05_CS",
            4,
            "A05: a certificate with a expired is refused",
            "A05: a certificate with a future validity date is refused",
            "A05: a certificate with a not signed by the installed root is refused",
            "A05: a certificate with a CommonName that is not the FQDN is refused",
            "A05: a certificate with a wildcard CommonName matching the FQDN is refused",
            "A05: each of the five refusals is reported with InvalidCsmsCertificate",
        )


class MigratedRootEditionTest(unittest.TestCase):
    """TC_B_50_CS stops asking about the old CSMS root under Edition 4.

    Edition 4 deleted steps 10-11 and the AS-2 AdditionalRootCertificateCheck prerequisite, so
    the document no longer asks whether the old root is still listed. The case keeps the check
    under Edition 3, where it is required, and drops it under Edition 4, where asserting it
    would fail a station that follows the text it is tested against.

    Proof, in both directions: the fault that keeps the old root still trips the check under
    Edition 3, and passes under Edition 4 because there is no longer a check to trip.
    """

    def test_the_old_root_check_survives_edition3_and_goes_under_edition4(self) -> None:
        import asyncio

        from ocppconform.cases import all_cases
        from ocppconform.faults import build
        from ocppconform.runner import SuiteRunner

        case = next(case for case in all_cases() if case.id == "TC_B_50_CS")
        for edition, expect_fault_status in ((3, "fail"), (4, "pass")):
            with self.subTest(edition=edition):
                clean = asyncio.run(
                    SuiteRunner(case_timeout=60, part6_edition=edition).run_case(case)
                )
                self.assertEqual("pass", clean.status, [c.name for c in clean.checks if not c.ok])
                faulted = asyncio.run(
                    SuiteRunner(
                        case_timeout=60, part6_edition=edition, faults=build([case.fault.name])
                    ).run_case(case)
                )
                self.assertEqual(expect_fault_status, faulted.status)


class RejectedBootDisconnectTest(unittest.TestCase):
    """TC_B_30_CS accepts a station that disconnects after a Rejected boot under Edition 4.

    Edition 4's note reads "The Test System will only send this request if the Charging Station
    does not disconnect", and the keep-the-connection-open prerequisite is deleted, so the
    request is the test system's choice and a station that drops the connection is conformant.
    Under Edition 3 the CALLERROR SecurityError is still required.

    The station switch rejected_boot_disconnects makes the reference station drop the connection
    instead of answering. Edition 3: the case fails. Edition 4: it passes. A station that
    answers normally under Edition 4 still fails, because the fault that suppresses the
    SecurityError is unchanged.
    """

    def test_the_relaxation_is_edition4_only_and_does_not_excuse_a_normal_answer(self) -> None:
        import asyncio

        from ocppconform.cases import all_cases
        from ocppconform.faults import Faults, build
        from ocppconform.runner import SuiteRunner

        case = next(case for case in all_cases() if case.id == "TC_B_30_CS")
        for edition, expected in ((3, "fail"), (4, "pass")):
            with self.subTest(edition=edition, station="disconnects"):
                result = asyncio.run(
                    SuiteRunner(
                        case_timeout=60,
                        part6_edition=edition,
                        faults=Faults(frozenset({"rejected_boot_disconnects"})),
                    ).run_case(case)
                )
                self.assertEqual(expected, result.status)
        for edition in (3, 4):
            with self.subTest(edition=edition, station="answers normally"):
                result = asyncio.run(
                    SuiteRunner(
                        case_timeout=60, part6_edition=edition, faults=build([case.fault.name])
                    ).run_case(case)
                )
                self.assertEqual("fail", result.status)

class RejectedNetworkProfileTest(unittest.TestCase):
    def test_a20_accepts_a_station_that_rejects_the_profile(self) -> None:
        result = run_with_station("TC_A_20_CS", RejectsTheNetworkProfileStation, 4)
        case = result.cases[0]
        self.assertEqual(
            "pass",
            case.status,
            "the errata says a rejected profile ends the case at step 2; the case demanded an "
            f"Accepted answer and failed the station: {[(x.name, x.detail[:200]) for x in case.checks if not x.ok]}",
        )
