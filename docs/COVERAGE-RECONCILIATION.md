# What the suite covers, and what it does not

This note reconciles three numbers that are easy to confuse: the cases a Part 6
document contains, the cases the Part 5 certification matrix assigns to a
charge point, and the cases this suite implements. Every number below was
counted from the documents and from the suite's own registry, and the lists of
ids are exact.

## The counts

| | 2.0.1 Edition 4 | 2.1 Edition 2 |
| --- | --- | --- |
| Part 6 charge-point cases (headings ending `_CS`), Errata 2026-11 applied | 423 | 577 |
| Distinct charge-point cases in the Part 5 matrix | 407 | 560 |
| Cases this suite implements | 423 | 577 |
| Part 6 cases not implemented | 0 | 0 |

The 423 is 422 Edition 4 cases plus `TC_B_08_CS`, which is a charge-point case in
the 2023-06-30 list at table 25 and has no Edition 4 counterpart: Edition 4 puts
a CSMS-side case, `TC_B_08_CSMS`, at that table number.

The two Part 5 figures are counted the same way: the distinct case ids that the
matrix marks `M` or `C` for the charge point, joined to Part 6 on the bare id
(`TC_A_01_CS` matches the matrix row `TC_A_01`). For 2.1 that is 560 of the 577
cases: 12 appear in no profile at all, and 5 more appear only as CSMS rows, with
no charge-point role in any profile. The matrix file yields 565 of the 577 ids
in some row, 560 of them with a charge-point role.

Errata 2026-11 is applied to both editions, and the 2.1 line has one case left to
write. From the 2.0.1 errata, section 6.2.11 (page 162, errata PDF page 34):
`TC_C_127_CS` was removed because it was accidentally added to 2.0.1 Part 6
instead of 2.1 Part 6. From the 2.1 errata, section 5.1 (page 20) and 6.2.18
(page 184): `TC_C_100_CS` removed; section 5.7 (page 61) and 6.2.65 (page 881):
`TC_R_101_CS` removed; section 5.3 (page 50 and 56) and 6.1.1 (page 28 and 970):
`TC_A_111_CSMS` and `TC_A_112_CS`/`TC_A_112_CSMS` added. `TC_A_112_CS` is the one
case not yet implemented, and this report names it rather than rounding it away.

## Why 407 and 423 are both right

The Part 5 matrix assigns 407 distinct charge-point cases to the certification
profiles; the other 16 Part 6 cases are in no profile, so no certification run
ever executes them. `COVERAGE-PART5.md` counts the matrix, which is why it can
say every mandatory and every conditional case in a profile is implemented while
Part 6 still has cases the suite does not carry. For 2.0.1 those two statements
are both true and this table is the reconciliation.

Neither document has a charge-point case left unimplemented that the suite can carry:
422 of 423 for 2.0.1 Edition 4 (the 423rd needs a field only 2.1 defines) and 577 of 577
for 2.1 Edition 2. The figures in
`COVERAGE-PART5.md` and `COVERAGE-PART5-21.md` count the matrix instead, so they
are lower than the Part 6 totals by the cases no profile runs.

## 2.0.1 Edition 4

Every charge-point case the document defines is implemented except `TC_N_63_CS`, which
needs `customerCertificate` and therefore runs in the 2.1 list: 422 of 423, and the
407 the Part 5 matrix assigns are among them.

## 2.1 Edition 2

Every charge-point case the document defines is implemented: 577 of 577, and the
560 the Part 5 matrix assigns are among them.

## What the suite does not claim

It does not claim that any product conforms. Every number here is about cases,
not about a charge point. The cases run against the suite's own reference
station and against a charge point that dials in; a green run says the suite's
checks hold for that station, nothing more.

## Cases whose automated coverage is narrower than the title

The case table in `COVERAGE.md` is generated from the registrations and lists these as
implemented, without qualification. What each one actually covers is here.

**`TC_E_24_CS` and `TC_E_25_CS`** (Tables 116 and 117) differ in one step: the second has
the cable released at the station side with `UnlockOnEVSideDisconnect` false, where the
first presents the IdToken and lets the station unlock. That step is a manual action at the
station, not a behavioural difference an automated suite can exercise, so the automated
coverage of `TC_E_25_CS` is the same as that of `TC_E_24_CS`. `UnlockOnEVSideDisconnect`
decides when the cable unlocks, never the connector status: Part 2 Edition 4 E09.FR.02 and
E09.FR.03, and the step 3 validation of all four cases, require connector status Available
in every variant, including with the variable false and the transaction merely suspended.
Both cases assert exactly that.

