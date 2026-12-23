"""The local authorization list a case writes is put back before the next case runs.

OCPP has no message that reads the entries of a local authorization list: GetLocalListVersion
returns a version number and nothing else. So the restore works from the version the station
reported at the start of the run and the SendLocalList requests the run sent, and it says so
when that is not enough.

These tests pin both halves: the list a case writes is restored even when the case dies before
it can put anything back, and a list the suite cannot read is reported rather than silently
left changed.
"""

from __future__ import annotations

from ocppconform.ports import free_port

import asyncio
import types
import unittest

from ocppconform import external
from ocppconform.authstore import AuthEntry
from ocppconform.case import Case
from ocppconform.cp import ChargePointConfig, ReferenceChargePoint
from ocppconform.runner import SuiteRunner

TOKEN = "04A1B2C3D4E5F6"
OTHER = "04FFFFFFFFFFFF"


def _case(case_id: str, run) -> Case:
    return Case(id=case_id, title=case_id, part6="test", purpose="test", run=run)


async def _write_a_list_then_raise(ctx) -> None:
    response = await ctx.send(
        "SendLocalList",
        {
            "versionNumber": 1,
            "updateType": "Full",
            "localAuthorizationList": [
                {"idToken": {"idToken": TOKEN, "type": "ISO14443"}, "idTokenInfo": {"status": "Accepted"}}
            ],
        },
    )
    ctx.check_equal("the list is accepted", response.get("status"), "Accepted")
    raise RuntimeError("the case dies halfway, before it could put anything back")


class FakeCSMS:
    """A station that answers GetLocalListVersion and records what it is asked to write."""

    def __init__(self, version: int | None = 0) -> None:
        self.sent: list[tuple[str, dict]] = []
        self.trace = types.SimpleNamespace(frames=[])
        self.version = version

    def frame(self, action: str, payload: dict) -> None:
        self.trace.frames.append(
            types.SimpleNamespace(direction="csms->cp", kind="CALL", action=action, payload=payload, unique_id=action)
        )

    async def call(self, action: str, payload: dict, timeout: float | None = None) -> dict:
        self.sent.append((action, payload))
        if action == "GetLocalListVersion":
            if self.version is None:
                raise AssertionError("this station refuses to say")
            return {"versionNumber": self.version}
        if action == "SendLocalList":
            return {"status": "Accepted"}
        raise AssertionError(f"unexpected call {action}")


def _station(csms: FakeCSMS) -> external.ExternalChargePoint:
    return external.ExternalChargePoint(ChargePointConfig(), csms)  # type: ignore[arg-type]


class LocalListRestoreUnitTest(unittest.IsolatedAsyncioTestCase):
    async def test_a_list_the_run_cannot_read_is_reported_not_pretended(self) -> None:
        csms = FakeCSMS(version=1)
        cp = _station(csms)
        cp.local_list_version_at_start = 5
        csms.frame("SendLocalList", {"versionNumber": 1, "updateType": "Full", "localAuthorizationList": []})
        await cp.restore_local_list()
        self.assertEqual([a for a, _ in csms.sent if a == "SendLocalList"], [], "nothing can be written back")
        self.assertTrue(
            any("cannot be put back" in error for error in cp.errors),
            f"the run has to say what it could not restore; errors={cp.errors}",
        )

    async def test_a_station_that_started_empty_is_emptied_again(self) -> None:
        csms = FakeCSMS(version=3)
        cp = _station(csms)
        cp.local_list_version_at_start = 0
        csms.frame("SendLocalList", {"versionNumber": 3, "updateType": "Full", "localAuthorizationList": []})
        await cp.restore_local_list()
        writes = [payload for action, payload in csms.sent if action == "SendLocalList"]
        self.assertEqual(len(writes), 1)
        self.assertEqual(writes[0]["updateType"], "Full")
        self.assertEqual(writes[0]["versionNumber"], 4, "the restore moves the version forward")
        self.assertNotIn("localAuthorizationList", writes[0], "an empty Full carries no entries")

    async def test_the_tokens_a_differential_update_added_are_removed(self) -> None:
        csms = FakeCSMS(version=7)
        cp = _station(csms)
        cp.local_list_version_at_start = 6
        csms.frame(
            "SendLocalList",
            {
                "versionNumber": 7,
                "updateType": "Differential",
                "localAuthorizationList": [
                    {"idToken": {"idToken": TOKEN, "type": "ISO14443"}, "idTokenInfo": {"status": "Accepted"}}
                ],
            },
        )
        await cp.restore_local_list()
        writes = [payload for action, payload in csms.sent if action == "SendLocalList"]
        self.assertEqual(len(writes), 1)
        self.assertEqual(writes[0]["updateType"], "Differential")
        self.assertEqual(writes[0]["versionNumber"], 8)
        self.assertEqual(
            writes[0]["localAuthorizationList"],
            [{"idToken": {"idToken": TOKEN, "type": "ISO14443"}}],
            "an entry with no idTokenInfo removes the token",
        )

    async def test_a_station_that_will_not_say_what_it_held_is_reported(self) -> None:
        csms = FakeCSMS(version=2)
        cp = _station(csms)
        cp.local_list_version_at_start = None
        csms.frame("SendLocalList", {"versionNumber": 2, "updateType": "Full"})
        await cp.restore_local_list()
        self.assertEqual([a for a, _ in csms.sent if a == "SendLocalList"], [])
        self.assertTrue(any("cannot tell whether" in error for error in cp.errors), cp.errors)


class LocalListRestoreBetweenCasesTest(unittest.TestCase):
    """The restore runs on the path a case takes when it dies, not only when it finishes."""

    def test_a_list_a_case_wrote_is_restored_when_the_case_raises(self):
        async def main():
            runner = SuiteRunner()
            url = f"ws://127.0.0.1:{free_port()}/CP001"
            cp = ReferenceChargePoint(ChargePointConfig(identity="CP001"))
            # A station that does not implement the list answers NotSupported and nothing lands.
            cp.auth.local_list.enabled = True

            async def station() -> None:
                await asyncio.sleep(0.5)
                await cp.connect(url)
                await cp.boot()

            task = asyncio.create_task(station())
            try:
                result = await runner.run_external(
                    [_case("TC_T_41_CS", _write_a_list_then_raise)], url, connect_timeout=10
                )
            finally:
                task.cancel()
                await cp.close()
            return {item.case.id: item.status for item in result.cases}, dict(cp.auth.local_list.entries)

        statuses, entries = asyncio.run(main())
        self.assertEqual(statuses["TC_T_41_CS"], "error", "the case should have died, not passed")
        self.assertEqual(entries, {}, "the list the case wrote was left on the station")


if __name__ == "__main__":
    unittest.main()
