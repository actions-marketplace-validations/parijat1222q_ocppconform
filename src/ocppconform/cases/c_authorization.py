"""Part 6 block C - Authorization (charge-point side).

The cases here turn on one question: what a station does with an idToken
status.  A refused token starts nothing, a cached token may start without the
CSMS, a group idToken may stop a session its own token did not start, a master
pass may stop everything, and an offline transaction that the CSMS later calls
invalid has to be deauthorized rather than left running.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import replace

from ..authstore import AuthEntry
from ..case import CaseAborted, CaseContext, case
from ..faults import FaultSpec
from . import _common as common

BLOCK = "C"
DOC = "Part 6 (2023-06-30)"
INVALID = "BAD00000000000"
OTHER_VALID = "04FFFFFFFFFFFF"
GROUP_ID = "GRP-0001"
MASTER_PASS = "MASTER-PASS-01"


def _tx(ctx: CaseContext, since: int = 0) -> list[dict]:
    return [f.payload or {} for f in ctx.cp_calls("TransactionEvent")][since:]


def _authorize_calls(ctx: CaseContext) -> list[dict]:
    """The AuthorizeRequests this case's own step caused.

    Priming the cache asks once, and that ask is part of setting the case up rather than part
    of what it asserts. The frames the priming caused are marked when it finishes, so a case
    that says "no AuthorizeRequest is sent" is talking about its own step and not about the
    setup - the same rule as the case window itself, one layer in.
    """
    mark = getattr(ctx.cp, "primed_at_index", -1)
    return [f.payload or {} for f in ctx.cp_calls("Authorize") if f.index > mark]


async def _seed_cache(
    ctx: CaseContext, token: str, status: str, *, group_id: str | None = None, expiry: str | None = None
) -> None:
    """Memory state IdTokenCached: the token is in the station's cache."""
    if not getattr(ctx.cp, "external", False):
        ctx.cp.auth.cache.enabled = True
        ctx.cp.auth.cache.store(AuthEntry(id_token=token, status=status, group_id_token=group_id, expiry=expiry))
        return
    await _prime_cache(ctx, token, status, group_id=group_id, expiry=expiry)


async def _prime_cache(
    ctx: CaseContext, token: str, status: str, *, group_id: str | None = None, expiry: str | None = None
) -> None:
    """Put a token in a station's cache the way a CSMS can: answer it once.

    A CSMS cannot write a station's cache. What it can do is what fills that cache in normal
    operation - the station asks Authorize, the CSMS answers with an idTokenInfo, and the
    station keeps that answer while AuthCacheCtrlr.Enabled is true. So the entry is primed by
    presenting the token once and ending the session that started, which leaves the cache
    holding what the case asked for and the connector where the case found it.

    The expectation is the idTokenInfo the CSMS answered with, which is the CSMS's own record.
    The observation is whether a later presentation asks again. Nothing here reads the cache.

    A station that refuses the configuration the case needs is failed, not skipped: the case
    would otherwise be testing a station that is not in the state it is about.
    """
    cache_variables = (("AuthCacheCtrlr", "Enabled"), ("AuthCtrlr", "LocalPreAuthorize"))
    # Read what the case's own configuration put there, so it can be put back: C_36 is about
    # LocalPreAuthorize being false, and the priming needs it true to fill the cache at all.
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
    if group_id:
        info["groupIdToken"] = {"idToken": group_id, "type": ctx.cp.cfg.id_token_type}
    if expiry:
        info["cacheExpiryDateTime"] = expiry
    # Both answers carry the same idTokenInfo: the station caches from the TransactionEvent
    # response as well as the Authorize one, and an answer without the expiry would overwrite
    # the entry with one that never expires. They are taken back once the priming's own
    # transaction has been answered, because a case that changes the token's status - C_12 seeds
    # it Invalid and then expects Accepted - would otherwise have its own transaction answered
    # with the priming's status, which the station acts on by ending it as Deauthorized.
    session = ctx.csms._session()
    previous_authorize = session.defaults.get("Authorize")
    previous_transaction = session.defaults.get("TransactionEvent")
    ctx.csms.set_default("Authorize", {"idTokenInfo": info})
    ctx.csms.set_default("TransactionEvent", {"idTokenInfo": info})
    before = len(_authorize_calls(ctx))
    transactions = len(ctx.cp_calls("TransactionEvent"))
    await ctx.cp.present_token(token)
    await ctx.wait_until(lambda: len(_authorize_calls(ctx)) > before, timeout=5.0)
    await ctx.settle(0.3)
    # The priming presented a token, so a session may have started: end it, and leave the
    # connector where the case expects to find it.
    if len(ctx.cp_calls("TransactionEvent")) > transactions:
        # Only when the priming actually started a session: an unplug that arrives after the
        # case has started its own ends the case's transaction, which is what a token the cache
        # refuses produces when the priming unplugs anyway.
        await ctx.cp.unplug()
        await ctx.wait_until(
            lambda: (ctx.cp.connector_states().get((ctx.cp.cfg.evse_id, ctx.cp.cfg.connector_id)) or "")
            != "Occupied",
            timeout=5.0,
        )
    # The Authorize answer is taken back only once every frame the priming caused has been
    # answered: a restore that lands while the station is still acting on the answer leaves it
    # with the wrong entry.
    await ctx.settle(0.8)
    if previous_authorize is None:
        session.defaults.pop("Authorize", None)
        ctx.csms.global_defaults.pop("Authorize", None)
    else:
        ctx.csms.set_default("Authorize", previous_authorize)

    # The TransactionEvent answer stays, for this token only. The station presents the token it
    # has cached when the cable goes in, and the suite's fallback answer to a TransactionEvent
    # carries no expiry - so a token the case primed with an expiry in the past came back with
    # none, and the next presentation was served from the cache (measured on C_11: the entry
    # went from 2020-01-01 to no expiry). Any other token gets what the CSMS would have answered
    # without the priming. A case that changes this token's status sets its own answer, which
    # replaces this one.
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

    # The cache settings are the case's, not the priming's: put back what was read before the
    # priming changed them. A station that would not say what it had keeps the priming's value,
    # which is what the case needs to be in the state it is about.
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
    ctx.cp.primed_at_index = max((frame.index for frame in ctx.cp_calls("Authorize")), default=-1)


def _cache_config(config):
    return replace(
        config,
        variables={
            ("AuthCacheCtrlr", "Enabled"): "true",
            ("AuthCtrlr", "LocalPreAuthorize"): "true",
        },
    )


async def _refused_token(ctx: CaseContext, token: str, status: str, label: str) -> None:
    """Present a token the CSMS answers with a non-Accepted status.

    The presentation itself is the reusable Authorized state, with the status the case expects:
    the idToken value, its type and the refusal are the state's checks, so the case does not
    keep a private copy of part of them. What stays here is what the state cannot say - that no
    transaction follows a refused authorization.
    """
    ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": status}})
    await common.ev_connected_pre_session(ctx)
    before = len(ctx.cp_calls("TransactionEvent"))
    await common.authorized(ctx, token=token, expect_status=status)
    await ctx.settle(0.4)
    ctx.check_equal(
        f"{label}: no TransactionEventRequest follows the refused authorization",
        len(ctx.cp_calls("TransactionEvent")),
        before,
    )


def _auth_case(case_id, table, title, purpose, requirements, assertions, fault, *, configure=None, preconditions="", notes=""):
    """Decorator shorthand: every authorization case has the same shape."""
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


@_auth_case(
    "TC_C_02_CS", "Table 56", "Local start transaction - Authorization Invalid/Unknown",
    "An invalid idToken starts nothing.", "C01.FR.02, C06.FR.02",
    ("the AuthorizeRequest carries the presented idToken", "no TransactionEventRequest follows the refused authorization"),
    FaultSpec(
        name="authorize_accepts_invalid",
        description="Starts a transaction after AuthorizeResponse returned status Invalid.",
        expected_case="TC_C_02_CS",
        expected_check="no TransactionEventRequest follows the refused authorization",
    ),
    preconditions="EVConnectedPreSession",
)
async def tc_c_02_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _refused_token(ctx, INVALID, "Invalid", "C02")


@_auth_case(
    "TC_C_05_CS", "Table 57", "Local start transaction - Authorization invalid - Cable lock",
    "An invalid idToken with a locked cable starts nothing.", "C01.FR.02, C06.FR.02",
    ("the AuthorizeRequest carries the presented idToken", "no TransactionEventRequest follows the refused authorization"),
    FaultSpec(
        name="authorize_accepts_invalid_with_cable_lock",
        description="Accepts an invalid idToken on a station whose cable lock holds the EV off until it is authorized.",
        expected_case="TC_C_05_CS",
        expected_check="no TransactionEventRequest follows the refused authorization",
    ),
)
async def tc_c_05_cs(ctx: CaseContext) -> None:
    # Table 57's station has a cable lock, so the EV cannot be connected before the
    # authorization: the token is presented with nothing plugged in, which is what makes
    # this a different case from TC_C_06_CS and not the same body under another name.
    await common.booted(ctx)
    ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": "Invalid"}})
    before = len(ctx.cp_calls("TransactionEvent"))
    statuses_before = len(ctx.cp_calls("StatusNotification"))
    result = await ctx.cp.present_token(INVALID)
    ctx.check_equal("C05: the CSMS answered Invalid", result, "Invalid")
    calls = _authorize_calls(ctx)
    ctx.check(
        "C05: an AuthorizeRequest carries the presented idToken",
        bool(calls) and (calls[-1].get("idToken") or {}).get("idToken") == INVALID,
        f"AuthorizeRequest={calls[-1] if calls else None}",
    )
    await ctx.settle(0.4)
    ctx.check_equal(
        "C05: no TransactionEventRequest follows the refused authorization",
        len(ctx.cp_calls("TransactionEvent")),
        before,
    )
    statuses = [
        (frame.payload or {}).get("connectorStatus")
        for frame in ctx.cp_calls("StatusNotification")[statuses_before:]
    ]
    ctx.check(
        "C05: the connector is not reported Occupied, the cable lock kept the EV off it",
        "Occupied" not in statuses,
        f"statuses after the token={statuses}",
    )