**`TC_E_22_CS`** (Table 109) is the one case where the editions of Part 6 disagree, and the
suite branches on the edition it is told to test against. Edition 3 accepts either an Ended
event with chargingState `EVConnected` and stoppedReason `StoppedByEV`, or an Updated event
with chargingState `SuspendedEV`. Edition 4 (published 2025-12-03) dropped the Updated branch
and requires Ended with `EVConnected` and `StoppedByEV`. Under `--part6-edition 3` (the
default) the case accepts both branches; under `--part6-edition 4` it asserts the Ended form
only. The reference station sends the Ended form when `TxCtrlr.TxStopPoint` names
`EnergyTransfer` and suspends the transaction with `ChargingStateChanged`/`SuspendedEV` when
it does not, so the case passes under both editions and the Edition 4 expected-failure list
is empty.
is empty.

**`TC_E_05_CS` and `TC_E_39_CS`** look like a contradiction side by side and are not one. Both
end a session on the EV connection timeout, then connect the cable; `TC_E_05_CS` expects a new
session to start and charge, `TC_E_39_CS` (Edition 4) admits only a `CablePluggedIn`
triggerReason and no new transaction. The difference is the authorization each case says the
station holds. `TC_E_05_CS`'s reusable state is "State is Authorized (local)" and
`TC_E_39_CS`'s is "State is Authorized": a local authorization is a standing one, so a plug-in
starts a session from it, while an authorization cached from the CSMS is not, so after a
timeout the next plug does not resurrect it. The reference station implements exactly that -
`_maybe_start` refuses to start from the cache on a plain cable plug when the connector's last
session ended by `EVConnectionTimeout`, and still starts from a token on the local
authorization list. `TC_E_05_CS`'s setup therefore puts its token on the local list, which is
what its reusable state says it does.

**`TC_F_04_CS`** has an internal contradiction in Edition 4, and the suite follows its Tool
validations. Edition 4's Main test scenario at steps 5 and 6 says the EVConnectTimeout
TransactionEvent carries "eventType is Updated", while the same edition's Tool validations for
step 1 say "eventType must be Ended" for that event, which is also what Edition 3's validations
say ("eventType must be Ended AND"). The Tool validations are what a test system checks and
what this case asserts, so `--part6-edition 4` requires Ended. Accepting either value would
make the case unable to catch a wrong answer, so it does not. This is a drafting error in the
document and worth reporting to the Open Charge Alliance as an erratum candidate.

**`TC_F_19_CS`** is the second case the mechanical classification marks as changed where the
change is not an assertion. Edition 4 adds steps 9 to 14 to its scenario, and the document
itself says of them: "The behavior part of these steps is part of TC_L_06_CS and therefore not
part of the scope for this testcase." What changes within this case's own scope is setup - the
UpdateFirmwareRequest carries an invalid firmware signature instead of a valid one - so Edition
4 adds no assertion here and the case's Edition 3 checks are its Edition 4 checks. It was
removed from the not-yet-encoded list as a classification error rather than as encoded work.

**`TC_G_19_CS`** is the third case the mechanical classification marks as changed where the
change is not an assertion. The two editions differ only in where the pre-state is recorded:
Edition 3 lists "state is Unavailable" under Memory state, Edition 4 lists it under Reusable
state(s). The Main test scenario, the Tool validations and the Post scenario validations are
identical, so Edition 4 adds no assertion and the case's Edition 3 checks are its Edition 4
checks. It was removed from the not-yet-encoded list as a classification error rather than as
encoded work.

**`TC_A_07_CS`** (Table 5) is the one case the Edition 3 to Edition 4 classification marks as
changed where a manual read finds no change. The mechanical classification lists it as STATION
with two new assertions; comparing the two editions' Main test scenario and Tool validations
shows them identical apart from the rename of "OCTT" to "Test System" - same steps, same five
validation bullets, same expected values. Edition 4 adds no assertion to this case, so its
Edition 3 checks are its Edition 4 checks. It was removed from the not-yet-encoded list as a
classification error rather than as encoded work, and an independent read of the block is what
confirms that removal.

