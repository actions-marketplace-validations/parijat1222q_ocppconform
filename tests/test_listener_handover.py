"""A case that opens a CSMS listener closes it, and the offline cases take away the real one.

TC_B_45_CS stores a second network profile and moves the station onto a second listener. It left
that listener open, so for the rest of the run the station was not on listeners[0] while the
offline cases went on assuming it was: E_29 and E_33 closed a socket nobody was on, the station
never noticed, no boot followed, and the two checks that read the queued-question answer failed
on the default. Two cases passed alone and failed in a subset, which is how it survived.
"""

from __future__ import annotations

import asyncio
import unittest

from ocppconform import actions, runner21
from ocppconform.cp21 import ChargePoint21Config, ReferenceChargePoint21
from ocppconform.cases21 import all_cases21


async def _run(cases, port):
    url = f"ws://127.0.0.1:{port}/CP001"
    verdict = {}

    def show(case_result):
        verdict[case_result.case.id] = (case_result.status, [c.name for c in case_result.checks if not c.ok])

    suite = runner21.SuiteRunner21(case_timeout=45, case_timeout_explicit=True,
                               cp_config=ChargePoint21Config(identity="CP001"), on_case=show)
    station = ReferenceChargePoint21(ChargePoint21Config(identity="CP001"))
    server = actions.ActionServer(station, asyncio.get_running_loop())
    server.start()

    async def dial():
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


class ListenerHandoverTest(unittest.TestCase):
    def test_e_29_still_finds_the_station_after_b_45(self) -> None:
        table = {c.id: c for c in all_cases21()}
        verdict = asyncio.run(_run([table["TC_B_45_CS"], table["TC_E_29_CS"]], 9531))
        self.assertEqual("pass", verdict["TC_B_45_CS"][0], verdict["TC_B_45_CS"][1])
        self.assertEqual("pass", verdict["TC_E_29_CS"][0], verdict["TC_E_29_CS"][1])


if __name__ == "__main__":
    unittest.main()
