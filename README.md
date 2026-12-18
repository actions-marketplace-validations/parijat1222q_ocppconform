# ocppconform

A conformance test suite for the **charge point** side of OCPP 2.0.1, OCPP 2.1 and
OCPP 1.6: 1,108 cases, being every charge-point case of the 2.1 and 1.6 documents and
of 2.0.1 Edition 4 (plus `TC_B_08_CS`, which Edition 4 no longer lists), each with an
injected fault that proves the case would notice a station getting it wrong.

Documentation, including a five-minute quickstart that ends in a real failure:
**https://parijat1222q.github.io/ocppconform/**

## What this is, and what problem it solves

A charge point is only useful if it behaves the way OCPP 2.0.1 says it must: it
has to boot and register the way the protocol requires, authorize an idToken the
way the protocol requires, start and stop a transaction at the right moment, and
send the right message with the right fields at each step. A station that is
"almost" right still fails in the field: a transaction that never ends, a status
notification the backend never sees, a certificate the station refuses to accept.

Today, finding that out is awkward. The official OCPP test tooling (OCTT) comes
with the certification process and is not something a developer can run on a
laptop against their own code at 2am; a lot of the open tooling that does exist
is aimed at testing a CSMS rather than a charge point; and hand-testing a station
means plugging in a simulator and reading websocket frames by eye.

`ocppconform` closes that gap. It starts a mock CSMS, drives the charge point
through the Part 6 test cases, and checks the messages the station actually sends:
field by field, case by case. Every case reports the frames that were exchanged,
so when something fails you can see the message that was wrong rather than a
stack trace.

It ships with two things:

- a **mock CSMS** that speaks OCPP 2.0.1, 2.1 and 1.6 over a real WebSocket (and
  over TLS for the security cases), with scriptable responses and the ability to
  drop the connection on purpose;
- a **reference charge point** for each protocol that implements enough of it to
  run the cases against itself, so the suite works out of the box and the cases are
  always demonstrable.

You can point the same cases at your own charge point instead (see *External
mode*).

## Who it is for

- charge point firmware and backend engineers who want a fast, local check that
  their station behaves as the specification requires;
- test and QA engineers who need a repeatable suite and readable evidence rather
  than a manual checklist;
- anyone reviewing an OCPP implementation who wants to see the actual messages.

What the existing open tooling covers, and what this suite does that it does not,
is written down with a source for each claim in
[`docs/DIFFERENTIATORS.md`](docs/DIFFERENTIATORS.md). The reasoning behind the
project, including the failures it exists to catch, is in
[`docs/WHY.md`](docs/WHY.md).

## What it is not

- **Not a certification.** Passing this suite does not make a station
  OCPP-certified, and it is not a substitute for the Open Charge Alliance
  certification process or the official OCTT.
- **Not the OCTT's certification machinery.** The 1.6 Test Procedure v2.4.1 puts
  three things around a run that this suite does not do and does not claim to: a
  test report and a Vendor Declaration of Conformance that the OCTT signs
  digitally, a hash of the firmware installed during TC_044_1_CS printed on the
  OCPP certificate, and a Product Family declaration covering the family members
  listed in that PICS. The suite does read the vendor's PICS and run the case
  selection the form computes (see *Declared capabilities*), so the list a vendor
  gets here is the list a lab would run; what it produces is a test result, not a
  signed document, and it certifies nothing. The boundary is stated here so a
  reader does not mistake a green run for a certificate.
- **Not a CSMS test suite.** It tests the charge point side. It does not tell you
  whether a backend is correct.
- **Not proof that a product conforms.** The suite covers the charge-point cases
  of Part 6 that can be driven over the wire. Physical behaviour (cable locking,
  relays, metering hardware, EV communication) is simulated, not measured.
- **Not a conformance oracle for the base specification.** Where Part 6 defers to
  the 2.0.1 specification text, the cases encode the behaviour Part 6 asserts,
  not a full reading of every requirement in the base document.
