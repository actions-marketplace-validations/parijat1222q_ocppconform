"""The README's transcripts and numbers are claims, and claims are checked here.

A README that shows a command and its output is making a promise a reader will
test within a minute of cloning. If the tool's output has moved on, the reader
sees the tool disagree with its own documentation, and every other number in the
file becomes suspect. So the transcripts are run, and the numbers computed.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"


def _section(title: str, next_title: str) -> str:
    text = README.read_text(encoding="utf-8")
    start = text.index(title)
    return text[start : text.index(next_title, start)]


def _blocks(section: str) -> list[str]:
    return re.findall(r"```[a-z]*\n(.*?)```", section, re.S)


def _case_block(stdout: str) -> str:
    """The PASS/FAIL line the run printed for the case, plus the checks that failed."""
    lines = stdout.splitlines()
    for index, line in enumerate(lines):
        if re.match(r"^(PASS|FAIL)\s+TC_\S+\s", line):
            block = [line]
            for following in lines[index + 1 :]:
                if following.startswith("        failed: "):
                    block.append(following)
                else:
                    break
            return "\n".join(block)
    raise AssertionError(f"the run printed no case line:\n{stdout}")


class SeeItFailTranscriptTest(unittest.TestCase):
    """The 'See it fail in a minute' section shows two commands and their output."""

    def run_shown_command(self, command: str) -> str:
        argv = command.split()
        self.assertEqual(argv[0], "ocppconform", command)
        out = Path(tempfile.mkdtemp())
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
        completed = subprocess.run(
            [sys.executable, "-m", "ocppconform", *argv[1:], "--out", str(out)],
            cwd=ROOT, env=env, capture_output=True, text=True, timeout=300,
        )
        # A failing case makes the CLI exit 1; that is what the second command shows.
        self.assertIn(completed.returncode, (0, 1), completed.stderr)
        return _case_block(completed.stdout)

    def test_the_transcript_is_what_the_tool_prints(self) -> None:
        blocks = _blocks(_section("## See it fail in a minute", "## Run the suite"))
        self.assertEqual(len(blocks), 4, "the section should show two commands and two outputs")
        for command, shown in ((blocks[0], blocks[1]), (blocks[2], blocks[3])):
            with self.subTest(command=command.strip()):
                self.assertEqual(self.run_shown_command(command.strip()), shown.strip())


if __name__ == "__main__":
    unittest.main()
