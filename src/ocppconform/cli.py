"""Command line interface: run the suite, list cases, drive a fault matrix."""

from __future__ import annotations

import argparse
import asyncio
import errno
import hashlib
import json
import sys
import time
from dataclasses import asdict
from pathlib import Path

from . import OCPP_VERSION, __version__
from . import ci as ci_mod
from . import config as config_mod
from . import coverage as coverage_mod
from . import pics as pics_mod
from . import pics_form
from . import coverage16
from . import runner16
from .case import Case

#: The case registries this suite carries. The version line and every --protocol
#: option take their choices from here, so the two cannot disagree.
PROTOCOL_CHOICES = ("2.0.1", "2.1", "1.6")
from .cases import all_cases, find
from .cp import ChargePointConfig, ReferenceChargePoint
from .csms import CsmsConfig, MockCSMS
from .faults import CATALOGUE, PROTOCOLS, build, names as fault_names
from .report import (
    red_by_obligation,
    render_fault_matrix_html,
    render_fault_matrix_markdown,
    render_html,
    render_markdown,
    write_html,
    write_json,
    write_markdown,
)
from .runner import CaseResult, SuiteResult, SuiteRunner


def _shuffle_seed(value) -> int | None:
    """The seed a shuffled run uses: the one asked for, or a fresh one, recorded either way."""
    if value is None:
        return None
    if str(value).strip().isdigit():
        return int(str(value).strip())
    import random

    return random.randrange(1, 2**31 - 1)


async def _run16_cases(
    cases, case_timeout: float, on_case=None, faults=None, shuffle_seed=None, files_host: str = "127.0.0.1"
):
    """Run the 1.6 registry and wrap the results in the same report structure."""
    from datetime import datetime, timezone

    from . import OCPP_VERSION, __version__

    started_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    started = time.perf_counter()
    results = await runner16.run16(
        cases, case_timeout=case_timeout, on_case=on_case, faults=faults, files_host=files_host
    )
    finished_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    implemented = [case.id for case in runner16.register_all()]
    return SuiteResult(
        cases=results,
        started_at=started_at,
        finished_at=finished_at,
        duration_s=time.perf_counter() - started,
        target="mock CSMS 1.6J + in-process reference charge point",
        faults=[],
        case_timeout_s=case_timeout,
        mode="simulated",
        coverage=coverage16.build(implemented),
        ocpp_version="1.6",
        part6_document=coverage16.DOCUMENT,
        shuffle_seed=shuffle_seed,
    )


def _apply_pics(cases, path: str | None, policy: str, protocol: str = "2.0.1"):
    """Scope the registry to a capability declaration, reporting what it leaves out.

    Returns the selected cases, the cases the declaration left out (as report rows),
    and a description of the declaration so an archived run says what scoped it.
    """
    if not path:
        return cases, [], None
    if str(path).lower().endswith((".xlsx", ".xlsm")):
        return _apply_pics_form(cases, path, policy)
    declaration = pics_mod.load(path)
    selection = pics_mod.select(cases, declaration, protocol)
    by_id = {case.id: case for case in cases}
    not_run = []
    for case_id, reason in selection.untestable:
        case = by_id.get(case_id)
        not_run.append(
            {
                "id": case_id,
                "block": case.block if case else "",
                "title": case.title if case else "",
                "needs": reason[len("needs "):] if reason.startswith("needs ") else "",
                "reason": reason,
                "outcome": policy,
            }
        )
    if not_run:
        print(f"left out by the declaration in {path}: {len(not_run)} case(s), policy {policy}")
        for row in not_run:
            print(f"  {row['id']:14s} {row['reason']}")
    if policy == "fail" and not_run:
        raise SystemExit(2)
    described = {
        "path": str(declaration.path),
        "sha256": hashlib.sha256(declaration.path.read_bytes()).hexdigest() if declaration.path else "",
        "vendor": declaration.vendor,
        "model": declaration.model,
        "capabilities": {name: declaration.declares(name) for name in pics_mod.FEATURES},
        "profiles": {name: declaration.claims(name) for name in pics_mod.PROFILES},
        "policy": policy,
    }
    if policy == "skip":
        return selection.selected, not_run, described
    return selection.selected, not_run, described


def _report_restore_failures(result) -> int:
    """Say which restore steps failed, and return the exit code that goes with it.

    A restore that raised means the cases after it started from a state the suite did not
    put back. That is not a station finding and not a normal run: it is the tool failing to
    measure, so it is said out loud and the run exits 4. A clean run prints nothing and
    returns 0, which is what the test beside this one pins.
    """
    failures = list(getattr(result, "restore_failures", None) or [])
    if not failures:
        return 0
    print("")
    print(f"restore: {len(failures)} restore step(s) failed during this run, so the "
          "cases after them were measured from a state the suite did not put back:")
    for line in failures[:10]:
        print(f"  {line}")
    if len(failures) > 10:
        print(f"  ... and {len(failures) - 10} more")
    return 4


def _trust_exit(result, exit_code: int, fail_on: str) -> tuple[int, list[str]]:
    """The exit code once the trust axis has had its say, plus the reasons it fired.

    A run that is not evidence about the station - a station lost mid-run, or a restore step
    that raised - keeps a non-zero status even under --fail-on none. That flag is about which
    case findings gate a pipeline; it is not permission for a lost station or a broken restore
    to leave as success. A run with nothing wrong is left to fail_on: none zeroes it, anything
    else keeps the code the cases earned.
    """
    untrusted = list(getattr(result, "untrusted_reasons", []))
    if untrusted:
        return (exit_code or EXIT_UNTRUSTED), untrusted
    if getattr(result, "verdict", "") == "no-result":
        # Nothing ran, so nothing passed: a run whose every case skipped kept exit 0 and printed
        # "green" here, which is the one verdict a conformance run must never print over zero
        # executed cases. It exits 3, the code the run command already uses for that.
        return EXIT_NO_RESULT, ["no case ran, so nothing was tested"]
    return (0 if fail_on == "none" else exit_code), []


def _report_authorization_fallbacks(result) -> None:
    """Say which cases decided an authorization question from the connection, not the station.

    A rig that does not report the connector's authorization state leaves the reusable
    EnergyTransferStarted state unable to see the one fact it is about, so those cases skip. The
    connection-wide reading it used to fall back on was the defect that hid TC_F_09_CS for a
    whole round; a skip is the honest answer, and this line says which cases it cost and what a
    rig has to add to stop costing them.
    """
    cases = list(getattr(result, "authorization_fallbacks", None) or [])
    if not cases:
        return
    print("")
    print(
        f"authorization: {len(cases)} case(s) skipped because the rig does not report the "
        "station's own authorization state (GET /state -> authorizations), which is the one fact "
        "those cases need to know before they can present a token:"
    )
    print(f"  {', '.join(cases[:20])}" + (f" ... and {len(cases) - 20} more" if len(cases) > 20 else ""))


def _coverage_gap(result) -> list[str]:
    """Charge-point cases of the document this run used that the suite does not implement."""
    coverage = result.coverage or {}
    rows = coverage.get("cases") or []
    return [row.get("id", "") for row in rows if row.get("status") == "not_implemented"]


def _parse_formats(value: str) -> list[str]:
    formats = [part.strip().lower() for part in value.split(",") if part.strip()]
    unknown = [f for f in formats if f not in ("json", "md", "markdown", "html")]
    if unknown:
        raise SystemExit(f"unknown report format(s): {', '.join(unknown)}")
    return ["md" if f == "markdown" else f for f in formats]


def _print_case(result: CaseResult) -> None:
    label = {"pass": "PASS", "fail": "FAIL", "error": "ERROR", "skip": "SKIP"}[result.status]
    checks = f"{sum(1 for c in result.checks if c.ok)}/{len(result.checks)}"
    print(f"{label:5s} {result.case.id:12s} {checks:>5s} checks  {result.case.title}")
    for check in result.failed_checks:
        detail = f" - {check.detail}" if check.detail else ""
        print(f"        failed: {check.name}{detail}")
    if result.error:
        print(f"        error: {result.error}")


