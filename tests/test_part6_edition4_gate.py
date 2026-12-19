"""The Edition 4 gate: the expected-failure list is a ratchet, and this proves it.

`scripts/part6_edition4_gate.py` is what makes `part6-edition4-expected-failures.txt`
honest. A case on the list that passes fails the job, so the list can only shrink; a
case off the list that fails fails the job, so a new red cannot slip in unaccounted.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def _load_script():
    spec = importlib.util.spec_from_file_location(
        "part6_edition4_gate", ROOT / "scripts" / "part6_edition4_gate.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GATE = _load_script()


def _report(statuses: dict[str, str], edition: int | None = 4) -> dict:
    return {
        "suite": {"ocpp_version": "2.0.1", "part6_edition": edition},
        "cases": [{"id": case_id, "status": status} for case_id, status in statuses.items()],
    }


class CheckTest(unittest.TestCase):
    def test_every_red_listed_is_a_pass(self) -> None:
        report = _report({"TC_E_22_CS": "fail", "TC_A_01_CS": "pass", "TC_B_02_CS": "pass"})
        self.assertEqual([], GATE.check(report, ["TC_E_22_CS"]))

    def test_a_listed_case_that_passes_breaks_the_ratchet(self) -> None:
        report = _report({"TC_E_22_CS": "pass"})
        problems = GATE.check(report, ["TC_E_22_CS"])
        self.assertEqual(1, len(problems))
        self.assertIn("TC_E_22_CS", problems[0])
        self.assertIn("passed", problems[0])
        self.assertIn("remove it", problems[0])

    def test_an_unlisted_failure_breaks_the_ratchet(self) -> None:
        report = _report({"TC_E_22_CS": "fail", "TC_L_01_CS": "fail"})
        problems = GATE.check(report, ["TC_E_22_CS"])
        self.assertEqual(1, len(problems))
        self.assertIn("TC_L_01_CS failed and is not on the expected-failure list", problems[0])

    def test_an_unlisted_error_breaks_the_ratchet(self) -> None:
        report = _report({"TC_E_22_CS": "fail", "TC_M_01_CS": "error"})
        problems = GATE.check(report, ["TC_E_22_CS"])
        self.assertEqual(1, len(problems))
        self.assertIn("TC_M_01_CS errored", problems[0])

    def test_a_listed_case_that_did_not_run_breaks_the_ratchet(self) -> None:
        report = _report({"TC_A_01_CS": "pass"})
        problems = GATE.check(report, ["TC_E_22_CS"])
        self.assertEqual(1, len(problems))
        self.assertIn("did not run", problems[0])

    def test_a_skip_is_not_the_expected_failure(self) -> None:
        report = _report({"TC_E_22_CS": "skip"})
        problems = GATE.check(report, ["TC_E_22_CS"])
        self.assertEqual(1, len(problems))
        self.assertIn("skipped", problems[0])


class MainTest(unittest.TestCase):
    def _run(self, report: dict, expected: str) -> subprocess.CompletedProcess:
        directory = Path(tempfile.mkdtemp())
        report_path = directory / "suite.json"
        report_path.write_text(json.dumps(report), encoding="utf-8")
        list_path = directory / "expected.txt"
        list_path.write_text(expected, encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "part6_edition4_gate.py"), str(report_path), str(list_path)],
            capture_output=True,
            text=True,
            timeout=60,
        )

    def test_a_clean_ratchet_exits_zero(self) -> None:
        completed = self._run(_report({"TC_E_22_CS": "fail", "TC_A_01_CS": "pass"}), "# one\nTC_E_22_CS\n")
        self.assertEqual(0, completed.returncode, completed.stderr)
        self.assertIn("1 expected failure", completed.stdout)

    def test_a_broken_ratchet_names_the_case_and_exits_one(self) -> None:
        completed = self._run(_report({"TC_E_22_CS": "pass"}), "TC_E_22_CS\n")
        self.assertEqual(1, completed.returncode)
        self.assertIn("TC_E_22_CS", completed.stderr)

    def test_a_report_of_another_edition_is_refused(self) -> None:
        completed = self._run(_report({"TC_E_22_CS": "fail"}, edition=3), "TC_E_22_CS\n")
        self.assertEqual(2, completed.returncode)
        self.assertIn("not Edition 4", completed.stderr)


class CheckedInListTest(unittest.TestCase):
    """The file in the repository has to parse, and the run it describes must match it."""

    def test_the_checked_in_list_parses_and_names_cases(self) -> None:
        expected = GATE.load_list(ROOT / "part6-edition4-expected-failures.txt")
        self.assertTrue(expected)
        for case_id in expected:
            self.assertRegex(case_id, r"^TC_[A-Z]_\d+_CS$")


if __name__ == "__main__":
    unittest.main()
