from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

WORKFLOW = Path(__file__).parents[1] / ".github" / "workflows" / "ci.yml"

CI_ACTIONS = {
    "actions/checkout@v7",
    "actions/setup-python@v7",
    "actions/upload-artifact@v7",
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
    assert "verify_reproducible_build.py" in build_commands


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


def test_dependency_scan_job_audits_the_locked_export() -> None:
    job = _workflow()["jobs"]["dependencies"]

    commands = _commands(job)
    assert "uv export --frozen --all-groups --no-hashes --no-emit-project" in commands
    assert '--output-file "$RUNNER_TEMP/requirements.txt"' in commands
    assert "uvx pip-audit==2.10.1" in commands
    assert '--requirement "$RUNNER_TEMP/requirements.txt"' in commands
    assert "--strict" in commands


def test_pypi_rehearsal_job_reaches_upload_boundary_without_publishing() -> None:
    workflow = _workflow()
    job = workflow["jobs"]["pypi-rehearsal"]

    assert job["name"] == "PyPI Trusted Publishing rehearsal"
    assert job["permissions"] == {"contents": "read"}

    commands = _commands(job)
    for fragment in (
        "git for-each-ref",
        "scripts/validate_release.py",
        "--mode rehearsal",
        "--main-ref HEAD",
        "uv build",
        "uvx --from twine==7.0.0 twine check dist/*",
        "scripts/verify_reproducible_build.py",
        "scripts/generate_sbom.py",
        "scripts/generate_provenance.py",
        "scripts/prepare_release_bundle.py",
        "scripts/check_publish_boundary.py",
        "--sbom",
        "--provenance",
        "--workflow .github/workflows/publish-pypi.yml",
        "--report rehearsal/pypi-boundary.json",
    ):
        assert fragment in commands
    assert job["env"] == {"SOURCE_DATE_EPOCH": "1580601600", "TZ": "UTC"}

    raw = WORKFLOW.read_text(encoding="utf-8")
    assert "secrets." not in raw
    assert "id-token" not in raw
    assert "pypa/gh-action-pypi-publish" not in raw
    assert "twine upload" not in raw
    assert "uv publish" not in raw


def test_secret_scan_job_verifies_gitleaks_and_proves_fail_closed() -> None:
    job = _workflow()["jobs"]["secrets"]

    install = next(
        step for step in job["steps"] if step["name"] == "Install checksum-verified gitleaks"
    )
    assert install["env"]["GITLEAKS_VERSION"] == "8.30.1"

    commands = _commands(job)
    assert "sha256sum -c -" in commands
    assert "--redact" in commands
    assert "--exit-code 1" in commands
    assert "gitleaks accepted a planted secret" in commands
    assert "gitleaks echoed the planted secret" in commands
    assert "gitleaks detect --no-git --source . --config .gitleaks.toml" in commands


def test_ci_build_pins_the_epoch_and_verifies_reproducibility() -> None:
    job = _workflow()["jobs"]["build"]
    build = next(step for step in job["steps"] if step["name"] == "Build distributions")
    assert build["env"] == {"SOURCE_DATE_EPOCH": "1580601600", "TZ": "UTC"}
    assert build["run"] == "uv build"

    verify = next(
        step
        for step in job["steps"]
        if step["name"] == "Verify the distributions are reproducible from the checked out commit"
    )
    assert verify["env"] == {"SOURCE_DATE_EPOCH": "1580601600", "TZ": "UTC"}
    run = verify["run"]
    assert "python3 scripts/verify_reproducible_build.py" in run
    assert "--source-root ." in run
    assert '--source-sha "$GITHUB_SHA"' in run
    assert "--compare-dir dist" in run
    assert '--source-date-epoch "$SOURCE_DATE_EPOCH"' in run
