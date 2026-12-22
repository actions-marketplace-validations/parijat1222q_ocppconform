"""The shape of the station's cost details, which the 2.1 schema is strict about.

`CostDetailsType.totalCost` is a `TotalCostType`: the groups it charged are `PriceType`s, which
carry a tax breakdown, and `total` is a `TotalPriceType`, which is the amount and nothing else.
Sharing one dict between the two puts `taxRates` where the schema forbids it, which is how
TC_I_121_CS went red on a clamped cost.
"""

from __future__ import annotations

import unittest

from ocppconform.cp import ReferenceChargePoint, Transaction

TARIFF = {
    "currency": "EUR",
    "energy": {"prices": [{"price": 0.5}], "taxRates": [{"type": "t20_0", "tax": 20.0}]},
    "minCost": {"exclTax": 16.0, "inclTax": 17.6, "taxRates": [{"type": "t10_0", "tax": 10.0}]},
}

STATE = {
    "cost": {
        "energy": 2.0,
        "chargingTime": 0.0,
        "idleTime": 0.0,
        "fixed": 0.0,
        "reservationFixed": 0.0,
        "reservationTime": 0.0,
    },
    "charging": 15.0,
    "energy": 4.0,
    "idle": 0.0,
    "fixed_applied": True,
    "reservation_applied": True,
}


def clamped_details() -> dict:
    station = ReferenceChargePoint()
    station._tariff_in_force = lambda evse_id: TARIFF  # the tariff the CSMS set for this session
    station.cost_state[(1, 1)] = STATE
    details = station._cost_details(Transaction(transaction_id="t1", evse_id=1, connector_id=1))
    assert details is not None
    return details


class CostDetailsShapeTest(unittest.TestCase):
    def test_a_clamped_cost_reports_the_amount_in_total_without_a_tax_breakdown(self) -> None:
        total = clamped_details()["totalCost"]
        self.assertEqual(total["typeOfCost"], "MinCost")
        self.assertEqual(set(total["total"]), {"exclTax", "inclTax"})
        self.assertEqual(total["total"]["exclTax"], 16.0)

    def test_the_tax_breakdown_stays_on_the_price_that_was_charged(self) -> None:
        total = clamped_details()["totalCost"]
        self.assertEqual([rate["type"] for rate in total["fixed"]["taxRates"]], ["t10_0"])

    def test_the_total_is_not_the_same_object_as_the_fixed_price(self) -> None:
        total = clamped_details()["totalCost"]
        self.assertIsNot(total["fixed"], total["total"])


if __name__ == "__main__":
    unittest.main()