**`TC_J_02_CS`** (Table 180) gives the station two ways to report its clock-aligned values, and the
case accepts both. Steps 1-2 are a `MeterValuesRequest`; steps 3-4 are a `TransactionEventRequest`
with `triggerReason MeterValueClock`, and both editions keep the tool validations for both paths.
The case used to accept only the `MeterValuesRequest`, so a station that reported the values on the
transaction failed a case the document lets it pass; the reference station sends the
`MeterValuesRequest` by default, and the station setting `clock_aligned_on_transaction_event` makes
it take the other path so the branch is exercised rather than assumed.

**`TC_J_06_CS` and `TC_J_09_CS`** read a sampled value's `context` as the schema defines it, which
is what stops the pair from disagreeing with itself. `MeterValuesRequest.json` declares
ReadingContextEnumType with `"default": "Sample.Periodic"`, and its description says so in words:
"Type of detail value: start, end or sample. Default = \"Sample.Periodic\"". An omitted context is
therefore a periodic reading, and the two cases are read that way:

- `TC_J_06_CS` reports a station that sends periodic values with no context at all while
  `SampledDataCtrlr.TxUpdatedMeasurands` is empty. Read raw, the field is absent, the values were
  not recognised as periodic, and the case passed a station that reported values it was configured
  not to report.
- `TC_J_09_CS` requires the periodic values' context to be `Sample.Periodic`. Read raw, a station
  that left the field out was failed for the default the schema supplies, and the failure named
  `None` where the document names `Sample.Periodic`.

The J block reads the default for every case that looks at a context, so a station that names the
context explicitly and a station that relies on the default are judged by the same rule. The default
does not excuse a context the case requires to be something else: an omitted `Transaction.Begin`
context is still `Sample.Periodic`, and `TC_J_07_CS` still fails it.

**`TC_E_41_CS`, `TC_E_42_CS`, `TC_E_50_CS` and `TC_E_51_CS`** (Tables 128 to 131) are the four
retry cases Errata 2026-11 section 6.2.13 (page 222) rewrote into one scenario. The errata replaced
the message under test - because TxStartPoint combinations differ between stations, the retry is
exercised on the TransactionEventRequest sent after the EV suspends energy transfer - and gave all
four the reusable states Authorized, EVConnectedPreSession and EnergyTransferStarted, with step 3's
tool validations `triggerReason ChargingStateChanged` and `chargingState SuspendedEVSE`. The count
is `OCPPCommCtrlr.MessageAttemptsTransactionEvent` transmissions, and step 5 times them against
`OCPPCommCtrlr.MessageTimeout.Default` and the interval multiplied by the number of preceding
transmissions.

The cases assert the count and the two tool validations, and they assert the stop that step 5's
second half asks for - "The Test System waits an additional MessageAttemptsTransactionEvent
iteration where the interval is multiplied again, to validate if the Charging Station stops
resending" - through their quiet-window settle rather than a second timing window: a station that
sends one more copy of the suspend event after its retries fails the count check with that window
in place, which was confirmed by running the case against a station that does exactly that. The
multiplied interval is therefore not asserted on its own; a separate window would prove the same
thing a second time. What the four cases do configure is
`OCPPCommCtrlr.MessageAttemptInterval#TransactionEvent`, so the pacing the count is measured
against is the case's own rather than whatever interval the station happened to arrive with.

## Where Part 2 and Part 6 disagree

**`TC_B_06_CS` and `TC_B_09_CS`** (Tables 20 and 26) assert `attributeType = Actual` in the
answer to GetVariables and SetVariables. Part 2 makes that field optional: in
`GetVariableResultType` and `SetVariableResultType` the only required members are
`attributeStatus`, `component` and `variable`, and `AttributeEnumType` says "Defaults to
Actual if absent." Part 6's tool validations require the field itself. Table 20:
"- attributeStatus = Accepted - attributeType = Actual - attributeValue = "300"". Table 26:
"- setVariableResult[0].attributeStatus = Accepted - setVariableResult[0].attributeType =
Actual". The suite follows Part 6, because Part 6 is the test basis it claims to implement.
A station that leaves `attributeType` out is therefore failed by these two cases, and that
failure is a difference between the two documents, not by itself evidence that the station
does not conform.

## D01.FR.19: VersionMismatch is a rule about Differential updates

Twice in one night "version mismatch" was read as a general rule and the D block was nearly
changed to match. It is not general. OCPP 2.0.1 Part 2 Edition 4, D01.FR.19 (page 117/491):

> Precondition: If the Charging Station receives a SendLocalListRequest with updateType =
> Differential AND versionNumber is less or equal to the version number of its Local
> Authorization List.
>
> Requirement definition: The Charging Station SHALL refuse to update its Local Authorization
> List and SHALL return a SendLocalListResponse with status set to VersionMismatch.

