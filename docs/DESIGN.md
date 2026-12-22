# ocppconform - design

## Shape

```
      case (cases/*.py)
            |  drives                 asserts on
            v                            ^
   reference charge point  <--WS-->  mock CSMS
        (cp.py)                     (csms.py)
            |                            |
            +-------- trace.py ----------+   every frame, both directions
                                             |
                                        report.py -> JSON / Markdown / HTML
```

Two modes share the same cases:

* **simulated** (default): one case, one run. The runner starts a fresh
  `MockCSMS` on an ephemeral port and a fresh `ReferenceChargePoint`, lets the
  charge point connect, runs the case, and tears both down. Cases cannot leak
  state into each other, and a case that hangs costs one timeout, not the run.
* **external**: the suite binds the mock CSMS to a known address, waits for a
  charge point to dial in, and runs the cases in sequence over that one
  connection. There is no isolation, so the runner re-registers the charge point
  between cases, drops scripted responses and drains queues, and the report says
  which mode ran. External mode covers OCPP 2.0.1 and 2.1: the 1.6 cases are
  written against the in-process 1.6 station and the CLI refuses
  `--protocol 1.6 --external` rather than simulating a run it was asked to point at
  hardware. A case that reads the reference station's own state (its authorization
  cache, its display, its EV) skips in external mode with the member named.

## Layers

**`ws.py` - transport.** RFC 6455 implemented on asyncio streams, standard library
only. Server and client handshakes with subprotocol negotiation, text frames,
fragmentation, ping/pong, the closing handshake, and the framing rules that matter
for conformance: client frames must be masked, server frames must not be, control
frames must be unfragmented and at most 125 bytes. Violations close the connection
with the right code. Keeping this in-tree means the suite has no dependency to
install, and every case drives a real handshake and real frames through it, so the
transport rules are exercised on every run rather than assumed. There is no
separate framing test file: the trace in the report is the evidence, and the
transport tests live in the cases that depend on them.

**`rpc.py` - message layer.** OCPP-J CALL / CALLRESULT / CALLERROR, unique-id
correlation, per-request timeouts, the twelve Part 4 error codes, and a `RpcPeer`
that both the mock CSMS and the reference charge point use. Unknown actions are
answered `NotImplemented`, malformed frames are refused.

**`schema.py` - payload validation.** A draft-06 subset validator over the
vendored OCPP 2.0.1 schemas (128 files, unmodified) and the vendored 2.1 set, which
every case can reach through its context. The 2.1 cases that carry a schema
assertion have every request the charge point sends validated against its official
schema, so "the payload is wrong" is caught by the spec's own definition of wrong,
not by a hand-written checklist. All 577 2.1 cases carry that assertion today; the
2.0.1 cases still assert structure only.

