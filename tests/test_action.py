"""The action, the release workflow and the release notes are claims too.

Three things can rot here without any Python changing: an input the action declares
but the script never reads (a user sets it and nothing happens), an input the script
reads but the action never passes (a KeyError at 3am on someone else's pipeline), and
a release that has no notes for the version in `pyproject.toml`. Each is checked
against the other file rather than against a copy of itself, and the script is run for
real so its flags are checked against the CLI parser that owns them.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import ocppconform

ROOT = Path(__file__).resolve().parents[1]
ACTION = ROOT / "action.yml"
SCRIPT = ROOT / "scripts" / "run_conformance.sh"
RELEASE_WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"


def _action_inputs() -> list[str]:
    """The input names under `inputs:` in action.yml, in order, without a YAML parser.

    The file is read as text because the test suite has no YAML dependency: `pip
    install .` brings in nothing but the package, and a test that needs PyYAML would
    fail on every runner that has not happened to install it.
    """
    names: list[str] = []
    in_inputs = False
    for line in ACTION.read_text(encoding="utf-8").splitlines():
        if line.startswith("inputs:"):
            in_inputs = True
            continue
        if in_inputs and line and not line.startswith(" "):
            break
        match = re.fullmatch(r"  ([a-z0-9][a-z0-9-]*):", line)
        if in_inputs and match:
            names.append(match.group(1))
    return names


def _script_env_names() -> set[str]:
    """Every INPUT_* name the script reads, whether as a default or in the action."""
    return set(re.findall(r"INPUT_[A-Z0-9_]+", SCRIPT.read_text(encoding="utf-8")))


#: Inputs the action consumes itself, so they never reach the script: the Python the
#: run uses, and the name of the artifact the report is uploaded as.
ACTION_ONLY = {"python-version", "artifact-name"}


def _declared_env_names() -> set[str]:
    return {"INPUT_" + name.upper().replace("-", "_") for name in _action_inputs()}


class ActionInputsTest(unittest.TestCase):
    def test_the_action_declares_every_input_the_script_reads(self) -> None:
        self.assertEqual(
            _script_env_names() - _declared_env_names(),
            set(),
            "the script reads these inputs and action.yml does not declare them, so a "
            "caller cannot set them and the workflow passes nothing",
        )

    def test_the_script_reads_every_input_the_action_declares(self) -> None:
        declared = {
            "INPUT_" + name.upper().replace("-", "_")
            for name in _action_inputs()
            if name not in ACTION_ONLY
        }
        self.assertEqual(
            declared - _script_env_names(),
            set(),
            "action.yml declares these inputs and nothing reads them, so setting them "
            "in a workflow would do nothing",
        )

    def test_every_input_reaches_the_step_it_belongs_to(self) -> None:
        """Each input is either handed to the script or used by a step of its own."""
        text = ACTION.read_text(encoding="utf-8")
        for name in _action_inputs():
            with self.subTest(input=name):
                if name in ACTION_ONLY:
                    self.assertIn(f"${{{{ inputs.{name} }}}}", text)
                else:
                    env_line = f"INPUT_{name.upper().replace('-', '_')}: ${{{{ inputs.{name} }}}}"
                    self.assertIn(env_line, text)

    def test_the_action_installs_the_ref_it_was_pinned_to(self) -> None:
        text = ACTION.read_text(encoding="utf-8")
        self.assertIn("using: composite", text)
        self.assertIn('"$GITHUB_ACTION_PATH"', text, "the suite must be installed from the action's own checkout")
        self.assertIn('bash "$GITHUB_ACTION_PATH/scripts/run_conformance.sh"', text)

    def test_the_report_is_uploaded_even_when_the_run_fails(self) -> None:
        text = ACTION.read_text(encoding="utf-8")
        upload = text.index("actions/upload-artifact")
        self.assertIn("if: always()", text[:upload])


class ReleaseTest(unittest.TestCase):
    def test_the_release_workflow_publishes_a_tag_and_nothing_else(self) -> None:
        text = RELEASE_WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("tags:", text)
        self.assertIn("- 'v*'", text)
        self.assertIn("gh release create", text)
        self.assertIn("--verify-tag", text, "a release must not create the tag it is publishing")
        self.assertIn("contents: write", text)

    def test_the_release_asks_the_publish_workflow_to_run_with_its_own_token(self) -> None:
        """The publish workflow has to be asked for, and the ask has to be able to work.

        GitHub does not start a workflow run for an event created with a job's own
        GITHUB_TOKEN, so `release: published` never fired and every release up to 1.3.0
        needed a hand-run dispatch. workflow_dispatch is the documented exception to that
        rule, which is why the release job asks for the publish itself, with its own token
        and `actions: write` rather than a fine-grained PAT secret that would put a
        long-lived credential on someone's account for one call.
        """
        text = RELEASE_WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("gh workflow run publish-pypi.yml", text, "the release must ask the publish workflow to run")
        self.assertIn("actions: write", text, "a dispatch needs actions: write on the job's own token")
        self.assertIn("GH_TOKEN: ${{ github.token }}", text, "the dispatch must use the job's own token")
        self.assertNotIn("secrets.", text, "a release must not depend on a stored secret to dispatch")
        # The step has to be in the job that creates the release, after it, or the tag it
        # names does not exist yet when the dispatch goes out.
        self.assertLess(text.index("gh release create"), text.index("gh workflow run publish-pypi.yml"))

    def test_there_are_release_notes_for_the_version_in_the_package(self) -> None:
        notes = ROOT / "docs" / "releases" / f"v{ocppconform.__version__}.md"
        self.assertTrue(
            notes.is_file(),
            f"{notes.relative_to(ROOT)} is missing, so the release workflow would refuse this version",
        )
        text = notes.read_text(encoding="utf-8")
        self.assertIn(f"ocppconform-{ocppconform.__version__}-py3-none-any.whl", text)
        self.assertIn(f"@v{ocppconform.__version__}", text)

    def test_the_docs_name_the_version_they_were_written_for(self) -> None:
        """An install line pinned to the last release is a bug a reader finds first."""
        wheel = f"ocppconform-{ocppconform.__version__}-py3-none-any.whl"
        for name in ("README.md", "docs/index.md", "docs/quickstart.md"):
            with self.subTest(file=name):
                text = (ROOT / name).read_text(encoding="utf-8")
                self.assertIn(wheel, text)
        # The action page installs from the tag, so it names the version rather than a
        # wheel file.
        action_doc = (ROOT / "docs" / "GITHUB-ACTION.md").read_text(encoding="utf-8")
        self.assertIn(f"@v{ocppconform.__version__}", action_doc)

    def test_the_action_examples_use_the_moving_major_tag(self) -> None:
        """`@v1` is what keeps a pinned caller current, and the workflow has to move it."""
        for name in ("README.md", "docs/GITHUB-ACTION.md"):
            with self.subTest(file=name):
                text = (ROOT / name).read_text(encoding="utf-8")
                self.assertIn("uses: parijat1222q/ocppconform@v1", text)

        workflow = RELEASE_WORKFLOW.read_text(encoding="utf-8")
        self.assertIn('major="v$(printf', workflow)
        self.assertIn('git tag -f "$major"', workflow)
        self.assertIn('git push --force origin "refs/tags/$major"', workflow)

    def test_the_version_is_the_same_in_pyproject_and_the_module(self) -> None:
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        declared = re.search(r'^version = "(.*)"', pyproject, re.M)
        self.assertIsNotNone(declared)
        self.assertEqual(declared.group(1), ocppconform.__version__)

    def test_the_changelog_has_a_section_for_this_version(self) -> None:
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn(f"## {ocppconform.__version__}", changelog)


class RunScriptTest(unittest.TestCase):
    """The script is run, not read: its flags have to be flags the CLI still takes."""

    def run_script(self, **inputs: str) -> subprocess.CompletedProcess[str]:
        out = Path(tempfile.mkdtemp()) / "report"
        env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith(("INPUT_", "GITHUB_"))
        }
        env.update(
            PYTHONPATH=str(ROOT / "src"),
            PYTHON=sys.executable,
            OCPPCONFORM_CLI=f"{sys.executable} -m ocppconform",
            INPUT_OUT=str(out),
        )
        env.update({key: value for key, value in inputs.items()})
        return subprocess.run(
            ["sh", str(SCRIPT)], cwd=ROOT, env=env, capture_output=True, text=True, timeout=300
        )

    def test_a_green_run_exits_zero_and_writes_the_reports(self) -> None:
        completed = self.run_script(INPUT_CASES="TC_A_01_CS", INPUT_QUIET="true")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("ocppconform: green", completed.stdout)
        self.assertIn("1 of 1 cases passed", completed.stdout)
        report = Path(completed.stdout.rsplit("reports in ", 1)[-1].strip())
        for name in ("suite.json", "junit.xml"):
            with self.subTest(file=name):
                self.assertTrue((report / name).is_file(), f"{name} was not written")

    def test_an_injected_fault_fails_the_run(self) -> None:
        completed = self.run_script(
            INPUT_CASES="TC_B_01_CS", INPUT_FAULTS="status_before_boot", INPUT_QUIET="true"
        )
        self.assertEqual(completed.returncode, 1, completed.stdout)
        self.assertIn("ocppconform: red", completed.stdout)

    def test_the_verdict_comes_from_the_report_not_from_the_exit_status(self) -> None:
        """`fail-on: none` exits 0 on a red run; the summary must not call that green."""
        completed = self.run_script(
            INPUT_CASES="TC_B_01_CS",
            INPUT_FAULTS="status_before_boot",
            INPUT_FAIL_ON="none",
            INPUT_QUIET="true",
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("ocppconform: red", completed.stdout)
        self.assertIn("0 of 1 cases passed, 1 failed", completed.stdout)

    def test_a_missing_config_file_is_named_and_not_run(self) -> None:
        completed = self.run_script(INPUT_CONFIG="no-such-file.toml", INPUT_CASES="TC_A_01_CS")
        self.assertEqual(completed.returncode, 64)
        self.assertIn("config file not found: no-such-file.toml", completed.stderr)

    def test_a_regression_gate_without_a_baseline_is_refused(self) -> None:
        completed = self.run_script(INPUT_FAIL_ON_REGRESSION="true", INPUT_CASES="TC_A_01_CS")
        self.assertEqual(completed.returncode, 64)
        self.assertIn("needs a baseline", completed.stderr)

    def test_the_github_outputs_are_written_when_the_runner_asks_for_them(self) -> None:
        handle = Path(tempfile.mkdtemp()) / "output"
        completed = self.run_script(
            INPUT_CASES="TC_A_01_CS", INPUT_QUIET="true", GITHUB_OUTPUT=str(handle)
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        written = dict(
            line.split("=", 1) for line in handle.read_text(encoding="utf-8").splitlines() if line
        )
        self.assertEqual(written["verdict"], "green")
        self.assertEqual(written["total"], "1")
        self.assertEqual(written["passed"], "1")
        self.assertEqual(written["exit-code"], "0")
        self.assertTrue(written["junit"].endswith("junit.xml"))


if __name__ == "__main__":
    unittest.main()
