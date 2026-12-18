# Changelog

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
