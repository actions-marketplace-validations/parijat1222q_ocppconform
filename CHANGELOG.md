# Changelog

## Unreleased

A case's frames are its own, and a run where nothing executed is not a pass.

- In external mode one connection carries the whole run, and `CaseContext.cp_calls()`
  used to prepend the connection's whole call history to every case's window. One
  `TransactionEvent` or `StatusNotification` from an earlier case satisfied every later
  case that asserted `any(...)` over it, even when the station sent nothing. `cp_calls()`
  now returns the case's own window; the reusable Booted state reads the connection
  record through `cp.connection_calls()` as it already did, and the EV-timeout wait reads
  the case's window rather than the run's. `tests/test_external_frames.py` runs three
  cases against one station: the third asserts on a frame the station never sent for it
  and must fail.
- A run where every case skipped printed PASS, because the verdict only looked at
  failed and errors. `SuiteResult.verdict` is now `pass`, `fail` or `no-result`, the
  JSON carries it, the Markdown and HTML reports print `NO RESULT` with the count of
  skipped cases, and `ocppconform run` exits 3 for it. `tests/test_verdict.py` covers
  the three formats and the exit code.

Certificate chains are now verified, not just described.

- `x509.verify_chain` verifies every signature in the chain, the installed root's
  self-signature included: RSA PKCS#1 v1.5 with SHA-1, SHA-256, SHA-384 and SHA-512,
  and ECDSA over P-256 with SHA-256, in pure Python and with no new dependency. A
  chain whose names line up but whose signature was made by another key now fails,
  and the reason names the certificate, the issuer and the algorithm. An algorithm or
  curve the module does not implement is reported as unverifiable rather than
  accepted. The arithmetic is pinned to Google's Wycheproof vectors (0.9rc5) in
  `tests/test_x509_signatures.py`, and two new fixtures, `chain-forged.pem` and the
  ECDSA `chain-ec.pem`, cover the forgery and the EC path.
- The plug-and-charge decision path still uses its own name-based rule and does not
  verify signatures; README, DESIGN.md and the `pnc` docstring say so, and point at
  the path that does. Signed meter values stay structural: the reference station
  holds no signing key.

External mode now says what it covers, and stops reporting work it did not do.

- `--protocol 1.6 --external` is refused with exit code 2 and an error that names the
  limit. The 1.6 cases have no external path: the run used to fall through to the
  suite's own 1.6 station and report a pass for a charge point it never spoke to.
- A case that reaches a member only the reference station has (its reservations, its
  display, its charging-profile store, the running transaction) now skips with that
  member named, in every protocol, instead of failing as an error that reads like a
  station fault. Against the reference station in external mode, the 16 2.0.1 cases
  that reported `AttributeError` are now skips, and the 2.1 list reports none. The
  exception is still an `AttributeError`, so `getattr(cp, name, default)` and
  `hasattr` keep working on the driver.
- The 2.1 cases that script the station's boot response (TC_B_02_CS, TC_B_03_CS,
  TC_B_30_CS) carry `needs_controlled_boot`, as their 2.0.1 counterparts already did,
  so they skip in external mode instead of failing on a boot the suite did not trigger.
- The V2X power the cases assert is the EV's configured power
  (`ChargePointConfig.v2x_max_charge_power` and `v2x_max_discharge_power`), not a
  literal 10000/5000. Against a real station the cases check that a charge power and a
  discharge power were forwarded at all, instead of requiring the suite's own rating.
- README and `docs/DESIGN.md` say that external mode covers 2.0.1 and 2.1, that 1.6 is
  simulated only, and where a 2.1 external run gives less than a 2.0.1 one.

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
