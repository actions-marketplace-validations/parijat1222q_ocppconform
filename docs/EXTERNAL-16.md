# OCPP 1.6 external mode: what it takes

The 1.6 cases run against the suite's own reference station. `--external` is refused for
1.6 today (`cli.py`), and this is the design for lifting that: what a 1.6 case asks of a
station, which of those a real station can be asked, and which cannot be asked at all.

## What the cases actually ask for

Counted from `cases16/core.py` (occurrences of `ctx.cp.<name>`):

| What the case calls | Uses | Externally |
| --- | --- | --- |
| `boot()` | 104 | wait for the station's `BootNotification` and answer it |
| `cfg` | 57 | the run's configuration; available as-is |
| `begin_session()` | 40 | rig: plug in, present the tag; then wait for `StartTransaction` |
| `faults` | 19 | not available: a fault is injected into the reference station |
| `charging_profiles` | 19 | read from the `SetChargingProfile` frames this CSMS sent |
| `transactions` | 10 | read from the `StartTransaction`/`StopTransaction` frames |
| `status_notification()` | 10 | wait for the station's `StatusNotification` |
| `configuration` | 9 | `GetConfiguration` to the station |
| `stop_transaction()` | 8 | rig: cable out, or `RemoteStopTransaction` |
| `plug_in()` | 8 | rig |
| `reconnect()` / `disconnect_network()` | 14 | rig |
| `calls` | 7 | the CSMS's own record of what arrived |
| `security_events`, `unlock_events`, `outbox`, `socket` | 15 | reference-station internals; not available |
| `reservations` | 6 | the `ReserveNow` frames this CSMS sent |
| `connector_status` | 6 | the last `StatusNotification` per connector |
| `authorize()`, `swipe_tag()` | 7 | rig: present the tag, read the `Authorize` the station sends |
| `certificates` | 2 | not on the wire: the driver does not expose the bare name, and the store is read through `read_certificates()` (`external16.py:648-651`), which asks `GetInstalledCertificateIds` (`external16.py:505-510`); the two cases that read the store directly are skipped for that reason, which is why TC_074 is a skip rather than a pass |
| `local_auth_supported`, `registration_status`, `firmware_update`, `power_loss` | 8 | mixed: rig where physical, else unavailable |

## The shape of the driver

`ExternalChargePoint16` implements the same surface `ReferenceChargePoint16` offers, so a
case does not know which it has. Three sources behind it:

1. **The rig** (the station's own action API, already used by 2.x external runs): plug in
   and out, present a tag, drop the connection, cold boot, reset a connector. Physical
   actions only.
2. **This CSMS's record of the connection**: what the station sent, in order, so
   `transactions`, `connector_status`, `reservations` and `charging_profiles` are read from
   frames rather than from station memory. `external.py` already does this for 2.x.
3. **Messages the CSMS sends**: `GetConfiguration`, `GetInstalledCertificateIds`,
   `RemoteStopTransaction`, `UnlockConnector`.

## What cannot work, and must say so

`faults`, `outbox`, `security_events`, `unlock_events`, `socket` and anything else that
reads the reference station's own state have no external equivalent. A case that needs one
raises the same `ActionUnavailable` 2.x uses, and the run reports the case as not run
rather than as passed: a case that cannot check what it is named for must never go green.

The fault matrix is simulated-only by construction - it injects a fault into the reference
station to prove the case catches it - so `--external` runs no matrix, and the run says so.

## Order of work

1. `external16.py`: the driver over the rig and the frame record, with `ActionUnavailable`
   for the internals. Roughly 400-600 lines, and the first half is the frame-record
   readers, which `external.py` shows how to write.
2. `runner16.run_external`: the same contract as 2.x - wait for the station, run each case,
   restore between cases (stop an open transaction, unlock the connector, put back the
   configuration this run changed), report restore failures on the run.
3. `cli.py`: lift the refusal for 1.6, keeping the message for the parts that stay
   simulated.
4. Tests: a fake station over a real socket, in the shape of `tests/test_external.py`.

Until it has been run against a station that dials in over a real socket, the honest
statement in the README is that 1.6 external mode exists and is unproven against hardware.
