"""OCPP 2.1 block C - settlement at the end of a paid session (C21)."""

from __future__ import annotations

from ..case import CaseAborted, CaseContext
from ..cases import _common as common
from ..cases import o_display as _o_display
from ..faults import FaultSpec
from . import case21
from ._schema_checks import check_station_payloads

BLOCK = "C"


def _payment_config(settled_by_csms: bool = False, receipt_by_csms: bool = False):
    """The station of these cases: an integrated payment terminal with the given settlement settings."""

    def configure(config):
        from dataclasses import replace

        return replace(config)

    return configure


def _set_payment(settlement_by_csms: str, receipt_by_csms: str, outcome: str = "Settled"):
    def apply(ctx: CaseContext) -> None:
        ctx.cp.cfg.payment_settlement_outcome = outcome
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
    check_station_payloads(ctx, "tc_c_114_cs_21")


async def _paid_session(
    ctx: CaseContext, settlement_by_csms: str, receipt_by_csms: str, outcome: str = "Settled"
) -> tuple[dict, list[dict], str]:
    """A paid session from the terminal to ParkingBayUnoccupied."""
    await common.booted(ctx)
    _set_payment(settlement_by_csms, receipt_by_csms, outcome)(ctx)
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
    check_station_payloads(ctx, "tc_c_115_cs_21")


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
    check_station_payloads(ctx, "tc_c_116_cs_21")


@case21(
    id="TC_C_119_CS",
    block=BLOCK,
    title="Settlement - is rejected or fails - Failed",
    purpose=(
        "When the payment terminal fails to settle a paid session, the station reports the failure with the "
        "amount and gives no receipt link."
    ),
    requirements="C21.FR.01, C21.FR.03",
    preconditions="an integrated payment terminal whose settlement can fail",
    assertions=(
        "the default tariff is accepted",
        "the session is authorized with a direct payment token and its limit",
        "the session reports the fixed cost with its tax",
        "the station reports the failed settlement",
    ),
    fault=FaultSpec(
        name="settlement_failure_reported_as_settled_21",
        description="Reports a failed settlement as settled.",
        expected_case="TC_C_119_CS",
        expected_check="TC_C_119: the station reports the failed settlement",
        station_switch="settlement_outcome_ignored",
    ),
)
async def tc_c_119_cs_21(ctx: CaseContext) -> None:
    final, settlements, transaction_id = await _paid_session(ctx, "false", "false", "Failed")
    total = final.get("totalCost") or {}
    fixed = total.get("fixed") or {}
    ctx.check(
        "TC_C_119: the session reports the fixed cost with its tax",
        total.get("currency") == "EUR"
        and abs(float(fixed.get("exclTax") or 0) - 15.0) <= 0.01
        and abs(float(fixed.get("inclTax") or 0) - 18.15) <= 0.01,
        f"totalCost={total}",
    )
    settlement = settlements[-1] if settlements else {}
    ctx.check(
        "TC_C_119: the station reports the failed settlement",
        bool(settlements)
        and settlement.get("transactionId") == transaction_id
        and settlement.get("status") == "Failed"
        and abs(float(settlement.get("settlementAmount") or 0) - 18.15) <= 0.01
        and "receiptUrl" not in settlement,
        f"settlements={settlements}",
    )
    check_station_payloads(ctx, "tc_c_119_cs_21")


@case21(
    id="TC_C_120_CS",
    block=BLOCK,
    title="Settlement - is rejected or fails - Rejected",
    purpose=(
        "When the payment terminal rejects the settlement of a paid session, the station reports the rejection "
        "with the amount and gives no receipt link."
    ),
    requirements="C21.FR.01, C21.FR.03",
    preconditions="an integrated payment terminal that can be told to reject the settlement",
    assertions=(
        "the default tariff is accepted",
        "the session is authorized with a direct payment token and its limit",
        "the session reports the fixed cost with its tax",
        "the station reports the rejected settlement",
    ),
    fault=FaultSpec(
        name="settlement_rejection_reported_as_settled_21",
        description="Reports a rejected settlement as settled.",
        expected_case="TC_C_120_CS",
        expected_check="TC_C_120: the station reports the rejected settlement",
        station_switch="settlement_outcome_ignored",
    ),
)
async def tc_c_120_cs_21(ctx: CaseContext) -> None:
    final, settlements, transaction_id = await _paid_session(ctx, "false", "false", "Rejected")
    total = final.get("totalCost") or {}
    fixed = total.get("fixed") or {}
    ctx.check(
        "TC_C_120: the session reports the fixed cost with its tax",
        total.get("currency") == "EUR"
        and abs(float(fixed.get("exclTax") or 0) - 15.0) <= 0.01
        and abs(float(fixed.get("inclTax") or 0) - 18.15) <= 0.01,
        f"totalCost={total}",
    )
    settlement = settlements[-1] if settlements else {}
    ctx.check(
        "TC_C_120: the station reports the rejected settlement",
        bool(settlements)
        and settlement.get("transactionId") == transaction_id
        and settlement.get("status") == "Rejected"
        and abs(float(settlement.get("settlementAmount") or 0) - 18.15) <= 0.01
        and "receiptUrl" not in settlement,
        f"settlements={settlements}",
    )
    check_station_payloads(ctx, "tc_c_120_cs_21")


@case21(
    id="TC_C_121_CS",
    block=BLOCK,
    title="Incremental authorization - increasing enabled",
    purpose=(
        "As a paid session nears what the terminal authorized, the station asks for more and raises the limit "
        "on the transaction by the same amount, again and again."
    ),
    requirements="C21.FR.10, C21.FR.11",
    preconditions="PaymentCtrlr.IncrementalAuthorizationAmount is 5.00, the threshold 2.00, authorized 10.00",
    assertions=(
        "the default tariff is accepted",
        "the session starts with the authorized limit",
        "the limit is raised before the session outgrows it",
        "the limit is raised again as the session grows",
    ),
    fault=FaultSpec(
        name="incremental_authorization_ignored_21",
        description="Lets a paid session run past the amount the terminal authorized.",
        expected_case="TC_C_121_CS",
        expected_check="TC_C_121: the limit is raised before the session outgrows it",
        station_switch="incremental_authorization_ignored",
    ),
    timeout=240.0,
    notes=(
        "The document reaches each threshold after about 48, 78 and 102 seconds of charging at 8.00 per minute "
        "plus 25% tax; the case watches the same session and checks the limit sequence it produces."
    ),
)
async def tc_c_121_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    _set_payment("false", "false")(ctx)
    model = ctx.cp.device_model
    model.set_value("PaymentCtrlr", "AuthorizationAmount", "10.00")
    model.set_value("PaymentCtrlr", "IncrementalAuthorizationAmount", "5.00")
    model.set_value("PaymentCtrlr", "IncrementalAuthorizationThreshold", "2.00")
    answer = await ctx.csms.call(
        "SetDefaultTariff",
        {
            "evseId": 0,
            "tariff": {
                "tariffId": "Test System1",
                "currency": "EUR",
                "chargingTime": {
                    "prices": [{"priceMinute": 8.0}],
                    "taxRates": [{"type": "MyTax", "tax": 25.0}],
                },
            },
        },
    )
    ctx.check_equal("TC_C_121: the default tariff is accepted", answer.get("status"), "Accepted")
    ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": "Accepted"}})
    await ctx.cp.present_payment_token("4242", amount=10.0)
    await common.ev_connected_pre_session(ctx)
    await common.energy_transfer_started(ctx)
    limits = [
        float(((payload.get("transactionInfo") or {}).get("transactionLimit") or {}).get("maxCost") or 0)
        for payload in ctx.payloads("TransactionEvent")
        if (payload.get("idToken") or {}).get("type") == "DirectPayment"
    ]
    ctx.check(
        "TC_C_121: the session starts with the authorized limit",
        bool(limits) and abs(limits[0] - 10.0) <= 0.01,
        f"limits={limits}",
    )
    await ctx.settle(110.0)
    raised = [
        float(((payload.get("transactionInfo") or {}).get("transactionLimit") or {}).get("maxCost") or 0)
        for payload in ctx.payloads("TransactionEvent")
        if payload.get("eventType") == "Updated"
        and (payload.get("transactionInfo") or {}).get("transactionLimit")
    ]
    ctx.check(
        "TC_C_121: the limit is raised before the session outgrows it",
        any(abs(value - 15.0) <= 0.01 for value in raised),
        f"raised limits={raised}",
    )
    ctx.check(
        "TC_C_121: the limit is raised again as the session grows",
        any(abs(value - 20.0) <= 0.01 for value in raised),
        f"raised limits={raised}",
    )
    check_station_payloads(ctx, "tc_c_121_cs_21")


