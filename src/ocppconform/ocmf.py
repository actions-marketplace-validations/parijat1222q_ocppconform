"""OCMF records: what they say, and whether their signature holds.

OCPP 2.1 carries signed meter values in ``signedMeterValue``. The format the document
names is OCMF (Open Charge Metering Format, SAFE-eV, version 1.0.2), and a record is three
JSON objects joined by ``|``: a header, the payload with the readings, and a signature
section. The signature covers the payload section **as transmitted**: the specification
says the payload "must not be manipulated (removing and adding white spaces)" between
signing and verification, so a verifier that re-serialises parsed JSON would hash different
bytes and reject records that are valid.

This module verifies the signature path only. It says nothing about pagination continuity
across records or about the out-of-band register that binds a public key to a charge point;
those are checks on a run, not on one record, and are named here so a caller does not read
this as more than it is.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from dataclasses import dataclass

from . import x509

#: OCMF's default algorithm when the record's SA field is omitted.
DEFAULT_ALGORITHM = "ECDSA-secp256r1-SHA256"

#: The signature algorithms this verifier implements: the OCMF name -> the curve its key is
#: on and the hash the name says. The name carries both, so both are read from it rather than
#: assumed from the key: a record that says secp384r1 and is keyed on P-256 is not one this
#: verifier should quietly accept. Every curve here is checked against published vectors
#: (tests/test_x509_ecdsa.py); one that is not stays out of this table and comes back
#: unverified with the reason.
SUPPORTED_ALGORITHMS: dict[str, tuple[str, str]] = {
    "ECDSA-secp256r1-SHA256": (x509.OID_EC_P256, "sha256"),
    "ECDSA-secp256k1-SHA256": (x509.OID_EC_SECP256K1, "sha256"),
    # A 384-bit curve is named with the hash the record carries. Both spellings are here
    # because both are in the conformance vectors: the SHA256 one is what the vendored
    # vectors for these curves say, and the SHA384 one is the pairing the format defines.
    # Reading only the first left every SHA384 record unverified for a name this table
    # did not know.
    "ECDSA-secp384r1-SHA256": (x509.OID_EC_P384, "sha256"),
    "ECDSA-secp384r1-SHA384": (x509.OID_EC_P384, "sha384"),
    # The spellings OCMF's own suite uses for the brainpool curves. The `brainpoolP256r1`
    # spelling, with the P, is marked there as an algorithm-identifier deviation whose verdict
    # the suite leaves open, so it is deliberately absent: accepting it would pass a case the
    # suite deliberately leaves open, which is a forced pass. Do not add it here.
    "ECDSA-brainpool256r1-SHA256": (x509.OID_EC_BRAINPOOL_P256R1, "sha256"),
    "ECDSA-brainpool384r1-SHA256": (x509.OID_EC_BRAINPOOL_P384R1, "sha256"),
    "ECDSA-brainpool384r1-SHA384": (x509.OID_EC_BRAINPOOL_P384R1, "sha384"),
}


class OcmfError(ValueError):
    """A record this module cannot read: not three sections, or a section that is not JSON."""


@dataclass
class OcmfRecord:
    """A parsed record: the three sections, and the payload bytes the signature covers."""

    #: The header section as it arrived. It names the format ("OCMF"), and the fields that
    #: describe the record - format version, gateway, pagination - sit at the top of the
    #: payload section, which is the part the signature covers.
    header: str
    payload: dict
    signature: dict
    payload_bytes: bytes
    readings: int
    #: Why the payload section could not be read as JSON, when it could not. The record is
    #: still returned - the signature covers the bytes and a deviation record can be signed
    #: correctly - but a reader is told the fields are missing rather than shown an empty
    #: payload that looks like a record with nothing in it.
    payload_error: str | None = None

    @property
    def serial(self) -> str:
        """The meter or gateway serial the record names, for reporting."""
        return str(self.payload.get("MS") or self.payload.get("GS") or "")


@dataclass
class OcmfCheck:
    """The outcome: whether the signature holds, and why not when it does not."""

    verified: bool
    reason: str = ""
    record: OcmfRecord | None = None


def _sections(text: str) -> list[str]:
    """Split the record on its section separators, not on every pipe.

    A pipe can appear inside a string in the payload (a tariff text, say), and a record may
    carry a fourth section with the public key. The separators are the pipes outside a JSON
    string, so this walks the text with just enough string state to know the difference.
    """
    parts: list[str] = []
    start = 0
    in_string = False
    escaped = False
    for index, char in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "|":
            parts.append(text[start:index])
            start = index + 1
    parts.append(text[start:])
    return parts


def parse(text: str) -> OcmfRecord:
    """Parse a record, keeping the payload bytes exactly as they arrived."""
    parts = _sections(text)
    if len(parts) < 3:
        raise OcmfError(f"an OCMF record has at least three sections, got {len(parts)}")
    header_text, payload_text, signature_text = parts[0], parts[1], parts[2]
    if not header_text.startswith("OCMF"):
        raise OcmfError(f"the header section is {header_text[:12]!r}, not an OCMF marker")
    try:
        signature = json.loads(signature_text)
    except json.JSONDecodeError as exc:
        raise OcmfError(f"the signature section is not JSON: {exc}") from exc
    if not isinstance(signature, dict):
        raise OcmfError("the signature section is not a JSON object")
    # The payload is read when it can be read, and the signature is still checked when it
    # cannot: the signature covers the bytes, and a record the suite marks as carrying a
    # deviation (an invalid escape, a control character) can still be signed correctly.
    payload_error: str | None = None
    try:
        payload = json.loads(payload_text)
    except json.JSONDecodeError as exc:
        payload = {}
        payload_error = f"the payload section is not JSON: {exc}"
    if not isinstance(payload, dict):
        payload_error = payload_error or "the payload section is not a JSON object"
        payload = {}
    readings = payload.get("RD")
    count = len(readings) if isinstance(readings, list) else 0
    return OcmfRecord(
        header=header_text,
        payload=payload,
        signature=signature,
        payload_bytes=payload_text.encode("utf-8"),
        readings=count,
        payload_error=payload_error,
    )


def _as_der(signature: bytes) -> bytes:
    """A DER ECDSA signature, converting a raw R||S pair when that is what arrived."""
    if signature and signature[0] == 0x30:
        return signature
    if len(signature) in (64, 96):
        # OCMF's SM names DER, but a signature that is the two curve-sized integers is a
        # deviation a real meter can send (the suite carries one), and it verifies the same.
        # Two sizes, because a P-384 record carries 48-byte integers: converting only the
        # 32-byte pair read every P-384 signature as DER and failed a signature that held.
        half = len(signature) // 2

        def integer(chunk: bytes) -> bytes:
            value = chunk.lstrip(b"\x00") or b"\x00"
            if value[0] & 0x80:
                value = b"\x00" + value
            return b"\x02" + bytes([len(value)]) + value

        body = integer(signature[:half]) + integer(signature[half:])
        return b"\x30" + bytes([len(body)]) + body
    return signature


def _signature_bytes(signature: dict) -> bytes:
    encoding = str(signature.get("SE") or "hex").lower()
    data = str(signature.get("SD") or "")
    if not data:
        raise OcmfError("the signature section carries no SD")
    try:
        if encoding == "hex":
            return bytes.fromhex(data)
        if encoding == "base64":
            return base64.b64decode(data, validate=True)
    except ValueError as exc:
        raise OcmfError(f"SD is not valid {encoding}: {exc}") from exc
    raise OcmfError(f"signature encoding {encoding!r} is not one OCMF defines")


def verify(text: str, public_key_der: bytes) -> OcmfCheck:
    """Verify one record's signature against the public key that belongs to it.

    The key is the DER SubjectPublicKeyInfo the record's OCPP ``publicKey`` field carries
    (base64), or the same bytes from the key register. An algorithm or key this module does
    not implement comes back unverified with the reason, never as a pass: a signature nobody
    checked is not a signature that held.
    """
    try:
        record = parse(text)
        algorithm = str(record.signature.get("SA") or DEFAULT_ALGORITHM)
        spec = SUPPORTED_ALGORITHMS.get(algorithm)
        if spec is None:
            return OcmfCheck(False, f"signature algorithm {algorithm!r} is not one this verifier implements", record)
        curve_oid, hash_name = spec
        mime = str(record.signature.get("SM") or "application/x-der").lower()
        if mime != "application/x-der":
            return OcmfCheck(False, f"signature mime type {mime!r} is not one this verifier implements", record)
        signature = _as_der(_signature_bytes(record.signature))
        try:
            curve, point = x509._ec_public_point(public_key_der)
        except x509.X509Error as exc:
            return OcmfCheck(False, f"the public key cannot be read: {exc}", record)
        if curve != curve_oid:
            return OcmfCheck(
                False,
                f"the public key is on curve {curve or 'unknown'}, and {algorithm!r} is the "
                f"algorithm for {curve_oid}",
                record,
            )
        # Lenient on purpose. The OCMF conformance suite records a non-canonical DER
        # signature as a deviation and still expects the record to verify, so the strict DER
        # rule that X.509 needs (and that Wycheproof's vectors police) is wrong here: it
        # would reject records the format says are valid. Do not tighten this without
        # reading the deviation cases in tests/test_ocmf_conformance.py.
        ok, why = x509.ecdsa_verify_on(
            curve_oid, point, record.payload_bytes, signature, hash_name, strict_der=False
        )
        # A payload that will not parse does not make the signature fail: the signature covers
        # the bytes, and the OCMF conformance suite's own deviation cases (a control character
        # inside a string) carry exactly that shape and are expected to verify. What the caller
        # needs is the fact that the fields could not be read, and OcmfRecord.payload_error says
        # so; failing the signature here would fail the suite's own vectors.
        return OcmfCheck(ok, "" if ok else (why or "the signature does not verify"), record)
    except OcmfError as exc:
        return OcmfCheck(False, str(exc))


def _rfc6979_nonce(private_scalar: int, digest: bytes) -> int:
    """A deterministic nonce, as RFC 6979 section 3.2 derives it.

    Signing with a nonce that repeats or can be guessed gives the private key away, so the
    nonce is derived from the key and the message rather than drawn from a random source
    this suite cannot vouch for.
    """
    order = x509._P256["n"]
    size = 32
    secret = private_scalar.to_bytes(size, "big")
    h1 = (int.from_bytes(digest, "big") % order).to_bytes(size, "big")
    seed = b"\x01" * size
    key = b"\x00" * size
    key = hmac.new(key, seed + b"\x00" + secret + h1, hashlib.sha256).digest()
    seed = hmac.new(key, seed, hashlib.sha256).digest()
    key = hmac.new(key, seed + b"\x01" + secret + h1, hashlib.sha256).digest()
    seed = hmac.new(key, seed, hashlib.sha256).digest()
    while True:
        seed = hmac.new(key, seed, hashlib.sha256).digest()
        candidate = int.from_bytes(seed, "big")
        if 1 <= candidate < order:
            return candidate
        key = hmac.new(key, seed + b"\x00", hashlib.sha256).digest()
        seed = hmac.new(key, seed, hashlib.sha256).digest()


def sign(payload: bytes, private_scalar: int) -> bytes:
    """A DER ECDSA signature (P-256, SHA-256) over exactly these payload bytes."""
    prime, a, order, generator = x509._P256["p"], x509._P256["a"], x509._P256["n"], x509._P256["g"]
    digest = hashlib.sha256(payload).digest()
    nonce = _rfc6979_nonce(private_scalar, digest)
    point = x509._point_mul(nonce, generator, prime, a)
    if point is None:
        raise OcmfError("the nonce produced the point at infinity")
    r = point[0] % order
    if r == 0:
        raise OcmfError("the nonce produced r = 0")
    s = (pow(nonce, -1, order) * (int.from_bytes(digest, "big") + r * private_scalar)) % order
    if s == 0:
        raise OcmfError("the nonce produced s = 0")
    if s > order // 2:
        s = order - s

    def integer(value: int) -> bytes:
        chunk = value.to_bytes((value.bit_length() + 7) // 8 or 1, "big")
        if chunk[0] & 0x80:
            chunk = b"\x00" + chunk
        return b"\x02" + bytes([len(chunk)]) + chunk

    body = integer(r) + integer(s)
    return b"\x30" + bytes([len(body)]) + body
