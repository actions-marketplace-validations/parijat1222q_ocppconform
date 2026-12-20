"""OCPP 2.1 block C - Authorization (charge-point side), first cases.

The local start and stop cases: the station sends the token it was given, the CSMS
answers with a status, and nothing but an accepted token may start a transaction. A
different token must not stop one either.

Each case owns its own fault name, and the fault points at the station switch it
reads, so the same station defect can be the subject of a 2.0.1 case and a 2.1 case
without either one borrowing the other's name.
"""

from __future__ import annotations

from dataclasses import replace

from ..authstore import AuthEntry
from ..cases import _common as common
from ..case import CaseAborted, CaseContext
from ..faults import FaultSpec
from . import case21
from ._schema_checks import check_station_payloads

BLOCK = "C"

INVALID_TOKEN = "BAD00000000001"
BLOCKED_TOKEN = "BAD00000000002"
EXPIRED_TOKEN = "BAD00000000003"
OTHER_TOKEN = "04A1B2C3D4E5F7"


def _tokens(ctx: CaseContext, since: int = 0) -> list[dict]:
    return [((frame.payload or {}).get("idToken") or {}) for frame in ctx.cp_calls("Authorize")][since:]


def _started(ctx: CaseContext) -> bool:
    return any(p.get("eventType") == "Started" for p in ctx.payloads("TransactionEvent"))


async def _cable_in(ctx: CaseContext) -> None:
    """The EV is connected and nothing has started: the state these cases begin in."""
    await common.booted(ctx)
    await ctx.cp.enter_parking_bay()
    await ctx.cp.plug_in()


async def _refused_token(ctx: CaseContext, label: str, token: str, status: str) -> None:
    await _cable_in(ctx)
    ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": status}})
    seen = len(ctx.cp_calls("Authorize"))
    await ctx.cp.present_token(token)
    await ctx.settle(0.4)
    sent = _tokens(ctx, seen)
    ctx.check(
        f"{label}: the station asks the CSMS about the token it was given",
        any(t.get("idToken") == token for t in sent),
        f"tokens {[t.get('idToken') for t in sent]}",
    )
    ctx.check(f"{label}: no transaction starts", not _started(ctx), "a TransactionEvent Started was sent")


@case21(
    id="TC_C_04_CS",
    block=BLOCK,
    title="Local Stop Transaction - Different idToken",
    purpose="A different, accepted token does not stop a running transaction.",
    requirements="C01.FR.02, C01.FR.03",
    preconditions="a transaction is running and the other token is not the one that started it",
    assertions=(
        "the station does not end the transaction",
        "the transaction keeps its id",
    ),
    fault=FaultSpec(
        name="stops_on_other_token",
        description="Ends a running transaction when a different token is presented.",
        expected_case="TC_C_04_CS",
        expected_check="the station does not end the transaction",
        station_switch="stop_on_any_token",
    ),
)
async def tc_c_04_cs(ctx: CaseContext) -> None:
    await common.energy_transfer_started(ctx)
    before = ctx.payloads("TransactionEvent")
    transaction_id = (before[-1].get("transactionInfo") or {}).get("transactionId") if before else None
    # The other token is valid; it simply did not start this transaction.
    ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": "Accepted"}})
    await ctx.cp.present_token(OTHER_TOKEN)
    await ctx.settle(0.4)
    events = ctx.payloads("TransactionEvent")
    ended = [p for p in events if p.get("eventType") == "Ended"]
    ctx.check("the station does not end the transaction", not ended, "a TransactionEvent Ended was sent")
    ongoing = [p for p in events if p.get("eventType") in ("Started", "Updated")]
    last_id = ((ongoing[-1].get("transactionInfo") or {}).get("transactionId")) if ongoing else None
    ctx.check_equal("the transaction keeps its id", last_id, transaction_id)
    check_station_payloads(ctx, "tc_c_04_cs")


@case21(
    id="TC_C_02_CS",
    block=BLOCK,
    title="Local start transaction - Authorization Invalid/Unknown",
    purpose="An unknown token is authorized at the CSMS and no transaction starts.",
    requirements="C01.FR.02 OR C06.FR.02",
    preconditions="the station has no cable lock and authorization is enabled",
    assertions=(
        "the station asks the CSMS about the token it was given",
        "no transaction starts",
    ),
    fault=FaultSpec(
        name="starts_on_invalid_token",
        description="Starts a transaction although the CSMS answered Invalid.",
        expected_case="TC_C_02_CS",
        expected_check="no transaction starts",
        station_switch="authorize_accepts_invalid",
    ),
)
async def tc_c_02_cs(ctx: CaseContext) -> None:
    await _refused_token(ctx, "C02", INVALID_TOKEN, "Invalid")
    check_station_payloads(ctx, "tc_c_02_cs")


@case21(
    id="TC_C_06_CS",
    block=BLOCK,
    title="Local start transaction - Authorization Blocked",
    purpose="A blocked token is authorized at the CSMS and no transaction starts.",
    requirements="C01.FR.02",
    preconditions="the station has no cable lock and authorization is enabled",
    assertions=(
        "the station asks the CSMS about the token it was given",
        "no transaction starts",
    ),
    fault=FaultSpec(
        name="starts_on_blocked_token",
        description="Starts a transaction although the CSMS answered Blocked.",
        expected_case="TC_C_06_CS",
        expected_check="no transaction starts",
        station_switch="authorize_accepts_blocked",
    ),
)
async def tc_c_06_cs(ctx: CaseContext) -> None:
    await _refused_token(ctx, "C06", BLOCKED_TOKEN, "Blocked")
    check_station_payloads(ctx, "tc_c_06_cs")


@case21(
    id="TC_C_07_CS",
    block=BLOCK,
    title="Local start transaction - Authorization Expired",
    purpose="An expired token is authorized at the CSMS and no transaction starts.",
    requirements="C01.FR.02",
    preconditions="the station has no cable lock and authorization is enabled",
    assertions=(
        "the station asks the CSMS about the token it was given",
        "no transaction starts",
    ),
    fault=FaultSpec(
        name="starts_on_expired_token",
        description="Starts a transaction although the CSMS answered Expired.",
        expected_case="TC_C_07_CS",
        expected_check="no transaction starts",
        station_switch="authorize_accepts_expired",
    ),
)
async def tc_c_07_cs(ctx: CaseContext) -> None:
    await _refused_token(ctx, "C07", EXPIRED_TOKEN, "Expired")
    check_station_payloads(ctx, "tc_c_07_cs")


@case21(
    id="TC_C_05_CS",
    block=BLOCK,
    title="Local start transaction - Authorization invalid - Cable lock",
    purpose="A station that authorizes before the cable is locked still starts nothing on an invalid token.",
    requirements="C01.FR.02 OR C06.FR.02",
    preconditions="the station authorizes before the cable is locked",
    assertions=(
        "the station asks the CSMS about the token before any transaction starts",
        "no transaction starts",
    ),
    fault=FaultSpec(
        name="starts_on_invalid_token_with_cable_lock",
        description="Starts a transaction although the CSMS answered Invalid.",
        expected_case="TC_C_05_CS",
        expected_check="no transaction starts",
        station_switch="authorize_accepts_invalid",
    ),
    notes="The reference station has no cable lock, so the ordering the lock would "
          "enforce is not modelled; what is checked is the authorization itself.",
)
async def tc_c_05_cs(ctx: CaseContext) -> None:
    await _refused_token(ctx, "C05", INVALID_TOKEN, "Invalid")
    check_station_payloads(ctx, "tc_c_05_cs")


CACHED_TOKEN = "04A1B2C3D4E5F6"


def _cache_config(config):
    """A station that pre-authorizes from its cache, which is what these cases need."""
    variables = dict(config.variables)
    variables[("AuthCtrlr", "LocalPreAuthorize")] = "true"
    variables[("AuthCacheCtrlr", "Enabled")] = "true"
    return replace(config, variables=variables)


async def _prime_cache(ctx: CaseContext, token: str, status: str) -> None:
    """Put a token in a station's cache the way a CSMS can: answer it once.

    A CSMS cannot write a station's cache. What it can do is what fills that cache in normal
    operation - the station asks Authorize, the CSMS answers with an idTokenInfo, and the
    station keeps that answer while AuthCacheCtrlr.Enabled is true. So the entry is primed by
    presenting the token once and ending the session that started.

    The expectation is the idTokenInfo the CSMS answered with, which is the CSMS's own record;
    the observation is whether a later presentation asks again. Nothing here reads the cache.

    This is the 2.0.1 priming (cases/c_authorization.py::_prime_cache) carried over for the 2.1
    cases, and each of the three steps marked below is here because a case failed without it.
    """
    cache_variables = (("AuthCacheCtrlr", "Enabled"), ("AuthCtrlr", "LocalPreAuthorize"))
    # 1. Read the two cache variables before changing them, so they can be put back: the
    #    priming needs LocalPreAuthorize true to fill the cache, and a case that is about it
    #    being false would otherwise be testing a station the priming reconfigured.
    previous_values = {}
    for component, variable in cache_variables:
        result = await common.get_variable(ctx, component, variable)
        if result.get("attributeStatus") == "Accepted" and result.get("attributeValue") is not None:
            previous_values[(component, variable)] = result["attributeValue"]
    results = await common.set_variables(
        ctx, [("AuthCacheCtrlr", "Enabled", "true"), ("AuthCtrlr", "LocalPreAuthorize", "true")]
    )
    refused = [
        result
        for result in results
        if (result or {}).get("attributeStatus") not in ("Accepted", "RebootRequired")
    ]
    if refused:
        ctx.fail(
            "IdTokenCached: the station takes the cache configuration this case needs",
            f"the station refused {refused}",
        )
        raise CaseAborted("the station refused the cache configuration")
    info: dict = {"status": status}
    # 2. Both answers carry the same idTokenInfo: the station caches from the TransactionEvent
    #    response as well as the Authorize one, so an answer with no idTokenInfo in it would
    #    leave the entry decided by whichever arrived last.
    session = ctx.csms._session()
    previous_authorize = session.defaults.get("Authorize")
    previous_transaction = session.defaults.get("TransactionEvent")
    ctx.csms.set_default("Authorize", {"idTokenInfo": info})
    ctx.csms.set_default("TransactionEvent", {"idTokenInfo": info})
    transactions = len(ctx.cp_calls("TransactionEvent"))
    await ctx.cp.present_token(token)
    await ctx.settle(0.3)
    if len(ctx.cp_calls("TransactionEvent")) > transactions:
        # The priming started a session: end it, and leave the connector where the case found
        # it. Only when it did start one - an unplug that arrives after the case has started
        # its own transaction ends the case's.
        await ctx.cp.unplug()
        await ctx.wait_until(
            lambda: (ctx.cp.connector_states().get((ctx.cp.cfg.evse_id, ctx.cp.cfg.connector_id)) or "")
            != "Occupied",
            timeout=5.0,
        )
    await ctx.settle(0.8)
    # 3. The Authorize answer is taken back, and the TransactionEvent one is kept for this token
    #    only. A restore that landed while the station was still acting on the answer left it
    #    with the wrong entry, and the suite's fallback answer to a TransactionEvent carries no
    #    idTokenInfo worth caching - so a later presentation of a primed token would be answered
    #    by it and the entry replaced. A case that changes this token's status sets its own
    #    answer, which replaces this one.
    if previous_authorize is None:
        session.defaults.pop("Authorize", None)
        ctx.csms.global_defaults.pop("Authorize", None)
    else:
        ctx.csms.set_default("Authorize", previous_authorize)

    async def primed_transaction_answer(call):
        presented = (call.payload or {}).get("idToken") or {}
        if presented.get("idToken") == token:
            return {"idTokenInfo": info}
        if previous_transaction is not None:
            if callable(previous_transaction):
                return await previous_transaction(call)
            return previous_transaction
        return session._policy(call)

    ctx.csms.set_default("TransactionEvent", primed_transaction_answer)
    if previous_values:
        await common.set_variables(
            ctx,
            [
                (component, variable, previous_values[(component, variable)])
                for component, variable in cache_variables
                if (component, variable) in previous_values
            ],
        )
    await ctx.settle(0.2)


