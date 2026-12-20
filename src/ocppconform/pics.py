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

#: The certification profiles of the Part 5 matrices, Core first. A declaration claims
#: profiles; a case mandatory in a claimed profile always runs, and a case mandatory only in
#: an unclaimed one is left out, which is legitimate. Capability flags filter the conditional
#: cases and nothing else: the old model mapped whole blocks onto optional capabilities, so a
#: vendor who turned advanced_security off silently dropped seventeen cases Part 5 makes
#: mandatory in Core.
PROFILES: dict[str, str] = {
    "Core": "Booting, authorization, configuration, transactions, remote control, basic security.",
    "Advanced Security": "TLS with client certificates, certificate management, signed firmware.",
    "Smart Charging": "Charging profiles and their stacking.",
    "ISO 15118 Support": "ISO 15118 smart charging and Plug and Charge.",
    "DER Control": "OCPP 2.1 DER control.",
    "Bidirectional Power Transfer": "OCPP 2.1 bidirectional power transfer.",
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
    """What the product claims it can do, and which profiles it is certifying for."""

    features: dict[str, bool] = field(default_factory=dict)
    #: Which Part 5 profiles the product is certifying for. Core is always claimed: it is
    #: mandatory in the official process, and a station without it is not a station.
    profiles: dict[str, bool] = field(default_factory=dict)
    path: Path | None = None
    vendor: str = ""
    model: str = ""
    notes: str = ""

    def declares(self, feature: str) -> bool:
        if feature == "core":
            return True  # Core is mandatory; a station that lacks it is not a station.
        return bool(self.features.get(feature, False))

    def claims(self, profile: str) -> bool:
        if profile == "Core":
            return True
        return bool(self.profiles.get(profile, False))

    @property
    def declared(self) -> list[str]:
        return [name for name in FEATURES if self.declares(name)]

    def to_dict(self) -> dict[str, Any]:
        return {
            "vendor": self.vendor,
            "model": self.model,
            "notes": self.notes,
            "features": {name: self.declares(name) for name in FEATURES},
            "profiles": {name: self.claims(name) for name in PROFILES},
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
    claimed = data.get("profiles", {})
    if claimed and not isinstance(claimed, dict):
        raise SystemExit(f"{target}: [profiles] must be a table")
    unknown_profiles = [name for name in claimed if name not in PROFILES]
    if unknown_profiles:
        raise SystemExit(
            f"{target}: unknown profile {', '.join(sorted(unknown_profiles))}; "
            f"known: {', '.join(PROFILES)}"
        )
    info = data.get("station", {}) if isinstance(data.get("station", {}), dict) else {}
    if "notes" in body:  # a note written inside [features] by an older template
        body = {k: v for k, v in body.items() if k != "notes"}
    # A file written before the profile rule says nothing about profiles, and the safe
    # reading of silence is every profile claimed: narrowing a claim must be written down,
    # because narrowing by omission would drop cases the vendor owes.
    declared_profiles = (
        {name: bool(claimed.get(name, name == "Core")) for name in PROFILES}
        if claimed
        else {name: True for name in PROFILES}
    )
    return Declaration(
        features={name: bool(body.get(name, name == "core")) for name in FEATURES},
        profiles=declared_profiles,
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
    lines.append("")
    lines.append("[profiles]")
    lines.append("# Which certification profiles this product is tested against.")
    lines.append("# A case Part 5 makes mandatory in Core always runs, whatever the flags above")
    lines.append("# say. A case mandatory only in a profile not claimed here is left out, and the")
    lines.append("# report says which profile it belongs to.")
    for name, help_text in PROFILES.items():
        lines.append(f"# {help_text}")
        lines.append(f'"{name}" = {"true" if name == "Core" else "false"}')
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


def select(cases: list[Case], declaration: Declaration, protocol: str = "2.0.1") -> Selection:
    """Split the registry into the cases the declaration owes and the rest.

    The rule is the one Part 5 states, and it is not "does the product declare the feature":

    - a case mandatory in Core always runs, and no capability flag can gate it;
    - a case conditional in Core runs when its declared capability is on;
    - a case mandatory in a claimed profile runs;
    - a case conditional in a claimed profile runs when its capability is on;
    - a case mandatory only in an unclaimed profile is left out, and that is legitimate.

    A protocol with no Part 5 matrix (1.6) has no profiles to reason from, so its cases are
    gated by capability alone, which is what this function did for every protocol before.
    """
    from . import profiles as profiles_mod

    selected: list[Case] = []
    untestable: list[tuple[str, str]] = []
    for case in cases:
        missing = sorted(f for f in required_features(case) if not declaration.declares(f))
        needs = f"needs {', '.join(missing)}" if missing else ""
        found = profiles_mod.obligation(protocol, case.id)
        if found is None or found.get("requirement") is None:
            if needs:
                untestable.append((case.id, needs))
            else:
                selected.append(case)
            continue
        listed = found["profiles"]
        core_mandatory = any(
            row["profile"] == "Core" and row["requirement"] == profiles_mod.MANDATORY
            for row in listed
        )
        if core_mandatory:
            selected.append(case)
            continue
        claimed = [row for row in listed if declaration.claims(row["profile"])]
        if not claimed:
            named = ", ".join(sorted({row["profile"] for row in listed}))
            untestable.append((case.id, f"mandatory only in {named}, which the declaration does not claim"))
            continue
        if any(row["requirement"] == profiles_mod.MANDATORY for row in claimed):
            selected.append(case)
            continue
        if needs:
            untestable.append((case.id, needs))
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
