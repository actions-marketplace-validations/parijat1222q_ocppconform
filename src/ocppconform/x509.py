"""Just enough X.509 and PKCS#10 reading for the conformance cases.

The suite has no runtime dependencies, so it cannot call a crypto library.  What the
cases need from a certificate or a CSR that crosses the wire is its description -
serial number, commonName, validity window, key size, subjectAltName - and, for a
chain, whether the signatures actually hold.  The first is a DER parsing job.  The
second is RSA PKCS#1 v1.5 (SHA-1, SHA-256, SHA-384, SHA-512) and ECDSA over P-256 with
SHA-256, implemented here and pinned to published test vectors: RFC 8017 A.2.1 for the
RSA encoding and RFC 6979 A.2.5 for the P-256 arithmetic.  A chain whose names line up
but whose signature does not verify is the forgery a conformance run must not wave
through, so :func:`verify_chain` now fails it with the reason.

Deliberate limits: only the algorithms above are verified, a certificate signed with
anything else is reported as unverifiable rather than accepted, and only the P-256
curve is implemented.  The reference charge point therefore accepts a chain that is
structurally right, issued by an installed root, and correctly signed.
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
OID_KEY_USAGE = "2.5.29.15"
OID_RSA = "1.2.840.113549.1.1.1"
OID_EC = "1.2.840.10045.2.1"
OID_EC_P256 = "1.2.840.10045.3.1.7"
OID_EC_P384 = "1.3.132.0.34"
#: Curves OCMF names in its signature algorithm field and a meter may key a record with.
#: They are not added to the X.509 signature table: an OCPP certificate chain on one of these
#: is outside the certificate profile, and widening that is a separate decision.
OID_EC_SECP256K1 = "1.3.132.0.10"
OID_EC_BRAINPOOL_P256R1 = "1.3.36.3.3.2.8.1.1.7"
OID_EC_BRAINPOOL_P384R1 = "1.3.36.3.3.2.8.1.1.11"

#: Signature algorithms this module verifies: OID -> (name, key family, hash).
SIGNATURE_ALGORITHMS: dict[str, tuple[str, str, str]] = {
    "1.2.840.113549.1.1.5": ("RSA PKCS#1 v1.5 with SHA-1", "rsa", "sha1"),
    "1.2.840.113549.1.1.11": ("RSA PKCS#1 v1.5 with SHA-256", "rsa", "sha256"),
    "1.2.840.113549.1.1.12": ("RSA PKCS#1 v1.5 with SHA-384", "rsa", "sha384"),
    "1.2.840.113549.1.1.13": ("RSA PKCS#1 v1.5 with SHA-512", "rsa", "sha512"),
    "1.2.840.10045.4.3.2": ("ECDSA P-256 with SHA-256", "ecdsa", "sha256"),
    "1.2.840.10045.4.3.3": ("ECDSA P-384 with SHA-384", "ecdsa", "sha384"),
}

#: The DER DigestInfo prefix each hash needs inside an RSA PKCS#1 v1.5 signature
#: (RFC 8017 section 9.2, note 1).
_DIGEST_INFO = {
    "sha1": bytes.fromhex("3021300906052b0e03021a05000414"),
    "sha256": bytes.fromhex("3031300d060960864801650304020105000420"),
    "sha384": bytes.fromhex("3041300d060960864801650304020205000430"),
    "sha512": bytes.fromhex("3051300d060960864801650304020305000440"),
}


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


def _children_at(data: bytes, start: int, end: int):
    """Like :func:`_children`, and also says where each element's TLV begins."""
    offset = start
    while offset < end:
        tag, cstart, cend = _tlv(data, offset)
        yield tag, offset, cstart, cend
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
    #: The keyUsage extension as its bit names, or None when the certificate carries none.
    #: A CA certificate that names keyCertSign and leaves it out is not a CA, whatever
    #: basicConstraints says (RFC 5280 section 4.2.1.3).
    key_usage: list[str] | None = None
    san: list[str] = field(default_factory=list)
    #: The DER of the signed part, the signature itself, its algorithm OID, and the
    #: SubjectPublicKeyInfo, all kept so a chain can be verified rather than described.
    tbs: bytes = b""
    signature: bytes = b""
    signature_oid: str = ""
    #: The DER parameters of the signature algorithm. RSA-PSS carries its hash, mask
    #: generation function and salt length here rather than in the OID, so a verifier that
    #: drops them cannot check a PSS signature at all.
    signature_params: bytes = b""
    spki: bytes = b""

    @property
    def may_sign_certificates(self) -> bool:
        """Whether this certificate may sign another one: a CA, and allowed to.

        basicConstraints alone is not the answer. A certificate can be CA:TRUE and still
        name a keyUsage that does not include keyCertSign, and an end-entity certificate
        placed in the middle of a chain can claim the right issuer and still be no CA at
        all - which is what a chain check that reads only the root's flag misses.
        """
        if not self.is_ca:
            return False
        return self.key_usage is None or "keyCertSign" in self.key_usage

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
    cert.tbs = der[start:tbs_end]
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
    spans = list(_children_at(der, tbs_start, tbs_end))
    if index < len(spans):
        cert.spki = der[spans[index][1] : spans[index][3]]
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
            if OID_KEY_USAGE in extensions:
                cert.key_usage = _key_usage_names(extensions[OID_KEY_USAGE])
            if OID_SAN in extensions:
                cert.san = _san_names(extensions[OID_SAN])
    if len(parts) >= 3:
        algorithm = list(_children(der, parts[1][1], parts[1][2]))
        if algorithm:
            cert.signature_oid = _oid(der[algorithm[0][1] : algorithm[0][2]])
            if len(algorithm) > 1:
                cert.signature_params = der[algorithm[1][1] : algorithm[1][2]]
        bits = der[parts[2][1] : parts[2][2]]
        cert.signature = bits[1:] if bits else b""
    return cert