- **Not re-checked by one full sweep on every change.** `tests/test_21.py` runs
  every 2.1 case clean and then again with its injected fault, which is the check
  that a green case means something. It passes, and it takes about ten minutes
  (612.8 seconds when measured), so the documentation commits of 17 December 2026 did
  not run it. They changed nothing under `src/`, and this line is here so that gap is
  stated rather than left for a reader to infer.

## Requirements

- Python 3.10 or newer. On 3.10 the only runtime dependency is `tomli`, for TOML
  parsing; 3.11 and newer use `tomllib` from the standard library.
- Everything else is in the standard library plus the modules in `src/ocppconform`:
  the WebSocket client and server, the TLS handling and the certificate parsing.
- `cryptography` is needed only if you want to regenerate the test certificates
  with `scripts/make_test_certs.py`.

## Install

From the release, which needs no clone:

```bash
pip install https://github.com/parijat1222q/ocppconform/releases/download/v1.0.1/ocppconform-1.0.1-py3-none-any.whl
ocppconform --version
```

Or from the tag, if you would rather build it yourself:

```bash
pip install "ocppconform @ git+https://github.com/parijat1222q/ocppconform@v1.0.1"
```

From a clone, for working on the suite itself:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e .
```

Or run it straight from the source tree without installing:

```bash
PYTHONPATH=src python3 -m ocppconform --help
```

## See it fail in a minute

A suite that only ever passes proves nothing. Take one case, run it clean, then run
it again with a plausible way for a station to get it wrong:

```bash
ocppconform run --case TC_B_01_CS
```
```
PASS  TC_B_01_CS   15/15 checks  Cold Boot Charging Station - Accepted
```

```bash
ocppconform run --case TC_B_01_CS --fault status_before_boot
```
```
FAIL  TC_B_01_CS   15/18 checks  Cold Boot Charging Station - Accepted
        failed: the first charge-point message is a BootNotificationRequest - first was 'StatusNotification'
        failed: no other charge-point message arrives before the BootNotificationResponse - sent in between: ['NotifyEvent', 'BootNotification']
        failed: every configured connector is reported once - expected 2, got 3
