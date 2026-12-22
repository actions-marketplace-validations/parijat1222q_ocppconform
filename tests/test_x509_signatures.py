"""The signature check, pinned to published vectors and to the shipped fixtures.

Two vectors from Google's Wycheproof suite (version 0.9rc5) fix the arithmetic:
``ecdsa_secp256r1_sha256_test.json`` test 1 and ``rsa_signature_2048_sha256_test.json``
test 1, both an empty message with a signature the suite marks valid.  The fixtures in
``src/ocppconform/certs`` fix the chain walk, including a forged certificate that names
the right issuer and carries a signature made by another key.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from ocppconform import x509

CERTS = Path(x509.__file__).resolve().parent / "certs"

#: Wycheproof ecdsa_secp256r1_sha256_test.json, first group, tcId 1: empty message, valid.
EC_PUBLIC_KEY = bytes.fromhex(
    "0404aaec73635726f213fb8a9e64da3b8632e41495a944d0045b522eba7240fa"
    "d587d9315798aaa3a5ba01775787ced05eaaf7b4e09fc81d6d1aa546e8365d52"
    "5d"
)
EC_SIGNATURE = bytes.fromhex(
    "3045022100b292a619339f6e567a305c951c0dcbcc42d16e47f219f9e98e76e0"
    "9d8770b34a02200177e60492c5a8242f76f07bfe3661bde59ec2a17ce5bd2dab"
    "2abebdf89a62e2"
)

#: Wycheproof rsa_signature_2048_sha256_test.json, first group, tcId 1: empty message, valid.
RSA_MODULUS = int.from_bytes(
    bytes.fromhex(
    "a2b451a07d0aa5f96e455671513550514a8a5b462ebef717094fa1fee82224e6"
    "37f9746d3f7cafd31878d80325b6ef5a1700f65903b469429e89d6eac8845097"
    "b5ab393189db92512ed8a7711a1253facd20f79c15e8247f3d3e42e46e48c98e"
    "254a2fe9765313a03eff8f17e1a029397a1fa26a8dce26f490ed81299615d981"
    "4c22da610428e09c7d9658594266f5c021d0fceca08d945a12be82de4d1ece6b"
    "4c03145b5d3495d4ed5411eb878daf05fd7afc3e09ada0f1126422f590975a19"
    "69816f48698bcbba1b4d9cae79d460d8f9f85e7975005d9bc22c4e5ac0f7c1a4"
    "5d12569a62807d3b9a02e5a530e773066f453d1f5b4c2e9cf7820283f742b9d5"
    ),
    "big",
)
RSA_EXPONENT = 65537
RSA_SIGNATURE = bytes.fromhex(
    "840f5dac53106dd1f9c57219224cf51289290c42f20466875ba8e830ac5690e5"
    "41536fcc8ab03b731f82bf66d83f194e7e180b3963ec7a2f3f7904a7ce49aed4"
    "7da4d4b79421eaf937d301b3e696169297b797c32c076a12be4de0b58e003c51"
    "23051a84a10c62f8dac2f42a8640008eb3c7cccd6760ff5b51b6897639225828"
    "45f048fb8150e5a7a6ca2eccc7bdc85349ad5b26c52137a79fa3fe5c29ab5cd7"
    "615013219c1941b6708e9c3c23feff5febaf0c8ebca5750b54e3e6e99a3e876b"
    "396f27860b7f3ec4e9191703c6332d944f6f69751167680c79c4f6b57f1cc875"
    "5d24b6ec158ccdbacdb23107a33cb6b332516c13274d1f9dccc21dced869e486"
)


def _point() -> tuple[int, int]:
    body = EC_PUBLIC_KEY[1:]
    return int.from_bytes(body[:32], "big"), int.from_bytes(body[32:], "big")


def _flip(signature: bytes) -> bytes:
    changed = bytearray(signature)
    changed[-1] ^= 0x01
    return bytes(changed)


def _chain(name: str) -> list[x509.Certificate]:
    return x509.certificates_in((CERTS / name).read_text(encoding="utf-8"))


class PublishedVectorTest(unittest.TestCase):
    def test_the_p256_vector_verifies(self) -> None:
        ok, why = x509._ecdsa_p256_verify(_point(), b"", EC_SIGNATURE, "sha256")
        self.assertTrue(ok, why)

    def test_the_p256_vector_is_rejected_when_one_bit_changes(self) -> None:
        ok, why = x509._ecdsa_p256_verify(_point(), b"", _flip(EC_SIGNATURE), "sha256")
        self.assertFalse(ok)
        self.assertTrue(why)

    def test_the_rsa_pkcs1_v15_vector_verifies(self) -> None:
        ok, why = x509._rsa_pkcs1_verify(RSA_MODULUS, RSA_EXPONENT, b"", RSA_SIGNATURE, "sha256")
        self.assertTrue(ok, why)

    def test_the_rsa_vector_is_rejected_when_one_bit_changes(self) -> None:
        ok, why = x509._rsa_pkcs1_verify(RSA_MODULUS, RSA_EXPONENT, b"", _flip(RSA_SIGNATURE), "sha256")
        self.assertFalse(ok)
        self.assertTrue(why)

    def test_a_different_message_does_not_verify(self) -> None:
        self.assertFalse(x509._ecdsa_p256_verify(_point(), b"x", EC_SIGNATURE, "sha256")[0])
        self.assertFalse(
            x509._rsa_pkcs1_verify(RSA_MODULUS, RSA_EXPONENT, b"x", RSA_SIGNATURE, "sha256")[0]
        )


class ChainSignatureTest(unittest.TestCase):
    def test_the_shipped_chain_verifies(self) -> None:
        check = x509.verify_chain(_chain("chain-valid.pem"), _chain("root-ca-1.pem"))
        self.assertTrue(check.ok, check.reason)

    def test_the_ec_chain_verifies(self) -> None:
        check = x509.verify_chain(_chain("chain-ec.pem"), _chain("ec-root.pem"))
        self.assertTrue(check.ok, check.reason)

    def test_a_forged_chain_fails_and_names_what_failed(self) -> None:
        """The leaf names CA1 as its issuer but was signed with CA2's key."""
        check = x509.verify_chain(_chain("chain-forged.pem"), _chain("root-ca-1.pem"))
        self.assertFalse(check.ok)
        self.assertIn("signature on 'CP001' does not verify", check.reason)
        self.assertIn("RSA PKCS#1 v1.5 with SHA-256", check.reason)

    def test_a_certificate_signed_with_an_unknown_algorithm_is_not_accepted(self) -> None:
        leaf = _chain("cp-renewed-cert.pem")[0]
        root = _chain("root-ca-1.pem")[0]
        leaf.signature_oid = "1.2.3.4"
        reason = x509._signature_reason(leaf, root)
        self.assertIn("cannot verify", reason)

    def test_a_signature_by_the_wrong_key_family_is_reported(self) -> None:
        leaf = _chain("cp-renewed-cert.pem")[0]
        ec_root = _chain("ec-root.pem")[0]
        reason = x509._signature_reason(leaf, ec_root)
        self.assertIn("holds a EC key", reason)