@dataclass
class Csr:
    der: bytes
    subject: dict[str, str] = field(default_factory=dict)
    key_type: str = ""
    key_bits: int = 0

    @property
    def may_sign_certificates(self) -> bool:
        """Whether this certificate may sign another one: a CA, and allowed to.

        basicConstraints alone is not the answer. A certificate can be CA:TRUE and still
        name a keyUsage that does not include keyCertSign, and an end-entity certificate
        placed in the middle of a chain can claim the right issuer and still be no CA at
        all - which is what a chain check that reads only the root's flag misses.
        """
        if not self.is_ca:
            return False
        return self.key_usage is None or "keyCertSign" in self.key_usage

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


# ------------------------------------------------------------ signature check
def _rsa_public_numbers(spki: bytes) -> tuple[int, int]:
    """The modulus and the exponent of the RSAPublicKey inside a SubjectPublicKeyInfo."""
    tag, start, end = _tlv(spki, 0)
    fields = list(_children(spki, start, end))
    if len(fields) < 2:
        raise X509Error("malformed SubjectPublicKeyInfo")
    bits = spki[fields[1][1] : fields[1][2]]
    payload = bits[1:]
    tag, s, e = _tlv(payload, 0)
    inner = list(_children(payload, s, e))
    if len(inner) < 2:
        raise X509Error("malformed RSAPublicKey")
    return (
        _der_int(payload[inner[0][1] : inner[0][2]]),
        _der_int(payload[inner[1][1] : inner[1][2]]),
    )


def _ec_public_point(spki: bytes) -> tuple[str, tuple[int, int]]:
    """The named curve and the uncompressed point of an EC public key."""
    tag, start, end = _tlv(spki, 0)
    fields = list(_children(spki, start, end))
    if len(fields) < 2:
        raise X509Error("malformed SubjectPublicKeyInfo")
    algorithm = list(_children(spki, fields[0][1], fields[0][2]))
    curve = _oid(spki[algorithm[1][1] : algorithm[1][2]]) if len(algorithm) > 1 else ""
    bits = spki[fields[1][1] : fields[1][2]]
    point = bits[1:]
    if not point or point[0] != 0x04:
        raise X509Error("only an uncompressed EC point is supported")
    size = (len(point) - 1) // 2
    return curve, (
        int.from_bytes(point[1 : 1 + size], "big"),
        int.from_bytes(point[1 + size :], "big"),
    )


