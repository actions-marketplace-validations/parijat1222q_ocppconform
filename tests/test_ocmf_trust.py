"""Three things the OCMF reader used to get wrong, pinned.

A P-384 record whose signature is the raw pair of 48-byte integers was read as DER and failed
a signature that held; the SHA384 algorithm names were absent from the table, so a record that
named one came back unverified for a name the verifier did not know; and a payload section that
was not JSON came back as an empty payload with nothing said about why.
"""

from __future__ import annotations

import unittest

from ocppconform import ocmf


class RawSignatureTest(unittest.TestCase):
    def test_a_p384_raw_pair_is_converted_to_der(self) -> None:
        # Two 48-byte integers: the shape a P-384 meter sends when it does not send DER.
        raw = bytes([0x11]) * 48 + bytes([0x22]) * 48
        der = ocmf._as_der(raw)
        self.assertEqual(der[0], 0x30, "a converted signature starts with a DER sequence")
        self.assertEqual(der[2], 0x02, "the first integer follows the sequence header")
        self.assertEqual(der[2 + 2 + 48], 0x02, "the second integer follows the first")
        self.assertEqual(len(der), 2 + 2 + 48 + 2 + 48)

    def test_a_p256_raw_pair_is_still_converted(self) -> None:
        raw = bytes([0x11]) * 32 + bytes([0x22]) * 32
        der = ocmf._as_der(raw)
        self.assertEqual(der[0], 0x30)
        self.assertEqual(len(der), 2 + 2 + 32 + 2 + 32)

    def test_a_der_signature_is_left_alone(self) -> None:
        der = bytes.fromhex("30450220") + bytes(32) + bytes.fromhex("0220") + bytes(32)
        self.assertEqual(ocmf._as_der(der), der)


class AlgorithmNameTest(unittest.TestCase):
    def test_the_sha384_names_are_implemented(self) -> None:
        for name in ("ECDSA-secp384r1-SHA384", "ECDSA-brainpool384r1-SHA384"):
            self.assertIn(name, ocmf.SUPPORTED_ALGORITHMS, name)
            curve, hash_name = ocmf.SUPPORTED_ALGORITHMS[name]
            self.assertEqual(hash_name, "sha384", name)

    def test_the_vectors_spelling_is_still_implemented(self) -> None:
        # The vendored vectors for these curves say SHA256; dropping it made them unverified.
        self.assertIn("ECDSA-secp384r1-SHA256", ocmf.SUPPORTED_ALGORITHMS)


class UnreadablePayloadTest(unittest.TestCase):
    def _record(self, payload: str) -> str:
        return f'OCMF{{"FV":"1.0"}}|{payload}|{{"SD":"00","SA":"ECDSA-secp256r1-SHA256"}}'

    def test_a_payload_that_is_not_json_says_so(self) -> None:
        record = ocmf.parse(self._record('{"RD": [}'))
        self.assertEqual(record.payload, {})
        self.assertIsNotNone(record.payload_error)
        self.assertIn("not JSON", record.payload_error or "")

    def test_a_payload_that_is_json_has_no_error(self) -> None:
        record = ocmf.parse(self._record('{"RD":[{"RV":"1"}]}'))
        self.assertIsNone(record.payload_error)
        self.assertEqual(record.readings, 1)


if __name__ == "__main__":
    unittest.main()
