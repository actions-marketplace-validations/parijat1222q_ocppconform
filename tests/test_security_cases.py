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

from ocppconform.ports import free_port

import asyncio
import contextlib
import dataclasses
import types
import unittest
from unittest import mock

from ocppconform import certissue, netprofile, tls, x509
from ocppconform.case import CaseContext
from ocppconform.cases import a_security, find
from ocppconform.cp import ChargePointConfig
from ocppconform.schema import SchemaStore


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
        self.station = None
        #: Device-model values the station reports, by variable name, when it is asked.
        self.variables: dict[str, str] = {}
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
        if action == "GetVariables" and self.variables:
            name = payload["getVariableData"][0]["variable"]["name"]
            return {
                "getVariableResult": [
                    {"attributeStatus": "Accepted", "attributeValue": self.variables.get(name, "")}
                ]
            }
        if action == "CertificateSigned" and self.station is not None:
            # A station that accepts the chain stores the leaf; the case asks it what it holds.
            leaf = x509.first_certificate(payload.get("certificateChain") or "")
            self.station.installed.setdefault("ChargingStationCertificate", []).append(leaf)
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

    async def add_listener(self, tls_options=None, **kwargs):
        """A second listener, as the CSMS serves one to the security-profile cases."""
        self.listeners = getattr(self, "listeners", [])
        listener = types.SimpleNamespace(url=f"ws://127.0.0.1:{free_port()}", legacy=False)
        self.listeners.append(listener)
        return listener


class FakeCP:
    def __init__(self, identity: str = "CP001", password: str = "ocppconform-Test-2026") -> None:
        self.cfg = ChargePointConfig(identity=identity, basic_auth_password=password)
        self.registration_status = "Accepted"
        self.installed: dict = {}


class FakeTrace:
    """The frames the case window holds, and the mark that starts it."""

    def __init__(self, frames=None) -> None:
        # The list is kept by reference: a test that appends a frame later is a station
        # that sends it later, and the case has to see it arrive.
        self.frames = frames if frames is not None else []

    def since(self, mark: int):
        return self.frames[mark:]


def context(case_id: str, *, csms=None, cp=None, frames=None) -> CaseContext:
    case = next(case for case in find([case_id]))
    return CaseContext(case, csms or FakeCSMS(), cp or FakeCP(), SchemaStore(), 0, FakeTrace(frames))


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


def station_csr(common_name: str = "CP001") -> str:
    """A CSR for a key that is not the reference station's: what a real station sends."""
    certificate = x509.first_certificate((tls.CERT_DIR / "csms-server.pem").read_text(encoding="utf-8"))
    key = (tls.CERT_DIR / "csms-server.key").read_text(encoding="utf-8")
    return certissue.csr_for_key(common_name, certificate.spki, key)


class CertificateSignedCaseTest(unittest.TestCase):
    """TC_A_11_CS and TC_A_23_CS answer the CSR the station sent, not a fixture.

    A station rejects a certificate whose public key is not the key in the CSR it just
    sent, so a chain from the fixtures - issued for the reference station's own CSR - made
    a conformant station answer Rejected and the case fail a station that was right.
    """

    def _run(self, case_id: str, case_function, *, csr: str):
        payload = {"csr": csr, "certificateType": "ChargingStationCertificate"}
        frames = [
            types.SimpleNamespace(direction="cp->csms", kind="CALL", action="SignCertificate", payload=payload, t=at)
            for at in (100.0, 101.0, 103.0)
        ]
        csms = FakeCSMS(
            answers={"TriggerMessage": {"status": "Accepted"}, "CertificateSigned": {"status": "Accepted"}}
        )
        ctx = context(case_id, csms=csms, frames=frames)
        csms.station = ctx.cp
        run_case(case_function, ctx)
        return ctx, csms

    def _sent_chain(self, csms: FakeCSMS) -> list:
        payloads = [payload for action, payload in csms.sent if action == "CertificateSigned"]
        self.assertTrue(payloads, "no CertificateSignedRequest was sent")
        return x509.certificates_in(payloads[-1]["certificateChain"])

    def test_the_chain_answers_the_csr_the_station_sent(self) -> None:
        csr = station_csr()
        root = x509.first_certificate((tls.CERT_DIR / "root-ca-1.pem").read_text(encoding="utf-8"))
        for case_id, case_function in (
            ("TC_A_11_CS", a_security.tc_a_11_cs),
            ("TC_A_23_CS", a_security.tc_a_23_cs),
        ):
            with self.subTest(case=case_id):
                ctx, csms = self._run(case_id, case_function, csr=csr)
                self.assertEqual([], failed(ctx))
                chain = self._sent_chain(csms)
                self.assertEqual(chain[0].spki, certissue.csr_parts(csr)[1], "the certificate holds another key")
                self.assertEqual(chain[0].common_name, "CP001")
                self.assertTrue(x509.verify_chain(chain, [root]).ok, x509.verify_chain(chain, [root]).reason)


