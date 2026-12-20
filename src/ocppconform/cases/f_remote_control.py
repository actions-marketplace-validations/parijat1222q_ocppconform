"""Part 6 block F - Remote control (charge-point side).

Remote start, remote stop, remote unlock and TriggerMessage.  Each case sends
one CSMS request and checks the response status plus the message the station
sends back as a result.
"""

from __future__ import annotations

from dataclasses import replace

from ..case import CaseContext, case
from ..faults import FaultSpec
from . import _common as common

BLOCK = "F"
DOC = "Part 6 (2023-06-30)"


def _tx(ctx: CaseContext, since: int = 0) -> list[dict]:
    return [f.payload or {} for f in ctx.cp_calls("TransactionEvent")][since:]


def _cfg(**variables: str):
    def _apply(config):
        return replace(
            config,
            variables={(name.split(".")[0], name.split(".")[1]): value for name, value in variables.items()},
        )

    return _apply


def _f(case_id, table, title, purpose, requirements, assertions, fault, *, configure=None, preconditions="", notes=""):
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


async def _trigger(ctx: CaseContext, requested: str, **extra) -> dict:
    payload = {"requestedMessage": requested, **extra}
    return await ctx.send("TriggerMessage", payload)


# ---------------------------------------------------------------------------
# Table 135-138: remote start
# ---------------------------------------------------------------------------
@_f(
    "TC_F_01_CS", "Table 135", "Remote start transaction - Cable plugin first",
    "With the cable already in, a RequestStartTransaction starts and charges the session.",
    "F01.FR.03, F01.FR.04, F01.FR.05, F01.FR.13, F01.FR.17, F01.FR.19, F02.FR.01",
    ("RequestStartTransactionResponse status is Accepted", "the Started event has triggerReason RemoteStart",
     "the transaction reaches chargingState Charging"),
    _fault("TC_F_01_CS", "remote_start_after_cable_ignored", "Refuses a remote start when the cable is already plugged.",
           "RequestStartTransactionResponse status is Accepted"),
    configure=_cfg(**{"TxCtrlr.TxStartPoint": "Authorized"}),
    preconditions="State is EVConnectedPreSession",
)
async def tc_f_01_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.ev_connected_pre_session(ctx)
    response = await ctx.send(
        "RequestStartTransaction",
        {"idToken": {"idToken": ctx.cp.cfg.valid_id_token, "type": "ISO14443"}, "remoteStartId": 7, "evseId": 1},
    )
    ctx.check_equal("RequestStartTransactionResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.5)
    started = [e for e in _tx(ctx) if e.get("eventType") == "Started"]
    ctx.check_equal("the Started event has triggerReason RemoteStart", (started[-1] if started else {}).get("triggerReason"), "RemoteStart")
    ctx.check(
        "the transaction reaches chargingState Charging",
        any((e.get("transactionInfo") or {}).get("chargingState") == "Charging" for e in _tx(ctx)),
        f"states={[(e.get('transactionInfo') or {}).get('chargingState') for e in _tx(ctx)]}",
    )


async def _remote_start_first(ctx: CaseContext, *, authorize_remote_start: bool, label: str) -> None:
    await common.booted(ctx)
    await ctx.cp.enter_parking_bay()
    response = await ctx.send(
        "RequestStartTransaction",
        {"idToken": {"idToken": ctx.cp.cfg.valid_id_token, "type": "ISO14443"}, "remoteStartId": 8, "evseId": 1},
    )
    ctx.check_equal(f"{label}: RequestStartTransactionResponse status is Accepted", response.get("status"), "Accepted")
    def authorize_tokens() -> list[str | None]:
        return [
            (frame.payload or {}).get("idToken", {}).get("idToken") for frame in ctx.cp_calls("Authorize")
        ]

    # A station may authorize after it has answered the RequestStartTransaction, so the check
    # waits for the Authorize instead of reading the window the instant the response lands.
    if authorize_remote_start:
        await ctx.wait_until(
            lambda: ctx.cp.cfg.valid_id_token in authorize_tokens(), timeout=5.0
        )
    authorize_calls = authorize_tokens()
    if authorize_remote_start:
        ctx.check(
            f"{label}: an AuthorizeRequest is sent for the remote idToken",
            ctx.cp.cfg.valid_id_token in authorize_calls,
            f"AuthorizeRequests={authorize_calls}",
        )
    else:
        # AuthorizeRemoteStart false is a claim about a message that is not sent, and a case
        # that only asserts the session started would pass against a station that authorized
        # anyway. This is the other half of the same requirement.
        ctx.check(
            f"{label}: no AuthorizeRequest is sent for the remote idToken",
            ctx.cp.cfg.valid_id_token not in authorize_calls,
            f"AuthorizeRequests={authorize_calls}",
        )
    await ctx.settle(0.4)
    started = [e for e in _tx(ctx) if e.get("eventType") == "Started"]
    ctx.check_equal(f"{label}: the Started event has triggerReason RemoteStart", (started[-1] if started else {}).get("triggerReason"), "RemoteStart")
    await ctx.cp.plug_in()
    await common.energy_transfer_started(ctx)


@_f(
    "TC_F_02_CS", "Table 136", "Remote start transaction - Remote start first - AuthorizeRemoteStart is true",
    "With AuthorizeRemoteStart the station authorizes the remote idToken at the CSMS.",
    "F02.FR.01, F01.FR.01",
    ("RequestStartTransactionResponse status is Accepted", "an AuthorizeRequest is sent",
     "the Started event has triggerReason RemoteStart", "the session charges once the cable is in"),
    _fault("TC_F_02_CS", "remote_start_skips_authorize", "Starts the session without authorizing the remote idToken.",
           "an AuthorizeRequest is sent for the remote idToken"),
    configure=_cfg(**{"AuthCtrlr.AuthorizeRemoteStart": "true", "TxCtrlr.TxStartPoint": "Authorized"}),
    preconditions="State is ParkingBayOccupied (optional)",
)
async def tc_f_02_cs(ctx: CaseContext) -> None:
    await _remote_start_first(ctx, authorize_remote_start=True, label="F02")


@_f(
    "TC_F_03_CS", "Table 137", "Remote start transaction - Remote start first - AuthorizeRemoteStart is false",
    "Without AuthorizeRemoteStart the remote start is trusted and the session charges.",
    "F02.FR.01, F01.FR.02",
    ("RequestStartTransactionResponse status is Accepted", "the Started event has triggerReason RemoteStart",
     "no AuthorizeRequest is sent for the remote idToken", "the session charges once the cable is in"),
    _fault("TC_F_03_CS", "remote_start_without_authorize_rejected", "Refuses a remote start when AuthorizeRemoteStart is false.",
           "RequestStartTransactionResponse status is Accepted"),
    configure=_cfg(**{"AuthCtrlr.AuthorizeRemoteStart": "false", "TxCtrlr.TxStartPoint": "Authorized"}),
    preconditions="State is ParkingBayOccupied (optional)",
)
async def tc_f_03_cs(ctx: CaseContext) -> None:
    await _remote_start_first(ctx, authorize_remote_start=False, label="F03")


@_f(
    "TC_F_04_CS", "Table 138", "Remote start transaction - Remote start first - Cable plugin timeout",
    "A remote start with no cable ends on the EV connection timeout, then a new remote start works.",
    "F02.FR.01, E03.FR.01, E03.FR.05",
    ("the Ended event has triggerReason EVConnectTimeout", "a later remote start is still accepted"),
    _fault("TC_F_04_CS", "remote_start_no_timeout", "Leaves the remote-started session open after the cable timeout.",
           "triggerReason is EVConnectTimeout"),
    configure=_cfg(**{"TxCtrlr.EVConnectionTimeOut": "1", "TxCtrlr.TxStartPoint": "Authorized",
                      "TxCtrlr.TxStopPoint": "Authorized"}),
    preconditions="State is Authorized (remote)",
)
async def tc_f_04_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await ctx.send(
        "RequestStartTransaction",
        {"idToken": {"idToken": ctx.cp.cfg.valid_id_token, "type": "ISO14443"}, "remoteStartId": 9, "evseId": 1},
    )
    await ctx.settle(0.4)
    await ctx.cp.ev_connect_timeout()
    await ctx.settle(0.3)
    ended = [e for e in _tx(ctx) if e.get("eventType") == "Ended"]
    ctx.check_equal("triggerReason is EVConnectTimeout", (ended[-1] if ended else {}).get("triggerReason"), "EVConnectTimeout")
    if ctx.part6_edition >= 4:
        # Edition 4's step 1 validation requires eventType Ended for the EVConnectTimeout
        # event; its scenario prose at steps 5 and 6 says Updated. The validations are what the
        # test system checks, so Ended is what this asserts, and the contradiction is recorded
        # in COVERAGE-RECONCILIATION.md as an erratum candidate. Accepting either would leave
        # the case unable to catch a wrong answer.
        ctx.check(
            "F04: the EVConnectTimeout event is an Ended event",
            bool(ended),
            f"eventTypes={[event.get('eventType') for event in _tx(ctx)]}",
        )
    response = await ctx.send(
        "RequestStartTransaction",
        {"idToken": {"idToken": ctx.cp.cfg.valid_id_token, "type": "ISO14443"}, "remoteStartId": 10, "evseId": 1},
    )
    ctx.check_equal("a later remote start is still accepted", response.get("status"), "Accepted")


# ---------------------------------------------------------------------------
# Table 139-144: remote unlock and remote stop
# ---------------------------------------------------------------------------
@_f(
    "TC_F_05_CS", "Table 139", "Remote unlock Connector - With ongoing transaction",
    "Unlocking during a transaction is refused with OngoingAuthorizedTransaction.",
    "F05.FR.01, F05.FR.02",
    ("UnlockConnectorResponse status is OngoingAuthorizedTransaction",),
    _fault("TC_F_05_CS", "unlock_while_charging_allowed", "Unlocks the connector while a transaction is running.",
           "UnlockConnectorResponse status is OngoingAuthorizedTransaction"),
    preconditions="State is EnergyTransferStarted",
)
async def tc_f_05_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    response = await ctx.send("UnlockConnector", {"evseId": 1, "connectorId": 1})
    ctx.check_equal("UnlockConnectorResponse status is OngoingAuthorizedTransaction", response.get("status"), "OngoingAuthorizedTransaction")


@_f(
    "TC_F_06_CS", "Table 140", "Remote unlock Connector - Without ongoing transaction - Accepted",
    "Unlocking an idle connector with a cable reports Unlocked.",
    "F05.FR.01, F05.FR.04",
    ("UnlockConnectorResponse status is Unlocked",),
    _fault("TC_F_06_CS", "unlock_idle_refused", "Refuses to unlock an idle connector.",
           "UnlockConnectorResponse status is Unlocked"),
    preconditions="Cable connected, no transaction",
)
async def tc_f_06_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await ctx.cp.enter_parking_bay()
    await ctx.cp.plug_in()
    response = await ctx.send("UnlockConnector", {"evseId": 1, "connectorId": 1})
    ctx.check_equal("UnlockConnectorResponse status is Unlocked", response.get("status"), "Unlocked")


@_f(
    "TC_F_07_CS", "Table 141", "Remote unlock Connector - Without ongoing transaction - No cable connected",
    "Unlocking a connector with no cable reports Unlocked.",
    "F05.FR.01, F05.FR.06",
    ("UnlockConnectorResponse status is Unlocked",),
    _fault("TC_F_07_CS", "unlock_without_cable_refused", "Refuses to unlock a connector with no cable.",
           "UnlockConnectorResponse status is Unlocked"),
    preconditions="No cable connected",
)
async def tc_f_07_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await ctx.send("UnlockConnector", {"evseId": 1, "connectorId": 1})
    ctx.check_equal("UnlockConnectorResponse status is Unlocked", response.get("status"), "Unlocked")


@_f(
    "TC_F_10_CS", "Table 144", "Remote unlock Connector - UnknownConnector",
    "Unlocking a connector that does not exist reports UnknownConnector.",
    "F05.FR.03",
    ("UnlockConnectorResponse status is UnknownConnector",),
    _fault("TC_F_10_CS", "unlock_unknown_connector_accepted", "Accepts an unlock for a connector that does not exist.",
           "UnlockConnectorResponse status is UnknownConnector"),
)
async def tc_f_10_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await ctx.send("UnlockConnector", {"evseId": 1, "connectorId": 999})
    ctx.check_equal("UnlockConnectorResponse status is UnknownConnector", response.get("status"), "UnknownConnector")


@_f(
    "TC_F_08_CS", "Table 142", "Remote stop transaction - Success",
    "A RequestStopTransaction ends the session with stoppedReason Remote.",
    "F03.FR.02, F03.FR.03, F03.FR.07, F03.FR.09",
    ("RequestStopTransactionResponse status is Accepted", "the Ended event has triggerReason RemoteStop and stoppedReason Remote"),
    _fault("TC_F_08_CS", "remote_stop_keeps_running", "Leaves the session running after a remote stop.",
           "triggerReason is RemoteStop"),
    preconditions="State is EnergyTransferStarted",
)
async def tc_f_08_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    response = await ctx.send("RequestStopTransaction", {"transactionId": ctx.cp.transaction.transaction_id})
    ctx.check_equal("RequestStopTransactionResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.4)
    ended = [e for e in _tx(ctx) if e.get("eventType") == "Ended"]
    ctx.check_equal("triggerReason is RemoteStop", (ended[-1] if ended else {}).get("triggerReason"), "RemoteStop")
    ctx.check_equal("stoppedReason is Remote", ((ended[-1] if ended else {}).get("transactionInfo") or {}).get("stoppedReason"), "Remote")


@_f(
    "TC_F_09_CS", "Table 143", "Remote stop transaction - Rejected",
    "A stop for an unknown transaction is rejected.",
    "F03.FR.08",
    ("RequestStopTransactionResponse status is Rejected",),
    _fault("TC_F_09_CS", "unknown_remote_stop_accepted", "Accepts a remote stop for a transaction it does not know.",
           "RequestStopTransactionResponse status is Rejected"),
    preconditions="State is EnergyTransferStarted",
)
async def tc_f_09_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    response = await ctx.send("RequestStopTransaction", {"transactionId": "TX-NOT-MINE"})
    ctx.check_equal("RequestStopTransactionResponse status is Rejected", response.get("status"), "Rejected")


# ---------------------------------------------------------------------------
# Table 145-158: TriggerMessage
# ---------------------------------------------------------------------------
def _samples(ctx: CaseContext, action: str) -> list[dict]:
    return [f.payload or {} for f in ctx.cp_calls(action)]


@_f(
    "TC_F_11_CS", "Table 145", "Trigger message - MeterValues - Specific EVSE",
    "A TriggerMessage for MeterValues on one EVSE produces a MeterValuesRequest with context Trigger.",
    "F06.FR.02, F06.FR.04, F06.FR.05, F06.FR.06, F06.FR.10",
    ("TriggerMessageResponse status is Accepted", "a MeterValuesRequest for that EVSE has context Trigger"),
    _fault("TC_F_11_CS", "trigger_meter_values_ignored", "Answers the trigger but sends no MeterValuesRequest.",
           "a MeterValuesRequest for that EVSE has context Trigger"),
)
async def tc_f_11_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await _trigger(ctx, "MeterValues", evse={"id": 1, "connectorId": 1})
    ctx.check_equal("TriggerMessageResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.4)
    values = _samples(ctx, "MeterValues")
    ctx.check(
        "a MeterValuesRequest for that EVSE has context Trigger",
        any(
            v.get("evseId") == 1
            and any(s.get("context") == "Trigger" for m in v.get("meterValue") or [] for s in m.get("sampledValue") or [])
            for v in values
        ),
        f"MeterValues={values[-1] if values else None}",
    )


@_f(
    "TC_F_12_CS", "Table 146", "Trigger message - MeterValues - All EVSE",
    "A TriggerMessage for MeterValues without an EVSE covers every EVSE with context Trigger.",
    "F06.FR.04, F06.FR.05, F06.FR.06, F06.FR.10, F06.FR.11",
    ("TriggerMessageResponse status is Accepted", "a MeterValuesRequest carries context Trigger"),
    _fault("TC_F_12_CS", "trigger_meter_values_all_ignored", "Answers the trigger for all EVSEs but sends nothing.",
           "a MeterValuesRequest carries context Trigger"),
)
async def tc_f_12_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await _trigger(ctx, "MeterValues")
    ctx.check_equal("TriggerMessageResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.4)
    values = _samples(ctx, "MeterValues")
    ctx.check(
        "a MeterValuesRequest carries context Trigger",
        any(
            s.get("context") == "Trigger"
            for v in values
            for m in v.get("meterValue") or []
            for s in m.get("sampledValue") or []
        ),
        f"MeterValues={values[-1] if values else None}",
    )


async def _trigger_tx(ctx: CaseContext, *, evse: int | None, label: str) -> None:
    extra = {"evse": {"id": evse, "connectorId": 1}} if evse is not None else {}
    response = await _trigger(ctx, "TransactionEvent", **extra)
    ctx.check_equal(f"{label}: TriggerMessageResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.5)
    events = [e for e in _tx(ctx) if e.get("triggerReason") == "Trigger"]
    ctx.check(f"{label}: a TransactionEventRequest has triggerReason Trigger", bool(events),
              f"triggerReasons={[e.get('triggerReason') for e in _tx(ctx)]}")
    event = events[-1] if events else {}
    ctx.check_equal(f"{label}: transactionInfo.chargingState is Charging", (event.get("transactionInfo") or {}).get("chargingState"), "Charging")
    ctx.check(
        f"{label}: meterValue is present with context Trigger",
        any(
            s.get("context") == "Trigger"
            for m in event.get("meterValue") or []
            for s in m.get("sampledValue") or []
        ),
        f"meterValue={event.get('meterValue')}",
    )
    if evse is not None:
        ctx.check_in(f"{label}: evse.id is the requested EVSE", (event.get("evse") or {}).get("id"), (evse, None))


@_f(
    "TC_F_13_CS", "Table 147", "Trigger message - TransactionEvent - Specific EVSE",
    "A TriggerMessage for TransactionEvent on one EVSE reports Charging with a Trigger meter value.",
    "F06.FR.02, F06.FR.04, F06.FR.05, F06.FR.07, F06.FR.10",
    ("TriggerMessageResponse status is Accepted", "a TransactionEventRequest has triggerReason Trigger",
     "it reports chargingState Charging and a meter value with context Trigger"),
    _fault("TC_F_13_CS", "trigger_transaction_event_ignored", "Answers the trigger but sends no TransactionEventRequest.",
           "a TransactionEventRequest has triggerReason Trigger"),
    preconditions="State is EnergyTransferStarted",
)
async def tc_f_13_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    await _trigger_tx(ctx, evse=1, label="F13")


@_f(
    "TC_F_14_CS", "Table 148", "Trigger message - TransactionEvent - All EVSE",
    "A TriggerMessage for TransactionEvent without an EVSE covers every transaction.",
    "F06.FR.04, F06.FR.05, F06.FR.07, F06.FR.10, F06.FR.11",
    ("TriggerMessageResponse status is Accepted", "a TransactionEventRequest has triggerReason Trigger"),
    _fault("TC_F_14_CS", "trigger_transaction_event_all_ignored", "Answers the trigger for all EVSEs but sends nothing.",
           "a TransactionEventRequest has triggerReason Trigger"),
    preconditions="State is EnergyTransferStarted for all EVSE",
)
async def tc_f_14_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    await _trigger_tx(ctx, evse=None, label="F14")


@_f(
    "TC_F_15_CS", "Table 149", "Trigger message - LogStatusNotification - Idle",
    "A TriggerMessage for LogStatusNotification reports Idle when no upload is running.",
    "F06.FR.04, F06.FR.05, F06.FR.10, F06.FR.15",
    ("TriggerMessageResponse status is Accepted", "LogStatusNotificationRequest status is Idle"),
    _fault("TC_F_15_CS", "trigger_log_status_ignored", "Answers the trigger but sends no LogStatusNotificationRequest.",
           "LogStatusNotificationRequest status is Idle"),
)
async def tc_f_15_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await _trigger(ctx, "LogStatusNotification")
    ctx.check_equal("TriggerMessageResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.4)
    statuses = [f.payload.get("status") for f in ctx.cp_calls("LogStatusNotification")]
    ctx.check_equal("LogStatusNotificationRequest status is Idle", statuses[-1] if statuses else None, "Idle")


@_f(
    "TC_F_16_CS", "Table 150", "Trigger message - LogStatusNotification - Uploading",
    "While a log upload is running the trigger repeats status Uploading.",
    "F06.FR.04, F06.FR.05, F06.FR.10, F06.FR.14",
    ("GetLogResponse status is Accepted", "LogStatusNotificationRequest status is Uploading"),
    _fault("TC_F_16_CS", "trigger_log_status_uploading_ignored", "Reports Idle while an upload is running.",
           "LogStatusNotificationRequest status is Uploading"),
)
async def tc_f_16_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    # The location is the station's configured one, because no constant is reachable by a real
    # station, and the case does not reach into the station's faults: an external station has
    # none to set, so that would silently do nothing. How long an upload takes is the station's
    # own property (station.log_upload_seconds), and the trigger is timed as a fraction of it so
    # the upload is still running when the trigger lands.
    log = await ctx.send(
        "GetLog",
        {
            "logType": "DiagnosticsLog",
            "requestId": 1,
            "log": {"remoteLocation": ctx.cp.cfg.log_location},
        },
    )
    ctx.check_equal("GetLogResponse status is Accepted", log.get("status"), "Accepted")
    await ctx.settle(min(ctx.cp.cfg.log_upload_seconds / 4, 0.2))
    before = len(ctx.cp_calls("LogStatusNotification"))
    response = await _trigger(ctx, "LogStatusNotification")
    ctx.check_equal("TriggerMessageResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.4)
    statuses = [f.payload.get("status") for f in ctx.cp_calls("LogStatusNotification")[before:]]
    ctx.check("LogStatusNotificationRequest status is Uploading", "Uploading" in statuses, f"statuses={statuses}")


#: The firmware statuses a station reports when it refused the update it was given.
_REFUSAL_STATUSES = ("InvalidSignature", "InvalidCertificate", "DownloadFailed")


async def _firmware_trigger(ctx: CaseContext, *, with_update: bool, label: str) -> None:
    refused = False
    update_start = len(ctx.cp_calls("FirmwareStatusNotification"))
    if with_update:
        # The location and the signing certificate come from the configuration, because no
        # constant is acceptable to a station: the suite has no firmware trust store and no
        # file server, so the defaults below are placeholders no real station can validate or
        # reach, and a rig supplies its own. A station that refuses them is conformant.
        update = await ctx.send(
            "UpdateFirmware",
            {
                "requestId": 1,
                "firmware": {
                    "location": ctx.cp.cfg.firmware_location,
                    "retrieveDateTime": "2026-01-01T00:00:00Z",
                    "signingCertificate": ctx.cp.cfg.firmware_signing_certificate,
                    "signature": "c2lnbmF0dXJl",
                },
            },
        )
        status = update.get("status")
        ctx.check(
            f"{label}: UpdateFirmware is answered Accepted, Rejected or InvalidCertificate",
            status in ("Accepted", "Rejected", "InvalidCertificate"),
            f"status={status}",
        )
        refused = status in ("Rejected", "InvalidCertificate")
        await ctx.settle(0.4)
        if refused:
            # A refusal is only conformant when the station also says what happened to the
            # update. A station that answers Rejected and then reports nothing has told the
            # CSMS nothing, which is not the behaviour the document asks for.
            reported = [
                frame.payload.get("status")
                for frame in ctx.cp_calls("FirmwareStatusNotification")[update_start:]
            ]
            ctx.check(
                f"{label}: a station that refuses the update reports why",
                any(status in _REFUSAL_STATUSES for status in reported),
                f"statuses={reported}",
            )
    # F17 is the case that names an EVSE; an empty evse object is not an EVSE the schema
    # defines, so every other label leaves the field out.
    trigger_evse = {"evse": {"id": 1, "connectorId": 1}} if label == "F17" else {}
    # Only what the trigger produced counts. Reading from the update let the Downloading the
    # UpdateFirmware had already sent satisfy the check, so a station that ignored the
    # TriggerMessage passed on a frame it had sent before the trigger was asked for.
    before = len(ctx.cp_calls("FirmwareStatusNotification"))
    response = await _trigger(ctx, "FirmwareStatusNotification", **trigger_evse)
    ctx.check_equal(f"{label}: TriggerMessageResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.4)
    # The trigger half runs whatever the station answered above: eliciting the status is what
    # this case is named for, and it is testable on a station that refused the update too.
    statuses = [f.payload.get("status") for f in ctx.cp_calls("FirmwareStatusNotification")[before:]]
    ctx.check(
        f"{label}: the station answers the trigger with a firmware status",
        bool(statuses),
        f"statuses={statuses}",
    )
    if with_update and not refused:
        ctx.check(
            f"{label}: a station that accepted the update does not report Idle",
            bool(statuses) and statuses[-1] != "Idle",
            f"statuses={statuses}",
        )
    elif not with_update:
        # No update was sent, so the station's firmware status is Idle and the trigger must
        # repeat it: this is the assertion F_17 and F_18 are about, under the name their faults
        # already declare.
        ctx.check(
            f"{label}: FirmwareStatusNotificationRequest status is Idle",
            bool(statuses) and statuses[-1] == "Idle",
            f"statuses={statuses}",
        )


@_f(
    "TC_F_17_CS", "Table 151", "Trigger message - FirmwareStatusNotification - Specific EVSE not relevant",
    "An EVSE in the trigger does not change the firmware status: it is still Idle.",
    "F06.FR.03, F06.FR.04, F06.FR.05, F06.FR.10",
    ("TriggerMessageResponse status is Accepted", "FirmwareStatusNotificationRequest status is Idle"),
    _fault("TC_F_17_CS", "trigger_firmware_evse_ignored", "Answers the trigger but sends no FirmwareStatusNotificationRequest.",
           "FirmwareStatusNotificationRequest status is Idle"),
)
async def tc_f_17_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _firmware_trigger(ctx, with_update=False, label="F17")


@_f(
    "TC_F_18_CS", "Table 152", "Trigger message - FirmwareStatusNotification - Idle",
    "Without a firmware update the trigger reports Idle.",
    "F06.FR.04, F06.FR.05, F06.FR.10, F06.FR.16, L01.FR.25",
    ("TriggerMessageResponse status is Accepted", "FirmwareStatusNotificationRequest status is Idle"),
    _fault("TC_F_18_CS", "trigger_firmware_idle_ignored", "Answers the trigger but sends no FirmwareStatusNotificationRequest.",
           "FirmwareStatusNotificationRequest status is Idle"),
)
async def tc_f_18_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _firmware_trigger(ctx, with_update=False, label="F18")


@_f(
    "TC_F_19_CS", "Table 153", "Trigger message - FirmwareStatusNotification - Downloading",
    "While a firmware download is running the trigger repeats status Downloading.",
    "F06.FR.04, F06.FR.05, F06.FR.10, L01.FR.26",
    ("UpdateFirmware is answered Accepted, Rejected or InvalidCertificate",
     "a station that refuses the update reports why",
     "the station answers the trigger with a firmware status",
     "a station that accepted the update does not report Idle"),
    _fault("TC_F_19_CS", "trigger_firmware_downloading_ignored", "Reports Idle while a download is running.",
           "a station that accepted the update does not report Idle"),
    notes=(
        "The mechanical Edition 3 to Edition 4 classification marks this case BOTH with one new "
        "assertion. Edition 4 adds steps 9 to 14 to its scenario and says of them in the document: "
        "\"The behavior part of these steps is part of TC_L_06_CS and therefore not part of the scope "
        "for this testcase.\" What changes inside this case's own scope is setup - the UpdateFirmware "
        "carries an invalid firmware signature instead of a valid one - not an assertion. Edition 4 "
        "adds no assertion here, so this case's Edition 3 checks are its Edition 4 checks. It left the "
        "not-yet-encoded list as a classification error, not as encoded work. "
        "The setup's location and signing certificate come from station.firmware_location and "
        "station.firmware_signing_certificate. Their defaults are placeholders for the simulated "
        "suite, which downloads nothing; a rig must set both to values its station accepts, and a "
        "station that refuses them is conformant. In that case the case reports the refusal, "
        "requires the station to say what happened to the update, and tests the trigger only - so "
        "a refusal in a rig run is configuration to fix, not a conformance failure."
    ),
)
async def tc_f_19_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _firmware_trigger(ctx, with_update=True, label="F19")


@_f(
    "TC_F_20_CS", "Table 154", "Trigger message - Heartbeat",
    "A TriggerMessage for Heartbeat produces a HeartbeatRequest.",
    "F06.FR.04, F06.FR.05, F06.FR.10",
    ("TriggerMessageResponse status is Accepted", "a HeartbeatRequest is sent"),
    _fault("TC_F_20_CS", "trigger_heartbeat_ignored", "Answers the trigger but sends no HeartbeatRequest.",
           "a HeartbeatRequest is sent"),
)
async def tc_f_20_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    before = len(ctx.cp_calls("Heartbeat"))
    response = await _trigger(ctx, "Heartbeat")
    ctx.check_equal("TriggerMessageResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.4)
    ctx.check("a HeartbeatRequest is sent", len(ctx.cp_calls("Heartbeat")) > before,
              f"heartbeats={len(ctx.cp_calls('Heartbeat'))}")


@_f(
    "TC_F_23_CS", "Table 155", "Trigger message - StatusNotification - Specific EVSE - Available",
    "A StatusNotification trigger reports the connector's current Available state.",
    "F06.FR.02, F06.FR.04, F06.FR.05, F06.FR.10",
    ("TriggerMessageResponse status is Accepted", "StatusNotificationRequest reports Available"),
    _fault("TC_F_23_CS", "trigger_status_notification_ignored", "Answers the trigger but sends no StatusNotificationRequest.",
           "StatusNotificationRequest reports Available"),
)
async def tc_f_23_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    before = len(ctx.cp_calls("StatusNotification"))
    response = await _trigger(ctx, "StatusNotification", evse={"id": 1, "connectorId": 1})
    ctx.check_equal("TriggerMessageResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.4)
    statuses = [f.payload.get("connectorStatus") for f in ctx.cp_calls("StatusNotification")[before:]]
    ctx.check_equal("StatusNotificationRequest reports Available", statuses[-1] if statuses else None, "Available")


@_f(
    "TC_F_24_CS", "Table 156", "Trigger message - StatusNotification - Specific EVSE - Occupied",
    "With a cable in, the StatusNotification trigger reports Occupied.",
    "F06.FR.02, F06.FR.04, F06.FR.05, F06.FR.10",
    ("TriggerMessageResponse status is Accepted", "StatusNotificationRequest reports Occupied"),
    _fault("TC_F_24_CS", "trigger_status_notification_stale", "Reports Available although the connector is occupied.",
           "StatusNotificationRequest reports Occupied"),
    preconditions="State is EVConnectedPreSession",
)
async def tc_f_24_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.ev_connected_pre_session(ctx)
    response = await _trigger(ctx, "StatusNotification", evse={"id": 1, "connectorId": 1})
    ctx.check_equal("TriggerMessageResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(0.4)
    statuses = [f.payload.get("connectorStatus") for f in ctx.cp_calls("StatusNotification")]
    ctx.check_equal("StatusNotificationRequest reports Occupied", statuses[-1] if statuses else None, "Occupied")


@_f(
    "TC_F_26_CS", "Table 157", "Trigger message - BootNotification - Rejected",
    "A BootNotification trigger is rejected while the station is registered.",
    "F06.FR.04, F06.FR.05, F06.FR.17",
    ("TriggerMessageResponse status is Rejected",),
    _fault("TC_F_26_CS", "trigger_boot_accepted", "Accepts a BootNotification trigger.",
           "TriggerMessageResponse status is Rejected"),
)
async def tc_f_26_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await _trigger(ctx, "BootNotification")
    ctx.check_equal("TriggerMessageResponse status is Rejected", response.get("status"), "Rejected")


@_f(
    "TC_F_27_CS", "Table 158", "Trigger message - NotImplemented",
    "A message the station does not implement is answered NotImplemented.",
    "F06.FR.08",
    ("TriggerMessageResponse status is NotImplemented",),
    _fault("TC_F_27_CS", "trigger_not_implemented_accepted", "Accepts a trigger for a message it cannot send.",
           "TriggerMessageResponse status is NotImplemented"),
)
async def tc_f_27_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await _trigger(ctx, "SignCombinedCertificate")
    ctx.check_equal("TriggerMessageResponse status is NotImplemented", response.get("status"), "NotImplemented")