async def _seed_cache(ctx: CaseContext, token: str, status: str) -> int:
    """Authorize once so the station stores the answer, and return how many asks it made."""
    if getattr(ctx.cp, "external", False):
        await _prime_cache(ctx, token, status)
        return len(ctx.cp_calls("Authorize"))
    await _cable_in(ctx)
    ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": status}})
    await ctx.cp.present_token(token)
    await ctx.settle(0.3)
    return len(ctx.cp_calls("Authorize"))


@case21(
    id="TC_C_08_CS",
    block=BLOCK,
    title="Authorization through authorization cache - Accepted",
    purpose="A token the cache holds as accepted starts the charge without asking the CSMS again.",
    requirements="C12_FR_02, C12_FR_04",
    preconditions="the station has an authorization cache and pre-authorizes from it",
    assertions=(
        "the token is in the cache after the first authorization",
        "the second presentation starts the charge without another Authorize",
        "energy transfer is started",
    ),
    fault=FaultSpec(
        name="cache_not_used_for_accepted",
        description="Asks the CSMS again although its cache holds the token as accepted.",
        expected_case="TC_C_08_CS",
        expected_check="the second presentation starts the charge without another Authorize",
        station_switch="cache_ignored",
    ),
    configure=_cache_config,
)
async def tc_c_08_cs(ctx: CaseContext) -> None:
    asked = await _seed_cache(ctx, CACHED_TOKEN, "Accepted")
    if getattr(ctx.cp, "external", False):
        # The contents of the cache are not visible to a CSMS, and this check only restates the
        # setup: the station was answered Accepted for this token, which is what puts it there.
        # Its consequence is the next check - the second presentation does not ask again - so the
        # check is dropped rather than replaced with a weaker one, and the note says which.
        ctx.note(
            "the token is in the cache after the first authorization: the cache contents are not "
            "visible to a CSMS; what it can see is that it answered Accepted for this token, and "
            "the next check is the consequence of the entry being there"
        )
    else:
        ctx.check("the token is in the cache after the first authorization", CACHED_TOKEN in ctx.cp.auth.cache.entries,
                  f"cache {list(ctx.cp.auth.cache.entries)}")
    await ctx.cp.present_token(CACHED_TOKEN)
    await ctx.settle(0.3)
    ctx.check(
        "the second presentation starts the charge without another Authorize",
        len(ctx.cp_calls("Authorize")) == asked,
        f"{len(ctx.cp_calls('Authorize')) - asked} extra AuthorizeRequest(s)",
    )
    ctx.check("energy transfer is started", _started(ctx), "no TransactionEvent Started")
    check_station_payloads(ctx, "tc_c_08_cs")


@case21(
    id="TC_C_12_CS",
    block=BLOCK,
    title="Authorization through authorization cache - Invalid & Accepted",
    purpose="A cache entry the station holds as invalid does not decide the token: the station asks "
            "the CSMS, and an accepted answer starts the charge.",
    requirements="C12_FR_05, C10_FR_03",
    preconditions="the station has an authorization cache, pre-authorizes from it, and the cached "
                  "entry is out of date",
    assertions=(
        "the station asks the CSMS again when its cache holds the token as invalid",
        "energy transfer is started",
    ),
    fault=FaultSpec(
        name="cache_refusal_skips_authorize",
        description="Refuses the token on the cached invalid entry instead of asking the CSMS, which "
                    "would have accepted it.",
        expected_case="TC_C_12_CS",
        expected_check="the station asks the CSMS again when its cache holds the token as invalid",
        station_switch="cache_skips_authorize_for_invalid",
    ),
    configure=_cache_config,
)
async def tc_c_12_cs(ctx: CaseContext) -> None:
    asked = await _seed_cache(ctx, CACHED_TOKEN, "Invalid")
    # The entry is now out of date: the CSMS accepts this token.
    ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": "Accepted"}})
    await ctx.cp.present_token(CACHED_TOKEN)
    await ctx.settle(0.4)
    ctx.check(
        "the station asks the CSMS again when its cache holds the token as invalid",
        len(ctx.cp_calls("Authorize")) > asked,
        "the station decided on the cached invalid entry",
    )
    ctx.check("energy transfer is started", _started(ctx), "no TransactionEvent Started")
    check_station_payloads(ctx, "tc_c_12_cs")


def _offline_config(stop_on_invalid: bool, max_energy: int):
    """The station of these cases: a cache it trusts offline, and the invalid-token settings."""
    def configure(config):
        variables = dict(config.variables)
        variables[("AuthCacheCtrlr", "Enabled")] = "true"
        variables[("AuthCtrlr", "LocalPreAuthorize")] = "true"
        variables[("AuthCtrlr", "LocalAuthorizeOffline")] = "true"
        variables[("AuthCtrlr", "OfflineTxForUnknownIdEnabled")] = "true"
        variables[("TxCtrlr", "StopTxOnInvalidId")] = "true" if stop_on_invalid else "false"
        variables[("TxCtrlr", "MaxEnergyOnInvalidId")] = str(max_energy)
        variables[("OCPPCommCtrlr", "RetryBackOffWaitMinimum")] = "1"
        variables[("OCPPCommCtrlr", "OfflineThreshold")] = "60"
        variables[("OCPPCommCtrlr", "RetryBackOffRandomRange")] = "0"
        return replace(config, variables=variables)
    return configure


async def _seed_cache_memory(ctx: CaseContext, token: str, status: str) -> None:
    """Memory state IdTokenCached: the token is in the station's cache.

    Against the suite's own station that is a write to its cache. A CSMS cannot write a
    station's cache, so against a station over the wire it is primed by answering the token
    once - the same thing that fills a real cache.
    """
    if getattr(ctx.cp, "external", False):
        await _prime_cache(ctx, token, status)
        return
    ctx.cp.auth.cache.enabled = True
    ctx.cp.auth.cache.store(AuthEntry(id_token=token, status=status))


async def _offline_invalid_case(ctx: CaseContext, *, stop_on_invalid: bool, label: str) -> None:
    """The charge runs offline, and on reconnect the CSMS calls its token invalid."""
    await common.booted(ctx)
    await _seed_cache_memory(ctx, ctx.cp.cfg.valid_id_token, "Accepted")
    listener = ctx.csms.listeners[0]
    before = ctx.csms.connection_count
    await ctx.csms.go_away(listener)
    await ctx.settle(0.2)
    await ctx.cp.enter_parking_bay()
    await ctx.cp.plug_in()
    await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    await ctx.cp.start_energy_transfer()
    await ctx.settle(0.3)
    ctx.csms.set_default("TransactionEvent", {"idTokenInfo": {"status": "Invalid"}})
    await ctx.csms.come_back(listener)
    try:
        await ctx.csms.wait_for_cp(timeout=10.0, after=before)
    except Exception:  # noqa: BLE001
        pass
    await ctx.settle(1.5)
    events = [payload for payload in ctx.payloads("TransactionEvent")]
    offline_events = [event for event in events if event.get("offline") is True]
    ctx.check(
        f"{label}: the queued events are marked offline",
        bool(offline_events),
        f"events={[(e.get('triggerReason'), e.get('offline')) for e in events]}",
    )
    if stop_on_invalid:
        deauthorized = [event for event in events if event.get("triggerReason") == "Deauthorized"]
        ctx.check(
            f"{label}: the transaction is deauthorized",
            bool(deauthorized),
            f"triggerReasons={[e.get('triggerReason') for e in events]}",
        )
    else:
        suspended = [
            event
            for event in events
            if (event.get("transactionInfo") or {}).get("chargingState") == "SuspendedEVSE"
        ]
        ctx.check(
            f"{label}: the transaction is suspended instead of ended",
            bool(suspended) and ctx.cp.transaction is not None,
            f"chargingStates={[(e.get('transactionInfo') or {}).get('chargingState') for e in events]}",
        )


@case21(
    id="TC_C_13_CS",
    block=BLOCK,
    title="Authorization through authorization cache - Accepted but cable not connected yet",
    purpose="A token the cache holds as accepted is authorized before the cable is in, and the charge "
            "starts when the EV connects.",
    requirements="C12_FR_02, C12_FR_04",
    preconditions="the station has an authorization cache and pre-authorizes from it; the cable is not connected yet",
    assertions=(
        "a TransactionEventRequest with triggerReason Authorized is sent",
        "energy transfer is started once the cable is connected",
    ),
    fault=FaultSpec(
        name="no_authorized_event_before_cable_21",
        description="Waits for the cable before it reports the authorization event.",
        expected_case="TC_C_13_CS",
        expected_check="a TransactionEventRequest with triggerReason Authorized is sent",
        station_switch="no_event_before_cable",
    ),
    configure=_cache_config,
)
async def tc_c_13_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _seed_cache_memory(ctx, ctx.cp.cfg.valid_id_token, "Accepted")
    await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    await ctx.settle(0.3)
    events = ctx.payloads("TransactionEvent")
    ctx.check(
        "a TransactionEventRequest with triggerReason Authorized is sent",
        any(event.get("triggerReason") == "Authorized" for event in events),
        f"triggerReasons={[event.get('triggerReason') for event in events]}",
    )
    await ctx.cp.enter_parking_bay()
    await ctx.cp.plug_in()
    await ctx.cp.start_energy_transfer()
    await ctx.settle(0.4)
    ctx.check("energy transfer is started once the cable is connected", _started(ctx), "no TransactionEvent Started")
    check_station_payloads(ctx, "tc_c_13_cs")


@case21(
    id="TC_C_15_CS",
    block=BLOCK,
    title="Authorization through authorization cache - StopTxOnInvalidId = false, MaxEnergyOnInvalidId > 0",
    purpose="The token was accepted from the cache; the CSMS now calls it invalid. With StopTxOnInvalidId "
            "false the transaction is suspended, not ended.",
    requirements="C12_FR_02, C12_FR_04",
    preconditions="the token is in the cache, the charge runs offline, the CSMS answers Invalid on reconnect",
    assertions=(
        "the queued events are marked offline",
        "the transaction is suspended instead of ended",
    ),
    fault=FaultSpec(
        name="no_suspend_after_offline_invalid_21",
        description="Ends the transaction instead of suspending it when StopTxOnInvalidId is false.",
        expected_case="TC_C_15_CS",
        expected_check="C15: the transaction is suspended instead of ended",
        station_switch="no_suspend_after_offline_invalid",
    ),
    configure=_offline_config(False, 500),
)
async def tc_c_15_cs(ctx: CaseContext) -> None:
    await _offline_invalid_case(ctx, stop_on_invalid=False, label="C15")
    check_station_payloads(ctx, "tc_c_15_cs")