@_auth_case(
    "TC_C_06_CS", "Table 59", "Local start transaction - Authorization Blocked",
    "A blocked idToken starts nothing.", "C01.FR.02",
    ("the AuthorizeRequest carries the blocked idToken", "no TransactionEventRequest follows the refused authorization"),
    FaultSpec(
        name="authorize_accepts_blocked",
        description="Starts a transaction after AuthorizeResponse returned status Blocked.",
        expected_case="TC_C_06_CS",
        expected_check="no TransactionEventRequest follows the refused authorization",
    ),
    preconditions="EVConnectedPreSession",
)
async def tc_c_06_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _refused_token(ctx, INVALID, "Blocked", "C06")


@_auth_case(
    "TC_C_07_CS", "Table 60", "Local start transaction - Authorization Expired",
    "An expired idToken starts nothing.", "C01.FR.02",
    ("the AuthorizeRequest carries the expired idToken", "no TransactionEventRequest follows the refused authorization"),
    FaultSpec(
        name="authorize_accepts_expired",
        description="Starts a transaction after AuthorizeResponse returned status Expired.",
        expected_case="TC_C_07_CS",
        expected_check="no TransactionEventRequest follows the refused authorization",
    ),
    preconditions="EVConnectedPreSession",
)
async def tc_c_07_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _refused_token(ctx, INVALID, "Expired", "C07")


@_auth_case(
    "TC_C_56_CS", "Table 88", "Local start transaction - Authorization Unknown",
    "An unknown idToken starts nothing.", "C01.FR.02",
    ("the AuthorizeRequest carries the unknown idToken", "no TransactionEventRequest follows the refused authorization"),
    FaultSpec(
        name="authorize_accepts_unknown",
        description="Starts a transaction after AuthorizeResponse returned status Unknown.",
        expected_case="TC_C_56_CS",
        expected_check="no TransactionEventRequest follows the refused authorization",
    ),
    preconditions="EVConnectedPreSession",
)
async def tc_c_56_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _refused_token(ctx, INVALID, "Unknown", "C56")


@_auth_case(
    "TC_C_04_CS", "Table 58", "Local Stop Transaction - Different idToken",
    "A different valid idToken does not stop someone else's transaction.", "N/a",
    ("the different idToken is authorized", "the running transaction is not stopped by it"),
    FaultSpec(
        name="stop_on_any_token",
        description="Stops the running transaction when any accepted idToken is presented.",
        expected_case="TC_C_04_CS",
        expected_check="the running transaction is not stopped by it",
    ),
    preconditions="EnergyTransferStarted",
)
async def tc_c_04_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": "Accepted"}})
    await common.energy_transfer_started(ctx)
    before = len(ctx.cp_calls("TransactionEvent"))
    status = await ctx.cp.present_token(OTHER_VALID)
    ctx.check_equal("the different idToken is authorized", status, "Accepted")
    await ctx.settle(0.4)
    new_events = _tx(ctx, before)
    stopped = [event for event in new_events if event.get("triggerReason") in ("StopAuthorized", "Deauthorized")]
    ctx.check(
        "the running transaction is not stopped by it",
        not stopped and ctx.cp.transaction is not None,
        f"events after the second token={[e.get('triggerReason') for e in new_events]}",
    )
    if ctx.part6_edition >= 4:
        # Edition 4 withdraws Edition 3's prohibition on the AuthorizeRequest (step 1 is exactly
        # that), narrows it to a TransactionEventRequest carrying an idToken, and adds the post
        # scenario check that no Ended event has been sent.
        ctx.check(
            "C04: no TransactionEventRequest after the second token carries an idToken",
            not [event for event in new_events if event.get("idToken")],
            f"events={[(e.get('triggerReason'), (e.get('idToken') or {}).get('idToken')) for e in new_events]}",
        )
        ctx.check(
            "C04: the station has not sent a TransactionEventRequest with eventType Ended",
            not [event for event in _tx(ctx) if event.get("eventType") == "Ended"],
            f"eventTypes={[e.get('eventType') for e in _tx(ctx)]}",
        )


# ---------------------------------------------------------------------------
# Authorization cache
# ---------------------------------------------------------------------------
@_auth_case(
    "TC_C_08_CS", "Table 61", "Authorization through authorization cache - Accepted",
    "A token in the cache is accepted without asking the CSMS.", "C12.FR.02, C12.FR.04",
    ("no AuthorizeRequest is sent for a cached token", "a TransactionEventRequest starts the transaction", "energy transfer starts"),
    FaultSpec(
        name="cache_ignored",
        description="Asks the CSMS for a token that is already in the authorization cache.",
        expected_case="TC_C_08_CS",
        expected_check="no AuthorizeRequest is sent for a cached token",
    ),
    configure=_cache_config,
    preconditions="IdTokenCached, EVConnectedPreSession",
)
async def tc_c_08_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _seed_cache(ctx, ctx.cp.cfg.valid_id_token, "Accepted")
    await common.ev_connected_pre_session(ctx)
    status = await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    ctx.check_equal("the cached token is accepted", status, "Accepted")
    ctx.check(
        "no AuthorizeRequest is sent for a cached token",
        not _authorize_calls(ctx),
        f"AuthorizeRequests={_authorize_calls(ctx)}",
    )
    ctx.check(
        "a TransactionEventRequest starts the transaction",
        any(event.get("triggerReason") == "Authorized" for event in _tx(ctx)),
        f"triggerReasons={[e.get('triggerReason') for e in _tx(ctx)]}",
    )
    await ctx.cp.start_energy_transfer()
    ctx.check("energy transfer starts", (ctx.cp.transaction or None) is not None and ctx.cp.transaction.charging_state == "Charging", "no charging state")


@_auth_case(
    "TC_C_09_CS", "Table 62", "Authorization through authorization cache - Invalid & Not Accepted",
    "A cached invalid token is still refused by the CSMS and starts nothing.", "C12.FR.05, C10.FR.03",
    ("an AuthorizeRequest is sent for the cached invalid token", "no TransactionEventRequest follows"),
    FaultSpec(
        name="cache_skips_authorize_for_invalid",
        description="Accepts a cached Invalid token locally without asking the CSMS.",
        expected_case="TC_C_09_CS",
        expected_check="Authorized: AuthorizeRequest carries the configured idToken",
    ),
    configure=_cache_config,
    preconditions="IdTokenCached (invalid), EVConnectedPreSession",
)
async def tc_c_09_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _seed_cache(ctx, INVALID, "Invalid")
    await _refused_token(ctx, INVALID, "Invalid", "C09")


@_auth_case(
    "TC_C_10_CS", "Table 63", "Authorization through authorization cache - Blocked",
    "A cached blocked token is refused and starts nothing.", "C12.FR.05, C10.FR.03",
    ("an AuthorizeRequest is sent for the cached blocked token", "no TransactionEventRequest follows"),
    FaultSpec(
        name="cache_skips_authorize_for_blocked",
        description="Accepts a cached Blocked token locally without asking the CSMS.",
        expected_case="TC_C_10_CS",
        expected_check="Authorized: AuthorizeRequest carries the configured idToken",
    ),
    configure=_cache_config,
    preconditions="IdTokenCached (blocked), EVConnectedPreSession",
)
async def tc_c_10_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _seed_cache(ctx, INVALID, "Blocked")
    await _refused_token(ctx, INVALID, "Blocked", "C10")


@_auth_case(
    "TC_C_11_CS", "Table 64", "Authorization through authorization cache - Expired",
    "A cache entry past its expiry is not used.", "C12.FR.05, C10.FR.03",
    ("an AuthorizeRequest is sent for the expired cache entry",),
    FaultSpec(
        name="cache_serves_expired_entry",
        description="Uses an authorization cache entry whose expiry has passed.",
        expected_case="TC_C_11_CS",
        expected_check="Authorized: AuthorizeRequest carries the configured idToken",
    ),
    configure=_cache_config,
    preconditions="IdTokenCached (expired), EVConnectedPreSession",
)
async def tc_c_11_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _seed_cache(ctx, ctx.cp.cfg.valid_id_token, "Accepted", expiry="2020-01-01T00:00:00Z")
    await common.ev_connected_pre_session(ctx)
    # An expired entry must not be served from the cache, so the presentation asks the CSMS:
    # the state asserts the request is there, which is the check this case is about.
    await common.authorized(ctx)


