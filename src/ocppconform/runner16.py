"""Running OCPP 1.6J cases: a fresh mock CSMS and a fresh station per case."""

from __future__ import annotations

import time
import traceback
from typing import Any

from .case import Case
from .runner import CaseResult
from .case16 import Case16Context, Case16Failed, CASES16
from .filestore import FileServer
from . import tls
from .cp16 import ChargePoint16Config, ReferenceChargePoint16
from .csms16 import Csms16Config, MockCSMS16
from .faults import Faults


async def run_case16(
    case: Case, *, case_timeout: float = 60.0, faults: Faults | None = None, files_host: str = "127.0.0.1"
) -> CaseResult:
    """Run one 1.6 case in isolation and return its result."""
    import asyncio

    cp_config = ChargePoint16Config()
    csms_config = Csms16Config()
    if getattr(case, "cp16_config", None):
        case.cp16_config(cp_config)
    if getattr(case, "csms16_config", None):
        case.csms16_config(csms_config)
    # A case runs clean unless the fault matrix hands in the fault it declares.
    faults = faults or Faults()

    tls_options = None
    if getattr(case, "csms16_tls", None):
        tls_options = tls.ServerOptions(
            cert="csms-server-root2.pem" if getattr(case, "csms16_tls", None) == "untrusted" else "csms-server.pem",
            key="csms-server-root2.key" if getattr(case, "csms16_tls", None) == "untrusted" else "csms-server.key",
            client_ca="root-ca-1.pem",
            require_client_cert=getattr(case, "csms16_tls", None) == "client",
        )
    csms = MockCSMS16(csms_config, tls_options=tls_options)
    cp = ReferenceChargePoint16(cp_config, faults=faults)
    started = time.perf_counter()
    # The suite serves the files its own cases name: a firmware location the station can
    # really fetch, on loopback unless the run was told to listen more widely, for as long as
    # this case runs.
    files = FileServer(host=files_host).start()
    ctx = Case16Context(cp=cp, csms=csms, case=case, files=files)
    status = "pass"
    error: str | None = None
    try:
        await csms.start()
        try:
            await cp.connect(csms.url)
        except Exception as exc:  # noqa: BLE001 - a refused handshake is a finding, not a crash
            # The case still runs: a station that cannot get on the wire is exactly what
            # the security cases are meant to catch, and its checks should say so.
            cp.connect_error = exc
        await asyncio.wait_for(case.run(ctx), timeout=case_timeout)
        # Every payload the case carried, against the 1.6J schemas: a station that sends a
        # message the document does not define should not pass because the case happened to
        # check something else about it.
        from .cases16.schema_checks import check_payloads

        check_payloads(ctx)
    except asyncio.TimeoutError:
        status = "error"
        error = f"the case did not finish within {case_timeout:g}s"
    except Case16Failed as exc:
        status = "error"
        error = f"precondition not met: {exc}"
    except Exception as exc:  # noqa: BLE001 - a case failure is data, not a crash
        status = "error"
        error = f"{type(exc).__name__}: {exc}"
        traceback.print_exc()
    finally:
        try:
            await cp.close()
        finally:
            await csms.stop()
            files.stop()
    duration = time.perf_counter() - started
    if status == "pass" and any(not check.ok for check in ctx.checks):
        status = "fail"
    return CaseResult(case=case, status=status, duration_s=duration, checks=ctx.checks, error=error)


async def run16(
    cases: list[Case],
    *,
    case_timeout: float = 60.0,
    on_case=None,
    faults: Faults | None = None,
    files_host: str = "127.0.0.1",
) -> list[CaseResult]:
    results = []
    for case in cases:
        result = await run_case16(case, case_timeout=case_timeout, faults=faults, files_host=files_host)
        results.append(result)
        if on_case:
            on_case(result)
    return results


def register_all() -> list[Case]:
    """Import the 1.6 case modules so their registrations run."""
    from . import cases16  # noqa: F401 - importing registers the cases

    return list(CASES16)


def find16(patterns: list[str] | None) -> list[Case]:
    """The 1.6 cases a ``--case`` filter selects, by exact id or id prefix.

    A scoped run must run what was asked for and nothing else: before this existed, a
    ``--case`` on a 1.6 run was accepted and then ignored, so the report looked scoped and
    was not.
    """
    cases = register_all()
    wanted = [pattern for pattern in (patterns or []) if pattern]
    if not wanted:
        return cases
    return [
        case
        for case in cases
        if any(case.id == pattern or case.id.startswith(pattern) for pattern in wanted)
    ]


