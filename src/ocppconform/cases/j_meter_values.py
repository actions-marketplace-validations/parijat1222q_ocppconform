"""Part 6 block J - MeterValues (charge-point side).

Two ways of measuring: clock-aligned values (MeterValuesRequest with context
Sample.Clock plus a FiscalMetering NotifyEvent) and sampled values carried on
the transaction (Transaction.Begin, Sample.Periodic, Transaction.End).
"""

from __future__ import annotations

from dataclasses import replace

from ..case import CaseContext, case
from ..faults import FaultSpec
from . import _common as common

BLOCK = "J"
DOC = "Part 6 (2023-06-30)"


def _cfg(**variables: str):
    def _apply(config):
        return replace(
            config,
            variables={(name.split(".")[0], name.split(".")[1]): value for name, value in variables.items()},
        )

    return _apply


def _j(case_id, table, title, purpose, requirements, assertions, fault, *, configure=None, preconditions="", notes=""):
    return case(
        id=case_id,
        block=BLOCK,
        table=table,
        title=title,
        part6=f"{DOC} {table}, {case_id}",
        purpose=purpose,
        requirements=requirements,
        preconditions=preconditions,
        assertions=assertions,
        fault=fault,
        configure=configure,
        notes=notes,
    )


def _fault(case_id: str, name: str, description: str, check: str) -> FaultSpec:
    return FaultSpec(name=name, description=description, expected_case=case_id, expected_check=check)


def _samples(ctx: CaseContext, action: str) -> list[dict]:
    return [f.payload or {} for f in ctx.cp_calls(action)]


#: What a sampled value with no context is: `MeterValuesRequest.json` declares
#: ReadingContextEnumType with `"default": "Sample.Periodic"` and says so in its description
#: ("Type of detail value: start, end or sample. Default = \"Sample.Periodic\""), so an omitted
#: context is a periodic reading rather than an unknown one.
DEFAULT_READING_CONTEXT = "Sample.Periodic"

#: The measurand a sampled value reports when it leaves the field out, per the same tool
#: validation: "The measurand field may be omitted when the measurand is
#: 'Energy.Active.Import.Register'".
DEFAULT_MEASURAND = "Energy.Active.Import.Register"


def _contexts(payload: dict) -> list[str]:
    """Every sampled value's reading context, with the schema's default applied.

    Reading the field raw makes two mistakes at once: it fails a conformant station that leaves
    a periodic value's context out (TC_J_09_CS), and it passes a station that reports periodic
    values with no context at all where none may be reported (TC_J_06_CS).
    """
    return [
        value.get("context") or DEFAULT_READING_CONTEXT
        for meter in payload.get("meterValue") or []
        for value in meter.get("sampledValue") or []
    ]


def _check_measurands(
    ctx: CaseContext, label: str, payload: dict, component: str, variable: str
) -> None:
    """Every measurand the case configured is reported by at least one sampled value.

    Every case in this block carries the same tool validation in both editions: "sampledValue must
    contain <An element per configured measurand at the ... Measurands. The measurand field may be
    omitted when the measurand is 'Energy.Active.Import.Register'>". It is per measurand in the
    configuration the case set up, not per measurand the station happens to report: a station that
    reports one measurand where two were configured has not met it.
    """
    configured = list(ctx.cp.device_model.get_list(component, variable))
    reported = {
        value.get("measurand") or DEFAULT_MEASURAND
        for meter in payload.get("meterValue") or []
        for value in meter.get("sampledValue") or []
    }
    ctx.check(
        f"{label}: every configured measurand at {component}.{variable} has a sampled value",
        bool(configured) and all(measurand in reported for measurand in configured),
        f"configured={configured} reported={sorted(reported)}",
    )