@_auth_case(
    "TC_C_12_CS", "Table 65", "Authorization through authorization cache - Invalid & Accepted",
    "A cached invalid token the CSMS now accepts starts the transaction.", "C12.FR.05, C10.FR.03",
    ("the CSMS accepts the token", "the transaction starts"),
    FaultSpec(
        name="csms_accepted_ignored",
        description="Keeps refusing a token the CSMS has just accepted because the cache says Invalid.",
        expected_case="TC_C_12_CS",
        expected_check="the transaction starts",
    ),
    configure=_cache_config,
    preconditions="IdTokenCached (invalid), EVConnectedPreSession",
)
async def tc_c_12_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _seed_cache(ctx, INVALID, "Invalid")
    await common.ev_connected_pre_session(ctx)
    ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": "Accepted"}})
    # The CSMS has changed its mind about this token, so both answers say so: one that accepted
    # the Authorize and then refused the transaction would be refusing its own answer.
    ctx.csms.set_default("TransactionEvent", {"idTokenInfo": {"status": "Accepted"}})
    events_before = len(ctx.cp_calls("TransactionEvent"))
    # The cache holds an invalid entry and the CSMS accepts the token: the presentation must ask
    # and be accepted, which is the state's check, so the inline status assertion is gone.
    await common.authorized(ctx, token=INVALID, expect_status="Accepted")
    await ctx.settle(0.4)
    events = _tx(ctx, events_before)
    started = [event for event in events if event.get("eventType") == "Started"]
    refused = [event for event in events if event.get("triggerReason") in ("Deauthorized", "StopAuthorized")]
    # A station whose TxStartPoint already started the transaction at the cable does not
    # send a second Started; the question then is whether the transaction is still running.
    before = _tx(ctx)[:events_before]
    running_before = sum(1 for e in before if e.get("eventType") == "Started") > sum(
        1 for e in before if e.get("eventType") == "Ended"
    )
    ctx.check(
        "the transaction starts",
        not refused and (bool(started) or running_before),
        f"events after the token={[(e.get('eventType'), e.get('triggerReason')) for e in events]}, "
        f"a transaction was already running={running_before}",
    )


@_auth_case(
    "TC_C_13_CS", "Table 66", "Authorization through authorization cache - Accepted but cable not connected yet",
    "A cached token is accepted before the cable is in, and the transaction waits for it.", "C12.FR.02, C12.FR.04",
    ("a TransactionEventRequest with triggerReason Authorized is sent", "the transaction starts before the cable is plugged"),
    FaultSpec(
        name="no_event_before_cable",
        description="Waits for the cable before it reports the authorization event.",
        expected_case="TC_C_13_CS",
        expected_check="a TransactionEventRequest with triggerReason Authorized is sent",
    ),
    configure=_cache_config,
)
async def tc_c_13_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _seed_cache(ctx, ctx.cp.cfg.valid_id_token, "Accepted")
    # The presentation is the reusable state, with the eventTypes Edition 3 asks of it here.
    await common.authorized(ctx, expect_authorize=False, expect_event_types=("Started", "Updated"))
    events = _tx(ctx)
    ctx.check(
        "a TransactionEventRequest with triggerReason Authorized is sent",
        any(event.get("triggerReason") == "Authorized" for event in events),
        f"triggerReasons={[e.get('triggerReason') for e in events]}",
    )
    # On the wire, not in the station's own bookkeeping: ctx.cp.transaction is the reference
    # station's object, which an external station does not have, so reading it made the case
    # error there instead of running. A started transaction is one whose event carries a
    # transactionId.
    ctx.check(
        "the transaction starts before the cable is plugged",
        any((event.get("transactionInfo") or {}).get("transactionId") for event in events),
        f"transactionIds={[(e.get('transactionInfo') or {}).get('transactionId') for e in events]}",
    )


@_auth_case(
    "TC_C_57_CS", "Table 71", "Authorization through authorization cache - AuthCacheDisablePostAuthorize",
    "With DisablePostAuthorize a cached invalid token is refused without asking the CSMS.", "C12.FR.05, C10.FR.03",
    ("no AuthorizeRequest is sent", "the authorization is refused"),
    FaultSpec(
        name="post_authorize_disable_ignored",
        description="Still asks the CSMS about a cached invalid token when DisablePostAuthorize is true.",
        expected_case="TC_C_57_CS",
        expected_check="no AuthorizeRequest is sent",
    ),
    configure=lambda config: replace(
        config,
        variables={
            ("AuthCacheCtrlr", "Enabled"): "true",
            ("AuthCtrlr", "LocalPreAuthorize"): "true",
            ("AuthCacheCtrlr", "DisablePostAuthorize"): "true",
        },
    ),
    preconditions="IdTokenCached (invalid), EVConnectedPreSession",
)
async def tc_c_57_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _seed_cache(ctx, INVALID, "Invalid")
    await common.ev_connected_pre_session(ctx)
    status = await ctx.cp.present_token(INVALID)
    ctx.check("no AuthorizeRequest is sent", not _authorize_calls(ctx), f"AuthorizeRequests={len(_authorize_calls(ctx))}")
    ctx.check_in("the authorization is refused", status, ("Invalid", "Blocked", "Expired"))
    if ctx.part6_edition >= 4:
        # Edition 4 adds the remote-start scenario (steps 1-2) and its post scenario validation
        # that the station does not start charging (step 5). Its prerequisite also requires an
        # authorization cache and a local or remote start option, which this station has; there
        # is no separate switch for either, so nothing extra can be checked for that.
        response = await ctx.send(
            "RequestStartTransaction",
            {"idToken": {"idToken": INVALID, "type": "ISO14443"}, "remoteStartId": 57, "evseId": ctx.cp.cfg.evse_id},
        )
        await ctx.settle(0.4)
        ctx.check_in("C57: the remote start with the cached invalid idToken is refused", response.get("status"), ("Rejected", "Occupied"))
        ctx.check(
            "C57: the remote start sends no AuthorizeRequest",
            not _authorize_calls(ctx),
            f"AuthorizeRequests={len(_authorize_calls(ctx))}",
        )
        ctx.check(
            "C57: the station does not start charging",
            not ctx.cp.transactions,
            f"running transactions={list(ctx.cp.transactions)}",
        )


@_auth_case(
    "TC_C_32_CS", "Table 72", "Store Authorization Data in the Authorization Cache - Persistent over reboot",
    "A cache entry survives a reboot and still authorizes locally.", "C10.FR.02",
    ("the cached token authorizes after a reboot", "no AuthorizeRequest is sent"),
    FaultSpec(
        name="cache_lost_on_reboot",
        description="Forgets the authorization cache when it reboots.",
        expected_case="TC_C_32_CS",
        expected_check="Authorized: no AuthorizeRequest is sent for the idToken",
    ),
    configure=_cache_config,
)
async def tc_c_32_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _seed_cache(ctx, ctx.cp.cfg.valid_id_token, "Accepted")
    await ctx.send("Reset", {"type": "Immediate"})
    await ctx.settle(1.0)
    ctx.check_equal("the station is booted again", ctx.cp.registration_status, "Accepted")
    await common.authorized(ctx, expect_authorize=False)
    ctx.check(
        "the cached token authorizes after a reboot",
        any(event.get("triggerReason") == "Authorized" for event in _tx(ctx)),
        f"triggerReasons={[e.get('triggerReason') for e in _tx(ctx)]}",
    )


@_auth_case(
    "TC_C_33_CS", "Table 73", "Store Authorization Data in the Authorization Cache - Update on AuthorizeResponse",
    "An accepted AuthorizeResponse fills the cache, so the next presentation is local.", "C10.FR.04, C12.FR.06",
    ("the first presentation asks the CSMS", "the second presentation does not"),
    FaultSpec(
        name="cache_not_updated_from_authorize",
        description="Does not store an accepted token in the authorization cache.",
        expected_case="TC_C_33_CS",
        expected_check="the second presentation does not",
    ),
    configure=_cache_config,
    notes=(
        "Edition 4 does not mention this case's subject - updating the cache from an "
        "AuthorizeResponse - anywhere in its text, and the case is not listed among the ones it "
        "drops. The assertion stays: the behaviour is Edition 3's, the requirement C11.FR.01 is "
        "still in Edition 4, and removing the check because the sentence is missing would delete "
        "a real conformance requirement on the strength of an editorial gap. Recorded as an "
        "errata candidate, next to TC_F_04_CS."
    ),
)
async def tc_c_33_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    ctx.csms.set_default("TransactionEvent", {})
    await common.ev_connected_pre_session(ctx)
    await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    ctx.check("the first presentation asks the CSMS", len(_authorize_calls(ctx)) == 1, f"{len(_authorize_calls(ctx))} AuthorizeRequest(s)")
    await ctx.cp.stop_local()
    await ctx.cp.unplug()
    await ctx.settle(0.2)
    await ctx.cp.plug_in()
    await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    ctx.check(
        "the second presentation does not",
        len(_authorize_calls(ctx)) == 1,
        f"{len(_authorize_calls(ctx))} AuthorizeRequest(s) after the second presentation",
    )


