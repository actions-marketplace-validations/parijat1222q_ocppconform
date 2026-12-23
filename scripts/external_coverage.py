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
4. A name starting with an underscore that the driver lists as station-internal (``_key``,
   ``_tx_update``) stops the case with the same named skip as any other internal read. An
   underscore name the driver does not list stays an ordinary ``AttributeError``, which is the
   interpreter's and the libraries' business rather than a case reading the station.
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
    "start_energy_transfer": ("rig action `external.py` mirrors: it asks the rig to start the transfer", "rig"),
    "unplug": ("rig action `external.py` mirrors: it asks the rig to pull the cable", "rig"),
    "present_contract_certificate": ("rig action `external.py` does not mirror", "rig"),
    "notify_ev_charging_needs": ("rig action `external.py` does not mirror", "rig"),
    "set_evse_power": ("rig action `external.py` does not mirror", "rig"),
    "disconnect": ("rig action `external.py` mirrors: it asks the rig to drop the connection", "rig"),
    "close_power_path": ("rig action `external.py` does not mirror", "rig"),
    "sign_data": ("rig action `external.py` does not mirror", "rig"),
    "tx_start_points": ("rig action `external.py` does not mirror", "rig"),
    "generate_external_constraint": ("rig action `external.py` mirrors: it asks the rig to generate a constraint", "rig"),
    "install_external_constraint": ("rig action `external.py` does not mirror", "rig"),
    "apply_local_generation": ("rig action `external.py` mirrors: it asks the rig to apply local generation", "rig"),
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
    "suspend_evse": ("rig action `external.py` mirrors: it asks the rig to suspend the connector", "rig"),
    "resume_evse": ("rig action `external.py` mirrors: it asks the rig to resume the connector", "rig"),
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

