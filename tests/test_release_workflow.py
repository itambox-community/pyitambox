from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"
RELEASING_DOC = ROOT / "docs" / "releasing.md"

RELEASE_ACTIONS = {
    "actions/checkout@v7",
    "actions/download-artifact@v8",
    "actions/setup-python@v7",
    "actions/upload-artifact@v7",
    "astral-sh/setup-uv@v10.4.2",
}


def _workflow() -> dict[str, Any]:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def _job_commands(job: dict[str, Any]) -> str:
    return "\n".join(step.get("run", "") for step in job["steps"])


def _all_commands(workflow: dict[str, Any]) -> str:
    return "\n".join(_job_commands(job) for job in workflow["jobs"].values())


def _step(job: dict[str, Any], name: str) -> dict[str, Any]:
    return next(step for step in job["steps"] if step.get("name") == name)


def test_release_workflow_is_manual_with_guarded_inputs() -> None:
    workflow = _workflow()

    assert workflow["name"] == "Guarded release"
    assert set(workflow["on"]) == {"workflow_dispatch"}
    inputs = workflow["on"]["workflow_dispatch"]["inputs"]
    assert set(inputs) == {"source_sha", "tag", "mode"}
    assert all(inputs[name]["required"] is True for name in inputs)
    assert inputs["source_sha"]["type"] == "string"
    assert inputs["tag"]["type"] == "string"
    assert inputs["mode"]["default"] == "rehearsal"
    assert inputs["mode"]["options"] == ["rehearsal", "draft-release"]
    assert workflow["concurrency"] == {
        "group": "guarded-release-${{ inputs.tag }}",
        "cancel-in-progress": False,
    }
    assert workflow["env"] == {"SOURCE_DATE_EPOCH": "1580601600", "TZ": "UTC"}


def test_release_workflow_grants_least_privilege_per_job() -> None:
    workflow = _workflow()
    jobs = workflow["jobs"]

    assert workflow["permissions"] == {"contents": "read"}
    assert jobs["validate"]["permissions"] == {"contents": "read"}
    assert jobs["build"]["permissions"] == {"contents": "read"}
    assert jobs["draft-release"]["permissions"] == {"contents": "write"}
    for job in jobs.values():
        assert set(job["permissions"]) <= {"contents"}

    assert jobs["build"]["needs"] == "validate"
    assert jobs["draft-release"]["needs"] == ["validate", "build"]
    assert jobs["draft-release"]["if"] == "${{ inputs.mode == 'draft-release' }}"

    for job_name, checkout_count in (("validate", 1), ("build", 2)):
        checkouts = [
            step for step in jobs[job_name]["steps"] if step.get("uses") == "actions/checkout@v7"
        ]
        assert len(checkouts) == checkout_count
        assert all(checkout["with"]["persist-credentials"] is False for checkout in checkouts)

    raw = WORKFLOW.read_text(encoding="utf-8")
    assert "secrets." not in raw
    assert "id-token" not in raw
    assert "GH_TOKEN: ${{ github.token }}" in raw


def test_release_workflow_validates_inputs_and_builds_exact_reviewed_commit() -> None:
    jobs = _workflow()["jobs"]
    validate_job = jobs["validate"]

    dispatch_check = _step(validate_job, "Require dispatch from main")
    assert dispatch_check["env"] == {"DISPATCH_REF": "${{ github.ref }}"}
    assert 'test "$DISPATCH_REF" = "refs/heads/main"' in dispatch_check["run"]

    checkout = _step(validate_job, "Check out main history for review ancestry")
    assert checkout["with"] == {
        "ref": "main",
        "fetch-depth": 0,
        "persist-credentials": False,
    }

    packaging = _step(validate_job, "Install packaging for version validation")
    assert packaging["run"] == "python3 -m pip install --disable-pip-version-check packaging==26.3"

    guard = _step(validate_job, "Validate version, tag, changelog, and reviewed source commit")
    assert guard["id"] == "guard"
    assert guard["env"] == {
        "SOURCE_SHA": "${{ inputs.source_sha }}",
        "RELEASE_TAG": "${{ inputs.tag }}",
        "RELEASE_MODE": "${{ inputs.mode }}",
    }
    assert "python3 scripts/validate_release.py" in guard["run"]
    for fragment in (
        '--source-sha "$SOURCE_SHA"',
        '--tag "$RELEASE_TAG"',
        '--mode "$RELEASE_MODE"',
        "--main-ref HEAD",
        '--github-output "$GITHUB_OUTPUT"',
    ):
        assert fragment in guard["run"]

    build_job = jobs["build"]
    build_checkout = _step(build_job, "Check out the exact reviewed commit")
    assert build_checkout["with"]["ref"] == "${{ needs.validate.outputs.reviewed_source }}"
    assert build_checkout["with"]["persist-credentials"] is False
    verify = _step(build_job, "Verify the checked out commit matches the validated source SHA")
    assert verify["env"] == {"SOURCE_SHA": "${{ needs.validate.outputs.reviewed_source }}"}
    assert 'test "$(git rev-parse HEAD)" = "$SOURCE_SHA"' in verify["run"]

    tooling_checkout = _step(build_job, "Check out trusted release tooling from main")
    assert tooling_checkout["with"] == {
        "ref": "main",
        "path": "tooling",
        "fetch-depth": 0,
        "persist-credentials": False,
    }
    tooling_verify = _step(build_job, "Verify the tooling checkout matches the validated main SHA")
    assert tooling_verify["env"] == {"MAIN_SHA": "${{ needs.validate.outputs.main_sha }}"}
    assert 'test "$(git -C tooling rev-parse HEAD)" = "$MAIN_SHA"' in tooling_verify["run"]

    commands = _job_commands(build_job)
    assert "uv sync --locked --all-groups" in commands
    assert "uv build" in commands
    assert "uvx --from twine==7.0.0 twine check dist/*" in commands
    assert "python3 tooling/scripts/prepare_release_bundle.py" in commands
    assert "python3 scripts/prepare_release_bundle.py" not in commands
    for script in (
        "verify_reproducible_build.py",
        "generate_sbom.py",
        "generate_provenance.py",
        "verify_release_bundle.py",
    ):
        assert f"python3 tooling/scripts/{script}" in commands
        assert f"python3 scripts/{script}" not in commands
    assert '--source-date-epoch "$SOURCE_DATE_EPOCH"' in commands
    assert "--compare-dir dist" in commands
    assert '"release-bundle/pyitambox-$VERSION.cdx.json"' in commands
    assert '"release-bundle/pyitambox-$VERSION.provenance.json"' in commands

    prepare = _step(
        build_job,
        "Verify artifacts and evidence, write release notes, and generate checksums",
    )
    assert "--sbom" in prepare["run"]
    assert "--provenance" in prepare["run"]
    evidence_check = _step(build_job, "Verify the release bundle as a clean consumer")
    assert "--bundle release-bundle" in evidence_check["run"]
    assert '--expected-source-sha "$SOURCE_SHA"' in evidence_check["run"]
    assert '--expected-tag "$TAG"' in evidence_check["run"]
    assert '--expected-version "$VERSION"' in evidence_check["run"]
    assert '--expected-builder-id "$BUILDER_ID"' in evidence_check["run"]


