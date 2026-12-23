"""Runs cases: fresh mock CSMS and fresh charge point per case."""

from __future__ import annotations

import asyncio
import platform
import sys
import time
import traceback
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from urllib.parse import urlsplit

from . import OCPP_VERSION, __version__, part6_editions, tls
from .actions import ActionNotSupported
from .case import Case, CaseAborted, CaseContext, CaseSkipped, Check
from .cp import ChargePointConfig, ReferenceChargePoint
from .csms import CsmsConfig, MockCSMS
from .external import ActionUnavailable, ExternalChargePoint
from .faults import Faults
from .payload_checks import check_payloads
from .schema import SchemaStore
from .trace import FrameRecord

def _coverage(edition: int = 3) -> dict:
    """Reconcile one Part 6 edition's case list against the registered cases."""
    from . import coverage as coverage_mod
    from .cases import all_cases

    return coverage_mod.build(all_cases(), edition)


class _SetupFailed(Exception):
    """The harness itself could not get to the point where the case starts."""


PART6_DOCUMENT = "OCPP 2.0.1 Part 6 - Test Cases, Core & Advanced Security, FINAL, 2023-06-30"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class CaseResult:
    case: Case
    status: str  # pass | fail | error | skip
    duration_s: float
    checks: list[Check] = field(default_factory=list)
    error: str | None = None
    frames: list[FrameRecord] = field(default_factory=list)
    cp_errors: list[str] = field(default_factory=list)
    cp_events: list[str] = field(default_factory=list)

    @property
    def failed_checks(self) -> list[Check]:
        return [c for c in self.checks if not c.ok]

    def failures(self) -> list[dict]:
        """Each failed check with what it wanted, what it found, and the message it judged.

        The last charge-point request in the case is recorded beside every failure because it
        is the message the station sent when the check ran, which is where a station engineer
        starts looking. It is a fact about the case, not a claim that this message is the
        cause: the check's own name says what was expected.
        """
        requests = [
            frame for frame in self.frames if frame.direction == "cp->csms" and frame.kind == "CALL"
        ]
        last = requests[-1] if requests else None
        rows = []
        for check in self.failed_checks:
            rows.append(
                {
                    "check": check.name,
                    "detail": check.detail,
                    "last_charge_point_message": last.action if last else None,
                    "part6": self.case.part6,
                }
            )
        if not rows and self.status == "error" and self.error:
            rows.append(
                {
                    "check": None,
                    "detail": self.error,
                    "last_charge_point_message": last.action if last else None,
                    "part6": self.case.part6,
                }
            )
        return rows

    def to_dict(self) -> dict:
        return {
            "id": self.case.id,
            "title": self.case.title,
            "block": self.case.block,
            "table": self.case.table,
            "part6": self.case.part6,
            "extension": self.case.extension,
            "needs_physical_action": self.case.needs_physical_action,
            "purpose": self.case.purpose,
            "requirements": self.case.requirements,
            "preconditions": self.case.preconditions,
            "assertions": list(self.case.assertions),
            "notes": self.case.notes,
            "fault": self.case.fault.name if self.case.fault else None,
            "status": self.status,
            "duration_s": round(self.duration_s, 3),
            "error": self.error,
            "checks": [c.to_dict() for c in self.checks],
            "failed_checks": [c.name for c in self.failed_checks],
            "failures": self.failures(),
            "charge_point_errors": list(self.cp_errors),
            "charge_point_events": list(self.cp_events),
            "frames": [f.to_dict() for f in self.frames],
        }