def _write_reports(result: SuiteResult, out_dir: Path, formats: list[str], stem: str) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    if "json" in formats:
        written.append(write_json(result, out_dir / f"{stem}.json"))
    if "md" in formats:
        written.append(write_markdown(result, out_dir / f"{stem}.md"))
    if "html" in formats:
        written.append(write_html(result, out_dir / f"{stem}.html"))
    return written


def _firmware_image(path: str) -> dict | None:
    """The image the run installed, as a name and a hash, or None when the run was not given one."""
    if not path:
        return None
    image = Path(path)
    data = image.read_bytes()
    return {"name": image.name, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}


def _sign_reports(result: SuiteResult, out_dir: Path, stem: str, key_path: str) -> Path | None:
    """Sign the report when the run was given a key, and say which key did it."""
    if not key_path:
        return None
    from . import signoff

    seed_hex = Path(key_path).read_text(encoding="utf-8").strip()
    tool = {"name": "ocppconform", "version": __version__}
    run = {
        "started_at": result.started_at,
        "finished_at": result.finished_at,
        "target": result.target,
        "mode": result.mode,
        "ocpp_version": result.ocpp_version,
    }
    return signoff.sign_run(out_dir, stem, seed_hex, tool, run)


# --------------------------------------------------------------------- run
#: Exit codes: 0 passed, 1 failed, 2 refused (nothing was run on purpose), 3 no result,
#: 4 the run is not evidence about the station (station lost, or a restore that raised).
EXIT_NO_RESULT = 3
#: The run finished but is not evidence about the station (station lost, or a restore failed).
EXIT_UNTRUSTED = 4


def _exit_for(result) -> int:
    """The exit code a finished run deserves, with "nothing ran" kept apart from "passed".

    An untrusted run (station lost, or a restore that raised) is not a pass either, so it
    exits non-zero here as well as printing the reason.
    """
    if result.verdict == "no-result":
        return EXIT_NO_RESULT
    if result.verdict == "untrusted":
        return EXIT_UNTRUSTED
    return 0 if result.verdict == "pass" else 1


def _cases_for(protocol: str, wanted: list[str] | None, part6_edition: int = 3) -> list:
    """The cases of one protocol and Part 6 edition, optionally narrowed by id or prefix.

    A 2.0.1 run executes the case list of the edition it targets, not the suite's whole
    registry: the Edition 3 list and the Edition 4 list differ by one case either way
    (``TC_B_08_CS`` is retired in Edition 4, ``TC_N_63_CS`` is not carried here), and a
    run that reported on cases its target document does not contain would be measuring
    the wrong document.
    """
    if protocol == "2.1":
        from . import runner21

        registry = runner21.register_all()
    elif protocol == "1.6":
        # The 1.6 cases own faults the other protocols do not have, and a fault can only be
        # enabled once its case module has been imported.
        from . import cases16  # noqa: F401 - importing registers the cases and their faults

        registry = all_cases()
    else:
        wanted_ids = coverage_mod.edition_ids(part6_edition)
        registry = [case for case in all_cases() if case.id in wanted_ids]
    if not wanted:
        return registry
    chosen = [case for case in registry if case.id in wanted or any(case.id.startswith(w) for w in wanted)]
    return chosen


def _other_edition_hint(edition: int, wanted: list[str]) -> str:
    """Where a case that the target edition does not list can be found, if it is registered."""
    known = {case.id: case for case in all_cases()}
    elsewhere = [case_id for case_id in wanted if case_id in known]
    if not elsewhere:
        return ""
    other = 4 if edition == 3 else 3
    found = [case_id for case_id in elsewhere if case_id in coverage_mod.edition_ids(other)]
    if not found:
        return ""
    verb = "is" if len(found) == 1 else "are"
    return (
        f" {', '.join(found)} {verb} in the Part 6 Edition {other} list; "
        f"pass --part6-edition {other} to run {'it' if len(found) == 1 else 'them'}."
    )


def _note_files_host(host: str) -> None:
    """Say once, out loud, when this run's file server is reachable from the network.

    A file server on a LAN address is a port other machines can open. That is the point when
    a real charger has to fetch a firmware image, and it must never happen by accident: the
    default keeps it on 127.0.0.1, and a run that moves it says so once.
    """
    if host in ("127.0.0.1", "localhost", "::1"):
        return
    print(
        f"files: the file server listens on {host}, not loopback, so anything that can reach "
        "this machine on the network can fetch the files this run registered (the default "
        "keeps it on 127.0.0.1)"
    )


def _refuse_files_host_where_it_does_nothing(host: str | None, protocol: str) -> int | None:
    """A setting that is accepted and then ignored is worse than one that is refused.

    Only the 1.6 cases serve files: the firmware image a station fetches and the log it
    uploads. The 2.0.1 and 2.1 runs start no file server, so a file-server address there would
    do nothing at all. The address is read after the configuration file is merged, so the same
    rule holds whether it came from the flag or from run.files_host.
    """
    if not host or host in ("127.0.0.1", "localhost") or protocol == "1.6":
        return None
    print(
        f"error: the file server address ({host}) only applies to the 1.6 cases, and this run "
        f"is {protocol}: the 2.0.1 and 2.1 runs serve no files for a station to fetch or "
        "upload. Nothing was run.",
        file=sys.stderr,
    )
    return 2