@_auth_case(
    "TC_C_34_CS", "Table 74", "Store Authorization Data in the Authorization Cache - Update on TransactionResponse",
    "A TransactionEventResponse that rejects the token updates the cache.", "C10.FR.05, C12.FR.06",
    ("the first presentation starts from the cache", "after the CSMS rejects it, the next presentation asks the CSMS"),
    FaultSpec(
        name="cache_not_updated_from_tx_response",
        description="Ignores the idTokenInfo.status of a TransactionEventResponse when updating the cache.",
        expected_case="TC_C_34_CS",
        expected_check="after the CSMS rejects it, the next presentation asks the CSMS",
    ),
    configure=_cache_config,
    preconditions="IdTokenCached, EVConnectedPreSession",
)
async def tc_c_34_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _seed_cache(ctx, ctx.cp.cfg.valid_id_token, "Accepted")
    await common.ev_connected_pre_session(ctx)
    if ctx.part6_edition >= 4:
        # Edition 4's step 2 executes Reusable State Deauthorized, with the configuration that
        # makes the invalid token end the transaction instead of leaving it running.
        ctx.cp.device_model.set_value("TxCtrlr", "StopTxOnInvalidId", "true")
        ctx.cp.device_model.set_value("TxCtrlr", "MaxEnergyOnInvalidId", "0")
    ctx.csms.set_default("TransactionEvent", {"idTokenInfo": {"status": "Invalid"}})
    await common.authorized(ctx, expect_authorize=False)
    if ctx.part6_edition >= 4:
        # The CSMS's Invalid on the cached token ends the transaction, and the ending event says
        # Deauthorized rather than a local stop.
        await common.wait_until(
            lambda: any(
                event.get("eventType") == "Ended" and event.get("triggerReason") == "Deauthorized"
                for event in _tx(ctx)
            ),
            5.0,
        )
        ctx.check(
            "C34: the invalid token ends the transaction with triggerReason Deauthorized",
            any(
                event.get("eventType") == "Ended" and event.get("triggerReason") == "Deauthorized"
                for event in _tx(ctx)
            ),
            f"events={[(e.get('eventType'), e.get('triggerReason')) for e in _tx(ctx)]}",
        )
    await ctx.cp.stop_local()
    await ctx.cp.unplug()
    await ctx.cp.plug_in()
    # The second presentation must ask: the first one showed the cache was used, so an
    # AuthorizeRequest here is the station having given up on the entry the CSMS refused.
    before_authorize = len(_authorize_calls(ctx))
    await common.authorized(ctx)
    ctx.check(
        "after the CSMS rejects it, the next presentation asks the CSMS",
        len(_authorize_calls(ctx)) > before_authorize,
        f"{len(_authorize_calls(ctx)) - before_authorize} AuthorizeRequest(s) on the second presentation",
    )


@_auth_case(
    "TC_C_36_CS", "Table 75", "Store Authorization Data in the Authorization Cache - LocalPreAuthorize = false",
    "With LocalPreAuthorize false the cache is not consulted before the CSMS.", "C10.FR.11",
    ("an AuthorizeRequest is sent for a cached token",),
    FaultSpec(
        name="preauthorize_ignored",
        description="Consults the authorization cache even though LocalPreAuthorize is false.",
        expected_case="TC_C_36_CS",
        expected_check="Authorized: AuthorizeRequest carries the configured idToken",
    ),
    configure=lambda config: replace(
        config,
        variables={("AuthCacheCtrlr", "Enabled"): "true", ("AuthCtrlr", "LocalPreAuthorize"): "false"},
    ),
    preconditions="IdTokenCached",
)
async def tc_c_36_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _seed_cache(ctx, ctx.cp.cfg.valid_id_token, "Accepted")
    await common.ev_connected_pre_session(ctx)
    # The cache was cleared, so the presentation must ask the CSMS: that is the state's own
    # check, and the inline copy is gone with it.
    await common.authorized(ctx)


@_auth_case(
    "TC_C_37_CS", "Table 76", "Clear Authorization Data in Authorization Cache - Accepted",
    "ClearCache empties the cache, so the next presentation asks the CSMS.", "C11.FR.01, C11.FR.02, C11.FR.03",
    ("ClearCacheResponse status is Accepted", "the next presentation sends an AuthorizeRequest"),
    FaultSpec(
        name="clear_cache_keeps_entries",
        description="Answers ClearCache Accepted but keeps the cache entries.",
        expected_case="TC_C_37_CS",
        expected_check="the next presentation sends an AuthorizeRequest",
    ),
    configure=_cache_config,
    preconditions="IdTokenCached",
)
async def tc_c_37_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _seed_cache(ctx, ctx.cp.cfg.valid_id_token, "Accepted")
    # The cable goes in before the cache is cleared. A station starts its transaction with the
    # token it holds and the CSMS's answer to that TransactionEvent is one it caches again, so a
    # ClearCache sent before the plug would be undone by the plug and the case would be measuring
    # that instead of the clear.
    await common.ev_connected_pre_session(ctx)
    response = await ctx.send("ClearCache", {})
    ctx.check_equal("ClearCacheResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    ctx.check(
        "the next presentation sends an AuthorizeRequest",
        bool(_authorize_calls(ctx)),
        "the cache survived ClearCache",
    )


@_auth_case(
    "TC_C_38_CS", "Table 77", "Clear Authorization Data in Authorization Cache - Rejected",
    "ClearCache is refused when caching is disabled.", "C11.FR.01, C11.FR.02, C11.FR.04",
    ("ClearCacheResponse status is Rejected",),
    FaultSpec(
        name="clear_cache_accepted_when_disabled",
        description="Accepts ClearCache although the authorization cache is disabled.",
        expected_case="TC_C_38_CS",
        expected_check="ClearCacheResponse status is Rejected",
    ),
    configure=lambda config: replace(config, variables={("AuthCacheCtrlr", "Enabled"): "false"}),
)
async def tc_c_38_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await ctx.send("ClearCache", {})
    ctx.check_equal("ClearCacheResponse status is Rejected", response.get("status"), "Rejected")


# ---------------------------------------------------------------------------
# Group idToken and master pass
# ---------------------------------------------------------------------------
async def _group_stop(ctx: CaseContext, *, cached: bool, label: str) -> None:
    """A second token in the same group stops the session."""
    if cached:
        await _seed_cache(ctx, ctx.cp.cfg.valid_id_token, "Accepted", group_id=GROUP_ID)
        await _seed_cache(ctx, OTHER_VALID, "Accepted", group_id=GROUP_ID)
        await common.ev_connected_pre_session(ctx)
        await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    else:
        ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": "Accepted", "groupIdToken": {"idToken": GROUP_ID, "type": "ISO14443"}}})
        await common.ev_connected_pre_session(ctx)
        await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
        ctx.check(
            f"{label}: the AuthorizeRequest carries the first idToken",
            (ctx.cp_calls("Authorize")[-1].payload or {}).get("idToken", {}).get("idToken") == ctx.cp.cfg.valid_id_token
            if ctx.cp_calls("Authorize")
            else False,
            "no AuthorizeRequest",
        )
    await ctx.cp.start_energy_transfer()
    before = len(ctx.cp_calls("TransactionEvent"))
    await ctx.cp.present_token(OTHER_VALID)
    events = _tx(ctx, before)
    ctx.check(
        f"{label}: the second token in the group stops the transaction",
        any(event.get("triggerReason") == "StopAuthorized" for event in events),
        f"events={[e.get('triggerReason') for e in events]}",
    )


@_auth_case(
    "TC_C_39_CS", "Table 78", "Authorization by GroupId - Success",
    "A second idToken in the same group may stop the session.", "C09.FR.02, C09.FR.03, C09.FR.05",
    ("the first token starts the transaction", "the second token in the group stops it"),
    FaultSpec(
        name="group_id_ignored",
        description="Ignores the groupIdToken of an AuthorizeResponse, so a group token cannot stop the session.",
        expected_case="TC_C_39_CS",
        expected_check="the second token in the group stops the transaction",
    ),
    preconditions="EVConnectedPreSession",
)
async def tc_c_39_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _group_stop(ctx, cached=False, label="C39")
    ctx.check("the first token starts the transaction", ctx.cp.transaction_history, "no transaction was started")


@_auth_case(
    "TC_C_41_CS", "Table 79", "Authorization by GroupId - Success with Authorization Cache",
    "Two cached tokens of one group: the second stops the session.", "C09.FR.02, C09.FR.03, C09.FR.07",
    ("both presentations are served from the cache", "the second token stops the transaction"),
    FaultSpec(
        name="cached_group_id_ignored",
        description="Ignores the group of cached tokens, so a group token cannot stop the session.",
        expected_case="TC_C_41_CS",
        expected_check="the second token in the group stops the transaction",
    ),
    configure=_cache_config,
    preconditions="IdTokenCached for both tokens, EVConnectedPreSession",
)
async def tc_c_41_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _group_stop(ctx, cached=True, label="C41")
    ctx.check("both presentations are served from the cache", not _authorize_calls(ctx), "the station asked the CSMS")


@_auth_case(
    "TC_C_42_CS", "Table 80", "Authorization by GroupId - Not stopped by GroupId",
    "An invalid token in the group does not stop the session.", "C09.FR.11",
    ("the invalid group token is refused", "the transaction keeps running"),
    FaultSpec(
        name="invalid_group_token_stops",
        description="Stops the transaction when an invalid token that carries the same group idToken is presented.",
        expected_case="TC_C_42_CS",
        expected_check="the transaction keeps running",
    ),
    configure=lambda config: replace(config, variables={("TxCtrlr", "StopTxOnInvalidId"): "false"}),
    preconditions="EVConnectedPreSession",
)
async def tc_c_42_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    ctx.csms.set_default(
        "Authorize",
        {"idTokenInfo": {"status": "Accepted", "groupIdToken": {"idToken": GROUP_ID, "type": "ISO14443"}}},
    )
    await common.ev_connected_pre_session(ctx)
    await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    await ctx.cp.start_energy_transfer()
    before = len(ctx.cp_calls("TransactionEvent"))
    ctx.csms.set_default(
        "Authorize",
        {"idTokenInfo": {"status": "Invalid", "groupIdToken": {"idToken": GROUP_ID, "type": "ISO14443"}}},
    )
    status = await ctx.cp.present_token(INVALID)
    ctx.check_equal("the invalid group token is refused", status, "Invalid")
    events = _tx(ctx, before)
    ctx.check(
        "the transaction keeps running",
        ctx.cp.transaction is not None
        and not any(event.get("triggerReason") in ("StopAuthorized", "Deauthorized") for event in events),
        f"events={[e.get('triggerReason') for e in events]}",
    )