The precondition names Differential explicitly, and there is no companion requirement for a
Full update: D01.FR.15 requires a Full update to "replace its current Local Authorization List
with the one in the SendLocalListRequest and set the version number to the value specified in
the message", with no version comparison. The enum says the same: "VersionMismatch - Version
number in the request for a differential update is less or equal then version number of current
list" (the document's own typo). OCPP 2.1 Edition 2 carries the identical wording, and Errata
2026-11 does not touch it.

So `TC_D_01_CS`, which sends a Full update below the station's version and requires `Accepted`,
is correct, and so is the reference station's `LocalAuthList.apply`. What the D block did need
was for every follow-up version to be derived from the version the station reports, because a
station in service can hold the list at any version its operator left it at and its Differential
follow-ups would otherwise be refused.

## Where a test case contradicts its own table

**`TC_C_15_CS`** asserted a suspend its own table forbids, so it failed a station that followed
the table. Both editions agree here; this is not an edition disagreement.

Table 67 (Edition 3, 2023-06-30), step 2, on the messages the station flushes when it
reconnects:

> A message with:
> - triggerReason ChargingStateChanged
> - offline True
>
> No message with:
> - triggerReason Deauthorized or
> - transactionInfo.chargingState SuspendedEVSE

Edition 4's step 3 validation forbids the same two things. The case asserted
`transactionInfo.chargingState = SuspendedEVSE`, so a station that suspended passed and a
station that kept the transaction running, as Table 67 describes, failed.
`tests/test_case_false_pass.py::C15TableTest` runs that second station: it fails against the
old case and passes against the fixed one.

The fix removes the suspend assertion and asserts what the table does require: the flushed
batch is marked offline and carries a `ChargingStateChanged` report, no message in it carries
`Deauthorized` or `SuspendedEVSE`, the transaction is still running, and the energy delivered
after the invalidation is within `MaxEnergyOnInvalidId` (500 Wh). The case's fault changed with
it: a station that keeps charging is no longer a fault here, because the table does not ask it
to stop, so the fault is now a station that flushes its queue without marking the messages
offline.

## What Part 2 asks for here

OCPP 2.0.1 Part 2 (Edition 2, 2022-12-15), use case C15, splits the two configurations and
gives each its own requirement:

- `C15.FR.06`: authorization status not Accepted, transaction ongoing, `StopTxOnInvalidId`
  false, and `MaxEnergyOnInvalidId` not implemented or already exceeded: the station "SHALL stop
  the energy delivery to the EV immediately and send TransactionEventRequest (eventType =
  Updated) with triggerReason set to ChargingStateChanged and chargingState set to
  SuspendedEVSE".
- `C15.FR.07`: the same, with `MaxEnergyOnInvalidId` set and not exceeded: "Energy delivery to
  the EV SHALL be allowed until the amount of energy specified in MaxEnergyOnInvalidId has been
  reached."

`TC_C_15_CS` configures `MaxEnergyOnInvalidId` 500 and never reaches it, so `C15.FR.07` governs
it and no suspend is required. `TC_C_17_CS` configures 0, so `C15.FR.06` governs it and the
SuspendedEVSE report is required. The two tables are consistent with Part 2 for that reason,
and the difference between them is `MaxEnergyOnInvalidId`, which is exactly the condition Part
2 branches on. The tables name `C12_FR_02` and `C12_FR_04` as the case's requirements (Part 2
C12: send the TransactionEventRequest with the idToken, and start the energy offer); the case's
own `requirements` field says `C11.FR.02`, which in Part 2 is ClearCache and has nothing to do
with this case.

Two things in the tables the suite does not assert, recorded rather than encoded:

- Table 67's step 5 has the station send a `TransactionEventRequest` with triggerReason
  `Deauthorized` after the Invalid response, while `C15.FR.07` and the table's own
  post-scenario validation have energy transfer continuing up to `MaxEnergyOnInvalidId`. A
  station that ends the transaction is not still delivering capped energy, so the two cannot
  both hold literally. The suite asserts the post-scenario validation, which is measurable, and
  not the trigger.
- Table 69 asks for triggerReason `SuspendedEVSE`, where `C15.FR.06` says the trigger is
  `ChargingStateChanged` and `SuspendedEVSE` is the chargingState; `SuspendedEVSE` is not a
  `TriggerReasonEnumType` value in OCPP 2.0.1. Worth raising with the Open Charge Alliance
  alongside `TC_F_04_CS`.

