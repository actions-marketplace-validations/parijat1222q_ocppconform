"""The external driver against a station it can only talk to.

The EV connection timeout is the case that made this file: the reference station fires
the timer on demand, and a real one fires it when its own timer expires. The driver has
to give the station that time, and it has to say so rather than guess when the station
will not tell it how long the timer is.
"""

from __future__ import annotations

import asyncio
import types
import unittest
from dataclasses import replace
from unittest import mock

from ocppconform import external, rpc
from ocppconform.case import Case
from ocppconform.cases import _common as common
from ocppconform.cases import find
from ocppconform.cp import ChargePointConfig, ReferenceChargePoint
from ocppconform.runner import SuiteRunner


class FakeSession:
    def __init__(self) -> None:
        self.calls: list[types.SimpleNamespace] = []

    def add(self, action: str, payload: dict, unique_id: str | None = None) -> None:
        self.calls.append(
            types.SimpleNamespace(
                action=action,
                payload=payload,
                unique_id=unique_id or f"id-{len(self.calls)}",
            )
        )


class FakeTrace:
    def __init__(self) -> None:
        self.frames: list[types.SimpleNamespace] = []


class FakeCSMS:
    """Answers the two variable messages the way the test tells it to."""

    def __init__(self, *, reports: str | None = None, accepts: bool = True) -> None:
        self.session = FakeSession()
        self.trace = FakeTrace()
        self.sent: list[tuple[str, dict]] = []
        self.reports = reports
        self.accepts = accepts

    #: Variables this station refuses to set, by name.
    rejects: set[str] = set()
    #: What the station says about its local authorization list and its cache.
    list_version: int | None = 0
    clear_cache_status: str = "Accepted"
    #: Device-model values the station reports, by "Component.Variable".
    variables: dict[str, str] = {}
    #: Actions the station answers with a CALLERROR, as action -> (code, description).
    call_errors: dict[str, tuple[str, str]] = {}

    async def call(self, action: str, payload: dict, timeout: float | None = None) -> dict:
        self.sent.append((action, payload))
        if action in self.call_errors:
            raise rpc.CallErrorResponse(*self.call_errors[action])
        if action == "GetVariables":
            if self.reports is None and not self.variables:
                raise RuntimeError("the station does not answer GetVariables")
            wanted = payload["getVariableData"][0]
            component = wanted["component"]["name"]
            variable = wanted["variable"]["name"]
            value = self.variables.get(f"{component}.{variable}")
            if value is None and component == "TxCtrlr" and variable == "EVConnectionTimeOut":
                value = self.reports
            if value is None:
                return {"getVariableResult": [{"attributeStatus": "UnknownVariable"}]}
            return {
                "getVariableResult": [
                    {
                        "attributeStatus": "Accepted",
                        "attributeValue": value,
                        "component": {"name": component},
                        "variable": {"name": variable},
                    }
                ]
            }
        if action == "GetLocalListVersion":
            if self.list_version is None:
                raise RuntimeError("the station does not answer GetLocalListVersion")
            return {"versionNumber": self.list_version}
        if action == "ClearCache":
            return {"status": self.clear_cache_status}
        if action == "ChangeAvailability":
            return {"status": "Accepted"}
        if action == "SetVariables":
            name = payload["setVariableData"][0]["variable"]["name"]
            if not self.accepts or name in self.rejects:
                return {"setVariableResult": [{"attributeStatus": "RejectedAttributeTypeMismatch"}]}
            return {"setVariableResult": [{"attributeStatus": "Accepted"}]}
        raise AssertionError(f"unexpected call {action}")


def station(csms: FakeCSMS) -> external.ExternalChargePoint:
    return external.ExternalChargePoint(ChargePointConfig(), csms)  # type: ignore[arg-type]


class ConnectorStatusTest(unittest.TestCase):
    def test_the_declared_status_reaches_every_evse(self):
        csms = FakeCSMS()

        async def scenario() -> None:
            cp = station(csms)
            await cp.set_connector_status("Available")

        asyncio.run(scenario())
        ids = [
            payload["evse"]["id"]
            for action, payload in csms.sent
            if action == "ChangeAvailability"
        ]
        self.assertEqual(ids, [1])

    def test_the_restore_puts_every_evse_back(self):
        csms = FakeCSMS()

        async def scenario() -> None:
            cp = station(csms)
            await cp.connectors_operative()

        asyncio.run(scenario())
        ids = [
            payload["evse"]["id"]
            for action, payload in csms.sent
            if action == "ChangeAvailability"
        ]
        self.assertEqual(ids, [1])


class EvConnectTimeoutTest(unittest.TestCase):
    def test_a_short_timer_is_waited_out_without_changing_the_station(self):
        csms = FakeCSMS(reports="1")

        async def scenario() -> None:
            cp = station(csms)
            asyncio.get_running_loop().call_later(
                0.1,
                csms.session.add,
                "TransactionEvent",
                {"eventType": "Ended", "triggerReason": "EVConnectTimeout"},
            )
            await cp.ev_connect_timeout()

        asyncio.run(scenario())
        self.assertEqual([action for action, _ in csms.sent], ["GetVariables"])

    def test_a_long_timer_is_shortened_and_put_back(self):
        csms = FakeCSMS(reports="300")

        async def scenario() -> None:
            cp = station(csms)
            asyncio.get_running_loop().call_later(
                0.1,
                csms.session.add,
                "TransactionEvent",
                {"eventType": "Ended", "triggerReason": "EVConnectTimeout"},
            )
            await cp.ev_connect_timeout()

        asyncio.run(scenario())
        actions = [action for action, _ in csms.sent]
        self.assertEqual(actions, ["GetVariables", "SetVariables", "SetVariables"])
        short = csms.sent[1][1]["setVariableData"][0]["attributeValue"]
        restored = csms.sent[2][1]["setVariableData"][0]["attributeValue"]
        self.assertEqual(short, str(int(external.EV_TIMEOUT_TARGET_S)))
        self.assertEqual(restored, "300")

    def test_a_station_that_will_not_report_its_timer_is_a_reason_not_a_guess(self):
        csms = FakeCSMS(reports=None, accepts=False)
        with self.assertRaises(external.ActionUnavailable):
            asyncio.run(station(csms).ev_connect_timeout())

    def test_an_unreadable_timer_that_the_station_accepts_shortening_still_runs(self):
        csms = FakeCSMS(reports=None, accepts=True)

        async def scenario() -> None:
            cp = station(csms)
            asyncio.get_running_loop().call_later(
                0.1,
                csms.session.add,
                "TransactionEvent",
                {"eventType": "Ended", "triggerReason": "EVConnectTimeout"},
            )
            await cp.ev_connect_timeout()

        asyncio.run(scenario())
        # No original value to restore, so only the one SetVariables goes out.
        self.assertEqual([action for action, _ in csms.sent], ["GetVariables", "SetVariables"])

class FakeRig:
    """A rig that presents a token but cannot read the decision it caused."""

    def __init__(self, answer: dict | None = None) -> None:
        self.answer = answer if answer is not None else {"presented": True}
        self.tokens: list[str] = []

    def present_token(self, token: str) -> dict:
        self.tokens.append(token)
        return self.answer


