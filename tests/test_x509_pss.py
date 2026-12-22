"""RSA-PSS signatures, against a vector made by openssl.

PSS keeps its hash, mask function and salt length in the algorithm parameters, not in the
OID, so a verifier that ignores them cannot check one at all. The vector below was signed
by openssl with `-sigopt rsa_padding_mode:pss -sigopt rsa_pss_saltlen:32` over the message
`ocppconform pss vector`, which makes it an independent implementation's answer rather than
this code's own.
"""

from __future__ import annotations

import base64
import pathlib
import unittest

from ocppconform import x509

#: A self-signed CA whose certificate signature is RSASSA-PSS with SHA-256 and a 32-byte
#: salt, made with openssl (`-sigopt rsa_padding_mode:pss -sigopt rsa_pss_saltlen:32`).
PSS_CA = pathlib.Path(__file__).parent / "fixtures" / "x509" / "pss-ca.pem"

MESSAGE = b"ocppconform pss vector"
MODULUS = int("A3281A27F160A82A00AF7F6B3D93856D2F1342D868C032CACEA5A1F68763BF595FAC0AEBABB3EA85EB1B6822B3F74CE871100308D13A8BFF3E5ABD810730052CEDAF76A6453ADE13B2D22F247EFF6751088AA77EF50B7E72AE400B3FAF3B4CB07C53C84CEAF1C051CFFEAFB1A0C4B048F5010E98099D8F2B8BF6E2451843E08DFED8FD7984834BDEF07C9DE01F47D5A5A8B6017CDB849A2D6AE1FEDAFB1681D8371F6AB1E25012AC995B6EBB0DB95E45A7DDC0912B6EB37E9BA2614574EED0F0DE1C069CD72FC6E72BA836D4C0C9F08C396E3ACB951081AEDBFD5D55A82D279D1695F86F1ED773F824208CB4C98D95EF67FBC60AC14EF0E38312EBB0F63C7405", 16)
EXPONENT = 65537
SIGNATURE = bytes.fromhex("68f6011e69caf1a21bd89efa32e2e79f60db2bb244c3f59c7ff445c2d665f18a3f222d1ed9545300b07b03070c023b3e671d5f2e4faf6cc447018f21a23107ec7bc3332546654621b1307e0d21e08c4c760cbe08fbbd5b3dc49804cae0034be502f9c1232d4487563a8fc7d3291827662e4bacb6221f0757039d352f1ebd8216567eebf9e1846864d17b2e55793eafea81e8a7638e5fae86b55b64ee233e8f6eb32b0f99bbea1a084b3b0a11308e000099283b776234e4af6be2d051439688d122b0ae44c898bda491bb46337b943adb8f31f111720153212694ed6c6f5f852b6481daaf62c67fd62717f1d5a51d785184ddbdf53907df0a381ab036ced2e403")


class RsaPssVectorTest(unittest.TestCase):
    def test_the_vector_verifies(self) -> None:
        ok, why = x509._rsa_pss_verify(MODULUS, EXPONENT, MESSAGE, SIGNATURE, "sha256", "sha256", 32)
        self.assertTrue(ok, why)

    def test_a_changed_message_does_not_verify(self) -> None:
        ok, _why = x509._rsa_pss_verify(MODULUS, EXPONENT, MESSAGE + b"!", SIGNATURE, "sha256", "sha256", 32)
        self.assertFalse(ok)

    def test_the_wrong_salt_length_does_not_verify(self) -> None:
        ok, _why = x509._rsa_pss_verify(MODULUS, EXPONENT, MESSAGE, SIGNATURE, "sha256", "sha256", 20)
        self.assertFalse(ok, "the salt length is part of what the signature commits to")

    def test_a_flipped_bit_does_not_verify(self) -> None:
        broken = bytearray(SIGNATURE)
        broken[0] ^= 0x01
        ok, _why = x509._rsa_pss_verify(MODULUS, EXPONENT, MESSAGE, bytes(broken), "sha256", "sha256", 32)
        self.assertFalse(ok)

    def test_the_parameters_default_to_sha1_and_a_twenty_byte_salt(self) -> None:
        self.assertEqual(x509._pss_params(b""), ("sha1", "sha1", 20))


class RsaPssCertificateTest(unittest.TestCase):
    """A whole certificate, signed with PSS, read and verified through the chain code."""

    @classmethod
    def setUpClass(cls) -> None:
        body = PSS_CA.read_text().split("-----BEGIN CERTIFICATE-----")[1].split("-----END")[0]
        cls.der = base64.b64decode(body)
        cls.cert = x509.parse_certificate(cls.der)

    def test_the_signature_algorithm_and_its_parameters_are_read(self) -> None:
        self.assertEqual(self.cert.signature_oid, x509.OID_RSA_PSS)
        self.assertEqual(x509._pss_params(self.cert.signature_params), ("sha256", "sha256", 32))

    def test_the_self_signature_verifies(self) -> None:
        self.assertEqual(x509._signature_reason(self.cert, self.cert), "")

    def test_a_changed_body_does_not_verify(self) -> None:
        tampered = x509.parse_certificate(self.der)
        tampered.tbs = tampered.tbs[:-1] + bytes([tampered.tbs[-1] ^ 0x01])
        self.assertIn("does not verify", x509._signature_reason(tampered, self.cert))


if __name__ == "__main__":
    unittest.main()
