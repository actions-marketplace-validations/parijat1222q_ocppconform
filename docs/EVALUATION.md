# Benchmark evaluation: tzi-OCTT (read only)

Written 2026-12-15. tzi-OCTT was read as a benchmark. It was not forked, cloned
into this project, modified, or contacted upstream; nothing here is copied from it.

## Method

Read, on 2026-12-15: the repository metadata and file tree of
`github.com/tzi-app/tzi-OCTT` through the GitHub API, and its `README.md`,
`ChargingPointsConfig.md` and `1.6/README.md` through raw.githubusercontent.com.

Not done: running it. It needs a CSMS under test, TLS certificates and a trigger
API on that CSMS, so a run would have measured my ability to stand up a CSMS, not
the tool. Everything below is a structural and capability comparison from the
project's own documentation and layout, not a measured benchmark.

## What tzi-OCTT is

- MIT licensed, created 2024-11-08, `tzi-app/tzi-OCTT`, Python + pytest.
- Its own description: "Python (`pytest`) implementation of OCTT scenarios for
  CSMS verification against OCPP 2.0.1 and OCPP 1.6J, with experimental (alpha)
  support for OCPP 2.1."
- **The CSMS is the system under test.** The tool brings the charge point side
  and a trigger API the CSMS has to expose so the tool can ask it to do things.
- Size, from the repository tree: 1500 files. The 2.0.1 suite is 549 files, of
  which 252 are pytest modules under blocks `A`-`P`, plus 18 reusable-state
  modules and 5 schema helpers. The 1.6 suite is 75 test modules; 2.1 is 714 files.
- Based on OCPP 2.0.1 Specification Edition 4 (2025-12-03) and OCPP 1.6J (2025-11).
- Ships TLS certificates in `certs/` and a `CSMS_SETUP.md` covering six test
  charging stations, id tokens and the trigger API.

## What that means for this project

It is **complementary, not a substitute**. A suite whose system under test is the
CSMS cannot tell you whether a charge point is conformant: the roles are inverted,
the assertions point the other way, and the trigger API only exists on a CSMS.

The user's brief named the same split from the other side: `juherr/open-ocpp-tck`
("an OCPP conformance TCK you point at your CSMS: 47 OCPP 1.6 certification
scenarios, and 36 of the 147 OCPP 2.0.1 cases", charge point simulator in a
container, asserts on the captured wire log) also tests CSMSes. Both benchmarks
cover the CSMS side, so the charge-point side is where this project belongs.

## Comparison

| | ocppconform | tzi-OCTT | open-ocpp-tck |
| --- | --- | --- | --- |
| System under test | charge point | CSMS | CSMS |
| Protocol role played | CSMS (mock) | charge point(s) | charge point (container) |
| OCPP versions | 2.0.1, 2.1, 1.6 | 2.0.1, 1.6J, 2.1 alpha | 1.6J, 2.0.1 (partial) |
| Runtime dependencies | none | pytest + requirements.txt | containerised simulator |
| Needs something from the SUT | a WebSocket connection (external mode) or nothing (simulated mode) | trigger API, TLS certs | a driver file per CSMS |
| Case source | Part 6 of each document: 2.0.1 Edition 4, 2.1 Edition 2, 1.6 OCTT 2026-02 | OCTT scenarios, blocks A-P | OCA test cases, selection rule |
| Report formats | JSON, Markdown, HTML | pytest output | wire log |
| Fault injection | 1,108 faults, one per case, each mapped to a check | not a stated feature | not a stated feature |
| Case count now | 424 + 577 + 107 = 1,108 cases, one per charge-point case of each document | 252 pytest modules (2.0.1) | 36 of 147 2.0.1 cases |

The case counts are not comparable units: theirs are modules and scenarios, ours
are cases with explicit assertion lists. The row is there to be honest about scale,
not to invite a score.

The two right-hand columns are what those projects published on 2026-12-15, the day
they were read; they may have moved since. The ocppconform column describes this tree
as it is now: 424 2.0.1 cases (423 Edition 4 charge-point cases plus `TC_B_08_CS`),
577 2.1 cases and 107 1.6 cases, with one injected fault per case.

## What was taken from it, at the level of ideas

- **Part 6 block structure (A-P) and official case IDs.** tzi-OCTT organises by the
  same blocks, which confirms that following the document's own grouping is the
  workable shape. Our case IDs are the document's IDs (`TC_B_01_CS` etc.).
- **Reusable states as shared preconditions.** Part 6 section 2.18 defines states
  like Booted, EVConnectedPreSession, Authorized and EnergyTransferStarted. tzi-OCTT
  gives them their own modules; we modelled the same idea as helpers in
  `cases/_common.py` (`boot`, `booted`, `plug_in`). Promoting them to first-class
  objects is milestone 2 in `PROJECT.md`.
- **A minimal in-memory CSMS to validate the tests themselves.** Their `csms.py`
  plays that role for their suite; ours is `csms.py` for the mirror-image reason.

## What was deliberately not taken

- **pytest as the runner.** It would have been the fastest path, but it puts a
  dependency between the user and a run, and the report would be pytest's output
  rather than a conformance record with per-case assertions and wire traces.
- **TLS and the trigger API.** Both exist to serve a CSMS under test. Copying them
  would import a whole security-profile story this milestone does not cover.
- **Any code, test text or configuration.** Nothing was copied. The case text in
  this project comes from the Part 6 document directly.

## Conclusion

Build our own, on the charge-point side, with the Part 6 document as the source of
truth and tzi-OCTT as a benchmark for shape and scope. The read-only constraint
cost nothing: the two tools answer different questions.
