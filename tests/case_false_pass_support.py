"""The cases that must judge a station by what it does, not by what the suite assumes.

Each test here builds a charge point with one named deviation from the reference
station, or one conformant habit the reference station does not have, and runs a
single case against it. A case that passes the station it should fail, or fails
the station that behaves, is a defect in the case rather than in the station, and
the test names the defect it is holding the case to.

The deviations are written as subclasses rather than as entries in the fault
catalogue: a fault is the one defect a case owns and must catch, and these are
second opinions about the same case. Keeping them here means a case can be
corrected without the fault matrix moving under it.
"""

from __future__ import annotations

import asyncio
import socket
import unittest
from dataclasses import replace

from unittest import mock

from ocppconform import x509
from ocppconform.tls import CERT_DIR
from ocppconform.case import CaseContext
from ocppconform.cases import find, l_firmware
from ocppconform.cp import ChargePointConfig, ReferenceChargePoint
from ocppconform.csms import CsmsConfig, MockCSMS
from ocppconform.faults import Faults
from ocppconform.runner import SuiteRunner
from ocppconform.schema import SchemaStore
from ocppconform.trace import utc_now


# ---------------------------------------------------------------------------
# Harness
# ---------------------------------------------------------------------------

def run_with(
    case_ids: list[str],
    station: type[ReferenceChargePoint] = ReferenceChargePoint,
    *,
    transform=None,
    faults: tuple[str, ...] = (),
    case_timeout: float = 60.0,
    part6_edition: int = 3,
):
    """Run cases against ``station``, with ``transform`` applied to its configuration."""

    class Runner(SuiteRunner):
        cp_class = station

    async def main():
        runner = Runner(faults=Faults(names=frozenset(faults)), case_timeout=case_timeout,
                        part6_edition=part6_edition)
        if transform is not None:
            runner.cp_config = transform(runner.cp_config)
        return await runner.run(find(case_ids))

    return asyncio.run(main())


class BootedOnceStation(ReferenceChargePoint):
    """A station that has booted on this connection already, as a dialled-in one has.

    A real station does not boot again because the CSMS asks: it booted when it
    dialled in, and the boot belongs to the connection, not to the case. The calls
    it made before the case are what ``connection_calls`` answers with, the way a
    station in external mode answers.
    """

    external = True
    pre_case_frames: list = []

    async def boot(self, reason: str = "PowerUp") -> dict:
        if self.registration_status == "Accepted":
            return {"status": "Accepted", "source": "the boot this connection already saw"}
        return await super().boot(reason)

    def connection_calls(self, action: str | None = None):
        calls = [f for f in self.pre_case_frames if f.direction == "cp->csms" and f.kind == "CALL"]
        return [f for f in calls if action is None or f.action == action]


def run_after_boot(case_id: str, station: type[ReferenceChargePoint] = BootedOnceStation):
    """Run one case on a station that booted before the case's frame window opened.

    This is the state every case is in against a station that dialled in to the
    run's own endpoint: the boot, the connector statuses and the startup events
    are on the connection, and the case's window starts after them.
    """

    async def main():
        case = find([case_id])[0]
        csms = MockCSMS(CsmsConfig())
        await csms.start()
        cp = None
        try:
            config = case.configure(ChargePointConfig()) if case.configure else ChargePointConfig()
            cp = station(config, Faults())
            await cp.connect(csms.url_for(config.identity))
            await csms.wait_for_cp(timeout=10.0)
            await cp.boot("PowerUp")
            await asyncio.sleep(0.3)
            csms.reset_script()
            start = csms.trace.mark()
            if hasattr(cp, "pre_case_frames"):
                cp.pre_case_frames = list(csms.trace.frames[:start])
            ctx = CaseContext(case, csms, cp, SchemaStore(None), start, csms.trace)
            error = None
            try:
                await asyncio.wait_for(case.run(ctx), 60.0)
            except Exception as exc:  # noqa: BLE001 - the case's own verdict, not the harness's
                error = exc
            return ctx, error
        finally:
            if cp is not None:
                await cp.close()
            await csms.stop()

    return asyncio.run(main())


def checks(ctx: CaseContext) -> dict[str, bool]:
    return {check.name: check.ok for check in ctx.checks}


# ---------------------------------------------------------------------------
# Stations
# ---------------------------------------------------------------------------