async def _cmd_run(args: argparse.Namespace) -> int:
    protocol = getattr(args, "protocol", "2.0.1")
    faults = build(args.fault)
    cfg = config_mod.set_active(
        config_mod.load(
            getattr(args, "config", None),
            overrides={
                "run.part6_edition": getattr(args, "part6_edition", None),
                "run.out": args.out,
                "run.formats": args.format,
                "run.case_timeout": args.case_timeout,
                "run.concurrency": args.concurrency,
                "run.name": args.name,
                "run.external_url": getattr(args, "external", None),
                "run.external_wait": getattr(args, "wait", None),
                "run.files_host": getattr(args, "files_host", None),
            },
        )
    )
    files_host = cfg.get("run", "files_host") or "127.0.0.1"
    refused = _refuse_files_host_where_it_does_nothing(files_host, protocol)
    if refused is not None:
        return refused
    _note_files_host(files_host)
    edition = cfg.get("run", "part6_edition")
    if edition not in coverage_mod.EDITIONS:
        print(
            f"error: run.part6_edition = {edition!r} is not an edition this suite can run "
            f"(known: {', '.join(str(value) for value in coverage_mod.EDITIONS)}). Nothing was run.",
            file=sys.stderr,
        )
        return 2
    cases = _cases_for(protocol, args.case, edition)
    if protocol == "2.0.1" and args.case and not cases:
        print(
            f"error: no case of the Part 6 Edition {edition} list matches "
            f"{', '.join(args.case)}. Nothing was run."
            + _other_edition_hint(edition, args.case),
            file=sys.stderr,
        )
        return 2
    print(config_mod.header(cfg))
    cases, not_run, declaration = _apply_pics(
        cases,
        getattr(args, "pics", None) or cfg.get("pics", "path"),
        cfg.get("pics", "untestable_policy"),
        protocol,
    )
    shuffle_seed = _shuffle_seed(getattr(args, "shuffle", None))
    if shuffle_seed is not None:
        import random as _random

        _random.Random(shuffle_seed).shuffle(cases)
    if protocol == "2.1":
        from . import runner21

        runner = runner21.SuiteRunner21(
            cp_config=runner21.station_config(cfg),
            csms_config=runner21.csms_config(cfg),
            shuffle_seed=shuffle_seed,
            faults=faults,
            case_timeout=cfg.get("run", "case_timeout"),
            case_timeout_explicit=getattr(args, "case_timeout", None) is not None,
            verbose=args.verbose,
            on_case=None if args.quiet else _print_case,
        )
    else:
        runner = SuiteRunner(
            csms_config=cfg.csms_config(),
            cp_config=cfg.cp_config(),
            shuffle_seed=shuffle_seed,
            faults=faults,
            case_timeout=cfg.get("run", "case_timeout"),
            case_timeout_explicit=getattr(args, "case_timeout", None) is not None,
            verbose=args.verbose,
            on_case=None if args.quiet else _print_case,
            part6_edition=edition,
        )
    if protocol == "1.6":
        cases16 = runner16.find16(args.case or None)
        if shuffle_seed is not None:
            import random as _random

            _random.Random(shuffle_seed).shuffle(cases16)
        external_url_16 = cfg.get("run", "external_url")
        if external_url_16:
            # A 1.6 station that dials in: the suite is the CSMS, and the driver answers from
            # the rig and the frames it saw. A case that needs the reference station's own
            # state is reported as skipped with the reason, never as passed.
            result = await runner16.run_external16(
                cases16, external_url_16,
                connect_timeout=cfg.get("run", "external_wait"),
                case_timeout=cfg.get("run", "case_timeout"),
                actions_url=getattr(args, "actions", None) or cfg.get("run", "actions_url"),
                on_case=None if args.quiet else _print_case,
                files_host=files_host,
            )
        else:
            result = await _run16_cases(cases16, cfg.get("run", "case_timeout"),
                                        on_case=None if args.quiet else _print_case, faults=faults,
                                        shuffle_seed=shuffle_seed, files_host=files_host)
        summary = result.summary
        print(f"\nmode: {result.mode} ({result.target})")
        print(f"{summary['passed']}/{summary['total']} cases passed, "
              f"{summary['checks'] - summary['checks_failed']}/{summary['checks']} assertions held "
              f"({result.duration_s:.1f}s)")
        written = _write_reports(result, Path(cfg.get("run", "out")),
                                 _parse_formats(",".join(cfg.get("run", "formats"))), cfg.get("run", "name"))
        for path in written:
            print(f"report: {path}")
        if args.json:
            print(json.dumps(result.to_dict(), indent=2))
        return _exit_for(result)
    external_url = cfg.get("run", "external_url")
    if external_url:
        result = await runner.run_external(
            cases, external_url, connect_timeout=cfg.get("run", "external_wait"),
            actions_url=getattr(args, "actions", None) or cfg.get("run", "actions_url"),
            clear_auth_cache=(
                getattr(args, "clear_auth_cache", None)
                if getattr(args, "clear_auth_cache", None) is not None
                else cfg.get("run", "clear_auth_cache")
            ),
            on_case=None if args.quiet else _print_case,
        )
    else:
        concurrency = cfg.get("run", "concurrency")
        if concurrency > 1:
            result = await runner.run_parallel(cases, concurrency)
        else:
            result = await runner.run(cases)
    result.declaration = declaration
    result.firmware_image = _firmware_image(
        getattr(args, "firmware_image", None) or cfg.get("run", "firmware_image")
    )
    result.not_run = not_run
    summary = result.summary
    print(f"\nmode: {result.mode} ({result.target})")
    print(
        f"{summary['passed']}/{summary['total'] - summary.get('skipped', 0)} cases passed"
        f"{', ' + str(summary['skipped']) + ' skipped' if summary.get('skipped') else ''}, "
        f"{summary['checks'] - summary['checks_failed']}/{summary['checks']} assertions held "
        f"({result.duration_s:.1f}s)"
    )
    if faults.enabled():
        print(f"faults: {', '.join(faults.enabled())}")
    obligation_line = red_by_obligation(result)
    if obligation_line:
        print(obligation_line)
    written = _write_reports(
        result,
        Path(cfg.get("run", "out")),
        _parse_formats(",".join(cfg.get("run", "formats"))),
        cfg.get("run", "name"),
    )
    signed = _sign_reports(
        result,
        Path(cfg.get("run", "out")),
        cfg.get("run", "name"),
        getattr(args, "sign_key", None) or cfg.get("run", "signing_key"),
    )
    for path in written:
        print(f"report: {path}")
    if signed is not None:
        print(f"signed: {signed} (Ed25519: it proves the report is unchanged, not that it certifies)")
    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
    return _exit_for(result)


