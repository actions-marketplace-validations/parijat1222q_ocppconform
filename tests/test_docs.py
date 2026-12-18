"""The docs site is checked the way the README is: its transcripts are run.

The quickstart shows commands and the output a reader will get from them. That is a
promise someone tests within a minute of reading the page, so it is run here, and the
page is compared against what the tool actually printed. The site's own structure is
checked too, because a page that is in `docs/` but in neither the nav nor `not_in_nav`
builds as a warning under `--strict`, and a page in the nav that no longer exists is a
404 in the sidebar.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
QUICKSTART = DOCS / "quickstart.md"
MKDOCS = ROOT / "mkdocs.yml"
DOCS_WORKFLOW = ROOT / ".github" / "workflows" / "docs.yml"

#: Durations differ between machines; everything else in a transcript has to match.
TIMING = re.compile(r"\d+\.\d+\s*s")


def _blocks(text: str) -> list[str]:
    return re.findall(r"```[a-z]*\n(.*?)```", text, re.S)


def _transcripts() -> list[tuple[str, str]]:
    """Each `ocppconform run`/`ci` command block, with the output block that follows it."""
    blocks = _blocks(QUICKSTART.read_text(encoding="utf-8"))
    pairs = []
    for index, block in enumerate(blocks[:-1]):
        command = block.strip()
        if not re.match(r"^ocppconform (run|ci) ", command) or "\n" in command:
            continue
        pairs.append((command, blocks[index + 1].strip()))
    return pairs


def _slow() -> bool:
    return os.environ.get("OCPPCONFORM_SLOW") == "1"


class QuickstartTranscriptTest(unittest.TestCase):
    """The two single-case transcripts run every time; the whole document does not.

    A whole-document run is forty seconds, four times over in CI, and it is the one
    transcript whose numbers move when the registry changes, so it runs in the nightly
    job with the other sweeps. The page's case count is checked against the registry
    here instead, which is the part that goes stale without a run.
    """

    def test_the_page_shows_the_commands_this_test_runs(self) -> None:
        commands = [command for command, _ in _transcripts()]
        self.assertGreaterEqual(len(commands), 3, commands)
        self.assertIn("ocppconform run --case TC_A_01_CS --out reports/clean", commands)
        self.assertIn(
            "ocppconform run --case TC_A_01_CS --fault basic_auth_wrong_username --out reports/fault",
            commands,
        )

    def test_every_single_case_transcript_is_what_the_tool_prints(self) -> None:
        for command, shown in _transcripts():
            if " ci " in command + " ":
                continue
            with self.subTest(command=command):
                workdir = Path(tempfile.mkdtemp())
                env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
                completed = subprocess.run(
                    [sys.executable, "-m", "ocppconform", *command.split()[1:]],
                    cwd=workdir,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=600,
                )
                printed = TIMING.sub("<time>", completed.stdout + completed.stderr)
                # A failing case makes the CLI exit 1; that is the failure the page shows.
                self.assertIn(completed.returncode, (0, 1), completed.stderr)
                for line in shown.splitlines():
                    if not line.strip():
                        continue
                    with self.subTest(line=line.strip()):
                        self.assertIn(
                            TIMING.sub("<time>", line.strip()),
                            printed,
                            self.diagnosis(workdir),
                        )

    @staticmethod
    def diagnosis(workdir: Path) -> str:
        """Which case failed, and on which check, when a transcript does not match.

        A whole-document run is the one transcript that can come out different from the
        page, and the useful thing to know is the case id rather than the count.
        """
        reports = sorted(workdir.rglob("suite.json"))
        if not reports:
            return f"no report under {workdir}"
        import json

        report = json.loads(reports[-1].read_text(encoding="utf-8"))
        failed = []
        for case in report.get("cases", []):
            if case.get("status") == "pass":
                continue
            checks = [c.get("name") for c in case.get("checks", []) if not c.get("ok")]
            failed.append(f"{case.get('id')} {case.get('status')}: {checks}")
        return "failed cases: " + ("; ".join(failed) or "none")


    def test_the_whole_document_transcript_is_what_the_tool_prints(self) -> None:
        if not _slow():
            self.skipTest(
                "whole-document transcript: about forty seconds, so it runs in the "
                "nightly job; set OCPPCONFORM_SLOW=1 to run it here"
            )
        for command, shown in _transcripts():
            if " ci " not in command + " ":
                continue
            with self.subTest(command=command):
                workdir = Path(tempfile.mkdtemp())
                env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
                completed = subprocess.run(
                    [sys.executable, "-m", "ocppconform", *command.split()[1:]],
                    cwd=workdir,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=900,
                )
                printed = TIMING.sub("<time>", completed.stdout + completed.stderr)
                self.assertEqual(completed.returncode, 0, printed)
                for line in shown.splitlines():
                    if line.strip():
                        with self.subTest(line=line.strip()):
                            self.assertIn(TIMING.sub("<time>", line.strip()), printed)

    def test_the_page_case_count_is_the_registrys(self) -> None:
        """The one number on the page that a registry change would make wrong."""
        from ocppconform.cases import all_cases

        text = QUICKSTART.read_text(encoding="utf-8")
        shown = re.search(r"(\d+) cases, \1 passed, 0 failed", text)
        self.assertIsNotNone(shown, "the page no longer shows a whole-document summary")
        self.assertEqual(int(shown.group(1)), len(all_cases()))


class SiteStructureTest(unittest.TestCase):
    def test_every_page_is_in_the_nav_or_named_as_deliberately_out_of_it(self) -> None:
        text = MKDOCS.read_text(encoding="utf-8")
        listed = set(re.findall(r"[A-Za-z0-9_./-]+\.md", text))
        patterns = [pattern.lstrip("/") for pattern in re.findall(r"^\s+/(\S+)\*", text, re.M)]
        for page in sorted(DOCS.rglob("*.md")):
            relative = page.relative_to(DOCS).as_posix()
            covered = relative in listed or any(
                relative.startswith(pattern) for pattern in patterns
            )
            with self.subTest(page=relative):
                self.assertTrue(
                    covered,
                    f"docs/{relative} is in neither the nav nor not_in_nav, so "
                    "`mkdocs build --strict` warns about it",
                )

    def test_every_page_the_nav_names_exists(self) -> None:
        text = MKDOCS.read_text(encoding="utf-8")
        for name in sorted(set(re.findall(r"[A-Za-z0-9_./-]+\.md", text))):
            with self.subTest(page=name):
                self.assertTrue((DOCS / name).is_file(), f"the nav names {name}, which is missing")

    def test_the_site_url_is_this_repositorys_pages_url(self) -> None:
        text = MKDOCS.read_text(encoding="utf-8")
        repo = re.search(r"^repo_url: https://github\.com/([^/]+)/([^/\s]+)", text, re.M)
        site = re.search(r"^site_url: (\S+)", text, re.M)
        self.assertIsNotNone(repo)
        self.assertIsNotNone(site)
        owner, name = repo.group(1), repo.group(2)
        self.assertEqual(site.group(1).rstrip("/"), f"https://{owner}.github.io/{name}")

    def test_the_docs_workflow_builds_strictly_and_publishes(self) -> None:
        text = DOCS_WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("mkdocs build --strict", text)
        self.assertIn("actions/deploy-pages", text)
        self.assertIn("pages: write", text)
        self.assertIn("- 'docs/**'", text, "a docs change has to rebuild the site")

    def test_the_site_builder_is_pinned(self) -> None:
        requirements = (DOCS / "requirements.txt").read_text(encoding="utf-8")
        for line in requirements.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            with self.subTest(requirement=line):
                self.assertIn("==", line, f"{line} is not pinned")


if __name__ == "__main__":
    unittest.main()
