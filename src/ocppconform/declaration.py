"""A product-family declaration: what one tested product can say about its siblings.

OCA's procedure lets a vendor add a family member by validating a Vendor Declaration of
Conformance: one representative product is tested in full, and the others are covered by a
document rather than by their own run (Test Procedure v3.2.1 sections 7.4 and 8.4). The
OCA's own document is generated and signed by its tool. This module builds the same kind of
statement from a run this suite made, and refuses to look like more than it is:

- it is named a product family declaration, never a Vendor Declaration of Conformance;
- it carries, in the same words in the JSON and the Markdown, what it cannot say;
- it refuses to be built at all when the run it rests on would not support it.

The refusals are the point. A declaration that quietly described a red run, or a run against
a different capability declaration than the one presented, would be worse than no document.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from . import signing, signoff

#: What this document cannot say. The same sentences go into the JSON and the Markdown, so a
#: reader of either gets the same limits, and a test asserts both carry them.
CANNOT_SAY = (
    "This is not an OCA Vendor Declaration of Conformance, it carries no OCA signature, and no "
    "laboratory has seen it.",
    "It contains no performance measurement. The six performance parameters are excluded from a "
    "vendor declaration and are measured by a laboratory on the representative product.",
    "It does not certify any product. It is not evidence that a family member which was not "
    "tested conforms to OCPP, and it does not replace a laboratory run.",
    "The representative product was tested by this suite against the cases the capability "
    "declaration selects, on one machine, in one run, on the date recorded below.",
)


class DeclarationRefused(RuntimeError):
    """The run does not support a declaration. The message says which condition failed."""


def load_family(path: Path) -> dict:
    """Read the family file: the members, and which one was tested."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise DeclarationRefused(f"the family file {path} does not exist") from None
    except ValueError as exc:
        raise DeclarationRefused(f"the family file {path} is not valid JSON: {exc}") from None
    family = str(data.get("family") or "").strip()
    representative = str(data.get("representative") or "").strip()
    members = data.get("members") or []
    if not family:
        raise DeclarationRefused(f"the family file {path} names no family")
    if not isinstance(members, list) or not members:
        raise DeclarationRefused(f"the family file {path} lists no members")
    cleaned = []
    for member in members:
        if not isinstance(member, dict) or not str(member.get("model") or "").strip():
            raise DeclarationRefused(f"the family file {path} has a member without a model")
        cleaned.append(
            {
                "model": str(member["model"]).strip(),
                "firmware_version": (str(member["firmware_version"]).strip() if member.get("firmware_version") else None),
            }
        )
    if not representative:
        raise DeclarationRefused(
            f"the family file {path} does not say which member is the representative one that was tested"
        )
    if representative not in [member["model"] for member in cleaned]:
        raise DeclarationRefused(
            f"the representative {representative!r} is not one of the members listed in {path}; "
            "name the tested product as a member and mark it as the representative"
        )
    return {"family": family, "representative": representative, "members": cleaned}


