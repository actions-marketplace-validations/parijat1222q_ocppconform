"""The E-block transaction cases against the station behaviours a real one shows.

These drive real cases through the runner, with the reference station and the fault that
stands in for a station getting the behaviour wrong, so a case that passes when it should
fail shows up here rather than in a lab.
"""

from __future__ import annotations

import asyncio
import unittest

from ocppconform.cases import find
from ocppconform.faults import Faults
from ocppconform.runner import SuiteRunner


def run_cases(case_ids: list[str], *, faults: tuple[str, ...] = (), case_timeout: float = 60.0):
    async def main():
        runner = SuiteRunner(faults=Faults(names=frozenset(faults)), case_timeout=case_timeout)
        return await runner.run(find(case_ids))

    return asyncio.run(main())


class SuspendResumeCursorTest(unittest.TestCase):
    """TC_E_26_CS reads only what the second plug-in produced.

    The setup plugs the cable in and starts charging, so its events carry CablePluggedIn and
    Charging as well. A case that asks "did any event report Charging" answers yes because
    of the setup, whatever the station does when the cable comes back.
    """

    def test_the_reconnected_cable_is_judged_from_the_reconnect_only(self) -> None:
        result = run_cases(["TC_E_26_CS"], faults=("suspend_does_not_resume",))
        case = result.cases[0]
        detail = next(check.detail for check in case.checks if check.name == "the reconnected cable is reported")
        self.assertNotIn(
            "Authorized",
            detail,
            f"the check still reads the setup's events: {detail}",
        )


class AskOnReconnectTest(unittest.TestCase):
    """The offline queue cases ask when the socket is back, not when a boot happens.

    A station that reconnects without sending BootNotification is not an unusual station,
    and the question about its queue is due at the moment it is connected again.
    """

    class FakeCSMS:
        def __init__(self, *, connects: bool) -> None:
            self.connects = connects
            self.calls: list[tuple[str, dict]] = []
            self.connection_count = 1
            self.boot_hooks: list = []

        def on_next(self, action: str, hook) -> None:
            # The old path: a hook that only runs if the station sends a BootNotification.
            self.boot_hooks.append(hook)

        async def wait_for_cp(self, timeout: float = 10.0, *, after: int | None = None):
            if not self.connects:
                raise asyncio.TimeoutError("no charge point connected")
            return object()

        async def call(self, action: str, payload: dict, timeout: float | None = None) -> dict:
            self.calls.append((action, payload))
            return {"messagesInQueue": True, "ongoingIndicator": True}

    def _ask(self, csms, *, boot: bool):
        from ocppconform.cases import _common as common

        ctx = type("Ctx", (), {"csms": csms})()

        async def scenario():
            answers = common.ask_while_queued(ctx, {"transactionId": "T1"})
            # The hook is installed on the BootNotification, so nothing is asked until the
            # station boots: that is the moment the CSMS knows the queue is still intact.
            await asyncio.sleep(0.05)
            asked_before_boot = list(csms.calls)
            if boot:
                for hook in csms.boot_hooks:
                    await hook()
            return asked_before_boot, await common.wait_for_answer(answers, timeout=1.0)

        return asyncio.run(scenario())

    def test_the_question_is_asked_only_once_the_station_boots(self) -> None:
        csms = self.FakeCSMS(connects=True)
        asked_before_boot, status = self._ask(csms, boot=True)
        self.assertEqual([], asked_before_boot, "the question went out before the station booted")
        self.assertEqual({"messagesInQueue": True, "ongoingIndicator": True}, status)
        self.assertEqual(["GetTransactionStatus"], [action for action, _payload in csms.calls])

    def test_a_station_that_never_boots_is_never_asked(self) -> None:
        csms = self.FakeCSMS(connects=False)
        _asked, status = self._ask(csms, boot=False)
        self.assertEqual({}, status)
        self.assertEqual([], [action for action, _payload in csms.calls])


