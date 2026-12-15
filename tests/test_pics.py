"""Capability declarations: what a case needs, and what a declaration leaves out."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from ocppconform import pics
from ocppconform.cases import all_cases


class PicsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())

    def test_core_is_always_declared(self) -> None:
        path = self.dir / "p.toml"
        path.write_text('[features]\ncore = false\nsmart_charging = true\n', encoding="utf-8")
        declaration = pics.load(path)
        # Core is mandatory in the official process; a station without it is not a station.
        self.assertTrue(declaration.declares("core"))
        self.assertTrue(declaration.declares("smart_charging"))
        self.assertFalse(declaration.declares("advanced_security"))

    def test_every_case_needs_core(self) -> None:
        for case in all_cases():
            self.assertIn("core", pics.required_features(case), case.id)

    def test_block_feature_is_attached(self) -> None:
        for case in all_cases():
            if (case.block or "").upper() in pics.BLOCK_FEATURES:
                self.assertIn(pics.BLOCK_FEATURES[case.block.upper()], pics.required_features(case), case.id)

    def test_core_only_declaration_leaves_optional_cases_out(self) -> None:
        path = self.dir / "p.toml"
        path.write_text(pics.render_template(), encoding="utf-8")
        selection = pics.select(all_cases(), pics.load(path))
        self.assertEqual(len(selection.selected) + len(selection.untestable), len(all_cases()))
        self.assertTrue(selection.untestable)
        for case_id, reason in selection.untestable:
            self.assertTrue(reason.startswith("needs "), case_id)

    def test_full_declaration_leaves_nothing_out(self) -> None:
        path = self.dir / "p.toml"
        body = "\n".join(f"{name} = true" for name in pics.FEATURES)
        path.write_text(f"[features]\n{body}\n", encoding="utf-8")
        selection = pics.select(all_cases(), pics.load(path))
        self.assertEqual(selection.untestable, [])
        self.assertEqual(len(selection.selected), len(all_cases()))

    def test_unknown_capability_is_named(self) -> None:
        path = self.dir / "p.toml"
        path.write_text("[features]\nsomething_new = true\n", encoding="utf-8")
        with self.assertRaises(SystemExit) as caught:
            pics.load(path)
        self.assertIn("something_new", str(caught.exception))

    def test_json_declaration(self) -> None:
        path = self.dir / "p.json"
        path.write_text('{"station": {"vendor": "V", "model": "M"}, "features": {"smart_charging": true}}', encoding="utf-8")
        declaration = pics.load(path)
        self.assertEqual(declaration.vendor, "V")
        self.assertTrue(declaration.declares("smart_charging"))


if __name__ == "__main__":
    unittest.main()