```

Every case declares one such fault, and `ocppconform faults` lists them; the failure
names the assertion that caught it. `ocppconform fault-matrix` runs that pair for
the whole document at once and reports any case whose fault went unnoticed.

## Run the suite

```bash
ocppconform run
```

The default mode is **simulated**: the suite starts a mock CSMS and the reference
charge point in one process and runs every case against it. It prints one line per
case and writes a report to `reports/` in JSON, Markdown and HTML. The report ranks
the cases that held the most time, as a share of the case time rather than of the
wall clock, so a station that stalls on one message is visible without reading the
case table.

Useful flags:

```bash
ocppconform run --case TC_A_01_CS              # one case
ocppconform run --case TC_E_15_CS --case TC_E_21_CS   # several cases
ocppconform run --format json --out /tmp/report        # pick the formats and place
ocppconform run --json                          # also print the JSON report to stdout
ocppconform run --concurrency 8                 # whole suite in one process, ~42 s
ocppconform run --shuffle 20261217              # randomised order, seed recorded in the report
ocppconform run --case TC_K_ --concurrency 8    # a prefix selects that block
ocppconform list                                # every case the suite knows
```

## OCPP 2.1

```bash
ocppconform run --protocol 2.1
ocppconform run --protocol 2.1 --case TC_K_ --concurrency 8   # a block, by id prefix
ocppconform run --protocol 2.1 --shuffle --concurrency 8      # randomised, seed in the report
```

`--case` takes an id or an id prefix. Avoid scoping a 2.1 run to `TC_I_`: five of
the seven cases that need minutes of real charging time sit there (TC_I_116 and
TC_I_118 to TC_I_121), so the run sits on them for as long as the per-case timeout
allows.

The 2.1 side runs against a third reference charge point that speaks 2.1, with
its own mock CSMS: the payment terminal, tariffs and local cost calculation,
transaction limits, resumption after a power cut, battery swapping, the display
and the monitoring streams of that edition. `docs/COVERAGE-PART5-21.md` reconciles
the 2.1 certification matrix against the cases implemented, and
`docs/COVERAGE-21.md` reconciles the test-case document.

## OCPP 1.6J

```bash
ocppconform ci --protocol 1.6
```

The 1.6 side runs against a second reference charge point that speaks 1.6J, with
its own mock CSMS. Cases come from the OCPP 1.6 Test case document OCTT
(2026-02); `docs/COVERAGE-16.md` reconciles that document's 107 charge-point
cases against the ones implemented, so the state of the 1.6 work is a table
rather than a claim. Both protocols share the report, the JUnit output, the
configuration and the fault-per-case rule.

## Declared capabilities

```bash
ocppconform pics init                  # ocppconform-pics.toml, every capability and its default
ocppconform pics show ocppconform-pics.toml
ocppconform pics explain --pics ocppconform-pics.toml   # which capability each case needs, and what is left out
ocppconform ci --pics ocppconform-pics.toml
```

The official process asks a vendor to fill in a PICS before a lab tests the
product, and the lab runs the cases that declaration selects. That document is an
Excel workbook published by the Open Charge Alliance, and the suite reads it:

```bash
ocppconform pics import OCPP-2.0.1-PICS-CS-3.0.6.xlsx   # what this declaration selects
ocppconform run --pics OCPP-2.0.1-PICS-CS-3.0.6.xlsx    # run exactly those cases
```

The form computes its own "Perform test for certification" column, so the reading
is checkable: `pics import` says where it disagrees with the form, which cases the
declaration leaves undecided because it answers none of their conditions, and which
cases of the document are not in the form at all - no declaration can select those.
On the blank 2.0.1 CS form it selects 122 cases, leaves out 320, leaves none
undecided, agrees with the form's own column on every row, and reports 17 cases of
the document that the form does not list.

A PICS declares capabilities, not behaviour: a green run on a selected list is not
a certificate, and the suite cannot tell a vendor what a lab will decide. What it
can do is show which of the capabilities they declared their station fails.

The suite also ships a declaration of its own shape, for the case where there is no
filled-in PICS to hand: say what the product claims, then report by case ID exactly
which cases the claim leaves untested, and why. A station that declares only Core runs 236 of the 424 cases and
is told why each of the other 188 is left out: 41 need advanced security, 45 smart
charging, 31 the display, 22 a local authorization list, 21 reservations, 16 plug
and charge, 14 meter values, 3 data transfer and 3 tariff and cost. Those categories
add to 196 because eight of the 188 cases need more than one of them. Nothing is
silently skipped and nothing is called a failure.

The declaration travels with the result: the JSON report records its path, a
SHA-256 of its contents and the resolved capability values, plus a `not_run` array
with each left-out case, its block, the capability it needs and the policy that was
applied. JUnit emits those cases as skipped testcases in a `not_run` testsuite, so a
CI page shows the gap rather than a suite that looks complete, and `compare` reports
cases that became newly untestable or newly testable between two builds.

## In a pipeline

```bash
ocppconform ci --concurrency 8
```

One command: runs the suite, writes `junit.xml` (every CI service already renders
it, with the failed assertion as the message) and the JSON report, prints one
summary line, and exits 0 green, 1 red. Add `--baseline reports/suite.json
--fail-on-regression` to fail a pipeline on a regression rather than on any red
case, which is what a station team wants between two builds: that path exits 2,
where a red case exits 1.

Add `--require-coverage` when the pipeline should also refuse a document that the
suite does not fully implement: the run then exits 3 and names every charge-point
case id the document defines and the suite does not carry. That gate is about the
suite's own registry, not about the cases the run selected, so scoping a run with
`--case` or `--block` does not turn it off.

```bash
ocppconform compare old/suite.json new/suite.json
```

Reports what changed between two runs: cases that regressed, cases that got fixed,
cases that appeared or disappeared from the registry, cases whose assertion count
changed, charge-point cases that moved between implemented and not implemented, and
per profile where the mandatory result moved. Exit 1 when there is a regression,
which includes losing a case of the document. Two runs of different documents are
named as such, because the same case id can mean two different things in them.

### As a GitHub Action

The repository is also a composite action, so a pipeline gets the suite in one step:

```yaml
- uses: parijat1222q/ocppconform@v1
  with:
    protocol: 2.0.1
    concurrency: 8