def _check_tick_timestamps(
    ctx: CaseContext, label: str, payloads: list[dict], component: str, variable: str, *, tolerance: float = 0.35
) -> None:
    """One interval's messages share one timestamp, and the intervals are the configured one.

    Both editions' clock-aligned post-scenario: "The intervals between the timestamps of the
    received Meter Value messages must equal the configured value at AlignedDataInterval. However
    it is allowed to send multiple Meter Value messages per configured interval ... But the
    timestamp of these messages must all be the same." The second sentence is the observable one:
    two messages for one interval stamped a few milliseconds apart read as two intervals, so no two
    distinct timestamps may sit closer together than half the interval. The window is stated here
    rather than left to a settle: the station's own tick is what the timestamps come from, and the
    tolerance covers scheduling, not a different interval.
    """
    interval = float(ctx.cp.device_model.get_int(component, variable, 0) or 0)
    stamps = sorted(
        {
            common.parse_timestamp(meter.get("timestamp"))
            for payload in payloads
            for meter in payload.get("meterValue") or []
            if meter.get("timestamp")
        }
        - {None}
    )
    gaps = [(later - earlier).total_seconds() for earlier, later in zip(stamps, stamps[1:])]
    ctx.check(
        f"{label}: the messages of one interval share a timestamp and the intervals are "
        f"{component}.{variable}",
        bool(stamps)
        and interval > 0
        and all(gap >= interval * 0.5 for gap in gaps)
        and all(abs(gap - interval) <= tolerance for gap in gaps),
        f"distinct timestamps={[stamp.isoformat() for stamp in stamps]} gaps={gaps} interval={interval}",
    )


def _first_context(payload: dict) -> str | None:
    """The context of sampledValue[0], which is the one the clock-aligned cases name.

    Every clock-aligned validation in both editions reads "sampledValue[0].context must be
    Sample.Clock". Accepting Sample.Clock anywhere in the message let a station pass with the
    clock reading second, which is not what the document asks for.
    """
    contexts = _contexts(payload)
    return contexts[0] if contexts else None


def _check_no_ev_location(ctx: CaseContext, label: str) -> None:
    """Edition 4's post-scenario rule about where a sampled value may be measured.

    "None of the provided sampledValues shall have location = EV, except when measurand =
    SoC." A missing measurand means Energy.Active.Import.Register, so it is not SoC.
    """
    offenders = [
        (action, value.get("measurand"), value.get("location"))
        for action in ("MeterValues", "TransactionEvent")
        for payload in _samples(ctx, action)
        for meter in payload.get("meterValue") or []
        for value in meter.get("sampledValue") or []
        if value.get("location") == "EV"
        and (value.get("measurand") or "Energy.Active.Import.Register") != "SoC"
    ]
    ctx.check(
        f"{label}: no sampledValue carries location EV except when measurand is SoC",
        not offenders,
        f"offending sampled values={offenders}",
    )


def _tx(ctx: CaseContext, since: int = 0) -> list[dict]:
    return [f.payload or {} for f in ctx.cp_calls("TransactionEvent")][since:]


ALIGNED = {"AlignedDataCtrlr.Interval": "1", "AlignedDataCtrlr.Measurands": "Energy.Active.Import.Register"}


@_j(
    "TC_J_01_CS", "Table 179", "Clock-aligned Meter Values - No transaction ongoing",
    "With no transaction the station still sends clock-aligned meter values and FiscalMetering events.",
    "J01.FR.01, J01.FR.02, J01.FR.03, J01.FR.06, J01.FR.07, J01.FR.08, J01.FR.14, J01.FR.15",
    ("a MeterValuesRequest carries context Sample.Clock", "a NotifyEventRequest reports component FiscalMetering with trigger Periodic"),
    _fault("TC_J_01_CS", "no_clock_aligned_meter_values", "Sends no clock-aligned meter values when no transaction runs.",
           "a MeterValuesRequest carries context Sample.Clock"),
    configure=_cfg(**ALIGNED),
)
async def tc_j_01_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await ctx.settle(3.2)
    values = _samples(ctx, "MeterValues")
    ctx.check(
        "a MeterValuesRequest carries context Sample.Clock",
        any(_first_context(payload) == "Sample.Clock" for payload in values),
        f"sampledValue[0] contexts={[_first_context(p) for p in values]}",
    )
    clocked = next((p for p in values if _first_context(p) == "Sample.Clock"), {})
    _check_measurands(ctx, "J01", clocked, "AlignedDataCtrlr", "Measurands")
    _check_tick_timestamps(ctx, "J01", values, "AlignedDataCtrlr", "Interval")
    if ctx.part6_edition >= 4:
        # Edition 4 deleted the NotifyEvent FiscalMetering validation and the NotifyEvent
        # post-scenario check from this case, and added the sampledValue location rule.
        _check_no_ev_location(ctx, "J01")
        return
    fiscal = [
        event
        for payload in _samples(ctx, "NotifyEvent")
        for event in payload.get("eventData") or []
        if (event.get("component") or {}).get("name") == "FiscalMetering"
    ]
    ctx.check(
        "a NotifyEventRequest reports component FiscalMetering with trigger Periodic",
        bool(fiscal) and all(event.get("trigger") == "Periodic" for event in fiscal),
        f"fiscal events={len(fiscal)}",
    )