#: NIST P-256, the curve the OCPP certificate profile uses.
_P256 = {
    "p": 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF,
    "a": 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFC,
    "n": 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551,
    "g": (
        0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296,
        0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5,
    ),
}


#: NIST P-384, the curve OCPP's certificate profile names for a 384-bit key.
_P384 = {
    "p": 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFFFF0000000000000000FFFFFFFF,
    "a": 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFFFF0000000000000000FFFFFFFC,
    "b": 0xB3312FA7E23EE7E4988E056BE3F82D19181D9C6EFE8141120314088F5013875AC656398D8A2ED19D2A85C8EDD3EC2AEF,
    "n": 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFC7634D81F4372DDF581A0DB248B0A77AECEC196ACCC52973,
    "g": (
        0xAA87CA22BE8B05378EB1C71EF320AD746E1D3B628BA79B9859F741E082542A385502F25DBF55296C3A545E3872760AB7,
        0x3617DE4A96262C6F5D9E98BF9292DC29F8F41DBD289A147CE9DA3113B5F0B8C00A60B1CE1D7E819D7A431D7C90EA0E5F,
    ),
}


#: secp256k1, the curve most German Eichrecht meters key a signed record with.
_SECP256K1 = {
    "p": 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F,
    "a": 0,
    "b": 7,
    "n": 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141,
    "g": (
        0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
        0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8,
    ),
}


#: brainpoolP256r1 (RFC 5639 section 3.4).
_BRAINPOOL_P256R1 = {
    "p": 0xA9FB57DBA1EEA9BC3E660A909D838D726E3BF623D52620282013481D1F6E5377,
    "a": 0x7D5A0975FC2C3057EEF67530417AFFE7FB8055C126DC5C6CE94A4B44F330B5D9,
    "b": 0x26DC5C6CE94A4B44F330B5D9BBD77CBF958416295CF7E1CE6BCCDC18FF8C07B6,
    "n": 0xA9FB57DBA1EEA9BC3E660A909D838D718C397AA3B561A6F7901E0E82974856A7,
    "g": (
        0x8BD2AEB9CB7E57CB2C4B482FFC81B7AFB9DE27E1E3BD23C23A4453BD9ACE3262,
        0x547EF835C3DAC4FD97F8461A14611DC9C27745132DED8E545C1D54C72F046997,
    ),
}


#: brainpoolP384r1 (RFC 5639 section 3.6).
_BRAINPOOL_P384R1 = {
    "p": 0x8CB91E82A3386D280F5D6F7E50E641DF152F7109ED5456B412B1DA197FB71123ACD3A729901D1A71874700133107EC53,
    "a": 0x7BC382C63D8C150C3C72080ACE05AFA0C2BEA28E4FB22787139165EFBA91F90F8AA5814A503AD4EB04A8C7DD22CE2826,
    "b": 0x04A8C7DD22CE28268B39B55416F0447C2FB77DE107DCD2A62E880EA53EEB62D57CB4390295DBC9943AB78696FA504C11,
    "n": 0x8CB91E82A3386D280F5D6F7E50E641DF152F7109ED5456B31F166E6CAC0425A7CF3AB6AF6B7FC3103B883202E9046565,
    "g": (
        0x1D1C64F068CF45FFA2A63A81B7C13F6B8847A3E77EF14FE3DB7FCAFE0CBD10E8E826E03436D646AAEF87B2E247D4AF1E,
        0x8ABE1D7520F9C2A45CB1EB8E95CFD55262B70B29FEEC5864E19C054FF99129280E4646217791811142820341263C5315,
    ),
}


#: Curves a signed meter record may be keyed with, by the OID its public key carries. Each
#: one is checked against published vectors before it is used (tests/test_x509_ecdsa.py):
#: a curve whose parameters are wrong still produces signatures that verify against
#: themselves, so nothing but an outside vector proves them.
METER_CURVES: dict[str, dict] = {
    OID_EC_P256: _P256,
    OID_EC_P384: _P384,
    OID_EC_SECP256K1: _SECP256K1,
    OID_EC_BRAINPOOL_P256R1: _BRAINPOOL_P256R1,
    OID_EC_BRAINPOOL_P384R1: _BRAINPOOL_P384R1,
}


