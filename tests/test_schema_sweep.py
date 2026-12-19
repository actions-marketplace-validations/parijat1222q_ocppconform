"""The 2.0.1 cases check what they send, not only what the station did.

Before this, a 2.0.1 case validated a payload only where its body called
``check_schema``: about twenty call sites in 424 cases. Every other message the station
sent went out unvalidated, so a payload that had drifted from the 2.0.1 document still
passed the case on its behaviour alone. The 2.1 cases have swept every frame since 1.2.0;
these tests keep the 2.0.1 sweep doing the same, and keep it able to fail.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ocppconform.case import CaseContext, Check
from ocppconform.cases import all_cases
from ocppconform.cases._schema_checks import check_station_payloads
from ocppconform.schema import SCHEMA_DIR, SchemaStore
from ocppconform.trace import FrameRecord

ROOT = Path(__file__).resolve().parents[1]

BOOT_OK = {
    "chargingStation": {"vendorName": "ocppconform", "model": "ReferenceCP"},
    "reason": "PowerUp",
}


def _frame(action: str, payload: dict, *, direction: str = "cp->csms", kind: str = "CALL", index: int = 0) -> FrameRecord:
    return FrameRecord(
        index=index,
        t=float(index),
        at="2026-12-19T00:00:00.000Z",
        direction=direction,
        kind=kind,
        action=action,
        unique_id=f"id{index}",
        payload=payload,
    )


class _Trace:
    """The part of the frame trace the sweep reads: the frames since a mark."""

    def __init__(self, frames: list[FrameRecord]) -> None:
        self.frames = frames

    def since(self, mark: int) -> list[FrameRecord]:
        return self.frames[mark:]


def _context(frames: list[FrameRecord], checks: list[Check] | None = None) -> CaseContext:
    """A case context with real checks and a real 2.0.1 SchemaStore, and no network."""
    ctx = object.__new__(CaseContext)
    ctx.schemas = SchemaStore(SCHEMA_DIR)
    ctx.trace = _Trace(frames)
    ctx.frames_start = 0
    ctx.checks = list(checks or [])
    return ctx


class SweepTest(unittest.TestCase):
    def test_a_valid_message_is_one_passing_check_per_type(self) -> None:
        ctx = _context([_frame("BootNotification", BOOT_OK), _frame("Heartbeat", {}, index=1)])
        check_station_payloads(ctx, "tc_t_01_cs")
        self.assertEqual([check.name for check in ctx.checks], [
            "tc_t_01_cs: BootNotificationRequest matches the 2.0.1 schema",
            "tc_t_01_cs: HeartbeatRequest matches the 2.0.1 schema",
        ])
        self.assertTrue(all(check.ok for check in ctx.checks), ctx.checks)

    def test_a_malformed_payload_fails_and_names_the_field(self) -> None:
        payload = dict(BOOT_OK, reason="NotAReason")
        ctx = _context([_frame("BootNotification", payload)])
        check_station_payloads(ctx, "tc_t_02_cs")
        self.assertEqual(len(ctx.checks), 1)
        self.assertFalse(ctx.checks[0].ok)
        self.assertIn("reason", ctx.checks[0].detail)
        self.assertIn("NotAReason", ctx.checks[0].detail)

    def test_a_defect_in_a_later_frame_is_not_hidden_by_a_valid_first_frame(self) -> None:
        """The reason this walk is every frame and not the first one of each type."""
        ctx = _context([
            _frame("BootNotification", BOOT_OK),
            _frame("BootNotification", dict(BOOT_OK, reason="NotAReason"), index=1),
        ])
        check_station_payloads(ctx, "tc_t_03_cs")
        self.assertEqual(len(ctx.checks), 1)
        self.assertFalse(ctx.checks[0].ok, ctx.checks[0])

    def test_a_message_with_no_vendored_schema_is_skipped(self) -> None:
        ctx = _context([_frame("MadeUpAction", {"anything": True})])
        check_station_payloads(ctx, "tc_t_04_cs")
        self.assertEqual(ctx.checks, [])

    def test_a_response_the_station_sent_is_checked_too(self) -> None:
        ctx = _context([_frame("Heartbeat", {"currentTime": "not-a-date"}, kind="CALLRESULT")])
        check_station_payloads(ctx, "tc_t_05_cs")
        self.assertEqual(len(ctx.checks), 1)
        self.assertFalse(ctx.checks[0].ok, ctx.checks[0])

    def test_a_message_the_csms_sent_is_not_the_station_s_payload(self) -> None:
        ctx = _context([_frame("RequestStartTransaction", {"idToken": {}}, direction="csms->cp")])
        check_station_payloads(ctx, "tc_t_06_cs")
        self.assertEqual(ctx.checks, [])

    def test_a_type_a_2_1_body_already_swept_is_not_reported_twice(self) -> None:
        already = Check(name="tc_t_07_cs: BootNotificationRequest matches the 2.0.1 schema", ok=True)
        ctx = _context([_frame("BootNotification", dict(BOOT_OK, reason="NotAReason"))], checks=[already])
        check_station_payloads(ctx, "tc_t_07_cs_201")
        self.assertEqual(len(ctx.checks), 1, ctx.checks)


class EveryCaseCarriesTheSweepTest(unittest.TestCase):
    def test_every_registered_2_0_1_case_is_wrapped(self) -> None:
        cases = all_cases()
        self.assertEqual(len(cases), 424)
        missing = [case.id for case in cases if not getattr(case.run, "sweeps_payloads", False)]
        self.assertEqual(missing, [], f"cases with no schema sweep: {missing}")


class SweepInARealRunTest(unittest.TestCase):
    """One case, run the way a user runs it: the sweep is in the report it writes."""

    def test_a_2_0_1_run_reports_the_sweep_checks(self) -> None:
        out = Path(tempfile.mkdtemp())
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
        completed = subprocess.run(
            [sys.executable, "-m", "ocppconform", "run", "--quiet", "--out", str(out), "--case", "TC_B_01_CS"],
            cwd=ROOT, env=env, capture_output=True, text=True, timeout=300,
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        report = json.loads((out / "suite.json").read_text())
        case = report["cases"][0]
        swept = [check for check in case["checks"] if "matches the 2.0.1 schema" in check["name"]]
        self.assertTrue(swept, [check["name"] for check in case["checks"]])
        self.assertTrue(all(check["ok"] for check in swept), swept)
        names = [check["name"] for check in swept]
        # TC_B_01_CS validates its own BootNotificationRequest with check_schema, so the
        # sweep adds the message types the case did not check itself and leaves that one
        # to the case: a type is reported once.
        self.assertIn("tc_b_01_cs: StatusNotificationRequest matches the 2.0.1 schema", names)
        self.assertIn("tc_b_01_cs: NotifyEventRequest matches the 2.0.1 schema", names)
        self.assertEqual(len(names), len(set(names)), names)