# ------------------------------------------------------------------- list
async def _cmd_ci(args: argparse.Namespace) -> int:
    """One command for a pipeline: run, write JUnit and JSON, exit non-zero on red."""
    cfg = config_mod.set_active(
        config_mod.load(
            args.config,
            overrides={
                "run.part6_edition": getattr(args, "part6_edition", None),
                "run.out": args.out,
                "run.case_timeout": args.case_timeout,
                "run.concurrency": args.concurrency,
                # A pipeline that points the run at a station has to reach that station: without
                # these two the config's run.external_url was loaded and then never read, and the
                # job went green off the reference simulator without touching the real one.
                "run.external_url": getattr(args, "external", None),
                "run.external_wait": getattr(args, "wait", None),
                "run.files_host": getattr(args, "files_host", None),
            },
        )
    )
    protocol = getattr(args, "protocol", "2.0.1")
    edition = cfg.get("run", "part6_edition")
    if edition not in coverage_mod.EDITIONS:
        print(
            f"error: run.part6_edition = {edition!r} is not an edition this suite can run "
            f"(known: {', '.join(str(value) for value in coverage_mod.EDITIONS)}). Nothing was run.",
            file=sys.stderr,
        )
        return 2
    if protocol == "2.1":
        from . import runner21

        registry = runner21.register_all()
        selected = [case for case in registry if not args.case or case.id in set(args.case)]
    elif protocol == "1.6":
        registry = runner16.register_all()
        selected = [case for case in registry if not args.case or case.id in set(args.case)]
    else:
        selected = _cases_for(protocol, args.case, edition)
        if args.case and not selected:
            print(
                f"error: no case of the Part 6 Edition {edition} list matches "
                f"{', '.join(args.case)}. Nothing was run."
                + _other_edition_hint(edition, args.case),
                file=sys.stderr,
            )
            return 2
    shuffle_seed = _shuffle_seed(getattr(args, "shuffle", None))
    if shuffle_seed is not None:
        import random as _random

        _random.Random(shuffle_seed).shuffle(selected)
    if args.block:
        wanted = {b.strip().upper() for b in args.block.split(",") if b.strip()}
        selected = [c for c in selected if (c.block or "").upper() in wanted]
        if not selected:
            print(f"no cases in block(s) {', '.join(sorted(wanted))}")
            return 2
    refused = _refuse_files_host_where_it_does_nothing(cfg.get("run", "files_host"), protocol)
    if refused is not None:
        return refused
    print(config_mod.header(cfg))
    if protocol == "1.6":
        cases16 = selected
        files_host = cfg.get("run", "files_host") or "127.0.0.1"
        _note_files_host(files_host)
        result = await _run16_cases(cases16, cfg.get("run", "case_timeout"),
                                    on_case=None if args.quiet else _print_case, faults=build(args.fault),
                                    shuffle_seed=shuffle_seed, files_host=files_host)
        out_dir16 = Path(cfg.get("run", "out"))
        out_dir16.mkdir(parents=True, exist_ok=True)
        json_path16 = write_json(result, out_dir16 / f"{cfg.get('run', 'name')}.json")
        junit16 = ci_mod.write_junit(result, Path(args.junit) if args.junit else out_dir16 / "junit.xml")
        summary16 = result.summary
        red16 = summary16["failed"] + summary16["errors"]
        print("")
        print(f"ocppconform {__version__} - {summary16['total']} cases, {summary16['passed']} passed, "
              f"{summary16['failed']} failed, {summary16['errors']} errors, {summary16['skipped']} skipped, "
              f"{summary16['checks'] - summary16['checks_failed']}/{summary16['checks']} assertions, "
              f"{result.duration_s:.1f}s")
        print(f"junit: {junit16}")
        print(f"json:  {json_path16}")
        print("")
        gap = _coverage_gap(result) if args.require_coverage else []
        if gap:
            print(f"coverage: {len(gap)} charge-point case(s) of the document are not implemented: "
                  f"{', '.join(gap)}")
            return 3
        print("result: " + ("green" if red16 == 0 else "red"))
        return 0 if red16 == 0 else 1

    selected, not_run, declaration = _apply_pics(
        selected,
        args.pics or cfg.get("pics", "path"),
        cfg.get("pics", "untestable_policy"),
        protocol,
    )
    faults = build(args.fault)
    if protocol == "2.1":
        from . import runner21

        runner = runner21.SuiteRunner21(
            # The station and CSMS the config describes, as `run` passes them: a 2.1 ci run
            # that dropped them tested a station nobody configured.
            cp_config=runner21.station_config(cfg),
            csms_config=runner21.csms_config(cfg),
            faults=faults,
            case_timeout=cfg.get("run", "case_timeout"),
            case_timeout_explicit=getattr(args, "case_timeout", None) is not None,
            verbose=args.verbose,
            on_case=None if args.quiet else _print_case,
        )
    else:
        runner = SuiteRunner(
            csms_config=cfg.csms_config(),
            cp_config=cfg.cp_config(),
            faults=faults,
            case_timeout=cfg.get("run", "case_timeout"),
            case_timeout_explicit=getattr(args, "case_timeout", None) is not None,
            verbose=args.verbose,
            on_case=None if args.quiet else _print_case,
            part6_edition=edition,
        )
    concurrency = cfg.get("run", "concurrency")
    external_url = cfg.get("run", "external_url")
    if external_url:
        # A real station dials in; there is no station to run in parallel with it.
        try:
            result = await runner.run_external(
                selected, external_url, connect_timeout=cfg.get("run", "external_wait")
            )
        except RuntimeError as exc:
            # A pipeline needs a red line it can read, not a traceback: the station it was
            # pointed at never arrived, and that is a failed job rather than a crash.
            print(f"error: {exc}", file=sys.stderr)
            print("result: red")
            return 1
    elif concurrency > 1:
        result = await runner.run_parallel(selected, concurrency)
    else:
        result = await runner.run(selected)

    result.declaration = declaration
    result.firmware_image = _firmware_image(
        getattr(args, "firmware_image", None) or cfg.get("run", "firmware_image")
    )
    result.not_run = not_run
    out_dir = Path(cfg.get("run", "out"))
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = write_json(result, out_dir / f"{cfg.get('run', 'name')}.json")
    junit_path = ci_mod.write_junit(result, Path(args.junit) if args.junit else out_dir / "junit.xml")
    signed = _sign_reports(
        result,
        out_dir,
        cfg.get("run", "name"),
        getattr(args, "sign_key", None) or cfg.get("run", "signing_key"),
    )
    if signed is not None:
        print(f"signed: {signed}")

    summary = result.summary
    red = summary["failed"] + summary["errors"]
    print("")
    left_out = f", {len(not_run)} left out by the declaration" if not_run else ""
    print(
        f"ocppconform {__version__} - {summary['total']} cases, {summary['passed']} passed, "
        f"{summary['failed']} failed, {summary['errors']} errors, {summary['skipped']} skipped"
        f"{left_out}, {summary['checks'] - summary['checks_failed']}/{summary['checks']} assertions, "
        f"{result.duration_s:.1f}s"
    )
    print(f"junit: {junit_path}")
    print(f"json:  {json_path}")
    profile_report = result.profiles() if not (args.case or args.block) else {}
    if profile_report:
        print(
            f"profiles: {profile_report['mandatory_passed']}/{profile_report['mandatory_implemented']} "
            f"mandatory cases passed"
        )
    obligation_line = red_by_obligation(result)
    if obligation_line:
        print(obligation_line)

    obligation_counts = result.obligations() or {}
    mandatory_red = (obligation_counts.get("mandatory") or {}).get("red", 0)
    if args.fail_on_mandatory_red:
        # The bar is the mandatory list of the profiles this station is certifying against.
        # A conditional case is required only when the declaration includes it, so a red one
        # is printed and does not fail the job - and the line below says so rather than
        # printing "green" over a report with a failed case in it.
        exit_code = 0 if mandatory_red == 0 else 1
    else:
        exit_code = 0 if red == 0 else 1
    _report_authorization_fallbacks(result)
    restore_exit = _report_restore_failures(result)
    if restore_exit:
        exit_code = exit_code or restore_exit
    gap = _coverage_gap(result) if args.require_coverage else []
    if gap:
        print(f"coverage: {len(gap)} charge-point case(s) of the document are not implemented: "
              f"{', '.join(gap)}")
        exit_code = 3
    if args.baseline:
        comparison = ci_mod.compare_documents(ci_mod.load_document(args.baseline), result.to_dict())
        print("")
        print(ci_mod.render_comparison(comparison), end="")
        if not comparison.ok and args.fail_on_regression:
            exit_code = 2
    exit_code, untrusted = _trust_exit(result, exit_code, args.fail_on)
    verdict = "green" if exit_code == 0 else ("regression" if exit_code == 2 else "red")
    if args.fail_on_mandatory_red and red and not mandatory_red and not untrusted:
        # Only when the run is evidence at all: this line used to overwrite the verdict string
        # on a run the trust axis had already made non-zero, so the last line of the log said
        # "green on mandatory cases" over exit 4.
        verdict = "green on mandatory cases"
    if untrusted:
        print("")
        print("trust: this run is not a pass - " + "; ".join(untrusted) + ".")
    suppressed = args.fail_on == "none" and verdict != "green" and not untrusted
    print("")
    gate_note = ""
    if args.fail_on_mandatory_red and red and not mandatory_red and not untrusted:
        gate_note = (
            f" (fail-on-mandatory-red: {red} conditional case(s) red, which this gate does not "
            "fail on)"
        )
    print(f"result: {verdict}" + (" (fail-on none: the exit status stays 0)" if suppressed else "") + gate_note)
    return exit_code


async def _cmd_compare(args: argparse.Namespace) -> int:
    comparison = ci_mod.compare_documents(
        ci_mod.load_document(args.baseline), ci_mod.load_document(args.current)
    )
    print(ci_mod.render_comparison(comparison), end="")
    if args.out:
        target = Path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(comparison.to_dict(), indent=2) + "\n", encoding="utf-8")
        print(f"report: {target}")
    return 0 if comparison.ok else 1


def _apply_pics_form(cases, path: str, policy: str):
    """Scope a run to the cases the vendor's own PICS selects.

    The form computes its own selection, so this reports where the reading and the form
    disagree instead of quietly trusting either, and it names the suite's cases the form
    does not list at all: those are cases a declaration cannot select.
    """
    sheets = pics_form.read_workbook(path)
    selection = pics_form.select(sheets)
    if not selection.selected and not selection.not_selected:
        raise SystemExit(
            f"{path} does not look like an OCA PICS: no 'Charging Station Testcases' sheet with a "
            "'Testcase' column and a 'Perform test for certification' column"
        )
    chosen = set(selection.selected)
    selected = [case for case in cases if case.id in chosen]
    by_id = {case.id: case for case in cases}
    not_run = []
    for case in cases:
        if case.id in chosen:
            continue
        reason = selection.reasons.get(case.id, "not selected by the PICS declaration")
        not_run.append(
            {
                "id": case.id,
                "block": case.block,
                "title": case.title,
                "needs": "",
                "reason": reason,
                "outcome": policy,
            }
        )
    listed = set(selection.selected) | set(selection.not_selected) | set(selection.undecided)
    not_in_form = [case.id for case in cases if case.id not in listed]
    print(f"PICS {path}: {selection.profile}")
    print(
        f"  the form selects {len(selection.selected)} case(s), leaves out "
        f"{len(selection.not_selected)}, and leaves {len(selection.undecided)} undecided"
    )
    print(f"  this run: {len(selected)} case(s) selected, {len(not_run)} reported as not run")
    if selection.disagreements:
        print(
            "  reading differs from the form's own 'Perform test for certification' column on: "
            + ", ".join(selection.disagreements[:8])
        )
    if selection.undecided:
        print("  undecided (the declaration does not answer them): " + ", ".join(selection.undecided[:8]))
    if not_in_form:
        print(
            f"  {len(not_in_form)} case(s) in this document are not in the form at all, so no "
            "declaration can select them: " + ", ".join(not_in_form[:8])
        )
    if policy == "fail" and not_run:
        raise SystemExit(2)
    described = {
        "path": str(path),
        "sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest(),
        "form": "OCA PICS",
        "profile": selection.profile,
        "selected_by_form": len(selection.selected),
        "undecided": selection.undecided,
        "disagreements": selection.disagreements,
        "not_in_form": not_in_form,
        "policy": policy,
    }
    if policy == "skip":
        return selected, not_run, described
    return selected, not_run, described


