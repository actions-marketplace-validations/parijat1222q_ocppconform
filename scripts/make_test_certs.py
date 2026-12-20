#!/usr/bin/env python3
"""Regenerate the throw-away X.509 fixtures in ``src/ocppconform/certs``.

The suite itself never generates or signs anything: at run time it only *reads*
PEM files, so the shipped tool keeps its no-runtime-dependency promise.  This
script is the development-time generator, and it is the only place the
``cryptography`` package is needed.

    pip install cryptography
    python scripts/make_test_certs.py

Every key is a test key with a published private half.  Nothing here is a
secret and nothing here should ever be trusted for anything: the certificates
exist so a TLS handshake can succeed or fail in a controlled way.
"""

from __future__ import annotations

import datetime as dt
import shutil
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509.oid import NameOID

OUT = Path(__file__).resolve().parent.parent / "src" / "ocppconform" / "certs"

NOW = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)


def key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def write_key(name: str, private: rsa.RSAPrivateKey) -> None:
    pem = private.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    )
    (OUT / name).write_bytes(pem)


def write_cert(name: str, cert: x509.Certificate) -> None:
    (OUT / name).write_bytes(cert.public_bytes(serialization.Encoding.PEM))


def name(cn: str, org: str = "ocppconform test fixtures") -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn), x509.NameAttribute(NameOID.ORGANIZATION_NAME, org)])


def make_root(cn: str, serial: int) -> tuple[rsa.RSAPrivateKey, x509.Certificate]:
    private = key()
    subject = name(cn)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(private.public_key())
        .serial_number(serial)
        .not_valid_before(NOW - dt.timedelta(days=30))
        .not_valid_after(NOW + dt.timedelta(days=3650))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .sign(private, hashes.SHA256())
    )
    return private, cert


def make_leaf(
    cn: str,
    serial: int,
    issuer_key: rsa.RSAPrivateKey,
    issuer_cert: x509.Certificate,
    *,
    dns: list[str] | None = None,
    ips: list[str] | None = None,
    not_before: dt.datetime | None = None,
    not_after: dt.datetime | None = None,
    client: bool = False,
    private: rsa.RSAPrivateKey | None = None,
) -> tuple[rsa.RSAPrivateKey, x509.Certificate]:
    private = private or key()
    builder = (
        x509.CertificateBuilder()
        .subject_name(name(cn))
        .issuer_name(issuer_cert.subject)
        .public_key(private.public_key())
        .serial_number(serial)
        .not_valid_before(not_before or (NOW - dt.timedelta(days=30)))
        .not_valid_after(not_after or (NOW + dt.timedelta(days=3650)))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.ExtendedKeyUsage(
                [x509.oid.ExtendedKeyUsageOID.CLIENT_AUTH]
                if client
                else [x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]
            ),
            critical=False,
        )
    )
    if dns or ips:
        builder = builder.add_extension(
            x509.SubjectAlternativeName(
                [x509.DNSName(d) for d in (dns or [])] + [x509.IPAddress(__import__("ipaddress").ip_address(i)) for i in (ips or [])]
            ),
            critical=False,
        )
    return private, builder.sign(issuer_key, hashes.SHA256())


