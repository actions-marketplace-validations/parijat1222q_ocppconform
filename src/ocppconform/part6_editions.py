"""The two debts of a Part 6 Edition 4 run, case by case.

An Edition 4 run must not report a pass for a case that still asserts Edition 3 text.
A conformance tool that says "pass" for a check it did not make is worse than one that
says "red": the point of the edition axis is that a green Edition 4 report means the
station was measured against Edition 4.

Both lists are checked in here, both may only shrink, and
``scripts/part6_edition4_gate.py`` enforces that in CI:

``EXPECTED_FAILURES``
    The Edition 4 assertion is written and the reference station does not meet it yet.
    The case runs under Edition 4 and fails, and the gate accepts exactly these reds.

``NOT_YET_ENCODED``
    The Edition 4 assertion is not written; the body still checks the Edition 3 text.
    Under ``--part6-edition 4`` the runner skips the case, with a reason that says so,
    instead of reporting a pass it cannot support. A case leaves this list when its
    Edition 4 assertion is written, and then either passes or joins
    ``EXPECTED_FAILURES``.

The lists ship inside the package because the skip has to work from an installed
wheel, and they live in one place so the runner and the gate cannot disagree about
what is owed. They are also what makes the Edition 4 job's numbers worth watching:
as ``NOT_YET_ENCODED`` shrinks, Edition 4 coverage rises, and the suite cannot claim
more than it checks.
"""

from __future__ import annotations

#: Cases that run under Edition 4 and fail, because the station does not meet an
#: assertion the case already makes. One line, and the gate accepts no other red.
EXPECTED_FAILURES = frozenset(
    {
        # Edition 4 dropped the Updated/SuspendedEV branch Edition 3 accepted; the case
        # asserts the Ended-only form, and the reference station suspends with an
        # Updated event. See docs/COVERAGE-RECONCILIATION.md.
        "TC_E_22_CS",
    }
)

#: Cases whose Edition 4 assertion is not written yet, by block. The classification of
#: the Edition 3 to Edition 4 diff calls these STATION (Edition 4 adds at least one
#: assertion) or BOTH (the same, plus setup, state or requirement changes), and until
#: the assertion is written the case body checks Edition 3 text and would pass under
#: Edition 4 for the wrong reason.
NOT_YET_ENCODED = frozenset(
    {
        # A - Security
        "TC_A_01_CS",
        "TC_A_07_CS",
        "TC_A_19_CS",
        "TC_A_20_CS",
        "TC_A_23_CS",
        # B - Provisioning
        "TC_B_21_CS",
        "TC_B_22_CS",
        "TC_B_41_CS",
        "TC_B_51_CS",
        "TC_B_52_CS",
        "TC_B_57_CS",
        # C - Authorization
        "TC_C_15_CS",
        "TC_C_26_CS",
        "TC_C_47_CS",
        "TC_C_57_CS",
        # E - Transactions (TC_E_22_CS is above: its assertion is written)
        "TC_E_35_CS",
        "TC_E_37_CS",
        "TC_E_38_CS",
        "TC_E_39_CS",
        "TC_E_41_CS",
        "TC_E_42_CS",
        "TC_E_50_CS",
        "TC_E_51_CS",
        # F - Remote control
        "TC_F_04_CS",
        "TC_F_19_CS",
        # G - Availability
        "TC_G_11_CS",
        "TC_G_17_CS",
        "TC_G_19_CS",
        # J - Meter values
        "TC_J_01_CS",
        "TC_J_02_CS",
        "TC_J_06_CS",
        "TC_J_09_CS",
        # L - Firmware management
        "TC_L_01_CS",
        "TC_L_02_CS",
        "TC_L_03_CS",
        "TC_L_05_CS",
        "TC_L_08_CS",
        "TC_L_10_CS",
        "TC_L_11_CS",
        "TC_L_12_CS",
        "TC_L_14_CS",
        "TC_L_15_CS",
        "TC_L_16_CS",
        # M - ISO 15118 certificate management
        "TC_M_07_CS",
        "TC_M_18_CS",
        # N - Diagnostics
        "TC_N_30_CS",
        "TC_N_36_CS",
    }
)

#: Why a case is skipped under Edition 4. One sentence, because it lands in the report
#: as the reason, and a reader has to be able to tell a skip from a failure.
SKIP_REASON = (
    "Part 6 Edition 4 assertion not implemented yet: this case still checks the Edition 3 "
    "(FINAL 2023-06-30) text, so it is skipped under Edition 4 rather than reported as a pass"
)


def edition4_skip_reason(case_id: str) -> str | None:
    """The skip reason for a case whose Edition 4 assertion is not written, else None."""
    return SKIP_REASON if case_id in NOT_YET_ENCODED else None
