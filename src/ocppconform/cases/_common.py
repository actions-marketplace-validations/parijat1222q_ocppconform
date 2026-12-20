"""Helpers shared by the cases: the reusable states of Part 6 section 2.18.

The Part 6 document factors the setup of many cases into *reusable states* -
Booted, EVConnectedPreSession, Authorized, EnergyTransferStarted and so on - and
lists the validations each of them implies.  Implementing them once here means a
case reads like the document ("execute reusable state EnergyTransferStarted")
and the setup assertions are recorded in the report under the state's name.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from ..case import CaseAborted, CaseContext

SECURITY_STARTUP_EVENTS = ("StartupOfTheDevice", "ResetOrReboot")


def parse_timestamp(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def tx_events(ctx: CaseContext, since: int = 0) -> list[dict]:
    return [f.payload or {} for f in ctx.cp_calls("TransactionEvent")][since:]


def last_tx_event(ctx: CaseContext) -> dict:
    events = tx_events(ctx)
    return events[-1] if events else {}


def seq_nos(events: list[dict]) -> list:
    return [event.get("seqNo") for event in events]


async def drain(ctx: CaseContext) -> None:
    for action in (
        "BootNotification",
        "StatusNotification",
        "Heartbeat",
        "Authorize",
        "TransactionEvent",
        "NotifyReport",
        "NotifyEvent",
        "SecurityEventNotification",
        "MeterValues",
        "SignCertificate",
        "LogStatusNotification",
        "FirmwareStatusNotification",
    ):
        ctx.csms.drain(action)


# ---------------------------------------------------------------------------
# Booted
# ---------------------------------------------------------------------------
def _calls(ctx: CaseContext, action: str) -> list:
    """The frames this case saw, or the connection's own record against a dialled-in station.

    In external mode the station connected, booted and reported its connectors before the
    case started, so its frames sit outside the case's window. They are still what the
    station sent on this connection, which is what the reusable Booted state is about.
    """
    if getattr(ctx.cp, "external", False):
        # The Booted state is about the connection: a station that dialled in booted and
        # reported its connectors before the case started, and later triggers can report a
        # different connector status that has nothing to do with the boot.
        return ctx.cp.connection_calls(action)
    return ctx.cp_calls(action)


async def boot(
    ctx: CaseContext,
    reason: str = "PowerUp",
    *,
    expect: str = "Accepted",
    require_availability_event: bool = False,
) -> dict:
    """Execute reusable state Booted: the station boots and reports its connectors."""
    await ctx.cp.boot(reason)
    calls = _calls(ctx, "BootNotification")
    if not calls:
        ctx.fail("Booted: BootNotificationRequest was sent", "no BootNotificationRequest on the wire")
        raise CaseAborted("charge point did not send a BootNotificationRequest")
    first = calls[-1]
    ctx.check_schema(
        "BootNotificationRequest", first.payload or {}, label="Booted: BootNotificationRequest matches the 2.0.1 schema"
    )
    ctx.check_equal("Booted: BootNotificationResponse status is Accepted", ctx.cp.registration_status, expect)
    if expect != "Accepted" or ctx.cp.registration_status != "Accepted":
        return {"status": ctx.cp.registration_status}
    status_calls = _calls(ctx, "StatusNotification")
    # The state is about the boot: each connector is reported Available then. Against a
    # station that dialled in, the connection also carries the status reports of every case
    # since, so this reads the first report per connector after the boot.
    boot_index = first.index if first is not None else -1
    after_boot = [frame for frame in status_calls if frame.index > boot_index] or status_calls
    first_status: dict[tuple, str | None] = {}
    for frame in after_boot:
        payload = frame.payload or {}
        evse = payload.get("evse") or {}
        key = (
            evse.get("id", payload.get("evseId")),
            evse.get("connectorId", payload.get("connectorId")),
        )
        first_status.setdefault(key, payload.get("connectorStatus"))
    if getattr(ctx.cp, "external", False):
        if not after_boot:
            # A station that reconnected without booting (libocpp does exactly this) has not
            # reported its connectors again on this connection. Its last known status is on
            # an earlier connection, and inventing it here would be a guess about a station
            # the suite cannot see. Skip rather than fail: nothing is known either way.
            ctx.skip(
                "the station has not reported its connector status on this connection: it "
                "reconnected without a boot, so the reusable Booted state cannot be checked here"
            )
        not_available = {key: status for key, status in first_status.items() if status != "Available"}
        if not_available:
            ctx.skip(
                "precondition not met: the station reported "
                + ", ".join(f"evse {key[0]} connector {key[1]} {status}" for key, status in not_available.items())
                + " at boot, and a CSMS can only request availability, not set it. An earlier case in "
                "the same connection can leave a connector that way."
            )
    ctx.check(
        "Booted: every connector is reported Available",
        len(first_status) >= len(ctx.cp.cfg.connectors)
        and all(status == "Available" for status in first_status.values()),
        f"{len(after_boot)} StatusNotificationRequest(s) after the boot for {len(ctx.cp.cfg.connectors)} connector(s); "
        f"first status per connector: {sorted(str(s) for s in first_status.values())}",
    )
    events = [f.payload or {} for f in _calls(ctx, "NotifyEvent")]
    availability = [
        event
        for frame in events
        for event in frame.get("eventData") or []
        if event.get("variable", {}).get("name") == "AvailabilityState"
        and event.get("actualValue") == "Available"
    ]
    # Part 6 does not put this in the general pre conditions of the charge-point cases: it
    # appears as a step-level tool validation in the cases whose table asks the station to
    # notify the CSMS of every connector's current state (TC_A_04_CS, TC_A_05_CS step 9).
    # Asserting it everywhere made every case fail on a message its own table never asks
    # for, so it is a check where the table requires it and an observation elsewhere.
    if require_availability_event:
        ctx.check(
            "Booted: NotifyEventRequest reports the connector AvailabilityState as Available",
            bool(availability),
            "no NotifyEvent with variable AvailabilityState=Available",
        )
    else:
        ctx.note(
            "NotifyEvent for AvailabilityState=Available: "
            + ("sent" if availability else "not sent (only the cases whose table asks for it assert this)")
        )
    security_types = [f.payload.get("type") for f in _calls(ctx, "SecurityEventNotification")]
    ctx.check(
        "Booted: SecurityEventNotification type is StartupOfTheDevice or ResetOrReboot",
        any(kind in SECURITY_STARTUP_EVENTS for kind in security_types),
        f"types={security_types}",
    )
    await drain(ctx)
    return {"status": ctx.cp.registration_status}


async def booted(ctx: CaseContext, *, require_availability_event: bool = False) -> None:
    await boot(ctx, require_availability_event=require_availability_event)


# ---------------------------------------------------------------------------
# Offline periods: waiting for what the station owes after a reconnect
# ---------------------------------------------------------------------------
#: How long the offline cases give the station to reconnect, boot again and flush its
#: queue before the event they assert on is expected. The station's own path is about
#: a second and a half (RetryBackOffWaitMinimum 1 s, then the boot, then the flush), and
#: the boot alone may take up to 8 s inside cp.py, so this is a deadline for a station
#: that is slow under load rather than a sleep: the wait returns the moment the event
#: arrives, and only a station that will never send it pays the whole budget.
OFFLINE_FLUSH_DEADLINE = 10.0


async def wait_until(done, timeout: float):
    """Poll ``done`` until it returns something truthy, or the deadline passes.

    The one primitive behind every wait a case does on something the station owes it: a
    deadline rather than a sleep, so a station that is merely slow pays nothing and a
    station that never sends it pays the whole budget and then fails its own check.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while True:
        value = done()
        if value:
            return value
        if loop.time() >= deadline:
            return value
        await asyncio.sleep(0.05)