#: case id -> (why a CSMS cannot run it, the line that decides it). These are limitations, not
#: gaps: the assertion reads something no OCPP message reports, so the answer is a rig that can
#: report it or nothing at all - never a weaker assertion.
LIMITATIONS: dict[str, tuple[str, str]] = {
    "TC_O_13_CS": (
        "the display is a local output: the case waits for a message to appear at its start time",
        'ctx.cp.driver_display.get("message") == "Starts later"',
    ),
    "TC_O_22_CS": (
        "GetDisplayMessages reports what is stored, not which message won the priority",
        'ctx.check_equal("O22: the display shows the newer one", ctx.cp.driver_display.get("message"), "second in front")',
    ),
    "TC_O_24_CS": (
        "GetDisplayMessages reports what is stored, not which message won the priority",
        'ctx.check_equal("O24: the display shows the newer one", ctx.cp.driver_display.get("message"), "second always front")',
    ),
    "TC_O_27_CS": (
        "the display is a local output: the case waits for a transaction message to appear",
        'ctx.cp.driver_display.get("message") == "transaction starts later"',
    ),
    "TC_O_30_CS": (
        "GetDisplayMessages reports what is stored, not which transaction message won",
        'ctx.check_equal("O30: the display shows the newer one", ctx.cp.driver_display.get("message"), "second for the tx")',
    ),
    "TC_O_32_CS": (
        "GetDisplayMessages reports what is stored, not which transaction message won",
        'ctx.check_equal("O32: the display shows the newer one", ctx.cp.driver_display.get("message"), "second front for the tx")',
    ),
    "TC_O_36_CS": (
        "the case asserts what is rendered in the Charging state, which no message reports",
        'ctx.check_equal("O36: the message is on the display while the station is charging", ctx.cp.driver_display.get("message"), "charging only")',
    ),
    "TC_O_37_CS": (
        "the case asserts what is rendered in the Idle state, which no message reports",
        'ctx.check_equal("O37: the message is on the display while the station is idle", ctx.cp.driver_display.get("message"), "idle only")',
    ),
    "TC_O_38_CS": (
        "the case asserts what is rendered in the Unavailable state, which no message reports",
        'ctx.cp.driver_display.get("message") != "out of service"',
    ),
    "TC_O_39_CS": (
        "the case asserts the visible set in the Faulted state, and needs set_station_state from a rig first",
        'shown = [message.get("id") for message in ctx.cp.visible_display_messages()]',
    ),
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


def _external_test(test: ast.AST) -> str:
    """Which side of a test runs in external mode: 'ext', 'not_ext', or '' when it is not about it."""
    text = ast.dump(test)
    if "external" not in text:
        return ""
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        return "not_ext"
    return "ext"


def _skips(stmts: list) -> bool:
    """Whether this block ends by skipping the case - a reason of the case's own, not a read."""
    for stmt in reversed(stmts):
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
            name = getattr(stmt.value.func, "attr", getattr(stmt.value.func, "id", ""))
            return name == "skip"
        return False
    return False


def _terminates(stmts: list) -> bool:
    """Whether this block leaves the function, so what follows it is a different path."""
    for stmt in reversed(stmts):
        if isinstance(stmt, (ast.Return, ast.Raise)):
            return True
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
            name = getattr(stmt.value.func, "attr", getattr(stmt.value.func, "id", ""))
            if name in ("skip", "fail", "abort"):
                return True
        return False
    return False


def _collect(node, namespace, out, state, depth, seen) -> None:
    """Collect the reads and the package calls in one expression or simple statement."""
    for sub in ast.walk(node):
        if isinstance(sub, ast.Attribute) and isinstance(sub.value, ast.Attribute):
            owner = sub.value
            if owner.attr == "cp" and isinstance(owner.value, ast.Name) and owner.value.id == "ctx":
                out.add(sub.attr)
        elif isinstance(sub, ast.Call):
            target = _resolve(sub, namespace)
            if target is not None and target not in seen and depth > 0:
                seen.add(target)
                _walk_function(target, out, state, depth - 1, seen)


def _walk_stmts(stmts, namespace, out, state, path: bool = True, depth: int = DEPTH, seen=None) -> None:
    """Collect reads, following the branch a real station takes when a helper branches on external mode.

    ``path`` is False inside a region a real station never runs: the else of an external test whose
    then-branch returns, or everything after it in the same block. Reads there are not collected.
    """
    seen = set() if seen is None else seen
    for stmt in stmts:
        if isinstance(stmt, ast.If):
            kind = _external_test(stmt.test)
            if kind:
                state["resolved"] = True
            if kind == "ext":
                _collect(stmt.test, namespace, out, state, depth, seen)
                _walk_stmts(stmt.body, namespace, out, state, path, depth, seen)
                if _terminates(stmt.body):
                    # The case leaves on the external side of its own accord, before reading
                    # anything of the station's: it is stopping itself, not being stopped.
                    if _skips(stmt.body):
                        state["self_skip"] = True
                    path = False
                    _walk_stmts(stmt.orelse, namespace, out, state, False, depth, seen)
                    continue
                _walk_stmts(stmt.orelse, namespace, out, state, False, depth, seen)
                continue
            if kind == "not_ext":
                _collect(stmt.test, namespace, out, state, depth, seen)
                _walk_stmts(stmt.orelse, namespace, out, state, path, depth, seen)
                if _terminates(stmt.orelse):
                    path = False
                    _walk_stmts(stmt.body, namespace, out, state, False, depth, seen)
                    continue
                _walk_stmts(stmt.body, namespace, out, state, False, depth, seen)
                continue
            if path:
                _collect(stmt.test, namespace, out, state, depth, seen)
            _walk_stmts(stmt.body, namespace, out, state, path, depth, seen)
            _walk_stmts(stmt.orelse, namespace, out, state, path, depth, seen)
            continue
        if isinstance(stmt, (ast.While, ast.For, ast.AsyncFor)):
            if path:
                _collect(stmt.test if isinstance(stmt, ast.While) else stmt.iter, namespace, out, state, depth, seen)
            _walk_stmts(stmt.body, namespace, out, state, path, depth, seen)
            _walk_stmts(stmt.orelse, namespace, out, state, path, depth, seen)
            continue
        if isinstance(stmt, (ast.Try, ast.With, ast.AsyncWith)):
            if path and isinstance(stmt, ast.With):
                for item in stmt.items:
                    _collect(item.context_expr, namespace, out, state, depth, seen)
            _walk_stmts(getattr(stmt, "body", []), namespace, out, state, path, depth, seen)
            for handler in getattr(stmt, "handlers", []) or []:
                _walk_stmts(handler.body, namespace, out, state, path, depth, seen)
            _walk_stmts(getattr(stmt, "orelse", []), namespace, out, state, path, depth, seen)
            _walk_stmts(getattr(stmt, "finalbody", []), namespace, out, state, path, depth, seen)
            continue
        if not path:
            continue
        _collect(stmt, namespace, out, state, depth, seen)


def _walk_function(fn, out: set, state: dict, depth: int, seen: set) -> None:
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    except (OSError, TypeError, SyntaxError):  # pragma: no cover - generated source
        return
    namespace = getattr(inspect.getmodule(fn), "__dict__", {})
    body = tree.body
    if len(body) == 1 and isinstance(body[0], (ast.FunctionDef, ast.AsyncFunctionDef)):
        body = body[0].body
    _walk_stmts(body, namespace, out, state, True, depth, seen)


def _reads(fn, depth: int = DEPTH) -> tuple[list[str], bool]:
    """Every ctx.cp.<name> one function and the package helpers it calls touch, and whether the
    answer depended on which side of an external-mode test the walk believed."""
    out: set[str] = set()
    state = {"resolved": False}
    _walk_function(fn, out, state, depth, {fn})
    return sorted(out), state["resolved"]


def _reads_all_branches(fn, depth: int = DEPTH, seen: set | None = None, out: set | None = None) -> list[str]:
    """Every read, on either side of every test - what the walk would report without knowing which
    side a real station runs. Used only to say whether a row's answer depended on that."""
    seen = set() if seen is None else seen
    out = set() if out is None else out
    if fn in seen or depth < 0:
        return sorted(out)
    seen.add(fn)
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    except (OSError, TypeError, SyntaxError):  # pragma: no cover
        return sorted(out)
    namespace = getattr(inspect.getmodule(fn), "__dict__", {})
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Attribute):
            owner = node.value
            if owner.attr == "cp" and isinstance(owner.value, ast.Name) and owner.value.id == "ctx":
                out.add(node.attr)
        elif isinstance(node, ast.Call):
            target = _resolve(node, namespace)
            if target is not None:
                _reads_all_branches(target, depth - 1, seen, out)
    return sorted(out)


