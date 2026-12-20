# The action API

A CSMS can send messages and read the answers. It cannot plug a cable, present a card,
move an EV into a parking bay or power cycle the unit. So a case that needs one of those
is skipped when the station under test is somebody else's, and the suite says so rather
than pretending.

The Open Charge Alliance solves the same problem for a Charging Station software stack
as the device under test: the vendor implements a small API the lab drives to perform
those actions (OCPP 2.0.1 Test Procedure v3.2.1, §6.1.3). That document's wire format is
distributed on application, so this is an equivalent of its **semantics**, not a copy of
its format. Nothing here claims to be the OCA's interface.

## What a rig has to answer

`ocppconform run --external ws://host:9000/CP001 --actions http://host:9100` points the
run at a rig that answers these. Every action answers `200` with a JSON body when it
happened; `4xx` with `{"error": "..."}` when it did not; `501` when the rig cannot do
that action at all, and the case then skips with that reason.

| Method | Path | Meaning |
| --- | --- | --- |
| GET | `/state` | what the rig knows: `{"connectors": [{"evse_id": 1, "connector_id": 1}], "identity": "CP001"}` |
| POST | `/cold-boot` | power cycle the unit; it dials in and boots again |
| POST | `/connectors/{evse}/{connector}/plug-in` | the cable is connected |
| POST | `/connectors/{evse}/{connector}/plug-out` | the cable is removed |
| POST | `/tokens` | present an idToken: `{"token": "04A1B2C3"}` |
| POST | `/connectors/{evse}/{connector}/suspend` | stop the energy transfer from the EV side |
| POST | `/connectors/{evse}/{connector}/resume` | resume it |
| POST | `/parking-bay/{evse}/enter` | the EV drives into the bay |
| POST | `/parking-bay/{evse}/leave` | and out again |
| POST | `/connectors/{evse}/{connector}/unplug` | the EV disconnects from the EVSE; the same act as plug-out, named for the cases that speak of unplugging |
| POST | `/disconnect` | the station's connection drops, as a network outage would; the cable stays in |
| POST | `/connectors/{evse}/{connector}/start-energy-transfer` | the EV starts transferring energy on that connector |
| POST | `/local-generation` | an EMS reports the power available locally: `{"limit": 4000}` in watts |
| POST | `/external-constraint` | an EMS limits the station: `{"limit": 2500}` in watts |

Per connector, not per station: a station with two connectors gets two plug-in actions,
which is what the procedure asks for.

## The reference rig

The suite's own reference station is the worked example:

```bash
# terminal 1: the mock CSMS the suite drives, waiting for the station
ocppconform run --external ws://0.0.0.0:9000/CP001 --wait 60 --actions http://127.0.0.1:9100

# terminal 2: the station, with its action API on 9100
ocppconform cp --url ws://127.0.0.1:9000/CP001 --identity CP001 --rig-port 9100 --hold 40
```

With the rig in place, `TC_B_01_CS` (which needs a cold boot) passes instead of skipping:
15 of 15 checks. `src/ocppconform/actions.py` is the server half of that, and it is the
reference a vendor's rig is written against.

## A worked rig: EVerest

`examples/everest_rig.py` is a complete rig for a station built from everest-core's SIL
demo, so the table above has a running example and not only a table. It answers the
suite's action API and publishes to the topics EVerest already exposes: the car
simulator's charging-session commands for plug-in, plug-out, suspend and resume, the
manual token provider for an idToken, and the manager process for a cold boot. It needs
no package beyond the standard library.

