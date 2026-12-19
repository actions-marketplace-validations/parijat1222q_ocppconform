"""The firmware hash a certificate prints, and the honest answer when there is none.

A certificate carries the hash of the image that was under test. The CSMS never holds those
bytes - it tells the station where to fetch firmware - so the suite can only report the hash
of the image the laboratory gave it. Without that image the hash is unknown, and these tests
pin that "unknown" never becomes a placeholder that reads like a hash.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ocppconform.runner import SuiteResult

ROOT = Path(__file__).resolve().parents[1]


def result(**kwargs) -> SuiteResult:
    base = dict(
        cases=[],
        started_at="2026-12-19T00:00:00Z",
        finished_at="2026-12-19T00:01:00Z",
        duration_s=1.0,
        target="mock CSMS + in-process reference charge point (CP001)",
        faults=[],
        case_timeout_s=1.0,
    )
    base.update(kwargs)
    return SuiteResult(**base)


class FirmwareBlockTest(unittest.TestCase):
    def test_no_image_means_the_hash_is_unknown_and_says_why(self):
        block = result().firmware()
        self.assertIsNone(block["image"])
        self.assertFalse(block["hash_known"])
        self.assertIn("unknown", block["note"])
        self.assertIn("never holds the bytes", block["note"])
        # A placeholder that looks like a hash is the failure mode this guards.
        self.assertNotIn("0" * 64, json.dumps(block))

    def test_an_image_is_reported_by_name_size_and_hash(self):
        image = {"name": "cp.bin", "sha256": "ab" * 32, "bytes": 4096}
        block = result(firmware_image=image).firmware()
        self.assertTrue(block["hash_known"])
        self.assertEqual(block["image"], image)
        self.assertNotIn("note", block)

    def test_the_version_the_station_reported_is_read_from_its_boot(self):
        from ocppconform.trace import FrameRecord

        frame = FrameRecord(
            index=0,
            t=0.0,
            at="",
            direction="cp->csms",
            kind="CALL",
            action="BootNotification",
            unique_id="b1",
            payload={"chargingStation": {"firmwareVersion": "2.4.1"}},
        )
        case = type("Case", (), {"frames": [frame]})()
        block = result(cases=[case]).firmware()  # type: ignore[list-item]
        self.assertEqual(block["reported_version_after_install"], "2.4.1")


class FirmwareInTheReportTest(unittest.TestCase):
    def run_suite(self, out: Path, *extra: str) -> subprocess.CompletedProcess:
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
        return subprocess.run(
            [sys.executable, "-m", "ocppconform", "run", "--case", "TC_A_01_CS", "--out", str(out), *extra],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
        )

    def test_the_hash_of_the_image_the_run_was_given_reaches_the_report(self):
        image = Path(tempfile.mkdtemp()) / "cp-firmware.bin"
        image.write_bytes(b"firmware" * 512)
        out = Path(tempfile.mkdtemp()) / "report"
        completed = self.run_suite(out, "--firmware-image", str(image))
        self.assertEqual(completed.returncode, 0, completed.stderr)
        data = json.loads((out / "suite.json").read_text(encoding="utf-8"))
        block = data["firmware"]
        self.assertTrue(block["hash_known"])
        self.assertEqual(block["image"]["sha256"], hashlib.sha256(image.read_bytes()).hexdigest())
        self.assertEqual(block["image"]["bytes"], len(image.read_bytes()))
        self.assertEqual(block["image"]["name"], "cp-firmware.bin")
        self.assertEqual(block["reported_version_after_install"], "1.0.0")
        self.assertIn(block["image"]["sha256"], (out / "suite.md").read_text(encoding="utf-8"))
        self.assertIn(block["image"]["sha256"], (out / "suite.html").read_text(encoding="utf-8"))

    def test_without_the_flag_the_report_says_unknown_everywhere(self):
        out = Path(tempfile.mkdtemp()) / "report"
        completed = self.run_suite(out)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        block = json.loads((out / "suite.json").read_text(encoding="utf-8"))["firmware"]
        self.assertFalse(block["hash_known"])
        self.assertIn("unknown", block["note"])
        for name in ("suite.md", "suite.html"):
            text = (out / name).read_text(encoding="utf-8")
            self.assertIn("unknown", text)
            # No 64-hex run that would read as a hash of something.
            self.assertNotIn("0" * 64, text)


if __name__ == "__main__":
    unittest.main()
