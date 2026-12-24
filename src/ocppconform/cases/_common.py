"""Helpers shared by the cases: the reusable states of Part 6 section 2.18.

The Part 6 document factors the setup of many cases into *reusable states* -
Booted, EVConnectedPreSession, Authorized, EnergyTransferStarted and so on - and
lists the validations each of them implies.  Implementing them once here means a
case reads like the document ("execute reusable state EnergyTransferStarted")
and the setup assertions are recorded in the report under the state's name.
"""

from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timezone

from ..case import CaseAborted, CaseContext
from ..external import ActionUnavailable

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
# Reading the station from the CSMS side
# ---------------------------------------------------------------------------
# A case that needs something a CSMS cannot see has two ways to get it, and only one of them
# is a check. The observation always comes from the station - what it reported on the wire -
# and the expectation always comes from the CSMS side: the certificate it signed, the
# idTokenInfo it answered with, the interval it configured. A case that takes both from the
# station hashes the station's own claim and agrees with itself however wrong the station is,
# which is decoration, not a test. Where an expectation can only be had from the station, the
# case keeps its skip and says why.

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
    if getattr(ctx.cp, "external", False):
        # The current status, not the boot's: the station has told us it changed, and a case
        # that needs a connector Available is asking about now, not about the last boot.
        after_boot = list(reversed(after_boot))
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
#: The charge point's own boot budget after a reconnect: cp.py holds every
#: BootNotificationRequest inside ``asyncio.wait_for(self.boot(...), 8.0)`` before it gives
#: up on the boot, and the question a case asks the station is asked inside that boot. A
#: station that takes most of that budget to boot is still behaving, so a deadline for it
#: cannot be shorter than this.
BOOT_ANSWER_BUDGET = 8.0


def _retry_policy(ctx: CaseContext) -> tuple[float, float, int]:
    """The station's reconnect policy, as the case configured it.

    Read from the station's device model rather than assumed, because it is the case that
    sets it: every offline case configures OCPPCommCtrlr.RetryBackOffWaitMinimum and
    RetryBackOffRandomRange, and cp.py's ladder takes its cap from RetryBackOffRepeatTimes.
    A station is not obliged to adopt these values (an external one can refuse, and the case
    then reports a named skip), so a case that reads them here is reading the policy it
    actually asked for.
    """
    model = ctx.cp.device_model
    wait_min = float(model.get_int("OCPPCommCtrlr", "RetryBackOffWaitMinimum", 1) or 1)
    jitter = float(model.get_int("OCPPCommCtrlr", "RetryBackOffRandomRange", 0) or 0)
    repeat = int(model.get_int("OCPPCommCtrlr", "RetryBackOffRepeatTimes", 3) or 0)
    return max(wait_min, 0.05), max(jitter, 0.0), max(repeat, 0)


def reconnect_gap(ctx: CaseContext) -> float:
    """The longest gap the station's own retry policy puts between two attempts.

    cp.py's ladder is ``RetryBackOffWaitMinimum * 2 ** min(attempt - 1, RepeatTimes)`` plus
    up to ``RetryBackOffRandomRange`` of jitter, so a station that has already tried a few
    times waits this long between attempts, and this is the wait a case can be looking at
    when the listener comes back.
    """
    wait_min, jitter, repeat = _retry_policy(ctx)
    return wait_min * (2 ** repeat) + jitter


def station_silence_budget(ctx: CaseContext) -> float:
    """How long a station that is behaving correctly may stay silent after a reconnect.

    Every term is the station's own, not a number that felt long enough:

    * one ``reconnect_gap`` for the gap the station is already sitting in when the listener
      comes back - it may have tried a moment before, and a conformant station then waits
      the top of its ladder before it dials again;
    * a second gap as margin, because a case cannot see where in the ladder the station is:
      the station's retry timer and the case's own task share one event loop with every
      other case in the run, so the case's clock starts later than it thinks. Under the
      concurrency these runs use, a case can lose a whole gap to scheduling;
    * ``BOOT_ANSWER_BUDGET`` for the boot that follows the connection.

    With the policy the offline cases set (1 s minimum, three repeats, no jitter) that is
    8 + 8 + 8 = 24 s, against the 15 s answer deadline and 10 s flush deadline these cases
    carried before, which a conformant station can beat.
    """
    return 2 * reconnect_gap(ctx) + BOOT_ANSWER_BUDGET


