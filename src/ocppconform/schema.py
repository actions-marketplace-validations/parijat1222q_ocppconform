"""Validation against the official OCPP 2.0.1 JSON schemas.

The schemas in ``ocppconform/schemas`` are the unmodified OCPP 2.0.1 message
schemas (see ``schemas/NOTICE.md`` for provenance).  They are draft-06 documents
that only use a small keyword set, so a compact validator is enough and the
suite stays dependency free.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

SCHEMA_DIR = Path(__file__).parent / "schemas"
#: The OCPP 2.1 message schemas, vendored beside the 2.0.1 set. 2.1 changed shared
#: types and added 26 actions, so a 2.1 payload checked against the 2.0.1 files is
#: checked against the wrong document.
SCHEMA21_DIR = Path(__file__).parent / "schemas21"
#: The OCPP 1.6J message schemas, the 56 files the specification package ships (see
#: ``schemas16/NOTICE.md``). 1.6 names them after the action, without a Request suffix:
#: ``Authorize.json`` is the request payload and ``AuthorizeResponse.json`` the answer.
SCHEMA16_DIR = Path(__file__).parent / "schemas16"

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


#: RFC 3339, which is what OCPP's ``date-time`` means: a date, a time, and an offset.
_DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$")


def _is_multiple(value: float, multiple: float) -> bool:
    """Whether ``value`` is an exact multiple of ``multiple``, in decimal arithmetic."""
    from decimal import Decimal, InvalidOperation

    try:
        step = Decimal(str(multiple))
        if step == 0:
            return True
        return Decimal(str(value)) % step == 0
    except (InvalidOperation, ValueError):
        return True


def _is_uri(value: str) -> bool:
    """Whether a string is an absolute URI: a scheme, then something after the colon.

    RFC 3986's full grammar is not the point here; a station that sends a bare path or a
    placeholder with no scheme is, and that is what this refuses.
    """
    scheme, _, rest = value.partition(":")
    if not rest or not scheme:
        return False
    if not scheme[0].isalpha():
        return False
    if not all(character.isalnum() or character in "+-." for character in scheme):
        return False
    # No whitespace or control characters anywhere after the colon: a location that carries a
    # newline is a header-injection shape, and "http:not a valid uri" is not a URI at all.
    return not any(character.isspace() or ord(character) < 0x20 or ord(character) == 0x7F for character in rest)


def _is_datetime(value: str) -> bool:
    if not _DATETIME.match(value):
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def _sub_errors(node: dict, value: Any, path: str, root: dict, depth: int) -> list[str]:
    """The violations a subschema reports on its own, for the combinators."""
    inner: list[str] = []
    _validate(node, value, path, inner, root, depth + 1)
    return inner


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
    # Combinators: a document that uses them was accepted without being checked, so a
    # payload that satisfied none of the alternatives still passed.
    for subschema in node.get("allOf", []) or []:
        _validate(subschema, value, path, errors, root, depth + 1)
    if "anyOf" in node:
        if all(_sub_errors(sub, value, path, root, depth) for sub in node["anyOf"]):
            errors.append(f"{where}: matches none of the {len(node['anyOf'])} allowed forms")
    if "oneOf" in node:
        matches = sum(1 for sub in node["oneOf"] if not _sub_errors(sub, value, path, root, depth))
        if matches != 1:
            errors.append(f"{where}: matches {matches} of the {len(node['oneOf'])} allowed forms, needs exactly one")
    if "not" in node and not _sub_errors(node["not"], value, path, root, depth):
        errors.append(f"{where}: matches a form the schema forbids")
    if "if" in node:
        branch = "then" if not _sub_errors(node["if"], value, path, root, depth) else "else"
        if branch in node:
            _validate(node[branch], value, path, errors, root, depth + 1)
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
        if node.get("format") == "date-time" and not _is_datetime(value):
            errors.append(f"{where}: {value!r} is not an RFC 3339 date-time")
        if node.get("format") == "uri" and not _is_uri(value):
            errors.append(f"{where}: {value!r} is not an absolute URI")
        if "maxLength" in node and len(value) > node["maxLength"]:
            errors.append(f"{where}: longer than {node['maxLength']} characters")
        if "minLength" in node and len(value) < node["minLength"]:
            errors.append(f"{where}: shorter than {node['minLength']} characters")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in node and value < node["minimum"]:
            errors.append(f"{where}: below minimum {node['minimum']}")
        if "maximum" in node and value > node["maximum"]:
            errors.append(f"{where}: above maximum {node['maximum']}")
        multiple = node.get("multipleOf")
        if multiple:
            # A keyword the vendored schemas do not use today, and one a station's own schema
            # would: without it a value like 0.15 against multipleOf 0.1 passed silently. The
            # division is exact decimal, not float: 1e8 with multipleOf 0.1 drifted past a fixed
            # tolerance and a value that is a multiple came back as one that is not.
            if not _is_multiple(value, multiple):
                errors.append(f"{where}: {value!r} is not a multiple of {multiple!r}")


class SchemaStore:
    """Loads OCPP 2.0.1 schemas by message name and validates payloads."""

    def __init__(self, directory: Path | str | None = None, version: str | None = None) -> None:
        self.directory = Path(directory) if directory else SCHEMA_DIR
        #: Which document these schemas are, for the label a check prints.
        self.version = version or {
            "schemas21": "2.1",
            "schemas16": "1.6",
        }.get(self.directory.name, "2.0.1")
        self._cache: dict[str, dict] = {}

    def names(self) -> list[str]:
        return sorted(p.stem for p in self.directory.glob("*.json"))

    def one_way_actions(self) -> set[str]:
        """Actions the document defines as a SEND: a message with no Request and no Response.

        OCPP 2.1 sends a few messages one way (Part 4 section 4.1.6), and a schema file
        named for the action alone - ``NotifyPeriodicEventStream.json``, not
        ``...Request.json`` - is how the document says so. Deriving the set from the
        schemas rather than typing it out keeps a protocol that adds one from being missed.
        """
        names = set(self.names())
        return {
            name
            for name in names
            if not name.endswith(("Request", "Response"))
            and f"{name}Request" not in names
            and f"{name}Response" not in names
        }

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