def _point_add(first, second, prime: int, a: int):
    """Affine point addition on y^2 = x^3 + ax + b over GF(prime)."""
    if first is None:
        return second
    if second is None:
        return first
    x1, y1 = first
    x2, y2 = second
    if x1 == x2 and (y1 + y2) % prime == 0:
        return None
    if first == second:
        slope = (3 * x1 * x1 + a) * pow(2 * y1, -1, prime) % prime
    else:
        slope = (y2 - y1) * pow(x2 - x1, -1, prime) % prime
    x3 = (slope * slope - x1 - x2) % prime
    return x3, (slope * (x1 - x3) - y1) % prime


def _point_mul(scalar: int, point, prime: int, a: int):
    result = None
    while scalar:
        if scalar & 1:
            result = _point_add(result, point, prime, a)
        point = _point_add(point, point, prime, a)
        scalar >>= 1
    return result


def _rsa_pkcs1_verify(
    modulus: int, exponent: int, message: bytes, signature: bytes, hash_name: str
) -> tuple[bool, str]:
    """RSASSA-PKCS1-v1_5 verification (RFC 8017 section 8.2.2)."""
    size = (modulus.bit_length() + 7) // 8
    if len(signature) != size:
        return False, f"the signature is {len(signature)} bytes and the key is {size}"
    value = int.from_bytes(signature, "big")
    if value >= modulus:
        return False, "the signature is larger than the modulus"
    encoded = pow(value, exponent, modulus).to_bytes(size, "big")
    tail = _DIGEST_INFO[hash_name] + hashlib.new(hash_name, message).digest()
    if size < len(tail) + 11:
        return False, "the key is too small for this digest"
    expected = b"\x00\x01" + b"\xff" * (size - len(tail) - 3) + b"\x00" + tail
    if encoded != expected:
        return False, "the encoded digest does not match the certificate"
    return True, ""


#: RSASSA-PSS, whose hash, mask function and salt length live in the parameters
#: (RFC 4055 section 3.1) rather than in the algorithm identifier.
OID_RSA_PSS = "1.2.840.113549.1.1.10"
OID_MGF1 = "1.2.840.113549.1.1.8"
_HASH_OIDS = {
    "1.3.14.3.2.26": "sha1",
    "2.16.840.1.101.3.4.2.1": "sha256",
    "2.16.840.1.101.3.4.2.2": "sha384",
    "2.16.840.1.101.3.4.2.3": "sha512",
}


def _mgf1(seed: bytes, length: int, hash_name: str) -> bytes:
    """MGF1 from RFC 8017 appendix B.2.1."""
    out = b""
    counter = 0
    while len(out) < length:
        out += hashlib.new(hash_name, seed + counter.to_bytes(4, "big")).digest()
        counter += 1
    return out[:length]


def _pss_params(params: bytes) -> tuple[str, str, int]:
    """(hash, mask hash, salt length) from RSASSA-PSS-params (RFC 4055 section 3.1).

    The defaults are the ones the standard names: SHA-1 for both hashes and a salt of 20
    bytes. A certificate that leaves the field out gets those, not a guess.
    """
    hash_name, mgf_hash, salt = "sha1", "sha1", 20
    if not params:
        return hash_name, mgf_hash, salt
    tag, start, end = _tlv(params, 0)
    # The caller may hand over the RSASSA-PSS-params SEQUENCE itself or its contents, since
    # the certificate parser keeps the algorithm parameters without their outer tag.
    fields = _children(params, start, end) if tag == 0x30 else _children(params, 0, len(params))
    for field_tag, field_start, field_end in fields:
        body = params[field_start:field_end]
        number = field_tag & 0x1F
        if number == 0:  # hashAlgorithm [0]
            inner = list(_children(body, *_tlv(body, 0)[1:])) if body else []
            if inner:
                hash_name = _HASH_OIDS.get(_oid(body[inner[0][1] : inner[0][2]]), "")
        elif number == 1:  # maskGenAlgorithm [1]
            inner = list(_children(body, *_tlv(body, 0)[1:])) if body else []
            if inner:
                if _oid(body[inner[0][1] : inner[0][2]]) != OID_MGF1:
                    mgf_hash = ""
                elif len(inner) > 1:
                    mgf = list(_children(body, inner[1][1], inner[1][2]))
                    if mgf:
                        mgf_hash = _HASH_OIDS.get(_oid(body[mgf[0][1] : mgf[0][2]]), "")
        elif number == 2:  # saltLength [2], an INTEGER inside the explicit tag
            _int_tag, int_start, int_end = _tlv(body, 0)
            salt = int.from_bytes(body[int_start:int_end], "big")
    return hash_name, mgf_hash, salt