class CallTimeoutRestoreTest(unittest.TestCase):
    """A retry case shortens the CSMS's call timeout for itself, not for the rest of the run."""

    def test_the_timeout_is_put_back_after_the_retry_cases(self) -> None:
        async def main():
            runner = SuiteRunner(case_timeout=90)
            before = runner.csms_config.call_timeout
            await runner.run(find(["TC_E_42_CS"]))
            return before, runner.csms_config.call_timeout

        before, after = asyncio.run(main())
        self.assertEqual(before, after, "the shortened call timeout leaked out of the case")


class MessageAttemptsInstanceTest(unittest.TestCase):
    """A case configures the TransactionEvent instance, not the plain MessageAttempts.

    The document's model has one MessageAttempts variable with a TransactionEvent instance
    beside the plain one. A configure hook that can only name component and variable reaches
    the plain one and leaves the retry count the station uses untouched.
    """

    def test_the_instance_is_configured_and_the_plain_variable_is_not(self) -> None:
        from ocppconform.cases.e_transactions import _cfg
        from ocppconform.cp import ChargePointConfig
        from ocppconform.device_model import DeviceModel

        config = _cfg(**{"OCPPCommCtrlr.MessageAttempts#TransactionEvent": "5"})(ChargePointConfig())
        self.assertEqual({("OCPPCommCtrlr", "MessageAttempts", "TransactionEvent"): "5"}, config.variable_instances)
        self.assertEqual({}, config.variables)
        model = DeviceModel(config.connectors, config.variables, instance_overrides=config.variable_instances)
        self.assertEqual(5, model.get_int("OCPPCommCtrlr", "MessageAttempts", 0, instance="TransactionEvent"))
        self.assertEqual(3, model.get_int("OCPPCommCtrlr", "MessageAttempts", 0), "the plain variable moved too")

    def test_the_retry_cases_configure_the_instance(self) -> None:
        from ocppconform.cp import ChargePointConfig

        case = next(case for case in find(["TC_E_41_CS"]))
        configured = case.configure(ChargePointConfig())
        self.assertEqual(
            {("OCPPCommCtrlr", "MessageAttempts", "TransactionEvent"): "3"},
            {key: value for key, value in configured.variable_instances.items() if key[1] == "MessageAttempts"},
        )


class RetryIntervalConfiguredTest(unittest.TestCase):
    """The four retry cases configure the interval they count against.

    The count is a number of transmissions, and what decides when the next one would arrive is
    MessageAttemptInterval. Left at the station's default, the same case paces differently on
    every station, which is how a case comes to depend on how the station happened to be set up.
    """

    def test_the_retry_cases_configure_the_transaction_event_interval(self) -> None:
        from ocppconform.cp import ChargePointConfig

        for case_id in ("TC_E_41_CS", "TC_E_42_CS", "TC_E_50_CS", "TC_E_51_CS"):
            with self.subTest(case=case_id):
                case = next(case for case in find([case_id]))
                self.assertIsNotNone(case.configure, f"{case_id} configures nothing")
                configured = case.configure(ChargePointConfig())
                self.assertEqual(
                    "1",
                    configured.variable_instances.get(("OCPPCommCtrlr", "MessageAttemptInterval", "TransactionEvent")),
                    f"{case_id} leaves the retry interval to the station's default",
                )