@case21(
    id="TC_C_16_CS",
    block=BLOCK,
    title="Authorization through authorization cache - StopTxOnInvalidId = true",
    purpose="The token was accepted from the cache; the CSMS now calls it invalid. With StopTxOnInvalidId "
            "true the transaction ends.",
    requirements="C12_FR_02, C12_FR_04, C15_FR_04",
    preconditions="the token is in the cache, the charge runs offline, the CSMS answers Invalid on reconnect",
    assertions=(
        "the queued events are marked offline",
        "the transaction is deauthorized",
    ),
    fault=FaultSpec(
        name="no_deauthorize_after_offline_invalid_21",
        description="Keeps the transaction running when the CSMS calls the token invalid and StopTxOnInvalidId is true.",
        expected_case="TC_C_16_CS",
        expected_check="C16: the transaction is deauthorized",
        station_switch="no_deauthorize_after_offline_invalid",
    ),
    configure=_offline_config(True, 0),
)
async def tc_c_16_cs(ctx: CaseContext) -> None:
    await _offline_invalid_case(ctx, stop_on_invalid=True, label="C16")
    check_station_payloads(ctx, "tc_c_16_cs")


@case21(
    id="TC_C_17_CS",
    block=BLOCK,
    title="Authorization through authorization cache - StopTxOnInvalidId = false",
    purpose="With StopTxOnInvalidId false and no energy limit the energy flow stops and the transaction "
            "stays open.",
    requirements="C12_FR_02, C12_FR_04, C15_FR_06",
    preconditions="the token is in the cache, the charge runs offline, the CSMS answers Invalid on reconnect",
    assertions=(
        "the queued events are marked offline",
        "the transaction is suspended instead of ended",
    ),
    fault=FaultSpec(
        name="no_suspend_evse_after_offline_invalid_21",
        description="Leaves the transaction charging after the CSMS called the token invalid.",
        expected_case="TC_C_17_CS",
        expected_check="C17: the transaction is suspended instead of ended",
        station_switch="no_suspend_evse_after_offline_invalid",
    ),
    configure=_offline_config(False, 0),
)
async def tc_c_17_cs(ctx: CaseContext) -> None:
    await _offline_invalid_case(ctx, stop_on_invalid=False, label="C17")
    check_station_payloads(ctx, "tc_c_17_cs")


@case21(
    id="TC_C_18_CS",
    block=BLOCK,
    title="Authorization through authorization cache - StopTxOnInvalidId = true, MaxEnergyOnInvalidId > 0",
    purpose="With StopTxOnInvalidId true and an energy limit the transaction ends when the limit is reached.",
    requirements="C12_FR_02, C12_FR_04",
    preconditions="the token is in the cache, the charge runs offline, the CSMS answers Invalid on reconnect",
    assertions=(
        "the queued events are marked offline",
        "the transaction is deauthorized",
    ),
    fault=FaultSpec(
        name="no_deauthorize_with_energy_limit_21",
        description="Keeps the transaction running when StopTxOnInvalidId is true and MaxEnergyOnInvalidId is set.",
        expected_case="TC_C_18_CS",
        expected_check="C18: the transaction is deauthorized",
        station_switch="no_deauthorize_with_energy_limit",
    ),
    configure=_offline_config(True, 500),
)
async def tc_c_18_cs(ctx: CaseContext) -> None:
    await _offline_invalid_case(ctx, stop_on_invalid=True, label="C18")
    check_station_payloads(ctx, "tc_c_18_cs")


async def _cached_refusal(ctx: CaseContext, label: str, cached_status: str, csms_status: str) -> None:
    """The cache holds a refusal; the station must still ask the CSMS, which refuses too."""
    await common.booted(ctx)
    await _seed_cache_memory(ctx, ctx.cp.cfg.valid_id_token, cached_status)
    await ctx.cp.enter_parking_bay()
    await ctx.cp.plug_in()
    ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": csms_status}})
    seen = len(ctx.cp_calls("Authorize"))
    await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    await ctx.settle(0.4)
    sent = _tokens(ctx, seen)
    ctx.check(
        f"{label}: the station asks the CSMS although its cache holds a refusal",
        bool(sent),
        "the station decided on the cached entry",
    )
    ctx.check(f"{label}: no transaction starts", not _started(ctx), "a TransactionEvent Started was sent")


@case21(
    id="TC_C_09_CS",
    block=BLOCK,
    title="Authorization through authorization cache - Invalid & Not Accepted",
    purpose="A cache entry that says invalid does not settle the token: the station asks the CSMS, "
            "which also refuses, and nothing starts.",
    requirements="C12_FR_05, C10_FR_03",
    preconditions="the station has an authorization cache, pre-authorizes from it, and the cache holds the token as invalid",
    assertions=(
        "the station asks the CSMS although its cache holds a refusal",
        "no transaction starts",
    ),
    fault=FaultSpec(
        name="cache_refusal_skips_authorize_invalid_21",
        description="Refuses the token on the cached invalid entry without asking the CSMS.",
        expected_case="TC_C_09_CS",
        expected_check="C09: the station asks the CSMS although its cache holds a refusal",
        station_switch="cache_skips_authorize_for_invalid",
    ),
    configure=_cache_config,
)
async def tc_c_09_cs(ctx: CaseContext) -> None:
    await _cached_refusal(ctx, "C09", "Invalid", "Invalid")
    check_station_payloads(ctx, "tc_c_09_cs")


@case21(
    id="TC_C_10_CS",
    block=BLOCK,
    title="Authorization through authorization cache - Blocked",
    purpose="A cache entry that says blocked does not settle the token: the station asks the CSMS, "
            "which also refuses, and nothing starts.",
    requirements="C12_FR_05, C10_FR_03",
    preconditions="the station has an authorization cache, pre-authorizes from it, and the cache holds the token as blocked",
    assertions=(
        "the station asks the CSMS although its cache holds a refusal",
        "no transaction starts",
    ),
    fault=FaultSpec(
        name="cache_refusal_skips_authorize_blocked_21",
        description="Refuses the token on the cached blocked entry without asking the CSMS.",
        expected_case="TC_C_10_CS",
        expected_check="C10: the station asks the CSMS although its cache holds a refusal",
        station_switch="cache_skips_authorize_for_blocked",
    ),
    configure=_cache_config,
)
async def tc_c_10_cs(ctx: CaseContext) -> None:
    await _cached_refusal(ctx, "C10", "Blocked", "Blocked")
    check_station_payloads(ctx, "tc_c_10_cs")


@case21(
    id="TC_C_11_CS",
    block=BLOCK,
    title="Authorization through authorization cache - Expired",
    purpose="A cache entry that says expired does not settle the token: the station asks the CSMS, "
            "which also refuses, and nothing starts.",
    requirements="C12_FR_05, C10_FR_03",
    preconditions="the station has an authorization cache, pre-authorizes from it, and the cache holds the token as expired",
    assertions=(
        "the station asks the CSMS although its cache holds a refusal",
        "no transaction starts",
    ),
    fault=FaultSpec(
        name="cache_refusal_skips_authorize_expired_21",
        description="Refuses the token on the cached expired entry without asking the CSMS.",
        expected_case="TC_C_11_CS",
        expected_check="C11: the station asks the CSMS although its cache holds a refusal",
        station_switch="cache_skips_authorize_for_expired",
    ),
    configure=_cache_config,
)
async def tc_c_11_cs(ctx: CaseContext) -> None:
    await _cached_refusal(ctx, "C11", "Expired", "Expired")
    check_station_payloads(ctx, "tc_c_11_cs")


def _offline_list_config(config):
    """A station that authorizes offline from its local list, and not from unknown ids."""
    variables = dict(config.variables)
    variables[("LocalAuthListCtrlr", "Enabled")] = "true"
    variables[("LocalAuthListCtrlr", "Available")] = "true"
    variables[("AuthCtrlr", "LocalPreAuthorize")] = "true"
    variables[("AuthCtrlr", "LocalAuthorizeOffline")] = "true"
    variables[("AuthCtrlr", "OfflineTxForUnknownIdEnabled")] = "false"
    variables[("OCPPCommCtrlr", "RetryBackOffWaitMinimum")] = "1"
    variables[("OCPPCommCtrlr", "OfflineThreshold")] = "60"
    variables[("OCPPCommCtrlr", "RetryBackOffRandomRange")] = "0"
    return replace(config, variables=variables)


def _seed_local_list(ctx: CaseContext, token: str, status: str) -> None:
    """Memory state IdTokenLocalAuthList: the token is in the station's local list."""
    ctx.cp.auth.local_list.enabled = True
    ctx.cp.auth.local_list.entries[token] = AuthEntry(id_token=token, status=status)


async def _offline_local_list_start(ctx: CaseContext) -> None:
    """Go offline, then present a token the local list knows, and reconnect."""
    await common.booted(ctx)
    listener = ctx.csms.listeners[0]
    before = ctx.csms.connection_count
    await ctx.csms.go_away(listener)
    await ctx.settle(0.2)
    await ctx.cp.enter_parking_bay()
    await ctx.cp.plug_in()
    await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    await ctx.cp.start_energy_transfer()
    await ctx.settle(0.3)
    await ctx.csms.come_back(listener)
    try:
        await ctx.csms.wait_for_cp(timeout=10.0, after=before)
    except Exception:  # noqa: BLE001
        pass
    await ctx.settle(1.5)


@case21(
    id="TC_C_21_CS",
    block=BLOCK,
    title="Offline authorization through local authorization list - Accepted",
    purpose="A token the local list holds as accepted starts the charge while the station is offline, "
            "and the queued event says so when the station reconnects.",
    requirements="C13.FR.02",
    preconditions="the station has a local authorization list holding the token as accepted and is offline",
    assertions=(
        "the charge starts while the station is offline",
        "the queued events are marked offline",
    ),
    fault=FaultSpec(
        name="offline_local_list_event_not_queued",
        description="Starts the charge offline but does not queue the transaction events.",
        expected_case="TC_C_21_CS",
        expected_check="the queued events are marked offline",
        station_switch="offline_transaction_not_queued",
    ),
    configure=_offline_list_config,
)
async def tc_c_21_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    _seed_local_list(ctx, ctx.cp.cfg.valid_id_token, "Accepted")
    listener = ctx.csms.listeners[0]
    before = ctx.csms.connection_count
    await ctx.csms.go_away(listener)
    await ctx.settle(0.2)
    await ctx.cp.enter_parking_bay()
    await ctx.cp.plug_in()
    await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    await ctx.cp.start_energy_transfer()
    await ctx.settle(0.3)
    ctx.check(
        "the charge starts while the station is offline",
        ctx.cp.transaction is not None,
        f"transaction={ctx.cp.transaction} errors={ctx.cp.errors[-2:]}",
    )
    await ctx.csms.come_back(listener)
    try:
        await ctx.csms.wait_for_cp(timeout=10.0, after=before)
    except Exception:  # noqa: BLE001
        pass
    await ctx.settle(1.5)
    events = ctx.payloads("TransactionEvent")
    ctx.check(
        "the queued events are marked offline",
        any(event.get("offline") is True for event in events),
        f"events={[(e.get('triggerReason'), e.get('offline')) for e in events]}",
    )
    check_station_payloads(ctx, "tc_c_21_cs")


