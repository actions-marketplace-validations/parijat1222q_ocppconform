"""Just enough X.509 and PKCS#10 reading for the conformance cases.

The suite has no runtime dependencies, so it cannot call a crypto library.  The
cases do not need one: they assert on *what the charge point sends*, and on
whether a TLS handshake was accepted or refused.  What they do need is to read
a certificate or a CSR that crosses the wire and describe it - serial number,
commonName, validity window, key size, subjectAltName - which is a DER parsing
job, not a cryptography job.

Deliberate limit: :func:`verify_chain` checks structure (issuer/subject links,
validity windows, CA flag, host name) and does **not** verify signatures.  The
reference charge point therefore accepts a certificate chain that is
structurally right and issued by an installed root, which is exactly the
distinction the Part 6 cases turn on.  Signature verification is not claimed
anywhere in the reports.
"""

from __future__ import annotations

import base64
import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

PEM_RE = re.compile(
    r"-----BEGIN (?P<label>[A-Z0-9 ]+)-----\s*(?P<body>[A-Za-z0-9+/=\s]+?)-----END (?P=label)-----",
    re.S,
)

# OIDs we care about, as dotted strings.
OID_CN = "2.5.4.3"
OID_O = "2.5.4.10"
OID_SAN = "2.5.29.17"
OID_BASIC_CONSTRAINTS = "2.5.29.19"
OID_RSA = "1.2.840.113549.1.1.1"
OID_EC = "1.2.840.10045.2.1"
OID_EC_P256 = "1.2.840.10045.3.1.7"


class X509Error(ValueError):
    """The bytes were not a certificate or CSR we could read."""


# ------------------------------------------------------------------ DER bits
def _tlv(data: bytes, offset: int) -> tuple[int, int, int]:
    """Return (tag, content_start, content_end) for the TLV at ``offset``."""
    if offset >= len(data):
        raise X509Error("truncated DER")
    tag = data[offset]
    offset += 1
    if offset >= len(data):
        raise X509Error("truncated DER length")
    first = data[offset]
    offset += 1
    if first & 0x80:
        count = first & 0x7F
        if count == 0 or count > 4:
            raise X509Error("unsupported DER length form")
        length = int.from_bytes(data[offset : offset + count], "big")
        offset += count
    else:
        length = first
    end = offset + length
    if end > len(data):
        raise X509Error("DER length runs past the end of the buffer")
    return tag, offset, end


def _children(data: bytes, start: int, end: int):
    offset = start
    while offset < end:
        tag, cstart, cend = _tlv(data, offset)
        yield tag, cstart, cend
        offset = cend


