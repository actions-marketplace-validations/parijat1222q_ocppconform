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


if __name__ == "__main__":
    unittest.main()
