"""A close frame the standard forbids is a protocol error, not a shutdown.

RFC 6455 7.4.1 reserves 1004 and forbids 1005, 1006 and 1015 on the wire; 7.4.2 leaves
1016-2999 unassigned. The suite accepted any of them as an ordinary close, so a station
that ended a connection with 1006 or 1015 was read as having closed cleanly.
"""

from __future__ import annotations

import unittest

from ocppconform import ws


class CloseCodeTest(unittest.TestCase):
    def test_the_codes_a_peer_may_send_are_allowed(self) -> None:
        for code in (1000, 1001, 1002, 1003, 1007, 1008, 1009, 1010, 1011, 1012, 1013, 1014, 3000, 3999, 4999):
            self.assertTrue(ws.close_code_allowed(code), code)

    def test_the_forbidden_and_unassigned_codes_are_refused(self) -> None:
        for code in (999, 1004, 1005, 1006, 1015, 1016, 2000, 2999, 5000, 65535):
            self.assertFalse(ws.close_code_allowed(code), code)


if __name__ == "__main__":
    unittest.main()