@dataclass
class SuiteResult:
    cases: list[CaseResult]
    started_at: str
    finished_at: str
    duration_s: float
    target: str
    faults: list[str]
    case_timeout_s: float
    mode: str = "simulated"
    #: How many cases ran at once, so a slow report can be read against it.
    concurrency: int = 1
    coverage: dict | None = None
    #: Which document this run's cases come from, so a report cannot claim the wrong one.
    ocpp_version: str = OCPP_VERSION
    part6_document: str = PART6_DOCUMENT
    #: Which edition of that document a 2.0.1 run tested against: 3 (FINAL 2023-06-30)
    #: or 4 (2025-12-03). None for a 1.6 or 2.1 run, whose document has its own edition.
    part6_edition: int | None = 3
    #: The capability declaration this run was scoped to, if any.
    declaration: dict | None = None
    #: The firmware image the run installed, as {"name", "sha256", "bytes"} when the run was
    #: given one. None means the hash is unknown, which the report says rather than filling in.
    firmware_image: dict | None = None
    #: Cases the declaration left out, with the capability each needs.
    not_run: list[dict] = field(default_factory=list)
    #: Set when the station went away and did not come back: the rest of the run cannot be
    #: read as evidence about it, so it is reported as incomplete rather than green.
    station_lost: bool = False
    #: Restore steps that raised during the run. A run with any of these measured cases
    #: against a starting state it did not put back, so it is reported and fails loudly.
    restore_failures: list[str] = field(default_factory=list)
    #: Cases that decided whether the connector was authorised from the connection's last
    #: AuthorizeRequest because the rig would not report the station's own authorization
    #: state. Their verdicts are real, but they were reached on the weaker reading, so the
    #: run names them rather than letting a rig without the field look like one with it.
    authorization_fallbacks: list[str] = field(default_factory=list)
    #: The seed the case order was shuffled with, when the run was randomised. Recorded so a
    #: randomised run can be repeated exactly, and so a reader can see the order was not the
    #: registry's.
    shuffle_seed: int | None = None

    def profiles(self) -> dict:
        """The Part 5 view of this run: per profile, what was mandatory and how it went.

        ``registered`` is the protocol's whole registry, not the cases this run was
        scoped to: "implemented" is a fact about the suite, while "passed" is a fact
        about this run, and a scoped run must not make the suite look smaller.
        """
        from . import profiles as profiles_mod

        if self.ocpp_version == "2.1":
            from . import cases21

            registered = [case.id for case in cases21.all_cases21()]
        elif self.ocpp_version == "2.0.1":
            from .cases import all_cases
            from .coverage import edition_ids

            wanted = edition_ids(self.part6_edition or 3)
            registered = [case.id for case in all_cases() if case.id in wanted]
        else:
            return {}
        passed = [case.case.id for case in self.cases if case.status == "pass"]
        report = profiles_mod.summary(self.ocpp_version, registered, passed)
        if report is None:
            return {}
        report["run_cases"] = len(self.cases)
        return report

    def obligation_for(self, case_id: str) -> dict | None:
        """This protocol's Part 5 obligation for one case, on the station's side."""
        from . import profiles as profiles_mod

        return profiles_mod.obligation(self.ocpp_version, case_id)

    def obligation_map(self) -> dict[str, dict] | None:
        """Every case in this run's Part 5 obligation, with the matrix read once."""
        from . import profiles as profiles_mod

        return profiles_mod.obligations_for(
            self.ocpp_version, [case.case.id for case in self.cases]
        )

    def obligations(self) -> dict | None:
        """This run's red split by obligation: mandatory, conditional, and no profile at all."""
        from . import profiles as profiles_mod

        return profiles_mod.by_obligation(
            self.ocpp_version,
            self.cases,
            [str(entry.get("id") or "") for entry in self.not_run],
        )

    @property
    def summary(self) -> dict:
        statuses = [c.status for c in self.cases]
        checks = [check for c in self.cases for check in c.checks if not check.name.startswith("note: ")]
        return {
            "total": len(self.cases),
            "ran": len(self.cases) - statuses.count("skip"),
            "passed": statuses.count("pass"),
            "failed": statuses.count("fail"),
            "errors": statuses.count("error"),
            "skipped": statuses.count("skip"),
            "checks": len(checks),
            "checks_failed": sum(1 for check in checks if not check.ok),
        }

    @property
    def verdict(self) -> str:
        """pass, fail, no-result, or untrusted.

        A run whose every case skipped has not tested anything: it is not a pass, and the
        reports and the exit code say so rather than printing PASS over zero executed cases.
        The same refusal covers the two ways a run stops being evidence about the station: a
        station that was lost mid-run, and a restore step that raised, because every case after
        it was measured from a state the suite did not put back. Those runs are "untrusted",
        which no report renders as PASS and no exit status turns into 0.
        """
        summary = self.summary
        if summary["total"] == 0 or summary["ran"] == 0:
            return "no-result"
        if self.station_lost or self.restore_failures:
            return "untrusted"
        return "pass" if summary["failed"] == 0 and summary["errors"] == 0 else "fail"

    @property
    def untrusted_reasons(self) -> list[str]:
        """Why this run cannot be read as a pass about the station, if it cannot.

        Empty means the run is evidence about the station. Anything here means the run is
        still reported, with its cases, but its verdict is not a pass and its exit status is
        not 0: the report says which of the two things went wrong rather than leaving a
        reader to infer it from a missing case.
        """
        reasons: list[str] = []
        if self.station_lost:
            reasons.append(
                "the station was lost during the run and did not come back, so the cases after "
                "that point are not evidence about it"
            )
        if self.restore_failures:
            reasons.append(
                f"{len(self.restore_failures)} restore step(s) raised, so cases after them were "
                "measured from a state the suite did not put back"
            )
        return reasons

    def blocks(self) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for case in self.cases:
            key = case.case.block or "?"
            bucket = out.setdefault(
                key, {"total": 0, "passed": 0, "failed": 0, "errors": 0, "skipped": 0, "checks": 0}
            )
            bucket["total"] += 1
            bucket[{"pass": "passed", "fail": "failed", "error": "errors", "skip": "skipped"}[case.status]] += 1
            bucket["checks"] += len([c for c in case.checks if not c.name.startswith("note: ")])
        return out

    def performance(self) -> dict:
        """The six certificate performance parameters, measured from this run's frames.

        A laboratory measures these with a fixed network and prints them on the
        certificate; the Vendor Declaration of Conformance excludes them, so a vendor
        cannot see their own numbers before paying for a run. These are the same six
        definitions over the frames this run already recorded, on this machine.
        """
        from . import perf as perf_mod

        frames = [frame for case in self.cases for frame in case.frames]
        return perf_mod.summarise(perf_mod.measure(frames))

    def firmware(self) -> dict:
        """The firmware the run installed, and the version the station reported after it.

        A certificate prints the hash of the image that was under test, and the procedure
        takes it from TC_L_01_CS. The CSMS never holds the bytes - it tells the station where
        to fetch them - so the hash comes from the image the laboratory handed the station,
        given to the run with --firmware-image. Without it the hash is unknown, and the report
        says unknown rather than putting a placeholder where a hash goes.
        """
        reported = None
        for case in self.cases:
            for frame in case.frames:
                if frame.action == "BootNotification" and frame.direction == "cp->csms":
                    payload = frame.payload or {}
                    # 2.0.1 nests it under chargingStation; 1.6 has it at the top level.
                    version = (payload.get("chargingStation") or {}).get("firmwareVersion") or payload.get(
                        "firmwareVersion"
                    )
                    if version:
                        reported = version
        block = {
            "image": self.firmware_image,
            "hash_known": self.firmware_image is not None,
            "reported_version_after_install": reported,
        }
        if self.firmware_image is None:
            block["note"] = (
                "the hash of the firmware image installed during TC_L_01_CS is unknown for this "
                "run: no --firmware-image was given, and the CSMS never holds the bytes it tells "
                "the station to fetch"
            )
        return block

    def to_dict(self) -> dict:
        obligation_map = self.obligation_map()
        return {
            "suite": {
                "name": "ocppconform",
                "version": __version__,
                "ocpp_version": self.ocpp_version,
                "part6_document": self.part6_document,
                "part6_edition": self.part6_edition if self.ocpp_version == OCPP_VERSION else None,
            },
            "run": {
                "started_at": self.started_at,
                "finished_at": self.finished_at,
                "duration_s": round(self.duration_s, 2),
                "target": self.target,
                "mode": self.mode,
                "faults": self.faults,
                "case_timeout_s": self.case_timeout_s,
                "concurrency": self.concurrency,
                "shuffle_seed": self.shuffle_seed,
                "python": sys.version.split()[0],
                "platform": platform.platform(),
            },
            "verdict": self.verdict,
            "summary": self.summary,
            "blocks": self.blocks(),
            "coverage": self.coverage or {},
            "profiles": self.profiles(),
            "by_obligation": self.obligations(),
            "declaration": self.declaration,
            "not_run": self.not_run,
            # Cases that decided an authorization question from the connection rather than the
            # station, because the rig does not report the station's own state.
            "authorization_fallbacks": self.authorization_fallbacks,
            "performance": self.performance(),
            "firmware": self.firmware(),
            "cases": [self._case_dict(case, obligation_map) for case in self.cases],
        }

    def _case_dict(self, case: CaseResult, obligation_map: dict[str, dict] | None) -> dict:
        """One case's entry, with the Part 5 flag and profile it is reported under.

        The flag is added here rather than in the case, because it is a fact about Part 5
        and not about the case: a case does not know which certification profile owes it.
        """
        row = case.to_dict()
        row["part5"] = (obligation_map or {}).get(case.case.id)
        return row