class PresentTokenTest(unittest.TestCase):
    def test_the_csms_own_answer_is_read_when_the_rig_cannot_report_it(self):
        csms = FakeCSMS()
        rig = FakeRig()
        cp = external.ExternalChargePoint(ChargePointConfig(), csms, actions=rig)  # type: ignore[arg-type]

        async def scenario() -> str | None:
            def answer_authorize() -> None:
                csms.session.add("Authorize", {"idToken": {"idToken": "04A1B2C3", "type": "ISO14443"}}, "auth-1")
                csms.trace.frames.append(
                    types.SimpleNamespace(
                        kind="CALLRESULT",
                        unique_id="auth-1",
                        payload={"idTokenInfo": {"status": "Accepted"}},
                    )
                )

            asyncio.get_running_loop().call_later(0.05, answer_authorize)
            return await cp.present_token("04A1B2C3")

        self.assertEqual(asyncio.run(scenario()), "Accepted")
        self.assertEqual(rig.tokens, ["04A1B2C3"])

    def test_a_rig_that_reports_the_status_is_believed_without_asking_the_csms(self):
        csms = FakeCSMS()
        rig = FakeRig({"status": "Blocked"})
        cp = external.ExternalChargePoint(ChargePointConfig(), csms, actions=rig)  # type: ignore[arg-type]
        self.assertEqual(asyncio.run(cp.present_token("04A1B2C3")), "Blocked")

    def test_no_authorize_request_means_no_status_rather_than_a_made_up_one(self):
        csms = FakeCSMS()
        rig = FakeRig()
        cp = external.ExternalChargePoint(ChargePointConfig(), csms, actions=rig)  # type: ignore[arg-type]
        self.assertIsNone(asyncio.run(cp.present_token("04A1B2C3")))



class CaseConfigurationTest(unittest.TestCase):
    """A case's configure values on a station that is somebody else's."""

    def test_values_the_station_accepts_are_set_and_put_back(self):
        csms = FakeCSMS(reports="1")
        csms.variables = {"TxCtrlr.TxStopPoint": "EVConnected,Authorized"}
        cp = external.ExternalChargePoint(ChargePointConfig(), csms)  # type: ignore[arg-type]
        asyncio.run(cp.apply_case_configuration({("TxCtrlr", "TxStopPoint"): "Authorized"}))
        self.assertEqual(csms.sent[0][0], "GetVariables")
        self.assertEqual(csms.sent[1][0], "SetVariables")
        self.assertEqual(csms.sent[1][1]["setVariableData"][0]["attributeValue"], "Authorized")
        asyncio.run(cp.restore_configuration())
        self.assertEqual(csms.sent[-1][1]["setVariableData"][0]["attributeValue"], "EVConnected,Authorized")

    def test_a_callerror_on_configure_is_a_named_skip_that_names_the_code(self):
        csms = FakeCSMS(reports="1")
        csms.call_errors = {"SetVariables": ("NotSupported", "SetVariables is not implemented")}
        cp = external.ExternalChargePoint(ChargePointConfig(), csms)  # type: ignore[arg-type]
        with self.assertRaises(external.ActionUnavailable) as caught:
            asyncio.run(cp.apply_case_configuration({("TxCtrlr", "TxStopPoint"): "Authorized"}))
        message = str(caught.exception)
        self.assertIn("TxCtrlr.TxStopPoint", message)
        self.assertIn("CALLERROR NotSupported", message)

    def test_a_callerror_on_the_read_back_is_reported_not_swallowed(self):
        csms = FakeCSMS()
        csms.call_errors = {"GetVariables": ("InternalError", "the station is busy")}
        cp = external.ExternalChargePoint(ChargePointConfig(), csms)  # type: ignore[arg-type]
        asyncio.run(cp.apply_case_configuration({("TxCtrlr", "TxStopPoint"): "Authorized"}))
        self.assertTrue(
            any("CALLERROR InternalError" in error for error in cp.errors),
            f"the failed read was not reported: {cp.errors}",
        )

    def test_a_value_the_station_refuses_is_a_named_skip(self):
        csms = FakeCSMS(reports="1")
        csms.rejects = {"TxStopPoint"}
        cp = external.ExternalChargePoint(ChargePointConfig(), csms)  # type: ignore[arg-type]
        with self.assertRaises(external.ActionUnavailable) as caught:
            asyncio.run(cp.apply_case_configuration({("TxCtrlr", "TxStopPoint"): "Authorized"}))
        message = str(caught.exception)
        self.assertIn("TxCtrlr.TxStopPoint", message)
        self.assertIn("RejectedAttributeTypeMismatch", message)

    def test_one_refusal_still_puts_back_the_values_it_did_set(self):
        csms = FakeCSMS(reports="1")
        csms.variables = {"TxCtrlr.TxStopPoint": "EVConnected,Authorized"}
        csms.rejects = {"EVConnectionTimeOut"}
        cp = external.ExternalChargePoint(ChargePointConfig(), csms)  # type: ignore[arg-type]
        with self.assertRaises(external.ActionUnavailable):
            asyncio.run(
                cp.apply_case_configuration(
                    {("TxCtrlr", "TxStopPoint"): "Authorized", ("TxCtrlr", "EVConnectionTimeOut"): "1"}
                )
            )
        restores = [payload for action, payload in csms.sent if action == "SetVariables"]
        self.assertEqual(restores[-1]["setVariableData"][0]["variable"]["name"], "TxStopPoint")
        self.assertEqual(restores[-1]["setVariableData"][0]["attributeValue"], "EVConnected,Authorized")

    def test_close_restores_whatever_is_left(self):
        csms = FakeCSMS(reports="300")
        cp = external.ExternalChargePoint(ChargePointConfig(), csms)  # type: ignore[arg-type]
        asyncio.run(cp.apply_case_configuration({("TxCtrlr", "EVConnectionTimeOut"): "1"}))
        asyncio.run(cp.close())
        self.assertEqual(csms.sent[-1][1]["setVariableData"][0]["attributeValue"], "300")


class PrepareAuthorizationTest(unittest.TestCase):
    """Clearing a station's authorization so it has to ask the CSMS, and what it costs."""

    def test_an_empty_local_list_is_cleared_and_reported(self):
        csms = FakeCSMS()
        cp = external.ExternalChargePoint(ChargePointConfig(), csms)  # type: ignore[arg-type]
        asyncio.run(cp.prepare_authorization())
        self.assertEqual(
            [action for action, _ in csms.sent],
            ["GetVariables", "GetVariables", "GetLocalListVersion", "ClearCache"],
        )

    def test_a_local_list_with_entries_is_never_emptied(self):
        csms = FakeCSMS()
        csms.list_version = 3
        cp = external.ExternalChargePoint(ChargePointConfig(), csms)  # type: ignore[arg-type]
        with self.assertRaises(external.ActionUnavailable) as caught:
            asyncio.run(cp.prepare_authorization())
        self.assertIn("version 3", str(caught.exception))
        self.assertNotIn("ClearCache", [action for action, _ in csms.sent])

    def test_a_station_that_will_not_say_is_a_skip_not_a_guess(self):
        csms = FakeCSMS()
        csms.list_version = None
        cp = external.ExternalChargePoint(ChargePointConfig(), csms)  # type: ignore[arg-type]
        with self.assertRaises(external.ActionUnavailable):
            asyncio.run(cp.prepare_authorization())
        self.assertNotIn("ClearCache", [action for action, _ in csms.sent])

    def test_a_refused_clear_cache_is_a_skip(self):
        csms = FakeCSMS()
        csms.clear_cache_status = "Rejected"
        cp = external.ExternalChargePoint(ChargePointConfig(), csms)  # type: ignore[arg-type]
        with self.assertRaises(external.ActionUnavailable) as caught:
            asyncio.run(cp.prepare_authorization())
        self.assertIn("Rejected", str(caught.exception))

    def test_the_run_flag_is_off_by_default(self):
        from ocppconform import config

        setting = [s for s in config.SETTINGS if s.section == "run" and s.key == "clear_auth_cache"]
        self.assertEqual(len(setting), 1)
        self.assertIs(setting[0].default, False)

    def test_only_a_case_that_configures_auth_needs_the_csms_to_decide(self):
        from dataclasses import replace

        from ocppconform import runner
        from ocppconform.case import Case

        def auth_case(config):
            return replace(config, variables={("AuthCtrlr", "AuthEnabled"): "true"})

        def plain_case(config):
            return replace(config, variables={("TxCtrlr", "TxStopPoint"): "Authorized"})

        base = dict(id="TC_X_01_CS", title="t", part6="t", purpose="t", run=None)
        self.assertTrue(runner._needs_csms_authorization(Case(configure=auth_case, **base)))
        self.assertFalse(runner._needs_csms_authorization(Case(configure=plain_case, **base)))
        self.assertFalse(runner._needs_csms_authorization(Case(**base)))


    def test_a_station_that_decides_for_itself_is_switched_off_and_put_back(self):
        csms = FakeCSMS()
        csms.variables = {"AuthCtrlr.LocalPreAuthorize": "true", "AuthCtrlr.LocalAuthorizeOffline": "true"}
        cp = external.ExternalChargePoint(ChargePointConfig(), csms)  # type: ignore[arg-type]
        asyncio.run(cp.prepare_authorization())
        actions = [action for action, _ in csms.sent]
        # Read, set, read, set: each variable is read before it is changed.
        self.assertEqual(actions, ["GetVariables", "SetVariables", "GetVariables", "SetVariables"])
        self.assertNotIn("ClearCache", actions)
        self.assertNotIn("GetLocalListVersion", actions)
        values = [
            payload["setVariableData"][0]["attributeValue"]
            for action, payload in csms.sent
            if action == "SetVariables"
        ]
        self.assertEqual(values, ["false", "false"])
        asyncio.run(cp.restore_configuration())
        restored = [
            payload["setVariableData"][0]["attributeValue"]
            for action, payload in csms.sent
            if action == "SetVariables"
        ][-2:]
        self.assertEqual(restored, ["true", "true"])

    def test_a_station_that_already_lets_the_csms_decide_is_left_alone(self):
        csms = FakeCSMS()
        csms.variables = {"AuthCtrlr.LocalPreAuthorize": "false", "AuthCtrlr.LocalAuthorizeOffline": "false"}
        cp = external.ExternalChargePoint(ChargePointConfig(), csms)  # type: ignore[arg-type]
        asyncio.run(cp.prepare_authorization())
        actions = [action for action, _ in csms.sent]
        self.assertEqual(actions, ["GetVariables", "GetVariables"])