def _cmd_pics(args: argparse.Namespace) -> int:
    if args.pics_command == "init":
        target = Path(args.path)
        if target.exists() and not args.force:
            print(f"{target} already exists; pass --force to overwrite it")
            return 1
        target.write_text(pics_mod.render_template(), encoding="utf-8")
        print(f"wrote {target} with {len(pics_mod.FEATURES)} capabilities")
        return 0
    if args.pics_command == "import":
        sheets = pics_form.read_workbook(args.path)
        selection = pics_form.select(sheets)
        if not selection.selected and not selection.not_selected:
            print(f"{args.path} does not look like an OCA PICS workbook: no 'Charging Station Testcases' sheet")
            return 1
        listed = set(selection.selected) | set(selection.not_selected) | set(selection.undecided)
        registry = {case.id for case in all_cases()}
        print(f"{args.path}")
        print(f"  declaration: {selection.profile or '(no profile row answered)'}")
        print(f"  the form selects {len(selection.selected)} case(s)")
        print(f"  the form leaves out {len(selection.not_selected)} case(s)")
        print(f"  undecided, because the declaration answers none of their conditions: {len(selection.undecided)}")
        if selection.disagreements:
            print(
                "  this reading disagrees with the form's own 'Perform test for certification' column on: "
                + ", ".join(selection.disagreements)
            )
        else:
            print("  this reading agrees with the form's own 'Perform test for certification' column")
        missing = sorted(registry - listed)
        if missing:
            print(
                f"  {len(missing)} case(s) of this document are not in the form, so no declaration selects them: "
                + ", ".join(missing)
            )
        not_in_suite = sorted(listed - registry)
        if not_in_suite:
            print(f"  {len(not_in_suite)} case(s) the form lists are not in this suite: " + ", ".join(not_in_suite))
        wanted = args.pics_list
        groups = [
            ("selected", selection.selected),
            ("not-selected", selection.not_selected),
            ("undecided", selection.undecided),
        ]
        for label, ids in groups:
            if wanted not in ("all", label):
                continue
            if not ids:
                continue
            print(f"  {label}:")
            for case_id in ids:
                print(f"    {case_id:14s} {selection.reasons.get(case_id, '')}")
        return 0
    if args.pics_command == "show":
        declaration = pics_mod.load(args.path)
        header = " ".join(part for part in (declaration.vendor, declaration.model) if part) or "(unnamed product)"
        print(f"{header}  -  {declaration.path}")
        for name, help_text in pics_mod.FEATURES.items():
            mark = "declared" if declaration.declares(name) else "not declared"
            print(f"  {name:20s} {mark:14s} {help_text}")
        if declaration.notes:
            print(f"notes: {declaration.notes}")
        return 0
    print(pics_mod.explain(all_cases()), end="")
    if args.pics:
        declaration = pics_mod.load(args.pics)
        selection = pics_mod.select(all_cases(), declaration, args.protocol)
        print("")
        print(f"untestable under {args.pics}: {len(selection.untestable)} of {len(all_cases())} case(s)")
        for case_id, reason in selection.untestable:
            print(f"  {case_id:14s} {reason}")
    return 0


async def _cmd_config(args: argparse.Namespace) -> int:
    if args.config_command == "init":
        target = Path(args.path)
        if target.exists() and not args.force:
            print(f"{target} already exists; pass --force to overwrite it")
            return 1
        cfg = config_mod.load(None)
        target.write_text(config_mod.render_template(cfg), encoding="utf-8")
        print(f"wrote {target} with {len(config_mod.SETTINGS)} settings")
        return 0
    print(config_mod.describe(config_mod.load(args.config)), end="")
    return 0


async def _cmd_list(args: argparse.Namespace) -> int:
    protocol = getattr(args, "protocol", "2.0.1")
    if protocol == "1.6":
        cases = runner16.register_all()
    elif protocol == "2.1":
        from . import runner21

        cases = runner21.register_all()
    else:
        cases = all_cases()
    for case in cases:
        if protocol == "2.0.1":
            tag = "EXT" if case.extension else "P6 "
            print(f"{tag} {case.id:12s} {case.title}")
            print(f"     {case.part6}")
        else:
            print(f"P6  {case.id:12s} {case.title}")
    return 0


async def _cmd_faults(args: argparse.Namespace) -> int:
    for name in _faults_for(getattr(args, "protocol", "2.0.1")):
        spec = CATALOGUE[name]
        print(f"{name:28s} -> {spec.expected_case:12s} {spec.description}")
    return 0


# ------------------------------------------------------------ fault matrix
async def _run_fault(name: str, args: argparse.Namespace):
    spec = CATALOGUE[name]
    if getattr(args, "protocol", "2.0.1") == "1.6":
        return await _run_fault16(name, spec, args)
    if getattr(args, "protocol", "2.0.1") == "2.1":
        from . import runner21

        cases = (
            [case for case in runner21.register_all() if case.id == spec.expected_case]
            if args.scope == "expected"
            else runner21.register_all()
        )
        runner = runner21.SuiteRunner21(faults=build([name]), case_timeout=args.case_timeout)
        result = await runner.run(cases)
        return name, spec, result
    cases = find([spec.expected_case]) if args.scope == "expected" else all_cases()
    runner = SuiteRunner(faults=build([name]), case_timeout=args.case_timeout)
    if getattr(args, "external", None):
        result = await runner.run_external(
            cases, args.external, connect_timeout=args.wait,
            on_case=None if args.quiet else _print_case, actions_url=getattr(args, "actions", None)
        )
    else:
        result = await runner.run(cases)
    return name, spec, result


async def _run_fault16(name: str, spec: "object", args: argparse.Namespace):
    """The same check on the 1.6 path: every case, or just the one that must catch it."""
    cases = runner16.register_all()
    if args.scope == "expected":
        cases = [case for case in cases if case.id == spec.expected_case]
    faults = build([name])
    started = time.time()
    results = [await runner16.run_case16(case, case_timeout=args.case_timeout, faults=faults) for case in cases]
    return name, spec, SuiteResult(
        cases=results,
        started_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(started)),
        finished_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        duration_s=time.time() - started,
        target="reference charge point (1.6J)",
        faults=[name],
        case_timeout_s=args.case_timeout,
    )


def _faults_for(protocol: str) -> list[str]:
    """The faults that belong to one protocol, so a matrix never mixes the two."""
    if protocol == "1.6":
        registry = runner16.register_all()
    elif protocol == "2.1":
        from . import runner21

        registry = runner21.register_all()
    else:
        registry = all_cases()
    ids = {case.id for case in registry}
    return [
        name
        for name in fault_names()
        if CATALOGUE[name].expected_case in ids
        # A 2.0.1 case and its 2.1 twin share an id, so the id alone does not say which
        # document a fault belongs to; the registration records the protocols it serves.
        and (protocol in PROTOCOLS.get(name, {"*"}) or "*" in PROTOCOLS.get(name, {"*"}))
    ]