def make_csr(cn: str) -> tuple[rsa.RSAPrivateKey, x509.CertificateSigningRequest]:
    private = key()
    csr = (
        x509.CertificateSigningRequestBuilder()
        .subject_name(name(cn))
        .sign(private, hashes.SHA256())
    )
    return private, csr


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    # Nothing is deleted up front. The certs directory is not this script's alone: it also holds
    # the contract-cert-* and cp-v2g-csr fixtures, which another generator writes, so a glob over
    # *.pem here deleted them and left TC_M_30_CS failing with FileNotFoundError. Every file below
    # is written by name, which overwrites the previous copy; a fixture that is renamed or dropped
    # has to be removed by hand, and that is the price of not deleting someone else's files.

    ca1_key, ca1 = make_root("ocppconform Test Root CA 1", 1)
    ca2_key, ca2 = make_root("ocppconform Test Root CA 2", 2)
    write_key("root-ca-1.key", ca1_key)
    write_cert("root-ca-1.pem", ca1)
    write_key("root-ca-2.key", ca2_key)
    write_cert("root-ca-2.pem", ca2)

    # A CSMS certificate the charge point is configured to trust.
    k, c = make_leaf("localhost", 0x1001, ca1_key, ca1, dns=["localhost"], ips=["127.0.0.1"])
    write_key("csms-server.key", k)
    write_cert("csms-server.pem", c)

    # Signed by a root the charge point does not have: "unknown certificate".
    k, c = make_leaf("localhost", 0x1002, ca2_key, ca2, dns=["localhost"], ips=["127.0.0.1"])
    write_key("csms-server-unknown.key", k)
    write_cert("csms-server-unknown.pem", c)

    # Trusted root, but outside its validity window.
    k, c = make_leaf(
        "localhost",
        0x1003,
        ca1_key,
        ca1,
        dns=["localhost"],
        ips=["127.0.0.1"],
        not_before=NOW - dt.timedelta(days=800),
        not_after=NOW - dt.timedelta(days=400),
    )
    write_key("csms-server-expired.key", k)
    write_cert("csms-server-expired.pem", c)

    # Trusted root, valid dates, but a name that is not the CSMS host.
    k, c = make_leaf("not-the-csms.example", 0x1004, ca1_key, ca1, dns=["not-the-csms.example"])
    write_key("csms-server-wrongname.key", k)
    write_cert("csms-server-wrongname.pem", c)

    # Trusted root, but not valid yet: the validity window starts in the future.
    k, c = make_leaf(
        "localhost",
        0x1005,
        ca1_key,
        ca1,
        dns=["localhost"],
        ips=["127.0.0.1"],
        not_before=NOW + dt.timedelta(days=30),
        not_after=NOW + dt.timedelta(days=400),
    )
    write_key("csms-server-future.key", k)
    write_cert("csms-server-future.pem", c)

    # Trusted root, but a wildcard CommonName: it matches the host only if the station
    # accepts wildcards, which SecurityCtrlr.AllowCSMSTLSWildcards false forbids.
    k, c = make_leaf("*.localhost", 0x1006, ca1_key, ca1, dns=["*.localhost"])
    write_key("csms-server-wildcard.key", k)
    write_cert("csms-server-wildcard.pem", c)

    # The charge point's own client certificate for security profile 3.
    k, c = make_leaf("CP001", 0x2001, ca1_key, ca1, client=True)
    write_key("cp-client.key", k)
    write_cert("cp-client.pem", c)

    # A client certificate whose commonName is not the charging station serial number.
    k, c = make_leaf("SOME-OTHER-SERIAL", 0x2002, ca1_key, ca1, client=True)
    write_key("cp-client-wrongcn.key", k)
    write_cert("cp-client-wrongcn.pem", c)

    # A self-signed client certificate: not issued by the installed CSMS root.
    k = key()
    c = (
        x509.CertificateBuilder()
        .subject_name(name("CP001"))
        .issuer_name(name("CP001"))
        .public_key(k.public_key())
        .serial_number(0x2003)
        .not_valid_before(NOW - dt.timedelta(days=10))
        .not_valid_after(NOW + dt.timedelta(days=365))
        .sign(k, hashes.SHA256())
    )
    write_key("cp-client-selfsigned.key", k)
    write_cert("cp-client-selfsigned.pem", c)

    # The CSR the reference charge point sends in SignCertificateRequest, and
    # the certificate the mock CSMS returns for it in CertificateSignedRequest.
    csr_key, csr = make_csr("CP001")
    (OUT / "cp-renewal-csr.pem").write_bytes(csr.public_bytes(serialization.Encoding.PEM))
    write_key("cp-renewal-csr.key", csr_key)
    _, renewed = make_leaf("CP001", 0x3001, ca1_key, ca1, client=True, private=csr_key)
    write_cert("cp-renewed-cert.pem", renewed)
    _, renewed_unknown = make_leaf("CP001", 0x3002, ca2_key, ca2, client=True, private=csr_key)
    write_cert("cp-renewed-cert-unknown.pem", renewed_unknown)

    # Chain files as a CSMS would send them in CertificateSignedRequest.
    (OUT / "chain-valid.pem").write_bytes(
        (OUT / "cp-renewed-cert.pem").read_bytes() + (OUT / "root-ca-1.pem").read_bytes()
    )
    (OUT / "chain-unknown-root.pem").write_bytes(
        (OUT / "cp-renewed-cert-unknown.pem").read_bytes() + (OUT / "root-ca-2.pem").read_bytes()
    )
    # A chain whose leaf is fine but whose root is not installed: the leaf is
    # signed by CA2 while the station only trusts CA1.
    (OUT / "chain-untrusted.pem").write_bytes(
        (OUT / "cp-renewed-cert-unknown.pem").read_bytes() + (OUT / "root-ca-1.pem").read_bytes()
    )

    # An EC P-256 root and leaf, so the ECDSA path in x509.py has a real chain to check.
    ec_root_key = ec.generate_private_key(ec.SECP256R1())
    ec_root = (
        x509.CertificateBuilder()
        .subject_name(name("ocppconform Test EC Root CA"))
        .issuer_name(name("ocppconform Test EC Root CA"))
        .public_key(ec_root_key.public_key())
        .serial_number(0x4001)
        .not_valid_before(NOW - dt.timedelta(days=30))
        .not_valid_after(NOW + dt.timedelta(days=3650))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(ec_root_key, hashes.SHA256())
    )
    ec_leaf_key = ec.generate_private_key(ec.SECP256R1())
    ec_leaf = (
        x509.CertificateBuilder()
        .subject_name(name("CP001"))
        .issuer_name(ec_root.subject)
        .public_key(ec_leaf_key.public_key())
        .serial_number(0x4002)
        .not_valid_before(NOW - dt.timedelta(days=30))
        .not_valid_after(NOW + dt.timedelta(days=3650))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
        .sign(ec_root_key, hashes.SHA256())
    )
    write_key("ec-root.key", ec_root_key)
    write_cert("ec-root.pem", ec_root)
    write_key("ec-leaf.key", ec_leaf_key)
    write_cert("ec-leaf.pem", ec_leaf)
    (OUT / "chain-ec.pem").write_bytes(
        (OUT / "ec-leaf.pem").read_bytes() + (OUT / "ec-root.pem").read_bytes()
    )

    # A forged chain: the leaf names CA1 as its issuer, but CA2 signed it.  It links by
    # name and fails the signature check, which is the case x509.verify_chain must catch.
    forged = (
        x509.CertificateBuilder()
        .subject_name(name("CP001"))
        .issuer_name(ca1.subject)
        .public_key(csr_key.public_key())
        .serial_number(0x5001)
        .not_valid_before(NOW - dt.timedelta(days=30))
        .not_valid_after(NOW + dt.timedelta(days=3650))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
        .sign(ca2_key, hashes.SHA256())
    )
    write_cert("cp-renewed-cert-forged.pem", forged)
    (OUT / "chain-forged.pem").write_bytes(
        (OUT / "cp-renewed-cert-forged.pem").read_bytes() + (OUT / "root-ca-1.pem").read_bytes()
    )

    print(f"wrote {len(list(OUT.glob('*.pem')))} PEM files and {len(list(OUT.glob('*.key')))} keys to {OUT}")


if __name__ == "__main__":
    main()