@_j(
    "TC_J_02_CS", "Table 180", "Clock-aligned Meter Values - Transaction ongoing",
    "Clock-aligned meter values keep arriving during a transaction.",
    "J01.FR.01, J01.FR.02, J01.FR.03, J01.FR.06, J01.FR.07, J01.FR.08, J01.FR.14, J01.FR.15",
    ("a MeterValuesRequest or a MeterValueClock transaction event carries context Sample.Clock during the transaction",),
    _fault("TC_J_02_CS", "clock_aligned_wrong_context", "Sends clock-aligned values with the wrong context.",
           "a MeterValuesRequest or a MeterValueClock transaction event carries context Sample.Clock during the transaction"),
    configure=_cfg(**ALIGNED),
    preconditions="State is EnergyTransferStarted",
)
async def tc_j_02_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    before = len(ctx.cp_calls("MeterValues"))
    before_events = len(_tx(ctx))
    await ctx.settle(3.2)
    values = _samples(ctx, "MeterValues")[before:]
    clocked = [e for e in _tx(ctx)[before_events:] if e.get("triggerReason") == "MeterValueClock"]
    # The case's scenario allows either path: steps 1-2 are a MeterValuesRequest and steps 3-4 a
    # TransactionEventRequest with triggerReason MeterValueClock, and both editions keep the tool
    # validations for both. Accepting only the first failed a station that took the second.
    ctx.check(
        "a MeterValuesRequest or a MeterValueClock transaction event carries context Sample.Clock during the transaction",
        any(_first_context(payload) == "Sample.Clock" for payload in values)
        or any(_first_context(event) == "Sample.Clock" for event in clocked),
        f"sampledValue[0] contexts={[_first_context(p) for p in values]} "
        f"MeterValueClock events={[_first_context(e) for e in clocked]}",
    )
    clocked_payload = next((p for p in values if _first_context(p) == "Sample.Clock"), None)
    if clocked_payload is None:
        clocked_payload = next((e for e in clocked if _first_context(e) == "Sample.Clock"), {})
    _check_measurands(ctx, "J02", clocked_payload, "AlignedDataCtrlr", "Measurands")
    _check_tick_timestamps(ctx, "J02", values + clocked, "AlignedDataCtrlr", "Interval")
    if ctx.part6_edition >= 4:
        # Edition 4 deletes this case's NotifyEvent FiscalMetering validation, adds
        # "RegisterValuesWithoutPhases is false (If implemented)" to its configuration state,
        # and notes that measurands may be reported on multiple locations or phases. The one
        # assertion it adds is the location rule, which is what this asserts; the configuration
        # state is setup the station reads from its own device model.
        _check_no_ev_location(ctx, "J02")


