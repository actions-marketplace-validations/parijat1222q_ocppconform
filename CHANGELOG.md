# Changelog

## 1.4.0 - 24 December 2026

### 1.6 external mode

A 1.6 run can be pointed at a station that dials in. The driver answers each case from what a
CSMS can see: the rig for physical actions, the connection's own record for what the station
said, and CSMS messages for configuration and certificates. Anything that needs the station's
internal state is a named skip, never a pass.

- A sweep of all 107 1.6 cases against the independent station in this repository reports 58
  pass, 0 fail, 49 skip and 0 error, sequentially, six cases per process.
- The 1.6 slow job is green on Python 3.10, 3.11, 3.12 and 3.13.
- A station that reconnects keeps what it queued while the link was down, and the rig follows
  the new connection, so a case after a reset reads the station that is there.
- A case is told what a station that dials in cannot be asked, rather than being run against
  defaults it did not ask for.

### The 1.6 security extension

- The five extension cases run end to end: the station installs, reports and deletes root
  certificates, takes a signed chain as its station certificate, and uploads its log with the
  Idle, Uploading and Uploaded sequence.
- The twelve message schemas the extension needs are carried in `schemas16/` and are not
  vendored from OCA; `NOTICE.md` says so.
- `GetLog.req` now carries `log.remoteLocation`, which the extension requires and which the
  case was not sending.
- A rig action makes a connector's lock stuck, so the unlock-failure case can run against a
  station that really fails to unlock rather than one that is asked to pretend.

### A run that broke something says so

- A run that lost the station, or could not put the station back the way it found it, exits
  non-zero instead of reporting a clean pass.
- A sweep stops when the station never dialled in, rather than turning one fact into a hundred
  setup failures, and names what the restore could not undo.
- The keys a run puts back are the ones the station reported and the case changed.

### A filestore for firmware and uploads

- The suite runs a local HTTP server for the files a case hands a station, so a firmware update
  or a diagnostics upload goes somewhere real.
- A request is recorded before it is answered, which closes a race on a fast station.

### Schema and protocol fixes

- A schema check validates `multipleOf` and `format: uri`.
- Two payloads the 1.6 extension cases were sending were wrong: a certificate hash data object
  sent as a certificate id, and a request without the field the document requires.
- A 2.1 one-way message goes on the wire as a SEND.
- A WebSocket close code the standard forbids is a protocol error.
- An OCMF record whose P-384 signature is the raw pair of 48-byte integers verifies.

### Release

- The release workflow asks the publish workflow to run with the job's own token, so a
  published release reaches PyPI without a hand-run dispatch. A test pins it.

### Limits that are still real

- **1.6 external mode has not been run against a station in a lab.** The numbers above are
  against the independent station in this repository, which dials in over a real socket. That
  is a socket test, not an interoperability test.
- Signed meter values are verified as OCMF records with the limits the README states: key
  binding and pagination are not checked.
- Certificate chains are verified for the algorithms implemented here, as the README lists
  them.

## 1.3.0 - 23 December 2026

### Part 6 Edition 4, and an edition selector

A 2.0.1 run now says which edition of Part 6 it tested against, and can test against
either. `--part6-edition 3|4` (or `run.part6_edition`) selects the document: Edition 3
is the FINAL 2023-06-30 list and stays the default; Edition 4 is the 2025-12-03
revision that OCA's Test Procedure v3.2.1 section 7.2.1 makes the basis for
conformance testing, with no transition window.

- The flag picks the edition's case list. Edition 3 runs its 230 charge-point cases;
  Edition 4 runs the 422 the suite carries of that edition's 423 (`TC_B_08_CS` is
  retired in Edition 4 and `TC_N_63_CS` needs a field only 2.1 defines). A case the
  target edition does not list is refused by name, with the edition that does.
- The report header, the suite JSON and the coverage block record the edition and its
  document, so a report cannot claim the wrong one.
- An Edition 4 run no longer passes a case whose Edition 4 assertion is not written.
  `src/ocppconform/part6_editions.py` carries two checked-in lists, both of which may
  only shrink: `EXPECTED_FAILURES` (the Edition 4 assertion is written and the station
  does not meet it, so the case runs and fails) and `NOT_YET_ENCODED` (the assertion is
  not written, so the runner skips the case under Edition 4 with that reason instead of
  claiming a pass it cannot support). An Edition 3 run is untouched by both.
