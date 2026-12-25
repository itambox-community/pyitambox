from __future__ import annotations

import hashlib
import importlib.util
import json
import tomllib
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parents[1]
BOUNDARY_SCRIPT = ROOT / "scripts" / "check_publish_boundary.py"
BUNDLE_SCRIPT = ROOT / "scripts" / "prepare_release_bundle.py"
PUBLISH_WORKFLOW = ROOT / ".github" / "workflows" / "publish-pypi.yml"
SOURCE_SHA = "a" * 40
MAIN_SHA = "b" * 40
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
VERSION = str(PROJECT["project"]["version"])
NOTES = "### Added\n\n- Evidence test note."
PUBLISH_BUILDER_ID = (
    "https://github.com/itambox-community/pyitambox/.github/workflows/"
    "publish-pypi.yml@refs/heads/main"
)


def _load_script(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _evidence_module() -> Any:
    return _load_script("release_evidence_support", ROOT / "tests" / "test_release_evidence.py")


def _prepare_bundle(
    tmp_path: Path,
    *,
    mode: str = "rehearsal",
    manifest_overrides: dict[str, Any] | None = None,
    wheel_metadata_version: str | None = None,
) -> tuple[Path, Path]:
    assert wheel_metadata_version is None
    bundle = _evidence_module()._build_bundle(
        tmp_path / "evidence-bundle",
        builder_id=PUBLISH_BUILDER_ID,
        mode=mode,
    )
    manifest = bundle / "release.json"
    if manifest_overrides:
        payload = json.loads(manifest.read_text(encoding="utf-8"))
        payload.update(manifest_overrides)
        manifest.write_text(json.dumps(payload), encoding="utf-8")
    return bundle, manifest


def _boundary() -> Any:
    return _load_script("check_publish_boundary", BOUNDARY_SCRIPT)


def test_rehearsal_reaches_upload_boundary_with_publishing_disabled(tmp_path: Path) -> None:
    check = _boundary()
    bundle, manifest = _prepare_bundle(tmp_path)
    report_path = tmp_path / "report" / "boundary.json"

    code = check.main(
        [
            "--bundle-dir",
            str(bundle),
            "--manifest",
            str(manifest),
            "--workflow",
            str(PUBLISH_WORKFLOW),
            "--mode",
            "rehearsal",
            "--report",
            str(report_path),
        ]
    )

    assert code == 0
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["status"] == "upload-boundary-reached"
    assert report["mode"] == "rehearsal"
    assert report["publishing_enabled"] is False
    assert report["network_request_sent"] is False
    assert report["project"] == "pyitambox"
    assert report["version"] == VERSION
    assert report["tag"] == f"v{VERSION}"
    assert report["prerelease"] is True
    assert report["publisher_mapping"] == {
        "publisher": "github-actions-oidc",
        "pypi_project": "pyitambox",
        "github_owner": "itambox-community",
        "github_repository": "pyitambox",
        "workflow": ".github/workflows/publish-pypi.yml",
        "environment": "pypi",
        "oidc_audience": "pypi",
        "oidc_subject": "repo:itambox-community/pyitambox:environment:pypi",
        "upload_url": "https://upload.pypi.org/legacy/",
        "action": "pypa/gh-action-pypi-publish@7245906fb61fa33a13554f9d5fb856fe61758086",
    }
    assert report["distributions"] == [
        {
            "filename": f"pyitambox-{VERSION}-py3-none-any.whl",
            "sha256": hashlib.sha256(
                (bundle / f"pyitambox-{VERSION}-py3-none-any.whl").read_bytes()
            ).hexdigest(),
        },
        {
            "filename": f"pyitambox-{VERSION}.tar.gz",
            "sha256": hashlib.sha256(
                (bundle / f"pyitambox-{VERSION}.tar.gz").read_bytes()
            ).hexdigest(),
        },
    ]
    assert report["checks"] == {
        "distribution_metadata": "passed",
        "checksums": "passed",
        "artifact_evidence": "passed",
        "release_manifest": "passed",
        "workflow_permissions": "passed",
        "environment_clean": "passed",
    }


def test_rehearsal_cli_reports_boundary_and_never_uploads(tmp_path: Path, capsys: Any) -> None:
    check = _boundary()
    bundle, manifest = _prepare_bundle(tmp_path)

    code = check.main(
        [
            "--bundle-dir",
            str(bundle),
            "--manifest",
            str(manifest),
            "--workflow",
            str(PUBLISH_WORKFLOW),
            "--mode",
            "rehearsal",
        ]
    )

    assert code == 0
    output = capsys.readouterr().out
    assert "pypi publish boundary check passed" in output
    assert "trusted publisher: github-actions-oidc" in output
    assert "environment=pypi" in output
    assert "upload endpoint: https://upload.pypi.org/legacy/" in output
    assert "upload boundary reached: publishing disabled in rehearsal mode" in output


def test_publish_mode_reaches_boundary_then_hands_off(tmp_path: Path) -> None:
    check = _boundary()
    bundle, manifest = _prepare_bundle(tmp_path, mode="pypi-publish")

    report = check.check_publish_boundary(
        bundle_dir=bundle,
        manifest_path=manifest,
        workflow_path=PUBLISH_WORKFLOW,
        mode="pypi-publish",
        environ={},
    )

    assert report["publishing_enabled"] is True
    assert report["network_request_sent"] is False
    assert "next step is the trusted-publishing upload action" in report["note"]


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"tag": "v9.9.9"}, "must equal"),
        ({"source_sha": "a" * 39}, "full 40-character SHA"),
        ({"main_sha": "not-a-sha"}, "main_sha must be a full 40-character SHA"),
        ({"mode": "rehearsal"}, "does not match requested mode"),
        ({"mode": "publish"}, "must be one of"),
        ({"release_notes": "   "}, "no release notes"),
        ({"prerelease": "yes"}, "prerelease must be a boolean"),
    ],
)
def test_boundary_rejects_invalid_manifest(
    tmp_path: Path, overrides: dict[str, Any], message: str
) -> None:
    check = _boundary()
    bundle, manifest = _prepare_bundle(tmp_path, mode="pypi-publish")
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    payload.update(overrides)
    manifest.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(check.PublishBoundaryError, match=message):
        check.check_publish_boundary(
            bundle_dir=bundle,
            manifest_path=manifest,
            workflow_path=PUBLISH_WORKFLOW,
            mode="pypi-publish",
            environ={},
        )


