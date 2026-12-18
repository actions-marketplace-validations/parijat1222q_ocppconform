"""The performance parameters the lab prints on a certificate, measured from the trace.

OCA's 2.0.1 Test Procedure v3.2.1 §8 measures six parameters and reports them as
information on the certificate; the Vendor Declaration of Conformance excludes them, so a
vendor cannot see their own numbers before paying for a run. The suite records every frame
with a timestamp, so it can measure the same six from a run it already made:

1. OCPP triggered function time (non reporting) - a CSMS request to the charge point and
   the response that answers it, for any action.
2. OCPP triggered function time (asynchronous reporting) - a GetReport, GetBaseReport or
   CustomerInformation request to the last page of the batch that answers it, which
   is the notification that does not set tbc.
3. OCPP response time - as (1), excluding Authorize and RequestStartTransaction.
4. Authorize response time - an Authorize request to its response.
5. Transaction authorisation time - a RequestStartTransaction to the TransactionEvent
   with triggerReason RemoteStart that follows it.
6. Transaction end time - a RequestStopTransaction to the TransactionEvent with
   triggerReason RemoteStop that follows it, excluding one that reports
   transactionInfo.chargingState = EVConnected, which is a transition rather than an end.

These are measurements on the machine that ran the suite, not a laboratory's numbers: the
lab fixes the network (bandwidth, latency, signal strength, §8.2.2) and reports what the
station does under those conditions. A run here says what this station did on this
machine, and the report says so next to every number.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field

from .trace import FrameRecord

#: Actions whose response time is the plain "OCPP response time" (§8.2.1 excludes these
#: from it and measures Authorize on its own).
_EXCLUDED_FROM_RESPONSE_TIME = ("Authorize", "RequestStartTransaction")

#: Request to the report that answers it, for the asynchronous reporting parameter.
_REPORT_REQUESTS = {
    "GetReport": "NotifyReport",
    "GetBaseReport": "NotifyReport",
    "CustomerInformation": "NotifyCustomerInformation",
}

#: Actions the charge point sends as a response to the CSMS's request.
_NOTIFY_ACTIONS = ("NotifyReport", "NotifyCustomerInformation")


@dataclass
class Samples:
    """One parameter: its samples in milliseconds and what they came to."""

    name: str
    definition: str
    samples_ms: list[float] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.samples_ms)

    @property
    def median(self) -> float | None:
        return _percentile(self.samples_ms, 50)

    @property
    def p95(self) -> float | None:
        return _percentile(self.samples_ms, 95)

    @property
    def maximum(self) -> float | None:
        return max(self.samples_ms) if self.samples_ms else None

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "definition": self.definition,
            "samples": self.count,
            "median_ms": _round(self.median),
            "p95_ms": _round(self.p95),
            "max_ms": _round(self.maximum),
        }


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


def _percentile(values: list[float], percentile: float) -> float | None:
    """Nearest-rank percentile: a value the run actually recorded, never an interpolation.

    With few samples an interpolated p95 can land on a number the station never
    produced, which is not a useful thing to put in a report.
    """
    if not values:
        return None
    ordered = sorted(values)
    rank = math.ceil(len(ordered) * percentile / 100.0)
    return ordered[max(0, min(rank, len(ordered)) - 1)]


def measure(frames: list[FrameRecord]) -> list[Samples]:
    """Measure the six parameters over one run's frames."""
    ordered = sorted(frames, key=lambda frame: (frame.t, frame.index))
    by_id: dict[str, FrameRecord] = {}
    for frame in ordered:
        if frame.kind in ("CALLRESULT", "CALLERROR") and frame.unique_id:
            by_id.setdefault(frame.unique_id, frame)

    triggered = Samples(
        "OCPP triggered function time (non reporting)",
        "a CSMS request to the charge point and the response that answers it, any action",
    )
    response = Samples(
        "OCPP response time",
        "as above, excluding Authorize and RequestStartTransaction",
    )
    authorize = Samples("Response time Authorize", "an Authorize request to its response")
    reporting = Samples(
        "OCPP triggered function time (asynchronous reporting)",
        "a report request to the last NotifyReport or NotifyCustomerInformation that answers it",
    )
    start = Samples(
        "Transaction authorization time by RequestStartTransactionRequest",
        "a RequestStartTransaction to the TransactionEvent with triggerReason RemoteStart that follows it",
    )
    stop = Samples(
        "Transaction authorization end time by RequestStopTransactionRequest",
        "a RequestStopTransaction to the TransactionEvent with triggerReason RemoteStop that follows it",
    )

    for frame in ordered:
        if frame.direction != "csms->cp" or frame.kind != "CALL" or not frame.action:
            continue
        answer = by_id.get(frame.unique_id)
        if answer is not None:
            elapsed = (answer.t - frame.t) * 1000.0
            if elapsed >= 0:
                triggered.samples_ms.append(elapsed)
                if frame.action not in _EXCLUDED_FROM_RESPONSE_TIME:
                    response.samples_ms.append(elapsed)
                if frame.action == "Authorize":
                    authorize.samples_ms.append(elapsed)
        if frame.action in _REPORT_REQUESTS:
            wanted = _REPORT_REQUESTS[frame.action]
            reports = [
                later
                for later in ordered
                if later.direction == "cp->csms"
                and later.kind == "CALL"
                and later.action == wanted
                and later.t >= frame.t
                and (not frame.case_id or later.case_id in (None, frame.case_id))
            ]
            if reports:
                # The last page of a batch is the one that does not say "to be
                # continued" (tbc, optional and defaulting to false). Taking the last
                # notification of the whole case instead would time the case's other
                # work into the parameter: a case that asks for a report, does
                # something else and receives a later report would look 40 seconds
                # slow when the station answered the first request at once.
                last = reports[-1]
                for report in reports:
                    if not (report.payload or {}).get("tbc"):
                        last = report
                        break
                elapsed = (last.t - frame.t) * 1000.0
                if elapsed >= 0:
                    reporting.samples_ms.append(elapsed)
        if frame.action in ("RequestStartTransaction", "RequestStopTransaction"):
            reason = "RemoteStart" if frame.action == "RequestStartTransaction" else "RemoteStop"
            for later in ordered:
                if later.direction != "cp->csms" or later.kind != "CALL":
                    continue
                if later.action != "TransactionEvent" or later.t < frame.t:
                    continue
                payload = later.payload or {}
                if payload.get("triggerReason") != reason:
                    continue
                if reason == "RemoteStop":
                    charging_state = (payload.get("transactionInfo") or {}).get("chargingState")
                    if charging_state == "EVConnected":
                        continue
                elapsed = (later.t - frame.t) * 1000.0
                if elapsed >= 0:
                    (start if reason == "RemoteStart" else stop).samples_ms.append(elapsed)
                break

    return [triggered, response, authorize, reporting, start, stop]


def summarise(samples: list[Samples]) -> dict:
    """The report's performance section, with the caveat that belongs next to the numbers."""
    return {
        "measured_on": "the machine that ran the suite",
        "caveat": (
            "These are the six parameters of OCA's 2.0.1 Test Procedure v3.2.1 section 8, "
            "measured from this run's own frames. A laboratory fixes the network (bandwidth, "
            "latency, signal strength) and reports what the station does under those "
            "conditions; this is what the station did on this machine, and it is not a "
            "certificate value."
        ),
        "parameters": [sample.to_dict() for sample in samples],
    }