@_j(
    "TC_J_03_CS", "Table 181", "Clock-aligned Meter Values - EventType Ended",
    "The Ended event carries clock-aligned meter values.",
    "J01.FR.01, J01.FR.02, J01.FR.03, J01.FR.06, J01.FR.07, J01.FR.08, J01.FR.14, J01.FR.15, E06.FR.11, E06.FR.17, E07.FR.08, E07.FR.13, E08.FR.09, E09.FR.05, E10.FR.04, E12.FR.07",
    ("the Ended event carries meterValue", "its sampled values have context Sample.Clock"),
    _fault("TC_J_03_CS", "ended_event_without_aligned_values", "Ends the transaction without clock-aligned meter values.",
           "the Ended event carries meterValue"),
    configure=_cfg(**ALIGNED, **{"AlignedDataCtrlr.TxEndedMeasurands": "Energy.Active.Import.Register",
                                 "TxCtrlr.TxStopPoint": "Authorized"}),
    preconditions="State is EnergyTransferStarted",
)
async def tc_j_03_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    await common.stop_authorized(ctx)
    ended = [e for e in _tx(ctx) if e.get("eventType") == "Ended"]
    event = ended[-1] if ended else {}
    ctx.check("the Ended event carries meterValue", bool(event.get("meterValue")), f"Ended={event}")
    ctx.check_equal("its sampled values have context Sample.Clock", (_contexts(event) or [None])[0], "Sample.Clock")
    _check_measurands(ctx, "J03", event, "AlignedDataCtrlr", "TxEndedMeasurands")
    if ctx.part6_edition >= 4:
        # Edition 4 widens the context rule from sampledValue[0] to every sampledValue and adds
        # the timestamp window: the first meterValue is at or after the transaction start and the
        # last is at or before its end.
        contexts = _contexts(event)
        ctx.check(
            "J03: every sampled value has context Sample.Clock",
            bool(contexts) and all(context == "Sample.Clock" for context in contexts),
            f"contexts={contexts}",
        )
        started = [e for e in _tx(ctx) if e.get("eventType") == "Started"]
        start_ts = common.parse_timestamp((started[-1] if started else {}).get("timestamp"))
        end_ts = common.parse_timestamp(event.get("timestamp"))
        stamps = [
            stamp
            for stamp in (common.parse_timestamp(meter.get("timestamp")) for meter in event.get("meterValue") or [])
            if stamp is not None
        ]
        ctx.check(
            "J03: the first meterValue timestamp is at or after the transaction start",
            bool(stamps) and start_ts is not None and stamps[0] >= start_ts,
            f"first={stamps[0] if stamps else None} start={start_ts}",
        )
        ctx.check(
            "J03: the last meterValue timestamp is at or before the transaction end",
            bool(stamps) and end_ts is not None and stamps[-1] <= end_ts,
            f"last={stamps[-1] if stamps else None} end={end_ts}",
        )
        _check_no_ev_location(ctx, "J03")


@_j(
    "TC_J_04_CS", "Table 182", "Clock-aligned Meter Values - Signed",
    "With SignReadings the clock-aligned meter values in the Ended event are signed.",
    "J01.FR.21",
    ("the Ended event carries meterValue", "the sampled values carry a signedMeterValue block"),
    _fault("TC_J_04_CS", "aligned_ended_values_not_signed", "Leaves the signedMeterValue out of the clock-aligned Ended values.",
           "the sampled values carry a signedMeterValue block"),
    configure=_cfg(**ALIGNED, **{"AlignedDataCtrlr.TxEndedMeasurands": "Energy.Active.Import.Register",
                                 "TxCtrlr.TxStopPoint": "Authorized",
                                 "SampledDataCtrlr.SignReadings": "true"}),
    preconditions="State is EnergyTransferStarted",
)
async def tc_j_04_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    await common.stop_authorized(ctx)
    ended = [e for e in _tx(ctx) if e.get("eventType") == "Ended"]
    event = ended[-1] if ended else {}
    ctx.check("the Ended event carries meterValue", bool(event.get("meterValue")), f"Ended={event}")
    signed = [
        value
        for meter in event.get("meterValue") or []
        for value in meter.get("sampledValue") or []
        if value.get("signedMeterValue")
    ]
    ctx.check("the sampled values carry a signedMeterValue block", bool(signed), f"signed={len(signed)}")
    for index, value in enumerate(signed, start=1):
        common.check_signed_meter_value(
            ctx, value, f"signed value {index} is an OCMF record whose signature holds"
        )
    _check_measurands(ctx, "J04", event, "AlignedDataCtrlr", "TxEndedMeasurands")
    if ctx.part6_edition >= 4:
        # Edition 4's added post-scenario rule for this case, the same one TC_J_09_CS carries.
        _check_no_ev_location(ctx, "J04")


