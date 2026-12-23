"""A device-model value a case set is the station's own value again for the next case.

One connection carries the whole run, so a value a case changed through its configure
hook - an interval, a mode, a switch - would otherwise still be set when the next case
starts, and that case would run against a station somebody else configured.
"""

from __future__ import annotations

from ocppconform.ports import free_port

import asyncio
import unittest
from dataclasses import replace

from ocppconform.case import Case
from ocppconform.cp import ChargePointConfig, ReferenceChargePoint
from ocppconform.runner import SuiteRunner

COMPONENT = "OCPPCommCtrlr"
VARIABLE = "HeartbeatInterval"
CHANGED = "17"


def _configure(config):
    return replace(config, variables={**config.variables, (COMPONENT, VARIABLE): CHANGED})


async def _uses_the_changed_value(ctx) -> None:
    answer = await ctx.send(
        "GetVariables",
        {"getVariableData": [{"component": {"name": COMPONENT}, "variable": {"name": VARIABLE}}]},
    )
    value = ((answer.get("getVariableResult") or [{}])[0]).get("attributeValue")
    ctx.check_equal("the case sees the value it configured", value, CHANGED)


async def _expects_the_stations_own_value(ctx) -> None:
    answer = await ctx.send(
        "GetVariables",
        {"getVariableData": [{"component": {"name": COMPONENT}, "variable": {"name": VARIABLE}}]},
    )
    value = ((answer.get("getVariableResult") or [{}])[0]).get("attributeValue")
    own = ctx.cp.device_model.get_value(COMPONENT, VARIABLE)
    ctx.check_equal("the next case sees the station's own value again", value, own)


class DeviceModelRestoreTest(unittest.TestCase):
    def test_a_configured_value_is_put_back_between_cases(self) -> None:
        async def main() -> dict[str, str]:
            runner = SuiteRunner(case_timeout=10)
            url = f"ws://127.0.0.1:{free_port()}/CP001"
            cp = ReferenceChargePoint(ChargePointConfig(identity="CP001"))

            async def station() -> None:
                await asyncio.sleep(0.5)
                await cp.connect(url)
                await cp.boot()

            first = Case(
                id="TC_T_21_CS",
                title="configures",
                part6="test",
                purpose="test",
                run=_uses_the_changed_value,
                configure=_configure,
            )
            second = Case(id="TC_T_22_CS", title="reads", part6="test", purpose="test", run=_expects_the_stations_own_value)

            task = asyncio.create_task(station())
            try:
                result = await runner.run_external([first, second], url, connect_timeout=10)
            finally:
                task.cancel()
                await cp.close()
            return {item.case.id: item.status for item in result.cases}

        statuses = asyncio.run(main())
        self.assertEqual(statuses["TC_T_21_CS"], "pass")
        self.assertEqual(
            statuses["TC_T_22_CS"],
            "pass",
            "the value the first case configured was still set when the second case ran",
        )


if __name__ == "__main__":
    unittest.main()