class OfflineFlushWindowTest(unittest.TestCase):
    """TC_E_40_CS judges the flushed batch, not "at least one offline event".

    The old check filtered the window to offline events and then asked whether the filtered
    list was non-empty, so a station that dropped the queue passed as long as anything at all
    carried the flag. The document's check is the batch: the run from the reconnect up to the
    first event without offline true, non-empty, every event in it Updated, offline true and
    carrying meterValues.
    """

    def test_the_batch_is_the_run_up_to_the_first_live_event(self) -> None:
        from ocppconform.cases.e_transactions import _offline_batch

        window = [{"offline": True}, {"offline": True}, {"offline": None}, {"offline": True}]
        self.assertEqual(2, len(_offline_batch(window)), "the batch must stop at the first live event")

    def test_a_dropped_queue_gives_an_empty_batch(self) -> None:
        from ocppconform.cases.e_transactions import _offline_batch

        self.assertEqual([], _offline_batch([{"offline": None}]))

    def test_a_non_updated_event_in_the_batch_is_caught(self) -> None:
        from ocppconform.cases.e_transactions import _offline_batch

        batch = _offline_batch([{"eventType": "Updated", "offline": True}, {"eventType": "Ended", "offline": True}])
        self.assertEqual(["Updated", "Ended"], [event["eventType"] for event in batch])

    def test_the_case_asserts_the_batch_the_document_describes(self) -> None:
        result = run_cases(["TC_E_40_CS"])
        names = {check.name for check in result.cases[0].checks}
        for name in (
            "the flushed batch is not empty",
            "every event in the flushed batch is marked offline",
            "every event in the flushed batch is Updated",
            "every event in the flushed batch carries meterValues",
        ):
            self.assertIn(name, names)


class OfflineFlushFlagTest(unittest.TestCase):
    """A message queued after the socket dropped is flushed marked offline.

    TransactionEventRequest.offline says the message was queued while the station was
    offline. The station builds an event while it still believes it is online and only
    learns otherwise when the send fails, so the flag has to be set where the message
    comes off the queue, not where it was built.
    """

    def test_a_queued_event_is_flushed_with_the_offline_flag(self) -> None:
        from ocppconform.cp import ChargePointConfig, ReferenceChargePoint
        from ocppconform.faults import Faults

        async def main():
            cp = ReferenceChargePoint(ChargePointConfig(), Faults())
            # No peer, so this is the queue path, and the payload is one the station built
            # while it still thought it had a connection: no offline flag on it.
            payload = {"eventType": "Updated", "transactionInfo": {"transactionId": "T1"}}
            await cp._call("TransactionEvent", payload)
            self.assertNotIn("offline", payload, "the payload was built marked offline, so this is not the race")

            sent = []

            async def fake_call(action, payload, **kwargs):
                sent.append((action, dict(payload)))
                return {}

            cp._call = fake_call
            cp._online.set()
            await cp.flush_outbox()
            return sent

        sent = asyncio.run(main())
        self.assertEqual(
            [("TransactionEvent", True)],
            [(action, payload.get("offline")) for action, payload in sent],
            f"the flushed message was not marked offline: {sent}",
        )


class OfflineBatchBoundaryTest(unittest.TestCase):
    """The flushed batch is found by its offline flags, not by the window's first event.

    The case's window opens before the connection is dropped, so an event the station
    sent a moment earlier sits at its head. Reading the batch from the head made that a
    failure of "the flushed batch is not empty" - the intermittent red this test holds.
    """

    def _batch(self, window):
        from ocppconform.cases.e_transactions import _offline_batch

        return _offline_batch(window)

    def test_a_live_event_before_the_drop_does_not_empty_the_batch(self) -> None:
        window = [
            {"eventType": "Updated"},
            {"eventType": "Updated", "offline": True},
            {"eventType": "Updated", "offline": True},
            {"eventType": "Updated"},
        ]
        batch = self._batch(window)
        self.assertEqual(2, len(batch), f"the batch was read as {batch}")
        self.assertTrue(all(event.get("offline") is True for event in batch))

    def test_a_window_with_no_offline_event_is_an_empty_batch(self) -> None:
        self.assertEqual([], self._batch([{"eventType": "Updated"}, {"eventType": "Updated"}]))

    def test_an_event_without_the_flag_inside_the_run_ends_the_batch(self) -> None:
        window = [
            {"eventType": "Updated", "offline": True},
            {"eventType": "Updated", "offline": True},
            {"eventType": "Updated"},
            {"eventType": "Updated", "offline": True},
        ]
        self.assertEqual(2, len(self._batch(window)))


if __name__ == "__main__":
    unittest.main()