def test_boundary_rejects_tampered_or_mismatched_bundle(tmp_path: Path) -> None:
    check = _boundary()
    bundle, manifest = _prepare_bundle(tmp_path)

    wheel = bundle / f"pyitambox-{VERSION}-py3-none-any.whl"
    wheel.write_bytes(wheel.read_bytes() + b"tampered")
    with pytest.raises(check.PublishBoundaryError, match="does not match|SHA256SUMS"):
        check.check_publish_boundary(
            bundle_dir=bundle,
            manifest_path=manifest,
            workflow_path=PUBLISH_WORKFLOW,
            mode="rehearsal",
            environ={},
        )

    bundle2, manifest2 = _prepare_bundle(tmp_path / "extra")
    (bundle2 / "unexpected.txt").write_text("extra\n", encoding="utf-8")
    with pytest.raises(check.PublishBoundaryError, match="contents mismatch"):
        check.check_publish_boundary(
            bundle_dir=bundle2,
            manifest_path=manifest2,
            workflow_path=PUBLISH_WORKFLOW,
            mode="rehearsal",
            environ={},
        )

    bundle3, manifest3 = _prepare_bundle(tmp_path / "wrong-manifest")
    external = tmp_path / "wrong-manifest" / "external.json"
    payload = json.loads(manifest3.read_text(encoding="utf-8"))
    payload["main_sha"] = "c" * 40
    external.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(check.PublishBoundaryError, match="does not match the validated manifest"):
        check.check_publish_boundary(
            bundle_dir=bundle3,
            manifest_path=external,
            workflow_path=PUBLISH_WORKFLOW,
            mode="rehearsal",
            environ={},
        )


def test_boundary_rejects_distribution_metadata_mismatch(tmp_path: Path) -> None:
    check = _boundary()
    bundle, manifest = _prepare_bundle(tmp_path)
    bad_dist = tmp_path / "bad-dist"
    bad_dist.mkdir()
    wrong_wheel = _evidence_module()._normalized_wheel(bad_dist, metadata_version="9.9.9")
    (bundle / wrong_wheel.name).write_bytes(wrong_wheel.read_bytes())

    with pytest.raises(check.PublishBoundaryError, match="metadata|does not match|SHA256SUMS"):
        check.check_publish_boundary(
            bundle_dir=bundle,
            manifest_path=manifest,
            workflow_path=PUBLISH_WORKFLOW,
            mode="rehearsal",
            environ={},
        )


def test_boundary_rejects_changed_release_notes(tmp_path: Path) -> None:
    check = _boundary()
    bundle, manifest = _prepare_bundle(tmp_path)
    (bundle / "release-notes.md").write_text("tampered\n", encoding="utf-8")

    with pytest.raises(check.PublishBoundaryError, match="release-notes.md"):
        check.check_publish_boundary(
            bundle_dir=bundle,
            manifest_path=manifest,
            workflow_path=PUBLISH_WORKFLOW,
            mode="rehearsal",
            environ={},
        )


