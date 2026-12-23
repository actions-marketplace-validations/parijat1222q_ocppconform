# Why this tool exists, and what it does not claim

In one sentence: this runs the official OCA case list on the charge-point side,
reports per certification profile how much of the mandatory and conditional list
it covers, and gives every case a fault that proves its own check can fail.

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
it, case for case, against the editions it names: every charge-point case of OCPP
2.0.1 Part 6 in both the FINAL 2023-06-30 list (230) and Edition 4 (423, and 424
cases registered once the one case only the 2023 list carries is counted), every
charge-point case of OCPP 2.1 Part 6 Edition 2 (577), and every charge-point case
of the OCPP 1.6 test case document OCTT 2026-02 (107).

## The problem is not hypothetical

Two documents, neither of them ours, say what this suite is for.

**The standards body names the failure class.** The Open Charge Alliance's
[Migrating Charging Stations](https://openchargealliance.org/wp-content/uploads/2025/11/migrating_charging_stations-v10-1.pdf)
whitepaper (v10.1, November 2025, section 6.1) reports that one of the most
prevalent challenges when migrating a charging station to a different backend is
a lack of interoperability, and describes it as arising when the station and the
CSMS each interpret the OCPP standard slightly differently. Its remedy is
certification of both sides, which is checked on the OCA website. A conformance
suite on the charge-point side is how a team finds those differing
interpretations before a lab, or a customer, does.

**A vendor documents the defects in its own shipped firmware.** ABB's release
notes for Terra AC Wallbox firmware v1.6.9 (PTB variant,
[PDF](https://library.e.abb.com/public/e243c2448ace41e692d55e1d4c8633aa/Release%20notes%20Terra%20AC%20FW_v1.6.9_PTB_EXTERNAL.pdf))
list, among the issues fixed, that the sequence of `StatusNotification` messages
was incorrect when a transaction stopped, and that uploading an offline
transaction could stall when the `startTransaction` response took minutes. Both
are message-level defects a case can catch: a wrong sequence is an ordering
assertion, and a stalled upload is a case that goes offline, comes back and
requires the queue to drain.

Those are the two ends of the same problem: a standard that leaves room for
interpretation, and a product that got the resulting messages wrong. Neither is
hypothetical, and neither needs a competitor named to make the point. What is
commoditised is showing that a charger speaks OCPP at all. What is not is the
official case list per certification profile, run on the charge-point side, with
a fault behind every check.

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
- **Signed meter values are verified as OCMF records, within limits.** The reference
  station signs a real record with a fixed test key, and the cases verify the signature
  over the bytes as transmitted, against the key the message carries. What that does not
  prove: that the key belongs to the station (the out-of-band register is not consulted),
  that pagination across records is continuous, or that the record is on a curve other
  than P-256 - the verifier implements P-256 and says so when a record uses another.
- **Plug and Charge validates structure, not signatures.** The contract certificate
  chain is parsed, checked against its validity window and against a trusted
  mobility operator root, and read for its EMAID. No signature is verified and no
  OCSP responder is called, so the plug-and-charge cases prove the station's
  decision and its messages, not the chain.
- **Physical actions are simulated.** Cable in and out, a card at a reader, a
  firmware install and a reboot are driven by the reference station's own state
  machine. A case that would need hardware to behave differently is not written,
  and the coverage table says so by ID rather than hiding it in a paragraph.
- **Not OCA certification, and not affiliated with it.** OCA certification is a paid
  lab process against a filled-in PICS
  ([certification page](https://openchargealliance.org/certificationocpp/certification-ocpp-2-0-1/)).
  This tool is what a team runs before and between those events.