async def _offline_list_refusal(ctx: CaseContext, label: str, status: str) -> None:
    """The local list holds a refusal: nothing may start while the station is offline."""
    await common.booted(ctx)
    _seed_local_list(ctx, ctx.cp.cfg.valid_id_token, status)
    listener = ctx.csms.listeners[0]
    before = ctx.csms.connection_count
    await ctx.csms.go_away(listener)
    await ctx.settle(0.2)
    await ctx.cp.enter_parking_bay()
    await ctx.cp.plug_in()
    await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    await ctx.settle(0.4)
    ctx.check(
        f"{label}: no transaction starts while the station is offline",
        not _started(ctx) and ctx.cp.transaction is None,
        f"transaction={ctx.cp.transaction} events={[e.get('eventType') for e in ctx.payloads('TransactionEvent')]}",
    )
    await ctx.csms.come_back(listener)
    try:
        await ctx.csms.wait_for_cp(timeout=10.0, after=before)
    except Exception:  # noqa: BLE001
        pass
    await ctx.settle(1.2)
    ctx.check(f"{label}: no transaction starts after the reconnect either", not _started(ctx),
              "a TransactionEvent Started was sent")


def _list_refusal_case(case_id: str, status: str, label: str, fault_name: str):
    return case21(
        id=case_id,
        block=BLOCK,
        title=f"Offline authorization through local authorization list - {status}",
        purpose=f"A token the local list holds as {status.lower()} starts nothing while the station is "
                "offline, and nothing after it reconnects.",
        requirements="C13.FR.02",
        preconditions=f"the station has a local authorization list holding the token as {status.lower()} and is offline",
        assertions=(
            "no transaction starts while the station is offline",
            "no transaction starts after the reconnect either",
        ),
        fault=FaultSpec(
            name=fault_name,
            description=f"Starts a charge offline on a local list entry that says {status.lower()}.",
            expected_case=case_id,
            expected_check=f"{label}: no transaction starts while the station is offline",
            station_switch="offline_starts_on_refused_list_entry",
        ),
        configure=_offline_list_config,
    )


@_list_refusal_case("TC_C_22_CS", "Invalid", "C22", "offline_starts_on_invalid_list_entry_21")
async def tc_c_22_cs(ctx: CaseContext) -> None:
    await _offline_list_refusal(ctx, "C22", "Invalid")
    check_station_payloads(ctx, "tc_c_22_cs")


@_list_refusal_case("TC_C_23_CS", "Blocked", "C23", "offline_starts_on_blocked_list_entry_21")
async def tc_c_23_cs(ctx: CaseContext) -> None:
    await _offline_list_refusal(ctx, "C23", "Blocked")
    check_station_payloads(ctx, "tc_c_23_cs")


@_list_refusal_case("TC_C_24_CS", "Expired", "C24", "offline_starts_on_expired_list_entry_21")
async def tc_c_24_cs(ctx: CaseContext) -> None:
    await _offline_list_refusal(ctx, "C24", "Expired")
    check_station_payloads(ctx, "tc_c_24_cs")


@case21(
    id="TC_C_25_CS",
    block=BLOCK,
    title="Offline authorization through local authorization list - Local Authorization List > Authorization Cache",
    purpose="The local list beats the cache: a token the cache holds as accepted but the list holds as "
            "invalid starts nothing while the station is offline.",
    requirements="C13_FR_01, C14_FR_01",
    preconditions="the cache holds the token as accepted, the local list holds it as invalid, and the station is offline",
    assertions=(
        "no transaction starts while the station is offline",
        "no transaction starts after the reconnect either",
    ),
    fault=FaultSpec(
        name="offline_cache_beats_list_21",
        description="Starts a charge offline on a cache entry the local list overrules.",
        expected_case="TC_C_25_CS",
        expected_check="C25: no transaction starts while the station is offline",
        station_switch="offline_starts_on_refused_list_entry",
    ),
    configure=_offline_list_config,
)
async def tc_c_25_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    ctx.cp.auth.cache.enabled = True
    ctx.cp.auth.cache.store(AuthEntry(id_token=ctx.cp.cfg.valid_id_token, status="Accepted"))
    _seed_local_list(ctx, ctx.cp.cfg.valid_id_token, "Invalid")
    listener = ctx.csms.listeners[0]
    before = ctx.csms.connection_count
    await ctx.csms.go_away(listener)
    await ctx.settle(0.2)
    await ctx.cp.enter_parking_bay()
    await ctx.cp.plug_in()
    await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    await ctx.settle(0.4)
    ctx.check(
        "C25: no transaction starts while the station is offline",
        not _started(ctx) and ctx.cp.transaction is None,
        f"transaction={ctx.cp.transaction}",
    )
    await ctx.csms.come_back(listener)
    try:
        await ctx.csms.wait_for_cp(timeout=10.0, after=before)
    except Exception:  # noqa: BLE001
        pass
    await ctx.settle(1.2)
    ctx.check("C25: no transaction starts after the reconnect either", not _started(ctx),
              "a TransactionEvent Started was sent")
    check_station_payloads(ctx, "tc_c_25_cs")


@case21(
    id="TC_C_27_CS",
    block=BLOCK,
    title="Online authorization through local authorization list - Accepted",
    purpose="A token the local list holds as accepted is authorized without asking the CSMS, and the "
            "charge starts.",
    requirements="C14_FR_02",
    preconditions="the station is online and its local list holds the token as accepted",
    assertions=(
        "no AuthorizeRequest is sent for a token the local list accepts",
        "energy transfer is started",
    ),
    fault=FaultSpec(
        name="local_list_ignored_21",
        description="Asks the CSMS although the local list already accepts the token.",
        expected_case="TC_C_27_CS",
        expected_check="no AuthorizeRequest is sent for a token the local list accepts",
        station_switch="local_list_ignored",
    ),
    configure=_offline_list_config,
)
async def tc_c_27_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    _seed_local_list(ctx, ctx.cp.cfg.valid_id_token, "Accepted")
    await ctx.cp.enter_parking_bay()
    await ctx.cp.plug_in()
    seen = len(ctx.cp_calls("Authorize"))
    await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    await ctx.settle(0.4)
    ctx.check(
        "no AuthorizeRequest is sent for a token the local list accepts",
        len(ctx.cp_calls("Authorize")) == seen,
        f"{len(ctx.cp_calls('Authorize')) - seen} AuthorizeRequest(s)",
    )
    ctx.check("energy transfer is started", _started(ctx), "no TransactionEvent Started")
    check_station_payloads(ctx, "tc_c_27_cs")


async def _online_list_refusal(ctx: CaseContext, label: str, status: str) -> None:
    """The list refuses online; the CSMS refuses too, and nothing starts."""
    await common.booted(ctx)
    _seed_local_list(ctx, ctx.cp.cfg.valid_id_token, status)
    await ctx.cp.enter_parking_bay()
    await ctx.cp.plug_in()
    ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": status}})
    await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    await ctx.settle(0.4)
    ctx.check(f"{label}: no transaction starts", not _started(ctx), "a TransactionEvent Started was sent")


def _online_list_refusal_case(case_id: str, status: str, label: str, fault_name: str):
    return case21(
        id=case_id,
        block=BLOCK,
        title=f"Online authorization through local authorization list - {status}",
        purpose=f"A token the local list holds as {status.lower()} starts nothing while the station is online.",
        requirements="C14_FR_03",
        preconditions=f"the station is online and its local list holds the token as {status.lower()}",
        assertions=("no transaction starts",),
        fault=FaultSpec(
            name=fault_name,
            description=f"Starts a charge on a local list entry that says {status.lower()}.",
            expected_case=case_id,
            expected_check=f"{label}: no transaction starts",
            station_switch="online_starts_on_refused_list_entry",
        ),
        configure=_offline_list_config,
    )


@_online_list_refusal_case("TC_C_28_CS", "Invalid", "C28", "online_starts_on_invalid_list_entry_21")
async def tc_c_28_cs(ctx: CaseContext) -> None:
    await _online_list_refusal(ctx, "C28", "Invalid")
    check_station_payloads(ctx, "tc_c_28_cs")


@_online_list_refusal_case("TC_C_29_CS", "Blocked", "C29", "online_starts_on_blocked_list_entry_21")
async def tc_c_29_cs(ctx: CaseContext) -> None:
    await _online_list_refusal(ctx, "C29", "Blocked")
    check_station_payloads(ctx, "tc_c_29_cs")


@_online_list_refusal_case("TC_C_30_CS", "Expired", "C30", "online_starts_on_expired_list_entry_21")
async def tc_c_30_cs(ctx: CaseContext) -> None:
    await _online_list_refusal(ctx, "C30", "Expired")
    check_station_payloads(ctx, "tc_c_30_cs")


@case21(
    id="TC_C_31_CS",
    block=BLOCK,
    title="Online authorization through local authorization list - Invalid & Accepted",
    purpose="A local list entry that says invalid does not settle the token while the station is online: "
            "the station asks the CSMS, which accepts, and the charge starts.",
    requirements="C14_FR_03",
    preconditions="the station is online, its local list holds the token as invalid, and the CSMS accepts it",
    assertions=(
        "the station asks the CSMS although its local list refuses",
        "energy transfer is started",
    ),
    fault=FaultSpec(
        name="local_list_refusal_settles_21",
        description="Refuses the token on the local list entry without asking the CSMS.",
        expected_case="TC_C_31_CS",
        expected_check="the station asks the CSMS although its local list refuses",
        station_switch="local_list_refusal_settles",
    ),
    configure=_offline_list_config,
)
async def tc_c_31_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    _seed_local_list(ctx, ctx.cp.cfg.valid_id_token, "Invalid")
    await ctx.cp.enter_parking_bay()
    await ctx.cp.plug_in()
    ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": "Accepted"}})
    seen = len(ctx.cp_calls("Authorize"))
    await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    await ctx.settle(0.4)
    ctx.check(
        "the station asks the CSMS although its local list refuses",
        len(ctx.cp_calls("Authorize")) > seen,
        "the station decided on the local list entry",
    )
    ctx.check("energy transfer is started", _started(ctx), "no TransactionEvent Started")
    check_station_payloads(ctx, "tc_c_31_cs")


GROUP_TOKEN = "04A1B2C3D4E5F8"


def _group_config(config):
    """A station that authorizes from its local list and keeps group ids."""
    variables = dict(config.variables)
    variables[("LocalAuthListCtrlr", "Enabled")] = "true"
    variables[("AuthCtrlr", "LocalPreAuthorize")] = "true"
    variables[("AuthCacheCtrlr", "Enabled")] = "true"
    return replace(config, variables=variables)


async def _group_start(ctx: CaseContext, *, group: str = "GROUP-1") -> None:
    """A transaction started by the first token of the group, with the group id known."""
    await common.booted(ctx)
    ctx.cp.auth.local_list.enabled = True
    ctx.cp.auth.local_list.entries[ctx.cp.cfg.valid_id_token] = AuthEntry(
        id_token=ctx.cp.cfg.valid_id_token, status="Accepted", group_id_token=group
    )
    await ctx.cp.enter_parking_bay()
    await ctx.cp.plug_in()
    ctx.csms.set_default(
        "Authorize",
        {"idTokenInfo": {"status": "Accepted", "groupIdToken": {"idToken": group, "type": ctx.cp.cfg.id_token_type}}},
    )
    await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    await ctx.cp.start_energy_transfer()
    await ctx.settle(0.3)