class CachedOnlyOfflineStation(ReferenceChargePoint):
    """While offline, authorizes only the tokens its cache or local list holds.

    This is the station C15.FR.08 is written against: OfflineTxForUnknownIdEnabled
    is configured true, and the station still refuses an idToken it has never seen.
    """

    async def _authorize(self, key, token: str) -> str:
        if not self.online and self.auth.lookup(token)[0] is None:
            self.auth_state[key] = ("Invalid", token)
            return "Invalid"
        return await super()._authorize(key, token)


class QuietLastPageStation(ReferenceChargePoint):
    """Reports the last page of a base report without ``tbc``.

    The schema makes ``tbc`` optional and defaults it to false, so a station may
    say "this is the last page" by leaving the field out instead of sending false.
    """

    async def _send_notify_report(self, request_id, entries: list[dict], chunk: int = 200) -> None:
        if not entries:
            await self._send("NotifyReport", {"requestId": request_id, "generatedAt": utc_now(), "seqNo": 0})
            return
        seq = 0
        for start in range(0, len(entries), chunk):
            part = entries[start : start + chunk]
            payload: dict = {
                "requestId": request_id,
                "generatedAt": utc_now(),
                "seqNo": seq,
                "reportData": part,
            }
            if start + chunk < len(entries):
                payload["tbc"] = True
            await self._send("NotifyReport", payload)
            seq += 1


class UpdatedDeauthorizedStation(ReferenceChargePoint):
    """Answers an invalidated token with an Updated event and keeps the transaction.

    StopTxOnInvalidId is true, so the transaction has to end; this station sends
    triggerReason Deauthorized on an Updated event and leaves it running.
    """

    async def _deauthorize(self, key) -> None:
        await self._suspend_after_invalid(key)


class OverCapStation(ReferenceChargePoint):
    """Keeps delivering energy after the CSMS called the token invalid.

    MaxEnergyOnInvalidId bounds what may still be delivered; this station ignores
    the bound and burns several kWh before it suspends or ends the transaction.
    """

    BURN_WH = 5000.0

    def _burn(self, key) -> None:
        transaction = self.transactions.get(key)
        if transaction is not None:
            transaction.energy_wh += self.BURN_WH

    async def _deauthorize(self, key) -> None:
        self._burn(key)
        await super()._deauthorize(key)

    async def _suspend_after_invalid(self, key) -> None:
        self._burn(key)
        await super()._suspend_after_invalid(key)


class ForgetsOldRootStation(ReferenceChargePoint):
    """Lists only the newest CSMS root after a migration that failed.

    The fallback connection was validated with the old root, so the old root is
    still installed and still has to be listed.
    """

    async def _on_get_installed_certificate_ids(self, call) -> dict:
        response = await super()._on_get_installed_certificate_ids(call)
        chain = response.get("certificateHashDataChain") or []
        if chain:
            response["certificateHashDataChain"] = chain[-1:]
        return response


class StopsOneTransactionStation(ReferenceChargePoint):
    """Ends one transaction when the master pass was presented without a UI."""

    async def master_pass_stop(self, token: str, evse_id: int | None = None) -> None:
        keys = [key for key in self.transactions if evse_id is None or key[0] == evse_id]
        for key in keys[:1]:
            await self._tx_stop(
                key, "StopAuthorized", "MasterPass", charging_state="EVConnected", id_token=token
            )


# ---------------------------------------------------------------------------
# The cases
# ---------------------------------------------------------------------------


class SilentAfterResetStation(ReferenceChargePoint):
    """Reports no connector status once a reset has been handled.

    Everything a case that never takes a mark can see is the setup's own traffic.
    """

    resets = 0

    async def _on_reset(self, call):
        self.resets += 1
        return await super()._on_reset(call)

    async def status_notification(self, *args, **kwargs):
        if self.resets:
            return {}
        return await super().status_notification(*args, **kwargs)


class EveryConnectorOccupiedStation(ReferenceChargePoint):
    """Reports every connector Occupied after a reset, cable or not."""

    resets = 0

    async def _on_reset(self, call):
        self.resets += 1
        return await super()._on_reset(call)

    async def status_notification(self, evse_id, connector_id, status, **kwargs):
        if self.resets:
            status = "Occupied"
        return await super().status_notification(evse_id, connector_id, status, **kwargs)


