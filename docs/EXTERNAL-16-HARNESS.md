# Running 1.6 external mode against an independent station

The suite's external mode has its own reference station, and a station built on the same
code proves very little about whether the driver works on somebody else's. This note is
the other side of that: an OCPP 1.6J charge point whose message layer, schema validation
and routing come from [mobilityhouse/ocpp](https://github.com/mobilityhouse/ocpp) 2.0.0
(MIT), with the station behaviour written on top. It shares no code with this suite and
speaks only the wire.

It is not part of the package and never ships: it is a harness for measuring the 1.6
external path, kept outside the repo in `everest_alt/` so the suite's dependencies stay at
zero. The files it needs:

| File | What it is |
| --- | --- |
| `cp16_station.py` | the station, and the action API the suite drives |
| `run_16_external.py` | runs a slice of the 1.6 cases against it, writes `result_<from>_<to>.json` |

## Standing it up from nothing

```bash
# 1. the suite, and a venv with the third-party stack in it
git clone https://github.com/parijat1222q/ocppconform.git /workspace/ocppconform
python3 -m venv /workspace/venv
/workspace/venv/bin/pip install -e /workspace/ocppconform ocpp==2.0.0 websockets==16.1.1

# 2. the station and its driver, outside the repo
mkdir -p /workspace/everest_alt      # cp16_station.py and run_16_external.py live here
```

The station needs `ocpp` and `websockets`; the suite needs neither, which is why they live
in the venv rather than in the package.

## Running a batch

```bash
cd /workspace/everest_alt
PYTHONPATH=/workspace/ocppconform/src /workspace/venv/bin/python run_16_external.py \
    --from 0 --to 6 --timeout 20
```

`--from`/`--to` are indices into the 1.6 case list, `--timeout` is the per-case budget, and
`--no-rig` runs with no action API so the cases that need a cable or a tag skip instead of
running. Every run prints a one-line summary and writes per-case status, duration, error
and failed checks to `result_<from>_<to>.json`.

**Sequential only.** Three batches run at once made the suite's mock CSMS leave a station's
BootNotification or StatusNotification unanswered, and a "no response" from a parallel
batch is that artefact, not a finding about the station. Run one batch at a time and throw
away any result produced in parallel.

## What the station answers

On the wire it is a 1.6J station: it boots, reports connector status, authorizes, starts
and stops transactions, sends meter values, and answers GetConfiguration,
ChangeConfiguration, ClearCache, RemoteStartTransaction, RemoteStopTransaction,
UnlockConnector, Reset, ReserveNow, CancelReservation, SetChargingProfile,
ClearChargingProfile, GetCompositeSchedule, ChangeAvailability, TriggerMessage,
DataTransfer, GetDiagnostics, UpdateFirmware, SendLocalList, GetLocalListVersion and
ExtendedTriggerMessage.

Its action API is the one in `docs/ACTION-API.md`: `GET /state`, `GET /events`,
`POST /connectors/{evse}/{connector}/plug-in`, `plug-out`, `unplug`, `reset`,
`POST /tokens`, `POST /cold-boot`, `POST /disconnect`.

## What a run against it has already found

Four defects in the driver, each of which had been reported as a case that timed out:

- a connector state only a rig can produce waited out the case budget instead of skipping;
- the station's configuration was a skip, where a CSMS reads and changes it with
  GetConfiguration and ChangeConfiguration;
- `boot()` waited for a second boot, because the connection's own boot arrives before the
  first case runs;
- a message a rig action produces (the StatusNotification a station sends as it accepts a
  cable) was waited for from after the action, by which time it had already gone by.

## What a full sweep measured

All 107 1.6 cases run once against the station, sequentially, six at a time, each batch a
fresh driver process and a fresh station:

| Result | Cases |
| --- | --- |
| pass | 53 |
| fail | 1 |
| skip | 48 |
| error | 5 |

Of the 48 skips, 24 ask for a station state only the reference station's rig can produce, 14
script this CSMS's own answers or TLS profile (see below), 8 wait out the case budget for a
message the station never sends, and 2 need a fixed cable.

The 53 passes are the point: those cases ran end to end against a 1.6J stack that is not this
suite's own, and every one of them only got there after the driver defects below were fixed.

Two properties of this table are worth stating rather than leaving to a reader:

- **A case's status is one run's status.** An earlier sweep of the same list measured 33 pass,
  25 fail, 42 skip, 7 error. Six cases that failed then pass now and two that passed now fail;
  the fix that makes `boot()` answer with the station's most recent boot changes what a case
  reads, so a shift in either direction is expected rather than noise, but one run cannot say
  which of the two it is looking at. A case that matters is re-run before it is believed.
  The list has since been swept after every group of fixes, and the numbers moved each time:
  35/18/48/7 at the start of the night, then 43/8/50/6, 45/8/48/6, 49-50/3-4/48/6, and
  53/1/48/5 at the head this table was first taken at, and 53/1/48/5 again at bef5ab8, where the
  same single fail (TC_045_1) and the same five errors (the security-extension cases TC_074,
  075_1, 075_2, 076, 079, all `NotImplemented` from the station) came back unchanged: the trust
  axis, the 1.6 external fixes, the filestore, the ocmf items and the schema items moved no case
  in either direction. TC_030 is the one case that has been on both sides of that line: it
  passed in the run that produced this table and failed in the one before it, and it passed in
  the bef5ab8 sweep.
- **The sweep found a break in the restore before it found anything else.** At bef5ab8 the first
  run of one batch died with `KeyError: 'StopTransactionOnPowerLoss'`: a case asked for a key the
  station never reported, and the restore loop read `baseline[key]` for it. The keys a run puts
  back are now the ones the station reported and the case changed, and a test pins it.
- **A long run loses the station.** One run of 54 cases in a single process lost the station at
  case 15; every later case skipped with `the station did not answer the setup for this case`.
  The batches stay at six for that reason, and a skip with that reason means the batch, not the
  case, went wrong.

### The cases, by bucket

- pass (53): TC_004_1, 005_1, 007_1, 007_2, 008_1, 008_2, 011_1, 013, 014, 015, 016, 017_1,
  018_1, 019, 021, 027, 028, 030, 036, 037_1, 040_1, 040_2, 042_1, 042_2, 043, 043_1, 043_2,
  043_3, 044_1, 045_2, 046_2, 048_2, 048_3, 048_4, 049, 050_2, 050_3, 050_4, 051, 052, 054,
  055, 056, 057, 058_1, 058_2, 059, 060, 061_1, 061_2, 066, 067, 072, 082
  (TC_030 passed in this run; it is the flaky one named above, so a run that reports it as a
  fail is reporting the same station, not a different defect)
- fail (1): TC_045_1 (it hands the station a location for its diagnostics upload; at the head
  this table was taken at, that location was `http://example.invalid/diag.log`, the station
  attempted the transfer for real, and the case saw UploadFailed. The case now hands the station
  a URL this run's own file server serves, so whether it passes is for the next sweep to measure,
  not something this table can claim. TC_030 is in the pass bucket above and is the flaky one:
  it expects UnlockConnector to answer UnlockFailed on a connector with nothing in it, where
  TC_017_1 expects Unlocked for the same state, so it has been on both sides of the line)
- error (5): TC_074, 075_1, 075_2, 076, 079 (`NotImplemented` for the security extension, which
  the station does not implement)
- skip (48): the rest, for the reasons counted above

### A case that scripts the CSMS is not run externally

A case whose `csms_config` or `csms_tls` sets up the suite's own CSMS asks for answers that a
station dialling in cannot be told to give, and one CSMS serves the whole external run. Those
14 cases are skipped with that reason rather than run against defaults they did not ask for.
Seven of them used to be counted as a pass or a fail in this table; they were measured against
defaults, so the count was flattering in one direction and misleading in the other.

The guard reads those two fields, and that is all it reads. A case that writes the shared CSMS
in place instead - `cases16/core.py:3550` sets `ctx.csms.cfg.basic_auth_password` directly -
would leak its change into every later case, because nothing resets `csms.cfg` between cases.
That case is TC_073, one of the 14 the guard skips, so nothing leaks today. A new case that
mutates the shared CSMS without setting `csms_config` would leak, and the guard would not see
it.

### What the driver puts back between cases, and what it does not

`_restore_station16` stops an open transaction with RemoteStopTransaction and waits for the
StopTransaction that proves the station carried it out, unplugs every connector a cable is in
(not just connector 1), clears the local authorization list and the authorization cache
(ClearCache), cancels the reservations a case placed, clears charging profiles
(ClearChargingProfile with no filter), and puts the station back in service. A status other
than an acceptance on any of those steps is recorded on the run as a restore failure rather
than passed over, and a restore failure makes the run untrusted rather than a pass. What is
still not put back: the station's own configuration keys beyond the ones a case pushed (each
of those is restored from the baseline read at the start of the run), and anything only the
rig can reach.

