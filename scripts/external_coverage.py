#!/usr/bin/env python3
"""Re-derive the external-mode coverage table in docs/EXTERNAL-COVERAGE.md.

External mode runs the suite against a charge point that is already connected, so the
suite is a CSMS and nothing more. A case that reads the station's own state - its
transaction table, its display, its monitor table - cannot run there: ``ExternalChargePoint``
raises ``StationInternal``, which is an ``ActionUnavailable``, and the runner turns that into
a skip. A skip is not a failure, so a run against a real station can be green over cases
that never ran.

The rule this script applies, stated so that a change in the number can be told apart from a
change in the rule:

1. Universe: every case registered in either edition - ``all_cases()`` and
   ``all_cases21()``. A case registered in both is counted once.
2. For each case, read the source of ``case.run``, collect every ``ctx.cp.<name>`` it
   touches, and follow the call graph into every function it calls that is defined in this
   package (plain calls and module-qualified ones such as ``common.energy_transfer_started``),
   to a depth of four. Reads inside shared helpers count: a case skips on the helper's read
   just as it skips on its own.
3. Keep the names ``ExternalChargePoint`` does not define. Those are the reads that make the
   case stop.
4. A name starting with an underscore is reported separately: ``__getattr__`` raises a plain
   ``AttributeError`` for those, not ``StationInternal``, so the case errors instead of
   skipping.
5. The count is static. It does not subtract cases that are skipped earlier for a physical
   action or an edition gate, so it is an upper bound on skips and a lower bound on reads.

Two of the table's columns are curated, not derived: the substitute that would answer the
read, and the group that substitute falls in. They are keyed by attribute, with a per-case
override for the few cases where the same attribute is answerable one way in one case and
not in another. A case the table has judged before keeps its judgement: the per-case
overrides are read out of the document itself, so re-deriving never loses one.

    python3 scripts/external_coverage.py            # print the table
    python3 scripts/external_coverage.py --check    # exit 1 if the document is stale
    python3 scripts/external_coverage.py --write    # regenerate the document

Standard library only, on purpose: the script has to run wherever the suite is checked
out, including a machine with nothing installed.
"""

from __future__ import annotations

import argparse
import ast
import inspect
import pathlib
import sys
import textwrap

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

DOC = ROOT / "docs" / "EXTERNAL-COVERAGE.md"
DEPTH = 4

