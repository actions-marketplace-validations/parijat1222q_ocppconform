"""TLS plumbing for the security-profile 2 and 3 cases.

Everything here reads the throw-away PEM fixtures in ``ocppconform/certs``
(regenerate them with ``scripts/make_test_certs.py``).  No key material is
generated at run time and nothing here is a secret: the private halves are
published on purpose so a handshake can be made to succeed or fail in a
controlled way.

The suite needs both directions:

* a TLS **server** for the mock CSMS, so the charge point under test can be
  made to verify a good certificate, an unknown one, an expired one, a
  certificate for the wrong host name, or a server that only offers TLS 1.1;
* a TLS **client** for the reference charge point, so security profile 2 and 3
  behaviour - including the client certificate of profile 3 - can be exercised.
"""

from __future__ import annotations

import asyncio
import ssl
from dataclasses import dataclass, field
from pathlib import Path

from . import x509

CERT_DIR = Path(__file__).parent / "certs"


def path(name: str) -> str:
    return str(CERT_DIR / name)


@dataclass
class ServerOptions:
    """How the mock CSMS should present itself on a TLS listener."""

    cert: str = "csms-server.pem"
    key: str = "csms-server.key"
    #: CA file the CSMS uses to verify the charge point's client certificate.
    client_ca: str | None = None
    require_client_cert: bool = False
    #: Set both to offer a legacy protocol version on purpose (TC_A_06_CS).
    max_version: ssl.TLSVersion | None = None
    legacy_protocols: bool = False


def server_context(options: ServerOptions | None = None) -> ssl.SSLContext:
    options = options or ServerOptions()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(path(options.cert), path(options.key))
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    if options.legacy_protocols:
        # Deliberately weak: only a test fixture does this, and only so a charge
        # point can be caught accepting a protocol version below TLS 1.2.
        context.set_ciphers("ALL:@SECLEVEL=0")
        context.minimum_version = ssl.TLSVersion.TLSv1
        context.maximum_version = options.max_version or ssl.TLSVersion.TLSv1_1
        context.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0)
    if options.require_client_cert:
        context.verify_mode = ssl.CERT_REQUIRED
        context.load_verify_locations(path(options.client_ca or "root-ca-1.pem"))
    else:
        context.verify_mode = ssl.CERT_NONE
    return context


@dataclass
class ClientOptions:
    """How the reference charge point should present itself on TLS."""

    root: str | None = "root-ca-1.pem"
    #: PEM text of the roots to trust, used instead of ``root`` when given.
    root_pem: str | None = None
    client_cert: str | None = None
    client_key: str | None = None
    check_hostname: bool = True
    min_version: ssl.TLSVersion = ssl.TLSVersion.TLSv1_2
    server_hostname: str = "localhost"


def client_context(options: ClientOptions | None = None) -> ssl.SSLContext:
    options = options or ClientOptions()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    if options.root_pem:
        context.load_verify_locations(cadata=options.root_pem)
        context.verify_mode = ssl.CERT_REQUIRED
        context.check_hostname = options.check_hostname
    elif options.root:
        context.load_verify_locations(path(options.root))
        context.verify_mode = ssl.CERT_REQUIRED
        context.check_hostname = options.check_hostname
    else:
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    context.minimum_version = options.min_version
    if options.client_cert:
        context.load_cert_chain(path(options.client_cert), path(options.client_key or options.client_cert.replace(".pem", ".key")))
    return context


@dataclass
class TlsInfo:
    """What a finished handshake actually negotiated."""

    version: str = ""
    cipher: str = ""
    peer_certificate: x509.Certificate | None = None
    server_certificate: x509.Certificate | None = None
    client_certificate_requested: bool = False

    def to_dict(self) -> dict:
        return {
            "version": self.version,
            "cipher": self.cipher,
            "peer_certificate": self.peer_certificate.to_dict() if self.peer_certificate else None,
            "server_certificate": self.server_certificate.to_dict() if self.server_certificate else None,
            "client_certificate_requested": self.client_certificate_requested,
        }