@_auth_case(
    "TC_C_44_CS", "Table 81", "Authorization by GroupId - Invalid status with Authorization Cache",
    "A cached invalid token is still refused and does not stop the session.", "C09.FR.02, C09.FR.03, C09.FR.07",
    ("an AuthorizeRequest is sent for the cached invalid token", "the transaction keeps running"),
    FaultSpec(
        name="cached_invalid_group_stops",
        description="Stops the transaction when a cached Invalid token of the same group is presented.",
        expected_case="TC_C_44_CS",
        expected_check="the transaction keeps running",
    ),
    configure=lambda config: replace(
        _cache_config(config), variables={**_cache_config(config).variables, ("TxCtrlr", "StopTxOnInvalidId"): "false"}
    ),
    preconditions="IdTokenCached for both tokens, EVConnectedPreSession",
)
async def tc_c_44_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _seed_cache(ctx, ctx.cp.cfg.valid_id_token, "Accepted", group_id=GROUP_ID)
    await _seed_cache(ctx, INVALID, "Invalid", group_id=GROUP_ID)
    await common.ev_connected_pre_session(ctx)
    await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    await ctx.cp.start_energy_transfer()
    before = len(ctx.cp_calls("TransactionEvent"))
    await ctx.cp.present_token(INVALID)
    ctx.check("an AuthorizeRequest is sent for the cached invalid token", bool(_authorize_calls(ctx)), "the cache was trusted")
    events = _tx(ctx, before)
    ctx.check(
        "the transaction keeps running",
        ctx.cp.transaction is not None
        and not any(event.get("triggerReason") in ("StopAuthorized", "Deauthorized") for event in events),
        f"events={[e.get('triggerReason') for e in events]}",
    )


@_auth_case(
    "TC_C_45_CS", "Table 82", "Authorization by GroupId - Master pass - Not able to start transaction",
    "The master pass authorizes but never starts a transaction.", "C16.FR.03",
    (
        "the station takes the master pass group idToken from the AuthorizeResponse",
        "no transaction starts on the master pass",
    ),
    FaultSpec(
        name="master_pass_starts_transaction",
        description="Starts a transaction when the master pass is presented.",
        expected_case="TC_C_45_CS",
        expected_check="no transaction starts on the master pass",
    ),
    configure=lambda config: replace(
        config,
        master_pass_token=MASTER_PASS,
        variables={
            ("TxCtrlr", "TxStartPoint"): "Authorized",
            ("TxCtrlr", "TxStopPoint"): "Authorized",
        },
    ),
)
async def tc_c_45_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    ctx.csms.set_default(
        "Authorize", {"idTokenInfo": {"status": "Accepted", "groupIdToken": {"idToken": MASTER_PASS, "type": "ISO14443"}}}
    )
    await ctx.cp.present_token(MASTER_PASS)
    ctx.check_equal(
        "C45: the station takes the master pass group idToken from the AuthorizeResponse",
        ctx.cp.group_tokens.get(MASTER_PASS),
        MASTER_PASS,
    )
    await common.ev_connected_pre_session(ctx)
    await ctx.cp.start_energy_transfer()
    await ctx.settle(0.3)
    charging = [
        event
        for event in _tx(ctx)
        if (event.get("transactionInfo") or {}).get("chargingState") == "Charging"
        or event.get("triggerReason") == "ChargingStateChanged"
    ]
    ctx.check("no transaction starts on the master pass", not charging and ctx.cp.transaction is None, f"events={charging}")


async def _master_pass_stops(ctx: CaseContext, *, evse: int | None, label: str) -> None:
    await ctx.cp.master_pass_stop(MASTER_PASS, evse_id=evse)
    await ctx.settle(0.4)
    stopped = [event for event in _tx(ctx) if (event.get("transactionInfo") or {}).get("stoppedReason") == "MasterPass"]
    ctx.check(f"{label}: the stop carries stoppedReason MasterPass", bool(stopped), f"stopped events={len(stopped)}")


@_auth_case(
    "TC_C_47_CS", "Table 84", "Stop Transaction with a Master Pass - All transactions",
    "The master pass stops every transaction.", "C16.FR.01",
    ("every transaction ends with stoppedReason MasterPass", "both EVSEs are free again"),
    FaultSpec(
        name="master_pass_wrong_reason",
        description="Ends a master-pass stop with stoppedReason Local instead of MasterPass.",
        expected_case="TC_C_47_CS",
        expected_check="the stop carries stoppedReason MasterPass",
    ),
    configure=lambda config: replace(
        config,
        connectors=((1, 1), (2, 1)),
        master_pass_token=MASTER_PASS,
        variables={
            # Errata 2026-11 6.2.8's configuration state for the master-pass cases: TxStartPoint
            # should contain Authorized or PowerPathClosed and not ParkingBayOccupancy or
            # EVConnected. Set here rather than left to the station's default.
            ("TxCtrlr", "TxStartPoint"): "Authorized",
            ("TxCtrlr", "TxStopPoint"): "Authorized",
        },
    ),
)
async def tc_c_47_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    for evse in (1, 2):
        await ctx.cp.enter_parking_bay(evse, 1)
        await ctx.cp.plug_in(evse, 1)
        await ctx.cp.present_token(ctx.cp.cfg.valid_id_token, evse, 1)
        await ctx.cp.start_energy_transfer(evse, 1)
    await _master_pass_stops(ctx, evse=None, label="C47")
    if ctx.part6_edition >= 4:
        # Edition 4's step-3 tool validations ask for stoppedReason MasterPass and eventType
        # Ended in the last TransactionEventRequest of each stopped transaction, and for the
        # idToken once per stopped transaction. Its extra prerequisite (authorization methods
        # other than NoAuthorization) cannot be checked separately: this station authorizes
        # with idTokens only, which the first prerequisite already requires.
        last: dict[object, dict] = {}
        for event in _tx(ctx):
            last[(event.get("transactionInfo") or {}).get("transactionId")] = event
        ended = [
            event
            for event in last.values()
            if event.get("eventType") == "Ended"
            and (event.get("transactionInfo") or {}).get("stoppedReason") == "MasterPass"
        ]
        ctx.check(
            "C47: each transaction's last TransactionEventRequest is an Ended MasterPass stop",
            len(ended) == 2,
            f"last events={[(e.get('eventType'), (e.get('transactionInfo') or {}).get('stoppedReason')) for e in last.values()]}",
        )
        ctx.check_equal(
            "C47: each stopped transaction's Ended event carries the master pass idToken once",
            sum(
                1
                for event in _tx(ctx)
                if event.get("eventType") == "Ended"
                and (event.get("idToken") or {}).get("idToken") == MASTER_PASS
            ),
            2,
        )
    ctx.check_equal("every transaction has ended", len(ctx.cp.transactions), 0)
    ctx.check("both EVSEs are free again", not ctx.cp.transactions, f"running transactions={list(ctx.cp.transactions)}")


@_auth_case(
    "TC_C_48_CS", "Table 85", "Stop Transaction with a Master Pass - Specific transaction",
    "The master pass stops only the selected transaction.", "C16.FR.01",
    ("the selected transaction ends with stoppedReason MasterPass", "the other EVSE keeps charging"),
    FaultSpec(
        name="master_pass_stops_all_evse",
        description="Stops every transaction when the master pass was used to stop one.",
        expected_case="TC_C_48_CS",
        expected_check="the other EVSE keeps charging",
    ),
    configure=lambda config: replace(
        config,
        connectors=((1, 1), (2, 1)),
        master_pass_token=MASTER_PASS,
        variables={
            # Errata 2026-11 6.2.8's configuration state for the master-pass cases: TxStartPoint
            # should contain Authorized or PowerPathClosed and not ParkingBayOccupancy or
            # EVConnected. Set here rather than left to the station's default.
            ("TxCtrlr", "TxStartPoint"): "Authorized",
            ("TxCtrlr", "TxStopPoint"): "Authorized",
        },
    ),
)
async def tc_c_48_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    for evse in (1, 2):
        await ctx.cp.enter_parking_bay(evse, 1)
        await ctx.cp.plug_in(evse, 1)
        await ctx.cp.present_token(ctx.cp.cfg.valid_id_token, evse, 1)
        await ctx.cp.start_energy_transfer(evse, 1)
    await _master_pass_stops(ctx, evse=1, label="C48")
    ctx.check(
        "the other EVSE keeps charging",
        (2, 1) in ctx.cp.transactions,
        f"running transactions={list(ctx.cp.transactions)}",
    )