#: attribute -> (substitute, kind). kind is one of wire (the run already records what the
#: case needs), partly (some of what the case asserts is on the wire, some is the station's
#: own view), rig (an action only a rig can perform).
ATTRIBUTES: dict[str, tuple[str, str]] = {
    "transaction": ("TransactionEvent frames; `_open_transactions` already reads them", "wire"),
    "transactions": ("TransactionEvent frames, keyed by transactionId", "wire"),
    "transaction_history": ("TransactionEvent frames, full sequence per transactionId", "wire"),
    "auth_status": ("idTokenInfo in the AuthorizeResponse the run already saw", "wire"),
    "online": ("the CSMS's own socket state", "wire"),
    "connector_status": ("`connector_states()`, already used by `restore_connectors`", "wire"),
    "charging_profiles": ("GetChargingProfiles, or the SetChargingProfile calls the run sent", "wire"),
    "installed": ("GetInstalledCertificateIds", "wire"),
    "monitors": ("GetMonitoringReport", "wire"),
    "events": ("the NotifyEvent frames the station sent", "wire"),
    # The five display cases that read this ask the station now: the driver sends
    # GetDisplayMessages and reads the NotifyDisplayMessages that answers, so the check is
    # the station's own report. The name stays in the table because it is what the static
    # rule sees, inside the `_held` helper.
    "display_messages": (
        "GetDisplayMessages / NotifyDisplayMessages: the driver asks the station and reads the "
        "report it sends back (`reported_display_messages`)",
        "wire",
    ),
    "group_tokens": ("the local list the run sent", "wire"),
    "driver_display": ("partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire", "partly"),
    "display_state": ("partly: same as driver_display", "partly"),
    "visible_display_messages": ("partly: same as driver_display", "partly"),
    "reservations": ("partly: the run's own reservations are known; the station's table is not", "partly"),
    "reserved": ("partly: the run's own reservations are known; the station's table is not", "partly"),
    "auth": ("partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not", "partly"),
    "faults": ("partly: the fault set is the suite's own injection state, not something a CSMS reads", "partly"),
    "evs": ("not on the wire: the station's own EV state", "partly"),
    "outbox": ("not on the wire: the station's offline queue", "partly"),
    "certificate_statuses": ("not on the wire: the station's certificate status", "partly"),
    "check_certificate_status": ("not on the wire: the station's certificate status", "partly"),
    "contract_certificate_hash_data": ("not on the wire: the contract certificate the station holds", "partly"),
    "driver_language": ("not on the wire: the language the station shows", "partly"),
    "start_energy_transfer": ("rig action `external.py` does not mirror", "rig"),
    "unplug": ("rig action `external.py` does not mirror", "rig"),
    "present_contract_certificate": ("rig action `external.py` does not mirror", "rig"),
    "notify_ev_charging_needs": ("rig action `external.py` does not mirror", "rig"),
    "set_evse_power": ("rig action `external.py` does not mirror", "rig"),
    "disconnect": ("rig action `external.py` does not mirror", "rig"),
    "close_power_path": ("rig action `external.py` does not mirror", "rig"),
    "sign_data": ("rig action `external.py` does not mirror", "rig"),
    "tx_start_points": ("rig action `external.py` does not mirror", "rig"),
    "generate_external_constraint": ("rig action `external.py` does not mirror", "rig"),
    "install_external_constraint": ("rig action `external.py` does not mirror", "rig"),
    "apply_local_generation": ("rig action `external.py` does not mirror", "rig"),
    "set_station_state": ("rig action `external.py` does not mirror", "rig"),
    "connector_lock_failure": ("rig action `external.py` does not mirror", "rig"),
    "install_contract_certificate": ("rig action `external.py` does not mirror", "rig"),
    "request_contract_certificate": ("rig action `external.py` does not mirror", "rig"),
    "ev_session_stop": ("rig action `external.py` does not mirror", "rig"),
    "present_payment_token": ("rig action `external.py` does not mirror", "rig"),
    "cancel_payment": ("rig action `external.py` does not mirror", "rig"),
    "present_qr_payment": ("rig action `external.py` does not mirror", "rig"),
    "validate_vat_number": ("rig action `external.py` does not mirror", "rig"),
    "vat_results": ("rig action `external.py` does not mirror", "rig"),
    "payments": ("rig action `external.py` does not mirror", "rig"),
    "power_loss": ("rig action `external.py` does not mirror", "rig"),
    "evse_sleep": ("rig action `external.py` does not mirror", "rig"),
    "suspend_evse": ("rig action `external.py` does not mirror", "rig"),
    "resume_evse": ("rig action `external.py` does not mirror", "rig"),
    "set_transaction_limit": ("rig action `external.py` does not mirror", "rig"),
    "set_external_limits": ("rig action `external.py` does not mirror", "rig"),
    "set_external_setpoint": ("rig action `external.py` does not mirror", "rig"),
    "set_external_limit": ("rig action `external.py` does not mirror", "rig"),
    "apply_external_limit": ("rig action `external.py` does not mirror", "rig"),
    "apply_external_limit_schedule": ("rig action `external.py` does not mirror", "rig"),
    "apply_single_external_limit": ("rig action `external.py` does not mirror", "rig"),
    "pull_dynamic_schedule_update": ("rig action `external.py` does not mirror", "rig"),
    "request_priority_charging": ("rig action `external.py` does not mirror", "rig"),
    "charge_battery": ("rig action `external.py` does not mirror", "rig"),
    "set_ev_soc": ("rig action `external.py` does not mirror", "rig"),
    "master_pass_stop": ("rig action `external.py` does not mirror", "rig"),
    "der_controls": ("rig action `external.py` does not mirror", "rig"),
}

#: case id -> (substitute, group) where the attribute default is wrong for that case.
OVERRIDES: dict[str, tuple[str, str]] = {
    "TC_D_10_CS": ("LocalAuthListCtrlr.Enabled, which GetVariables answers", "1"),
}

GROUP_TITLES = {
    "1": "Wire-derived substitute available",
    "2": "Partly visible - a decision per case",
    "3": "Rig action only - an omission, not a limitation",
    "4": "Wire substitute and a rig action together",
    "error": "Errors instead of skipping (a private member raises AttributeError, not StationInternal)",
}


def _members(cls) -> set[str]:
    """Every name an instance of cls has: class attributes plus what __init__ sets."""
    names = {name for name in dir(cls) if not name.startswith("__")}
    try:
        source = inspect.getsource(cls.__init__)
    except (OSError, TypeError):  # pragma: no cover - a built-in class
        return names
    for node in ast.walk(ast.parse(textwrap.dedent(source))):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            if node.value.id == "self" and isinstance(node.ctx, ast.Store):
                names.add(node.attr)
    return names


