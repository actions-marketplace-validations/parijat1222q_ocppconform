#!/bin/sh
# Everything a commit has to pass, in one command that stops at the first failure.
#
# The rule this enforces: a tarball or a commit is only as good as the last full
# run, and a run that is not checked for its exit status is not a run at all.
set -eu

cd "$(dirname "$0")/.."
: "${PYTHON:=python3}"
export PYTHONPATH=src

echo "== unittest"
"$PYTHON" -m unittest discover -s tests

echo "== 2.0.1 suite, concurrency 8"
"$PYTHON" -m ocppconform ci --quiet --concurrency 8 --out "${OUT:-/tmp/verify-201}"

echo "== 1.6 suite"
"$PYTHON" -m ocppconform ci --quiet --protocol 1.6 --out "${OUT:-/tmp/verify-16}"

echo "== 2.1 cases"
"$PYTHON" - <<'PY'
import asyncio
from ocppconform import runner21
from ocppconform.faults import build

cases = runner21.register_all()
failed = []

async def main() -> None:
    for case in cases:
        result = await runner21.SuiteRunner21(case_timeout=40).run_case(case)
        if result.status != "pass":
            failed.append((case.id, result.status, result.error))
        if case.fault is not None:
            faulted = await runner21.SuiteRunner21(
                case_timeout=40, faults=build([case.fault.name])
            ).run_case(case)
            caught = any(case.fault.expected_check in check.name for check in faulted.checks if not check.ok)
            if not caught:
                failed.append((case.id, "fault-not-caught", case.fault.name))

asyncio.run(main())
print(f"2.1: {len(cases)} cases checked")
for item in failed:
    print("FAILED", *item)
raise SystemExit(1 if failed else 0)
PY

echo "== all green"
