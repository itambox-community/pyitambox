from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "publish-pypi.yml"
PUBLISHING_DOC = ROOT / "docs" / "publishing.md"

PUBLISH_ACTION = "pypa/gh-action-pypi-publish@7245906fb61fa33a13554f9d5fb856fe61758086"
PUBLISH_ACTIONS = {
    "actions/checkout@v7",
    "actions/download-artifact@v7",
    "actions/setup-python@v7",
    "actions/upload-artifact@v7",
    "astral-sh/setup-uv@v10.4.2",
    PUBLISH_ACTION,
}


def _workflow() -> dict[str, Any]:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def _job_commands(job: dict[str, Any]) -> str:
    return "\n".join(step.get("run", "") for step in job["steps"])


def _step(job: dict[str, Any], name: str) -> dict[str, Any]:
    return next(step for step in job["steps"] if step.get("name") == name)


def test_publish_workflow_is_manual_and_defaults_to_rehearsal() -> None:
    workflow = _workflow()

    assert workflow["name"] == "Publish to PyPI"
    assert set(workflow["on"]) == {"workflow_dispatch"}
    inputs = workflow["on"]["workflow_dispatch"]["inputs"]
    assert set(inputs) == {"source_sha", "tag", "mode"}
    assert all(inputs[name]["required"] is True for name in inputs)
    assert inputs["source_sha"]["type"] == "string"
    assert inputs["tag"]["type"] == "string"
    assert inputs["mode"]["default"] == "rehearsal"
    assert inputs["mode"]["options"] == ["rehearsal", "pypi-publish"]
    assert workflow["concurrency"] == {
        "group": "guarded-release-${{ inputs.tag }}",
        "cancel-in-progress": False,
    }


def test_publish_workflow_scopes_oidc_and_environment_to_publish_job_only() -> None:
    workflow = _workflow()
    jobs = workflow["jobs"]

    assert workflow["permissions"] == {"contents": "read"}
    assert jobs["validate"]["permissions"] == {"contents": "read"}
    assert jobs["build"]["permissions"] == {"contents": "read"}
    assert jobs["rehearsal"]["permissions"] == {"contents": "read"}
    assert jobs["publish"]["permissions"] == {
        "contents": "read",
        "id-token": "write",
    }

    assert jobs["build"]["needs"] == "validate"
    assert jobs["rehearsal"]["needs"] == ["validate", "build"]
    assert jobs["rehearsal"]["if"] == "${{ inputs.mode == 'rehearsal' }}"
    assert jobs["publish"]["needs"] == ["validate", "build"]
    assert jobs["publish"]["if"] == "${{ inputs.mode == 'pypi-publish' }}"
    assert jobs["publish"]["environment"] == {
        "name": "pypi",
        "url": "https://pypi.org/p/pyitambox",
    }

    for job_name in ("validate", "build", "rehearsal"):
        assert "environment" not in jobs[job_name]
        assert "id-token" not in jobs[job_name]["permissions"]

    raw = WORKFLOW.read_text(encoding="utf-8")
    assert "secrets." not in raw
    assert raw.count("id-token: write") == 1
    assert "TWINE_PASSWORD" not in raw
    assert "TWINE_USERNAME" not in raw
    assert "password:" not in raw
    assert "repository-url:" not in raw


def test_publish_workflow_builds_exact_reviewed_commit_with_trusted_tooling() -> None:
    jobs = _workflow()["jobs"]

    validate = jobs["validate"]
    dispatch_check = _step(validate, "Require dispatch from main")
    assert dispatch_check["env"] == {"DISPATCH_REF": "${{ github.ref }}"}
    assert 'test "$DISPATCH_REF" = "refs/heads/main"' in dispatch_check["run"]

    checkout = _step(validate, "Check out main history for review ancestry")
    assert checkout["with"] == {
        "ref": "main",
        "fetch-depth": 0,
        "persist-credentials": False,
    }
    assert _step(validate, "Install packaging for version validation")["run"] == (
        "python3 -m pip install --disable-pip-version-check packaging==26.3"
    )
    guard = _step(validate, "Validate version, tag, changelog, and reviewed source commit")
    assert guard["env"] == {
        "SOURCE_SHA": "${{ inputs.source_sha }}",
        "RELEASE_TAG": "${{ inputs.tag }}",
        "RELEASE_MODE": "${{ inputs.mode }}",
    }
    assert "python3 scripts/validate_release.py" in guard["run"]
    assert '--mode "$RELEASE_MODE"' in guard["run"]
    assert "--main-ref HEAD" in guard["run"]

    tag_requirement = _step(validate, "Require the reviewed annotated tag before publication")
    assert tag_requirement["if"] == "${{ inputs.mode == 'pypi-publish' }}"
    assert "git cat-file -t" in tag_requirement["run"]
    assert "refs/tags/$RELEASE_TAG" in tag_requirement["run"]

    build = jobs["build"]
    build_checkout = _step(build, "Check out the exact reviewed commit")
    assert build_checkout["with"]["ref"] == "${{ needs.validate.outputs.reviewed_source }}"
    assert build_checkout["with"]["persist-credentials"] is False
    build_commands = _job_commands(build)
    assert "uv build" in build_commands
    assert "uvx --from twine==7.0.0 twine check dist/*" in build_commands
    tooling_checkout = _step(build, "Check out trusted release tooling from main")
    assert tooling_checkout["with"] == {
        "ref": "main",
        "path": "tooling",
        "fetch-depth": 0,
        "persist-credentials": False,
    }
    assert _workflow()["env"] == {"SOURCE_DATE_EPOCH": "1580601600", "TZ": "UTC"}
    assert "python3 tooling/scripts/verify_reproducible_build.py" in build_commands
    assert "python3 tooling/scripts/generate_sbom.py" in build_commands
    assert "python3 tooling/scripts/generate_provenance.py" in build_commands
    assert "python3 tooling/scripts/prepare_release_bundle.py" in build_commands
    assert '--sbom "release-bundle/pyitambox-$VERSION.cdx.json"' in build_commands
    assert '--provenance "release-bundle/pyitambox-$VERSION.provenance.json"' in build_commands
    assert "python3 tooling/scripts/verify_release_bundle.py" in build_commands
    provenance = _step(build, "Generate an unsigned in-toto SLSA provenance statement")
    assert (
        provenance["env"]["BUILDER_ID"]
        == "https://github.com/${{ github.repository }}/.github/workflows/"
        "publish-pypi.yml@refs/heads/main"
    )

    for job_name in ("validate", "build", "rehearsal"):
        for step in jobs[job_name]["steps"]:
            if step.get("uses") == "actions/checkout@v7":
                assert step["with"]["persist-credentials"] is False