@case21(
    id="TC_C_122_CS",
    block=BLOCK,
    title="Incremental authorization - increasing disabled",
    purpose=(
        "Without incremental authorization the station does not ask for more: when the session reaches what "
        "the terminal authorized, it suspends the EVSE and says why."
    ),
    requirements="C21.FR.12",
    preconditions="PaymentCtrlr.IncrementalAuthorizationAmount is 0, authorized 10.00",
    assertions=(
        "the default tariff is accepted",
        "the session starts with the authorized limit",
        "the session stops at the authorized amount",
        "the station does not raise the limit",
    ),
    fault=FaultSpec(
        name="cost_limit_not_enforced_21",
        description="Keeps charging past the amount the terminal authorized when it cannot ask for more.",
        expected_case="TC_C_122_CS",
        expected_check="TC_C_122: the session stops at the authorized amount",
        station_switch="cost_limit_not_enforced",
    ),
    timeout=200.0,
    notes=(
        "At 8.00 per minute plus 25% tax the session reaches the authorized 10.00 after about a minute, which is "
        "the moment the document expects the station to suspend."
    ),
)
async def tc_c_122_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    _set_payment("false", "false")(ctx)
    model = ctx.cp.device_model
    model.set_value("PaymentCtrlr", "AuthorizationAmount", "10.00")
    model.set_value("PaymentCtrlr", "IncrementalAuthorizationAmount", "0")
    model.set_value("PaymentCtrlr", "IncrementalAuthorizationThreshold", "2.00")
    answer = await ctx.csms.call(
        "SetDefaultTariff",
        {
            "evseId": 0,
            "tariff": {
                "tariffId": "Test System1",
                "currency": "EUR",
                "chargingTime": {
                    "prices": [{"priceMinute": 8.0}],
                    "taxRates": [{"type": "MyTax", "tax": 25.0}],
                },
            },
        },
    )
    ctx.check_equal("TC_C_122: the default tariff is accepted", answer.get("status"), "Accepted")
    ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": "Accepted"}})
    await ctx.cp.present_payment_token("4242", amount=10.0)
    await common.ev_connected_pre_session(ctx)
    await common.energy_transfer_started(ctx)
    limits = [
        float(((payload.get("transactionInfo") or {}).get("transactionLimit") or {}).get("maxCost") or 0)
        for payload in ctx.payloads("TransactionEvent")
        if (payload.get("idToken") or {}).get("type") == "DirectPayment"
    ]
    ctx.check(
        "TC_C_122: the session starts with the authorized limit",
        bool(limits) and abs(limits[0] - 10.0) <= 0.01,
        f"limits={limits}",
    )
    await ctx.settle(70.0)
    stopped = [
        payload
        for payload in ctx.payloads("TransactionEvent")
        if payload.get("triggerReason") == "CostLimitReached"
    ]
    ctx.check(
        "TC_C_122: the session stops at the authorized amount",
        bool(stopped)
        and (stopped[-1].get("transactionInfo") or {}).get("chargingState") == "SuspendedEVSE"
        and "transactionLimit" not in (stopped[-1].get("transactionInfo") or {}),
        f"cost-limit events={stopped}",
    )
    raised = [
        payload
        for payload in ctx.payloads("TransactionEvent")
        if payload.get("eventType") == "Updated"
        and float(((payload.get("transactionInfo") or {}).get("transactionLimit") or {}).get("maxCost") or 0) > 10.0
    ]
    ctx.check(
        "TC_C_122: the station does not raise the limit",
        not raised,
        f"events with a raised limit={raised}",
    )
    check_station_payloads(ctx, "tc_c_122_cs_21")


@case21(
    id="TC_C_123_CS",
    block=BLOCK,
    title="Ad hoc payment via stand-alone payment terminal - local cost calculation",
    purpose=(
        "A session paid at a payment kiosk is started with a direct payment token, and the limit the CSMS puts on "
        "it is reported on the transaction while the station prices the session itself."
    ),
    requirements="C24.FR.03, C24.FR.04",
    preconditions="no integrated payment terminal, AuthorizeRemoteStart true",
    assertions=(
        "the default tariff is accepted",
        "the session starts with a direct payment token",
        "the limit the CSMS set is reported on the transaction",
    ),
    fault=FaultSpec(
        name="remote_payment_limit_ignored_21",
        description="Starts a kiosk-paid session without the limit the CSMS put on it.",
        expected_case="TC_C_123_CS",
        expected_check="TC_C_123: the limit the CSMS set is reported on the transaction",
        station_switch="transaction_limit_not_applied",
    ),
    notes=(
        "The document expects the first TransactionEvent with the payment token to carry the limit, while the same "
        "step says the CSMS sends that limit in its TransactionEventResponse, which answers the Started event. The "
        "case checks that the limit appears on the transaction as soon as the CSMS sets it, which is the only order "
        "the messages allow."
    ),
)
async def tc_c_123_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    model = ctx.cp.device_model
    model.set_value("PaymentCtrlr", "Enabled", "false")
    model.set_value("AuthCtrlr", "AuthorizeRemoteStart", "true")
    model.set_value("TariffCostCtrlr", "Currency", "EUR")
    answer = await ctx.csms.call(
        "SetDefaultTariff",
        {
            "evseId": 0,
            "tariff": {
                "tariffId": "Test System1",
                "currency": "EUR",
                "fixedFee": {
                    "prices": [{"priceFixed": 12.45}],
                    "taxRates": [{"type": "MyTax", "tax": 21.0}],
                },
            },
        },
    )
    ctx.check_equal("TC_C_123: the default tariff is accepted", answer.get("status"), "Accepted")
    ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": "Accepted"}})
    ctx.csms.set_default("TransactionEvent", {"transactionLimit": {"maxCost": 50.0, "currency": "EUR"}})
    await common.ev_connected_pre_session(ctx)
    started = await ctx.csms.call(
        "RequestStartTransaction",
        {
            "idToken": {"idToken": "PAY-4242", "type": "DirectPayment"},
            "remoteStartId": 5,
            "evseId": ctx.cp.cfg.evse_id,
        },
    )
    ctx.check_equal("TC_C_123: the remote start is accepted", started.get("status"), "Accepted")
    await ctx.settle(0.6)
    await common.energy_transfer_started(ctx)
    await ctx.settle(0.5)
    paid = [
        payload
        for payload in ctx.payloads("TransactionEvent")
        if (payload.get("idToken") or {}).get("type") == "DirectPayment"
    ]
    ctx.check(
        "TC_C_123: the session starts with a direct payment token",
        bool(paid) and bool((paid[0].get("idToken") or {}).get("idToken")),
        f"payment events={paid[:1]}",
    )
    limits = [
        float(((payload.get("transactionInfo") or {}).get("transactionLimit") or {}).get("maxCost") or 0)
        for payload in ctx.payloads("TransactionEvent")
    ]
    ctx.check(
        "TC_C_123: the limit the CSMS set is reported on the transaction",
        any(abs(value - 50.0) <= 0.01 for value in limits),
        f"limits={limits}",
    )
    check_station_payloads(ctx, "tc_c_123_cs_21")