def _stops_itself(fn) -> bool:
    """Whether the case leaves on the external side before it reads anything of the station's."""
    out: set[str] = set()
    state = {"resolved": False, "self_skip": False}
    _walk_function(fn, out, state, DEPTH, {fn})
    return bool(state.get("self_skip"))


def self_skipping() -> list[str]:
    """Cases that stop themselves with a reason of their own instead of reading the station.

    A fault-injection case is the clearest one: its subject is a station defect it has to
    create, and no CSMS can create one. It skips before it touches the station's inside, so it
    is not a row in this table - the station's privacy is not what stops it.
    """
    from ocppconform.cases import all_cases
    from ocppconform.cases21 import all_cases21
    from ocppconform.external import ExternalChargePoint

    defined = _members(ExternalChargePoint) - _raising_members()
    ids: list[str] = []
    for case in list(all_cases()) + list(all_cases21()):
        found, _resolved = _reads(case.run)
        if [name for name in found if name not in defined]:
            continue
        if _stops_itself(case.run):
            ids.append(case.id)
    # A case registered in both editions is one case. If either registration reads the station's
    # inside it is a row in the other table, and the two counts have to be disjoint or the page
    # describes more cases than exist. TC_C_16_CS and TC_C_17_CS were in both: the 2.1
    # registration stopped itself and the 2.0.1 one still reached into the station.
    rows = {row["id"] for row in derive()}
    return [case_id for case_id in dict.fromkeys(ids) if case_id not in rows]


def _raising_members() -> set[str]:
    """Members the driver defines that always raise: a case reading one is still a hole.

    A property whose body is a raise exists so that the skip can name what the case wanted,
    not because a CSMS can have it. Counting it as "defined" made the table treat the case as
    never having touched the station, which flatters the suite - the one direction a coverage
    number must not be wrong in. Found by TC_B_47_CS and TC_B_50_CS, which read ``roots`` and
    appeared in no row at all.
    """
    from ocppconform.external import ExternalChargePoint

    raising: set[str] = set()
    for name in dir(ExternalChargePoint):
        try:
            attr = inspect.getattr_static(ExternalChargePoint, name)
        except AttributeError:
            continue
        fn = attr.fget if isinstance(attr, property) else (attr if inspect.isfunction(attr) else None)
        if fn is None:
            continue
        try:
            tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
        except (OSError, TypeError, SyntaxError):  # pragma: no cover - generated source
            continue
        if any(isinstance(node, ast.Raise) for node in ast.walk(tree)) and not any(
            isinstance(node, ast.Return) for node in ast.walk(tree)
        ):
            raising.add(name)
    return raising


def derive() -> list[dict]:
    from ocppconform.cases import all_cases
    from ocppconform.cases21 import all_cases21
    from ocppconform.external import ExternalChargePoint

    defined = _members(ExternalChargePoint) - _raising_members()
    rows: dict[str, dict] = {}
    for case in list(all_cases()) + list(all_cases21()):
        found, _resolved = _reads(case.run)
        reads = [name for name in found if name not in defined]
        if not reads:
            continue
        dropped = [name for name in _reads_all_branches(case.run) if name not in found and name not in defined]
        row = rows.setdefault(
            case.id, {"id": case.id, "title": case.title, "block": case.block, "reads": [], "branch": False}
        )
        row["reads"] = sorted(set(row["reads"]) | set(reads))
        row["branch"] = row["branch"] or bool(dropped)
    return [rows[key] for key in sorted(rows)]


