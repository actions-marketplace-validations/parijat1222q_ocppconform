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


def check_station_payloads(ctx: CaseContext, label: str) -> None:
    """Every message the station sent in this case, against the 2.1 schema."""
    known = set(ctx.schemas.names())
    seen: set[str] = set()
    for frame in ctx.frames():
        if frame.direction != "cp->csms":
            continue
        name = _message_name(frame)
        if name is None or name in seen or name not in known:
            continue
        seen.add(name)
        ctx.check_schema(name, frame.payload or {}, label=f"{label}: {name} matches the {ctx.schemas.version} schema")


def check_csms_payloads(ctx: CaseContext, label: str) -> None:
    """Every message the CSMS sent in this case, against the 2.1 schema.

    The suite builds these payloads itself, so a failure here is the suite's own bug
    caught before it reaches a station team's report.
    """
    known = set(ctx.schemas.names())
    seen: set[str] = set()
    for frame in ctx.frames():
        if frame.direction != "csms->cp":
            continue
        name = _message_name(frame)
        if name is None or name in seen or name not in known:
            continue
        seen.add(name)
        ctx.check_schema(name, frame.payload or {}, label=f"{label}: {name} matches the {ctx.schemas.version} schema")