@_auth_case(
    "TC_C_49_CS", "Table 86", "Stop Transaction with a Master Pass - Without UI",
    "Without a UI the master pass stops every transaction.", "C16.FR.02",
    ("every transaction ends with stoppedReason MasterPass",),
    FaultSpec(
        name="master_pass_no_stop",
        description="Answers the master pass but stops nothing.",
        expected_case="TC_C_49_CS",
        expected_check="C49: the stop carries stoppedReason MasterPass",
    ),
    configure=lambda config: replace(
        config,
        connectors=((1, 1), (2, 1)),
        master_pass_token=MASTER_PASS,
        variables={
            # Errata 2026-11 6.2.8's configuration state for the master-pass cases: TxStartPoint
            # should contain Authorized or PowerPathClosed and not ParkingBayOccupancy or
            # EVConnected. Set here rather than left to the station's default.
            ("TxCtrlr", "TxStartPoint"): "Authorized",
            ("TxCtrlr", "TxStopPoint"): "Authorized",
        },
    ),
)
async def tc_c_49_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    for evse in (1, 2):
        await ctx.cp.enter_parking_bay(evse, 1)
        await ctx.cp.plug_in(evse, 1)
        await ctx.cp.present_token(ctx.cp.cfg.valid_id_token, evse, 1)
        await ctx.cp.start_energy_transfer(evse, 1)
    await _master_pass_stops(ctx, evse=None, label="C49")
    # Step 3 of Table 86 sends a TransactionEventRequest for EVSE 1 and 2, each with
    # stoppedReason MasterPass: the master pass stops every transaction, not one of them.
    stopped = [
        event
        for event in _tx(ctx)
        if (event.get("transactionInfo") or {}).get("stoppedReason") == "MasterPass"
    ]
    stopped_evses = {(event.get("evse") or {}).get("id") for event in stopped}
    ctx.check(
        "C49: every transaction ends with stoppedReason MasterPass",
        {1, 2} <= stopped_evses,
        f"EVSEs with a MasterPass stop={sorted(e for e in stopped_evses if e is not None)}, "
        f"events={[(e.get('evse'), (e.get('transactionInfo') or {}).get('stoppedReason')) for e in _tx(ctx)]}",
    )


@_auth_case(
    "TC_C_46_CS", "Table 83", "Store Authorization Data in the Authorization Cache - AuthCacheLifeTime",
    "A cache entry stops being used once AuthCacheCtrlr.LifeTime has passed.", "C10.FR.08",
    ("the cache entry is used while it is fresh", "after LifeTime it is not"),
    FaultSpec(
        name="cache_lifetime_ignored",
        description="Keeps using an authorization cache entry after AuthCacheCtrlr.LifeTime has passed.",
        expected_case="TC_C_46_CS",
        expected_check="after LifeTime it is not",
    ),
    configure=lambda config: replace(
        config,
        variables={
            ("AuthCacheCtrlr", "Enabled"): "true",
            ("AuthCtrlr", "LocalPreAuthorize"): "true",
            ("AuthCacheCtrlr", "LifeTime"): "1",
        },
    ),
)
async def tc_c_46_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _seed_cache(ctx, ctx.cp.cfg.valid_id_token, "Accepted")
    await common.ev_connected_pre_session(ctx)
    await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    ctx.check("the cache entry is used while it is fresh", not _authorize_calls(ctx), "the station asked the CSMS")
    await ctx.cp.stop_local()
    await ctx.cp.unplug()
    await ctx.cp.plug_in()
    # Age the entry past AuthCacheCtrlr.LifeTime; the station's own clock check
    # is what this case is about, so the age is set rather than slept through.
    entry = ctx.cp.auth.cache.entries.get(ctx.cp.cfg.valid_id_token)
    ctx.check("the cache entry is present", entry is not None, "no cache entry was stored")
    if entry is not None:
        entry.cached_at -= ctx.cp.auth.cache.lifetime + 60
    await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    ctx.check(
        "after LifeTime it is not",
        bool(_authorize_calls(ctx)),
        f"the stale entry was still trusted (lifetime={ctx.cp.auth.cache.lifetime}, "
        f"entries={len(ctx.cp.auth.cache.entries)}, local_list={ctx.cp.auth.local_list.describe() if hasattr(ctx.cp.auth.local_list, 'describe') else '?'}, "
        f"events={ctx.cp.events[-4:]})",
    )


# ---------------------------------------------------------------------------
# Offline authorization
# ---------------------------------------------------------------------------
def _offline_config(stop_on_invalid: bool, max_energy: int):
    variables = {
        ("AuthCacheCtrlr", "Enabled"): "true",
        ("AuthCtrlr", "LocalPreAuthorize"): "true",
        ("AuthCtrlr", "LocalAuthorizeOffline"): "true",
        ("AuthCtrlr", "OfflineTxForUnknownIdEnabled"): "true",
        ("TxCtrlr", "StopTxOnInvalidId"): "true" if stop_on_invalid else "false",
        ("TxCtrlr", "MaxEnergyOnInvalidId"): str(max_energy),
        ("OCPPCommCtrlr", "RetryBackOffWaitMinimum"): "1",
        ("OCPPCommCtrlr", "OfflineThreshold"): "60",
        ("OCPPCommCtrlr", "RetryBackOffRandomRange"): "0",
    }
    if max_energy > 0:
        # MaxEnergyOnInvalidId bounds the energy a station may still deliver after the
        # CSMS called the token invalid, and the only place that bound can be seen is the
        # energy register the station reports. So the transaction carries it at every
        # event: on the events queued offline, and on the one the station sends when it
        # reacts to the invalidation.
        variables.update(
            {
                ("SampledDataCtrlr", "TxStartedMeasurands"): "Energy.Active.Import.Register",
                ("SampledDataCtrlr", "TxUpdatedMeasurands"): "Energy.Active.Import.Register",
                ("SampledDataCtrlr", "TxUpdatedInterval"): "1",
                ("SampledDataCtrlr", "TxEndedMeasurands"): "Energy.Active.Import.Register",
            }
        )
    return lambda config: replace(config, variables=variables)


def _energy_register(event: dict) -> float | None:
    """The Energy.Active.Import.Register a TransactionEvent carried, when it carried one."""
    for meter in event.get("meterValue") or []:
        for value in meter.get("sampledValue") or []:
            measurand = value.get("measurand") or "Energy.Active.Import.Register"
            if measurand != "Energy.Active.Import.Register":
                continue
            try:
                return float(value.get("value"))
            except (TypeError, ValueError):
                return None
    return None


def _check_energy_cap(
    ctx: CaseContext, events: list[dict], reaction: int, max_energy: int, label: str
) -> None:
    """The energy delivered after the invalidation, against MaxEnergyOnInvalidId.

    ``reaction`` is the index of the event the station sent when it answered the CSMS's
    Invalid: everything before it was queued before the invalidation, everything from it
    on is what the station did about it. The register the station reported last after the
    reaction, less the one it reported last before, is the energy the cap bounds
    (C12.FR.02: "only MaxEnergyOnInvalidId amount of energy is delivered").
    """
    before = next((reading for reading in (_energy_register(e) for e in reversed(events[:reaction])) if reading is not None), None)
    later = next((reading for reading in (_energy_register(e) for e in reversed(events[reaction:])) if reading is not None), None)
    if before is None or later is None:
        # C15.FR.07 says the energy continues until the MaxEnergyOnInvalidId amount is reached; it
        # does not ask the station to report Energy.Active.Import.Register. MeterValues is required
        # by the metering use cases, not by this one, so a station that reports no register around
        # the invalidation has not broken anything this case may accuse it of: the cap cannot be
        # measured and the case cannot conclude either way.
        # A note, not a skip: the other checks in this case do not depend on the register, and a
        # skip here would swallow them - including a station fault the case is there to catch.
        ctx.check(
            "note: the energy cap could not be measured: the station reported no "
            "Energy.Active.Import.Register around the invalidation",
            True,
            f"the cap of {max_energy} Wh cannot be measured (registers before={before}, after={later})",
        )
        return
    delivered = later - before
    ctx.check(
        f"{label}: the energy delivered after the invalid id is at most MaxEnergyOnInvalidId",
        delivered <= float(max_energy),
        f"{delivered:.0f} Wh delivered after the register read {before:.0f} Wh, cap is {max_energy} Wh",
    )


