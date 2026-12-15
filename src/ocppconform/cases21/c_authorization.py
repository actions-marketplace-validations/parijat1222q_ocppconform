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

from ..cases import _common as common
from ..case import CaseContext
from ..faults import FaultSpec
from . import case21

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


CACHED_TOKEN = "04A1B2C3D4E5F6"


def _cache_config(config):
    """A station that pre-authorizes from its cache, which is what these cases need."""
    variables = dict(config.variables)
    variables[("AuthCtrlr", "LocalPreAuthorize")] = "true"
    variables[("AuthCacheCtrlr", "Enabled")] = "true"
    return replace(config, variables=variables)


async def _seed_cache(ctx: CaseContext, token: str, status: str) -> int:
    """Authorize once so the station stores the answer, and return how many asks it made."""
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