@_j(
    "TC_J_06_CS", "Table 183", "Clock-aligned Meter Values - No Meter Values during transaction",
    "With no sampled measurands configured the transaction carries no periodic values, but clock-aligned ones continue.",
    "N/a",
    ("no TransactionEventRequest carries a Sample.Periodic meter value", "clock-aligned meter values keep arriving"),
    _fault("TC_J_06_CS", "periodic_values_without_measurands", "Sends periodic meter values although none are configured.",
           "no TransactionEventRequest carries a Sample.Periodic meter value"),
    configure=_cfg(**ALIGNED, **{"SampledDataCtrlr.TxUpdatedMeasurands": "", "SampledDataCtrlr.TxUpdatedInterval": "1"}),
    preconditions="State is EnergyTransferStarted",
)
async def tc_j_06_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    before = len(ctx.cp_calls("MeterValues"))
    await ctx.settle(2.5)
    periodic = [e for e in _tx(ctx) if "Sample.Periodic" in _contexts(e)]
    ctx.check("no TransactionEventRequest carries a Sample.Periodic meter value", not periodic,
              f"events with periodic values={len(periodic)}")
    ctx.check(
        "clock-aligned meter values keep arriving",
        any(_first_context(p) == "Sample.Clock" for p in _samples(ctx, "MeterValues")[before:]),
        "no clock-aligned MeterValues after the transaction started",
    )
    clocked = next(
        (p for p in _samples(ctx, "MeterValues")[before:] if _first_context(p) == "Sample.Clock"), {}
    )
    _check_measurands(ctx, "J06", clocked, "AlignedDataCtrlr", "Measurands")
    _check_tick_timestamps(ctx, "J06", _samples(ctx, "MeterValues")[before:], "AlignedDataCtrlr", "Interval")
    if ctx.part6_edition >= 4:
        # Edition 4 deleted the NotifyEvent FiscalMetering validation and the NotifyEvent
        # post-scenario check from this case, and added the sampledValue location rule.
        _check_no_ev_location(ctx, "J06")


@_j(
    "TC_J_07_CS", "Table 184", "Sampled Meter Values - EventType Started - EVSE known",
    "The Started event carries the Transaction.Begin meter values.",
    "J02.FR.01, J02.FR.02, J02.FR.03, J02.FR.04, J02.FR.10, E01.FR.09, E02.FR.09, E03.FR.07, E04.FR.05, E05.FR.05",
    ("the Started event carries meterValue", "its sampled values have context Transaction.Begin"),
    _fault("TC_J_07_CS", "started_without_begin_values", "Starts the transaction without Transaction.Begin meter values.",
           "the Started event carries meterValue"),
    configure=_cfg(**{"SampledDataCtrlr.TxStartedMeasurands": "Energy.Active.Import.Register"}),
    preconditions="State is EnergyTransferStarted",
)
async def tc_j_07_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    started = [e for e in _tx(ctx) if e.get("eventType") == "Started"]
    event = started[-1] if started else {}
    ctx.check("the Started event carries meterValue", bool(event.get("meterValue")), f"Started={event}")
    ctx.check_equal("its sampled values have context Transaction.Begin", (_contexts(event) or [None])[0], "Transaction.Begin")
    _check_measurands(ctx, "J07", event, "SampledDataCtrlr", "TxStartedMeasurands")
    if ctx.part6_edition >= 4:
        # Edition 4's added post-scenario rule for this case.
        _check_no_ev_location(ctx, "J07")


