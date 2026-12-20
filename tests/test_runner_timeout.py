"""Which budget a case gets: its own, the suite default, or the operator's cap.

A case that watches real clock time declares a timeout longer than the suite default, and
the default must not cut it off. An explicit --case-timeout is a cap the operator asked
for, and a cap that cannot cap is not a cap: it wins even over a case that wanted longer,
and that case then fails, which is the operator's choice and not a surprise.
"""

from __future__ import annotations

import unittest

from ocppconform.cases import all_cases
from ocppconform.runner import SuiteRunner


def _case_with_timeout(timeout: float | None):
    """A real case with the timeout replaced, so the runner sees a known declaration."""
    case = next(case for case in all_cases() if case.id == "TC_A_01_CS")
    return type(case)(
        **{
            **{field: getattr(case, field) for field in case.__dataclass_fields__},
            "timeout": timeout,
        }
    )


class CaseTimeoutTest(unittest.TestCase):
    def test_no_flag_lets_the_case_keep_its_longer_timeout(self) -> None:
        runner = SuiteRunner(case_timeout=40.0)
        self.assertEqual(runner._case_timeout(_case_with_timeout(200.0)), 200.0)

    def test_no_flag_keeps_the_default_when_the_case_declares_less(self) -> None:
        runner = SuiteRunner(case_timeout=40.0)
        self.assertEqual(runner._case_timeout(_case_with_timeout(5.0)), 40.0)
        self.assertEqual(runner._case_timeout(_case_with_timeout(None)), 40.0)

    def test_flag_above_the_declaration_still_wins(self) -> None:
        runner = SuiteRunner(case_timeout=90.0, case_timeout_explicit=True)
        self.assertEqual(runner._case_timeout(_case_with_timeout(60.0)), 90.0)

    def test_flag_below_the_declaration_caps_the_case(self) -> None:
        runner = SuiteRunner(case_timeout=20.0, case_timeout_explicit=True)
        self.assertEqual(runner._case_timeout(_case_with_timeout(200.0)), 20.0)


if __name__ == "__main__":
    unittest.main()
