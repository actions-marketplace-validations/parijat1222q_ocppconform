"""The validator's date-time format and its combinators.

The official 2.0.1 documents use ``format: date-time`` on every timestamp and no
combinators, so a compact validator that ignored both still passed every shipped case
while accepting a payload that says ``"yesterday"`` where a timestamp belongs.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from ocppconform.schema import SchemaStore

GOOD = "2026-12-19T04:00:00Z"
WITH_OFFSET = "2026-12-19T09:30:00+05:30"
WITH_FRACTION = "2026-12-19T04:00:00.123Z"


def _boot_response(current_time: str) -> dict:
    return {"currentTime": current_time, "interval": 300, "status": "Accepted"}


class DateTimeFormatTest(unittest.TestCase):
    def setUp(self) -> None:
        self.schemas = SchemaStore()

    def test_the_timestamp_the_suite_sends_is_accepted(self) -> None:
        for value in (GOOD, WITH_OFFSET, WITH_FRACTION):
            self.assertEqual(self.schemas.validate("BootNotificationResponse", _boot_response(value)), [])

    def test_a_timestamp_that_is_not_a_date_time_is_rejected(self) -> None:
        for value in ("yesterday", "", "2026-12-19", "2026-12-19T04:00:00", "2026-13-19T04:00:00Z", "04:00:00Z"):
            errors = self.schemas.validate("BootNotificationResponse", _boot_response(value))
            self.assertTrue(errors, f"{value!r} was accepted as a timestamp")
            self.assertIn("RFC 3339", errors[0])


def _store(documents: dict[str, dict]) -> SchemaStore:
    directory = tempfile.mkdtemp()
    for name, document in documents.items():
        Path(directory, f"{name}.json").write_text(json.dumps(document), encoding="utf-8")
    return SchemaStore(directory)


class CombinatorTest(unittest.TestCase):
    def test_all_of_checks_every_part(self) -> None:
        schemas = _store(
            {"Thing": {"type": "object", "allOf": [{"required": ["a"]}, {"required": ["b"]}]}}
        )
        self.assertEqual(schemas.validate("Thing", {"a": 1, "b": 2}), [])
        errors = schemas.validate("Thing", {"a": 1})
        self.assertTrue(any("missing required field 'b'" in error for error in errors), errors)

    def test_any_of_needs_one_matching_form(self) -> None:
        schemas = _store(
            {"Thing": {"anyOf": [{"type": "string"}, {"type": "integer"}]}}
        )
        self.assertEqual(schemas.validate("Thing", "text"), [])
        self.assertEqual(schemas.validate("Thing", 7), [])
        errors = schemas.validate("Thing", {"a": 1})
        self.assertTrue(any("matches none" in error for error in errors), errors)

    def test_one_of_needs_exactly_one(self) -> None:
        schemas = _store(
            {"Thing": {"oneOf": [{"type": "string"}, {"type": "integer"}]}}
        )
        self.assertEqual(schemas.validate("Thing", 7), [])
        self.assertEqual(schemas.validate("Thing", "text"), [])
        errors = schemas.validate("Thing", 7.5)
        self.assertTrue(any("matches 0 of the 2" in error for error in errors), errors)

    def test_one_of_rejects_a_value_that_matches_two_forms(self) -> None:
        schemas = _store(
            {"Thing": {"oneOf": [{"type": "number"}, {"type": "integer"}]}}
        )
        errors = schemas.validate("Thing", 7)
        self.assertTrue(any("matches 2 of the 2" in error for error in errors), errors)

    def test_not_forbids_a_form(self) -> None:
        schemas = _store(
            {"Thing": {"not": {"type": "string"}}}
        )
        self.assertEqual(schemas.validate("Thing", 7), [])
        errors = schemas.validate("Thing", "text")
        self.assertTrue(any("forbids" in error for error in errors), errors)

    def test_if_then_else_picks_one_branch(self) -> None:
        schemas = _store(
            {
                "Thing": {
                    "if": {"required": ["kind"], "properties": {"kind": {"enum": ["meter"]}}},
                    "then": {"required": ["reading"]},
                    "else": {"required": ["note"]},
                }
            }
        )
        self.assertEqual(schemas.validate("Thing", {"kind": "meter", "reading": 3}), [])
        errors = schemas.validate("Thing", {"kind": "meter"})
        self.assertTrue(any("missing required field 'reading'" in error for error in errors), errors)
        self.assertEqual(schemas.validate("Thing", {"note": "hello"}), [])
        errors = schemas.validate("Thing", {"kind": "other"})
        self.assertTrue(any("missing required field 'note'" in error for error in errors), errors)


if __name__ == "__main__":
    unittest.main()


class MultipleOfAndUriTest(unittest.TestCase):
    """Two keywords the vendored documents do not use, and a station's own schema would.

    The validator ignored both, so a payload with a value that is not a multiple of the step
    the schema names, or a URI with no scheme, passed as if it were well formed.
    """

    def _store(self, node: dict) -> SchemaStore:
        directory = Path(tempfile.mkdtemp())
        schema = {"$schema": "http://json-schema.org/draft-07/schema#", "type": "object", "properties": node}
        (directory / "TestRequest.json").write_text(json.dumps(schema), encoding="utf-8")
        return SchemaStore(directory)

    def test_a_value_that_is_not_a_multiple_is_rejected(self) -> None:
        store = self._store({"energy": {"type": "number", "multipleOf": 0.1}})
        self.assertEqual(store.validate("TestRequest", {"energy": 1.5}), [])
        self.assertTrue(store.validate("TestRequest", {"energy": 1.55}))

    def test_a_large_multiple_is_exact(self) -> None:
        # Float division drifted on magnitudes like this and called a multiple a non-multiple.
        store = self._store({"energy": {"type": "number", "multipleOf": 0.1}})
        self.assertEqual(store.validate("TestRequest", {"energy": 100000000.0}), [])
        self.assertEqual(store.validate("TestRequest", {"energy": 1e8}), [])

    def test_a_uri_with_no_scheme_is_rejected(self) -> None:
        store = self._store({"location": {"type": "string", "format": "uri"}})
        self.assertEqual(store.validate("TestRequest", {"location": "https://example.test/fw.bin"}), [])
        for value in ("fw.bin", "/firmware/fw.bin", "example.test/fw.bin", "://x", "http:not a uri", "http://x\r\nHeader: y"):
            self.assertTrue(store.validate("TestRequest", {"location": value}), value)
