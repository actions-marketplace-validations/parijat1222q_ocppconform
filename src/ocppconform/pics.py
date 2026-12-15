"""Declared capabilities, and which cases a declaration actually owes.

The official process asks a vendor to fill in a PICS before a lab tests the
product. That document is an Excel file which the Open Charge Alliance converts
into an instance-specific import file (https://toolbox.octt.openchargealliance.org/pics),
so it is not something a tool can read reliably. This module therefore ships its
own capability file, documented below, and says so rather than pretending to parse
OCA's spreadsheet.

The point is the same as the PICS's: a case that tests a feature the product does
not claim should not be reported as a failure, and should not be hidden either. It
is reported by case ID, with the capability it needs, so a reader can see exactly
what the declaration left untested.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .case import Case
from .config import parse_toml

#: Capabilities a charge point can declare. Core is the only one OCA requires.
FEATURES: dict[str, str] = {
    "core": "Booting, authorization, configuration, transactions, remote control, basic security.",
    "advanced_security": "TLS with client certificates, certificate management, signed firmware.",
    "smart_charging": "Charging profiles and their stacking.",
    "iso15118_pnc": "ISO 15118 Plug and Charge.",
    "reservations": "Reservations.",
    "local_auth_list": "A local authorization list the station keeps.",
    "display_message": "Display messages on the station.",
    "tariff_cost": "Tariff and cost reporting.",
    "data_transfer": "Vendor-specific data transfer.",
    "meter_values": "Meter values, sampled and clock-aligned.",
}

#: Blocks that exist only for one optional capability. Everything else is core
#: unless a case's own text names an optional feature.
BLOCK_FEATURES: dict[str, str] = {
    "K": "smart_charging",
    "M": "advanced_security",
    "P": "data_transfer",
    "J": "meter_values",
}

#: Text that marks a case as needing a capability, checked against the case title,
#: purpose and Part 6 reference. The first match wins, so the more specific
#: capabilities come first.
KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("iso15118_pnc", ("plug and charge", "iso 15118", "15118", "pnc", "contract certificate")),
    ("advanced_security", (
        "certificate", "tls", "security profile 2", "security profile 3", "client certificate",
        "ocsp", "csr", "sign certificate", "signed firmware",
    )),
    ("smart_charging", ("charging profile", "smart charging", "composite schedule", "charging schedule")),
    ("reservations", ("reservation",)),
    ("local_auth_list", ("local authorization list", "local auth list")),
    ("display_message", ("display message", "message content")),
    ("tariff_cost", ("tariff", "cost updated", "total cost")),
    ("data_transfer", ("data transfer",)),
    ("meter_values", ("meter value", "sampled", "clock-aligned", "clock aligned")),
)


def required_features(case: Case) -> set[str]:
    """The capabilities a case needs, from its block and its own text."""
    needed = {"core"}
    block = (case.block or "").upper()
    if block in BLOCK_FEATURES:
        needed.add(BLOCK_FEATURES[block])
    haystack = " ".join(
        str(part).lower()
        for part in (case.title, case.purpose, case.part6, case.preconditions or "")
        if part
    )
    for feature, words in KEYWORDS:
        if any(word in haystack for word in words):
            needed.add(feature)
            break
    return needed


@dataclass
class Declaration:
    """What the product claims it can do."""

    features: dict[str, bool] = field(default_factory=dict)
    path: Path | None = None
    vendor: str = ""
    model: str = ""
    notes: str = ""

    def declares(self, feature: str) -> bool:
        if feature == "core":
            return True  # Core is mandatory; a station that lacks it is not a station.
        return bool(self.features.get(feature, False))

    @property
    def declared(self) -> list[str]:
        return [name for name in FEATURES if self.declares(name)]

    def to_dict(self) -> dict[str, Any]:
        return {
            "vendor": self.vendor,
            "model": self.model,
            "notes": self.notes,
            "features": {name: self.declares(name) for name in FEATURES},
        }


def load(path: str | Path) -> Declaration:
    """Read a capability file (TOML or JSON)."""
    target = Path(path)
    text = target.read_text(encoding="utf-8")
    if target.suffix == ".json":
        data = json.loads(text)
    else:
        data = parse_toml(text, str(target))
    if not isinstance(data, dict):
        raise SystemExit(f"{target}: the file must contain a table")
    body = data.get("features", data)
    if not isinstance(body, dict):
        raise SystemExit(f"{target}: [features] must be a table")
    unknown = [name for name in body if name not in FEATURES]
    if unknown:
        raise SystemExit(f"{target}: unknown capability {', '.join(sorted(unknown))}; known: {', '.join(FEATURES)}")
    info = data.get("station", {}) if isinstance(data.get("station", {}), dict) else {}
    if "notes" in body:  # a note written inside [features] by an older template
        body = {k: v for k, v in body.items() if k != "notes"}
    return Declaration(
        features={name: bool(body.get(name, name == "core")) for name in FEATURES},
        path=target,
        vendor=str(info.get("vendor", "")),
        model=str(info.get("model", "")),
        notes=str(data.get("notes", "")),
    )


def render_template() -> str:
    lines = [
        "# Capability declaration, the input the PICS serves in the official process.",
        "#",
        "# The official PICS is an Excel file the Open Charge Alliance converts into an",
        "# OCTT import file, so this is a declaration of our own with the same purpose:",
        "# say what the product claims, so the suite can report precisely which cases the",
        "# claim leaves untested instead of calling them failures or hiding them.",
        "",
        "[station]",
        'vendor = ""',
        'model = ""',
        'notes = ""',
        "",
        "[features]",
    ]
    for name, help_text in FEATURES.items():
        lines.append(f"# {help_text}")
        lines.append(f"{name} = {'true' if name == 'core' else 'false'}")
    return "\n".join(lines) + "\n"


@dataclass
class Selection:
    selected: list[Case]
    untestable: list[tuple[str, str]]  # (case id, why)

    def to_dict(self) -> dict[str, Any]:
        return {
            "selected": [case.id for case in self.selected],
            "untestable": [{"id": case_id, "reason": reason} for case_id, reason in self.untestable],
        }


def select(cases: list[Case], declaration: Declaration) -> Selection:
    """Split the registry into the cases the declaration owes and the rest."""
    selected: list[Case] = []
    untestable: list[tuple[str, str]] = []
    for case in cases:
        missing = sorted(f for f in required_features(case) if not declaration.declares(f))
        if missing:
            untestable.append((case.id, f"needs {', '.join(missing)}"))
        else:
            selected.append(case)
    return Selection(selected=selected, untestable=untestable)


def explain(cases: list[Case]) -> str:
    """Why each case needs what it needs, so the mapping is auditable."""
    lines = ["case          features                       block  title"]
    for case in cases:
        needed = ", ".join(sorted(required_features(case)))
        lines.append(f"{case.id:13s} {needed:30s} {case.block or '?':6s} {case.title}")
    return "\n".join(lines) + "\n"
