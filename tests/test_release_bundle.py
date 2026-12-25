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
BUNDLE_SCRIPT = ROOT / "scripts" / "prepare_release_bundle.py"
SOURCE_SHA = "a" * 40
VERSION = "1.0.0rc1"


def _load_bundle() -> Any:
    spec = importlib.util.spec_from_file_location("prepare_release_bundle", BUNDLE_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_wheel(
    directory: Path,
    *,
    version: str = VERSION,
    metadata_version: str | None = None,
    include_typed: bool = True,
) -> Path:
    path = directory / f"pyitambox-{version}-py3-none-any.whl"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            f"pyitambox-{version}.dist-info/METADATA",
            f"Metadata-Version: 2.1\nName: pyitambox\nVersion: {metadata_version or version}\n",
        )
        if include_typed:
            archive.writestr("pyitambox/py.typed", "")
    return path


def _write_sdist(
    directory: Path,
    *,
    version: str = VERSION,
    metadata_version: str | None = None,
) -> Path:
    path = directory / f"pyitambox-{version}.tar.gz"
    data = (
        f"Metadata-Version: 2.1\nName: pyitambox\nVersion: {metadata_version or version}\n"
    ).encode()
    with tarfile.open(path, "w:gz") as archive:
        info = tarfile.TarInfo(f"pyitambox-{version}/PKG-INFO")
        info.size = len(data)
        archive.addfile(info, io.BytesIO(data))
    return path


