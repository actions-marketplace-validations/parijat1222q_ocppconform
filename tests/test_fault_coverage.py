"""The rule every case in every protocol answers to: one fault, its own check.

A case that declares no fault cannot be shown to fail, and a fault whose
expected case or expected check is wrong makes the fault matrix lie. Both are
cheap to check here, for all three documents at once, so a case cannot be added
without them.
"""

from __future__ import annotations

import unittest

from ocppconform.cases import all_cases
from ocppconform.cases21 import all_cases21
from ocppconform.faults import CATALOGUE
from ocppconform.runner16 import register_all


def registries() -> dict[str, list]:
    return {"1.6": register_all(), "2.0.1": all_cases(), "2.1": all_cases21()}


class EveryCaseOwnsAFaultTest(unittest.TestCase):
    def test_no_case_runs_without_a_fault(self) -> None:
        for protocol, cases in registries().items():
            with self.subTest(protocol=protocol):
                missing = [case.id for case in cases if getattr(case, "fault", None) is None]
                self.assertEqual([], missing, f"{protocol} cases without a fault: {missing}")

    def test_every_fault_names_its_own_case_and_check(self) -> None:
        for protocol, cases in registries().items():
            for case in cases:
                fault = getattr(case, "fault", None)
                if fault is None:
                    continue
                with self.subTest(protocol=protocol, case=case.id):
                    self.assertEqual(case.id, fault.expected_case)
                    self.assertTrue(fault.expected_check.strip(), "the fault names no check")

    def test_every_fault_is_in_the_catalogue_under_its_own_name(self) -> None:
        for protocol, cases in registries().items():
            for case in cases:
                fault = getattr(case, "fault", None)
                if fault is None:
                    continue
                with self.subTest(protocol=protocol, case=case.id):
                    self.assertIn(fault.name, CATALOGUE)
                    self.assertEqual(fault, CATALOGUE[fault.name])

    def test_each_fault_belongs_to_one_case_within_a_protocol(self) -> None:
        # A 2.0.1 case and its 2.1 twin carry the same id and may carry the same fault, so
        # the rule is per protocol: inside one registry a fault name belongs to one case.
        for protocol, cases in registries().items():
            owners: dict[str, list[str]] = {}
            for case in cases:
                fault = getattr(case, "fault", None)
                if fault is not None:
                    owners.setdefault(fault.name, []).append(case.id)
            shared = {name: ids for name, ids in owners.items() if len(ids) > 1}
            with self.subTest(protocol=protocol):
                self.assertEqual({}, shared, f"{protocol}: one fault name shared by several cases: {shared}")


if __name__ == "__main__":
    unittest.main()