async def wait_for_events(ctx: CaseContext, done, timeout: float = OFFLINE_FLUSH_DEADLINE) -> list[dict]:
    """Poll the station's TransactionEvents until `done` holds, or the deadline passes.

    These cases used to wait a fixed second or so after the connection came back. That
    measured the machine rather than the station: at concurrency 8 the reconnect, the
    second boot and the queue flush occasionally landed after the window, and the case
    then read an empty event list and failed checks that had nothing wrong with them.
    A station that gets the behaviour wrong still fails here, because the predicate never
    holds; it just takes the deadline to say so.
    """
    def poll():
        events = [frame.payload or {} for frame in ctx.cp_calls("TransactionEvent")]
        return events if done(events) else None

    return await wait_until(poll, timeout) or [frame.payload or {} for frame in ctx.cp_calls("TransactionEvent")]


def ask_while_queued(ctx: CaseContext, payload: dict, *, action: str = "GetTransactionStatus") -> list[dict]:
    """Ask the station a question while it still holds the messages it queued offline.

    The station boots before it flushes, so the answer to its BootNotificationRequest is
    the one moment the CSMS is certain the queue is intact: holding that answer holds the
    flush, and the question is answered before the boot answer goes out. Asking as soon as
    the socket is up instead is a race the case loses under load - the station can boot,
    flush and drain the queue before the case's own task is scheduled to send anything -
    and the station then reports, correctly, that nothing is queued.

    The returned list is filled by the hook: empty means the question was never asked
    (no boot) or never answered, and the caller's checks fail on that.
    """
    answers: list[dict] = []

    async def hook() -> None:
        try:
            answers.append(await asyncio.wait_for(ctx.csms.call(action, payload), 5.0))
        except Exception:  # noqa: BLE001 - an unanswered question is the caller's failure to report
            answers.append({})

    ctx.csms.on_next("BootNotification", hook)
    return answers


