"""The slow transaction-retry cases finish, and finish inside a budget.

These four cases wait on the station's own retry pacing, and they were the reason the
2.0.1 suite took over three minutes: a fixed 8s settle per case on top of a retry backoff
nobody had shortened. The wait is now on the transmissions the case asserts about, with a
budget, so the case ends when the retries have happened instead of when a stopwatch says.

The tests run the cases inside ``asyncio.wait_for``: a case that never finishes fails here
in seconds instead of hanging the suite, which is what a CI run of the whole document
looked like when this was investigated.
"""

from __future__ import annotations

import asyncio
import time
import unittest

from ocppconform import config as config_mod
from ocppconform.cases import all_cases
from ocppconform.runner import SuiteRunner

#: Generous against a loaded CI machine, and far below "never".
CASE_BUDGET_S = 60.0


def _case(case_id: str):
    return next(case for case in all_cases() if case.id == case_id)


async def _run_one(case_id: str):
    cfg = config_mod.set_active(config_mod.load(None))
    runner = SuiteRunner(
        csms_config=cfg.csms_config(),
        cp_config=cfg.cp_config(),
        case_timeout=CASE_BUDGET_S,
    )
    started = time.perf_counter()
    result = await asyncio.wait_for(runner.run([_case(case_id)]), timeout=CASE_BUDGET_S * 2)
    return result.cases[0], time.perf_counter() - started


class RetryCaseBudgetTest(unittest.TestCase):
    def test_a_retried_message_stops_at_the_max_retry_count_within_budget(self) -> None:
        case, elapsed = asyncio.run(_run_one("TC_E_41_CS"))
        self.assertEqual(case.status, "pass", case.error or case.failed_checks)
        self.assertLess(elapsed, CASE_BUDGET_S, f"the case took {elapsed:.1f}s")

    def test_a_message_answered_on_the_second_attempt_stops_there_within_budget(self) -> None:
        case, elapsed = asyncio.run(_run_one("TC_E_42_CS"))
        self.assertEqual(case.status, "pass", case.error or case.failed_checks)
        self.assertLess(elapsed, CASE_BUDGET_S, f"the case took {elapsed:.1f}s")


if __name__ == "__main__":
    unittest.main()
