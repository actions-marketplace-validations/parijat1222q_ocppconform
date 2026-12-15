"""The charge point's own plug-and-charge wiring, without a socket.

The cases drive this over the wire; these tests cover the paths a case cannot
easily reach on its own - the ISO 15118 certificate installation exchange, and
the switches that turn plug and charge off - by replacing the one method that
talks to the CSMS.
"""

from __future__ import annotations

import base64
import json
import unittest
from pathlib import Path

from ocppconform import pnc, x509
from ocppconform.cp import ChargePointConfig, ReferenceChargePoint

CERTS = Path(__file__).resolve().parent.parent / "src" / "ocppconform" / "certs"
EMAID = "DE-8AC-1234567"


def _pem(name: str) -> str:
    return (CERTS / f"{name}.pem").read_text(encoding="utf-8")


def _station(**variables: str) -> ReferenceChargePoint:
    """A station with device-model overrides, given as ``Component.Variable=value``."""
    overrides: dict[tuple[str, str], str] = {}
    for key, value in variables.items():
        component, _, variable = key.partition(".")
        overrides[(component, variable)] = value
    station = ReferenceChargePoint(ChargePointConfig(variables=overrides))
    station.installed["MORootCertificate"] = [x509.certificates_in(_pem("mo-root"))[0]]
    return station


class ContractCertificateInstallationTest(unittest.IsolatedAsyncioTestCase):
    async def test_the_station_asks_the_csms_and_installs_what_it_gets(self) -> None:
        station = _station()
        sent: list[tuple[str, dict]] = []

        async def fake_send(action: str, payload: dict) -> dict:
            sent.append((action, payload))
            chain = _pem("contract-cert-valid")
            return {"status": "Accepted", "exiResponse": base64.b64encode(chain.encode("utf-8")).decode("ascii")}

        station._send = fake_send  # type: ignore[assignment]
        result = await station.request_contract_certificate()
        self.assertEqual([action for action, _ in sent], ["Get15118EVCertificate"])
        payload = sent[0][1]
        self.assertEqual(payload["action"], "Install")
        self.assertTrue(payload["exiRequest"])
        # The request payload is our stand-in for an EXI document, and it says so.
        self.assertEqual(json.loads(base64.b64decode(payload["exiRequest"]))["action"], "Install")
        self.assertEqual(result["status"], "Accepted")
        self.assertEqual(result["installation"], pnc.ACCEPTED)
        self.assertIsNotNone(station.contract_certificates.lookup(EMAID))

    async def test_installation_off_means_the_station_does_not_ask(self) -> None:
        station = _station(**{"ISO15118Ctrlr.ContractCertificateInstallationEnabled": "false"})
        asked = []

        async def fake_send(action: str, payload: dict) -> dict:  # pragma: no cover - must not run
            asked.append(action)
            return {}

        station._send = fake_send  # type: ignore[assignment]
        result = await station.request_contract_certificate()
        self.assertEqual(asked, [])
        self.assertEqual(result["status"], "Failed")
        self.assertIsNone(result["installation"])

    async def test_a_chain_the_station_cannot_trust_is_not_installed(self) -> None:
        station = _station()

        async def fake_send(action: str, payload: dict) -> dict:
            chain = _pem("contract-cert-unknown-root")
            return {"status": "Accepted", "exiResponse": base64.b64encode(chain.encode("utf-8")).decode("ascii")}

        station._send = fake_send  # type: ignore[assignment]
        result = await station.request_contract_certificate()
        self.assertEqual(result["installation"], pnc.FAILED)
        self.assertIsNone(station.contract_certificates.lookup(EMAID))


class PlugAndChargeSwitchTest(unittest.IsolatedAsyncioTestCase):
    async def test_pnc_disabled_ignores_a_presented_certificate(self) -> None:
        station = _station(**{"ISO15118Ctrlr.PnCEnabled": "false"})
        status = await station.present_contract_certificate(_pem("contract-cert-valid"))
        self.assertIsNone(status)
        self.assertTrue(any("PnCEnabled" in event for event in station.events))

    async def test_presenting_nothing_is_an_error_not_a_silent_refusal(self) -> None:
        station = _station()
        with self.assertRaises(ValueError):
            await station.present_contract_certificate()

    async def test_a_central_validation_station_asks_even_for_a_chain_it_could_check(self) -> None:
        station = _station(**{"ISO15118Ctrlr.CentralContractValidationAllowed": "true"})
        station.registration_status = "Accepted"
        payloads: list[dict] = []

        async def fake_send(action: str, payload: dict) -> dict:
            payloads.append(payload)
            return {"idTokenInfo": {"status": "Accepted"}, "certificateStatus": "Accepted"}

        station._send = fake_send  # type: ignore[assignment]
        station._online.set()
        station.evs[(1, 1)].connected = True
        status = await station.present_contract_certificate(_pem("contract-cert-valid"))
        self.assertEqual(status, "Accepted")
        self.assertEqual(len(payloads), 1)
        self.assertEqual(payloads[0]["idToken"], {"idToken": EMAID, "type": "eMAID"})


if __name__ == "__main__":
    unittest.main()