def _rsa_pss_verify(
    modulus: int,
    exponent: int,
    message: bytes,
    signature: bytes,
    hash_name: str,
    mgf_hash: str,
    salt_length: int,
) -> tuple[bool, str]:
    """RSASSA-PSS verification (RFC 8017 section 9.1.2)."""
    if not hash_name or not mgf_hash:
        return False, "the certificate names a hash this suite does not implement"
    size = (modulus.bit_length() + 7) // 8
    if len(signature) != size:
        return False, f"the signature is {len(signature)} bytes and the key is {size}"
    value = int.from_bytes(signature, "big")
    if value >= modulus:
        return False, "the signature is larger than the modulus"
    hash_length = hashlib.new(hash_name).digest_size
    em_bits = modulus.bit_length() - 1
    em_length = (em_bits + 7) // 8
    if em_length < hash_length + salt_length + 2:
        return False, "the key is too small for this digest and salt"
    encoded = pow(value, exponent, modulus).to_bytes(size, "big")
    if size > em_length:
        # The leading byte is not part of EM when the modulus is one bit short of a byte.
        encoded = encoded[-em_length:]
    if encoded[-1] != 0xBC:
        return False, "the encoded message does not end in the PSS trailer field"
    masked = encoded[: em_length - hash_length - 1]
    digest = encoded[len(masked) : em_length - 1]
    if masked[0] & (0xFF << (8 - (8 * em_length - em_bits)) & 0xFF):
        return False, "the encoded message has bits set above the modulus"
    clear = bytes(a ^ b for a, b in zip(masked, _mgf1(digest, len(masked), mgf_hash)))
    clear = bytes([clear[0] & (0xFF >> (8 * em_length - em_bits))]) + clear[1:]
    padding = len(clear) - salt_length - 1
    if padding < 0 or any(clear[index] for index in range(padding)) or clear[padding] != 0x01:
        return False, "the encoded message does not carry the salt where it should"
    salt = clear[padding + 1 :]
    message_hash = hashlib.new(hash_name, message).digest()
    check = hashlib.new(hash_name, b"\x00" * 8 + message_hash + salt).digest()
    if check != digest:
        return False, "the PSS digest does not match the certificate"
    return True, ""


def _strict_tlv(data: bytes, offset: int) -> tuple[int, int, int]:
    """A TLV that is DER, not merely something a lenient reader accepts.

    Wycheproof's invalid vectors are mostly encodings a permissive parser takes: a length
    written in one byte too many, a SEQUENCE tag changed to something else, padding after
    the values. DER forbids all of them (X.690 10.1, 8.1.2), and a verifier that accepts a
    non-DER signature accepts a signature no other implementation would have produced.
    """
    if offset + 2 > len(data):
        raise X509Error("truncated DER")
    tag = data[offset]
    first = data[offset + 1]
    index = offset + 2
    if first < 0x80:
        length = first
    else:
        count = first & 0x7F
        if count == 0:
            raise X509Error("indefinite lengths are not DER")
        if index + count > len(data):
            raise X509Error("truncated DER length")
        raw = data[index : index + count]
        if raw[0] == 0:
            raise X509Error("a DER length is not padded with leading zeros")
        length = int.from_bytes(raw, "big")
        if length < 0x80:
            raise X509Error("a DER length that fits in the short form must use it")
        index += count
    end = index + length
    if end > len(data):
        raise X509Error("truncated DER value")
    return tag, index, end


