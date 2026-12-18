"""The V2X powers a case can vouch for.

The suite's own reference station takes the EV's power from its configuration
(`ChargePointConfig.v2x_max_charge_power` and `v2x_max_discharge_power`), so a case that
drives it knows what the EV asked for and can compare the needs the station forwards
with those numbers.

Against a real station the EV belongs to the station: the CSMS sees whatever that EV
said, and the power rating is the product's, not the suite's. The honest check left is
that the station forwarded a charge power and a discharge power at all, in watts, which
is what these cases assert when the station is not the suite's own.
"""

from __future__ import annotations

from ..case import CaseContext


def _positive(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


def powers_match(ctx: CaseContext, parameters: dict | None, *, discharge: bool = True) -> bool:
    """Whether the V2X powers in the needs the station forwarded are what this run can check.

    On the suite's own station the numbers are the EV's configured ones, exactly. On a real
    station they are the EV's own, so the case checks that a charge power is present and, when
    the needs are a bidirectional transfer, that a discharge power is present too.
    """
    parameters = parameters or {}
    charge = parameters.get("maxChargePower")
    stored = parameters.get("maxDischargePower")
    if getattr(ctx.cp, "external", False):
        return _positive(charge) and (_positive(stored) if discharge else "maxDischargePower" not in parameters)
    expected_charge = ctx.cp.cfg.v2x_max_charge_power
    expected_discharge = ctx.cp.cfg.v2x_max_discharge_power
    if discharge:
        return charge == expected_charge and stored == expected_discharge
    return charge == expected_charge and "maxDischargePower" not in parameters
