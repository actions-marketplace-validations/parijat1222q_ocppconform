# The GitHub Action

One step in a workflow, and the charge-point conformance suite runs there:

```yaml
name: conformance

on:
  push:
    branches: [main]
  pull_request:

jobs:
  ocpp:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - uses: parijat1222q/ocppconform@v1
        with:
          protocol: 2.0.1
          concurrency: 8

      - name: Keep the report on the run page
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: ocppconform-junit
          path: ocppconform-report/junit.xml
```

The action sets Python up, installs the suite **from the ref you pinned** rather than
from an index, runs `ocppconform ci`, writes `suite.json` and `junit.xml`,
uploads them as an artifact even when the run fails, and fails the job when a case
fails. The step summary on the run page carries the verdict and where the
reports are.

Nothing here needs a token or a checkout of this repository. The step above works in
a workflow with no `permissions` block at all.

## What a red run looks like

A failing case fails the job, and the log names the assertion that failed and the
message it saw:

```
FAIL  TC_B_01_CS   18/21 checks  Cold Boot Charging Station - Accepted
        failed: the first charge-point message is a BootNotificationRequest - first was 'StatusNotification'
```

The same failure is in `junit.xml` as a failed testcase with that message, so the
GitHub checks page shows it without opening the log.

To see the suite notice a station getting a case wrong, inject one of its faults.
Every case declares one, and `ocppconform faults` lists them:

```yaml
      - uses: parijat1222q/ocppconform@v1
        with:
          cases: TC_B_01_CS
          faults: status_before_boot
          fail-on: none
```

That run is red on purpose, and `fail-on: none` keeps the pipeline green while the
report shows the three checks the fault broke. It is the cheapest way to prove to
yourself that a green run means something.

## Inputs

| Input | Default | What it does |
| --- | --- | --- |
| `protocol` | `2.0.1` | Document to test: `2.0.1`, `2.1` or `1.6`. |
| `cases` | empty | Case ids or id prefixes, separated by spaces or commas. Empty runs the whole document. |
| `block` | empty | Only these blocks, comma separated, e.g. `B,C`. |
| `faults` | empty | Faults to inject, comma separated, as `ocppconform faults` names them. |
| `config` | empty | Path to an `ocppconform.toml` or `.json` with the station facts: identity, EVSE and connector layout, idTokens, heartbeat, security profile, certificate paths, mock CSMS answers. |
| `pics` | empty | Path to a capability declaration. Cases it leaves untestable are reported by id, with the capability each needs. |
| `baseline` | empty | Path to a `suite.json` from an earlier build. |
| `fail-on-regression` | `false` | With `baseline`: exit 2 on a regression between the two builds rather than 1 on any red case. |
| `require-coverage` | `false` | Exit 3 when the document defines charge-point cases the suite does not implement. |
| `fail-on` | `red` | `none` always exits 0, for a report-only run. |
| `concurrency` | empty | Cases in parallel. Empty uses the CPU count, capped at 8. |
| `case-timeout` | empty | Seconds per case. Empty uses the configured 60. |
| `out` | `ocppconform-report` | Report directory, holding `suite.json` and `junit.xml`. |
| `junit` | empty | JUnit path. Empty writes `<out>/junit.xml`. |
| `quiet` | `false` | `true` leaves the one-line-per-case progress out of the log. |
| `python-version` | `3.10` | Python for the run. The suite needs 3.10 or newer. |
| `artifact-name` | `ocppconform-report` | Name of the uploaded artifact. |

Two things about the artifact: it is uploaded even when the run fails, and a second use
of the action in the same job replaces the first run's artifact, because a workflow
cannot hold two artifacts of the same name. Give `artifact-name` a different value per
step if you want to keep both.

## Outputs

| Output | What it is |
| --- | --- |
| `verdict` | `green`, `red`, `regression`, `incomplete`, or `error` when no verdict was reached. |
| `report` | The report directory: `suite.json` and `junit.xml`. |
| `junit` | The JUnit XML file. |

## Exit codes, and what each one means

| Code | Meaning |
| --- | --- |
| 0 | Every selected case passed. |
| 1 | A case failed or errored. |
| 2 | A regression against the baseline (only with `fail-on-regression`). |
| 3 | The document has charge-point cases this suite does not implement (only with `require-coverage`). |
| 4 | The run finished but is not evidence about the station: the station was lost mid-run and did not come back, or a restore step raised so later cases started from a state the suite did not put back. The report prints the reason and refuses PASS. `fail-on: none` does not zero this code. |
| 64 | The action could not start the run: a `config`, `pics` or `baseline` path that does not exist, or `fail-on-regression` without a baseline. The message names the file. |

## Two things to know before you rely on it

- **The runner tests the suite's own reference station, not your firmware.** The
  action runs in simulated mode: the suite starts its mock CSMS and its reference
  charge point in one process. Pointing the cases at your station is `--external`,
  which needs the station to dial in to the runner, so it does not fit a hosted
  runner without a tunnel to your hardware. Use the action as the gate that the suite
  itself is intact and green, and run `--external` on a machine on the same network as
  the station.
- **A green run is not a certificate.** See "What it is not" in the README.

## Running the same thing without the action

The action is a thin wrapper around one script in this repository,
`scripts/run_conformance.sh`, which reads the inputs as `INPUT_*` environment
variables and exits with the suite's own status. If you would rather not depend on
the action, copy that file into your workflow as a `run:` step, or call the CLI
directly:

```bash
pip install "ocppconform @ git+https://github.com/parijat1222q/ocppconform@v1.3.0"
ocppconform ci --concurrency 8 --junit junit.xml --out reports
```

`ci` writes the JSON report and JUnit XML, which is what a pipeline consumes. For
Markdown and HTML as well, `ocppconform run --format json,md,html` writes all three.
