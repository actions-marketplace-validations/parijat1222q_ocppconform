"""Issue the certificate a charge point asked for, for the CSR it actually sent.

A CSMS answers ``SignCertificateRequest`` with ``CertificateSignedRequest``, and the
certificate in it has to belong to the key in that CSR: a station checks the public key
before it installs anything, and a conformant one rejects a chain whose key it does not
hold.  The suite has no runtime dependencies, so it cannot call a crypto library to do
this; what it needs is small enough to write down - one RSA PKCS#1 v1.5 signature with
SHA-256 over a hand-built TBSCertificate, using the throw-away test root whose private
key ships with the fixtures.

What this issues proves nothing about a real PKI: the root, its key and the serials are
fixtures, and the only thing the result is good for is being accepted (or rejected) by
the station under test.
"""

from __future__ import annotations

import base64
import hashlib
import os
from datetime import datetime, timedelta, timezone

from . import x509

#: sha256WithRSAEncryption: the algorithm the fixture root's own certificate carries.
OID_SHA256_WITH_RSA = "1.2.840.113549.1.1.11"
OID_EXT_KEY_USAGE = "2.5.29.37"
OID_CLIENT_AUTH = "1.3.6.1.5.5.7.3.2"


# ------------------------------------------------------------------ DER output
def _length(count: int) -> bytes:
    if count < 0x80:
        return bytes([count])
    body = count.to_bytes((count.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(body)]) + body


def _tlv(tag: int, content: bytes) -> bytes:
    return bytes([tag]) + _length(len(content)) + content


def _sequence(*items: bytes) -> bytes:
    return _tlv(0x30, b"".join(items))