```

It sets Python up, installs the suite from the ref you pinned rather than from an
index, runs `ocppconform ci`, keeps `suite.json` and `junit.xml` as an artifact even
when the run fails, and fails the job on a red case. `docs/GITHUB-ACTION.md` lists
every input, the outputs and what each exit code means, and includes an example that
injects a fault so you can watch the suite notice a station getting a case wrong.

### This repository's own CI

`.github/workflows/ci.yml` runs the suite on every push and pull request, and it is
also what enforces the install path rather than the prose above asserting it:

- **suite**, Python 3.10, 3.11, 3.12 and 3.13 (the versions `pyproject` declares):
  installs the package, runs the tests, renders a report from the installed command.
  About forty seconds per version.
- **install path**: builds the wheel with hatchling, installs it into a clean
  virtual environment, checks the import, the version line and the three registry
  sizes by case id (424, 577, 107), and runs a case from the wheel; then installs the
  source tree into a second environment and runs the same case there.
- **slow 2.1 sweep** and **slow 1.6 sweeps**, nightly and on demand: the whole-suite
  sweeps, the seven slow 2.1 cases one at a time, the 2.1 fault matrix block by
  block, and every 1.6 case on its own so that a case which blocks names itself in
  the log. They are kept out of the push path because they need minutes, not seconds.
- **docs**, on a change under `docs/` or to `mkdocs.yml`: builds the site with
  `mkdocs build --strict`, so a link to a page that was renamed fails here instead of
  going live as a 404, and publishes it to GitHub Pages.
- **release**, on a `v*` tag: checks that the tag, `pyproject.toml` and
  `src/ocppconform/__init__.py` name the same version, that `docs/releases/<tag>.md`
  exists, and that the tagged tree passes its own tests; then builds the sdist and
  the wheel, installs the wheel into a clean environment and runs a case from it, and
  publishes both with a `SHA256SUMS` file. A mistyped tag fails there instead of
  shipping a wheel that says something else.

The fast jobs carry `timeout-minutes` so a hang fails the job instead of sitting in
it, and the sweeps skip themselves in a normal test run unless `OCPPCONFORM_SLOW=1`,
with that reason printed in the skip message.

## Configuration

Every fact the suite needs and the specification leaves open is a setting in one
file. Write it once and the run is reproducible from that file plus the flags:

```bash
ocppconform config init      # ocppconform.toml, every setting with its default and a line of help
ocppconform config show      # the effective value of each setting and where it came from
ocppconform run --config ocppconform.toml
```

Values in the file are overridden by the matching command-line flag. Nothing that
could differ between two charge points is compiled in: identity, vendor and model,
EVSE and connector layout, idTokens, heartbeat interval, security profile and
certificate paths, the mock CSMS's answers, every device-model variable, the
concurrency and per-case timeout, the timing tolerances, and whether signed meter
values are structural or signed with a key you supply.

Configuration files can be TOML (`ocppconform.toml`) or JSON
(`ocppconform.json`, the same sections). Python 3.10 reads TOML through the
`tomli` package, which is installed automatically on 3.10; on 3.11 and newer the
standard library's `tomllib` is used and nothing extra is installed. A JSON file
needs neither.

One coupling worth knowing: `station.identity` must equal the commonName of the
client certificate in use. Change one without the other and TC_A_07_CS and
TC_A_11_CS fail, each showing what it found: with `station.identity = "CP999"` and
the fixture certificate in place, TC_A_07_CS reports `expected 'CP999', got 'CP001'`
and TC_A_11_CS reports the certificate it found installed.

Each case in the report carries its Part 6 reference, the assertions it makes,
the checks that ran with their actual values, and the WebSocket frames in both
directions.

### External mode

To run the cases against a real charge point, start the mock CSMS on its own and
point the station at it:

```bash
ocppconform csms --host 0.0.0.0 --port 9000 --wait 300
```

then configure the station to connect to `ws://<your-host>:9000/CP001` and, in
another terminal:

```bash
ocppconform run --external ws://0.0.0.0:9000/CP001 --wait 120
```

To see the mode work before pointing it at hardware, use the suite's own reference
station as the thing that dials in. In one terminal:

