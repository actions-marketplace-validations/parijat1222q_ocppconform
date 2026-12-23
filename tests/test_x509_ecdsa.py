"""The meter curves against Project Wycheproof's vectors.

secp256k1, brainpoolP256r1 and brainpoolP384r1 are the curves German Eichrecht meters key a
signed record with, and arithmetic in a finite field is exactly the kind of code that looks
right and is not: a curve whose parameters are wrong still verifies signatures made with the
same wrong parameters. The vectors are Wycheproof's (C2SP/wycheproof, Apache-2.0), each with
the verdict an independent implementation reached. Source, version and digests are in
``fixtures/x509/README.md``.
"""

from __future__ import annotations

import json
import pathlib
import unittest

from ocppconform import x509

FIXTURES = pathlib.Path(__file__).parent / "fixtures" / "x509"

#: curve OID, fixture, hash, the number of keys and signatures the file holds.
CURVES = (
    (x509.OID_EC_SECP256K1, "ecdsa_secp256k1_sha256_test.json", "sha256", "secp256k1", 109, 476),
    (
        x509.OID_EC_BRAINPOOL_P256R1,
        "ecdsa_brainpoolP256r1_sha256_test.json",
        "sha256",
        "brainpoolP256r1",
        108,
        485,
    ),
    (
        x509.OID_EC_BRAINPOOL_P384R1,
        "ecdsa_brainpoolP384r1_sha384_test.json",
        "sha384",
        "brainpoolP384r1",
        109,
        516,
    ),
)


def _point(group: dict) -> tuple[int, int]:
    key = group["publicKey"]
    return int(key["wx"], 16), int(key["wy"], 16)


class WycheproofMeterCurveTest(unittest.TestCase):
    def test_every_vector_gets_wycheproof_s_verdict(self) -> None:
        for oid, filename, hash_name, curve_name, keys, signatures in CURVES:
            with self.subTest(curve=curve_name):
                data = json.loads((FIXTURES / filename).read_text())
                self.assertEqual(data["algorithm"], "ECDSA")
                groups = data["testGroups"]
                self.assertEqual(len(groups), keys, f"{filename}: key count")
                self.assertEqual(
                    sum(len(group["tests"]) for group in groups),
                    signatures,
                    f"{filename}: signature count",
                )
                mismatched: list[str] = []
                checked = 0
                for group in groups:
                    self.assertEqual(group["publicKey"]["curve"], curve_name)
                    point = _point(group)
                    for case in group["tests"]:
                        expected = case["result"] == "valid"
                        ok, why = x509.ecdsa_verify_on(
                            oid,
                            point,
                            bytes.fromhex(case["msg"]),
                            bytes.fromhex(case["sig"]),
                            hash_name,
                            strict_der=True,
                        )
                        checked += 1
                        if ok != expected:
                            mismatched.append(
                                f"tc{case['tcId']} ({case['comment']}): wanted {case['result']}, "
                                f"got {ok} {why}"
                            )
                self.assertEqual(checked, signatures)
                self.assertEqual(mismatched, [], "\n".join(mismatched[:10]))

    def test_the_curve_parameters_are_consistent(self) -> None:
        # A point on the curve satisfies y^2 = x^3 + ax + b; the generator must be one, and
        # n * G must be the point at infinity. This catches a mistyped parameter even before
        # a vector does, and names which curve.
        for oid, filename, _hash, curve_name, _keys, _sigs in CURVES:
            with self.subTest(curve=curve_name):
                curve = x509.METER_CURVES[oid]
                prime, a, b = curve["p"], curve["a"], curve["b"]
                gx, gy = curve["g"]
                self.assertEqual((gy * gy - (gx * gx * gx + a * gx + b)) % prime, 0)
                self.assertIsNone(x509._point_mul(curve["n"], curve["g"], prime, a))

    def test_a_curve_the_verifier_does_not_have_is_unverified_with_the_reason(self) -> None:
        ok, why = x509.ecdsa_verify_on(
            "1.3.132.0.35", (1, 2), b"message", b"0" * 70, "sha256", strict_der=True
        )
        self.assertFalse(ok)
        self.assertIn("no parameters", why)


if __name__ == "__main__":
    unittest.main()
