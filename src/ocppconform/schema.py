"""Validation against the official OCPP 2.0.1 JSON schemas.

The schemas in ``ocppconform/schemas`` are the unmodified OCPP 2.0.1 message
schemas (see ``schemas/NOTICE.md`` for provenance).  They are draft-06 documents
that only use a small keyword set, so a compact validator is enough and the
suite stays dependency free.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

SCHEMA_DIR = Path(__file__).parent / "schemas"

_JSON_TYPES = {
    "object": dict,
    "array": list,
    "string": str,
    "boolean": bool,
}


def _json_type(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    return type(value).__name__


def _type_matches(expected: str, value: Any) -> bool:
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "null":
        return value is None
    py = _JSON_TYPES.get(expected)
    return py is not None and isinstance(value, py)


def _resolve_pointer(root: dict, ref: str) -> dict:
    if not ref.startswith("#/"):
        raise ValueError(f"only local JSON pointers are supported, got {ref!r}")
    node: Any = root
    for raw in ref[2:].split("/"):
        token = raw.replace("~1", "/").replace("~0", "~")
        node = node[token]
    return node


def _validate(node: dict, value: Any, path: str, errors: list[str], root: dict, depth: int = 0) -> None:
    if depth > 60:
        return
    if "$ref" in node:
        _validate(_resolve_pointer(root, node["$ref"]), value, path, errors, root, depth + 1)
        return
    where = path or "$"
    expected_type = node.get("type")
    if expected_type and not _type_matches(expected_type, value):
        errors.append(f"{where}: expected {expected_type}, got {_json_type(value)}")
        return
    if "enum" in node and value not in node["enum"]:
        errors.append(f"{where}: {value!r} is not one of {node['enum']}")
    if isinstance(value, dict):
        for name in node.get("required", []):
            if name not in value:
                errors.append(f"{where}: missing required field {name!r}")
        properties = node.get("properties", {})
        additional = node.get("additionalProperties", True)
        for name, item in value.items():
            child = f"{path}.{name}" if path else name
            if name in properties:
                _validate(properties[name], item, child, errors, root, depth + 1)
            elif additional is False:
                errors.append(f"{where}: unexpected field {name!r}")
            elif isinstance(additional, dict):
                _validate(additional, item, child, errors, root, depth + 1)
    if isinstance(value, list):
        items = node.get("items")
        if isinstance(items, dict):
            for index, item in enumerate(value):
                _validate(items, item, f"{path}[{index}]", errors, root, depth + 1)
        if "minItems" in node and len(value) < node["minItems"]:
            errors.append(f"{where}: needs at least {node['minItems']} items, got {len(value)}")
        if "maxItems" in node and len(value) > node["maxItems"]:
            errors.append(f"{where}: allows at most {node['maxItems']} items, got {len(value)}")
    if isinstance(value, str):
        if "maxLength" in node and len(value) > node["maxLength"]:
            errors.append(f"{where}: longer than {node['maxLength']} characters")
        if "minLength" in node and len(value) < node["minLength"]:
            errors.append(f"{where}: shorter than {node['minLength']} characters")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in node and value < node["minimum"]:
            errors.append(f"{where}: below minimum {node['minimum']}")
        if "maximum" in node and value > node["maximum"]:
            errors.append(f"{where}: above maximum {node['maximum']}")


class SchemaStore:
    """Loads OCPP 2.0.1 schemas by message name and validates payloads."""

    def __init__(self, directory: Path | str | None = None) -> None:
        self.directory = Path(directory) if directory else SCHEMA_DIR
        self._cache: dict[str, dict] = {}

    def names(self) -> list[str]:
        return sorted(p.stem for p in self.directory.glob("*.json"))

    def schema(self, message_name: str) -> dict:
        if message_name not in self._cache:
            path = self.directory / f"{message_name}.json"
            if not path.exists():
                raise KeyError(f"no schema named {message_name!r} in {self.directory}")
            self._cache[message_name] = json.loads(path.read_text(encoding="utf-8"))
        return self._cache[message_name]

    def validate(self, message_name: str, payload: Any) -> list[str]:
        """Return a list of human-readable violations; empty means valid."""
        root = self.schema(message_name)
        errors: list[str] = []
        _validate(root, payload, "", errors, root)
        return errors

    def is_valid(self, message_name: str, payload: Any) -> bool:
        return not self.validate(message_name, payload)
