"""Smoke tests: the suite runs from a clean checkout and the cases pass.

These are deliberately coarse.  The real verification is the suite itself
(`ocppconform run`) and the fault matrix (`ocppconform fault-matrix`); this file
only proves that a fresh clone can execute them.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import asyncio
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run_suite(*cases: str, protocol: str = "2.0.1", config: Path | None = None, edition: int = 3) -> dict:
    out = Path(tempfile.mkdtemp())
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    args = [sys.executable, "-m", "ocppconform", "run", "--quiet", "--out", str(out), "--protocol", protocol]
    if protocol == "2.0.1":
        args += ["--part6-edition", str(edition)]
    if config is not None:
        args += ["--config", str(config)]
    for case in cases:
        args += ["--case", case]
    completed = subprocess.run(args, cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
    if completed.returncode != 0:
        raise AssertionError(f"suite failed:\n{completed.stdout}\n{completed.stderr}")
    return json.loads((out / "suite.json").read_text())


class SmokeTest(unittest.TestCase):
    def test_three_cases_pass(self) -> None:
        report = run_suite("TC_A_01_CS", "TC_B_01_CS", "TC_C_08_CS")
        statuses = {case["id"]: case["status"] for case in report["cases"]}
        self.assertEqual(set(statuses), {"TC_A_01_CS", "TC_B_01_CS", "TC_C_08_CS"})
        for case_id, status in statuses.items():
            self.assertEqual(status, "pass", f"{case_id} did not pass")

    def test_the_master_pass_comes_from_the_response_not_the_device_model(self) -> None:
        """Errata 2026-11 6.2.8 (pages 102-143) removed AuthCtrlr.MasterPassGroupId.

        The station must take the group idToken from the CSMS's AuthorizeResponse, so the
        five master-pass cases are the regression test for it: they configure a master-pass
        idToken and no device-model variable, and they pass only if the station accepts the
        group token the CSMS returns.
        """
        # TC_C_14_CS is one of the cases Edition 4 added, so it runs under Edition 4.
        # TC_C_47_CS is on the not-yet-encoded list: its Edition 4 assertion is not
        # written, so an Edition 4 run skips it and its Edition 3 run is the evidence.
        report = run_suite("TC_C_45_CS", "TC_C_47_CS", "TC_C_48_CS", "TC_C_49_CS", edition=3)
        added = run_suite("TC_C_14_CS", edition=4)
        cases = report["cases"] + added["cases"]
        statuses = {case["id"]: case["status"] for case in cases}
        for case_id, status in statuses.items():
            self.assertEqual(status, "pass", f"{case_id} did not pass")
        checks = {check["name"] for case in cases for check in case["checks"]}
        self.assertIn(
            "C14: the station takes the master pass group idToken from the AuthorizeResponse", checks
        )
        self.assertIn(
            "C45: the station takes the master pass group idToken from the AuthorizeResponse", checks
        )

    def test_the_v2x_renegotiation_reaches_the_ev(self) -> None:
        """Errata 2026-11 6.2.60 (pages 820/821) added the schedule steps to TC_Q_107_CS.

        The renegotiation is only complete when the station hands each schedule to the EV and
        reports the state it puts the EV in, so the case asserts both NotifyEVChargingSchedule
        messages and the second profile under the same id.
        """
        report = run_suite("TC_Q_107_CS", protocol="2.1")
        case = report["cases"][0]
        self.assertEqual(case["status"], "pass", case)
        checks = {check["name"]: check["ok"] for check in case["checks"]}
        for name in (
            "TC_Q_107: the station hands the charging only schedule to the EV",
            "TC_Q_107: the station accepts the renegotiated profile under the same id",
            "TC_Q_107: the station hands the renegotiated schedule to the EV",
        ):
            self.assertIn(name, checks)
            self.assertTrue(checks[name], name)

    def test_the_charging_only_v2x_session_reports_its_schedule(self) -> None:
        """Errata 2026-11 6.2.59 (pages 814/815) added the schedule step to TC_Q_102_CS.

        The case may accept any of the plain AC phases or a DC mode, but it must also require the
        station to report the schedule it follows once the CSMS accepts its needs.
        """
        report = run_suite("TC_Q_102_CS", protocol="2.1")
        case = report["cases"][0]
        self.assertEqual(case["status"], "pass", case)
        names = {check["name"] for check in case["checks"]}
        self.assertIn("TC_Q_102: the needs offer a plain mode together with its bidirectional twin", names)
        self.assertIn("TC_Q_102: the station hands the schedule it follows to the CSMS", names)

    def test_the_v2x_control_state_is_named_for_the_configured_protocol(self) -> None:
        """Errata 2026-11 6.2.62 (pages 809-878) keeps one BPT state per EV protocol.

        Which state a case runs is configuration, so the state names itself after the protocol
        rather than assuming ISO 15118, and the cases record it under that name.
        """
        from ocppconform.cases._common import v2x_control_state_name

        self.assertEqual(v2x_control_state_name("ISO15118"), "Iso1511820V2xControlBpt")
        self.assertEqual(v2x_control_state_name("chademo"), "CHAdeMOV2xControlBpt")
        report = run_suite("TC_Q_126_CS", protocol="2.1")
        names = [check["name"] for check in report["cases"][0]["checks"]]
        self.assertTrue(
            any(name.startswith("Iso1511820V2xControlBpt:") for name in names),
            f"the reusable state did not report itself: {names}",
        )

    def test_a_2_1_station_keeps_the_2_1_subprotocol(self) -> None:
        """The configuration file describes the station; it does not choose the subprotocol.

        Building the 2.1 station from the 2.0.1 settings copied the 2.0.1 subprotocol over the 2.1
        class's own, which quietly made a 2.1 run behave as a 2.0.1 station: fields that exist only
        on the 2.1 subprotocol were dropped from the messages the station sent.
        """
        from ocppconform import runner21
        from ocppconform.config import load
        from ocppconform.cp21 import ChargePoint21Config
        from ocppconform.csms21 import Csms21Config

        config = load(None)
        station = runner21.station_config(config)
        self.assertIsInstance(station, ChargePoint21Config)
        self.assertEqual(station.subprotocol, ChargePoint21Config().subprotocol)
        self.assertEqual(runner21.csms_config(config).subprotocols, Csms21Config().subprotocols)

    def test_a_2_1_run_reads_the_station_configuration_file(self) -> None:
        """A configuration file describes the station, not the subprotocol.

        The 2.1 runner used to build its station from the class defaults and ignore the file, so
        a station configured as CHAdeMO still ran as ISO 15118. The case's state name is the
        evidence: it only says CHAdeMO when the configuration reached the station.
        """
        config = Path(tempfile.mkdtemp()) / "chademo.json"
        config.write_text('{"station": {"ev_protocol": "CHAdeMO"}}')
        report = run_suite("TC_Q_126_CS", protocol="2.1", config=config)
        names = [check["name"] for check in report["cases"][0]["checks"]]
        self.assertTrue(
            any(name.startswith("CHAdeMOV2xControlBpt:") for name in names),
            f"the 2.1 run ignored the configuration file: {names}",
        )

    def test_the_renegotiated_v2x_needs_keep_the_offered_modes(self) -> None:
        """Errata 2026-11 6.2.63 (page 877) names both needs requests' contents for TC_Q_130_CS.

        The second request must still offer every mode the station supports and still ask for
        scheduled control, with the charge power kept and the discharge power dropped.
        """
        report = run_suite("TC_Q_130_CS", protocol="2.1")
        case = report["cases"][0]
        self.assertEqual(case["status"], "pass", case)
        names = {check["name"] for check in case["checks"]}
        self.assertIn("TC_Q_130: the first needs name the modes the station can offer in scheduled control", names)
        self.assertIn("TC_Q_130: the second needs keep the offered modes and the scheduled control mode", names)

    def test_the_evse_sleep_case_reports_the_energy_it_measures(self) -> None:
        """Errata 2026-11 6.2.61 (pages 863/864) gives TC_Q_125_CS both phases and a measurand rule.

        The station reports the imported energy register on the updated events, stays awake for
        the profile that does not ask it to sleep, sleeps for the one that does, and carries the
        same measured energy across the two events it sends while asleep.
        """
        report = run_suite("TC_Q_125_CS", protocol="2.1")
        case = report["cases"][0]
        self.assertEqual(case["status"], "pass", case)
        names = {check["name"] for check in case["checks"]}
        for name in (
            "Q125: the station reports itself awake, with the measured energy, before it sleeps",
            "Q125: the station goes to sleep",
            "Q125: the two events while it sleeps carry the same measured energy",
        ):
            self.assertIn(name, names)

    def test_a_shuffled_run_records_the_seed_it_used(self) -> None:
        """A randomised run has to be repeatable and has to say it was randomised.

        The OCTT randomises case order for each certification run (1.6 Test Procedure v2.4.1,
        section 7), so the suite needs the same ability - and a seed in the report, because a
        shuffled run whose order cannot be recovered is not evidence.
        """
        out = Path(tempfile.mkdtemp())
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
        args = [
            sys.executable, "-m", "ocppconform", "run", "--quiet", "--out", str(out),
            "--shuffle", "12345", "--case", "TC_A_01_CS", "--case", "TC_B_01_CS", "--case", "TC_C_08_CS",
        ]
        subprocess.run(args, cwd=ROOT, env=env, capture_output=True, text=True, timeout=300, check=True)
        first = json.loads((out / "suite.json").read_text())
        self.assertEqual(first["run"]["shuffle_seed"], 12345)
        order = [case["id"] for case in first["cases"]]
        subprocess.run(args, cwd=ROOT, env=env, capture_output=True, text=True, timeout=300, check=True)
        second = json.loads((out / "suite.json").read_text())
        self.assertEqual(order, [case["id"] for case in second["cases"]], "the same seed ran a different order")

    def test_assertion_counts_are_deterministic(self) -> None:
        """Two runs of the same cases must assert the same number of things.

        A count that moves between runs means a case's assertions depend on
        timing or on a race, which would make a report untrustworthy: the same
        tree would describe itself differently each time it is run.
        """
        cases = ("TC_A_11_CS", "TC_B_06_CS", "TC_C_50_CS", "TC_C_54_CS", "TC_E_10_CS", "TC_K_04_CS")
        first = run_suite(*cases, edition=4)
        second = run_suite(*cases, edition=4)
        counts = lambda report: {case["id"]: len(case["checks"]) for case in report["cases"]}
        self.assertEqual(counts(first), counts(second), "a case asserted a different number of things on the second run")
        self.assertEqual(first["summary"]["checks"], second["summary"]["checks"])

    def test_one_fault_is_caught(self) -> None:
        out = Path(tempfile.mkdtemp())
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
        completed = subprocess.run(
            [
                sys.executable, "-m", "ocppconform", "run", "--quiet", "--out", str(out),
                "--fault", "authorize_accepts_invalid", "--case", "TC_C_02_CS",
            ],
            cwd=ROOT, env=env, capture_output=True, text=True, timeout=300,
        )
        # A failing case makes the CLI exit non-zero; that is the point here.
        self.assertIn(completed.returncode, (0, 1), completed.stderr)
        report = json.loads((out / "suite.json").read_text())
        self.assertEqual(report["cases"][0]["status"], "fail", "the injected fault was not caught")


if __name__ == "__main__":
    unittest.main()


class ReusableStateMarkTest(unittest.TestCase):
    """The shared reusable states assert on their own step, not on the whole window.

    energy_transfer_started asserted that some TransactionEvent in the whole window reported
    chargingState Charging, so a Charging from an earlier session satisfied it and the state
    could pass without the session it had just started ever charging. It now marks before its
    own trigger, the way common.reserved already did.
    """

    def test_energy_transfer_started_marks_before_its_trigger(self) -> None:
        import inspect

        from ocppconform.cases._common import energy_transfer_started

        source = inspect.getsource(energy_transfer_started)
        self.assertIn("before = len(tx_events(ctx))", source)
        self.assertLess(source.index("before = len(tx_events(ctx))"), source.index("await ctx.cp.start_energy_transfer()"))
        self.assertIn("[before:]", source)


class AuthorizedStateChecksTest(unittest.TestCase):
    """The Authorized reusable state checks the idToken type, not only its value.

    Edition 3 made that check inline in the cases that now enter the state, so a state that
    checked only the value dropped it for every caller at once. The station switch
    wrong_id_token_type makes the reference station name a type the document does not, and a
    case that enters the state must fail on it.
    """

    def test_a_station_that_names_the_wrong_idtoken_type_fails(self) -> None:
        from ocppconform.cases import all_cases
        from ocppconform.faults import Faults
        from ocppconform.runner import SuiteRunner

        case = next(case for case in all_cases() if case.id == "TC_E_35_CS")
        clean = asyncio.run(SuiteRunner(case_timeout=60).run_case(case))
        self.assertEqual("pass", clean.status, [c.name for c in clean.checks if not c.ok])
        wrong = asyncio.run(
            SuiteRunner(
                case_timeout=60, faults=Faults(frozenset({"wrong_id_token_type"}))
            ).run_case(case)
        )
        self.assertEqual("fail", wrong.status)
        self.assertIn(
            "Authorized: the AuthorizeRequest names the idToken type",
            [check.name for check in wrong.checks if not check.ok],
        )