@case21(
    id="TC_C_124_CS",
    block=BLOCK,
    title="Ad hoc payment via stand-alone payment terminal - central cost calculation",
    purpose=(
        "A kiosk-paid session on a station that does not calculate cost itself: it reports the limit the CSMS set "
        "and leaves the cost to the CSMS."
    ),
    requirements="C24.FR.03, C24.FR.05",
    preconditions="no integrated payment terminal, TariffCostCtrlr.Enabled[Cost] false",
    assertions=(
        "the session starts with a direct payment token",
        "the limit the CSMS set is reported on the transaction",
        "the station reports no cost of its own",
    ),
    fault=FaultSpec(
        name="cost_reported_without_cost_enabled_21",
        description="Calculates and reports a cost although local cost calculation is switched off.",
        expected_case="TC_C_124_CS",
        expected_check="TC_C_124: the station reports no cost of its own",
        station_switch="cost_reported_without_cost_enabled",
    ),
)
async def tc_c_124_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    model = ctx.cp.device_model
    model.set_value("PaymentCtrlr", "Enabled", "false")
    model.set_value("AuthCtrlr", "AuthorizeRemoteStart", "true")
    model.set_value("TariffCostCtrlr", "Enabled", "false", instance="Cost")
    model.set_value("TariffCostCtrlr", "Currency", "EUR")
    await ctx.csms.call(
        "SetDefaultTariff",
        {
            "evseId": 0,
            "tariff": {
                "tariffId": "Test System1",
                "currency": "EUR",
                "fixedFee": {
                    "prices": [{"priceFixed": 12.45}],
                    "taxRates": [{"type": "MyTax", "tax": 21.0}],
                },
            },
        },
    )
    ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": "Accepted"}})
    ctx.csms.set_default("TransactionEvent", {"transactionLimit": {"maxCost": 50.0, "currency": "EUR"}})
    await common.ev_connected_pre_session(ctx)
    await ctx.csms.call(
        "RequestStartTransaction",
        {
            "idToken": {"idToken": "PAY-4242", "type": "DirectPayment"},
            "remoteStartId": 6,
            "evseId": ctx.cp.cfg.evse_id,
        },
    )
    await ctx.settle(0.6)
    await common.energy_transfer_started(ctx)
    await ctx.settle(0.5)
    paid = [
        payload
        for payload in ctx.payloads("TransactionEvent")
        if (payload.get("idToken") or {}).get("type") == "DirectPayment"
    ]
    ctx.check(
        "TC_C_124: the session starts with a direct payment token",
        bool(paid) and bool((paid[0].get("idToken") or {}).get("idToken")),
        f"payment events={paid[:1]}",
    )
    limit_events = [
        payload
        for payload in ctx.payloads("TransactionEvent")
        if payload.get("triggerReason") == "LimitSet"
        and abs(float(((payload.get("transactionInfo") or {}).get("transactionLimit") or {}).get("maxCost") or 0) - 50.0)
        <= 0.01
    ]
    ctx.check(
        "TC_C_124: the limit the CSMS set is reported on the transaction",
        bool(limit_events),
        f"triggerReasons={[payload.get('triggerReason') for payload in ctx.payloads('TransactionEvent')]}",
    )
    transaction = ctx.cp.transaction
    if transaction is None:
        raise CaseAborted("no running transaction to stop")
    await ctx.csms.call("RequestStopTransaction", {"transactionId": transaction.transaction_id})
    await ctx.settle(0.5)
    await common.ev_disconnected(ctx)
    await ctx.settle(0.4)
    with_cost = [payload for payload in ctx.payloads("TransactionEvent") if "costDetails" in payload]
    ctx.check(
        "TC_C_124: the station reports no cost of its own",
        not with_cost,
        f"events with cost details={with_cost}",
    )
    check_station_payloads(ctx, "tc_c_124_cs_21")


@case21(
    id="TC_C_111_CS",
    block=BLOCK,
    title="Integrated Payment Terminal - Cancelation prior to transaction - stopped by EV driver",
    purpose=(
        "A card is authorized at the terminal before any session starts, and the driver stops at the station: the "
        "station gives the authorization back and cancels the payment without settling anything."
    ),
    requirements="C18.FR.01, C18.FR.02, C18.FR.03, C19.FR.01",
    preconditions="an integrated payment terminal, the transaction starts on the EV connecting",
    assertions=(
        "the terminal authorizes the card for the configured amount",
        "the station gives the authorization back",
        "the station reports no settlement of a payment no session used",
    ),
    fault=FaultSpec(
        name="canceled_payment_not_released_21",
        description="Keeps the driver's authorization when they stop before a session starts.",
        expected_case="TC_C_111_CS",
        expected_check="TC_C_111: the station gives the authorization back",
        station_switch="payment_not_released",
    ),
    notes=(
        "This is the case that separates the two cancelation paths: a payment the CSMS authorized is reported with "
        "NotifySettlement when it is cancelled, while a payment the terminal authorized on its own is released and "
        "cancelled without a settlement, which is what this document expects here."
    ),
)
async def tc_c_111_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    _set_payment("false", "false")(ctx)
    ctx.cp.device_model.set_value("PaymentCtrlr", "AuthorizationAmount", "25.00")
    await ctx.csms.call(
        "SetDefaultTariff",
        {
            "evseId": 0,
            "tariff": {
                "tariffId": "Test System1",
                "currency": "EUR",
                "fixedFee": {"prices": [{"priceFixed": 12.45}]},
            },
        },
    )
    ctx.csms.set_default("Authorize", {"idTokenInfo": {"status": "Accepted"}})
    status = await ctx.cp.present_payment_token("4242", amount=25.0)
    record = ctx.cp.payments.get("PAY-4242") or {}
    ctx.check(
        "TC_C_111: the terminal authorizes the card for the configured amount",
        status == "Accepted" and abs(float(record.get("amount") or 0) - 25.0) <= 0.01,
        f"status={status} record={record}",
    )
    await ctx.cp.cancel_payment(notify=False)
    await ctx.settle(0.3)
    record = ctx.cp.payments.get("PAY-4242") or {}
    ctx.check(
        "TC_C_111: the station gives the authorization back",
        bool(record.get("released")) and bool(record.get("cancelled")),
        f"record={record}",
    )
    ctx.check(
        "TC_C_111: the station reports no settlement of a payment no session used",
        not _settlements(ctx),
        f"settlements={_settlements(ctx)}",
    )
    check_station_payloads(ctx, "tc_c_111_cs_21")


def _resumption_config(allow_energy_transfer: bool, timeout: int = 999):
    """The station of the resumption cases: how long a transaction may be picked up again, and how."""

    def configure(config):
        from dataclasses import replace

        return replace(
            config,
            tx_resumption_timeout=timeout,
            allow_energy_transfer_resumption=allow_energy_transfer,
        )

    return configure


async def _power_loss_session(ctx: CaseContext, label: str) -> str:
    """A running session, the power cut, and the power back: returns the transaction id."""
    await common.booted(ctx)
    await common.ev_connected_pre_session(ctx)
    await common.energy_transfer_started(ctx)
    transaction = ctx.cp.transaction
    if transaction is None:
        raise CaseAborted("no running transaction to interrupt")
    transaction_id = transaction.transaction_id
    await ctx.cp.power_loss(1.0)
    await ctx.settle(0.6)
    return transaction_id


@case21(
    id="TC_E_112_CS",
    block="E",
    title="Resuming transaction after interruption - TxAllowEnergyTransferResumption is false",
    purpose=(
        "After a power cut the station picks the transaction up again but does not let energy flow until the EV "
        "asks for it, so the session reports SuspendedEVSE."
    ),
    requirements="E17.FR.01, E17.FR.10, E17.FR.11",
    preconditions="TxCtrlr.ResumptionTimeout 999, TxCtrlr.AllowEnergyTransferResumption false",
    assertions=(
        "the connector is reported occupied after the restart",
        "the transaction is resumed with the same id",
        "energy transfer is not resumed",
    ),
    fault=FaultSpec(
        name="resumption_ignores_energy_transfer_setting_21",
        description="Resumes energy transfer although the station is configured not to.",
        expected_case="TC_E_112_CS",
        expected_check="TC_E_112: energy transfer is not resumed",
        station_switch="resumption_ignores_energy_transfer_setting",
    ),
    configure=_resumption_config(False),
)
async def tc_e_112_cs_21(ctx: CaseContext) -> None:
    transaction_id = await _power_loss_session(ctx, "TC_E_112")
    statuses = [payload.get("connectorStatus") for payload in ctx.payloads("StatusNotification")]
    ctx.check(
        "TC_E_112: the connector is reported occupied after the restart",
        "Occupied" in statuses,
        f"statuses={statuses}",
    )
    resumed = [payload for payload in ctx.payloads("TransactionEvent") if payload.get("triggerReason") == "TxResumed"]
    ctx.check(
        "TC_E_112: the transaction is resumed with the same id",
        bool(resumed)
        and (resumed[-1].get("transactionInfo") or {}).get("transactionId") == transaction_id,
        f"resumed={resumed}",
    )
    ctx.check_equal(
        "TC_E_112: energy transfer is not resumed",
        ((resumed[-1].get("transactionInfo") or {}) if resumed else {}).get("chargingState"),
        "SuspendedEVSE",
    )
    check_station_payloads(ctx, "tc_e_112_cs_21")