class DeauthorizesTheAcceptedTokenStation(ReferenceChargePoint):
    """Accepts the token the CSMS accepted, then deauthorizes the transaction."""

    async def present_token(self, token, evse_id=None, connector_id=None):
        status = await super().present_token(token, evse_id, connector_id)
        key = self._key(evse_id, connector_id)
        if status == "Accepted" and self.transactions.get(key) is not None:
            await self._tx_stop(key, "Deauthorized", "DeAuthorized", charging_state="EVConnected")
        return status


class AcceptsInvalidOnlyStation(ReferenceChargePoint):
    """Accepts an invalid idToken but not a blocked one."""

    async def _authorize(self, key, token: str) -> str:
        status = await super()._authorize(key, token)
        if status == "Invalid":
            self.auth_state[key] = ("Accepted", token)
            return "Accepted"
        return status


class SlowFlushStation(ReferenceChargePoint):
    """Boots, then takes two seconds to start flushing the queue it built offline.

    Not a defect in the station: on a busy machine the reconnect, the second boot and the
    flush together take longer than the second and a half these cases used to allow. A
    case has to wait for the flush it asserts on, not for a fixed window that happens to
    be long enough on an idle machine.
    """

    async def flush_outbox(self) -> None:
        await asyncio.sleep(2.0)
        await super().flush_outbox()


class TopOfTheLadderStation(ReferenceChargePoint):
    """A station that is at the top of its retry ladder, and boots slowly when it dials again.

    Both habits are the station's own and neither is a defect. The reconnect ladder is
    RetryBackOffWaitMinimum doubling up to RetryBackOffRepeatTimes, so a station that has
    already tried a few times - which is what it was doing while the listener was away -
    waits the longest gap its policy allows before it dials again. The boot that follows is
    bounded by the CSMS's own patience, not by the case's: cp.py holds it inside
    ``asyncio.wait_for(self.boot(...), 8.0)``, so a station that takes most of that budget
    is still behaving.

    With the policy the offline cases set, that is 9 s to dial (the top gap plus the
    ladder's first rung) and 7 s to boot: 16 s of silence a case has to sit through before
    it can read anything. The flush deadline these cases carried was 10 s, so they failed a
    station that had done nothing wrong - E_40 and E_44 did, on four checks each, and the
    events they read were the live ones that followed the reconnect.
    """

    #: How long the boot after a reconnect takes. Under cp.py's 8 s boot budget.
    boot_delay = 7.0

    #: A multiplier on the ladder's own gap. The gap is the case's policy, computed from
    #: the device model the case configures, so it is the station's real behaviour; a test
    #: that only needs to see the case wait for a station at the top of the ladder sets this
    #: small and gets the same assertion in a second. The silence budget the case uses is
    #: computed from the same policy, so the case still waits longer than the station takes.
    ladder_scale = 1.0

    def _top_gap(self) -> float:
        model = self.device_model
        wait_min = float(model.get_int("OCPPCommCtrlr", "RetryBackOffWaitMinimum", 1) or 1)
        repeat = int(model.get_int("OCPPCommCtrlr", "RetryBackOffRepeatTimes", 3) or 0)
        jitter = float(model.get_int("OCPPCommCtrlr", "RetryBackOffRandomRange", 0) or 0)
        return (wait_min * (2 ** max(repeat, 0)) + jitter) * self.ladder_scale

    async def _reconnect_loop(self) -> None:
        await asyncio.sleep(self._top_gap())
        await super()._reconnect_loop()

    async def boot(self, reason: str = "PowerUp") -> dict:
        if self._reconnecting:
            await asyncio.sleep(self.boot_delay)
        return await super().boot(reason)


class NeverComesBackStation(ReferenceChargePoint):
    """Loses the connection and never dials the CSMS again.

    The case cannot say anything about a station that is not there, and it must not say
    three things about the fields it happened to read: the red has to name the silence.
    """

    async def _reconnect_loop(self) -> None:
        return


class RefusesTheCertificateStation(ReferenceChargePoint):
    """A station that does not trust the signing certificate the CSMS offers.

    Conformant: the suite has no firmware trust store, so the certificate in its default
    request is a placeholder, and a rig supplies one its station accepts. A case that
    demands an install from a station that refused the certificate fails real hardware.
    """

    async def _on_update_firmware(self, call):
        self.firmware_status = "DownloadFailed"
        self._spawn(self._send_firmware_status())
        return {"status": "InvalidCertificate"}


class SlowFlashingStation(ReferenceChargePoint):
    """Takes a second over each firmware status, the way a station that really flashes does."""

    async def _send_firmware_status(self) -> None:
        await asyncio.sleep(1.0)
        await super()._send_firmware_status()


