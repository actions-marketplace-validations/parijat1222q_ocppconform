"""The PICS reader runs the form's own selection rule, checked against a workbook built here.

No OCA workbook is committed: the reader is tested against a small workbook with the same
sheet layout, and against the form's own "Perform test for certification" column, which is
the check that matters - the reading has to agree with the form, not with an opinion.
"""

from __future__ import annotations

import tempfile
import unittest
import zipfile
from pathlib import Path

from ocppconform import pics_form


def _cell(ref: str, value: str) -> str:
    text = str(value).replace("&", "&amp;").replace("<", "&lt;")
    return f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>'


def _sheet(rows: list[list[str]]) -> str:
    body = []
    for row_index, row in enumerate(rows, start=1):
        cells = "".join(
            _cell(f"{chr(ord('A') + column)}{row_index}", value)
            for column, value in enumerate(row)
            if value not in (None, "")
        )
        body.append(f'<row r="{row_index}">{cells}</row>')
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(body)}</sheetData></worksheet>'
    )


def build_workbook(path: Path, sheets: dict[str, list[list[str]]]) -> None:
    names = list(sheets)
    workbook = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        "<sheets>"
        + "".join(
            f'<sheet name="{name}" sheetId="{index + 1}" r:id="rId{index + 1}"/>'
            for index, name in enumerate(names)
        )
        + "</sheets></workbook>"
    )
    relationships = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + "".join(
            f'<Relationship Id="rId{index + 1}" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            f'Target="worksheets/sheet{index + 1}.xml"/>'
            for index in range(len(names))
        )
        + "</Relationships>"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("xl/workbook.xml", workbook)
        archive.writestr("xl/_rels/workbook.xml.rels", relationships)
        for index, name in enumerate(names, start=1):
            archive.writestr(f"xl/worksheets/sheet{index}.xml", _sheet(sheets[name]))


class SelectionTest(unittest.TestCase):
    def workbook(self, *, smart_charging: str, c_30: str, aq_2: str) -> Path:
        directory = Path(tempfile.mkdtemp())
        path = directory / "pics.xlsx"
        build_workbook(
            path,
            {
                "Profile selection": [
                    ["Profile selection"],
                    ["Certification Profile", "Supported", "Description"],
                    ["Core", "Yes", ""],
                    ["Advanced Security", "Yes", ""],
                    ["Smart Charging", smart_charging, ""],
                    ["ISO 15118 Support", "No", ""],
                ],
                "Optional features": [
                    ["Optional features"],
                    ["Id", "Core Features", "Supported / Present"],
                    ["C-30", "Offline authorization", c_30],
                    ["C-61", "Security profile upgrade", "No"],
                ],
                "Additional questions": [
                    ["Additional questions"],
                    ["Id", "Question", "Answer"],
                    ["AQ-2", "Is the station offline capable?", aq_2],
                ],
                "Hardware Feature set": [
                    ["Hardware Feature set"],
                    ["HFS-8", "No. EVSEs", "1"],
                ],
                "Charging Station Testcases": [
                    ["The following list contains all test cases"],
                    [
                        "Testcase",
                        "Certification Profile",
                        "Name",
                        "Mandatory / Conditional",
                        "Feature ID",
                        "Feature Name",
                        "Status",
                        "Perform test for certification",
                    ],
                    ["TC_B_01_CS", "Core", "Boot", "Mandatory test for a mandatory feature", "", "", "", "True"],
                    ["TC_K_01_CS", "Smart Charging", "Profile", "Mandatory test for a mandatory feature", "", "", "", "False"],
                    ["TC_C_06_CS", "Core", "Auth", "Mandatory for optional feature", "NOT AQ-2 and C-30", "", "", "True"],
                    ["TC_B_41_CS", "Core", "Two EVSE", "Mandatory for optional feature", "HFS-8 > 1", "", "", "False"],
                ],
            },
        )
        return path

    def test_reads_the_declaration(self):
        sheets = pics_form.read_workbook(self.workbook(smart_charging="No", c_30="Yes", aq_2="No"))
        table = pics_form.declaration(sheets)
        self.assertTrue(table["Core"])
        self.assertFalse(table["Smart Charging"])
        self.assertTrue(table["C-30"])
        self.assertEqual(table["HFS-8"], "1")

    def test_selects_by_profile_and_feature_expression(self):
        sheets = pics_form.read_workbook(self.workbook(smart_charging="No", c_30="Yes", aq_2="No"))
        selection = pics_form.select(sheets)
        self.assertIn("TC_B_01_CS", selection.selected)
        self.assertIn("TC_K_01_CS", selection.not_selected)
        self.assertIn("TC_C_06_CS", selection.selected)
        self.assertIn("TC_B_41_CS", selection.not_selected)
        self.assertEqual(selection.gated_by_profile["TC_K_01_CS"], "Smart Charging")
        self.assertTrue(selection.agrees, selection.disagreements)

    def test_disagrees_with_the_form_when_the_form_is_wrong(self):
        path = self.workbook(smart_charging="No", c_30="Yes", aq_2="No")
        sheets = pics_form.read_workbook(path)
        # The form's own column says the case is not performed although the declaration
        # selects it: the reader must report the disagreement rather than follow the form.
        rows = sheets["Charging Station Testcases"]
        row = next(item for item in rows if item and item[0] == "TC_C_06_CS")
        row[7] = "False"
        selection = pics_form.select(sheets)
        self.assertIn("TC_C_06_CS", selection.disagreements)
        self.assertFalse(selection.agrees)

    def test_a_subtype_comparison_reads_the_declared_subtype(self):
        self.assertTrue(
            pics_form.evaluate(
                'NOT Product Subtype "Mode 1/2-only Charging Station"',
                {"Product Subtype": "AC Charging Station"},
            )
        )
        self.assertFalse(
            pics_form.evaluate(
                'NOT Product Subtype "Mode 1/2-only Charging Station"',
                {"Product Subtype": "Mode 1/2-only Charging Station"},
            )
        )

    def test_an_unanswered_identifier_is_undecided_not_false(self):
        self.assertIsNone(pics_form.evaluate("NOT C-99", {"C-30": True}))
        self.assertIsNone(pics_form.evaluate("C-99", {}))
        self.assertTrue(pics_form.evaluate("NOT C-30", {"C-30": False}))
        self.assertTrue(pics_form.evaluate("(C-30 or C-31) and AQ-2", {"C-30": False, "C-31": True, "AQ-2": True}))
        self.assertFalse(pics_form.evaluate("HFS-8 > 1", {"HFS-8": "1"}))
        self.assertTrue(pics_form.evaluate("HFS-8 > 1", {"HFS-8": "2"}))