@case21(
    id="TC_E_113_CS",
    block="E",
    title="Resuming transaction after interruption - TxAllowEnergyTransferResumption is true",
    purpose=(
        "After a power cut the station picks the transaction up again and carries on charging, with the same "
        "transaction id."
    ),
    requirements="E17.FR.01, E17.FR.10, E17.FR.11, E17.FR.14",
    preconditions="TxCtrlr.ResumptionTimeout 999, TxCtrlr.AllowEnergyTransferResumption true",
    assertions=(
        "the connector is reported occupied after the restart",
        "the transaction is resumed with the same id",
        "energy transfer is resumed",
    ),
    fault=FaultSpec(
        name="resumption_never_reported_21",
        description="Picks the transaction up after a power cut without telling the CSMS.",
        expected_case="TC_E_113_CS",
        expected_check="TC_E_113: the transaction is resumed with the same id",
        station_switch="resumption_never_reported",
    ),
    configure=_resumption_config(True),
)
async def tc_e_113_cs_21(ctx: CaseContext) -> None:
    transaction_id = await _power_loss_session(ctx, "TC_E_113")
    statuses = [payload.get("connectorStatus") for payload in ctx.payloads("StatusNotification")]
    ctx.check(
        "TC_E_113: the connector is reported occupied after the restart",
        "Occupied" in statuses,
        f"statuses={statuses}",
    )
    resumed = [payload for payload in ctx.payloads("TransactionEvent") if payload.get("triggerReason") == "TxResumed"]
    ctx.check(
        "TC_E_113: the transaction is resumed with the same id",
        bool(resumed)
        and (resumed[-1].get("transactionInfo") or {}).get("transactionId") == transaction_id,
        f"resumed={resumed}",
    )
    ctx.check_equal(
        "TC_E_113: energy transfer is resumed",
        ((resumed[-1].get("transactionInfo") or {}) if resumed else {}).get("chargingState"),
        "Charging",
    )
    check_station_payloads(ctx, "tc_e_113_cs_21")


def _resumption_config_value(timeout):
    """The station of the resumption cases, with the given TxCtrlr.ResumptionTimeout."""

    def configure(config):
        from dataclasses import replace

        return replace(config, tx_resumption_timeout=timeout, allow_energy_transfer_resumption=True)

    return configure


def _resumed_events(ctx: CaseContext) -> list[dict]:
    return [payload for payload in ctx.payloads("TransactionEvent") if payload.get("triggerReason") == "TxResumed"]


def _ended_after_restart(ctx: CaseContext) -> list[dict]:
    return [
        payload
        for payload in ctx.payloads("TransactionEvent")
        if payload.get("eventType") == "Ended" and payload.get("triggerReason") == "AbnormalCondition"
    ]


@case21(
    id="TC_E_114_CS",
    block="E",
    title="Resuming transaction after interruption - Powerloss - TxResumptionTimeout absent",
    purpose=(
        "A station that does not support resumption boots normally after a power cut and never claims to have "
        "resumed the transaction."
    ),
    requirements="E17.FR.01",
    preconditions="TxCtrlr.ResumptionTimeout is absent",
    assertions=(
        "the station boots after the restart",
        "the station does not claim to have resumed the transaction",
    ),
    fault=FaultSpec(
        name="resumed_without_resumption_support_21",
        description="Claims to resume a transaction although it does not support resumption.",
        expected_case="TC_E_114_CS",
        expected_check="TC_E_114: the station does not claim to have resumed the transaction",
        station_switch="resumed_without_resumption_support",
    ),
    configure=_resumption_config_value(None),
)
async def tc_e_114_cs_21(ctx: CaseContext) -> None:
    await _power_loss_session(ctx, "TC_E_114")
    ctx.check(
        "TC_E_114: the station boots after the restart",
        any(payload.get("reason") == "PowerUp" for payload in ctx.payloads("BootNotification")),
        f"boot reasons={[payload.get('reason') for payload in ctx.payloads('BootNotification')]}",
    )
    ctx.check(
        "TC_E_114: the station does not claim to have resumed the transaction",
        not _resumed_events(ctx),
        f"resumed={_resumed_events(ctx)}",
    )
    check_station_payloads(ctx, "tc_e_114_cs_21")


@case21(
    id="TC_E_115_CS",
    block="E",
    title="Resuming transaction after interruption - Powerloss - TxResumptionTimeout = 0",
    purpose=(
        "With a resumption timeout of zero the transaction cannot be picked up after a power cut, so the station "
        "reports it ended because of the power loss."
    ),
    requirements="E17.FR.01",
    preconditions="TxCtrlr.ResumptionTimeout is 0",
    assertions=(
        "the transaction is reported ended after the restart",
        "the end names the power loss",
        "the station does not claim to have resumed it",
    ),
    fault=FaultSpec(
        name="ended_transaction_not_reported_21",
        description="Keeps a transaction that could not be resumed without telling the CSMS it ended.",
        expected_case="TC_E_115_CS",
        expected_check="TC_E_115: the transaction is reported ended after the restart",
        station_switch="ended_transaction_not_reported",
    ),
    configure=_resumption_config_value(0),
)
async def tc_e_115_cs_21(ctx: CaseContext) -> None:
    await _power_loss_session(ctx, "TC_E_115")
    ended = _ended_after_restart(ctx)
    ctx.check(
        "TC_E_115: the transaction is reported ended after the restart",
        bool(ended),
        f"triggerReasons={[payload.get('triggerReason') for payload in ctx.payloads('TransactionEvent')]}",
    )
    ctx.check_equal(
        "TC_E_115: the end names the power loss",
        ((ended[-1].get("transactionInfo") or {}) if ended else {}).get("stoppedReason"),
        "PowerLoss",
    )
    ctx.check(
        "TC_E_115: the station does not claim to have resumed it",
        not _resumed_events(ctx),
        f"resumed={_resumed_events(ctx)}",
    )
    check_station_payloads(ctx, "tc_e_115_cs_21")


@case21(
    id="TC_E_116_CS",
    block="E",
    title="Resuming transaction after interruption - Powerloss - TxResumptionTimeout expired",
    purpose=(
        "When the outage lasts longer than the resumption timeout the transaction cannot be picked up, and the "
        "station reports it ended because of the power loss."
    ),
    requirements="E17.FR.01, E17.FR.12",
    preconditions="TxCtrlr.ResumptionTimeout 1, an outage longer than that",
    assertions=(
        "the transaction is reported ended after the restart",
        "the end names the power loss",
    ),
    fault=FaultSpec(
        name="expired_transaction_resumed_21",
        description="Picks a transaction up again although the resumption timeout has passed.",
        expected_case="TC_E_116_CS",
        expected_check="TC_E_116: the transaction is reported ended after the restart",
        station_switch="ended_transaction_not_reported",
    ),
    configure=_resumption_config_value(1),
)
async def tc_e_116_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.ev_connected_pre_session(ctx)
    await common.energy_transfer_started(ctx)
    await ctx.cp.power_loss(3.0)
    await ctx.settle(0.6)
    ended = _ended_after_restart(ctx)
    ctx.check(
        "TC_E_116: the transaction is reported ended after the restart",
        bool(ended),
        f"triggerReasons={[payload.get('triggerReason') for payload in ctx.payloads('TransactionEvent')]}",
    )
    ctx.check_equal(
        "TC_E_116: the end names the power loss",
        ((ended[-1].get("transactionInfo") or {}) if ended else {}).get("stoppedReason"),
        "PowerLoss",
    )
    check_station_payloads(ctx, "tc_e_116_cs_21")