## What a lock failure does not ask for

**`TC_G_20_CS`** used to assert that the connector reports `Occupied` once the cable went in, on
a station whose retention lock the case had just failed. It does not, and the case no longer
does.

The requirements the case cites, `G05.FR.01` and `G05.FR.02` for Table 132, ask two things: that
the lock problem is reported on `ConnectorPlugRetentionLock.Problem`, and that no charge starts
through that connector. Neither names a connector status, and a station whose lock has failed
may legitimately report `Faulted` when the cable is plugged - `Faulted` is one of the statuses
`ConnectorStatusEnumType` defines, and a station that has detected a fault is entitled to report
it. A station that reports the problem and refuses to charge has done both things the
requirement asks, whatever status it puts on the connector.

So the assertion was removed rather than widened to "Occupied or Faulted". Widening is the
repair that turns a case into one that cannot fail: it accepts either answer without ever
saying which one the requirement asks for, and it leaves the next reader believing the status
is part of the check. The case asserts the problem report and the absence of charging on the
wire, which are the two things the requirement names.

The same judgement decides `TC_C_15_CS` above, in the other direction. There the table names
messages the case must not see, and the requirement's own branch - `MaxEnergyOnInvalidId`, in
`C15.FR.06` and `C15.FR.07` - says when a suspend is owed at all. In both cases the question is
what the requirement asks for, not what the station happened to do the first time the case ran.

## Errata 2026-11, case by case

Errata 2026-11 names 38 Part 6 cases. Each is checked against its erratum, and the ones that
needed no change are recorded here so the check is not repeated. A case whose erratum did change it
is in the commit that changed it.

**`TC_B_24_CS`** - no change needed. Erratum 6.2.3 (2026-11) says the case uses the memory state
Reserved without enabling reservations, and adds `ReservationCtrlr.ReservationEnabled is true (If
implemented)` to its configuration state. The case already sets `ReservationCtrlr.Enabled` to
`true`: the 2.0.1 registration reuses the 2.1 case's configure hook, which carries that line, and
`ReservationCtrlr.Enabled` is the 2.0.1 name for the variable the 2.1 text calls
ReservationEnabled. No other B case depends on reservations.

**`TC_A_20_CS`** - changed. Erratum 6.2.1 adds: "If the Charging Station responds with a
SetNetworkProfileResponse with status Rejected, then step 3/4 will not be executed." Edition 4's
branch accepted either status and then ran steps 3 and 4 anyway, asserting that the priority change
was Rejected; a station that turned the profile down and stored the priority it was handed failed a
case the erratum says ends at step 2. The Rejected branch now records why it stops, checks that the
station kept its current connection, and checks that it still answers a GetVariables, so a station
that has stopped working is not read as one that refused the profile.

**`TC_C_14_CS`, `TC_C_45_CS`, `TC_C_47_CS`, `TC_C_48_CS` and `TC_C_49_CS`** - configuration
changed for three of them. Erratum 6.2.8 removed `AuthCtrlr.MasterPassGroupId` from the test tool
and has the group idToken come back in the `AuthorizeResponse`, which is already how these cases
work: they set the group idToken on the Authorize answer and read it back off the station. The same
erratum states their configuration state as "TxCtrlr.TxStartPoint should contain Authorized or
PowerPathClosed and not contain ParkingBayOccupancy or EVConnected". `TC_C_14_CS` and `TC_C_45_CS`
already set it; `TC_C_47_CS`, `TC_C_48_CS` and `TC_C_49_CS` did not and now do, rather than relying
on the station's default.

**`TC_C_26_CS`** - no change needed. Erratum 6.2.10 clarifies that the transaction queue may be
emptied with one or more `TransactionEventRequest`s, that the Invalid answer goes to the one
carrying the idToken, and that the `SuspendedEVSE` report "can occur before or during the sending of
messages from the offline queue". The case accepts any number of queued events and looks for the
suspended state anywhere in the window, so it never assumed the order the erratum loosens.

**`TC_C_38_CS`** - no change needed. Erratum 6.2.9 removed the memory state `IdTokenCached` because
a station with `AuthCacheEnabled` false has nothing to cache; the case has no memory state and
asserts only that `ClearCache` is refused with the cache disabled.