class ChainAuthorityTest(unittest.TestCase):
    """Who may sign a certificate, and which installed root a chain is checked against.

    basicConstraints is the flag a chain walk used to read, and only on the root: an
    end-entity certificate placed in the middle of a chain was accepted as an issuer, a CA
    whose keyUsage withheld keyCertSign was accepted, and roots were looked up by commonName,
    so two roots that shared a name were one root.
    """

    def test_a_certificate_in_the_chain_that_is_not_a_ca_is_refused(self) -> None:
        chain = _chain("chain-valid.pem")
        chain[1].is_ca = False
        check = x509.verify_chain(chain, _chain("root-ca-1.pem"))
        self.assertFalse(check.ok)
        self.assertIn("not a CA certificate", check.reason)

    def test_a_ca_whose_key_usage_withholds_key_cert_sign_is_refused(self) -> None:
        chain = _chain("chain-valid.pem")
        chain[1].key_usage = ["digitalSignature", "keyEncipherment"]
        check = x509.verify_chain(chain, _chain("root-ca-1.pem"))
        self.assertFalse(check.ok)
        self.assertIn("not a CA certificate", check.reason)

    def test_two_roots_that_share_a_common_name_are_two_roots(self) -> None:
        """The chain is signed by root 1; root 2 only has its name, and a different key."""
        root = _chain("root-ca-1.pem")[0]
        lookalike = _chain("root-ca-2.pem")[0]
        lookalike.subject = dict(
            lookalike.subject, **{x509.OID_CN: root.common_name, x509.OID_O: "Another Operator"}
        )
        check = x509.verify_chain(_chain("chain-valid.pem"), [root, lookalike])
        self.assertTrue(check.ok, check.reason)

    def test_an_installed_root_that_withholds_key_cert_sign_is_refused(self) -> None:
        root = _chain("root-ca-1.pem")[0]
        root.key_usage = ["digitalSignature"]
        check = x509.verify_chain(_chain("chain-valid.pem"), [root])
        self.assertFalse(check.ok)
        self.assertIn("not a CA certificate", check.reason)


if __name__ == "__main__":
    unittest.main()