class StationMemberTest(unittest.TestCase):
    """A member only the reference station has is a skip, never an error.

    A real station does not expose its reservation list, its display or its transaction
    object to a CSMS. A case that reads one used to fail with an AttributeError, which the
    runner reports as an error and a reader takes for a station fault.
    """

    def _cp(self) -> "external.ExternalChargePoint":
        return external.ExternalChargePoint(ChargePointConfig(), FakeCSMS())  # type: ignore[arg-type]

    def test_an_unimplemented_member_skips_and_names_itself(self) -> None:
        cp = self._cp()
        with self.assertRaises(external.ActionUnavailable) as caught:
            cp.driver_display
        self.assertIn("driver_display", str(caught.exception))

    def test_it_is_an_attribute_error_so_probes_keep_working(self) -> None:
        cp = self._cp()
        self.assertEqual(getattr(cp, "driver_display", "absent"), "absent")
        self.assertFalse(hasattr(cp, "reservations"))

    def test_a_known_station_member_keeps_its_own_reason(self) -> None:
        cp = self._cp()
        with self.assertRaises(external.ActionUnavailable) as caught:
            cp.auth
        self.assertIn("lives inside the charge point", str(caught.exception))

    def test_underscore_names_stay_plain_attribute_errors(self) -> None:
        cp = self._cp()
        with self.assertRaises(AttributeError) as caught:
            cp._asyncio_future_blocking
        self.assertNotIsInstance(caught.exception, external.ActionUnavailable)


class ExternalRunStationMemberTest(unittest.TestCase):
    """A 2.0.1 external run skips, and never errors, on what a real station does not expose.

    ``unplug``, ``transaction``, ``auth_status`` and ``start_energy_transfer`` belong to
    the reference station. A charge point under test does not expose them to a CSMS, so a
    case that reaches one is a case that cannot run against that station: the run has to
    record a skip that names the member. Before the driver answered a plain AttributeError
    the runner recorded an error, which a reader takes for a fault of the station.
    """

    def _run(self, cases: list[Case], port: int):
        async def main():
            runner = SuiteRunner(case_timeout=10)
            url = f"ws://127.0.0.1:{port}/CP001"
            cp = ReferenceChargePoint(ChargePointConfig(identity="CP001"))

            async def station() -> None:
                await asyncio.sleep(0.5)
                await cp.connect(url)
                await cp.boot()

            task = asyncio.create_task(station())
            try:
                return await runner.run_external(cases, url, connect_timeout=20)
            finally:
                task.cancel()
                await cp.close()

        return asyncio.run(main())

    @staticmethod
    def _case(case_id: str, run) -> Case:
        return Case(id=case_id, title=case_id, part6="test", purpose="test", run=run)

    def test_a_member_the_station_does_not_expose_is_a_skip_that_names_it(self) -> None:
        async def unplug(ctx) -> None:
            await common.ev_disconnected(ctx)

        async def transaction(ctx) -> None:
            ctx.check("the transaction is running", ctx.cp.transaction is not None, "no transaction")

        async def auth_status(ctx) -> None:
            ctx.check_equal("the station authorized the token", ctx.cp.auth_status, "Accepted")

        async def start_energy_transfer(ctx) -> None:
            await ctx.cp.start_energy_transfer()

        # auth_status and start_energy_transfer are no longer in this list: the driver answers
        # both, so a case that reads them runs instead of skipping. They are checked below.
        # unplug is gone from this list too: the driver has it now, so the case reaches the
        # rig and skips because this run has none, which the assertion below checks.
        expected: dict[str, str] = {}
        result = self._run(
            [
                self._case("TC_X_01_CS", unplug),
                self._case("TC_X_02_CS", transaction),
                self._case("TC_X_03_CS", auth_status),
                self._case("TC_X_04_CS", start_energy_transfer),
            ],
            port=9475,
        )
        by_id = {item.case.id: item for item in result.cases}
        for case_id, member in expected.items():
            item = by_id[case_id]
            self.assertEqual(item.status, "skip", f"{case_id}: {item.error}")
            self.assertIn(member, item.error or "")
            self.assertNotIn("AttributeError", item.error or "")
        # The two the driver now answers: the auth_status case runs and its check decides, and
        # the energy-transfer case gets as far as the rig, which this run has none of.
        self.assertEqual("skip", by_id["TC_X_01_CS"].status)
        self.assertIn("action API", (by_id["TC_X_01_CS"].error or ""))
        self.assertNotIn("auth_status", by_id["TC_X_03_CS"].error or "")
        self.assertEqual("fail", by_id["TC_X_03_CS"].status)
        self.assertEqual("skip", by_id["TC_X_04_CS"].status)
        self.assertIn("rig", (by_id["TC_X_04_CS"].error or "").lower())
        # transaction is answered now too, so the case that reads it runs: nothing is running
        # in this run, so its check decides and fails. That is the read being honest about an
        # empty station rather than the case being hidden behind a skip.
        self.assertNotIn("transaction", by_id["TC_X_02_CS"].error or "")
        self.assertEqual("fail", by_id["TC_X_02_CS"].status)

    def test_the_2_0_1_cases_that_need_the_station_report_skips_and_no_error(self) -> None:
        ids = ["TC_E_06_CS", "TC_E_14_CS", "TC_E_32_CS", "TC_I_02_CS", "TC_G_11_CS"]
        result = self._run(find(ids), port=9476)
        self.assertEqual([item.case.id for item in result.cases], ids)
        for item in result.cases:
            self.assertEqual(item.status, "skip", f"{item.case.id}: {item.error}")
            # Not the station's own EV state any more: whether a cable is in is read from the
            # connector status the station reports. What is left is the rig this run has none
            # of, a member only the reference station has, or a display a CSMS cannot see.
            self.assertNotIn("EV state", item.error or "")
        self.assertEqual([item.case.id for item in result.cases if item.status == "error"], [])


