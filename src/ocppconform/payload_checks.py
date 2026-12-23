"""Checking the payloads a case carried against the document's own schemas.

A case asserts what the station did. This checks that the message it did it with is the
message the document defines, so a payload that has drifted from the schema fails a case
instead of passing on its behaviour alone. It is one pass over the case's own window,
after the case's body has run, and the 2.0.1 runner makes it for every case.

Every frame is validated, not the first frame of each message type. A valid first
``TransactionEventRequest`` says nothing about the second one, and the defects this found
were behind valid first frames.

A violation in a message the station sent fails the case: the station sent a message the
document does not allow. A violation in a message the CSMS sent is a defect in this suite,
not a finding about the station, so it is recorded as a suite error and the case is not
blamed for it.

A case that deliberately sends a malformed message as the thing under test declares
``skips_payload_check=True``.
"""

from __future__ import annotations

from .case import CaseContext


def _add(bucket: dict[str, list[str]], name: str, message: str) -> None:
    found = bucket.setdefault(name, [])
    if message not in found:
        found.append(message)


def check_payloads(ctx: CaseContext, label: str) -> None:
    """Every message in this case's window, against the run's schema set."""
    version = ctx.schemas.version
    known = set(ctx.schemas.names())
    frames = ctx.frames()
    # A CALLRESULT carries the message id and no action: the action is the one its CALL
    # named. The trace keeps the id on both, so a response is named from its request
    # rather than left unchecked.
    action_of = {frame.unique_id: frame.action for frame in frames if frame.kind == "CALL" and frame.action}
    station: dict[str, list[str]] = {}
    csms: dict[str, list[str]] = {}
    for frame in frames:
        if frame.kind not in ("CALL", "CALLRESULT", "SEND"):
            continue
        bucket = station if frame.direction == "cp->csms" else csms
        action = frame.action or action_of.get(frame.unique_id)
        if not action:
            if frame.kind == "CALL":
                _add(bucket, "a request with no action name", "OCPP-J names the action on every CALL")
            continue
        if frame.kind == "SEND":
            # A SEND has no answer and no Request suffix: the action's own name is the
            # schema, and a SEND whose payload the document does not allow is a finding.
            name = action
        else:
            name = f"{action}Request" if frame.kind == "CALL" else f"{action}Response"
        if name not in known:
            # The 2.0.1 set has a schema for every action the document defines, so a name
            # with none is a message the document does not have.
            _add(bucket, name, f"the {version} document has no message called {name}")
            continue
        payload = frame.payload or {}
        if (name, ctx.payload_fingerprint(payload)) in ctx.schema_checked:
            # The case validated this exact payload itself, at the point it made it.
            continue
        # The message type is recorded whether or not it is valid: a valid message is a
        # check that held, which is what the report is for.
        found = bucket.setdefault(name, [])
        for error in ctx.schemas.validate(name, payload):
            if error not in found:
                found.append(error)
    for name, errors in station.items():
        ctx.check(f"{label}: {name} matches the {version} schema", not errors, "; ".join(errors[:4]))
    for name, errors in csms.items():
        ctx.check(f"{label}: the CSMS's {name} matches the {version} schema", not errors, "; ".join(errors[:4]))
        if errors:
            ctx.suite_errors.append(f"{name}: {'; '.join(errors[:3])}")
