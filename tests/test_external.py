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

from ocppconform import external, rpc
from ocppconform.cp import ChargePointConfig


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
        if action == "SetVariables":
            name = payload["setVariableData"][0]["variable"]["name"]
            if not self.accepts or name in self.rejects:
                return {"setVariableResult": [{"attributeStatus": "RejectedAttributeTypeMismatch"}]}
            return {"setVariableResult": [{"attributeStatus": "Accepted"}]}
        raise AssertionError(f"unexpected call {action}")


def station(csms: FakeCSMS) -> external.ExternalChargePoint:
    return external.ExternalChargePoint(ChargePointConfig(), csms)  # type: ignore[arg-type]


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


if __name__ == "__main__":
    unittest.main()