def _integer(value: int) -> bytes:
    if value < 0:
        raise ValueError("a DER INTEGER here is never negative")
    body = value.to_bytes(max(1, (value.bit_length() + 7) // 8), "big")
    if body[0] & 0x80:
        body = b"\x00" + body
    return _tlv(0x02, body)


def _oid(dotted: str) -> bytes:
    parts = [int(part) for part in dotted.split(".")]
    if len(parts) < 2:
        raise ValueError(f"{dotted!r} is not an object identifier")
    body = bytes([40 * parts[0] + parts[1]])
    for part in parts[2:]:
        chunk = [part & 0x7F]
        part >>= 7
        while part:
            chunk.append(0x80 | (part & 0x7F))
            part >>= 7
        body += bytes(reversed(chunk))
    return _tlv(0x06, body)


def _null() -> bytes:
    return b"\x05\x00"


def _boolean(value: bool) -> bytes:
    return _tlv(0x01, b"\xff" if value else b"\x00")


def _octet_string(data: bytes) -> bytes:
    return _tlv(0x04, data)


def _bit_string(data: bytes, unused: int = 0) -> bytes:
    return _tlv(0x03, bytes([unused]) + data)


def _explicit(number: int, content: bytes) -> bytes:
    return _tlv(0xA0 | number, content)


def _time(when: datetime) -> bytes:
    if when.year >= 2050:  # GeneralizedTime, RFC 5280 section 4.1.2.5
        return _tlv(0x18, when.strftime("%Y%m%d%H%M%SZ").encode("ascii"))
    return _tlv(0x17, when.strftime("%y%m%d%H%M%SZ").encode("ascii"))


# ------------------------------------------------------------- reading inputs
def _pkcs1_numbers(der: bytes) -> tuple[int, int]:
    """Modulus and private exponent of an RSAPrivateKey (RFC 8017 A.1.2)."""
    tag, start, end = x509._tlv(der, 0)
    if tag != 0x30:
        raise ValueError("an RSAPrivateKey is a DER SEQUENCE")
    fields = list(x509._children(der, start, end))
    if len(fields) < 4:
        raise ValueError("an RSAPrivateKey needs version, modulus, exponent and private exponent")
    modulus = x509._der_int(der[fields[1][1] : fields[1][2]])
    private_exponent = x509._der_int(der[fields[3][1] : fields[3][2]])
    if modulus <= 0 or private_exponent <= 0:
        raise ValueError("the RSA private key is empty")
    return modulus, private_exponent


def rsa_private_numbers(pem_text: str) -> tuple[int, int]:
    """Modulus and private exponent of the first RSA private key in ``pem_text``.

    Both the PKCS#1 form ("RSA PRIVATE KEY", what the fixtures ship) and the PKCS#8
    wrapper ("PRIVATE KEY") are read; nothing else is.
    """
    for label, der in x509.pem_blocks(pem_text):
        if label == "RSA PRIVATE KEY":
            return _pkcs1_numbers(der)
        if label == "PRIVATE KEY":
            tag, start, end = x509._tlv(der, 0)
            if tag != 0x30:
                raise ValueError("a PrivateKeyInfo is a DER SEQUENCE")
            fields = list(x509._children(der, start, end))
            if len(fields) < 3:
                raise ValueError("malformed PrivateKeyInfo")
            return _pkcs1_numbers(der[fields[2][1] : fields[2][2]])
    raise ValueError("no RSA private key in the PEM text")


def csr_parts(csr_pem: str) -> tuple[bytes, bytes]:
    """The DER of a CSR's subject name and of its SubjectPublicKeyInfo."""
    der = None
    for label, body in x509.pem_blocks(csr_pem):
        if label in ("CERTIFICATE REQUEST", "NEW CERTIFICATE REQUEST"):
            der = body
            break
    if der is None:
        raise ValueError("no certificate signing request in the PEM text")
    tag, start, end = x509._tlv(der, 0)
    if tag != 0x30:
        raise ValueError("a certificate signing request is a DER SEQUENCE")
    parts = list(x509._children_at(der, start, end))
    if not parts:
        raise ValueError("empty certificate signing request")
    info = list(x509._children_at(der, parts[0][2], parts[0][3]))
    if len(info) < 3:
        raise ValueError("malformed CertificationRequestInfo")
    subject = der[info[1][1] : info[1][3]]
    spki = der[info[2][1] : info[2][3]]
    return subject, spki


def _subject_der(cert: x509.Certificate) -> bytes:
    """The DER of a certificate's subject name, copied so an issuer name matches byte for byte."""
    tag, start, end = x509._tlv(cert.der, 0)
    parts = list(x509._children_at(cert.der, start, end))
    if len(parts) < 1:
        raise ValueError("empty certificate")
    fields = list(x509._children_at(cert.der, parts[0][2], parts[0][3]))
    index = 1 if fields and fields[0][0] == 0xA0 else 0  # [0] EXPLICIT version
    # serialNumber, signature, issuer, validity, subject
    subject = fields[index + 4]
    return cert.der[subject[1] : subject[3]]


# -------------------------------------------------------------------- signing
def _rsa_pkcs1_sign(modulus: int, private_exponent: int, message: bytes) -> bytes:
    """EMSA-PKCS1-v1_5 with SHA-256 (RFC 8017 section 9.2), then the RSA primitive."""
    digest = hashlib.sha256(message).digest()
    encoded = x509._DIGEST_INFO["sha256"] + digest
    size = (modulus.bit_length() + 7) // 8
    padding = size - len(encoded) - 3
    if padding < 8:
        raise ValueError("the issuer key is too small for a SHA-256 signature")
    block = b"\x00\x01" + b"\xff" * padding + b"\x00" + encoded
    signature = pow(int.from_bytes(block, "big"), private_exponent, modulus)
    return signature.to_bytes(size, "big")


def _signature_algorithm() -> bytes:
    return _sequence(_oid(OID_SHA256_WITH_RSA), _null())


def _extensions() -> bytes:
    """basicConstraints critical CA=false, and clientAuth: what the fixture leaf carries."""
    basic_constraints = _sequence(_oid(x509.OID_BASIC_CONSTRAINTS), _boolean(True), _octet_string(_sequence()))
    key_usage = _sequence(_oid(OID_EXT_KEY_USAGE), _octet_string(_sequence(_oid(OID_CLIENT_AUTH))))
    return _explicit(3, _sequence(basic_constraints, key_usage))


def _name(common_name: str, organization: str) -> bytes:
    def attribute(oid: str, value: str) -> bytes:
        return _sequence(_oid(oid), _tlv(0x0C, value.encode("utf-8")))

    return _sequence(
        _tlv(0x31, attribute(x509.OID_CN, common_name)),
        _tlv(0x31, attribute(x509.OID_O, organization)),
    )


def csr_for_key(
    common_name: str,
    spki_der: bytes,
    private_key_pem: str,
    *,
    organization: str = "ocppconform test fixtures",
) -> str:
    """A PKCS#10 request for a key the caller holds, signed with that key.

    A charge point asks for a certificate for the key it has, so a test that wants to be
    one - a station whose key is not the reference station's - builds its request here
    instead of shipping another fixture.
    """
    modulus, private_exponent = rsa_private_numbers(private_key_pem)
    info = _sequence(
        _integer(0),
        _name(common_name, organization),
        spki_der,
        _explicit(0, b""),  # attributes, empty
    )
    signature = _rsa_pkcs1_sign(modulus, private_exponent, info)
    der = _sequence(info, _signature_algorithm(), _bit_string(signature))
    body = base64.encodebytes(der).decode("ascii")
    return f"-----BEGIN CERTIFICATE REQUEST-----\n{body}-----END CERTIFICATE REQUEST-----\n"


def certificate_for_csr(
    csr_pem: str,
    ca_certificate_pem: str,
    ca_key_pem: str,
    *,
    days: int = 365,
    serial: int | None = None,
    now: datetime | None = None,
) -> str:
    """A chain - the issued certificate, then its issuer - for the key in ``csr_pem``.

    The subject is the CSR's own subject, so the commonName the station asked for is the
    commonName it gets, and the public key is the CSR's key, so the station can use the
    certificate with the private key it holds.  The signature is made by the fixture CA,
    which is the root the cases install on the station.
    """
    when = now or datetime.now(timezone.utc)
    subject_der, spki_der = csr_parts(csr_pem)
    issuer = x509.first_certificate(ca_certificate_pem)
    modulus, private_exponent = rsa_private_numbers(ca_key_pem)
    if serial is None:
        serial = int.from_bytes(os.urandom(8), "big") & ((1 << 63) - 1)
    algorithm = _signature_algorithm()
    tbs = _sequence(
        _explicit(0, _integer(2)),  # v3
        _integer(serial),
        algorithm,
        _subject_der(issuer),
        _sequence(_time(when - timedelta(hours=1)), _time(when + timedelta(days=days))),
        subject_der,
        spki_der,
        _extensions(),
    )
    certificate = _sequence(tbs, algorithm, _bit_string(_rsa_pkcs1_sign(modulus, private_exponent, tbs)))
    leaf = x509.parse_certificate(certificate)
    check = x509.verify_chain([leaf], [issuer])
    if not check.ok:
        raise ValueError(f"the issued certificate does not verify against its issuer: {check.reason}")
    return leaf.pem() + issuer.pem()