@case21(
    id="TC_C_40_CS",
    block=BLOCK,
    title="Authorization by GroupId - Success with Local Authorization List",
    purpose="Two tokens share a group id: the second one, known from the cache, stops the charge the "
            "first one started.",
    requirements="C09_FR_02, C09_FR_03, C09_FR_07",
    preconditions="one token of the group is in the local list, another is in the cache, and a charge runs",
    assertions=(
        "the transaction stops with reason StopAuthorized",
        "no AuthorizeRequest is needed for a token the cache knows",
    ),
    fault=FaultSpec(
        name="group_stop_ignored_21",
        description="Keeps the charge running when another token of the same group is presented.",
        expected_case="TC_C_40_CS",
        expected_check="the transaction stops with reason StopAuthorized",
        station_switch="group_stop_ignored",
    ),
    configure=_group_config,
)
async def tc_c_40_cs(ctx: CaseContext) -> None:
    await _group_start(ctx)
    ctx.cp.auth.cache.enabled = True
    ctx.cp.auth.cache.store(AuthEntry(id_token=GROUP_TOKEN, status="Accepted", group_id_token="GROUP-1"))
    asked = len(ctx.cp_calls("Authorize"))
    await ctx.cp.present_token(GROUP_TOKEN)
    await ctx.settle(0.5)
    events = ctx.payloads("TransactionEvent")
    stopped = [event for event in events if event.get("triggerReason") == "StopAuthorized"]
    ctx.check(
        "the transaction stops with reason StopAuthorized",
        bool(stopped),
        f"triggerReasons={[event.get('triggerReason') for event in events]}",
    )
    ctx.check(
        "no AuthorizeRequest is needed for a token the cache knows",
        len(ctx.cp_calls("Authorize")) == asked,
        f"{len(ctx.cp_calls('Authorize')) - asked} AuthorizeRequest(s)",
    )
    check_station_payloads(ctx, "tc_c_40_cs")


@case21(
    id="TC_C_43_CS",
    block=BLOCK,
    title="Authorization by GroupId - Invalid status with Local Authorization List",
    purpose="A second token of the same group that the list holds as invalid is checked with the CSMS, "
            "which refuses it, and the running charge is not stopped by it.",
    requirements="C09_FR_02, C09_FR_03, C09_FR_07",
    preconditions="two tokens share a group id in the local list and one of them is invalid",
    assertions=(
        "the station asks the CSMS about the refused token",
        "the transaction keeps running",
    ),
    fault=FaultSpec(
        name="invalid_group_token_stops_21",
        description="Stops the running charge on a same-group token the CSMS refused.",
        expected_case="TC_C_43_CS",
        expected_check="the transaction keeps running",
        station_switch="invalid_group_token_stops",
    ),
    configure=_group_config,
)
async def tc_c_43_cs(ctx: CaseContext) -> None:
    await _group_start(ctx)
    ctx.cp.auth.local_list.entries[GROUP_TOKEN] = AuthEntry(
        id_token=GROUP_TOKEN, status="Invalid", group_id_token="GROUP-1"
    )
    ctx.csms.set_default(
        "Authorize",
        {"idTokenInfo": {"status": "Invalid", "groupIdToken": {"idToken": "GROUP-1", "type": ctx.cp.cfg.id_token_type}}},
    )
    asked = len(ctx.cp_calls("Authorize"))
    await ctx.cp.present_token(GROUP_TOKEN)
    await ctx.settle(0.5)
    ctx.check(
        "the station asks the CSMS about the refused token",
        len(ctx.cp_calls("Authorize")) > asked,
        "the station decided on the local list entry",
    )
    events = ctx.payloads("TransactionEvent")
    stopped = [event for event in events if event.get("eventType") == "Ended" or event.get("triggerReason") == "StopAuthorized"]
    ctx.check("the transaction keeps running", not stopped and ctx.cp.transaction is not None,
              f"events={[event.get('triggerReason') for event in events]} transaction={ctx.cp.transaction}")
    check_station_payloads(ctx, "tc_c_43_cs")


@case21(
    id="TC_C_58_CS",
    block=BLOCK,
    title="Online authorization through local authorization list - LocalAuthListDisablePostAuthorize",
    purpose="With LocalAuthListCtrlr.DisablePostAuthorize the station does not ask the CSMS about a token "
            "its local list holds as invalid, and nothing starts.",
    requirements="C14_FR_03",
    preconditions="the station is online, the list holds the token as invalid, and post-authorize is disabled",
    assertions=(
        "no AuthorizeRequest is sent",
        "no transaction starts",
    ),
    fault=FaultSpec(
        name="local_list_post_authorize_ignored_21",
        description="Still asks the CSMS about a token its local list refuses when post-authorize is disabled.",
        expected_case="TC_C_58_CS",
        expected_check="no AuthorizeRequest is sent",
        station_switch="local_list_post_authorize_ignored",
    ),
    configure=lambda config: replace(
        _group_config(config),
        variables={
            **_group_config(config).variables,
            ("LocalAuthListCtrlr", "DisablePostAuthorize"): "true",
        },
    ),
)
async def tc_c_58_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    _seed_local_list(ctx, ctx.cp.cfg.valid_id_token, "Invalid")
    await ctx.cp.enter_parking_bay()
    await ctx.cp.plug_in()
    ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": "Accepted"}})
    asked = len(ctx.cp_calls("Authorize"))
    await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    await ctx.settle(0.4)
    ctx.check(
        "no AuthorizeRequest is sent",
        len(ctx.cp_calls("Authorize")) == asked,
        f"{len(ctx.cp_calls('Authorize')) - asked} AuthorizeRequest(s)",
    )
    ctx.check("no transaction starts", not _started(ctx), "a TransactionEvent Started was sent")
    check_station_payloads(ctx, "tc_c_58_cs")


# ---------------------------------------------------------------------------
# Plug and charge: the 2.1 text asks for what the Edition 4 2.0.1 cases ask for,
# so the case bodies live once, in ``cases/c_edition4.py``.
# ---------------------------------------------------------------------------
from ..cases.c_edition4 import (  # noqa: E402 - grouped with the cases they serve
    _pnc_config,
    run_c_50_cs,
    run_c_52_cs,
    run_c_53_cs,
    run_c_51_cs,
    run_c_54_cs,
    run_c_55_cs,
)


@case21(
    id="TC_C_50_CS",
    block=BLOCK,
    title="Authorization using Contract Certificates 15118 - Online - Local contract certificate validation - Accepted",
    purpose="A station that validates a contract certificate itself starts the transaction after the CSMS accepts it.",
    requirements="C07.FR.01, C07.FR.02",
    preconditions="EVConnectedPreSession, V2GRootCertificate and MORootCertificate installed",
    assertions=(
        "an AuthorizeRequest carries the EMAID as an eMAID idToken",
        "the AuthorizeRequest carries the contract certificate hash data",
        "a TransactionEventRequest reports the transaction started, triggerReason Authorized",
        "the transaction reaches chargingState Charging",
    ),
    fault=FaultSpec(
        name="pnc_starts_without_authorize_21",
        description="Starts the transaction on the presented contract certificate without asking the CSMS.",
        expected_case="TC_C_50_CS",
        expected_check="C50: an AuthorizeRequest carries the EMAID as an eMAID idToken",
        station_switch="pnc_starts_without_authorize",
    ),
    configure=_pnc_config(central=False, offline_validation=True),
    notes="The chain checks are structural: parse, validity window, issuing mobility operator root, EMAID present.",
)
async def tc_c_50_cs(ctx: CaseContext) -> None:
    await run_c_50_cs(ctx)
    check_station_payloads(ctx, "tc_c_50_cs")


@case21(
    id="TC_C_51_CS",
    block=BLOCK,
    title="Authorization using Contract Certificates 15118 - Online - Local contract certificate validation - Rejected",
    purpose="A contract certificate the CSMS calls invalid starts nothing.",
    requirements="C07.FR.01, C07.FR.02",
    preconditions="EVConnectedPreSession, V2GRootCertificate and MORootCertificate installed",
    assertions=(
        "an AuthorizeRequest carries the EMAID as an eMAID idToken",
        "no TransactionEventRequest follows the refused contract certificate",
        "the station holds no transaction",
    ),
    fault=FaultSpec(
        name="pnc_starts_after_rejection_21",
        description="Starts the transaction although the CSMS refused the contract certificate.",
        expected_case="TC_C_51_CS",
        expected_check="C51: no TransactionEventRequest follows the refused contract certificate",
        station_switch="pnc_starts_after_rejection",
    ),
    configure=_pnc_config(central=False, offline_validation=True),
)
async def tc_c_51_cs(ctx: CaseContext) -> None:
    await run_c_51_cs(ctx)
    check_station_payloads(ctx, "tc_c_51_cs")


@case21(
    id="TC_C_54_CS",
    block=BLOCK,
    title="Authorization using Contract Certificates 15118 - Offline - ContractValidationOffline is true",
    purpose="Offline, the station authorizes a contract certificate whose EMAID it has cached.",
    requirements="C07.FR.08, C07.FR.09, C07.FR.10, C07.FR.11, C07.FR.12",
    preconditions="IdTokenCached15118, V2GRootCertificate and MORootCertificate installed",
    assertions=(
        "a TransactionEventRequest reports the cable plugged in, offline",
        "a TransactionEventRequest reports the EMAID authorized, offline",
        "no AuthorizeRequest is sent while the station is offline",
    ),
    fault=FaultSpec(
        name="pnc_offline_ignores_cached_emaid_21",
        description="Refuses a contract certificate whose EMAID is in the authorization cache while offline.",
        expected_case="TC_C_54_CS",
        expected_check="C54: a TransactionEventRequest reports the EMAID authorized, offline",
        station_switch="pnc_offline_ignores_cached_emaid",
    ),
    configure=_pnc_config(central=False, offline_validation=True, tx_start="EVConnected,Authorized"),
)
async def tc_c_54_cs(ctx: CaseContext) -> None:
    await run_c_54_cs(ctx)
    check_station_payloads(ctx, "tc_c_54_cs")


@case21(
    id="TC_C_55_CS",
    block=BLOCK,
    title="Authorization using Contract Certificates 15118 - Offline - ContractValidationOffline is false",
    purpose="Offline, a station configured not to validate contract certificates starts nothing.",
    requirements="C07.FR.07",
    preconditions="IdTokenCached15118, V2GRootCertificate and MORootCertificate installed",
    assertions=(
        "a TransactionEventRequest reports the cable plugged in, offline",
        "no TransactionEventRequest reports the EMAID authorized or the transaction charging",
        "the station holds no authorization for the EMAID",
    ),
    fault=FaultSpec(
        name="pnc_offline_accepts_when_disallowed_21",
        description="Authorizes a contract certificate offline although ContractValidationOffline is false.",
        expected_case="TC_C_55_CS",
        expected_check="C55: no TransactionEventRequest reports the EMAID authorized or the transaction charging",
        station_switch="pnc_offline_accepts_when_disallowed",
    ),
    configure=_pnc_config(central=False, offline_validation=False, tx_start="EVConnected,Authorized"),
)
async def tc_c_55_cs(ctx: CaseContext) -> None:
    await run_c_55_cs(ctx)
    check_station_payloads(ctx, "tc_c_55_cs")


