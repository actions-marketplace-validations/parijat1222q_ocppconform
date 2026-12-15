#!/usr/bin/env python3
"""Generate the plug-and-charge fixtures in ``src/ocppconform/certs``.

Separate from ``make_test_certs.py`` on purpose: that script regenerates every
fixture, and this one must not disturb certificates the TLS cases depend on.

    pip install cryptography
    python3 scripts/make_contract_certs.py

Like the other fixtures these are throw-away test certificates with published
keys. Nothing here is a secret, and none of it should be trusted for anything.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

OUT = Path(__file__).resolve().parent.parent / "src" / "ocppconform" / "certs"

NOW = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
#: The fixtures that are meant to be usable carry a window wide enough that the
#: suite does not go red on a calendar date: a test certificate that expires
#: turns a passing case into a failing one for no reason of the station's.
WIDE_FROM = dt.datetime(2020, 1, 1, tzinfo=dt.timezone.utc)
WIDE_TO = dt.datetime(2050, 1, 1, tzinfo=dt.timezone.utc)
EMAID = "DE-8AC-1234567"
OTHER_EMAID = "NL-TNM-7654321"
#: The SECC id the reference station reports in ISO15118Ctrlr.SeccId, and the
#: common name of the certificate signing request it sends for a V2G certificate.
SECC_ID = "NL-SECC-0001"


def _key():
    return ec.generate_private_key(ec.SECP256R1())


def _write(name: str, key, cert) -> None:
    (OUT / f"{name}.key").write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    (OUT / f"{name}.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))


def _root(name: str, common_name: str):
    key = _key()
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(WIDE_FROM)
        .not_valid_after(WIDE_TO)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    _write(name, key, cert)
    return key, cert


def _contract(name: str, emaid: str, issuer_key, issuer_cert, *, not_before, not_after):
    key = _key()
    cert = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, emaid)]))
        .issuer_name(issuer_cert.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(not_before)
        .not_valid_after(not_after)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName(emaid)]), critical=False
        )
        .sign(issuer_key, hashes.SHA256())
    )
    _write(name, key, cert)
    return key, cert


def _csr(name: str, common_name: str) -> None:
    """A certificate signing request the station sends when it asks for a V2G certificate.

    ISO 15118 wants an elliptic curve key and, when the station has one, the SECC id
    in the common name, so the fixture is generated that way rather than assembled
    by hand.
    """
    key = _key()
    csr = (
        x509.CertificateSigningRequestBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)]))
        .sign(key, hashes.SHA256())
    )
    (OUT / f"{name}.key").write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    (OUT / f"{name}.pem").write_bytes(csr.public_bytes(serialization.Encoding.PEM))


def main() -> int:
    mo_key, mo_cert = _root("mo-root", "MO Root CA")
    other_key, other_cert = _root("mo-root-other", "Other MO Root CA")

    _contract(
        "contract-cert-valid",
        EMAID,
        mo_key,
        mo_cert,
        not_before=WIDE_FROM,
        not_after=WIDE_TO,
    )
    _contract(
        "contract-cert-expired",
        EMAID,
        mo_key,
        mo_cert,
        not_before=NOW - dt.timedelta(days=400),
        not_after=NOW - dt.timedelta(days=10),
    )
    _contract(
        "contract-cert-unknown-root",
        EMAID,
        other_key,
        other_cert,
        not_before=WIDE_FROM,
        not_after=WIDE_TO,
    )
    _contract(
        "contract-cert-other-emaid",
        OTHER_EMAID,
        mo_key,
        mo_cert,
        not_before=WIDE_FROM,
        not_after=WIDE_TO,
    )
    _csr("cp-v2g-csr", SECC_ID)
    print(f"wrote contract certificate fixtures to {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