def _ecdsa_signature_parts(signature: bytes) -> tuple[int, int]:
    """(r, s) from a DER ECDSA signature, rejecting anything that is not DER."""
    tag, start, end = _strict_tlv(signature, 0)
    if tag != 0x30:
        raise X509Error("an ECDSA signature is a DER SEQUENCE")
    if end != len(signature):
        raise X509Error("the ECDSA signature carries data after its SEQUENCE")
    values: list[int] = []
    offset = start
    while offset < end:
        inner_tag, inner_start, inner_end = _strict_tlv(signature, offset)
        if inner_tag != 0x02:
            raise X509Error("an ECDSA signature holds two DER INTEGERs")
        raw = signature[inner_start:inner_end]
        if not raw:
            raise X509Error("an ECDSA signature integer is empty")
        if raw[0] & 0x80:
            raise X509Error("an ECDSA signature integer is negative")
        if len(raw) > 1 and raw[0] == 0x00 and raw[1] < 0x80:
            raise X509Error("an ECDSA signature integer is not minimally encoded")
        values.append(int.from_bytes(raw, "big"))
        offset = inner_end
    if len(values) != 2:
        raise X509Error("an ECDSA signature holds exactly two integers")
    return values[0], values[1]


def _ecdsa_signature_parts_lenient(signature: bytes) -> tuple[int, int]:
    """(r, s) from a signature that is DER *in effect*, without insisting on DER in form.

    This is the parser for a standard whose own conformance suite treats a non-canonical
    encoding as a recorded deviation rather than a failure - OCMF does exactly that. X.509
    must not use it: a certificate chain that accepts a non-canonical encoding accepts a
    signature no other implementation would have produced, which is why
    :func:`_ecdsa_signature_parts` is strict and this one exists separately.
    """
    tag, start, end = _tlv(signature, 0)
    parts = list(_children(signature, start, end))
    if len(parts) != 2:
        raise X509Error("an ECDSA signature holds exactly two integers")
    return (
        int.from_bytes(signature[parts[0][1] : parts[0][2]], "big"),
        int.from_bytes(signature[parts[1][1] : parts[1][2]], "big"),
    )


def _ecdsa_verify(
    point: tuple[int, int],
    message: bytes,
    signature: bytes,
    hash_name: str,
    curve: dict = _P256,
    *,
    strict_der: bool = True,
) -> tuple[bool, str]:
    """ECDSA verification over a short Weierstrass curve (SEC 1 section 4.1.4).

    ``strict_der`` is for the caller to choose, because two standards disagree: X.509
    requires DER and a chain that accepts anything else is a forgery hole, while OCMF's
    conformance suite records a non-canonical signature as a deviation and still expects it
    to verify. The default is strict; only a caller with a standard that says otherwise
    passes False, and it should say so where it calls.
    """
    prime, a, order, generator = curve["p"], curve["a"], curve["n"], curve["g"]
    try:
        if strict_der:
            r, s = _ecdsa_signature_parts(signature)
        else:
            r, s = _ecdsa_signature_parts_lenient(signature)
    except (X509Error, IndexError):
        return False, "the ECDSA signature is not a DER SEQUENCE of two integers"
    if not (1 <= r < order and 1 <= s < order):
        return False, "the ECDSA signature is out of range"
    digest = int.from_bytes(hashlib.new(hash_name, message).digest(), "big")
    inverse = pow(s, -1, order)
    u1 = digest * inverse % order
    u2 = r * inverse % order
    total = _point_add(
        _point_mul(u1, generator, prime, a),
        _point_mul(u2, point, prime, a),
        prime,
        a,
    )
    if total is None:
        return False, "the ECDSA signature names the point at infinity"
    if total[0] % order != r:
        return False, "the ECDSA signature does not match the certificate"
    return True, ""


def _ecdsa_p256_verify(
    point: tuple[int, int], message: bytes, signature: bytes, hash_name: str
) -> tuple[bool, str]:
    """ECDSA verification over P-256 (SEC 1 section 4.1.4)."""
    return _ecdsa_verify(point, message, signature, hash_name, _P256)


def _ecdsa_p256_verify_lenient(
    point: tuple[int, int], message: bytes, signature: bytes, hash_name: str
) -> tuple[bool, str]:
    """ECDSA over P-256, parsing the signature the way OCMF's suite expects (see above)."""
    return _ecdsa_verify(point, message, signature, hash_name, _P256, strict_der=False)


