"""One connection, one run: a frame from an earlier case must not answer a later one.

In external mode every case shares the station's single connection, so the station's
startup frames and every earlier case's frames sit on the same trace.  These tests run
three synthetic cases over a real socket against the suite's own reference station: the
first does nothing, the second proves the case window and the connection record are two
different things, and the third must fail because the station sent it nothing.
"""

from __future__ import annotations

from ocppconform.ports import free_port

import asyncio
import unittest

from ocppconform.case import Case
from ocppconform.cp import ChargePointConfig, ReferenceChargePoint
from ocppconform.runner import SuiteRunner


def _case(case_id: str, run) -> Case:
    return Case(id=case_id, title=case_id, part6="test", purpose="test", run=run)


class CumulativeFramesTest(unittest.TestCase):
    def test_a_frame_from_an_earlier_case_cannot_answer_a_later_one(self) -> None:
        async def main() -> dict[str, str]:
            runner = SuiteRunner(case_timeout=10)
            url = f"ws://127.0.0.1:{free_port()}/CP001"
            cp = ReferenceChargePoint(ChargePointConfig(identity="CP001"))

            async def first(ctx) -> None:
                ctx.check("the first case runs", True)

            async def second(ctx) -> None:
                ctx.check(
                    "the case window holds none of the station's startup frames",
                    not ctx.cp_calls("StatusNotification"),
                    f"window={len(ctx.cp_calls('StatusNotification'))}",
                )
                ctx.check(
                    "the connection record still holds them for the boot helper",
                    bool(ctx.cp.connection_calls("StatusNotification")),
                    "the startup status reports are gone from the connection record",
                )

            async def third(ctx) -> None:
                ctx.check(
                    "a later case is not answered by an earlier case's frames",
                    bool(ctx.cp_calls("StatusNotification")),
                    f"frames={len(ctx.cp_calls('StatusNotification'))}",
                )

            cases = [
                _case("TC_T_01_CS", first),
                _case("TC_T_02_CS", second),
                _case("TC_T_03_CS", third),
            ]

            async def station() -> None:
                await asyncio.sleep(0.5)
                await cp.connect(url)
                await cp.boot()

            task = asyncio.create_task(station())
            try:
                result = await runner.run_external(cases, url, connect_timeout=10)
            finally:
                task.cancel()
                await cp.close()
            return {item.case.id: item.status for item in result.cases}

        statuses = asyncio.run(main())
        self.assertEqual(statuses["TC_T_01_CS"], "pass")
        self.assertEqual(statuses["TC_T_02_CS"], "pass", "the case window or the connection record is wrong")
        self.assertEqual(
            statuses["TC_T_03_CS"],
            "fail",
            "a case that saw nothing passed on frames an earlier case caused",
        )


if __name__ == "__main__":
    unittest.main()