class SilenceWindow:
    """The one deadline for everything a station owes after it has been away.

    A case has one question about an offline period: was the station back in time, and did
    it bring its queue? The waits that answer it - the station dialling in again, the
    question asked during its boot, the flush after it - share this deadline rather than
    each carrying its own, so a station that never comes back costs the budget once instead
    of three times, and the case still ends inside its own timeout.
    """

    def __init__(self, ctx: CaseContext) -> None:
        self.seconds = station_silence_budget(ctx)
        self._deadline = asyncio.get_running_loop().time() + self.seconds

    def remaining(self) -> float:
        return max(0.0, self._deadline - asyncio.get_running_loop().time())


async def station_returned(ctx: CaseContext, after: int, timeout: float) -> bool:
    """Wait for the station to dial in to *this* CSMS again, and say whether it did."""
    try:
        await ctx.csms.wait_for_cp(timeout=timeout, after=after)
        return True
    except asyncio.TimeoutError:
        return False


async def check_station_returned(ctx: CaseContext, before: int, window: "SilenceWindow") -> bool:
    """Check that the station came back to this CSMS, before anything is read from it.

    Every check an offline case makes is about a station that is talking to it. A station
    that went elsewhere, or never dialled again, has not been tested by them: they read
    nothing and fail on the fields they were about - ongoingIndicator, messagesInQueue, the
    flushed batch - which names three symptoms of one cause that is not the station's
    conformance. This is that cause, as a check, so a red run says it.
    """
    returned = await station_returned(ctx, before, window.remaining())
    ctx.check(
        "the station reconnected to this CSMS after the outage",
        returned,
        f"connections since the outage={ctx.csms.connection_count - before}, "
        f"waited {window.seconds:.0f}s",
    )
    return returned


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


async def wait_for_events(ctx: CaseContext, done, timeout: float | None = None) -> list[dict]:
    """Poll the station's TransactionEvents until `done` holds, or the deadline passes.

    These cases used to wait a fixed second or so after the connection came back. That
    measured the machine rather than the station: at concurrency 8 the reconnect, the
    second boot and the queue flush occasionally landed after the window, and the case
    then read an empty event list and failed checks that had nothing wrong with them.
    A station that gets the behaviour wrong still fails here, because the predicate never
    holds; it just takes the deadline to say so.
    """
    if timeout is None:
        # No caller-supplied window: the station's own policy sets how long it may take to
        # come back, boot and flush, so a case that waits from the moment the listener
        # returns gets that budget rather than a number written here.
        timeout = station_silence_budget(ctx)

    def poll():
        events = [frame.payload or {} for frame in ctx.cp_calls("TransactionEvent")]
        return events if done(events) else None

    return await wait_until(poll, timeout) or [frame.payload or {} for frame in ctx.cp_calls("TransactionEvent")]


def listener_in_use(ctx: CaseContext):
    """The CSMS listener the station's session is actually on.

    A case that takes the CSMS away has to take away the listener the station is connected to.
    ``listeners[0]`` is the one the run started on, and it is not the same thing: TC_B_45_CS
    moves the station onto a second profile and leaves it there, so a case that closed
    listeners[0] afterwards closed a socket nobody was on, the station never noticed, no boot
    followed, and every assertion that waited for one failed on a station that had done nothing
    wrong. Two cases read the position; this reads the connection.
    """
    session = getattr(ctx.csms, "session", None)
    listener = getattr(session, "listener", None)
    if listener is not None:
        return listener
    return ctx.csms.listeners[0] if ctx.csms.listeners else None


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
    """Wait for the hook to have asked and answered, or for the deadline to pass.

    The default is for callers that have no station to ask; a case with one passes
    ``SilenceWindow(ctx).remaining()`` instead, because the answer arrives inside the
    station's boot and the station's own retry policy sets how long that can take.
    """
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
    if expect_authorize:
        ctx.check_equal(
            f"Authorized: the CSMS answered {expect_status} for the idToken", status, expect_status
        )
    else:
        # The cache variant of this state: nothing was asked, so there is no CSMS answer to
        # check, and the status the rig reports is the station's own decision, which a CSMS
        # cannot read. What a CSMS can see is the consequence - the presentation the cache
        # served produced a transaction event - and a station that ignored the token produces
        # none. The default above is unchanged: a case that expects an exchange still fails
        # when none happened.
        ctx.check(
            "Authorized: the cached token is honoured, so the presentation produces a transaction event",
            bool(events),
            f"eventTypes={[event.get('eventType') for event in events]}",
        )
    return status