class SilentAfterRebootStation(ReferenceChargePoint):
    """Never reports the connector's state again once the firmware has rebooted."""

    async def _send_firmware_status(self) -> None:
        await super()._send_firmware_status()
        if self.firmware_status == "InstallRebooting":
            self._firmware_rebooted = True

    async def status_notification(self, evse_id, connector_id, status, **kwargs):
        if status == "Available" and getattr(self, "_firmware_rebooted", False):
            return {"connectorStatus": status}
        return await super().status_notification(evse_id, connector_id, status, **kwargs)


class OmitsTheStatusStation(ReferenceChargePoint):
    """Lists the certificates but leaves out GetInstalledCertificateIdsResponse.status."""

    async def _on_get_installed_certificate_ids(self, call):
        response = await super()._on_get_installed_certificate_ids(call)
        response.pop("status", None)
        return response


class StoresTheRefusedRootStation(ReferenceChargePoint):
    """Refuses a certificate and installs it anyway."""

    async def _on_install_certificate(self, call):
        response = await super()._on_install_certificate(call)
        if response.get("status") == "Rejected":
            certificate = x509.first_certificate(call.payload.get("certificate") or "")
            if certificate is not None:
                self.installed.setdefault("CSMSRootCertificate", []).append(certificate)
        return response


class AcceptsWithoutListingStation(ReferenceChargePoint):
    """Accepts a manufacturer root and never lists it."""

    async def _on_get_installed_certificate_ids(self, call):
        response = await super()._on_get_installed_certificate_ids(call)
        response.pop("certificateHashDataChain", None)
        return response


class _NoProfileDeclaration:
    """A station configuration that does not declare which security profiles it supports."""

    def __init__(self, inner):
        object.__setattr__(self, "_inner", inner)

    def __getattr__(self, name):
        if name == "supported_security_profiles":
            raise AttributeError(name)
        return getattr(object.__getattribute__(self, "_inner"), name)

    def __setattr__(self, name, value):
        setattr(object.__getattribute__(self, "_inner"), name, value)


class UndeclaredProfilesStation(ReferenceChargePoint):
    """A station whose configuration says nothing about security profiles, as a rig's may not."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.cfg = _NoProfileDeclaration(self.cfg)


class DiesAfterTheBootStation(ReferenceChargePoint):
    """Connects, boots, and then drops the socket and never comes back.

    A station that dies mid-run has not been tested: whatever the case managed to check
    before it vanished is a lower bound. A run that reports PASS over it is reporting on a
    station that was not there.
    """

    async def boot(self, reason: str = "PowerUp"):
        response = await super().boot(reason)
        # The socket is gone and the station will not dial again: this is what a station
        # that died looks like from the CSMS side.
        self._closing = True
        self._online.clear()
        if self.peer is not None:
            await self.peer.close()
        return response


class LosesTheStartedEventStation(ReferenceChargePoint):
    """Runs the transaction offline and queues everything except the Started event.

    The case knows what the outage was: the cable went in, the token was presented and the
    transfer started while the connection was down. A station that queues one unrelated frame
    and drops the Started event has not shown that it queued the transaction.
    """

    async def _tx_event(self, transaction, event_type, trigger_reason, **kwargs):
        if event_type == "Started" and not self.online:
            return {}
        return await super()._tx_event(transaction, event_type, trigger_reason, **kwargs)


class PreinstalledManufacturerRootStation(ReferenceChargePoint):
    """A station that already carries a manufacturer root when the run reaches it.

    A run against a real station is one station for the whole suite: the cases that install
    a manufacturer root leave it behind unless they remove it, and M19 asks the same type
    for NotFound. A station that has run M02 before M19 is the ordinary case, not the
    exceptional one.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        root = x509.first_certificate((CERT_DIR / "root-ca-2.pem").read_text(encoding="utf-8"))
        if root is not None:
            self.installed.setdefault("ManufacturerRootCertificate", []).append(root)