def _needs_csms_authorization(case: Case, base=None) -> bool:
    """True when the case configures something under AuthCtrlr, so it expects the CSMS to decide.

    The configuration the hook is asked about is the one the run is actually driving: a 2.1
    hook that sets a variable only 2.1 declares raises against a 2.0.1 configuration, and
    swallowing that answer said "no AuthCtrlr" for a case that had one, so the station's
    cache was left in place and the case was judged on an answer it never asked for.
    """
    if case.configure is None:
        return False
    configured = case.configure(base if base is not None else ChargePointConfig())
    return any(component == "AuthCtrlr" for component, _variable in configured.variables)


def _station_events(cp) -> list[str]:
    """The station's own event log when the CP is the suite's own.

    A CSMS cannot read it, and the external driver says so by raising when a case asks:
    the report still needs a list, so a station that has no log to give reports none.
    """
    try:
        return list(cp.events)
    except Exception:  # noqa: BLE001
        return []


def _station_gone(csms: MockCSMS) -> bool:
    """True when the station's connection is closed or there is no session at all.

    The peer's own closed event is the signal: the CSMS waits on it for the whole connection,
    so it is set when the station's socket ends, whoever ended it. ``ws._closed`` is only set
    when this side closes, which is why a station that simply died went unnoticed until the
    next message was written to it.
    """
    session = csms.session
    if session is None:
        return True
    closed = getattr(getattr(session, "peer", None), "closed", None)
    if closed is not None:
        return closed.is_set()
    closed = getattr(getattr(session, "ws", None), "_closed", None)
    return bool(closed is not None and closed.is_set())


_STATION_LOST = (
    "the station went away (a reset, a reboot or a dropped connection) and did not come back "
    "within 90s; this run cannot be read as a pass"
)


def _budget_error(case: Case, cp, budget: float) -> str:
    """What to say when a case runs out of budget.

    A bare "did not finish" leaves the reader guessing whether the suite or the station
    stalled. When the case was waiting on a physical action the station knows which one,
    and naming it is the difference between a hang and a finding.
    """
    error = f"case did not finish within {budget:g}s"
    waiting_on = getattr(cp, "waiting_on", None)
    if waiting_on:
        error += f": it was waiting for {waiting_on}"
    return error


