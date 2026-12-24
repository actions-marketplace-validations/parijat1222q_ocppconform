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
        # A message name the 1.6 document does not define is a finding, not something to
        # pass over: a station that misspells an action used to be checked against nothing
        # and its case stayed green. 2.0.1 and 2.1 already record this.
        found.setdefault(name, []).append(
            f"{name} is not a message the 1.6 document defines"
        )
        return
    errors = found.setdefault(name, [])
    for error in store.validate(name, payload):
        if error not in errors:
            errors.append(error)


def violations(ctx: Case16Context) -> dict[str, list[str]]:
    """Every message this case carried, validated, keyed by the schema it was checked against."""
    store = ctx.schemas
    found: dict[str, list[str]] = {}
    # A station that dials in shares one CSMS with the whole run, so only this case's own
    # frames are its own. The in-process station's calls are already just this case's.
    station_calls = getattr(ctx.cp, "case_calls", None)
    if station_calls is None:
        station_calls = ctx.cp.calls
    for call in list(station_calls):
        action = call.get("action") or ""
        _validate(store, action, call.get("payload") or {}, found)
        if call.get("response") is not None:
            _validate(store, f"{action}Response", call["response"], found)
    # The CSMS records what it sent separately from what the station sent, so this side needs
    # its own scope: without one, a station that answered one CSMS request with a payload its
    # schema rejects failed every case after it, on a message that case never caused.
    requests = list(getattr(ctx.csms, "requests", []))
    start = getattr(ctx.cp, "requests_start", None)
    if start is not None:
        requests = requests[int(start):]
    for call in requests:
        action = call.get("action") or ""
        _validate(store, action, call.get("payload") or {}, found)
        if call.get("response") is not None:
            _validate(store, f"{action}Response", call["response"], found)
    return found


def check_payloads(ctx: Case16Context) -> None:
    """Record one check per message type: every payload of it, against its schema."""
    for name, errors in violations(ctx).items():
        ctx.check(f"{name} matches the 1.6 schema", not errors, "; ".join(errors[:4]))
