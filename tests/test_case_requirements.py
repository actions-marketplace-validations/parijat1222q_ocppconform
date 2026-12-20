"""The requirement a case cites is the one its own Part 6 table names.

The field had drifted: 206 of the 230 Part 6 (2023-06-30) cases cited a requirement from a
use case their table does not name, and sixteen cited ids Part 2 does not define at all. A
conformance report that tells a station engineer the wrong requirement is worse than one that
cites none, so the field is derived from the document here and held to it.
"""

import json
import re
import unittest
from pathlib import Path

from ocppconform.cases import all_cases

DATA = Path(__file__).resolve().parents[1] / "src" / "ocppconform"

#: Part 6 (2023-06-30) names these in a case's Requirement(s) line and Part 2 of 2.0.1 does
#: not define them. They stay exactly as the table gives them: the table is the authority for
#: what a case verifies, so the missing requirement is the document's gap, not the case's.
PART2_GAPS = {"E06.FR.17", "E07.FR.03", "E07.FR.13"}

#: Cases whose scenario Part 6 documents only as a CSMS table, identified by matching the table
#: name: the pointer follows the scenario to that table, and the requirements field stays the
#: station's own. Copying the table's Requirement(s) would be wrong, because what those lines
#: name are CSMS obligations - G05.FR.03 is "the CSMS SHALL respond with a NotifyEventResponse",
#: N09.FR.01 and N09.FR.04 are the CSMS setting the report flag and naming the customer, and
#: Table 385 names no requirement at all. This is a deliberate category, not a skip: a station
#: case cannot cite a CSMS obligation as the thing it verifies.
CSMS_SCENARIO = {
    "TC_G_20_CS": 347,
    "TC_N_29_CS": 380,
    "TC_N_34_CS": 385,
}

#: Cases that are a second implementation of a table another case already owns, so their field
#: is derived from that case's table. TC_C_100_CS's Test case name is word for word Table 101's,
#: which is TC_E_05_CS. Whether the suite should carry both is a question about the suite, not
#: about the citation, so the duplication is recorded here and not acted on.
DERIVED_FROM_TABLE_OF = {"TC_C_100_CS": "TC_E_05_CS"}

#: Cases in the 2.0.1 registry that name a Part 6 (2023-06-30) table whose number belongs to a
#: different case, so there is no Requirement(s) line that is theirs to copy. Their `part6`
#: field needs a look before their requirements can be derived, so they are listed here rather
#: than skipped: the list cannot grow without someone reading this comment.
TABLE_BELONGS_TO_ANOTHER_CASE = {
    "TC_B_19_CS",
    "TC_C_100_CS",
    "TC_C_14_CS",
    "TC_G_20_CS",
    "TC_K_15_CS",
    "TC_K_52_CS",
    "TC_N_29_CS",
    "TC_N_33_CS",
    "TC_N_34_CS",
}

#: The Edition 4 (2025-12-03) document is not vendored as text, so its Requirement(s) lines
#: cannot be read here. A case whose `part6` names it is recognised by that string and nothing
#: else; the 2.1 cases live in ocppconform.cases21 and are out of this file's scope for the
#: same reason - Part 2 of 2.1 is not vendored either.
EDITION4 = "Edition 4 (2025-12-03)"


def ids(text: str) -> list[str]:
    """The requirement ids in a Requirement(s) line, in the order the line gives them."""
    return [x.replace("_", ".") for x in re.findall(r"[A-Z]\d{2}[._]FR[._]\d+", text or "")]


class RequirementCitationsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.inventory = {
            entry["id"]: entry
            for entry in json.loads((DATA / "part6_inventory.json").read_text(encoding="utf-8"))
        }
        cls.part2 = set(json.loads((DATA / "part2_requirements.json").read_text(encoding="utf-8")))
        cls.cases = {case.id: case for case in all_cases()}

    def test_every_case_cites_exactly_the_requirements_its_table_names(self) -> None:
        wrong = []
        for case_id, entry in self.inventory.items():
            case = self.cases[case_id]
            table = ids(entry["requirements"])
            if table:
                if set(ids(case.requirements)) != set(table):
                    wrong.append((case_id, case.requirements, entry["requirements"]))
            elif (case.requirements or "").strip() != entry["requirements"].strip():
                # A table that names no id at all ("N/a", or prose): the field carries what the
                # table says, because that is the only statement the document makes about it.
                wrong.append((case_id, case.requirements, entry["requirements"]))
        self.assertEqual([], wrong, "these cases do not cite their own table's requirements")

    def test_every_cited_requirement_is_defined_in_part2(self) -> None:
        unknown = sorted(
            {
                requirement
                for entry in self.inventory.values()
                for requirement in ids(entry["requirements"])
                if requirement not in self.part2
            }
        )
        self.assertEqual(
            sorted(PART2_GAPS),
            unknown,
            "a table now names a requirement Part 2 does not define: record it in PART2_GAPS "
            "with the table that names it, do not drop it from the case",
        )

    def test_a_case_derived_from_another_cases_table_cites_it(self) -> None:
        wrong = []
        for case_id, owner in DERIVED_FROM_TABLE_OF.items():
            mine = set(ids(self.cases[case_id].requirements))
            theirs = set(ids(self.inventory[owner]["requirements"]))
            if mine != theirs:
                wrong.append((case_id, sorted(mine), sorted(theirs)))
        self.assertEqual([], wrong, "these cases must cite the table they are a second run of")

    def test_a_csms_scenario_keeps_its_own_requirement_and_points_at_the_csms_table(self) -> None:
        wrong = []
        for case_id, table in CSMS_SCENARIO.items():
            case = self.cases[case_id]
            pointer = f"Table {table}"
            if pointer not in (case.part6 or ""):
                wrong.append((case_id, case.part6, f"expected {pointer}"))
            if not ids(case.requirements):
                wrong.append((case_id, case.requirements, "expected the station's own requirement"))
        self.assertEqual([], wrong, "these cases point at their scenario's CSMS table")

    def test_every_case_either_has_a_table_or_names_its_own_document(self) -> None:
        unexplained = sorted(
            case_id
            for case_id, case in self.cases.items()
            if case_id not in self.inventory
            and case_id not in TABLE_BELONGS_TO_ANOTHER_CASE
            and case_id not in CSMS_SCENARIO
            and case_id not in DERIVED_FROM_TABLE_OF
            and EDITION4 not in (case.part6 or "")
        )
        self.assertEqual(
            [],
            unexplained,
            "a 2.0.1 case must have a Part 6 (2023-06-30) table in part6_inventory.json, name "
            f"{EDITION4}, or be listed in TABLE_BELONGS_TO_ANOTHER_CASE",
        )


if __name__ == "__main__":
    unittest.main()