def _oid(raw: bytes) -> str:
    if not raw:
        raise X509Error("empty OID")
    first = raw[0]
    parts = [str(first // 40), str(first % 40)]
    value = 0
    for byte in raw[1:]:
        value = (value << 7) | (byte & 0x7F)
        if not byte & 0x80:
            parts.append(str(value))
            value = 0
    return ".".join(parts)


def _der_int(raw: bytes) -> int:
    return int.from_bytes(raw, "big", signed=False)


def _time(raw: bytes, tag: int) -> datetime:
    text = raw.decode("ascii")
    if tag == 0x17:  # UTCTime YYMMDDHHMMSSZ
        year = int(text[0:2])
        year += 2000 if year < 50 else 1900
        rest = text[2:]
    else:  # GeneralizedTime YYYYMMDDHHMMSSZ
        year = int(text[0:4])
        rest = text[4:]
    month, day, hour, minute = int(rest[0:2]), int(rest[2:4]), int(rest[4:6]), int(rest[6:8])
    second = int(rest[8:10]) if len(rest) >= 10 and rest[8:10].isdigit() else 0
    return datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)


def _parse_name(data: bytes, start: int, end: int) -> dict[str, str]:
    out: dict[str, str] = {}
    for tag, s, e in _children(data, start, end):
        if tag != 0x31:  # SET
            continue
        for _tag, ss, se in _children(data, s, e):
            fields = list(_children(data, ss, se))
            if len(fields) < 2:
                continue
            oid = _oid(data[fields[0][1] : fields[0][2]])
            value = data[fields[1][1] : fields[1][2]].decode("utf-8", "replace")
            out.setdefault(oid, value)
    return out


def _parse_extensions(data: bytes, start: int, end: int) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    for tag, s, e in _children(data, start, end):
        if tag != 0x30:
            continue
        fields = list(_children(data, s, e))
        if len(fields) < 2:
            continue
        oid = _oid(data[fields[0][1] : fields[0][2]])
        # critical BOOLEAN is optional; the value is the last OCTET STRING
        value = data[fields[-1][1] : fields[-1][2]]
        out[oid] = value
    return out


def _san_names(value: bytes) -> list[str]:
    names: list[str] = []
    try:
        _tag, s, e = _tlv(value, 0)
    except X509Error:
        return names
    for tag, cs, ce in _children(value, s, e):
        raw = value[cs:ce]
        if tag == 0x82:  # dNSName
            names.append(raw.decode("ascii", "replace"))
        elif tag == 0x87:  # iPAddress
            if len(raw) == 4:
                names.append(".".join(str(b) for b in raw))
            elif len(raw) == 16:
                names.append(":".join(f"{raw[i]:02x}{raw[i + 1]:02x}" for i in range(0, 16, 2)))
    return names


def _spki_key_bits(data: bytes, start: int, end: int) -> tuple[str, int]:
    fields = list(_children(data, start, end))
    if len(fields) < 2:
        raise X509Error("malformed SubjectPublicKeyInfo")
    alg_fields = list(_children(data, fields[0][1], fields[0][2]))
    algorithm = _oid(data[alg_fields[0][1] : alg_fields[0][2]]) if alg_fields else ""
    bits = data[fields[1][1] : fields[1][2]]
    if algorithm == OID_RSA:
        # BIT STRING content: 0x00 unused-bits byte, then RSAPublicKey SEQUENCE
        payload = bits[1:]
        try:
            tag, s, e = _tlv(payload, 0)
            inner = list(_children(payload, s, e))
            modulus = _der_int(payload[inner[0][1] : inner[0][2]])
            return "RSA", modulus.bit_length()
        except X509Error:
            return "RSA", (len(bits) - 1) * 8
    if algorithm == OID_EC:
        curve = ""
        if len(alg_fields) > 1:
            curve = _oid(data[alg_fields[1][1] : alg_fields[1][2]])
        size = {"1.2.840.10045.3.1.7": 256, "1.3.132.0.34": 384, "1.3.132.0.35": 521}.get(curve, 0)
        return "EC", size
    return algorithm or "unknown", (len(bits) - 1) * 8


@dataclass
class Certificate:
    der: bytes
    serial: str = ""
    subject: dict[str, str] = field(default_factory=dict)
    issuer: dict[str, str] = field(default_factory=dict)
    not_before: datetime | None = None
    not_after: datetime | None = None
    key_type: str = ""
    key_bits: int = 0
    is_ca: bool = False
    san: list[str] = field(default_factory=list)

    @property
    def common_name(self) -> str:
        return self.subject.get(OID_CN, "")

    @property
    def issuer_common_name(self) -> str:
        return self.issuer.get(OID_CN, "")

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.der).hexdigest().upper()

    def valid_at(self, when: datetime | None = None) -> bool:
        when = when or datetime.now(timezone.utc)
        if self.not_before is None or self.not_after is None:
            return False
        return self.not_before <= when <= self.not_after

    def matches_name(self, host: str) -> bool:
        host = host.lower()
        for name in self.san:
            if name.lower() == host:
                return True
            if name.startswith("*.") and host.endswith(name[1:]):
                return True
        return False

    def pem(self) -> str:
        body = base64.encodebytes(self.der).decode("ascii")
        return f"-----BEGIN CERTIFICATE-----\n{body}-----END CERTIFICATE-----\n"

    def to_dict(self) -> dict:
        return {
            "serial": self.serial,
            "commonName": self.common_name,
            "issuerCommonName": self.issuer_common_name,
            "notBefore": self.not_before.isoformat() if self.not_before else None,
            "notAfter": self.not_after.isoformat() if self.not_after else None,
            "keyType": self.key_type,
            "keyBits": self.key_bits,
            "isCA": self.is_ca,
            "san": list(self.san),
            "sha256": self.sha256,
        }


def parse_certificate(der: bytes) -> Certificate:
    tag, start, end = _tlv(der, 0)
    if tag != 0x30:
        raise X509Error("a certificate is a DER SEQUENCE")
    parts = list(_children(der, start, end))
    if len(parts) < 1:
        raise X509Error("empty certificate")
    tbs_tag, tbs_start, tbs_end = parts[0]
    fields = list(_children(der, tbs_start, tbs_end))
    index = 0
    if fields and fields[0][0] == 0xA0:  # [0] EXPLICIT version
        index = 1
    cert = Certificate(der=der)
    cert.serial = format(_der_int(der[fields[index][1] : fields[index][2]]), "x")
    index += 1  # serialNumber
    index += 1  # signature AlgorithmIdentifier
    cert.issuer = _parse_name(der, fields[index][1], fields[index][2])
    index += 1
    validity = list(_children(der, fields[index][1], fields[index][2]))
    cert.not_before = _time(der[validity[0][1] : validity[0][2]], validity[0][0])
    cert.not_after = _time(der[validity[1][1] : validity[1][2]], validity[1][0])
    index += 1
    cert.subject = _parse_name(der, fields[index][1], fields[index][2])
    index += 1
    cert.key_type, cert.key_bits = _spki_key_bits(der, fields[index][1], fields[index][2])
    index += 1
    for tag, s, e in fields[index:]:
        if tag == 0xA3:  # [3] EXPLICIT extensions
            ext_seq = list(_children(der, s, e))
            if not ext_seq:
                continue
            extensions = _parse_extensions(der, ext_seq[0][1], ext_seq[0][2])
            if OID_BASIC_CONSTRAINTS in extensions:
                raw = extensions[OID_BASIC_CONSTRAINTS]
                try:
                    _t, bs, be = _tlv(raw, 0)
                    for btag, cs, ce in _children(raw, bs, be):
                        if btag == 0x01:  # BOOLEAN cA
                            cert.is_ca = raw[cs:ce] != b"\x00"
                except X509Error:
                    pass
            if OID_SAN in extensions:
                cert.san = _san_names(extensions[OID_SAN])
    return cert


