"""The package must carry its own data files, or an install runs but cannot test."""

from __future__ import annotations

import unittest
from pathlib import Path

import ocppconform


PACKAGE = Path(ocppconform.__file__).resolve().parent
#: The checkout the tests run from. Not the package's own location: with the package
#: installed, that is site-packages, and pyproject.toml and README.md are not there.
ROOT = Path(__file__).resolve().parents[1]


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

    def test_the_2_1_schemas_are_inside_the_package_too(self) -> None:
        schemas = PACKAGE / "schemas21"
        self.assertTrue(schemas.is_dir(), f"{schemas} is missing")
        self.assertEqual(len(list(schemas.glob("*.json"))), 181, "the 2.1 schema set is incomplete")
        self.assertTrue((schemas / "NOTICE.md").is_file(), "the 2.1 set has no provenance notice")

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

    def test_the_ci_file_the_readme_names_exists(self) -> None:
        """The README says which workflow enforces the install path; that file must exist."""
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn(".github/workflows/ci.yml", readme)
        self.assertTrue((ROOT / ".github" / "workflows" / "ci.yml").is_file())

    def test_the_readme_opening_names_every_protocol(self) -> None:
        """The first paragraph is what a package page shows, so it cannot be one document."""
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        opening = text.split("## What this is")[0]
        for protocol in self.protocols():
            with self.subTest(protocol=protocol):
                self.assertIn(protocol, opening)

    def test_the_version_line_names_every_protocol(self) -> None:
        from ocppconform import cli

        version = next(
            action.version for action in cli.build_parser()._actions if action.dest == "version"
        )
        self.assertTrue(version)
        for protocol in self.protocols():
            with self.subTest(protocol=protocol):
                self.assertIn(protocol, version)

    def test_the_package_description_names_every_protocol(self) -> None:
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        line = next(row for row in text.splitlines() if row.startswith("description ="))
        for protocol in self.protocols():
            with self.subTest(protocol=protocol):
                self.assertIn(protocol, line)


class HelpTextTest(unittest.TestCase):
    """A help string that names a default has to name the default the code uses.

    `run --concurrency` said "(default 1)" while the configuration's
    `run.concurrency` starts at "auto", which is the CPU count capped at eight, and
    `--config` named one file where the loader tries three.
    """

    def help_for(self, option: str) -> str:
        from ocppconform import cli

        parser = cli.build_parser()
        for action in parser._actions:
            if not isinstance(action.choices, dict):
                continue
            for sub in action.choices.values():
                for sub_action in getattr(sub, "_actions", []):
                    if sub_action.dest == option.lstrip("-").replace("-", "_"):
                        return sub_action.help or ""
        self.fail(f"no --{option.lstrip('-')} option found")

    def test_concurrency_help_names_the_configured_default(self) -> None:
        from ocppconform.config import AUTO_CONCURRENCY_CAP

        help_text = self.help_for("--concurrency")
        self.assertIn("run.concurrency", help_text)
        self.assertIn("auto", help_text)
        self.assertIn(str(AUTO_CONCURRENCY_CAP), help_text)
        self.assertNotIn("default 1", help_text)

    def test_every_pics_and_config_option_explains_itself(self) -> None:
        from ocppconform import cli

        parser = cli.build_parser()
        for action in parser._actions:
            if not isinstance(action.choices, dict):
                continue
            for name in ("pics", "config"):
                if name not in action.choices:
                    continue
                for sub_action in action.choices[name]._actions:
                    if not isinstance(sub_action.choices, dict):
                        continue
                    for sub_name, sub in sub_action.choices.items():
                        for option in getattr(sub, "_actions", []):
                            if option.dest in (None, "help"):
                                continue
                            with self.subTest(command=f"{name} {sub_name} {option.dest}"):
                                self.assertTrue((option.help or "").strip(), f"{option.dest} has no help")

    def test_pics_init_refuses_to_overwrite_without_force(self) -> None:
        import tempfile
        from pathlib import Path as _Path

        with tempfile.TemporaryDirectory() as tmp:
            first = self.run_cli_in(tmp, "pics", "init")
            self.assertIn("wrote", first)
            second = self.run_cli_in(tmp, "pics", "init")
            self.assertIn("already exists", second)
            self.assertIn("--force", second)
            third = self.run_cli_in(tmp, "pics", "init", "--force")
            self.assertIn("wrote", third)
            self.assertTrue((_Path(tmp) / "ocppconform-pics.toml").is_file())

    def run_cli_in(self, directory: str, *args: str) -> str:
        import os
        import subprocess
        import sys

        root = ROOT
        env = dict(os.environ, PYTHONPATH=str(root / "src"))
        completed = subprocess.run(
            [sys.executable, "-m", "ocppconform", *args],
            cwd=directory,
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
        )
        return completed.stdout + completed.stderr

    def test_config_help_names_every_file_the_loader_tries(self) -> None:
        from ocppconform.config import FILENAMES

        help_text = self.help_for("--config")
        for name in FILENAMES:
            with self.subTest(name=name):
                self.assertIn(name, help_text)