**`csms.py` - the driver.** A WebSocket server with one session per charge point.
Inbound CALLs are answered from three places, in order: a one-shot override
(`override_next`), a persistent default (`set_default`), or the policy for that
action. Cases use overrides to script a scenario ("answer this boot with
Rejected") and the policy for everything incidental. Every frame is written to the
trace as it passes.

**`cp.py` - the system under test.** A charge-point state machine: boot and the
rejected-retry path, connector status, heartbeat scheduling, authorization,
transactions with seqNo, and inbound handling for TriggerMessage,
RequestStartTransaction, RequestStopTransaction, GetBaseReport, Get/SetVariables
and Reset. While the boot is Rejected it refuses everything else with
`SecurityError`, which is what TC_B_30_CS tests.

**`case.py` - the framework.** A case is a coroutine with metadata (id, Part 6
reference, purpose, the list of assertions it makes). It records checks through
the context, which also offers frame queries (`cp_calls`, `csms_calls`,
`call_errors`), waits (`wait_call`), silence windows (`check_no_message`) and
schema checks. A case that cannot continue raises `CaseAborted`, which the runner
reports as a failure with the reason.

**`external.py` - the outside world.** `ExternalChargePoint` implements the same
surface the cases use, but only with what a CSMS can do: boot by asking for a
BootNotification, heartbeat and status through TriggerMessage. Physical actions
raise `ActionUnavailable`, and cases that need them are skipped up front through
`Case.needs_physical_action` / `Case.needs_cold_boot` rather than failing
misleadingly. `ensure_registered()` brings a charge point that a previous case
left Rejected back to a registered state between cases, which the specification
only allows by waiting for its own retry.

**`runner.py` - isolation and results.** Fresh CSMS and charge point per case,
per-case timeout, status derivation: any failed check means `fail`, an exception or
timeout means `error`, a case with no checks is an `error` rather than a silent
pass.

**`cp16.py`, `csms16.py`, `case16.py`, `runner16.py` - the 1.6 side.** A second
reference charge point (flat 1.6 message set, connector state machine, the 1.6
configuration keys as real state), a scriptable 1.6 CSMS peer, a case context with
the same check helpers, and a runner that gives each case a fresh pair. The
transport, the report, the JUnit writer and the fault catalogue are shared with
2.0.1, which is why a 1.6 case is a `Case` with `protocol = "1.6"` and lands in the
same coverage and regression machinery.

**`config.py` - every fact the specification leaves open.** One table of settings
(section, key, type, default, one line of help) drives the generated configuration
file, the provenance printout and the typed views the runner consumes. Nothing that
could differ between two charge points is compiled in. TOML comes from `tomllib` on
3.11+ or the `tomli` backport on 3.10; JSON needs neither.

**`pics.py` - what the product claims.** Capabilities, the rule that attaches one to
a case (its block, then keywords in its own text), and the split between the cases a
declaration owes and the cases it leaves untestable. The official PICS is a
spreadsheet converted per OCTT instance, so this is our own declaration with the
same purpose, and `pics explain` prints the mapping so it can be audited.

**`pics_form.py` - what the vendor's PICS selects.** Reads the OCA's published PICS
workbook (an xlsx is a zip of XML, so no dependency) and runs the form's own rule: a
case is performed when its Certification Profile is declared supported and either it
is a mandatory test for a mandatory feature or its Feature ID expression evaluates
true. An identifier the declaration does not answer leaves the case undecided rather
than false, so a `NOT` cannot turn silence into a pass. The form computes its own
"Perform test for certification" column, so the reading reports where it disagrees
with the form instead of trusting either side, and it names the cases of the document
the form does not list, which no declaration can select.

**`ci.py` - results a pipeline can use.** JUnit XML (one testsuite per block, the
failed assertion as the failure message, and a `not_run` testsuite for the cases a
capability declaration left out), and the diff between two runs: regressions, fixes,
added and removed cases, assertion-count changes, and cases that became newly
untestable or newly testable.

**Supporting modules.** `device_model.py` holds the OCPP device model (variables,
mutability, instances) that the configuration cases read and write.
`authstore.py` holds the local authorization list and the authorization cache.
`outbox.py` queues messages while the station is offline and remembers which
transaction they belong to. `tls.py` and `x509.py` provide the TLS profiles and a
minimal DER/PEM certificate parser, so the security cases need no third-party
crypto. `faults.py` is the fault catalogue and the payload mutations.
`coverage.py` reconciles the Part 6 case inventory (`part6_inventory.json`)
against the cases that are registered. `cases/` holds one module per block.

**`report.py` - the evidence.** JSON is the machine-readable record (case, status,
every check with its detail, every frame). Markdown is for reading in a terminal or
a diff. HTML is self-contained, no external assets, one card per case with the
assertions, the check table and the wire trace behind a disclosure.

Every case entry also carries its Part 5 obligation: the flag that document gives the
charging station for that case, M or C, and the profiles that give it. Part 5 has a
second column for the CSMS, and the two disagree for some cases (TC_F_01 is C for the
station and M for the backend), so the report prints the station's and says which role
it is quoting. Each report counts red three ways - mandatory, conditional, and cases no
profile lists, named rather than defaulted to mandatory - so a release gate can ask for
no red on the mandatory list instead of no red at all, which no certified product meets.
A case the capability declaration leaves out is printed with its flag beside the
capability it needs, because that is what makes such a skip a condition rather than an
omission.

What a declaration is allowed to leave out is Part 5's rule, not the capability model's.
The model files whole blocks under optional capabilities (J under meter_values, M under
advanced_security, P under data_transfer) while Part 5 makes many of those cases mandatory
in Core, so gating on capability alone let a vendor who turned advanced_security off drop
seventeen Core-mandatory cases and read green. `pics.select` now decides by obligation: a
case mandatory in Core always runs whatever the flags say; a case conditional in Core runs
when its capability is declared; a case mandatory in a claimed profile runs; a case
conditional in a claimed profile runs when its capability is declared; and a case mandatory
only in an unclaimed profile is left out. A declaration therefore carries the profiles it
claims, Core always among them, and a file that predates the rule claims all of them,
because narrowing a claim must be written down rather than implied by a missing line.

## Fault injection

A fault is a named, single deviation in the reference charge point plus a
contract: which case must catch it and which assertion must be the one that
fails. `fault-matrix` runs the affected case once per fault and reports `caught`
only when that specific check failed. That distinction matters: without it, "the
run went red" could mean any of a dozen things.

Every one of the 423 cases in the 2.0.1 registry declares exactly one fault, and
the matrix catches all 423 with the assertion each one names; the 1.6 registry
catches all 107 of its own. The 2.1 registry catches all 577 of its own:
570 in the per-block passes, and the seven that need minutes of real charging time
run one at a time, each with its fault caught by the check it names. The faults cover, per block: TLS and certificate handling and
basic auth (A), boot and configuration reporting (B), authorization outcomes and
the authorization cache (C), start and stop points, retries and offline queueing
(E), remote start, stop, unlock and TriggerMessage (F), ChangeAvailability and
connector status (G), clock-aligned and sampled meter values (J), remote start
with a charging profile (K), the firmware download, verification and install
sequence (L), installing, listing and deleting CA certificates (M), log uploads
and customer information (N), and vendor data transfer (P).

The cases also need those behaviours to exist in the reference station, so the
faults and the station grew together: `cp.py` carries the state machine that each
fault bends.

## Why these choices

- **No runtime dependencies on 3.11 or newer, and one on 3.10.** A conformance
  tool that cannot be installed on an air-gapped test laptop is not much use, so
  the WebSocket transport, the TLS handling and the certificate parsing are all
  in-tree; the only third-party package is `tomli`, which 3.10 needs for TOML and
  3.11 and newer take from the standard library.
- **Schema validation from the official files.** The alternative is hand-written
  field checks, which drift from the spec quietly.
- **A configuration file supplies settings, never the subprotocol.** The 2.1 runner
  builds its station from the same configuration the 2.0.1 runner uses, because the
  file describes a station and not a document; the subprotocol stays with the 2.1
  station and CSMS classes. Copying the configured subprotocol across as well made
  a 2.1 run behave as a 2.0.1 station and silently drop the fields that exist only
  on 2.1 - `selectedChargingScheduleId` was missing from every schedule the station
  reported, which two smart-charging cases caught. `tests/test_smoke.py` pins the
  rule for both classes.
- **The counts in the documents are counted, not remembered.** The Part 6 totals
  come from the registries and are checked by `tests/test_coverage_docs.py`; the
  Part 5 figures come from the matrix files in `src/ocppconform` by the rule stated
  in `docs/COVERAGE-RECONCILIATION.md` (distinct case ids marked `M` or `C` for the
  charge point, joined on the bare id), and the same test recomputes them so the
  README and the reconciliation cannot drift apart. A run's own assertion total is
  what the tool prints in its summary line, which leaves out `note:` entries by
  design; summing the per-case checks counts those notes and comes out one higher.
- **Fresh everything per case.** Conformance cases fail in order-dependent ways
  when state leaks; isolation buys reproducibility, and most cases finish well
  inside a second. The exceptions are the handful built on the document's own
  collection windows, which take as long as those windows require.
- **Assertions named for the behaviour, not the field.** `seqNo increments by
  exactly one` survives a payload refactor; `seqNo check` does not.
- **The run says what scoped it.** Every run prints one header line with the
  configuration source (path or "defaults only"), the station identity, the
  effective concurrency and the case timeout, because a run that silently picked up
  a stray configuration file produces a red result nobody can explain. Concurrency
  defaults to `auto`, the CPU count capped at eight: a CI tool should not default to
  the slowest possible setting.
- **Cases run in parallel when asked.** Each case already owns its mock CSMS and
  its own charge point, so the only shared thing is the event loop. `--concurrency`
  runs them concurrently and reports in registry order, so a full pass takes
  roughly as long as the slowest case rather than the sum of all of them, without
  weakening isolation.
- **Every case carries a fault.** A green case proves the station sent the right
  message; only an injected fault proves the case would notice if it did not.
- **Stacking is the lowest limit, unless a schedule hands control away.** Two
  ordinary schedules on the same purpose stack by taking the lowest limit that
  applies at each step, which is what the stacking case in both documents expects.
  A schedule whose periods run in an external-control mode (`ExternalLimits`,
  `ExternalSetpoint`) is the exception: while it applies, it supersedes the lower
  stack levels of its purpose, because the system that drives it is the authority
  for that span. The external-setpoint case in the 2.1 document expects exactly
  that, and the two rules together keep both cases green.
- **A schedule ends when its own duration ends, and Relative and Dynamic schedules
  start when the station installed them.** Both documents install a schedule with a
  duration and then ask for the composite schedule after that duration has run out.
  The window is computed from the install time rather than from the moment of the
  question, otherwise a 30-second schedule would look fresh forever.

## Known limitations

- **The reference charge point is not a product.** It implements the behaviour the
  cases need, and nothing more. Passing against it shows the cases work; it says
  nothing about a third-party station.
- External mode is not isolated: one connection, one charge point, cases in
  sequence. A station left in a bad state by one case is recovered before the next,
  but state the cases cannot see (a card left in a reader, a cable still plugged
  in) is the operator's problem, not the suite's.
- **Physical actions are simulated.** Cable in and out, parking bay occupancy, the
  EV suspending energy transfer, a firmware install and a reboot are all driven by
  the reference station's own state machine. Cases that would need hardware to
  behave differently are not written.
- **Signed meter values are verified as OCMF records, within limits.** The reference
  station signs a real OCMF record with the fixed test key in `ocmf_station`, and the
  cases verify the signature over the payload bytes as transmitted against the public key
  in the message. `ocmf.py` is checked against the published OCMF conformance suite in
  `tests/fixtures/ocmf`; it implements P-256/SHA-256 and reports every other curve as
  unverified. Pagination continuity and the out-of-band key register are not checked.
- **Certificates are fixtures, not a PKI.** The PEM files in
  `src/ocppconform/certs` are generated test certificates. `x509.verify_chain`
  checks structure, validity window, CA flag and host name, and verifies every
  signature in the chain: RSA PKCS#1 v1.5 with SHA-1, SHA-256, SHA-384 or SHA-512,
  and ECDSA over P-256 with SHA-256, pinned to Wycheproof vectors in
  `tests/test_x509_signatures.py`. An algorithm or curve it does not implement is
  reported as unverifiable, never accepted. Revocation is not checked. The contract
  certificates carry a validity window wide enough that the suite does not go red on
  a calendar date.
- **Timing is compressed.** Intervals the specification describes in minutes are
  configured to seconds in the cases. Message content and order are what is
  checked, not real-world pacing.
- **Plug and Charge verifies the chain, but not revocation.** The
  contract-certificate store (`pnc.py`) parses the chain, requires every certificate
  to be valid now, verifies every signature in it against an installed mobility operator
  root through `x509.verify_chain`, and requires the leaf to name an EMAID. It does not
  call the OCSP responder a certificate names, and neither path checks revocation. The `CertificateSigned` path in
  the reference station does verify signatures through `x509.verify_chain`. The
  plug-and-charge cases assert the decision and the messages, not proof of the chain. Authorization
  is otherwise EIM with an ISO14443 idToken, group idTokens and the authorization
  cache.
- **One charge point at a time.** The mock CSMS serves a single session per run.
- The trace records OCPP-J frames, not WebSocket pings. Ping/pong behaviour is
  exercised in the transport tests but not asserted per case.
- The HTML report is checked by rendering it and reading the result; it is not
  tested across browsers.