def _noop(*_args: Any, **_kwargs: Any) -> None:  # pragma: no cover - placeholder
    return None

async def run_external16(
    cases: list[Case],
    url: str,
    *,
    connect_timeout: float = 120.0,
    case_timeout: float = 60.0,
    actions_url: str | None = None,
    on_case=None,
    files_host: str = "127.0.0.1",
) -> SuiteResult:
    """Run 1.6 cases against a station that dials in to this suite's CSMS.

    The suite is the CSMS here, as it is for 2.x: it listens on the URL the station was
    given, waits for it to boot, and then runs each case through
    :class:`~ocppconform.external16.ExternalChargePoint16`, which answers only from what the
    rig can do and what the station said on the wire. A case that needs the reference
    station's own state raises, and is reported as skipped with the reason rather than as a
    pass - that is the whole point of the driver being honest about its limits.
    """
    import asyncio
    import time
    from urllib.parse import urlsplit

    from . import tls
    from .case16 import DOCUMENT16
    from .coverage16 import build as coverage16
    from .external import ActionUnavailable
    from .external16 import ExternalChargePoint16
    from .runner import CaseResult, SuiteResult, _now

    parsed = urlsplit(url)
    scheme = parsed.scheme or "ws"
    if scheme not in ("ws", "wss"):
        raise RuntimeError(f"external mode takes a ws:// or wss:// URL, got {url!r}")
    tls_options = tls.ServerOptions() if scheme == "wss" else None
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 9000

    rig = None
    if actions_url:
        from .actions import ActionClient

        rig = ActionClient(actions_url)

    csms_config = Csms16Config()
    csms = MockCSMS16(csms_config, host=host, port=port, tls_options=tls_options)
    started_at = _now()
    started = time.perf_counter()
    results: list[CaseResult] = []
    restore_failures: list[str] = []
    station_lost = False
    # One server for the whole sweep: a station that fetches the image for one case is the
    # same station for the next, and the record of what it fetched is on this run.
    files16 = FileServer(host=files_host).start()
    await csms.start()
    try:
        # The station dials in on its own schedule; the run waits rather than telling it to.
        try:
            await csms.wait_for_calls("BootNotification", count=1, timeout=connect_timeout)
        except TimeoutError:
            station_lost = True
        if station_lost:
            # No station dialled in. Running the sweep anyway turns one fact - the station is
            # not there - into a hundred setup failures against a CSMS nobody is connected to,
            # and a reader cannot tell that apart from a station that answered badly. The run
            # says it once, marks every case with the reason, and stops before reading the
            # station's configuration or pushing anything at it.
            reason = (
                f"the station never dialled in: no BootNotification arrived within "
                f"{connect_timeout:g}s, so this case was not run against it"
            )
            for case in cases:
                results.append(
                    CaseResult(case=case, status="error", duration_s=0.0, checks=[], error=reason)
                )
                if on_case:
                    on_case(results[-1])
            cases = []
        # A case's cp16_config describes the station it wants to talk to, and in external
        # mode the station is the one that dialled in. What a case changes there is pushed to
        # the station before it runs and put back afterwards, so a case reads the station it
        # names rather than one still carrying the last case's settings.
        baseline = await _read_configuration16(csms) if cases else {}
        for case in cases:
            if getattr(case, "csms16_config", None) or getattr(case, "csms16_tls", None):
                # A case that scripts this CSMS's answers or its TLS profile is written for
                # the suite's own CSMS. One CSMS serves the whole external run, so those
                # answers cannot be changed per case: the case is not run rather than run
                # against defaults it did not ask for.
                results.append(
                    CaseResult(
                        case=case,
                        status="skip",
                        duration_s=0.0,
                        checks=[],
                        error="this case scripts the CSMS's own answers or TLS profile, which one CSMS for the whole run cannot change between cases",
                    )
                )
                if on_case:
                    on_case(results[-1])
                continue
            pushed: list[str] = []
            cp_config = ChargePoint16Config()
            if getattr(case, "cp16_config", None):
                case.cp16_config(cp_config)
            cp = ExternalChargePoint16(cp_config, csms, rig=rig)
            cp.case_budget = case_timeout
            # One CSMS serves the whole run, so a case sees only the frames from its own
            # start: otherwise stops[0] is an earlier case's stop.
            cp.case_start = len(getattr(csms, "calls", []) or [])
            cp.requests_start = len(getattr(csms, "requests", []) or [])
            # The connection's boots are all older than this case. Start the count at the
            # last one, so boot() answers with the station's most recent boot rather than
            # the first of the run, and still waits for a new one when the case makes one.
            boots = len([call for call in getattr(csms, "calls", []) or [] if call.get("action") == "BootNotification"])
            cp._boots_read = max(0, boots - 1)
            # The station's own keys, and the setup this case asks for, go over the wire
            # before the case runs: a station that cannot be set up the way the case needs
            # is one the case cannot run against, and it says so as a skip.
            setup_error: str | None = None
            # The keys this case changes from the suite's defaults are the keys the run has to
            # put back afterwards. They are pushed once, by refresh_configuration below, which
            # names the station's answer when it refuses one; pushing them here as well sent
            # every key over the wire twice.
            pushed = _keys_to_restore16(case, baseline)
            try:
                await cp.refresh_configuration()
            except ActionUnavailable as exc:
                setup_error = str(exc)
            except Exception as exc:  # noqa: BLE001 - a station that stops answering is a finding
                # A station that has stopped answering is not a crash of the run: the case
                # cannot be set up, so it is reported as not run, with the reason, and the
                # sweep carries on to see whether the station comes back.
                setup_error = f"the station did not answer the setup for this case: {type(exc).__name__}: {exc}" 
            ctx = Case16Context(cp=cp, csms=csms, case=case, files=files16)
            status = "pass"
            error: str | None = None
            case_started = time.perf_counter()
            try:
                if setup_error is not None:
                    raise ActionUnavailable(setup_error)
                await asyncio.wait_for(case.run(ctx), timeout=case_timeout)
                from .cases16.schema_checks import check_payloads

                check_payloads(ctx)
            except asyncio.TimeoutError:
                status = "error"
                error = f"the case did not finish within {case_timeout:g}s"
            except Case16Failed as exc:
                status = "error"
                error = f"precondition not met: {exc}"
            except ActionUnavailable as exc:
                # The station cannot be asked for this: report it as not run, with the reason.
                status = "skip"
                error = str(exc)
            except Exception as exc:  # noqa: BLE001 - a case failure is data, not a crash
                status = "error"
                error = f"{type(exc).__name__}: {exc}"
            duration = time.perf_counter() - case_started
            if status == "pass" and any(not check.ok for check in ctx.checks):
                status = "fail"
            result = CaseResult(case=case, status=status, duration_s=duration, checks=ctx.checks, error=error)
            results.append(result)
            if on_case:
                on_case(result)
            restore_failures.extend(await _restore_station16(cp))
            for key in pushed:
                try:
                    answer = await csms.request(
                        "ChangeConfiguration", {"key": key, "value": baseline[key]}
                    )
                except Exception as exc:  # noqa: BLE001 - a restore must never fail the run
                    restore_failures.append(
                        f"could not put {key} back to {baseline[key]!r}: {type(exc).__name__}: {exc}"
                    )
                else:
                    status = (answer or {}).get("status")
                    if status != "Accepted":
                        # Rejected or RebootRequired is the station saying it kept the case's
                        # value. Silence here left the next case on state this run did not
                        # put back, with an empty restore_failures list saying all was well.
                        restore_failures.append(
                            f"could not put {key} back to {baseline[key]!r}: the station "
                            f"answered {status!r}"
                        )
    finally:
        await csms.stop()
        files16.stop()
    return SuiteResult(
        cases=results,
        started_at=started_at,
        finished_at=_now(),
        duration_s=time.perf_counter() - started,
        target=f"external charge point at {url}",
        faults=[],
        case_timeout_s=case_timeout,
        mode="external",
        station_lost=station_lost,
        restore_failures=list(restore_failures),
        coverage=coverage16([result.case.id for result in results]),
        ocpp_version="1.6",
        part6_document=DOCUMENT16,
        part6_edition=None,
    )


