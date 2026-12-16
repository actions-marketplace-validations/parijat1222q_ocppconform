"""OCPP 2.1 block C - settlement at the end of a paid session (C21)."""

from __future__ import annotations

from ..case import CaseAborted, CaseContext
from ..cases import _common as common
from ..faults import FaultSpec
from . import case21

BLOCK = "C"


def _payment_config(settled_by_csms: bool = False, receipt_by_csms: bool = False):
    """The station of these cases: an integrated payment terminal with the given settlement settings."""

    def configure(config):
        from dataclasses import replace

        return replace(config)

    return configure


def _set_payment(settlement_by_csms: str, receipt_by_csms: str):
    def apply(ctx: CaseContext) -> None:
        model = ctx.cp.device_model
        model.set_value("PaymentCtrlr", "Enabled", "true")
        model.set_value("PaymentCtrlr", "AuthorizationAmount", "50.00")
        model.set_value("PaymentCtrlr", "AuthorizeDirectPayment", "false")
        model.set_value("PaymentCtrlr", "SettlementByCSMS", settlement_by_csms)
        model.set_value("PaymentCtrlr", "ReceiptByCSMS", receipt_by_csms)
        model.set_value("TariffCostCtrlr", "Currency", "EUR")

    return apply


async def _fixed_fee_tariff(ctx: CaseContext) -> str:
    answer = await ctx.csms.call(
        "SetDefaultTariff",
        {
            "evseId": 0,
            "tariff": {
                "tariffId": "Test System1",
                "currency": "EUR",
                "fixedFee": {
                    "prices": [{"priceFixed": 15.0}],
                    "taxRates": [{"type": "MyTax", "tax": 21.0}],
                },
            },
        },
    )
    return str(answer.get("status"))


def _settlements(ctx: CaseContext) -> list[dict]:
    return ctx.payloads("NotifySettlement")


@case21(
    id="TC_C_114_CS",
    block=BLOCK,
    title="Settlement at end of transaction - settled by CS, receipt by CS",
    purpose=(
        "A session paid at the station's own terminal is settled by the station when it ends, and the station "
        "gives the receipt: the CSMS hears the amount, the status and the receipt link."
    ),
    requirements="C21.FR.01, C21.FR.02, C21.FR.04",
    preconditions="an integrated payment terminal, SettlementByCSMS false, ReceiptByCSMS false",
    assertions=(
        "the default tariff is accepted",
        "the session is authorized with a direct payment token and its limit",
        "the session reports the fixed cost with its tax",
        "the station reports the settlement with its amount and receipt",
    ),
    fault=FaultSpec(
        name="paid_session_settlement_missing_21",
        description="Ends a paid session without telling the CSMS how it was settled.",
        expected_case="TC_C_114_CS",
        expected_check="TC_C_114: the station reports the settlement",
        station_switch="payment_settlement_not_sent",
    ),
    notes=(
        "The document writes the tax of a cost group as a single taxRate object; the published 2.1 schema has a "
        "taxRates array, which is what the station sends and what the case checks."
    ),
)
async def tc_c_114_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    _set_payment("false", "false")(ctx)
    ctx.check_equal("TC_C_114: the default tariff is accepted", await _fixed_fee_tariff(ctx), "Accepted")
    ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": "Accepted"}})
    await ctx.cp.present_payment_token("4242", amount=50.0)
    await common.ev_connected_pre_session(ctx)
    await common.energy_transfer_started(ctx)
    paid = [
        payload
        for payload in ctx.payloads("TransactionEvent")
        if (payload.get("idToken") or {}).get("type") == "DirectPayment"
    ]
    ctx.check(
        "TC_C_114: the session is authorized with a direct payment token and its limit",
        bool(paid)
        and (paid[0].get("idToken") or {}).get("idToken")
        and float(((paid[0].get("transactionInfo") or {}).get("transactionLimit") or {}).get("maxCost") or 0) == 50.0,
        f"paid events={paid[:1]}",
    )
    await ctx.settle(2.0)
    transaction = ctx.cp.transaction
    if transaction is None:
        raise CaseAborted("no running transaction to stop")
    await ctx.csms.call("RequestStopTransaction", {"transactionId": transaction.transaction_id})
    await ctx.settle(0.5)
    await common.ev_disconnected(ctx)
    await ctx.settle(0.4)
    ended = [event for event in common.tx_events(ctx) if event.get("eventType") == "Ended"]
    final = ((ended[-1].get("costDetails") or {}) if ended else {})
    total = final.get("totalCost") or {}
    fixed = total.get("fixed") or {}
    ctx.check(
        "TC_C_114: the session reports the fixed cost with its tax",
        total.get("currency") == "EUR"
        and abs(float(fixed.get("exclTax") or 0) - 15.0) <= 0.01
        and abs(float(fixed.get("inclTax") or 0) - 18.15) <= 0.01
        and [rate.get("type") for rate in (fixed.get("taxRates") or [])] == ["MyTax"],
        f"totalCost={total}",
    )
    settlements = _settlements(ctx)
    settlement = settlements[-1] if settlements else {}
    ctx.check(
        "TC_C_114: the station reports the settlement",
        bool(settlements)
        and settlement.get("transactionId") == transaction.transaction_id
        and settlement.get("pspRef") == "PAY-4242"
        and bool(settlement.get("status"))
        and bool(settlement.get("settlementTime"))
        and abs(float(settlement.get("settlementAmount") or 0) - 18.15) <= 0.01
        and bool(settlement.get("receiptUrl")),
        f"settlements={settlements}",
    )


