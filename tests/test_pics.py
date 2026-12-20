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
            self.assertTrue(
                reason.startswith("needs ") or reason.startswith("mandatory only in "),
                f"{case_id}: {reason}",
            )

    def test_no_declaration_leaves_out_a_core_mandatory_case(self) -> None:
        # The rule, stated as a property over every capability and profile combination a
        # template can express: Part 5's Core-mandatory list is not gated by a flag.
        from ocppconform import profiles

        path = self.dir / "p.toml"
        path.write_text(pics.render_template(), encoding="utf-8")
        declaration = pics.load(path)
        selection = pics.select(all_cases(), declaration)
        for case_id, reason in selection.untestable:
            found = profiles.obligation("2.0.1", case_id)
            if not found or found["requirement"] != profiles.MANDATORY:
                continue
            core = [row for row in found["profiles"] if row["profile"] == "Core"]
            self.assertFalse(core, f"{case_id} is mandatory in Core and was left out: {reason}")

    def test_a_core_mandatory_case_runs_even_with_its_capability_off(self) -> None:
        # TC_J_01 is mandatory in Core and the capability model files it under meter_values.
        # The flag cannot gate it: that is the defect the profile rule exists to close.
        path = self.dir / "p.toml"
        path.write_text("[features]\ncore = true\nmeter_values = false\n", encoding="utf-8")
        selection = pics.select(all_cases(), pics.load(path))
        selected = {case.id for case in selection.selected}
        self.assertIn("TC_J_01_CS", selected)
        self.assertIn("TC_E_29_CS", selected)
        # The conditional one in the same block is still gated by the flag.
        reasons = dict(selection.untestable)
        self.assertEqual("needs meter_values", reasons.get("TC_J_06_CS"))

    def test_a_case_mandatory_only_in_an_unclaimed_profile_is_left_out(self) -> None:
        # TC_K_37 is mandatory in Smart Charging and in no other profile.
        from ocppconform import profiles

        found = profiles.obligation("2.0.1", "TC_K_37_CS")
        self.assertEqual(["Smart Charging"], [row["profile"] for row in found["profiles"]])
        path = self.dir / "p.toml"
        body = "\n".join(f"{name} = true" for name in pics.FEATURES)
        path.write_text(f'[features]\n{body}\n\n[profiles]\n"Core" = true\n', encoding="utf-8")
        selection = pics.select(all_cases(), pics.load(path))
        reasons = dict(selection.untestable)
        self.assertIn("TC_K_37_CS", reasons)
        self.assertIn("Smart Charging", reasons["TC_K_37_CS"])
        self.assertNotIn("TC_K_37_CS", {case.id for case in selection.selected})

    def test_a_case_mandatory_in_a_claimed_profile_runs(self) -> None:
        path = self.dir / "p.toml"
        body = "\n".join(f"{name} = true" for name in pics.FEATURES)
        path.write_text(
            f'[features]\n{body}\n\n[profiles]\n"Core" = true\n"Smart Charging" = true\n',
            encoding="utf-8",
        )
        selection = pics.select(all_cases(), pics.load(path))
        self.assertIn("TC_K_37_CS", {case.id for case in selection.selected})

    def test_a_declaration_without_a_profile_table_claims_them_all(self) -> None:
        # Silence must not narrow a claim: a file written before the rule keeps every case
        # it used to run, and narrowing is written down.
        path = self.dir / "p.toml"
        body = "\n".join(f"{name} = true" for name in pics.FEATURES)
        path.write_text(f"[features]\n{body}\n", encoding="utf-8")
        declaration = pics.load(path)
        for name in pics.PROFILES:
            self.assertTrue(declaration.claims(name), name)
        selection = pics.select(all_cases(), declaration)
        self.assertEqual(selection.untestable, [])

    def test_an_unknown_profile_is_named(self) -> None:
        path = self.dir / "p.toml"
        path.write_text('[features]\ncore = true\n\n[profiles]\n"Gold" = true\n', encoding="utf-8")
        with self.assertRaises(SystemExit) as caught:
            pics.load(path)
        self.assertIn("Gold", str(caught.exception))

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
