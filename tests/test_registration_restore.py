"""A case that leaves the station registered Rejected does not poison the next case's boot.

TC_B_30_CS is about a station whose boot the CSMS refuses: it sets the CSMS to answer
BootNotification with Rejected, power-cycles the station and checks that it reports Rejected and
answers the CSMS's requests with CALLERROR SecurityError. That is the state the case is about, and
it is correct for the case to leave the station in it.

What was not correct is that nothing put the station back. The next case that boots met a station
still answering CALLERROR to everything, and its own "the boot is Accepted" check failed on a
verdict the case before it earned - fourteen cases in a row in the 2.0.1 mandatory subset, from
one case that had never run in sequence before the power-cycle work turned its skip into a run.

Two things had to change, and the test fails if either goes back: the restore returns a station
whose registration is not Accepted to Accepted through the rig's power cycle, and boot() no longer
answers this case's question with a boot frame from an earlier case.
"""

from __future__ import annotations

import asyncio
import unittest

from ocppconform import actions
from ocppconform.cases import all_cases
from ocppconform.cp import ChargePointConfig, ReferenceChargePoint
from ocppconform.runner import SuiteRunner


async def _run(cases, port: int) -> dict:
    url = f"ws://127.0.0.1:{port}/CP001"
    suite = SuiteRunner(
        case_timeout=60,
        case_timeout_explicit=True,
        cp_config=ChargePointConfig(identity="CP001"),
    )
    station = ReferenceChargePoint(ChargePointConfig(identity="CP001"))
    server = actions.ActionServer(station, asyncio.get_running_loop())
    server.start()

    async def dial() -> None:
        await asyncio.sleep(0.4)
        await station.connect(url)
        await station.boot()

    task = asyncio.create_task(dial())
    try:
        result = await suite.run_external(cases, url, connect_timeout=20, actions_url=server.url)
    finally:
        task.cancel()
        await station.close()
        server.stop()
    return {
        item.case.id: (item.status, [check.name for check in item.checks if not check.ok])
        for item in result.cases
    }


class RegistrationRestoreTest(unittest.TestCase):
    def test_the_case_after_a_rejected_boot_still_boots(self) -> None:
        table = {case.id: case for case in all_cases()}
        verdict = asyncio.run(
            _run([table["TC_B_30_CS"], table["TC_B_06_CS"]], 9541)
        )
        self.assertEqual("pass", verdict["TC_B_30_CS"][0], verdict["TC_B_30_CS"][1])
        self.assertEqual(
            "pass",
            verdict["TC_B_06_CS"][0],
            "the case after a Rejected boot was judged on that boot: "
            f"{verdict['TC_B_06_CS'][1]}",
        )


if __name__ == "__main__":
    unittest.main()
