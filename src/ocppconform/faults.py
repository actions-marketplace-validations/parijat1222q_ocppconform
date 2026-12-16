"""Deliberately broken charge-point behaviours used to prove the suite can fail.

Each fault is a single, named deviation from the reference behaviour.  A fault
declares the case and the check that must catch it, so ``ocppconform
fault-matrix`` can verify that the *right* assertion failed, not merely that
something did.

Most faults are wire-level: they name a message and a mutation of its payload,
which the reference charge point applies on its way out.  That keeps a fault to
one line in the case that owns it, and keeps the deviation honest - the charge
point really sends the broken message, the case really sees it.  Faults that are
not a payload shape (a station that never reboots, a cache that never expires)
are plain switches the reference charge point reads with
:meth:`Faults.on`.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field, fields, replace


@dataclass(frozen=True)
class FaultSpec:
    name: str
    description: str
    expected_case: str
    expected_check: str
    #: Message whose payload is mutated, when the fault is a payload deviation.
    action: str | None = None
    #: Mutation operations, applied in order. See :func:`apply_mutations`.
    mutate: tuple[str, ...] = ()
    #: "request" (charge point -> CSMS) or "response" (the charge point's answer).
    kind: str = "request"
    #: The switch the reference station reads, when it differs from the fault's own
    #: name. Two protocols can then each own a fault for the same station defect
    #: without one of them having to answer to the other's name.
    station_switch: str | None = None
    #: Which protocol's registry the fault belongs to. Stamped by the case decorator
    #: of that protocol, so a fault matrix for one document never runs another
    #: document's fault against a case that happens to share its id.
    protocol: str | None = None


#: Populated as the case modules are imported; ``build`` and the CLI read it.
CATALOGUE: dict[str, FaultSpec] = {}

#: Which protocols registered each fault. A 2.0.1 case and its 2.1 twin legitimately
#: share one fault definition, so a name can belong to more than one protocol; the
#: fault matrix for one document must not run another document's fault.
PROTOCOLS: dict[str, set[str]] = {}


def register(spec: FaultSpec) -> FaultSpec:
    known = CATALOGUE.get(spec.name)
    if known is not None and replace(known, protocol=None) != replace(spec, protocol=None):
        raise ValueError(f"fault {spec.name!r} is already registered with a different definition")
    CATALOGUE.setdefault(spec.name, spec)
    PROTOCOLS.setdefault(spec.name, set()).add(spec.protocol or "*")
    return spec


# ---------------------------------------------------------------------------
# Mutation engine
# ---------------------------------------------------------------------------
def _split_path(path: str) -> list[str | int]:
    parts: list[str | int] = []
    token = ""
    index = 0
    while index < len(path):
        char = path[index]
        if char == ".":
            if token:
                parts.append(token)
                token = ""
        elif char == "[":
            if token:
                parts.append(token)
                token = ""
            end = path.index("]", index)
            parts.append(int(path[index + 1 : end]))
            index = end
        else:
            token += char
        index += 1
    if token:
        parts.append(token)
    return parts


def _parse_value(raw: str):
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def _resolve(payload, path: str):
    node = payload
    parts = _split_path(path)
    for part in parts[:-1]:
        node = node[part]
    return node, parts[-1]


def apply_mutations(payload: dict, operations: tuple[str, ...] | list[str]) -> dict:
    """Apply ``op:path[=value]`` operations to a copy of ``payload``."""
    data = copy.deepcopy(payload)
    for operation in operations:
        op, _, rest = operation.partition(":")
        path, _, raw_value = rest.partition("=")
        if op == "drop":
            parent, key = _resolve(data, path)
            if isinstance(parent, list):
                if isinstance(key, int) and -len(parent) <= key < len(parent):
                    parent.pop(key)
            elif isinstance(parent, dict):
                parent.pop(key, None)
        elif op == "set":
            parent, key = _resolve(data, path)
            parent[key] = _parse_value(raw_value)
        elif op == "append":
            parent, key = _resolve(data, path)
            parent[key].append(_parse_value(raw_value))
        elif op == "dup":
            parent, key = _resolve(data, path)
            parent[key] = [parent[key][0], *parent[key]]
        elif op == "drop_all":
            parent, key = _resolve(data, path)
            parent[key] = []
        else:
            raise ValueError(f"unknown mutation operation {op!r} in {operation!r}")
    return data


# ---------------------------------------------------------------------------
# Runtime switches
# ---------------------------------------------------------------------------
@dataclass
class Faults:
    """The set of fault names active for one run."""

    names: frozenset[str] = field(default_factory=frozenset)

    def on(self, name: str) -> bool:
        """Whether a station switch is on: by fault name, or by the switch it reads."""
        if name in self.names:
            return True
        return any(
            CATALOGUE[enabled].station_switch == name
            for enabled in self.names
            if enabled in CATALOGUE
        )

    def any_enabled(self) -> bool:
        return bool(self.names)

    def enabled(self) -> list[str]:
        return sorted(self.names)

    def __bool__(self) -> bool:  # a bare `if faults` reads naturally
        return bool(self.names)

    # -- payload deviations ------------------------------------------------
    def _specs(self, action: str, kind: str) -> list[FaultSpec]:
        return [
            CATALOGUE[name]
            for name in self.names
            if name in CATALOGUE
            and CATALOGUE[name].action == action
            and CATALOGUE[name].kind == kind
            and CATALOGUE[name].mutate
        ]

    def mutate(self, action: str, payload: dict) -> dict:
        """Apply every active request-side mutation for ``action``."""
        for spec in self._specs(action, "request"):
            payload = apply_mutations(payload, spec.mutate)
        return payload

    def mutate_response(self, action: str, payload: dict) -> dict:
        for spec in self._specs(action, "response"):
            payload = apply_mutations(payload, spec.mutate)
        return payload


def build(names: list[str] | None) -> Faults:
    """Build a Faults set from fault names (unknown names raise KeyError)."""
    chosen = frozenset(names or [])
    unknown = sorted(chosen - set(CATALOGUE))
    if unknown:
        raise KeyError(f"unknown fault(s) {', '.join(unknown)}; known faults: {', '.join(sorted(CATALOGUE))}")
    return Faults(chosen)


def names() -> list[str]:
    return sorted(CATALOGUE)
