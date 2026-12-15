"""The OCPP 2.1 case list, recorded before any of its cases exist."""

from __future__ import annotations

import unittest

from ocppconform import coverage21


class Transport21Test(unittest.TestCase):
    def test_the_station_speaks_the_2_1_subprotocol_and_boots(self) -> None:
        import asyncio

        from ocppconform.cp21 import ReferenceChargePoint21
        from ocppconform.csms21 import MockCSMS21

        async def run() -> tuple[str, str]:
            csms = MockCSMS21()
            cp = ReferenceChargePoint21()
            await csms.start()
            try:
                await cp.connect(csms.url)
                boot = await cp.boot()
                subprotocol = csms.session.subprotocol if csms.session else ""
                return subprotocol, str(boot.get("status"))
            finally:
                await cp.close()
                await csms.stop()

        subprotocol, status = asyncio.run(run())
        self.assertEqual(subprotocol, "ocpp2.1")
        self.assertEqual(status, "Accepted")

    def test_the_action_set_is_the_documents_set(self) -> None:
        from ocppconform.cp21 import ACTIONS_21, action_names, new_in_21

        names = action_names()
        self.assertEqual(len(names), 90)
        self.assertEqual(len(set(names)), 90)
        self.assertEqual(len(new_in_21()), 26)
        for name in new_in_21():
            self.assertIn(name, ACTIONS_21)


class Inventory21Test(unittest.TestCase):
    def test_the_inventory_is_the_documents_charge_point_cases(self) -> None:
        rows = coverage21.inventory()
        self.assertEqual(len(rows), 578)
        ids = [row["id"] for row in rows]
        self.assertEqual(len(ids), len(set(ids)), "the inventory repeats a case id")
        for row in rows:
            self.assertTrue(row["id"].startswith("TC_"), row["id"])
            self.assertTrue(row["id"].endswith("_CS"), f"{row['id']} is not a charge-point case")
            self.assertFalse(row["id"].endswith("_CSMS"), f"{row['id']} is a CSMS case")
            self.assertIn(row["block"], "ABCDEFGHIJKLMNOPQRS", row["id"])
            self.assertTrue(row["name"].strip(), row["id"])

    def test_registered_cases_are_the_documents_cases(self) -> None:
        from ocppconform import runner21

        rows = {row["id"] for row in coverage21.inventory()}
        cases = runner21.register_all()
        self.assertTrue(cases)
        for case in cases:
            self.assertIn(case.id, rows, f"{case.id} is not a charge-point case of the 2.1 document")
            self.assertEqual(getattr(case, "protocol", ""), "2.1")
        report = coverage21.build([case.id for case in cases])
        self.assertEqual(report["counts"]["implemented"], len(cases))
        self.assertEqual(report["counts"]["document"], 578)

    def test_coverage_starts_with_every_case_unimplemented(self) -> None:
        counts = coverage21.build([])["counts"]
        self.assertEqual(counts["document"], 578)
        self.assertEqual(counts["implemented"], 0)
        self.assertEqual(counts["not_implemented"], 578)

    def test_coverage_accounts_for_every_case_when_all_are_implemented(self) -> None:
        counts = coverage21.build([row["id"] for row in coverage21.inventory()])["counts"]
        self.assertEqual(counts["implemented"], 578)
        self.assertEqual(counts["accounted"], 578)
        self.assertEqual(counts["not_implemented"], 0)


if __name__ == "__main__":
    unittest.main()