Run against a two-EVSE EVerest stack and the blank 2.0.1 CS declaration, the same 122
cases that skipped 70 before the action API skipped 50 with it: 20 of those 70 became
results (12 pass, 7 fail, 1 error). The 50 that remain are state a CSMS cannot see (the
EV's cable and state of charge, the unit's faults and certificates, a boot the suite
must trigger, the suite's own TLS listener) plus the 12 parking-bay cases, which this
rig answers `501` for because that stack models no bay to drive into.

Two lessons from that run belong here rather than in a commit message:

- **A rig's limits are not the station's results.** A `501` skips the case. Before that
  was fixed, 12 parking-bay cases were reported as errors, which reads as a station
  fault and is not one.
- **One long run carries state between cases.** A rig that plugs a car in and never
  plugs one out leaves a transaction open, and the next case sees a station that answers
  `Scheduled` where a quiet station answers `Accepted`. That is the rig's doing. A
  laboratory initialises the station between cases; a CSMS cannot, which is the same
  boundary the PICS import records.

## A limit of that stack: no parking bay

The EVerest SIL demo models two EVSEs with a car simulator. It does not model a car
driving into a parking bay, so `examples/everest_rig.py` answers `501` for
`/parking-bay/{evse}/enter` and `/leave`, and the 12 cases in the 2.0.1 CS list that need
a bay skip with that reason. It is not a defect in the station: a stack can be fully
conformant and have nothing to say about a bay it does not model.

The OCPP layer of that stack does model the concept, and this is where the "no" comes
from, so it can be checked rather than believed. In everest-core 2025.10.0:

- `modules/EVSE/OCPP201/transaction_handler.hpp` has `TxStartStopPoint::ParkingBayOccupancy`
  and the events `PARKING_BAY_OCCUPIED` / `PARKING_BAY_UNOCCUPIED`, and both the start and
  the stop condition switch on them.
- Nothing in the stack ever submits those events. The only caller in the whole source tree
  is the unit test `modules/EVSE/OCPP201/tests/transaction_handler_tests.cpp`, line 86.
- No interface provides occupancy: `interfaces/` has no bay or occupancy interface, and a
  grep for "occup" across it finds nothing.
- The OCPP module has no external command hook at all (`everest_external` appears zero
  times in `OCPP201.cpp`), unlike the car simulator and the EVSE manager, which are the
  two places this rig does drive.

So the model exists and the input does not. Feeding occupancy would mean changing the
station: an input in `OCPP201` or a new interface plus a module that publishes it. A rig
cannot do that from outside, and a rig that published occupancy anyway would be simulating
a sensor the station does not have, which is the fiction this page exists to avoid. The 12
cases skip, and the reason names the bay.

For them to run, the station needs a bay sensor: something that reports occupancy into
`OCPP201`'s transaction handler, the way `EvseManager` reports the EV connecting. Then a
rig's `/parking-bay/{evse}/enter` would drive that sensor instead of pretending.

## Authorization the CSMS cannot see

Two different things make a station answer a presented token without asking the CSMS, and
they cannot be treated the same way:

- **The authorization cache.** `ClearCache` empties it, a cache holds no configuration of
  its own, and it refills from the next `AuthorizeResponse`. Clearing it loses nothing.
- **The local authorization list.** `GetLocalListVersion` returns a version number and
  nothing else: OCPP 2.0.1 has no message that reads the entries of a local authorization
  list. A list with anything in it therefore cannot be put back, by this suite or by a
  laboratory's own tool, so clearing one would be an unrecoverable change to somebody
  else's station.

The reversible route comes first. `AuthCtrlr.LocalPreAuthorize` and
`AuthCtrlr.LocalAuthorizeOffline` are readable with `GetVariables` and writable with
`SetVariables`, so a station that decides authorizations itself can be asked to stop for
one case and put back afterwards: no list is emptied, and nothing has to be readable for
that to work. An EVerest 2025.10.0 stack accepts both, which is how `--clear-auth-cache`
reaches the CSMS on that station today.

`run --clear-auth-cache` (or `run.clear_auth_cache` in the configuration) is off by
default. When it is on and a case's `configure` hook sets something under `AuthCtrlr`, the
driver reads the list version first: version 0 means nothing to lose, so it sends
`ClearCache`; a version above 0 means the case skips, naming the version and saying the
suite cannot restore what it would have to empty. A station that will not answer
`GetLocalListVersion`, or refuses `ClearCache`, is a skip for the same reason.

## What it does not do

- **It does not read the station's internal state.** A case that asserts on the
  authorization cache, the offline queue or the installed certificates still skips: an
  action API drives actions, it does not make a CSMS able to see inside the unit.
- **It is not the OCA's API.** The semantics follow §6.1.3; the paths and bodies above
  are this suite's, and a lab running the official procedure will use the OCA's.
- **It does not make a run a certification.** The same boundary as everywhere else: a
  green run on a rig-driven station is a test result, not a certificate.