- CI runs both editions. The Edition 3 job must stay green. The Edition 4 job runs with
  `--fail-on none` and then checks the run against both lists through
  `scripts/part6_edition4_gate.py`: an expected failure that does not fail, a
  not-yet-encoded case that runs at all, or any unlisted red or skip fails the job.
  Under `--fail-on none` the `result:` line now still says red, so a CI log cannot read
  green over a report with a failed case in it.
- `TC_E_22_CS` is the one case whose requirement the editions word differently. It now
  asserts Edition 4's text under `--part6-edition 4`: an Ended event with chargingState
  `EVConnected` and stoppedReason `StoppedByEV`, where Edition 3 also accepted an
  Updated event with `SuspendedEV`. The reference station does not meet that, so an
  Edition 4 run is red on this one case until it does. Nothing else in the case set
  changed: the remaining Edition 4 assertion changes are not encoded yet.

### External mode for all three protocols

A run can be pointed at a station that dials in, instead of the suite's own station, and it
now covers 2.0.1, 2.1 and 1.6. The driver answers a case from what a CSMS can see - the wire,
the rig through the action API, the station's own record of the connection - and anything
that needs the station's internal state is a named skip, never a pass. `docs/EXTERNAL-COVERAGE.md`
is generated from the cases by `scripts/external_coverage.py` and says, for every case that
cannot run against real hardware, which substitute would let it and which limitation stops it.

- 1.6 external mode is new (`src/ocppconform/external16.py`). It has not been run against a
  station made by somebody else: the only station it has driven is the reference station
  dialling in over a real socket.
- A private member of the reference station reached in an external run is a named skip, not
  an `AttributeError`.
- The restore between cases frees a locked connector, puts the reserved network profile slot
  back, and records every step it could not undo so the run exits non-zero.
- The rig can suspend and resume a connector, reset one, power-cycle the station, and carry
  unplug, disconnect and the EMS limits.

### Signed meter values are verified

Meter values that carry an OCMF record are verified as records: the signature over the
payload bytes exactly as transmitted, against the public key the message carries.

- Curves: P-256, P-384, secp256k1, brainpoolP256r1 and brainpoolP384r1. Every one is held to
  published vectors - the OCMF conformance suite for P-256 (154 of the 156 cases that carry a
  verdict; the two left are secp192k1 and secp192r1, reported as unverified with the reason),
  and Project Wycheproof for the rest (1477 signatures, valid and invalid alike).
- Not checked, and said so in the README: pagination continuity across records, and whether
  the public key in a message really belongs to the station.

### Certificate chains

A chain is checked for structure, validity window, CA flag and host name, and every signature
in it is verified: RSA PKCS#1 v1.5 (SHA-1/256/384/512), RSA-PSS with the parameters read from
the certificate, and ECDSA over P-256 and P-384. The DER parser is strict for X.509 - a chain
that accepts a non-canonical signature is a forgery hole - and lenient for OCMF, whose
conformance suite records a non-canonical signature as a deviation and still expects it to
verify.

### Schema validation

Every payload in every 2.1 case is checked against the vendored 2.1 schemas, per frame and in
both directions, and every 1.6 payload against the 56 vendored 1.6J schemas. Both sweeps found
real defects in the suite's own payloads: a tax breakdown inside `totalCost.total`, a tariff
object inside `tariffAssignments`, a reservation time sent as a float, a null `parentIdTag`, a
missing `stackLevel`, a composite schedule returned as a list, a transaction id at the wrong
level.

### Running the suite

- `scripts/suite_chunks.py` runs the suite job's own command - the same discovery, the same
  import root - in chunks that each fit one shell call, with a time budget and a record of
  which tests are slow.
- `ocppconform.ports.free_port` asks the kernel for a port instead of naming one, so a run
  does not collide with another run's listener.
- The offline-silence deadline tests climb a scaled retry ladder, so they prove the same
  thing in seconds instead of waiting out the policy.

### Fixes since 1.2.1

177 fixes, 95 test changes and 21 documentation changes. The ones that changed behaviour:

- `ocppconform ci` now runs where the configuration points it: `run.external_url` is read, and
  a 2.1 run keeps the station and CSMS the config describes.
