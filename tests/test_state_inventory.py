"""The station's per-connector state, and the reset that has to cover all of it.

A conformance run shares one station across every case, so whatever a case leaves on a
connector is the next case's starting state. The reset is only as complete as the list it works
from, and a list written from memory goes stale the moment the station grows a field:
``ev_timeout_ended`` was left out of it, and a case three blocks later failed for a session it
had not started.

This file reads the station's own source rather than a list somebody remembered, so the next
person who adds per-connector state is told here, by a test, instead of by a case that fails for
a reason it did not cause.
"""

from __future__ import annotations

import ast
import asyncio
import pathlib
import unittest

from ocppconform import cp as cp_module
from ocppconform.cp import (
    RESET_BY_NAME,
    RESET_EXEMPT,
    RESET_PER_CONNECTOR,
    RESET_PER_SESSION,
    RESET_STATION_LATCHES,
    ChargePointConfig,
    ReferenceChargePoint,
)

CP_SOURCE = pathlib.Path(cp_module.__file__).with_name("cp.py")

#: Everything a reset covers, however it covers it: the three lists it works from, the state it
#: clears by name, and the decisions not to clear something.
COVERED = frozenset(RESET_PER_CONNECTOR) | frozenset(RESET_PER_SESSION) | frozenset(
    RESET_STATION_LATCHES
) | frozenset(RESET_BY_NAME) | frozenset(RESET_EXEMPT)


def _per_connector_attributes() -> dict[str, str]:
    """The station's own per-connector containers, read from its ``__init__``.

    A per-connector container is one keyed by (evse_id, connector_id): the thing a run shares
    between cases and a reset therefore has to clear. Keyed by idToken or by EVSE alone is not
    the same state and is listed separately where it needs clearing.
    """
    tree = ast.parse(CP_SOURCE.read_text(encoding="utf-8"))
    station = next(
        node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "ReferenceChargePoint"
    )
    init = next(
        node for node in station.body if isinstance(node, ast.FunctionDef) and node.name == "__init__"
    )
    found: dict[str, str] = {}
    for node in ast.walk(init):
        if not isinstance(node, ast.AnnAssign):
            continue
        target = node.target
        if not (
            isinstance(target, ast.Attribute)
            and isinstance(target.value, ast.Name)
            and target.value.id == "self"
        ):
            continue
        annotation = ast.unparse(node.annotation)
        if "tuple[int, int]" in annotation and ("dict[" in annotation or "set[" in annotation):
            found[target.attr] = annotation
    return found


class StateInventoryTest(unittest.TestCase):
    def test_every_per_connector_attribute_is_reset_or_exempt(self):
        declared = _per_connector_attributes()
        self.assertTrue(declared, "no per-connector state was found in the station's source")
        missing = sorted(set(declared) - COVERED)
        self.assertEqual(
            missing,
            [],
            "per-connector state that no reset clears and no exemption names: "
            f"{missing}. Add each one to RESET_PER_CONNECTOR, RESET_PER_SESSION or "
            "RESET_STATION_LATCHES in cp.py, or to RESET_EXEMPT with the reason it stays.",
        )

    def test_every_listed_name_is_an_attribute_of_the_station(self):
        station = ReferenceChargePoint(ChargePointConfig(identity="CP001"))
        for name in (
            *RESET_PER_CONNECTOR,
            *RESET_PER_SESSION,
            *RESET_STATION_LATCHES,
            *RESET_BY_NAME,
            *RESET_EXEMPT,
        ):
            self.assertTrue(hasattr(station, name), f"{name} is listed but the station has no such state")

    def test_every_exemption_says_why(self):
        for name, reason in RESET_EXEMPT.items():
            self.assertGreaterEqual(
                len(reason.split()), 6, f"{name} is exempt with no reason worth the name: {reason!r}"
            )

    def test_the_reset_clears_what_the_lists_name(self):
        from ocppconform.cp import Transaction

        async def scenario():
            station = ReferenceChargePoint(ChargePointConfig(identity="CP001"))
            key = (1, 1)
            station.transactions[key] = Transaction(
                transaction_id="TX-1", evse_id=1, connector_id=1
            )
            for name in RESET_PER_CONNECTOR:
                if name == "transactions":
                    continue
                held = getattr(station, name)
                if isinstance(held, set):
                    held.add(key)
                else:
                    held[key] = object()
            for name in RESET_PER_SESSION:
                getattr(station, name)["TOKEN"] = object()
            for name in RESET_STATION_LATCHES:
                setattr(station, name, True)
            station.evse_power[1] = 11000.0
            station.driver_display["total_cost"] = 3.5
            await station.reset_connector(1, 1)
            return station, key

        station, key = asyncio.run(scenario())
        for name in RESET_PER_CONNECTOR:
            self.assertNotIn(key, getattr(station, name), f"{name} survived the reset")
        for name in RESET_PER_SESSION:
            self.assertEqual(getattr(station, name), {}, f"{name} survived the reset")
        for name in RESET_STATION_LATCHES:
            self.assertIs(getattr(station, name), False, f"{name} survived the reset")
        self.assertNotIn(1, station.evse_power, "the EVSE power a session delivered survived the reset")
        self.assertNotIn("total_cost", station.driver_display, "the cost on the driver display survived")


class UnplugClearsTheSessionTest(unittest.TestCase):
    """A cable pulled ends the session, including the start points the session had satisfied."""

    def test_signed_data_does_not_outlive_the_cable(self):
        station = ReferenceChargePoint(ChargePointConfig(identity="CP001"))
        station.evs[(1, 1)].data_signed = True

        async def scenario():
            await station.unplug(1, 1)

        asyncio.run(scenario())
        self.assertFalse(
            station.evs[(1, 1)].data_signed,
            "a signature from the session before still satisfies TxStartPoint DataSigned",
        )


if __name__ == "__main__":
    unittest.main()
