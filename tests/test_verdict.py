"""A run where nothing executed is not a pass.

Every case can skip: external mode skips the ones that need hands, a station's own state,
or a controlled boot.  A report that prints PASS over zero executed cases is the second
false pass a conformance tool must not produce, so the verdict, the three report formats
and the exit code all keep "nothing ran" apart from "passed".
"""

from __future__ import annotations

from ocppconform.ports import free_port

import asyncio
import unittest

from ocppconform import cli, report
from ocppconform.case import Case
from ocppconform.cp import ChargePointConfig, ReferenceChargePoint
from ocppconform.runner import SuiteRunner


def _skipping_case() -> Case:
    async def run(ctx) -> None:
        ctx.skip("this case always skips, on purpose")

    return Case(id="TC_T_09_CS", title="skips", part6="test", purpose="test", run=run)


class NoResultTest(unittest.TestCase):
    def _run(self):
        async def main():
            runner = SuiteRunner(case_timeout=10)
            url = f"ws://127.0.0.1:{free_port()}/CP001"
            cp = ReferenceChargePoint(ChargePointConfig(identity="CP001"))

            async def station() -> None:
                await asyncio.sleep(0.5)
                await cp.connect(url)
                await cp.boot()

            task = asyncio.create_task(station())
            try:
                return await runner.run_external([_skipping_case()], url, connect_timeout=10)
            finally:
                task.cancel()
                await cp.close()

        return asyncio.run(main())

    def test_an_all_skipped_run_is_no_result_in_json_markdown_and_html(self) -> None:
        result = self._run()
        self.assertEqual(result.summary["skipped"], 1)
        self.assertEqual(result.summary["ran"], 0)
        self.assertEqual(result.verdict, "no-result")
        self.assertEqual(result.to_dict()["verdict"], "no-result")
        markdown = report.render_markdown(result)
        self.assertIn("Verdict: NO RESULT", markdown)
        self.assertNotIn("Verdict: PASS", markdown)
        html = report.render_html(result)
        self.assertIn("NO RESULT", html)
        self.assertNotIn("PASS -", html)

    def test_the_exit_code_says_no_result_rather_than_zero(self) -> None:
        result = self._run()
        self.assertEqual(cli._exit_for(result), cli.EXIT_NO_RESULT)
        self.assertEqual(cli.EXIT_NO_RESULT, 3)


if __name__ == "__main__":
    unittest.main()