- The RPC layer reads the two message types OCPP 2.1 adds, `CALLRESULTERROR` and `SEND`.
- A failed plug retention lock stops its own connector rather than the station.
- A clamped cost reports `total` as a total, not a copy of the fixed price.
- A tariff assignment names its tariff instead of carrying it.
- The reservation usage is whole minutes, as the schema says.
- 2.0.1 cases no longer declare a fault against a check they do not make.

## 1.2.1 - 19 December 2026

Three checks were verifying the wrong field, so a station that claimed the EVSE was
sleeping would have passed them. No case, assertion, fault or report format changed.

### The three checks

When the reference station was corrected to put `evseSleep` on the `TransactionEvent`
itself, where OCPP 2.1 defines it, two checks went on reading
`transactionInfo.evseSleep`. Nothing writes that field there any more, so both saw
`None` on every event and passed whether or not the station claimed to sleep:
`TC_K_135_CS`, whose declared fault the nightly run caught, and `TC_Q_126_CS`, which
the nightly had not reached because a run stops at the first case that fails.

Both read the field where it is now, and with the fault injected `TC_K_135_CS` fails
and names the values it saw.

`TC_E_01_CS`'s 2.1 fault still declared the check text from before `triggerReason` was
renamed, so its guarantee would have failed next once the first two were fixed. It
names the check the case makes now.

Nothing was weakened to make a run green. The faults are the same faults, and the two
checks assert what they were written to assert.

## 1.2.0 - 19 December 2026

The suite now validates what a 2.1 station sends against the 2.1 schemas themselves,
and that check found real payload defects. Two commands are new (`declare`, `verify`),
two run options record what a report needs before it leaves the machine (`--sign-key`,
`--firmware-image`), and one behaviour changed: a run in which every case skipped is
NO RESULT and exits 3, where it used to print PASS.

### The 2.1 schemas, vendored, and every 2.1 case validating against them

- 181 files from the OCPP 2.1 Part 3 set (90 actions, request and response, plus the
  one-way NotifyPeriodicEventStream payload), unmodified, with `NOTICE.md` recording
  the source commit, the edition and the second mirror every file was compared against
  byte for byte. Until now the 2.1 runner inherited the 2.0.1 `SchemaStore`, so a 2.1
  payload was validated against the wrong document: `TransactionEventRequest.evseSleep`
  validates against 2.1 and is rejected by 2.0.1.
- All 19 blocks and all 577 2.1 cases validate every request the station sends against
  its schema. 576 were measured in a sweep; `TC_I_116` needs 130 seconds of real
  charging time and carries the check, run on its own. The 2.0.1 cases still assert
  structure only, and `docs/DESIGN.md` now says so instead of claiming every request is
  validated.
- The validator checks `format: date-time`, and evaluates the JSON Schema combinators
  (`allOf`, `anyOf`, `oneOf`, `not`, `if`/`then`/`else`) instead of accepting them
  unread.

### What the schema checks found

Fifteen payload defects across eight blocks, every one fixed at the station that sent
it, five of them wrong in both protocols. The cases carry the assertion that caught
each:

- **R, DER.** `SetDERControl` settings went out without the priority the 2.1 schema
  requires and with unit `W`, which `DERUnitEnum` does not contain; the station then
  reported the same malformed settings back.
- **S, battery swap.** `SampledValue.value` was a string where 2.1 types it a number.
- **Q, V2X.** `chargingRateUnit` carried the controller's supported list (`"A,W"`)
  instead of one unit; a meter reading used reading context `Transaction.Started`,
  which is not in the enum; `ReportChargingProfiles` was sent without
  `chargingLimitSource`, with `evseId` inside each entry and a single schedule object
  where 2.1 has an array; `evseSleep` sat inside `transactionInfo`; and a
  `LocalFrequency` period carried its V2X data in a `v2x` object instead of
  `v2xBaseline`, `v2xFreqWattCurve` and `v2xSignalWattCurve`.
- **O, display.** The priority was `Normal`, which 2.1 renamed `NormalCycle`.
- **C, authorization and settlement.** `TransactionLimitType` carried a currency field
  2.1 does not have, and `NotifySettlement` went out without the required
  `settlementAmount`.
- **J, meter values.** `MeterValuesRequest` carried a top-level `timestamp` that
  neither document defines and string values where 2.1 types a number. Wrong in both
  protocols.
- **E, transactions.** `triggerReason` was `PowerPathClosed`, which
  `TriggerReasonEnumType` does not contain in either document. Wrong in both protocols.