```bash
ocppconform run --external ws://0.0.0.0:9000/CP001 --wait 30 --case TC_B_09_CS
```

and in another, within those 30 seconds:

```bash
ocppconform cp --url ws://127.0.0.1:9000/CP001 --identity CP001 --auto-heartbeat --hold 20
```

The station connects, boots, and the case runs over that one connection in a
moment: nothing to set up by hand on the station, and the same case the suite runs
in simulated mode. A station that dialled in before the case started is normal
here: the reusable Booted state reads the frames the connection produced, not
only the ones inside the case's own window.

What external mode can and cannot run, stated plainly, because a suite that
pretends to drive hardware is worse than one that says where it stops. A CSMS can
send messages and see the answers. It cannot press a button, plug a cable, present
a card, move an EV, open a parking bay or power cycle the unit, so cases that need
any of those are skipped and named in the report rather than failed. It cannot see
the station's internal state either: a case that reads the authorization store or
the offline queue stops with a skip that says so. It also cannot answer a boot the
station already sent, so the three cases that assert on a Pending or Rejected boot
are skipped with that reason. And it cannot set up a precondition that lives in the
station's own memory: a case that expects every connector Available at boot fails
if the station's connector is Unavailable, and the report shows the status it
actually reported.

One run on 16 December 2026, against the suite's own reference station, took the 39
block B and C cases that need no physical action: 25 passed, 13 were skipped with a
reason, 1 failed on a value the station had kept from an earlier case, and 3 failed
on the connector precondition above. Nothing errored. That is one measurement on one
day, not a standing promise about your station.

In external mode the suite waits for the station to dial in and then drives it.
Cases that need a physical action (plugging a cable, presenting a card, driving
into a bay) are reported as skipped with the action named, because the suite
cannot perform them on your hardware.

There is also a standalone reference charge point, useful when you want to test a
CSMS or watch what a station does:

```bash
ocppconform cp --url ws://localhost:9000/CP001 --identity CP001 --auto-heartbeat
```

## The fault matrix

A case that passes proves the station sent the right message. It does not prove
the case would *notice* if the station did not. So every case declares a fault: a
specific, plausible way a station could get that case wrong. The fault matrix
turns each fault on, runs the case that must catch it, and checks that the named
assertion fails.

```bash
ocppconform fault-matrix --scope expected      # one case per fault: does it bite?
ocppconform fault-matrix --scope suite         # every case per fault: also shows collateral
ocppconform faults                             # the fault catalogue
```

`--scope expected` is the important one: a fault that is *not* caught means the
case's assertion is not actually load-bearing, and the matrix says so by name.

The matrix belongs to one document. A 2.0.1 case and its 2.1 twin share a case id,
so a fault carries the protocol it was registered for and a matrix for one document
never runs another document's fault against the case that happens to share its id.
`--only-case PREFIX` and `--skip-fault NAME` exist so a large document can be
verified in chunks, and so a fault whose case takes minutes of real charging can be
left out by name rather than silently.

## Coverage

Three documents, each counted case for case against the edition it comes from:

| Document | Edition | Charge-point cases | Implemented |
| --- | --- | --- | --- |
| OCPP 1.6 Test case document OCTT | 2026-02 | 107 | 107 |
| OCPP 2.0.1 Part 6 | Edition 4, 2025-12-03, with Errata 2026-11 | 423 | 423 |
| OCPP 2.1 Part 6 | Edition 2, 2025-12-03, with Errata 2026-11 | 577 | 577 |

`docs/COVERAGE-16.md`, `docs/COVERAGE.md` and `docs/COVERAGE-21.md` list every
case of each document with its status, and the run report prints the same
reconciliation. Part 5, the document a certification claim cites, assigns 407 of
the 2.0.1 cases and 560 of the 2.1 cases to its profiles; the rest are cases no
profile runs. `docs/COVERAGE-RECONCILIATION.md` sets the two counts side by side
and says why they differ.

The table below is the 2023 list this project started from, block by block.

