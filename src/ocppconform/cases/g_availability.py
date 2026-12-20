"""Part 6 block G - Availability (charge-point side).

Connector status notifications, and ChangeAvailability at the connector, EVSE
and whole-station level: what the station answers, which connectors it reports,
what happens to a running transaction, and whether the state survives a reboot.
"""

from __future__ import annotations

from dataclasses import replace

from ..case import CaseContext, case
from ..faults import FaultSpec
from . import _common as common

BLOCK = "G"
DOC = "Part 6 (2023-06-30)"


def _statuses(ctx: CaseContext, since: int = 0) -> list[tuple]:
    out = []
    for frame in ctx.cp_calls("StatusNotification")[since:]:
        payload = frame.payload or {}
        out.append((payload.get("evseId"), payload.get("connectorId"), payload.get("connectorStatus")))
    return out


def _final_statuses(ctx: CaseContext, since: int = 0, until: int | None = None) -> dict[tuple, str]:
    """The last status each connector reported in a window, keyed by (evseId, connectorId).

    A case about what a station reports after a change has to read where each connector
    ended, not every notification it sent on the way. A station that reports Available and
    then Unavailable for the same connector has done what the requirement asks; a check over
    the whole list fails it for the order it chose.
    """
    frames = ctx.cp_calls("StatusNotification")[since:until]
    out: dict[tuple, str] = {}
    for frame in frames:
        payload = frame.payload or {}
        key = (payload.get("evseId"), payload.get("connectorId"))
        status = payload.get("connectorStatus")
        if status:
            out[key] = status
    return out


def _last_status(ctx: CaseContext) -> tuple | None:
    """The last status the station reported, or None when it has reported none.

    A case that reads the last status and finds none has a station that reported nothing at
    all, and that is a check that has to fail. Indexing the list raises IndexError instead,
    and the runner reports an exception as an error: a station's fault arrives looking like
    a problem with the harness and is triaged as one.
    """
    statuses = _statuses(ctx)
    return statuses[-1] if statuses else None


def _availability_events(ctx: CaseContext, since: int = 0) -> list[dict]:
    events = []
    for frame in ctx.cp_calls("NotifyEvent")[since:]:
        for event in (frame.payload or {}).get("eventData") or []:
            if (event.get("variable") or {}).get("name") == "AvailabilityState":
                events.append(event)
    return events


def _g(case_id, table, title, purpose, requirements, assertions, fault, *, configure=None, preconditions="", notes="", boot_connector_status="Available"):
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
        boot_connector_status=boot_connector_status,
        notes=notes,
    )


def _fault(case_id: str, name: str, description: str, check: str) -> FaultSpec:
    return FaultSpec(name=name, description=description, expected_case=case_id, expected_check=check)


def _two_connectors(config):
    return replace(config, connectors=((1, 1), (2, 1)))


async def _change(ctx: CaseContext, status: str, *, evse: dict | None = None) -> dict:
    payload: dict = {"operationalStatus": status}
    if evse is not None:
        payload["evse"] = evse
    return await ctx.send("ChangeAvailability", payload)


# ---------------------------------------------------------------------------
# Table 159-160: connector status notification
# ---------------------------------------------------------------------------
@_g(
    "TC_G_01_CS", "Table 159", "Connector status Notification - Available to Occupied",
    "Plugging in reports the connector Occupied.",
    "G01.FR.01, N07.FR.19",
    ("StatusNotificationRequest reports Occupied", "NotifyEventRequest reports AvailabilityState Occupied"),
    _fault("TC_G_01_CS", "occupied_not_reported", "Keeps reporting Available after the cable is plugged in.",
           "StatusNotificationRequest reports Occupied"),
)
async def tc_g_01_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.ev_connected_pre_session(ctx)
    last = _last_status(ctx)
    ctx.check(
        "StatusNotificationRequest reports Occupied",
        bool(last) and last[2] == "Occupied",
        f"statuses={_statuses(ctx)}",
    )
    ctx.check(
        "NotifyEventRequest reports AvailabilityState Occupied",
        any(event.get("actualValue") == "Occupied" for event in _availability_events(ctx)),
        f"events={[e.get('actualValue') for e in _availability_events(ctx)]}",
    )