async def _read_configuration16(csms) -> dict[str, str]:
    """The station's own configuration, read once so it can be put back after a case."""
    try:
        answer = await csms.request("GetConfiguration", {})
    except Exception:  # noqa: BLE001 - a station that will not list its configuration
        return {}
    held: dict[str, str] = {}
    for entry in (answer or {}).get("configurationKey") or []:
        key = entry.get("key")
        if key:
            held[str(key)] = str(entry.get("value"))
    return held


def _keys_to_restore16(case, baseline: dict[str, str]) -> list[str]:
    """The keys a case changes that this run can put back afterwards.

    A key the station does not report is one the case never set - refresh_configuration skips
    it and notes it - so there is no baseline value to restore and nothing to restore it to.
    Including it raised KeyError in the restore loop and ended the sweep mid-run.
    """
    return [
        key
        for key, value in _case_configuration16(case).items()
        if key in baseline and baseline.get(key) != value
    ]


def _case_configuration16(case) -> dict[str, str]:
    """What a case's cp16_config changes from the suite's own defaults."""
    if not getattr(case, "cp16_config", None):
        return {}
    probe = ChargePoint16Config()
    case.cp16_config(probe)
    default = ChargePoint16Config()
    return {
        key: str(value)
        for key, value in probe.configuration.items()
        if str(default.configuration.get(key)) != str(value)
    }