def test_rehearsal_job_stops_at_upload_boundary_without_oidc_or_upload() -> None:
    job = _workflow()["jobs"]["rehearsal"]
    commands = _job_commands(job)

    assert "(cd release-bundle && sha256sum -c SHA256SUMS)" in commands
    assert "python3 tooling/scripts/check_publish_boundary.py" in commands
    assert "--workflow tooling/.github/workflows/publish-pypi.yml" in commands
    assert "--mode rehearsal" in commands
    assert "--report boundary-report/pypi-boundary.json" in commands

    actions = {step["uses"] for step in job["steps"] if "uses" in step}
    assert PUBLISH_ACTION not in actions
    assert "secrets" not in job
    assert "environment" not in job


def test_publish_job_uses_trusted_publishing_without_long_lived_credentials() -> None:
    job = _workflow()["jobs"]["publish"]
    commands = _job_commands(job)

    assert "(cd release-bundle && sha256sum -c SHA256SUMS)" in commands
    assert "python3 tooling/scripts/check_publish_boundary.py" in commands
    assert "--mode pypi-publish" in commands
    assert "mkdir -p publish-dist" in commands
    assert (
        "cp release-bundle/pyitambox-*.whl release-bundle/pyitambox-*.tar.gz publish-dist/"
        in commands
    )

    upload_steps = [step for step in job["steps"] if step.get("uses") == PUBLISH_ACTION]
    assert len(upload_steps) == 1
    upload = upload_steps[0]
    assert upload["name"] == "Publish package distributions to PyPI"
    assert set(upload["with"]) == {
        "packages-dir",
        "verify-metadata",
        "skip-existing",
        "print-hash",
        "attestations",
    }
    assert upload["with"] == {
        "packages-dir": "publish-dist",
        "verify-metadata": True,
        "skip-existing": False,
        "print-hash": True,
        "attestations": True,
    }

    workflow = _workflow()
    actions = {
        step["uses"]
        for job_item in workflow["jobs"].values()
        for step in job_item["steps"]
        if "uses" in step
    }
    assert actions == PUBLISH_ACTIONS

    all_commands = "\n".join(_job_commands(item) for item in workflow["jobs"].values()).lower()
    for forbidden in (
        "uv publish",
        "twine upload",
        "git push",
        "git tag",
        "secrets.",
        "skip-existing: true",
    ):
        assert forbidden not in all_commands


def test_publishing_documentation_covers_mapping_rehearsal_and_separate_rollback() -> None:
    text = PUBLISHING_DOC.read_text(encoding="utf-8")

    for fragment in (
        "# PyPI Trusted Publishing rehearsal and publication",
        "## Trusted publisher mapping",
        "## GitHub environment `pypi`",
        "## PyPI pending publisher",
        "## Workflow inputs and modes",
        "## Boundary rehearsal",
        "## No long-lived upload credentials",
        "## Rollback: PyPI release versus source",
        "### Source rollback",
        "### PyPI release rollback",
        "## Approval gates before first upload",
        "pyitambox",
        "issue #6",
        "itambox-community",
        "publish-pypi.yml",
        "repo:itambox-community/pyitambox:environment:pypi",
        "https://upload.pypi.org/legacy/",
        "id-token: write",
        "pypi-publish",
        "rehearsal",
        "SHA256SUMS",
        "verify_release_bundle.py",
        "generate_sbom.py",
        "generate_provenance.py",
        "pending publisher",
        "Yank",
        "no long-lived",
    ):
        assert fragment in text


def test_documentation_links_publishing_guide() -> None:
    assert "(publishing.md)" in (ROOT / "docs" / "releasing.md").read_text(encoding="utf-8")
    assert "(publishing.md)" in (ROOT / "docs" / "index.md").read_text(encoding="utf-8")
    assert "(docs/publishing.md)" in (ROOT / "README.md").read_text(encoding="utf-8")