@_g(
    "TC_G_02_CS", "Table 160", "Connector status Notification - Occupied to Available",
    "Unplugging reports the connector Available again.",
    "G01.FR.01, N07.FR.19",
    ("StatusNotificationRequest reports Available", "NotifyEventRequest reports AvailabilityState Available"),
    _fault("TC_G_02_CS", "available_not_reported", "Keeps reporting Occupied after the cable is removed.",
           "StatusNotificationRequest reports Available"),
    preconditions="State is EVConnectedPreSession",
)
async def tc_g_02_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.ev_connected_pre_session(ctx)
    await ctx.cp.unplug()
    await ctx.settle(0.3)
    last = _last_status(ctx)
    ctx.check("StatusNotificationRequest reports Available", bool(last) and last[2] == "Available", f"statuses={_statuses(ctx)}")
    ctx.check(
        "NotifyEventRequest reports AvailabilityState Available",
        any(event.get("actualValue") == "Available" for event in _availability_events(ctx)),
        f"events={[e.get('actualValue') for e in _availability_events(ctx)]}",
    )


# ---------------------------------------------------------------------------
# Table 161-177: ChangeAvailability
# ---------------------------------------------------------------------------
async def _inoperative(ctx: CaseContext, *, evse: dict | None, expect: str, label: str) -> int:
    before = len(ctx.cp_calls("StatusNotification"))
    response = await _change(ctx, "Inoperative", evse=evse)
    ctx.check_equal(f"{label}: ChangeAvailabilityResponse status is {expect}", response.get("status"), expect)
    await ctx.settle(0.5)
    return before