| Block | Topic | Cases | Implemented | Passing |
| --- | --- | --- | --- | --- |
| A | Security | 15 | 15 | 15 |
| B | Provisioning | 40 | 40 | 40 |
| C | Authorization | 33 | 33 | 33 |
| E | Transactions | 46 | 46 | 46 |
| F | Remote control | 24 | 24 | 24 |
| G | Availability | 20 | 20 | 20 |
| J | Meter values | 10 | 10 | 10 |
| K | Smart charging | 1 | 1 | 1 |
| L | Firmware management | 15 | 15 | 15 |
| M | Certificate management | 14 | 14 | 14 |
| N | Diagnostics | 10 | 10 | 10 |
| P | Data transfer | 2 | 2 | 2 |
| **Total** | | **230** | **230** | **230** |

On top of the 2023 list the suite runs the cases Edition 4 (2025-12-03) added,
so a run reports 424 cases: the 230 of the 2023 list plus 194 that Edition 4
added; `docs/COVERAGE.md` names which ones those are and
which of them the 2023 document does not contain.

Blocks D, H and I contain no charge-point cases in this edition (D is marked
"intentionally blank", H and I are reserved). The two certificate cases that need
a second CSMS root (`TC_M_30_CS`, `TC_M_31_CS`) run against a second listener
that serves a certificate signed by the newly installed root, so the migration
and the fallback are both exercised over TLS.

Nothing is silently skipped: a case is either implemented, or listed with the
reason it is not.

## Certification profiles

Part 6 is the catalogue of test cases. Part 5 is the document a certification
claim cites: it says, profile by profile, which of those cases a charge point has
to pass. `docs/COVERAGE-PART5.md` joins the two on the case id and shows the
Charging Station column of the Edition 4 matrix against what this suite runs:

<!-- BEGIN GENERATED: part5-profiles -->
| Profile | Mandatory cases | Implemented |
| --- | --- | --- |
| Core | 103 | 103 |
| ISO 15118 Support | 54 | 54 |
| Smart Charging | 33 | 33 |
| Advanced Security | 5 | 5 |

Of the 163 distinct mandatory charge-point cases across the profiles,
163 are implemented. The table is generated from the Part 5 matrix by
`scripts/coverage_docs.py`, and `tests/test_coverage_docs.py` fails if it drifts.
<!-- END GENERATED: part5-profiles -->

The ISO 15118 mandatory cases sit in blocks A, C, E, K and M, so that profile
fills in a case at a time; the Smart Charging and Core lines are complete. What
is left in each profile is listed by case ID in `docs/COVERAGE-PART5.md`.

## What was verified here, and how

The runs that produced the numbers above are one kind of evidence. These are the
others, stated with what was actually done.

- **The install path was tested, both ways, in fresh virtual environments.** On
  Python 3.10.12 with `hatchling` 1.33.0: `python3 -m hatchling build` produced
  `ocppconform-1.0.1-py3-none-any.whl` and `ocppconform-1.0.1.tar.gz`; `pip install`
  of that wheel into a clean venv imported the package, printed
  `ocppconform 1.0.1 (OCPP 2.0.1, 2.1, 1.6; default 2.0.1)` and listed the 1.6 and
  2.1 cases; `pip install` of the source tree into another clean venv imported the
  package and ran one case end to end (`TC_A_01_CS`, 9 of 9 assertions, PASS), which
  is what proves the certificates, schemas and inventories ship inside the package.
  The release workflow runs the same check on the wheel it publishes, and one more
  on the tag (`pip install "ocppconform @ git+…@v1.0.1"`), so the two install lines
  above are the ones that were run rather than ones that were written down. The one
  thing not exercised is a machine with no network at all, since the build backend is
  fetched from an index.
