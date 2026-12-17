"""The package must carry its own data files, or an install runs but cannot test."""

from __future__ import annotations

import unittest
from pathlib import Path

import ocppconform


PACKAGE = Path(ocppconform.__file__).resolve().parent


class PackageDataTest(unittest.TestCase):
    def test_certificates_are_inside_the_package(self) -> None:
        certs = PACKAGE / "certs"
        self.assertTrue(certs.is_dir(), f"{certs} is missing")
        for name in ("root-ca-1.pem", "chain-valid.pem", "cp-client.pem", "cp-client.key"):
            self.assertTrue((certs / name).is_file(), f"{name} is missing from the package")

    def test_schemas_are_inside_the_package(self) -> None:
        schemas = PACKAGE / "schemas"
        self.assertTrue(schemas.is_dir(), f"{schemas} is missing")
        self.assertTrue(list(schemas.glob("*.json")), "no JSON schemas in the package")

    def test_part6_inventory_is_inside_the_package(self) -> None:
        self.assertTrue((PACKAGE / "part6_inventory.json").is_file())


class DescriptionTest(unittest.TestCase):
    """What the package says it is has to match what it runs.

    The suite grew from one protocol to three, and the description a reader meets
    first, on `--help` and on the package page, kept saying 2.0.1. Both are now
    checked against the choices the `run` command actually accepts, so adding a
    fourth protocol cannot leave the description behind.
    """

    def protocols(self) -> list[str]:
        from ocppconform import cli

        parser = cli.build_parser()
        for action in parser._actions:
            for choice in getattr(action, "choices", {}) or {}:
                sub = action.choices[choice] if isinstance(action.choices, dict) else None
                if sub is None:
                    continue
                for sub_action in sub._actions:
                    if sub_action.dest == "protocol":
                        return list(sub_action.choices)
        self.fail("no --protocol option found in the CLI")

    def test_the_cli_description_names_every_protocol(self) -> None:
        from ocppconform import cli

        description = cli.build_parser().description or ""
        for protocol in self.protocols():
            with self.subTest(protocol=protocol):
                self.assertIn(protocol, description)

    def test_the_package_description_names_every_protocol(self) -> None:
        text = (PACKAGE.parent.parent / "pyproject.toml").read_text(encoding="utf-8")
        line = next(row for row in text.splitlines() if row.startswith("description ="))
        for protocol in self.protocols():
            with self.subTest(protocol=protocol):
                self.assertIn(protocol, line)


if __name__ == "__main__":
    unittest.main()
