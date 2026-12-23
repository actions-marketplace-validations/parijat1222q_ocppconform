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

All 107 1.6 cases run once against the station, sequentially, one batch at a time:

| Result | Cases |
| --- | --- |
| pass | 33 |
| fail | 25 |
| skip | 42 |
| error | 7 |

The 33 passes are the point: those cases ran end to end against a 1.6J stack that is not this
suite's own, and every one of them only got there after the driver defects below were fixed.

## What the harness station does not do yet

Measured, not guessed: the cases below fail or error for reasons that are the station's, and
none of them is a defect in the suite.

| Area | What the station is missing |
| --- | --- |
| smart charging (TC_056, 057, 058_1, 058_2, 059, 060, 067) | profiles are stored as a flat list: no per-connector or per-transaction identity, so a case that asks whether *that* profile is stored reads the whole list |
| security extension (TC_074, 075_1, 075_2, 076, 079) | SignCertificate, SignedUpdateFirmware and the extended trigger are not implemented, so the CSMS gets NotImplemented |
| basic authentication (TC_085) | it dials in with no Authorization header |
| data transfer (TC_062) | it answers any vendor with Accepted instead of UnknownVendorId |
| reservations (TC_049, 050_3, 050_4) | it has one connector, so a reservation for the whole station or for connector 2 cannot be exercised |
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