if __name__ == "__main__":
    unittest.main()


class ScopingTest(unittest.TestCase):
    """A run scoped by a PICS workbook keeps the selected cases and reports the rest."""

    def setUp(self):
        from ocppconform import cli
        from ocppconform.case import Case

        self.cli = cli
        self.cases = [
            Case(id="TC_B_01_CS", title="Boot", part6="Table 1", purpose="", run=lambda ctx: None, block="B"),
            Case(id="TC_K_01_CS", title="Profile", part6="Table 2", purpose="", run=lambda ctx: None, block="K"),
            Case(id="TC_C_06_CS", title="Auth", part6="Table 3", purpose="", run=lambda ctx: None, block="C"),
            Case(id="TC_Z_99_CS", title="Not in the form", part6="", purpose="", run=lambda ctx: None, block="Z"),
        ]
        self.path = SelectionTest().workbook(smart_charging="No", c_30="Yes", aq_2="No")

    def test_keeps_only_the_selected_cases_and_reports_the_rest(self):
        selected, not_run, described = self.cli._apply_pics_form(self.cases, str(self.path), "skip")
        self.assertEqual([case.id for case in selected], ["TC_B_01_CS", "TC_C_06_CS"])
        self.assertEqual({row["id"] for row in not_run}, {"TC_K_01_CS", "TC_Z_99_CS"})
        reasons = {row["id"]: row["reason"] for row in not_run}
        self.assertIn("Smart Charging", reasons["TC_K_01_CS"])
        self.assertEqual(described["form"], "OCA PICS")
        self.assertEqual(described["selected_by_form"], 2)
        self.assertIn("TC_Z_99_CS", described["not_in_form"])

    def test_fail_policy_stops_the_run(self):
        with self.assertRaises(SystemExit) as caught:
            self.cli._apply_pics_form(self.cases, str(self.path), "fail")
        self.assertEqual(caught.exception.code, 2)