class SecurityCases21Test(unittest.TestCase):
    """The 2.1 twins of the four A cases, against the same station answers.

    The 2.1 document keeps the 2.0.1 security expectations, and the cases are copies: the
    same static chain, the same fixed windows. Fixing one edition and not the other leaves
    the defect in a suite a vendor can run, so each fix is checked here too.
    """

    def _context(self, case_id: str, *, csms, frames, identity: str = "CP001") -> CaseContext:
        from ocppconform.cases21 import all_cases21

        case = next(case for case in all_cases21() if case.id == case_id)
        return CaseContext(case, csms, FakeCP(identity=identity), SchemaStore(), 0, FakeTrace(frames))

    def _run(self, case_function, ctx: CaseContext) -> None:
        from ocppconform.cases21 import a_security as a_security21

        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(a_security.common, "booted", _already_booted))
            stack.enter_context(
                mock.patch.object(a_security21, "check_station_payloads", lambda ctx, label: None)
            )
            # The 2.1 decorator hands back the registered Case, not the function.
            asyncio.run(getattr(case_function, "run", case_function)(ctx))

    def _signing_context(self, case_id: str, case_function, csr: str):
        payload = {"csr": csr, "certificateType": "ChargingStationCertificate"}
        frames = [
            types.SimpleNamespace(direction="cp->csms", kind="CALL", action="SignCertificate", payload=payload, t=at)
            for at in (100.0, 101.0, 103.0)
        ]
        csms = FakeCSMS(
            answers={"TriggerMessage": {"status": "Accepted"}, "CertificateSigned": {"status": "Accepted"}}
        )
        ctx = self._context(case_id, csms=csms, frames=frames)
        csms.station = ctx.cp
        self._run(case_function, ctx)
        return ctx, csms

    def test_the_certificate_answers_the_csr_the_station_sent(self) -> None:
        from ocppconform.cases21 import a_security as a_security21

        csr = station_csr()
        root = x509.first_certificate((tls.CERT_DIR / "root-ca-1.pem").read_text(encoding="utf-8"))
        for case_id, case_function in (
            ("TC_A_11_CS", a_security21.tc_a_11_cs),
            ("TC_A_23_CS", a_security21.tc_a_23_cs),
        ):
            with self.subTest(case=case_id):
                ctx, csms = self._signing_context(case_id, case_function, csr)
                self.assertEqual([], failed(ctx))
                payloads = [payload for action, payload in csms.sent if action == "CertificateSigned"]
                chain = x509.certificates_in(payloads[-1]["certificateChain"])
                self.assertEqual(chain[0].spki, certissue.csr_parts(csr)[1], "the certificate holds another key")
                self.assertTrue(x509.verify_chain(chain, [root]).ok)

    def test_a_reboot_required_answer_is_followed_by_a_reset(self) -> None:
        from ocppconform.cases21 import a_security as a_security21

        csms = FakeCSMS(
            answers={"SetVariables": {"setVariableResult": [{"attributeStatus": "RebootRequired"}]}},
            connections=[FakeSession(a_security.NEW_PASSWORD)],
        )
        ctx = self._context("TC_A_09_CS", csms=csms, frames=[])
        self._run(a_security21.tc_a_09_cs, ctx)
        self.assertEqual([], failed(ctx))
        self.assertIn("Reset", csms.actions())
        self.assertGreaterEqual(csms.waits[0], 60.0)

    def test_the_password_comes_from_the_connection_the_station_made(self) -> None:
        from ocppconform.cases21 import a_security as a_security21

        csms = FakeCSMS(
            answers={"SetVariables": {"setVariableResult": [{"attributeStatus": "Rejected"}]}},
            session=FakeSession("Station-Own-Pass-2026"),
            connections=[FakeSession("Station-Own-Pass-2026")],
        )
        ctx = self._context("TC_A_10_CS", csms=csms, frames=[])
        self._run(a_security21.tc_a_10_cs, ctx)
        self.assertEqual([], failed(ctx))


