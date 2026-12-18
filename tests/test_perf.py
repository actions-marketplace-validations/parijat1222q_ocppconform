"""The six certificate performance parameters, measured from recorded frames.

The definitions are OCA's (2.0.1 Test Procedure v3.2.1, section 8.2.1). These tests pin
the boundaries that are easy to get wrong: which request/response pairs count, that a
report request is timed to the page that ends its batch, and that a RemoteStop answered
while the EV is still connected is not the end of the transaction.

They are written against unittest, like the rest of this suite: `python -m unittest
discover -s tests` is what CI runs, and it has no pytest to install.
"""

from __future__ import annotations

import unittest

from ocppconform import perf
from ocppconform.trace import FrameRecord


def frame(t, direction, kind, action=None, uid="x", payload=None, case_id=None):
    return FrameRecord(
        index=int(t * 1000),
        t=t,
        at="",
        direction=direction,
        kind=kind,
        action=action,
        unique_id=uid,
        payload=payload or {},
        case_id=case_id,
    )


def by_name(samples, needle):
    for row in samples:
        if needle in row.name:
            return row
    raise AssertionError(f"no parameter matching {needle!r}")


class PerfTest(unittest.TestCase):
    def test_a_csms_request_is_timed_to_its_own_answer(self):
        frames = [
            frame(1.000, "csms->cp", "CALL", "Reset", uid="a"),
            frame(1.250, "cp->csms", "CALLRESULT", uid="a"),
        ]
        samples = perf.measure(frames)
        self.assertEqual(len(by_name(samples, "triggered function time (non reporting)").samples_ms), 1)
        self.assertAlmostEqual(
            by_name(samples, "triggered function time (non reporting)").samples_ms[0], 250.0, places=6
        )
        self.assertAlmostEqual(by_name(samples, "OCPP response time").samples_ms[0], 250.0, places=6)

    def test_authorize_counts_in_its_own_parameter_and_not_in_response_time(self):
        frames = [
            frame(2.000, "csms->cp", "CALL", "Authorize", uid="auth"),
            frame(2.400, "cp->csms", "CALLRESULT", uid="auth"),
        ]
        samples = perf.measure(frames)
        self.assertAlmostEqual(by_name(samples, "Response time Authorize").samples_ms[0], 400.0, places=6)
        # Authorize is excluded from the general response time, as the procedure says.
        self.assertEqual(by_name(samples, "OCPP response time").samples_ms, [])

    def test_request_start_transaction_is_excluded_from_response_time(self):
        frames = [
            frame(3.000, "csms->cp", "CALL", "RequestStartTransaction", uid="start"),
            frame(3.100, "cp->csms", "CALLRESULT", uid="start"),
        ]
        self.assertEqual(by_name(perf.measure(frames), "OCPP response time").samples_ms, [])

    def test_an_answered_report_request_is_timed_to_the_page_that_ends_the_batch(self):
        frames = [
            frame(4.000, "csms->cp", "CALL", "GetReport", uid="rep"),
            frame(4.100, "cp->csms", "CALL", "NotifyReport", uid="n1", payload={"tbc": True}),
            frame(4.700, "cp->csms", "CALL", "NotifyReport", uid="n2", payload={"tbc": False}),
        ]
        reporting = by_name(perf.measure(frames), "asynchronous reporting")
        self.assertEqual(len(reporting.samples_ms), 1)
        self.assertAlmostEqual(reporting.samples_ms[0], 700.0, places=6)

    def test_a_continued_report_batch_is_timed_to_its_last_page(self):
        frames = [
            frame(8.000, "csms->cp", "CALL", "GetReport", uid="rep"),
            frame(8.100, "cp->csms", "CALL", "NotifyReport", payload={"tbc": True}),
            frame(8.900, "cp->csms", "CALL", "NotifyReport", payload={"tbc": True}),
            frame(9.500, "cp->csms", "CALL", "NotifyReport", payload={"tbc": False}),
            # A later report belongs to other work in the same case and must not be timed in.
            frame(40.000, "cp->csms", "CALL", "NotifyReport", payload={}),
        ]
        reporting = by_name(perf.measure(frames), "asynchronous reporting")
        self.assertEqual(len(reporting.samples_ms), 1)
        self.assertAlmostEqual(reporting.samples_ms[0], 1500.0, places=6)

    def test_remote_start_is_timed_to_the_remote_start_transaction_event(self):
        frames = [
            frame(5.000, "csms->cp", "CALL", "RequestStartTransaction", uid="start"),
            frame(5.200, "cp->csms", "CALLRESULT", uid="start"),
            frame(5.600, "cp->csms", "CALL", "TransactionEvent", payload={"triggerReason": "RemoteStart"}),
        ]
        start = by_name(perf.measure(frames), "RequestStartTransactionRequest")
        self.assertEqual(len(start.samples_ms), 1)
        self.assertAlmostEqual(start.samples_ms[0], 600.0, places=6)

    def test_remote_stop_ignores_a_transaction_event_while_the_ev_is_still_connected(self):
        frames = [
            frame(6.000, "csms->cp", "CALL", "RequestStopTransaction", uid="stop"),
            frame(
                6.300,
                "cp->csms",
                "CALL",
                "TransactionEvent",
                payload={"triggerReason": "RemoteStop", "transactionInfo": {"chargingState": "EVConnected"}},
            ),
            frame(
                7.100,
                "cp->csms",
                "CALL",
                "TransactionEvent",
                payload={"triggerReason": "RemoteStop", "transactionInfo": {"chargingState": "EVDisconnected"}},
            ),
        ]
        end = by_name(perf.measure(frames), "RequestStopTransactionRequest")
        self.assertEqual(len(end.samples_ms), 1)
        self.assertAlmostEqual(end.samples_ms[0], 1100.0, places=6)

    def test_a_parameter_with_no_matching_messages_is_reported_as_unmeasured(self):
        summary = perf.summarise(perf.measure([]))
        self.assertEqual(len(summary["parameters"]), 6)
        for row in summary["parameters"]:
            self.assertEqual(row["samples"], 0)
            self.assertIsNone(row["median_ms"])
            self.assertIsNone(row["p95_ms"])
            self.assertIsNone(row["max_ms"])
        self.assertIn("machine", summary["measured_on"])

    def test_summary_reports_median_nearest_rank_p95_and_max_in_milliseconds(self):
        samples = [perf.Samples("p", "d")]
        samples[0].samples_ms = [10.0, 20.0, 30.0]
        row = perf.summarise(samples)["parameters"][0]
        self.assertEqual(row["samples"], 3)
        self.assertAlmostEqual(row["median_ms"], 20.0, places=6)
        self.assertAlmostEqual(row["max_ms"], 30.0, places=6)
        # Nearest-rank: a value the run produced, not an interpolation between two.
        self.assertAlmostEqual(row["p95_ms"], 30.0, places=6)


if __name__ == "__main__":
    unittest.main()
