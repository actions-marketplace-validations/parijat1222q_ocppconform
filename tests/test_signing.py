"""The report signature, pinned to RFC 8032's own test vectors.

A signature module that only agrees with itself proves nothing, so these are the RFC's
numbers: the three vectors from section 7.1. If this implementation ever drifts, these
fail before a report is signed with it.
"""

from __future__ import annotations

import unittest

from ocppconform import signing

#: RFC 8032 section 7.1, TEST 1, TEST 2 and TEST 3: (secret, public, message, signature).
RFC_VECTORS = (
    (
        "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
        "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a",
        "",
        "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
        "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b",
    ),
    (
        "4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
        "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c",
        "72",
        "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da"
        "085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00",
    ),
    (
        "c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7",
        "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025",
        "af82",
        "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac"
        "18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a",
    ),
)


class RfcVectorTest(unittest.TestCase):
    def test_the_public_key_and_signature_match_the_rfc(self):
        for seed, public, message, signature in RFC_VECTORS:
            with self.subTest(message=message or "empty"):
                seed_b, public_b = bytes.fromhex(seed), bytes.fromhex(public)
                message_b, signature_b = bytes.fromhex(message), bytes.fromhex(signature)
                self.assertEqual(signing.public_key(seed_b), public_b)
                self.assertEqual(signing.sign(seed_b, message_b), signature_b)

    def test_the_rfcs_own_signatures_verify(self):
        for _seed, public, message, signature in RFC_VECTORS:
            with self.subTest(message=message or "empty"):
                self.assertTrue(
                    signing.verify(bytes.fromhex(public), bytes.fromhex(message), bytes.fromhex(signature))
                )


class SignatureTest(unittest.TestCase):
    def setUp(self):
        self.seed = signing.new_seed()
        self.public = signing.public_key(self.seed)
        self.message = b'{"suite": "ocppconform", "cases": []}'

    def test_a_signature_verifies_and_a_changed_message_does_not(self):
        signature = signing.sign(self.seed, self.message)
        self.assertTrue(signing.verify(self.public, self.message, signature))
        self.assertFalse(signing.verify(self.public, self.message + b" ", signature))

    def test_a_signature_from_another_key_does_not_verify(self):
        other = signing.public_key(signing.new_seed())
        self.assertFalse(signing.verify(other, self.message, signing.sign(self.seed, self.message)))

    def test_a_truncated_or_oversized_signature_is_refused_rather_than_raising(self):
        signature = signing.sign(self.seed, self.message)
        self.assertFalse(signing.verify(self.public, self.message, signature[:63]))
        self.assertFalse(signing.verify(self.public, self.message, signature + b"\x00"))
        self.assertFalse(signing.verify(self.public[:31], self.message, signature))

    def test_a_key_pair_round_trips_through_hex(self):
        pair = signing.key_pair(self.seed)
        self.assertEqual(signing.public_key(signing.from_hex(pair["private"])).hex(), pair["public"])
        self.assertEqual(signing.fingerprint(signing.from_hex(pair["public"])), signing.fingerprint(self.public))

    def test_a_seed_of_the_wrong_length_is_refused(self):
        with self.assertRaises(ValueError):
            signing.public_key(b"too short")


if __name__ == "__main__":
    unittest.main()
