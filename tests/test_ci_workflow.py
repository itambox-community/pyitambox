from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

WORKFLOW = Path(__file__).parents[1] / ".github" / "workflows" / "ci.yml"

CI_ACTIONS = {
    "actions/checkout@v7",
    "actions/setup-python@v7",
    "astral-sh/setup-uv@v10.4.2",
}


def _workflow() -> dict[str, Any]:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def _commands(job: dict[str, Any]) -> str:
    return "\n".join(step.get("run", "") for step in job["steps"])


def _action_references(workflow: dict[str, Any]) -> set[str]:
    return {
        step["uses"] for job in workflow["jobs"].values() for step in job["steps"] if "uses" in step
    }


def test_ci_workflow_declares_python_matrix_and_quality_gates() -> None:
    workflow = _workflow()

    assert workflow["name"] == "CI"
    assert set(workflow["on"]) == {"push", "pull_request"}

    jobs = workflow["jobs"]
    test_job = jobs["tests"]
    assert test_job["strategy"]["matrix"]["python-version"] == ["3.12", "3.13", "3.14"]
    test_commands = _commands(test_job)
    assert "uv sync --locked --all-groups" in test_commands
    assert "pytest -q" in test_commands

    quality_commands = _commands(jobs["quality"])
    assert "ruff format --check ." in quality_commands
    assert "ruff check ." in quality_commands
    assert "mypy src/pyitambox" in quality_commands
    assert "pytest -q" in quality_commands
    assert "--cov=pyitambox" in quality_commands
    assert "--cov-branch" in quality_commands
    assert "--cov-fail-under=95" in quality_commands

    build_commands = _commands(jobs["build"])
    assert "uv build" in build_commands
    assert "py.typed" in build_commands


def test_ci_workflow_uses_only_pinned_node24_action_majors() -> None:
    assert _action_references(_workflow()) == CI_ACTIONS


def test_windows_development_smoke_runs_the_locked_suite() -> None:
    job = _workflow()["jobs"]["windows-smoke"]

    assert job["runs-on"] == "windows-latest"
    python_setups = [step for step in job["steps"] if step.get("uses") == "actions/setup-python@v7"]
    assert [step["with"]["python-version"] for step in python_setups] == ["3.12"]

    commands = _commands(job)
    assert "uv sync --locked --all-groups" in commands
    assert "pytest -q" in commands


def test_build_job_validates_metadata_and_clean_installs_the_wheel() -> None:
    commands = _commands(_workflow()["jobs"]["build"])

    assert "uvx --from twine==7.0.0 twine check dist/*" in commands
    assert 'uv venv "$RUNNER_TEMP/wheel-smoke" --python 3.12 --no-project' in commands
    assert 'uv pip install --python "$RUNNER_TEMP/wheel-smoke/bin/python" dist/*.whl' in commands
    assert 'cd "$RUNNER_TEMP"' in commands
    assert "from pyitambox import Api, Record, RecordSet, api" in commands
    assert "clean wheel install smoke passed" in commands
