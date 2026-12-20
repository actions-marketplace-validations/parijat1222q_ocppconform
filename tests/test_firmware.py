"""The firmware hash a certificate prints, and the honest answer when there is none.

A certificate carries the hash of the image that was under test. The CSMS never holds those
bytes - it tells the station where to fetch firmware - so the suite can only report the hash
of the image the laboratory gave it. Without that image the hash is unknown, and these tests
pin that "unknown" never becomes a placeholder that reads like a hash.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ocppconform.runner import SuiteResult, SuiteRunner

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


class Edition4FirmwareTest(unittest.TestCase):
    """Block L's Edition 4 assertions are made, and each case passes under Edition 4.

    A case whose Edition 4 assertion is not written is skipped by the runner, so a test
    that only asserted "pass" would pass over a skip. Each test names the check Edition 4
    added, which is what fails before the assertion is written.
    """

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

    def test_l01_edition4_asserts_the_unavailable_and_installed_steps(self) -> None:
        self.assert_passes(
            "TC_L_01_CS",
            4,
            "L01: the connector reports Unavailable before the install",
            "L01: the station reports Installed after the install",
        )

    def test_l02_edition4_asserts_the_unavailable_and_installed_steps(self) -> None:
        self.assert_passes(
            "TC_L_02_CS",
            4,
            "L02: the connector reports Unavailable before the install",
            "L02: the station reports Installed after the install",
        )

    def test_l03_edition4_asserts_the_unavailable_and_installed_steps(self) -> None:
        self.assert_passes(
            "TC_L_03_CS",
            4,
            "L03: the connector reports Unavailable before the install",
            "L03: the station reports Installed after the install",
        )

    def test_l05_edition4_asserts_the_invalid_signing_certificate_event(self) -> None:
        self.assert_passes(
            "TC_L_05_CS",
            4,
            "a SecurityEventNotification type InvalidFirmwareSigningCertificate is sent",
        )

    def test_l08_edition4_asserts_the_failed_install_verification(self) -> None:
        self.assert_passes(
            "TC_L_08_CS",
            4,
            "L08: the connector reports Unavailable before the install",
            "L08: the connector reports Available again before the failure",
            "L08: the status notifications end with InstallVerificationFailed or InstallationFailed",
        )

    def test_l10_edition4_asserts_the_request_id_and_the_final_status(self) -> None:
        self.assert_passes(
            "TC_L_10_CS",
            4,
            "L10: the status notifications before the second request name requestId 1",
            "L10: the status notifications after it name requestId 2",
            "L10: the update ends with Installed",
            "L10: a SecurityEventNotification type FirmwareUpdated is sent",
        )

    def test_l11_edition4_asserts_the_unavailable_installed_and_event(self) -> None:
        self.assert_passes(
            "TC_L_11_CS",
            4,
            "L11: the connector reports Unavailable before the install",
            "L11: the station reports Installed after the install",
            "L11: a SecurityEventNotification type FirmwareUpdated is sent",
        )

    def test_l12_edition4_asserts_the_unavailable_installed_and_event(self) -> None:
        self.assert_passes(
            "TC_L_12_CS",
            4,
            "L12: the connector reports Unavailable before the install",
            "L12: the station reports Installed after the install",
            "L12: a SecurityEventNotification type FirmwareUpdated is sent",
        )

    def test_l14_edition4_asserts_the_schedule_choice_and_the_completion(self) -> None:
        self.assert_passes(
            "TC_L_14_CS",
            4,
            "L14: the install phase is reported as InstallScheduled or Installing",
            "L14: the connector reports Unavailable before the install",
            "L14: the station reports Installed after the install",
            "L14: a SecurityEventNotification type FirmwareUpdated is sent",
        )

    def test_l15_edition4_asserts_the_schedule_choice_and_the_completion(self) -> None:
        self.assert_passes(
            "TC_L_15_CS",
            4,
            "L15: the install phase is reported as InstallScheduled or Installing",
            "L15: the connector reports Unavailable before the install",
            "L15: the station reports Installed after the install",
            "L15: a SecurityEventNotification type FirmwareUpdated is sent",
        )

    def test_l16_edition4_asserts_installing_and_the_firmware_updated_event(self) -> None:
        self.assert_passes(
            "TC_L_16_CS",
            4,
            "L16: the install is reported as Installing before Installed",
            "L16: a SecurityEventNotification type FirmwareUpdated is sent",
        )


class FirmwareSetupConfigurationTest(unittest.TestCase):
    """TC_F_19_CS takes its update from the configuration, and tolerates a refusal.

    The case used to send a placeholder certificate and an ftp:// location no station can
    reach, then require the station to accept. A conformant station validates the certificate
    or fails to reach the host and refuses, so the case failed real hardware for being right.
    The suite has no firmware trust store and no file server, so no constant would fix it: the
    location and the certificate are settings, and the defaults stay placeholders because the
    simulated suite never downloads anything.
    """

    def test_the_defaults_are_placeholders_and_a_rig_supplies_its_own(self) -> None:
        from ocppconform.config import SETTINGS

        keys = {setting.dotted for setting in SETTINGS}
        self.assertIn("station.firmware_location", keys)
        self.assertIn("station.firmware_signing_certificate", keys)
        from ocppconform.cp import ChargePointConfig

        station = ChargePointConfig()
        self.assertEqual("ftp://firmware.example/cp.bin", station.firmware_location)
        self.assertEqual("PLACEHOLDER-not-a-certificate", station.firmware_signing_certificate)
        self.assertNotIn("\n", station.firmware_signing_certificate, "the template cannot carry a newline")

    def test_a_station_that_refuses_and_reports_nothing_fails(self) -> None:
        from ocppconform.cases import all_cases
        from ocppconform.faults import Faults

        case = next(case for case in all_cases() if case.id == "TC_F_19_CS")
        clean = asyncio.run(SuiteRunner(case_timeout=60).run_case(case))
        self.assertEqual("pass", clean.status, [c.name for c in clean.checks if not c.ok])
        silent = asyncio.run(
            SuiteRunner(
                case_timeout=60, faults=Faults(frozenset({"update_firmware_rejected"}))
            ).run_case(case)
        )
        self.assertEqual("fail", silent.status)
        self.assertIn(
            "F19: a station that refuses the update reports why",
            [check.name for check in silent.checks if not check.ok],
        )


class FirmwareTriggerWindowTest(unittest.TestCase):
    """TC_F_19_CS reads only what its TriggerMessage produced.

    The status list came from the update, so the Downloading the UpdateFirmware had already
    sent sat at the end and satisfied the check whether or not the station answered the
    trigger. The station switch trigger_firmware_evse_ignored makes it answer Accepted and send
    nothing: before the fix the case passed on the earlier frame, after it fails on
    "the station answers the trigger with a firmware status".
    """

    def test_a_station_that_ignores_the_trigger_fails(self) -> None:
        from ocppconform.cases import all_cases
        from ocppconform.faults import Faults

        case = next(case for case in all_cases() if case.id == "TC_F_19_CS")
        clean = asyncio.run(SuiteRunner(case_timeout=60).run_case(case))
        self.assertEqual("pass", clean.status, [c.name for c in clean.checks if not c.ok])
        ignored = asyncio.run(
            SuiteRunner(
                case_timeout=60, faults=Faults(frozenset({"trigger_firmware_evse_ignored"}))
            ).run_case(case)
        )
        self.assertEqual("fail", ignored.status)
        self.assertIn(
            "F19: the station answers the trigger with a firmware status",
            [check.name for check in ignored.checks if not check.ok],
        )


class FirmwareRefusalStatusTest(unittest.TestCase):
    """The station reports a firmware status when it refuses a certificate.

    Its refusal path used to send only the security event. A real station reports
    FirmwareStatusNotification InvalidSignature on the wire as well, and the firmware status
    enum has no InvalidCertificate, so InvalidSignature is the status a refusal carries. The
    bound in TC_F_19_CS is what surfaced it: that case now requires a station that refuses to
    say what happened to the update, and the reference station was failing its own bound.
    """

    def test_a_refused_certificate_reports_invalid_signature(self) -> None:
        from ocppconform.cases import all_cases
        from ocppconform.faults import Faults

        case = next(case for case in all_cases() if case.id == "TC_F_19_CS")
        result = asyncio.run(
            SuiteRunner(
                case_timeout=60, faults=Faults(frozenset({"firmware_bad_certificate"}))
            ).run_case(case)
        )
        self.assertEqual("pass", result.status, [c.name for c in result.checks if not c.ok])
        self.assertIn(
            "F19: a station that refuses the update reports why",
            [check.name for check in result.checks if check.ok],
        )