async def _offline_invalid_case(
    ctx: CaseContext,
    *,
    stop_on_invalid: bool,
    label: str,
    max_energy: int | None = None,
    cached: bool = True,
    reconnect_state: bool = False,
    suspend_expected: bool = True,
    no_suspend_required: bool = False,
) -> None:
    """Transaction runs offline, then the CSMS calls the token invalid on reconnect.

    ``cached`` is the memory state the table asks for: an idToken the station holds in
    its cache (C15 to C18) or one it has never seen (C26, whose memory state is "N/a").
    """
    if getattr(ctx.cp, "external", False):
        # Not a cache read: the case needs the station to stay offline for the length of a
        # transaction, and this run has no way to hold it there. A CSMS can drop the connection
        # but cannot stop the station reconnecting, and nothing in the driver refuses the
        # reconnection for a period, so the offline stretch cannot be set up. The cache read
        # comes after that, not instead of it.
        ctx.skip(
            "the case needs the station held offline for the length of a transaction; a CSMS can "
            "drop the connection but cannot stop the station reconnecting, and this run has no way "
            "to hold it offline, so the offline stretch cannot be set up"
        )
    await common.booted(ctx)
    if cached:
        await _seed_cache(ctx, ctx.cp.cfg.valid_id_token, "Accepted")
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
    status_before = len(ctx.cp_calls("StatusNotification"))
    notify_before = len(ctx.cp_calls("NotifyEvent"))
    await ctx.csms.come_back(listener)
    silence = common.SilenceWindow(ctx)
    await common.check_station_returned(ctx, before, silence)

    if reconnect_state:
        # The reports Edition 4 asks for at step 1 arrive with the boot that follows the
        # reconnect, not with the connection itself, so wait for them before reading.
        while silence.remaining() > 0:
            reported = [frame.payload or {} for frame in ctx.cp_calls("StatusNotification")][status_before:]
            if any(payload.get("connectorStatus") == "Occupied" for payload in reported):
                break
            await ctx.settle(0.1)
        # Edition 4's step 1 asks the station to notify the CSMS of the current state of every
        # connector when it reconnects, Occupied here because the transaction is running, with a
        # Delta AvailabilityState NotifyEvent for the Connector component. Its extra prerequisite
        # (authorization methods other than NoAuthorization) has no switch in this station: it
        # authorizes with idTokens only, which the first prerequisite already requires.
        reported = [frame.payload or {} for frame in ctx.cp_calls("StatusNotification")][status_before:]
        occupied = [payload for payload in reported if payload.get("connectorStatus") == "Occupied"]
        ctx.check(
            "C26: the station reports its running connector Occupied after reconnecting",
            bool(occupied),
            f"statuses after the reconnect={[payload.get('connectorStatus') for payload in reported]}",
        )
        events = [frame.payload or {} for frame in ctx.cp_calls("NotifyEvent")][notify_before:]
        state_data = [
            data
            for event in events
            for data in (event.get("eventData") or [])
            if (data.get("component") or {}).get("name") == "Connector"
            and (data.get("variable") or {}).get("name") == "AvailabilityState"
        ]
        ctx.check(
            "C26: the AvailabilityState NotifyEvent is a Delta reporting Occupied",
            any(data.get("trigger") == "Delta" and data.get("actualValue") == "Occupied" for data in state_data),
            f"AvailabilityState events={[(data.get('trigger'), data.get('actualValue')) for data in state_data]}",
        )

    def done(events: list[dict]) -> bool:
        if not any(event.get("offline") is True for event in events):
            return False
        if stop_on_invalid:
            return any(event.get("triggerReason") == "Deauthorized" for event in events)
        # Waiting, not asserting: whatever the station sends after it emptied its queue is its
        # answer to the Invalid response. Which answers a case allows is the checks' business.
        return any(event.get("offline") is not True for event in events)

    events = await common.wait_for_events(ctx, done, silence.remaining())
    # The batch is what the station sent before it answered the CSMS's Invalid: those were the
    # events it queued while it was offline. It is defined by position rather than by the offline
    # mark, because a batch defined by the mark makes "every queued event is marked offline" true
    # of an empty list, and a station that queues nothing has not done what the scenario asks.
    answer = next(
        (
            index
            for index, event in enumerate(events)
            if (event.get("triggerReason") == "Deauthorized" and event.get("eventType") == "Ended")
            or (
                not stop_on_invalid
                and (event.get("transactionInfo") or {}).get("chargingState")
                in ("SuspendedEV", "SuspendedEVSE")
            )
        ),
        None,
    )
    if answer is not None:
        batch = events[:answer]
    else:
        # The station never answered the invalid id, so there is no boundary to say where its
        # queue ended: what it queued is the leading run of events it marked offline, and a
        # station that marked none has an empty batch, which is a different fault from a batch
        # it flushed without the mark.
        batch = []
        for event in events:
            if event.get("offline") is not True:
                break
            batch.append(event)
    # Three checks and not one: an empty batch, a batch missing what the case's own actions
    # produce, and a batch that is not marked offline are three different station faults, and a
    # failure has to say which of them happened.
    ctx.check(
        f"{label}: the station queued the events its offline transaction produced",
        bool(batch),
        "the station sent no TransactionEvent before it answered the invalid id: "
        f"events={[(e.get('eventType'), e.get('triggerReason'), e.get('offline')) for e in events]}",
    )
    ctx.check(
        f"{label}: the queued batch carries the Started event and the transfer start",
        any(event.get("eventType") == "Started" for event in batch)
        and any(event.get("triggerReason") == "ChargingStateChanged" for event in batch),
        f"batch={[(e.get('eventType'), e.get('triggerReason')) for e in batch]}",
    )
    ctx.check(
        f"{label}: the queued events are marked offline",
        all(event.get("offline") is True for event in batch),
        f"batch={[(e.get('triggerReason'), e.get('offline')) for e in batch]}",
    )
    reaction = answer
    if stop_on_invalid:
        # StopTxOnInvalidId is true and the transaction's stop points match, so the
        # Deauthorized event has to be the one that ends the transaction (C12.FR.04).
        # An Updated event with the same triggerReason leaves it running.
        deauthorized = [
            event
            for event in events
            if event.get("triggerReason") == "Deauthorized" and event.get("eventType") == "Ended"
        ]
        ctx.check(
            f"{label}: the transaction is deauthorized",
            bool(deauthorized),
            f"events={[(e.get('eventType'), e.get('triggerReason')) for e in events]} cp_events={ctx.cp.events[-6:]} "
            f"outbox={len(ctx.cp.outbox)} online={ctx.cp.online} errors={ctx.cp.errors[-3:]}",
        )
    elif no_suspend_required:
        # TC_C_15_CS's step 2 forbids this state in the flushed batch and requires a
        # ChargingStateChanged report marked offline; it does not require the station to
        # suspend, so this case asserts what the batch holds and leaves the answer to the
        # Invalid response to the cases whose tables name one.
        ctx.check(
            f"{label}: the queued batch reports ChargingStateChanged and neither Deauthorized nor SuspendedEVSE",
            bool(batch)
            and any(event.get("triggerReason") == "ChargingStateChanged" for event in batch)
            and not any(event.get("triggerReason") == "Deauthorized" for event in batch)
            and not any(
                (event.get("transactionInfo") or {}).get("chargingState") == "SuspendedEVSE"
                for event in batch
            ),
            f"batch={[(e.get('triggerReason'), (e.get('transactionInfo') or {}).get('chargingState')) for e in batch]}",
        )
        ctx.check(
            f"{label}: the transaction is still running",
            ctx.cp.transaction is not None,
            f"transactions={list(ctx.cp.transactions)}",
        )
    elif suspend_expected:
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
    else:
        # Edition 4 forbids what Edition 3 requires: no Deauthorized trigger and no
        # ChargingStateChanged carrying SuspendedEVSE, so the transaction keeps running.
        ctx.check(
            f"{label}: no Deauthorized event is sent",
            not any(event.get("triggerReason") == "Deauthorized" for event in events),
            f"triggerReasons={[event.get('triggerReason') for event in events]}",
        )
        ctx.check(
            f"{label}: no ChargingStateChanged event reports SuspendedEVSE",
            not any(
                event.get("triggerReason") == "ChargingStateChanged"
                and (event.get("transactionInfo") or {}).get("chargingState") == "SuspendedEVSE"
                for event in events
            ),
            f"chargingStates={[(e.get('triggerReason'), (e.get('transactionInfo') or {}).get('chargingState')) for e in events]}",
        )
        ctx.check(
            f"{label}: the transaction is still running",
            ctx.cp.transaction is not None,
            f"transactions={list(ctx.cp.transactions)}",
        )
    if max_energy is not None:
        # One more reporting interval after the reaction, so the register the station
        # delivered up to is on the wire and not only the one it read at the invalidation.
        await ctx.settle(1.4)
        _check_energy_cap(
            ctx, _tx(ctx), reaction if reaction is not None else len(_tx(ctx)), max_energy, label
        )


@_auth_case(
    "TC_C_15_CS", "Table 67", "Authorization through authorization cache - StopTxOnInvalidId = false, MaxEnergyOnInvalidId > 0",
    "With StopTxOnInvalidId false and MaxEnergyOnInvalidId set, the invalid id does not end the "
    "transaction, the flushed batch is marked offline and carries no SuspendedEVSE, and at most "
    "MaxEnergyOnInvalidId is delivered after the invalidation.", "C12.FR.02, C12.FR.04",
    ("the station queued the events its offline transaction produced",
     "the queued batch carries the Started event and the transfer start",
     "the queued events are marked offline",
     "the queued batch reports ChargingStateChanged and neither Deauthorized nor SuspendedEVSE",
     "the transaction is still running",
     "the energy delivered after the invalid id is at most MaxEnergyOnInvalidId"),
    FaultSpec(
        name="offline_batch_not_marked_offline",
        description="Flushes the transaction events it queued offline without marking them offline.",
        expected_case="TC_C_15_CS",
        expected_check="the queued events are marked offline",
        station_switch="tx_no_offline_flag",
    ),
    configure=_offline_config(False, 500),
    preconditions="IdTokenCached, EVConnectedPreSession",
)
async def tc_c_15_cs(ctx: CaseContext) -> None:
    if ctx.part6_edition >= 4:
        # Edition 4's step-3 validation forbids the same two things Edition 3's step 2 does, so
        # the station is asked for the Edition 4 behaviour; Edition 4 also moves
        # MaxEnergyOnInvalidId from 500 to 10.000 kWh.
        ctx.cp.cfg = replace(ctx.cp.cfg, suspend_on_invalid_id=False)
        ctx.note(
            "Edition 4 raises MaxEnergyOnInvalidId from 500 to 10.000, and a transaction that keeps "
            "running is not capped inside this case's window, so the cap is not asserted here"
        )
        await _offline_invalid_case(
            ctx, stop_on_invalid=False, label="C15", max_energy=None, suspend_expected=False
        )
        return
    await _offline_invalid_case(
        ctx, stop_on_invalid=False, label="C15", max_energy=500, no_suspend_required=True
    )


