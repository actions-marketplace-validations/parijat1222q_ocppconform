"""The signed run record: what a report proves, and what it does not.

A conformance run ends in files that somebody else reads: a vendor, a reviewer, a
laboratory. The report already says what was run and what happened; the record here says
that those files are the ones that run produced and that nobody has edited them since.

What a signature proves: these files came from this run and are unchanged. What it does
not prove: that the station conforms to anything, that the run is a certification, or who
signed it, unless the reader compares the key fingerprint with one they already hold. A
signature is integrity and provenance, not authority.

The record is deliberately not shaped like the OCA's Vendor Declaration of Conformance:
that document is generated and signed by the OCA's own tool after a laboratory run, and
an artefact that imitated it would invite someone to read a green run as a certificate.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from . import signing

#: What the record format is, so a later version can be recognised rather than guessed.
RECORD_VERSION = 1

#: The files a record covers, in the order their digests are taken.
SIGNED_SUFFIXES = ("json", "md", "html")

PROVES = (
    "the files listed here are the ones this run wrote, and none of them has changed since "
    "the signature was made"
)
DOES_NOT_PROVE = (
    "that the station conforms to OCPP, that this run is a certification, or who signed it: "
    "compare the key fingerprint with a key you already hold before treating the signature "
    "as a statement about a person or a company"
)


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _message(record: dict) -> bytes:
    """The bytes the signature covers: the record without its signature, in a fixed order."""
    body = {key: value for key, value in record.items() if key != "signature"}
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sign_run(out_dir: Path, stem: str, seed_hex: str, tool: dict, run: dict) -> Path:
    """Sign the report files in ``out_dir`` and write ``<stem>.sig.json`` beside them."""
    seed = signing.from_hex(seed_hex)
    public = signing.public_key(seed)
    files: dict[str, str] = {}
    for suffix in SIGNED_SUFFIXES:
        path = out_dir / f"{stem}.{suffix}"
        if path.exists():
            files[path.name] = _digest(path)
    if not files:
        raise FileNotFoundError(f"no report files named {stem}.* in {out_dir} to sign")
    record = {
        "record_version": RECORD_VERSION,
        "tool": tool,
        "run": run,
        "files": files,
        "key": {
            "algorithm": "Ed25519",
            "public_key": public.hex(),
            "fingerprint": signing.fingerprint(public),
        },
        "proves": PROVES,
        "does_not_prove": DOES_NOT_PROVE,
    }
    record["signature"] = signing.sign(seed, _message(record)).hex()
    path = out_dir / f"{stem}.sig.json"
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def sign_document(record: dict, seed_hex: str) -> dict:
    """Sign any JSON-shaped document the way a run record is signed.

    Same construction as :func:`sign_run`: the signature covers the document without its
    signature field, in a fixed order, and the document carries the public key so a reader
    needs nothing else to check it.
    """
    seed = signing.from_hex(seed_hex)
    public = signing.public_key(seed)
    signed = {key: value for key, value in record.items() if key not in ("signature", "key")}
    signed["key"] = {
        "algorithm": "Ed25519",
        "public_key": public.hex(),
        "fingerprint": signing.fingerprint(public),
    }
    signed["signature"] = signing.sign(seed, _message(signed)).hex()
    return signed


def verify_document(record: dict) -> list[str]:
    """Every reason a signed document does not hold. An empty list means it does."""
    if not record.get("signature"):
        return ["the document carries no signature"]
    problems: list[str] = []
    key = record.get("key") or {}
    try:
        public = signing.from_hex(str(key.get("public_key", "")))
    except ValueError:
        return ["the document does not carry a usable public key"]
    if key.get("fingerprint") and key["fingerprint"] != signing.fingerprint(public):
        problems.append("the key fingerprint in the document does not match the key it carries")
    try:
        signature = signing.from_hex(str(record["signature"]))
    except ValueError:
        return problems + ["the signature is not hexadecimal"]
    if not signing.verify(public, _message(record), signature):
        problems.append("the signature does not match the document it is attached to")
    return problems


def read_record(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def verify_record(record: dict, base_dir: Path) -> list[str]:
    """Every reason the record does not hold. An empty list means it does."""
    problems: list[str] = []
    if record.get("record_version") != RECORD_VERSION:
        problems.append(
            f"the record says version {record.get('record_version')!r}, and this tool reads "
            f"version {RECORD_VERSION}"
        )
    key = record.get("key") or {}
    try:
        public = signing.from_hex(str(key.get("public_key", "")))
    except ValueError:
        return problems + ["the record does not carry a usable public key"]
    if key.get("fingerprint") and key["fingerprint"] != signing.fingerprint(public):
        problems.append("the key fingerprint in the record does not match the key it carries")
    signature = record.get("signature")
    if not isinstance(signature, str):
        return problems + ["the record has no signature"]
    try:
        signature_bytes = signing.from_hex(signature)
    except ValueError:
        return problems + ["the signature is not hexadecimal"]
    if not signing.verify(public, _message(record), signature_bytes):
        problems.append("the signature does not match the record it is attached to")
    files = record.get("files") or {}
    if not files:
        problems.append("the record names no files")
    for name, expected in sorted(files.items()):
        path = base_dir / name
        if not path.exists():
            problems.append(f"{name} is named by the record and is not here")
        elif _digest(path) != expected:
            problems.append(f"{name} has changed since the record was signed")
    return problems


def verify_directory(out_dir: Path, stem: str = "suite") -> tuple[dict, list[str]]:
    """Verify ``<stem>.sig.json`` in a report directory. Returns (record, problems)."""
    path = out_dir / f"{stem}.sig.json"
    if not path.exists():
        return {}, [f"there is no {path.name} in {out_dir}"]
    record = read_record(path)
    return record, verify_record(record, out_dir)
