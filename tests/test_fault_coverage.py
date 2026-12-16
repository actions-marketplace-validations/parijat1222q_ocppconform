"""The rule every case in every protocol answers to: one fault, its own check.

A case that declares no fault cannot be shown to fail, and a fault whose
expected case or expected check is wrong makes the fault matrix lie. Both are
cheap to check here, for all three documents at once, so a case cannot be added
without them.
"""

from __future__ import annotations

import unittest
from dataclasses import replace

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
                    # The registry stamps the protocol the fault was registered for.
                    self.assertEqual(
                        replace(fault, protocol=None), replace(CATALOGUE[fault.name], protocol=None)
                    )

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


class EachProtocolNamesItsOwnDocumentTest(unittest.TestCase):
    """A report says which document it ran, and its coverage block agrees."""

    def test_the_2_1_runner_names_the_2_1_document(self) -> None:
        from ocppconform import coverage21
        from ocppconform.runner21 import SuiteRunner21

        self.assertEqual("2.1", SuiteRunner21.ocpp_version)
        self.assertEqual(coverage21.DOCUMENT, SuiteRunner21.part6_document)
        report = SuiteRunner21()._coverage()
        self.assertEqual(coverage21.DOCUMENT, report["document"])
        self.assertEqual(len(coverage21.inventory()), report["counts"]["document"])

    def test_the_2_0_1_runner_names_the_2_0_1_document(self) -> None:
        from ocppconform import coverage, runner

        self.assertEqual("2.0.1", runner.SuiteRunner.ocpp_version)
        report = runner.SuiteRunner()._coverage()
        self.assertEqual(report["document"], runner.SuiteRunner.part6_document)
        self.assertEqual(coverage.DOCUMENT, report["document"])
        # Every row of the inventory is a charge-point case: a CSMS-side case at the same
        # table number in another edition is a different case and is not in this list.
        inventory = coverage.load_inventory()
        self.assertTrue(all(row["id"].endswith("_CS") for row in inventory))
        self.assertEqual(len(inventory), report["counts"]["document"])
        self.assertEqual(report["counts"]["document"], report["counts"]["implemented"])

    def test_the_1_6_report_names_the_1_6_document(self) -> None:
        from ocppconform import coverage16

        self.assertEqual("OCPP 1.6 Test case document OCTT, 2026-02", coverage16.DOCUMENT)
        report = coverage16.build([case.id for case in register_all()])
        self.assertEqual(107, report["counts"]["document"])
        self.assertEqual(107, report["counts"]["implemented"])


class CoverageGateTest(unittest.TestCase):
    """The pipeline gate names the charge-point cases the document defines but the suite lacks."""

    def test_the_gap_lists_the_missing_ids(self) -> None:
        import types

        from ocppconform.cli import _coverage_gap

        result = types.SimpleNamespace(
            coverage={
                "cases": [
                    {"id": "TC_X_1_CS", "status": "implemented"},
                    {"id": "TC_X_2_CS", "status": "not_implemented"},
                    {"id": "TC_X_3_CS", "status": "excluded"},
                ]
            }
        )
        self.assertEqual(["TC_X_2_CS"], _coverage_gap(result))

    def test_a_full_document_has_no_gap(self) -> None:
        from ocppconform import coverage16
        from ocppconform.cli import _coverage_gap
        from ocppconform.runner import SuiteResult

        report = coverage16.build([case.id for case in register_all()])
        result = SuiteResult(
            cases=[],
            started_at="",
            finished_at="",
            duration_s=0.0,
            target="",
            faults=[],
            case_timeout_s=0.0,
            coverage=report,
            ocpp_version="1.6",
            part6_document=coverage16.DOCUMENT,
        )
        self.assertEqual([], _coverage_gap(result))

    def test_the_ci_command_offers_the_gate(self) -> None:
        from ocppconform.cli import build_parser

        args = build_parser().parse_args(["ci", "--require-coverage"])
        self.assertTrue(args.require_coverage)
        self.assertFalse(build_parser().parse_args(["ci"]).require_coverage)


class ProfileSummaryTest(unittest.TestCase):
    """The Part 5 view joins the matrix to the run without conflating the two."""

    def test_a_full_registry_implements_every_mandatory_case(self) -> None:
        from ocppconform import profiles

        for protocol, cases in (("2.0.1", all_cases()), ("2.1", all_cases21())):
            with self.subTest(protocol=protocol):
                ids = [case.id for case in cases]
                report = profiles.summary(protocol, ids, ids)
                self.assertIsNotNone(report)
                self.assertEqual(report["mandatory_distinct"], report["mandatory_implemented"])
                self.assertEqual(report["mandatory_distinct"], report["mandatory_passed"])

    def test_a_scoped_run_does_not_shrink_the_suite(self) -> None:
        from ocppconform import profiles

        everything = [case.id for case in all_cases()]
        scoped = profiles.summary("2.0.1", everything, everything[:5])
        self.assertEqual(5, scoped["mandatory_passed"] if len(everything[:5]) <= 5 else scoped["mandatory_passed"])
        self.assertEqual(scoped["mandatory_distinct"], scoped["mandatory_implemented"])
        self.assertLessEqual(scoped["mandatory_passed"], scoped["mandatory_distinct"])

    def test_a_protocol_without_a_matrix_reports_nothing(self) -> None:
        from ocppconform import profiles

        self.assertIsNone(profiles.summary("1.6", [], []))

    def test_the_matrix_totals_match_the_documents(self) -> None:
        from ocppconform import profiles

        self.assertEqual(163, len({
            row["id"] for row in profiles.matrix("2.0.1")["rows"] if row["cs"] == profiles.MANDATORY
        }))
        self.assertEqual(173, len({
            row["id"] for row in profiles.matrix("2.1")["rows"] if row["cs"] == profiles.MANDATORY
        }))