@case21(
    id="TC_E_107_CS",
    block="E",
    title="Transactions with fixed cost, energy or time - CS specifies time limit",
    purpose=(
        "The CSMS puts a time limit on a running transaction, the station reports it, and when the time is up the "
        "station reports that the limit was reached and stops the energy flow."
    ),
    requirements="E12.FR.01, E12.FR.02, E12.FR.03",
    preconditions="State is EnergyTransferStarted",
    assertions=(
        "the time limit the CSMS set is reported on the transaction",
        "the changed limit is reported again",
        "the session reports the time limit being reached",
    ),
    fault=FaultSpec(
        name="transaction_limit_not_enforced_21",
        description="Ignores a time limit the CSMS put on the transaction.",
        expected_case="TC_E_107_CS",
        expected_check="TC_E_107: the session reports the time limit being reached",
        station_switch="transaction_limit_not_enforced",
    ),
    timeout=180.0,
    notes=(
        "The document sets 3600 seconds and then 20. The case keeps the second change at a few seconds so it "
        "finishes quickly; the limit itself is the CSMS's to choose, and the rule under test is that the station "
        "reports and enforces it."
    ),
)
async def tc_e_107_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await common.ev_connected_pre_session(ctx)
    await common.energy_transfer_started(ctx)
    # The CSMS answers a TransactionEvent with the limit it wants.
    ctx.csms.set_default("TransactionEvent", {"transactionLimit": {"maxTime": 3600, "currency": "EUR"}})
    await ctx.cp.suspend_evse()
    await ctx.settle(0.6)
    first = [
        payload
        for payload in ctx.payloads("TransactionEvent")
        if payload.get("triggerReason") == "LimitSet"
        and float(((payload.get("transactionInfo") or {}).get("transactionLimit") or {}).get("maxTime") or 0) == 3600
    ]
    ctx.check(
        "TC_E_107: the time limit the CSMS set is reported on the transaction",
        bool(first),
        f"triggerReasons={[payload.get('triggerReason') for payload in ctx.payloads('TransactionEvent')]}",
    )
    ctx.csms.set_default("TransactionEvent", {"transactionLimit": {"maxTime": 5, "currency": "EUR"}})
    await ctx.cp.resume_evse()
    await ctx.settle(0.6)
    second = [
        payload
        for payload in ctx.payloads("TransactionEvent")
        if payload.get("triggerReason") == "LimitSet"
        and float(((payload.get("transactionInfo") or {}).get("transactionLimit") or {}).get("maxTime") or 0) == 5
    ]
    ctx.check(
        "TC_E_107: the changed limit is reported again",
        bool(second),
        f"limits={[((payload.get('transactionInfo') or {}).get('transactionLimit')) for payload in ctx.payloads('TransactionEvent')]}",
    )
    await ctx.settle(6.0)
    reached = [
        payload for payload in ctx.payloads("TransactionEvent") if payload.get("triggerReason") == "TimeLimitReached"
    ]
    ctx.check(
        "TC_E_107: the session reports the time limit being reached",
        bool(reached)
        and ((reached[-1].get("transactionInfo") or {}).get("chargingState")) == "SuspendedEVSE",
        f"reached={reached}",
    )
    check_station_payloads(ctx, "tc_e_107_cs_21")


@case21(
    id="TC_E_105_CS",
    block="E",
    title="Transactions with fixed cost, energy or time - CSMS specifies time limit",
    purpose=(
        "The CSMS sets a time limit on a session as it starts, the station reports it, and a later, shorter limit "
        "is reported and then enforced."
    ),
    requirements="E12.FR.01, E12.FR.02, E12.FR.03",
    preconditions="State is EVConnectedPreSession",
    assertions=(
        "the limit that came with the first event is reported",
        "the shortened limit is reported",
        "the session reports the time limit being reached",
    ),
    fault=FaultSpec(
        name="changed_transaction_limit_ignored_21",
        description="Keeps the first time limit and ignores the shorter one the CSMS sets later.",
        expected_case="TC_E_105_CS",
        expected_check="TC_E_105: the session reports the time limit being reached",
        station_switch="transaction_limit_not_enforced",
    ),
    timeout=180.0,
    notes=(
        "The document uses 3600 seconds and then 300; the case shortens the second limit to a few seconds so it "
        "finishes quickly, and the rule under test is the same."
    ),
)
async def tc_e_105_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    ctx.csms.set_default("TransactionEvent", {"transactionLimit": {"maxTime": 3600, "currency": "EUR"}})
    await common.ev_connected_pre_session(ctx)
    await common.energy_transfer_started(ctx)
    await ctx.settle(0.6)
    limits = [
        float(((payload.get("transactionInfo") or {}).get("transactionLimit") or {}).get("maxTime") or 0)
        for payload in ctx.payloads("TransactionEvent")
    ]
    ctx.check(
        "TC_E_105: the limit that came with the first event is reported",
        any(abs(value - 3600) <= 0.01 for value in limits),
        f"limits={limits}",
    )
    ctx.csms.set_default("TransactionEvent", {"transactionLimit": {"maxTime": 5, "currency": "EUR"}})
    await ctx.cp.suspend_evse()
    await ctx.settle(0.6)
    limits = [
        float(((payload.get("transactionInfo") or {}).get("transactionLimit") or {}).get("maxTime") or 0)
        for payload in ctx.payloads("TransactionEvent")
    ]
    ctx.check(
        "TC_E_105: the shortened limit is reported",
        any(abs(value - 5) <= 0.01 for value in limits),
        f"limits={limits}",
    )
    await ctx.settle(6.0)
    reached = [
        payload for payload in ctx.payloads("TransactionEvent") if payload.get("triggerReason") == "TimeLimitReached"
    ]
    ctx.check(
        "TC_E_105: the session reports the time limit being reached",
        bool(reached),
        f"triggerReasons={[payload.get('triggerReason') for payload in ctx.payloads('TransactionEvent')]}",
    )
    check_station_payloads(ctx, "tc_e_105_cs_21")


@case21(
    id="TC_E_106_CS",
    block="E",
    title="Transactions with fixed cost, energy or time - CS specifies energy limit",
    purpose=(
        "The station reports the energy limit the CSMS puts on a session, and when the session reaches it the "
        "station reports the limit being reached and stops the energy flow."
    ),
    requirements="E11.FR.01, E11.FR.02, E11.FR.03",
    preconditions="State is EnergyTransferStarted",
    assertions=(
        "the energy limit the CSMS set is reported on the transaction",
        "the shortened energy limit is reported",
        "the session reports the energy limit being reached",
    ),
    fault=FaultSpec(
        name="energy_limit_not_enforced_21",
        description="Ignores an energy limit the CSMS put on the transaction.",
        expected_case="TC_E_106_CS",
        expected_check="TC_E_106: the session reports the energy limit being reached",
        station_switch="transaction_limit_not_enforced",
    ),
    timeout=180.0,
    notes=(
        "The document sets 20 kWh and then 2 kWh, which at the station's power would take minutes of real time; "
        "the case keeps the first limit as the document has it and shortens the second to a few watt hours, so the "
        "rule under test is the same and the case finishes in seconds."
    ),
)
async def tc_e_106_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    ctx.cp.device_model.set_value("SampledDataCtrlr", "TxUpdatedInterval", "1")
    await common.ev_connected_pre_session(ctx)
    await common.energy_transfer_started(ctx)
    ctx.csms.set_default("TransactionEvent", {"transactionLimit": {"maxEnergy": 20000, "currency": "EUR"}})
    await ctx.cp.suspend_evse()
    await ctx.settle(0.8)
    limits = [
        float(((payload.get("transactionInfo") or {}).get("transactionLimit") or {}).get("maxEnergy") or 0)
        for payload in ctx.payloads("TransactionEvent")
    ]
    ctx.check(
        "TC_E_106: the energy limit the CSMS set is reported on the transaction",
        any(abs(value - 20000) <= 0.01 for value in limits),
        f"limits={limits}",
    )
    ctx.csms.set_default("TransactionEvent", {"transactionLimit": {"maxEnergy": 30, "currency": "EUR"}})
    await ctx.cp.resume_evse()
    await ctx.settle(0.8)
    limits = [
        float(((payload.get("transactionInfo") or {}).get("transactionLimit") or {}).get("maxEnergy") or 0)
        for payload in ctx.payloads("TransactionEvent")
    ]
    ctx.check(
        "TC_E_106: the shortened energy limit is reported",
        any(abs(value - 30) <= 0.01 for value in limits),
        f"limits={limits}",
    )
    await ctx.settle(8.0)
    reached = [
        payload for payload in ctx.payloads("TransactionEvent") if payload.get("triggerReason") == "EnergyLimitReached"
    ]
    ctx.check(
        "TC_E_106: the session reports the energy limit being reached",
        bool(reached)
        and abs(float(((reached[-1].get("transactionInfo") or {}).get("transactionLimit") or {}).get("maxEnergy") or 0) - 30)
        <= 0.01,
        f"reached={reached}",
    )
    check_station_payloads(ctx, "tc_e_106_cs_21")