async def _cmd_fault_matrix(args: argparse.Namespace) -> int:
    rows = []
    semaphore = asyncio.Semaphore(max(1, args.concurrency))
    names = [name for name in _faults_for(getattr(args, "protocol", "2.0.1")) if name not in set(args.skip_fault)]
    if args.only_case:
        prefixes = tuple(args.only_case)
        names = [name for name in names if CATALOGUE[name].expected_case.startswith(prefixes)]

    async def guarded(name: str):
        async with semaphore:
            return await _run_fault(name, args)

    outcomes = await asyncio.gather(*(guarded(name) for name in names))
    for name, spec, result in outcomes:
        expected = next((c for c in result.cases if c.case.id == spec.expected_case), None)
        failed_checks = [c.name for c in expected.failed_checks] if expected else []
        caught = bool(expected) and expected.status in ("fail", "error") and any(
            spec.expected_check in check_name for check_name in failed_checks
        )
        collateral = [
            c.case.id for c in result.cases if c.status != "pass" and c.case.id != spec.expected_case
        ]
        rows.append(
            {
                "name": name,
                "description": spec.description,
                "expected_case": spec.expected_case,
                "expected_check": spec.expected_check,
                "caught": caught,
                "expected_case_status": expected.status if expected else None,
                "failed_checks": failed_checks,
                "collateral_failures": collateral,
            }
        )
        mark = "caught" if caught else "MISSED"
        print(f"{mark:7s} {name:28s} expected {spec.expected_case}: {spec.expected_check}")
        if not caught:
            print(f"        status={expected.status if expected else 'missing'} failed={failed_checks}")

    caught_count = sum(1 for row in rows if row["caught"])
    matrix = {
        "suite": {
            "name": "ocppconform",
            "version": __version__,
            "ocpp_version": getattr(args, "protocol", "2.0.1"),
        },
        "summary": {"total": len(rows), "caught": caught_count, "missed": len(rows) - caught_count},
        "faults": rows,
    }
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "fault-matrix.json").write_text(json.dumps(matrix, indent=2) + "\n", encoding="utf-8")
    (out_dir / "fault-matrix.md").write_text(render_fault_matrix_markdown(matrix), encoding="utf-8")
    (out_dir / "fault-matrix.html").write_text(render_fault_matrix_html(matrix), encoding="utf-8")
    print(f"\n{caught_count}/{len(rows)} injected faults were caught")
    print(f"report: {out_dir / 'fault-matrix.html'}")
    return 0 if caught_count == len(rows) else 1


# --------------------------------------------------------- standalone CSMS
#: The port the standalone CSMS tries first. A station's own configuration usually names
#: 9000, so that is the friendly default; it is also the port another run or a developer's
#: own station is most likely to hold, which is why it is only a first try.
DEFAULT_CSMS_PORT = 9000


async def _start_csms(config: CsmsConfig, host: str, port: int | None = None) -> MockCSMS:
    """Start the standalone CSMS, moving off the default port when that port is taken.

    The default port is a convenience, not a promise: 9000 is what a station's own
    configuration usually names, so it is the one to try first, and it is also the port most
    likely to be held by another run or by the developer's own station. A raw "address
    already in use" traceback says nothing about which of those happened, so an explicitly
    asked-for port is an error and the default one moves to a free port and says so.
    """
    wanted = DEFAULT_CSMS_PORT if port is None else port
    csms = MockCSMS(config, host=host, port=wanted)
    try:
        await csms.start()
        return csms
    except OSError as exc:
        # Only a taken default port moves. A port the caller named is theirs to have, and
        # EACCES is a policy refusal (SELinux, AppArmor, a container's seccomp profile),
        # not a collision: moving on either would hide the reason the station cannot be
        # reached on the address it was told to use.
        if port is not None or getattr(exc, "errno", None) != errno.EADDRINUSE:
            raise
        taken = exc
    # Ask the kernel for a port on the same host rather than probing for a free one first:
    # a probe is closed before the real bind, so it races, and a port free on loopback need
    # not be free on the interface this run was told to listen on.
    moved = MockCSMS(config, host=host, port=0)
    await moved.start()
    # Said only once it is actually listening, and on stderr: a script reading stdout for
    # the address must not be told about a port that the second bind then failed to take.
    print(
        f"{host}:{wanted} is taken ({taken.strerror}); listening on {moved.port} instead",
        file=sys.stderr,
    )
    return moved


async def _cmd_csms(args: argparse.Namespace) -> int:
    config = CsmsConfig(
        boot_status=args.boot_status,
        boot_interval=args.interval,
        valid_id_token=args.valid_id_token,
    )
    try:
        csms = await _start_csms(config, args.host, args.port)
    except OSError as exc:
        # The port actually asked for: `args.port or DEFAULT` turned an explicit --port 0
        # into a message about 9000, which named an address nobody had asked for.
        wanted = DEFAULT_CSMS_PORT if args.port is None else args.port
        print(f"error: cannot listen on {args.host}:{wanted}: {exc}", file=sys.stderr)
        return 1
    print(f"mock CSMS listening on {csms.url}")
    print(f"point a charge point at {csms.url}/<identity> with subprotocol {OCPP_VERSION}")
    session = await csms.wait_for_cp(timeout=args.wait)
    print(f"charge point connected: identity={session.identity!r} subprotocol={session.subprotocol!r}")
    try:
        while not session.peer.closed.is_set():
            await asyncio.sleep(0.2)
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        await csms.stop()
    for frame in csms.trace.frames:
        print(f"{frame.t:7.3f}s  {frame.one_line()}")
    return 0


# ------------------------------------------------------ reference CP client
def _parse_connectors(spec: str | None) -> tuple[tuple[int, int], ...]:
    """Read an ``EVSE:CONNECTOR,...`` topology, or keep the default when nothing was given."""
    if not spec:
        return ChargePointConfig().connectors
    pairs = []
    for item in spec.split(","):
        item = item.strip()
        if not item:
            continue
        evse, _, connector = item.partition(":")
        pairs.append((int(evse), int(connector or 1)))
    if not pairs:
        raise SystemExit("--connectors needs at least one EVSE:CONNECTOR pair")
    return tuple(pairs)