async def _restore_station16(cp: ExternalChargePoint16) -> list[str]:
    """Put the station back between cases, and say what would not go back.

    A 1.6 station has less to put back than a 2.x one: an open transaction is stopped with
    RemoteStopTransaction, a connector a case left locked is unlocked, and nothing else is
    written that the CSMS cannot rewrite. Every step is best effort; what fails is named on
    the run rather than failing the case.
    """
    from .external import ActionUnavailable  # noqa: PLC0415 - imported here, as the runner does

    failures: list[str] = []
    # A cable a case plugged in stays plugged in, and a station with a cable in connector 1
    # does not report Preparing when a remote start arrives: the next case then reads a
    # station the previous one left behind. The rig puts the cable back out.
    try:
        rig = cp._rig("reading the station's state")
        state = await rig.state()
        plugged = [
            int(connector.get("connector_id") or 0)
            for connector in state.get("connectors") or []
            if bool(connector.get("cable"))
        ]
        # Only a cable that is actually in is taken out: unplugging a connector that is
        # already empty makes the station report a status the next case reads as its own.
        # Every connector is put back, not just the first: a two-connector station left with a
        # cable in connector 2 handed the next case a station that was not the one it wanted.
        for connector_id in sorted({cid for cid in plugged if cid}):
            try:
                await cp.unplug(connector_id)
            except Exception as exc:  # noqa: BLE001 - a restore must never fail the run
                failures.append(
                    f"could not unplug connector {connector_id}: {type(exc).__name__}: {exc}"
                )
    except ActionUnavailable:
        pass  # no rig: nothing was plugged in by this run either
    except Exception as exc:  # noqa: BLE001 - a restore must never fail the run
        failures.append(f"could not read the station's connectors: {type(exc).__name__}: {exc}")
    for transaction_id in list(cp.transactions):
        # Counted before the request goes out: a station can send StopTransaction before its
        # RemoteStopTransactionResponse reaches us, and counting afterwards made that stop
        # invisible, so the wait below timed out on a station that had already stopped.
        seen = len(cp.csms.calls_of("StopTransaction"))
        try:
            answer = await cp.csms.request("RemoteStopTransaction", {"transactionId": int(transaction_id)})
        except Exception as exc:  # noqa: BLE001 - a restore must never fail the run
            failures.append(f"could not stop transaction {transaction_id}: {type(exc).__name__}: {exc}")
        else:
            status = (answer or {}).get("status")
            if status != "Accepted":
                # A Rejected that nobody records is the same as no restore at all: the next
                # case then starts on a transaction the run believes it closed.
                failures.append(
                    f"could not stop transaction {transaction_id}: the station answered {status!r}"
                )
            else:
                # Accepted says the station took the request, not that the transaction ended:
                # the stop is done when the station sends StopTransaction.
                try:
                    await cp.csms.wait_for_calls("StopTransaction", count=seen + 1, timeout=10.0)
                except TimeoutError:
                    failures.append(
                        f"transaction {transaction_id}: RemoteStopTransaction was accepted but the "
                        "station sent no StopTransaction within 10s"
                    )
    # A local authorization list a case stored is state the next case inherits: a full update
    # with no entries clears it, at a version above the one the station holds.
    try:
        held = await cp.csms.request("GetLocalListVersion", {})
        version = int((held or {}).get("listVersion") or 0)
        if version > 0:
            # Cleared at version 0: a station holding no list reports 0, and the next case
            # that sends version 1 must not meet a VersionMismatch from this one's list.
            answer = await cp.csms.request(
                "SendLocalList",
                {"listVersion": 0, "updateType": "Full", "localAuthorizationList": []},
            )
            status = (answer or {}).get("status")
            if status != "Accepted":
                failures.append(
                    f"could not clear the local authorization list: the station answered {status!r}"
                )
    except Exception as exc:  # noqa: BLE001 - a restore must never fail the run
        failures.append(f"could not clear the local authorization list: {type(exc).__name__}: {exc}")
    # A reservation a case placed holds its connector against the next case's reservation.
    for reservation_id in list(cp.reservations):
        try:
            answer = await cp.csms.request("CancelReservation", {"reservationId": int(reservation_id)})
        except Exception as exc:  # noqa: BLE001 - a restore must never fail the run
            failures.append(
                f"could not cancel reservation {reservation_id}: {type(exc).__name__}: {exc}"
            )
        else:
            status = (answer or {}).get("status")
            if status != "Accepted":
                failures.append(
                    f"could not cancel reservation {reservation_id}: the station answered {status!r}"
                )
    # A case that took the station out of service leaves it out of service: the next case's
    # reservation or remote start is then refused for a reason that belongs to the case
    # before it. Putting the whole station back in service is part of putting it back.
    try:
        answer = await cp.csms.request("ChangeAvailability", {"connectorId": 0, "type": "Operative"})
    except Exception as exc:  # noqa: BLE001 - a restore must never fail the run
        failures.append(f"could not put the station back in service: {type(exc).__name__}: {exc}")
    else:
        status = (answer or {}).get("status")
        if status not in ("Accepted", "Scheduled"):
            failures.append(
                f"could not put the station back in service: the station answered {status!r}"
            )
    # A charging profile a case installed outlives it: the next case's own profile then meets
    # a station already carrying one, and a station that refuses the second profile fails a
    # case for the first case's sake. No filter clears every profile on the station.
    try:
        answer = await cp.csms.request("ClearChargingProfile", {})
    except Exception as exc:  # noqa: BLE001 - a restore must never fail the run
        failures.append(f"could not clear charging profiles: {type(exc).__name__}: {exc}")
    else:
        status = (answer or {}).get("status")
        if status not in ("Accepted", "Unknown"):
            # Unknown is a station holding no profile: already where the restore wanted it.
            failures.append(f"could not clear charging profiles: the station answered {status!r}")
    # The authorization cache is the other list a case fills: a cached idTag is an authorization
    # the next case did not grant, so it is cleared the way a lab clears it between runs.
    try:
        answer = await cp.csms.request("ClearCache", {})
    except Exception as exc:  # noqa: BLE001 - a restore must never fail the run
        failures.append(f"could not clear the authorization cache: {type(exc).__name__}: {exc}")
    else:
        status = (answer or {}).get("status")
        # 1.6 defines ClearCache.conf as Accepted or Rejected, and a station with no
        # authorization cache answers Rejected. Treating that as a restore failure marked a
        # conformant station untrusted on every case of a run.
        if status not in ("Accepted", "Rejected"):
            failures.append(
                f"could not clear the authorization cache: the station answered {status!r}"
            )
    for connector_id in sorted(cp.connector_status):
        if connector_id == 0:
            continue
        try:
            answer = await cp.csms.request("UnlockConnector", {"connectorId": int(connector_id)})
        except Exception as exc:  # noqa: BLE001
            failures.append(f"could not unlock connector {connector_id}: {type(exc).__name__}: {exc}")
        else:
            status = (answer or {}).get("status")
            # 1.6 answers UnlockConnector with Unlocked, not Accepted: a restore that only
            # knew Accepted reported every successful unlock as a failure.
            # UnlockFailed means there was no cable to release, which is a station already
            # back where the restore wanted it.
            if status not in ("Accepted", "Unlocked", "UnlockFailed"):
                failures.append(
                    f"could not unlock connector {connector_id}: the station answered {status!r}"
                )
    return failures
