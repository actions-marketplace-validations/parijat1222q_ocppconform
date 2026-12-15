"""Coverage of the OCPP 2.1 charge-point case list.

The 2.1 test cases are part 6 of the OCPP 2.1 specification, Edition 2
(2025-12-03). That document lists the cases for both roles; the ones whose id ends
in ``_CS`` test the charging station and are the only ones in this list. The
``_CSMS`` cases in the same document test the other side and are out of scope,
exactly as for 2.0.1 and 1.6.

The inventory is parsed from the document's own case headings, so it is the
document's list and not a list of what this suite happens to implement.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import coverage16

INVENTORY_PATH = Path(__file__).parent / "part21_inventory.json"

DOCUMENT = "OCPP 2.1 Part 6 - Test Cases, Edition 2 (2025-12-03)"
SOURCE = "https://openchargealliance.org/downloads/"


def inventory() -> list[dict]:
    return json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))


def build(implemented: list[str], excluded: dict[str, str] | None = None) -> dict:
    """Reconcile the document's list against the case ids the suite registers."""
    return coverage16.build(
        implemented,
        excluded,
        inventory_path=INVENTORY_PATH,
        document=DOCUMENT,
        source=SOURCE,
    )


def render_markdown(report: dict) -> str:
    return coverage16.render_markdown(report)