def run_external_against_reference_station(
    cases: list[Case],
    port: int,
    station_config: ChargePointConfig | None = None,
    *,
    station_faults: tuple[str, ...] = (),
    runner_config: ChargePointConfig | None = None,
):
    """Run external-mode cases while the reference station dials in, as a real one would.

    ``station_faults`` gives the station one named defect, the way the fault matrix does for
    an internal run: the case has to fail a station that misbehaves here too, or running
    against a real one would only mean the case never looks. ``runner_config`` is the
    station's capability declaration as the run reads it, which a case that reads
    ``ctx.cp.cfg`` needs to match the station the suite was told about.
    """

    async def main():
        from ocppconform.faults import Faults

        runner = SuiteRunner(case_timeout=30)
        if runner_config is not None:
            runner.cp_config = runner_config
        url = f"ws://127.0.0.1:{port}/CP001"
        cp = ReferenceChargePoint(
            station_config or ChargePointConfig(identity="CP001"),
            faults=Faults(names=frozenset(station_faults)) if station_faults else None,
        )

        async def station() -> None:
            await asyncio.sleep(0.5)
            await cp.connect(url)
            await cp.boot()

        task = asyncio.create_task(station())
        try:
            return await runner.run_external(cases, url, connect_timeout=20)
        finally:
            task.cancel()
            await cp.close()

    return asyncio.run(main())


class ExternalTlsListenerCaseTest(unittest.TestCase):
    """A case that needs the suite's own TLS listener cannot run in an external run.

    External mode serves the station over plain ``ws://``: the CSMS has no TLS endpoint and
    therefore never asks for a client certificate. A case that asserts on the client
    certificate a TLS listener requested would fail a station that did exactly what the
    external run asked of it, so it is skipped with that reason instead.
    """

    def test_the_client_certificate_case_skips_rather_than_failing(self) -> None:
        result = run_external_against_reference_station(find(["TC_A_07_CS"]), port=9477)
        case = result.cases[0]
        self.assertEqual(case.status, "skip", case.error)
        self.assertIn("TLS listener", case.error or "")


class ExternalStationPasswordCaseTest(unittest.TestCase):
    """TC_A_10_CS judges the password the station uses, not the suite's own default.

    A station under test is configured by whoever runs the suite: its BasicAuthPassword is
    its own, and the suite never sees it except on the connection the station opens. The
    case used to compare the password on the new connection against
    ``ctx.cp.cfg.basic_auth_password``, which is the reference station's fixture password
    and means nothing on a station somebody else configured, so a conformant station
    failed the check.
    """

    def test_the_password_the_station_kept_is_the_one_it_connected_with(self) -> None:
        station = ChargePointConfig(identity="CP001", basic_auth_password="Station-Own-Pass-2026")
        result = run_external_against_reference_station(
            find(["TC_A_10_CS"]), port=9478, station_config=station
        )
        case = result.cases[0]
        failed = [(check.name, check.detail) for check in case.checks if not check.ok]
        self.assertEqual(case.status, "pass", failed)
        self.assertIn(
            "the new connection still uses the password the station was configured with",
            {check.name for check in case.checks},
        )

    def test_the_reconnect_window_covers_a_real_reboot(self) -> None:
        from ocppconform.cases import a_security

        self.assertGreaterEqual(a_security.REBOOT_WINDOW_S, 60.0)
        case = next(case for case in find(["TC_A_10_CS"]))
        self.assertIsNotNone(case.timeout, "the case declares no timeout, so the suite default cuts the wait")
        self.assertGreater(case.timeout or 0.0, a_security.REBOOT_WINDOW_S)


if __name__ == "__main__":
    unittest.main()


class PhysicalActionFlagTest(unittest.TestCase):
    """TC_G_20_CS needs hands, and says so instead of erroring on a station that has none.

    The case fails the connector's plug retention lock. That is a physical mechanism: the
    attribute it calls is on the suite's reference station and not on ExternalChargePoint, so
    on a real station the case raised StationInternal and the runner turned it into an error.
    The flag is what makes it a named skip instead, and it has to be on the case because only
    the case knows what it asks the station to do.
    """

    def test_the_lock_failure_case_is_marked_as_needing_a_physical_action(self) -> None:
        from ocppconform.cases import all_cases

        case = next(case for case in all_cases() if case.id == "TC_G_20_CS")
        self.assertTrue(case.needs_physical_action, "TC_G_20_CS would be attempted on a real station")

    def test_an_external_station_cannot_fail_its_lock(self) -> None:
        """The fact the flag rests on: the attribute is not on an external station."""
        from ocppconform import external

        csms = FakeCSMS()
        station = external.ExternalChargePoint(ChargePointConfig(), csms)  # type: ignore[arg-type]
        self.assertFalse(hasattr(station, "connector_lock_failure"))


class LockFailureWireCheckTest(unittest.TestCase):
    """TC_G_20_CS reads the wire, not the station's own transaction object.

    The check was ctx.cp.transaction is None, which is the reference station's internal state:
    an external station does not have it, and a station whose start point is Authorized or
    EVConnected legitimately has a transaction open while it still refuses to charge through a
    connector whose lock has failed. The document's assertion is about the wire - no
    TransactionEvent reports the session charging - so the fault that charges anyway has to be
    caught there.
    """

    def test_the_fault_that_charges_anyway_fails_the_wire_check(self) -> None:
        from ocppconform.cases import all_cases
        from ocppconform.faults import build
        from ocppconform.runner import SuiteRunner

        case = next(case for case in all_cases() if case.id == "TC_G_20_CS")
        clean = asyncio.run(SuiteRunner(case_timeout=60).run_case(case))
        self.assertEqual("pass", clean.status, [c.name for c in clean.checks if not c.ok])
        faulted = asyncio.run(
            SuiteRunner(case_timeout=60, faults=build(["lock_failure_charges_anyway"])).run_case(case)
        )
        self.assertEqual("fail", faulted.status)
        self.assertIn(
            "G20: no charge starts through that connector",
            [check.name for check in faulted.checks if not check.ok],
        )

    def test_the_case_does_not_read_the_stations_transaction_object(self) -> None:
        """The object that made the case error on a real station is not consulted any more."""
        import inspect

        from ocppconform.cases.g_availability import tc_g_20_cs

        source = inspect.getsource(tc_g_20_cs)
        self.assertNotIn("ctx.cp.transaction is None", source, "the case still reads the station's own transaction")
        self.assertIn('"Charging" not in states', source, "the case no longer checks the wire for a charge")


class LockFailurePreconditionTest(unittest.TestCase):
    """TC_G_20_CS does not require the connector to be Occupied after a lock failure.

    Two things had to change together. common.ev_connected_pre_session asserted Occupied over
    the whole window, so an Occupied from an earlier step satisfied it and a station that
    reported something else for its own plug-in went unnoticed; it now marks before its
    plug-in. And the case itself called that reusable state after failing the lock, where a
    station may report Faulted: with the helper fixed, the precondition failed before the
    case's own assertions ran.

    The station switch lock_failure_reports_faulted reports Faulted when the cable goes in on
    a failed lock. With it on, the case must pass on its own assertions and must not fail a
    precondition it does not own.
    """

    def test_a_faulted_connector_does_not_fail_the_case(self) -> None:
        from ocppconform.cases import all_cases
        from ocppconform.faults import Faults

        case = next(case for case in all_cases() if case.id == "TC_G_20_CS")
        for label, faults in (
            ("clean", None),
            ("faulted", Faults(frozenset({"lock_failure_reports_faulted"}))),
        ):
            with self.subTest(station=label):
                result = asyncio.run(SuiteRunner(case_timeout=60, faults=faults).run_case(case))
                self.assertEqual(
                    "pass", result.status, f"{label}: {[c.name for c in result.checks if not c.ok]}"
                )

    def test_the_reusable_state_marks_before_its_own_plug_in(self) -> None:
        """The stale-frame guard the helper needs, read from its source."""
        import inspect

        from ocppconform.cases._common import ev_connected_pre_session

        source = inspect.getsource(ev_connected_pre_session)
        self.assertIn("status_before = len(", source)
        self.assertLess(source.index("status_before = len("), source.index("await ctx.cp.plug_in()"))
        self.assertIn("[status_before:]", source)


