"""Smoke tests: the suite runs from a clean checkout and the cases pass.

These are deliberately coarse.  The real verification is the suite itself
(`ocppconform run`) and the fault matrix (`ocppconform fault-matrix`); this file
only proves that a fresh clone can execute them.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run_suite(*cases: str) -> dict:
    out = Path(tempfile.mkdtemp())
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    args = [sys.executable, "-m", "ocppconform", "run", "--quiet", "--out", str(out)]
    for case in cases:
        args += ["--case", case]
    completed = subprocess.run(args, cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
    if completed.returncode != 0:
        raise AssertionError(f"suite failed:\n{completed.stdout}\n{completed.stderr}")
    return json.loads((out / "suite.json").read_text())


class SmokeTest(unittest.TestCase):
    def test_three_cases_pass(self) -> None:
        report = run_suite("TC_A_01_CS", "TC_B_01_CS", "TC_C_08_CS")
        statuses = {case["id"]: case["status"] for case in report["cases"]}
        self.assertEqual(set(statuses), {"TC_A_01_CS", "TC_B_01_CS", "TC_C_08_CS"})
        for case_id, status in statuses.items():
            self.assertEqual(status, "pass", f"{case_id} did not pass")

    def test_one_fault_is_caught(self) -> None:
        out = Path(tempfile.mkdtemp())
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
        completed = subprocess.run(
            [
                sys.executable, "-m", "ocppconform", "run", "--quiet", "--out", str(out),
                "--fault", "authorize_accepts_invalid", "--case", "TC_C_02_CS",
            ],
            cwd=ROOT, env=env, capture_output=True, text=True, timeout=300,
        )
        # A failing case makes the CLI exit non-zero; that is the point here.
        self.assertIn(completed.returncode, (0, 1), completed.stderr)
        report = json.loads((out / "suite.json").read_text())
        self.assertEqual(report["cases"][0]["status"], "fail", "the injected fault was not caught")


if __name__ == "__main__":
    unittest.main()