async def _operative(ctx: CaseContext, *, evse: dict | None, label: str) -> int:
    before = len(ctx.cp_calls("StatusNotification"))
    response = await _change(ctx, "Operative", evse=evse)
    ctx.check_equal(f"{label}: ChangeAvailabilityResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.5)
    return before


@_g(
    "TC_G_03_CS", "Table 161", "Change Availability EVSE - Operative to inoperative",
    "Making an EVSE inoperative reports every connector of that EVSE Unavailable.",
    "G03.FR.01, G03.FR.02, G03.FR.04, G03.FR.06",
    ("ChangeAvailabilityResponse status is Accepted", "every connector of that EVSE reports Unavailable"),
    _fault("TC_G_03_CS", "evse_inoperative_not_reported", "Leaves the connectors of the EVSE Available.",
           "every connector of that EVSE reports Unavailable"),
    configure=_two_connectors,
)
async def tc_g_03_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    was = _final_statuses(ctx)
    before = await _inoperative(ctx, evse={"id": 1}, expect="Accepted", label="G03")
    now = {key: status for key, status in _final_statuses(ctx, before).items() if key[0] == 1}
    ctx.check(
        "every connector of that EVSE ends Unavailable",
        bool(now) and all(status == "Unavailable" for status in now.values()),
        f"final statuses={now}",
    )
    ctx.check(
        "the EVSE was Available before it was made inoperative",
        any(status == "Available" for (evse, _), status in was.items() if evse == 1),
        f"statuses before the change={was}",
    )


@_g(
    "TC_G_04_CS", "Table 162", "Change Availability EVSE - Inoperative to operative",
    "Making an EVSE operative again reports its connectors Available.",
    "G03.FR.01, G03.FR.02, G03.FR.04, G03.FR.07",
    ("ChangeAvailabilityResponse status is Accepted", "every connector of that EVSE reports Available"),
    _fault("TC_G_04_CS", "evse_operative_not_reported", "Leaves the connectors Unavailable.",
           "every connector of that EVSE reports Available"),
    configure=_two_connectors,
    preconditions="Unavailable for EVSE 1",
)
async def tc_g_04_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _inoperative(ctx, evse={"id": 1}, expect="Accepted", label="G04 setup")
    before = await _operative(ctx, evse={"id": 1}, label="G04")
    reported = [s for s in _statuses(ctx, before) if s[0] == 1]
    ctx.check(
        "every connector of that EVSE reports Available",
        bool(reported) and all(s[2] == "Available" for s in reported),
        f"statuses={_statuses(ctx, before)}",
    )


@_g(
    "TC_G_05_CS", "Table 163", "Change Availability Charging Station - Operative to inoperative",
    "Making the whole station inoperative reports every connector Unavailable.",
    "G04.FR.01, G04.FR.02, G04.FR.03, G04.FR.05, G04.FR.07",
    ("ChangeAvailabilityResponse status is Accepted", "every connector reports Unavailable"),
    _fault("TC_G_05_CS", "station_inoperative_not_reported", "Leaves connectors Available after the station was made inoperative.",
           "every connector reports Unavailable"),
    configure=_two_connectors,
)
async def tc_g_05_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    was = _final_statuses(ctx)
    before = await _inoperative(ctx, evse=None, expect="Accepted", label="G05")
    now = _final_statuses(ctx, before)
    ctx.check(
        "every connector ends Unavailable",
        len(now) >= 2 and all(status == "Unavailable" for status in now.values()),
        f"final statuses={now}",
    )
    ctx.check(
        "the station was reporting Available before it was made inoperative",
        any(status == "Available" for status in was.values()),
        f"statuses before the change={was}",
    )


@_g(
    "TC_G_06_CS", "Table 164", "Change Availability Charging Station - Inoperative to operative",
    "Making the station operative again reports every connector Available.",
    "G04.FR.01, G04.FR.02, G04.FR.03, G04.FR.05, G04.FR.08",
    ("ChangeAvailabilityResponse status is Accepted", "every connector reports Available"),
    _fault("TC_G_06_CS", "station_operative_not_reported", "Leaves connectors Unavailable after the station was made operative.",
           "every connector reports Available"),
    configure=_two_connectors,
    preconditions="State is Unavailable",
)
async def tc_g_06_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _inoperative(ctx, evse=None, expect="Accepted", label="G06 setup")
    before = await _operative(ctx, evse=None, label="G06")
    reported = _statuses(ctx, before)
    ctx.check(
        "every connector reports Available",
        len(reported) >= 2 and all(s[2] == "Available" for s in reported),
        f"statuses={reported}",
    )


@_g(
    "TC_G_07_CS", "Table 165", "Change Availability Connector - Operative to inoperative",
    "Making one connector inoperative reports that connector Unavailable.",
    "G03.FR.01, G03.FR.02, G03.FR.04, G03.FR.06",
    ("ChangeAvailabilityResponse status is Accepted", "that connector reports Unavailable"),
    _fault("TC_G_07_CS", "connector_inoperative_not_reported", "Leaves the connector Available.",
           "that connector reports Unavailable"),
    configure=_two_connectors,
)
async def tc_g_07_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    before = await _inoperative(ctx, evse={"id": 1, "connectorId": 1}, expect="Accepted", label="G07")
    reported = _statuses(ctx, before)
    ctx.check(
        "that connector reports Unavailable",
        any(s == (1, 1, "Unavailable") for s in reported),
        f"statuses={reported}",
    )


@_g(
    "TC_G_08_CS", "Table 166", "Change Availability Connector - Inoperative to operative",
    "Making one connector operative again reports it Available.",
    "G03.FR.01, G03.FR.02, G03.FR.04, G03.FR.07",
    ("ChangeAvailabilityResponse status is Accepted", "that connector reports Available"),
    _fault("TC_G_08_CS", "connector_operative_not_reported", "Leaves the connector Unavailable.",
           "that connector reports Available"),
    configure=_two_connectors,
    preconditions="Unavailable for connector 1",
)
async def tc_g_08_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _inoperative(ctx, evse={"id": 1, "connectorId": 1}, expect="Accepted", label="G08 setup")
    before = await _operative(ctx, evse={"id": 1, "connectorId": 1}, label="G08")
    reported = _statuses(ctx, before)
    ctx.check("that connector reports Available", any(s == (1, 1, "Available") for s in reported), f"statuses={reported}")


@_g(
    "TC_G_09_CS", "Table 167", "Change Availability EVSE - Operative to operative",
    "An EVSE that is already operative is answered Accepted without a status change.",
    "G03.FR.01, G03.FR.02, G03.FR.03, G03.FR.04",
    ("ChangeAvailabilityResponse status is Accepted", "no connector is reported Unavailable"),
    _fault("TC_G_09_CS", "operative_to_operative_reports_unavailable", "Reports a connector Unavailable although nothing changed.",
           "no connector is reported Unavailable"),
)
async def tc_g_09_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    before = await _operative(ctx, evse={"id": 1}, label="G09")
    ctx.check(
        "no connector is reported Unavailable",
        not any(s[2] == "Unavailable" for s in _statuses(ctx, before)),
        f"statuses={_statuses(ctx, before)}",
    )


@_g(
    "TC_G_10_CS", "Table 168", "Change Availability EVSE - Inoperative to inoperative",
    "An EVSE that is already inoperative stays Unavailable and is answered Accepted.",
    "G03.FR.01, G03.FR.02, G03.FR.03, G03.FR.04",
    ("ChangeAvailabilityResponse status is Accepted", "the connectors stay Unavailable"),
    _fault("TC_G_10_CS", "inoperative_to_inoperative_reports_available", "Reports a connector Available although it stays inoperative.",
           "the connectors stay Unavailable"),
    preconditions="State is Unavailable for EVSE 1",
)
async def tc_g_10_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _inoperative(ctx, evse={"id": 1}, expect="Accepted", label="G10 setup")
    await _inoperative(ctx, evse={"id": 1}, expect="Accepted", label="G10")
    last = _last_status(ctx)
    ctx.check("the connectors stay Unavailable", bool(last) and last[2] == "Unavailable", f"statuses={_statuses(ctx)}")


async def _scheduled_case(
    ctx: CaseContext, *, evse: dict | None, label: str, per_step: bool = False
) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    before = len(ctx.cp_calls("StatusNotification"))
    response = await _change(ctx, "Inoperative", evse=evse)
    ctx.check_equal(f"{label}: ChangeAvailabilityResponse status is Scheduled", response.get("status"), "Scheduled")
    await common.stop_authorized(ctx)
    if per_step:
        # Edition 4 validates the Unavailable report after each transaction-ending step (7, 10,
        # 13, 16) rather than once at the end. The scheduled change is applied once the
        # transaction is gone, so the report is due at the step that ends it, not at the EV's
        # departure.
        await ctx.settle(0.5)
        after_stop = _statuses(ctx, before)
        ctx.check(
            f"{label}: the connector is reported Unavailable after the transaction is stopped",
            any(status[2] == "Unavailable" for status in after_stop),
            f"statuses={after_stop}",
        )
    await common.ev_disconnected(ctx)
    await ctx.settle(1.2)
    reported = _statuses(ctx, before)
    ctx.check(
        f"{label}: the connector is reported Unavailable once the transaction has ended",
        any(s[2] == "Unavailable" for s in reported),
        f"statuses={reported}",
    )


@_g(
    "TC_G_11_CS", "Table 169", "Change Availability EVSE - With ongoing transaction",
    "Making a busy EVSE inoperative is Scheduled, then applied once the transaction ends.",
    "G03.FR.01, G03.FR.02, G03.FR.04, G03.FR.05",
    ("ChangeAvailabilityResponse status is Scheduled", "the connector is reported Unavailable once the transaction has ended"),
    _fault("TC_G_11_CS", "scheduled_evse_never_applied", "Answers Scheduled but never reports the connector Unavailable.",
           "the connector is reported Unavailable once the transaction has ended"),
    preconditions="State is EnergyTransferStarted",
)
async def tc_g_11_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    before = len(ctx.cp_calls("StatusNotification"))
    response = await _change(ctx, "Inoperative", evse={"id": 1})
    ctx.check_equal("G11: ChangeAvailabilityResponse status is Scheduled", response.get("status"), "Scheduled")
    await common.stop_authorized(ctx)
    await ctx.settle(0.5)
    if ctx.part6_edition >= 4:
        # Edition 4 asks for the Unavailable report after each reusable state the scenario
        # runs, not once at the end: steps 4, 7, 10 and 13 each carry the StatusNotification
        # and NotifyEvent validations. The case runs two of those states, so it asserts the
        # report after each of them.
        after_stop = _statuses(ctx, before)
        ctx.check(
            "G11: the connector is reported Unavailable after the transaction is stopped",
            any(status[2] == "Unavailable" for status in after_stop),
            f"statuses={after_stop}",
        )
    await common.ev_disconnected(ctx)
    await ctx.settle(1.2)
    reported = _statuses(ctx, before)
    ctx.check(
        "G11: the connector is reported Unavailable once the transaction has ended",
        any(status[2] == "Unavailable" for status in reported),
        f"statuses={reported}",
    )
    if ctx.part6_edition >= 4:
        # The NotifyEvent that goes with it has to name the EVSE and connector.
        events = [
            event
            for frame in ctx.cp_calls("NotifyEvent")
            for event in (frame.payload or {}).get("eventData") or []
            if (event.get("component") or {}).get("name") == "Connector"
            and (event.get("variable") or {}).get("name") == "AvailabilityState"
        ]
        ctx.check(
            "G11: the AvailabilityState NotifyEvent names the EVSE and connector in its component",
            any(((event.get("component") or {}).get("evse") or {}).get("id") == 1 for event in events),
            f"components={[event.get('component') for event in events]}",
        )


@_g(
    "TC_G_12_CS", "Table 170", "Change Availability Charging Station - Operative to operative",
    "An operative station answered Operative stays Available.",
    "G04.FR.01, G04.FR.02, G04.FR.03, G04.FR.04, G04.FR.05",
    ("ChangeAvailabilityResponse status is Accepted", "no connector is reported Unavailable"),
    _fault("TC_G_12_CS", "station_operative_to_operative_unavailable", "Reports a connector Unavailable although nothing changed.",
           "no connector is reported Unavailable"),
)
async def tc_g_12_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    before = await _operative(ctx, evse=None, label="G12")
    ctx.check("no connector is reported Unavailable", not any(s[2] == "Unavailable" for s in _statuses(ctx, before)),
              f"statuses={_statuses(ctx, before)}")


@_g(
    "TC_G_13_CS", "Table 171", "Change Availability Charging Station - Inoperative to inoperative",
    "A station that is already inoperative stays Unavailable and is answered Accepted.",
    "G04.FR.01, G04.FR.02, G04.FR.03, G04.FR.04, G04.FR.05",
    ("ChangeAvailabilityResponse status is Accepted", "the connectors stay Unavailable"),
    _fault("TC_G_13_CS", "station_inoperative_to_inoperative_available", "Reports a connector Available although it stays inoperative.",
           "the connectors stay Unavailable"),
    preconditions="State is Unavailable",
)
async def tc_g_13_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _inoperative(ctx, evse=None, expect="Accepted", label="G13 setup")
    await _inoperative(ctx, evse=None, expect="Accepted", label="G13")
    last = _last_status(ctx)
    ctx.check("the connectors stay Unavailable", bool(last) and last[2] == "Unavailable", f"statuses={_statuses(ctx)}")


@_g(
    "TC_G_14_CS", "Table 172", "Change Availability Charging Station - With ongoing transaction",
    "Making the whole station inoperative while busy is Scheduled, then applied.",
    "G04.FR.01, G04.FR.02, G04.FR.03, G04.FR.05, G04.FR.06",
    ("ChangeAvailabilityResponse status is Scheduled", "the connector is reported Unavailable once the transaction has ended"),
    _fault("TC_G_14_CS", "scheduled_station_never_applied", "Answers Scheduled but never reports the connectors Unavailable.",
           "the connector is reported Unavailable once the transaction has ended"),
    preconditions="State is EnergyTransferStarted",
)
async def tc_g_14_cs(ctx: CaseContext) -> None:
    # Edition 4 validates the Unavailable report after each transaction-ending step, so this
    # case checks it at the step that ends the transaction and again at the EV's departure.
    await _scheduled_case(ctx, evse=None, label="G14", per_step=ctx.part6_edition >= 4)


@_g(
    "TC_G_15_CS", "Table 173", "Change Availability Connector - Operative to operative",
    "An operative connector answered Operative stays Available.",
    "G03.FR.01, G03.FR.02, G03.FR.03, G03.FR.04",
    ("ChangeAvailabilityResponse status is Accepted", "no connector is reported Unavailable"),
    _fault("TC_G_15_CS", "connector_operative_to_operative_unavailable", "Reports the connector Unavailable although nothing changed.",
           "no connector is reported Unavailable"),
)
async def tc_g_15_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    before = await _operative(ctx, evse={"id": 1, "connectorId": 1}, label="G15")
    ctx.check("no connector is reported Unavailable", not any(s[2] == "Unavailable" for s in _statuses(ctx, before)),
              f"statuses={_statuses(ctx, before)}")


@_g(
    "TC_G_16_CS", "Table 174", "Change Availability Connector - Inoperative to inoperative",
    "An inoperative connector stays Unavailable and is answered Accepted.",
    "G03.FR.01, G03.FR.02, G03.FR.03, G03.FR.04",
    ("ChangeAvailabilityResponse status is Accepted", "the connector stays Unavailable"),
    _fault("TC_G_16_CS", "connector_inoperative_to_inoperative_available", "Reports the connector Available although it stays inoperative.",
           "the connector stays Unavailable"),
    preconditions="State is Unavailable",
)
async def tc_g_16_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _inoperative(ctx, evse={"id": 1, "connectorId": 1}, expect="Accepted", label="G16 setup")
    await _inoperative(ctx, evse={"id": 1, "connectorId": 1}, expect="Accepted", label="G16")
    last = _last_status(ctx)
    ctx.check("the connector stays Unavailable", bool(last) and last[2] == "Unavailable", f"statuses={_statuses(ctx)}")


@_g(
    "TC_G_17_CS", "Table 175", "Change Availability Connector - With ongoing transaction",
    "Making a busy connector inoperative is Scheduled, then applied to that connector.",
    "G03.FR.01, G03.FR.02, G03.FR.04, G03.FR.05",
    ("ChangeAvailabilityResponse status is Scheduled", "that connector is reported Unavailable once the transaction has ended"),
    _fault("TC_G_17_CS", "scheduled_connector_never_applied", "Answers Scheduled but never reports the connector Unavailable.",
           "G17: the connector is reported Unavailable once the transaction has ended"),
    preconditions="State is EnergyTransferStarted",
)
async def tc_g_17_cs(ctx: CaseContext) -> None:
    await _scheduled_case(ctx, evse={"id": 1, "connectorId": 1}, label="G17")
    if ctx.part6_edition >= 4:
        # Edition 4 requires the AvailabilityState NotifyEvent's component to carry the EVSE
        # object, with the configured evseId and connectorId. Edition 3 asked for the
        # component name only.
        events = [
            event
            for frame in ctx.cp_calls("NotifyEvent")
            for event in (frame.payload or {}).get("eventData") or []
            if (event.get("component") or {}).get("name") == "Connector"
            and (event.get("variable") or {}).get("name") == "AvailabilityState"
        ]
        named = [
            event
            for event in events
            if ((event.get("component") or {}).get("evse") or {}).get("id") == 1
            and ((event.get("component") or {}).get("evse") or {}).get("connectorId") == 1
        ]
        ctx.check(
            "G17: the AvailabilityState NotifyEvent names the EVSE and connector in its component",
            bool(named),
            f"components={[event.get('component') for event in events]}",
        )


async def _persist_case(ctx: CaseContext, *, evse: dict | None, label: str) -> None:
    await common.booted(ctx)
    await _inoperative(ctx, evse=evse, expect="Accepted", label=f"{label} setup")
    before = len(ctx.cp_calls("StatusNotification"))
    await ctx.send("Reset", {"type": "Immediate"})
    await ctx.settle(1.5)
    reported = _statuses(ctx, before)
    ctx.check(
        f"{label}: the connectors report Unavailable again after the reboot",
        bool(reported) and any(s[2] == "Unavailable" for s in reported),
        f"statuses={reported}",
    )


@_g(
    "TC_G_18_CS", "Table 176", "Change Availability EVSE - state persists across reboot",
    "An EVSE made inoperative is still Unavailable after a reboot.",
    "G03.FR.08, G01.FR.01",
    ("the connectors report Unavailable again after the reboot",),
    _fault("TC_G_18_CS", "evse_unavailable_lost_on_reboot", "Forgets the inoperative EVSE across a reboot.",
           "the connectors report Unavailable again after the reboot"),
    configure=_two_connectors,
    preconditions="state is Unavailable",
    boot_connector_status="Unavailable",
)
async def tc_g_18_cs(ctx: CaseContext) -> None:
    await _persist_case(ctx, evse={"id": 1}, label="G18")


@_g(
    "TC_G_19_CS", "Table 177", "Change Availability Connector - state persists across reboot",
    "A connector made inoperative is still Unavailable after a reboot.",
    "G03.FR.08",
    ("the connectors report Unavailable again after the reboot", "the boot sends a StartupOfTheDevice or ResetOrReboot security event"),
    _fault("TC_G_19_CS", "connector_unavailable_lost_on_reboot", "Forgets the inoperative connector across a reboot.",
           "the connectors report Unavailable again after the reboot"),
    preconditions="state is Unavailable",
    boot_connector_status="Unavailable",
    notes=(
        "The mechanical Edition 3 to Edition 4 classification marks this case BOTH with four new "
        "assertions. The only difference in the two editions is where the pre-state is recorded: "
        "Edition 3 lists \"state is Unavailable\" under Memory state, Edition 4 lists it under "
        "Reusable state(s). Main test scenario, Tool validations and Post scenario validations are "
        "identical, so Edition 4 adds no assertion and this case's Edition 3 checks are its Edition 4 "
        "checks. It left the not-yet-encoded list as a classification error, not as encoded work."
    ),
)
async def tc_g_19_cs(ctx: CaseContext) -> None:
    await _persist_case(ctx, evse={"id": 1, "connectorId": 1}, label="G19")
    types = [f.payload.get("type") for f in ctx.cp_calls("SecurityEventNotification")]
    ctx.check(
        "the boot sends a StartupOfTheDevice or ResetOrReboot security event",
        any(t in ("StartupOfTheDevice", "ResetOrReboot") for t in types),
        f"types={types}",
    )


@_g(
    "TC_G_21_CS", "Table 178", "Change Availability Charging Station - state persists across reboot",
    "A station made inoperative is still Unavailable after a reboot.",
    "G04.FR.09",
    ("the connectors report Unavailable again after the reboot",),
    _fault("TC_G_21_CS", "station_unavailable_lost_on_reboot", "Forgets the inoperative station across a reboot.",
           "the connectors report Unavailable again after the reboot"),
    configure=_two_connectors,
    preconditions="State is Unavailable",
    boot_connector_status="Unavailable",
)
async def tc_g_21_cs(ctx: CaseContext) -> None:
    await _persist_case(ctx, evse=None, label="G21")


@case(
    id="TC_G_20_CS",
    block=BLOCK,
    table="Table 347",
    title="Connector status Notification - Lock Failure",
    part6=f"{DOC} Table 347, TC_G_20_CSMS",
    purpose="A failed connector plug retention lock is reported as a problem on that variable, and the station "
            "does not start a charge through it.",
    requirements="G05.FR.01, G05.FR.02",
    preconditions="the EV driver is authorized and the connector lock fails",
    assertions=(
        "the station reports the lock problem as an event",
        "the event names the lock component and variable with the value true",
        "no charge starts through that connector",
    ),
    fault=FaultSpec(
        name="lock_failure_charges_anyway",
        description="Starts a charge although the connector lock has failed.",
        expected_case="TC_G_20_CS",
        expected_check="G20: no charge starts through that connector",
        station_switch="lock_failure_charges_anyway",
    ),
    # The lock is a physical mechanism: an external station cannot be asked to fail it, and
    # the attribute the case reaches for is not on ExternalChargePoint, so without this the
    # case is attempted and errors instead of being marked as needing a rig.
    needs_physical_action=True,
)
async def tc_g_20_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    # The lock fails before the driver's token is presented, which is when the station would start.
    await ctx.cp.connector_lock_failure()
    await common.authorized(ctx)
    await ctx.settle(0.5)
    events = [
        event
        for frame in ctx.cp_calls("NotifyEvent")
        for event in (frame.payload or {}).get("eventData") or []
    ]
    lock = [
        event
        for event in events
        if ((event.get("component") or {}).get("name") == "ConnectorPlugRetentionLock")
        and ((event.get("variable") or {}).get("name") == "Problem")
    ]
    ctx.check("G20: the station reports the lock problem as an event", bool(lock), f"events={events}")
    ctx.check(
        "G20: the event names the lock component and variable with the value true",
        bool(lock) and lock[-1].get("actualValue") == "true" and lock[-1].get("trigger") == "Delta",
        f"event={lock[-1] if lock else None}",
    )
    # The cable goes in without asserting the connector's status: a station whose lock has
    # failed reports Faulted when the cable is plugged, and this case's assertions are about
    # the lock and about no charge starting, not about Occupied.
    await ctx.cp.enter_parking_bay()
    await ctx.cp.plug_in()
    await ctx.settle(0.2)
    await ctx.cp.start_energy_transfer()
    await ctx.settle(0.4)
    # The wire, not the station's own bookkeeping: ctx.cp.transaction is the reference
    # station's object, which an external station does not have, and a station whose start
    # point is Authorized or EVConnected legitimately has a transaction open while it still
    # refuses to charge through a connector whose lock has failed. What the document asks for
    # is that no TransactionEvent reports the session charging.
    states = [
        (event.get("transactionInfo") or {}).get("chargingState")
        for frame in ctx.cp_calls("TransactionEvent")
        for event in [frame.payload or {}]
    ]
    ctx.check(
        "G20: no charge starts through that connector",
        "Charging" not in states,
        f"chargingStates={states}",
    )