- **N, diagnostics.** `NotifyCustomerInformation` was sent without the required
  `seqNo` and `generatedAt` (both documents), and `NotifyMonitoringReport` carried a
  `config` field no schema defines and was missing 2.1's `eventNotificationType`
  (both schemas).
- **C, in a 2.0.1 run.** Five 2.0.1 Core cases share their body with their 2.1
  counterparts, so they carry the schema assertion too, and it found what the 2.0.1
  cases could not: the 2.0.1 station sent `SampledValue.value` as a string, and the
  2.0.1 schema types it a number as well. The station sends a number in both protocols
  now, and a clean 2.0.1 sweep is 424 of 424.
- **K, smart charging.** No payload defect. Ten assertions read a reported
  `chargingSchedule` as one object where 2.1 has an array; they read the first entry
  now and assert the same period, limits and start time.

### Two commands and two options for a report that leaves the machine

- `--sign-key` writes `suite.sig.json`, an Ed25519 signature over the report files, and
  `ocppconform verify DIR` recomputes the digests and names every reason the report
  does not hold: an edited file, a missing file, a swapped key. A signature proves the
  report came from that run and has not been edited, and nothing more.
- `--firmware-image` records the image's name, size and SHA-256 beside the
  `FirmwareVersion` the station itself reported. Without it the report says the hash is
  unknown, and why: the CSMS never holds the bytes. No placeholder that a reader could
  mistake for a hash.
- `ocppconform declare --family family.json --report DIR` writes a product family
  declaration (`suite-declaration.json` and `.md`): the representative that was tested,
  every member and whether it was tested, and what produced it - suite version and
  commit, protocol, schema set, capability declaration digest, report digest and
  signing key, dates, mode and case counts. It refuses to be built on a run with a
  failing or error case, on a capability declaration whose digest is not the one the
  run used, on a representative that is not among the members, and on a signature over
  an unsigned report. Both formats carry the same sentences about what it cannot say,
  and a test fails if the artefact ever calls itself a vendor declaration.

### A run where nothing executed is not a pass

A run in which every case skipped printed PASS, because the verdict looked only at
failed and errors. `SuiteResult.verdict` is now `pass`, `fail` or `no-result`; the JSON
carries it, the Markdown and HTML reports print `NO RESULT` with the count of skipped
cases, and `ocppconform run` exits 3 for it (0 pass, 1 fail, 2 refused before running).
`tests/test_verdict.py` covers the three formats and the exit code.

### A case sees only its own frames

In external mode one connection carries the whole run, and `CaseContext.cp_calls()`
used to prepend the connection's whole call history to every case's window. One
`TransactionEvent` or `StatusNotification` from an earlier case satisfied every later
case that asserted `any(...)` over it, even when the station sent nothing.
`cp_calls()` now returns the case's own window; the reusable Booted state reads the
connection record through `cp.connection_calls()` as it already did, and the EV-timeout
wait reads the case's window rather than the run's. `tests/test_external_frames.py`
runs three cases against one station over a real socket: the third asserts on a frame
the station never sent for it and must fail, and the test fails on the old code.

### Certificates: the chain is verified, not just described

`x509.verify_chain` now verifies every signature in the chain, the installed root's
self-signature included: RSA PKCS#1 v1.5 with SHA-1, SHA-256, SHA-384 and SHA-512, and
ECDSA over P-256 with SHA-256, in pure Python with no new dependency. A chain whose
names line up but whose signature was made by another key now fails, and the reason
names the certificate, the issuer and the algorithm. An algorithm or curve the module
does not implement is reported as unverifiable rather than accepted. The arithmetic is
pinned to Google's Wycheproof vectors (0.9rc5) in `tests/test_x509_signatures.py`, and
two new fixtures, `chain-forged.pem` and the ECDSA `chain-ec.pem`, cover the forgery
and the EC path. The plug-and-charge decision path still uses its own name-based rule
and does not verify signatures; the README, `docs/DESIGN.md` and the `pnc` docstring
say so and point at the path that does. Signed meter values stay structural: the
reference station holds no signing key.

### External mode

- A station's state is put back between cases: a connector a case left Inoperative, or
  a device-model value a configure hook set, no longer becomes the next case's starting
  state.
- `--protocol 1.6 --external` is refused with exit 2 and an error that names the limit.
  The 1.6 cases have no external path, and the run used to fall through to the suite's
  own 1.6 station and report a pass for a charge point it never spoke to.