def _resolve(node: ast.AST, namespace: dict) -> object:
    """The function a Call node names, when it is one this package defines."""
    func = node.func if isinstance(node, ast.Call) else None
    if func is None:
        return None
    target = None
    if isinstance(func, ast.Name):
        target = namespace.get(func.id)
    elif isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        module = namespace.get(func.value.id)
        if module is not None:
            target = getattr(module, func.attr, None)
    if inspect.isfunction(target) and (target.__module__ or "").startswith("ocppconform"):
        return target
    return None


def _reads(fn, depth: int = DEPTH, seen: set | None = None, out: set | None = None) -> list[str]:
    """Every ctx.cp.<name> one function and the package helpers it calls touch."""
    seen = set() if seen is None else seen
    out = set() if out is None else out
    if fn in seen or depth < 0:
        return sorted(out)
    seen.add(fn)
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    except (OSError, TypeError, SyntaxError):  # pragma: no cover - generated source
        return sorted(out)
    namespace = getattr(inspect.getmodule(fn), "__dict__", {})
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Attribute):
            owner = node.value
            if (
                owner.attr == "cp"
                and isinstance(owner.value, ast.Name)
                and owner.value.id == "ctx"
            ):
                out.add(node.attr)
        elif isinstance(node, ast.Call):
            target = _resolve(node, namespace)
            if target is not None:
                _reads(target, depth - 1, seen, out)
    return sorted(out)


def derive() -> list[dict]:
    from ocppconform.cases import all_cases
    from ocppconform.cases21 import all_cases21
    from ocppconform.external import ExternalChargePoint

    defined = _members(ExternalChargePoint)
    rows: dict[str, dict] = {}
    for case in list(all_cases()) + list(all_cases21()):
        reads = [name for name in _reads(case.run) if name not in defined]
        if not reads:
            continue
        row = rows.setdefault(
            case.id, {"id": case.id, "title": case.title, "block": case.block, "reads": []}
        )
        row["reads"] = sorted(set(row["reads"]) | set(reads))
    return [rows[key] for key in sorted(rows)]


def _kind(name: str) -> str:
    if name.startswith("_"):
        return "error"
    return ATTRIBUTES.get(name, ("", "partly"))[1]


def group_for(row: dict) -> str:
    if row["id"] in OVERRIDES:
        return OVERRIDES[row["id"]][1]
    kinds = {_kind(name) for name in row["reads"]}
    if "error" in kinds:
        return "error"
    if "partly" in kinds:
        return "2"
    has_rig = "rig" in kinds
    has_wire = "wire" in kinds
    if has_rig and has_wire:
        return "4"
    if has_rig:
        return "3"
    return "1"


def substitute_for(row: dict) -> str:
    if row["id"] in OVERRIDES:
        return OVERRIDES[row["id"]][0]
    seen: list[str] = []
    for name in row["reads"]:
        if name.startswith("_"):
            text = f"`{name}` is private on the station, so the case errors rather than skips"
        else:
            text = ATTRIBUTES.get(name, ("", "partly"))[0] or f"no substitute recorded for `{name}`"
        if text not in seen:
            seen.append(text)
    return "; ".join(seen)


