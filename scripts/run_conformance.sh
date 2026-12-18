#!/bin/sh
# The engine behind the composite action in action.yml.
#
# The action hands its inputs over as INPUT_* environment variables, the names a
# JavaScript action would read, so this file runs unchanged from a workflow, from a
# checkout, and from the test suite:
#
#   INPUT_CASES="TC_A_01_CS TC_B_01_CS" OCPPCONFORM_CLI="python3 -m ocppconform" \
#     PYTHONPATH=src sh scripts/run_conformance.sh
#
# The exit status is the suite's own, so a pipeline reads the same number here as it
# would from `ocppconform ci`:
#
#   0  the run finished and the suite's exit status says green
#   1  a case failed or errored
#   2  a regression against --baseline (only with fail-on-regression)
#   3  the document has charge-point cases the suite does not implement
#      (only with require-coverage)
#
# Any other status means this script or the CLI did not get as far as a verdict, and
# the message below says so rather than leaving a red pipeline unexplained.
set -eu

: "${INPUT_PROTOCOL:=2.0.1}"
: "${INPUT_CASES:=}"
: "${INPUT_BLOCK:=}"
: "${INPUT_FAULTS:=}"
: "${INPUT_CONFIG:=}"
: "${INPUT_PICS:=}"
: "${INPUT_BASELINE:=}"
: "${INPUT_FAIL_ON_REGRESSION:=false}"
: "${INPUT_REQUIRE_COVERAGE:=false}"
: "${INPUT_FAIL_ON:=red}"
: "${INPUT_CONCURRENCY:=}"
: "${INPUT_CASE_TIMEOUT:=}"
: "${INPUT_OUT:=ocppconform-report}"
: "${INPUT_JUNIT:=}"
: "${INPUT_QUIET:=false}"

is_true() {
    case "$1" in
        true|True|TRUE|yes|Yes|1) return 0 ;;
        *) return 1 ;;
    esac
}

die() {
    echo "ocppconform: $1" >&2
    exit 64
}

# A command line rather than a path, so an installed console script and a checkout
# that is not installed ("python3 -m ocppconform") both work. The word splitting is
# the point of the variable, so it is left unquoted on purpose.
run_cli() {
    if [ -n "${OCPPCONFORM_CLI:-}" ]; then
        # shellcheck disable=SC2086
        ${OCPPCONFORM_CLI} "$@"
    else
        ocppconform "$@"
    fi
}

# What the run found, read from the report rather than inferred from the exit status:
# with fail-on: none a red run exits 0, so the status alone would call it green.
# Prints "<verdict> <total> <passed> <failed> <errors>".
read_report() {
    "${PYTHON:-python3}" - "$1" <<'PY'
import json
import sys

try:
    summary = json.load(open(sys.argv[1], encoding="utf-8"))["summary"]
except Exception:
    print("unknown 0 0 0 0")
else:
    failed = int(summary.get("failed", 0))
    errors = int(summary.get("errors", 0))
    print(
        "red" if failed or errors else "green",
        int(summary.get("total", 0)),
        int(summary.get("passed", 0)),
        failed,
        errors,
    )
PY
}

# The flags this script builds are the ones `ocppconform ci` documents; the action's
# inputs are checked against them by tests/test_action.py, so an option renamed in the
# CLI cannot leave the action passing a flag that no longer exists.
set -- ci --protocol "$INPUT_PROTOCOL" --out "$INPUT_OUT" --fail-on "$INPUT_FAIL_ON"

for case_id in $(printf '%s' "$INPUT_CASES" | tr ',' ' '); do
    set -- "$@" --case "$case_id"
done

for fault_name in $(printf '%s' "$INPUT_FAULTS" | tr ',' ' '); do
    set -- "$@" --fault "$fault_name"
done

if [ -n "$INPUT_BLOCK" ]; then
    set -- "$@" --block "$INPUT_BLOCK"
fi

if [ -n "$INPUT_CONFIG" ]; then
    [ -f "$INPUT_CONFIG" ] || die "config file not found: $INPUT_CONFIG"
    set -- "$@" --config "$INPUT_CONFIG"
fi

if [ -n "$INPUT_PICS" ]; then
    [ -f "$INPUT_PICS" ] || die "capability declaration not found: $INPUT_PICS"
    set -- "$@" --pics "$INPUT_PICS"
fi

if [ -n "$INPUT_BASELINE" ]; then
    [ -f "$INPUT_BASELINE" ] || die "baseline report not found: $INPUT_BASELINE"
    set -- "$@" --baseline "$INPUT_BASELINE"
fi

if is_true "$INPUT_FAIL_ON_REGRESSION"; then
    [ -n "$INPUT_BASELINE" ] || die "fail-on-regression needs a baseline report to compare against"
    set -- "$@" --fail-on-regression
fi

if is_true "$INPUT_REQUIRE_COVERAGE"; then
    set -- "$@" --require-coverage
fi

if [ -n "$INPUT_CONCURRENCY" ]; then
    set -- "$@" --concurrency "$INPUT_CONCURRENCY"
fi

if [ -n "$INPUT_CASE_TIMEOUT" ]; then
    set -- "$@" --case-timeout "$INPUT_CASE_TIMEOUT"
fi

if [ -n "$INPUT_JUNIT" ]; then
    set -- "$@" --junit "$INPUT_JUNIT"
fi

if is_true "$INPUT_QUIET"; then
    set -- "$@" --quiet
fi

status=0
run_cli "$@" || status=$?

junit_path="${INPUT_JUNIT:-$INPUT_OUT/junit.xml}"
report_json="$INPUT_OUT/suite.json"

counts="unknown 0 0 0 0"
if [ -f "$report_json" ]; then
    counts=$(read_report "$report_json")
fi
set -- $counts
found=$1
total=$2
passed=$3
failed=$4
errors=$5

case "$status" in
    0|1)
        verdict=$found
        ;;
    2)
        verdict=regression
        ;;
    3)
        verdict=incomplete
        ;;
    *)
        verdict=error
        ;;
esac

case "$verdict" in
    green) meaning="every selected case passed" ;;
    red) meaning="a case failed or errored" ;;
    regression) meaning="a regression against the baseline" ;;
    incomplete) meaning="the document has charge-point cases this suite does not implement" ;;
    *) meaning="the suite did not reach a verdict" ;;
esac

tally="$passed of $total cases passed"
if [ "$failed" != 0 ] || [ "$errors" != 0 ]; then
    tally="$tally, $failed failed, $errors errors"
fi

if [ -n "${GITHUB_OUTPUT:-}" ]; then
    {
        echo "verdict=$verdict"
        echo "report=$INPUT_OUT"
        echo "junit=$junit_path"
        echo "exit-code=$status"
        echo "passed=$passed"
        echo "total=$total"
    } >> "$GITHUB_OUTPUT"
fi

if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
    {
        echo "### ocppconform: $verdict"
        echo ""
        echo "$meaning. $tally (exit $status)."
        echo ""
        echo "Reports: \`$INPUT_OUT\` (JSON, Markdown, HTML) and \`$junit_path\`."
    } >> "$GITHUB_STEP_SUMMARY"
fi

echo "ocppconform: $verdict - $meaning. $tally (exit $status); reports in $INPUT_OUT"
exit "$status"