- A case that reaches a member only the reference station has (its reservations, its
  display, its charging-profile store, the running transaction) skips with that member
  named, in every protocol, instead of failing as an error that reads like a station
  fault. Against the reference station in external mode the 16 2.0.1 cases that
  reported `AttributeError` are now skips, and the 2.1 list reports none.
- The 2.1 cases that script the station's boot response (`TC_B_02_CS`, `TC_B_03_CS`,
  `TC_B_30_CS`) carry `needs_controlled_boot`, as their 2.0.1 counterparts did, so they
  skip in external mode instead of failing on a boot the suite did not trigger.
- The V2X power the cases assert is the EV's configured power
  (`ChargePointConfig.v2x_max_charge_power` and `v2x_max_discharge_power`), not a
  literal 10000/5000. Against a real station the cases check that a charge power and a
  discharge power were forwarded at all.
- A case can make the CSMS the decider, reversibly, before touching any cache, and can
  clear a station's authorization cache behind a flag when the case needs the CSMS to
  answer.
- A case's `configure` values are applied to a station that is not ours, and the
  station's own EV connection timeout is driven and the answer it causes is read.
- A station that refuses `SetVariables` with a CALLERROR makes the case skip with the
  code and description instead of `RpcError`, and a failed read back is recorded
  instead of passing for an unknown value.
- The 2.0.1 mock CSMS honours `require_basic_auth`: it closes the upgrade and records
  the refusal, as the 1.6 mock already did.
- Frames keep the CALLERROR `errorDetails` element with a `details_ok` verdict, and
  what the suite sends is always an object, never `null`.
- An external report's footer names the charge point that was tested instead of saying
  it was the suite's own reference simulator.
- The four transaction-retry cases wait on the transmissions they assert about instead
  of sleeping a fixed eight seconds: block E went from 110 s to 85 s and the assertions
  are unchanged. `tests/test_no_hang.py` runs two of them inside `asyncio.wait_for`, so
  a case that never finishes fails in under a minute.
- README, `docs/DESIGN.md` and the quickstart say what external mode covers: 2.0.1 and
  2.1, never 1.6, and where a 2.1 external run gives less than a 2.0.1 one.

### Limits that are still real

- The 2.0.1 cases assert structure only. They carry no schema assertion, so a payload
  wrong by the 2.0.1 document's own definition is not caught by the specification's
  definition of wrong.
- Seven 2.1 cases need between 48 and 131 seconds of real charging time. Their faults
  were measured one case at a time, in a detached process, and the README says which
  ones.
- 1.6 is simulated only: there is no external path for it.
- The six performance parameters are measurements on the machine that ran the suite,
  not a laboratory's numbers.
- The plug-and-charge decision path is name-based, and signed meter values are
  structural.
- `declare` is not an OCA Vendor Declaration of Conformance, carries no performance
  measurement and certifies nothing.

## 1.1.0 - 18 December 2026

Three capabilities, and the fixes that came out of running them. No case, assertion or
report format changed.

### The PICS workbook, read directly

`ocppconform pics import` and `ocppconform run --pics` now take the OCA's PICS Excel
workbook as well as the suite's own declaration file. The form computes its own
"Perform test for certification" column, so the reading is checkable: `pics import`
says where the suite disagrees with the form, which cases the declaration leaves
undecided because it answers none of their conditions, and which cases of the document
are not in the form at all. On the blank 2.0.1 CS workbook it selects 122 cases, leaves
out 320, leaves none undecided, agrees with the form's column on every row, and reports
17 cases of the document that the form does not list. The declared product subtype is
read too, which is what resolves the last case the capability answers alone left
undecided. The workbook is parsed with the standard library, so no dependency is added.

### An action API, so external mode stops skipping the physical cases

`ocppconform run --external ... --actions http://host:port` points a run at a rig on the
station's side that performs the actions a CSMS cannot: cold boot, plug in and plug out
per connector, present a token, suspend and resume energy transfer, enter and leave a
parking bay. The semantics follow OCPP 2.0.1 Test Procedure v3.2.1 section 6.1.3; the
paths and bodies are this suite's, and the code is not a copy of the OCA's interface,
which is distributed on application. A rig answers `200` when the action happened, `4xx`
with an error body when it did not, and `501` when it cannot do it at all, and the case
then skips with that reason instead of reporting an error that reads as a station fault.
`examples/everest_rig.py` is a complete rig for an EVerest SIL station. Run against a
two-EVSE EVerest stack and the blank 2.0.1 CS declaration, the 70 cases that skipped
before the action API skipped 50 with it: 20 of those 70 became results, 12 pass, 7 fail,
1 error.