@dataclass
class Csr:
    der: bytes
    subject: dict[str, str] = field(default_factory=dict)
    key_type: str = ""
    key_bits: int = 0

    @property
    def common_name(self) -> str:
        return self.subject.get(OID_CN, "")

    def to_dict(self) -> dict:
        return {
            "commonName": self.common_name,
            "keyType": self.key_type,
            "keyBits": self.key_bits,
        }


def parse_csr(der: bytes) -> Csr:
    tag, start, end = _tlv(der, 0)
    if tag != 0x30:
        raise X509Error("a CSR is a DER SEQUENCE")
    parts = list(_children(der, start, end))
    if len(parts) < 3:
        raise X509Error("a CSR needs CertificationRequestInfo and a signature")
    info = list(_children(der, parts[0][1], parts[0][2]))
    if len(info) < 3:
        raise X509Error("malformed CertificationRequestInfo")
    csr = Csr(der=der)
    csr.subject = _parse_name(der, info[1][1], info[1][2])
    csr.key_type, csr.key_bits = _spki_key_bits(der, info[2][1], info[2][2])
    return csr


# ---------------------------------------------------------------- PEM helpers
def pem_blocks(text: str) -> list[tuple[str, bytes]]:
    out: list[tuple[str, bytes]] = []
    for match in PEM_RE.finditer(text):
        label = match.group("label").strip()
        body = re.sub(r"\s+", "", match.group("body"))
        try:
            out.append((label, base64.b64decode(body, validate=True)))
        except Exception as exc:  # noqa: BLE001 - report as a parse failure
            raise X509Error(f"bad base64 in a {label} block: {exc}") from exc
    return out


def certificates_in(text: str) -> list[Certificate]:
    return [parse_certificate(der) for label, der in pem_blocks(text) if label == "CERTIFICATE"]


def first_certificate(text: str) -> Certificate:
    certs = certificates_in(text)
    if not certs:
        raise X509Error("no CERTIFICATE block found")
    return certs[0]


def csr_in(text: str) -> Csr:
    for label, der in pem_blocks(text):
        if label in ("CERTIFICATE REQUEST", "NEW CERTIFICATE REQUEST"):
            return parse_csr(der)
    raise X509Error("no CERTIFICATE REQUEST block found")


@dataclass
class ChainCheck:
    ok: bool
    reason: str = ""


def verify_chain(
    chain: list[Certificate],
    roots: list[Certificate],
    *,
    host: str | None = None,
    when: datetime | None = None,
    require_client_auth: bool = False,
) -> ChainCheck:
    """Structural chain check: links, validity windows, CA flag, host name.

    Signatures are not verified (see the module docstring).
    """
    if not chain:
        return ChainCheck(False, "empty certificate chain")
    when = when or datetime.now(timezone.utc)
    known = {cert.common_name: cert for cert in roots}
    leaf = chain[0]
    if not leaf.valid_at(when):
        return ChainCheck(False, f"leaf certificate is outside its validity window ({leaf.not_after})")
    if require_client_auth and not leaf.common_name:
        return ChainCheck(False, "leaf certificate has no commonName")
    if host is not None and not leaf.matches_name(host):
        return ChainCheck(False, f"certificate names {leaf.san or [leaf.common_name]}, not {host!r}")
    # Walk up: each certificate must be issued by a name in the chain or the roots.
    current = leaf
    for _ in range(6):
        if current.issuer == current.subject:
            if current.common_name in known:
                return ChainCheck(True)
            return ChainCheck(False, f"self-signed certificate {current.common_name!r} is not an installed root")
        parent = next((c for c in chain[1:] if c.subject == current.issuer), None)
        if parent is None:
            parent = next((c for c in roots if c.subject == current.issuer), None)
            if parent is None:
                return ChainCheck(
                    False, f"issuer {current.issuer_common_name!r} of {current.common_name!r} is not installed"
                )
            if not parent.is_ca:
                return ChainCheck(False, f"issuer {parent.common_name!r} is not a CA certificate")
            return ChainCheck(True)
        if not parent.valid_at(when):
            return ChainCheck(False, f"issuer certificate {parent.common_name!r} is expired")
        current = parent
    return ChainCheck(False, "certificate chain is too long")