async def _cmd_cp(args: argparse.Namespace) -> int:
    settings = dict(
        identity=args.identity,
        auto_heartbeat=args.auto_heartbeat,
        heartbeat_interval=args.interval,
        boot_connector_status=args.boot_connector_status,
        connectors=_parse_connectors(args.connectors),
    )
    if args.protocol == "2.1":
        # The 2.1 station is the same station on the 2.1 subprotocol and message set; dialling
        # a 2.1 CSMS with the 2.0.1 subprotocol is refused at the handshake, which is the
        # correct answer to a mismatch and looked like a broken station until this flag existed.
        from .cp21 import ChargePoint21Config, ReferenceChargePoint21

        cp = ReferenceChargePoint21(ChargePoint21Config(**settings))
    else:
        cp = ReferenceChargePoint(ChargePointConfig(**settings))
    deadline = time.monotonic() + args.retry
    while True:
        try:
            await cp.connect(args.url)
            break
        except OSError:
            if time.monotonic() >= deadline:
                print(f"could not connect to {args.url} within {args.retry}s")
                return 1
            await asyncio.sleep(0.5)
    print(f"connected to {args.url} as {args.identity}")
    rig = None
    if getattr(args, "rig_port", None):
        from .actions import ActionServer

        # The reference station doubles as the example rig: the same contract a vendor
        # implements for their own hardware, answered here by software.
        rig = ActionServer(cp, asyncio.get_running_loop(), host="127.0.0.1", port=args.rig_port)
        rig.start()
        print(f"action API on {rig.url}")
    try:
        await cp.boot()
        print(f"boot status: {cp.registration_status}")
        await asyncio.sleep(args.hold)
    finally:
        if rig is not None:
            rig.stop()
        await cp.close()
    for error in cp.errors:
        print(f"error: {error}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ocppconform",
        description=(
            "Standalone OCPP charge-point conformance suite: 2.0.1, 2.1 and 1.6 cases "
            "(charge point = system under test)."
        ),
    )
    parser.add_argument("--version", action="version", version=f"ocppconform {__version__} (OCPP {', '.join(PROTOCOL_CHOICES)}; default {OCPP_VERSION})")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run cases against the built-in reference charge point")
    run.add_argument("--case", action="append", default=[], metavar="ID", help="run only these case ids (repeatable)")
    run.add_argument("--fault", action="append", default=[], metavar="NAME", help="enable a fault injection (repeatable)")
    run.add_argument("--out", default=None, help="report directory (default: from the configuration, else reports)")
    run.add_argument("--name", default=None, help="report file stem (default: suite)")
    run.add_argument("--format", default=None, help="comma separated: json,md,html,junit")
    run.add_argument("--case-timeout", type=float, default=None, help="per-case timeout in seconds")
    run.add_argument("--concurrency", type=int, default=None,
                     help="cases to run at once; each has its own mock CSMS (default: the "
                          "configuration's run.concurrency, which starts at auto: the CPU count "
                          "capped at 8)")
    run.add_argument("--shuffle", nargs="?", const="random", default=None, metavar="SEED",
                     help="run the cases in a shuffled order; pass a seed to repeat a shuffle")
    run.add_argument("--verbose", action="store_true")
    run.add_argument("--quiet", action="store_true", help="no per-case progress output")
    run.add_argument("--json", action="store_true", help="also print the JSON report to stdout")
    run.add_argument("--external", metavar="URL", help="run against a charge point that dials in, e.g. ws://0.0.0.0:9000/CP001")
    run.add_argument(
        "--actions",
        metavar="URL",
        default=None,
        help=(
            "the station's action API (http://host:port), so the cases that need a cable "
            "plugged, a card presented, a parking bay or a power cycle run instead of being "
            "skipped"
        ),
    )
    run.add_argument(
        "--clear-auth-cache",
        action="store_true",
        default=None,
        help=(
            "before a case that needs the CSMS to authorize, clear the station's authorization "
            "cache so it has to ask; off by default, because it changes the station"
        ),
    )
    run.add_argument("--wait", type=float, default=None, help="seconds to wait for the external charge point to connect")
    run.add_argument(
        "--files-host",
        default=None,
        metavar="ADDR",
        help=(
            "the IPv4 address this 1.6 run's file server listens on, for a station on another "
            "machine that has to fetch the firmware image or upload a log (default: 127.0.0.1, "
            "this machine only). The 2.0.1 and 2.1 runs serve no files and refuse this flag"
        ),
    )
    run.add_argument(
        "--firmware-image",
        default=None,
        metavar="PATH",
        help=(
            "the firmware image this run installed in TC_L_01_CS; its SHA-256 goes in the report, "
            "the way a certificate prints the hash of the image under test"
        ),
    )
    run.add_argument(
        "--sign-key",
        default=None,
        metavar="PATH",
        help=(
            "Ed25519 private key (32-byte hex) to sign the report with; the signature proves "
            "the report came from this run and has not been edited, and certifies nothing"
        ),
    )
    run.add_argument("--config", default=None, metavar="PATH",
                     help="configuration file (default: the first of ocppconform.toml, "
                          "ocppconform.json, .ocppconform.toml found in the working directory)")
    run.add_argument("--pics", default=None, metavar="PATH", help="capability declaration; cases it leaves untestable are reported by id")
    run.add_argument(
        "--protocol",
        default="2.0.1",
        choices=PROTOCOL_CHOICES,
        help="which case registry to run (default 2.0.1)",
    )
    run.add_argument(
        "--part6-edition",
        type=int,
        choices=coverage_mod.EDITIONS,
        default=None,
        metavar="{3,4}",
        help=(
            "which edition of the OCPP 2.0.1 Part 6 document to test against: 3 (FINAL, "
            "2023-06-30) or 4 (2025-12-03). A 3 run executes the 2023-06-30 case list; a 4 "
            "run executes the Edition 4 list. Default: the configuration's "
            "run.part6_edition, which starts at 3"
        ),
    )

    ci_parser = sub.add_parser("ci", help="run the suite for a pipeline: JUnit XML, JSON, exit code")
    ci_parser.add_argument("--config", default=None, metavar="PATH")
    ci_parser.add_argument("--pics", default=None, metavar="PATH")
    ci_parser.add_argument("--protocol", default="2.0.1", choices=PROTOCOL_CHOICES)
    ci_parser.add_argument(
        "--part6-edition",
        type=int,
        choices=coverage_mod.EDITIONS,
        default=None,
        metavar="{3,4}",
        help="which edition of the OCPP 2.0.1 Part 6 document to test against (default 3)",
    )
    ci_parser.add_argument("--case", action="append", default=[], metavar="ID")
    ci_parser.add_argument("--block", default="", metavar="A,B", help="only these blocks")
    ci_parser.add_argument("--fault", action="append", default=[], metavar="NAME")
    ci_parser.add_argument("--out", default=None)
    ci_parser.add_argument("--junit", default=None, metavar="PATH", help="JUnit XML path (default: <out>/junit.xml)")
    ci_parser.add_argument("--case-timeout", type=float, default=None)
    ci_parser.add_argument("--concurrency", type=int, default=None)
    ci_parser.add_argument("--external", metavar="URL", default=None,
                           help="run against a charge point that dials in, e.g. ws://0.0.0.0:9000/CP001")
    ci_parser.add_argument(
        "--files-host",
        default=None,
        metavar="ADDR",
        help=(
            "the IPv4 address this 1.6 run's file server listens on (default: 127.0.0.1, this "
            "machine only). The 2.0.1 and 2.1 runs serve no files and refuse this flag"
        ),
    )
    ci_parser.add_argument("--wait", type=float, default=None,
                           help="seconds to wait for the external charge point to connect")
    ci_parser.add_argument("--baseline", default=None, metavar="PATH", help="compare against an earlier suite.json")
    ci_parser.add_argument("--fail-on-regression", action="store_true",
                           help="exit 2 when the baseline comparison finds a regression")
    ci_parser.add_argument("--require-coverage", action="store_true",
                           help="exit 3 when the document has charge-point cases this suite does not implement")
    ci_parser.add_argument("--fail-on", default="red", choices=("red", "none"),
                           help="red: exit 1 on any failed or errored case (default). none: always exit 0")
    ci_parser.add_argument(
        "--fail-on-mandatory-red",
        action="store_true",
        help="exit 1 only when a case Part 5 makes mandatory for the charging station is red; "
        "a red conditional case is printed and does not fail the job",
    )
    ci_parser.add_argument("--verbose", action="store_true")
    ci_parser.add_argument("--quiet", action="store_true", help="no per-case progress output")

    cmp_parser = sub.add_parser("compare", help="diff two suite.json reports")
    cmp_parser.add_argument("baseline", metavar="BASELINE.json")
    cmp_parser.add_argument("current", metavar="CURRENT.json")
    cmp_parser.add_argument("--out", default=None, metavar="PATH", help="write the comparison as JSON")

    declare_parser = sub.add_parser(
        "declare",
        help="write a product family declaration from a passing run: which member was tested, which are covered",
    )
    declare_parser.add_argument("--family", required=True, metavar="PATH",
                                help="the family file: family name, representative, members")
    declare_parser.add_argument("--report", required=True, metavar="DIR", help="the run's report directory")
    declare_parser.add_argument("--name", default="suite", metavar="STEM", help="the report's file stem (default: suite)")
    declare_parser.add_argument("--pics", default=None, metavar="PATH",
                                help="the capability declaration the run was scoped to, to check the digest against")
    declare_parser.add_argument("--sign-key", default=None, metavar="PATH",
                                help="Ed25519 key to sign the declaration with; needs a signed report")
    declare_parser.add_argument("--out", default=None, metavar="DIR",
                                help="where to write the declaration (default: the report directory)")

    verify_parser = sub.add_parser(
        "verify", help="check a signed run record: that the report is the one the run wrote, unedited"
    )
    verify_parser.add_argument("directory", metavar="DIR", help="the report directory")
    verify_parser.add_argument("--name", default="suite", metavar="STEM",
                               help="the report's file stem (default: suite)")

    pics_parser = sub.add_parser("pics", help="write, read or explain a capability declaration")
    pics_sub = pics_parser.add_subparsers(dest="pics_command", required=True)
    pics_init = pics_sub.add_parser("init", help="write a capability file with every capability and its default")
    pics_init.add_argument("--path", default="ocppconform-pics.toml", metavar="PATH",
                           help="where to write the declaration (default: ocppconform-pics.toml)")
    pics_init.add_argument("--force", action="store_true",
                           help="overwrite an existing file instead of refusing")
    pics_show = pics_sub.add_parser("show", help="print what a declaration claims")
    pics_show.add_argument("path", metavar="PATH", help="the declaration to read")
    pics_import = pics_sub.add_parser(
        "import", help="read an OCA PICS spreadsheet and run the case selection it computes"
    )
    pics_import.add_argument("path", metavar="PATH", help="the PICS workbook (.xlsx)")
    pics_import.add_argument(
        "--list",
        dest="pics_list",
        choices=["selected", "not-selected", "undecided", "all"],
        default="all",
        help="which cases to list with the reason for each (default: all)",
    )
    pics_explain = pics_sub.add_parser("explain", help="print which capability each case needs, and why")
    pics_explain.add_argument("--pics", default=None, metavar="PATH", help="also show what a declaration leaves untestable")

    cfg_parser = sub.add_parser("config", help="write or inspect the configuration")
    cfg_sub = cfg_parser.add_subparsers(dest="config_command", required=True)
    cfg_init = cfg_sub.add_parser("init", help="write a commented configuration file with every setting")
    cfg_init.add_argument("--path", default="ocppconform.toml", metavar="PATH",
                          help="where to write the configuration (default: ocppconform.toml)")
    cfg_init.add_argument("--force", action="store_true", help="overwrite an existing file")
    cfg_show = cfg_sub.add_parser("show", help="print every effective setting and where it came from")
    cfg_show.add_argument("--config", default=None, metavar="PATH",
                          help="configuration file to read (default: the first of "
                               "ocppconform.toml, ocppconform.json, .ocppconform.toml found here)")

    listing = sub.add_parser("list", help="list the cases the suite knows")
    listing.add_argument("--protocol", default="2.0.1", choices=PROTOCOL_CHOICES,
                         help="which case list to print (default 2.0.1)")

    faults = sub.add_parser("faults", help="list the injected faults")
    faults.add_argument("--protocol", default="2.0.1", choices=PROTOCOL_CHOICES,
                        help="which case list to take the faults from (default 2.0.1)")

    matrix = sub.add_parser("fault-matrix", help="run the suite once per injected fault and verify each is caught")
    matrix.add_argument("--protocol", default="2.0.1", choices=PROTOCOL_CHOICES,
                        help="which case list to run the faults against")
    matrix.add_argument("--skip-fault", action="append", default=[], metavar="NAME",
                        help="leave a fault out of the matrix (for a fault whose case is too slow for one run)")
    matrix.add_argument("--only-case", action="append", default=[], metavar="PREFIX",
                        help="only faults whose expected case id starts with this prefix; repeatable, "
                             "so a large document can be verified in chunks")
    matrix.add_argument("--out", default="reports")
    matrix.add_argument("--case-timeout", type=float, default=60.0)
    matrix.add_argument("--scope", default="suite", choices=["suite", "expected"],
                        help="suite: run every case per fault (shows collateral); expected: only the case that must catch it")
    matrix.add_argument("--concurrency", type=int, default=4, help="faults to run in parallel")

    csms = sub.add_parser("csms", help="run the mock CSMS standalone (for an external charge point)")
    csms.add_argument("--host", default="127.0.0.1")
    csms.add_argument("--port", type=int, default=None,
                      help=f"port to listen on (default {DEFAULT_CSMS_PORT}; a free one if that is taken)")
    csms.add_argument("--boot-status", default="Accepted", choices=["Accepted", "Pending", "Rejected"])
    csms.add_argument("--interval", type=int, default=300)
    csms.add_argument("--valid-id-token", default="04A1B2C3D4E5F6")
    csms.add_argument("--wait", type=float, default=120.0, help="seconds to wait for a charge point")

    cp = sub.add_parser("cp", help="run the reference charge point against an external CSMS")
    cp.add_argument("--url", required=True)
    cp.add_argument(
        "--protocol",
        default="2.0.1",
        choices=["2.0.1", "2.1"],
        help="the OCPP-J subprotocol the station dials with (default 2.0.1)",
    )
    cp.add_argument("--identity", default="CP001")
    cp.add_argument(
        "--rig-port",
        type=int,
        default=None,
        metavar="PORT",
        help="also serve the action API on this port, so cases that need a physical action can run",
    )
    cp.add_argument("--hold", type=float, default=5.0)
    cp.add_argument(
        "--connectors",
        default=None,
        metavar="EVSE:CONNECTOR,...",
        help="the connectors this station has, such as 1:1,1:2,2:1 (default: the two on evse 1)",
    )
    cp.add_argument(
        "--boot-connector-status",
        default=None,
        choices=["Available", "Unavailable"],
        help="the status the station reports for its connectors when it boots",
    )
    cp.add_argument("--auto-heartbeat", action="store_true", help="send periodic Heartbeats like a real charge point")
    cp.add_argument("--interval", type=int, default=300, help="heartbeat interval in seconds")
    cp.add_argument("--retry", type=float, default=30.0, help="seconds to keep retrying the connection")
    return parser