### The six performance parameters of section 8

OCA's 2.0.1 Test Procedure v3.2.1 section 8 measures six parameters and reports them as
information on the certificate, and the Vendor Declaration of Conformance excludes them,
so a vendor cannot see their own numbers before paying for a run. Every frame is
recorded with a timestamp, so the report measures the same six from a run that already
happened: OCPP triggered function time for non reporting and for asynchronous reporting,
OCPP response time, Authorize response time, transaction authorisation time and
transaction end time. The JSON, Markdown and HTML reports carry them, and say which
parameters no case produced the messages for. They are measurements on the machine that
ran the suite, not a laboratory's numbers, and the report says so next to every number.

### External mode and protocol fixes

- A case in external mode sees the connection's own calls, not only the frames inside
  its own window.
- A station's boot, registration and record survive a reconnect, and the runner waits
  for the station to dial in and keeps the endpoint open.
- `FormationViolation` is accepted as an error code, as OCPP-J defines it.
- `TC_A_04_CS` keeps the availability report as a check, and `NotifyEvent` is required
  only where the test-case table asks for it.
- A report request is timed to the page that ends its batch, not to the last page a case
  happened to read, so the asynchronous reporting parameter measures the message that
  answers the request.

### Packaging and CI

- The release workflow publishes to PyPI over trusted publishing: the job proves which
  workflow it is with a short-lived OIDC token, so the repository stores no PyPI
  credential. The upload takes the files already attached to the GitHub release and
  verifies them against the published `SHA256SUMS`, so what PyPI serves is the byte
  sequence a reader can download and check. `SHA256SUMS` itself stays out of the upload
  directory, because PyPI rejects anything that is not a wheel or an sdist.
- The README is rewritten around what the suite is, who it is for and the commands a
  reader copies first, with the three capabilities above stated with their boundaries.
- The PyPI listing carries a summary, eleven keywords, twelve classifiers and the five
  project URLs it had none of. The metadata appears on the package page with this
  release, since PyPI reads it from the uploaded distribution.

## 1.0.1 - 18 December 2026

A 1.6 run could hang in teardown on Python 3.12 and 3.13, because 3.12 made
`Server.wait_closed()` and `StreamWriter.wait_closed()` wait for handlers and transports
to finish, and the 1.6 mock CSMS awaited that with no bound. In this repository it was
the nightly's 1.6 sweep cancelled at 40 minutes on those two versions; for a user it was
`ocppconform run --protocol 1.6` never returning. Teardown is now bounded in
`csms16.stop()`, the 2.0.1 listener close and `ws.close()`, and `ws.close()` re-raises
`CancelledError` instead of swallowing it. The action also sets `overwrite: true` on its
artifact upload, so a second use in one job no longer fails on a duplicate name, and a
self-test workflow runs the action here as a caller would. No case, assertion or report
format changed.

## 1.0.0 - 18 December 2026

The first published release. The wheel and the sdist are attached to the GitHub
release for this tag, so the suite installs with `pip install` from that wheel or from
the tag itself, without a clone. `.github/workflows/release.yml` builds both from a
tag after checking that the tag, `pyproject.toml` and `src/ocppconform/__init__.py`
name the same version, installs the wheel into a clean environment, and publishes the
release with a `SHA256SUMS` file. `action.yml` is a composite action a pipeline calls
in one step; its inputs, outputs and exit codes are in `docs/GITHUB-ACTION.md`, and
`tests/test_action.py` fails if the action, the script behind it and the CLI parser
disagree about an option.

### The 2.1 and 1.6 documents, and 2.0.1 Edition 4

Every number here was measured on this tree and is reproduced by the reports and the
matrix, not estimated:

- **OCPP 2.1 Part 6, Edition 2 (2025-12-03)**: 577 charge-point cases, one per case
  in the document, each declaring a fault that names the check it must fail. Errata
  2026-11 is applied. Run with `ocppconform run --protocol 2.1`; the case-by-case
  record is `docs/COVERAGE-21.md`.