class CacheAuthorizedWireCheckTest(unittest.TestCase):
    """TC_C_13_CS reads the wire, not the station's transaction object.

    The case asserted ctx.cp.transaction is not None. That object is the reference station's own
    bookkeeping: ExternalChargePoint has no such attribute, so the case raised StationInternal
    there and dropped out of a rig run instead of running. A started transaction on the wire is
    one whose event carries a transactionId.
    """

    def test_the_transaction_object_comes_from_the_frames(self) -> None:
        from ocppconform import external

        station = external.ExternalChargePoint(ChargePointConfig(), FakeCSMS())  # type: ignore[arg-type]
        # The station's own transaction table is not visible to a CSMS, so the read is built
        # from the TransactionEvent frames this connection carried: nothing sent, nothing
        # running. What it returns when a transaction is reported is pinned in
        # TransactionsFromFramesTest.
        self.assertTrue(hasattr(station, "transaction"))
        self.assertIsNone(station.transaction)
        self.assertEqual({}, station.transactions)

    def test_the_case_does_not_read_the_station_object(self) -> None:
        import inspect

        from ocppconform.cases.c_authorization import tc_c_13_cs

        source = inspect.getsource(tc_c_13_cs)
        self.assertNotIn("ctx.cp.transaction is not None", source)
        self.assertIn("transactionId", source, "the case no longer checks the transaction on the wire")


class WssDialPathTest(unittest.TestCase):
    """A wss:// URL gives the external listener TLS, so A_04 and A_22 can run externally.

    The external harness listened on plain ws whatever URL it was given, so the two cases
    that assert TLS session properties could never pass against a real station. The scheme
    now decides, and this holds the wiring: the listener is built with TLS options.
    """

    def test_a_wss_url_gives_the_listener_tls_options(self) -> None:
        import asyncio

        from ocppconform.runner import SuiteRunner

        recorded: dict = {}

        class _RecordingCSMS:
            def __init__(self, config, **kwargs) -> None:
                recorded.update(kwargs)

            async def start(self) -> None:
                pass

            async def wait_for_cp(self, timeout: float) -> None:
                raise RuntimeError("no station in this test")

            async def stop(self) -> None:
                pass

        runner = SuiteRunner()
        runner.csms_class = _RecordingCSMS  # type: ignore[assignment]
        with self.assertRaises(RuntimeError):
            asyncio.run(
                runner.run_external([], "wss://127.0.0.1:9000/CP001", connect_timeout=0.01)
            )
        self.assertIsNotNone(recorded.get("tls_options"), "a wss:// URL left the listener plain")

    def test_a_ws_url_still_asks_for_no_tls(self) -> None:
        import asyncio

        from ocppconform.runner import SuiteRunner

        recorded: dict = {}

        class _RecordingCSMS:
            def __init__(self, config, **kwargs) -> None:
                recorded.update(kwargs)

            async def start(self) -> None:
                pass

            async def wait_for_cp(self, timeout: float) -> None:
                raise RuntimeError("no station in this test")

            async def stop(self) -> None:
                pass

        runner = SuiteRunner()
        runner.csms_class = _RecordingCSMS  # type: ignore[assignment]
        with self.assertRaises(RuntimeError):
            asyncio.run(
                runner.run_external([], "ws://127.0.0.1:9000/CP001", connect_timeout=0.01)
            )
        self.assertIsNone(recorded.get("tls_options"), "a ws:// URL asked for TLS")


class AuthStatusTest(unittest.TestCase):
    """The external driver reports the CSMS's answer to the station's last AuthorizeRequest.

    common.energy_transfer_started reads ctx.cp.auth_status unconditionally, and the external
    driver had no such attribute, so the shared helper raised StationInternal and every case
    that goes through it skipped. It is read from the frames the connection carried, and it
    answers None rather than a guess when the frames do not settle it.
    """

    def _driver(self, csms):
        from ocppconform import external
        from ocppconform.cp import ChargePointConfig

        return external.ExternalChargePoint(ChargePointConfig(), csms)  # type: ignore[arg-type]

    def test_the_answer_to_the_last_authorize_request_is_reported(self):
        csms = FakeCSMS()
        csms.session.add("Authorize", {"idToken": {"idToken": "04A1B2C3", "type": "ISO14443"}}, "auth-1")
        csms.trace.frames.append(
            types.SimpleNamespace(
                kind="CALLRESULT", unique_id="auth-1", payload={"idTokenInfo": {"status": "Accepted"}}
            )
        )
        self.assertEqual(self._driver(csms).auth_status, "Accepted")

    def test_no_authorize_request_means_no_status(self):
        self.assertIsNone(self._driver(FakeCSMS()).auth_status)

    def test_an_unanswered_request_means_no_status(self):
        csms = FakeCSMS()
        csms.session.add("Authorize", {"idToken": {"idToken": "04A1B2C3", "type": "ISO14443"}}, "auth-1")
        self.assertIsNone(self._driver(csms).auth_status)

    def test_a_refused_request_means_no_status_rather_than_a_status(self):
        csms = FakeCSMS()
        csms.session.add("Authorize", {"idToken": {"idToken": "04A1B2C3", "type": "ISO14443"}}, "auth-1")
        csms.trace.frames.append(
            types.SimpleNamespace(kind="CALLERROR", unique_id="auth-1", payload={"errorCode": "InternalError"})
        )
        self.assertIsNone(self._driver(csms).auth_status)


class StartEnergyTransferEndpointTest(unittest.TestCase):
    """The rig action API carries start-energy-transfer, which the shared helper calls."""

    def test_the_client_calls_the_connector_endpoint(self):
        from ocppconform.actions import ActionClient

        calls: list[tuple] = []
        client = ActionClient("http://rig.example")

        async def fake_call(method, path, payload=None):
            calls.append((method, path, payload))
            return {}

        client._call = fake_call  # type: ignore[assignment]
        asyncio.run(client.start_energy_transfer(2, 1))
        self.assertEqual(calls, [("POST", "/connectors/2/1/start-energy-transfer", None)])


class EmptyGetVariablesTest(unittest.TestCase):
    """Nothing to restore means no GetVariablesRequest, not an illegal empty one."""

    def test_no_variables_to_read_sends_no_request(self):
        from ocppconform import external
        from ocppconform.cp import ChargePointConfig

        csms = FakeCSMS()
        sent: list = []
        original = csms.call

        async def recording_call(action, payload=None, timeout=None):
            sent.append((action, payload))
            return await original(action, payload, timeout)

        csms.call = recording_call  # type: ignore[assignment]
        cp = external.ExternalChargePoint(ChargePointConfig(), csms)  # type: ignore[arg-type]
        self.assertEqual(asyncio.run(cp._read_variables([])), {})
        self.assertEqual(sent, [], "an empty getVariableData is not a legal GetVariablesRequest")


class GroupAEndpointTest(unittest.TestCase):
    """The four Group A endpoints, each a thin call over a station method that already exists."""

    def _client(self):
        from ocppconform.actions import ActionClient

        calls: list[tuple] = []
        client = ActionClient("http://rig.example")

        async def fake_call(method, path, payload=None):
            calls.append((method, path, payload))
            return {}

        client._call = fake_call  # type: ignore[assignment]
        return client, calls

    def test_unplug_calls_the_connector_endpoint(self):
        client, calls = self._client()
        asyncio.run(client.unplug(1, 2))
        self.assertEqual(calls, [("POST", "/connectors/1/2/unplug", None)])

    def test_disconnect_calls_the_station_endpoint(self):
        client, calls = self._client()
        asyncio.run(client.disconnect())
        self.assertEqual(calls, [("POST", "/disconnect", None)])

    def test_local_generation_carries_the_limit(self):
        client, calls = self._client()
        asyncio.run(client.local_generation(4000.0))
        self.assertEqual(calls, [("POST", "/local-generation", {"limit": 4000.0})])

    def test_external_constraint_carries_the_limit(self):
        client, calls = self._client()
        asyncio.run(client.external_constraint(2500.0))
        self.assertEqual(calls, [("POST", "/external-constraint", {"limit": 2500.0})])