**`TC_C_55_CS`** - no change needed. Erratum 6.2.12 spells out the post-scenario as "the Charging
Station does not send a TransactionEventRequest with: offline = true, triggerReason = Authorized or
chargingState = Charging". The case already asserts that no `TransactionEventRequest` reports the
EMAID authorized or the transaction charging, which forbids it in every event rather than only in
the offline ones.

**`TC_K_09_CS`, `TC_K_21_CS`, `TC_K_22_CS`, `TC_K_23_CS`, `TC_K_28_CS`, `TC_K_39_CS`,
`TC_K_40_CS`, `TC_K_41_CS` and `TC_K_56_CS`** - no change needed. Erratum 6.2.18 (pages 337-384)
renames the test system's own configured value "<Configured max time deviation>" to "<Configured max
clock deviation>". Nothing in the suite reads it: it is a value the test system compares against, not
a station variable, so the rename changes no assertion and no case configuration.

**`TC_L_07_CS`** - no change needed. Erratum 6.2.17 changes how the test system builds the failing
location - `"does_not_exist_download" + <Configured firmware location> + "_does_not_exist"` - and
adds the install and retrieve date-times to its UpdateFirmwareRequest. The case asserts the
DownloadFailed status the station reports, which the erratum leaves as it was.

**`TC_M_24_CS`** - no change needed. Erratum 6.2.20 changes a note: steps 1 and 2 are executed for
subCA1 and subCA2, and "are not intended to be executed for the V2G Charging Station (leaf), but it
is not disallowed". The case asks for a status request per certificate the station itself chose to
check and requires at least two, so a station that skips the leaf passes and one that asks for it
also passes.

**`TC_O_24_CS`** - no change needed. Erratum 6.2.21 adds the NotifyDisplayMessages step and the note
that "the message from step 1 is NOT displayed anymore and is replaced by the message from step 5".
The case asserts that both AlwaysFront messages are accepted, that both are reported back, and that
the display shows the newer one.

**`TC_N_52_CS`** - changed. Erratum 6.2.19 adds the GetMonitoringReport step after the clear, with
the validation `getMonitoringResult[0].status EmptyResultSet` for the cleared monitor, and the note
that the station sends no NotifyEventRequest for it. The erratum's field name is the 2.1 shape of
the message: 2.0.1's GetMonitoringReportResponse carries `status` and no `getMonitoringResult`, so
the empty result is asserted as the top-level status, which the reference station already answers.
The case also asserts the Alerting event before the clear, the Accepted answer, and that the cleared
monitor raises nothing afterwards.

**The J block's measurand validation.** Every J case carries the same tool validation in both
editions - "sampledValue must contain <An element per configured measurand at the ... Measurands.
The measurand field may be omitted when the measurand is 'Energy.Active.Import.Register'>" - and no
case asserted it, so a station that reported a different measurand, or one of two configured ones,
passed all ten. All ten now check it against the configuration the case itself set up
(`AlignedDataCtrlr.Measurands` for the clock-aligned cases, `TxEndedMeasurands` for the Ended ones,
and the three `SampledDataCtrlr` lists for the transaction cases), with an omitted measurand read as
`Energy.Active.Import.Register` per the same sentence.

**The J block's timestamp rule.** The clock-aligned post-scenario in both editions says: "The
intervals between the timestamps of the received Meter Value messages must equal the configured
value at AlignedDataInterval. However it is allowed to send multiple Meter Value messages per
configured interval, in case the amount of measured data is too much for one message. But the
timestamp of these messages must all be the same." The rule is about the sequence of distinct
timestamps: messages carrying one interval's data share one timestamp, and consecutive intervals are
one configured interval apart. The reference station now takes one timestamp for the whole
clock-aligned tick and uses it for every message in that tick; before, it stamped each connector's
message separately, which at the station's second-precision stamps usually landed on the same value
by luck rather than by design - a reader who looks at the old code will see two `utc_now()` calls
and assume they were harmless, and they were only harmless because the station's stamps are whole
seconds. A station with finer stamps would have failed the rule without anything noticing. TC_J_01_CS, TC_J_02_CS and TC_J_06_CS assert both halves for the clock-aligned values, and
TC_J_09_CS asserts them for the periodic values on the transaction, with the tolerance stated in
the case (0.35s around the configured interval) rather than left to a settle.

The sentence is boilerplate reused across cases, and the interval that applies is the one each case
configures: `AlignedDataCtrlr.Interval` for the clock-aligned cases, `SampledDataTxUpdatedInterval`
for the sampled-value ones. The TransactionEventRequest wording appears in clock-aligned cases too,
which reads oddly but does not change that.
