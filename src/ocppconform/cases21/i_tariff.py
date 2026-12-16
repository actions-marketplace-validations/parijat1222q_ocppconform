"""OCPP 2.1 block I - Tariff and Cost (charge-point side), first cases.

The station holds the tariffs the CSMS installs and reports back which one applies,
which is the one with the latest validFrom that is not in the future.
"""

from __future__ import annotations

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
        return await ctx.send("SetDefaultTariff", {"evseId": 0, "tariff": tariff})

    async def assignment() -> dict:
        answer = await ctx.send("GetTariffs", {"evseId": 0})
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
    cleared = await ctx.send("ClearTariffs", {"evseId": 0, "tariffIds": ["Test System1B"]})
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