@case21(
    id="TC_C_52_CS",
    block=BLOCK,
    title="Authorization using Contract Certificates 15118 - Online - Central contract certificate validation - Accepted",
    purpose="A station that cannot check the chain itself hands the certificate to the CSMS and charges on its answer.",
    requirements="C07.FR.01, C07.FR.02, C07.FR.06",
    preconditions="EVConnectedPreSession, V2GRootCertificate installed and no MORootCertificate",
    assertions=(
        "an AuthorizeRequest carries the EMAID as an eMAID idToken",
        "the AuthorizeRequest carries the contract certificate for the CSMS to validate",
        "a TransactionEventRequest reports the transaction started, triggerReason Authorized",
    ),
    fault=FaultSpec(
        name="pnc_central_validation_refused_locally_21",
        description="Refuses a chain it cannot check itself instead of handing it to the CSMS.",
        expected_case="TC_C_52_CS",
        expected_check="C52: an AuthorizeRequest carries the EMAID as an eMAID idToken",
        station_switch="pnc_central_validation_refused_locally",
    ),
    configure=_pnc_config(central=True, offline_validation=True),
)
async def tc_c_52_cs(ctx: CaseContext) -> None:
    await run_c_52_cs(ctx)
    check_station_payloads(ctx, "tc_c_52_cs")


@case21(
    id="TC_C_53_CS",
    block=BLOCK,
    title="Authorization using Contract Certificates 15118 - Online - Central contract validation fails",
    purpose="A certificate the CSMS calls revoked starts nothing.",
    requirements="C07.FR.01, C07.FR.02, C07.FR.06",
    preconditions="EVConnectedPreSession, V2GRootCertificate installed and no MORootCertificate",
    assertions=(
        "an AuthorizeRequest carries the contract certificate for the CSMS to validate",
        "no TransactionEventRequest follows the refused contract certificate",
        "the station holds no transaction",
    ),
    fault=FaultSpec(
        name="pnc_starts_after_certificate_revoked_21",
        description="Starts the transaction although the CSMS reported the contract certificate revoked.",
        expected_case="TC_C_53_CS",
        expected_check="C53: no TransactionEventRequest follows the refused contract certificate",
        station_switch="pnc_starts_after_certificate_revoked",
    ),
    configure=_pnc_config(central=True, offline_validation=True),
)
async def tc_c_53_cs(ctx: CaseContext) -> None:
    await run_c_53_cs(ctx)
    check_station_payloads(ctx, "tc_c_53_cs")


PREPAID_TOKEN = "04A1B2C3D4E5F8"


@case21(
    id="TC_C_103_CS",
    block=BLOCK,
    title="Prepaid card - success",
    purpose=(
        "A prepaid card the CSMS answers with a cost limit has that limit applied to the transaction, and the "
        "transaction starts charging."
    ),
    requirements="C17.FR.04",
    preconditions="a prepaid card, TxCtrlr.SupportedLimits contains MaxCost",
    assertions=(
        "the station asks the CSMS about the prepaid card",
        "the transaction starts and names the same card",
        "the station applies the cost limit the CSMS set",
        "the station starts charging",
    ),
    fault=FaultSpec(
        name="prepaid_max_cost_ignored_21",
        description="Drops the transactionLimit the CSMS puts on the prepaid transaction.",
        expected_case="TC_C_103_CS",
        expected_check="TC_C_103: the station applies the cost limit the CSMS set",
        station_switch="prepaid_max_cost_ignored",
    ),
    notes=(
        "The limit in this case arrives on the response to the first TransactionEvent, not as a later "
        "LimitSet, so the station applies it to the running transaction rather than reporting a new one."
    ),
)
async def tc_c_103_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    ctx.csms.override_next(
        "Authorize",
        {"idTokenInfo": {"status": "Accepted", "cacheExpiryDateTime": common.now()}},
    )
    ctx.csms.override_next(
        "TransactionEvent",
        {
            "idTokenInfo": {"status": "Accepted", "cacheExpiryDateTime": common.now()},
            "transactionLimit": {"maxCost": 123.32},
        },
    )
    await ctx.cp.plug_in()
    await ctx.settle(0.2)
    await ctx.cp.present_token(PREPAID_TOKEN)
    await ctx.settle(0.4)
    await ctx.cp.start_energy_transfer()
    await ctx.settle(0.3)
    authorizes = [frame.payload or {} for frame in ctx.cp_calls("Authorize")]
    tokens = [(item.get("idToken") or {}) for item in authorizes]
    prepaid = [token for token in tokens if token.get("idToken") == PREPAID_TOKEN]
    ctx.check(
        "TC_C_103: the station asks the CSMS about the prepaid card",
        bool(prepaid),
        f"tokens={tokens}",
    )
    ctx.check(
        "TC_C_103: the card is presented as a contactless card",
        bool(prepaid) and prepaid[0].get("type") in ("ISO14443", "ISO15693"),
        f"token={prepaid}",
    )
    events = [frame.payload or {} for frame in ctx.cp_calls("TransactionEvent")]
    started = [event for event in events if event.get("eventType") == "Started"]
    named = [(event.get("idToken") or {}) for event in started]
    ctx.check(
        "TC_C_103: the transaction starts and names the same card",
        bool(named)
        and named[0].get("idToken") == PREPAID_TOKEN
        and named[0].get("type") == (prepaid[0].get("type") if prepaid else None),
        f"started={named}",
    )
    limits = [tx.transaction_limit or {} for tx in ctx.cp.transactions.values()]
    ctx.check(
        "TC_C_103: the station applies the cost limit the CSMS set",
        any(abs(float(limit.get("maxCost", 0)) - 123.32) < 0.001 for limit in limits),
        f"limits={limits}",
    )
    ctx.check(
        "TC_C_103: the station starts charging",
        any((event.get("transactionInfo") or {}).get("chargingState") == "Charging" for event in events)
        or any(tx.charging_state == "Charging" for tx in ctx.cp.transactions.values()),
        f"events={[(event.get('eventType'), (event.get('transactionInfo') or {}).get('chargingState')) for event in events]}",
    )
    check_station_payloads(ctx, "tc_c_103_cs_21")


@case21(
    id="TC_C_104_CS",
    block=BLOCK,
    title="Prepaid card - no credit",
    purpose=(
        "A prepaid card the CSMS answers with NoCredit is refused: the station starts no transaction and "
        "offers the EV no energy."
    ),
    requirements="C03.FR.01, C03.FR.02",
    preconditions="a prepaid card, TxCtrlr.SupportedLimits contains MaxCost",
    assertions=(
        "the station asks the CSMS about the prepaid card",
        "the token is presented as a contactless card",
        "no transaction starts",
        "no energy is offered to the EV",
    ),
    fault=FaultSpec(
        name="no_credit_card_starts_transaction_21",
        description="Starts a transaction for a prepaid card the CSMS answered with NoCredit.",
        expected_case="TC_C_104_CS",
        expected_check="TC_C_104: no transaction starts",
        station_switch="no_credit_card_starts_transaction",
    ),
    notes=(
        "The CSMS answer is scripted for this case, because the status the card comes back with is the "
        "CSMS's and not the station's: the station's part is what it does with NoCredit."
    ),
)
async def tc_c_104_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    ctx.csms.override_next(
        "Authorize",
        {"idTokenInfo": {"status": "NoCredit", "cacheExpiryDateTime": common.now()}},
    )
    await ctx.cp.plug_in()
    await ctx.settle(0.2)
    await ctx.cp.present_token(PREPAID_TOKEN)
    await ctx.settle(0.3)
    authorizes = [frame.payload or {} for frame in ctx.cp_calls("Authorize")]
    tokens = [(item.get("idToken") or {}) for item in authorizes]
    ctx.check(
        "TC_C_104: the station asks the CSMS about the prepaid card",
        any(token.get("idToken") == PREPAID_TOKEN for token in tokens),
        f"tokens={tokens}",
    )
    prepaid = [token for token in tokens if token.get("idToken") == PREPAID_TOKEN]
    ctx.check(
        "TC_C_104: the token is presented as a contactless card",
        bool(prepaid) and prepaid[0].get("type") in ("ISO14443", "ISO15693"),
        f"token={prepaid}",
    )
    events = [frame.payload or {} for frame in ctx.cp_calls("TransactionEvent")]
    ctx.check(
        "TC_C_104: no transaction starts",
        not any(event.get("eventType") == "Started" for event in events),
        f"events={[event.get('eventType') for event in events]}",
    )
    ctx.check(
        "TC_C_104: no energy is offered to the EV",
        not any((event.get("transactionInfo") or {}).get("chargingState") == "Charging" for event in events)
        and not ctx.cp.transactions,
        f"transactions={list(ctx.cp.transactions)}",
    )
    check_station_payloads(ctx, "tc_c_104_cs_21")


@case21(
    id="TC_C_105_CS",
    block=BLOCK,
    title="Payment terminal - authorization rejected",
    purpose=(
        "A card tapped on the station's payment terminal reaches the CSMS as a direct payment with the last "
        "four digits, and a refused authorization releases the amount and cancels the payment."
    ),
    requirements="C05.FR.01, C05.FR.02",
    preconditions="the station has an integrated payment terminal",
    assertions=(
        "the station asks the CSMS about the payment",
        "the token is a direct payment carrying the last four digits",
        "the refused amount is released",
        "the payment is cancelled",
    ),
    fault=FaultSpec(
        name="payment_not_released_21",
        description="Keeps the amount of a refused payment authorization held.",
        expected_case="TC_C_105_CS",
        expected_check="TC_C_105: the refused amount is released",
        station_switch="payment_not_released",
    ),
    notes=(
        "The release and the cancellation are the terminal's own actions, so the case reads them from the "
        "station's record of the payment it opened; the message it checks is the one the CSMS sees."
    ),
)
async def tc_c_105_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await ctx.cp.plug_in()
    await ctx.settle(0.2)
    ctx.csms.override_next(
        "Authorize",
        {"idTokenInfo": {"status": "Invalid", "cacheExpiryDateTime": common.now()}},
    )
    await ctx.cp.present_payment_token("4242")
    await ctx.settle(0.3)
    authorizes = [frame.payload or {} for frame in ctx.cp_calls("Authorize")]
    tokens = [(item.get("idToken") or {}) for item in authorizes]
    payment = [token for token in tokens if token.get("type") == "DirectPayment"]
    ctx.check("TC_C_105: the station asks the CSMS about the payment", bool(payment), f"tokens={tokens}")
    if payment:
        details = payment[0].get("additionalInfo") or [{}]
        ctx.check(
            "TC_C_105: the token is a direct payment carrying the last four digits",
            details[0].get("type") == "CardLast4Digits" and bool(details[0].get("additionalIdToken")),
            f"additionalInfo={details}",
        )
    records = list(ctx.cp.payments.values())
    ctx.check(
        "TC_C_105: the refused amount is released",
        bool(records) and all(record.get("released") for record in records),
        f"payments={records}",
    )
    ctx.check(
        "TC_C_105: the payment is cancelled",
        bool(records) and all(record.get("cancelled") for record in records),
        f"payments={records}",
    )
    check_station_payloads(ctx, "tc_c_105_cs_21")