class DisplayReportStation(FakeCSMS):
    """A station that answers GetDisplayMessages the way a real one does.

    The response carries a status and nothing else: the messages themselves arrive in the
    NotifyDisplayMessages the station sends afterwards, which is why the driver waits for
    that notification instead of reading a list out of the answer.
    """

    def __init__(
        self,
        *,
        status: str = "Accepted",
        messages: tuple[dict, ...] = (),
        report: bool = True,
        call_error: tuple[str, str] | None = None,
    ) -> None:
        super().__init__()
        self.status = status
        self.messages = list(messages)
        self.report = report
        self.call_error = call_error

    async def call(self, action: str, payload: dict, timeout: float | None = None) -> dict:
        if action != "GetDisplayMessages":
            return await super().call(action, payload, timeout)
        self.sent.append((action, payload))
        if self.call_error is not None:
            raise rpc.CallErrorResponse(*self.call_error)
        if self.report:
            # The station sends the messages in a notification of its own, after it has
            # answered the request: that is the frame the driver has to wait for.
            self.trace.frames.append(
                types.SimpleNamespace(
                    index=len(self.trace.frames),
                    t=0.0,
                    at="",
                    direction="cp->csms",
                    kind="CALL",
                    action="NotifyDisplayMessages",
                    unique_id=f"notify-{payload['requestId']}",
                    payload={"requestId": payload["requestId"], "messageInfo": self.messages},
                )
            )
        return {"status": self.status}


class ReportedDisplayMessagesTest(unittest.TestCase):
    """What the station says it holds, asked over the wire.

    A CSMS cannot read a charge point's display memory. The driver asks, and the answer is
    the station's own report - which is the only thing a case can hold a real station to.
    """

    def _driver(self, csms: FakeCSMS) -> "external.ExternalChargePoint":
        return external.ExternalChargePoint(ChargePointConfig(), csms)  # type: ignore[arg-type]

    def test_the_report_is_the_messages_the_station_sent(self):
        message = {"id": 1, "priority": "NormalCycle", "message": {"format": "ASCII", "content": "Welcome"}}
        csms = DisplayReportStation(messages=(message,))
        held = asyncio.run(self._driver(csms).reported_display_messages())
        self.assertEqual(held, {1: message})
        self.assertEqual(csms.sent[-1][0], "GetDisplayMessages")

    def test_a_station_that_reports_nothing_has_not_said_it_holds_nothing(self):
        # Accepted and then silence is not "the station holds nothing": a case that read it
        # that way would pass a station that lost the report.
        csms = DisplayReportStation(report=False)
        with mock.patch.object(external, "DISPLAY_REPORT_TIMEOUT_S", 0.2):
            with self.assertRaises(RuntimeError) as caught:
                asyncio.run(self._driver(csms).reported_display_messages())
        self.assertIn("NotifyDisplayMessages", str(caught.exception))

    def test_unknown_is_an_empty_report(self):
        csms = DisplayReportStation(status="Unknown")
        self.assertEqual(asyncio.run(self._driver(csms).reported_display_messages()), {})

    def test_a_station_without_the_action_is_a_skip_that_names_it(self):
        csms = DisplayReportStation(call_error=("NotImplemented", "no display messages here"))
        with self.assertRaises(external.ActionUnavailable) as caught:
            asyncio.run(self._driver(csms).reported_display_messages())
        self.assertIn("GetDisplayMessages", str(caught.exception))


class ExternalDisplayMessageCaseTest(unittest.TestCase):
    """The display cases that ask what the station holds, against a station that dials in.

    Each read ``ctx.cp.display_messages``, which is the suite's own station's memory, so an
    external run skipped them. The driver asks instead, and the check is the station's own
    report - which a station that keeps what it refused, or refuses what it should keep,
    fails.
    """

    def test_the_cases_that_ask_what_the_station_holds_run_and_pass(self) -> None:
        result = run_external_against_reference_station(
            find(["TC_O_10_CS", "TC_O_12_CS", "TC_O_19_CS"]), port=9481
        )
        for item in result.cases:
            failed = [(check.name, check.detail) for check in item.checks if not check.ok]
            self.assertEqual(item.status, "pass", f"{item.case.id}: {item.error} {failed}")

    def test_a_station_that_keeps_a_message_it_refused_fails_the_case(self) -> None:
        result = run_external_against_reference_station(
            find(["TC_O_10_CS"]),
            port=9482,
            station_faults=("display_message_unknown_transaction_accepted",),
        )
        item = result.cases[0]
        self.assertEqual(item.status, "fail", item.error)
        self.assertIn("O10: the station holds no such message", {check.name for check in item.failed_checks})

    def test_a_station_that_keeps_the_old_message_fails_the_replacement_case(self) -> None:
        result = run_external_against_reference_station(
            find(["TC_O_12_CS"]),
            port=9483,
            station_faults=("display_message_replace_appends",),
        )
        item = result.cases[0]
        self.assertEqual(item.status, "fail", item.error)
        self.assertIn("O12: the station holds the new content", {check.name for check in item.failed_checks})

    def test_the_unsupported_priority_case_runs_with_the_capability_the_run_declares(self) -> None:
        # The case reads the priorities the run declares, so the station the suite was told
        # about and the station that dialled in have to be the same one: a display with two
        # priorities, and NormalCycle is the third.
        declared = replace(ChargePointConfig(identity="CP001"), display_priorities=("AlwaysFront", "InFront"))
        result = run_external_against_reference_station(
            find(["TC_O_17_CS"]), port=9484, station_config=declared, runner_config=declared
        )
        item = result.cases[0]
        failed = [(check.name, check.detail) for check in item.checks if not check.ok]
        self.assertEqual(item.status, "pass", f"{item.error} {failed}")
        self.assertIn("O17: the station holds no such message", {check.name for check in item.checks})

    def test_a_station_that_accepts_the_unsupported_priority_fails_the_case(self) -> None:
        declared = replace(ChargePointConfig(identity="CP001"), display_priorities=("AlwaysFront", "InFront"))
        result = run_external_against_reference_station(
            find(["TC_O_17_CS"]),
            port=9485,
            station_config=declared,
            runner_config=declared,
            station_faults=("display_unsupported_priority_accepted",),
        )
        item = result.cases[0]
        self.assertEqual(item.status, "fail", item.error)
        self.assertIn("O17: the station holds no such message", {check.name for check in item.failed_checks})

    def test_a_station_that_accepts_the_unsupported_format_fails_the_case(self) -> None:
        result = run_external_against_reference_station(
            find(["TC_O_19_CS"]),
            port=9486,
            station_faults=("display_unsupported_format_accepted",),
        )
        item = result.cases[0]
        self.assertEqual(item.status, "fail", item.error)
        self.assertIn("O19: the station holds no such message", {check.name for check in item.failed_checks})


def run_external_21_against_reference_station(
    cases: list[Case], port: int, *, station_faults: tuple[str, ...] = ()
):
    """The same, for the 2.1 case list and the 2.1 station."""

    async def main():
        from ocppconform import runner21
        from ocppconform.cp21 import ChargePoint21Config, ReferenceChargePoint21
        from ocppconform.faults import Faults

        runner = runner21.SuiteRunner21(case_timeout=30, cp_config=ChargePoint21Config(identity="CP001"))
        url = f"ws://127.0.0.1:{port}/CP001"
        cp = ReferenceChargePoint21(
            ChargePoint21Config(identity="CP001"),
            faults=Faults(names=frozenset(station_faults)) if station_faults else None,
        )

        async def station() -> None:
            await asyncio.sleep(0.5)
            await cp.connect(url)
            await cp.boot()

        task = asyncio.create_task(station())
        try:
            return await runner.run_external(cases, url, connect_timeout=20)
        finally:
            task.cancel()
            await cp.close()

    return asyncio.run(main())