def _ecdsa_p384_verify(
    point: tuple[int, int], message: bytes, signature: bytes, hash_name: str
) -> tuple[bool, str]:
    """ECDSA verification over P-384 (SEC 1 section 4.1.4)."""
    return _ecdsa_verify(point, message, signature, hash_name, _P384)


def ecdsa_verify_on(
    curve_oid: str,
    point: tuple[int, int],
    message: bytes,
    signature: bytes,
    hash_name: str,
    *,
    strict_der: bool,
) -> tuple[bool, str]:
    """ECDSA verification on a named curve, for a caller outside the X.509 profile.

    OCMF names its curve in the record's signature algorithm and keys it with the curve the
    public key carries, and its conformance suite records a non-canonical signature as a
    deviation rather than a failure - so the caller chooses the DER rule, as it does for
    P-256. A curve this module has no parameters for is unverified with the reason.
    """
    curve = METER_CURVES.get(curve_oid)
    if curve is None:
        return (
            False,
            f"the key is on curve {curve_oid or 'unknown'}, which this verifier has no "
            "parameters for",
        )
    return _ecdsa_verify(point, message, signature, hash_name, curve, strict_der=strict_der)


def _signature_reason(child: Certificate, issuer: Certificate) -> str:
    """Empty when ``issuer`` really signed ``child``, otherwise what went wrong."""
    if child.signature_oid == OID_RSA_PSS:
        if issuer.key_type != "RSA":
            return (
                f"{child.common_name!r} is signed with RSA-PSS but its issuer holds "
                f"a {issuer.key_type or 'unknown'} key"
            )
        try:
            modulus, exponent = _rsa_public_numbers(issuer.spki)
        except X509Error as exc:
            return f"the public key of {issuer.common_name!r} cannot be read: {exc}"
        hash_name, mgf_hash, salt = _pss_params(child.signature_params)
        ok, why = _rsa_pss_verify(
            modulus, exponent, child.tbs, child.signature, hash_name, mgf_hash, salt
        )
        if ok:
            return ""
        detail = f": {why}" if why else ""
        return (
            f"the signature on {child.common_name!r} does not verify with the key in "
            f"{issuer.common_name!r} (RSA-PSS with {hash_name}){detail}"
        )
    spec = SIGNATURE_ALGORITHMS.get(child.signature_oid)
    if spec is None:
        named = child.signature_oid or "no algorithm"
        return f"the certificate is signed with {named}, which this suite cannot verify"
    name, family, hash_name = spec
    if family == "rsa":
        if issuer.key_type != "RSA":
            return (
                f"{child.common_name!r} is signed with {name} but its issuer holds "
                f"a {issuer.key_type or 'unknown'} key"
            )
        try:
            modulus, exponent = _rsa_public_numbers(issuer.spki)
        except X509Error as exc:
            return f"the public key of {issuer.common_name!r} cannot be read: {exc}"
        ok, why = _rsa_pkcs1_verify(modulus, exponent, child.tbs, child.signature, hash_name)
    else:
        if issuer.key_type != "EC":
            return (
                f"{child.common_name!r} is signed with {name} but its issuer holds "
                f"a {issuer.key_type or 'unknown'} key"
            )
        try:
            curve, point = _ec_public_point(issuer.spki)
        except X509Error as exc:
            return f"the public key of {issuer.common_name!r} cannot be read: {exc}"
        curves = {
            OID_EC_P256: (_P256, _ecdsa_p256_verify),
            OID_EC_P384: (_P384, _ecdsa_p384_verify),
        }
        chosen = curves.get(curve)
        if chosen is None:
            return (
                f"{child.common_name!r} is signed with {name} on curve "
                f"{curve or 'unknown'}, which this suite cannot verify"
            )
        ok, why = chosen[1](point, child.tbs, child.signature, hash_name)
    if ok:
        return ""
    detail = f": {why}" if why else ""
    return (
        f"the signature on {child.common_name!r} does not verify with the key in "
        f"{issuer.common_name!r} ({name}){detail}"
    )