@pytest.mark.parametrize(
    "variable",
    [
        "TWINE_PASSWORD",
        "TWINE_USERNAME",
        "PYPI_API_TOKEN",
        "PYPI_TOKEN",
        "UV_PUBLISH_TOKEN",
        "HATCH_INDEX_AUTH",
        "POETRY_PYPI_TOKEN_PYPI",
    ],
)
def test_boundary_rejects_present_long_lived_credentials(tmp_path: Path, variable: str) -> None:
    check = _boundary()
    bundle, manifest = _prepare_bundle(tmp_path)

    with pytest.raises(check.PublishBoundaryError, match=variable) as excinfo:
        check.check_publish_boundary(
            bundle_dir=bundle,
            manifest_path=manifest,
            workflow_path=PUBLISH_WORKFLOW,
            mode="rehearsal",
            environ={variable: "do-not-print-this-value"},
        )
    assert "do-not-print-this-value" not in str(excinfo.value)


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("name: Publish to PyPI", "name: Release", "missing required configuration"),
        (
            "    environment:\n      name: pypi\n      url:",
            "    environment:\n      name: release\n      url:",
            "environment must be named",
        ),
        (
            "          - pypi-publish",
            "          - publish",
            "must offer the pypi-publish mode",
        ),
        (
            "          skip-existing: false",
            "          skip-existing: true",
            "forbidden configuration",
        ),
        (
            "    permissions:\n      contents: read\n      id-token: write",
            "    permissions:\n      contents: read",
            "missing required configuration",
        ),
        (
            (
                "  validate:\n    name: Validate publication metadata\n"
                "    runs-on: ubuntu-latest\n    permissions:\n      contents: read"
            ),
            (
                "  validate:\n    name: Validate publication metadata\n"
                "    runs-on: ubuntu-latest\n    permissions:\n"
                "      contents: read\n      id-token: write"
            ),
            "id-token: write exactly once",
        ),
        (
            "      - name: Publish package distributions to PyPI",
            (
                "      - name: Publish package distributions to PyPI\n"
                "        env:\n          TWINE_PASSWORD: ${{ secrets.PYPI_TOKEN }}"
            ),
            "forbidden configuration",
        ),
        (
            "      - name: Stage only the verified distributions for upload",
            (
                "      - name: Stage only the verified distributions for upload\n"
                "        env:\n          password: example"
            ),
            "must not configure an upload password",
        ),
        (
            "pypa/gh-action-pypi-publish@7245906fb61fa33a13554f9d5fb856fe61758086",
            "pypa/gh-action-pypi-publish@release/v1",
            "missing required configuration",
        ),
        (
            "      - name: Check out main history for review ancestry",
            (
                "  pull_request_target:\n    types: [opened]\n\n"
                "  validate:\n    name: x\n    steps:\n"
                "      - name: Check out main history for review ancestry"
            ),
            "forbidden configuration",
        ),
    ],
)
def test_boundary_rejects_unsafe_or_unpinned_workflow(
    tmp_path: Path, old: str, new: str, message: str
) -> None:
    check = _boundary()
    bundle, manifest = _prepare_bundle(tmp_path)
    workflow_dir = tmp_path / "workflow"
    workflow_dir.mkdir()
    workflow = workflow_dir / "publish-pypi.yml"
    text = PUBLISH_WORKFLOW.read_text(encoding="utf-8")
    assert old in text
    workflow.write_text(text.replace(old, new, 1), encoding="utf-8")

    with pytest.raises(check.PublishBoundaryError, match=message):
        check.check_publish_boundary(
            bundle_dir=bundle,
            manifest_path=manifest,
            workflow_path=workflow,
            mode="rehearsal",
            environ={},
        )


def test_boundary_rejects_workflow_outside_publish_job_and_wrong_filename(tmp_path: Path) -> None:
    check = _boundary()
    bundle, manifest = _prepare_bundle(tmp_path)
    workflow_dir = tmp_path / "workflow"
    workflow_dir.mkdir()
    wrong_name = workflow_dir / "release.yml"
    wrong_name.write_text(PUBLISH_WORKFLOW.read_text(encoding="utf-8"), encoding="utf-8")
    with pytest.raises(check.PublishBoundaryError, match="must be named 'publish-pypi.yml'"):
        check.check_publish_boundary(
            bundle_dir=bundle,
            manifest_path=manifest,
            workflow_path=wrong_name,
            mode="rehearsal",
            environ={},
        )

    scoped = workflow_dir / "publish-pypi.yml"
    original = PUBLISH_WORKFLOW.read_text(encoding="utf-8")
    moved = original.replace("      contents: read\n      id-token: write", "      contents: read")
    moved = moved.replace(
        "    permissions:\n      contents: read\n    outputs:",
        "    permissions:\n      contents: read\n      id-token: write\n    outputs:",
    )
    scoped.write_text(moved, encoding="utf-8")
    with pytest.raises(check.PublishBoundaryError, match="must be scoped to the publish job"):
        check.check_publish_boundary(
            bundle_dir=bundle,
            manifest_path=manifest,
            workflow_path=scoped,
            mode="rehearsal",
            environ={},
        )


def test_boundary_script_performs_no_network_upload() -> None:
    source = BOUNDARY_SCRIPT.read_text(encoding="utf-8")
    for forbidden in (
        "urllib",
        "requests",
        "http.client",
        "twine upload",
        "uv publish",
        "subprocess",
    ):
        assert forbidden not in source
