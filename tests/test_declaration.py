"""The product family declaration: what it rests on, and the four gates that refuse.

A declaration is the one artefact in this suite that could be mistaken for something with
authority, so the tests here are mostly about refusal: a red run, a different capability
declaration, a representative that is not a member, and an unsigned report behind a signed
declaration all have to stop it, with a sentence a technician can act on.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ocppconform import declaration, signoff, signing

ROOT = Path(__file__).resolve().parents[1]


def cli(*args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    return subprocess.run(
        [sys.executable, "-m", "ocppconform", *args],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
    )


class Family:
    def __init__(self, **overrides) -> None:
        self.data = {
            "family": "AC Home",
            "representative": "AC-7",
            "members": [
                {"model": "AC-7", "firmware_version": "1.4.2"},
                {"model": "AC-11"},
            ],
        }
        self.data.update(overrides)

    def write(self) -> Path:
        path = Path(tempfile.mkdtemp()) / "family.json"
        path.write_text(json.dumps(self.data), encoding="utf-8")
        return path


class FamilyFileTest(unittest.TestCase):
    def test_a_family_with_its_representative_reads(self):
        family = declaration.load_family(Family().write())
        self.assertEqual(family["representative"], "AC-7")
        self.assertEqual([m["model"] for m in family["members"]], ["AC-7", "AC-11"])

    def test_a_representative_that_is_not_a_member_is_refused(self):
        with self.assertRaises(declaration.DeclarationRefused) as caught:
            declaration.load_family(Family(representative="AC-99").write())
        self.assertIn("AC-99", str(caught.exception))

    def test_a_family_with_no_members_is_refused(self):
        with self.assertRaises(declaration.DeclarationRefused):
            declaration.load_family(Family(members=[]).write())

    def test_a_member_without_a_model_is_refused(self):
        with self.assertRaises(declaration.DeclarationRefused):
            declaration.load_family(Family(members=[{"firmware_version": "1.0"}]).write())


class DeclareTest(unittest.TestCase):
    """End to end through the command, because the gates live on that path."""

    def passing_run(self, *extra: str) -> Path:
        out = Path(tempfile.mkdtemp()) / "report"
        completed = cli("run", "--case", "TC_A_01_CS", "--out", str(out), *extra)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        return out

    def test_a_passing_signed_run_produces_a_declaration_that_verifies(self):
        key = Path(tempfile.mkdtemp()) / "key.hex"
        key.write_text(signing.new_seed().hex(), encoding="utf-8")
        out = self.passing_run("--sign-key", str(key))
        completed = cli(
            "declare", "--family", str(Family().write()), "--report", str(out), "--sign-key", str(key)
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        document = json.loads((out / "suite-declaration.json").read_text(encoding="utf-8"))
        self.assertEqual(document["family"], "AC Home")
        self.assertEqual(document["representative"]["model"], "AC-7")
        self.assertTrue(document["built_from"]["report"]["signed"])
        self.assertTrue(document["built_from"]["tool"]["commit"])
        self.assertEqual(signoff.verify_document(document), [])
        # The same limits in both formats, in the same words.
        markdown = (out / "suite-declaration.md").read_text(encoding="utf-8")
        for statement in declaration.CANNOT_SAY:
            self.assertIn(statement, markdown)
            self.assertIn(statement, json.dumps(document))
        verified = cli("verify", str(out))
        self.assertEqual(verified.returncode, 0, verified.stdout)
        self.assertIn("suite-declaration.json: verified", verified.stdout)

    def test_a_run_with_a_failure_is_refused(self):
        out = Path(tempfile.mkdtemp()) / "report"
        # TC_L_01_CS with its own fault injected: the case must fail, so the run is red.
        completed = cli(
            "run", "--case", "TC_L_01_CS", "--fault", "firmware_stops_after_download", "--out", str(out)
        )
        self.assertNotEqual(completed.returncode, 0)
        refused = cli("declare", "--family", str(Family().write()), "--report", str(out))
        self.assertEqual(refused.returncode, 2)
        self.assertIn("refused:", refused.stdout)
        self.assertIn("failing", refused.stdout)

    def test_a_capability_declaration_that_does_not_match_the_run_is_refused(self):
        out = self.passing_run()
        other = Path(tempfile.mkdtemp()) / "pics.toml"
        other.write_text("[capabilities]\n", encoding="utf-8")
        refused = cli("declare", "--family", str(Family().write()), "--report", str(out), "--pics", str(other))
        self.assertEqual(refused.returncode, 2)
        self.assertIn("capability declaration", refused.stdout)

    def test_signing_a_declaration_over_an_unsigned_report_is_refused(self):
        out = self.passing_run()
        key = Path(tempfile.mkdtemp()) / "key.hex"
        key.write_text(signing.new_seed().hex(), encoding="utf-8")
        refused = cli(
            "declare", "--family", str(Family().write()), "--report", str(out), "--sign-key", str(key)
        )
        self.assertEqual(refused.returncode, 2)
        self.assertIn("no suite.sig.json", refused.stdout)

    def test_the_declaration_never_calls_itself_a_vendor_declaration(self):
        out = self.passing_run()
        cli("declare", "--family", str(Family().write()), "--report", str(out))
        document = json.loads((out / "suite-declaration.json").read_text(encoding="utf-8"))
        self.assertEqual(document["kind"], "product family declaration")
        self.assertIn("not an OCA Vendor Declaration of Conformance", " ".join(document["cannot_say"]))


class ReportDigestTest(unittest.TestCase):
    def test_the_declaration_records_the_report_it_rests_on(self):
        out = Path(tempfile.mkdtemp()) / "report"
        cli("run", "--case", "TC_A_01_CS", "--out", str(out))
        cli("declare", "--family", str(Family().write()), "--report", str(out))
        document = json.loads((out / "suite-declaration.json").read_text(encoding="utf-8"))
        digest = hashlib.sha256((out / "suite.json").read_bytes()).hexdigest()
        self.assertEqual(document["built_from"]["report"]["sha256"], digest)
        self.assertFalse(document["built_from"]["report"]["signed"])


if __name__ == "__main__":
    unittest.main()