def _subject_key(name: dict[str, str]) -> tuple[tuple[str, str], ...]:
    """A name as a comparable key: every attribute, in a fixed order."""
    return tuple(sorted(name.items()))


def _key_usage_names(raw: bytes) -> list[str]:
    """The bit names of a keyUsage extension (RFC 5280 section 4.2.1.3)."""
    names = (
        "digitalSignature",
        "contentCommitment",
        "keyEncipherment",
        "dataEncipherment",
        "keyAgreement",
        "keyCertSign",
        "cRLSign",
        "encipherOnly",
        "decipherOnly",
    )
    try:
        tag, start, end = _tlv(raw, 0)
        if tag != 0x03 or start >= end:
            return []
        unused = raw[start]
        bits = raw[start + 1 : end]
    except X509Error:
        return []
    used: list[str] = []
    for index, name in enumerate(names):
        byte = index // 8
        if byte >= len(bits):
            break
        if bits[byte] & (0x80 >> (index % 8)):
            used.append(name)
    del unused
    return used


def verify_chain(
    chain: list[Certificate],
    roots: list[Certificate],
    *,
    host: str | None = None,
    when: datetime | None = None,
    require_client_auth: bool = False,
) -> ChainCheck:
    """Chain check: links, validity windows, CA flag, host name, and every signature.

    Each certificate's signature is verified with its issuer's public key, the
    installed root included, so a chain whose names line up but whose signature was
    made by another key fails here and the reason says which certificate and which
    algorithm.  An algorithm or curve this module does not implement is reported as
    unverifiable rather than accepted.
    """
    if not chain:
        return ChainCheck(False, "empty certificate chain")
    when = when or datetime.now(timezone.utc)
    # Roots by their whole subject, not by commonName: two roots can share a name, and a
    # chain signed by one of them was being checked against whichever was listed last.
    known = {_subject_key(cert.subject): cert for cert in roots}
    leaf = chain[0]
    if not leaf.valid_at(when):
        return ChainCheck(False, f"leaf certificate is outside its validity window ({leaf.not_after})")
    if require_client_auth and not leaf.common_name:
        return ChainCheck(False, "leaf certificate has no commonName")
    if host is not None and not leaf.matches_name(host):
        return ChainCheck(False, f"certificate names {leaf.san or [leaf.common_name]}, not {host!r}")
    # Walk up: each certificate must be signed by the next one, or by an installed root.
    current = leaf
    for _ in range(6):
        if current.issuer == current.subject:
            root = known.get(_subject_key(current.subject))
            if root is None:
                return ChainCheck(False, f"self-signed certificate {current.common_name!r} is not an installed root")
            if not root.may_sign_certificates:
                return ChainCheck(False, f"installed root {root.common_name!r} is not a CA certificate")
            reason = _signature_reason(current, root)
            if reason:
                return ChainCheck(False, reason)
            if not root.valid_at(when):
                return ChainCheck(False, f"root certificate {root.common_name!r} is expired")
            return ChainCheck(True)
        parent = next((c for c in chain[1:] if c.subject == current.issuer), None)
        if parent is None:
            parent = next((c for c in roots if c.subject == current.issuer), None)
            if parent is None:
                return ChainCheck(
                    False, f"issuer {current.issuer_common_name!r} of {current.common_name!r} is not installed"
                )
            if not parent.may_sign_certificates:
                return ChainCheck(False, f"issuer {parent.common_name!r} is not a CA certificate")
            reason = _signature_reason(current, parent)
            if reason:
                return ChainCheck(False, reason)
            if not parent.valid_at(when):
                return ChainCheck(False, f"issuer certificate {parent.common_name!r} is expired")
            return ChainCheck(True)
        if not parent.may_sign_certificates:
            # The parent came from the chain itself, so nobody vetted it: an end-entity
            # certificate with the right name was accepted as an issuer.
            return ChainCheck(False, f"issuer {parent.common_name!r} in the chain is not a CA certificate")
        if not parent.valid_at(when):
            return ChainCheck(False, f"issuer certificate {parent.common_name!r} is expired")
        reason = _signature_reason(current, parent)
        if reason:
            return ChainCheck(False, reason)
        current = parent
    return ChainCheck(False, "certificate chain is too long")
