"""OCPP 2.0.1 Edition 4 block H - reservations.

A reservation is the CSMS holding an EVSE for one EV driver until that driver
arrives. The station is the thing that has to remember it: it reports the
connector Reserved, refuses a second reservation of the same EVSE, refuses to
start a transaction for anybody else, and ends the reservation either when its
idToken arrives, when the CSMS cancels it, or when it expires.

These are the cases of that life cycle on one EVSE: place, refuse, use, expire,
cancel, and the two ways a station says it cannot reserve at all.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone

from ..case import CaseContext, case
from ..faults import FaultSpec
from . import _common as common

BLOCK = "H"
DOC = "OCPP 2.0.1 Part 6, Edition 4 (2025-12-03)"

#: A second, different idToken: the one the EV driver who was not reserved uses.
OTHER_TOKEN = "04B2C3D4E5F6A1"


def _h(case_id, title, purpose, requirements, assertions, fault, *, configure=None, preconditions="", notes=""):
    return case(
        id=case_id,
        block=BLOCK,
        title=title,
        part6=f"{DOC}, {case_id}",
        purpose=purpose,
        requirements=requirements,
        preconditions=preconditions,
        assertions=assertions,
        fault=fault,
        configure=configure or _reservation_config,
        notes=notes,
    )


def _reservation_config(config):
    """Configuration State: the station takes reservations."""
    variables = dict(config.variables)
    variables[("ReservationCtrlr", "Enabled")] = "true"
    variables[("ReservationCtrlr", "NonEvseSpecific")] = "false"
    return replace(config, variables=variables)


def _reservation_and_ev_connected(config):
    """The station takes reservations, and a transaction starts when the cable is in."""
    config = _reservation_config(config)
    variables = dict(config.variables)
    variables[("TxCtrlr", "TxStartPoint")] = "Authorized,EVConnected"
    return replace(config, variables=variables)


def _statuses(ctx: CaseContext, since: int = 0) -> list[dict]:
    return [f.payload or {} for f in ctx.cp_calls("StatusNotification")][since:]


def _events(ctx: CaseContext) -> list[dict]:
    return [e for f in ctx.cp_calls("NotifyEvent") for e in (f.payload or {}).get("eventData") or []]


def _availability_events(ctx: CaseContext, value: str, *, since: int = 0) -> list[dict]:
    """NotifyEvent entries that report a connector AvailabilityState change to ``value``."""
    return [
        event
        for frame in ctx.cp_calls("NotifyEvent")[since:]
        for event in (frame.payload or {}).get("eventData") or []
        if event.get("actualValue") == value
        and (event.get("variable") or {}).get("name") == "AvailabilityState"
        and (event.get("component") or {}).get("name") == "Connector"
    ]


def _reservation_updates(ctx: CaseContext) -> list[dict]:
    return [f.payload or {} for f in ctx.cp_calls("ReservationStatusUpdate")]


# ---------------------------------------------------------------------------
# H01 - ReserveNow for one EVSE
# ---------------------------------------------------------------------------
@_h(
    "TC_H_01_CS",
    "Reserve a specific EVSE - Accepted - Valid idToken",
    "The EVSE is reserved for an idToken; when that driver authorizes, the connector goes back to "
    "Available and the transaction starts.",
    "H01.FR.15, H03.FR.01, H03.FR.09, H03.FR.10",
    (
        "the reserved EVSE is reported Reserved",
        "the connector reports Available once the reserved driver authorized",
        "a NotifyEvent reports AvailabilityState Available with trigger Delta",
        "the transaction reaches chargingState Charging",
    ),
    FaultSpec(
        name="reservation_not_cleared_on_authorize",
        description="Keeps the connector Reserved after the idToken the EVSE was reserved for arrives.",
        expected_case="TC_H_01_CS",
        expected_check="H01: the connector reports Available once the reserved driver authorized",
    ),
    preconditions="the station implements ReservationCtrlr with ReservationAvailable true",
)
async def run_h_01_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.reserved(ctx, ctx.cp.cfg.evse_id)
    seen_status = len(ctx.cp_calls("StatusNotification"))
    seen_event = len(ctx.cp_calls("NotifyEvent"))
    await common.authorized(ctx)
    await ctx.settle(0.2)
    statuses = _statuses(ctx, seen_status)
    ctx.check(
        "H01: the connector reports Available once the reserved driver authorized",
        any(p.get("evseId") == ctx.cp.cfg.evse_id and p.get("connectorStatus") == "Available" for p in statuses),
        f"statuses={[(p.get('evseId'), p.get('connectorStatus')) for p in statuses]}",
    )
    ctx.check(
        "H01: a NotifyEvent reports AvailabilityState Available with trigger Delta",
        any(event.get("trigger") == "Delta" for event in _availability_events(ctx, "Available", since=seen_event)),
        f"events={[(e.get('trigger'), e.get('actualValue')) for e in _availability_events(ctx, 'Available', since=seen_event)]}",
    )
    await common.energy_transfer_started(ctx)


@_h(
    "TC_H_02_CS",
    "Reserve a specific EVSE - Accepted - Different idToken",
    "A reserved EVSE starts nothing for another idToken, whether that token comes from the reader or "
    "from RequestStartTransaction.",
    "H03.FR.01, F01.FR.22",
    (
        "no TransactionEventRequest starts a session for the other idToken",
        "no TransactionEventRequest reports chargingState Charging",
        "RequestStartTransaction with the other idToken is Rejected",
    ),
    FaultSpec(
        name="reservation_ignored_for_start",
        description="Starts a transaction on a reserved EVSE for an idToken the reservation was not made for.",
        expected_case="TC_H_02_CS",
        expected_check="H02: no TransactionEventRequest starts a session for the other idToken",
    ),
    configure=_reservation_and_ev_connected,
    preconditions="the station implements ReservationCtrlr with ReservationAvailable true, and starts on EVConnected",
    notes="The other idToken is authorized by the CSMS, so the station cannot pass by refusing it at "
    "the CSMS: the refusal has to come from the reservation.",
)
async def run_h_02_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": "Accepted"}})
    await common.reserved(ctx, ctx.cp.cfg.evse_id)
    await common.ev_connected_pre_session(ctx)
    await common.authorized(ctx, OTHER_TOKEN)
    await ctx.settle(0.3)
    ctx.check(
        "H02: no TransactionEventRequest starts a session for the other idToken",
        not common.tx_events(ctx),
        f"transactionEvents={[e.get('eventType') for e in common.tx_events(ctx)]}",
    )
    ctx.check(
        "H02: no TransactionEventRequest reports chargingState Charging",
        not any((e.get("transactionInfo") or {}).get("chargingState") == "Charging" for e in common.tx_events(ctx)),
        f"chargingStates={[(e.get('transactionInfo') or {}).get('chargingState') for e in common.tx_events(ctx)]}",
    )
    response = await ctx.send(
        "RequestStartTransaction",
        {
            "remoteStartId": 1,
            "idToken": {"idToken": OTHER_TOKEN, "type": ctx.cp.cfg.id_token_type},
            **common.reserve_target(ctx, ctx.cp.cfg.evse_id),
        },
    )
    ctx.check_equal("H02: RequestStartTransaction with the other idToken is Rejected", response.get("status"), "Rejected")


@_h(
    "TC_H_03_CS",
    "Reserve a specific EVSE - Occupied - EVSE Reserved",
    "An EVSE that is already reserved is answered Occupied.",
    "H01.FR.11",
    (
        "the first reservation is accepted",
        "the second reservation of the same EVSE is answered Occupied",
    ),
    FaultSpec(
        name="reserved_evse_reserved_again",
        description="Accepts a second reservation of an EVSE that is already reserved.",
        expected_case="TC_H_03_CS",
        expected_check="H03: the second reservation of the same EVSE is answered Occupied",
    ),
    preconditions="the station implements ReservationCtrlr with ReservationAvailable true",
)
async def run_h_03_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.reserved(ctx, ctx.cp.cfg.evse_id)
    response = await ctx.send(
        "ReserveNow",
        {
            "id": 2,
            "expiryDateTime": "2030-01-01T00:00:00Z",
            "idToken": {"idToken": OTHER_TOKEN, "type": ctx.cp.cfg.id_token_type},
            **common.reserve_target(ctx, ctx.cp.cfg.evse_id),
        },
    )
    ctx.check("H03: the first reservation is held", bool(ctx.cp.reservations), f"reservations={list(ctx.cp.reservations)}")
    ctx.check_equal("H03: the second reservation of the same EVSE is answered Occupied", response.get("status"), "Occupied")


@_h(
    "TC_H_04_CS",
    "Reserve a specific EVSE - Occupied - EVSE Occupied",
    "An EVSE with a transaction on it is answered Occupied.",
    "H01.FR.13",
    (
        "the transaction is running",
        "the reservation of the occupied EVSE is answered Occupied",
    ),
    FaultSpec(
        name="occupied_evse_reserved",
        description="Accepts a reservation of an EVSE that is charging.",
        expected_case="TC_H_04_CS",
        expected_check="H04: the reservation of the occupied EVSE is answered Occupied",
    ),
    preconditions="the station implements ReservationCtrlr with ReservationAvailable true",
)
async def run_h_04_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    ctx.check("H04: the transaction is running", bool(ctx.cp.transactions), f"transactions={list(ctx.cp.transactions)}")
    response = await ctx.send(
        "ReserveNow",
        {
            "id": 3,
            "expiryDateTime": "2030-01-01T00:00:00Z",
            "idToken": {"idToken": OTHER_TOKEN, "type": ctx.cp.cfg.id_token_type},
            **common.reserve_target(ctx, ctx.cp.cfg.evse_id),
        },
    )
    ctx.check_equal("H04: the reservation of the occupied EVSE is answered Occupied", response.get("status"), "Occupied")


@_h(
    "TC_H_06_CS",
    "Reserve a specific EVSE - Unavailable",
    "An EVSE that was set Inoperative is answered Unavailable.",
    "H01.FR.14",
    (
        "ChangeAvailabilityResponse.status is Accepted",
        "every connector of the EVSE reports Unavailable",
        "the reservation of the unavailable EVSE is answered Unavailable",
    ),
    FaultSpec(
        name="unavailable_evse_reserved",
        description="Accepts a reservation of an EVSE that is inoperative.",
        expected_case="TC_H_06_CS",
        expected_check="H06: the reservation of the unavailable EVSE is answered Unavailable",
    ),
    preconditions="the station implements ReservationCtrlr with ReservationAvailable true",
)
async def run_h_06_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    seen = len(ctx.cp_calls("StatusNotification"))
    response = await ctx.send(
        "ChangeAvailability", {"operationalStatus": "Inoperative", "evse": {"id": ctx.cp.cfg.evse_id}}
    )
    ctx.check_equal("H06: ChangeAvailabilityResponse.status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.3)
    statuses = _statuses(ctx, seen)
    unavailable = [
        p for p in statuses if p.get("evseId") == ctx.cp.cfg.evse_id and p.get("connectorStatus") == "Unavailable"
    ]
    ctx.check(
        "H06: every connector of the EVSE reports Unavailable",
        len(unavailable) >= len([key for key in ctx.cp.cfg.connectors if key[0] == ctx.cp.cfg.evse_id]),
        f"statuses={[(p.get('evseId'), p.get('connectorId'), p.get('connectorStatus')) for p in statuses]}",
    )
    reservation = await ctx.send(
        "ReserveNow",
        {
            "id": 4,
            "expiryDateTime": "2030-01-01T00:00:00Z",
            "idToken": {"idToken": ctx.cp.cfg.valid_id_token, "type": ctx.cp.cfg.id_token_type},
            **common.reserve_target(ctx, ctx.cp.cfg.evse_id),
        },
    )
    ctx.check_equal("H06: the reservation of the unavailable EVSE is answered Unavailable", reservation.get("status"), "Unavailable")


@_h(
    "TC_H_07_CS",
    "Reserve a specific EVSE - Reservation Ended / not used",
    "A reservation whose idToken never arrives ends at its expiry: the connector is free again and the "
    "station tells the CSMS the reservation Expired.",
    "H04.FR.01, H04.FR.02, H04.FR.03",
    (
        "the connector reports Available after the reservation expired",
        "a NotifyEvent reports AvailabilityState Available after the reservation expired",
        "a ReservationStatusUpdateRequest reports the reservation Expired",
        "the transaction reaches chargingState Charging afterwards",
    ),
    FaultSpec(
        name="reservation_not_expired",
        description="Ends the reservation on time but never reports it to the CSMS.",
        expected_case="TC_H_07_CS",
        expected_check="H07: a ReservationStatusUpdateRequest reports the reservation Expired",
    ),
    preconditions="the station implements ReservationCtrlr with ReservationAvailable true",
    notes="The document's lab uses an expiry of 60 s; the case uses a few seconds so the suite stays "
    "quick, which tests the same rule.",
)
async def run_h_07_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    expiry = (datetime.now(timezone.utc) + timedelta(seconds=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    reservation_id = await common.reserved(ctx, ctx.cp.cfg.evse_id, expiry=expiry)
    seen_status = len(ctx.cp_calls("StatusNotification"))
    seen_event = len(ctx.cp_calls("NotifyEvent"))
    waited = 0.0
    while waited < 6.0 and not _reservation_updates(ctx):
        await ctx.settle(0.1)
        waited += 0.1
    statuses = _statuses(ctx, seen_status)
    ctx.check(
        "H07: the connector reports Available after the reservation expired",
        any(p.get("evseId") == ctx.cp.cfg.evse_id and p.get("connectorStatus") == "Available" for p in statuses),
        f"statuses={[(p.get('evseId'), p.get('connectorStatus')) for p in statuses]}",
    )
    ctx.check(
        "H07: a NotifyEvent reports AvailabilityState Available after the reservation expired",
        bool(_availability_events(ctx, "Available", since=seen_event)),
        f"events={[(e.get('trigger'), e.get('actualValue')) for e in _availability_events(ctx, 'Available', since=seen_event)]}",
    )
    updates = _reservation_updates(ctx)
    ctx.check(
        "H07: a ReservationStatusUpdateRequest reports the reservation Expired",
        any(u.get("reservationId") == reservation_id and u.get("reservationUpdateStatus") == "Expired" for u in updates),
        f"updates={updates}",
    )
    await common.authorized(ctx)
    await common.energy_transfer_started(ctx)


@_h(
    "TC_H_13_CS",
    "Reserve an unspecified EVSE - Rejected",
    "A station that cannot reserve an EVSE the CSMS did not name answers Rejected.",
    "H01.FR.19",
    (
        "ReserveNow without an evseId is Rejected",
        "no reservation is held",
    ),
    FaultSpec(
        name="unspecified_reservation_accepted",
        description="Accepts a reservation that names no EVSE although ReservationNonEvseSpecific is false.",
        expected_case="TC_H_13_CS",
        expected_check="H13: ReserveNow without an evseId is Rejected",
    ),
    preconditions="ReservationNonEvseSpecific is false or not implemented",
)
async def run_h_13_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await ctx.send(
        "ReserveNow",
        {
            "id": 5,
            "expiryDateTime": "2030-01-01T00:00:00Z",
            "idToken": {"idToken": ctx.cp.cfg.valid_id_token, "type": ctx.cp.cfg.id_token_type},
        },
    )
    ctx.check_equal("H13: ReserveNow without an evseId is Rejected", response.get("status"), "Rejected")
    ctx.check("H13: no reservation is held", not ctx.cp.reservations, f"reservations={list(ctx.cp.reservations)}")


# ---------------------------------------------------------------------------
# H02 - CancelReservation
# ---------------------------------------------------------------------------
@_h(
    "TC_H_17_CS",
    "Cancel reservation of an EVSE - Success",
    "CancelReservation ends the reservation and the connectors go back to Available.",
    "H02.FR.02",
    (
        "CancelReservationResponse.status is Accepted",
        "the connector reports Available after the cancellation",
        "no reservation is held",
    ),
    FaultSpec(
        name="cancel_reservation_keeps_status",
        description="Answers CancelReservation with Accepted but leaves the connector Reserved.",
        expected_case="TC_H_17_CS",
        expected_check="H17: the connector reports Available after the cancellation",
    ),
    preconditions="the station implements ReservationCtrlr with ReservationAvailable true",
)
async def run_h_17_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    reservation_id = await common.reserved(ctx, ctx.cp.cfg.evse_id)
    seen = len(ctx.cp_calls("StatusNotification"))
    response = await ctx.send("CancelReservation", {"reservationId": reservation_id})
    ctx.check_equal("H17: CancelReservationResponse.status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.3)
    statuses = _statuses(ctx, seen)
    ctx.check(
        "H17: the connector reports Available after the cancellation",
        any(p.get("evseId") == ctx.cp.cfg.evse_id and p.get("connectorStatus") == "Available" for p in statuses),
        f"statuses={[(p.get('evseId'), p.get('connectorStatus')) for p in statuses]}",
    )
    ctx.check("H17: no reservation is held", not ctx.cp.reservations, f"reservations={list(ctx.cp.reservations)}")


@_h(
    "TC_H_18_CS",
    "Cancel reservation of an EVSE - Rejected",
    "A CancelReservation that matches no reservation is Rejected.",
    "H02.FR.01",
    (
        "CancelReservation for an unknown reservationId is Rejected",
    ),
    FaultSpec(
        name="cancel_unknown_reservation_accepted",
        description="Accepts a CancelReservation that matches no reservation.",
        expected_case="TC_H_18_CS",
        expected_check="H18: CancelReservation for an unknown reservationId is Rejected",
    ),
    preconditions="the station implements ReservationCtrlr with ReservationAvailable true",
)
async def run_h_18_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await ctx.send("CancelReservation", {"reservationId": 1})
    ctx.check_equal("H18: CancelReservation for an unknown reservationId is Rejected", response.get("status"), "Rejected")


@_h(
    "TC_H_22_CS",
    "Reserve a specific EVSE - Configured to Reject",
    "A station that is configured not to take reservations answers Rejected.",
    "H01.FR.01",
    (
        "ReserveNow is Rejected while ReservationCtrlr.Enabled is false",
        "no reservation is held",
    ),
    FaultSpec(
        name="reservation_accepted_when_disabled",
        description="Accepts a reservation while ReservationCtrlr.Enabled is false.",
        expected_case="TC_H_22_CS",
        expected_check="H22: ReserveNow is Rejected while ReservationCtrlr.Enabled is false",
    ),
    configure=lambda config: config,
    preconditions="the station is configured not to accept reservations",
    notes="Part 6 states the prerequisite as ReservationCtrlr.ReservationAvailable false; in the 2.0.1 "
    "device model a station that takes no reservations has ReservationCtrlr.Enabled false, which is what "
    "the case sets.",
)
async def run_h_22_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await ctx.send(
        "ReserveNow",
        {
            "id": 6,
            "expiryDateTime": "2030-01-01T00:00:00Z",
            "idToken": {"idToken": ctx.cp.cfg.valid_id_token, "type": ctx.cp.cfg.id_token_type},
            **common.reserve_target(ctx, ctx.cp.cfg.evse_id),
        },
    )
    ctx.check_equal(
        "H22: ReserveNow is Rejected while ReservationCtrlr.Enabled is false", response.get("status"), "Rejected"
    )
    ctx.check("H22: no reservation is held", not ctx.cp.reservations, f"reservations={list(ctx.cp.reservations)}")


# ---------------------------------------------------------------------------
# H01(S1) - a reservation that names no EVSE
# ---------------------------------------------------------------------------
def _non_evse_specific(config):
    """The station may reserve an EVSE the CSMS did not name."""
    config = _reservation_config(config)
    variables = dict(config.variables)
    variables[("ReservationCtrlr", "NonEvseSpecific")] = "true"
    return replace(config, variables=variables)


def _two_evses(config):
    """A station with two EVSEs, so "all EVSEs" means more than one."""
    config = _non_evse_specific(config)
    return replace(config, connectors=((1, 1), (2, 1)))


async def _reserve_unspecified(ctx: CaseContext, reservation_id: int, token: str, group: str | None = None) -> dict:
    payload: dict = {
        "id": reservation_id,
        "expiryDateTime": "2030-01-01T00:00:00Z",
        "idToken": {"idToken": token, "type": ctx.cp.cfg.id_token_type},
    }
    if group is not None:
        payload["groupIdToken"] = {"idToken": group, "type": ctx.cp.cfg.id_token_type}
    return await ctx.send("ReserveNow", payload)


def _reserved_connectors(ctx: CaseContext) -> list[tuple[int, int]]:
    return [key for key in ctx.cp.reserved]


@_h(
    "TC_H_08_CS",
    "Reserve an unspecified EVSE - Accepted",
    "A station that may reserve an EVSE the CSMS did not name places the reservation on its free EVSE, "
    "reports it Reserved, and lets that driver charge when they arrive.",
    "H01.FR.04, H01.FR.07, H01.FR.15, H03.FR.03",
    (
        "the unspecified reservation is accepted",
        "the connector reports Reserved",
        "a NotifyEvent reports AvailabilityState Reserved",
        "the transaction reaches chargingState Charging when the reserved driver arrives",
    ),
    FaultSpec(
        name="unspecified_reservation_unreported",
        description="Accepts a reservation without a named EVSE but leaves the connector Available.",
        expected_case="TC_H_08_CS",
        expected_check="H08: the connector reports Reserved",
    ),
    configure=_non_evse_specific,
    preconditions="ReservationNonEvseSpecific is true",
)
async def run_h_08_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    seen = len(ctx.cp_calls("StatusNotification"))
    seen_event = len(ctx.cp_calls("NotifyEvent"))
    response = await _reserve_unspecified(ctx, 10, ctx.cp.cfg.valid_id_token)
    ctx.check_equal("H08: the unspecified reservation is accepted", response.get("status"), "Accepted")
    await ctx.settle(0.3)
    statuses = _statuses(ctx, seen)
    ctx.check(
        "H08: the connector reports Reserved",
        any(p.get("connectorStatus") == "Reserved" for p in statuses),
        f"statuses={[(p.get('evseId'), p.get('connectorId'), p.get('connectorStatus')) for p in statuses]}",
    )
    ctx.check(
        "H08: a NotifyEvent reports AvailabilityState Reserved",
        bool(_availability_events(ctx, "Reserved", since=seen_event)),
        f"events={[(e.get('actualValue'), e.get('component')) for e in _availability_events(ctx, 'Reserved', since=seen_event)]}",
    )
    await common.authorized(ctx)
    await common.energy_transfer_started(ctx)


@_h(
    "TC_H_09_CS",
    "Reserve an unspecified EVSE - Occupied - EVSE Reserved",
    "When every EVSE is already reserved, an unspecified reservation is answered Occupied.",
    "H01.FR.11",
    (
        "every EVSE is reserved",
        "the unspecified reservation is answered Occupied",
    ),
    FaultSpec(
        name="unspecified_reservation_ignores_reserved",
        description="Accepts an unspecified reservation although every EVSE is already reserved.",
        expected_case="TC_H_09_CS",
        expected_check="H09: the unspecified reservation is answered Occupied",
    ),
    configure=_non_evse_specific,
    preconditions="ReservationNonEvseSpecific is true",
)
async def run_h_09_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.reserved(ctx, 1, ctx.cp.cfg.valid_id_token, reservation_id=11)
    ctx.check(
        "H09: every EVSE is reserved",
        all(key in ctx.cp.reserved for key in ctx.cp.cfg.connectors),
        f"reserved={sorted(ctx.cp.reserved)}",
    )
    response = await _reserve_unspecified(ctx, 12, OTHER_TOKEN)
    ctx.check_equal("H09: the unspecified reservation is answered Occupied", response.get("status"), "Occupied")


@_h(
    "TC_H_10_CS",
    "Reserve an unspecified EVSE - Occupied - EVSE Occupied",
    "When every EVSE has a transaction on it, an unspecified reservation is answered Occupied.",
    "H01.FR.13",
    (
        "the transaction is running",
        "the unspecified reservation is answered Occupied",
    ),
    FaultSpec(
        name="unspecified_reservation_ignores_occupied",
        description="Accepts an unspecified reservation although every EVSE is charging.",
        expected_case="TC_H_10_CS",
        expected_check="H10: the unspecified reservation is answered Occupied",
    ),
    configure=_non_evse_specific,
    preconditions="ReservationNonEvseSpecific is true",
)
async def run_h_10_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    ctx.check("H10: the transaction is running", bool(ctx.cp.transactions), f"transactions={list(ctx.cp.transactions)}")
    response = await _reserve_unspecified(ctx, 13, OTHER_TOKEN)
    ctx.check_equal("H10: the unspecified reservation is answered Occupied", response.get("status"), "Occupied")


@_h(
    "TC_H_12_CS",
    "Reserve an unspecified EVSE - Unavailable",
    "When the station is Inoperative, an unspecified reservation is answered Unavailable.",
    "H01.FR.14",
    (
        "the station is Inoperative",
        "the unspecified reservation is answered Unavailable",
    ),
    FaultSpec(
        name="unspecified_reservation_ignores_unavailable",
        description="Accepts an unspecified reservation on a station whose connectors are all Unavailable.",
        expected_case="TC_H_12_CS",
        expected_check="H12: the unspecified reservation is answered Unavailable",
    ),
    configure=_non_evse_specific,
    preconditions="ReservationNonEvseSpecific is true",
)
async def run_h_12_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await ctx.send("ChangeAvailability", {"operationalStatus": "Inoperative"})
    ctx.check_equal("H12: ChangeAvailabilityResponse.status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.3)
    ctx.check(
        "H12: the station is Inoperative",
        all(ctx.cp.connector_status.get(key) == "Unavailable" for key in ctx.cp.cfg.connectors),
        f"statuses={ {k: ctx.cp.connector_status.get(k) for k in ctx.cp.cfg.connectors} }",
    )
    reservation = await _reserve_unspecified(ctx, 14, ctx.cp.cfg.valid_id_token)
    ctx.check_equal("H12: the unspecified reservation is answered Unavailable", reservation.get("status"), "Unavailable")


@_h(
    "TC_H_14_CS",
    "Reserve an unspecified EVSE - Amount of EVSEs available equals the amount of reservations",
    "Reserving every EVSE one unspecified reservation at a time is accepted each time, and leaves every "
    "connector Reserved.",
    "H01.FR.20",
    (
        "every unspecified reservation is accepted",
        "every connector of the station reports Reserved",
    ),
    FaultSpec(
        name="last_unspecified_reservation_refused",
        description="Refuses the unspecified reservation that would fill the station's last free EVSE.",
        expected_case="TC_H_14_CS",
        expected_check="H14: every unspecified reservation is accepted",
    ),
    configure=_two_evses,
    preconditions="ReservationNonEvseSpecific is true",
)
async def run_h_14_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    evses = sorted({key[0] for key in ctx.cp.cfg.connectors})
    statuses = []
    for index, _evse_id in enumerate(evses):
        response = await _reserve_unspecified(ctx, 20 + index, f"04C{index}A1B2C3D4E5")
        statuses.append(response.get("status"))
    ctx.check_equal("H14: every unspecified reservation is accepted", statuses, ["Accepted"] * len(evses))
    await ctx.settle(0.3)
    ctx.check(
        "H14: every connector of the station reports Reserved",
        all(ctx.cp.connector_status.get(key) == "Reserved" for key in ctx.cp.cfg.connectors),
        f"statuses={ {k: ctx.cp.connector_status.get(k) for k in ctx.cp.cfg.connectors} }",
    )


@_h(
    "TC_H_19_CS",
    "Reserve a specific EVSE - Use a reserved EVSE with GroupId",
    "An idToken that belongs to the group the EVSE was reserved for may use the reservation.",
    "H01.FR.15, H03.FR.04, H03.FR.08",
    (
        "the reservation carries the group idToken",
        "the connector reports Available once a token of the reserved group authorized",
        "the transaction reaches chargingState Charging",
    ),
    FaultSpec(
        name="reservation_group_token_ignored",
        description="Refuses a token that belongs to the group the EVSE was reserved for.",
        expected_case="TC_H_19_CS",
        expected_check="H19: the transaction reaches chargingState Charging",
    ),
    preconditions="the station implements ReservationCtrlr with ReservationAvailable true",
)
async def run_h_19_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    group = "GRP-0001"
    ctx.csms.set_default(
        "Authorize",
        {"idTokenInfo": {"status": "Accepted", "groupIdToken": {"idToken": group, "type": ctx.cp.cfg.id_token_type}}},
    )
    response = await ctx.send(
        "ReserveNow",
        {
            "id": 30,
            "expiryDateTime": "2030-01-01T00:00:00Z",
            "idToken": {"idToken": ctx.cp.cfg.valid_id_token, "type": ctx.cp.cfg.id_token_type},
            "groupIdToken": {"idToken": group, "type": ctx.cp.cfg.id_token_type},
            **common.reserve_target(ctx, ctx.cp.cfg.evse_id),
        },
    )
    ctx.check_equal("H19: the reservation carries the group idToken", response.get("status"), "Accepted")
    ctx.check(
        "H19: the reservation carries the group idToken",
        any(r.group_id_token == group for r in ctx.cp.reservations.values()),
        f"reservations={[r.group_id_token for r in ctx.cp.reservations.values()]}",
    )
    seen = len(ctx.cp_calls("StatusNotification"))
    await common.authorized(ctx, OTHER_TOKEN)
    await ctx.settle(0.3)
    statuses = _statuses(ctx, seen)
    ctx.check(
        "H19: the connector reports Available once a token of the reserved group authorized",
        any(p.get("connectorStatus") == "Available" for p in statuses),
        f"statuses={[(p.get('evseId'), p.get('connectorStatus')) for p in statuses]}",
    )
    await common.energy_transfer_started(ctx)
    events = common.tx_events(ctx)
    ctx.check(
        "H19: the transaction reaches chargingState Charging",
        any((event.get("transactionInfo") or {}).get("chargingState") == "Charging" for event in events),
        f"chargingStates={[(e.get('transactionInfo') or {}).get('chargingState') for e in events]}",
    )


@_h(
    "TC_H_23_CS",
    "Reserve a specific EVSE - Replace reservation",
    "A ReserveNow that carries the id of a reservation that is already there replaces it, and the new "
    "idToken may use the EVSE.",
    "H01.FR.02",
    (
        "the replacement is accepted",
        "the EVSE is still reported Reserved",
        "the transaction reaches chargingState Charging for the new idToken",
    ),
    FaultSpec(
        name="reservation_replace_ignored",
        description="Answers Occupied when the CSMS replaces an existing reservation with the same id.",
        expected_case="TC_H_23_CS",
        expected_check="H23: the replacement is accepted",
    ),
    preconditions="the station implements ReservationCtrlr with ReservationAvailable true",
)
async def run_h_23_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    reservation_id = await common.reserved(ctx, ctx.cp.cfg.evse_id, reservation_id=31)
    seen = len(ctx.cp_calls("StatusNotification"))
    response = await ctx.send(
        "ReserveNow",
        {
            "id": reservation_id,
            "expiryDateTime": "2030-01-01T00:00:00Z",
            "idToken": {"idToken": OTHER_TOKEN, "type": ctx.cp.cfg.id_token_type},
            **common.reserve_target(ctx, ctx.cp.cfg.evse_id),
        },
    )
    ctx.check_equal("H23: the replacement is accepted", response.get("status"), "Accepted")
    await ctx.settle(0.3)
    ctx.check(
        "H23: the EVSE is still reported Reserved",
        any(p.get("evseId") == ctx.cp.cfg.evse_id and p.get("connectorStatus") == "Reserved" for p in _statuses(ctx, seen)),
        f"statuses={[(p.get('evseId'), p.get('connectorStatus')) for p in _statuses(ctx, seen)]}",
    )
    ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": "Accepted"}})
    await common.authorized(ctx, OTHER_TOKEN)
    await common.energy_transfer_started(ctx)


@_h(
    "TC_H_24_CS",
    "Reserve an unspecified EVSE - GroupIdToken",
    "An unspecified reservation with a group idToken takes the last free EVSE, and a token of that group "
    "may use it.",
    "H03.FR.06",
    (
        "the unspecified reservation with a group idToken is accepted",
        "the last free EVSE reports Reserved",
        "the transaction reaches chargingState Charging for a token of the group",
    ),
    FaultSpec(
        name="group_reservation_not_placed",
        description="Accepts an unspecified reservation with a group idToken but reserves no EVSE.",
        expected_case="TC_H_24_CS",
        expected_check="H24: the last free EVSE reports Reserved",
    ),
    configure=_two_evses,
    preconditions="ReservationNonEvseSpecific is true, and all EVSEs but one are reserved",
)
async def run_h_24_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    group = "GRP-0002"
    await common.reserved(ctx, 1, ctx.cp.cfg.valid_id_token, reservation_id=40)
    seen = len(ctx.cp_calls("StatusNotification"))
    response = await _reserve_unspecified(ctx, 41, OTHER_TOKEN, group=group)
    ctx.check_equal("H24: the unspecified reservation with a group idToken is accepted", response.get("status"), "Accepted")
    await ctx.settle(0.3)
    free = [key for key in ctx.cp.cfg.connectors if key[0] != 1]
    ctx.check(
        "H24: the last free EVSE reports Reserved",
        all(ctx.cp.connector_status.get(key) == "Reserved" for key in free),
        f"statuses={ {k: ctx.cp.connector_status.get(k) for k in free} }",
    )
    ctx.csms.set_default(
        "Authorize",
        {"idTokenInfo": {"status": "Accepted", "groupIdToken": {"idToken": group, "type": ctx.cp.cfg.id_token_type}}},
    )
    token = "04D4E5F6A1B2C3"
    status = await ctx.cp.present_token(token, 2, 1)
    ctx.check_equal("H24: the CSMS accepted the token of the group", status, "Accepted")
    await ctx.cp.enter_parking_bay(2, 1)
    await ctx.cp.plug_in(2, 1)
    await ctx.cp.start_energy_transfer(2, 1)
    await ctx.settle(0.3)
    events = common.tx_events(ctx)
    ctx.check(
        "H24: the transaction reaches chargingState Charging for a token of the group",
        any((event.get("transactionInfo") or {}).get("chargingState") == "Charging" for event in events),
        f"chargingStates={[(e.get('transactionInfo') or {}).get('chargingState') for e in events]}",
    )


@_h(
    "TC_H_21_CS",
    "Charging Station cancels reservation when Unavailable",
    "An EVSE that the CSMS sets Inoperative loses its reservation, and the station reports it Removed.",
    "H01.FR.17",
    (
        "ChangeAvailabilityResponse.status is Accepted",
        "every connector of the EVSE reports Unavailable",
        "a ReservationStatusUpdateRequest reports the reservation Removed",
        "every connector of the EVSE reports Available again when it is set Operative",
        "the transaction reaches chargingState Charging afterwards",
    ),
    FaultSpec(
        name="reservation_not_cancelled_on_unavailable",
        description="Keeps a reservation on an EVSE that was set Inoperative, and never reports it.",
        expected_case="TC_H_21_CS",
        expected_check="H21: a ReservationStatusUpdateRequest reports the reservation Removed",
    ),
    preconditions="the station implements ReservationCtrlr with ReservationAvailable true",
)
async def run_h_21_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    reservation_id = await common.reserved(ctx, ctx.cp.cfg.evse_id, reservation_id=50)
    seen = len(ctx.cp_calls("StatusNotification"))
    response = await ctx.send(
        "ChangeAvailability", {"operationalStatus": "Inoperative", "evse": {"id": ctx.cp.cfg.evse_id}}
    )
    ctx.check_equal("H21: ChangeAvailabilityResponse.status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.4)
    statuses = _statuses(ctx, seen)
    ctx.check(
        "H21: every connector of the EVSE reports Unavailable",
        any(p.get("evseId") == ctx.cp.cfg.evse_id and p.get("connectorStatus") == "Unavailable" for p in statuses),
        f"statuses={[(p.get('evseId'), p.get('connectorStatus')) for p in statuses]}",
    )
    updates = _reservation_updates(ctx)
    ctx.check(
        "H21: a ReservationStatusUpdateRequest reports the reservation Removed",
        any(u.get("reservationId") == reservation_id and u.get("reservationUpdateStatus") == "Removed" for u in updates),
        f"updates={updates}",
    )
    seen = len(ctx.cp_calls("StatusNotification"))
    back = await ctx.send(
        "ChangeAvailability", {"operationalStatus": "Operative", "evse": {"id": ctx.cp.cfg.evse_id}}
    )
    ctx.check_equal("H21: ChangeAvailabilityResponse.status is Accepted", back.get("status"), "Accepted")
    await ctx.settle(0.4)
    ctx.check(
        "H21: every connector of the EVSE reports Available again when it is set Operative",
        any(p.get("evseId") == ctx.cp.cfg.evse_id and p.get("connectorStatus") == "Available" for p in _statuses(ctx, seen)),
        f"statuses={[(p.get('evseId'), p.get('connectorStatus')) for p in _statuses(ctx, seen)]}",
    )
    await common.authorized(ctx)
    await common.energy_transfer_started(ctx)


# ---------------------------------------------------------------------------
# H01(S3) - a reservation for a connector type
# ---------------------------------------------------------------------------
def _two_types(config):
    """A station with one connector of each of two types, so a type can be named."""
    config = _non_evse_specific(config)
    return replace(config, connectors=((1, 1), (1, 2)), connector_types=("cType2", "cChaoJi"))


@_h(
    "TC_H_15_CS",
    "Reserve a connector with a specific type - Success",
    "A reservation that names a connector type takes the connector of that type, and the connector of the "
    "other type on the same EVSE is out of use while it lasts.",
    "H01.FR.06, H01.FR.09, H01.FR.15, H03.FR.02",
    (
        "the reservation for the connector type is accepted",
        "the connector of that type reports Reserved",
        "the connector of the other type reports Unavailable",
        "the transaction reaches chargingState Charging when the reserved driver arrives",
    ),
    FaultSpec(
        name="connector_type_reservation_unreported",
        description="Accepts a reservation for a connector type without reporting the connector Reserved.",
        expected_case="TC_H_15_CS",
        expected_check="H15: the connector of that type reports Reserved",
    ),
    configure=_two_types,
    preconditions="the station supports reserving a connector of a specific ConnectorType",
)
async def run_h_15_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    seen = len(ctx.cp_calls("StatusNotification"))
    response = await ctx.send(
        "ReserveNow",
        {
            "id": 60,
            "expiryDateTime": "2030-01-01T00:00:00Z",
            "idToken": {"idToken": ctx.cp.cfg.valid_id_token, "type": ctx.cp.cfg.id_token_type},
            "connectorType": "cType2",
        },
    )
    ctx.check_equal("H15: the reservation for the connector type is accepted", response.get("status"), "Accepted")
    await ctx.settle(0.3)
    statuses = _statuses(ctx, seen)
    ctx.check(
        "H15: the connector of that type reports Reserved",
        any(p.get("connectorId") == 1 and p.get("connectorStatus") == "Reserved" for p in statuses),
        f"statuses={[(p.get('connectorId'), p.get('connectorStatus')) for p in statuses]}",
    )
    ctx.check(
        "H15: the connector of the other type reports Unavailable",
        any(p.get("connectorId") == 2 and p.get("connectorStatus") == "Unavailable" for p in statuses),
        f"statuses={[(p.get('connectorId'), p.get('connectorStatus')) for p in statuses]}",
    )
    await common.authorized(ctx)
    await common.energy_transfer_started(ctx)


async def _require_empty_connectors(ctx: CaseContext) -> None:
    """Skip when a cable an earlier case plugged in is still there: a CSMS cannot remove one."""
    states = getattr(ctx.cp, "connector_states", None)
    if not callable(states):
        return
    if any(status == "Occupied" for status in states().values()):
        ctx.skip(
            "the case needs an empty connector; a cable is plugged in from an earlier case "
            "and a CSMS cannot remove it"
        )


@_h(
    "TC_H_16_CS",
    "Reserve a connector with a specific type - Amount of available connectors of a type equals the amount of reservations",
    "A reservation for a connector type when every connector of that type is already reserved is answered "
    "Occupied.",
    "H01.FR.11",
    (
        "the first reservation for the connector type is accepted",
        "the second reservation for the same connector type is answered Occupied",
    ),
    FaultSpec(
        name="connector_type_occupied_accepted",
        description="Accepts a reservation for a connector type although every connector of that type is taken.",
        expected_case="TC_H_16_CS",
        expected_check="H16: the second reservation for the same connector type is answered Occupied",
    ),
    configure=_two_types,
    preconditions="the station supports reserving a connector of a specific ConnectorType",
)
async def run_h_16_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _require_empty_connectors(ctx)
    first = await ctx.send(
        "ReserveNow",
        {
            "id": 61,
            "expiryDateTime": "2030-01-01T00:00:00Z",
            "idToken": {"idToken": ctx.cp.cfg.valid_id_token, "type": ctx.cp.cfg.id_token_type},
            "connectorType": "cType2",
        },
    )
    ctx.check_equal("H16: the first reservation for the connector type is accepted", first.get("status"), "Accepted")
    second = await ctx.send(
        "ReserveNow",
        {
            "id": 62,
            "expiryDateTime": "2030-01-01T00:00:00Z",
            "idToken": {"idToken": OTHER_TOKEN, "type": ctx.cp.cfg.id_token_type},
            "connectorType": "cType2",
        },
    )
    ctx.check_equal(
        "H16: the second reservation for the same connector type is answered Occupied", second.get("status"), "Occupied"
    )