async def _station_still_there(cp, csms, *, timeout: float = 2.0) -> bool:
    """Whether the station is on the wire, with a moment for one that is reconnecting.

    A case that ends with the station gone has not finished testing it: the checks it made
    before the station vanished are a lower bound, not a pass, and a run that reports PASS
    over a station that died is reporting on nothing. The grace period is for a station in
    the middle of a reconnect when the case ends, which the offline cases do on purpose.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    # A station that is somebody else's has no ``online`` flag to read: the driver raises for
    # every member only the suite's own station has, and what a CSMS can see about it is
    # whether its connection is still open. Both drivers are judged here, in one place.
    external = bool(getattr(cp, "external", False))
    while True:
        alive = not _station_gone(csms) if external else bool(cp.online)
        if alive:
            return True
        if loop.time() >= deadline:
            return False
        await asyncio.sleep(0.05)


async def _set_declared_connector_status(cp, case) -> None:
    """Set the connector status a case declares, or fail the case that declared it.

    A case whose declared precondition could not be set up cannot mean anything: running it
    against a state it did not ask for is how a case passes or fails for a reason that is
    not its own. The exception is wrapped in ``_SetupFailed`` rather than collected, so the
    case is reported as a setup failure instead of quietly running anyway.
    """
    try:
        await cp.set_connector_status(case.boot_connector_status)
    except Exception as exc:  # noqa: BLE001 - wrapped, so the case fails on purpose
        raise _SetupFailed(
            f"the connector status this case declares ({case.boot_connector_status}) "
            f"could not be set: {type(exc).__name__}: {exc}"
        ) from exc


class SuiteRunner:
    #: The message schemas this runner validates against. A 2.1 run overrides it.
    schema_directory = None

    #: Whether every message a case carried is checked against those schemas after the
    #: case's body. The 2.0.1 cases do not sweep their own window; the 2.1 cases do, at
    #: the end of each body (``cases21/_schema_checks.py``), so their runner leaves this off
    #: rather than reporting every message twice.
    payload_sweep = True

    #: The station and CSMS a protocol runs against. A later protocol replaces these,
    #: so the runner, the reporting and the checks stay one implementation.
    cp_class = ReferenceChargePoint
    csms_class = MockCSMS
    #: The document this runner's cases come from. A subclass names its own, so the
    #: report and its coverage block cannot describe the wrong edition.
    ocpp_version = OCPP_VERSION
    part6_document = PART6_DOCUMENT

    def _coverage(self) -> dict:
        return _coverage(self.part6_edition or 3)

    def __init__(
        self,
        *,
        csms_config: CsmsConfig | None = None,
        cp_config: ChargePointConfig | None = None,
        faults: Faults | None = None,
        case_timeout: float = 40.0,
        case_timeout_explicit: bool = False,
        verbose: bool = False,
        on_case=None,
        shuffle_seed: int | None = None,
        part6_edition: int = 3,
    ) -> None:
        self.csms_config = csms_config or CsmsConfig()
        self.cp_config = cp_config or ChargePointConfig()
        self.faults = faults or Faults()
        self.case_timeout = case_timeout
        #: Set when the station went away and did not come back: the rest of the run cannot
        #: be read as evidence about it, so the remaining cases are errors, not skips, and
        #: the run reports it rather than looking green.
        self.station_lost = False
        self.restore_failures: list[str] = []
        #: Cases whose authorization question was answered from the connection's last
        #: AuthorizeRequest because the rig does not report the station's own state.
        self.authorization_fallback_cases: list[str] = []
        #: True when the timeout came from an explicit choice rather than the default: a cap
        #: the operator asked for is a cap, even for a case that declares a longer one.
        self.case_timeout_explicit = case_timeout_explicit
        self.verbose = verbose
        self.on_case = on_case
        self.shuffle_seed = shuffle_seed
        #: Which edition of the 2.0.1 Part 6 document this run tests against. The 2.1
        #: runner names its own document and keeps the default; the class attribute is
        #: the Edition 3 string, so an unparameterised 2.0.1 runner still says 3.
        self.part6_edition = int(part6_edition)
        if self.ocpp_version == OCPP_VERSION:
            from .coverage import document as part6_document

            self.part6_document = part6_document(self.part6_edition)
        self.schemas = SchemaStore(self.schema_directory)

    async def run(self, cases: list[Case]) -> SuiteResult:
        started_at = _now()
        started = time.perf_counter()
        results: list[CaseResult] = []
        for case in cases:
            result = await self.run_case(case)
            results.append(result)
            if self.on_case:
                self.on_case(result)
        return SuiteResult(
            cases=results,
            started_at=started_at,
            finished_at=_now(),
            duration_s=time.perf_counter() - started,
            target=f"mock CSMS + in-process reference charge point ({self.cp_config.identity})",
            faults=self.faults.enabled(),
            case_timeout_s=self.case_timeout,
            mode="simulated",
            concurrency=1,
            coverage=self._coverage(),
            ocpp_version=self.ocpp_version,
            part6_document=self.part6_document,
            part6_edition=self.part6_edition if self.ocpp_version == OCPP_VERSION else None,
            shuffle_seed=self.shuffle_seed,
        )

    async def run_parallel(self, cases: list[Case], concurrency: int = 8) -> SuiteResult:
        """Run cases concurrently, each with its own mock CSMS and charge point.

        Cases are already isolated from each other, so the only shared thing is
        the event loop. Results are returned in registry order, not completion
        order, so the report reads the same as a sequential run.
        """
        started_at = _now()
        started = time.perf_counter()
        semaphore = asyncio.Semaphore(max(1, concurrency))

        async def one(case: Case) -> CaseResult:
            async with semaphore:
                result = await self.run_case(case)
            if self.on_case:
                self.on_case(result)
            return result

        results = list(await asyncio.gather(*(one(case) for case in cases)))
        return SuiteResult(
            cases=results,
            started_at=started_at,
            finished_at=_now(),
            duration_s=time.perf_counter() - started,
            target=f"mock CSMS + in-process reference charge point ({self.cp_config.identity})",
            faults=self.faults.enabled(),
            case_timeout_s=self.case_timeout,
            mode="simulated",
            concurrency=max(1, concurrency),
            coverage=self._coverage(),
            ocpp_version=self.ocpp_version,
            part6_document=self.part6_document,
            part6_edition=self.part6_edition if self.ocpp_version == OCPP_VERSION else None,
            shuffle_seed=self.shuffle_seed,
        )

    def _edition4_skip(self, case: Case) -> str | None:
        """The reason this case is skipped under Edition 4, or None when it runs.

        A case whose Edition 4 assertion is not written still checks Edition 3 text.
        Reporting it as a pass under Edition 4 would claim a check the suite did not
        make, so it is skipped with the reason, and the CI gate keeps the list honest.
        """
        if self.ocpp_version != OCPP_VERSION or self.part6_edition < 4:
            return None
        return part6_editions.edition4_skip_reason(case.id)

    async def run_external(
        self,
        cases: list[Case],
        url: str,
        *,
        connect_timeout: float = 120.0,
        on_case=None,
        actions_url: str | None = None,
        clear_auth_cache: bool = False,
    ) -> SuiteResult:
        """Run cases against a charge point that dials in to the mock CSMS."""
        parsed = urlsplit(url)
        # A wss:// URL is how a rig asks for the TLS dial path: the station dials in over TLS
        # and the cases that assert TLS session properties (A_04, A_22) have a session to
        # read. Without it the listener is plain ws and those cases can never pass externally.
        scheme = parsed.scheme or "ws"
        if scheme not in ("ws", "wss"):
            raise RuntimeError(f"external mode takes a ws:// or wss:// URL, got {url!r}")
        tls_options = tls.ServerOptions() if scheme == "wss" else None
        host = parsed.hostname or "127.0.0.1"
        # The port is the one in the URL the station was given, so it is the user's choice and
        # not the harness's: an external charge point dials the address it was configured
        # with, and a suite cannot move it. 9000 is only the default for a URL that names no
        # port, and the caller who leaves it out is asking for that default.
        port = parsed.port or 9000
        identity = parsed.path.strip("/") or self.cp_config.identity
        # The runner's own CSMS class, not the 2.0.1 one: the subprotocol follows the
        # config today, and a 2.1 run whose handlers live on MockCSMS21 must not be
        # served by a 2.0.1 server in external mode either.
        csms = self.csms_class(
            self.csms_config, host=host, port=port, tls_options=tls_options, faults=self.faults
        )
        await csms.start()
        started_at = _now()
        started = time.perf_counter()
        try:
            await csms.wait_for_cp(timeout=connect_timeout)
        except asyncio.TimeoutError:
            await csms.stop()
            raise RuntimeError(f"no charge point connected to {url} within {connect_timeout:.0f}s") from None
        rig = None
        if actions_url:
            from .actions import ActionClient

            rig = ActionClient(actions_url)
        cp = ExternalChargePoint(replace(self.cp_config, identity=identity), csms, actions=rig)
        # The station's own event log, for the checks that read what it recorded: a CSMS cannot
        # see it, and the rig is the only way to ask for it.
        await cp.start_event_mirror()
        # Off unless the run asked: clearing a station's authorization changes the station.
        cp.clear_auth_cache = clear_auth_cache
        # The socket opens before the station has booted. Give the station its boot
        # before any case drives it: a TriggerMessage sent into a station that is still
        # booting makes some stacks boot twice, and one of them (EVerest 2025.10.0 /
        # libocpp) exits on the second boot.
        try:
            await cp.await_connection_boot(20.0)
        except Exception:
            pass
        # What the station's local authorization list looked like before any case ran. OCPP has
        # no message that reads the entries, so this version is all a restore can start from.
        try:
            await cp.snapshot_local_list_version()
        except Exception as exc:
            cp.errors.append(f"could not read the station's local list version at the start: {exc}")
        results: list[CaseResult] = []
        try:
            # With an action API the rig can do what the suite cannot: a case that needs a
            # cable plugged, a card presented or a power cycle runs instead of skipping.
            has_rig = getattr(cp, "actions", None) is not None
            for case in cases:
                # The CSMS's scripted answers are global: take them as this case found them, so
                # the restore after it puts them back rather than leaving its story in place.
                cp.remember_defaults()
                edition_skip = self._edition4_skip(case)
                if edition_skip is not None:
                    result = CaseResult(
                        case=case, status="skip", duration_s=0.0, checks=[], error=edition_skip
                    )
                elif case.needs_physical_action and not has_rig:
                    result = CaseResult(
                        case=case,
                        status="skip",
                        duration_s=0.0,
                        checks=[],
                        error="needs a physical action at the charge point; not run in external mode",
                    )
                elif case.needs_cold_boot and not has_rig:
                    result = CaseResult(
                        case=case,
                        status="skip",
                        duration_s=0.0,
                        checks=[],
                        error="needs a cold boot (power cycle) of the charge point; not run in external mode",
                    )
                elif case.needs_tls_listener:
                    result = CaseResult(
                        case=case,
                        status="skip",
                        duration_s=0.0,
                        checks=[],
                        error=(
                            "needs the suite to present its own TLS listener (a certificate the station "
                            "does not trust, or a TLS version it must refuse) and to watch the station "
                            "refuse it; the station in external mode is already connected to this run's "
                            "endpoint"
                        ),
                    )
                elif case.needs_controlled_boot and not has_rig:
                    result = CaseResult(
                        case=case,
                        status="skip",
                        duration_s=0.0,
                        checks=[],
                        error=(
                            "asserts on the CSMS's answer to a boot the suite triggers, and this station "
                            "booted before the case started; not run in external mode, and this run has "
                            "no action API to power-cycle the station"
                        ),
                    )
                else:
                    if self.station_lost:
                        # Already written off: waiting 90 seconds per remaining case would turn
                        # a dead station into a two-hour run.
                        result = CaseResult(case=case, status="error", duration_s=0.0, checks=[],
                                            error=_STATION_LOST)
                        results.append(result)
                        if on_case:
                            on_case(result)
                        continue
                    if _station_gone(csms):
                        # A Reset, a reboot or a crash: the station is not there any more.
                        # Wait for it to come back and register, the way a lab waits for the
                        # unit to finish rebooting, instead of driving a dead connection.
                        if not await self._await_station_return(csms, cp, 90.0):
                            # Not a skip. A skip says this case does not apply; this says the
                            # station stopped existing, and a run that carries on marking cases
                            # skipped ends green over a station that was not there.
                            self.station_lost = True
                            result = CaseResult(case=case, status="error", duration_s=0.0,
                                                checks=[], error=_STATION_LOST)
                            results.append(result)
                            if on_case:
                                on_case(result)
                            continue
                    fallbacks_before = getattr(cp, "authorization_fallbacks", 0)
                    result = await self._run_case_on_session(case, csms, cp)
                    if getattr(cp, "authorization_fallbacks", 0) > fallbacks_before:
                        # This case decided whether the connector was authorised on the
                        # connection's last AuthorizeRequest instead of on the station's own
                        # state, because the rig does not report that state. Named per case so
                        # the run can say which verdicts were reached on the weaker reading.
                        self.authorization_fallback_cases.append(case.id)
                    if _station_gone(csms):
                        # A case can be the thing that takes the station away: a Reset, a
                        # reboot, a dropped socket. Wait for it to come back here, so the
                        # next case does not open on a dead connection.
                        await self._await_station_return(csms, cp, 90.0)
                results.append(result)
                if on_case:
                    on_case(result)
        finally:
            await cp.close()
            await csms.stop()
        return SuiteResult(
            cases=results,
            started_at=started_at,
            finished_at=_now(),
            duration_s=time.perf_counter() - started,
            target=f"external charge point at {url} (identity {identity})",
            faults=[],
            case_timeout_s=self.case_timeout,
            mode="external",
            station_lost=self.station_lost,
            restore_failures=list(self.restore_failures),
            authorization_fallbacks=list(self.authorization_fallback_cases),
            coverage=self._coverage(),
            ocpp_version=self.ocpp_version,
            part6_document=self.part6_document,
            part6_edition=self.part6_edition if self.ocpp_version == OCPP_VERSION else None,
        )

    async def _restore_station(self, cp) -> list[str]:
        """Put the station back between cases, and say what would not go back.

        Every step is best effort, because a station that refuses a restore is a finding
        about the station rather than a failed case. What is not allowed is forgetting that
        it happened: the failures come back to the caller, which records them on the run so
        it can report them and exit non-zero. A restore that raised on every case and was
        collected into a per-case list nobody reads is how the declared connector status was
        dead for a whole round while the report looked like a normal run.
        """
        steps = [
            ("device model", cp.restore_configuration),
            ("display messages", cp.restore_display_messages),
            ("variable monitors", cp.restore_variable_monitors),
            ("reservations", cp.restore_reservations),
            ("certificates", cp.restore_certificates),
            ("local authorization list", cp.restore_local_list),
            ("charging profiles", cp.restore_charging_profiles),
            ("transactions", cp.restore_transactions),
            ("connector locks", cp.restore_locks),
            ("registration", cp.restore_registration),
            ("network profile", cp.restore_network_profile),
            ("connector reset", cp.reset_connectors),
            ("connectors", cp.restore_connectors),
        ]
        failures: list[str] = []
        for name, step in steps:
            before = len(getattr(cp, "errors", []) or [])
            try:
                await step()
            except Exception as exc:  # noqa: BLE001 - recorded, never raised out of the restore
                failures.append(f"could not restore {name}: {type(exc).__name__}: {exc}")
                continue
            # A step that does not raise can still have failed: ClearCache answered Rejected
            # is a refusal, not a success, and it was called a success because the answer was
            # never read. Whatever a step noted while it ran is a failure of the restore.
            for noted in (getattr(cp, "errors", []) or [])[before:]:
                failures.append(f"restore step {name}: {noted}")
        return failures

    async def _await_station_return(self, csms: MockCSMS, cp, wait_s: float = 90.0) -> bool:
        """Wait for a station that went away to reconnect and register again."""
        before = csms.connection_count
        try:
            await csms.wait_for_cp(wait_s, after=before)
        except asyncio.TimeoutError:
            return False
        # A station that rebooted sends its boot on the new connection; one that only lost
        # the socket may not, and then the registration it already had still stands.
        await cp.await_connection_boot(30.0)
        return True

    async def _run_case_on_session(self, case: Case, csms: MockCSMS, cp) -> CaseResult:
        csms.reset_script()
        try:
            await cp.ensure_registered()
        except Exception:
            pass
        await asyncio.sleep(0.2)
        csms.reset_script()
        csms.trace.case_id = case.id
        frames_start = csms.trace.mark()
        if getattr(cp, "external", False):
            # The driver reads the case's own window for the frames it waits on, so it needs
            # the same mark the case's assertions use.
            cp.case_mark = frames_start
        started = time.perf_counter()
        status = "pass"
        error: str | None = None
        checks: list[Check] = []
        suite_errors: list[str] = []
        try:
            if case.configure is not None:
                # The case's configure hook sets the reference station's device model in
                # process. A station that is somebody else's has to be asked with
                # SetVariables, and may say no: that is a named skip, not a station failure.
                configured = case.configure(replace(self.cp_config))
                wanted = {
                    **{
                        key: value
                        for key, value in configured.variables.items()
                        if self.cp_config.variables.get(key) != value
                    },
                    **{
                        key: value
                        for key, value in configured.variable_instances.items()
                        if self.cp_config.variable_instances.get(key) != value
                    },
                }
                await cp.apply_case_configuration(wanted)
                # The connector status the case declared it needs, set before it runs rather
                # than inherited from whatever the previous case left behind.
                await _set_declared_connector_status(cp, case)
            if getattr(cp, "clear_auth_cache", False) and _needs_csms_authorization(case, self.cp_config):
                # A station that answers from its own cache never asks the CSMS, and the
                # case is written for the CSMS's answer. Only when the run asked for it.
                await cp.prepare_authorization()
            ctx = CaseContext(
                case, csms, cp, self.schemas, frames_start, csms.trace,
                part6_edition=self.part6_edition,
            )
            try:
                await asyncio.wait_for(case.run(ctx), self._case_timeout(case))
                self._check_payloads(case, ctx)
            finally:
                checks = ctx.checks
                suite_errors = ctx.suite_errors
                # A request the station sent that this CSMS refused is a fact about the case,
                # whatever the case's own checks concluded. Until it was recorded, a refusal
                # went back to the station's send and raised inside whatever task sent it, so
                # thirteen required messages were refused while the suite stayed green.
                injected = getattr(csms, "injected_refusals", set())
                for refusal in getattr(cp, "refusals", []) or []:
                    if refusal.get("unique_id") in injected:
                        # Answers a fault this suite injected to exercise the station's
                        # handling of a CALLERROR: the fault working, not a refusal.
                        continue
                    detail = (
                        f"the CSMS refused {refusal.get('action')} with "
                        f"{refusal.get('code')}: {refusal.get('description')}"
                    )
                    checks.append(
                        Check(name="the CSMS answers every request the station sends", ok=False, detail=detail)
                    )
                    # A refusal usually makes the station's own send raise, so the case ends as
                    # an error before its checks are read. The error has to name what was
                    # refused, or the report says only that something went wrong.
                    suite_errors.append(detail)
                    if status == "error" and error and detail not in error:
                        error = f"{error}; {detail}"
                # A case that makes the CSMS go away (an offline period, a reconnection)
                # closes the listener on purpose. In external mode the station is not the
                # suite's to restart, so the endpoint has to be listening again before the
                # next case, or every case after it talks to nothing.
                if getattr(cp, "external", False):
                    for listener in list(csms.listeners):
                        if listener.server is None and not listener.legacy:
                            try:
                                await csms.reopen_listener(listener)
                            except Exception:
                                pass
                    # One connection carries the run: the device-model values this case
                    # set, and the connector state it left, would otherwise be the next
                    # case's starting state. A restore step that raises is not collected
                    # quietly: the run reports it and exits non-zero, because a run whose
                    # restore is broken has been measuring the wrong starting state all along.
                    failures = await self._restore_station(cp)
                    self.restore_failures.extend(failures)
                    cp.errors.extend(failures)
                    # Cleared here, with the rest of the station's state, rather than at the
                    # start of the next case: a refusal belongs to the case that provoked it.
                    try:
                        cp.clear_refusals()
                    except Exception:
                        pass
        except _SetupFailed as exc:
            status = "error"
            error = str(exc)
        except asyncio.TimeoutError:
            status = "error"
            error = _budget_error(case, cp, self._case_timeout(case))
        except CaseSkipped as exc:
            # A precondition the run could not set up: not a pass and not a failure.
            status = "skip"
            error = str(exc)
        except (ActionUnavailable, ActionNotSupported) as exc:
            # The case asked for something a CSMS cannot do or see: that is a skip with a
            # reason, not a failure of the station. A rig that answers 501 for an action
            # is the same case: it cannot do it at all, which ACTION-API.md promises is a
            # skip. Reporting it as an error would blame the station for the rig.
            status = "skip"
            error = str(exc)
        except CaseAborted as exc:
            status = "fail"
            error = f"case could not complete: {exc}"
        except Exception as exc:  # pragma: no cover - defensive
            status = "error"
            error = f"{type(exc).__name__}: {exc}"
            if self.verbose:
                traceback.print_exc()
        duration = time.perf_counter() - started
        frames = csms.trace.since(frames_start)
        if status == "pass" and not await _station_still_there(cp, csms):
            status = "fail"
            error = ("the station stopped responding: it was not connected when the case ended, so "
                     "the checks this case made are a lower bound and not a pass")
        if status == "pass" and suite_errors:
            # A defect in this tool's own CSMS, not a finding about the station.
            status = "error"
            error = "the suite's own CSMS sent a message the schema does not allow: " + "; ".join(suite_errors[:3])
        if status == "pass" and any(not check.ok for check in checks):
            status = "fail"
        if status == "skip" and any(not check.ok for check in checks):
            # A skip says this case could not be run here; a failed check says it ran far enough
            # to find something wrong. Reporting the skip alone hides the finding - a station
            # would show green on a case whose assertions were red - and the reason for the skip
            # still belongs in the message, because it is why the rest was not checked.
            failed = [check.name for check in checks if not check.ok]
            status = "fail"
            error = (
                f"{len(failed)} check(s) failed before the case skipped for its own reason "
                f"({error}): {', '.join(failed[:3])}"
            )
        if status == "pass" and not [c for c in checks if not c.name.startswith("note: ")]:
            status = "error"
            error = "case recorded no checks"
        return CaseResult(
            case=case,
            status=status,
            duration_s=duration,
            checks=checks,
            error=error,
            frames=frames,
            cp_errors=list(getattr(cp, "errors", [])),
            cp_events=_station_events(cp),
        )

    def _check_payloads(self, case: Case, ctx: CaseContext) -> None:
        """Every message this case carried, against the document's schemas."""
        if not self.payload_sweep or case.skips_payload_check:
            return
        check_payloads(ctx, case.id.lower())

    def _case_timeout(self, case: Case) -> float:
        """The budget for one case.

        A case that watches real time for longer than the suite default brings its own
        timeout, so the default never cuts off a case that is doing its job. An explicit
        --case-timeout is different: the operator asked for a cap and gets exactly that,
        even when the case wanted longer and will therefore fail.
        """
        if self.case_timeout_explicit:
            return self.case_timeout
        if case.timeout is not None and case.timeout > self.case_timeout:
            return case.timeout
        return self.case_timeout

    async def run_case(self, case: Case) -> CaseResult:
        edition_skip = self._edition4_skip(case)
        if edition_skip is not None:
            return CaseResult(case=case, status="skip", duration_s=0.0, checks=[], error=edition_skip)
        csms = self.csms_class(self.csms_config, tls_options=case.csms_tls, faults=self.faults)
        await csms.start()
        started = time.perf_counter()
        status = "pass"
        error: str | None = None
        checks: list[Check] = []
        cp: ReferenceChargePoint | None = None
        frames: list[FrameRecord] = []
        suite_errors: list[str] = []
        duration = 0.0
        csms.trace.case_id = case.id
        frames_start = csms.trace.mark()
        try:
            overrides: dict = {}
            if case.prepare is not None:
                overrides = await case.prepare(csms) or {}
            base_config = replace(self.cp_config)
            config = case.configure(base_config) if case.configure else base_config
            url = overrides.pop("url", None) if overrides else None
            if overrides:
                config = replace(config, **overrides)
            cp = self.cp_class(config, self.faults)
            url = url or csms.url_for(config.identity)
            try:
                await cp.connect(url)
                await csms.wait_for_cp(timeout=10.0)
            except Exception as exc:  # noqa: BLE001 - a station that cannot connect is a result, not a crash
                status = "error"
                error = f"the charge point could not establish the connection: {type(exc).__name__}: {exc}"
                raise _SetupFailed(error) from exc
            if getattr(cp, "external", False) and case.configure is not None:
                # A case's configure hook sets the reference station's device model in
                # process. A station that is somebody else's has to be asked, and may say
                # no: that is a named skip, not a failure of the station.
                wanted = {
                    **{
                        key: value
                        for key, value in config.variables.items()
                        if self.cp_config.variables.get(key) != value
                    },
                    **{
                        key: value
                        for key, value in config.variable_instances.items()
                        if self.cp_config.variable_instances.get(key) != value
                    },
                }
                await cp.apply_case_configuration(wanted)
                # The connector status the case declared it needs, set before it runs rather
                # than inherited from whatever the previous case left behind.
                await _set_declared_connector_status(cp, case)
            ctx = CaseContext(
                case, csms, cp, self.schemas, frames_start, csms.trace,
                part6_edition=self.part6_edition,
            )
            try:
                await asyncio.wait_for(case.run(ctx), self._case_timeout(case))
                # A case that raised is already a failure or a skip, and a verdict over a
                # window that stopped halfway is not one a reader can use.
                self._check_payloads(case, ctx)
            finally:
                checks = ctx.checks
                suite_errors = ctx.suite_errors
        except _SetupFailed as exc:
            status = "error"
            error = str(exc)
        except asyncio.TimeoutError:
            status = "error"
            error = _budget_error(case, cp, self._case_timeout(case))
        except CaseSkipped as exc:
            # A precondition the run could not set up: not a pass and not a failure. The
            # external path has always read it this way; a case whose precondition depends
            # on what the station implements needs the same answer against our own station.
            status = "skip"
            error = str(exc)
        except CaseAborted as exc:
            status = "fail"
            error = f"case could not complete: {exc}"
        except (ActionUnavailable, ActionNotSupported) as exc:
            # Same rule as the external path: something a CSMS cannot do or see, or an
            # action the rig answers 501 for, is a skip with a reason.
            status = "skip"
            error = str(exc)
        except Exception as exc:  # pragma: no cover - defensive
            status = "error"
            error = f"{type(exc).__name__}: {exc}"
            if self.verbose:
                traceback.print_exc()
        finally:
            duration = time.perf_counter() - started
            frames = csms.trace.since(frames_start)
            if cp is not None:
                injected = getattr(csms, "injected_refusals", set())
                for refusal in getattr(cp, "refusals", []) or []:
                    if refusal.get("unique_id") in injected:
                        # Answers a fault this suite injected to exercise the station's
                        # handling of a CALLERROR: the fault working, not a refusal.
                        continue
                    detail = (
                        f"the CSMS refused {refusal.get('action')} with "
                        f"{refusal.get('code')}: {refusal.get('description')}"
                    )
                    checks.append(
                        Check(name="the CSMS answers every request the station sends", ok=False, detail=detail)
                    )
                    if status == "error" and error and detail not in error:
                        error = f"{error}; {detail}"
                if status == "pass" and not await _station_still_there(cp, csms):
                    status = "fail"
                    error = ("the station stopped responding: it was not connected when the case "
                             "ended, so the checks this case made are a lower bound and not a pass")
                await cp.close()
            await csms.stop()

        if status == "pass" and suite_errors:
            # The suite's own CSMS sent a message its own schema does not allow: that is a
            # defect in this tool, and calling it a failed case would blame the station.
            status = "error"
            error = "the suite's own CSMS sent a message the schema does not allow: " + "; ".join(suite_errors[:3])
        if status == "pass" and any(not check.ok for check in checks):
            status = "fail"
        if status == "skip" and any(not check.ok for check in checks):
            # A skip says this case could not be run here; a failed check says it ran far enough
            # to find something wrong. Reporting the skip alone hides the finding - a station
            # would show green on a case whose assertions were red - and the reason for the skip
            # still belongs in the message, because it is why the rest was not checked.
            failed = [check.name for check in checks if not check.ok]
            status = "fail"
            error = (
                f"{len(failed)} check(s) failed before the case skipped for its own reason "
                f"({error}): {', '.join(failed[:3])}"
            )
        if status == "pass" and not [c for c in checks if not c.name.startswith("note: ")]:
            status = "error"
            error = "case recorded no checks"
        return CaseResult(
            case=case,
            status=status,
            duration_s=duration,
            checks=checks,
            error=error,
            frames=frames,
            cp_errors=list(getattr(cp, "errors", []) if cp else []),
            cp_events=list(getattr(cp, "events", []) if cp else []),
        )
