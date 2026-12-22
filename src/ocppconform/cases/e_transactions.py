"""Part 6 block E - Transactions (charge-point side).

Block E is about when a transaction starts and stops.  Every case here drives
one physical event and checks the TransactionEventRequest it produces: the
triggerReason, the chargingState, the stoppedReason, the idToken and the evse.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import replace

from ..case import CaseContext, case
from ..external import ActionUnavailable
from ..faults import FaultSpec
from . import _common as common

BLOCK = "E"
DOC = "Part 6 (2023-06-30)"
TOKEN = None  # the configured valid idToken


def _tx(ctx: CaseContext, since: int = 0) -> list[dict]:
    return [f.payload or {} for f in ctx.cp_calls("TransactionEvent")][since:]


def _started(ctx: CaseContext) -> dict | None:
    for event in _tx(ctx):
        if event.get("eventType") == "Started":
            return event
    return None


def _info(event: dict | None) -> dict:
    return (event or {}).get("transactionInfo") or {}


def _cfg(**variables: str):
    """configure hook: device-model values by name, "Component.Variable[#instance]".

    One instance of a variable is written with the instance after a ``#``:
    ``OCPPCommCtrlr.MessageAttempts#TransactionEvent`` is the TransactionEvent instance of
    MessageAttempts, which is a different value from the plain one the same station holds.
    The instance is not an attributeType; that is only Actual, Target, MinSet or MaxSet.
    """
    def _apply(config):
        plain: dict[tuple[str, str], str] = {}
        instances: dict[tuple[str, str, str], str] = {}
        for name, value in variables.items():
            path, _, instance = name.partition("#")
            component, _, variable = path.partition(".")
            if instance:
                instances[(component, variable, instance)] = value
            else:
                plain[(component, variable)] = value
        return replace(config, variables=plain, variable_instances=instances)

    return _apply


def _e(case_id, table, title, purpose, requirements, assertions, fault, *, configure=None, preconditions="", notes="", doc=DOC):
    return case(
        id=case_id,
        block=BLOCK,
        table=table,
        title=title,
        part6=f"{doc} {table}, {case_id}",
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


# ---------------------------------------------------------------------------
# Table 89-95: start transaction options
# ---------------------------------------------------------------------------
@_e(
    "TC_E_01_CS", "Table 89", "Start transaction options - PowerPathClosed",
    "With TxStartPoint PowerPathClosed the transaction starts when the power path closes.",
    "E01.FR.05, E01.FR.07, E01.FR.10, E01.FR.15, E01.FR.16",
    ("a TransactionEventRequest with eventType Started is sent", "its triggerReason is CablePluggedIn"),
    _fault("TC_E_01_CS", "start_on_power_path_closed_ignored", "Starts the transaction before the power path closes.",
           "its triggerReason is CablePluggedIn"),
    configure=_cfg(**{"TxCtrlr.TxStartPoint": "PowerPathClosed"}),
    preconditions="EVConnectedPreSession",
)
async def tc_e_01_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.ev_connected_pre_session(ctx)
    await common.authorized(ctx)
    await ctx.cp.close_power_path()
    await ctx.settle(0.3)
    started = _started(ctx)
    ctx.check("a TransactionEventRequest with eventType Started is sent", started is not None, f"events={[e.get('eventType') for e in _tx(ctx)]}")
    # A power-path-closed start is reported with triggerReason CablePluggedIn:
    # TriggerReasonEnumType has no PowerPathClosed in either document, and OCPP
    # 2.1 Part 2 use case C20 says so explicitly for TxStartPoint = "PowerPathClosed".
    ctx.check_equal("its triggerReason is CablePluggedIn", (started or {}).get("triggerReason"), "CablePluggedIn")
    if ctx.part6_edition >= 4:
        # Edition 4's step 2 executes Reusable State EnergyTransferStarted, so the case
        # validates the start of energy transfer and not only the Started event. The other four
        # start-option cases follow the same shape.
        await _energy_transfer_started_state(ctx)


@_e(
    "TC_E_02_CS", "Table 90", "Start transaction options - EnergyTransfer",
    "With TxStartPoint EnergyTransfer the transaction starts when energy flows.",
    "E01.FR.06, E01.FR.07, E01.FR.10, E01.FR.15, E01.FR.16",
    ("a TransactionEventRequest with eventType Started is sent", "transactionInfo.chargingState is Charging",
     "idToken is the configured valid idToken", "evse and evse.connectorId are provided"),
    _fault("TC_E_02_CS", "start_on_energy_transfer_ignored", "Never starts the transaction when energy transfer begins.",
           "transactionInfo.chargingState is Charging"),
    configure=_cfg(**{"TxCtrlr.TxStartPoint": "EnergyTransfer"}),
    preconditions="State is Authorized",
)
async def tc_e_02_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.ev_connected_pre_session(ctx)
    await common.authorized(ctx)
    await ctx.cp.start_energy_transfer()
    await ctx.settle(0.3)
    started = _started(ctx)
    ctx.check("a TransactionEventRequest with eventType Started is sent", started is not None, f"events={[e.get('eventType') for e in _tx(ctx)]}")
    ctx.check_equal("transactionInfo.chargingState is Charging", _info(started).get("chargingState"), "Charging")
    ctx.check_equal(
        "idToken is the configured valid idToken",
        ((started or {}).get("idToken") or {}).get("idToken"),
        ctx.cp.cfg.valid_id_token,
    )
    ctx.check(
        "evse and evse.connectorId are provided",
        bool((started or {}).get("evse", {}).get("id")) and bool((started or {}).get("evse", {}).get("connectorId")),
        f"evse={(started or {}).get('evse')}",
    )


@_e(
    "TC_E_09_CS", "Table 91", "Start transaction options - EVConnected",
    "With TxStartPoint EVConnected the transaction starts when the cable is plugged in.",
    "E01.FR.02, E01.FR.07, E01.FR.10, E01.FR.15, E01.FR.16",
    ("a TransactionEventRequest with eventType Started is sent", "its triggerReason is CablePluggedIn",
     "transactionInfo.chargingState is EVConnected"),
    _fault("TC_E_09_CS", "start_on_ev_connected_ignored", "Never starts the transaction when the cable is plugged in.",
           "its triggerReason is CablePluggedIn"),
    configure=_cfg(**{"TxCtrlr.TxStartPoint": "EVConnected"}),
    preconditions="State is ParkingBayOccupied",
)
async def tc_e_09_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.ev_connected_pre_session(ctx)
    await ctx.settle(0.3)
    started = _started(ctx)
    ctx.check("a TransactionEventRequest with eventType Started is sent", started is not None, f"events={[e.get('eventType') for e in _tx(ctx)]}")
    ctx.check_equal("its triggerReason is CablePluggedIn", (started or {}).get("triggerReason"), "CablePluggedIn")
    ctx.check_equal("transactionInfo.chargingState is EVConnected", _info(started).get("chargingState"), "EVConnected")
    if ctx.part6_edition >= 4:
        # Edition 4 empties this case's inline tool validations ("N/a") and moves them into the
        # states its scenario now executes. The Authorized state cannot be entered here: the
        # transaction started at the cable, so presenting its own token again is a local stop
        # (C16), and the station ends the session instead of authorizing it.
        ctx.note(
            "Edition 4 also executes Authorized after the plug-in start; presenting the running "
            "transaction's own token is a local stop under C16, so that state is not entered here "
            "and the AuthorizeRequest it would assert is not part of this case"
        )
        await _energy_transfer_started_state(ctx)


@_e(
    "TC_E_10_CS", "Table 92", "Start transaction options - Authorized - Local",
    "With TxStartPoint Authorized presenting a valid idToken starts the transaction.",
    "E01.FR.03, E01.FR.07, E01.FR.10, E01.FR.15, E01.FR.16, C01.FR.02, C02.FR.01, C06.FR.02",
    ("an AuthorizeRequest carries the valid idToken", "the Started event has triggerReason Authorized",
     "the Started event carries the idToken"),
    _fault("TC_E_10_CS", "start_on_local_authorize_ignored", "Does not start the transaction when a local authorization is accepted.",
           "the Started event has triggerReason Authorized"),
    configure=_cfg(**{"TxCtrlr.TxStartPoint": "Authorized"}),
)
async def tc_e_10_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.authorized(ctx)
    started = _started(ctx)
    ctx.check("the Started event has triggerReason Authorized", (started or {}).get("triggerReason") == "Authorized",
              f"triggerReasons={[e.get('triggerReason') for e in _tx(ctx)]}")
    ctx.check_equal("the Started event carries the idToken", ((started or {}).get("idToken") or {}).get("idToken"), ctx.cp.cfg.valid_id_token)
    if ctx.part6_edition >= 4:
        # Edition 4's steps 2-3 execute EVConnectedPreSession and EnergyTransferStarted after the
        # local Authorized start, so EV connection and the start of energy transfer are validated.
        await common.ev_connected_pre_session(ctx)
        await _energy_transfer_started_state(ctx)


@_e(
    "TC_E_13_CS", "Table 93", "Start transaction options - Authorized - Remote",
    "A RequestStartTransaction starts the transaction with triggerReason RemoteStart.",
    "E01.FR.03, F01.FR.03, F01.FR.04, F01.FR.06, F01.FR.19, F02.FR.01",
    ("RequestStartTransactionResponse status is Accepted", "the Started event has triggerReason RemoteStart",
     "transactionInfo.remoteStartId is present"),
    _fault("TC_E_13_CS", "remote_start_wrong_trigger", "Reports a remote start with triggerReason Authorized.",
           "the Started event has triggerReason RemoteStart"),
    configure=_cfg(**{"TxCtrlr.TxStartPoint": "Authorized"}),
)
async def tc_e_13_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await ctx.send(
        "RequestStartTransaction",
        {"idToken": {"idToken": ctx.cp.cfg.valid_id_token, "type": "ISO14443"}, "remoteStartId": 42, "evseId": 1},
    )
    ctx.check_equal("RequestStartTransactionResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.5)
    started = _started(ctx)
    ctx.check_equal("the Started event has triggerReason RemoteStart", (started or {}).get("triggerReason"), "RemoteStart")
    ctx.check("transactionInfo.remoteStartId is present", "remoteStartId" in _info(started), f"transactionInfo={_info(started)}")
    if ctx.part6_edition >= 4:
        # Edition 4's steps 2-3 execute EVConnectedPreSession and EnergyTransferStarted after the
        # remote start, so EV connection and energy transfer are validated too.
        await common.ev_connected_pre_session(ctx)
        await _energy_transfer_started_state(ctx)


@_e(
    "TC_E_11_CS", "Table 94", "Start transaction options - DataSigned",
    "With TxStartPoint DataSigned a signed meter value starts the transaction.",
    "E01.FR.04, E01.FR.07, E01.FR.10, E01.FR.15, E01.FR.16",
    ("the Started event has triggerReason SignedDataReceived", "it carries a signed meter value"),
    _fault("TC_E_11_CS", "start_on_signed_data_ignored", "Never starts the transaction when signed data arrives.",
           "the Started event has triggerReason SignedDataReceived"),
    configure=_cfg(**{"TxCtrlr.TxStartPoint": "DataSigned", "SampledDataCtrlr.SignReadings": "true"}),
    preconditions="State is Authorized",
)
async def tc_e_11_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.ev_connected_pre_session(ctx)
    await common.authorized(ctx)
    await ctx.cp.sign_data()
    await ctx.settle(0.3)
    started = _started(ctx)
    ctx.check_equal("the Started event has triggerReason SignedDataReceived", (started or {}).get("triggerReason"), "SignedDataReceived")
    signed = [
        value
        for event in _tx(ctx)
        for meter in event.get("meterValue") or []
        for value in meter.get("sampledValue") or []
        if value.get("signedMeterValue")
    ]
    ctx.check(
        "it carries a signed meter value",
        bool(signed)
        and all(
            key in signed[0]["signedMeterValue"]
            for key in ("encodingMethod", "publicKey", "signedMeterData", "signingMethod")
        ),
        f"signedMeterValue={signed[0]['signedMeterValue'] if signed else None}",
    )


@_e(
    "TC_E_12_CS", "Table 95", "Start transaction options - ParkingBayOccupied",
    "With TxStartPoint ParkingBayOccupancy driving into the bay starts the transaction.",
    "E01.FR.01, E01.FR.07, E01.FR.10, E01.FR.15, E01.FR.16",
    ("a TransactionEventRequest with eventType Started is sent", "its triggerReason is EVDetected"),
    _fault("TC_E_12_CS", "start_on_parking_bay_ignored", "Never starts the transaction when the EV enters the bay.",
           "its triggerReason is EVDetected"),
    configure=_cfg(**{"TxCtrlr.TxStartPoint": "ParkingBayOccupancy"}),
)
async def tc_e_12_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await ctx.cp.enter_parking_bay()
    await ctx.settle(0.3)
    started = _started(ctx)
    ctx.check("a TransactionEventRequest with eventType Started is sent", started is not None, f"events={[e.get('eventType') for e in _tx(ctx)]}")
    ctx.check_equal("its triggerReason is EVDetected", (started or {}).get("triggerReason"), "EVDetected")
    if ctx.part6_edition >= 4:
        # Edition 4's steps 2-4 execute Authorized, EVConnectedPreSession and
        # EnergyTransferStarted after the bay-occupancy start. The Authorized state cannot be
        # entered here: the transaction started at the bay, so presenting its own token again is
        # a local stop (C16).
        ctx.note(
            "Edition 4 also executes Authorized after the bay-occupancy start; presenting the "
            "running transaction's own token is a local stop under C16, so that state is not "
            "entered here and the AuthorizeRequest it would assert is not part of this case"
        )
        await common.ev_connected_pre_session(ctx)
        await _energy_transfer_started_state(ctx)


async def _energy_transfer_started_state(ctx: CaseContext) -> None:
    """Reusable state EnergyTransferStarted for a transaction that is already running.

    ``common.energy_transfer_started`` enters the Authorized state first when the station is not
    authorized, and presenting a running transaction's own token is a local stop (C16). These
    cases start their transaction before the state, so this runs only the state's own trigger
    and the validation it carries.
    """
    before = len(_tx(ctx))
    await ctx.cp.start_energy_transfer()
    events = _tx(ctx)[before:]
    ctx.check(
        "EnergyTransferStarted: the transaction reports chargingState Charging",
        any((event.get("transactionInfo") or {}).get("chargingState") == "Charging" for event in events),
        f"chargingStates={[(event.get('transactionInfo') or {}).get('chargingState') for event in events]}",
    )


def _ended(ctx: CaseContext, since: int = 0) -> dict | None:
    for event in reversed(_tx(ctx, since)):
        if event.get("eventType") == "Ended":
            return event
    return None


def _check_ended(ctx, *, trigger: str, stopped_reason: str | tuple[str, ...] | None = None,
                 charging_state: str | None = None, label: str = "") -> None:
    ended = _ended(ctx)
    prefix = f"{label}: " if label else ""
    ctx.check(f"{prefix}a TransactionEventRequest with eventType Ended is sent", ended is not None,
              f"eventTypes={[e.get('eventType') for e in _tx(ctx)]}")
    ctx.check_equal(f"{prefix}triggerReason is {trigger}", (ended or {}).get("triggerReason"), trigger)
    if stopped_reason is not None:
        allowed = (stopped_reason,) if isinstance(stopped_reason, str) else stopped_reason
        ctx.check_in(f"{prefix}stoppedReason is {' or '.join(allowed)}", _info(ended).get("stoppedReason"), allowed)
    if charging_state is not None:
        ctx.check_equal(f"{prefix}chargingState is {charging_state}", _info(ended).get("chargingState"), charging_state)


# ---------------------------------------------------------------------------
# Table 99-105: local start and local stop
# ---------------------------------------------------------------------------
@_e(
    "TC_E_03_CS", "Table 99", "Local start transaction - Cable plugin first - Success",
    "Cable first: authorization then energy transfer start the session.",
    "E02.FR.01, E02.FR.05, E02.FR.06, E02.FR.07, E02.FR.13, E02.FR.15, E02.FR.16, E02.FR.17, E01.FR.16, C01.FR.02, C02.FR.01, C06.FR.02",
    ("the cable is plugged before the idToken is presented", "the transaction starts and reaches chargingState Charging"),
    _fault("TC_E_03_CS", "cable_first_no_start", "Never starts the session when the cable was plugged first.",
           "the transaction reaches chargingState Charging"),
    preconditions="State is EVConnectedPreSession",
)
async def tc_e_03_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.ev_connected_pre_session(ctx)
    await common.authorized(ctx)
    await common.energy_transfer_started(ctx)
    statuses = [f.payload.get("connectorStatus") for f in ctx.cp_calls("StatusNotification")]
    ctx.check(
        "the cable is plugged before the idToken is presented",
        "Occupied" in statuses and bool(ctx.cp_calls("Authorize")),
        f"statuses={statuses}",
    )
    events = _tx(ctx)
    ctx.check(
        "the transaction reaches chargingState Charging",
        bool(events) and any(_info(e).get("chargingState") == "Charging" for e in events),
        f"states={[_info(e).get('chargingState') for e in events]}",
    )


@_e(
    "TC_E_04_CS", "Table 100", "Local start transaction - Authorization first - Success",
    "Authorization first: the transaction waits for the cable, then charges.",
    "E03.FR.01, E03.FR.06, E03.FR.12, E01.FR.16, C01.FR.02, C02.FR.01, C06.FR.02",
    ("the idToken is accepted before the cable is plugged", "the session reaches chargingState Charging"),
    _fault("TC_E_04_CS", "auth_first_no_start", "Never starts the session when the idToken came first.",
           "the session reaches chargingState Charging"),
    preconditions="State is ParkingBayOccupied (optional)",
)
async def tc_e_04_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await ctx.cp.enter_parking_bay()
    await common.authorized(ctx)
    await ctx.cp.plug_in()
    await common.energy_transfer_started(ctx)
    ctx.check("the session reaches chargingState Charging",
              any(_info(e).get("chargingState") == "Charging" for e in _tx(ctx)),
              f"states={[_info(e).get('chargingState') for e in _tx(ctx)]}")


async def _authorized_local(ctx: CaseContext) -> None:
    """Reusable state "State is Authorized (local)": the token is on the local list.

    A local authorization is a standing one: the station accepts the token without asking the
    CSMS, and it survives an EV connection timeout, which is what makes TC_E_05_CS's re-plug
    start a session. It is not the same state as "State is Authorized", where the station
    holds an authorization it cached from the CSMS.
    """
    seeded = await ctx.send(
        "SendLocalList",
        {
            "versionNumber": 1,
            "updateType": "Full",
            "localAuthorizationList": [
                {"idToken": {"idToken": ctx.cp.cfg.valid_id_token, "type": "ISO14443"},
                 "idTokenInfo": {"status": "Accepted"}}
            ],
        },
    )
    ctx.check_equal("setup: the station accepts the local authorization list", seeded.get("status"), "Accepted")
    status = await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    ctx.check_equal("Authorized (local): the station accepts the token from the local list", status, "Accepted")
    ctx.check(
        "Authorized (local): no AuthorizeRequest is sent for a local authorization",
        not ctx.cp_calls("Authorize"),
        f"AuthorizeRequests={len(ctx.cp_calls('Authorize'))}",
    )


@_e(
    "TC_E_05_CS", "Table 101", "Local start transaction - Authorization first - Cable plugin timeout",
    "Authorization first with no cable ends the transaction on the connection timeout, then a new session works.",
    "E03.FR.01, E03.FR.05, E03.FR.06, E03.FR.12, C01.FR.02, C02.FR.01, C06.FR.02",
    ("the ended event has triggerReason EVConnectTimeout and stoppedReason Timeout", "a later session still starts and charges"),
    _fault("TC_E_05_CS", "no_ev_connect_timeout_stop", "Leaves the transaction open when the EV connection times out.",
           "triggerReason is EVConnectTimeout"),
    configure=_cfg(**{"TxCtrlr.TxStartPoint": "Authorized", "TxCtrlr.TxStopPoint": "Authorized",
                      "TxCtrlr.EVConnectionTimeOut": "1",
                      "LocalAuthListCtrlr.Enabled": "true", "LocalAuthListCtrlr.Available": "true"}),
    preconditions="State is Authorized (local)",
    notes=(
        "The reusable state is \"State is Authorized (local)\", so the setup puts the token on the "
        "local authorization list and the station authorizes from there. It used to call the shared "
        "authorized() helper, which presents the token to the CSMS and asserts an AuthorizeRequest "
        "and its Accepted answer; those two checks are gone because a local start makes neither, and "
        "keeping them would have asserted the wrong state. The case's own findings - the timeout "
        "ending the session and a later session still starting - are unchanged."
    ),
)
async def tc_e_05_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _authorized_local(ctx)
    await ctx.cp.ev_connect_timeout()
    await ctx.settle(0.3)
    _check_ended(ctx, trigger="EVConnectTimeout", stopped_reason="Timeout")
    await ctx.cp.plug_in()
    await common.energy_transfer_started(ctx)
    ctx.check("a later session still starts and charges",
              any(_info(e).get("chargingState") == "Charging" for e in _tx(ctx)),
              f"states={[_info(e).get('chargingState') for e in _tx(ctx)]}")


@_e(
    "TC_E_38_CS", "Table 102", "Local start transaction - EV not ready",
    "An EV that is not ready leaves the transaction in chargingState SuspendedEV.",
    "N/a",
    ("an Updated event reports chargingState SuspendedEV",),
    _fault("TC_E_38_CS", "ev_not_ready_reports_charging", "Reports Charging although the EV is not ready.",
           "an Updated event reports chargingState SuspendedEV"),
    preconditions="State is Authorized",
)
async def tc_e_38_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.authorized(ctx)
    await ctx.cp.plug_in()
    await ctx.cp.suspend_ev()
    await ctx.settle(0.3)
    states = [(e.get("eventType"), _info(e).get("chargingState")) for e in _tx(ctx)]
    if ctx.part6_edition >= 4:
        # Edition 4 softens chargingState SuspendedEV from must to should, so it is recorded
        # rather than asserted; triggerReason ChargingStateChanged stays a must in both
        # editions, and that is what the case asserts under Edition 4.
        events = _tx(ctx)
        ctx.check(
            "E38: an event is sent with triggerReason ChargingStateChanged",
            any(event.get("triggerReason") == "ChargingStateChanged" for event in events),
            f"triggerReasons={[event.get('triggerReason') for event in events]}",
        )
        ctx.note(
            "Edition 4 makes chargingState SuspendedEV a should, not a must; observed "
            f"{[state for _, state in states]}"
        )
    else:
        ctx.check(
            "an Updated event reports chargingState SuspendedEV",
            any(event == "Updated" and state == "SuspendedEV" for event, state in states),
            f"events={states}",
        )


@_e(
    "TC_E_52_CS", "Table 103", "Local start transaction - Authorization first - DisableRemoteAuthorization",
    "With DisableRemoteAuthorization the station refuses locally without asking the CSMS.",
    "C01.FR.02, C01.FR.05",
    ("no AuthorizeRequest is sent", "the authorization is refused"),
    _fault("TC_E_52_CS", "disable_remote_authorization_ignored", "Asks the CSMS although DisableRemoteAuthorization is true.",
           "no AuthorizeRequest is sent"),
    configure=_cfg(**{"AuthCtrlr.DisableRemoteAuthorization": "true"}),
    preconditions="No valid idToken in cache or local list",
)
async def tc_e_52_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await ctx.cp.enter_parking_bay()
    status = await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    ctx.check("no AuthorizeRequest is sent", not ctx.cp_calls("Authorize"), f"AuthorizeRequests={len(ctx.cp_calls('Authorize'))}")
    ctx.check_in("the authorization is refused", status, ("Invalid", "Blocked", "Expired"))
    if ctx.part6_edition >= 4:
        # Edition 4's steps 2-3 execute EVConnectedPreSession after the refusal and assert that
        # the station does not start charging: with the token refused, no transaction may start.
        await common.ev_connected_pre_session(ctx)
        ctx.check(
            "E52: no transaction is started",
            not [event for event in _tx(ctx) if event.get("eventType") == "Started"],
            f"eventTypes={[event.get('eventType') for event in _tx(ctx)]}",
        )
        ctx.check(
            "E52: the station does not start charging",
            not ctx.cp.transactions,
            f"transactions={list(ctx.cp.transactions)}",
        )


@_e(
    "TC_E_06_CS", "Table 104", "Local Stop Transaction - Accepted",
    "A local stop ends the transaction and frees the connector.",
    "E07.FR.04, E06.FR.15, C01.FR.03",
    ("the Ended event has triggerReason StopAuthorized and stoppedReason Local", "the connector reports Available"),
    _fault("TC_E_06_CS", "local_stop_keeps_transaction", "Keeps the transaction open after a local stop.",
           "triggerReason is StopAuthorized"),
    preconditions="State is EnergyTransferStarted",
)
async def tc_e_06_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    await common.stop_authorized(ctx)
    _check_ended(ctx, trigger="StopAuthorized", stopped_reason="Local")
    await common.ev_disconnected(ctx)
    ctx.check("the connector reports Available", ctx.cp_calls("StatusNotification")[-1].payload.get("connectorStatus") == "Available",
              f"last={ctx.cp_calls('StatusNotification')[-1].payload.get('connectorStatus')}")


@_e(
    "TC_E_07_CS", "Table 105", "Stop transaction options - PowerPathClosed - Local stop",
    "With TxStopPoint PowerPathClosed a local stop ends the session.",
    "E06.FR.06, E06.FR.15",
    ("the Ended event has triggerReason StopAuthorized",),
    _fault("TC_E_07_CS", "power_path_stop_ignored", "Ignores a local stop while TxStopPoint is PowerPathClosed.",
           "triggerReason is StopAuthorized"),
    configure=_cfg(**{"TxCtrlr.TxStopPoint": "PowerPathClosed"}),
    preconditions="State is EnergyTransferStarted",
)
async def tc_e_07_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    await common.stop_authorized(ctx)
    _check_ended(ctx, trigger="StopAuthorized")


@_e(
    "TC_E_35_CS", "Table 106", "Stop transaction options - PowerPathClosed - Remote stop",
    "A RequestStopTransaction ends the session with stoppedReason Remote.",
    "E06.FR.06, E06.FR.15",
    ("RequestStopTransactionResponse status is Accepted", "the Ended event has triggerReason RemoteStop and stoppedReason Remote"),
    _fault("TC_E_35_CS", "remote_stop_ignored", "Ignores a RequestStopTransaction.",
           "RequestStopTransactionResponse status is Accepted"),
    configure=_cfg(**{"TxCtrlr.TxStopPoint": "PowerPathClosed"}),
    preconditions="State is EnergyTransferStarted",
)
async def tc_e_35_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    transaction_id = ctx.cp.transaction.transaction_id
    response = await ctx.send("RequestStopTransaction", {"transactionId": transaction_id})
    ctx.check_equal("RequestStopTransactionResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.4)
    if ctx.part6_edition >= 4:
        # Edition 4 spreads the stop markers across the events: triggerReason RemoteStop is
        # required on one of the TransactionEventRequests, while stoppedReason Remote and
        # eventType Ended are required on the last one. Edition 3 required all three on the
        # same event, and that branch is unchanged.
        events = _tx(ctx)
        last = events[-1] if events else {}
        ctx.check(
            "E35: one of the TransactionEventRequests has triggerReason RemoteStop",
            any(event.get("triggerReason") == "RemoteStop" for event in events),
            f"triggerReasons={[event.get('triggerReason') for event in events]}",
        )
        ctx.check_equal("E35: the last TransactionEventRequest is an Ended event", (last or {}).get("eventType"), "Ended")
        ctx.check_equal("E35: the last TransactionEventRequest has stoppedReason Remote", _info(last).get("stoppedReason"), "Remote")
    else:
        _check_ended(ctx, trigger="RemoteStop", stopped_reason="Remote")


@_e(
    "TC_E_37_CS", "Table 107", "Stop transaction options - PowerPathClosed - EV side disconnect",
    "With StopTxOnEVSideDisconnect false an EV-side disconnect still ends the session.",
    "E06.FR.06, E06.FR.15",
    ("the Ended event has triggerReason EVCommunicationLost, chargingState Idle and stoppedReason EVDisconnected",),
    _fault("TC_E_37_CS", "ev_side_disconnect_keeps_transaction", "Keeps the session open when the EV side disconnects.",
           "triggerReason is EVCommunicationLost"),
    configure=_cfg(**{"TxCtrlr.TxStopPoint": "PowerPathClosed", "TxCtrlr.StopTxOnEVSideDisconnect": "false"}),
    preconditions="State is EnergyTransferSuspended",
)
async def tc_e_37_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    await ctx.cp.suspend_ev()
    await ctx.cp.unplug()
    await ctx.settle(0.3)
    if ctx.part6_edition >= 4:
        # Edition 4 accepts stoppedReason StoppedByEV as well, and names it the preferred
        # value; Edition 3 allowed EVDisconnected only. That branch is unchanged.
        _check_ended(
            ctx,
            trigger="EVCommunicationLost",
            stopped_reason=("EVDisconnected", "StoppedByEV"),
            charging_state="Idle",
        )
    else:
        _check_ended(ctx, trigger="EVCommunicationLost", stopped_reason="EVDisconnected", charging_state="Idle")


@_e(
    "TC_E_08_CS", "Table 108", "Stop transaction options - EnergyTransfer stopped - StopAuthorized",
    "With TxStopPoint EnergyTransfer a StopAuthorized ends the session.",
    "E06.FR.07, E06.FR.15",
    ("the Ended event has triggerReason StopAuthorized",),
    _fault("TC_E_08_CS", "energy_transfer_stop_point_ignored", "Ignores StopAuthorized while TxStopPoint is EnergyTransfer.",
           "triggerReason is StopAuthorized"),
    configure=_cfg(**{"TxCtrlr.TxStopPoint": "EnergyTransfer"}),
    preconditions="State is EnergyTransferStarted",
)
async def tc_e_08_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    await common.stop_authorized(ctx)
    _check_ended(ctx, trigger="StopAuthorized")


@_e(
    "TC_E_22_CS", "Table 109", "Stop transaction options - EnergyTransfer stopped - SuspendedEV",
    "With TxStopPoint EnergyTransfer the EV suspending ends or suspends the session.",
    "E06.FR.07, E06.FR.15",
    ("an event reports chargingState SuspendedEV or stoppedReason StoppedByEV",),
    _fault("TC_E_22_CS", "suspend_ev_reports_charging", "Keeps charging when the EV suspends the energy transfer.",
           "an event reports chargingState SuspendedEV or stoppedReason StoppedByEV"),
    configure=_cfg(**{"TxCtrlr.TxStopPoint": "EnergyTransfer"}),
    preconditions="State is EnergyTransferStarted",
    notes="Validated against Part 6 Edition 3 (FINAL 2023-06-30), which accepts either an Ended event with chargingState EVConnected and stoppedReason StoppedByEV or an Updated event with chargingState SuspendedEV. Edition 4 dropped the Updated branch and requires the Ended form. The reference station sends the Ended form when TxStopPoint names EnergyTransfer, so the case passes under both editions and the expected-failure list is empty. See COVERAGE-RECONCILIATION.md.",
    doc="Part 6 (2023-06-30 and Edition 4)",
)
async def tc_e_22_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    await ctx.cp.suspend_ev()
    await ctx.settle(0.3)
    events = _tx(ctx)
    seen = [(e.get("eventType"), _info(e).get("chargingState"), _info(e).get("stoppedReason")) for e in events]
    if ctx.part6_edition >= 4:
        # Edition 4 dropped the Updated branch: the EV suspending has to end the session,
        # with an Ended event carrying EVConnected and StoppedByEV.
        ctx.check(
            "an Ended event reports chargingState EVConnected and stoppedReason StoppedByEV",
            any(
                e.get("eventType") == "Ended"
                and _info(e).get("chargingState") == "EVConnected"
                and _info(e).get("stoppedReason") == "StoppedByEV"
                for e in events
            ),
            f"events={seen}",
        )
        return
    ctx.check(
        "an event reports chargingState SuspendedEV or stoppedReason StoppedByEV",
        any(
            _info(e).get("chargingState") == "SuspendedEV" or _info(e).get("stoppedReason") == "StoppedByEV"
            for e in events
        ),
        f"events={seen}",
    )


@_e(
    "TC_E_14_CS", "Table 110", "Stop transaction options - EVDisconnected - Charging Station side",
    "With TxStopPoint EVConnected unplugging ends the session and frees the connector.",
    "E06.FR.02, E06.FR.15",
    ("the connector reports Available", "the Ended event has triggerReason EVCommunicationLost and chargingState Idle"),
    _fault("TC_E_14_CS", "ev_connected_stop_point_ignored", "Keeps the session open after the cable is removed.",
           "triggerReason is EVCommunicationLost"),
    configure=_cfg(**{"TxCtrlr.TxStopPoint": "EVConnected"}),
    preconditions="State is EVConnectedPostSession",
)
async def tc_e_14_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    await common.ev_disconnected(ctx)
    await ctx.settle(0.3)
    if ctx.part6_edition >= 4:
        # Edition 4 widens the accepted stoppedReason: the transaction was not stopped by a
        # RequestStopTransaction, so Local, EVDisconnected or no stoppedReason at all are all
        # conformant, and the single Edition 3 check would fail a station that omits it.
        ended = _ended(ctx)
        ctx.check(
            "a TransactionEventRequest with eventType Ended is sent",
            ended is not None,
            f"eventTypes={[e.get('eventType') for e in _tx(ctx)]}",
        )
        ctx.check_equal("triggerReason is EVCommunicationLost", (ended or {}).get("triggerReason"), "EVCommunicationLost")
        reason = _info(ended).get("stoppedReason")
        ctx.check(
            "E14: stoppedReason is Local, EVDisconnected or omitted",
            reason in (None, "Local", "EVDisconnected"),
            f"stoppedReason={reason!r}",
        )
        ctx.check_equal("chargingState is Idle", _info(ended).get("chargingState"), "Idle")
    else:
        _check_ended(ctx, trigger="EVCommunicationLost", stopped_reason=("Local", "EVDisconnected"), charging_state="Idle")


async def _ev_side_disconnect(ctx: CaseContext, *, allowed: tuple[str, ...], label: str) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    await ctx.cp.suspend_ev()
    await ctx.cp.unplug()
    await ctx.settle(0.3)
    _check_ended(ctx, trigger="EVCommunicationLost", stopped_reason=allowed, charging_state="Idle", label=label)


@_e(
    "TC_E_20_CS", "Table 111", "Stop transaction options - EVDisconnected - EV side (IEC 61851-1 EV)",
    "An EV-side disconnect ends the session with stoppedReason EVDisconnected.",
    "E06.FR.02, E06.FR.15",
    ("the Ended event has triggerReason EVCommunicationLost, chargingState Idle and stoppedReason EVDisconnected",),
    _fault("TC_E_20_CS", "ev_side_disconnect_not_ended", "Leaves the session open on an EV-side disconnect.",
           "triggerReason is EVCommunicationLost"),
    configure=_cfg(**{"TxCtrlr.TxStopPoint": "EVConnected", "TxCtrlr.StopTxOnEVSideDisconnect": "false"}),
    preconditions="State is EnergyTransferSuspended",
)
async def tc_e_20_cs(ctx: CaseContext) -> None:
    await _ev_side_disconnect(ctx, allowed=("EVDisconnected",), label="E20")


@_e(
    "TC_E_54_CS", "Table 112", "Stop transaction options - EVDisconnected - EV side (other EV)",
    "An EV-side disconnect ends the session with stoppedReason StoppedByEV or EVDisconnected.",
    "E06.FR.02, E06.FR.15",
    ("the Ended event has triggerReason EVCommunicationLost and chargingState Idle",),
    _fault("TC_E_54_CS", "ev_side_disconnect_no_reason", "Ends the session without an EV-side stoppedReason.",
           "stoppedReason is StoppedByEV or EVDisconnected"),
    configure=_cfg(**{"TxCtrlr.TxStopPoint": "EVConnected", "TxCtrlr.StopTxOnEVSideDisconnect": "false"}),
    preconditions="State is EnergyTransferSuspended",
)
async def tc_e_54_cs(ctx: CaseContext) -> None:
    await _ev_side_disconnect(ctx, allowed=("StoppedByEV", "EVDisconnected"), label="E54")


@_e(
    "TC_E_15_CS", "Table 113", "Stop transaction options - StopAuthorized - Local",
    "With TxStopPoint Authorized a presented idToken ends the session with stoppedReason Local.",
    "E06.FR.03, E06.FR.15",
    ("the Ended event has triggerReason StopAuthorized and stoppedReason Local",),
    _fault("TC_E_15_CS", "authorized_stop_point_ignored", "Ignores a local stop while TxStopPoint is Authorized.",
           "triggerReason is StopAuthorized"),
    configure=_cfg(**{"TxCtrlr.TxStopPoint": "Authorized"}),
    preconditions="State is EnergyTransferStarted",
)
async def tc_e_15_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    await common.stop_authorized(ctx)
    _check_ended(ctx, trigger="StopAuthorized", stopped_reason="Local")


@_e(
    "TC_E_21_CS", "Table 114", "Stop transaction options - StopAuthorized - Remote",
    "With TxStopPoint Authorized a remote stop ends the session with stoppedReason Remote.",
    "E06.FR.03, E06.FR.15, F03.FR.09",
    ("RequestStopTransactionResponse status is Accepted", "the Ended event has triggerReason RemoteStop and stoppedReason Remote"),
    _fault("TC_E_21_CS", "authorized_remote_stop_ignored", "Ignores RequestStopTransaction while TxStopPoint is Authorized.",
           "triggerReason is RemoteStop"),
    configure=_cfg(**{"TxCtrlr.TxStopPoint": "Authorized"}),
    preconditions="State is EnergyTransferStarted",
)
async def tc_e_21_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    response = await ctx.send("RequestStopTransaction", {"transactionId": ctx.cp.transaction.transaction_id})
    ctx.check_equal("RequestStopTransactionResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.4)
    _check_ended(ctx, trigger="RemoteStop", stopped_reason="Remote")


@_e(
    "TC_E_19_CS", "Table 115", "Stop transaction options - ParkingBayUnoccupied",
    "With TxStopPoint ParkingBayOccupied leaving the bay ends the session.",
    "E06.FR.01, E06.FR.15",
    ("the Ended event has triggerReason EVDeparted and stoppedReason Local",),
    _fault("TC_E_19_CS", "parking_bay_stop_point_ignored", "Keeps the session open after the EV leaves the bay.",
           "triggerReason is EVDeparted"),
    configure=_cfg(**{"TxCtrlr.TxStopPoint": "ParkingBayOccupancy"}),
    preconditions="State is EVDisconnected",
)
async def tc_e_19_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    await ctx.cp.leave_parking_bay()
    await ctx.settle(0.3)
    _check_ended(ctx, trigger="EVDeparted", stopped_reason="Local")


@_e(
    "TC_E_16_CS", "Table 96", "Stop transaction options - Deauthorized - Invalid idToken",
    "A queued offline event answered with idTokenInfo Invalid deauthorizes the transaction.",
    "E06.FR.04, E06.FR.15, C15.FR.04",
    ("the queued event is marked offline", "the Ended event has triggerReason Deauthorized and stoppedReason DeAuthorized"),
    _fault("TC_E_16_CS", "offline_invalid_not_deauthorized", "Leaves the transaction running when the CSMS calls the token invalid.",
           "triggerReason is Deauthorized"),
    configure=_cfg(**{"TxCtrlr.TxStopPoint": "Authorized", "TxCtrlr.StopTxOnInvalidId": "true",
                      "AuthCtrlr.AuthEnabled": "true", "AuthCtrlr.OfflineTxForUnknownIdEnabled": "true",
                      "OCPPCommCtrlr.RetryBackOffWaitMinimum": "1"}),
    preconditions="State is StartOfflineTransaction",
)
async def tc_e_16_cs(ctx: CaseContext) -> None:
    if getattr(ctx.cp, "external", False):
        # Not a cache read: the case needs the station offline for the length of a transaction,
        # and this run has no way to hold it offline. The cache entry it seeds comes after that.
        ctx.skip(
            "the case needs the station held offline for the length of a transaction; a CSMS can "
            "drop the connection but cannot stop the station reconnecting, and this run has no way "
            "to hold it offline, so the offline stretch cannot be set up"
        )
    await common.booted(ctx)
    ctx.cp.auth.cache.enabled = True
    from ..authstore import AuthEntry

    ctx.cp.auth.cache.store(AuthEntry(id_token=ctx.cp.cfg.valid_id_token, status="Accepted"))
    listener = common.listener_in_use(ctx)
    before = ctx.csms.connection_count
    await ctx.csms.go_away(listener)
    await ctx.settle(0.2)
    await ctx.cp.enter_parking_bay()
    await ctx.cp.plug_in()
    await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    await ctx.cp.start_energy_transfer()
    ctx.csms.set_default("TransactionEvent", {"idTokenInfo": {"status": "Invalid"}})
    await ctx.csms.come_back(listener)
    try:
        await ctx.csms.wait_for_cp(timeout=10.0, after=before)
    except Exception:  # noqa: BLE001
        pass
    await ctx.settle(1.5)
    ctx.check(
        "the queued event is marked offline",
        any(event.get("offline") is True for event in _tx(ctx)),
        f"events={[(e.get('eventType'), e.get('offline')) for e in _tx(ctx)]}",
    )
    _check_ended(ctx, trigger="Deauthorized", stopped_reason="DeAuthorized")


@_e(
    "TC_E_17_CS", "Table 97", "Stop transaction options - Deauthorized - EV side disconnect",
    "With StopTxOnEVSideDisconnect true an EV-side disconnect ends the session.",
    "E06.FR.04, E06.FR.15",
    ("the Ended event has triggerReason EVCommunicationLost, chargingState Idle and stoppedReason EVDisconnected",),
    _fault("TC_E_17_CS", "deauthorized_disconnect_ignored", "Keeps the session open when the EV side disconnects.",
           "triggerReason is EVCommunicationLost"),
    configure=_cfg(**{"TxCtrlr.TxStopPoint": "Authorized", "TxCtrlr.StopTxOnEVSideDisconnect": "true",
                      "OCPPCommCtrlr.UnlockOnEVSideDisconnect": "false"}),
    preconditions="State is EnergyTransferSuspended",
)
async def tc_e_17_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    await ctx.cp.suspend_ev()
    await ctx.cp.unplug()
    await ctx.settle(0.3)
    _check_ended(ctx, trigger="EVCommunicationLost", stopped_reason="EVDisconnected", charging_state="Idle")


@_e(
    "TC_E_39_CS", "Table 98", "Stop transaction options - Deauthorized - timeout",
    "An authorized session with no EV ends on the EV connection timeout.",
    "E06.FR.04, E06.FR.15",
    ("the Ended event has triggerReason EVConnectTimeout and stoppedReason Timeout",),
    _fault("TC_E_39_CS", "deauthorized_timeout_ignored", "Leaves the session open after the EV connection timeout.",
           "triggerReason is EVConnectTimeout"),
    configure=_cfg(**{"TxCtrlr.TxStopPoint": "Authorized", "TxCtrlr.EVConnectionTimeOut": "1",
                      "AuthCtrlr.AuthEnabled": "true",
                      "LocalAuthListCtrlr.Enabled": "true", "LocalAuthListCtrlr.Available": "true"}),
    preconditions="State is Authorized (local) in Edition 3; State is Authorized in Edition 4",
)
async def tc_e_39_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    if ctx.part6_edition >= 4:
        # Edition 4's reusable state is "State is Authorized": the station holds an
        # authorization cached from the CSMS, which is exactly the one it must not resurrect
        # after the timeout.
        await common.authorized(ctx)
    else:
        # Edition 3's reusable state is "State is Authorized (local)", so the station holds a
        # standing local authorization. Edition 3's scenario stops at step 1 and asks for
        # nothing after the timeout, so the re-plug is not part of what this edition tests.
        await _authorized_local(ctx)
    await ctx.cp.ev_connect_timeout()
    await ctx.settle(0.3)
    if ctx.part6_edition >= 4:
        # Edition 4 makes eventType depend on TxStartPoint, and adds the connector-status and
        # cable-plug steps after the timeout. This case configures TxStopPoint Authorized and
        # leaves TxStartPoint at the station's default, so the "else Ended" branch is the one
        # it has to meet; the condition is read from the configuration rather than assumed.
        expected_event_type = "Updated" if "ParkingBayOccupancy" in ctx.cp.tx_start_points else "Ended"
        ended = _ended(ctx)
        ctx.check_equal("E39: triggerReason is EVConnectTimeout", (ended or {}).get("triggerReason"), "EVConnectTimeout")
        ctx.check_equal(
            "E39: the event type is the one TxStartPoint asks for", (ended or {}).get("eventType"), expected_event_type
        )
        ctx.check_equal("E39: stoppedReason is Timeout", _info(ended).get("stoppedReason"), "Timeout")
        before_events = len(_tx(ctx))
        await ctx.cp.plug_in()
        await ctx.settle(0.4)
        status = _last_connector_status(ctx, "E39")
        ctx.check_equal("E39: the connector reports Occupied when the cable is connected", status, "Occupied")
        reported = [event for frame in ctx.cp_calls("NotifyEvent") for event in (frame.payload or {}).get("eventData") or []]
        ctx.check(
            "E39: a NotifyEvent reports AvailabilityState Occupied for the connector",
            any(
                event.get("trigger") == "Delta"
                and event.get("actualValue") == "Occupied"
                and (event.get("component") or {}).get("name") == "Connector"
                and (event.get("variable") or {}).get("name") == "AvailabilityState"
                for event in reported
            ),
            f"events={reported}",
        )
        later = _tx(ctx)[before_events:]
        ctx.check(
            "E39: any TransactionEvent after the cable is connected uses triggerReason CablePluggedIn",
            # No event here is correct: the session this case ended was ended by an EV
            # connection timeout, and a station does not resurrect it on the next cable plug
            # (TC_E_05_CS and TC_E_39_CS are the two sides of that). The check is about the
            # triggerReason of the events a station does send, not about sending one.
            all(event.get("triggerReason") == "CablePluggedIn" for event in later),
            f"triggerReasons={[event.get('triggerReason') for event in later]}",
        )
        if later:
            # "should not be Charging" is a should, so it is recorded, not asserted.
            if _info(later[-1]).get("chargingState") == "Charging":
                ctx.note("Edition 4 says the station should not start charging on the cable event; it reported Charging")
            ctx.check_equal(
                "E39: the cable event's event type is the one TxStartPoint asks for",
                later[-1].get("eventType"),
                expected_event_type,
            )
        return
    _check_ended(ctx, trigger="EVConnectTimeout", stopped_reason="Timeout")


def _last_connector_status(ctx: CaseContext, label: str) -> str | None:
    """The connector status of the last StatusNotification, or None when there is none.

    A station that sends no StatusNotification at all is a finding about the station, and
    the case has to report it as a failed check: indexing the empty list made the case end
    as an error instead, which reads like a fault of the suite.
    """
    calls = ctx.cp_calls("StatusNotification")
    if not calls:
        ctx.check(f"{label}: a StatusNotificationRequest is sent", False, "no StatusNotificationRequest on the wire")
        return None
    return (calls[-1].payload or {}).get("connectorStatus")


async def _unlock_case(ctx: CaseContext, *, unlock: bool, label: str) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    await ctx.cp.suspend_ev()
    await ctx.cp.unplug()
    await ctx.settle(0.3)
    _check_ended(ctx, trigger="EVCommunicationLost", charging_state="Idle", label=label)
    await ctx.cp.unplug()
    await ctx.settle(0.2)
    status = _last_connector_status(ctx, label)
    ctx.check(
        f"{label}: the connector reports Available after the cable is released",
        status == "Available",
        f"last={status}",
    )


@_e(
    "TC_E_24_CS", "Table 116", "Disconnect cable on EV-side - UnlockOnEVSideDisconnect is true",
    "With UnlockOnEVSideDisconnect the EV-side disconnect ends the session and frees the connector.",
    "E09.FR.01, E09.FR.02, E09.FR.04",
    ("the Ended event has triggerReason EVCommunicationLost and chargingState Idle", "the connector reports Available"),
    _fault("TC_E_24_CS", "unlock_on_ev_side_disconnect_ignored", "Keeps the connector occupied after an EV-side disconnect.",
           "the connector reports Available after the cable is released"),
    configure=_cfg(**{"TxCtrlr.StopTxOnEVSideDisconnect": "true", "OCPPCommCtrlr.UnlockOnEVSideDisconnect": "true"}),
    preconditions="State is EnergyTransferSuspended",
)
async def tc_e_24_cs(ctx: CaseContext) -> None:
    await _unlock_case(ctx, unlock=True, label="E24")


@_e(
    "TC_E_25_CS", "Table 117", "Disconnect cable on EV-side - UnlockOnEVSideDisconnect is false",
    "Without UnlockOnEVSideDisconnect the session ends and the connector is released at the station side.",
    "E09.FR.01, E09.FR.03, E09.FR.04",
    ("the Ended event has triggerReason EVCommunicationLost and chargingState Idle", "the connector reports Available"),
    _fault("TC_E_25_CS", "no_unlock_keeps_connector", "Keeps the connector occupied after the station side is released.",
           "the connector reports Available after the cable is released"),
    configure=_cfg(**{"TxCtrlr.StopTxOnEVSideDisconnect": "true", "OCPPCommCtrlr.UnlockOnEVSideDisconnect": "false"}),
    preconditions="State is EnergyTransferSuspended",
    notes="The step that separates this case from TC_E_24_CS is a manual action at the station, which an automated suite cannot exercise, so the automated coverage is the same. See COVERAGE-RECONCILIATION.md.",
)
async def tc_e_25_cs(ctx: CaseContext) -> None:
    await _unlock_case(ctx, unlock=False, label="E25")


@_e(
    "TC_E_26_CS", "Table 118", "Disconnect cable on EV-side - Suspend transaction",
    "With StopTxOnEVSideDisconnect false the session is suspended and resumes when the EV returns.",
    "E10.FR.01, E10.FR.03",
    ("the event has triggerReason EVCommunicationLost and chargingState Idle", "the connector reports Available",
     "a later event reports chargingState Charging"),
    _fault("TC_E_26_CS", "suspend_does_not_resume", "Never resumes the session when the EV reconnects.",
           "the reconnected cable is reported"),
    configure=_cfg(**{"TxCtrlr.TxStopPoint": "Authorized", "TxCtrlr.StopTxOnEVSideDisconnect": "false",
                      "OCPPCommCtrlr.UnlockOnEVSideDisconnect": "false"}),
    preconditions="State is EnergyTransferSuspended",
)
async def tc_e_26_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    await ctx.cp.suspend_ev()
    # The setup plugged the cable in and started charging, so its events carry
    # CablePluggedIn and Charging too: the reconnection this case is about is only what
    # the second plug-in produced, and the cursor is taken before it.
    reconnect_mark = len(_tx(ctx))
    await ctx.cp.unplug()
    await ctx.settle(0.3)
    ctx.check(
        "the event has triggerReason EVCommunicationLost and chargingState Idle",
        any(e.get("triggerReason") == "EVCommunicationLost" and _info(e).get("chargingState") == "Idle" for e in _tx(ctx)),
        f"events={[(e.get('triggerReason'), _info(e).get('chargingState')) for e in _tx(ctx)]}",
    )
    status = _last_connector_status(ctx, "E26")
    ctx.check("the connector reports Available", status == "Available", f"last={status}")
    await ctx.cp.plug_in()
    await ctx.settle(0.3)
    ctx.check(
        "the reconnected cable is reported",
        any(e.get("triggerReason") == "CablePluggedIn" for e in _tx(ctx, reconnect_mark)),
        f"triggerReasons={[e.get('triggerReason') for e in _tx(ctx, reconnect_mark)]}",
    )
    await ctx.cp.start_energy_transfer()
    await ctx.settle(0.3)
    ctx.check(
        "a later event reports chargingState Charging",
        any(_info(e).get("chargingState") == "Charging" for e in _tx(ctx, reconnect_mark)),
        f"states={[_info(e).get('chargingState') for e in _tx(ctx, reconnect_mark)]}",
    )


@_e(
    "TC_E_27_CS", "Table 119", "Disconnect cable on EV-side - Suspend transaction - Fixed cable connection timeout",
    "A suspended session that is not resumed ends on the EV connection timeout.",
    "E10.FR.02, E10.FR.03",
    ("the event has triggerReason EVCommunicationLost", "the session ends with triggerReason EVConnectTimeout and stoppedReason Timeout"),
    _fault("TC_E_27_CS", "suspended_session_never_times_out", "Leaves the suspended session open forever.",
           "triggerReason is EVConnectTimeout"),
    configure=_cfg(**{"TxCtrlr.TxStopPoint": "Authorized", "TxCtrlr.StopTxOnEVSideDisconnect": "false",
                      "OCPPCommCtrlr.UnlockOnEVSideDisconnect": "false", "TxCtrlr.EVConnectionTimeOut": "1"}),
    preconditions="State is EnergyTransferSuspended",
)
async def tc_e_27_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    await ctx.cp.suspend_ev()
    await ctx.cp.unplug()
    await ctx.settle(0.3)
    ctx.check(
        "the event has triggerReason EVCommunicationLost",
        any(e.get("triggerReason") == "EVCommunicationLost" for e in _tx(ctx)),
        f"triggerReasons={[e.get('triggerReason') for e in _tx(ctx)]}",
    )
    await ctx.cp.ev_connect_timeout()
    await ctx.settle(0.3)
    _check_ended(ctx, trigger="EVConnectTimeout", stopped_reason="Timeout")


# ---------------------------------------------------------------------------
# Table 120-126: GetTransactionStatus
# ---------------------------------------------------------------------------
@_e(
    "TC_E_28_CS", "Table 120", "Check Transaction status - TransactionId unknown",
    "An unknown transactionId reports no ongoing transaction and no queued messages.",
    "E14.FR.01",
    ("GetTransactionStatusResponse ongoingIndicator is false", "messagesInQueue is false"),
    _fault("TC_E_28_CS", "unknown_transaction_reported_ongoing", "Reports an unknown transaction as ongoing.",
           "ongoingIndicator is false"),
)
async def tc_e_28_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await ctx.csms.call("GetTransactionStatus", {"transactionId": "TX-DOES-NOT-EXIST"})
    ctx.check_equal("GetTransactionStatusResponse ongoingIndicator is false", response.get("ongoingIndicator"), False)
    ctx.check_equal("messagesInQueue is false", response.get("messagesInQueue"), False)


@_e(
    "TC_E_30_CS", "Table 122", "Check Transaction status - Ongoing - without message in queue",
    "An ongoing transaction reports ongoingIndicator true and no queued messages.",
    "E14.FR.02, E14.FR.05",
    ("ongoingIndicator is true", "messagesInQueue is false"),
    _fault("TC_E_30_CS", "ongoing_not_reported", "Reports an ongoing transaction as not ongoing.",
           "ongoingIndicator is true"),
    preconditions="State is EnergyTransferStarted",
)
async def tc_e_30_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    response = await ctx.csms.call("GetTransactionStatus", {"transactionId": ctx.cp.transaction.transaction_id})
    ctx.check_equal("ongoingIndicator is true", response.get("ongoingIndicator"), True)
    ctx.check_equal("messagesInQueue is false", response.get("messagesInQueue"), False)


@_e(
    "TC_E_32_CS", "Table 124", "Check Transaction status - Ended - without message in queue",
    "An ended transaction reports ongoingIndicator false and no queued messages.",
    "E14.FR.03, E14.FR.05",
    ("ongoingIndicator is false", "messagesInQueue is false"),
    _fault("TC_E_32_CS", "ended_reported_ongoing", "Reports an ended transaction as ongoing.",
           "ongoingIndicator is false"),
    preconditions="State is EnergyTransferStarted, ParkingBayUnoccupied",
)
async def tc_e_32_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    transaction_id = ctx.cp.transaction.transaction_id
    await common.stop_authorized(ctx)
    await common.ev_disconnected(ctx)
    await ctx.cp.leave_parking_bay()
    await ctx.settle(0.3)
    response = await ctx.csms.call("GetTransactionStatus", {"transactionId": transaction_id})
    ctx.check_equal("ongoingIndicator is false", response.get("ongoingIndicator"), False)
    ctx.check_equal("messagesInQueue is false", response.get("messagesInQueue"), False)


@_e(
    "TC_E_34_CS", "Table 126", "Check Transaction status - Without transactionId - without message in queue",
    "Without a transactionId the ongoingIndicator is omitted and messagesInQueue is false.",
    "E14.FR.06, E14.FR.08",
    ("ongoingIndicator is omitted", "messagesInQueue is false"),
    _fault("TC_E_34_CS", "no_transaction_id_reports_ongoing", "Sends an ongoingIndicator when no transactionId was given.",
           "ongoingIndicator is omitted"),
)
async def tc_e_34_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await ctx.csms.call("GetTransactionStatus", {})
    ctx.check("ongoingIndicator is omitted", "ongoingIndicator" not in response, f"response={response}")
    ctx.check_equal("messagesInQueue is false", response.get("messagesInQueue"), False)


async def _offline_queue(ctx: CaseContext, *, stop: bool, label: str):
    """Go offline mid-transaction, optionally stop, and reconnect."""
    listener = common.listener_in_use(ctx)
    before = ctx.csms.connection_count
    await ctx.csms.go_away(listener)
    await ctx.settle(0.2)
    if stop:
        await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
        await ctx.cp.unplug()
        await ctx.cp.leave_parking_bay()
    await ctx.csms.come_back(listener)
    try:
        await ctx.csms.wait_for_cp(timeout=10.0, after=before)
    except Exception:  # noqa: BLE001
        pass
    await ctx.settle(1.5)


@_e(
    "TC_E_29_CS", "Table 121", "Check Transaction status - Ongoing - with message in queue",
    "An ongoing transaction with queued meter values reports both flags true, then flushes them.",
    "E14.FR.02, E14.FR.04",
    ("ongoingIndicator is true", "messagesInQueue is true", "the flushed events are marked offline and carry meterValues"),
    _fault("TC_E_29_CS", "queue_not_reported", "Reports messagesInQueue false while the queue is not empty.",
           "messagesInQueue is true"),
    configure=_cfg(**{"OCPPCommCtrlr.RetryBackOffWaitMinimum": "1", "OCPPCommCtrlr.RetryBackOffRandomRange": "0",
                      "OCPPCommCtrlr.OfflineThreshold": "61",
                      "SampledDataCtrlr.TxUpdatedInterval": "1"}),
    preconditions="State is EnergyTransferStarted",
)
async def tc_e_29_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    transaction_id = ctx.cp.transaction.transaction_id
    listener = common.listener_in_use(ctx)
    await ctx.csms.go_away(listener)
    await ctx.settle(1.6)
    answers = common.ask_while_queued(ctx, {"transactionId": transaction_id})
    await ctx.csms.come_back(listener)
    status = await common.wait_for_answer(answers)
    ctx.check_equal("ongoingIndicator is true", status.get("ongoingIndicator"), True)
    ctx.check_equal("messagesInQueue is true", status.get("messagesInQueue"), True)
    events = await common.wait_for_events(
        ctx, lambda seen: any(e.get("offline") is True and e.get("meterValue") for e in seen)
    )
    flushed = [e for e in events if e.get("offline") is True]
    ctx.check(
        "the flushed events are marked offline and carry meterValues",
        bool(flushed) and any(e.get("meterValue") for e in flushed),
        f"offline events={[(e.get('eventType'), bool(e.get('meterValue'))) for e in flushed]}",
    )


@_e(
    "TC_E_31_CS", "Table 123", "Check Transaction status - Ended - with message in queue",
    "A transaction stopped offline reports ongoingIndicator false with messages still queued.",
    "E14.FR.03, E14.FR.04",
    ("ongoingIndicator is false", "messagesInQueue is true", "an Ended event is flushed with offline true"),
    _fault("TC_E_31_CS", "ended_queue_not_reported", "Reports messagesInQueue false although the stop is still queued.",
           "messagesInQueue is true"),
    configure=_cfg(**{"OCPPCommCtrlr.RetryBackOffWaitMinimum": "1", "OCPPCommCtrlr.RetryBackOffRandomRange": "0",
                      "OCPPCommCtrlr.OfflineThreshold": "61"}),
    preconditions="State is EnergyTransferStarted",
)
async def tc_e_31_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    transaction_id = ctx.cp.transaction.transaction_id
    listener = common.listener_in_use(ctx)
    await ctx.csms.go_away(listener)
    await ctx.settle(0.2)
    await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    await ctx.cp.unplug()
    await ctx.cp.leave_parking_bay()
    answers = common.ask_while_queued(ctx, {"transactionId": transaction_id})
    await ctx.csms.come_back(listener)
    status = await common.wait_for_answer(answers)
    ctx.check_equal("ongoingIndicator is false", status.get("ongoingIndicator"), False)
    ctx.check_equal("messagesInQueue is true", status.get("messagesInQueue"), True)
    events = await common.wait_for_events(
        ctx, lambda seen: any(e.get("eventType") == "Ended" and e.get("offline") is True for e in seen)
    )
    ctx.check(
        "an Ended event is flushed with offline true",
        any(e.get("eventType") == "Ended" and e.get("offline") is True for e in events),
        f"events={[(e.get('eventType'), e.get('offline')) for e in events]}",
    )
    if ctx.part6_edition >= 4:
        # Edition 4 adds a remote scenario: the EV stops the energy transfer while the station is
        # offline, and the flushed events run from EnergyTransferSuspended through
        # ParkingBayUnoccupied, where Edition 3 validated StopAuthorized through
        # ParkingBayUnoccupied only.
        await common.energy_transfer_started(ctx)
        transaction_id = ctx.cp.transaction.transaction_id
        # The window this scenario asserts over, taken before anything of it is queued. The
        # first scenario's Ended is already in the case's frames and is offline too, so a wait
        # or a read over the whole case can be answered by that event before this scenario has
        # flushed anything - which is the red CI kept seeing (chargingStates=['EVConnected']).
        remote_before = len(ctx.cp_calls("TransactionEvent"))
        # Every listener goes away, not just the primary: the station has a fallback URL and
        # reconnects to it within milliseconds, so closing one leaves it online and the
        # suspension is then sent live instead of queued. go_away only stops accepting - the
        # station notices on its next attempt - so the wait is for the station, not a sleep.
        for closed in list(ctx.csms.listeners):
            await ctx.csms.go_away(closed)
        await common.wait_until(lambda: not ctx.cp.online, 3.0)
        ctx.check(
            "E31: the station is offline before the EV suspends the transfer",
            not ctx.cp.online,
            f"online={ctx.cp.online} after waiting for the disconnect",
        )
        await ctx.settle(0.2)
        await ctx.cp.suspend_ev()
        await ctx.cp.unplug()
        await ctx.cp.leave_parking_bay()
        remote_answers = common.ask_while_queued(ctx, {"transactionId": transaction_id})
        for closed in list(ctx.csms.listeners):
            await ctx.csms.come_back(closed)
        await common.wait_for_answer(remote_answers)
        remote_events = await common.wait_for_events(
            ctx,
            lambda seen: _flush_reaches_the_end_of_the_scenario(seen[remote_before:]),
        )
        remote_events = remote_events[remote_before:]
        states = [
            (event.get("transactionInfo") or {}).get("chargingState")
            for event in remote_events
            if event.get("offline") is True
        ]
        ctx.check(
            "E31: the flushed events run from EnergyTransferSuspended",
            "SuspendedEV" in states,
            f"chargingStates={states}",
        )
        ctx.check(
            "E31: the flushed events end with the transaction ended",
            any(event.get("eventType") == "Ended" for event in remote_events),
            f"eventTypes={[event.get('eventType') for event in remote_events]}",
        )
        await ctx.settle(0.6)
        ctx.check(
            "E31: the connector reports Available again once the parking bay is free",
            (ctx.cp_calls("StatusNotification")[-1].payload or {}).get("connectorStatus") == "Available",
            f"last={(ctx.cp_calls('StatusNotification')[-1].payload or {}).get('connectorStatus')}",
        )


@_e(
    "TC_E_33_CS", "Table 125", "Check Transaction status - Without transactionId - with message in queue",
    "Without a transactionId a non-empty queue reports messagesInQueue true and no ongoingIndicator.",
    "E14.FR.06, E14.FR.07",
    ("ongoingIndicator is omitted", "messagesInQueue is true"),
    _fault("TC_E_33_CS", "no_transaction_id_queue_not_reported", "Reports messagesInQueue false while the queue is not empty.",
           "messagesInQueue is true"),
    configure=_cfg(**{"OCPPCommCtrlr.RetryBackOffWaitMinimum": "1", "OCPPCommCtrlr.RetryBackOffRandomRange": "0",
                      "OCPPCommCtrlr.OfflineThreshold": "61",
                      "SampledDataCtrlr.TxUpdatedInterval": "1"}),
    preconditions="State is EnergyTransferStarted",
)
async def tc_e_33_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    listener = common.listener_in_use(ctx)
    before = ctx.csms.connection_count
    await ctx.csms.go_away(listener)
    await ctx.settle(1.6)
    answers = common.ask_while_queued(ctx, {})
    await ctx.csms.come_back(listener)
    silence = common.SilenceWindow(ctx)
    await common.check_station_returned(ctx, before, silence)
    status = await common.wait_for_answer(answers, silence.remaining())
    ctx.check("ongoingIndicator is omitted", "ongoingIndicator" not in status, f"response={status}")
    ctx.check_equal("messagesInQueue is true", status.get("messagesInQueue"), True)


# ---------------------------------------------------------------------------
# Table 127-134: offline behaviour and transaction message retries
# ---------------------------------------------------------------------------
async def _retry_case(ctx: CaseContext, *, mode: str, attempts: int, succeed_on: int | None, label: str) -> None:
    """Drive one TransactionEvent through the retry policy, with the CSMS's timeout short.

    An ignored call costs the station's own call timeout, and the case needs it short so
    its time goes on the retry policy instead of on a reply that is never coming. That
    timeout belongs to the CSMS, not to this case: left shortened, every later case in the
    run gives up on a reply the suite expected to wait for. It is put back whatever the
    case does.
    """
    previous = ctx.csms.cfg.call_timeout
    ctx.csms.cfg.call_timeout = 1.0
    try:
        await _retry_run(ctx, mode=mode, attempts=attempts, succeed_on=succeed_on, label=label)
    finally:
        ctx.csms.cfg.call_timeout = previous


async def _retry_case_edition4(
    ctx: CaseContext, *, mode: str, attempts: int, succeed_on: int | None, label: str
) -> None:
    """The retry scenario Errata 2026-11 section 6.2.13 moved onto the suspend event.

    The errata replaced the message under test: because TxStartPoint combinations differ
    between stations, the retry is exercised on the TransactionEventRequest sent after the EV
    suspends energy transfer, which is step 3 of the case (triggerReason ChargingStateChanged,
    chargingState SuspendedEVSE) rather than the start event.
    """
    previous = ctx.csms.cfg.call_timeout
    ctx.csms.cfg.call_timeout = 15.0 if mode == "error" else 1.0
    try:
        before = len(ctx.cp_calls("TransactionEvent"))
        if mode == "ignore":
            ctx.csms.ignore_next("TransactionEvent", attempts + 2)
        else:
            ctx.csms.error_next("TransactionEvent", attempts + 2)
        if succeed_on is not None:
            # answer the n-th transmission only
            ctx.csms.reset_script()
            if mode == "ignore":
                ctx.csms.ignore_next("TransactionEvent", succeed_on - 1)
            else:
                ctx.csms.error_next("TransactionEvent", succeed_on - 1)
        await ctx.cp.suspend_evse()
        wanted = succeed_on if succeed_on is not None else attempts
        await ctx.wait_until(
            lambda: len(ctx.cp_calls("TransactionEvent")) - before >= wanted, timeout=20.0
        )
        await ctx.settle(1.5)
        sent = len(ctx.cp_calls("TransactionEvent")) - before
        if succeed_on is None:
            ctx.check_equal(f"{label}: the station sends the message {attempts} time(s)", sent, attempts)
        else:
            ctx.check_equal(f"{label}: the station stops after {succeed_on} transmission(s)", sent, succeed_on)
        first = (ctx.cp_calls("TransactionEvent")[before].payload or {}) if sent else {}
        ctx.check_equal(
            f"{label}: the retried message has triggerReason ChargingStateChanged",
            first.get("triggerReason"),
            "ChargingStateChanged",
        )
        ctx.check_equal(
            f"{label}: the retried message reports chargingState SuspendedEVSE",
            (first.get("transactionInfo") or {}).get("chargingState"),
            "SuspendedEVSE",
        )
    finally:
        ctx.csms.cfg.call_timeout = previous


async def _retry_run(ctx: CaseContext, *, mode: str, attempts: int, succeed_on: int | None, label: str) -> None:
    """One retry scenario, counted from the frames the case window holds."""
    before = len(ctx.cp_calls("TransactionEvent"))
    if mode == "ignore":
        ctx.csms.ignore_next("TransactionEvent", attempts + 2)
    elif mode == "error":
        ctx.csms.error_next("TransactionEvent", attempts + 2)
    if succeed_on is not None and mode in ("ignore", "error"):
        # answer the n-th transmission only
        ctx.csms.reset_script()
        if mode == "ignore":
            ctx.csms.ignore_next("TransactionEvent", succeed_on - 1)
        else:
            ctx.csms.error_next("TransactionEvent", succeed_on - 1)
    await ctx.cp.start_energy_transfer()
    # Wait for the transmissions the case is about, not for a stopwatch: a fixed
    # sleep is either wasted time or, on a loaded machine, too short. The budget is
    # generous because the station's own retry pacing decides when they arrive.
    wanted = succeed_on if succeed_on is not None else attempts
    await ctx.wait_until(
        lambda: len(ctx.cp_calls("TransactionEvent")) - before >= wanted, timeout=20.0
    )
    # Then give it a moment to prove it really stopped there.
    await ctx.settle(1.5)
    sent = len(ctx.cp_calls("TransactionEvent")) - before
    if succeed_on is None:
        ctx.check_equal(f"{label}: the station sends the message {attempts} time(s)", sent, attempts)
    else:
        ctx.check_equal(f"{label}: the station stops after {succeed_on} transmission(s)", sent, succeed_on)


@_e(
    "TC_E_41_CS", "Table 128", "Retry sending transaction message when failed - Max retry count reached",
    "An unanswered TransactionEvent is retried MessageAttemptsTransactionEvent times, then dropped."
    " The retry interval is configured too, so the pacing the count is measured against is the case's own rather than whatever the station arrived with.",
    "E13.FR.01, E13.FR.02, E13.FR.03, E13.FR.04",
    ("the station sends the message 3 time(s)",),
    _fault("TC_E_41_CS", "no_transaction_retry", "Sends a TransactionEvent only once.",
           "the station sends the message 3 time(s)"),
    configure=_cfg(**{"OCPPCommCtrlr.RetryBackOffWaitMinimum": "1", "OCPPCommCtrlr.RetryBackOffRandomRange": "0",
                      "OCPPCommCtrlr.MessageAttempts#TransactionEvent": "3",
                      "OCPPCommCtrlr.MessageAttemptInterval#TransactionEvent": "1"}),
    preconditions="State is Authorized, EVConnectedPreSession",
)
async def tc_e_41_cs(ctx: CaseContext) -> None:
    if getattr(ctx.cp, "external", False):
        # The case works by never answering a TransactionEvent, and the station then spends
        # its own call timeout on every attempt. In simulated mode the case shortens that
        # timeout on the station it owns; a CSMS cannot change a real station's timeout, and
        # the rig action that starts energy transfer waits behind the blocked call, so the
        # case runs out of budget before it can count anything. A station configured with a
        # short MessageTimeout would let it run - that is the station's choice, not something
        # this suite can ask for - so this is a limit of what a CSMS controls.
        raise ActionUnavailable(
            "the case depends on shortening the station's own call timeout so an unanswered "
            "TransactionEvent does not consume the budget, and a CSMS cannot change a real "
            "station's timeout"
        )
    # The station's call timeout is bound when it connects, so shorten it
    # before boot: an unanswered call must not eat the whole case budget.
    ctx.cp.cfg.call_timeout = 1.0
    await common.booted(ctx)
    await common.ev_connected_pre_session(ctx)
    await common.authorized(ctx)
    if ctx.part6_edition >= 4:
        # Errata 2026-11 section 6.2.13: the same retry rule, exercised on the
        # TransactionEvent sent after the EV suspends energy transfer. Its reusable states are
        # Authorized, EVConnectedPreSession and EnergyTransferStarted, so the session is in
        # energy transfer before the suspend event is the one under test.
        await common.energy_transfer_started(ctx)
        await _retry_case_edition4(ctx, mode="ignore", attempts=3, succeed_on=None, label="E41")
        return
    await _retry_case(ctx, mode="ignore", attempts=3, succeed_on=None, label="E41")


@_e(
    "TC_E_50_CS", "Table 129", "Retry sending transaction message when failed - Max retry count reached - CallError",
    "A TransactionEvent answered with a CallError is retried, then dropped."
    " The retry interval is configured too, so the pacing the count is measured against is the case's own rather than whatever the station arrived with.",
    "E13.FR.01, E13.FR.02, E13.FR.03, E13.FR.04",
    ("the station sends the message 3 time(s)",),
    _fault("TC_E_50_CS", "no_transaction_retry_on_call_error", "Gives up on a CallError without retrying.",
           "the station sends the message 3 time(s)"),
    configure=_cfg(**{"OCPPCommCtrlr.RetryBackOffWaitMinimum": "1", "OCPPCommCtrlr.RetryBackOffRandomRange": "0",
                      "OCPPCommCtrlr.MessageAttempts#TransactionEvent": "3",
                      "OCPPCommCtrlr.MessageAttemptInterval#TransactionEvent": "1"}),
    preconditions="State is Authorized, EVConnectedPreSession",
)
async def tc_e_50_cs(ctx: CaseContext) -> None:
    # The station's call timeout is bound when it connects, so shorten it
    # before boot: an unanswered call must not eat the whole case budget.
    # The peer answers with an error immediately, so the timeout only has to be
    # longer than a slow machine, never short enough to race the answer.
    ctx.cp.cfg.call_timeout = 15.0
    await common.booted(ctx)
    await common.ev_connected_pre_session(ctx)
    await common.authorized(ctx)
    if ctx.part6_edition >= 4:
        # Errata 2026-11 section 6.2.13: the same retry rule, exercised on the
        # TransactionEvent sent after the EV suspends energy transfer. Its reusable states are
        # Authorized, EVConnectedPreSession and EnergyTransferStarted, so the session is in
        # energy transfer before the suspend event is the one under test.
        await common.energy_transfer_started(ctx)
        await _retry_case_edition4(ctx, mode="error", attempts=3, succeed_on=None, label="E50")
        return
    await _retry_case(ctx, mode="error", attempts=3, succeed_on=None, label="E50")


@_e(
    "TC_E_42_CS", "Table 130", "Retry sending transaction message when failed - Success before the max retry count",
    "A TransactionEvent answered on the second attempt is not retried further."
    " The retry interval is configured too, so the pacing the count is measured against is the case's own rather than whatever the station arrived with.",
    "E13.FR.01, E13.FR.02, E13.FR.03",
    ("the station stops after 2 transmission(s)",),
    _fault("TC_E_42_CS", "retry_ignores_success", "Keeps retrying a TransactionEvent that was already answered.",
           "the station stops after 2 transmission(s)"),
    configure=_cfg(**{"OCPPCommCtrlr.RetryBackOffWaitMinimum": "1", "OCPPCommCtrlr.RetryBackOffRandomRange": "0",
                      "OCPPCommCtrlr.MessageAttempts#TransactionEvent": "3",
                      "OCPPCommCtrlr.MessageAttemptInterval#TransactionEvent": "1"}),
    preconditions="State is Authorized, EVConnectedPreSession",
)
async def tc_e_42_cs(ctx: CaseContext) -> None:
    # The station's call timeout is bound when it connects, so shorten it
    # before boot: an unanswered call must not eat the whole case budget.
    ctx.cp.cfg.call_timeout = 1.0
    await common.booted(ctx)
    await common.ev_connected_pre_session(ctx)
    await common.authorized(ctx)
    if ctx.part6_edition >= 4:
        # Errata 2026-11 section 6.2.13: the same retry rule, exercised on the
        # TransactionEvent sent after the EV suspends energy transfer. Its reusable states are
        # Authorized, EVConnectedPreSession and EnergyTransferStarted, so the session is in
        # energy transfer before the suspend event is the one under test.
        await common.energy_transfer_started(ctx)
        await _retry_case_edition4(ctx, mode="ignore", attempts=3, succeed_on=2, label="E42")
        return
    await _retry_case(ctx, mode="ignore", attempts=3, succeed_on=2, label="E42")


@_e(
    "TC_E_51_CS", "Table 131", "Retry sending transaction message when failed - Success before the max retry count - CallError",
    "A TransactionEvent answered with a CallError once, then accepted, is not retried further."
    " The retry interval is configured too, so the pacing the count is measured against is the case's own rather than whatever the station arrived with.",
    "E13.FR.01, E13.FR.02, E13.FR.03",
    ("the station stops after 2 transmission(s)",),
    _fault("TC_E_51_CS", "call_error_retry_ignores_success", "Keeps retrying after the message was accepted.",
           "the station stops after 2 transmission(s)"),
    configure=_cfg(**{"OCPPCommCtrlr.RetryBackOffWaitMinimum": "1", "OCPPCommCtrlr.RetryBackOffRandomRange": "0",
                      "OCPPCommCtrlr.MessageAttempts#TransactionEvent": "3",
                      "OCPPCommCtrlr.MessageAttemptInterval#TransactionEvent": "1"}),
    preconditions="State is Authorized, EVConnectedPreSession",
)
async def tc_e_51_cs(ctx: CaseContext) -> None:
    # The station's call timeout is bound when it connects, so shorten it
    # before boot: an unanswered call must not eat the whole case budget.
    # The peer answers with an error immediately, so the timeout only has to be
    # longer than a slow machine, never short enough to race the answer.
    ctx.cp.cfg.call_timeout = 15.0
    await common.booted(ctx)
    await common.ev_connected_pre_session(ctx)
    await common.authorized(ctx)
    if ctx.part6_edition >= 4:
        # Errata 2026-11 section 6.2.13: the same retry rule, exercised on the
        # TransactionEvent sent after the EV suspends energy transfer. Its reusable states are
        # Authorized, EVConnectedPreSession and EnergyTransferStarted, so the session is in
        # energy transfer before the suspend event is the one under test.
        await common.energy_transfer_started(ctx)
        await _retry_case_edition4(ctx, mode="error", attempts=3, succeed_on=2, label="E51")
        return
    await _retry_case(ctx, mode="error", attempts=3, succeed_on=2, label="E51")


def _flush_reaches_the_end_of_the_scenario(window: list[dict]) -> bool:
    """The flush that carries the suspension and the end of the transaction.

    Waiting for the first Ended event with offline true is not enough. The station flushes
    what it had queued when the connection came back, and the first frame of that flush can
    be the scenario's Started carrying chargingState EVConnected; a wait that stops there
    reads a window with no SuspendedEV in it and fails a station that queued the rest a
    moment later. The state the scenario ends in is the terminal frame, so the wait is for
    the suspension and the end together.
    """
    states = [
        (event.get("transactionInfo") or {}).get("chargingState")
        for event in window
        if event.get("offline") is True
    ]
    return "SuspendedEV" in states and any(
        event.get("eventType") == "Ended" and event.get("offline") is True for event in window
    )


def _flush_closed(window: list[dict]) -> bool:
    """The queued run has ended: offline events, then live traffic after them.

    The first offline event does not close the batch - the station sends its queue and then
    carries on live, and an event without the flag after the run is what says the run is
    over. The offline authorization cases already wait this way; a wait that stops at the
    first offline event reads a window that is still being written.
    """
    seen_offline = False
    for event in window:
        if event.get("offline") is True:
            seen_offline = True
        elif seen_offline:
            return True
    return False


def _offline_batch(window: list[dict]) -> list[dict]:
    """The run of queued events in the window, from the first event marked offline.

    Everything the station sends after the reconnect carries offline true until it is back
    in touch; the first event without the flag after that run is live traffic. That run is
    the flushed batch the case is about, and offline true is what delimits it. Part 2
    leaves send order to seqNo, so this only bounds the batch; what the batch contains is
    checked separately.

    The window opens before the connection is dropped, so it can hold an event the station
    sent a moment earlier, while it still had a socket: that event is live traffic and has
    no flag, and it must not be read as "the batch is empty". Anchoring on the first
    offline event finds the batch the flags describe; an event without the flag *inside*
    the run still ends it, so a station that stops marking its queue is still caught.
    """
    batch: list[dict] = []
    started = False
    for event in window:
        if event.get("offline") is not True:
            if started:
                break
            continue
        started = True
        batch.append(event)
    return batch


@_e(
    "TC_E_40_CS", "Table 127", "Offline Behaviour - Connection loss during transaction",
    "Events produced during a connection loss are queued, then sent with offline true and their meter values.",
    "E11.FR.01, E11.FR.02, E11.FR.06",
    ("the flushed batch is not empty", "every event in the flushed batch is marked offline",
     "every event in the flushed batch is Updated", "every event in the flushed batch carries meterValues"),
    _fault("TC_E_40_CS", "offline_events_not_queued", "Drops the events produced while the connection was down.",
           "the flushed batch is not empty"),
    configure=_cfg(**{"OCPPCommCtrlr.RetryBackOffWaitMinimum": "1", "OCPPCommCtrlr.RetryBackOffRandomRange": "0",
                      "OCPPCommCtrlr.OfflineThreshold": "61",
                      "SampledDataCtrlr.TxUpdatedInterval": "1"}),
    preconditions="State is EnergyTransferStarted",
)
async def tc_e_40_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    before = len(ctx.cp_calls("TransactionEvent"))
    connections = ctx.csms.connection_count
    listener = common.listener_in_use(ctx)
    await ctx.csms.go_away(listener)
    await ctx.settle(1.8)
    await ctx.csms.come_back(listener)
    silence = common.SilenceWindow(ctx)
    await common.check_station_returned(ctx, connections, silence)
    window = await common.wait_for_events(
        ctx, lambda seen: _flush_closed(seen[before:]), silence.remaining()
    )
    window = window[before:]
    batch = _offline_batch(window)
    shape = f"events={[(e.get('eventType'), e.get('offline')) for e in window]}"
    ctx.check("the flushed batch is not empty", bool(batch), shape)
    ctx.check("every event in the flushed batch is marked offline", bool(batch) and all(
        e.get("offline") is True for e in batch), shape)
    ctx.check("every event in the flushed batch is Updated", bool(batch) and all(
        e.get("eventType") == "Updated" for e in batch), f"eventTypes={[e.get('eventType') for e in batch]}")
    ctx.check("every event in the flushed batch carries meterValues", bool(batch) and all(
        e.get("meterValue") for e in batch),
        f"meterValue present={[bool(e.get('meterValue')) for e in batch]}")


@_e(
    "TC_E_43_CS", "Table 132", "Offline Behaviour - Transaction during offline period",
    "A whole transaction that happens offline is queued and flushed with offline true.",
    "E12.FR.01, E12.FR.02, E12.FR.06",
    ("every flushed event is marked offline", "a Started and an Ended event are among them"),
    _fault("TC_E_43_CS", "offline_transaction_not_queued", "Loses a transaction that happened entirely offline.",
           "a Started and an Ended event are among them"),
    configure=_cfg(**{"OCPPCommCtrlr.RetryBackOffWaitMinimum": "1", "OCPPCommCtrlr.RetryBackOffRandomRange": "0",
                      "OCPPCommCtrlr.OfflineThreshold": "61",
                      "AuthCtrlr.LocalAuthorizeOffline": "true", "AuthCtrlr.OfflineTxForUnknownIdEnabled": "true"}),
)
async def tc_e_43_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    before = len(ctx.cp_calls("TransactionEvent"))
    connections = ctx.csms.connection_count
    listener = common.listener_in_use(ctx)
    await ctx.csms.go_away(listener)
    await ctx.settle(0.2)
    await ctx.cp.enter_parking_bay()
    await ctx.cp.plug_in()
    await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    await ctx.cp.start_energy_transfer()
    await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    await ctx.cp.unplug()
    await ctx.csms.come_back(listener)
    silence = common.SilenceWindow(ctx)
    await common.check_station_returned(ctx, connections, silence)
    events = await common.wait_for_events(
        ctx,
        lambda seen: {"Started", "Ended"} <= {e.get("eventType") for e in seen[before:] if e.get("offline") is True},
        silence.remaining(),
    )
    flushed = events[before:]
    ctx.check("every flushed event is marked offline", bool(flushed) and all(e.get("offline") is True for e in flushed),
              f"events={[(e.get('eventType'), e.get('offline')) for e in flushed]}")
    kinds = {e.get("eventType") for e in flushed}
    ctx.check("a Started and an Ended event are among them", {"Started", "Ended"} <= kinds, f"eventTypes={sorted(kinds)}")


#: The second card of the group TC_E_45_CS stops with: a different token, the same group.
GROUP_SECOND_TOKEN = "04A1B2C3D4E5F7"


async def _offline_stop_case(ctx: CaseContext, *, group: bool, label: str) -> None:
    if getattr(ctx.cp, "external", False):
        # Not a cache read: the case needs the station to stay offline for the length of a
        # transaction, and this run has no way to hold it there. A CSMS can drop the connection
        # but cannot stop the station reconnecting, and nothing in the driver refuses the
        # reconnection for a period, so the offline stretch cannot be set up.
        ctx.skip(
            "the case needs the station held offline for the length of a transaction; a CSMS can "
            "drop the connection but cannot stop the station reconnecting, and this run has no way "
            "to hold it offline, so the offline stretch cannot be set up"
        )
    await common.booted(ctx)
    ctx.cp.auth.cache.enabled = True
    from ..authstore import AuthEntry

    if group:
        # Two cards of one group: the transaction starts with the first and is stopped with
        # the second, which is what a group idToken is for. Presenting the starting token
        # again proves nothing about the group.
        ctx.cp.auth.cache.store(
            AuthEntry(id_token=ctx.cp.cfg.valid_id_token, status="Accepted", group_id_token="GRP-E45")
        )
        ctx.cp.auth.cache.store(
            AuthEntry(id_token=GROUP_SECOND_TOKEN, status="Accepted", group_id_token="GRP-E45")
        )
    await common.energy_transfer_started(ctx)
    before = len(ctx.cp_calls("TransactionEvent"))
    connections = ctx.csms.connection_count
    listener = common.listener_in_use(ctx)
    await ctx.csms.go_away(listener)
    await ctx.settle(0.2)
    await ctx.cp.present_token(GROUP_SECOND_TOKEN if group else ctx.cp.cfg.valid_id_token)
    await ctx.cp.unplug()
    await ctx.cp.leave_parking_bay()
    await ctx.csms.come_back(listener)
    silence = common.SilenceWindow(ctx)
    await common.check_station_returned(ctx, connections, silence)
    events = await common.wait_for_events(
        ctx, lambda seen: any(e.get("eventType") == "Ended" and e.get("offline") is True for e in seen[before:]),
        silence.remaining(),
    )
    flushed = events[before:]
    ctx.check(f"{label}: every flushed event is marked offline", bool(flushed) and all(e.get("offline") is True for e in flushed),
              f"events={[(e.get('eventType'), e.get('offline')) for e in flushed]}")
    ended = [e for e in flushed if e.get("eventType") == "Ended"]
    ctx.check(f"{label}: an Ended event is among them", bool(ended),
              f"eventTypes={[e.get('eventType') for e in flushed]}")
    # The stop is made with the second card of the group, which is what the case is about.
    # What the case validates is the flushed batch: every message offline true and one of
    # them an Ended. The idToken that stopped the session is not part of the check.


@_e(
    "TC_E_44_CS", "Table 133", "Offline Behaviour - Stop transaction during offline period",
    "A stop that happens offline is queued and flushed with offline true.",
    "E08.FR.01, E08.FR.04, E08.FR.05, E08.FR.06, E08.FR.07, E08.FR.08",
    ("every flushed event is marked offline", "an Ended event is among them"),
    _fault("TC_E_44_CS", "offline_stop_not_queued", "Loses the stop that happened offline.",
           "an Ended event is among them"),
    configure=_cfg(**{"OCPPCommCtrlr.RetryBackOffWaitMinimum": "1", "OCPPCommCtrlr.RetryBackOffRandomRange": "0",
                      "OCPPCommCtrlr.OfflineThreshold": "61"}),
    preconditions="State is EnergyTransferStarted",
)
async def tc_e_44_cs(ctx: CaseContext) -> None:
    await _offline_stop_case(ctx, group=False, label="E44")


@_e(
    "TC_E_45_CS", "Table 134", "Offline Behaviour - Stop transaction during offline period - Same GroupId",
    "A stop made with another idToken of the same group, while offline, is queued with offline true.",
    "E08.FR.02, E08.FR.04, E08.FR.05, E08.FR.06, E08.FR.07, E08.FR.08",
    ("every flushed event is marked offline", "an Ended event is among them"),
    _fault("TC_E_45_CS", "offline_group_stop_not_queued", "Loses an offline stop made with a group idToken.",
           "an Ended event is among them"),
    configure=_cfg(**{"OCPPCommCtrlr.RetryBackOffWaitMinimum": "1", "OCPPCommCtrlr.RetryBackOffRandomRange": "0",
                      "OCPPCommCtrlr.OfflineThreshold": "61"}),
    preconditions="State is EnergyTransferStarted with a GroupIdToken",
)
async def tc_e_45_cs(ctx: CaseContext) -> None:
    await _offline_stop_case(ctx, group=True, label="E45")