@case21(
    id="TC_E_101_CS",
    block="E",
    title="Transactions with fixed cost, energy or time - CSMS calculates costs and CS specifies limit",
    purpose=(
        "A cost limit is entered at the station and the CSMS reports the running cost: the station reports the "
        "limit, keeps charging while the cost is below it, and suspends the session when the cost reaches it."
    ),
    requirements="E16.FR.03, E16.FR.05, E16.FR.06, E16.FR.08, E16.FR.11",
    preconditions="no local cost calculation, TxCtrlr.SupportedLimits contains maxCost",
    assertions=(
        "the cost limit is reported on the transaction",
        "the session keeps going while the cost is below the limit",
        "the session reports the cost limit being reached",
    ),
    fault=FaultSpec(
        name="cost_limit_ignored_21",
        description="Keeps charging past the cost limit the station was given.",
        expected_case="TC_E_101_CS",
        expected_check="TC_E_101: the session reports the cost limit being reached",
        station_switch="cost_limit_ignored",
    ),
)
async def tc_e_101_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    model = ctx.cp.device_model
    model.set_value("TariffCostCtrlr", "Enabled", "false", instance="Cost")
    await common.ev_connected_pre_session(ctx)
    await common.energy_transfer_started(ctx)
    transaction = ctx.cp.transaction
    if transaction is None:
        raise CaseAborted("no running transaction to limit")
    ctx.cp.set_transaction_limit(45.30)
    await ctx.settle(0.6)
    limit_events = [
        payload for payload in ctx.payloads("TransactionEvent") if payload.get("triggerReason") == "LimitSet"
    ]
    ctx.check(
        "TC_E_101: the cost limit is reported on the transaction",
        bool(limit_events)
        and abs(
            float(((limit_events[-1].get("transactionInfo") or {}).get("transactionLimit") or {}).get("maxCost") or 0)
            - 45.30
        )
        <= 0.01
        and "maxTime" not in ((limit_events[-1].get("transactionInfo") or {}).get("transactionLimit") or {})
        and "maxEnergy" not in ((limit_events[-1].get("transactionInfo") or {}).get("transactionLimit") or {}),
        f"limit events={limit_events}",
    )
    await ctx.csms.call(
        "CostUpdated", {"totalCost": 44.30, "transactionId": transaction.transaction_id}
    )
    await ctx.settle(0.4)
    await ctx.cp.suspend_evse()
    await ctx.settle(0.5)
    between = [
        payload
        for payload in ctx.payloads("TransactionEvent")
        if payload.get("triggerReason") not in ("LimitSet", "Started")
        and "transactionLimit" not in (payload.get("transactionInfo") or {})
    ]
    ctx.check(
        "TC_E_101: the session keeps going while the cost is below the limit",
        bool(between)
        and not [p for p in ctx.payloads("TransactionEvent") if p.get("triggerReason") == "CostLimitReached"],
        f"events={[payload.get('triggerReason') for payload in ctx.payloads('TransactionEvent')]}",
    )
    await ctx.cp.resume_evse()
    await ctx.settle(0.3)
    await ctx.csms.call(
        "CostUpdated", {"totalCost": 45.30, "transactionId": transaction.transaction_id}
    )
    await ctx.settle(0.6)
    reached = [
        payload for payload in ctx.payloads("TransactionEvent") if payload.get("triggerReason") == "CostLimitReached"
    ]
    ctx.check(
        "TC_E_101: the session reports the cost limit being reached",
        bool(reached)
        and (reached[-1].get("transactionInfo") or {}).get("chargingState") == "SuspendedEVSE"
        and "transactionLimit" not in (reached[-1].get("transactionInfo") or {}),
        f"reached={reached}",
    )
    check_station_payloads(ctx, "tc_e_101_cs_21")


@case21(
    id="TC_E_108_CS",
    block="E",
    title="Transactions with fixed cost, energy or time - CS calculates costs and specifies limit",
    purpose=(
        "The station prices the session itself and holds a cost limit entered at the station: it reports the "
        "running cost below the limit, then reports the limit being reached and stops the energy flow."
    ),
    requirements="E16.FR.03, E16.FR.05, E16.FR.06, E16.FR.08",
    preconditions="local cost calculation with RunningCost, TxCtrlr.SupportedLimits contains maxCost",
    assertions=(
        "the running cost is reported without a limit",
        "the cost limit is reported on the transaction",
        "the running cost stays below the limit until it is reached",
        "the session reports the cost limit being reached",
    ),
    fault=FaultSpec(
        name="local_cost_limit_ignored_21",
        description="Keeps charging past a cost limit the station holds while pricing the session itself.",
        expected_case="TC_E_108_CS",
        expected_check="TC_E_108: the session reports the cost limit being reached",
        station_switch="cost_limit_ignored",
    ),
    timeout=180.0,
    notes=(
        "The document runs the session at 1.00 per minute against a limit of 2.00, which needs two minutes; the "
        "case keeps the price and shortens the limit so the same rule is reached in seconds."
    ),
)
async def tc_e_108_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    model = ctx.cp.device_model
    model.set_value("TariffCostCtrlr", "Enabled", "true", instance="RunningCost")
    model.set_value("TariffCostCtrlr", "Interval", "1", instance="Cost")
    model.set_value("SampledDataCtrlr", "TxUpdatedInterval", "0")
    answer = await ctx.csms.call(
        "SetDefaultTariff",
        {
            "evseId": 0,
            "tariff": {
                "tariffId": "Test System1",
                "currency": "EUR",
                "chargingTime": {
                    "prices": [{"priceMinute": 1.0}],
                    "taxRates": [{"type": "No Tax", "tax": 0.0}],
                },
                "idleTime": {
                    "prices": [{"priceMinute": 1.0}],
                    "taxRates": [{"type": "No Tax", "tax": 0.0}],
                },
            },
        },
    )
    ctx.check_equal("TC_E_108: the default tariff is accepted", answer.get("status"), "Accepted")
    await common.ev_connected_pre_session(ctx)
    await common.energy_transfer_started(ctx)
    transaction = ctx.cp.transaction
    if transaction is None:
        raise CaseAborted("no running transaction to limit")
    await ctx.collect(["TransactionEvent"], 2.5)
    running = [
        payload
        for payload in ctx.payloads("TransactionEvent")
        if payload.get("triggerReason") == "RunningCost" and "transactionLimit" not in (payload.get("transactionInfo") or {})
    ]
    ctx.check(
        "TC_E_108: the running cost is reported without a limit",
        bool(running)
        and ((running[0].get("costDetails") or {}).get("totalCost") or {}).get("typeOfCost") == "NormalCost",
        f"running={running[:1]}",
    )
    ctx.cp.set_transaction_limit(0.10)
    await ctx.settle(0.6)
    limits = [
        payload for payload in ctx.payloads("TransactionEvent") if payload.get("triggerReason") == "LimitSet"
    ]
    ctx.check(
        "TC_E_108: the cost limit is reported on the transaction",
        bool(limits)
        and abs(float(((limits[-1].get("transactionInfo") or {}).get("transactionLimit") or {}).get("maxCost") or 0) - 0.10)
        <= 0.01,
        f"limit events={limits}",
    )
    await ctx.collect(["TransactionEvent"], 12.0)
    totals = [
        float((((payload.get("costDetails") or {}).get("totalCost") or {}).get("total") or {}).get("exclTax") or 0)
        for payload in ctx.payloads("TransactionEvent")
        if payload.get("triggerReason") == "RunningCost"
    ]
    ctx.check(
        "TC_E_108: the running cost stays below the limit until it is reached",
        any(0.0 < value < 0.10 for value in totals),
        f"running totals={totals}",
    )
    reached = [
        payload for payload in ctx.payloads("TransactionEvent") if payload.get("triggerReason") == "CostLimitReached"
    ]
    ctx.check(
        "TC_E_108: the session reports the cost limit being reached",
        bool(reached) and (reached[-1].get("transactionInfo") or {}).get("chargingState") == "SuspendedEVSE",
        f"reached={reached}",
    )
    check_station_payloads(ctx, "tc_e_108_cs_21")


