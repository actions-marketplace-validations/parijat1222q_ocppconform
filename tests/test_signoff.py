"""The signed run record: what it covers, what it refuses to claim, and when it fails.

The point of these tests is the failure side. A signature that verifies is easy; the value
is that an edited report, a missing file, a substituted key or a record from another
version all come back as reasons rather than as a pass.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from ocppconform import signing, signoff

TOOL = {"name": "ocppconform", "version": "1.2.1"}
RUN = {
    "started_at": "2026-12-18T18:00:00Z",
    "finished_at": "2026-12-18T18:01:00Z",
    "target": "mock CSMS + in-process reference charge point (CP001)",
    "mode": "simulated",
    "ocpp_version": "2.0.1",
}


class SignedRunTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: [p.unlink() for p in self.dir.iterdir()] and None)
        (self.dir / "suite.json").write_text('{"summary": {"total": 1}}', encoding="utf-8")
        (self.dir / "suite.md").write_text("# report\n", encoding="utf-8")
        (self.dir / "suite.html").write_text("<html></html>", encoding="utf-8")
        self.seed = signing.new_seed().hex()
        self.public = signing.public_key(bytes.fromhex(self.seed))

    def sign(self) -> Path:
        return signoff.sign_run(self.dir, "suite", self.seed, TOOL, RUN)

    def test_a_signed_run_verifies_and_names_its_key(self):
        path = self.sign()
        record, problems = signoff.verify_directory(self.dir)
        self.assertEqual(problems, [])
        self.assertEqual(record["key"]["public_key"], self.public.hex())
        self.assertEqual(record["key"]["fingerprint"], signing.fingerprint(self.public))
        self.assertEqual(sorted(record["files"]), ["suite.html", "suite.json", "suite.md"])
        self.assertTrue(path.exists())

    def test_the_record_says_what_it_proves_and_what_it_does_not(self):
        self.sign()
        record = signoff.read_record(self.dir / "suite.sig.json")
        self.assertIn("changed since the signature", record["proves"])
        self.assertIn("conforms to OCPP", record["does_not_prove"])
        self.assertIn("certification", record["does_not_prove"])
        # It must not present itself as the OCA's artefact.
        text = json.dumps(record).lower()
        self.assertNotIn("declaration of conformance", text)

    def test_an_edited_report_fails_with_the_file_named(self):
        self.sign()
        (self.dir / "suite.md").write_text("# report\n\nedited\n", encoding="utf-8")
        _record, problems = signoff.verify_directory(self.dir)
        self.assertEqual(len(problems), 1)
        self.assertIn("suite.md", problems[0])

    def test_a_missing_report_fails_rather_than_passing_quietly(self):
        self.sign()
        (self.dir / "suite.html").unlink()
        _record, problems = signoff.verify_directory(self.dir)
        self.assertTrue(any("suite.html" in problem for problem in problems))

    def test_a_record_signed_by_another_key_is_caught_when_the_signature_is_swapped(self):
        self.sign()
        path = self.dir / "suite.sig.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        # An attacker re-signs an edited report with their own key, but leaves the old
        # fingerprint in place to look unchanged.
        (self.dir / "suite.md").write_text("# report\n\nrewritten\n", encoding="utf-8")
        other = signing.new_seed()
        record["signature"] = signing.sign(other, signoff._message(record)).hex()
        path.write_text(json.dumps(record), encoding="utf-8")
        _record, problems = signoff.verify_directory(self.dir)
        self.assertTrue(any("does not match" in problem for problem in problems))
        self.assertTrue(any("suite.md" in problem for problem in problems))

    def test_a_record_from_another_version_is_refused(self):
        self.sign()
        path = self.dir / "suite.sig.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        record["record_version"] = signoff.RECORD_VERSION + 1
        path.write_text(json.dumps(record), encoding="utf-8")
        _record, problems = signoff.verify_directory(self.dir)
        self.assertTrue(any("version" in problem for problem in problems))

    def test_no_record_at_all_says_so(self):
        _record, problems = signoff.verify_directory(self.dir)
        self.assertTrue(problems)
        self.assertIn("sig.json", problems[0])

    def test_signing_a_directory_with_no_report_fails(self):
        empty = Path(tempfile.mkdtemp())
        with self.assertRaises(FileNotFoundError):
            signoff.sign_run(empty, "suite", self.seed, TOOL, RUN)


if __name__ == "__main__":
    unittest.main()
