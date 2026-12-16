"""OCPP 2.1 block I - Tariff and Cost (charge-point side), first cases.

The station holds the tariffs the CSMS installs and reports back which one applies,
which is the one with the latest validFrom that is not in the future.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone

from ..case import CaseContext
from ..cases import _common as common
from ..faults import FaultSpec
from . import case21

BLOCK = "I"


def _tariff(tariff_id: str, price_kwh: float, valid_from: datetime | None = None) -> dict:
    tariff: dict = {
        "tariffId": tariff_id,
        "currency": "EUR",
        "energy": {"prices": [{"priceKwh": price_kwh}]},
    }
    if valid_from is not None:
        tariff["validFrom"] = valid_from.isoformat().replace("+00:00", "Z")
    return tariff


@case21(
    id="TC_I_100_CS",
    block=BLOCK,
    title="Tariff - replace tariffs by validFrom",
    purpose=(
        "The station keeps every tariff it is given and reports the one with the latest validFrom as the one "
        "that applies, before and after a clear."
    ),
    requirements="I01.FR.01, I01.FR.02",
    preconditions="TariffCostCtrlr.Enabled[Tariff] is true",
    assertions=(
        "the first tariff is accepted",
        "the later tariff is accepted",
        "the station reports the tariff with the latest validFrom",
        "the reported validFrom is the one that was sent",
        "the clear removes the tariff it names",
        "both tariffs are accepted again",
        "the station still reports the one with the latest validFrom",
    ),
    fault=FaultSpec(
        name="tariff_valid_from_ignored_21",
        description="Reports the first tariff it was given rather than the one that starts last.",
        expected_case="TC_I_100_CS",
        expected_check="TC_I_100: the station reports the tariff with the latest validFrom",
        station_switch="tariff_valid_from_ignored",
    ),
)
async def tc_i_100_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    now = datetime.now(timezone.utc)

    async def set_tariff(tariff: dict) -> dict:
        return await ctx.csms.call("SetDefaultTariff", {"evseId": 0, "tariff": tariff})

    async def assignment() -> dict:
        answer = await ctx.csms.call("GetTariffs", {"evseId": 0})
        ctx.check_equal("TC_I_100: GetTariffs answers Accepted", answer.get("status"), "Accepted")
        assignments = answer.get("tariffAssignments") or [{}]
        return assignments[0]

    first = await set_tariff(_tariff("Test System1A", 1.00))
    ctx.check_equal("TC_I_100: the first tariff is accepted", first.get("status"), "Accepted")
    second_valid_from = now - timedelta(hours=1)
    second = await set_tariff(_tariff("Test System1B", 2.00, second_valid_from))
    ctx.check_equal("TC_I_100: the later tariff is accepted", second.get("status"), "Accepted")
    top = await assignment()
    ctx.check_equal(
        "TC_I_100: the station reports the tariff with the latest validFrom",
        top.get("tariffId"),
        "Test System1B",
    )
    ctx.check_equal(
        "TC_I_100: the reported validFrom is the one that was sent",
        top.get("validFrom"),
        second_valid_from.isoformat().replace("+00:00", "Z"),
    )
    cleared = await ctx.csms.call("ClearTariffs", {"evseId": 0, "tariffIds": ["Test System1B"]})
    results = (cleared.get("clearTariffsResult") or [{}])[0]
    ctx.check_equal(
        "TC_I_100: the clear removes the tariff it names",
        (results.get("tariffId"), results.get("status")),
        ("Test System1B", "Accepted"),
    )
    await set_tariff(_tariff("Test System1A", 1.00, now - timedelta(hours=2)))
    third_valid_from = now - timedelta(hours=1)
    third = await set_tariff(_tariff("Test System1B", 2.00, third_valid_from))
    ctx.check_equal("TC_I_100: both tariffs are accepted again", third.get("status"), "Accepted")
    top = await assignment()
    ctx.check_equal(
        "TC_I_100: the station still reports the one with the latest validFrom",
        (top.get("tariffId"), top.get("validFrom")),
        ("Test System1B", third_valid_from.isoformat().replace("+00:00", "Z")),
    )


@case21(
    id="TC_I_103_CS",
    block=BLOCK,
    title="Tariff - not supported",
    purpose=(
        "A station that does not do local cost calculation refuses a tariff with the error code that says "
        "the message is not supported."
    ),
    requirements="I01.FR.01",
    preconditions="the station does not support local cost calculation or has it disabled",
    assertions=(
        "the tariff is refused with a call error",
        "the error code says the message is not supported",
    ),
    fault=FaultSpec(
        name="tariff_accepted_without_support_21",
        description="Accepts a tariff although it does no local cost calculation.",
        expected_case="TC_I_103_CS",
        expected_check="TC_I_103: the tariff is refused with a call error",
        station_switch="tariff_accepted_without_support",
    ),
    configure=lambda config: replace(config, tariff_support=False),
    notes=(
        "Whether the station calculates cost locally is configuration, so the case turns the capability off "
        "rather than asserting a constant about the station."
    ),
)
async def tc_i_103_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    error = None
    try:
        await ctx.csms.call("SetDefaultTariff", {"evseId": 0, "tariff": _tariff("Test System1", 1.0)})
    except Exception as exc:  # noqa: BLE001 - the call error is the outcome under test
        error = exc
    ctx.check("TC_I_103: the tariff is refused with a call error", error is not None, "no call error was raised")
    ctx.check_equal(
        "TC_I_103: the error code says the message is not supported",
        getattr(error, "code", None),
        "NotSupported",
    )


@case21(
    id="TC_I_104_CS",
    block=BLOCK,
    title="Tariff - the default tariff reaches the transaction",
    purpose="A transaction that starts under a default tariff carries the tariff's id.",
    requirements="I01.FR.02",
    preconditions="TariffCostCtrlr.Enabled[Tariff] is true",
    assertions=(
        "the default tariff is accepted",
        "the transaction carries the tariff that applies",
    ),
    fault=FaultSpec(
        name="tariff_id_missing_from_tx_21",
        description="Starts the transaction without naming the tariff that applies to it.",
        expected_case="TC_I_104_CS",
        expected_check="TC_I_104: the transaction carries the tariff that applies",
        station_switch="tariff_id_missing_from_tx",
    ),
)
async def tc_i_104_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    answer = await ctx.csms.call(
        "SetDefaultTariff", {"evseId": 0, "tariff": _tariff("Test System1", 1.0)}
    )
    ctx.check_equal("TC_I_104: the default tariff is accepted", answer.get("status"), "Accepted")
    await common.energy_transfer_started(ctx)
    events = [frame.payload or {} for frame in ctx.cp_calls("TransactionEvent")]
    tariffs = [
        (event.get("transactionInfo") or {}).get("tariffId")
        for event in events
        if (event.get("transactionInfo") or {}).get("tariffId")
    ]
    ctx.check(
        "TC_I_104: the transaction carries the tariff that applies",
        "Test System1" in tariffs,
        f"tariffIds={tariffs}",
    )
