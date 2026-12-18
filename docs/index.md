# ocppconform

A conformance test suite for the **charge point** side of OCPP: every charge-point
case of the OCPP 2.0.1 Part 6 (Edition 4), OCPP 2.1 Part 6 (Edition 2) and OCPP 1.6
OCTT test case documents, 1,108 cases, each with an injected fault that proves the
case would notice a station getting it wrong.

[Five-minute quickstart](quickstart.md){ .md-button .md-button--primary }
[What is different here](DIFFERENTIATORS.md){ .md-button }

## What it does

It starts a mock CSMS, drives a charge point through the cases, and checks the
messages the station actually sends, field by field, case by case. Every case reports
the WebSocket frames in both directions, so a failure shows the message that was wrong
rather than a stack trace.

It ships with a reference charge point for each protocol, so the suite runs out of the
box and every case is demonstrable, and it can point the same cases at your own station
instead.

```bash
ocppconform run --case TC_A_01_CS                 # one case, in a second
ocppconform ci --concurrency 8                    # a whole document, for a pipeline
ocppconform run --external ws://0.0.0.0:9000/CP001  # your station instead of the reference one
```

## Install

```bash
pip install https://github.com/parijat1222q/ocppconform/releases/download/v1.0.0/ocppconform-1.0.0-py3-none-any.whl
```

Python 3.10 or newer, and nothing else: no runtime dependencies beyond `tomli`, which
is installed only on 3.10. The [quickstart](quickstart.md) takes it from there, and the
[releases page](https://github.com/parijat1222q/ocppconform/releases) has the sdist and
the wheel with a `SHA256SUMS` file.

## What it is not

- **Not a certification.** Passing this suite does not make a station OCPP-certified,
  and it is not a substitute for the Open Charge Alliance process or the official OCTT.
- **Not a CSMS test suite.** It tests the charge point side, and does not tell you
  whether a backend is correct.
- **Not proof that a product conforms.** Physical behaviour (cable locking, relays,
  metering hardware, EV communication) is simulated, not measured.

[Why this exists, and what it does not claim](WHY.md) sets the boundary out in full.

## Where the detail is

| | |
| --- | --- |
| Getting started | [Quickstart](quickstart.md), [in your pipeline](GITHUB-ACTION.md) |
| Coverage, document by document | [2.0.1 Part 6](COVERAGE.md), [2.1 Part 6](COVERAGE-21.md), [1.6 OCTT](COVERAGE-16.md), [profiles](COVERAGE-PART5.md), [reconciling the counts](COVERAGE-RECONCILIATION.md) |
| Why and how | [Why this exists](WHY.md), [what is different](DIFFERENTIATORS.md), [design](DESIGN.md), [evaluation](EVALUATION.md) |
| The project | [Project](PROJECT.md), [README](https://github.com/parijat1222q/ocppconform#readme), [releases](https://github.com/parijat1222q/ocppconform/releases) |
