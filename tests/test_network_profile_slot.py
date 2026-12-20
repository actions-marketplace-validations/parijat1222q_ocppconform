"""Every network profile a case writes goes into the slot the suite reserved.

A network profile cannot be read back: neither edition has a message that returns one, so a
slot a case writes cannot be restored. The suite therefore writes only the slot netprofile.py
reserves for it, and leaves it pointing at the CSMS the station is connected to. A case that
wrote another slot would change where a real station connects, permanently.

This is checked statically, over the case sources, so the next case that writes slot 2 is
caught before it runs against anybody's charge point.
"""

from __future__ import annotations

import ast
import pathlib
import unittest

CASES = pathlib.Path(__file__).resolve().parents[1] / "src/ocppconform"

#: Slots a case may name literally, with the reason it is not a real slot.
ALLOWED_LITERALS = {
    999: "a configuration slot that does not exist, written to check the station rejects it",
}


def _slot_of(payload: ast.expr) -> str | None:
    """The slot a SetNetworkProfile payload names, as source text, or None when unreadable."""
    # The payload is built by a helper such as _profile(slot, url), whose first argument is the
    # slot. Anything else is reported rather than guessed at.
    if not isinstance(payload, ast.Call):
        return None
    # The slot is the first positional argument, or a keyword named "slot" in the helpers
    # that name their arguments.
    first = payload.args[0] if payload.args else None
    for keyword in payload.keywords:
        if keyword.arg == "slot":
            first = keyword.value
            break
    if isinstance(first, ast.Name):
        return first.id
    if isinstance(first, ast.Constant):
        return str(first.value)
    return None


class NetworkProfileSlotTest(unittest.TestCase):
    def test_every_set_network_profile_names_the_reserved_slot(self) -> None:
        seen: list[tuple[str, int, str]] = []
        for path in sorted(list(CASES.glob("cases/*.py")) + list(CASES.glob("cases21/*.py"))):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                name = getattr(node.func, "attr", getattr(node.func, "id", ""))
                if name != "send":
                    continue
                if not node.args or not isinstance(node.args[0], ast.Constant):
                    continue
                if node.args[0].value != "SetNetworkProfile":
                    continue
                if len(node.args) < 2 or not isinstance(node.args[1], ast.Call):
                    continue
                slot = _slot_of(node.args[1])
                seen.append((path.name, node.lineno, slot or "<unreadable>"))

        self.assertTrue(seen, "no SetNetworkProfile call was found, so this test checks nothing")
        problems = []
        for filename, lineno, slot in seen:
            if slot == "RESERVED_SLOT":
                continue
            if slot.isdigit() and int(slot) in ALLOWED_LITERALS:
                continue
            problems.append(f"{filename}:{lineno} writes slot {slot}")
        self.assertEqual(
            problems,
            [],
            "a case wrote a network profile slot the suite does not own: " + "; ".join(problems),
        )


if __name__ == "__main__":
    unittest.main()