class ExternalDisplayLanguageCaseTest(unittest.TestCase):
    """TC_O_100_CS is a 2.1 case, and it reads the station's messages the same way."""

    @staticmethod
    def _case(case_id: str) -> list[Case]:
        from ocppconform.cases21 import all_cases21

        return [case for case in all_cases21() if case.id == case_id]

    def test_the_language_case_runs_and_reads_the_station_report(self) -> None:
        result = run_external_21_against_reference_station(self._case("TC_O_100_CS"), port=9487)
        item = result.cases[0]
        failed = [(check.name, check.detail) for check in item.checks if not check.ok]
        self.assertEqual(item.status, "pass", f"{item.error} {failed}")
        self.assertIn("O100: the station holds no such message", {check.name for check in item.checks})

    def test_a_station_that_accepts_the_unsupported_language_fails_the_case(self) -> None:
        result = run_external_21_against_reference_station(
            self._case("TC_O_100_CS"),
            port=9488,
            station_faults=("display_unsupported_language_accepted",),
        )
        item = result.cases[0]
        self.assertEqual(item.status, "fail", item.error)
        self.assertIn("O100: the station holds no such message", {check.name for check in item.failed_checks})


class EvStateOnTheWireTest(unittest.TestCase):
    """Whether a cable is in comes from the connector status, not from inside the station.

    Fifty-three of the Edition 3 cases enter the EnergyTransferStarted state, which asks
    whether the cable is in. A CSMS cannot read that from the station; it can read the
    connector status the station reports for it, and that status can be wrong - which is
    the point of reading it rather than assuming it. A station that plugs a cable in and
    still reports Available is failed by the state that follows, not believed.
    """

    def _run(self, case_ids: list[str], port: int, faults: tuple[str, ...] = ()):
        from ocppconform import actions
        from ocppconform.faults import Faults

        async def main():
            runner = SuiteRunner(case_timeout=30)
            url = f"ws://127.0.0.1:{port}/CP001"
            cp = ReferenceChargePoint(
                ChargePointConfig(identity="CP001"),
                faults=Faults(names=frozenset(faults)) if faults else None,
            )
            server = actions.ActionServer(cp, asyncio.get_running_loop())
            server.start()

            async def station() -> None:
                await asyncio.sleep(0.5)
                await cp.connect(url)
                await cp.boot()

            task = asyncio.create_task(station())
            try:
                return await runner.run_external(
                    find(case_ids), url, connect_timeout=20, actions_url=server.url
                )
            finally:
                task.cancel()
                await cp.close()
                server.stop()

        return asyncio.run(main())

    def test_the_cable_is_read_from_the_connector_status_and_the_case_runs(self) -> None:
        result = self._run(["TC_E_03_CS"], port=9478)
        case = result.cases[0]
        self.assertNotIn("EV state", case.error or "")
        self.assertEqual("pass", case.status, case.error)

    def test_a_station_that_reports_available_with_the_cable_in_fails(self) -> None:
        result = self._run(["TC_E_03_CS"], port=9479, faults=("occupied_not_reported",))
        case = result.cases[0]
        self.assertEqual("fail", case.status, case.error)
        failed = [check.name for check in case.checks if not check.ok]
        self.assertTrue(any("Occupied" in name for name in failed), failed)


class FaultInjectionCaseTest(unittest.TestCase):
    """A case whose subject is a station defect says it cannot run, and why.

    The fourteen fault-injection cases make the station misbehave in one named way and
    check that it reports the misbehaviour correctly. A CSMS cannot inject a fault into a
    station, so the skip is correct and permanent - but it used to say the case "reads the
    station's own faults", which describes a read that never happens. Fault injection
    belongs to simulated mode, and the reason now says so.
    """

    def test_a_fault_injection_case_skips_with_the_reason_it_cannot_run(self) -> None:
        from ocppconform.cases.l_firmware import _force

        async def inject(ctx) -> None:
            _force(ctx, "no_installing_status")
            ctx.check("unreachable: the injection skipped the case", False, "")

        async def main():
            runner = SuiteRunner(case_timeout=10)
            url = "ws://127.0.0.1:9480/CP001"
            cp = ReferenceChargePoint(ChargePointConfig(identity="CP001"))

            async def station() -> None:
                await asyncio.sleep(0.5)
                await cp.connect(url)
                await cp.boot()

            case = Case(id="TC_X_09_CS", title="injects a fault", part6="test", purpose="test", run=inject)
            task = asyncio.create_task(station())
            try:
                return await runner.run_external([case], url, connect_timeout=20)
            finally:
                task.cancel()
                await cp.close()

        result = asyncio.run(main())
        case_result = result.cases[0]
        self.assertEqual("skip", case_result.status, case_result.error)
        self.assertIn("injects a station fault", case_result.error or "")
        self.assertNotIn("reads the station's own", case_result.error or "")


class InstalledCertificatesOnTheWireTest(unittest.TestCase):
    """A certificate is looked for in the station's own listing, against what the CSMS signed.

    The listing is the observation and the serial is the expectation: the station answers
    GetInstalledCertificateIds and the CSMS knows which certificate it signed. A case that
    took both from the station would agree with itself however wrong the station was, so the
    test asks for a serial the station does not hold and requires the case to fail and say
    what it did find.
    """

    @staticmethod
    def _case(case_id: str, run) -> Case:
        return Case(id=case_id, title=case_id, part6="test", purpose="test", run=run)

    def test_a_certificate_the_station_does_not_list_fails_and_names_the_listing(self) -> None:
        async def missing(ctx) -> None:
            listed = await common.installed_certificate_serials(ctx, "CSMSRootCertificate")
            ctx.check(
                "the certificate is stored as CSMSRootCertificate",
                "DEADBEEF" in listed,
                f"the CSMS shipped serial DEADBEEF; the station lists {listed or 'no CSMSRootCertificate'}",
            )

        async def main():
            runner = SuiteRunner(case_timeout=20)
            url = "ws://127.0.0.1:9481/CP001"
            cp = ReferenceChargePoint(ChargePointConfig(identity="CP001"))

            async def station() -> None:
                await asyncio.sleep(0.5)
                await cp.connect(url)
                await cp.boot()

            case = self._case("TC_X_10_CS", missing)
            task = asyncio.create_task(station())
            try:
                return await runner.run_external([case], url, connect_timeout=20)
            finally:
                task.cancel()
                await cp.close()

        result = asyncio.run(main())
        case_result = result.cases[0]
        self.assertEqual("fail", case_result.status, case_result.error)
        failed = [check for check in case_result.checks if not check.ok]
        self.assertTrue(failed, case_result.checks)
        self.assertIn("DEADBEEF", failed[0].detail or "")
        self.assertIn("station lists", failed[0].detail or "")

    def test_the_station_certificate_reason_says_no_substitute_exists(self) -> None:
        """A CSMS cannot ask which charging-station certificate is installed, and the skip says so."""

        async def reads_installed(ctx) -> None:
            ctx.check("the certificate is installed", bool(ctx.cp.installed), "no installed store")

        async def main():
            runner = SuiteRunner(case_timeout=20)
            url = "ws://127.0.0.1:9482/CP001"
            cp = ReferenceChargePoint(ChargePointConfig(identity="CP001"))

            async def station() -> None:
                await asyncio.sleep(0.5)
                await cp.connect(url)
                await cp.boot()

            case = self._case("TC_X_12_CS", reads_installed)
            task = asyncio.create_task(station())
            try:
                return await runner.run_external([case], url, connect_timeout=20)
            finally:
                task.cancel()
                await cp.close()

        result = asyncio.run(main())
        case_result = result.cases[0]
        self.assertEqual("skip", case_result.status, case_result.error)
        self.assertIn("no ChargingStationCertificate type", case_result.error or "")