async def _cmd_declare(args: argparse.Namespace) -> int:
    """Build a product family declaration, or refuse and say which condition failed."""
    from . import declaration

    key_path = args.sign_key
    seed_hex = Path(key_path).read_text(encoding="utf-8").strip() if key_path else None
    try:
        record = declaration.build(
            Path(args.report),
            Path(args.family),
            stem=args.name,
            pics_path=Path(args.pics) if args.pics else None,
            seed_hex=seed_hex,
        )
    except declaration.DeclarationRefused as exc:
        print(f"refused: {exc}")
        return 2
    out_dir = Path(args.out) if args.out else Path(args.report)
    written = declaration.write(record, out_dir, args.name)
    for path in written:
        print(f"declaration: {path}")
    if record.get("signature"):
        print(f"signed with Ed25519 key {record['key']['fingerprint']}")
    print("")
    print(
        "This is not an OCA Vendor Declaration of Conformance and it certifies nothing; the "
        "document lists what it cannot say."
    )
    return 0


async def _cmd_verify(args: argparse.Namespace) -> int:
    """Check the signature and the digests of a report directory."""
    from . import signoff

    out_dir = Path(args.directory)
    record, problems = signoff.verify_directory(out_dir, args.name)
    if not record:
        for problem in problems:
            print(f"cannot verify: {problem}")
        return 1
    key = record.get("key") or {}
    files = record.get("files") or {}
    print(f"record: {out_dir / (args.name + '.sig.json')}")
    print(f"key:    Ed25519 {key.get('fingerprint', '?')}")
    print(f"run:    {record.get('run', {}).get('started_at', '?')} to {record.get('run', {}).get('finished_at', '?')}")
    for name in sorted(files):
        print(f"  {'ok' if not any(name in p for p in problems) else 'CHANGED'}  {name}")
    if problems:
        print("")
        for problem in problems:
            print(f"NOT VERIFIED: {problem}")
        return 1
    print("")
    print("Verified: the files above are the ones this run wrote and have not changed since.")
    print(
        "It does not show that the station conforms, that the run is a certification, or who "
        "signed it: compare the fingerprint above with a key you already hold."
    )
    # A declaration in the same directory rests on that report, so check it here too.
    declarations = sorted(out_dir.glob(f"{args.name}-declaration.json"))
    if not declarations:
        return 0
    failed = 0
    for path in declarations:
        document = json.loads(path.read_text(encoding="utf-8"))
        if not document.get("signature"):
            print(f"\n{path.name}: unsigned, so there is nothing to check")
            continue
        problems = signoff.verify_document(document)
        print(f"\n{path.name}: {'verified' if not problems else 'NOT VERIFIED'} (key {document['key']['fingerprint']})")
        for problem in problems:
            print(f"  {problem}")
            failed = 1
        report = (document.get("built_from") or {}).get("report") or {}
        recorded = (record.get("files") or {}).get("suite.json")
        if report.get("sha256") and recorded and report["sha256"] != recorded:
            print("  the declaration names a report digest that is not this report")
            failed = 1
    return failed


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handlers = {
        "run": _cmd_run,
        "config": _cmd_config,
        "pics": _cmd_pics,
        "ci": _cmd_ci,
        "compare": _cmd_compare,
        "verify": _cmd_verify,
        "declare": _cmd_declare,
        "list": _cmd_list,
        "faults": _cmd_faults,
        "fault-matrix": _cmd_fault_matrix,
        "csms": _cmd_csms,
        "cp": _cmd_cp,
    }
    try:
        return asyncio.run(handlers[args.command](args))
    except KeyboardInterrupt:
        return 130
