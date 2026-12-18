"""Per-case recording of OCPP-J frames in both directions."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from . import rpc


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


@dataclass
class FrameRecord:
    index: int
    t: float
    at: str
    direction: str  # "csms->cp" or "cp->csms"
    kind: str  # CALL / CALLRESULT / CALLERROR
    action: str | None
    unique_id: str
    payload: dict | None
    error_code: str | None = None
    error_description: str | None = None
    #: The CALLERROR's errorDetails, kept so a report shows what the peer said there.
    error_details: Any = None
    case_id: str | None = None

    @property
    def error_details_ok(self) -> bool | None:
        """Whether errorDetails was a JSON object, as OCPP-J requires; None if not a CALLERROR."""
        if self.kind != "CALLERROR":
            return None
        return isinstance(self.error_details, dict)

    def to_dict(self) -> dict:
        return {
            "index": self.index,
            "t": round(self.t, 4),
            "at": self.at,
            "direction": self.direction,
            "kind": self.kind,
            "action": self.action,
            "unique_id": self.unique_id,
            "payload": self.payload,
            "error_code": self.error_code,
            "error_description": self.error_description,
            "error_details": self.error_details,
            "case_id": self.case_id,
        }

    def one_line(self) -> str:
        arrow = "-->" if self.direction == "csms->cp" else "<--"
        head = f"{arrow} {self.kind}"
        if self.action:
            head += f" {self.action}"
        if self.error_code:
            head += f" {self.error_code}"
        body = self.payload if self.payload is not None else ""
        return f"{head}: {body}"


class Trace:
    """Collects frames for the whole run, tagged with the case that caused them."""

    def __init__(self) -> None:
        self.frames: list[FrameRecord] = []
        self.case_id: str | None = None
        self._t0 = time.monotonic()

    def record(self, direction: str, message: rpc.Message) -> FrameRecord:
        kind = rpc.MESSAGE_TYPE_NAMES.get(message.message_type, str(message.message_type))
        record = FrameRecord(
            index=len(self.frames) + 1,
            t=time.monotonic() - self._t0,
            at=utc_now(),
            direction=direction,
            kind=kind,
            action=getattr(message, "action", None),
            unique_id=message.unique_id,
            payload=getattr(message, "payload", None),
            error_code=getattr(message, "code", None),
            error_description=getattr(message, "description", None),
            error_details=getattr(message, "details", None),
            case_id=self.case_id,
        )
        self.frames.append(record)
        return record

    def mark(self) -> int:
        return len(self.frames)

    def since(self, index: int) -> list[FrameRecord]:
        return self.frames[index:]

    def to_dict(self) -> list[dict]:
        return [frame.to_dict() for frame in self.frames]
