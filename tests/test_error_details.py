"""The CALLERROR's errorDetails element.

OCPP-J gives the fourth element of a CALLERROR a JSON object: ``{}`` when there is
nothing to add. A null there is a wire violation, and the suite both sent and accepted
one: its own CALLERRORs carried ``null`` and a station's were parsed without a look.
"""

from __future__ import annotations

import json
import unittest

from ocppconform import rpc
from ocppconform.trace import Trace


class ErrorDetailsTest(unittest.TestCase):
    def test_our_own_callerror_sends_an_empty_object_not_null(self) -> None:
        message = rpc.CallError("abc123", "NotSupported", "no such action")
        sent = json.loads(rpc.encode(message))
        self.assertEqual(sent, [4, "abc123", "NotSupported", "no such action", {}])
        # What goes on the wire is valid even though nothing was given: a CALLERROR we
        # send never carries null there.
        self.assertTrue(rpc.decode(json.dumps(sent)).details_ok)

    def test_a_callerror_that_carries_details_keeps_them(self) -> None:
        message = rpc.CallError("abc123", "FormatViolation", "bad payload", {"field": "idToken"})
        self.assertEqual(json.loads(rpc.encode(message))[4], {"field": "idToken"})

    def test_a_parsed_callerror_keeps_its_error_details(self) -> None:
        parsed = rpc.decode(json.dumps([4, "abc123", "NotSupported", "no such action", {"a": 1}]))
        self.assertEqual(parsed.details, {"a": 1})
        self.assertTrue(parsed.details_ok)

    def test_a_null_error_details_from_a_station_is_visible_as_a_violation(self) -> None:
        parsed = rpc.decode(json.dumps([4, "abc123", "NotSupported", "no such action", None]))
        self.assertFalse(parsed.details_ok)

    def test_the_trace_keeps_the_error_details(self) -> None:
        trace = Trace()
        trace.record("cp->csms", rpc.decode(json.dumps([4, "abc123", "NotSupported", "no", {"a": 1}])))
        trace.record("cp->csms", rpc.decode(json.dumps([4, "def456", "InternalError", "no", None])))
        first, second = trace.frames
        self.assertEqual(first.error_details, {"a": 1})
        self.assertTrue(first.error_details_ok)
        self.assertIsNone(second.error_details)
        self.assertFalse(second.error_details_ok)
        self.assertEqual(trace.to_dict()[0]["error_details"], {"a": 1})

    def test_a_callresult_has_no_error_details_verdict(self) -> None:
        trace = Trace()
        trace.record("cp->csms", rpc.decode(json.dumps([3, "abc123", {"status": "Accepted"}])))
        self.assertIsNone(trace.frames[0].error_details_ok)


if __name__ == "__main__":
    unittest.main()
