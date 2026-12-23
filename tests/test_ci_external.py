"""`ocppconform ci` has to run where the configuration points it.

A pipeline runs `ci --config station.toml`. When that file names a station through
run.external_url, the run has to reach that station: it used to load the setting and never
read it, so the job went green off the reference simulator without touching the charge point
the pipeline was there to test. A green line over a station nobody tested is worse than a red
one, because nobody goes looking.
"""

from __future__ import annotations

from ocppconform.ports import free_port

import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from ocppconform import cli
from ocppconform.cp import ChargePointConfig, ReferenceChargePoint


def _args(*argv: str):
    return cli.build_parser().parse_args(list(argv))


class CiExternalTest(unittest.TestCase):
    def test_a_config_that_names_a_station_is_run_against_that_station(self) -> None:
        async def main() -> tuple[int, dict]:
            with tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / "reports"
                config = Path(tmp) / "station.toml"
                url = f"ws://127.0.0.1:{free_port()}/CP001"
                config.write_text(
                    f'[run]\nexternal_url = "{url}"\nexternal_wait = 10\nout = "{out}"\n',
                    encoding="utf-8",
                )
                station = ReferenceChargePoint(ChargePointConfig(identity="CP001"))

                async def dial_in() -> None:
                    await asyncio.sleep(0.5)
                    await station.connect(url)
                    await station.boot()

                task = asyncio.create_task(dial_in())
                try:
                    code = await cli._cmd_ci(
                        _args("ci", "--config", str(config), "--case", "TC_A_01_CS", "--quiet")
                    )
                finally:
                    await task
                    await station.close()
                return code, json.loads((out / "suite.json").read_text(encoding="utf-8"))

        code, suite = asyncio.run(main())
        self.assertEqual("external", suite.get("run", {}).get("mode"), "the run has to be the external one the config asked for")
        self.assertEqual(1, suite["summary"]["total"])
        self.assertEqual(1, suite["summary"]["passed"], suite)
        # The exit code is not this test's subject: a rigless external run also reports the
        # connector reset it cannot perform (exit 4), while the case itself passed. What is
        # asserted here is that the run went to the station the config named.
        self.assertNotEqual(1, code, suite)

    def test_a_station_that_never_dials_in_is_not_a_green_run(self) -> None:
        async def main() -> tuple[int, dict]:
            with tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / "reports"
                config = Path(tmp) / "station.toml"
                # Nothing listens here: the point is that a run pointed at a station which
                # never arrives cannot report the simulator's pass as the station's.
                url = f"ws://127.0.0.1:{free_port()}/CP001"
                config.write_text(
                    f'[run]\nexternal_url = "{url}"\nexternal_wait = 1\nout = "{out}"\n',
                    encoding="utf-8",
                )
                code = await cli._cmd_ci(
                    _args("ci", "--config", str(config), "--case", "TC_A_01_CS", "--quiet")
                )
                written = out / "suite.json"
                suite = json.loads(written.read_text(encoding="utf-8")) if written.exists() else {}
                return code, suite

        code, suite = asyncio.run(main())
        self.assertNotEqual(0, code, "a station that never connected cannot be a green run")
        self.assertNotEqual(1, suite.get("summary", {}).get("passed"), suite)


if __name__ == "__main__":
    unittest.main()
