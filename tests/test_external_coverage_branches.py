"""The coverage derivation follows the branch a real station takes.

A shared helper that branches on ``ctx.cp.external`` reads the station's own state only on the
branch a real station never runs. Counting that read would put the case in the table as one that
cannot run, when it runs today - which is how five O cases were wrongly listed.
"""

from __future__ import annotations

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import external_coverage  # noqa: E402
from ocppconform.cases import _common, o_display  # noqa: E402


class BranchFollowTest(unittest.TestCase):
    def test_a_helper_that_reads_the_station_only_outside_external_mode_reads_nothing(self):
        reads, _resolved = external_coverage._reads(o_display._held)
        self.assertNotIn("display_messages", reads)
        self.assertNotIn("driver_display", reads)

    def test_a_helper_that_reaches_a_missing_member_unconditionally_still_counts(self):
        # _common.energy_transfer_started calls ctx.cp.start_energy_transfer() with no branch.
        reads, _resolved = external_coverage._reads(_common.energy_transfer_started)
        self.assertIn("start_energy_transfer", reads)

    def test_the_cases_that_use_the_branching_helper_are_not_in_the_table(self):
        ids = {row["id"] for row in external_coverage.derive()}
        for case_id in ("TC_O_10_CS", "TC_O_12_CS", "TC_O_17_CS", "TC_O_19_CS", "TC_O_100_CS"):
            self.assertNotIn(case_id, ids)

    def test_a_case_that_reads_the_station_directly_is_still_in_the_table(self):
        ids = {row["id"] for row in external_coverage.derive()}
        self.assertIn("TC_O_06_CS", ids)


if __name__ == "__main__":
    unittest.main()