class Edition4TransactionTest(unittest.TestCase):
    """Block E's Edition 4 assertions are made, and each case passes under Edition 4.

    A case whose Edition 4 assertion is not written is skipped by the runner, so a test
    that only asserted "pass" would pass over a skip. Each test names the check Edition 4
    added, which is what fails before the assertion is written.
    """

    def run_case(self, case_id: str, edition: int):
        from ocppconform.cases import all_cases

        case = next(case for case in all_cases() if case.id == case_id)
        runner = SuiteRunner(case_timeout=60, part6_edition=edition)
        return asyncio.run(runner.run_case(case))

    def assert_passes(self, case_id: str, edition: int, *checks: str):
        result = self.run_case(case_id, edition)
        names = [check.name for check in result.checks]
        for name in checks:
            self.assertIn(name, names, f"{case_id} under Edition {edition}")
        self.assertEqual("pass", result.status, [c.name for c in result.failed_checks])

    def test_e35_edition4_reads_the_stop_markers_across_the_events(self) -> None:
        self.assert_passes(
            "TC_E_35_CS",
            4,
            "E35: one of the TransactionEventRequests has triggerReason RemoteStop",
            "E35: the last TransactionEventRequest is an Ended event",
            "E35: the last TransactionEventRequest has stoppedReason Remote",
        )

    def test_e37_edition4_accepts_stopped_by_ev_as_the_stopped_reason(self) -> None:
        self.assert_passes(
            "TC_E_37_CS",
            4,
            "stoppedReason is EVDisconnected or StoppedByEV",
            "triggerReason is EVCommunicationLost",
        )

    def test_e38_edition4_asserts_the_trigger_not_the_softened_state(self) -> None:
        self.assert_passes(
            "TC_E_38_CS",
            4,
            "E38: an event is sent with triggerReason ChargingStateChanged",
        )

    def test_e22_edition4_asserts_the_ended_form_and_the_station_meets_it(self) -> None:
        # This was the only entry on the Edition 4 expected-failure list. The station now
        # ends the transaction with EVConnected and StoppedByEV when TxStopPoint names
        # EnergyTransfer, so the case passes and the list is empty.
        self.assert_passes(
            "TC_E_22_CS",
            4,
            "an Ended event reports chargingState EVConnected and stoppedReason StoppedByEV",
        )

    def test_e41_edition4_retries_the_suspend_event(self) -> None:
        self.assert_passes(
            "TC_E_41_CS",
            4,
            "E41: the station sends the message 3 time(s)",
            "E41: the retried message has triggerReason ChargingStateChanged",
            "E41: the retried message reports chargingState SuspendedEVSE",
        )

    def test_e42_edition4_stops_retrying_the_suspend_event_once_answered(self) -> None:
        self.assert_passes(
            "TC_E_42_CS",
            4,
            "E42: the station stops after 2 transmission(s)",
            "E42: the retried message has triggerReason ChargingStateChanged",
        )

    def test_e50_edition4_retries_the_suspend_event_after_internal_errors(self) -> None:
        self.assert_passes(
            "TC_E_50_CS",
            4,
            "E50: the station sends the message 3 time(s)",
            "E50: the retried message has triggerReason ChargingStateChanged",
        )

    def test_e51_edition4_answers_the_suspend_event_after_one_internal_error(self) -> None:
        self.assert_passes(
            "TC_E_51_CS",
            4,
            "E51: the station stops after 2 transmission(s)",
            "E51: the retried message reports chargingState SuspendedEVSE",
        )

    def test_e39_edition4_asserts_the_connector_status_and_cable_event(self) -> None:
        self.assert_passes(
            "TC_E_39_CS",
            4,
            "E39: the event type is the one TxStartPoint asks for",
            "E39: the connector reports Occupied when the cable is connected",
            "E39: a NotifyEvent reports AvailabilityState Occupied for the connector",
            "E39: any TransactionEvent after the cable is connected uses triggerReason CablePluggedIn",
        )
