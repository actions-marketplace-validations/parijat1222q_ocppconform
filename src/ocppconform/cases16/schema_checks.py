"""Every 1.6 payload in a case, against the OCPP 1.6J schemas.

A 1.6 case drives a station and reads its answers; without this, a payload that is missing
a mandatory field or carries one the document does not define passes as long as the case's
own checks are satisfied. The 2.x suite learned that the hard way - a per-message sweep that
checked only the first frame of each type hid a currency field in the wrong place and a
reservation time as a float - so this checks every frame, in both directions, and names the
message and the violation.

The schema files are the OCA's own, vendored unmodified (see ``schemas16/NOTICE.md``).
"""

from __future__ import annotations

from ..case16 import Case16Context


def _validate(store, name: str, payload, found: dict[str, list[str]]) -> None:
    if name not in set(store.names()):
        return
    errors = found.setdefault(name, [])
    for error in store.validate(name, payload):
        if error not in errors:
            errors.append(error)


def violations(ctx: Case16Context) -> dict[str, list[str]]:
    """Every message this case carried, validated, keyed by the schema it was checked against."""
    store = ctx.schemas
    found: dict[str, list[str]] = {}
    for call in list(ctx.cp.calls):
        action = call.get("action") or ""
        _validate(store, action, call.get("payload") or {}, found)
        if call.get("response") is not None:
            _validate(store, f"{action}Response", call["response"], found)
    for call in list(getattr(ctx.csms, "requests", [])):
        action = call.get("action") or ""
        _validate(store, action, call.get("payload") or {}, found)
        if call.get("response") is not None:
            _validate(store, f"{action}Response", call["response"], found)
    return found


def check_payloads(ctx: Case16Context) -> None:
    """Record one check per message type: every payload of it, against its schema."""
    for name, errors in violations(ctx).items():
        ctx.check(f"{name} matches the 1.6 schema", not errors, "; ".join(errors[:4]))