@case21(
    id="TC_E_102_CS",
    block="E",
    title="Transactions with fixed cost, energy or time - CSMS and CS both specify limits",
    purpose=(
        "The CSMS puts a limit on the session and a lower one is entered at the station: the station reports the "
        "lower limit, and refuses to report one above what the CSMS set."
    ),
    requirements="E13.FR.01, E13.FR.02, E13.FR.03",
    preconditions="State is Authorized, EVConnectedPreSession",
    assertions=(
        "the limit the CSMS set is reported on the transaction",
        "a lower limit entered at the station is reported",
        "a limit above the CSMS limit is not reported",
    ),
    fault=FaultSpec(
        name="limit_above_csms_limit_accepted_21",
        description="Reports a limit higher than the one the CSMS set.",
        expected_case="TC_E_102_CS",
        expected_check="TC_E_102: a limit above the CSMS limit is not reported",
        station_switch="limit_above_csms_limit_accepted",
    ),
)
async def tc_e_102_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    ctx.csms.set_default(
        "TransactionEvent", {"transactionLimit": {"maxEnergy": 20000, "maxTime": 3600, "currency": "EUR"}}
    )
    await common.ev_connected_pre_session(ctx)
    await common.energy_transfer_started(ctx)
    await ctx.settle(0.6)

    def reported() -> list[dict]:
        return [
            payload.get("transactionInfo", {}).get("transactionLimit") or {}
            for payload in ctx.payloads("TransactionEvent")
            if payload.get("triggerReason") == "LimitSet"
        ]

    ctx.check(
        "TC_E_102: the limit the CSMS set is reported on the transaction",
        any(
            abs(float(limit.get("maxEnergy") or 0) - 20000) <= 0.01 and abs(float(limit.get("maxTime") or 0) - 3600) <= 0.01
            for limit in reported()
        ),
        f"limits={reported()}",
    )
    ctx.cp.set_transaction_limit(max_energy=10000)
    await ctx.settle(0.6)
    ctx.check(
        "TC_E_102: a lower limit entered at the station is reported",
        any(
            abs(float(limit.get("maxEnergy") or 0) - 10000) <= 0.01 and abs(float(limit.get("maxTime") or 0) - 3600) <= 0.01
            for limit in reported()
        ),
        f"limits={reported()}",
    )
    ctx.cp.set_transaction_limit(max_energy=40000)
    await ctx.settle(0.6)
    ctx.check(
        "TC_E_102: a limit above the CSMS limit is not reported",
        all(float(limit.get("maxEnergy") or 0) <= 20000 for limit in reported()),
        f"limits={reported()}",
    )
    check_station_payloads(ctx, "tc_e_102_cs_21")


@case21(
    id="TC_E_104_CS",
    block="E",
    title="Transactions with fixed cost, energy or time - CSMS calculates costs and specifies limit",
    purpose=(
        "The CSMS answers the transaction events with the running cost and sets a cost limit: the station reports "
        "the limit, keeps charging below it, and suspends the session when the reported cost passes it."
    ),
    requirements="E16.FR.03, E16.FR.05, E16.FR.06, E16.FR.08",
    preconditions="no local cost calculation, the CSMS reports the cost in its transaction event responses",
    assertions=(
        "the cost limit the CSMS set is reported on the transaction",
        "the session keeps going while the reported cost is below the limit",
        "the session reports the cost limit being reached",
    ),
    fault=FaultSpec(
        name="reported_cost_not_counted_21",
        description="Ignores the running cost the CSMS reports when deciding whether the limit is reached.",
        expected_case="TC_E_104_CS",
        expected_check="TC_E_104: the session reports the cost limit being reached",
        station_switch="cost_limit_ignored",
    ),
)
async def tc_e_104_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    ctx.cp.device_model.set_value("TariffCostCtrlr", "Enabled", "false", instance="Cost")
    ctx.csms.set_default("TransactionEvent", {"transactionLimit": {"maxCost": 99.13, "currency": "EUR"}})
    await common.ev_connected_pre_session(ctx)
    await common.energy_transfer_started(ctx)
    await ctx.settle(0.6)
    limits = [
        payload.get("transactionInfo", {}).get("transactionLimit") or {}
        for payload in ctx.payloads("TransactionEvent")
        if payload.get("triggerReason") == "LimitSet"
    ]
    ctx.check(
        "TC_E_104: the cost limit the CSMS set is reported on the transaction",
        any(abs(float(limit.get("maxCost") or 0) - 99.13) <= 0.01 for limit in limits),
        f"limits={limits}",
    )
    ctx.csms.set_default("TransactionEvent", {"totalCost": 50.34})
    await ctx.cp.suspend_evse()
    await ctx.settle(0.5)
    ctx.check(
        "TC_E_104: the session keeps going while the reported cost is below the limit",
        not [payload for payload in ctx.payloads("TransactionEvent") if payload.get("triggerReason") == "CostLimitReached"],
        f"events={[payload.get('triggerReason') for payload in ctx.payloads('TransactionEvent')]}",
    )
    await ctx.cp.resume_evse()
    await ctx.settle(0.3)
    ctx.csms.set_default("TransactionEvent", {"totalCost": 120.34})
    await ctx.cp.suspend_evse()
    await ctx.settle(0.6)
    reached = [
        payload for payload in ctx.payloads("TransactionEvent") if payload.get("triggerReason") == "CostLimitReached"
    ]
    ctx.check(
        "TC_E_104: the session reports the cost limit being reached",
        bool(reached)
        and (reached[-1].get("transactionInfo") or {}).get("chargingState") == "SuspendedEVSE"
        and "transactionLimit" not in (reached[-1].get("transactionInfo") or {}),
        f"reached={reached}",
    )
    check_station_payloads(ctx, "tc_e_104_cs_21")


