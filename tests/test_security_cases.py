"""The A-block security cases against the answers a real station gives.

The reference station is the suite's own, so it answers the way the suite finds
convenient: it reboots in milliseconds, it always retries a CSR, and its certificate
signing request is the fixture one. A station under test does none of that on cue. These
tests drive the case functions themselves, with a fake CSMS that answers the way such a
station would, so the behaviours that only show up against real hardware - RebootRequired
instead of Accepted, a retry that does not double, a CSR whose key is the station's own -
are exercised here rather than in a lab.
"""

from __future__ import annotations

import asyncio
import contextlib
import types
import unittest
from unittest import mock

from ocppconform import tls
from ocppconform.case import CaseContext
from ocppconform.cases import a_security, find
from ocppconform.cp import ChargePointConfig


class FakeBasicAuth:
    """What the CSMS read from the station's HTTP Basic header."""

    def __init__(self, password: str | None = None, username: str = "CP001") -> None:
        self.password = password
        self.username = username
        self.present = password is not None
        self.scheme_ok = password is not None


class FakeSession:
    """One connected charge point."""

    def __init__(self, password: str | None = None, identity: str = "CP001") -> None:
        self.identity = identity
        self.basic_auth = FakeBasicAuth(password, identity)
        self.tls = None
        self.client_certificate = None


class FakeCSMS:
    """Answers the messages a case sends, and hands out the connections the test lists."""

    def __init__(self, *, session=None, answers=None, connections=None) -> None:
        self.session = session if session is not None else FakeSession()
        self.answers = dict(answers or {})
        self.connections = list(connections or [])
        self.sent: list[tuple[str, dict]] = []
        self.waits: list[float] = []
        self._connections = 1

    @property
    def connection_count(self) -> int:
        return self._connections

    async def call(self, action: str, payload: dict, timeout: float | None = None) -> dict:
        self.sent.append((action, payload))
        return self.answers.get(action, {})

    async def wait_for_cp(self, timeout: float = 10.0, after: int | None = None):
        self.waits.append(timeout)
        if not self.connections:
            raise asyncio.TimeoutError("no charge point connected")
        session = self.connections.pop(0)
        self._connections += 1
        self.session = session
        return session

    def actions(self) -> list[str]:
        return [action for action, _payload in self.sent]


class FakeCP:
    def __init__(self, identity: str = "CP001", password: str = "ocppconform-Test-2026") -> None:
        self.cfg = ChargePointConfig(identity=identity, basic_auth_password=password)
        self.registration_status = "Accepted"


class FakeTrace:
    """The frames the case window holds, and the mark that starts it."""

    def __init__(self, frames=None) -> None:
        self.frames = list(frames or [])

    def since(self, mark: int):
        return self.frames[mark:]


def context(case_id: str, *, csms=None, cp=None, frames=None) -> CaseContext:
    case = next(case for case in find([case_id]))
    return CaseContext(case, csms or FakeCSMS(), cp or FakeCP(), None, 0, FakeTrace(frames))


async def _already_booted(ctx, *, require_availability_event: bool = False) -> None:
    """The boot is not what these tests are about, and a fake CSMS has no frames for it."""


def run_case(case_function, ctx: CaseContext) -> None:
    with mock.patch.object(a_security.common, "booted", _already_booted):
        asyncio.run(case_function(ctx))


def failed(ctx: CaseContext) -> list[tuple[str, str]]:
    return [(check.name, check.detail) for check in ctx.checks if not check.ok]


class PasswordChangeCaseTest(unittest.TestCase):
    """TC_A_09_CS: a RebootRequired answer is a station asking to be reset, not a pass."""

    def _run(self, status: str, connections):
        csms = FakeCSMS(
            answers={"SetVariables": {"setVariableResult": [{"attributeStatus": status}]}},
            connections=connections,
        )
        ctx = context("TC_A_09_CS", csms=csms)
        run_case(a_security.tc_a_09_cs, ctx)
        return ctx, csms

    def test_a_reboot_required_answer_is_followed_by_a_reset(self) -> None:
        ctx, csms = self._run("RebootRequired", [FakeSession(a_security.NEW_PASSWORD)])
        self.assertEqual([], failed(ctx))
        self.assertIn("Reset", csms.actions(), "the station asked for a reboot and was never reset")
        reset = [payload for action, payload in csms.sent if action == "Reset"]
        self.assertEqual(reset[0].get("type"), "Immediate")

    def test_an_accepted_answer_needs_no_reset(self) -> None:
        ctx, csms = self._run("Accepted", [FakeSession(a_security.NEW_PASSWORD)])
        self.assertEqual([], failed(ctx))
        self.assertNotIn("Reset", csms.actions())

    def test_the_reconnect_window_covers_a_real_reboot(self) -> None:
        _ctx, csms = self._run("RebootRequired", [FakeSession(a_security.NEW_PASSWORD)])
        self.assertGreaterEqual(csms.waits[0], 60.0, "a reboot does not finish in the window the case allows")


class SignCertificateRetryCaseTest(unittest.TestCase):
    """TC_A_23_CS: the retry schedule is two retries with a doubling wait, not one retry.

    The case configured CertSigningWaitMinimum 1s and CertSigningRepeatTimes 2, then waited
    2.6 seconds, required two requests, and called the first gap of at least 0.9s the
    "doubling rule". A station that retried once and stopped passed, and so did a station
    that waited the same time twice.
    """

    def _run(self, gaps, *, budget=None):
        clock = 100.0
        times = [clock]
        for gap in gaps:
            times.append(times[-1] + gap)
        csr = (tls.CERT_DIR / "cp-renewal-csr.pem").read_text(encoding="utf-8")
        frames = [
            types.SimpleNamespace(
                direction="cp->csms", kind="CALL", action="SignCertificate", payload={"csr": csr}, t=at
            )
            for at in times
        ]
        csms = FakeCSMS(
            answers={"TriggerMessage": {"status": "Accepted"}, "CertificateSigned": {"status": "Accepted"}}
        )
        ctx = context("TC_A_23_CS", csms=csms, frames=frames)
        patches = [mock.patch.object(a_security.common, "booted", _already_booted)]
        if budget is not None and hasattr(a_security, "SIGN_RETRY_BUDGET_S"):
            # The budget only bounds the wait; without it the case sleeps its own window.
            patches.append(mock.patch.object(a_security, "SIGN_RETRY_BUDGET_S", budget))
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            asyncio.run(a_security.tc_a_23_cs(ctx))
        return ctx, csms

    def test_a_station_that_retries_once_and_stops_fails(self) -> None:
        ctx, _csms = self._run([1.0], budget=0.2)
        self.assertIn(
            "a third SignCertificateRequest follows the second wait",
            {name for name, _detail in failed(ctx)},
        )

    def test_a_station_that_waits_the_same_time_twice_fails(self) -> None:
        ctx, _csms = self._run([1.0, 1.0], budget=0.2)
        self.assertIn("the second wait is twice the first", {name for name, _detail in failed(ctx)})

    def test_a_station_that_doubles_its_wait_passes(self) -> None:
        ctx, csms = self._run([1.0, 2.0], budget=0.2)
        self.assertEqual([], failed(ctx))
        self.assertIn("CertificateSigned", csms.actions())


if __name__ == "__main__":
    unittest.main()