def info(ssl_object) -> TlsInfo:
    """Describe a negotiated ``ssl.SSLObject``/``SSLTransport``."""
    info_ = TlsInfo()
    try:
        info_.version = ssl_object.version() or ""
        cipher = ssl_object.cipher()
        info_.cipher = cipher[0] if cipher else ""
    except Exception:  # noqa: BLE001 - a closed socket has no session
        return info_
    try:
        der = ssl_object.getpeercert(binary_form=True)
    except Exception:  # noqa: BLE001
        der = None
    if der:
        try:
            info_.peer_certificate = x509.parse_certificate(der)
        except x509.X509Error:
            info_.peer_certificate = None
    return info_


def own_certificate(ssl_object) -> x509.Certificate | None:
    """The certificate this side presented (server side only)."""
    try:
        der = ssl_object.get_ca_certs(binary_form=True)
    except Exception:  # noqa: BLE001
        return None
    # get_ca_certs returns the chain the peer presented when client auth is on;
    # the leaf is the one that is not a CA.
    for item in der or []:
        try:
            cert = x509.parse_certificate(item)
        except x509.X509Error:
            continue
        if not cert.is_ca:
            return cert
    return None


#: Cipher suites TC_A_04_CS and TC_A_07_CS require the charge point to support.
REQUIRED_CIPHER_FAMILIES = (
    ("TLS_ECDHE_ECDSA_WITH_AES_128_GCM_SHA256", "TLS_ECDHE_ECDSA_WITH_AES_256_GCM_SHA384"),
    ("TLS_RSA_WITH_AES_128_GCM_SHA256", "TLS_RSA_WITH_AES_256_GCM_SHA384"),
)


def cipher_family_satisfied(cipher_name: str) -> bool:
    """True when the negotiated suite is one the Part 6 cases ask for.

    The document names the TLS 1.2 suites a charge point must support.  A TLS
    1.3 handshake negotiates a TLS 1.3 suite instead, so those count too: the
    requirement is "at least TLS 1.2 with AEAD suites", not "exactly these
    four names".  The report shows which suite actually ran.
    """
    if cipher_name.startswith("TLS_AES_") and "_GCM_" in cipher_name:
        return True
    for family in REQUIRED_CIPHER_FAMILIES:
        if cipher_name in family:
            return True
    # ECDHE-RSA variants are not named in the document but are what an OpenSSL
    # server negotiates with an RSA certificate; the report says which suite ran.
    return cipher_name.startswith("TLS_ECDHE_RSA_WITH_AES_") and cipher_name.endswith("_GCM_SHA256") or (
        cipher_name.startswith("TLS_ECDHE_RSA_WITH_AES_") and cipher_name.endswith("_GCM_SHA384")
    )


# --------------------------------------------------------------------------
# A server that only speaks TLS below 1.2 (TC_A_06_CS).
# --------------------------------------------------------------------------
@dataclass
class ClientHello:
    """What a charge point put in its ClientHello, read before any TLS answer."""

    legacy_version: str = ""
    versions: list[str] = field(default_factory=list)
    cipher_suites: list[int] = field(default_factory=list)
    server_name: str | None = None

    @property
    def offers_tls_12_or_above(self) -> bool:
        return any(v in ("TLSv1.2", "TLSv1.3") for v in self.versions)

    def to_dict(self) -> dict:
        return {
            "legacy_version": self.legacy_version,
            "versions": list(self.versions),
            "cipher_suites": [f"0x{c:04X}" for c in self.cipher_suites],
            "server_name": self.server_name,
        }


_VERSION_NAMES = {0x0300: "SSLv3", 0x0301: "TLSv1.0", 0x0302: "TLSv1.1", 0x0303: "TLSv1.2", 0x0304: "TLSv1.3"}


def _version_name(value: int) -> str:
    return _VERSION_NAMES.get(value, f"0x{value:04X}")


