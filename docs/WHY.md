# Why this tool exists, and what it does not claim

## The gap

The open-source OCPP tooling tests one side of the protocol: the CSMS.

- [tzi-OCTT](https://github.com/tzi-app/tzi-OCTT) is a pytest suite that drives a
  mock charge point at a CSMS and needs a trigger API in that CSMS.
- [open-ocpp-tck](https://github.com/juherr/open-ocpp-tck) is a TypeScript TCK that
  points a pinned simulator at a CSMS; its own issue
  [#3](https://github.com/juherr/open-ocpp-tck/issues/3) proposes adding charge-point
  conformance testing and says it is not built.
- [ocpp-interop](https://github.com/otfabric/ocpp-interop) packages several stacks
  behind one container contract and tests them against each other. That is
  interoperability, not case-by-case conformance.

A charge-point vendor's product is the other side of that wire. This suite covers
it: every charge-point case of OCPP 2.0.1 Part 6 (FINAL, 2023-06-30), and the
charge-point cases of the OCPP 1.6 test case document as they land.

## The method, and why it is worth trusting

**The case list comes from the document, not from what looks reasonable.** The
inventory in `part6_inventory.json` is parsed from the published PDF and every case
carries its table number. `docs/COVERAGE.md` reconciles that list against the
registered cases, so the answer to "is everything covered" is a table, not a claim.

**Every case carries a fault that must make it fail.** A green case proves the
reference station sent the right message; only a deliberate defect proves the case
would notice if it did not. `fault-matrix` injects one named defect per case and
reports `caught` only when that case's own named assertion is the one that failed.
This is mutation testing in all but name, and the literature says it is the measure
that matters: coverage alone correlates weakly with a suite's ability to find
faults (Mind the Gap, ISSRE 2023), while assertion strength tracks effectiveness
(Zhang and Mesbah, FSE 2015). A suite whose fault score is 100% of its own cases
has at least shown that each case can fail for the reason it claims.

**Assertions are named for the behaviour.** "seqNo increments by exactly one"
survives a payload refactor; "seqNo check" does not, and tells a reader nothing when
it goes red.

**Every fact the specification leaves open is a setting.** Identity, EVSE layout,
idTokens, intervals, tolerances, security profile, certificate paths, device-model
variables: all in `ocppconform.toml`, all with provenance in `config show`. A
conformance result that depends on a hidden constant is not reproducible.

## What it does not claim

- **Passing does not certify a product.** The suite runs a reference charge point.
  It shows the cases work; it says nothing about a third-party station until that
  station is the one being driven.
- **The fault matrix is not a proof of correctness.** It proves each case can fail
  for its declared reason. It cannot prove the set of faults is representative.
- **Signed meter values are structural.** The reference station holds no signing
  key, so the cases assert the shape of a `signedMeterValue`, never a signature.
- **Physical actions are simulated.** Cable in and out, a card at a reader, a
  firmware install and a reboot are driven by the reference station's own state
  machine. A case that would need hardware to behave differently is not written,
  and the coverage table says so by ID rather than hiding it in a paragraph.
- **Not OCA certification, and not affiliated with it.** OCA certification is a paid
  lab process against a filled-in PICS
  ([certification page](https://openchargealliance.org/certificationocpp/certification-ocpp-2-0-1/)).
  This tool is what a team runs before and between those events.
