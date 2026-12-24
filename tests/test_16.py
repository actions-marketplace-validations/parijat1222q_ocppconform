"""The OCPP 1.6J side: the cases run, their faults are caught, and coverage counts them."""

from __future__ import annotations

from ocppconform.ports import free_port

import asyncio
import os
import unittest

from ocppconform import coverage16
from ocppconform.faults import build
from ocppconform.runner16 import register_all, run_case16


class ScopedRunTest(unittest.TestCase):
    """A --case filter on a 1.6 run must run exactly the ids it names."""

    def test_a_scoped_run_runs_only_the_requested_ids(self) -> None:
        import json
        import os
        import json
        import json
        import subprocess
        import sys
        import tempfile
        from pathlib import Path as _Path

        root = _Path(__file__).resolve().parents[1]
        out = _Path(tempfile.mkdtemp())
        env = dict(os.environ, PYTHONPATH=str(root / "src"))
        completed = subprocess.run(
            [sys.executable, "-m", "ocppconform", "run", "--protocol", "1.6", "--quiet",
             "--out", str(out), "--case", "TC_019_CS"],
            cwd=root, env=env, capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        report = json.loads((out / "suite.json").read_text())
        self.assertEqual([case["id"] for case in report["cases"]], ["TC_019_CS"])

    def test_external_mode_never_falls_back_to_the_suites_own_station(self) -> None:
        """A 1.6 run pointed at a station must not quietly test the suite's own one.

        The run listens for the station that was promised. Nothing dials in here, so the run
        stops before it drives the sweep: every case is reported as an error naming the missing
        station - not a skip, which would say the case does not apply - and the report says the
        mode was external, which is the difference between "we could not check this" and "we
        checked our own station and it passed".
        """
        import json
        import subprocess
        import sys
        import tempfile
        from pathlib import Path as _Path

        root = _Path(__file__).resolve().parents[1]
        out = _Path(tempfile.mkdtemp())
        env = dict(os.environ, PYTHONPATH=str(root / "src"))
        completed = subprocess.run(
            [sys.executable, "-m", "ocppconform", "run", "--protocol", "1.6", "--quiet",
             "--out", str(out), "--case", "TC_019_CS", "--wait", "2",
             "--external", f"ws://127.0.0.1:{free_port()}/CP001"],
            cwd=root, env=env, capture_output=True, text=True, timeout=120,
        )
        self.assertIn("mode: external", completed.stdout, completed.stderr)
        report = json.loads((out / "suite.json").read_text())
        case = report["cases"][0]
        self.assertEqual(case["status"], "error", case)
        # The station was not there to be asked, and the run says so once rather than running
        # a hundred cases into a CSMS nobody is connected to.
        self.assertIn("never dialled in", case["error"], case["error"])
        # A run like this is not evidence about a station: the verdict refuses to call it a pass.
        self.assertEqual(report["verdict"], "untrusted", report["verdict"])
        self.assertEqual(report["summary"]["total"], 1)


class SecurityExtensionSchemaTest(unittest.IsolatedAsyncioTestCase):
    """The five security-extension cases are checked against schemas, and they pass clean.

    The 1.6 schema store is the base 1.6J document, which does not define GetLog,
    LogStatusNotification, InstallCertificate, GetInstalledCertificateIds, DeleteCertificate or
    CertificateSigned. Without those schemas the schema check failed all five cases for a message
    the document does not name, and the slow 1.6 job - the only place the whole sweep runs - was
    red for it. The schemas are in the store now, and this pins that the cases pass clean.
    """

    async def test_the_security_extension_cases_pass_their_schema_checks(self) -> None:
        from ocppconform.runner16 import register_all, run_case16

        wanted = {"TC_074_CS", "TC_075_1_CS", "TC_075_2_CS", "TC_076_CS", "TC_079_CS"}
        cases = [case for case in register_all() if case.id in wanted]
        self.assertEqual(len(cases), 5, "the five security-extension cases")
        for case in cases:
            result = await run_case16(case, case_timeout=30)
            self.assertEqual(result.status, "pass", f"{case.id} failed on {[c.name for c in result.checks if not c.ok]}")


class Cases16Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cases = register_all()

    def test_registry_is_not_empty_and_every_case_declares_a_fault(self) -> None:
        self.assertTrue(self.cases, "no 1.6 cases are registered")
        for case in self.cases:
            self.assertEqual(case.protocol, "1.6", case.id)
            self.assertIsNotNone(case.fault, f"{case.id} declares no fault")
            self.assertTrue(case.assertions, f"{case.id} declares no assertions")

    #: A bounded sample that runs on every push, on every Python version: the full
    #: sweep is a nightly job, but 1.6 must not go unchecked in the fast job.
    SAMPLE = ("TC_001_CS", "TC_003_CS", "TC_012_CS", "TC_030_CS", "TC_056_CS")

    def test_a_sample_of_1_6_cases_passes_and_catches_its_fault(self) -> None:
        cases = [case for case in self.cases if case.id in self.SAMPLE]

        async def run() -> list[tuple[str, str, list[str], list[str], str]]:
            out = []
            for case in cases:
                limit = case.timeout or 60
                clean = await run_case16(case, case_timeout=limit)
                faulted = await run_case16(case, case_timeout=limit, faults=build([case.fault.name]))
                out.append(
                    (
                        case.id,
                        clean.status,
                        [c.name for c in clean.checks if not c.ok],
                        [c.name for c in faulted.checks if not c.ok],
                        case.fault.expected_check,
                    )
                )
            return out

        for case_id, status, failed, fault_failed, expected in asyncio.run(run()):
            self.assertEqual(status, "pass", f"{case_id} failed on {failed}")
            self.assertIn(expected, fault_failed, f"{case_id}: the fault did not fail {expected!r}")

    @unittest.skipUnless(
        os.environ.get("OCPPCONFORM_SLOW") == "1",
        "whole 1.6 sweep, every case clean and then with its fault: "
        "run it in the nightly job, or set OCPPCONFORM_SLOW=1",
    )
    def test_every_case_passes_clean(self) -> None:
        async def run() -> list[tuple[str, str, list[str]]]:
            out = []
            for case in self.cases:
                result = await run_case16(case, case_timeout=case.timeout or 60)
                out.append((case.id, result.status, [c.name for c in result.checks if not c.ok]))
            return out

        for case_id, status, failed in asyncio.run(run()):
            self.assertEqual(status, "pass", f"{case_id} failed on {failed}")

    @unittest.skipUnless(
        os.environ.get("OCPPCONFORM_SLOW") == "1",
        "whole 1.6 sweep, every case clean and then with its fault: "
        "run it in the nightly job, or set OCPPCONFORM_SLOW=1",
    )
    def test_every_declared_fault_is_caught_by_its_own_check(self) -> None:
        async def run() -> list[tuple[str, list[str], str]]:
            out = []
            for case in self.cases:
                result = await run_case16(case, case_timeout=case.timeout or 60, faults=build([case.fault.name]))
                out.append((case.id, [c.name for c in result.checks if not c.ok], case.fault.expected_check))
            return out

        for case_id, failed, expected in asyncio.run(run()):
            self.assertIn(expected, failed, f"{case_id}: the declared fault did not fail {expected!r}")

    def test_the_shipped_fault_matrix_covers_the_1_6_faults(self) -> None:
        """The command a user runs, not a private script, must check these faults."""
        from ocppconform.cli import _faults_for
        from ocppconform.faults import CATALOGUE

        names16 = _faults_for("1.6")
        self.assertEqual(len(names16), len(self.cases))
        ids = {case.id for case in self.cases}
        for name in names16:
            self.assertIn(CATALOGUE[name].expected_case, ids)
        # A 1.6 fault must never leak into the 2.0.1 matrix, where it could only show up as missed.
        self.assertFalse(set(names16) & set(_faults_for("2.0.1")))

    def test_coverage_counts_the_registered_cases(self) -> None:
        report = coverage16.build([case.id for case in self.cases])
        counts = report["counts"]
        # The 2026-02 document defines 107 charge-point cases; the suite carries all of them.
        self.assertEqual(counts["document"], 107)
        self.assertEqual(counts["implemented"], len(self.cases))
        self.assertEqual(counts["accounted"], counts["implemented"] + counts["excluded"])
        self.assertEqual(counts["not_implemented"], 107 - len(self.cases))


if __name__ == "__main__":
    unittest.main()