class KeyStrengthTest(unittest.TestCase):
    """The key check is a strength check per family, not a bit floor.

    A bit floor passes any 2048-bit key whatever its family and fails the P-256 key an
    ISO 15118 V2G certificate carries, which is the key a 2.1 station sends.
    """

    def test_a_strong_key_of_either_family_passes(self) -> None:
        self.assertTrue(a_security.key_is_strong("RSA", 2048))
        self.assertTrue(a_security.key_is_strong("RSA", 4096))
        self.assertTrue(a_security.key_is_strong("EC", 256))
        self.assertTrue(a_security.key_is_strong("EC", 384))

    def test_a_weak_or_unknown_key_fails(self) -> None:
        self.assertFalse(a_security.key_is_strong("RSA", 1024))
        self.assertFalse(a_security.key_is_strong("EC", 224))
        self.assertFalse(a_security.key_is_strong("", 4096))
        self.assertFalse(a_security.key_is_strong("Ed25519", 256))

    def test_the_ec_csr_the_2_1_station_sends_is_accepted(self) -> None:
        csr = (tls.CERT_DIR / "cp-v2g-csr.pem").read_text(encoding="utf-8")
        frames = [
            types.SimpleNamespace(
                direction="cp->csms",
                kind="CALL",
                action="SignCertificate",
                payload={"csr": csr, "certificateType": "ChargingStationCertificate"},
                t=100.0,
            )
        ]
        ctx = context("TC_A_11_CS", frames=frames)
        self.assertTrue(a_security._csr_is_acceptable(ctx, "EC"))
        self.assertEqual([], failed(ctx), "a P-256 key is not a weak key")


class NetworkProfileCaseTest(unittest.TestCase):
    """TC_A_19_CS builds its profile from the station in front of it.

    The case wrote "/CP001" into the new profile's URL and put it on slot 2 with a priority
    of "2,1". On a station whose identity is not CP001 the URL names somebody else, and on
    a station already using slot 2 the case reconfigures the slot it is running on.
    """

    def _run(self, *, identity: str, active_slot: str, csms_url: str | None = "ws://csms.example.org:9000"):
        answers = {
            "SetNetworkProfile": {"status": "Accepted"},
            "SetVariables": {"setVariableResult": [{"attributeStatus": "Accepted"}]},
        }
        session = FakeSession("Station-Own-Pass-2026", identity)
        session.tls = types.SimpleNamespace(version="TLSv1.3")
        csms = FakeCSMS(answers=answers, session=session, connections=[session])
        if csms_url is not None:
            csms.url = csms_url
        csms.variables = {
            "ActiveNetworkProfile": active_slot,
            "SecurityProfile": "2",
            # After the change the station reports the priority it now uses: the new slot.
            "NetworkConfigurationPriority": "2" if active_slot == "1" else "1",
        }
        ctx = context("TC_A_19_CS", csms=csms, cp=FakeCP(identity=identity))
        run_case(a_security.tc_a_19_cs, ctx)
        return ctx, csms

    def test_the_profile_names_the_station_and_the_slot_the_suite_reserves(self) -> None:
        ctx, csms = self._run(identity="STATION-XYZ", active_slot="2")
        profiles = [payload for action, payload in csms.sent if action == "SetNetworkProfile"]
        profile = profiles[0]
        self.assertTrue(
            profile["connectionData"]["ocppCsmsUrl"].endswith("/STATION-XYZ"),
            profile["connectionData"]["ocppCsmsUrl"],
        )
        self.assertEqual(
            netprofile.RESERVED_SLOT,
            profile["configurationSlot"],
            "the profile went on the station's own spare slot",
        )
        priority = [payload for action, payload in csms.sent if action == "SetVariables"][-1]
        self.assertEqual(f"{netprofile.RESERVED_SLOT},2", priority["setVariableData"][0]["attributeValue"])
        self.assertEqual([], failed(ctx))

    def test_the_slot_ends_pointing_at_the_csms_the_station_is_connected_to(self) -> None:
        """Not a restore: the prior contents cannot be read, so the case leaves a working URL."""
        ctx, csms = self._run(identity="STATION-XYZ", active_slot="1")
        profiles = [payload for action, payload in csms.sent if action == "SetNetworkProfile"]
        self.assertEqual(2, len(profiles), "the case installs one profile and then leaves one behind")
        last = profiles[-1]
        self.assertEqual(netprofile.RESERVED_SLOT, last["configurationSlot"])
        self.assertEqual(
            "ws://csms.example.org:9000/STATION-XYZ", last["connectionData"]["ocppCsmsUrl"]
        )
        self.assertEqual([], failed(ctx))

    def test_a_csms_with_no_url_of_its_own_writes_nothing_and_says_so(self) -> None:
        """A harness CSMS has no URL to point the slot at, so the slot is left alone.

        Writing an empty or invented URL would leave a station's slot pointing at nothing
        and call it a working failover, which is the failure this cleanup exists to avoid.
        """
        ctx, csms = self._run(identity="STATION-XYZ", active_slot="1", csms_url=None)
        profiles = [payload for action, payload in csms.sent if action == "SetNetworkProfile"]
        self.assertEqual(1, len(profiles), "the cleanup wrote a profile with no URL to write")
        notes = [check.name for check in ctx.checks if check.name.startswith("note:")]
        self.assertTrue(
            any("no URL of its own" in note for note in notes),
            f"the case did not record why the slot was left alone: {notes}",
        )
        self.assertEqual([], failed(ctx))


