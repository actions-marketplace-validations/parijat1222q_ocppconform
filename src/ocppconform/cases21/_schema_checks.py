"""Schema assertions for the OCPP 2.1 cases.

The cases in this package assert what the station did. These helpers assert that the
message it did it with is the message the 2.1 document defines, so a payload that has
drifted from the schema fails a case instead of passing on its behaviour alone.

One check per message type, so a report names the message that was wrong rather than
printing one blanket verdict per case.
"""

from __future__ import annotations

from ..case import CaseContext


def _message_name(frame) -> str | None:
    if frame.kind == "CALL":
        return f"{frame.action}Request" if frame.action else None
    if frame.kind == "CALLRESULT":
        return f"{frame.action}Response" if frame.action else None
    return None


def _violations(ctx: CaseContext, direction: str) -> dict[str, list[str]]:
    """Every frame in this case's window that direction sent, validated.

    Every frame, not the first of each message type: a valid first TransactionEventRequest
    says nothing about the second one, and the defects this finds sit behind valid first
    frames. A response is named from the CALL it answers, because a CALLRESULT carries the
    message id and no action.
    """
    version = ctx.schemas.version
    known = set(ctx.schemas.names())
    frames = ctx.frames()
    action_of = {
        frame.unique_id: frame.action for frame in frames if frame.kind == "CALL" and frame.action
    }
    found: dict[str, list[str]] = {}
    for frame in frames:
        if frame.direction != direction or frame.kind not in ("CALL", "CALLRESULT", "SEND"):
            continue
        action = frame.action or action_of.get(frame.unique_id)
        if not action:
            if frame.kind == "CALL":
                found.setdefault("a request with no action name", []).append(
                    "OCPP-J names the action on every CALL"
                )
            continue
        name = action if frame.kind == "SEND" else (f"{action}Request" if frame.kind == "CALL" else f"{action}Response")
        if name not in known and action in known:
            # A message the document defines without a Request or Response suffix is a SEND
            # (Part 4 section 4.1.3): NotifyPeriodicEventStream is one, and its payload is
            # the schema that carries the action's own name.
            name = action
        errors = found.setdefault(name, [])
        if name not in known:
            # A name with no schema is a message the document does not have: the 2.1 set
            # carries a schema for every action it defines.
            message = f"the {version} document has no message called {name}"
            if message not in errors:
                errors.append(message)
            continue
        payload = frame.payload or {}
        if (name, ctx.payload_fingerprint(payload)) in ctx.schema_checked:
            # The case validated this exact payload itself, at the point it made it.
            continue
        for error in ctx.schemas.validate(name, payload):
            if error not in errors:
                errors.append(error)
    return found


def check_station_payloads(ctx: CaseContext, label: str) -> None:
    """Every message the station sent in this case, against the 2.1 schema."""
    version = ctx.schemas.version
    for name, errors in _violations(ctx, "cp->csms").items():
        ctx.check(f"{label}: {name} matches the {version} schema", not errors, "; ".join(errors[:4]))


def check_csms_payloads(ctx: CaseContext, label: str) -> None:
    """Every message the CSMS sent in this case, against the 2.1 schema.

    The suite builds these payloads itself, so a failure here is the suite's own bug
    caught before it reaches a station team's report.
    """
    version = ctx.schemas.version
    for name, errors in _violations(ctx, "csms->cp").items():
        ctx.check(f"{label}: the CSMS's {name} matches the {version} schema", not errors, "; ".join(errors[:4]))
        if errors:
            ctx.suite_errors.append(f"{name}: {'; '.join(errors[:3])}")