- **OCPP 1.6 OCTT test case document, 2026-02**: 107 charge-point cases, each with
  a fault. Run with `ocppconform run --protocol 1.6`; the record is
  `docs/COVERAGE-16.md`.
- **2.0.1 Edition 4 (2025-12-03)**: the 2.0.1 registry carries all 423 Edition 4
  charge-point cases plus `TC_B_08_CS`, which Edition 4 no longer lists, so 424 in
  all. The 194 cases Edition 4 added are recorded one by one, with the actions each
  names, in `src/ocppconform/portability201.json`.
- **The fault matrix covers all three**: 107 of 107 for 1.6, 424 of 424 for 2.0.1
  Edition 4, and 570 of 577 for 2.1. The seven 2.1 faults not run belong to the cases
  that need minutes of real charging time in one case; they are named in the README
  and counted as not run rather than as passed.
- **The CLI covers all three**: `list` and `faults` take `--protocol`, `--case`
  accepts a block prefix, and `run --shuffle [SEED]` runs the cases in a shuffled
  order and records the seed in the report so the order can be repeated exactly.

### The 2023 2.0.1 document, case by case

The charge-point side of OCPP 2.0.1 Part 6 (Test Cases, Core & Advanced Security,
FINAL, 2023-06-30) is covered end to end.

- **230 cases**, one per charge-point case in the document, across blocks A (15),
  B (40), C (33), E (46), F (24), G (20), J (10), K (1), L (15), M (14), N (10)
  and P (2). Blocks D, H and I contain no charge-point cases.
- **2182 assertions**, all holding in a single simulated run: 230/230 cases pass
  in about 36 seconds with `--concurrency 8`.
- **230 injected faults**, one per case, each caught by the assertion it is
  declared against (`ocppconform fault-matrix --scope expected`: 230 declared,
  230 caught, 0 missed).
- TLS with security profiles 1, 2 and 3, certificate install, list and delete,
  a second CSMS listener, and the offline queue, authorization cache and
  device-model driven start/stop points the transaction cases need.
- Reports in JSON, Markdown and HTML, with a per-case Part 6 reference, the
  assertions, the values they saw and the WebSocket frames in both directions.
- `ocppconform ci`: one command for a pipeline, JUnit XML plus JSON, exit 0 green
  and 1 red, optional baseline comparison that exits 2 on a regression.
- `ocppconform compare old.json new.json`: what changed between two station
  builds, regressions first.
- `pip install ocppconform` gives a working console script with no runtime
  dependencies (one conditional `tomli` on Python 3.10). Verified from a fresh
  virtualenv against the whole suite.
- Every run prints the configuration source, station identity, effective
  concurrency and case timeout. Concurrency defaults to `auto` (CPU count, capped
  at 8).
- Capability declarations travel with the result: the declaration's path, SHA-256
  and resolved capabilities, a `not_run` array in the JSON, a `not_run` testsuite
  of skipped testcases in JUnit, and newly untestable / newly testable rows in
  `compare`.
- `ocppconform pics init` / `show` / `explain`: a capability declaration in place of
  the official PICS spreadsheet, and a run scoped to it that reports every case the
  declaration leaves untestable, by ID with the capability it needs. A Core-only
  declaration runs 183 of the 230 cases.
- `ocppconform config init` / `config show`: 47 settings covering every fact the
  specification leaves open, with provenance for each value. Runs on Python 3.10
  (with `tomli`) and 3.11+ (standard library `tomllib`).

- OCPP 1.6J support begins: a second reference charge point, a scriptable 1.6 CSMS,
  `ci --protocol 1.6`, and `docs/COVERAGE-16.md` reconciling the document's 102
  charge-point cases against the ones implemented (all 102 of them), and
  `fault-matrix --protocol 1.6` so the injected 1.6 faults are checked by the
  shipped command rather than by a script outside the repository.
- The OCPP 2.1 case list is recorded: 578 charge-point cases parsed from part 6 of
  the OCPP 2.1 specification, Edition 2 (2025-12-03), with `docs/COVERAGE-21.md`
  showing every one of them as not implemented yet. Recording the list first keeps
  the gap countable instead of a claim.

Two honest limits, unchanged by the count:

- The fault matrix proves each case catches its own declared fault, and the suite
  proves the reference charge point behaves. Neither proves that a third-party
  charge point conforms.
- Signed meter values from the reference charge point are structural
  placeholders. The cases assert their shape, never a signature.