def _payment_started_event(ctx: CaseContext) -> dict:
    for frame in ctx.cp_calls("TransactionEvent"):
        payload = frame.payload or {}
        if payload.get("eventType") == "Started" and payload.get("idToken"):
            return payload
    return {}


def _payment_case(case_id: str, number: int, cost_label: str) -> None:
    async def body(ctx: CaseContext) -> None:
        await common.booted(ctx)
        ctx.csms.override_next("Authorize", {"idTokenInfo": {"status": "Accepted"}})
        await ctx.cp.plug_in()
        await ctx.settle(0.2)
        await ctx.cp.present_payment_token("4242", amount=25.0)
        await ctx.settle(0.3)
        event = _payment_started_event(ctx)
        ctx.check(f"C{number}: a transaction starts after the payment authorization", bool(event), "no Started event with a token")
        if event:
            token = event.get("idToken") or {}
            details = token.get("additionalInfo") or [{}]
            ctx.check_equal(f"C{number}: the token is a direct payment", token.get("type"), "DirectPayment")
            ctx.check(
                f"C{number}: the token names the card's last four digits",
                details[0].get("type") == "CardLast4Digits" and bool(details[0].get("additionalIdToken")),
                f"additionalInfo={details}",
            )
            limit = (event.get("transactionInfo") or {}).get("transactionLimit") or {}
            ctx.check_equal(
                f"C{number}: the transaction carries the {cost_label} the terminal authorized",
                # 2.1's TransactionLimitType has no currency field: the cost limit is the
                # amount, and the currency is the tariff's. The assertion is still "the
                # amount the terminal authorized is the amount on the transaction".
                limit.get("maxCost"),
                25.0,
            )
        check_station_payloads(ctx, "body")

    case21(
        id=case_id,
        block=BLOCK,
        title="Payment terminal - authorization starts a transaction",
        purpose=(
            "A transaction started by the payment terminal carries the card it was paid with and the amount "
            "the terminal authorized as its limit."
        ),
        requirements="C05.FR.01",
        preconditions="the station has an integrated payment terminal",
        assertions=(
            "a transaction starts after the payment authorization",
            "the token is a direct payment",
            "the token names the card's last four digits",
            f"the transaction carries the {cost_label} the terminal authorized",
        ),
        fault=FaultSpec(
            name=f"payment_limit_missing_{number}_21",
            description="Starts the paid transaction without the limit the terminal authorized.",
            expected_case=case_id,
            expected_check=f"C{number}: the transaction carries the {cost_label} the terminal authorized",
            station_switch="payment_limit_missing",
        ),
    )(body)


_payment_case("TC_C_106_CS", 106, "25.00 EUR")
_payment_case("TC_C_107_CS", 107, "25.00")


@case21(
    id="TC_C_110_CS",
    block=BLOCK,
    title="Payment terminal - driver stops before the EV is connected",
    purpose=(
        "A driver who pays and then stops before the EV is connected gets the payment cancelled, and the "
        "station tells the CSMS with a settlement that names the payment and no transaction."
    ),
    requirements="C06.FR.01, C06.FR.02",
    preconditions="the station has an integrated payment terminal, TxStartPoint has no ParkingBayOccupancy",
    assertions=(
        "the station settles the cancelled payment with the CSMS",
        "the settlement names the payment the terminal opened",
        "the settlement is a cancellation and names no transaction",
        "the settlement carries the time it was made",
        "the authorization amount is released",
    ),
    fault=FaultSpec(
        name="payment_settlement_not_sent_21",
        description="Cancels the payment at the terminal and never tells the CSMS.",
        expected_case="TC_C_110_CS",
        expected_check="TC_C_110: the station settles the cancelled payment with the CSMS",
        station_switch="payment_settlement_not_sent",
    ),
    notes=(
        "The document's preparation has the driver pay at the terminal and then stop at the station; the "
        "payment is the terminal's own input, so the case drives it through the terminal interface."
    ),
)
async def tc_c_110_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    ctx.csms.override_next("Authorize", {"idTokenInfo": {"status": "Accepted"}})
    await ctx.cp.plug_in()
    await ctx.settle(0.2)
    await ctx.cp.present_payment_token("4242")
    await ctx.settle(0.3)
    paid = [frame.payload or {} for frame in ctx.cp_calls("Authorize")]
    psp_ref = ((paid[-1].get("idToken") or {}).get("idToken")) if paid else None
    await ctx.cp.cancel_payment()
    await ctx.settle(0.3)
    settlements = [frame.payload or {} for frame in ctx.cp_calls("NotifySettlement")]
    ctx.check(
        "TC_C_110: the station settles the cancelled payment with the CSMS",
        bool(settlements),
        "no NotifySettlement was sent",
    )
    if settlements:
        latest = settlements[-1]
        ctx.check_equal(
            "TC_C_110: the settlement names the payment the terminal opened", latest.get("pspRef"), psp_ref
        )
        ctx.check_equal(
            "TC_C_110: the settlement is a cancellation and names no transaction",
            (latest.get("status"), latest.get("transactionId")),
            ("Canceled", None),
        )
        ctx.check(
            "TC_C_110: the settlement carries the time it was made",
            bool(latest.get("settlementTime")),
            f"payload={latest}",
        )
    records = list(ctx.cp.payments.values())
    ctx.check(
        "TC_C_110: the authorization amount is released",
        bool(records) and all(record.get("released") for record in records),
        f"payments={records}",
    )
    check_station_payloads(ctx, "tc_c_110_cs_21")


@case21(
    id="TC_C_108_CS",
    block=BLOCK,
    title="Payment terminal - VAT number validation",
    purpose=(
        "A VAT number the driver types at the terminal is sent to the CSMS for validation, and the station "
        "keeps the answer it gets for each number."
    ),
    requirements="C07.FR.01, C07.FR.02",
    preconditions="the station supports VAT number validation and has an integrated payment terminal",
    assertions=(
        "the station asks the CSMS about the first VAT number",
        "the request names the EVSE it was typed at",
        "the station keeps the refusal for the first number",
        "the station keeps the acceptance for the second number",
    ),
    fault=FaultSpec(
        name="vat_result_ignored_21",
        description="Takes every VAT number as accepted, whatever the CSMS answered.",
        expected_case="TC_C_108_CS",
        expected_check="TC_C_108: the station keeps the refusal for the first number",
        station_switch="vat_result_ignored",
    ),
)
async def tc_c_108_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    invalid_number = "NL000000000B00"
    valid_number = "NL123456789B01"
    ctx.csms.override_next(
        "VatNumberValidation",
        {"vatNumber": invalid_number, "evseId": ctx.cp.cfg.evse_id, "status": "Rejected"},
    )
    await ctx.cp.validate_vat_number(invalid_number)
    await ctx.settle(0.2)
    requests = [frame.payload or {} for frame in ctx.cp_calls("VatNumberValidation")]
    ctx.check(
        "TC_C_108: the station asks the CSMS about the first VAT number",
        any(item.get("vatNumber") == invalid_number for item in requests),
        f"requests={requests}",
    )
    ctx.check(
        "TC_C_108: the request names the EVSE it was typed at",
        bool(requests) and requests[0].get("evseId") == ctx.cp.cfg.evse_id,
        f"requests={requests}",
    )
    ctx.check_equal(
        "TC_C_108: the station keeps the refusal for the first number",
        ctx.cp.vat_results.get(invalid_number),
        "Rejected",
    )
    ctx.csms.override_next(
        "VatNumberValidation",
        {"vatNumber": valid_number, "evseId": ctx.cp.cfg.evse_id, "status": "Accepted"},
    )
    await ctx.cp.validate_vat_number(valid_number)
    await ctx.settle(0.2)
    ctx.check_equal(
        "TC_C_108: the station keeps the acceptance for the second number",
        ctx.cp.vat_results.get(valid_number),
        "Accepted",
    )
    check_station_payloads(ctx, "tc_c_108_cs_21")


@case21(
    id="TC_C_109_CS",
    block=BLOCK,
    title="Payment terminal - no EV connects within the timeout",
    purpose=(
        "A card authorized by the terminal itself is released when no EV connects within the connection "
        "timeout, and the station asks the CSMS nothing about it."
    ),
    requirements="C06.FR.01",
    preconditions="PaymentCtrlr.AuthorizeDirectPayment is false, EVConnectionTimeOut is 5",
    assertions=(
        "the terminal authorizes the card without asking the CSMS",
        "the authorization amount is released when no EV connects",
        "the station starts no transaction",
        "the station settles nothing with the CSMS",
    ),
    fault=FaultSpec(
        name="direct_payment_not_released_21",
        description="Keeps the terminal's authorization held when no EV ever connects.",
        expected_case="TC_C_109_CS",
        expected_check="TC_C_109: the authorization amount is released when no EV connects",
        station_switch="payment_not_released",
    ),
    configure=lambda config: replace(
        config, variables={("TxCtrlr", "EVConnectionTimeOut"): "1"}
    ),
    notes=(
        "The document's configuration has the terminal authorize with the payment provider directly, so the "
        "station sends no AuthorizeRequest; the payment is the terminal's own input and the case drives it "
        "through the terminal interface."
    ),
)
async def tc_c_109_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await ctx.cp.present_payment_token("4242", direct=True)
    await ctx.settle(0.2)
    ctx.check(
        "TC_C_109: the terminal authorizes the card without asking the CSMS",
        not ctx.cp_calls("Authorize"),
        f"authorize calls={len(ctx.cp_calls('Authorize'))}",
    )
    await ctx.cp.ev_connect_timeout()
    await ctx.settle(0.2)
    records = list(ctx.cp.payments.values())
    ctx.check(
        "TC_C_109: the authorization amount is released when no EV connects",
        bool(records) and all(record.get("released") for record in records),
        f"payments={records}",
    )
    events = [frame.payload or {} for frame in ctx.cp_calls("TransactionEvent")]
    ctx.check(
        "TC_C_109: the station starts no transaction",
        not any(event.get("eventType") == "Started" for event in events),
        f"events={[event.get('eventType') for event in events]}",
    )
    ctx.check(
        "TC_C_109: the station settles nothing with the CSMS",
        not ctx.cp_calls("NotifySettlement"),
        f"settlements={len(ctx.cp_calls('NotifySettlement'))}",
    )
    check_station_payloads(ctx, "tc_c_109_cs_21")


