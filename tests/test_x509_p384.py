"""ECDSA over P-384 against Project Wycheproof's vectors.

The suite implements P-384 for the certificates OCPP's profile allows, and arithmetic in a
finite field is exactly the kind of code that looks right and is not. The vectors are
Wycheproof's (C2SP/wycheproof, Apache-2.0): 105 public keys, 504 signatures, each with the
verdict an independent implementation reached. Source, version and digest are in
``fixtures/x509/README.md``.
"""

from __future__ import annotations

import json
import pathlib
import unittest

from ocppconform import x509

VECTORS = pathlib.Path(__file__).parent / "fixtures" / "x509" / "ecdsa_secp384r1_sha384_test.json"


def _point(group: dict) -> tuple[int, int]:
    key = group["publicKey"]
    return int(key["wx"], 16), int(key["wy"], 16)


class WycheproofP384Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.data = json.loads(VECTORS.read_text())
        cls.groups = cls.data["testGroups"]

    def test_the_file_is_the_one_the_readme_names(self) -> None:
        self.assertEqual(self.data["algorithm"], "ECDSA")
        self.assertEqual(self.data["schema"], "ecdsa_verify_schema_v1.json")
        self.assertEqual(len(self.groups), 105)
        self.assertEqual(sum(len(group["tests"]) for group in self.groups), 504)

    def test_every_vector_gets_wycheproof_s_verdict(self) -> None:
        mismatched: list[str] = []
        checked = 0
        for group in self.groups:
            self.assertEqual(group["publicKey"]["curve"], "secp384r1")
            point = _point(group)
            for case in group["tests"]:
                expected = case["result"] == "valid"
                signature = bytes.fromhex(case["sig"])
                message = bytes.fromhex(case["msg"])
                ok, why = x509._ecdsa_p384_verify(point, message, signature, "sha384")
                checked += 1
                if ok != expected:
                    mismatched.append(f"tc{case['tcId']} ({case['comment']}): wanted {case['result']}, got {ok} {why}")
        self.assertEqual(checked, 504)
        self.assertEqual(mismatched, [], "\n".join(mismatched[:10]))

    def test_the_curve_parameters_are_consistent(self) -> None:
        # A point on the curve satisfies y^2 = x^3 + ax + b; the generator must be one.
        prime, a, b = x509._P384["p"], x509._P384["a"], x509._P384["b"]
        gx, gy = x509._P384["g"]
        self.assertEqual((gy * gy - (gx * gx * gx + a * gx + b)) % prime, 0)
        # n * G is the point at infinity.
        self.assertIsNone(x509._point_mul(x509._P384["n"], x509._P384["g"], prime, a))


if __name__ == "__main__":
    unittest.main()