@_j(
    "TC_J_08_CS", "Table 185", "Sampled Meter Values - Context Transaction.Begin - EVSE not known",
    "A transaction the station starts without being told its EVSE reports the Transaction.Begin values on the event that names the EVSE.",
    "J02.FR.01, J02.FR.02, J02.FR.03, J02.FR.04, J02.FR.10, E01.FR.17, E03.FR.11, E04.FR.11, E05.FR.08",
    ("the Updated event carries meterValue with context Transaction.Begin",),
    _fault("TC_J_08_CS", "cable_started_without_begin_values",
           "Starts a transaction without an EVSE and never reports the Transaction.Begin values.",
           "the Updated event carries meterValue with context Transaction.Begin"),
    configure=_cfg(**{"SampledDataCtrlr.TxStartedMeasurands": "Energy.Active.Import.Register",
                      "TxCtrlr.TxStartPoint": "Authorized"}),
    preconditions="State is EVConnectedPreSession",
    notes=(
        "Both editions validate the Transaction.Begin values on a later event than Started: Edition 3 "
        "names the Updated event, Edition 4 the first request carrying an evse. The station this case "
        "needs therefore starts the transaction on the authorization without naming an EVSE, which is "
        "the behaviour cfg.tx_start_evse_unknown gives the reference station; a station that always "
        "names the EVSE at Started sends no such event and fails this case, which is what both "
        "editions' validations say of it."
    ),
)
async def tc_j_08_cs(ctx: CaseContext) -> None:
    # The reusable state has the cable in and no session yet; the authorization starts the session,
    # and this station does not know which EVSE it runs on until it has announced one.
    ctx.cp.cfg = replace(ctx.cp.cfg, tx_start_evse_unknown=True)
    await common.booted(ctx)
    await common.ev_connected_pre_session(ctx)
    await common.authorized(ctx)
    await ctx.settle(0.3)
    events = _tx(ctx)
    updated = [e for e in events if e.get("eventType") == "Updated"]
    event = updated[-1] if updated else {}
    ctx.check(
        "the Updated event carries meterValue with context Transaction.Begin",
        "Transaction.Begin" in _contexts(event),
        f"eventTypes={[e.get('eventType') for e in events]} evse={[bool(e.get('evse')) for e in events]} "
        f"contexts={_contexts(event)}",
    )
    _check_measurands(ctx, "J08", event, "SampledDataCtrlr", "TxStartedMeasurands")
    if ctx.part6_edition >= 4:
        # Edition 4 re-targets the validated message from "the TransactionEventRequest containing
        # eventType Updated" to "the first TransactionEventRequest containing a value for evse",
        # and adds the sampledValue location rule.
        first_with_evse = next((e for e in events if e.get("evse")), {})
        ctx.check(
            "J08: the first TransactionEventRequest carrying an evse value carries Transaction.Begin values",
            "Transaction.Begin" in _contexts(first_with_evse),
            f"eventTypes={[e.get('eventType') for e in events]} contexts={_contexts(first_with_evse)}",
        )
        _check_no_ev_location(ctx, "J08")


@_j(
    "TC_J_09_CS", "Table 186", "Sampled Meter Values - EventType Updated",
    "Periodic meter values arrive on the transaction with triggerReason MeterValuePeriodic.",
    "J02.FR.01, J02.FR.02, J02.FR.03, J02.FR.04, J02.FR.10, J02.FR.11, J02.FR.14, E02.FR.10, E02.FR.11, E03.FR.08, E03.FR.09, E04.FR.06, E04.FR.09, E11.FR.03, E11.FR.06, E12.FR.03, E12.FR.06",
    ("an Updated event has triggerReason MeterValuePeriodic", "its sampled values have context Sample.Periodic"),
    _fault("TC_J_09_CS", "periodic_values_wrong_trigger", "Reports periodic meter values with the wrong triggerReason.",
           "an Updated event has triggerReason MeterValuePeriodic"),
    configure=_cfg(**{"SampledDataCtrlr.TxUpdatedMeasurands": "Energy.Active.Import.Register",
                      "SampledDataCtrlr.TxUpdatedInterval": "1"}),
    preconditions="State is EnergyTransferStarted",
)
async def tc_j_09_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    await ctx.settle(2.5)
    periodic = [e for e in _tx(ctx) if e.get("triggerReason") == "MeterValuePeriodic"]
    ctx.check("an Updated event has triggerReason MeterValuePeriodic", bool(periodic),
              f"triggerReasons={[e.get('triggerReason') for e in _tx(ctx)]}")
    ctx.check_equal("its sampled values have context Sample.Periodic", (_contexts(periodic[-1]) if periodic else [None])[0], "Sample.Periodic")
    _check_measurands(ctx, "J09", periodic[-1] if periodic else {}, "SampledDataCtrlr", "TxUpdatedMeasurands")
    _check_tick_timestamps(ctx, "J09", periodic, "SampledDataCtrlr", "TxUpdatedInterval")
    if ctx.part6_edition >= 4:
        # Edition 4's added post-scenario rule for this case.
        _check_no_ev_location(ctx, "J09")


