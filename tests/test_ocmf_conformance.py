"""OCMF verification against a published conformance suite.

The vectors in ``fixtures/ocmf/conformance-suite.json`` come from hupe1980/ocmf
(``conformance/suite.json``, Apache-2.0), a suite written against the SAFE-eV OCMF
specification rather than against this code, so it can disagree with us. Each case carries a
record, the public key that belongs to it, and what a conforming verifier should say:
``verifies`` true, false, or null for a case the suite leaves open.
"""

from __future__ import annotations

import base64
import json
import pathlib
import unittest

from ocppconform import ocmf, ocmf_station

SUITE = pathlib.Path(__file__).parent / "fixtures" / "ocmf" / "conformance-suite.json"

#: Cases on a curve this verifier has no parameters and no vectors for. The five curves it
#: does implement (P-256, P-384, secp256k1, brainpoolP256r1, brainpoolP384r1) are held to the
#: suite's own verdict like any other case; these two are reported as unverified with the
#: reason, never as a pass, rather than guessing at arithmetic nothing outside checks.
OTHER_CURVE_CASES = {
    "curve/secp192k1",
    "curve/secp192r1",
}


class OcmfConformanceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cases = json.loads(SUITE.read_text())["cases"]

    def test_the_suite_covers_the_cases_it_claims(self) -> None:
        self.assertEqual(len(self.cases), 163)
        wanted = {case["expect"]["verifies"] for case in self.cases}
        self.assertEqual(wanted, {True, False, None})

    def test_every_case_gets_its_expected_verdict(self) -> None:
        mismatched = []
        checked = 0
        for case in self.cases:
            expected = case["expect"].get("verifies")
            if expected is None:
                continue
            key = bytes.fromhex(case["key"]) if case.get("key") else b""
            outcome = ocmf.verify(case["record"], key)
            checked += 1
            if case["id"] in OTHER_CURVE_CASES:
                # Not a silent pass: the verifier must say it did not check the signature.
                if outcome.verified or "not one this verifier implements" not in outcome.reason:
                    mismatched.append((case["id"], expected, outcome))
                continue
            if outcome.verified != expected:
                mismatched.append((case["id"], expected, outcome))
        self.assertEqual(checked, 156)
        self.assertEqual(mismatched, [])

    def test_the_curves_with_vectors_verify_and_the_rest_say_so(self) -> None:
        # secp256k1 and the two brainpool curves were unverified until they had parameters and
        # published vectors; they now verify like P-256. secp192k1 has neither, and the honest
        # answer for it is the reason, not a pass.
        for case_id in (
            "curve/secp256k1",
            "curve/secp384r1",
            "curve/brainpoolP256r1",
            "curve/brainpoolP384r1",
        ):
            case = next(case for case in self.cases if case["id"] == case_id)
            outcome = ocmf.verify(case["record"], bytes.fromhex(case["key"]))
            self.assertTrue(outcome.verified, f"{case_id}: {outcome.reason}")
        case = next(case for case in self.cases if case["id"] == "curve/secp192k1")
        outcome = ocmf.verify(case["record"], bytes.fromhex(case["key"]))
        self.assertFalse(outcome.verified)
        self.assertIn("not one this verifier implements", outcome.reason)

    def test_the_deviations_the_suite_marks_still_verify(self) -> None:
        # A record can carry a deviation (a control character, a raw R||S signature) and
        # still be signed correctly. The signature covers bytes, so the verifier must not
        # reject a record because the payload is hard to parse.
        for case_id in ("deviation/control-character-in-string", "deviation/raw-rs-signature",
                        "deviation/pretty-printed-payload", "deviation/pipe-in-tariff-text"):
            case = next(case for case in self.cases if case["id"] == case_id)
            outcome = ocmf.verify(case["record"], bytes.fromhex(case["key"]))
            self.assertTrue(outcome.verified, f"{case_id}: {outcome.reason}")

    def test_a_changed_payload_does_not_verify(self) -> None:
        case = next(case for case in self.cases if case["expect"]["verifies"] is True)
        key = bytes.fromhex(case["key"])
        record = case["record"]
        tampered = record.replace('"RD"', '"RD" ', 1)
        self.assertFalse(ocmf.verify(tampered, key).verified)

    def test_a_signature_from_another_key_does_not_verify(self) -> None:
        case = next(case for case in self.cases if case["expect"]["verifies"] is True)
        outcome = ocmf.verify(case["record"], ocmf_station.PUBLIC_KEY_DER)
        self.assertFalse(outcome.verified)

    def test_a_record_the_station_signs_verifies(self) -> None:
        record = ocmf_station.record(
            "1234.5", timestamp="2026-12-23T03:11:00,000+0000", station="CP001"
        )
        outcome = ocmf.verify(record, ocmf_station.PUBLIC_KEY_DER)
        self.assertTrue(outcome.verified, outcome.reason)
        self.assertEqual(outcome.record.readings, 1)
        self.assertEqual(outcome.record.payload["RD"][0]["RV"], "1234.5")
        # The block the charge point puts on the wire is this record, base64, and the key.
        block = json.loads(json.dumps({"signedMeterData": base64.b64encode(record.encode()).decode(),
                                       "publicKey": ocmf_station.public_key_b64()}))
        decoded = base64.b64decode(block["signedMeterData"]).decode()
        self.assertTrue(ocmf.verify(decoded, base64.b64decode(block["publicKey"])).verified)

    def test_the_station_signs_the_bytes_it_sends(self) -> None:
        record = ocmf_station.record("7.0", timestamp="2026-12-23T03:11:00,000+0000", station="CP001")
        payload_text = record.split("|")[1]
        signature = ocmf.sign(payload_text.encode(), ocmf_station.PRIVATE_SCALAR)
        # Signing is deterministic (RFC 6979), so the same payload signs the same way twice.
        self.assertEqual(signature, ocmf.sign(payload_text.encode(), ocmf_station.PRIVATE_SCALAR))


if __name__ == "__main__":
    unittest.main()