def _write_manifest(
    path: Path,
    *,
    version: str = VERSION,
    source_sha: str = SOURCE_SHA,
    notes: str | None = "### Added\n\n- Release note.",
) -> Path:
    payload: dict[str, Any] = {"version": version, "source_sha": source_sha}
    if notes is not None:
        payload["release_notes"] = notes
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_prepare_bundle_verifies_artifacts_and_writes_sorted_checksums(tmp_path: Path) -> None:
    bundle = _load_bundle()
    dist = tmp_path / "dist"
    dist.mkdir()
    wheel = _write_wheel(dist)
    sdist = _write_sdist(dist)
    manifest = _write_manifest(tmp_path / "manifest.json")
    output = tmp_path / "bundle"

    names = bundle.prepare_bundle(
        dist_dir=dist,
        bundle_dir=output,
        manifest_path=manifest,
        version=VERSION,
        source_sha=SOURCE_SHA,
    )

    assert names == [wheel.name, sdist.name]
    assert (output / wheel.name).read_bytes() == wheel.read_bytes()
    assert (output / sdist.name).read_bytes() == sdist.read_bytes()
    assert (output / "release-notes.md").read_text(encoding="utf-8") == (
        "### Added\n\n- Release note.\n"
    )
    stored_manifest = json.loads((output / "release.json").read_text(encoding="utf-8"))
    assert stored_manifest["version"] == VERSION
    assert stored_manifest["source_sha"] == SOURCE_SHA
    checksum_lines = (output / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    assert checksum_lines == [
        f"{hashlib.sha256(wheel.read_bytes()).hexdigest()}  {wheel.name}",
        f"{hashlib.sha256(sdist.read_bytes()).hexdigest()}  {sdist.name}",
    ]


def test_prepare_bundle_cli_reports_artifacts(tmp_path: Path, capsys: Any) -> None:
    bundle = _load_bundle()
    dist = tmp_path / "dist"
    dist.mkdir()
    wheel = _write_wheel(dist)
    sdist = _write_sdist(dist)
    manifest = _write_manifest(tmp_path / "manifest.json")
    output = tmp_path / "bundle"

    code = bundle.main(
        [
            "--dist-dir",
            str(dist),
            "--bundle-dir",
            str(output),
            "--manifest",
            str(manifest),
            "--version",
            VERSION,
            "--source-sha",
            SOURCE_SHA,
        ]
    )

    assert code == 0
    stdout = capsys.readouterr().out
    assert f"release bundle prepared for {VERSION} at {SOURCE_SHA}" in stdout
    assert f"artifact: {wheel.name}" in stdout
    assert f"artifact: {sdist.name}" in stdout
    assert "artifact: SHA256SUMS" in stdout


def test_prepare_bundle_rejects_wheel_metadata_mismatch(tmp_path: Path) -> None:
    bundle = _load_bundle()
    dist = tmp_path / "dist"
    dist.mkdir()
    _write_wheel(dist, metadata_version="9.9.9")
    _write_sdist(dist)
    manifest = _write_manifest(tmp_path / "manifest.json")

    with pytest.raises(bundle.ReleaseBundleError, match="wheel .* metadata"):
        bundle.prepare_bundle(
            dist_dir=dist,
            bundle_dir=tmp_path / "bundle",
            manifest_path=manifest,
            version=VERSION,
            source_sha=SOURCE_SHA,
        )


def test_prepare_bundle_rejects_missing_py_typed(tmp_path: Path) -> None:
    bundle = _load_bundle()
    dist = tmp_path / "dist"
    dist.mkdir()
    _write_wheel(dist, include_typed=False)
    _write_sdist(dist)
    manifest = _write_manifest(tmp_path / "manifest.json")

    with pytest.raises(bundle.ReleaseBundleError, match="py.typed"):
        bundle.prepare_bundle(
            dist_dir=dist,
            bundle_dir=tmp_path / "bundle",
            manifest_path=manifest,
            version=VERSION,
            source_sha=SOURCE_SHA,
        )


def test_prepare_bundle_rejects_sdist_metadata_mismatch(tmp_path: Path) -> None:
    bundle = _load_bundle()
    dist = tmp_path / "dist"
    dist.mkdir()
    _write_wheel(dist)
    _write_sdist(dist, metadata_version="9.9.9")
    manifest = _write_manifest(tmp_path / "manifest.json")

    with pytest.raises(bundle.ReleaseBundleError, match="sdist .* metadata"):
        bundle.prepare_bundle(
            dist_dir=dist,
            bundle_dir=tmp_path / "bundle",
            manifest_path=manifest,
            version=VERSION,
            source_sha=SOURCE_SHA,
        )


def test_prepare_bundle_rejects_manifest_and_artifact_set_mismatch(tmp_path: Path) -> None:
    bundle = _load_bundle()
    dist = tmp_path / "dist"
    dist.mkdir()
    _write_wheel(dist)
    _write_sdist(dist)

    wrong_manifest = _write_manifest(tmp_path / "wrong.json", source_sha="b" * 40)
    with pytest.raises(bundle.ReleaseBundleError, match="do not match"):
        bundle.prepare_bundle(
            dist_dir=dist,
            bundle_dir=tmp_path / "bundle",
            manifest_path=wrong_manifest,
            version=VERSION,
            source_sha=SOURCE_SHA,
        )

    no_notes = _write_manifest(tmp_path / "no-notes.json", notes=None)
    with pytest.raises(bundle.ReleaseBundleError, match="no release notes"):
        bundle.prepare_bundle(
            dist_dir=dist,
            bundle_dir=tmp_path / "bundle",
            manifest_path=no_notes,
            version=VERSION,
            source_sha=SOURCE_SHA,
        )

    _write_wheel(dist, version="1.0.0")
    valid_manifest = _write_manifest(tmp_path / "valid.json")
    with pytest.raises(bundle.ReleaseBundleError, match="exactly one wheel"):
        bundle.prepare_bundle(
            dist_dir=dist,
            bundle_dir=tmp_path / "bundle",
            manifest_path=valid_manifest,
            version=VERSION,
            source_sha=SOURCE_SHA,
        )


def test_prepare_bundle_cli_fails_closed(tmp_path: Path, capsys: Any) -> None:
    bundle = _load_bundle()
    dist = tmp_path / "dist"
    dist.mkdir()
    _write_wheel(dist, metadata_version="9.9.9")
    _write_sdist(dist)
    manifest = _write_manifest(tmp_path / "manifest.json")
    output = tmp_path / "bundle"

    code = bundle.main(
        [
            "--dist-dir",
            str(dist),
            "--bundle-dir",
            str(output),
            "--manifest",
            str(manifest),
            "--version",
            VERSION,
            "--source-sha",
            SOURCE_SHA,
        ]
    )

    assert code == 1
    assert "release bundle failed" in capsys.readouterr().err
    assert not (output / "pyitambox-1.0.0rc1-py3-none-any.whl").exists()