class ComparisonCoverageTest(unittest.TestCase):
    """A comparison says when the suite lost or gained a case of the document."""

    def _doc(self, *, not_implemented: bool, passed: int) -> dict:
        coverage = {
            "document": "OCPP 2.1 Part 6 - Test Cases, Edition 2 (2025-12-03)",
            "counts": {"document": 2, "implemented": 1 if not_implemented else 2,
                       "excluded": 0, "not_implemented": 1 if not_implemented else 0, "accounted": 1},
            "cases": [
                {"id": "TC_X_1_CS", "status": "implemented"},
                {"id": "TC_X_2_CS", "status": "not_implemented" if not_implemented else "implemented"},
            ],
        }
        profiles = {
            "mandatory_distinct": 2,
            "profiles": [{"profile": "Core", "mandatory": 2, "mandatory_passed": passed}],
        }
        return {
            "suite": {"version": "1.0.0", "ocpp_version": "2.1"},
            "run": {"started_at": "2026-12-16T00:00:00Z"},
            "summary": {"total": 1, "passed": 1, "failed": 0, "errors": 0},
            "coverage": coverage,
            "profiles": profiles,
            "cases": [{"id": "TC_X_1_CS", "status": "pass", "checks": []}],
        }

    def test_losing_a_case_is_a_coverage_change_and_not_ok(self) -> None:
        from ocppconform.ci import compare_documents

        baseline = self._doc(not_implemented=False, passed=2)
        current = self._doc(not_implemented=True, passed=1)
        comparison = compare_documents(baseline, current)
        self.assertEqual([{"id": "TC_X_2_CS", "from": "implemented", "to": "not_implemented", "name": ""}],
                         comparison.coverage_changes)
        self.assertFalse(comparison.ok)
        self.assertEqual([{"profile": "Core", "mandatory_passed_from": 2, "mandatory_passed_to": 1, "delta": -1}],
                         comparison.profile_changes)
        text = __import__("ocppconform.ci", fromlist=["render_comparison"]).render_comparison(comparison)
        self.assertIn("implemented -> not implemented", text)
        self.assertIn("mandatory passed 2 -> 1 (-1)", text)

    def test_gaining_a_case_is_reported_and_still_ok(self) -> None:
        from ocppconform.ci import compare_documents

        comparison = compare_documents(self._doc(not_implemented=True, passed=1), self._doc(not_implemented=False, passed=2))
        self.assertTrue(comparison.ok)
        self.assertEqual("implemented", comparison.coverage_changes[0]["to"])

    def test_two_documents_are_named_as_such(self) -> None:
        from ocppconform.ci import compare_documents, render_comparison

        baseline = self._doc(not_implemented=False, passed=2)
        current = self._doc(not_implemented=False, passed=2)
        current["coverage"]["document"] = "OCPP 2.0.1 Part 6 - Test Cases, FINAL, 2023-06-30"
        comparison = compare_documents(baseline, current)
        self.assertTrue(comparison.documents_differ)
        text = render_comparison(comparison)
        self.assertIn("different documents", text)
        same = compare_documents(baseline, self._doc(not_implemented=False, passed=2))
        self.assertFalse(same.documents_differ)


class FaultMatrixScopeTest(unittest.TestCase):
    """A matrix for one document never runs another document's fault."""

    def test_each_protocol_gets_one_fault_per_case(self) -> None:
        from ocppconform.cli import _faults_for

        for protocol, cases in (("2.0.1", all_cases()), ("2.1", all_cases21()), ("1.6", register_all())):
            with self.subTest(protocol=protocol):
                self.assertEqual(len(cases), len(_faults_for(protocol)))

    def test_a_twin_fault_stays_with_its_own_protocol(self) -> None:
        from ocppconform.cli import _faults_for
        from ocppconform.faults import CATALOGUE, PROTOCOLS

        for name in _faults_for("2.0.1"):
            self.assertIn("2.0.1", PROTOCOLS.get(name, set()), name)
        for name in _faults_for("2.1"):
            self.assertIn("2.1", PROTOCOLS.get(name, set()), name)
        # A fault that exists only for 2.1 must not appear in the 2.0.1 matrix.
        only21 = {name for name, protos in PROTOCOLS.items() if protos == {"2.1"}}
        self.assertTrue(only21)
        self.assertFalse(only21 & set(_faults_for("2.0.1")))
        for name in only21:
            self.assertIn(name, CATALOGUE)
