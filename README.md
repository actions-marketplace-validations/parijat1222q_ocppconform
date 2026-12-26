# ocppconform

[![PyPI version](https://img.shields.io/pypi/v/ocppconform)](https://pypi.org/project/ocppconform/)
[![CI](https://github.com/parijat1222q/ocppconform/actions/workflows/ci.yml/badge.svg)](https://github.com/parijat1222q/ocppconform/actions/workflows/ci.yml)
[![docs](https://img.shields.io/badge/docs-parijat1222q.github.io%2Focppconform-blue)](https://parijat1222q.github.io/ocppconform/)
[![licence](https://img.shields.io/github/license/parijat1222q/ocppconform)](LICENSE)

A conformance test suite for the **charge point** side of OCPP 2.0.1, OCPP 2.1 and
OCPP 1.6. The suite plays the CSMS, drives a station through the OCA test cases, and
reports what that station passed, failed, skipped or could not run, with the
WebSocket frames of every case. It runs from `pip install` on your own machine: no
account, no OCTT subscription, no trigger API to add to somebody else's backend.
PICS-driven case selection is built in.

All three documents, 1,108 charge-point cases in all, each with an injected fault
that proves the case would notice a station getting it wrong.

Documentation, including a five-minute quickstart that ends in a real failure:
**https://parijat1222q.github.io/ocppconform/**

## Install and run

```bash
pip install ocppconform
```

```bash
ocppconform run                     # every 2.0.1 case
ocppconform run --case TC_B_01_CS   # one case
ocppconform ci --concurrency 8      # JUnit XML and JSON, exit 0 green, 1 red
```

Scope a run to a declared capability set, either a vendor's PICS workbook or a
declaration of your own:

```bash
ocppconform pics init                        # writes ocppconform-pics.toml
ocppconform run --pics OCPP-2.0.1-PICS-CS-3.0.6.xlsx
ocppconform run --pics ocppconform-pics.toml  # or your own declaration
```

Run against a real station, with a rig that can answer the physical actions:

```bash
ocppconform run --external ws://0.0.0.0:9000/CP001 --wait 60 --actions http://127.0.0.1:9100
```

The wheel for this release is `ocppconform-1.4.0-py3-none-any.whl` on the
[releases page](https://github.com/parijat1222q/ocppconform/releases), if you would
rather install a fixed file.

## What this is

A charge point is only useful if it behaves the way OCPP says it must: it boots and
registers the way the protocol requires, authorizes an idToken the way the protocol
requires, starts and stops a transaction at the right moment, and sends the right
message with the right fields at each step. A station that is "almost" right still
fails in the field: a transaction that never ends, a status notification the backend
never sees, a certificate the station refuses to accept.

Finding that out is awkward. The official tooling (OCTT) comes with the certification
process and is not something a developer runs on a laptop at 2am; most open tooling
tests a CSMS rather than a charge point; hand-testing means plugging in a simulator
and reading websocket frames by eye.

`ocppconform` closes that gap. It starts a mock CSMS, drives the charge point through
the Part 6 test cases, and checks the messages the station actually sends: field by
field, case by case. Every case reports the frames that were exchanged, so a failure
shows the message that was wrong rather than a stack trace.

It ships with two things:

- a **mock CSMS** that speaks OCPP 2.0.1, 2.1 and 1.6 over a real WebSocket (and over
  TLS for the security cases), with scriptable responses and the ability to drop the
  connection on purpose;
- a **reference charge point** for each protocol that implements enough of it to run
  the cases against itself, so the suite works out of the box and every case is
  demonstrable.

You can point the 2.0.1, 2.1 and 1.6 cases at your own station instead, in external mode.
The 1.6 external path exists and runs against a station that dials in over a real socket; it
has not yet been run against third-party hardware, and the cases a station that dials in
cannot answer are reported as skips with the reason named. See [External mode](#external-mode).

## Who it is for

- charge point firmware and backend engineers who want a fast, local check that their
  station behaves as the specification requires;
- test and QA engineers who need a repeatable suite and readable evidence rather than
  a manual checklist;
- anyone reviewing an OCPP implementation who wants to see the actual messages.

What the existing open tooling covers, and what this suite does that it does not, is
written down with a source for each claim in
[`docs/DIFFERENTIATORS.md`](docs/DIFFERENTIATORS.md). The reasoning behind the
project, including the failures it exists to catch, is in
[`docs/WHY.md`](docs/WHY.md).

## What it is not

- **It does not certify anything.** Passing this suite does not make a station
  OCPP-certified, and it is not a substitute for the Open Charge Alliance
  certification process or the official OCTT.
- **It does not replace the OCTT's certification machinery.** The 1.6 Test Procedure
  v2.4.1 puts three things around a run that this suite does not do and does not
  claim to: a test report and a Vendor Declaration of Conformance that the OCTT signs
  digitally, a hash of the firmware installed during TC_044_1_CS printed on the OCPP
  certificate, and a Product Family declaration covering the family members listed in
  that PICS. The suite does read the vendor's PICS and run the case selection the
  form computes, so the list a vendor gets here is the list a lab would run; what it
  produces is a test result, not a signed document.
- **It does not test the CSMS.** It tests the charge point side. It cannot tell you
  whether a backend is correct.
- **It cannot prove a product conforms.** The suite covers the charge-point cases that
  can be driven over the wire. Physical behaviour (cable locking, relays, metering
  hardware, EV communication) is simulated, not measured.
- **It is not a conformance oracle for the base specification.** Where Part 6 defers
  to the 2.0.1 specification text, the cases encode the behaviour Part 6 asserts, not
  a full reading of every requirement in the base document.
- **In external mode it cannot press a button.** A CSMS can send messages and read the
  answers. It cannot plug a cable, present a card, move an EV, open a parking bay or
  power cycle the unit, and it cannot read the station's authorization store or
  offline queue. Cases that need any of those are reported as skipped, with the reason
  and the action named, and they appear under "Not run" in the report. They are never
  counted as passes. Some of that state has no message at all: no OCPP message asks a
  station which charging-station certificate it has installed - `GetInstalledCertificateIds`
  carries roots and V2G chains only - so the cases that want it skip for good, not for want
  of a substitute. Against a real station most skips are this: in a measured
  stretch of 118 cases, 35 skipped for it - 19 read the station's own `auth`, 6 its
  transaction store, 4 its installed certificates, 2 its root certificates and 4 other
  internals.
- **External mode covers 2.0.1, 2.1 and 1.6, with 1.6 unproven against hardware.** The 1.6
  driver skips every case that needs the reference station's own state and names the reason;
  it has been run against a station that dials in over a socket, not against a lab unit. A
  2.1 external run checks the messages the station sends;
  it does not carry the coverage a 2.0.1 external run gives, for the reasons under
  [External mode](#external-mode).

## Four things this does that a case runner does not

**1. PICS-driven selection.** The official process asks a vendor to fill in a PICS
before a lab tests the product, and the lab runs the cases that declaration selects.
That document is an Excel workbook published by the Open Charge Alliance, and the
suite reads it:

```bash
ocppconform pics import OCPP-2.0.1-PICS-CS-3.0.6.xlsx   # what it selects
ocppconform run --pics OCPP-2.0.1-PICS-CS-3.0.6.xlsx    # run those cases
```

The form computes its own "Perform test for certification" column, so the reading is
checkable: `pics import` says where it disagrees with the form, which cases the
declaration leaves undecided because it answers none of their conditions, and which
cases of the document are not in the form at all. On the blank 2.0.1 CS form it
selects 122 cases, leaves out 320, leaves none undecided, agrees with the form's own
column on every row, and reports 17 cases of the document that the form does not
list. Nothing is silently skipped and nothing is called a failure: the report carries
the declaration's path, a SHA-256 of its contents, the resolved capability values, and
a `not_run` array with each left-out case, its block, the capability it needs and the
policy that was applied.

Boundary: a PICS declares capabilities, not behaviour. A green run on a selected list
is not a certificate, and the suite cannot tell a vendor what a lab will decide. What
it can do is show which of the capabilities they declared their station fails.

**2. An open action API.** The cases that need a physical action are the ones a CSMS
alone cannot run. Following the semantics of OCPP 2.0.1 Test Procedure v3.2.1 §6.1.3,
the suite asks a small HTTP API on the station's side to perform them: cold boot,
plug in, plug out, present a token, suspend and resume energy transfer, enter and
leave a parking bay, per connector:

```bash
ocppconform run --external ws://0.0.0.0:9000/CP001 --wait 60 --actions http://127.0.0.1:9100
```

A rig that answers `200` lets the case run; `4xx` with an error body fails it with
that reason; `501` skips it, because a rig's limit is not the station's result.
`GET /state` answers what the rig knows: the connectors, and `authorizations`, which
connector holds which idToken and with what status (`{"1/1": {"status": "Accepted",
"token": "04F55698"}}`). A case that has to know whether the station is already
authorised asks the rig, because no OCPP message reports it and the connection's last
`AuthorizeRequest` belongs to whoever presented a token last. A rig that leaves
`authorizations` out does not get a guess: the cases that need it skip, the run names
them, and this is the field to add. On the suite's own reference rig that is 18 of the
103 Part 5 mandatory 2.0.1 cases (73 of the 423 in the registry), so a rig without it
loses that part of the transaction block rather than reporting it wrongly.

The same rig is what puts a station back between cases. A case can leave the station
registered Pending or Rejected - TC_B_30_CS is about exactly that - and no CSMS message
undoes it, because a station told its registration was refused answers the CSMS with
CALLERROR. The restore therefore power-cycles such a station through the rig before the
next case. Without an action API it cannot: a harness cannot power-cycle a station it did
not start, so the run records that the station stayed as the case left it and the next
case's own boot check reports what it met.
[`examples/everest_rig.py`](examples/everest_rig.py) is a complete rig for an EVerest
SIL station and needs nothing beyond the standard library. Run against a two-EVSE
EVerest stack and the blank 2.0.1 CS declaration, the 70 cases that skipped before the
action API skipped 50 with it: 20 of those 70 became results (12 pass, 7 fail, 1
error).

Boundary: it drives actions, it does not look inside the unit. Cases that assert on
the authorization cache, the offline queue or the installed certificates still skip.
The paths and bodies are this suite's; a lab running the official procedure will use
the OCA's interface.

**3. The certificate performance parameters, measured from the run.** OCA's 2.0.1
Test Procedure v3.2.1 §8 measures six parameters and prints them on the certificate,
and the Vendor Declaration of Conformance excludes them, so a vendor cannot see their
own numbers before paying for a run. Every frame is recorded with a timestamp, so the
report measures the same six from a run that already happened: OCPP triggered function
time (non reporting), the same for asynchronous reporting, OCPP response time,
Authorize response time, transaction authorisation time and transaction end time. The
JSON, Markdown and HTML reports carry them, with a note on the parameters no case
produced the messages for.

Boundary: these are measurements on the machine that ran the suite, not a laboratory's
numbers. A lab fixes the network and reports what the station does under those
conditions; a run here says what the station did on this machine, and the report says
so next to every number.

**4. A report you can hand to someone else.** A report that leaves the machine is read by
someone who was not there, so the run can sign it, identify the firmware under test, and
state what a product family declaration rests on:

```bash
ocppconform run --pics OCPP-2.0.1-PICS-CS-3.0.6.xlsx \
    --firmware-image cp-firmware.bin --sign-key mykey.hex --out reports/ac7
ocppconform verify reports/ac7                       # the report is the one the run wrote
ocppconform declare --family family.json --report reports/ac7 \
    --pics OCPP-2.0.1-PICS-CS-3.0.6.xlsx --sign-key mykey.hex
```

`--sign-key` writes `suite.sig.json`, an Ed25519 signature over the report files, and
`verify` recomputes the digests and names every reason it does not hold: an edited file, a
missing file, a swapped key. `--firmware-image` records the SHA-256 of the image the run
installed, beside the `FirmwareVersion` the station itself reported, and says the hash is
unknown when it was not given the image. `declare` writes a product family declaration: the
representative product that was tested, the members it covers, what produced it - suite
version and commit, protocol, schema set, capability declaration digest, report digest and
key - and the sentences about what it cannot say.

Boundary: a signature proves the report came from that run and has not been edited, and
nothing more. It does not prove conformance, it is not a certification, and it does not say
who signed it unless you compare the key fingerprint with a key you already hold. The
declaration refuses to be built at all on a run with a failing or error case, on a capability
declaration that is not the one the run used, on a representative that is not a member, or on
a signature over an unsigned report. It is not an OCA Vendor Declaration of Conformance, it
carries no performance measurement, and it certifies nothing; those sentences are in the
document itself, in both its formats.

## See it fail in a minute

A suite that only ever passes proves nothing. Take one case, run it clean, then run it
again with a plausible way for a station to get it wrong:

```bash
ocppconform run --case TC_B_01_CS
```
```
PASS  TC_B_01_CS   21/21 checks  Cold Boot Charging Station - Accepted
```

```bash
ocppconform run --case TC_B_01_CS --fault status_before_boot
```
```
FAIL  TC_B_01_CS   21/24 checks  Cold Boot Charging Station - Accepted
        failed: the first charge-point message is a BootNotificationRequest - first was 'StatusNotification'
        failed: no other charge-point message arrives before the BootNotificationResponse - sent in between: ['NotifyEvent', 'BootNotification']
        failed: every configured connector is reported once - expected 2, got 3
```

Every case declares one such fault, and `ocppconform faults` lists them; the failure
names the assertion that caught it. `ocppconform fault-matrix` runs that pair for the
whole document at once and reports any case whose fault went unnoticed.

## Run the suite

```bash
ocppconform run
```

The default mode is **simulated**: the suite starts a mock CSMS and the reference
charge point in one process and runs every case against it. It prints one line per
case and writes a report to `reports/` in JSON, Markdown and HTML. The report ranks
the cases that held the most time, as a share of the case time rather than of the wall
clock, so a station that stalls on one message is visible without reading the case
table.

Useful flags:

```bash
ocppconform run --case TC_A_01_CS                     # one case
ocppconform run --case TC_E_15_CS --case TC_E_21_CS    # several cases
ocppconform run --format json --out /tmp/report        # pick the formats and place
ocppconform run --json                                 # also print the JSON report to stdout
ocppconform run --concurrency 8                        # whole 2.0.1 document in about 42 s
ocppconform run --shuffle 20261217                     # randomised order, seed recorded in the report
ocppconform run --case TC_K_ --concurrency 8           # a prefix selects that block
ocppconform run --part6-edition 4                      # the Edition 4 (2025-12-03) case list and text
ocppconform list                                       # every case the suite knows
```

`--part6-edition` picks which edition of the OCPP 2.0.1 Part 6 document a run tests
against. Edition 3 (FINAL, 2023-06-30) is the default, and its list is the 230
charge-point cases above. Edition 4 (2025-12-03) is the edition OCA's Test Procedure
v3.2.1 section 7.2.1 makes the basis for conformance testing, with no transition window
for Edition 3; its list has 423 charge-point cases, the 2023 list minus `TC_B_08_CS`
(Edition 4 puts a CSMS-side case at that table number) plus the cases Edition 4 added.
The suite carries 422 of them: `TC_N_63_CS` names a field only 2.1 defines. A run
records the edition and the document in its header and reconciles its coverage against
that edition's list. A case the target edition does not list is refused by name, with
the edition that does list it.

CI runs both lists: the Edition 3 job must stay green, and the Edition 4 job runs the
422-case list against two checked-in debt lists in `src/ocppconform/part6_editions.py`.
A case whose Edition 4 assertion is not written yet is skipped under Edition 4, never
reported as a pass, and a case whose Edition 4 assertion is written but unmet must fail;
the gate fails the job if either list rots or a skip goes unaccounted for.

The number to watch is not the mandatory profile alone. Every Edition 4 case is in exactly
one of four buckets, and a test fails if a case is in none or in two: it branches on
`ctx.part6_edition`, it is on `NOT_YET_ENCODED`, it is on `IDENTICAL_TEXT` with a reason for
why Edition 3 and Edition 4 text are the same, or it is on `UNBRANCHED` - cases nobody has
read against the Edition 4 text yet. `UNBRANCHED` may only shrink, and a green Edition 4 run
says nothing about the cases still on it.

### OCPP 2.1

```bash
ocppconform run --protocol 2.1
ocppconform run --protocol 2.1 --case TC_K_ --concurrency 8   # a block, by id prefix
ocppconform run --protocol 2.1 --shuffle --concurrency 8      # randomised, seed in the report
```

`--case` takes an id or an id prefix. Avoid scoping a 2.1 run to `TC_I_`: five of the
seven cases that need minutes of real charging time sit there (TC_I_116 and TC_I_118
to TC_I_121), so the run sits on them for as long as the per-case timeout allows.

The 2.1 side runs against a third reference charge point that speaks 2.1, with its own
mock CSMS: the payment terminal, tariffs and local cost calculation, transaction
limits, resumption after a power cut, battery swapping, the display and the monitoring
streams of that edition. `docs/COVERAGE-PART5-21.md` reconciles the 2.1 certification
matrix against the cases implemented, and `docs/COVERAGE-21.md` reconciles the
test-case document.

### OCPP 1.6J

```bash
ocppconform ci --protocol 1.6
```

The 1.6 side runs against a second reference charge point that speaks 1.6J, with its
own mock CSMS. Cases come from the OCPP 1.6 Test case document OCTT (2026-02);
`docs/COVERAGE-16.md` reconciles that document's 107 charge-point cases against the
ones implemented, so the state of the 1.6 work is a table rather than a claim. All
three protocols share the report, the JUnit output, the configuration and the
fault-per-case rule. The 1.6 side now has an external path too, described under [External mode](#external-mode).

### External mode

External mode covers OCPP 2.0.1, 2.1 and 1.6. The 1.6 driver (`ocppconform/external16.py`)
answers a case from three sources a real station allows: the rig for physical actions, the
CSMS's own record of the connection for what the station told it, and the messages a CSMS
can send for configuration and certificates. Anything else - the fault injection the matrix
uses, the outbox, the socket, the station's security and unlock events - is reference-station
state that a dialled-in station does not expose, so those cases are reported as skipped with
the reason named, never as passed. **1.6 external mode has not yet been run against a station
in a lab**: it is tested against a station that dials in over a real socket, which is not the
same thing as somebody else's hardware, and the report of a first lab run is what would
change this sentence. `docs/EXTERNAL-16.md` records the mapping and the limits. One sweep on
2026-12-24 against a station that is not this suite's own measured 66 pass, 0 fail, 0 error,
41 skip over the 107 1.6 cases, every skip naming why it cannot be checked against a station
that dials in. That is one run, not a guarantee: TC_024_CS is intermittent, failing in some
runs because the case reads the station's status the moment the remote start is answered and
Preparing is not always on the wire yet, so a repeat sweep can come back 65 pass and 1 fail.

**A station on another machine needs an address it can reach.** The firmware and log cases
hand the station a URL on the suite's own file server, which listens on `127.0.0.1` by default:
that is this machine only, and nothing is opened on the network unless you ask. The server
speaks IPv4 only, and the flag belongs to the 1.6 cases: a 2.0.1 or 2.1 run serves no files and
refuses `--files-host` rather than accepting it and doing nothing. A real charger
on the LAN cannot fetch `127.0.0.1` on your laptop, so pass the address of the interface it can
reach, for example `--files-host 192.168.1.10`. The run prints one line when the file server is
not on loopback, so a port opened on a LAN is never silent.

OCPP 2.1 in external mode carries fewer guarantees than 2.0.1. The 2.1 cases run
through the same mock CSMS as 2.0.1, and the blocks wired to the vendored 2.1 schema
set validate each message the station sends against it, in all 577 cases. The 2.1 cases that
script the station's own boot, EV or display state skip with the reason named instead
of running. A 2.1 external run is a check of the messages the station sends, not the
coverage a 2.0.1 external run gives.

To run the cases against a real charge point, start the mock CSMS on its own and point
the station at it:

```bash
ocppconform csms --host 0.0.0.0 --port 9000 --wait 300
```

then configure the station to connect to `ws://<your-host>:9000/CP001` and, in another
terminal:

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

For a 2.1 CSMS, give the station the protocol it has to dial with. The subprotocol is part of
the WebSocket handshake: a station offering `ocpp2.0.1` to a CSMS that speaks only `ocpp2.1`
is refused, which is the right answer to a mismatch, so the station has to be told:

```bash
ocppconform run --protocol 2.1 --external ws://0.0.0.0:9000/CP001 --wait 30 --case TC_K_135_CS
ocppconform cp --protocol 2.1 --url ws://127.0.0.1:9000/CP001 --identity CP001 --auto-heartbeat --hold 20
```

The station connects, boots, and the case runs over that one connection in a moment:
nothing to set up by hand on the station, and the same case the suite runs in
simulated mode. A station that dialled in before the case started is normal here: the
reusable Booted state reads the frames the connection produced, not only the ones
inside the case's own window.

One run on 16 December 2026, against the suite's own reference station, took the 39
block B and C cases that need no physical action: 25 passed, 13 were skipped with a
reason, 1 failed on a value the station had kept from an earlier case, and 3 failed on
the connector precondition above. Nothing errored. That is one measurement on one day,
not a standing promise about your station.

### The network configuration slot the suite reserves

Some cases install a network profile with SetNetworkProfile, to test how a station handles a
new connection, a fallback and a security-profile change. Neither edition has a message that
reads a profile back, so what a slot held before a case wrote it cannot be read and cannot be
restored. The suite therefore writes only slot **20**, and never slot 2, which is the
alternate or backup CSMS profile on many real charge points.

Leave slot 20 empty on a station you point this suite at. A case that used the slot ends by
pointing it at the CSMS the station is connected to, so a station that fails over to it still
finds a CSMS that answers; that is not a restore, because the prior contents are unknowable,
and the case says so. A station with fewer than 20 profile slots rejects the write, and the
case reports the refusal rather than assuming the slot is its own.

There is also a standalone reference charge point, useful when you want to test a CSMS
or watch what a station does:

```bash
ocppconform cp --url ws://localhost:9000/CP001 --identity CP001 --auto-heartbeat
```

## Declared capabilities

```bash
ocppconform pics init                  # ocppconform-pics.toml, every capability and its default
ocppconform pics show ocppconform-pics.toml
ocppconform pics explain --pics ocppconform-pics.toml   # which capability each case needs, and what is left out
ocppconform ci --pics ocppconform-pics.toml
```

The suite also ships a declaration of its own shape, for the case where there is no
filled-in PICS to hand: say what the product claims, then report by case ID exactly
which cases the claim leaves untested, and why. A station that declares only Core runs 263 of the 423 cases and
is told why each of the other 160 is left out: 24 need advanced security, 45 smart
charging, 31 the display, 22 a local authorization list, 21 reservations, 15 plug
and charge, 6 meter values, 1 data transfer and 3 tariff and cost. Those categories
add to 168 because eight of the 160 cases need more than one of them. 67 of the 160
are mandatory only in a profile the claim does not cover - 35 in ISO 15118 and Smart
Charging, 24 in ISO 15118 alone, 7 in Advanced Security and 1 in Smart Charging - and
the rest need a capability the claim does not have. Nothing is silently skipped and nothing is called a failure.

The declaration travels with the result: the JSON report records its path, a SHA-256
of its contents and the resolved capability values, plus a `not_run` array with each
left-out case, its block, the capability it needs and the policy that was applied.
JUnit emits those cases as skipped testcases in a `not_run` testsuite, so a CI page
shows the gap rather than a suite that looks complete, and `compare` reports cases
that became newly untestable or newly testable between two builds.

## In a pipeline

```bash
ocppconform ci --concurrency 8
```

One command: runs the suite, writes `junit.xml` (every CI service already renders it,
with the failed assertion as the message) and the JSON report, prints one summary
line, and exits 0 green, 1 red. `ocppconform run` uses the same codes and adds one:
0 passed, 1 failed, 2 refused before running anything, 3 no result, which is what a
run where every case skipped reports. The verdict is in the JSON too (`"verdict"`), and
the Markdown and HTML reports say `NO RESULT` rather than `PASS` over zero executed
cases. Add `--baseline reports/suite.json
--fail-on-regression` to fail a pipeline on a regression rather than on any red case,
which is what a station team wants between two builds: that path exits 2, where a red
case exits 1.

Add `--require-coverage` when the pipeline should also refuse a document that the
suite does not fully implement: the run then exits 3 and names every charge-point case
id the document defines and the suite does not carry. That gate is about the suite's
own registry, not about the cases the run selected, so scoping a run with `--case` or
`--block` does not turn it off.

```bash
ocppconform compare old/suite.json new/suite.json
```

Reports what changed between two runs: cases that regressed, cases that got fixed,
cases that appeared or disappeared from the registry, cases whose assertion count
changed, charge-point cases that moved between implemented and not implemented, and
per profile where the mandatory result moved. Exit 1 when there is a regression, which
includes losing a case of the document. Two runs of different documents are named as
such, because the same case id can mean two different things in them.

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
- **install path**: builds the wheel with hatchling, installs it into a clean virtual
  environment, checks the import, the version line and the three registry sizes by
  case id (423, 577, 107), and runs a case from the wheel; then installs the source
  tree into a second environment and runs the same case there.
- **slow 2.1 sweep** and **slow 1.6 sweeps**, nightly and on demand: the whole-suite
  sweeps, the seven slow 2.1 cases one at a time, the 2.1 fault matrix block by block,
  and every 1.6 case on its own so that a case which blocks names itself in the log.
  They are kept out of the push path because they need minutes, not seconds.
- **docs**, on a change under `docs/` or to `mkdocs.yml`: builds the site with
  `mkdocs build --strict`, so a link to a page that was renamed fails here instead of
  going live as a 404, and publishes it to GitHub Pages.
- **release**, on a `v*` tag: checks that the tag, `pyproject.toml` and
  `src/ocppconform/__init__.py` name the same version, that `docs/releases/<tag>.md`
  exists, and that the tagged tree passes its own tests; then builds the sdist and the
  wheel, installs the wheel into a clean environment and runs a case from it, and
  publishes both with a `SHA256SUMS` file. A mistyped tag fails there instead of
  shipping a wheel that says something else.

The fast jobs carry `timeout-minutes` so a hang fails the job instead of sitting in
it, and the sweeps skip themselves in a normal test run unless `OCPPCONFORM_SLOW=1`,
with that reason printed in the skip message.

## Configuration

Every fact the suite needs and the specification leaves open is a setting in one file.
Write it once and the run is reproducible from that file plus the flags:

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

Configuration files can be TOML (`ocppconform.toml`) or JSON (`ocppconform.json`, the
same sections). Python 3.10 reads TOML through the `tomli` package, which is installed
automatically on 3.10; on 3.11 and newer the standard library's `tomllib` is used and
nothing extra is installed. A JSON file needs neither.

One coupling worth knowing: `station.identity` must equal the commonName of the client
certificate in use. Change one without the other and TC_A_07_CS and TC_A_11_CS fail,
each showing what it found: with `station.identity = "CP999"` and the fixture
certificate in place, TC_A_07_CS reports `expected 'CP999', got 'CP001'` and
TC_A_11_CS reports the certificate it found installed.

Each case in the report carries its Part 6 reference, the assertions it makes, the
checks that ran with their actual values, and the WebSocket frames in both directions.

## The fault matrix

A case that passes proves the station sent the right message. It does not prove the
case would *notice* if the station did not. So every case declares a fault: a specific,
plausible way a station could get that case wrong. The fault matrix turns each fault
on, runs the case that must catch it, and checks that the named assertion fails.

```bash
ocppconform fault-matrix --scope expected      # one case per fault: does it bite?
ocppconform fault-matrix --scope suite         # every case per fault: also shows collateral
ocppconform faults                             # the fault catalogue
```

`--scope expected` is the important one: a fault that is *not* caught means the case's
assertion is not actually load-bearing, and the matrix says so by name. The rule is
enforced by `tests/test_fault_coverage.py`: no case may register without a fault, and
every fault must name its own case and its own check.

The matrix belongs to one document. A 2.0.1 case and its 2.1 twin share a case id, so a
fault carries the protocol it was registered for and a matrix for one document never
runs another document's fault against the case that happens to share its id.
`--only-case PREFIX` and `--skip-fault NAME` exist so a large document can be verified
in chunks, and so a fault whose case takes minutes of real charging can be left out by
name rather than silently.

## Coverage

Three documents, each counted case for case against the edition it comes from:

| Document | Edition | Charge-point cases | Implemented |
| --- | --- | --- | --- |
| OCPP 1.6 Test case document OCTT | 2026-02 | 107 | 107 |
| OCPP 2.0.1 Part 6 | Edition 4, 2025-12-03, with Errata 2026-11 | 423 | 423 |
| OCPP 2.1 Part 6 | Edition 2, 2025-12-03, with Errata 2026-11 | 577 | 577 |

`docs/COVERAGE-16.md`, `docs/COVERAGE.md` and `docs/COVERAGE-21.md` list every case of
each document with its status, and the run report prints the same reconciliation. Part
5, the document a certification claim cites, assigns 407 of the 2.0.1 cases and 560 of the 2.1 cases
to its profiles; the rest are cases no profile runs.
`docs/COVERAGE-RECONCILIATION.md` sets the two counts side by side and says why they
differ.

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

The suite carries both lists. An Edition 3 run (`--part6-edition 3`, the default)
executes the 230 cases above; an Edition 4 run (`--part6-edition 4`) executes the 422
cases the suite carries of that edition's 423, which are the 2023 list minus
`TC_B_08_CS` plus the 193 cases Edition 4 added that the suite implements;
`docs/COVERAGE.md` names them. Blocks D, H and I contain no charge-point cases in the
2023 edition (D is marked "intentionally blank", H and I are reserved); Edition 4 adds
them, and they run under Edition 4. The two certificate cases that
need a second CSMS root (`TC_M_30_CS`, `TC_M_31_CS`) run against a second listener
that serves a certificate signed by the newly installed root, so the migration and the
fallback are both exercised over TLS.

Nothing is silently skipped: a case is either implemented, or listed with the reason it
is not.

## Certification profiles

Part 6 is the catalogue of test cases. Part 5 is the document a certification claim
cites: it says, profile by profile, which of those cases a charge point has to pass.
`docs/COVERAGE-PART5.md` joins the two on the case id and shows the Charging Station
column of the Edition 4 matrix against what this suite runs:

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

The ISO 15118 mandatory cases sit in blocks A, C, E, K and M, so that profile fills in
a case at a time; the Smart Charging and Core lines are complete. What is left in each
profile is listed by case ID in `docs/COVERAGE-PART5.md`.

## What was verified here, and how

The runs that produced the numbers above are one kind of evidence. These are the
others, stated with what was actually done.

- **The install path was tested, both ways, in fresh virtual environments.** On
  Python 3.10.12 with `hatchling` 1.33.0: `python3 -m hatchling build` produced
  `ocppconform-1.3.0-py3-none-any.whl` and `ocppconform-1.3.0.tar.gz`; `pip install`
  of that wheel into a clean venv imported the package, printed
  `ocppconform 1.3.0 (OCPP 2.0.1, 2.1, 1.6; default 2.0.1)` and listed the 1.6 and
  2.1 cases; `pip install` of the source tree into another clean venv imported the
  package and ran one case end to end (`TC_A_01_CS`, 15 of 15 assertions, PASS), which
  is what proves the certificates, schemas and inventories ship inside the package.
  The release workflow runs the same check on the wheel it publishes. The one thing
  not exercised is a machine with no network at all, since the build backend is
  fetched from an index.
- **Every fault in the matrix was caught by the check it names.** 107 of 107 for 1.6,
  423 of 423 for 2.0.1 Edition 4, and 577 of 577 for 2.1. The 2.1 matrix does not
  complete inside one command here, so it was run in seven passes by block; the seven
  faults belonging to the cases that need minutes of real charging time were measured
  one case at a time, clean and then with the fault, in a detached process.
- **The whole documents run green in one sweep.** 2.0.1: 423 of 423 cases, 8375 of
  8375 assertions, 38.0 seconds at `--concurrency 8`. 2.1: the 570 cases that do not
  need minutes of real charging time, all green in one sweep. 1.6: 107 of 107 cases, once
  the security extension's message schemas were added - before that the five
  extension cases failed their schema checks, which is why the nightly 1.6 job
  was red. The same runs pass shuffled (`--shuffle 20261217`), and the seed is recorded in the
  report so a randomised run can be repeated exactly.
- **Seven 2.1 cases are too slow for one sweep here, so each was run alone.** Each
  needs between 48 and 131 seconds of real charging time and the environment this work
  ran in allows a command of about 120 seconds, so a sweep carrying 570 other cases
  cannot hold them. Each was run on its own with `--case-timeout 900`, once clean and
  once with the fault it declares, in a detached process:

  | Case | Clean run | Assertions | Duration | Fault caught by its own check |
  | --- | --- | --- | --- | --- |
  | TC_C_121_CS | pass | 12 of 12 | 110.1 s | yes |
  | TC_C_122_CS | pass | 12 of 12 | 70.1 s | yes |
  | TC_I_116_CS | pass | 16 of 16 | 130.5 s | yes |
  | TC_I_118_CS | pass | 22 of 22 | 48.5 s | yes |
  | TC_I_119_CS | pass | 17 of 17 | 48.5 s | yes |
  | TC_I_120_CS | pass | 19 of 19 | 50.5 s | yes |
  | TC_I_121_CS | pass | 26 of 26 | 91.3 s | yes |

  With those seven measured, all 577 2.1 cases have been run green and all 577 of
  their faults caught; the per-block passes in `docs/DIFFERENTIATORS.md` cover the
  other 570. The timeout matters: `TC_I_101_CS` took 45 seconds of the 570-case run,
  so it needs more than 40 seconds per case at that concurrency, and a shorter timeout
  turns it into a failure that says nothing about the station.
- **The PICS import was checked against the form's own column** on the blank 2.0.1 CS
  workbook, row by row, and the numbers above are what it reported.
- **`tests/test_21.py` runs every 2.1 case clean and then again with its injected
  fault**, which is the check that a green case means something. It passes and takes
  about ten minutes (612.8 seconds when measured), so it is a sweep to start on a
  machine that can sit on it, not a check to run on every edit.

## Limitations, stated plainly

- **The reference charge point is not a product.** It implements the behaviour the
  cases need. Passing against it shows the cases work, not that any real station
  conforms.
- **Signed meter values are verified as OCMF records, with limits.** The reference
  station signs a real OCMF record with a fixed test key, and the cases verify the
  signature over the payload bytes exactly as transmitted, against the public key the
  message carries. The verifier is checked against the published OCMF conformance suite
  (`tests/fixtures/ocmf`, 154 of the 156 cases that carry a verdict; the other two are on
  secp192k1 and secp192r1, which it has no vectors for and reports as unverified, never as
  passing). It implements ECDSA over P-256, P-384, secp256k1, brainpoolP256r1 and
  brainpoolP384r1, the curves an Eichrecht meter keys a record with; the four beyond P-256
  are checked against Project Wycheproof's vectors (`tests/fixtures/x509`).
  Two things it does not check: pagination continuity across records, and whether the
  public key in the message really belongs to the station - the out-of-band key register
  is the CSMS's business, so the cases prove the record is signed and self-consistent,
  not that the station owns the key.
- **Certificate chains are verified, signatures included, but only for the algorithms
  implemented here.** A chain is checked for structure, validity window, CA flag and
  host name, and every signature in it is verified: RSA PKCS#1 v1.5 with SHA-1,
  SHA-256, SHA-384 or SHA-512, RSA-PSS with the hash, mask function and salt length read
  from the certificate's own parameters, and ECDSA over P-256 with SHA-256 or P-384 with
  SHA-384, the 384-bit arithmetic held to Project Wycheproof's 504 vectors. A certificate
  signed with any other algorithm or curve is reported as unverifiable rather than
  accepted. The fixtures in `src/ocppconform/certs` are generated test certificates.
- **Physical actions are simulated.** Cable in/out, parking bay occupancy, the EV
  suspending energy transfer, a firmware install and a reboot are all driven by the
  reference station's own state machine, or by a rig through the action API.
- **Timing is compressed.** Intervals that the specification describes in minutes
  (retry back-off, meter value intervals, connection timeouts) are configured to
  seconds in the cases. The messages and their order are what is checked.
- **One connection at a time.** The mock CSMS serves a single charge point per run.
- **The charge-point lane has no open alternative to compare against.** Checked in the
  tools' own sources (2026-12-16), not assumed: tzi-OCTT is an OCPP CSMS test suite,
  its cases are the `_CSMS` ones, and nine distinct charge-point case ids appear
  anywhere in its repository; juherr's open-ocpp-tck states its scope as role CSMS in
  `OCA-201-SELECTION.md`.

## Contributing

Contributions are welcome, with one rule: a case is only added when it asserts
something the document actually requires, and it comes with a fault that its own
assertion catches.

1. Pick a case from the Part 6 charge-point inventory.
2. Write it in the matching `src/ocppconform/cases/<block>_*.py` module, with `id`,
   `table`, `purpose`, `assertions` and one `FaultSpec`.
3. Run it: `ocppconform run --case <ID>`.
4. Run the matrix: `ocppconform fault-matrix --scope expected`.
5. If the station needs behaviour it does not have, add it to `cp.py` with the fault
   that breaks it.

Please do not paste text from the OCA test-case document into the repository: case IDs
and table numbers are references, the descriptions and assertions here are written for
this project.

Two notes for a local run. The unit tests take about five to twelve minutes, longer than
some tooling allows one command to run. `python3 -m unittest discover -s tests -q` is the
whole thing, and `scripts/suite_chunks.py` runs the same suite in pieces small enough for a
capped shell:

    python3 scripts/suite_chunks.py --list        # what each chunk covers, and the counts
    python3 scripts/suite_chunks.py --run 3       # run chunk 3 of 12
    python3 scripts/suite_chunks.py --module test_21   # one module, still under the CI's
                                                       # own discovery and import root

The chunker matters more than it looks. `python -m unittest tests.test_16` is not the same
test environment as `python -m unittest discover -s tests`: the first puts the repository
root on `sys.path` and the second puts `tests/` there, so a test module that imports a
helper beside it resolves under one and not the other. That difference kept the 1.6 sweeps
red for two dispatch runs while the suite job stayed green. Run the CI's command, or this
script, and not a module path. Seven 2.1 cases watch minutes of real clock time and declare timeouts of 180 to
240 seconds, so a full 2.1 run needs a budget above four minutes; CI runs those seven one
at a time in its slow sweep for exactly that reason.

The design, and why each decision was taken, is in
[`docs/DESIGN.md`](docs/DESIGN.md) and [`docs/PROJECT.md`](docs/PROJECT.md). Changes
between releases are in [`CHANGELOG.md`](CHANGELOG.md).

## Licence

Apache-2.0. See `LICENSE`.
