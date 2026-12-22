"""The signing key the reference station uses for its OCMF records.

The key is fixed and public, in the same sense as the certificates under ``tests/fixtures``:
it exists so the reference station can sign a record the suite then verifies end to end.
It must never be used for anything else, and no product should copy it.
"""

from __future__ import annotations

import base64
import json

from . import ocmf, x509

#: The private scalar, generated with `openssl genpkey -algorithm EC -pkeyopt
#: ec_paramgen_curve:P-256` for this suite. A test key: it protects nothing.
PRIVATE_SCALAR = 0x29D0CA11F9DE3C5530F01DE8EAD4FFC737E71304AD420000F343E4F93CF96DCB

#: The SubjectPublicKeyInfo DER that goes in the message's `publicKey` field.
PUBLIC_KEY_DER = bytes.fromhex(
    "3059301306072a8648ce3d020106082a8648ce3d030107034200"
    "04c6ef48f12a5d5e0931d17660916ca4259dee032013492ad9643e5bcb8dbc9a"
    "a3c98b4a6393d1ea01866cf7f87a272e79e0bb197e61b7e5faddf21b36c25562"
    "30"
)


def public_key_b64() -> str:
    """The public key as the base64 the OCPP field carries."""
    return base64.b64encode(PUBLIC_KEY_DER).decode()


def record(reading: str, *, timestamp: str, station: str, transaction: str = "1") -> str:
    """A signed OCMF record carrying one reading, in the form the specification defines."""
    payload = {
        "FV": "1.0",
        "GI": station,
        "GS": station,
        "GV": "ocppconform",
        "PG": "1-1",
        "MV": "ocppconform",
        "MMV": "reference",
        "MS": station,
        "RD": [
            {
                "TM": timestamp,
                "TX": transaction,
                "RV": reading,
                "RI": "1.1.0",
                "RU": "Wh",
                "RT": "AC",
                "ST": "G",
            }
        ],
    }
    # The signature covers the payload section as it is sent, so it is serialised once here
    # and the same bytes are both signed and transmitted.
    payload_text = json.dumps(payload, separators=(",", ":"))
    signature = ocmf.sign(payload_text.encode("utf-8"), PRIVATE_SCALAR)
    section = {
        "SA": ocmf.DEFAULT_ALGORITHM,
        "SE": "hex",
        "SM": "application/x-der",
        "SD": signature.hex(),
    }
    return f"OCMF|{payload_text}|{json.dumps(section, separators=(',', ':'))}"


def check_key() -> None:
    """Fail loudly at import time if the key material does not belong together."""
    curve, point = x509._ec_public_point(PUBLIC_KEY_DER)
    if curve != x509.OID_EC_P256:
        raise RuntimeError(f"the station key is on {curve}, not P-256")
    derived = x509._point_mul(
        PRIVATE_SCALAR, x509._P256["g"], x509._P256["p"], x509._P256["a"]
    )
    if derived != point:
        raise RuntimeError("the station key's public half does not match its private scalar")


check_key()