@case21(
    id="TC_E_103_CS",
    block="E",
    title="Transactions with fixed cost, energy or time - CS calculates costs and CSMS specifies limit",
    purpose=(
        "The station prices the session itself while the CSMS sets a cost limit: it reports the limit, reports the "
        "running cost, and suspends the session when its own cost reaches the limit."
    ),
    requirements="E14.FR.01, E14.FR.02, E14.FR.03",
    preconditions="local cost calculation with RunningCost, the CSMS sets a cost limit",
    assertions=(
        "the cost limit the CSMS set is reported on the transaction",
        "the running cost is reported below the limit",
        "the session reports the cost limit being reached",
        "the final report carries the cost of the session",
    ),
    fault=FaultSpec(
        name="local_cost_limit_from_csms_ignored_21",
        description="Prices the session itself and ignores the cost limit the CSMS set.",
        expected_case="TC_E_103_CS",
        expected_check="TC_E_103: the session reports the cost limit being reached",
        station_switch="cost_limit_ignored",
    ),
    timeout=180.0,
    notes=(
        "The document's own validation for the final event names triggerReason EnergyLimitReached although the case "
        "is about a cost limit, which contradicts its own steps and its title. The case follows the purpose and the "
        "rest of the document: the station reports CostLimitReached. The document's 120.00 limit at 1.00 per second "
        "would need two minutes, so the case uses a limit of a few cents and keeps the same rule."
    ),
)
async def tc_e_103_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    model = ctx.cp.device_model
    model.set_value("TariffCostCtrlr", "Enabled", "true", instance="RunningCost")
    model.set_value("TariffCostCtrlr", "Interval", "1", instance="Cost")
    model.set_value("SampledDataCtrlr", "TxUpdatedInterval", "0")
    await ctx.csms.call(
        "SetDefaultTariff",
        {
            "evseId": 0,
            "tariff": {
                "tariffId": "Tariff1",
                "currency": "EUR",
                "chargingTime": {
                    "prices": [{"priceMinute": 1.0}],
                    "taxRates": [{"type": "MyTax1", "tax": 0.0}],
                },
                "idleTime": {
                    "prices": [{"priceMinute": 1.0}],
                    "taxRates": [{"type": "MyTax2", "tax": 0.0}],
                },
            },
        },
    )
    ctx.csms.set_default("TransactionEvent", {"transactionLimit": {"maxCost": 0.20, "currency": "EUR"}})
    await common.ev_connected_pre_session(ctx)
    await common.energy_transfer_started(ctx)
    await ctx.settle(0.6)
    limits = [
        payload.get("transactionInfo", {}).get("transactionLimit") or {}
        for payload in ctx.payloads("TransactionEvent")
        if payload.get("triggerReason") == "LimitSet"
    ]
    ctx.check(
        "TC_E_103: the cost limit the CSMS set is reported on the transaction",
        any(abs(float(limit.get("maxCost") or 0) - 0.20) <= 0.01 for limit in limits),
        f"limits={limits}",
    )
    await ctx.collect(["TransactionEvent"], 12.0)
    totals = [
        float((((payload.get("costDetails") or {}).get("totalCost") or {}).get("total") or {}).get("exclTax") or 0)
        for payload in ctx.payloads("TransactionEvent")
        if payload.get("triggerReason") == "RunningCost"
    ]
    ctx.check(
        "TC_E_103: the running cost is reported below the limit",
        any(0.0 < value < 0.20 for value in totals),
        f"running totals={totals}",
    )
    reached = [
        payload for payload in ctx.payloads("TransactionEvent") if payload.get("triggerReason") == "CostLimitReached"
    ]
    ctx.check(
        "TC_E_103: the session reports the cost limit being reached",
        bool(reached) and (reached[-1].get("transactionInfo") or {}).get("chargingState") == "SuspendedEVSE",
        f"reached={reached}",
    )
    ctx.check(
        "TC_E_103: the final report carries the cost of the session",
        bool(reached)
        and ((reached[-1].get("costDetails") or {}).get("totalCost") or {}).get("currency") == "EUR"
        and ((reached[-1].get("costDetails") or {}).get("totalCost") or {}).get("typeOfCost") == "NormalCost",
        f"cost details={reached[-1].get('costDetails') if reached else None}",
    )
    check_station_payloads(ctx, "tc_e_103_cs_21")


@case21(
    id="TC_F_100_CS",
    block="F",
    title="Trigger message - CustomTrigger",
    purpose=(
        "The station reports the custom triggers it serves, serves the one the CSMS asks for, and refuses a custom "
        "trigger it never reported."
    ),
    requirements="F03.FR.01, F03.FR.02",
    preconditions="the station reports at least one custom trigger",
    assertions=(
        "the station reports the custom triggers it serves",
        "a custom trigger it reported is served",
        "a custom trigger it never reported is refused",
    ),
    fault=FaultSpec(
        name="custom_trigger_unknown_accepted_21",
        description="Accepts a custom trigger it never reported.",
        expected_case="TC_F_100_CS",
        expected_check="TC_F_100: a custom trigger it never reported is refused",
        station_switch="custom_trigger_unknown_accepted",
    ),
)
async def tc_f_100_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    answer = await ctx.csms.call(
        "GetVariables",
        {
            "getVariableData": [
                {"component": {"name": "CustomizationCtrlr"}, "variable": {"name": "CustomTriggers"}}
            ]
        },
    )
    result = (answer.get("getVariableResult") or [{}])[0]
    offered = str(result.get("attributeValue") or "")
    ctx.check(
        "TC_F_100: the station reports the custom triggers it serves",
        (result.get("component") or {}).get("name") == "CustomizationCtrlr"
        and (result.get("variable") or {}).get("name") == "CustomTriggers"
        and bool(offered.strip()),
        f"result={result}",
    )
    first = offered.split(",")[0].strip()
    served = await ctx.csms.call(
        "TriggerMessage", {"requestedMessage": "CustomTrigger", "customTrigger": first}
    )
    ctx.check_equal("TC_F_100: a custom trigger it reported is served", served.get("status"), "Accepted")
    await ctx.settle(0.4)
    unknown = await ctx.csms.call(
        "TriggerMessage", {"requestedMessage": "CustomTrigger", "customTrigger": "not-a-trigger-9f3a"}
    )
    ctx.check_equal(
        "TC_F_100: a custom trigger it never reported is refused", unknown.get("status"), "NotImplemented"
    )
    check_station_payloads(ctx, "tc_f_100_cs_21")


async def _display_held(ctx: CaseContext) -> dict[int, dict]:
    """What the station says it holds, read the way this run can read it.

    The suite's own station keeps its display memory in an attribute; a station reached over
    the wire is asked with GetDisplayMessages and answers with NotifyDisplayMessages. The
    o_display block already reads it both ways for this reason, so the read lives there
    rather than a second copy here.
    """
    return await _o_display._held(ctx)


@case21(
    id="TC_O_101_CS",
    block="O",
    title="Set Display Message - Language preference of the EV Driver",
    purpose=(
        "The driver's language comes with the authorization, and a message that carries a translation is shown in "
        "that language rather than the default one."
    ),
    requirements="O03.FR.05, O03.FR.06",
    preconditions="the CSMS answers the authorization with the driver's language",
    assertions=(
        "the station takes the driver's language from the authorization",
        "the message is shown in the driver's language",
    ),
    fault=FaultSpec(
        name="display_language_preference_ignored_21",
        description="Shows the default message text although the driver's language is known and translated.",
        expected_case="TC_O_101_CS",
        expected_check="TC_O_101: the message is shown in the driver's language",
        station_switch="display_language_preference_ignored",
    ),
    notes=(
        "The document checks the display by visual inspection. The case checks the station's own display state "
        "instead, which is the same fact without a human looking at a screen."
    ),
)
async def tc_o_101_cs_21(ctx: CaseContext) -> None:
    await common.booted(ctx)
    ctx.csms.set_default(
        "Authorize", {"idTokenInfo": {"status": "Accepted", "language1": "de"}}
    )
    await ctx.cp.present_token(ctx.cp.cfg.valid_id_token)
    await ctx.settle(0.3)
    if not hasattr(ctx.cp, "driver_language"):
        ctx.skip(
            "the driver's language is state the station keeps to itself: a real station would "
            "have to report the language it took from the authorization - a GetVariables read "
            "or an event carrying it - before this case can check that it took it"
        )
    ctx.check_equal(
        "TC_O_101: the station takes the driver's language from the authorization",
        ctx.cp.driver_language.get(ctx.cp._key()),
        "de",
    )
    answer = await ctx.csms.call(
        "SetDisplayMessage",
        {
            "message": {
                "id": 101,
                "priority": "InFront",
                "message": {"language": "en", "format": "ASCII", "content": "DefaultContent"},
                "messageExtra": [{"language": "de", "format": "ASCII", "content": "ContentInCustomerLanguage1"}],
            }
        },
    )
    ctx.check_equal("TC_O_101: the message is accepted", answer.get("status"), "Accepted")
    held = await _display_held(ctx)
    stored = held.get(101) or {}
    carried = stored.get("message") or {}
    content = (carried[0] if isinstance(carried, list) else carried).get("content")
    ctx.check_equal(
        "TC_O_101: the message is shown in the driver's language", content, "ContentInCustomerLanguage1"
    )
    check_station_payloads(ctx, "tc_o_101_cs_21")