## What the harness station does not do yet

Measured, not guessed: the cases below fail or error for reasons that are the station's, and
none of them is a defect in the suite.

| Area | What the station is missing |
| --- | --- |
| smart charging (TC_056, 057, 058_1, 058_2, 059, 060, 067) | **closed**: this was the driver, not the station. The driver returned each accepted SetChargingProfile request where a case reads a profile, so every field a case looked at was None; profiles now have identity (a chargingProfileId replaces the one held), ClearChargingProfile removes what its filters name, a remote start's own profile counts, and the store is scoped to the case's requests rather than the run's. The station also refuses a remote start whose TxProfile names a transaction it is not running. All six cases pass |
| security extension (TC_074, 075_1, 075_2, 076, 079) | SignCertificate, SignedUpdateFirmware and the extended trigger are not implemented, so the CSMS gets NotImplemented |
| basic authentication (TC_085) | it dials in with no Authorization header |
| local authorization list (TC_042_1, 042_2, 043_1, 043_3) | **closed**: the station never declared `LocalAuthListEnabled` or `LocalAuthListMaxLength` in its configuration, so a case that asks for a station without a list, or with room for two entries, could not be honoured. Both keys are now declared, a case's `cp16_config` is pushed to the station before it runs and put back afterwards, the list is cleared between cases, and an empty list reports version 0 while a station with `LocalAuthListEnabled=false` reports -1 |
| data transfer (TC_062) | it answers any vendor with Accepted instead of UnknownVendorId |
| reservations (TC_049, 050_3, 050_4) | **closed**: the station has two connectors now, a tag presented at a connector names that connector to the rig, a reservation on connector 0 is used up by the session that carries it, and the CSMS's own view drops a reservation once a StartTransaction names it. The second connector was tried once before and broke TC_050_2 and TC_053_1; this time the sweep moved up and nothing regressed |
| diagnostics (TC_045_2) | it never reports UploadFailed, because it has no way to learn that the transfer failed |
| local list versions (TC_042_2, 043_1, 043_3) | the version rules after a partial update are not the document's |
| power failure (TC_034), fixed cable (TC_017_2, 018_2) | rig actions the station does not model |
| hard reset (TC_013), Preparing in TC_008_2, local list on a remote start (TC_023_5) | station state machine gaps |

Two things tried and reverted, so they are not tried again blindly: a two-connector station
made TC_050_2 and TC_053_1 stop starting sessions, and answering -1 for an empty local list
fixed TC_042_1 but broke TC_042_2 - that pair needs reading together, not guessing.

## What it does not prove

A station written for this harness is still a station written here. A green case says the
driver and the case logic work against a foreign message layer; it says nothing about
whether a real charger passes, and nothing here may be reported as a conformance result.
The lab station is the lab's to run.
