"""The OCPP 2.1 schema set: that it is complete, and that a 2.1 run uses it.

Two things went wrong without these: the 2.1 runner inherited the 2.0.1 SchemaStore, so a
2.1 case validating a payload checked it against the wrong document; and nothing proved the
vendored set covered every action the 2.1 document has.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from ocppconform import runner21
from ocppconform.schema import SCHEMA21_DIR, SCHEMA_DIR, SchemaStore

ACTIONS = Path(__file__).resolve().parent.parent / "src" / "ocppconform" / "part21_actions.json"

#: One-way messages: a bare payload schema, no Request/Response pair. The 2.1 action list
#: in part21_actions.json is built from the Request schema file names, so a one-way
#: message is not in it and is named here instead.
ONE_WAY = {"NotifyPeriodicEventStream"}

#: Keywords the vendored files may use. A new one means the validator must learn it
#: before the schema is worth anything.
SUPPORTED = {
    "$schema", "$id", "comment", "definitions", "description", "javaType", "type",
    "properties", "required", "additionalProperties", "additionalItems", "enum", "$ref",
    "items", "minItems", "maxItems", "maxLength", "minLength", "minimum", "maximum",
    "format", "default", "allOf", "anyOf", "oneOf", "not", "if", "then", "else",
}


def _schema_keywords(node, seen: set[str]) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            seen.add(key)
            _schema_keywords(value, seen)
    elif isinstance(node, list):
        for item in node:
            _schema_keywords(item, seen)


class Schema21SetTest(unittest.TestCase):
    def setUp(self) -> None:
        self.actions = [entry["name"] for entry in json.loads(ACTIONS.read_text())["actions"]]
        self.files = sorted(p.name for p in SCHEMA21_DIR.glob("*.json"))

    def test_every_action_in_the_2_1_document_has_its_schemas(self) -> None:
        self.assertEqual(len(self.actions), 90)
        missing = []
        for action in self.actions:
            for kind in ("Request", "Response"):
                if f"{action}{kind}.json" not in self.files:
                    missing.append(f"{action}{kind}.json")
        for message in ONE_WAY:
            if f"{message}.json" not in self.files:
                missing.append(f"{message}.json")
        self.assertEqual(missing, [], f"the 2.1 set is missing {missing}")

    def test_the_set_holds_no_file_for_an_action_the_document_does_not_have(self) -> None:
        known = set(self.actions) | ONE_WAY
        extra = [
            name for name in self.files
            if not any(
                name == f"{action}.json" or name == f"{action}Request.json" or name == f"{action}Response.json"
                for action in known
            )
        ]
        # A one-way message ships as a bare payload schema, which is `{action}.json`.
        self.assertEqual(extra, [])

    def test_the_file_count_is_the_document_s_actions(self) -> None:
        # 90 actions, each a Request and a Response, plus the one-way message's payload.
        self.assertEqual(len(self.files), 90 * 2 + len(ONE_WAY))
        self.assertEqual(len(self.files), 181)

    def test_every_file_is_a_draft_06_ocpp_document(self) -> None:
        for name in self.files:
            document = json.loads((SCHEMA21_DIR / name).read_text(encoding="utf-8"))
            self.assertEqual(document.get("$schema"), "http://json-schema.org/draft-06/schema#", name)
            self.assertTrue(str(document.get("$id", "")).startswith("urn:OCPP:"), name)

    def test_the_files_use_only_keywords_the_validator_implements(self) -> None:
        seen: set[str] = set()
        for name in self.files:
            _schema_keywords(json.loads((SCHEMA21_DIR / name).read_text(encoding="utf-8")), seen)
        # Property names appear as keys too; they are not keywords. What matters is that
        # no JSON-Schema constraint keyword the validator ignores is in use.
        constraints = {
            "pattern", "patternProperties", "multipleOf", "exclusiveMinimum", "exclusiveMaximum",
            "uniqueItems", "contains", "minProperties", "maxProperties", "const", "propertyNames",
            "dependencies", "dependentRequired", "dependentSchemas", "unevaluatedProperties",
        }
        unsupported = constraints & seen
        self.assertEqual(unsupported, set(), f"the vendored schemas use keywords the validator ignores: {unsupported}")


class Runner21StoreTest(unittest.TestCase):
    def test_a_2_1_run_validates_against_the_2_1_set(self) -> None:
        self.assertEqual(runner21.SuiteRunner21.schema_directory, SCHEMA21_DIR)
        self.assertEqual(len(SchemaStore(runner21.SuiteRunner21.schema_directory).names()), 181)

    def test_a_2_1_only_field_validates_against_2_1_and_not_against_2_0_1(self) -> None:
        payload = {
            "eventType": "Updated",
            "timestamp": "2026-12-19T04:00:00Z",
            "triggerReason": "MeterValuePeriodic",
            "seqNo": 1,
            "transactionInfo": {"transactionId": "T1"},
            # A field OCPP 2.1 added to TransactionEventRequest and 2.0.1 does not have.
            "evseSleep": False,
        }
        self.assertEqual(SchemaStore(SCHEMA21_DIR).validate("TransactionEventRequest", payload), [])
        wrong = SchemaStore(SCHEMA_DIR).validate("TransactionEventRequest", payload)
        self.assertTrue(any("evseSleep" in error for error in wrong), wrong)

    def test_a_2_1_only_action_has_no_2_0_1_schema_at_all(self) -> None:
        with self.assertRaises(KeyError):
            SchemaStore(SCHEMA_DIR).schema("NotifySettlementRequest")
        self.assertEqual(
            SchemaStore(SCHEMA21_DIR).validate(
                "NotifySettlementRequest",
                {
                    "transactionId": "T1",
                    "pspRef": "PSP-1",
                    "status": "Settled",
                    "settlementAmount": 1.2,
                    "settlementTime": "2026-12-19T04:00:00Z",
                },
            ),
            [],
        )


if __name__ == "__main__":
    unittest.main()
