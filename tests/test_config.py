"""The configuration surface: defaults, files, overrides and the 3.10 TOML path."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from ocppconform import config


class ConfigTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self._toml = config._toml

    def tearDown(self) -> None:
        config._toml = self._toml

    def test_defaults_when_no_file(self) -> None:
        cfg = config.load(None)
        self.assertEqual(cfg.get("station", "identity"), "CP001")
        self.assertEqual(cfg.source["station.identity"], "default")
        # Concurrency defaults to "auto", whose meaning is the CPU count capped.
        # Assert the rule, never the value that happened to hold on one machine.
        self.assertEqual(
            cfg.get("run", "concurrency"),
            max(1, min(os.cpu_count() or 1, config.AUTO_CONCURRENCY_CAP)),
        )

    def test_part6_edition_defaults_to_3_and_takes_4(self) -> None:
        cfg = config.load(None)
        self.assertEqual(3, cfg.get("run", "part6_edition"))
        self.assertEqual("default", cfg.source["run.part6_edition"])
        cfg = config.load(None, overrides={"run.part6_edition": 4})
        self.assertEqual(4, cfg.get("run", "part6_edition"))
        self.assertEqual("command line", cfg.source["run.part6_edition"])

    def test_auto_concurrency_follows_the_documented_rule_on_any_machine(self) -> None:
        """A CI runner with 1, 4 or 16 cores must each get the documented value."""
        from unittest import mock

        for cpus in (1, 4, 16):
            with mock.patch.object(config.os, "cpu_count", return_value=cpus):
                expected = max(1, min(cpus, config.AUTO_CONCURRENCY_CAP))
                self.assertEqual(config.auto_concurrency(), expected, f"{cpus} cpus")
                self.assertEqual(config.load(None).get("run", "concurrency"), expected, f"{cpus} cpus")
                # An explicit value still wins over auto, whatever the machine has.
                cfg = config.load(None, overrides={"run.concurrency": 3})
                self.assertEqual(cfg.get("run", "concurrency"), 3, f"{cpus} cpus")

    def test_toml_file_and_command_line_override(self) -> None:
        path = self.dir / "ocppconform.toml"
        path.write_text('[station]\nidentity = "CP777"\n\n[run]\nconcurrency = 8\n', encoding="utf-8")
        cfg = config.load(path, overrides={"run.concurrency": 2})
        self.assertEqual(cfg.get("station", "identity"), "CP777")
        self.assertEqual(cfg.source["station.identity"], str(path))
        self.assertEqual(cfg.get("run", "concurrency"), 2)
        self.assertEqual(cfg.source["run.concurrency"], "command line")

    def test_json_config_needs_no_toml_parser(self) -> None:
        path = self.dir / "ocppconform.json"
        path.write_text(json.dumps({"station": {"identity": "CP9"}, "csms": {"boot_status": "Pending"}}), encoding="utf-8")
        config._toml = None  # a 3.10 box without tomli must still read JSON
        cfg = config.load(path)
        self.assertEqual(cfg.get("station", "identity"), "CP9")
        self.assertEqual(cfg.csms_config().boot_status, "Pending")

    def test_tomli_fallback_is_used_when_tomllib_is_absent(self) -> None:
        calls: list[str] = []

        class FakeTomli:
            @staticmethod
            def loads(text: str) -> dict:
                calls.append(text)
                return {"station": {"identity": "CP-FROM-TOMli".upper()}}

        config._toml = FakeTomli()
        path = self.dir / "ocppconform.toml"
        path.write_text('[station]\nidentity = "ignored by the fake"\n', encoding="utf-8")
        cfg = config.load(path)
        self.assertEqual(cfg.get("station", "identity"), "CP-FROM-TOMLI")
        self.assertEqual(len(calls), 1)

    def test_missing_parser_says_what_to_do(self) -> None:
        config._toml = None
        path = self.dir / "ocppconform.toml"
        path.write_text("[station]\nidentity = \"CP1\"\n", encoding="utf-8")
        with self.assertRaises(SystemExit) as caught:
            config.load(path)
        message = str(caught.exception)
        self.assertIn("tomli", message)
        self.assertIn("JSON", message)

    def test_unknown_setting_is_named(self) -> None:
        path = self.dir / "ocppconform.toml"
        path.write_text("[station]\nnot_a_setting = 1\n", encoding="utf-8")
        with self.assertRaises(SystemExit) as caught:
            config.load(path)
        self.assertIn("not_a_setting", str(caught.exception))

    def test_template_round_trips(self) -> None:
        template = config.render_template(config.load(None))
        path = self.dir / "generated.toml"
        path.write_text(template, encoding="utf-8")
        reloaded = config.load(path)
        fresh = config.load(None)
        for setting in config.SETTINGS:
            self.assertEqual(
                reloaded.get(setting.section, setting.key),
                fresh.get(setting.section, setting.key),
                f"{setting.dotted} changed when written and read back",
            )


if __name__ == "__main__":
    unittest.main()