@case21(
    id="TC_C_112_CS",
    block=BLOCK,
    title="Payment terminal - no EV connects after the CSMS authorized the payment",
    purpose=(
        "When the CSMS authorized the payment and no EV connects within the connection timeout, the station "
        "settles the cancellation with the CSMS and releases the amount."
    ),
    requirements="C06.FR.01, C06.FR.02",
    preconditions="the station has an integrated payment terminal, TxStartPoint has no ParkingBayOccupancy",
    assertions=(
        "the payment reaches the CSMS as a direct payment",
        "the station settles the cancellation with the CSMS",
        "the settlement names the payment and no transaction",
        "the authorization amount is released",
    ),
    fault=FaultSpec(
        name="cancelled_payment_not_settled_21",
        description="Gives the amount back without telling the CSMS the payment was cancelled.",
        expected_case="TC_C_112_CS",
        expected_check="TC_C_112: the station settles the cancellation with the CSMS",
        station_switch="payment_settlement_not_sent",
    ),
    configure=lambda config: replace(
        config,
        variables={
            # The document's precondition: no transaction starts on the authorization alone.
            ("TxCtrlr", "TxStartPoint"): "EVConnected",
            ("TxCtrlr", "EVConnectionTimeOut"): "1",
        },
    ),
)
async def tc_c_112_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    ctx.csms.override_next("Authorize", {"idTokenInfo": {"status": "Accepted"}})
    await ctx.cp.present_payment_token("4242", amount=50.0)
    await ctx.settle(0.2)
    authorizes = [frame.payload or {} for frame in ctx.cp_calls("Authorize")]
    tokens = [(item.get("idToken") or {}) for item in authorizes]
    ctx.check(
        "TC_C_112: the payment reaches the CSMS as a direct payment",
        bool(tokens) and tokens[0].get("type") == "DirectPayment",
        f"tokens={tokens}",
    )
    psp_ref = tokens[0].get("idToken") if tokens else None
    await ctx.cp.ev_connect_timeout()
    await ctx.settle(0.3)
    settlements = [frame.payload or {} for frame in ctx.cp_calls("NotifySettlement")]
    ctx.check(
        "TC_C_112: the station settles the cancellation with the CSMS",
        bool(settlements),
        "no NotifySettlement was sent",
    )
    if settlements:
        latest = settlements[-1]
        ctx.check_equal(
            "TC_C_112: the settlement names the payment and no transaction",
            (latest.get("pspRef"), latest.get("status"), latest.get("transactionId")),
            (psp_ref, "Canceled", None),
        )
    records = list(ctx.cp.payments.values())
    ctx.check(
        "TC_C_112: the authorization amount is released",
        bool(records) and all(record.get("released") for record in records),
        f"payments={records}",
    )
    check_station_payloads(ctx, "tc_c_112_cs_21")


@case21(
    id="TC_C_113_CS",
    block=BLOCK,
    title="Payment terminal - authorization cancelled after the transaction started",
    purpose=(
        "A paid session that never gets an EV ends on the connection timeout, and the station settles the "
        "cancellation against that transaction."
    ),
    requirements="C06.FR.02",
    preconditions="the station has an integrated payment terminal, TxStartPoint contains Authorized",
    assertions=(
        "the paid transaction starts with the amount the terminal authorized",
        "the session ends on the connection timeout",
        "the station settles the cancellation against the transaction",
        "the settlement names the payment and the transaction",
        "the authorization amount is released",
    ),
    fault=FaultSpec(
        name="started_payment_not_settled_21",
        description="Ends the paid session on the timeout without settling the payment.",
        expected_case="TC_C_113_CS",
        expected_check="TC_C_113: the station settles the cancellation against the transaction",
        station_switch="payment_settlement_not_sent",
    ),
    configure=lambda config: replace(
        config,
        variables={
            ("TxCtrlr", "TxStartPoint"): "Authorized",
            ("TxCtrlr", "EVConnectionTimeOut"): "1",
        },
    ),
)
async def tc_c_113_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    ctx.csms.override_next("Authorize", {"idTokenInfo": {"status": "Accepted"}})
    await ctx.cp.present_payment_token("4242", amount=50.0)
    await ctx.settle(0.3)
    started = [frame.payload or {} for frame in ctx.cp_calls("TransactionEvent")]
    first = next((event for event in started if event.get("eventType") == "Started" and event.get("idToken")), {})
    ctx.check(
        "TC_C_113: the paid transaction starts with the amount the terminal authorized",
        ((first.get("transactionInfo") or {}).get("transactionLimit") or {}).get("maxCost") == 50.0,
        f"event={first.get('transactionInfo')}",
    )
    transaction_id = (first.get("transactionInfo") or {}).get("transactionId")
    await ctx.cp.ev_connect_timeout()
    await ctx.settle(0.3)
    events = [frame.payload or {} for frame in ctx.cp_calls("TransactionEvent")]
    ctx.check(
        "TC_C_113: the session ends on the connection timeout",
        any(
            event.get("eventType") == "Ended" and event.get("triggerReason") == "EVConnectTimeout"
            for event in events
        ),
        f"events={[(event.get('eventType'), event.get('triggerReason')) for event in events]}",
    )
    settlements = [frame.payload or {} for frame in ctx.cp_calls("NotifySettlement")]
    ctx.check(
        "TC_C_113: the station settles the cancellation against the transaction",
        bool(settlements),
        "no NotifySettlement was sent",
    )
    if settlements:
        latest = settlements[-1]
        ctx.check(
            "TC_C_113: the settlement names the payment and the transaction",
            bool(latest.get("pspRef"))
            and latest.get("status") == "Canceled"
            and latest.get("transactionId") == transaction_id,
            f"payload={latest} transaction={transaction_id}",
        )
    records = list(ctx.cp.payments.values())
    ctx.check(
        "TC_C_113: the authorization amount is released",
        bool(records) and all(record.get("released") for record in records),
        f"payments={records}",
    )
    check_station_payloads(ctx, "tc_c_113_cs_21")


@case21(
    id="TC_C_127_CS",
    block=BLOCK,
    title="Ad hoc payment - QR code without parameters",
    purpose=(
        "A QR code that carries no limits starts a session paid directly, with a direct payment token and no "
        "transaction limit."
    ),
    requirements="C10.FR.01",
    preconditions="the station supports QR code payment",
    assertions=(
        "the session starts with a direct payment token",
        "the session names its transaction",
        "the session carries no transaction limit",
    ),
    fault=FaultSpec(
        name="qr_limit_invented_21",
        description="Adds a transaction limit to a session whose QR code carried none.",
        expected_case="TC_C_127_CS",
        expected_check="TC_C_127: the session carries no transaction limit",
        station_switch="qr_limit_invented",
    ),
    configure=lambda config: replace(
        config, variables={("TxCtrlr", "TxStartPoint"): "Authorized"}
    ),
)
async def tc_c_127_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await ctx.cp.present_qr_payment()
    await ctx.settle(0.3)
    events = [frame.payload or {} for frame in ctx.cp_calls("TransactionEvent")]
    started = next((event for event in events if event.get("eventType") == "Started"), {})
    ctx.check_equal(
        "TC_C_127: the session starts with a direct payment token",
        ((started.get("idToken") or {}).get("type")),
        "DirectPayment",
    )
    ctx.check(
        "TC_C_127: the session names its transaction",
        bool((started.get("transactionInfo") or {}).get("transactionId")),
        f"event={started.get('transactionInfo')}",
    )
    ctx.check(
        "TC_C_127: the session carries no transaction limit",
        "transactionLimit" not in (started.get("transactionInfo") or {}),
        f"transactionInfo={started.get('transactionInfo')}",
    )
    check_station_payloads(ctx, "tc_c_127_cs_21")


@case21(
    id="TC_C_128_CS",
    block=BLOCK,
    title="Ad hoc payment - QR code with a maximum time",
    purpose=(
        "A QR code that carries a maximum time for the session gives the transaction that limit, and the "
        "station reports the limit to the CSMS."
    ),
    requirements="C10.FR.02",
    preconditions="the station supports QR codes with a maximum time for the session",
    assertions=(
        "the session starts with the maximum time the code carried",
        "the station reports the limit it set",
        "the reported limit is the same maximum time",
    ),
    fault=FaultSpec(
        name="qr_limit_not_reported_21",
        description="Starts the session with the code's maximum time and never reports it.",
        expected_case="TC_C_128_CS",
        expected_check="TC_C_128: the station reports the limit it set",
        station_switch="qr_limit_not_reported",
    ),
    configure=lambda config: replace(
        config, variables={("TxCtrlr", "TxStartPoint"): "Authorized"}
    ),
)
async def tc_c_128_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await ctx.cp.present_qr_payment(max_time=300)
    await ctx.settle(0.4)
    events = [frame.payload or {} for frame in ctx.cp_calls("TransactionEvent")]
    started = next((event for event in events if event.get("eventType") == "Started"), {})
    ctx.check_equal(
        "TC_C_128: the session starts with the maximum time the code carried",
        ((started.get("transactionInfo") or {}).get("transactionLimit") or {}).get("maxTime"),
        300,
    )
    limit_sets = [
        event
        for event in events
        if event.get("triggerReason") == "LimitSet"
    ]
    ctx.check("TC_C_128: the station reports the limit it set", bool(limit_sets), "no LimitSet event was sent")
    if limit_sets:
        ctx.check_equal(
            "TC_C_128: the reported limit is the same maximum time",
            ((limit_sets[-1].get("transactionInfo") or {}).get("transactionLimit") or {}).get("maxTime"),
            300,
        )
    check_station_payloads(ctx, "tc_c_128_cs_21")


def _qr_limit_case(case_id: str, number: int, key: str, value, kwargs: dict, label: str) -> None:
    async def body(ctx: CaseContext) -> None:
        await common.booted(ctx)
        await ctx.cp.present_qr_payment(**kwargs)
        await ctx.settle(0.4)
        events = [frame.payload or {} for frame in ctx.cp_calls("TransactionEvent")]
        started = next((event for event in events if event.get("eventType") == "Started"), {})
        ctx.check_equal(
            f"C{number}: the session starts with the {label} the code carried",
            ((started.get("transactionInfo") or {}).get("transactionLimit") or {}).get(key),
            value,
        )
        limit_sets = [event for event in events if event.get("triggerReason") == "LimitSet"]
        ctx.check(f"C{number}: the station reports the limit it set", bool(limit_sets), "no LimitSet event was sent")
        if limit_sets:
            ctx.check_equal(
                f"C{number}: the reported limit is the same {label}",
                ((limit_sets[-1].get("transactionInfo") or {}).get("transactionLimit") or {}).get(key),
                value,
            )
        check_station_payloads(ctx, "body")

    case21(
        id=case_id,
        block=BLOCK,
        title=f"Ad hoc payment - QR code with a maximum {label}",
        purpose=(
            f"A QR code that carries a maximum {label} for the session gives the transaction that limit, and "
            "the station reports it to the CSMS."
        ),
        requirements="C10.FR.02",
        preconditions=f"the station supports QR codes with a maximum {label}",
        assertions=(
            f"the session starts with the {label} the code carried",
            "the station reports the limit it set",
            f"the reported limit is the same {label}",
        ),
        fault=FaultSpec(
            name=f"qr_limit_not_reported_{number}_21",
            description="Starts the session with the code's limit and never reports it.",
            expected_case=case_id,
            expected_check=f"C{number}: the station reports the limit it set",
            station_switch="qr_limit_not_reported",
        ),
        configure=lambda config: replace(
            config, variables={("TxCtrlr", "TxStartPoint"): "Authorized"}
        ),
    )(body)


_qr_limit_case("TC_C_129_CS", 129, "maxCost", 50.0, {"max_cost": 50.0}, "cost")
_qr_limit_case("TC_C_130_CS", 130, "maxEnergy", 20000, {"max_energy": 20000}, "energy")
