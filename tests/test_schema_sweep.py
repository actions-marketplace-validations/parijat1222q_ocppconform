"""The 2.0.1 cases check what they carry, not only what the station did.

Before this, a 2.0.1 case validated a payload only where its body called
``check_schema``: about twenty call sites in 424 cases. Every other message the station
sent, and every message the CSMS sent, went out unchecked, so a payload that had drifted
from the document still passed the case on its behaviour alone. The runner now makes one
pass over each case's window; these tests keep that pass running and keep it able to fail.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ocppconform.case import Case, CaseContext, Check
from ocppconform.payload_checks import check_payloads
from ocppconform.runner import SuiteRunner
from ocppconform.runner21 import SuiteRunner21
from ocppconform.schema import SCHEMA_DIR, SchemaStore
from ocppconform.trace import FrameRecord

ROOT = Path(__file__).resolve().parents[1]

BOOT_OK = {
    "chargingStation": {"vendorName": "ocppconform", "model": "ReferenceCP"},
    "reason": "PowerUp",
}


def _frame(action: str | None, payload: dict, *, direction: str = "cp->csms", kind: str = "CALL",
           index: int = 0, unique_id: str = "id0") -> FrameRecord:
    return FrameRecord(
        index=index,
        t=float(index),
        at="2026-12-19T00:00:00.000Z",
        direction=direction,
        kind=kind,
        action=action,
        unique_id=unique_id,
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
    ctx.schema_checked = set()
    ctx.suite_errors = []
    return ctx


class SweepTest(unittest.TestCase):
    def test_a_valid_message_is_a_check_that_held(self) -> None:
        ctx = _context([_frame("BootNotification", BOOT_OK), _frame("Heartbeat", {}, index=1, unique_id="id1")])
        check_payloads(ctx, "tc_t_01_cs")
        self.assertEqual([check.name for check in ctx.checks], [
            "tc_t_01_cs: BootNotificationRequest matches the 2.0.1 schema",
            "tc_t_01_cs: HeartbeatRequest matches the 2.0.1 schema",
        ])
        self.assertTrue(all(check.ok for check in ctx.checks), ctx.checks)

    def test_a_malformed_payload_the_station_sent_fails_the_case(self) -> None:
        ctx = _context([_frame("BootNotification", dict(BOOT_OK, reason="NotAReason"))])
        check_payloads(ctx, "tc_t_02_cs")
        self.assertEqual(len(ctx.checks), 1)
        self.assertFalse(ctx.checks[0].ok)
        self.assertIn("reason", ctx.checks[0].detail)
        self.assertEqual(ctx.suite_errors, [])

    def test_a_malformed_payload_the_csms_sent_is_a_suite_error(self) -> None:
        ctx = _context([
            _frame("RequestStartTransaction", {"idToken": {}}, direction="csms->cp"),
        ])
        check_payloads(ctx, "tc_t_03_cs")
        self.assertEqual(len(ctx.checks), 1)
        self.assertFalse(ctx.checks[0].ok)
        self.assertTrue(ctx.suite_errors, "a bad CSMS message has to be recorded as the suite's fault")

    def test_a_defect_in_a_later_frame_is_not_hidden_by_a_valid_first_frame(self) -> None:
        """The reason this walk is every frame and not the first one of each type."""
        ctx = _context([
            _frame("BootNotification", BOOT_OK),
            _frame("BootNotification", dict(BOOT_OK, reason="NotAReason"), index=1, unique_id="id1"),
        ])
        check_payloads(ctx, "tc_t_04_cs")
        self.assertEqual(len(ctx.checks), 1)
        self.assertFalse(ctx.checks[0].ok, ctx.checks[0])

    def test_a_message_with_no_vendored_schema_is_a_protocol_error(self) -> None:
        ctx = _context([_frame("MadeUpAction", {"anything": True})])
        check_payloads(ctx, "tc_t_05_cs")
        self.assertEqual(len(ctx.checks), 1)
        self.assertFalse(ctx.checks[0].ok)
        self.assertIn("no message called MadeUpActionRequest", ctx.checks[0].detail)

    def test_a_response_is_named_from_the_call_that_carried_its_id(self) -> None:
        ctx = _context([
            _frame("Heartbeat", {}, unique_id="abc"),
            _frame(None, {"currentTime": "not-a-date"}, kind="CALLRESULT", index=1, unique_id="abc"),
        ])
        check_payloads(ctx, "tc_t_06_cs")
        names = [check.name for check in ctx.checks]
        self.assertIn("tc_t_06_cs: HeartbeatResponse matches the 2.0.1 schema", names)
        self.assertFalse(all(check.ok for check in ctx.checks), ctx.checks)

    def test_a_payload_the_case_checked_itself_is_not_reported_twice(self) -> None:
        payload = dict(BOOT_OK, reason="NotAReason")
        ctx = _context([_frame("BootNotification", payload)])
        ctx.check_schema("BootNotificationRequest", payload, label="the case's own verdict")
        check_payloads(ctx, "tc_t_07_cs")
        self.assertEqual([check.name for check in ctx.checks], ["the case's own verdict"])


class WiringTest(unittest.TestCase):
    def test_the_2_0_1_runner_sweeps_and_the_2_1_runner_does_not(self) -> None:
        """The 2.1 cases sweep their own bodies; the 2.0.1 cases are swept by the runner."""
        self.assertTrue(SuiteRunner.payload_sweep)
        self.assertFalse(SuiteRunner21.payload_sweep)

    def test_a_case_can_opt_out(self) -> None:
        self.assertFalse(Case(id="X", title="t", part6="p", purpose="p", run=None).skips_payload_check)
        self.assertTrue(
            Case(id="X", title="t", part6="p", purpose="p", run=None, skips_payload_check=True).skips_payload_check
        )

    def test_the_runner_really_skips_the_sweep_for_a_case_that_asks_it_to(self) -> None:
        """The opt-out is a gate in the runner, not a flag a reader has to trust.

        ``skips_payload_check`` exists for a case whose subject is a malformed message. No
        2.0.1 case sets it today, so the gate was untested: a case that set it and was swept
        anyway would fail on the very payload it is testing, and a case that set it because
        its payloads are deliberately odd would be reported as a station defect.
        """
        drifted = [_frame("BootNotification", dict(BOOT_OK, reason="NotAReason"))]
        opt_out = Case(id="X", title="t", part6="p", purpose="p", run=None, skips_payload_check=True)
        swept = Case(id="X", title="t", part6="p", purpose="p", run=None)

        skipped = _context(drifted)
        SuiteRunner()._check_payloads(opt_out, skipped)
        self.assertEqual(skipped.checks, [], "a case that opts out must not be swept")

        checked = _context(drifted)
        SuiteRunner()._check_payloads(swept, checked)
        self.assertEqual(len(checked.checks), 1, checked.checks)
        self.assertFalse(checked.checks[0].ok)
        self.assertIn("reason", checked.checks[0].detail)

    def test_a_drifted_payload_fails_the_case_the_runner_ran(self) -> None:
        """The failure the sweep exists for, through the gate the runner uses.

        A case body that does everything right still fails when one field of one message it
        carried is not what the document allows: the case's own checks are not the whole
        verdict any more.
        """
        case = Case(id="TC_T_DRIFT_CS", title="t", part6="p", purpose="p", run=None)
        ctx = _context([
            _frame("BootNotification", BOOT_OK),
            _frame("TransactionEvent", {"eventType": "Started", "timestamp": "not-a-date"}, index=1, unique_id="id1"),
        ])
        ctx.checks.append(Check(name="the case's own behaviour check", ok=True))
        SuiteRunner()._check_payloads(case, ctx)
        schema_checks = [check for check in ctx.checks if "matches the 2.0.1 schema" in check.name]
        self.assertTrue(schema_checks, ctx.checks)
        self.assertTrue([check for check in schema_checks if not check.ok], schema_checks)
        self.assertEqual(ctx.suite_errors, [])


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
        case = json.loads((out / "suite.json").read_text())["cases"][0]
        names = [check["name"] for check in case["checks"]]
        # TC_B_01_CS validates its own BootNotificationRequest, so the sweep adds the types
        # the case did not check itself and leaves that one to the case.
        self.assertIn("tc_b_01_cs: NotifyEventRequest matches the 2.0.1 schema", names)
        self.assertIn("tc_b_01_cs: SecurityEventNotificationRequest matches the 2.0.1 schema", names)
        self.assertIn("tc_b_01_cs: the CSMS's BootNotificationResponse matches the 2.0.1 schema", names)
        self.assertEqual(len(names), len(set(names)), names)
