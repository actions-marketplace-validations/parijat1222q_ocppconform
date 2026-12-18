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

from ocppconform import external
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

    async def call(self, action: str, payload: dict, timeout: float | None = None) -> dict:
        self.sent.append((action, payload))
        if action == "GetVariables":
            if self.reports is None:
                raise RuntimeError("the station does not answer GetVariables")
            return {
                "getVariableResult": [
                    {
                        "attributeStatus": "Accepted",
                        "attributeValue": self.reports,
                        "component": {"name": "TxCtrlr"},
                        "variable": {"name": "EVConnectionTimeOut"},
                    }
                ]
            }
        if action == "SetVariables":
            if not self.accepts:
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



if __name__ == "__main__":
    unittest.main()