async def _sampled_ended(ctx: CaseContext) -> dict:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    await common.stop_authorized(ctx)
    ended = [e for e in _tx(ctx) if e.get("eventType") == "Ended"]
    return ended[-1] if ended else {}


@_j(
    "TC_J_10_CS", "Table 187", "Sampled Meter Values - EventType Ended",
    "The Ended event carries Transaction.End meter values.",
    "J02.FR.01, J02.FR.02, J02.FR.03, J02.FR.04, J02.FR.10, E06.FR.11, E06.FR.17, E07.FR.08, E07.FR.13, E08.FR.09, E09.FR.05, E10.FR.04, E12.FR.07",
    ("the Ended event carries meterValue", "one sampled value has context Transaction.End"),
    _fault("TC_J_10_CS", "ended_without_sampled_values", "Ends the transaction without Transaction.End meter values.",
           "one sampled value has context Transaction.End"),
    configure=_cfg(**{"SampledDataCtrlr.TxEndedMeasurands": "Energy.Active.Import.Register",
                      "TxCtrlr.TxStopPoint": "Authorized",
                      "AlignedDataCtrlr.TxEndedMeasurands": ""}),
    preconditions="State is EnergyTransferStarted",
)
async def tc_j_10_cs(ctx: CaseContext) -> None:
    event = await _sampled_ended(ctx)
    ctx.check("the Ended event carries meterValue", bool(event.get("meterValue")), f"Ended={event}")
    ctx.check("one sampled value has context Transaction.End", "Transaction.End" in _contexts(event), f"contexts={_contexts(event)}")
    _check_measurands(ctx, "J10", event, "SampledDataCtrlr", "TxEndedMeasurands")
    if ctx.part6_edition >= 4:
        # Edition 4's added post-scenario rule for this case; the configuration line it adds is
        # setup this case already applies.
        _check_no_ev_location(ctx, "J10")


@_j(
    "TC_J_11_CS", "Table 188", "Sampled Meter Values - Signed",
    "With SignReadings the sampled Transaction.End meter values are signed.",
    "J02.FR.21",
    ("the Ended event carries meterValue", "the sampled values carry a signedMeterValue block"),
    _fault("TC_J_11_CS", "sampled_ended_values_not_signed", "Leaves the signedMeterValue out of the sampled Ended values.",
           "the sampled values carry a signedMeterValue block"),
    configure=_cfg(**{"SampledDataCtrlr.TxEndedMeasurands": "Energy.Active.Import.Register",
                      "TxCtrlr.TxStopPoint": "Authorized",
                      "SampledDataCtrlr.SignReadings": "true",
                      "AlignedDataCtrlr.TxEndedMeasurands": ""}),
    preconditions="State is EnergyTransferStarted",
)
async def tc_j_11_cs(ctx: CaseContext) -> None:
    event = await _sampled_ended(ctx)
    ctx.check("the Ended event carries meterValue", bool(event.get("meterValue")), f"Ended={event}")
    _check_measurands(ctx, "J11", event, "SampledDataCtrlr", "TxEndedMeasurands")
    if ctx.part6_edition >= 4:
        # Edition 4's added post-scenario rule for this case; every other bullet is unchanged.
        _check_no_ev_location(ctx, "J11")
    signed = [
        value
        for meter in event.get("meterValue") or []
        for value in meter.get("sampledValue") or []
        if value.get("signedMeterValue")
    ]
    ctx.check("the sampled values carry a signedMeterValue block", bool(signed), f"signed={len(signed)}")
    for index, value in enumerate(signed, start=1):
        common.check_signed_meter_value(
            ctx, value, f"signed value {index} is an OCMF record whose signature holds"
        )