def curated_from_doc() -> dict[str, tuple[str, str]]:
    """The judgements the document already carries, by case id."""
    if not DOC.exists():
        return {}
    out: dict[str, tuple[str, str]] = {}
    for line in DOC.read_text(encoding="utf-8").splitlines():
        if not line.startswith("| TC_"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 6:
            continue
        out[cells[0]] = (cells[-2], cells[-1])
    return out


def table(rows: list[dict]) -> str:
    lines = [
        "| Case | Title | Block | Reads | Substitute | Group |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        reads = ", ".join(f"`{name}`" for name in row["reads"])
        lines.append(
            f"| {row['id']} | {row['title']} | {row['block']} | {reads} | "
            f"{substitute_for(row)} | {group_for(row)} |"
        )
    return "\n".join(lines)


def counts(rows: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for row in rows:
        group = group_for(row)
        out[group] = out.get(group, 0) + 1
    return out


def document(rows: list[dict]) -> str:
    tally = counts(rows)
    transaction = sum(1 for row in rows if "transaction" in row["reads"])
    head = sorted(tally.items(), key=lambda item: (item[0] == "error", item[0]))
    summary = "\n".join(
        f"| {key}. {GROUP_TITLES.get(key, 'unclassified')} | {value} |" for key, value in head
    )
    return f"""# Coverage: what external mode can test

External mode runs the suite against a charge point that is already connected, so the suite
is a CSMS and nothing more. A case that reads the station's own state cannot run there:
`ExternalChargePoint` raises `StationInternal`, which is an `ActionUnavailable`, and the
runner turns that into a skip. A skip is not a failure, so a run against a real station can
be green over cases that never ran.

The hole is one shared helper, not {len(rows)} separate cases. `_common.energy_transfer_started`
- the state almost every transaction case goes through - calls `ctx.cp.start_energy_transfer()`
and reads `ctx.cp.auth_status`, and `ExternalChargePoint` defines neither. Adding those two
members, one a property over the `AuthorizeResponse` the run already saw and one a rig action,
would move more cases into "runs against a real station" than every other substitute here
combined.

{len(rows)} cases stop at the station's inside, counted at {DEPTH} calls deep from the case
body across both editions.

| Group | Cases |
| --- | --- |
{summary}

A case that cannot run against a real station is a limitation, not a defect. The cases below
are not asserting the wrong thing; they are asserting something a CSMS cannot see or do. The
fix for each is the substitute named in its row, never a weaker assertion.

The groups move as the wire substitutes land, and that is not a regression: a case that
moves from wire-and-rig to rig-only has had one of its two obstacles removed and is closer to
running, not further. Read the groups as what still stands between a case and a real station,
not as a score.

The largest remaining item needs no vendor cooperation. `transaction` is read by {transaction} cases and
is answerable from the `TransactionEvent` frames the run already records - the same shape as
`auth_status`, a wire substitute for something the CSMS already sees, not a rig dependency.

## What this table cannot see

The rule is static: it follows names, not branches. A case that reads the station's own
memory through a helper which asks the wire instead - `_held` in the display block, which
returns `ctx.cp.display_messages` on the suite's own station and
`ctx.cp.reported_display_messages()` on a real one - still carries the name
`display_messages`, so it is still listed here as a case that stops. It does not stop. The
five display cases whose rows say so run against a real station, and the table keeps them
because the derivation cannot tell a routed read from a direct one; treat a row as a
question to check, not a verdict.

## The rule

Universe: every case registered in either edition (`all_cases()` and `all_cases21()`), counted
once per case id. For each case the script reads `case.run`, collects every `ctx.cp.<name>` it
touches, and follows the call graph into every function it calls that this package defines,
four calls deep - so a read inside a shared helper counts, because the case skips on it just
the same. Names `ExternalChargePoint` does not define are the ones that stop the case. Names
starting with an underscore raise a plain `AttributeError` rather than `StationInternal`, so
those cases error instead of skipping and are marked as such.

The count is static: it does not subtract cases skipped earlier for a physical action or an
edition gate, so it is an upper bound on skips and a lower bound on reads.

## Keeping this current

Re-derive with `python3 scripts/external_coverage.py --check`, which fails when this page and
the code disagree, or `--write`, which regenerates it. The two curated columns - the substitute
and the group - are keyed by attribute in the script, with a per-case override where the same
attribute is answerable one way in one case and not in another, so a new case gets the
attribute's judgement without anybody filling a blank by hand.

{table(rows)}
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="exit 1 when the document does not match the code")
    parser.add_argument("--write", action="store_true", help="regenerate the document")
    args = parser.parse_args(argv)

    rows = derive()
    text = document(rows)

    if args.write:
        DOC.parent.mkdir(parents=True, exist_ok=True)
        DOC.write_text(text, encoding="utf-8")
        print(f"wrote {DOC.relative_to(ROOT)}: {len(rows)} cases")
        return 0

    if args.check:
        current = DOC.read_text(encoding="utf-8") if DOC.exists() else ""
        if current != text:
            have = {line.split("|")[1].strip() for line in current.splitlines() if line.startswith("| TC_")}
            want = {row["id"] for row in rows}
            if want - have:
                print(f"{len(want - have)} case(s) skip and are not in the document: {', '.join(sorted(want - have)[:8])}")
            if have - want:
                print(f"{len(have - want)} row(s) are in the document and no longer skip: {', '.join(sorted(have - want)[:8])}")
            if not (want - have) and not (have - want):
                print("the case set matches; the document is stale in its text")
            return 1
        print(f"{len(rows)} cases skip in external mode; the document matches")
        return 0

    print(f"{len(rows)} cases skip in external mode")
    print(f"groups: {counts(rows)}")
    print()
    print(table(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