@_auth_case(
    "TC_C_16_CS", "Table 68", "Authorization through authorization cache - StopTxOnInvalidId = true",
    "With StopTxOnInvalidId true an invalid token ends the transaction.", "C12.FR.02, C12.FR.04",
    ("the station queued the events its offline transaction produced",
     "the queued batch carries the Started event and the transfer start",
     "the queued events are marked offline", "the transaction is deauthorized"),
    FaultSpec(
        name="no_deauthorize_after_offline_invalid",
        description="Keeps the transaction running when the CSMS calls the token invalid and StopTxOnInvalidId is true.",
        expected_case="TC_C_16_CS",
        expected_check="the transaction is deauthorized",
    ),
    configure=_offline_config(True, 0),
    preconditions="IdTokenCached, EVConnectedPreSession",
)
async def tc_c_16_cs(ctx: CaseContext) -> None:
    await _offline_invalid_case(ctx, stop_on_invalid=True, label="C16")


@_auth_case(
    "TC_C_17_CS", "Table 69", "Authorization through authorization cache - StopTxOnInvalidId = false",
    "Without StopTxOnInvalidId the energy flow stops but the transaction stays open.", "C12.FR.02, C12.FR.04",
    ("the station queued the events its offline transaction produced",
     "the queued batch carries the Started event and the transfer start",
     "the queued events are marked offline", "the transaction is suspended instead of ended"),
    FaultSpec(
        name="no_suspend_evse_after_offline_invalid",
        description="Leaves the transaction charging after the CSMS called the token invalid.",
        expected_case="TC_C_17_CS",
        expected_check="the transaction is suspended instead of ended",
    ),
    configure=_offline_config(False, 0),
    preconditions="IdTokenCached, EVConnectedPreSession",
)
async def tc_c_17_cs(ctx: CaseContext) -> None:
    await _offline_invalid_case(ctx, stop_on_invalid=False, label="C17")
    if ctx.part6_edition >= 4:
        # Errata 2026-11 6.2.6 gives the suspending event triggerReason ChargingStateChanged
        # instead of SuspendedEVSE, and has it sent online rather than from the queue.
        suspending = [
            event
            for event in _tx(ctx)
            if (event.get("transactionInfo") or {}).get("chargingState") == "SuspendedEVSE"
        ]
        ctx.check(
            "C17: the suspending event has triggerReason ChargingStateChanged and is not offline",
            bool(suspending)
            and all(
                event.get("triggerReason") == "ChargingStateChanged" and event.get("offline") in (None, False)
                for event in suspending
            ),
            f"events={[(e.get('triggerReason'), e.get('offline')) for e in suspending]}",
        )


@_auth_case(
    "TC_C_18_CS", "Table 70", "Authorization through authorization cache - StopTxOnInvalidId = true, MaxEnergyOnInvalidId > 0",
    "With both settings the transaction is deauthorized once the energy limit is reached, and "
    "at most MaxEnergyOnInvalidId is delivered after the invalidation.", "C12.FR.02, C12.FR.04",
    ("the station queued the events its offline transaction produced",
     "the queued batch carries the Started event and the transfer start",
     "the queued events are marked offline", "the transaction is deauthorized",
     "the energy delivered after the invalid id is at most MaxEnergyOnInvalidId"),
    FaultSpec(
        name="no_deauthorize_with_energy_limit",
        description="Keeps the transaction running when StopTxOnInvalidId is true and MaxEnergyOnInvalidId is set.",
        expected_case="TC_C_18_CS",
        expected_check="the transaction is deauthorized",
    ),
    configure=_offline_config(True, 500),
    preconditions="IdTokenCached, EVConnectedPreSession",
)
async def tc_c_18_cs(ctx: CaseContext) -> None:
    await _offline_invalid_case(ctx, stop_on_invalid=True, label="C18", max_energy=500)


@_auth_case(
    "TC_C_26_CS", "Table 87", "Offline Authorization - Unknown Id",
    "An unknown token used offline starts a transaction that the CSMS then calls invalid.", "C15.FR.02, C15.FR.06, C15.FR.08, C13.FR.04",
    ("the queued events are marked offline", "one event reports chargingState SuspendedEVSE"),
    FaultSpec(
        name="offline_unknown_id_starts_charging",
        description="Starts charging for an unknown idToken used while offline.",
        expected_case="TC_C_26_CS",
        expected_check="C26: the transaction is suspended instead of ended",
    ),
    configure=_offline_config(False, 0),
)
async def tc_c_26_cs(ctx: CaseContext) -> None:
    # The memory state is "N/a": the token the driver presents is one the station has
    # never seen, which is what OfflineTxForUnknownIdEnabled is about (C15.FR.08).
    # Edition 4's step 1 asks the station to report the state of every connector when it
    # reconnects; Edition 3 asks nothing there, so the checks are the Edition 4 branch.
    await _offline_invalid_case(
        ctx, stop_on_invalid=False, label="C26", cached=False, reconnect_state=ctx.part6_edition >= 4
    )


@_auth_case(
    "TC_C_14_CS", "Table 51",
    "Authorization through authorization cache - GroupID equal to MasterPassGroupId",
    "A token whose group is the master pass group stops the running transaction, and the event says why.",
    "C12.FR.09, C16.FR.03",
    (
        "the station takes the master pass group idToken from the AuthorizeResponse",
        "the running transaction is stopped",
        "the stop names the master pass token",
        "the transaction ends with stoppedReason MasterPass",
    ),
    FaultSpec(
        name="master_pass_group_stop_ignored",
        description="Ignores a token whose group is the master pass group while a transaction runs.",
        expected_case="TC_C_14_CS",
        expected_check="C14: the running transaction is stopped",
        station_switch="master_pass_no_stop",
    ),
    configure=lambda config: replace(
        config,
        master_pass_token=MASTER_PASS,
        variables={
            ("TxCtrlr", "TxStartPoint"): "Authorized",
            ("TxCtrlr", "TxStopPoint"): "Authorized",
            ("AuthCacheCtrlr", "Enabled"): "true",
        },
    ),
    notes=(
        "The document asks for triggerReason StopAuthorized on the stopping event and the station sends it. "
        "The event carries stoppedReason MasterPass, the reason the document names for a stop by the master "
        "pass, and the idToken that ended the transaction. MasterPass is a stoppedReason in the message "
        "schema, not a triggerReason."
    ),
)
async def tc_c_14_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    ctx.csms.set_default(
        "Authorize",
        {
            "idTokenInfo": {
                "status": "Accepted",
                "groupIdToken": {"idToken": MASTER_PASS, "type": "ISO14443"},
            }
        },
    )
    await common.energy_transfer_started(ctx)
    seen = len(_tx(ctx))
    await ctx.cp.present_token(MASTER_PASS)
    ctx.check_equal(
        "C14: the station takes the master pass group idToken from the AuthorizeResponse",
        ctx.cp.group_tokens.get(MASTER_PASS),
        MASTER_PASS,
    )
    await ctx.settle(0.5)
    events = _tx(ctx)[seen:]
    stops = [event for event in events if event.get("triggerReason") == "StopAuthorized"]
    ctx.check("C14: the running transaction is stopped", bool(stops) and ctx.cp.transaction is None, f"events={[e.get('triggerReason') for e in events]}")
    if stops:
        token = (stops[-1].get("idToken") or {}).get("idToken")
        ctx.check_equal("C14: the stop names the master pass token", token, MASTER_PASS)
    ended = [
        event
        for event in events
        if (event.get("transactionInfo") or {}).get("stoppedReason") == "MasterPass"
    ]
    ctx.check("C14: the transaction ends with stoppedReason MasterPass", bool(ended), f"events={[e.get('transactionInfo') for e in events]}")


@_auth_case(
    "TC_C_100_CS", "Table 101",
    "Local start transaction - Authorization first - Cable plugin timeout",
    "A transaction that started on the driver's token ends when the cable is not plugged in within the "
    "connection timeout, and the event says why.",
    "E03.FR.01, E03.FR.05, E03.FR.06, E03.FR.12, C01.FR.02, C02.FR.01, C06.FR.02",
    (
        "the transaction starts on the token",
        "the station reports EVConnectTimeout",
        "the transaction ends with stoppedReason Timeout",
    ),
    FaultSpec(
        name="ev_connect_timeout_ignored",
        description="Keeps the transaction running after the connection timeout.",
        expected_case="TC_C_100_CS",
        expected_check="C100: the station reports EVConnectTimeout",
        station_switch="no_ev_connect_timeout_stop",
    ),
    configure=lambda config: replace(
        config,
        variables={
            ("TxCtrlr", "TxStartPoint"): "Authorized",
            ("TxCtrlr", "TxStopPoint"): "Authorized",
        },
    ),
)
async def tc_c_100_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    await ctx.settle(0.4)
    ctx.check("C100: the transaction starts on the token", ctx.cp.transaction is not None, "no transaction started")
    seen = len(_tx(ctx))
    await ctx.cp.ev_connect_timeout()
    await ctx.settle(0.5)
    events = _tx(ctx)[seen:]
    timeouts = [event for event in events if event.get("triggerReason") == "EVConnectTimeout"]
    ctx.check("C100: the station reports EVConnectTimeout", bool(timeouts), f"events={[e.get('triggerReason') for e in events]}")
    ended = [
        event
        for event in timeouts
        if event.get("eventType") == "Ended"
        and (event.get("transactionInfo") or {}).get("stoppedReason") == "Timeout"
    ]
    ctx.check(
        "C100: the transaction ends with stoppedReason Timeout",
        bool(ended),
        f"events={[(e.get('eventType'), (e.get('transactionInfo') or {}).get('stoppedReason')) for e in timeouts]}",
    )