class KeepsChargingAfterInvalidStation(ReferenceChargePoint):
    """Keeps the transaction running after the CSMS calls its cached token invalid.

    TC_C_15_CS's table (Table 67) does not ask the station to suspend: its step 2 forbids the
    SuspendedEVSE state in the flushed batch, and its post-scenario validation is only that at
    most MaxEnergyOnInvalidId is delivered. The case required the suspend instead, so it failed
    a station that did what its own table says - a false failure, the mirror of the false passes
    this file is named for.
    """

    async def _suspend_after_invalid(self, key) -> None:
        # Keep charging, and report the energy it keeps delivering: the case measures the cap
        # against a register the station sends after the invalidation, and the case's own window
        # is 1.4s, so the report has to arrive inside it.
        async def report() -> None:
            await asyncio.sleep(0.2)
            if key in self.transactions:
                await self._tx_update(key, "MeterValuePeriodic")

        self._spawn(report(), name=f"c15-report-{key}")

    async def _tx_event(self, transaction, event_type, trigger_reason, **kwargs):
        # Keep charging, and report the energy it keeps delivering: C15.FR.07 bounds the amount
        # and the case can only measure it against a register the station sends. A station that
        # reports none is covered by its own test, where the case skips instead of failing.
        if kwargs.get("meter_values") is None:
            kwargs["meter_values"] = self._meter_values(transaction, "Sample.Periodic")
        return await super()._tx_event(transaction, event_type, trigger_reason, **kwargs)


class ReportsDataItDoesNotHoldStation(ReferenceChargePoint):
    """Answers a CustomerInformation request with a record it does not hold.

    TC_N_28_CS is "Accepted + no data", and Table 222's post-scenario validation is that a
    message is sent indicating no data was found. The case checked only that tbc was not true,
    so this station passed it while reporting customer data it never had.
    """

    def _customer_record(self, token: str | None) -> str:
        return f"{token}: 1 transaction(s), 12.5 kWh"


class ShipsItsOwnManufacturerRootStation(ReferenceChargePoint):
    """Holds a manufacturer root it was shipped with, as a real station does.

    TC_M_19_CS needs the ManufacturerRootCertificate type to hold nothing. The case used to
    delete every manufacturer root it found to get there, which on a real station removes the
    root it validates manufacturer certificates against, permanently and with nothing putting
    it back.
    """

    def __init__(self, config=None, faults=None) -> None:
        super().__init__(config, faults)
        from ocppconform import tls, x509

        shipped = x509.first_certificate((tls.CERT_DIR / "root-ca-1.pem").read_text(encoding="utf-8"))
        self.installed.setdefault("ManufacturerRootCertificate", []).append(shipped)


class OmitsTheReadingContextStation(ReferenceChargePoint):
    """Sends its transaction events' sampled values with no ``context``.

    ``MeterValuesRequest.json`` declares ReadingContextEnumType with
    ``"default": "Sample.Periodic"``, so a sampled value that leaves the field out is a periodic
    reading. That makes the message conformant, and it also means the suite must read the default
    rather than the field: the J block used to read ``get("context")`` raw. The clock-aligned
    MeterValuesRequest keeps its context, so the only thing this station changes is the periodic
    values that travel on the transaction events.
    """

    async def _call(self, action: str, payload: dict, *, queue_when_offline: bool = True) -> dict:
        if action == "TransactionEvent":
            for meter in payload.get("meterValue") or []:
                for value in meter.get("sampledValue") or []:
                    value.pop("context", None)
        return await super()._call(action, payload, queue_when_offline=queue_when_offline)


class NamesTheEvseAtStartedStation(ReferenceChargePoint):
    """Always knows its EVSE at Started and puts the Transaction.Begin values there.

    Both editions of TC_J_08_CS validate those values on a later event than Started (Edition 3 on
    the Updated event, Edition 4 on the first request carrying an evse), so a station that names
    the EVSE at Started is not in this case's scenario. The case passed it while it read the
    Started event, which is what made it a copy of TC_J_07_CS.
    """

    async def _maybe_start(self, key, **kwargs):
        if self.cfg.tx_start_evse_unknown:
            self.cfg = replace(self.cfg, tx_start_evse_unknown=False)
        return await super()._maybe_start(key, **kwargs)


class ClockAlignedOnTheTransactionStation(ReferenceChargePoint):
    """Reports its clock-aligned values on the transaction, not on a MeterValuesRequest.

    TC_J_02_CS's scenario gives the station both paths: steps 1-2 are a MeterValuesRequest, steps
    3-4 a TransactionEventRequest with triggerReason MeterValueClock, and both editions keep both
    sets of tool validations. The case accepted only the first, so a station that took the second
    failed a case the document lets it pass.
    """

    async def _aligned_loop(self, interval: int) -> None:
        self.cfg = replace(self.cfg, clock_aligned_on_transaction_event=True)
        await super()._aligned_loop(interval)