def test_draft_release_job_is_explicit_draft_only_and_never_publishes() -> None:
    workflow = _workflow()
    job = workflow["jobs"]["draft-release"]
    commands = _job_commands(job)

    assert "gh api --paginate" in commands
    assert "releases?per_page=100" in commands

    create = _step(job, "Create a draft GitHub Release for the exact validated commit")
    assert create["env"]["GH_TOKEN"] == "${{ github.token }}"
    run = create["run"]
    assert "release create" in run
    assert "--draft" in run
    assert '--target "$SOURCE_SHA"' in run
    assert "--notes-file release-bundle/release-notes.md" in run
    assert "args+=(--prerelease)" in run
    assert "release-bundle/pyitambox-*.whl" in run
    assert "release-bundle/pyitambox-*.tar.gz" in run
    assert "release-bundle/pyitambox-*.cdx.json" in run
    assert "release-bundle/pyitambox-*.provenance.json" in run
    assert "release-bundle/release.json" in run
    assert "release-bundle/release-notes.md" in run
    assert "release-bundle/SHA256SUMS" in run

    all_commands = _all_commands(workflow).lower()
    for forbidden in (
        "uv publish",
        "twine upload",
        "git push",
        "git tag",
        "gh release edit",
        "gh release delete",
        "pypi",
    ):
        assert forbidden not in all_commands
    assert 'release create "$release_tag"' in all_commands
    assert "--draft" in all_commands


def test_release_workflow_uses_pinned_actions() -> None:
    workflow = _workflow()
    actions = {
        step["uses"] for job in workflow["jobs"].values() for step in job["steps"] if "uses" in step
    }

    assert actions == RELEASE_ACTIONS


def test_release_documentation_covers_authority_permissions_and_rollback() -> None:
    text = RELEASING_DOC.read_text(encoding="utf-8")

    for fragment in (
        "# Guarded release preparation",
        "## Metadata authority",
        "## Required checks",
        "## Workflow inputs and modes",
        "## Artifact naming and checksums",
        "## Permissions",
        "## Failure and rollback semantics",
        "`pyproject.toml`",
        "`CHANGELOG.md`",
        "`__version__`",
        "v<version>",
        "source_sha",
        "SHA256SUMS",
        "contents: write",
        "contents: read",
        "draft-release",
        "rehearsal",
        "PyPI",
        "issue #6",
        "concurrency",
        "tooling/scripts/prepare_release_bundle.py",
        "main_sha",
        "packaging",
        "## Reproducibility expectations",
        "## SBOM and provenance",
        "## Clean-consumer verification",
        "v1.0.0-rc.1 Release Candidate",
        "SOURCE_DATE_EPOCH",
        "1580601600",
        "hatchling==1.33.0",
        "tooling/scripts/verify_reproducible_build.py",
        "tooling/scripts/generate_sbom.py",
        "tooling/scripts/generate_provenance.py",
        "tooling/scripts/verify_release_bundle.py",
        "CycloneDX 1.6",
        "in-toto",
        "SLSA provenance v1",
        "unsigned",
        "release.json",
        "--expected-source-sha",
        "sha256sum -c SHA256SUMS",
        "7 days",
    ):
        assert fragment in text


def test_documentation_index_and_readme_link_release_guide() -> None:
    assert "(releasing.md)" in (ROOT / "docs" / "index.md").read_text(encoding="utf-8")
    assert "(docs/releasing.md)" in (ROOT / "README.md").read_text(encoding="utf-8")
