# x509 fixtures

- `ecdsa_secp384r1_sha384_test.json` - Project Wycheproof's ECDSA P-384/SHA-384 vectors.
  - source: https://github.com/C2SP/wycheproof, path `testvectors_v1/ecdsa_secp384r1_sha384_test.json`
  - last commit touching that path when this was taken: `878e5366008753df2064d40c49f8e2f50f9c6af7` (2026-05-12)
  - sha256: `8a5b3ae1760975143414811f13588c24d951d9d8c904195087ba327591dfe9cc`
  - licence: Apache-2.0
  - contents: 105 public keys, 504 signatures, 194 valid and 310 invalid, each with the
    verdict an independent implementation reached. The invalid ones are mostly encodings a
    permissive parser accepts (a padded length, a changed SEQUENCE tag, trailing data), which
    is why `_ecdsa_signature_parts` is strict about DER rather than merely lenient enough.
- `pss-ca.pem` - a self-signed CA whose own certificate signature is RSASSA-PSS with SHA-256
  and a 32-byte salt, generated for this suite with
  `openssl req -x509 -newkey rsa:2048 ... -sigopt rsa_padding_mode:pss -sigopt rsa_pss_saltlen:32`.
  sha256: `56eab47f791c122c71431774ce807afec1e04b53a3a76308e9aed75100cc67c8`. A test key: it
  protects nothing.