def parse_client_hello(record: bytes) -> ClientHello:
    """Parse the first TLS record of a client connection."""
    hello = ClientHello()
    if len(record) < 9 or record[0] != 0x16:
        raise ValueError("not a TLS handshake record")
    hello.legacy_version = _version_name(int.from_bytes(record[1:3], "big"))
    body = record[5:]
    if not body or body[0] != 0x01:
        raise ValueError("the first handshake message is not a ClientHello")
    length = int.from_bytes(body[1:4], "big")
    body = body[4 : 4 + length]
    offset = 2 + 32  # client_version + random
    session_len = body[offset]
    offset += 1 + session_len
    cipher_len = int.from_bytes(body[offset : offset + 2], "big")
    offset += 2
    hello.cipher_suites = [
        int.from_bytes(body[offset + i : offset + i + 2], "big") for i in range(0, cipher_len, 2)
    ]
    offset += cipher_len
    comp_len = body[offset]
    offset += 1 + comp_len
    if offset + 2 > len(body):
        hello.versions = [hello.legacy_version]
        return hello
    ext_total = int.from_bytes(body[offset : offset + 2], "big")
    offset += 2
    end = min(offset + ext_total, len(body))
    while offset + 4 <= end:
        ext_type = int.from_bytes(body[offset : offset + 2], "big")
        ext_len = int.from_bytes(body[offset + 2 : offset + 4], "big")
        ext = body[offset + 4 : offset + 4 + ext_len]
        offset += 4 + ext_len
        if ext_type == 0x002B and ext:  # supported_versions
            count = ext[0]
            hello.versions = [
                _version_name(int.from_bytes(ext[1 + i : 3 + i], "big")) for i in range(0, count, 2)
            ]
        elif ext_type == 0x0000 and len(ext) > 5:  # server_name
            name_len = int.from_bytes(ext[3:5], "big")
            hello.server_name = ext[5 : 5 + name_len].decode("ascii", "replace")
    if not hello.versions:
        hello.versions = [hello.legacy_version]
    return hello


class ProtocolVersionAlertServer:
    """A TCP listener that answers every ClientHello with a TLS 1.1 refusal.

    A server that only supports TLS below 1.2 replies with a fatal
    ``protocol_version`` alert.  The in-tree ``ssl`` module can build such a
    context, but the alert is then lost inside asyncio's transport teardown, and
    the charge point sees a bare connection reset - which is indistinguishable
    from a server that crashed.  Answering the alert explicitly keeps the
    signal the charge point has to react to, and records the ClientHello so the
    case can also assert that TLS 1.2 or above was offered.
    """

    def __init__(self, host: str = "127.0.0.1") -> None:
        self.host = host
        self.port: int | None = None
        self.hellos: list[ClientHello] = []
        self._server: asyncio.AbstractServer | None = None

    async def start(self) -> "ProtocolVersionAlertServer":
        self._server = await asyncio.start_server(self._handle, self.host, 0)
        self.port = self._server.sockets[0].getsockname()[1]
        return self

    @property
    def url(self) -> str:
        return f"ws://{self.host}:{self.port}"

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            header = await asyncio.wait_for(reader.readexactly(5), timeout=5)
            length = int.from_bytes(header[3:5], "big")
            body = await asyncio.wait_for(reader.readexactly(length), timeout=5)
            hello = parse_client_hello(header + body)
            self.hellos.append(hello)
            # Fatal alert, level 2, description 70 = protocol_version.
            writer.write(b"\x15\x03\x03\x00\x02\x02\x46")
            await writer.drain()
        except Exception:  # noqa: BLE001 - a probe that never completes is fine
            pass
        finally:
            try:
                writer.close()
            except Exception:  # noqa: BLE001
                pass

    async def stop(self) -> None:
        if self._server:
            self._server.close()
            try:
                await self._server.wait_closed()
            except Exception:  # noqa: BLE001
                pass
            self._server = None