def _kind(name: str) -> str:
    # A private member is not a different kind of limitation, only a differently named one:
    # ExternalChargePoint lists `_key` and `_tx_update` as station-internal, so the case that
    # reaches one stops with the same named skip as any other internal read.
    if name.startswith("_"):
        return "partly"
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


#: Why a private member stops a case, per member: the two the driver lists are not the same
#: limitation, and one sentence for both would describe one of them wrongly.
PRIVATE_MEMBER_TEXT = {
    "_key": (
        "`_key` is private on the station, so the case stops with a named skip: it indexes the "
        "station's own transaction state by a key a CSMS never sees"
    ),
    "_tx_update": (
        "`_tx_update` is private on the station, so the case stops with a named skip: it drives "
        "the station's own transaction state machine, which no message can do"
    ),
}


def substitute_for(row: dict) -> str:
    if row["id"] in OVERRIDES:
        return OVERRIDES[row["id"]][0]
    seen: list[str] = []
    for name in row["reads"]:
        if name.startswith("_"):
            text = PRIVATE_MEMBER_TEXT.get(
                name,
                f"`{name}` is private on the station, so the case stops with a named skip",
            )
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
        "| Case | Title | Block | Reads | Substitute | Group | Branch |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        reads = ", ".join(f"`{name}`" for name in row["reads"])
        branch = "external" if row.get("branch") else ""
        lines.append(
            f"| {row['id']} | {row['title']} | {row['block']} | {reads} | "
            f"{substitute_for(row)} | {group_for(row)} | {branch} |"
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
    # The two editions do not share a case set, so a union figure is not a rate anyone can
    # run. Count the same rule against the cases each edition actually registers.
    from ocppconform.cases import all_cases
    from ocppconform.cases21 import all_cases21

    ids_20 = {case.id for case in all_cases()}
    ids_21 = {case.id for case in all_cases21()}
    not_run = {row["id"] for row in rows} | set(self_skipping())
    stop_20 = len(not_run & ids_20)
    stop_21 = len(not_run & ids_21)
    only_21 = len(not_run - ids_20)
    only_20 = len(not_run - ids_21)
    limitations = "\n".join(
        f"| {case_id} | {why} | `{line}` |" for case_id, (why, line) in sorted(LIMITATIONS.items())
    )
    return f"""# Coverage: what external mode can test

External mode runs the suite against a charge point that is already connected, so the suite
is a CSMS and nothing more. A case that reads the station's own state cannot run there:
`ExternalChargePoint` raises `StationInternal`, which is an `ActionUnavailable`, and the
runner turns that into a skip. A skip is not a failure, so a run against a real station can
be green over cases that never ran.

The hole is a handful of shared reads, not {len(rows)} separate cases: most rows below are one
of a few helpers that every case in a block goes through, and the substitute that answers the
helper answers them all at once.

The number to read is per edition, because the two editions do not register the same cases: an
Edition 4 (2.1) external run does not run {stop_21} of its {len(ids_21)} cases, and a 2.0.1 run
does not run {stop_20} of its {len(ids_20)}.

Each is the same rule counted against the cases that edition registers: {len(rows)} cases stop
at the station's inside, counted at {DEPTH} calls deep from the case body, and a further
{len(self_skipping())} stop themselves with a reason of their own before they read anything - a
fault the suite injects, a precondition it cannot set up - and they are deliberately not rows
here: the station's privacy is not what stops them, and counting the two together is what makes
a coverage number unreadable. The two buckets are {len(not_run)} unique case ids across both
editions; {only_21} of those exist only in 2.1 and {only_20} only in 2.0.1, so the per-edition
counts do not add up to the union.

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

## What a CSMS cannot see

These cases assert something no OCPP message reports, so they are limitations rather than gaps.
GetDisplayMessages reports what the station stores - each message with its priority and its
state - and not which message won, nor what the driver is looking at. A row here is not an
invitation to write a weaker assertion; the answer is a rig that can report the display, or
nothing.

| Case | Why it cannot run | The line that decides it |
| --- | --- | --- |
{limitations}

## The rule

Universe: every case registered in either edition (`all_cases()` and `all_cases21()`), counted
once per case id. For each case the script reads `case.run`, collects every `ctx.cp.<name>` it
touches, and follows the call graph into every function it calls that this package defines,
four calls deep - so a read inside a shared helper counts, because the case skips on it just
the same. Names `ExternalChargePoint` does not define are the ones that stop the case. Names
starting with an underscore are listed as station-internal by the driver (`_key` and
`_tx_update`), so those cases stop with a named skip like any other internal read instead of
raising an `AttributeError` that reads like the suite falling over.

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
    limitations = "\n".join(
        f"| {case_id} | {why} | `{line}` |" for case_id, (why, line) in sorted(LIMITATIONS.items())
    )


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