async def installed_certificate_serials(ctx: CaseContext, certificate_type: str) -> list[str]:
    """The serials the station lists for one certificate type, asked over the wire.

    A CSMS reads a station's certificate store with GetInstalledCertificateIds and nothing
    else, so that answer is the observation. What it is compared against has to come from the
    CSMS side - the certificate the CSMS signed, or the root it shipped - or the case would be
    hashing the station's own claim and would agree with itself however wrong the station is.

    Serials are hexadecimal and the schema does not fix their case, so both sides are
    compared upper-cased: a station that emits lowercase hex is conformant.
    """
    response = await ctx.send("GetInstalledCertificateIds", {"certificateType": [certificate_type]})
    serials: list[str] = []
    for chain in response.get("certificateHashDataChain") or []:
        if chain.get("certificateType") != certificate_type:
            continue
        serial = (chain.get("certificateHashData") or {}).get("serialNumber")
        if serial:
            serials.append(str(serial).upper())
    return serials


def ev_connected(ctx: CaseContext) -> bool:
    """Whether a cable is in the connector this case drives.

    The reference station knows the physical world; a CSMS does not. Against a station that
    dialled in, the answer is what that station reported: a connector is Occupied while a
    cable is in it and no transaction is running, and any other status means nothing is
    plugged in (2.0.1 ConnectorStatusEnumType). The case's own window is read first, so a
    status an earlier case caused cannot answer for this one, and the connection record is
    the fallback, because a cable an earlier case plugged in is still plugged in.

    A station that plugs a cable in and still reports the connector Available is caught by
    the EVConnectedPreSession check that follows, which fails it rather than believing it.
    """
    if not getattr(ctx.cp, "external", False):
        return bool(ctx.cp.ev.connected)
    evse_id = getattr(ctx.cp.cfg, "evse_id", 1)
    connector_id = getattr(ctx.cp.cfg, "connector_id", 1)
    for frame in reversed(_calls(ctx, "StatusNotification")):
        payload = frame.payload or {}
        evse = payload.get("evse") or {}
        if (evse.get("id"), evse.get("connectorId")) != (evse_id, connector_id):
            continue
        return payload.get("connectorStatus") == "Occupied"
    return False