class ExternalSkipAfterFailedCheckTest(unittest.TestCase):
    """A skip that arrives after a check has failed does not report the case as skipped.

    A station would show green on a case whose assertions were already red: the skip says the
    case could not be finished, and the failed check says it was finished far enough to find
    something wrong. The failure is the finding; the skip reason is why there is no more.
    """

    def test_a_late_skip_reports_the_failed_check(self) -> None:
        base = find(["TC_A_01_CS"])[0]

        async def run(ctx) -> None:
            ctx.check("the station does the thing under test", False, "deliberately red")
            raise external.StationInternal("the case reads the station's own state")

        result = run_external_against_reference_station([replace(base, run=run)], port=9488)
        got = result.cases[0]
        self.assertEqual("fail", got.status, got.error)
        self.assertIn("skipped for its own reason", got.error or "")
        self.assertIn("the station does the thing under test", got.error or "")

    def test_a_clean_skip_stays_a_skip(self) -> None:
        base = find(["TC_A_01_CS"])[0]

        async def run(ctx) -> None:
            ctx.check("the station does the thing under test", True, "green")
            raise external.StationInternal("the case reads the station's own state")

        result = run_external_against_reference_station([replace(base, run=run)], port=9489)
        got = result.cases[0]
        self.assertEqual("skip", got.status, got.error)


class TransactionEventsNotReportedTest(unittest.TestCase):
    """The fault that makes a frames-derived transaction read able to be wrong.

    A read built from TransactionEvent frames agrees with the frames by construction, so the
    only thing that proves it can be wrong is a station whose frames are missing: it charges
    and says nothing. The case that asserts a transaction started has to fail there, and pass
    against the same station with the fault off.
    """

    def _run(self, port: int, faults: tuple[str, ...]):
        from ocppconform import actions
        from ocppconform.cases21 import all_cases21
        from ocppconform.faults import Faults

        cases = [case for case in all_cases21() if case.id == "TC_C_08_CS"]
        self.assertEqual(1, len(cases), "TC_C_08_CS is not in the 2.1 registry")

        async def main():
            runner = SuiteRunner(case_timeout=30)
            url = f"ws://127.0.0.1:{port}/CP001"
            cp = ReferenceChargePoint(
                ChargePointConfig(identity="CP001"),
                faults=Faults(names=frozenset(faults)) if faults else None,
            )
            server = actions.ActionServer(cp, asyncio.get_running_loop())
            server.start()

            async def station() -> None:
                await asyncio.sleep(0.5)
                await cp.connect(url)
                await cp.boot()

            task = asyncio.create_task(station())
            try:
                return await runner.run_external(cases, url, connect_timeout=20, actions_url=server.url)
            finally:
                task.cancel()
                await cp.close()
                server.stop()

        return asyncio.run(main())

    def test_a_case_asserting_a_transaction_started_fails_against_a_silent_station(self) -> None:
        clean = self._run(9490, ())
        self.assertEqual("pass", clean.cases[0].status, clean.cases[0].error)
        silent = self._run(9491, ("transaction_events_not_reported",))
        self.assertEqual("fail", silent.cases[0].status, silent.cases[0].error)
        failed = [check.name for check in silent.cases[0].checks if not check.ok]
        self.assertIn("energy transfer is started", failed, failed)
        # The control tests itself, not only its effect: if the fault stopped working - a
        # renamed gate, a gate moved below the send - the case would pass again for the wrong
        # reason and the control would look intact. The frames are the thing that says whether
        # the station really said nothing.
        def tx_frames(result):
            return [
                frame for frame in result.cases[0].frames
                if getattr(frame, "action", "") == "TransactionEvent"
            ]

        self.assertTrue(tx_frames(clean), "the clean run sent no TransactionEvent, so the fault proves nothing")
        self.assertEqual([], tx_frames(silent), "the station with the fault on still sent TransactionEvent")


class TransactionsFromFramesTest(unittest.TestCase):
    """The read itself, driven by frames, independent of the cases that use it.

    A read that 80 cases depend on cannot be validated by those cases: they are what it is
    for. These pin what it returns, including the empty answer, so a change to the read fails
    here rather than silently redefining what those cases mean.
    """

    def _station(self, events):
        cp = external.ExternalChargePoint.__new__(external.ExternalChargePoint)
        cp.cfg = ChargePointConfig()
        cp.connection_calls = lambda action=None: [
            types.SimpleNamespace(action="TransactionEvent", payload=payload) for payload in events
        ]
        return cp

    def _started(self, transaction_id="T1", token="TOKEN1", state="Charging"):
        return {
            "eventType": "Started",
            "seqNo": 0,
            "idToken": {"idToken": token, "type": "ISO14443"},
            "transactionInfo": {
                "transactionId": transaction_id,
                "chargingState": state,
                "evse": {"id": 1},
                "connectorId": 1,
            },
        }

    def test_nothing_reported_is_nothing_running(self) -> None:
        cp = self._station([])
        self.assertEqual({}, cp.transactions)
        self.assertIsNone(cp.transaction)

    def test_a_started_transaction_is_running_with_what_the_frame_carried(self) -> None:
        cp = self._station([self._started()])
        running = cp.transactions[(1, 1)]
        self.assertEqual("T1", running.transaction_id)
        self.assertEqual("TOKEN1", running.id_token)
        self.assertEqual("Charging", running.charging_state)
        self.assertEqual("T1", cp.transaction.transaction_id)

    def test_an_ended_transaction_is_not_running(self) -> None:
        ended = {"eventType": "Ended", "transactionInfo": {"transactionId": "T1", "evse": {"id": 1}, "connectorId": 1}}
        cp = self._station([self._started(), ended])
        self.assertEqual({}, cp.transactions)

    def test_a_second_transaction_does_not_replace_the_first_connector(self) -> None:
        other = self._started(transaction_id="T2", token="TOKEN2")
        other["transactionInfo"]["connectorId"] = 2
        cp = self._station([self._started(), other])
        self.assertEqual({"T1", "T2"}, {t.transaction_id for t in cp.transactions.values()})

class SchemaEditionTest(unittest.TestCase):
    """A 2.1 run validates against the 2.1 schemas, and a 2.0.1 run against its own.

    The external 2.1 path reaches Edition 4 through part6_edition rather than through the 2.1
    runner, and it was handing the schema store the 2.0.1 directory: a 2.1 case was measured
    against rules that do not contain the message or the field it was sending. Both directions
    are pinned here, because a fix that only widens the 2.1 side could hide the reverse.
    """

    PROFILE = {
        "evseId": 1,
        "chargingProfile": {
            "id": 1,
            "stackLevel": 0,
            "chargingProfilePurpose": "TxDefaultProfile",
            "chargingProfileKind": "Absolute",
            "chargingSchedule": [
                {
                    "id": 1,
                    "chargingRateUnit": "W",
                    "chargingSchedulePeriod": [
                        {"startPeriod": 0, "limit": 6000.0, "operationMode": "CentralSetpoint"}
                    ],
                }
            ],
        },
    }

    def test_an_edition_4_run_reads_the_2_1_schemas(self) -> None:
        runner = SuiteRunner(part6_edition=4)
        self.assertEqual("2.1", runner.schemas.version)
        self.assertIn("SetDefaultTariffRequest", runner.schemas.names())
        self.assertEqual([], runner.schemas.validate("SetChargingProfileRequest", self.PROFILE))

    def test_a_2_0_1_run_reads_its_own_schemas(self) -> None:
        runner = SuiteRunner(part6_edition=3)
        self.assertEqual("2.0.1", runner.schemas.version)
        self.assertNotIn("SetDefaultTariffRequest", runner.schemas.names())
        errors = runner.schemas.validate("SetChargingProfileRequest", self.PROFILE)
        self.assertTrue(errors, "the 2.0.1 schema accepted a 2.1-only field")
        self.assertIn("operationMode", " ".join(errors))