class ProtocolListingTest(unittest.TestCase):
    """`list` and `faults` cover every protocol the suite runs, not only 2.0.1.

    Both commands printed the 2.0.1 cases and faults and took no arguments, so a
    2.1 or 1.6 user had no way to discover a case id or a fault name from the CLI at
    all, while `run`, `ci` and `fault-matrix` all accept --protocol.
    """

    def run_cli(self, *args: str) -> list[str]:
        import os
        import subprocess
        import sys

        root = ROOT
        env = dict(os.environ, PYTHONPATH=str(root / "src"))
        completed = subprocess.run(
            [sys.executable, "-m", "ocppconform", *args],
            cwd=str(root),
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        return [line for line in completed.stdout.splitlines() if line.strip()]

    def test_list_prints_every_protocols_cases(self) -> None:
        from ocppconform import runner16, runner21
        from ocppconform.cases import all_cases

        for protocol, registry in (
            ("2.0.1", all_cases()),
            ("2.1", runner21.register_all()),
            ("1.6", runner16.register_all()),
        ):
            with self.subTest(protocol=protocol):
                lines = self.run_cli("list", "--protocol", protocol)
                printed = {line.split()[1] for line in lines if line.startswith(("P6 ", "EXT "))}
                self.assertEqual(printed, {case.id for case in registry})

    def test_faults_prints_each_protocols_faults(self) -> None:
        from ocppconform import cli

        for protocol in ("2.0.1", "2.1", "1.6"):
            with self.subTest(protocol=protocol):
                printed = {line.split()[0] for line in self.run_cli("faults", "--protocol", protocol)}
                self.assertEqual(printed, set(cli._faults_for(protocol)))


class NotesTest(unittest.TestCase):
    """A case note is one string, whatever the source wrote.

    Thirteen 2.1 cases wrote their note as a parenthesised tuple of two paragraphs,
    which reached the JSON report as an array of strings where every other case has a
    string, and printed as a Python tuple wherever it was rendered.
    """

    def test_every_note_is_a_string(self) -> None:
        from ocppconform import runner16, runner21
        from ocppconform.cases import all_cases

        registries = (("2.0.1", all_cases()), ("2.1", runner21.register_all()), ("1.6", runner16.register_all()))
        for protocol, registry in registries:
            for case in registry:
                with self.subTest(protocol=protocol, case=case.id):
                    self.assertIsInstance(case.notes, str)
                    self.assertNotIn("', '", case.notes)

    def test_a_multi_paragraph_note_keeps_its_paragraphs(self) -> None:
        from ocppconform import runner21

        case = next(case for case in runner21.register_all() if case.id == "TC_N_109_CS")
        self.assertIn("\n\n", case.notes)
        self.assertTrue(case.notes.startswith("The case runs in real time"))


if __name__ == "__main__":
    unittest.main()