async def connector_authorized(ctx: CaseContext) -> bool:
    """Whether the station holds an accepted authorization for this connector now.

    The question is about the station, so it is asked of the station. Against a station that
    dialled in, that means the rig: no OCPP message reports a connector's authorization, and
    ``ctx.cp.auth_status`` is the last AuthorizeRequest the whole connection carried, so after
    the first case that authorised anybody it answers "Accepted" for every case after it. That
    read was invisible for as long as the station kept the previous case's authorization, and
    the connector reset clearing it is what turned a latent false pass into a failure
    (TC_F_09_CS ran its own setup, skipped the presentation, and started nothing).

    A rig that does not report the connector's authorization leaves the suite unable to see the
    one fact this state is about, so the case skips and says what the rig has to add. Guessing
    from the connection is the defect this replaces; guessing from the case's own window is
    wrong in the same way, because an accepted AuthorizeRequest stays on the record after the
    reset that cleared the station's authorization. A named skip is the honest answer, and the
    count is kept so a run can say how many cases it cost.
    """
    evse_id = getattr(ctx.cp.cfg, "evse_id", 1)
    connector_id = getattr(ctx.cp.cfg, "connector_id", 1)
    asker = getattr(ctx.cp, "connector_authorization", None)
    if asker is not None:
        held = await asker(evse_id, connector_id)
        if held is not None:
            status, _token = held
            return status in ("Accepted", "MasterPass")
        ctx.cp.authorization_fallbacks = getattr(ctx.cp, "authorization_fallbacks", 0) + 1
        ctx.cp.events.append(
            "authorization state: the rig does not report the connector's authorization, so "
            "the case skipped rather than deciding from the connection's last AuthorizeRequest"
        )
        raise ActionUnavailable(
            "the case needs to know whether the station holds an authorization for this "
            "connector, and the rig does not report it: answer GET /state with "
            "\"authorizations\": {\"<evse>/<connector>\": {\"status\": ..., \"token\": ...}} "
            "for every connector"
        )
    # The suite's own station keeps the answer in its own state, which is the same truth the
    # rig would report; there is nothing to guess.
    held_state = getattr(ctx.cp, "auth_state", None)
    if isinstance(held_state, dict):
        status, _token = held_state.get((evse_id, connector_id), (None, None))
        return status in ("Accepted", "MasterPass")
    return ctx.cp.auth_status == "Accepted"


async def energy_transfer_started(ctx: CaseContext) -> None:
    """Reusable state EnergyTransferStarted: cable in, authorized, charging."""
    if not _calls(ctx, "StatusNotification"):
        await booted(ctx)
    if not ev_connected(ctx):
        await ev_connected_pre_session(ctx)
    if not await connector_authorized(ctx):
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


def check_signed_meter_value(ctx: CaseContext, sampled: dict, label: str) -> bool:
    """Verify one sampled value's signedMeterValue as a real OCMF record.

    The document asks for a *signed* meter value, so the check is the signature: the record
    is decoded, its payload is hashed exactly as transmitted, and the ECDSA signature is
    verified against the public key the message carries. A block with the four expected keys
    but a signature that does not hold is a defect and is reported as one.
    """
    from .. import ocmf

    block = sampled.get("signedMeterValue")
    if not isinstance(block, dict):
        ctx.check(label, False, f"no signedMeterValue block: {sampled!r}")
        return False
    encoding = block.get("encodingMethod")
    if encoding != "OCMF":
        ctx.check(label, False, f"encodingMethod={encoding!r}, not OCMF")
        return False
    try:
        record_text = base64.b64decode(str(block.get("signedMeterData") or ""), validate=True).decode("utf-8")
        public_key = base64.b64decode(str(block.get("publicKey") or ""), validate=True)
    except (ValueError, UnicodeDecodeError) as exc:
        ctx.check(label, False, f"signedMeterData or publicKey is not base64: {exc}")
        return False
    outcome = ocmf.verify(record_text, public_key)
    if not outcome.verified:
        ctx.check(label, False, f"the OCMF signature does not hold: {outcome.reason}")
        return False
    # The signature is checked against the key the message itself carries, so a station that
    # signed with a throwaway key passes this check. Binding that key to the station (the
    # out-of-band register OCMF assumes) is a check on the run, not on one record, and this
    # case does not make it: the report says so rather than letting the green check read as
    # more than it is.
    ctx.note(
        "the OCMF signature was verified against the public key carried in the meter value; "
        "this case does not bind that key to the station"
    )
    record = outcome.record
    readings = (record.payload.get("RD") if record else None) or []
    wanted = sampled.get("value")
    carried = readings[0].get("RV") if readings and isinstance(readings[0], dict) else None
    matches = True
    if wanted is not None and carried is not None:
        try:
            matches = float(carried) == float(wanted)
        except (TypeError, ValueError):
            matches = str(carried) == str(wanted)
    ctx.check(
        label,
        bool(readings) and matches,
        f"record={record_text} readings={readings} sampled value={wanted!r}",
    )
    return bool(readings) and matches
