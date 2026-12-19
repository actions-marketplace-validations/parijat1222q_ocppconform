"""The Edition 4 gate: both debt lists are a ratchet, and this proves it.

`scripts/part6_edition4_gate.py` is what keeps `ocppconform.part6_editions` honest. An
Edition 4 run may report a red only for a case on the expected-failure list, and a skip
only for a case on the not-yet-encoded list; anything else, in either direction, fails
the job. The lists themselves are checked against the registry here too.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ocppconform import coverage, part6_editions  # noqa: E402
from ocppconform.cases import all_cases  # noqa: E402


def _load_script():
    spec = importlib.util.spec_from_file_location(
        "part6_edition4_gate", ROOT / "scripts" / "part6_edition4_gate.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GATE = _load_script()
SKIP = part6_editions.SKIP_REASON


def _report(statuses: dict[str, str], edition: int | None = 4) -> dict:
    return {
        "suite": {"ocpp_version": "2.0.1", "part6_edition": edition},
        "cases": [{"id": case_id, "status": status} for case_id, status in statuses.items()],
    }


class CheckTest(unittest.TestCase):
    """The three rules, in both directions, on small reports."""

    def test_the_expected_shape_passes(self) -> None:
        report = _report({"TC_E_22_CS": "fail", "TC_A_01_CS": "skip", "TC_B_02_CS": "pass"})
        self.assertEqual([], GATE.check(report, ["TC_E_22_CS"], ["TC_A_01_CS"]))

    def test_an_expected_failure_that_passes_breaks_the_ratchet(self) -> None:
        problems = GATE.check(_report({"TC_E_22_CS": "pass"}), ["TC_E_22_CS"], [])
        self.assertEqual(1, len(problems))
        self.assertIn("TC_E_22_CS", problems[0])
        self.assertIn("passed", problems[0])
        self.assertIn("remove it", problems[0])

    def test_an_expected_failure_that_skips_breaks_the_ratchet(self) -> None:
        problems = GATE.check(_report({"TC_E_22_CS": "skip"}), ["TC_E_22_CS"], [])
        self.assertEqual(1, len(problems))
        self.assertIn("must run and fail, not skip", problems[0])

    def test_an_expected_failure_that_did_not_run_breaks_the_ratchet(self) -> None:
        problems = GATE.check(_report({"TC_A_01_CS": "skip"}), ["TC_E_22_CS"], ["TC_A_01_CS"])
        self.assertEqual(1, len(problems))
        self.assertIn("did not run", problems[0])

    def test_a_not_yet_encoded_case_that_passes_breaks_the_ratchet(self) -> None:
        problems = GATE.check(_report({"TC_A_01_CS": "pass"}), [], ["TC_A_01_CS"])
        self.assertEqual(1, len(problems))
        self.assertIn("left the debt list", problems[0])

    def test_a_not_yet_encoded_case_that_fails_breaks_the_ratchet(self) -> None:
        problems = GATE.check(_report({"TC_A_01_CS": "fail"}), [], ["TC_A_01_CS"])
        self.assertEqual(1, len(problems))
        self.assertIn("left the debt list", problems[0])

    def test_a_not_yet_encoded_case_that_skips_is_the_expected_shape(self) -> None:
        self.assertEqual([], GATE.check(_report({"TC_A_01_CS": "skip"}), [], ["TC_A_01_CS"]))

    def test_an_unlisted_failure_breaks_the_ratchet(self) -> None:
        problems = GATE.check(_report({"TC_L_01_CS": "fail"}), [], [])
        self.assertEqual(1, len(problems))
        self.assertIn("TC_L_01_CS failed and is not on the expected-failure list", problems[0])

    def test_an_unlisted_error_breaks_the_ratchet(self) -> None:
        problems = GATE.check(_report({"TC_M_01_CS": "error"}), [], [])
        self.assertEqual(1, len(problems))
        self.assertIn("TC_M_01_CS errored", problems[0])

    def test_an_unlisted_skip_breaks_the_ratchet(self) -> None:
        problems = GATE.check(_report({"TC_M_01_CS": "skip"}), [], [])
        self.assertEqual(1, len(problems))
        self.assertIn("a skip must be accounted for", problems[0])


class MainTest(unittest.TestCase):
    def _run(self, report: dict) -> subprocess.CompletedProcess:
        directory = Path(tempfile.mkdtemp())
        report_path = directory / "suite.json"
        report_path.write_text(json.dumps(report), encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "part6_edition4_gate.py"), str(report_path)],
            capture_output=True,
            text=True,
            timeout=60,
        )

    def test_a_clean_run_exits_zero_and_names_both_counts(self) -> None:
        statuses = {case_id: "skip" for case_id in part6_editions.NOT_YET_ENCODED}
        statuses.update({case_id: "fail" for case_id in part6_editions.EXPECTED_FAILURES})
        statuses["TC_B_02_CS"] = "pass"
        completed = self._run(_report(statuses))
        self.assertEqual(0, completed.returncode, completed.stderr)
        self.assertIn(f"{len(part6_editions.EXPECTED_FAILURES)} expected failure", completed.stdout)
        self.assertIn(f"{len(part6_editions.NOT_YET_ENCODED)} not-yet-encoded", completed.stdout)

    def test_a_broken_run_names_the_case_and_exits_one(self) -> None:
        statuses = {case_id: "skip" for case_id in part6_editions.NOT_YET_ENCODED}
        statuses.update({case_id: "fail" for case_id in part6_editions.EXPECTED_FAILURES})
        statuses["TC_B_02_CS"] = "fail"
        completed = self._run(_report(statuses))
        self.assertEqual(1, completed.returncode)
        self.assertIn("TC_B_02_CS", completed.stderr)

    def test_a_report_of_another_edition_is_refused(self) -> None:
        completed = self._run(_report({"TC_E_22_CS": "fail"}, edition=3))
        self.assertEqual(2, completed.returncode)
        self.assertIn("not Edition 4", completed.stderr)


class ListsTest(unittest.TestCase):
    """The checked-in lists have to describe cases the suite really runs under Edition 4."""

    def test_the_lists_do_not_overlap(self) -> None:
        self.assertEqual(set(), part6_editions.EXPECTED_FAILURES & part6_editions.NOT_YET_ENCODED)

    def test_every_listed_case_is_registered_and_in_the_edition_4_list(self) -> None:
        registered = {case.id for case in all_cases()}
        edition4 = coverage.edition_ids(4)
        for case_id in sorted(part6_editions.EXPECTED_FAILURES | part6_editions.NOT_YET_ENCODED):
            self.assertIn(case_id, registered, case_id)
            self.assertIn(case_id, edition4, case_id)

    def test_the_skip_reason_says_what_it_is(self) -> None:
        self.assertIn("Edition 4 assertion not implemented", SKIP)
        self.assertIn("Edition 3", SKIP)
        self.assertIsNone(part6_editions.edition4_skip_reason("TC_B_02_CS"))


class RunTest(unittest.TestCase):
    """The runner applies the lists: skipped under 4, untouched under 3."""

    def _run(self, *args: str) -> dict:
        out = Path(tempfile.mkdtemp())
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
        completed = subprocess.run(
            [sys.executable, "-m", "ocppconform", "ci", "--quiet", *args, "--out", str(out)],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
        )
        self.assertIn(completed.returncode, (0, 1), completed.stderr)
        return json.loads((out / "suite.json").read_text(encoding="utf-8"))

    def _a_not_yet_encoded_case(self) -> str:
        """One case still on the debt list, read from the list rather than written down.

        The list may only shrink, so an example named here goes stale the moment a case's
        Edition 4 assertion is written - which is the progress this whole file exists to
        measure. A test that breaks when the thing it guards improves punishes it.
        """
        registered = {case.id for case in all_cases()}
        candidates = sorted(part6_editions.NOT_YET_ENCODED & registered)
        self.assertTrue(candidates, "the Edition 4 debt list is empty; there is nothing to check here")
        return candidates[0]

    def test_a_not_yet_encoded_case_skips_under_edition_4_and_runs_under_3(self) -> None:
        case_id = self._a_not_yet_encoded_case()
        four = self._run("--case", case_id, "--part6-edition", "4")
        case = four["cases"][0]
        self.assertEqual("skip", case["status"], case_id)
        self.assertIn("Edition 4 assertion not implemented", case["error"])
        three = self._run("--case", case_id, "--part6-edition", "3")
        self.assertEqual("pass", three["cases"][0]["status"], case_id)

    def test_the_expected_failure_still_fails_under_edition_4(self) -> None:
        """The red the gate accepts is still red, for a case that still owes one.

        Read from EXPECTED_FAILURES for the same reason as the skip above: the list is a
        ratchet that may only shrink, and a case leaves it when the station learns
        to stop the transaction on suspend. A hardcoded id here would fail on that progress,
        so the example follows the list and the test skips while the list is empty.
        """
        registered = {case.id for case in all_cases()}
        owed = sorted(part6_editions.EXPECTED_FAILURES & registered)
        if not owed:
            self.skipTest("the Edition 4 expected-failure list is empty: no case owes a red")
        four = self._run("--case", owed[0], "--part6-edition", "4")
        self.assertEqual("fail", four["cases"][0]["status"], owed[0])


if __name__ == "__main__":
    unittest.main()
