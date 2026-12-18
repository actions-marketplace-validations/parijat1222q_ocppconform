"""Ed25519 signatures for the report, in pure Python.

The suite has no runtime dependencies on purpose, and a report signature is only useful
if the person checking it needs nothing but the report: a shared secret would make the
signature worthless to a laboratory that does not hold it. So Ed25519 is implemented
here, following RFC 8032 section 5, and pinned against the RFC's own test vectors in
tests/test_signing.py. It is not a general-purpose crypto library: it signs, it verifies,
and it does nothing else.

What a signature from this module proves: the report it covers came from this run and has
not been edited since. What it does not prove: that the station conforms to anything. A
green run is a test result, and a signature on it is still a test result.
"""

from __future__ import annotations

import hashlib
import os

#: The curve's prime, its group order, and the twisted Edwards parameter.
_Q = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _Q - 2, _Q) % _Q
_I = pow(2, (_Q - 1) // 4, _Q)


def _sha512(data: bytes) -> bytes:
    return hashlib.sha512(data).digest()


def _recover_x(y: int) -> int:
    xx = (y * y - 1) * pow(_D * y * y + 1, _Q - 2, _Q)
    x = pow(xx, (_Q + 3) // 8, _Q)
    if (x * x - xx) % _Q != 0:
        x = (x * _I) % _Q
    if x % 2 != 0:
        x = _Q - x
    return x


_BY = 4 * pow(5, _Q - 2, _Q) % _Q
_BX = _recover_x(_BY)
#: The base point, in extended coordinates (x, y, z, t).
_B = (_BX % _Q, _BY % _Q, 1, (_BX * _BY) % _Q)


def _add(p, q):
    """Add two points in extended coordinates (RFC 8032 section 5.1.4)."""
    a = (p[1] - p[0]) * (q[1] - q[0]) % _Q
    b = (p[1] + p[0]) * (q[1] + q[0]) % _Q
    c = 2 * p[3] * q[3] * _D % _Q
    d = 2 * p[2] * q[2] % _Q
    e, f, g, h = b - a, d - c, d + c, b + a
    return (e * f % _Q, g * h % _Q, f * g % _Q, e * h % _Q)


def _double(p):
    a = p[0] * p[0] % _Q
    b = p[1] * p[1] % _Q
    c = 2 * p[2] * p[2] % _Q
    h = a + b
    e = h - (p[0] + p[1]) * (p[0] + p[1]) % _Q
    g = a - b
    f = c + g
    return (e * f % _Q, g * h % _Q, f * g % _Q, e * h % _Q)


def _multiply(point, scalar: int):
    result = (0, 1, 1, 0)
    addend = point
    while scalar > 0:
        if scalar & 1:
            result = _add(result, addend)
        addend = _double(addend)
        scalar >>= 1
    return result


def _encode(point) -> bytes:
    x, y, z, _t = point
    z_inv = pow(z, _Q - 2, _Q)
    x = x * z_inv % _Q
    y = y * z_inv % _Q
    return int.to_bytes(y | ((x & 1) << 255), 32, "little")


def _decode(data: bytes):
    if len(data) != 32:
        raise ValueError("an Ed25519 point is 32 bytes")
    value = int.from_bytes(data, "little")
    y = value & ((1 << 255) - 1)
    sign = value >> 255
    if y >= _Q:
        raise ValueError("not a point on the curve")
    x = _recover_x(y)
    if x & 1 != sign:
        x = _Q - x
    return (x, y, 1, x * y % _Q)


def _expand(seed: bytes):
    """The scalar and the per-signature prefix from a 32-byte seed (RFC 8032 5.1.5)."""
    if len(seed) != 32:
        raise ValueError("an Ed25519 private key is a 32-byte seed")
    digest = _sha512(seed)
    scalar = 2**254 + sum(2**i * _bit(digest, i) for i in range(3, 254))
    return scalar, digest[32:]


def _bit(digest: bytes, index: int) -> int:
    return (digest[index // 8] >> (index % 8)) & 1


def public_key(seed: bytes) -> bytes:
    """The 32-byte public key for a 32-byte private seed."""
    scalar, _prefix = _expand(seed)
    return _encode(_multiply(_B, scalar))


def sign(seed: bytes, message: bytes) -> bytes:
    """The 64-byte signature of ``message`` under ``seed``."""
    scalar, prefix = _expand(seed)
    public = _encode(_multiply(_B, scalar))
    r = int.from_bytes(_sha512(prefix + message), "little") % _L
    encoded_r = _encode(_multiply(_B, r))
    h = int.from_bytes(_sha512(encoded_r + public + message), "little") % _L
    s = (r + h * scalar) % _L
    return encoded_r + int.to_bytes(s, 32, "little")


def verify(public: bytes, message: bytes, signature: bytes) -> bool:
    """True when ``signature`` is this key's signature of ``message``."""
    if len(signature) != 64 or len(public) != 32:
        return False
    try:
        a = _decode(public)
        r = _decode(signature[:32])
    except ValueError:
        return False
    s = int.from_bytes(signature[32:], "little")
    if s >= _L:
        return False
    h = int.from_bytes(_sha512(signature[:32] + public + message), "little") % _L
    # S * B == R + H(R, A, m) * A
    return _encode(_multiply(_B, s)) == _encode(_add(r, _multiply(a, h)))


def new_seed() -> bytes:
    """A fresh private seed from the operating system's random source."""
    return os.urandom(32)


def fingerprint(public: bytes) -> str:
    """A short name for a key, so a report says which key signed it."""
    return hashlib.sha256(public).hexdigest()[:16]


def key_pair(seed: bytes | None = None) -> dict:
    """A private seed and its public key, as the two values a key file holds."""
    seed = seed if seed is not None else new_seed()
    return {"private": seed.hex(), "public": public_key(seed).hex()}


def from_hex(text: str) -> bytes:
    return bytes.fromhex(text.strip())
