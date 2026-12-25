from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import tarfile
import zipfile
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parents[1]
BOUNDARY_SCRIPT = ROOT / "scripts" / "check_publish_boundary.py"
BUNDLE_SCRIPT = ROOT / "scripts" / "prepare_release_bundle.py"
PUBLISH_WORKFLOW = ROOT / ".github" / "workflows" / "publish-pypi.yml"
SOURCE_SHA = "a" * 40
MAIN_SHA = "b" * 40
VERSION = "1.0.0rc1"
NOTES = "### Added\n\n- Release note."


def _load_script(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_wheel(
    directory: Path, *, version: str = VERSION, metadata_version: str = VERSION
) -> Path:
    path = directory / f"pyitambox-{version}-py3-none-any.whl"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            f"pyitambox-{version}.dist-info/METADATA",
            f"Metadata-Version: 2.1\nName: pyitambox\nVersion: {metadata_version}\n",
        )
        archive.writestr("pyitambox/py.typed", "")
    return path


def _write_sdist(directory: Path, *, version: str = VERSION) -> Path:
    path = directory / f"pyitambox-{version}.tar.gz"
    data = (f"Metadata-Version: 2.1\nName: pyitambox\nVersion: {version}\n").encode()
    with tarfile.open(path, "w:gz") as archive:
        info = tarfile.TarInfo(f"pyitambox-{version}/PKG-INFO")
        info.size = len(data)
        archive.addfile(info, io.BytesIO(data))
    return path


def _manifest(mode: str = "rehearsal", **overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "version": VERSION,
        "tag": f"v{VERSION}",
        "source_sha": SOURCE_SHA,
        "short_sha": SOURCE_SHA[:12],
        "main_ref": "HEAD",
        "main_sha": MAIN_SHA,
        "mode": mode,
        "prerelease": True,
        "artifact_name": f"pyitambox-release-{VERSION}-{SOURCE_SHA[:12]}",
        "release_notes": NOTES,
    }
    payload.update(overrides)
    return payload


def _prepare_bundle(
    tmp_path: Path,
    *,
    mode: str = "rehearsal",
    manifest_overrides: dict[str, Any] | None = None,
    wheel_metadata_version: str = VERSION,
) -> tuple[Path, Path]:
    bundle = _load_script("prepare_release_bundle", BUNDLE_SCRIPT)
    dist = tmp_path / "dist"
    dist.mkdir(parents=True, exist_ok=True)
    _write_wheel(dist, metadata_version=wheel_metadata_version)
    _write_sdist(dist)
    manifest = _manifest(mode, **(manifest_overrides or {}))
    manifest_path = tmp_path / "release.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    output = tmp_path / "bundle"
    bundle.prepare_bundle(
        dist_dir=dist,
        bundle_dir=output,
        manifest_path=manifest_path,
        version=str(manifest["version"]),
        source_sha=str(manifest["source_sha"]),
    )
    return output, output / "release.json"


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
    assert report["trusted_publisher"] == {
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
        "long_lived_credentials": "not-configured",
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
        "release_manifest": "passed",
        "workflow_permissions": "passed",
        "long_lived_credentials": "absent",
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
    with pytest.raises(check.PublishBoundaryError, match="SHA256SUMS"):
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
    wrong_wheel = _write_wheel(bad_dist, metadata_version="9.9.9")
    (bundle / wrong_wheel.name).write_bytes(wrong_wheel.read_bytes())

    with pytest.raises(check.PublishBoundaryError, match="metadata is"):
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
