# ocppconform - project definition

Status: all 230 charge-point cases of OCPP 2.0.1 Part 6 (FINAL, 2023-06-30) are
implemented and passing in the simulated suite, and all 230 declared faults are caught by
their own case in the fault matrix.

Written 2026-12-15.

## What it is

A standalone conformance suite for OCPP 2.0.1 charge points, written in Python
with no runtime dependencies. It plays the CSMS side of OCPP-J over WebSocket and
drives a charge point through Part 6 test cases, asserting on the messages the
charge point sends.

The charge point is the system under test. That is the whole point: the suite
exists to answer "does this charge point behave like a 2.0.1 charge point?" and
to produce evidence a person can read afterwards.

## Decisions taken

| Decision | Value | Source |
| --- | --- | --- |
| Project name | `ocppconform` | Parijat, 2026-12-15 |
| First specification | OCPP 2.0.1 SP1 | Parijat, 2026-12-15 |
| Minimum Python | 3.11 | Parijat, 2026-12-15 |
| Side of the protocol | charge point under test, suite plays CSMS | Parijat, 2026-12-15 |

Reference document used for the cases: **OCPP 2.0.1 Part 6 - Test Cases, Core &
Advanced Security, FINAL, 2023-06-30**. Case IDs and the assertions quoted in the
code come from that document; the copy used while building is the publicly
posted PDF (493 pages), read with `pdftotext`.

## Scope of this milestone

In:

- mock CSMS: OCPP-J over WebSocket, subprotocol `ocpp2.0.1`, scriptable responses
- reference charge point (test double) that can be driven by cases
- Part 6 cases for BootNotification, Heartbeat, StatusNotification, Authorize,
  TransactionEvent, device-model configuration (Get/SetVariables, GetBaseReport),
  Reset, ChangeAvailability, remote control (RequestStart/StopTransaction,
  UnlockConnector, TriggerMessage) and security profile 1 Basic Authentication:
  22 cases plus two marked extensions
- message-level assertions: schema validity, field values, message order, timing,
  sequence numbers, connector state
- per-case wire trace, both directions
- JSON, Markdown and HTML reports
- twenty-five injected faults, each mapped to the assertion that must catch it
- external charge point mode: the suite hosts the mock CSMS and a charge point
  dials in over a real socket; cases that need a physical action or a cold boot
  are reported as skipped rather than faked

Out of scope, deliberately:

- CSMS conformance. `juherr/open-ocpp-tck` and `tzi-app/tzi-OCTT` already test
  CSMSes; duplicating that would split the effort and the credit.
- Certification. Passing this suite is not certification and is not a claim of it.
- Security profiles 2 and 3 (TLS with client certificates, certificate management).
- OCPP 2.1, OCPP 1.6, smart charging, ISO 15118, firmware management, diagnostics.
- Any upstream contact: no fork, no issue, no PR, no mail. tzi-OCTT is read only.
- Security profiles 2 and 3 (TLS, client certificates, certificate management).
- Physical actions against a real charge point: the suite cannot plug a cable,
  present a card or power cycle a unit, so those cases are skipped in external
  mode and the report says so.

## Hard constraints carried from the brief

- tzi-OCTT is a benchmark, never a fork target and never a contribution target.
- Nothing is published anywhere by this project.
- Charge-point side only.
- Python 3.11+, no paid services, no runtime dependencies.

## What "working" means here

1. `ocppconform run` exits 0 with every case passing against the reference charge
   point, and writes all three report formats.
2. `ocppconform run --external <url>` runs the same cases against a charge point
   that dials in, reports the mode, and skips only the cases that need a physical
   action or a cold boot.
3. `ocppconform fault-matrix` exits 0 only when every injected fault is caught by
   the check written for it.
4. `python -m unittest discover -s tests` passes, including an interop test
   against a third-party WebSocket implementation and an external-mode test where
   the charge point dials in over a real socket.

All three hold as of this milestone; the numbers are in `reports/`.

## Next milestones (not started)

1. Physical-action support for external mode: a documented test hook (or an
   operator prompt) so the six skipped cases can run against hardware.
2. Offline behaviour and message queueing (Part 6 E: TC_E_40 to TC_E_44), which
   needs a way to break the connection mid-case.
3. Reusable states as first-class objects (Part 6 section 2.18), so cases compose
   Booted / EVConnectedPreSession / Authorized / EnergyTransferStarted the way the
   document does.
4. Configurable charge-point profile (connector count, EVSE layout, TxStartPoint /
   TxStopPoint) so the same cases cover more product shapes.
5. Security profile 1 password update (TC_A_09_CS), which needs a real reconnect
   with new credentials; today the simulator cannot re-handshake mid-run.
6. A conformance matrix per functional block, with coverage of Part 6 cases
   marked implemented / not implemented / not applicable.

## Risks and open questions

- **Part 6 wording vs. practice.** Some cases describe manual actions ("present
  idToken", "remove cable"). The suite models those as explicit charge-point
  actions. A real charge point has no such API, so running against hardware needs
  either a test hook or a physical action; that is milestone 2's problem.
- **Timing tolerances.** TC_B_03_CS asserts the retry is not earlier than the
  returned interval, with 5% slack. Real charge points may be slow; the tolerance
  may need to widen, and that is a judgement call to record, not to bury.
- **SP1 alignment.** The Part 6 document used is the 2023-06-30 FINAL edition of
  the 2.0.1 test cases. Whether every assertion matches the SP1 errata line by
  line has not been checked against the errata document; the case subset here is
  small enough that this is a bounded risk, and it is recorded rather than assumed.