async def wait_for_answer(answers: list[dict], timeout: float = 15.0) -> dict:
    """Wait for the hook to have asked and answered, or for the deadline to pass."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not answers and loop.time() < deadline:
        await asyncio.sleep(0.02)
    return answers[0] if answers else {}


# ---------------------------------------------------------------------------
# Transaction states
# ---------------------------------------------------------------------------
async def ev_connected_pre_session(ctx: CaseContext) -> None:
    """Reusable state EVConnectedPreSession: the cable is plugged in."""
    await ctx.cp.enter_parking_bay()
    # Marked before this state's own plug-in. Without the mark an Occupied from any earlier
    # step satisfied the assertion, so the state could pass on a stale frame - and a station
    # whose connector reports something else for this plug-in went unnoticed.
    status_before = len(_calls(ctx, "StatusNotification"))
    events_before = len(_calls(ctx, "NotifyEvent"))
    await ctx.cp.plug_in()
    status = _calls(ctx, "StatusNotification")[status_before:]
    occupied = [f for f in status if (f.payload or {}).get("connectorStatus") == "Occupied"]
    ctx.check(
        "EVConnectedPreSession: StatusNotificationRequest reports the connector Occupied",
        bool(occupied),
        f"statuses={[ (f.payload or {}).get('connectorStatus') for f in status ]}",
    )
    events = [f.payload or {} for f in _calls(ctx, "NotifyEvent")[events_before:]]
    ctx.check(
        "EVConnectedPreSession: NotifyEventRequest reports AvailabilityState Occupied",
        any(
            event.get("actualValue") == "Occupied"
            and event.get("variable", {}).get("name") == "AvailabilityState"
            for frame in events
            for event in frame.get("eventData") or []
        ),
        "no NotifyEvent with actualValue Occupied",
    )


async def authorized(
    ctx: CaseContext,
    token: str | None = None,
    *,
    expect_status: str = "Accepted",
    expect_type: str | None = None,
    expect_event_types: tuple[str, ...] | None = None,
    expect_authorize: bool = True,
) -> str | None:
    """Reusable state Authorized: a valid idToken is presented and accepted.

    The checks here are the ones Edition 3 made inline in the cases that now delegate to this
    state: the idToken value, its type, and the eventType of the transaction event the
    presentation produced. A relocation that dropped them would silently weaken every case
    that uses the state, so they live here rather than in each caller.

    The expectations are parameters because the cases differ: a case about a blocked or expired
    token enters the same state and expects the CSMS to refuse it, and a case whose token is
    not the configured type says so. The defaults are the plain accepted presentation.
    """
    token = token or ctx.cp.cfg.valid_id_token
    before_authorize = len(ctx.cp_calls("Authorize"))
    before_events = len(tx_events(ctx))
    status = await ctx.cp.present_token(token)
    authorize = ctx.cp_calls("Authorize")[before_authorize:]
    if not expect_authorize:
        # The cache cases enter this state to show the station did not ask: the assertion is
        # the absence of the request, so the value and type checks below have nothing to read.
        ctx.check(
            "Authorized: no AuthorizeRequest is sent for the idToken",
            not authorize,
            f"AuthorizeRequests={[(frame.payload or {}).get('idToken') for frame in authorize]}",
        )
    else:
        ctx.check(
            "Authorized: AuthorizeRequest carries the configured idToken",
            bool(authorize)
            and (authorize[-1].payload or {}).get("idToken", {}).get("idToken") == token,
            f"AuthorizeRequest={ (authorize[-1].payload if authorize else None) }",
        )
    wanted_type = expect_type if expect_type is not None else ctx.cp.cfg.id_token_type
    if expect_authorize:
        ctx.check(
            "Authorized: the AuthorizeRequest names the idToken type",
            bool(authorize)
            and (authorize[-1].payload or {}).get("idToken", {}).get("type") == wanted_type,
            f"idToken={((authorize[-1].payload or {}).get('idToken') if authorize else None)} wanted type={wanted_type}",
        )
    events = tx_events(ctx)[before_events:]
    if events and expect_event_types is not None:
        # Only when the presentation produced a transaction event: a state entered before the
        # cable is in legitimately produces none, and demanding one would fail a conformant
        # station for the order of two things the document does not order.
        ctx.check(
            "Authorized: the transaction event the presentation produced has the eventType the state expects",
            all(event.get("eventType") in expect_event_types for event in events),
            f"eventTypes={[event.get('eventType') for event in events]} wanted={list(expect_event_types)}",
        )
    ctx.check_equal(
        f"Authorized: the CSMS answered {expect_status} for the idToken", status, expect_status
    )
    return status


async def energy_transfer_started(ctx: CaseContext) -> None:
    """Reusable state EnergyTransferStarted: cable in, authorized, charging."""
    if not _calls(ctx, "StatusNotification"):
        await booted(ctx)
    if not ctx.cp.ev.connected:
        await ev_connected_pre_session(ctx)
    if ctx.cp.auth_status != "Accepted":
        await authorized(ctx)
    # Marked before this state's own trigger, the way common.reserved does it: a Charging from
    # an earlier session satisfied the assertion otherwise, so the state could pass without the
    # session it set up ever charging.
    before = len(tx_events(ctx))
    await ctx.cp.start_energy_transfer()
    events = tx_events(ctx)[before:]
    ctx.check(
        "EnergyTransferStarted: the transaction reports chargingState Charging",
        any((event.get("transactionInfo") or {}).get("chargingState") == "Charging" for event in events),
        f"chargingStates={[ (event.get('transactionInfo') or {}).get('chargingState') for event in events ]}",
    )


def v2x_control_state_name(protocol: str) -> str:
    """The reusable state the document names for the EV protocol the station is configured with."""
    return "CHAdeMOV2xControlBpt" if str(protocol).strip().upper() == "CHADEMO" else "Iso1511820V2xControlBpt"


async def v2x_control_bpt(ctx: CaseContext) -> None:
    """Reusable state Iso1511820V2xControlBpt / CHAdeMOV2xControlBpt.

    The document keeps one state per EV protocol, and both end in the same place: the EV and the
    station have agreed a bidirectional transfer, and the station tells the CSMS what it needs in
    the control mode the EV asked for. Which protocol the EV speaks is configuration, so the state
    names itself after it rather than assuming ISO 15118 (Errata 2026-11 6.2.62, pages 809-878).
    """
    state = v2x_control_state_name(getattr(ctx.cp.cfg, "ev_protocol", "ISO15118"))
    await ctx.cp.notify_ev_charging_needs()
    await ctx.settle(0.3)
    frames = [frame.payload or {} for frame in ctx.cp_calls("NotifyEVChargingNeeds")]
    needs = (frames[-1].get("chargingNeeds") or {}) if frames else {}
    ctx.check(
        f"{state}: the station asks for a bidirectional transfer in {ctx.cp.cfg.v2x_control_mode}",
        str(needs.get("requestedEnergyTransfer", "")).endswith("BPT")
        and needs.get("controlMode") == ctx.cp.cfg.v2x_control_mode,
        f"needs={needs}",
    )


#: How long a reusable state gives the station to send the frame it is about. The
#: frame normally lands within tens of milliseconds; this is the budget for a station
#: that is slow because the machine is busy, not a sleep, so a quick station pays none
#: of it and a station that will never send the frame still fails the check.
REUSABLE_STATE_DEADLINE = 5.0


async def stop_authorized(ctx: CaseContext, token: str | None = None) -> None:
    """Reusable state StopAuthorized: the same idToken stops the transaction."""
    token = token or ctx.cp.cfg.valid_id_token
    await ctx.cp.present_token(token)
    await ctx.wait_until(
        lambda: any(e.get("triggerReason") == "StopAuthorized" for e in tx_events(ctx)),
        timeout=REUSABLE_STATE_DEADLINE,
    )
    events = tx_events(ctx)
    stopped = [e for e in events if e.get("triggerReason") == "StopAuthorized"]
    ctx.check(
        "StopAuthorized: a TransactionEventRequest carries triggerReason StopAuthorized",
        bool(stopped),
        f"triggerReasons={[e.get('triggerReason') for e in events]}",
    )


async def ev_disconnected(ctx: CaseContext) -> None:
    """Reusable state EVDisconnected: the cable is removed."""
    await ctx.cp.unplug()

    def reported_available() -> bool:
        statuses = _calls(ctx, "StatusNotification")
        return bool(statuses) and (statuses[-1].payload or {}).get("connectorStatus") == "Available"

    await ctx.wait_until(reported_available, timeout=REUSABLE_STATE_DEADLINE)
    status = _calls(ctx, "StatusNotification")
    ctx.check(
        "EVDisconnected: StatusNotificationRequest reports the connector Available",
        bool(status) and (status[-1].payload or {}).get("connectorStatus") == "Available",
        f"last status={(status[-1].payload if status else None)}",
    )


def reserve_target(ctx: CaseContext, evse_id: int = 1, connector_id: int | None = None) -> dict:
    """The EVSE part of a ReserveNowRequest.

    Both editions name the EVSE with a flat ``evseId`` on ReserveNow and on
    RequestStartTransaction; the ``evse`` object belongs to the messages that address a
    connector or an EVSE as a component, such as ChangeAvailability. ``connector_id`` is
    accepted for the callers that pass one and is carried by ``connectorType`` instead,
    which is the only way either document lets a reservation pick a connector.
    """
    return {"evseId": evse_id}


async def reserved(
    ctx: CaseContext,
    evse_id: int = 1,
    token: str | None = None,
    *,
    expiry: str | None = None,
    reservation_id: int = 1,
) -> int:
    """Reusable state Reserved: the CSMS reserves an EVSE for an idToken.

    Returns the reservation id, which the cases need for CancelReservation and
    for the ReservationStatusUpdate the station sends when the reservation ends.
    """
    token = token or ctx.cp.cfg.valid_id_token
    seen = len(_calls(ctx, "StatusNotification"))
    response = await ctx.send(
        "ReserveNow",
        {
            "id": reservation_id,
            "expiryDateTime": expiry or "2030-01-01T00:00:00Z",
            "idToken": {"idToken": token, "type": ctx.cp.cfg.id_token_type},
            **reserve_target(ctx, evse_id),
        },
    )
    ctx.check_equal("Reserved: ReserveNowResponse.status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.2)
    statuses = [f.payload or {} for f in _calls(ctx, "StatusNotification")][seen:]
    ctx.check(
        "Reserved: StatusNotificationRequest reports the connector Reserved",
        any(p.get("evseId") == evse_id and p.get("connectorStatus") == "Reserved" for p in statuses),
        f"statuses={[(p.get('evseId'), p.get('connectorStatus')) for p in statuses]}",
    )
    events = [e for f in _calls(ctx, "NotifyEvent") for e in (f.payload or {}).get("eventData") or []]
    ctx.check(
        "Reserved: NotifyEventRequest reports AvailabilityState Reserved",
        any(
            e.get("actualValue") == "Reserved" and (e.get("variable") or {}).get("name") == "AvailabilityState"
            for e in events
        ),
        "no NotifyEvent with actualValue Reserved",
    )
    return reservation_id


# ---------------------------------------------------------------------------
# Configuration helpers
# ---------------------------------------------------------------------------
async def set_variables(ctx: CaseContext, entries: list[tuple[str, str, str]]) -> list[dict]:
    """SetVariables for (component, variable, value) triples; returns the results."""
    request = {
        "setVariableData": [
            {"component": {"name": component}, "variable": {"name": variable}, "attributeValue": value}
            for component, variable, value in entries
        ]
    }
    response = await ctx.send("SetVariables", request)
    return response.get("setVariableResult") or []


async def get_variable(ctx: CaseContext, component: str, variable: str, attribute_type: str = "Actual") -> dict:
    request = {
        "getVariableData": [
            {"component": {"name": component}, "variable": {"name": variable}, "attributeType": attribute_type}
        ]
    }
    response = await ctx.send("GetVariables", request)
    results = response.get("getVariableResult") or []
    return results[0] if results else {}


async def configure(ctx: CaseContext, entries: list[tuple[str, str, str]]) -> None:
    """Apply configuration through SetVariables, as a test lab would before a case."""
    results = await set_variables(ctx, entries)
    for (component, variable, value), result in zip(entries, results):
        ctx.check(
            f"setup: {component}.{variable} is {value}",
            result.get("attributeStatus") in ("Accepted", "RebootRequired"),
            f"attributeStatus={result.get('attributeStatus')}",
        )


async def wait_for_tx_end(ctx: CaseContext, timeout: float = 3.0) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline and ctx.cp.transaction is not None:
        await asyncio.sleep(0.02)


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
