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
EXPECTED_FAILURES: frozenset[str] = frozenset()
# Empty on purpose. TC_E_22_CS was its only entry: Edition 4 dropped the
# Updated/SuspendedEV branch Edition 3 accepted, the case asserts the Ended form, and the
# reference station used to suspend with an Updated event. The station now ends the
# transaction with EVConnected and StoppedByEV when TxStopPoint names EnergyTransfer, so
# the case passes under both editions and the list has nothing left to excuse. An entry
# here means a real charge point may fail the case and the suite knows why.

#: Cases whose Edition 4 assertion is not written yet, by block. The classification of
#: the Edition 3 to Edition 4 diff calls these STATION (Edition 4 adds at least one
#: assertion) or BOTH (the same, plus setup, state or requirement changes), and until
#: the assertion is written the case body checks Edition 3 text and would pass under
#: Edition 4 for the wrong reason.
NOT_YET_ENCODED = frozenset(
    {
        # A - Security
        # B - Provisioning
        # A - Security, B - Provisioning, C - Authorization: the A-D survey found an Edition 4
        # assertion these five do not make.
        "TC_A_05_CS",
        "TC_B_53_CS",
        "TC_C_04_CS",
        "TC_C_17_CS",
        "TC_C_34_CS",
        # E - Transactions, G - Availability: the E-I survey found an Edition 4 assertion
        # these cases do not make. TC_E_09_CS is the clearest: Edition 4 empties its tool
        # validations ("N/a") and moves everything into the reusable states. TC_G_14_CS is the
        # same assertion as TC_G_11_CS, which already has a branch. TC_E_14_CS has the shape of
        # TC_E_37_CS, whose branch widens stoppedReason to a second accepted value.
        "TC_E_01_CS",
        "TC_E_09_CS",
        "TC_E_10_CS",
        "TC_E_12_CS",
        "TC_E_13_CS",
        "TC_E_14_CS",
        "TC_E_31_CS",
        "TC_E_52_CS",
        "TC_G_14_CS",
        # J - Meter values, L - Firmware management, N - Diagnostics: the J-P survey found
        # these carry an Edition 4 assertion that is not written here. TC_J_03_CS and
        # TC_J_08_CS carry more than the location rule their siblings have; TC_L_13_CS also
        # needs a relaxation, because Edition 4 no longer asks for InstallRebooting.
        "TC_J_03_CS",
        "TC_J_04_CS",
        "TC_J_07_CS",
        "TC_J_08_CS",
        "TC_J_10_CS",
        "TC_J_11_CS",
        "TC_L_13_CS",
        "TC_N_26_CS",
        # C - Authorization
        "TC_C_15_CS",
        "TC_C_26_CS",
        "TC_C_57_CS",
        # E - Transactions (TC_E_22_CS is above: its assertion is written)
        # F - Remote control
        # G - Availability
        # J - Meter values
        # L - Firmware management
        # M - ISO 15118 certificate management
        # N - Diagnostics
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


#: Cases whose Edition 3 and Edition 4 text are identical, so a case with no branch on
#: ``ctx.part6_edition`` is not claiming an assertion it does not make. Each entry carries
#: its reason: adding one is a reviewed act, not a default for a case nobody looked at.
IDENTICAL_TEXT = {
    # The classification labels this one STATION, and that label is wrong: Edition 4 rewords
    # two assertions without adding one, which is why the case left the debt list.
    "TC_A_07_CS": "Edition 4 rewords two assertions and adds none; the classification's STATION label is a misclassification.",
    # The A-D and J-P surveys found the wording differs and the assertion does not: OCTT is
    # renamed to Test System, steps are renumbered and sentences reflow, but every check the
    # case makes is the check the document asks for.
    **{
        case_id: "The A-D and J-P surveys found the wording differs and the assertion does not; the case asserts the same behaviour."
        for case_id in (
            "TC_A_04_CS", "TC_A_06_CS", "TC_A_09_CS", "TC_A_10_CS", "TC_A_21_CS", "TC_A_22_CS",
            "TC_B_11_CS", "TC_B_26_CS", "TC_B_30_CS", "TC_B_45_CS", "TC_B_46_CS", "TC_B_47_CS",
            "TC_B_49_CS", "TC_B_50_CS", "TC_C_06_CS", "TC_C_07_CS", "TC_C_08_CS", "TC_C_09_CS",
            "TC_C_10_CS", "TC_C_11_CS", "TC_C_12_CS", "TC_C_13_CS", "TC_C_16_CS", "TC_C_18_CS",
            "TC_C_32_CS", "TC_C_33_CS", "TC_C_36_CS", "TC_C_37_CS", "TC_C_38_CS", "TC_C_39_CS",
            "TC_C_41_CS", "TC_C_42_CS", "TC_C_44_CS", "TC_C_45_CS", "TC_C_46_CS", "TC_C_48_CS",
            "TC_C_49_CS", "TC_C_56_CS", "TC_K_38_CS", "TC_L_06_CS", "TC_L_07_CS", "TC_L_18_CS",
            "TC_M_01_CS", "TC_M_02_CS", "TC_M_09_CS", "TC_M_12_CS", "TC_M_13_CS", "TC_M_17_CS",
            "TC_M_19_CS", "TC_M_20_CS", "TC_M_22_CS", "TC_M_23_CS", "TC_M_30_CS", "TC_M_31_CS",
            "TC_N_25_CS", "TC_N_27_CS", "TC_N_28_CS", "TC_N_31_CS", "TC_N_32_CS", "TC_N_35_CS",
            "TC_N_62_CS", "TC_P_03_CS",
        )
    },
    # The E-I survey found no Edition 4 assertion these cases do not already make; only the
    # wording differs (OCTT renamed to Test System, steps renumbered, sentences reflowed).
    **{
        case_id: "The E-I survey found the wording differs and the assertion does not; the case asserts the same behaviour."
        for case_id in (
            "TC_E_16_CS", "TC_E_17_CS", "TC_E_19_CS", "TC_E_27_CS", "TC_E_43_CS", "TC_E_44_CS",
            "TC_E_45_CS", "TC_F_05_CS", "TC_F_06_CS", "TC_F_07_CS", "TC_F_10_CS", "TC_G_09_CS",
            "TC_G_10_CS", "TC_G_12_CS", "TC_G_13_CS", "TC_G_15_CS", "TC_G_16_CS", "TC_G_18_CS",
            "TC_G_21_CS",
        )
    },
    # Edition 4 prints the same out-of-scope sentence under a different heading; the behaviour
    # steps and the tool validations are unchanged, so there is no new assertion to write.
    "TC_F_19_CS": "Edition 4 quotes the same out-of-scope sentence for the behaviour steps; the steps and validations are unchanged.",
    # Edition 4 moves the state line from Memory state to Reusable state(s); the scenario and
    # the validations are identical.
    "TC_G_19_CS": "Edition 4 moves the state line from Memory state to Reusable state(s); the scenario and validations are identical.",
    **{
        case_id: "The classification records no material change for this case."
        for case_id in (
            "TC_A_11_CS", "TC_A_12_CS", "TC_A_14_CS", "TC_A_15_CS", "TC_B_01_CS", "TC_B_02_CS",
            "TC_B_03_CS", "TC_B_06_CS", "TC_B_07_CS", "TC_B_08_CS", "TC_B_09_CS", "TC_B_10_CS",
            "TC_B_12_CS", "TC_B_13_CS", "TC_B_14_CS", "TC_B_15_CS", "TC_B_16_CS", "TC_B_17_CS",
            "TC_B_18_CS", "TC_B_19_CS", "TC_B_20_CS", "TC_B_23_CS", "TC_B_24_CS", "TC_B_25_CS",
            "TC_B_27_CS", "TC_B_28_CS", "TC_B_29_CS", "TC_B_32_CS", "TC_B_33_CS", "TC_B_34_CS",
            "TC_B_35_CS", "TC_B_36_CS", "TC_B_37_CS", "TC_B_39_CS", "TC_B_43_CS", "TC_B_54_CS",
            "TC_B_55_CS", "TC_B_56_CS", "TC_C_02_CS", "TC_C_05_CS", "TC_C_100_CS", "TC_C_14_CS",
            "TC_C_21_CS", "TC_C_22_CS", "TC_C_23_CS", "TC_C_24_CS", "TC_C_25_CS", "TC_C_27_CS",
            "TC_C_28_CS", "TC_C_29_CS", "TC_C_30_CS", "TC_C_31_CS", "TC_C_40_CS", "TC_C_43_CS",
            "TC_C_50_CS", "TC_C_51_CS", "TC_C_52_CS", "TC_C_53_CS", "TC_C_54_CS", "TC_C_55_CS",
            "TC_C_58_CS", "TC_D_01_CS", "TC_D_02_CS", "TC_D_03_CS", "TC_D_04_CS", "TC_D_05_CS",
            "TC_D_06_CS", "TC_D_07_CS", "TC_D_08_CS", "TC_D_10_CS", "TC_E_02_CS", "TC_E_03_CS",
            "TC_E_04_CS", "TC_E_05_CS", "TC_E_06_CS", "TC_E_07_CS", "TC_E_08_CS", "TC_E_11_CS",
            "TC_E_15_CS", "TC_E_20_CS", "TC_E_21_CS", "TC_E_24_CS", "TC_E_25_CS", "TC_E_26_CS",
            "TC_E_28_CS", "TC_E_29_CS", "TC_E_30_CS", "TC_E_32_CS", "TC_E_33_CS", "TC_E_34_CS",
            "TC_E_40_CS", "TC_E_46_CS", "TC_E_54_CS", "TC_F_01_CS", "TC_F_02_CS", "TC_F_03_CS",
            "TC_F_08_CS", "TC_F_09_CS", "TC_F_11_CS", "TC_F_12_CS", "TC_F_13_CS", "TC_F_14_CS",
            "TC_F_15_CS", "TC_F_16_CS", "TC_F_17_CS", "TC_F_18_CS", "TC_F_20_CS", "TC_F_23_CS",
            "TC_F_24_CS", "TC_F_26_CS", "TC_F_27_CS", "TC_G_01_CS", "TC_G_02_CS", "TC_G_03_CS",
            "TC_G_04_CS", "TC_G_05_CS", "TC_G_06_CS", "TC_G_07_CS", "TC_G_08_CS", "TC_G_20_CS",
            "TC_H_01_CS", "TC_H_02_CS", "TC_H_03_CS", "TC_H_04_CS", "TC_H_06_CS", "TC_H_07_CS",
            "TC_H_08_CS", "TC_H_09_CS", "TC_H_10_CS", "TC_H_12_CS", "TC_H_13_CS", "TC_H_14_CS",
            "TC_H_15_CS", "TC_H_16_CS", "TC_H_17_CS", "TC_H_18_CS", "TC_H_19_CS", "TC_H_21_CS",
            "TC_H_22_CS", "TC_H_23_CS", "TC_H_24_CS", "TC_I_01_CS", "TC_I_02_CS", "TC_I_07_CS",
            "TC_K_01_CS", "TC_K_02_CS", "TC_K_03_CS", "TC_K_04_CS", "TC_K_05_CS", "TC_K_06_CS",
            "TC_K_07_CS", "TC_K_08_CS", "TC_K_09_CS", "TC_K_10_CS", "TC_K_11_CS", "TC_K_12_CS",
            "TC_K_13_CS", "TC_K_14_CS", "TC_K_15_CS", "TC_K_16_CS", "TC_K_19_CS", "TC_K_21_CS",
            "TC_K_22_CS", "TC_K_23_CS", "TC_K_24_CS", "TC_K_28_CS", "TC_K_29_CS", "TC_K_30_CS",
            "TC_K_31_CS", "TC_K_32_CS", "TC_K_33_CS", "TC_K_34_CS", "TC_K_35_CS", "TC_K_36_CS",
            "TC_K_37_CS", "TC_K_39_CS", "TC_K_40_CS", "TC_K_41_CS", "TC_K_42_CS", "TC_K_47_CS",
            "TC_K_52_CS", "TC_K_53_CS", "TC_K_54_CS", "TC_K_56_CS", "TC_K_57_CS", "TC_K_58_CS",
            "TC_K_60_CS", "TC_M_03_CS", "TC_M_04_CS", "TC_M_14_CS", "TC_M_15_CS", "TC_M_16_CS",
            "TC_M_24_CS", "TC_M_25_CS", "TC_M_26_CS", "TC_M_27_CS", "TC_M_28_CS", "TC_M_29_CS",
            "TC_N_01_CS", "TC_N_02_CS", "TC_N_03_CS", "TC_N_04_CS", "TC_N_05_CS", "TC_N_06_CS",
            "TC_N_07_CS", "TC_N_08_CS", "TC_N_09_CS", "TC_N_10_CS", "TC_N_11_CS", "TC_N_12_CS",
            "TC_N_13_CS", "TC_N_15_CS", "TC_N_16_CS", "TC_N_17_CS", "TC_N_18_CS", "TC_N_19_CS",
            "TC_N_20_CS", "TC_N_21_CS", "TC_N_22_CS", "TC_N_23_CS", "TC_N_24_CS", "TC_N_29_CS",
            "TC_N_33_CS", "TC_N_34_CS", "TC_N_37_CS", "TC_N_38_CS", "TC_N_39_CS", "TC_N_40_CS",
            "TC_N_41_CS", "TC_N_43_CS", "TC_N_44_CS", "TC_N_45_CS", "TC_N_47_CS", "TC_N_48_CS",
            "TC_N_51_CS", "TC_N_52_CS", "TC_N_53_CS", "TC_N_56_CS", "TC_N_61_CS", "TC_O_01_CS",
            "TC_O_02_CS", "TC_O_03_CS", "TC_O_04_CS", "TC_O_05_CS", "TC_O_06_CS", "TC_O_07_CS",
            "TC_O_08_CS", "TC_O_09_CS", "TC_O_10_CS", "TC_O_11_CS", "TC_O_12_CS", "TC_O_13_CS",
            "TC_O_14_CS", "TC_O_17_CS", "TC_O_18_CS", "TC_O_19_CS", "TC_O_20_CS", "TC_O_22_CS",
            "TC_O_24_CS", "TC_O_27_CS", "TC_O_28_CS", "TC_O_30_CS", "TC_O_32_CS", "TC_O_33_CS",
            "TC_O_34_CS", "TC_O_35_CS", "TC_O_36_CS", "TC_O_37_CS", "TC_O_38_CS", "TC_O_39_CS",
            "TC_P_01_CS", "TC_P_04_CS",
        )
    },
}

#: Cases with no Edition 4 branch and no identical-text entry: nobody has read them against
#: the Edition 4 text yet. The classification labels every one of them CASE ONLY - setup,
#: notes, requirement references, post-scenario validations, dropped or reworded assertions -
#: so none adds an assertion Edition 4 requires, and none has been checked against it either.
#: A green Edition 4 run says nothing about them, and that is what this list is for: it is the
#: number to watch, not the mandatory profile alone. It may only shrink. A case leaves it by
#: gaining an Edition 4 branch, or an entry in ``IDENTICAL_TEXT`` with a reason.
UNBRANCHED = frozenset()

#: The size UNBRANCHED had when the invariant landed, then zero once the A-D survey emptied it.
#: A test fails if the list grows, so adding a case to it is a deliberate act rather than a side
#: effect of editing a case, and the baseline stays at zero: every CASE ONLY row has been read
#: against the Edition 4 text, and a new one would mean a case nobody has read.
UNBRANCHED_BASELINE = 0
