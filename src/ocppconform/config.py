"""One file for every fact the suite needs and the specification leaves open.

Nothing that a user might want to differ between two charge points is baked into
the source. Each such fact is a setting here, with a documented default, a type
and one line of help. The command line can override any of them, and
``config show`` prints the effective value of every setting together with where
that value came from, so a run is reproducible from the file plus the flags.

The loader accepts TOML and JSON. TOML comes from ``tomllib`` on Python 3.11 and
newer, or from the ``tomli`` backport on 3.10; a JSON file needs neither. When a
TOML file is asked for and neither parser is importable, the error says how to fix
it rather than showing a traceback.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:  # Python 3.11 and newer ship a TOML parser.
    import tomllib as _toml
    TOML_SOURCE = "tomllib"
except ModuleNotFoundError:  # pragma: no cover - the 3.10 path
    try:
        import tomli as _toml
        TOML_SOURCE = "tomli"
    except ModuleNotFoundError:
        _toml = None
        TOML_SOURCE = None

from .cp import ChargePointConfig
from .csms import CsmsConfig

FILENAMES = ("ocppconform.toml", "ocppconform.json", ".ocppconform.toml")

#: "auto" concurrency means the CPU count, capped here: past a handful of lanes the
#: suite is bound by Python's event loop, not by cores, and a CI runner with 64
#: visible cores should not start 64 mock CSMSs.
AUTO_CONCURRENCY_CAP = 8


def auto_concurrency() -> int:
    """The documented meaning of ``concurrency = "auto"``."""
    return max(1, min(os.cpu_count() or 1, AUTO_CONCURRENCY_CAP))


@dataclass(frozen=True)
class Setting:
    section: str
    key: str
    default: Any
    help: str
    kind: str = "str"  # str | int | float | bool | path | list | pairs | auto_int
    choices: tuple[str, ...] = ()

    @property
    def dotted(self) -> str:
        return f"{self.section}.{self.key}"


#: Every setting, in the order it is written to the generated file.
SETTINGS: tuple[Setting, ...] = (
    # -- station: the charge point under test -----------------------------
    Setting(
        "station",
        "identity",
        "CP001",
        "Charge point identity in the WebSocket path. It must equal the commonName of the "
        "client certificate in use, or TC_A_07_CS and TC_A_11_CS fail and say so.",
    ),
    Setting("station", "vendor_name", "ocppconform", "VendorName reported in BootNotification."),
    Setting("station", "model", "ReferenceCP", "Model reported in BootNotification."),
    Setting("station", "serial_number", "SN-0001", "SerialNumber reported in BootNotification."),
    Setting("station", "firmware_version", "1.0.0", "FirmwareVersion reported in BootNotification."),
    Setting(
        "station",
        "firmware_location",
        "ftp://firmware.example/cp.bin",
        "Location an UpdateFirmware names. The default is a host that does not exist: the "
        "simulated suite never downloads anything. A rig must set this to a URL its station "
        "can reach, or the station is right to refuse the update and TC_F_19_CS tests only "
        "the FirmwareStatusNotification trigger.",
    ),
    Setting(
        "station",
        "firmware_signing_certificate",
        "PLACEHOLDER-not-a-certificate",
        "signingCertificate an UpdateFirmware names, as a single-line PEM or a path to one. "
        "The default is a placeholder no station can validate, and it is single-line so the "
        "generated config template round-trips: a real PEM's newlines have to be written as "
        "\\n escapes in that file. A rig must set this to a certificate its station trusts, "
        "or the station is right to answer InvalidCertificate.",
    ),
    Setting(
        "station",
        "log_location",
        "ftp://logs.example/CP001",
        "remoteLocation TC_F_16_CS names in its GetLog. The default is a host that does not "
        "exist: our own station reports UploadFailure after the Uploading it has already sent. "
        "A rig must set this to a URL its station can upload to.",
    ),
    Setting(
        "station",
        "log_upload_seconds",
        0.6,
        "How long the station takes to upload a log, in seconds. TC_F_16_CS has to catch the "
        "upload while it is running, so a station that uploads instantly cannot be tested by a "
        "trigger; a rig whose station uploads in milliseconds sets its own value here.",
        "float",
    ),
    Setting("station", "connectors", [[1, 1], [1, 2]], "EVSE/connector pairs the station offers.", "pairs"),
    Setting(
        "station",
        "connector_types",
        [],
        "ConnectorType of each connector, in the order of station.connectors. Empty means the "
        "device model default (cType2).",
        "list",
    ),
    Setting(
        "station",
        "display_priorities",
        ["AlwaysFront", "InFront", "NormalCycle"],
        "DisplayMessage priorities the display supports. Anything else is answered NotSupportedPriority.",
        "list",
    ),
    Setting(
        "station",
        "display_languages",
        ["en", "de"],
        "Languages the display can show. A message in any other language is answered LanguageNotSupported.",
        "list",
    ),
    Setting(
        "station",
        "display_formats",
        ["ASCII", "UTF8", "URI"],
        "DisplayMessage formats the display supports. Anything else is answered NotSupportedMessageFormat.",
        "list",
    ),
    Setting(
        "station",
        "der_control_types",
        ["FixedVar", "LimitMaxDischarge"],
        "DER control types the station supports. Anything else is answered NotSupported.",
        "list",
    ),
    Setting(
        "station",
        "v2x_session",
        False,
        "Whether the station offers bidirectional power transfer (V2X). A V2X session announces "
        "its charging needs and reports the V2X measurands.",
        "bool",
    ),
    Setting(
        "station",
        "ev_protocol",
        "ISO15118",
        "Which EV control protocol the EV speaks: ISO15118 or CHAdeMO. Both negotiate a "
        "bidirectional transfer and both send their charging needs; the reusable state that sets "
        "a V2X session up differs between them.",
        "str",
    ),
    Setting(
        "station",
        "v2x_measurands_started",
        ["Power.Active.Export", "Current.Export"],
        "Measurands a V2X transaction reports when it starts.",
        "list",
    ),
    Setting(
        "station",
        "v2x_measurands_updated",
        ["Power.Active.Export", "Current.Export", "Voltage"],
        "Measurands a V2X transaction reports while it runs.",
        "list",
    ),
    Setting(
        "station",
        "v2x_measurands_ended",
        ["Power.Active.Export"],
        "Measurands a V2X transaction reports when it ends.",
        "list",
    ),
    Setting("station", "evse_id", 1, "EVSE the cases act on by default.", "int"),
    Setting("station", "connector_id", 1, "Connector the cases act on by default.", "int"),
    Setting("station", "valid_id_token", "04A1B2C3D4E5F6", "A token the station treats as valid."),
    Setting("station", "invalid_id_token", "BAD00000000000", "A token the station must refuse."),
    Setting("station", "id_token_type", "ISO14443", "idTokenType the cases present."),
    Setting("station", "heartbeat_interval", 300, "HeartbeatInterval, in seconds.", "int"),
    Setting("station", "call_timeout", 5.0, "Seconds the station waits for a call result.", "float"),
    Setting("station", "basic_auth_password", "ocppconform-Test-2026", "Password for security profile 1."),
    Setting("station", "security_profile", 1, "Security profile the station connects with.", "int", ("0", "1", "2", "3")),
    Setting("station", "supported_security_profiles", [1, 2, 3], "Profiles the station reports it supports.", "list"),
    Setting("station", "csms_root", "root-ca-1.pem", "Root CA file the station trusts.", "path"),
    Setting("station", "client_cert", "", "Client certificate for profiles 2 and 3.", "path"),
    Setting("station", "client_key", "", "Client key for profiles 2 and 3.", "path"),
    Setting("station", "server_hostname", "localhost", "Hostname the station expects in the CSMS certificate."),
    Setting("station", "fallback_urls", [], "Additional CSMS URLs from a network profile.", "list"),
    Setting("station", "auto_reconnect", True, "Whether the station reconnects after a connection loss.", "bool"),
    Setting("station", "evse_reset_supported", True, "Whether Reset with an evseId is supported.", "bool"),
    # -- csms: the peer the suite puts in front of the station -------------
    Setting("csms", "boot_status", "Accepted", "RegistrationStatus the CSMS answers BootNotification with.", choices=("Accepted", "Pending", "Rejected")),
    Setting("csms", "boot_interval", 300, "Interval the CSMS sends in BootNotification.conf.", "int"),
    Setting("csms", "valid_id_token", "04A1B2C3D4E5F6", "Token the mock CSMS authorizes."),
    Setting("csms", "transaction_id_token_status", "Accepted", "AuthorizationStatus for TransactionEvent idTokens."),
    Setting("csms", "call_timeout", 5.0, "Seconds the mock CSMS waits for a call result.", "float"),
    Setting("csms", "require_basic_auth", False, "Reject connections without Basic authentication.", "bool"),
    Setting("csms", "basic_auth_password", "", "Password the mock CSMS expects, when it requires one."),
    Setting("csms", "host", "127.0.0.1", "Interface the mock CSMS binds."),
    Setting("csms", "port", 0, "Fixed port for the mock CSMS, or 0 to pick a free one.", "int"),
    # -- device model -----------------------------------------------------
    Setting("device_model", "variables", {}, "Device-model overrides as \"Component.Variable\" = \"value\".", "table"),
    # -- run --------------------------------------------------------------
    Setting(
        "run",
        "part6_edition",
        3,
        "Which edition of the OCPP 2.0.1 Part 6 document a 2.0.1 run tests against: 3 "
        "(FINAL, 2023-06-30) or 4 (2025-12-03). A 3 run executes the 2023-06-30 "
        "charge-point case list; a 4 run executes the Edition 4 list, which retired "
        "TC_B_08_CS and added the cases Edition 4 defines. A 1.6 or 2.1 run names its "
        "own document and ignores this.",
        "int",
        ("3", "4"),
    ),
    Setting(
        "run",
        "concurrency",
        "auto",
        "Cases to run at once. Each has its own mock CSMS. \"auto\" means the CPU count "
        f"capped at {AUTO_CONCURRENCY_CAP}.",
        "auto_int",
    ),
    Setting("run", "case_timeout", 60.0, "Per-case timeout in seconds.", "float"),
    Setting("run", "out", "reports", "Directory for the reports.", "path"),
    Setting("run", "formats", ["json", "md", "html"], "Report formats: json, md, html. JUnit XML comes from the ci command.", "list"),
    Setting("run", "name", "suite", "File stem for the reports."),
    Setting("run", "external_url", "", "Run against a charge point that dials in at this URL."),
    Setting("run", "external_wait", 120.0, "Seconds to wait for an external station to connect.", "float"),
    Setting(
        "run",
        "actions_url",
        "",
        "Action API of the rig driving an external station, so cases that need a physical action run.",
    ),
    Setting(
        "run",
        "files_host",
        "127.0.0.1",
        "Address this run's file server listens on. The default keeps it on this machine; a "
        "station on another machine has to be able to reach the firmware image and the upload "
        "target, so a run against one names the address it can reach.",
    ),
    Setting(
        "run",
        "signing_key",
        "",
        "Ed25519 private key (32-byte hex) that signs the report into <name>.sig.json. Empty "
        "writes no signature: an unsigned report is honest, a signature nobody can check is not.",
        "path",
    ),
    Setting(
        "run",
        "firmware_image",
        "",
        "The firmware image the run installed in TC_L_01_CS. Its SHA-256 goes in the report, "
        "the way the OCPP certificate prints the hash of the tested image.",
        "path",
    ),
    Setting(
        "run",
        "clear_auth_cache",
        False,
        "Before a case that needs the CSMS to authorize, clear the station's authorization cache "
        "so it has to ask. Off by default: it changes the station, so a run has to ask for it.",
        "bool",
    ),
    Setting("run", "heartbeat_tolerance", 0.05, "Fractional slack allowed on a heartbeat interval.", "float"),
    Setting("run", "boot_retry_tolerance", 0.05, "Fractional slack allowed on a boot retry interval.", "float"),
    # -- meter values -----------------------------------------------------
    Setting("meter", "signed_values", "structural", "structural: emit the shape only. signed: sign with the key below.", choices=("structural", "signed")),
    Setting("meter", "signing_key", "", "PEM key used when signed_values is signed.", "path"),
    Setting("meter", "signing_certificate", "", "Certificate that goes with the signing key.", "path"),
    # -- pics -------------------------------------------------------------
    Setting("pics", "path", "", "Capability declaration the run is scoped to.", "path"),
    Setting("pics", "untestable_policy", "report", "What to do with cases the declaration leaves untestable.", choices=("report", "skip", "fail")),
)


class ConfigError(SystemExit):
    """A setting could not be read, with a message that says which and why."""


def _coerce(setting: Setting, value: Any, origin: str) -> Any:
    try:
        if setting.kind == "int":
            return int(value)
        if setting.kind == "auto_int":
            if isinstance(value, str) and value.strip().lower() == "auto":
                return auto_concurrency()
            return int(value)
        if setting.kind == "float":
            return float(value)
        if setting.kind == "bool":
            if isinstance(value, bool):
                return value
            if isinstance(value, str):
                return value.strip().lower() in ("1", "true", "yes", "on")
            return bool(value)
        if setting.kind == "list":
            if isinstance(value, str):
                return [part.strip() for part in value.split(",") if part.strip()]
            return list(value)
        if setting.kind == "pairs":
            pairs = [tuple(int(x) for x in pair) for pair in value]
            return tuple(pairs)
        if setting.kind == "table":
            if not isinstance(value, dict):
                raise TypeError("expected a table")
            return dict(value)
        if setting.kind == "path":
            return "" if value is None else str(value)
        return str(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{origin}: {setting.dotted} = {value!r} is not a valid {setting.kind} ({exc})") from None


@dataclass
class Config:
    """Effective settings plus where each value came from."""

    values: dict[str, Any] = field(default_factory=dict)
    source: dict[str, str] = field(default_factory=dict)
    path: Path | None = None

    def get(self, section: str, key: str) -> Any:
        return self.values.get(f"{section}.{key}")

    def section(self, name: str) -> dict[str, Any]:
        prefix = f"{name}."
        return {k[len(prefix):]: v for k, v in self.values.items() if k.startswith(prefix)}

    # -- typed views ------------------------------------------------------
    def cp_config(self) -> ChargePointConfig:
        s = self.section("station")
        variables = {
            tuple(name.split(".", 1)) if "." in name else (name, "value"): str(value)
            for name, value in self.section("device_model").get("variables", {}).items()
        }
        return ChargePointConfig(
            identity=s["identity"],
            vendor_name=s["vendor_name"],
            model=s["model"],
            serial_number=s["serial_number"],
            firmware_version=s["firmware_version"],
            firmware_location=s["firmware_location"],
            log_location=s["log_location"],
            log_upload_seconds=float(s["log_upload_seconds"]),
            firmware_signing_certificate=s["firmware_signing_certificate"],
            connectors=s["connectors"],
            connector_types=tuple(s["connector_types"]),
            display_priorities=tuple(s["display_priorities"]),
            display_formats=tuple(s["display_formats"]),
            display_languages=tuple(s["display_languages"]),
            der_control_types=tuple(s["der_control_types"]),
            v2x_session=bool(s["v2x_session"]),
            ev_protocol=str(s["ev_protocol"]),
            v2x_measurands_started=tuple(s["v2x_measurands_started"]),
            v2x_measurands_updated=tuple(s["v2x_measurands_updated"]),
            v2x_measurands_ended=tuple(s["v2x_measurands_ended"]),
            heartbeat_interval=s["heartbeat_interval"],
            valid_id_token=s["valid_id_token"],
            invalid_id_token=s["invalid_id_token"],
            id_token_type=s["id_token_type"],
            evse_id=s["evse_id"],
            connector_id=s["connector_id"],
            call_timeout=s["call_timeout"],
            basic_auth_password=s["basic_auth_password"],
            security_profile=s["security_profile"],
            supported_security_profiles=tuple(s["supported_security_profiles"]),
            csms_root=s["csms_root"],
            client_cert=s["client_cert"] or None,
            client_key=s["client_key"] or None,
            server_hostname=s["server_hostname"],
            fallback_urls=tuple(s["fallback_urls"]),
            auto_reconnect=s["auto_reconnect"],
            evse_reset_supported=s["evse_reset_supported"],
            variables=variables,
        )

    def csms_config(self) -> CsmsConfig:
        s = self.section("csms")
        return CsmsConfig(
            boot_status=s["boot_status"],
            boot_interval=s["boot_interval"],
            valid_id_token=s["valid_id_token"],
            transaction_id_token_status=s["transaction_id_token_status"],
            call_timeout=s["call_timeout"],
            require_basic_auth=s["require_basic_auth"],
            basic_auth_password=s["basic_auth_password"] or None,
        )


TOML_MISSING_HELP = (
    "reading a TOML configuration needs tomllib (Python 3.11 and newer) or the tomli "
    "package on 3.10 (pip install tomli). A JSON configuration needs neither: write the "
    "same sections to ocppconform.json, or pass --config path/to/config.json."
)


def parse_toml(text: str, origin: str = "configuration") -> dict[str, Any]:
    """Parse TOML with whichever parser this interpreter has, or say how to get one."""
    if _toml is None:
        raise ConfigError(TOML_MISSING_HELP)
    try:
        return _toml.loads(text)
    except Exception as exc:  # tomllib.TOMLDecodeError and tomli's equivalent
        raise ConfigError(f"{origin}: {exc}") from None


def _read_file(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ConfigError(f"{path}: {exc}") from None
    else:
        data = parse_toml(text, str(path))
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: the file must contain a table of sections")
    known = {s.section for s in SETTINGS}
    for section, body in data.items():
        if section not in known:
            raise ConfigError(f"{path}: unknown section [{section}] (known: {', '.join(sorted(known))})")
        if not isinstance(body, dict):
            raise ConfigError(f"{path}: [{section}] must be a table")
    return data


def discover(start: Path | None = None) -> Path | None:
    """Find a configuration file in the working directory only.

    Not in a parent directory: a stray file three levels up silently changing
    what a run means is worse than asking for ``--config``.
    """
    here = (start or Path.cwd()).resolve()
    for name in FILENAMES:
        candidate = here / name
        if candidate.is_file():
            return candidate
    return None


def load(path: str | Path | None = None, overrides: dict[str, Any] | None = None) -> Config:
    """Read the file (if any), then apply CLI overrides, recording provenance."""
    cfg = Config()
    for setting in SETTINGS:
        # Defaults go through the same coercion as file values, so a setting has
        # one type whichever way it arrived (a pair list is a tuple either way).
        cfg.values[setting.dotted] = _coerce(setting, setting.default, "default")
        cfg.source[setting.dotted] = "default"

    resolved = Path(path) if path else discover()
    if resolved is not None:
        if not resolved.is_file():
            raise ConfigError(f"no such configuration file: {resolved}")
        cfg.path = resolved
        data = _read_file(resolved)
        for section, body in data.items():
            for key, value in body.items():
                dotted = f"{section}.{key}"
                setting = next((s for s in SETTINGS if s.dotted == dotted), None)
                if setting is None:
                    raise ConfigError(f"{resolved}: unknown setting [{section}] {key}")
                cfg.values[dotted] = _coerce(setting, value, str(resolved))
                cfg.source[dotted] = str(resolved)

    for dotted, value in (overrides or {}).items():
        if value is None:
            continue
        setting = next((s for s in SETTINGS if s.dotted == dotted), None)
        if setting is None:
            raise ConfigError(f"unknown setting {dotted}")
        cfg.values[dotted] = _coerce(setting, value, "command line")
        cfg.source[dotted] = "command line"
    return cfg


_ACTIVE: Config | None = None


def set_active(cfg: Config) -> Config:
    """Make ``cfg`` the configuration cases read from."""
    global _ACTIVE
    _ACTIVE = cfg
    return cfg


def active() -> Config:
    if _ACTIVE is None:
        return set_active(load())
    return _ACTIVE


def value(section: str, key: str) -> Any:
    return active().get(section, key)


def render_template(cfg: Config | None = None) -> str:
    """The commented file ``config init`` writes."""
    cfg = cfg or load()
    lines = [
        "# ocppconform configuration.",
        "#",
        "# Every value the suite needs, with the default it would use if this key",
        "# were absent. Delete a line to fall back to that default. Values here are",
        "# overridden by the matching command-line flag.",
        "",
    ]
    current = None
    for setting in SETTINGS:
        if setting.section != current:
            if current is not None:
                lines.append("")
            lines.append(f"[{setting.section}]")
            current = setting.section
        default = cfg.get(setting.section, setting.key)
        lines.append(f"# {setting.help}")
        if setting.choices:
            lines.append(f"# one of: {', '.join(setting.choices)}")
        lines.append(f"{setting.key} = {_toml_literal(default)}")
    return "\n".join(lines) + "\n"


def _toml_literal(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, (list, tuple)):
        if value and isinstance(value[0], (list, tuple)):
            inner = ", ".join("[" + ", ".join(str(x) for x in row) + "]" for row in value)
            return f"[{inner}]"
        return "[" + ", ".join(_toml_literal(v) for v in value) + "]"
    if isinstance(value, dict):
        if not value:
            return "{}"
        body = ", ".join(f'"{k}" = {_toml_literal(v)}' for k, v in value.items())
        return "{ " + body + " }"
    escaped = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def header(cfg: Config) -> str:
    """One line saying where the settings came from and what they resolved to.

    Printed at the top of every run: a run that picks up a stray configuration file
    must say so, or a red result is a mystery.
    """
    source = str(cfg.path) if cfg.path else "defaults only (no configuration file found)"
    return (
        f"configuration: {source} | station {cfg.get('station', 'identity')} | "
        f"concurrency {cfg.get('run', 'concurrency')} | case timeout {cfg.get('run', 'case_timeout'):g}s"
    )


def describe(cfg: Config) -> str:
    """One line per setting: effective value and where it came from."""
    rows: list[str] = []
    current = None
    for setting in SETTINGS:
        if setting.section != current:
            rows.append("")
            rows.append(f"[{setting.section}]")
            current = setting.section
        origin = cfg.source[setting.dotted]
        shown = _toml_literal(cfg.get(setting.section, setting.key))
        rows.append(f"  {setting.key:32s} {shown:34s} ({origin})")
    header = f"configuration: {cfg.path}" if cfg.path else "configuration: defaults only (no file found)"
    return "\n".join([header, *rows]) + "\n"
