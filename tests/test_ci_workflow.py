from __future__ import annotations

from pathlib import Path

import yaml

WORKFLOW = Path(__file__).parents[1] / ".github" / "workflows" / "ci.yml"


def test_ci_workflow_declares_python_matrix_and_quality_gates() -> None:
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))

    assert workflow["name"] == "CI"
    assert set(workflow["on"]) == {"push", "pull_request"}

    jobs = workflow["jobs"]
    test_job = jobs["tests"]
    assert test_job["strategy"]["matrix"]["python-version"] == ["3.12", "3.13", "3.14"]
    test_commands = "\n".join(step.get("run", "") for step in test_job["steps"])
    assert "uv sync --locked --all-groups" in test_commands
    assert "pytest -q" in test_commands

    quality_commands = "\n".join(step.get("run", "") for step in jobs["quality"]["steps"])
    assert "ruff format --check ." in quality_commands
    assert "ruff check ." in quality_commands
    assert "mypy src/pyitambox" in quality_commands
    assert "pytest -q" in quality_commands
    assert "--cov=pyitambox" in quality_commands
    assert "--cov-branch" in quality_commands
    assert "--cov-fail-under=95" in quality_commands

    build_commands = "\n".join(step.get("run", "") for step in jobs["build"]["steps"])
    assert "uv build" in build_commands
    assert "py.typed" in build_commands