async def _paid_session(
    ctx: CaseContext, settlement_by_csms: str, receipt_by_csms: str
) -> tuple[dict, list[dict], str]:
    """A paid session from the terminal to ParkingBayUnoccupied."""
    await common.booted(ctx)
    _set_payment(settlement_by_csms, receipt_by_csms)(ctx)
    status = await _fixed_fee_tariff(ctx)
    ctx.check_equal("the default tariff is accepted", status, "Accepted")
    ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": "Accepted"}})
    await ctx.cp.present_payment_token("4242", amount=50.0)
    await common.ev_connected_pre_session(ctx)
    await common.energy_transfer_started(ctx)
    paid = [
        payload
        for payload in ctx.payloads("TransactionEvent")
        if (payload.get("idToken") or {}).get("type") == "DirectPayment"
    ]
    ctx.check(
        "the session is authorized with a direct payment token and its limit",
        bool(paid)
        and (paid[0].get("idToken") or {}).get("idToken")
        and float(((paid[0].get("transactionInfo") or {}).get("transactionLimit") or {}).get("maxCost") or 0)
        == 50.0,
        f"paid events={paid[:1]}",
    )
    await ctx.settle(2.0)
    transaction = ctx.cp.transaction
    if transaction is None:
        raise CaseAborted("no running transaction to stop")
    await ctx.csms.call("RequestStopTransaction", {"transactionId": transaction.transaction_id})
    await ctx.settle(0.5)
    await common.ev_disconnected(ctx)
    await ctx.settle(0.4)
    ended = [event for event in common.tx_events(ctx) if event.get("eventType") == "Ended"]
    final = (ended[-1].get("costDetails") or {}) if ended else {}
    return final, _settlements(ctx), transaction.transaction_id


@case21(
    id="TC_C_115_CS",
    block=BLOCK,
    title="Settlement at end of transaction - settled by CSMS",
    purpose=(
        "When the CSMS settles the session, the station still reports what the session cost and sends no "
        "settlement of its own."
    ),
    requirements="C21.FR.01, C21.FR.02, C21.FR.05",
    preconditions="an integrated payment terminal, SettlementByCSMS true",
    assertions=(
        "the default tariff is accepted",
        "the session is authorized with a direct payment token and its limit",
        "the session reports the fixed cost with its tax",
        "the station sends no settlement of its own",
    ),
    fault=FaultSpec(
        name="settlement_sent_despite_csms_21",
        description="Settles a paid session itself although the CSMS does the settling.",
        expected_case="TC_C_115_CS",
        expected_check="TC_C_115: the station sends no settlement of its own",
        station_switch="settlement_sent_despite_csms",
    ),
)
async def tc_c_115_cs_21(ctx: CaseContext) -> None:
    final, settlements, _transaction_id = await _paid_session(ctx, "true", "false")
    total = final.get("totalCost") or {}
    fixed = total.get("fixed") or {}
    ctx.check(
        "TC_C_115: the session reports the fixed cost with its tax",
        total.get("currency") == "EUR"
        and abs(float(fixed.get("exclTax") or 0) - 15.0) <= 0.01
        and abs(float(fixed.get("inclTax") or 0) - 18.15) <= 0.01
        and [rate.get("type") for rate in (fixed.get("taxRates") or [])] == ["MyTax"],
        f"totalCost={total}",
    )
    ctx.check(
        "TC_C_115: the station sends no settlement of its own",
        not settlements,
        f"settlements={settlements}",
    )


@case21(
    id="TC_C_116_CS",
    block=BLOCK,
    title="Settlement at end of transaction - settled by CS, receipt by CSMS",
    purpose=(
        "When the CSMS gives the receipt, the station settles the session and reports the amount without a "
        "receipt link."
    ),
    requirements="C21.FR.01, C21.FR.02, C21.FR.06",
    preconditions="an integrated payment terminal, SettlementByCSMS false, ReceiptByCSMS true",
    assertions=(
        "the default tariff is accepted",
        "the session is authorized with a direct payment token and its limit",
        "the session reports the fixed cost with its tax",
        "the station reports the settlement without a receipt link",
    ),
    fault=FaultSpec(
        name="receipt_url_sent_despite_csms_21",
        description="Sends a receipt link although the CSMS gives the receipt.",
        expected_case="TC_C_116_CS",
        expected_check="TC_C_116: the station reports the settlement without a receipt link",
        station_switch="receipt_url_sent_despite_csms",
    ),
)
async def tc_c_116_cs_21(ctx: CaseContext) -> None:
    final, settlements, transaction_id = await _paid_session(ctx, "false", "true")
    total = final.get("totalCost") or {}
    fixed = total.get("fixed") or {}
    ctx.check(
        "TC_C_116: the session reports the fixed cost with its tax",
        total.get("currency") == "EUR"
        and abs(float(fixed.get("exclTax") or 0) - 15.0) <= 0.01
        and abs(float(fixed.get("inclTax") or 0) - 18.15) <= 0.01
        and [rate.get("type") for rate in (fixed.get("taxRates") or [])] == ["MyTax"],
        f"totalCost={total}",
    )
    settlement = settlements[-1] if settlements else {}
    ctx.check(
        "TC_C_116: the station reports the settlement without a receipt link",
        bool(settlements)
        and settlement.get("transactionId") == transaction_id
        and settlement.get("pspRef") == "PAY-4242"
        and abs(float(settlement.get("settlementAmount") or 0) - 18.15) <= 0.01
        and "receiptUrl" not in settlement,
        f"settlements={settlements}",
    )