class SlowCsrCaseTest(unittest.TestCase):
    """TC_A_11_CS waits for the CSR instead of sleeping through it.

    The trigger is answered, and the station makes its SignCertificateRequest when it gets
    round to it. The case slept 0.2s, twice, and then reported "no SignCertificateRequest on
    the wire" for a station that was about to send one.
    """

    def _run(self, *, delay: float):
        csr = station_csr()
        frames: list = []
        payload = {"csr": csr, "certificateType": "ChargingStationCertificate"}
        frame = types.SimpleNamespace(
            direction="cp->csms", kind="CALL", action="SignCertificate", payload=payload, t=100.0
        )
        csms = FakeCSMS(
            answers={"TriggerMessage": {"status": "Accepted"}, "CertificateSigned": {"status": "Accepted"}}
        )
        ctx = context("TC_A_11_CS", csms=csms, frames=frames)
        csms.station = ctx.cp

        async def scenario() -> None:
            asyncio.get_running_loop().call_later(delay, frames.append, frame)
            with mock.patch.object(a_security.common, "booted", _already_booted):
                await a_security.tc_a_11_cs(ctx)

        asyncio.run(scenario())
        return ctx, csms

    def test_a_station_that_answers_in_a_second_is_not_a_missing_csr(self) -> None:
        ctx, csms = self._run(delay=1.0)
        self.assertEqual([], failed(ctx))
        self.assertIn("CertificateSigned", csms.actions())


if __name__ == "__main__":
    unittest.main()


class ClientCertificateCaseTest(unittest.TestCase):
    """TC_A_07_CS checks every step-4 tool validation, not the four that read the cert.

    Part 6 Table 5 asks for six validations at step 4: the TLS version floor, the cipher
    suites, the key strength, the X.509/PEM certificate, a serial number, and the
    commonName. The version and the cipher belong to the handshake the test system
    terminates, so they are read from the session the station opened, not from a message.
    """

    def _run(self, *, version="TLSv1.3", cipher="TLS_AES_256_GCM_SHA384", cert=None):
        csms = FakeCSMS()
        csms.session.tls = types.SimpleNamespace(version=version, cipher=cipher)
        csms.session.client_certificate = cert if cert is not None else self._cert()
        ctx = context("TC_A_07_CS", csms=csms)
        run_case(a_security.tc_a_07_cs, ctx)
        return ctx

    @staticmethod
    def _cert():
        return x509.first_certificate((tls.CERT_DIR / "cp-client.pem").read_text(encoding="utf-8"))

    def test_a_conformant_handshake_passes_every_step_4_validation(self) -> None:
        ctx = self._run()
        self.assertEqual([], failed(ctx), "a conformant client certificate and handshake")

    def test_a_handshake_below_tls_1_2_fails_the_version_check(self) -> None:
        ctx = self._run(version="TLSv1.1")
        names = [name for name, _ in failed(ctx)]
        self.assertIn("the negotiated TLS version is 1.2 or above", names)

    def test_a_cipher_outside_the_document_fails_the_cipher_check(self) -> None:
        ctx = self._run(cipher="TLS_RSA_WITH_AES_128_CBC_SHA")
        names = [name for name, _ in failed(ctx)]
        self.assertIn("the negotiated cipher suite is one the document requires", names)

    def test_a_certificate_without_a_serial_number_fails(self) -> None:
        ctx = self._run(cert=dataclasses.replace(self._cert(), serial=""))
        names = [name for name, _ in failed(ctx)]
        self.assertIn("the client certificate carries a serial number", names)