def _digest(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _commit() -> str:
    """The commit this suite was built from, when it is a checkout, and the truth when it is not."""
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(Path(__file__).resolve().parents[2]),
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown (not built from a git checkout)"
    if completed.returncode != 0 or not completed.stdout.strip():
        return "unknown (not built from a git checkout)"
    return completed.stdout.strip()


def build(
    report_dir: Path,
    family_path: Path,
    *,
    stem: str = "suite",
    pics_path: Path | None = None,
    seed_hex: str | None = None,
) -> dict:
    """Build the declaration, or raise DeclarationRefused saying which condition failed."""
    report_dir = Path(report_dir)
    suite_path = report_dir / f"{stem}.json"
    if not suite_path.exists():
        raise DeclarationRefused(f"there is no {suite_path.name} in {report_dir} to declare")
    suite = json.loads(suite_path.read_text(encoding="utf-8"))
    summary = suite.get("summary") or {}
    failed = int(summary.get("failed") or 0)
    errors = int(summary.get("errors") or 0)
    if failed or errors:
        raise DeclarationRefused(
            f"the run has {failed} failing and {errors} error case(s); a declaration covers a run "
            "where every case passed, so this run cannot support one"
        )

    family = load_family(family_path)

    run_declaration = suite.get("declaration") or {}
    report_pics_digest = str(run_declaration.get("sha256") or "")
    if pics_path is not None:
        wanted = _digest(Path(pics_path))
        if not report_pics_digest:
            raise DeclarationRefused(
                f"the run was not scoped to a capability declaration, so there is no digest to match "
                f"against {Path(pics_path).name}; run with --pics before declaring a family"
            )
        if wanted != report_pics_digest:
            raise DeclarationRefused(
                f"the capability declaration {Path(pics_path).name} has digest {wanted[:16]}..., and the "
                f"run used {report_pics_digest[:16]}...; a declaration has to rest on the declaration the "
                "run was actually scoped to"
            )

    signed = (report_dir / f"{stem}.sig.json").exists()
    if seed_hex and not signed:
        raise DeclarationRefused(
            f"you asked to sign the declaration, but {report_dir} has no {stem}.sig.json: sign the "
            "report first (run --sign-key), so the declaration rests on a report somebody can check"
        )

    record = {
        "declaration_version": 1,
        "kind": "product family declaration",
        "family": family["family"],
        "representative": next(
            member for member in family["members"] if member["model"] == family["representative"]
        ),
        "members": family["members"],
        "built_from": {
            "tool": {
                "name": "ocppconform",
                "version": (suite.get("suite") or {}).get("version"),
                "commit": _commit(),
            },
            "protocol": (suite.get("suite") or {}).get("ocpp_version"),
            "part6_document": (suite.get("suite") or {}).get("part6_document"),
            "schemas": {
                "note": "the schemas bundled with this suite for that protocol version",
                "ocpp_version": (suite.get("suite") or {}).get("ocpp_version"),
            },
            "pics": {
                "name": Path(run_declaration.get("path") or pics_path or "").name or None,
                "sha256": report_pics_digest or None,
            },
            "report": {
                "name": suite_path.name,
                "sha256": _digest(suite_path),
                "signed": signed,
            },
            "run": {
                "started_at": (suite.get("run") or {}).get("started_at"),
                "finished_at": (suite.get("run") or {}).get("finished_at"),
                "target": (suite.get("run") or {}).get("target"),
                "mode": (suite.get("run") or {}).get("mode"),
            },
            "cases": {
                "total": summary.get("total"),
                "passed": summary.get("passed"),
                "failed": failed,
                "errors": errors,
                "skipped": summary.get("skipped"),
            },
        },
        "cannot_say": list(CANNOT_SAY),
    }
    if signed:
        run_record = json.loads((report_dir / f"{stem}.sig.json").read_text(encoding="utf-8"))
        record["built_from"]["report"]["signature_fingerprint"] = (run_record.get("key") or {}).get("fingerprint")
    if seed_hex:
        record = signoff.sign_document(record, seed_hex)
    return record


def render_markdown(record: dict) -> str:
    """The same declaration as a document a person reads."""
    built = record["built_from"]
    lines: list[str] = []
    lines.append(f"# Product family declaration: {record['family']}")
    lines.append("")
    lines.append(
        f"Representative product tested: **{record['representative']['model']}**"
        + (
            f", firmware {record['representative']['firmware_version']}"
            if record["representative"].get("firmware_version")
            else ""
        )
    )
    lines.append("")
    lines.append("| Family member | Firmware | Tested in this run |")
    lines.append("| --- | --- | --- |")
    for member in record["members"]:
        tested = "yes, as the representative" if member["model"] == record["representative"]["model"] else "no"
        lines.append(f"| {member['model']} | {member.get('firmware_version') or '-'} | {tested} |")
    lines.append("")
    lines.append("## What this declaration rests on")
    lines.append("")
    lines.append(f"- Tool: {built['tool']['name']} {built['tool']['version']}, commit `{built['tool']['commit']}`")
    lines.append(f"- Protocol: OCPP {built['protocol']}, {built['part6_document']}")
    lines.append(f"- Schemas: {built['schemas']['note']}")
    lines.append(f"- Capability declaration: `{built['pics']['name'] or 'none'}`, SHA-256 `{built['pics']['sha256'] or 'unknown'}`")
    lines.append(
        f"- Report: `{built['report']['name']}`, SHA-256 `{built['report']['sha256']}`"
        + (
            f", signed with key `{built['report'].get('signature_fingerprint')}`"
            if built["report"].get("signature_fingerprint")
            else ", unsigned"
        )
    )
    cases = built["cases"]
    lines.append(
        f"- Run: {built['run']['started_at']} to {built['run']['finished_at']}, {built['run']['mode']} mode, "
        f"{cases['passed']} of {cases['total']} cases passed, {cases['skipped']} skipped, "
        f"{cases['failed']} failed, {cases['errors']} errors"
    )
    lines.append("")
    lines.append("## What this declaration cannot say")
    lines.append("")
    for statement in record["cannot_say"]:
        lines.append(f"- {statement}")
    lines.append("")
    if record.get("signature"):
        lines.append(
            f"Signed with Ed25519 key `{record['key']['fingerprint']}`: it proves this document is the one "
            "that was built from that report and has not been edited, and nothing more."
        )
        lines.append("")
    return "\n".join(lines)


def write(record: dict, out_dir: Path, stem: str = "suite") -> list[Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"{stem}-declaration.json"
    md_path = out_dir / f"{stem}-declaration.md"
    json_path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown(record), encoding="utf-8")
    return [json_path, md_path]