- **Seven 2.1 cases are too slow for one full sweep here, so each was run alone.**
  Each needs between 48 and 131 seconds of real charging time and the environment
  this work ran in allows a command of about 120 seconds, so a sweep carrying 570
  other cases cannot hold them. Each was run on its own with `--case-timeout 900`,
  once clean and once with the fault it declares, in a detached process:

  | Case | Clean run | Assertions | Duration | Fault caught by its own check |
  | --- | --- | --- | --- | --- |
  | TC_C_121_CS | pass | 12 of 12 | 110.1 s | yes |
  | TC_C_122_CS | pass | 12 of 12 | 70.1 s | yes |
  | TC_I_116_CS | pass | 16 of 16 | 130.5 s | yes |
  | TC_I_118_CS | pass | 22 of 22 | 48.5 s | yes |
  | TC_I_119_CS | pass | 17 of 17 | 48.5 s | yes |
  | TC_I_120_CS | pass | 19 of 19 | 50.5 s | yes |
  | TC_I_121_CS | pass | 26 of 26 | 91.3 s | yes |

  With those seven measured, all 577 2.1 cases have now been run green and all 577
  of their faults caught; the per-block passes in `docs/DIFFERENTIATORS.md` cover
  the other 570. The other 570 run in one sweep: `ocppconform run --protocol 2.1`
  at `--concurrency 8` and the default 60-second per-case timeout gives 570 of 570
  cases, 5739 of 5739 assertions, 89.6 seconds. The timeout matters: `TC_I_101_CS`
  took 45 seconds of that run, so it needs more than 40 seconds per case at that
  concurrency, and a shorter timeout turns it into a failure that says nothing
  about the station. The same cases in a randomised order pass too: `--shuffle
  20261217` at the same `--concurrency 8` gives 570 of 570 cases and 5739 of 5739
  assertions in 90.8 seconds, and 1.6 and 2.0.1 pass shuffled as well (107 of 107
  and 424 of 424). The seed is recorded in the report, so a randomised run can be
  repeated exactly; `--shuffle` on its own draws one. `tests/test_21.py`'s
  whole-suite test runs the whole 2.1 suite and every fault in one process, so it
  waits on those same seven cases: measured here, it passes and takes 612.8 seconds.
  It is a sweep to start on a machine that can sit on it for ten minutes, not a check
  to run on every edit. Until this was measured the test carried a hard-coded
  30-second per-case limit, which no slow case could meet; it now uses each case's own
  declared limit and falls back to 60 seconds for the rest.

## Limitations, stated plainly

- **The reference charge point is not a product.** It implements the behaviour the
  cases need. Passing against it shows the cases work, not that any real station
  conforms.
- **Signed meter values are structural.** The reference station emits a
  `signedMeterValue` block with the right shape but no real signature: it holds no
  signing key. Cases assert the structure, and the suite says so.
- **Certificates are checked for structure and validity window, not signatures.**
  The fixtures in `src/ocppconform/certs` are generated test certificates.
- **Physical actions are simulated.** Cable in/out, parking bay occupancy, the EV
  suspending energy transfer, a firmware install and a reboot are all driven by
  the reference station's own state machine.
- **Timing is compressed.** Intervals that the specification describes in minutes
  (retry back-off, meter value intervals, connection timeouts) are configured to
  seconds in the cases. The messages and their order are what is checked.
- **One connection at a time.** The mock CSMS serves a single charge point per run.
- **The charge-point lane has no open alternative to compare against.** Checked
  in the tools' own sources (2026-12-16), not assumed: tzi-OCTT is an OCPP CSMS
  test suite, its cases are the `_CSMS` ones, and nine distinct charge-point case
  ids appear anywhere in its repository; juherr's open-ocpp-tck states its scope
  as role CSMS in `OCA-201-SELECTION.md`. The open tooling that exists tests the
  CSMS side.

## Contributing

Contributions are welcome, with one rule: a case is only added when it asserts
something the document actually requires, and it comes with a fault that its own
assertion catches.

1. Pick a case from the Part 6 charge-point inventory.
2. Write it in the matching `src/ocppconform/cases/<block>_*.py` module, with
   `id`, `table`, `purpose`, `assertions` and one `FaultSpec`.
3. Run it: `ocppconform run --case <ID>`.
4. Run the matrix: `ocppconform fault-matrix --scope expected`.
5. If the station needs behaviour it does not have, add it to `cp.py` with the
   fault that breaks it.

Please do not paste text from the OCA test-case document into the repository: case
IDs and table numbers are references, the descriptions and assertions here are
written for this project.

## Licence

Apache-2.0. See `LICENSE`.
