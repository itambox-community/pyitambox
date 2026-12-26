from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import tarfile
import uuid
import zipfile
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parents[1]
BUNDLE_SCRIPT = ROOT / "scripts" / "prepare_release_bundle.py"
SOURCE_SHA = "a" * 40
MAIN_SHA = "b" * 40
VERSION = "1.0.0rc1"
REPOSITORY = "https://github.com/itambox-community/pyitambox"
SOURCE_DATE_EPOCH = 1580601600
BUILDER_ID = f"{REPOSITORY}/.github/workflows/release.yml@refs/heads/main"


def _load_bundle() -> Any:
    spec = importlib.util.spec_from_file_location("prepare_release_bundle", BUNDLE_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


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


def _write_sbom(
    directory: Path,
    *,
    version: str = VERSION,
    source_sha: str = SOURCE_SHA,
) -> Path:
    tag = f"v{version}"
    serial = uuid.uuid5(uuid.NAMESPACE_URL, f"{REPOSITORY}@{source_sha}/sbom/{version}")
    root_ref = f"pkg:pypi/pyitambox@{version}"
    dependency_ref = "pkg:pypi/requests@2.32.5"
    payload = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "serialNumber": f"urn:uuid:{serial}",
        "version": 1,
        "metadata": {
            "component": {
                "type": "library",
                "bom-ref": root_ref,
                "name": "pyitambox",
                "version": version,
                "purl": root_ref,
            },
            "properties": [
                {"name": "pyitambox:release:version", "value": version},
                {"name": "pyitambox:release:tag", "value": tag},
                {"name": "pyitambox:source:repository", "value": REPOSITORY},
                {"name": "pyitambox:source:commit", "value": source_sha},
                {
                    "name": "pyitambox:source-date-epoch",
                    "value": str(SOURCE_DATE_EPOCH),
                },
            ],
        },
        "components": [
            {
                "type": "library",
                "bom-ref": dependency_ref,
                "name": "requests",
                "version": "2.32.5",
                "purl": dependency_ref,
            }
        ],
        "dependencies": [
            {"ref": root_ref, "dependsOn": [dependency_ref]},
            {"ref": dependency_ref, "dependsOn": []},
        ],
    }
    path = directory / f"pyitambox-{version}.cdx.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _write_provenance(
    directory: Path,
    *,
    wheel: Path,
    sdist: Path,
    sbom: Path,
    version: str = VERSION,
    source_sha: str = SOURCE_SHA,
    main_sha: str = MAIN_SHA,
    builder_id: str = BUILDER_ID,
) -> Path:
    tag = f"v{version}"
    subjects = sorted(
        [{"name": path.name, "digest": {"sha256": _sha256(path)}} for path in (wheel, sdist, sbom)],
        key=lambda subject: str(subject["name"]),
    )
    payload = {
        "_type": "https://in-toto.io/Statement/v1",
        "subject": subjects,
        "predicateType": "https://slsa.dev/provenance/v1",
        "predicate": {
            "buildDefinition": {
                "buildType": f"{REPOSITORY}/release-build/v1",
                "externalParameters": {
                    "repository": REPOSITORY,
                    "source_sha": source_sha,
                    "main_sha": main_sha,
                    "version": version,
                    "tag": tag,
                    "source_date_epoch": SOURCE_DATE_EPOCH,
                },
                "internalParameters": {
                    "package": "pyitambox",
                    "build_backend": "hatchling",
                    "source_date_epoch": SOURCE_DATE_EPOCH,
                    "signing": "unsigned",
                },
                "resolvedDependencies": [
                    {
                        "uri": f"git+{REPOSITORY}@{source_sha}",
                        "digest": {"sha1": source_sha},
                    }
                ],
            },
            "runDetails": {"builder": {"id": builder_id}},
        },
    }
    path = directory / f"pyitambox-{version}.provenance.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _release_notes(source_sha: str = SOURCE_SHA) -> str:
    return (
        f"### Added\n\n- Release note.\n\n### Release source\n\n- Client source SHA: `{source_sha}`"
    )


def _write_manifest(
    path: Path,
    *,
    version: str = VERSION,
    source_sha: str = SOURCE_SHA,
    notes: str | None = None,
) -> Path:
    payload: dict[str, Any] = {
        "version": version,
        "tag": f"v{version}",
        "source_sha": source_sha,
        "main_sha": MAIN_SHA,
        "repository": REPOSITORY,
        "source_date_epoch": SOURCE_DATE_EPOCH,
    }
    if notes is None:
        notes = _release_notes(source_sha)
    payload["release_notes"] = notes
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _evidence(
    directory: Path,
    *,
    wheel: Path,
    sdist: Path,
    version: str = VERSION,
    source_sha: str = SOURCE_SHA,
) -> tuple[Path, Path]:
    sbom = _write_sbom(directory, version=version, source_sha=source_sha)
    provenance = _write_provenance(
        directory,
        wheel=wheel,
        sdist=sdist,
        sbom=sbom,
        version=version,
        source_sha=source_sha,
    )
    return sbom, provenance


def test_prepare_bundle_verifies_artifacts_and_writes_sorted_checksums(tmp_path: Path) -> None:
    bundle = _load_bundle()
    dist = tmp_path / "dist"
    dist.mkdir()
    wheel = _write_wheel(dist)
    sdist = _write_sdist(dist)
    sbom, provenance = _evidence(tmp_path, wheel=wheel, sdist=sdist)
    manifest = _write_manifest(tmp_path / "manifest.json")
    output = tmp_path / "bundle"

    names = bundle.prepare_bundle(
        dist_dir=dist,
        bundle_dir=output,
        manifest_path=manifest,
        version=VERSION,
        source_sha=SOURCE_SHA,
        sbom_path=sbom,
        provenance_path=provenance,
    )

    assert names == sorted([wheel.name, sdist.name, sbom.name, provenance.name])
    assert (output / wheel.name).read_bytes() == wheel.read_bytes()
    assert (output / sdist.name).read_bytes() == sdist.read_bytes()
    assert (output / sbom.name).read_bytes() == sbom.read_bytes()
    assert (output / provenance.name).read_bytes() == provenance.read_bytes()
    assert (output / "release-notes.md").read_text(encoding="utf-8") == (_release_notes() + "\n")
    stored_manifest = json.loads((output / "release.json").read_text(encoding="utf-8"))
    assert stored_manifest["version"] == VERSION
    assert stored_manifest["source_sha"] == SOURCE_SHA
    assert stored_manifest["repository"] == REPOSITORY
    assert stored_manifest["source_date_epoch"] == SOURCE_DATE_EPOCH
    assert [artifact["name"] for artifact in stored_manifest["artifacts"]] == sorted(
        [wheel.name, sdist.name, sbom.name, provenance.name]
    )
    checksum_lines = (output / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    expected_names = sorted(
        [
            wheel.name,
            sdist.name,
            sbom.name,
            provenance.name,
            "release.json",
            "release-notes.md",
        ]
    )
    assert [line.split("  ", 1)[1] for line in checksum_lines] == expected_names
    for line in checksum_lines:
        digest, name = line.split("  ", 1)
        assert digest == _sha256(output / name)


def test_prepare_bundle_cli_reports_artifacts(tmp_path: Path, capsys: Any) -> None:
    bundle = _load_bundle()
    dist = tmp_path / "dist"
    dist.mkdir()
    wheel = _write_wheel(dist)
    sdist = _write_sdist(dist)
    sbom, provenance = _evidence(tmp_path, wheel=wheel, sdist=sdist)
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
            "--sbom",
            str(sbom),
            "--provenance",
            str(provenance),
        ]
    )

    assert code == 0
    stdout = capsys.readouterr().out
    assert f"release bundle prepared for {VERSION} at {SOURCE_SHA}" in stdout
    assert f"artifact: {wheel.name}" in stdout
    assert f"artifact: {sdist.name}" in stdout
    assert f"artifact: {sbom.name}" in stdout
    assert f"artifact: {provenance.name}" in stdout
    assert "artifact: SHA256SUMS" in stdout


def test_prepare_bundle_rejects_wheel_metadata_mismatch(tmp_path: Path) -> None:
    bundle = _load_bundle()
    dist = tmp_path / "dist"
    dist.mkdir()
    wheel = _write_wheel(dist, metadata_version="9.9.9")
    sdist = _write_sdist(dist)
    sbom, provenance = _evidence(tmp_path, wheel=wheel, sdist=sdist)
    manifest = _write_manifest(tmp_path / "manifest.json")

    with pytest.raises(bundle.ReleaseBundleError, match="wheel .* metadata"):
        bundle.prepare_bundle(
            dist_dir=dist,
            bundle_dir=tmp_path / "bundle",
            manifest_path=manifest,
            version=VERSION,
            source_sha=SOURCE_SHA,
            sbom_path=sbom,
            provenance_path=provenance,
        )


def test_prepare_bundle_rejects_missing_py_typed(tmp_path: Path) -> None:
    bundle = _load_bundle()
    dist = tmp_path / "dist"
    dist.mkdir()
    wheel = _write_wheel(dist, include_typed=False)
    sdist = _write_sdist(dist)
    sbom, provenance = _evidence(tmp_path, wheel=wheel, sdist=sdist)
    manifest = _write_manifest(tmp_path / "manifest.json")

    with pytest.raises(bundle.ReleaseBundleError, match="py.typed"):
        bundle.prepare_bundle(
            dist_dir=dist,
            bundle_dir=tmp_path / "bundle",
            manifest_path=manifest,
            version=VERSION,
            source_sha=SOURCE_SHA,
            sbom_path=sbom,
            provenance_path=provenance,
        )


def test_prepare_bundle_rejects_sdist_metadata_mismatch(tmp_path: Path) -> None:
    bundle = _load_bundle()
    dist = tmp_path / "dist"
    dist.mkdir()
    wheel = _write_wheel(dist)
    sdist = _write_sdist(dist, metadata_version="9.9.9")
    sbom, provenance = _evidence(tmp_path, wheel=wheel, sdist=sdist)
    manifest = _write_manifest(tmp_path / "manifest.json")

    with pytest.raises(bundle.ReleaseBundleError, match="sdist .* metadata"):
        bundle.prepare_bundle(
            dist_dir=dist,
            bundle_dir=tmp_path / "bundle",
            manifest_path=manifest,
            version=VERSION,
            source_sha=SOURCE_SHA,
            sbom_path=sbom,
            provenance_path=provenance,
        )


def test_prepare_bundle_rejects_manifest_and_artifact_set_mismatch(tmp_path: Path) -> None:
    bundle = _load_bundle()
    dist = tmp_path / "dist"
    dist.mkdir()
    wheel = _write_wheel(dist)
    sdist = _write_sdist(dist)
    sbom, provenance = _evidence(tmp_path, wheel=wheel, sdist=sdist)

    wrong_manifest = _write_manifest(tmp_path / "wrong.json", source_sha="c" * 40)
    with pytest.raises(bundle.ReleaseBundleError, match="do not match"):
        bundle.prepare_bundle(
            dist_dir=dist,
            bundle_dir=tmp_path / "bundle",
            manifest_path=wrong_manifest,
            version=VERSION,
            source_sha=SOURCE_SHA,
            sbom_path=sbom,
            provenance_path=provenance,
        )

    no_notes = _write_manifest(tmp_path / "no-notes.json", notes="")
    with pytest.raises(bundle.ReleaseBundleError, match="no release notes"):
        bundle.prepare_bundle(
            dist_dir=dist,
            bundle_dir=tmp_path / "bundle",
            manifest_path=no_notes,
            version=VERSION,
            source_sha=SOURCE_SHA,
            sbom_path=sbom,
            provenance_path=provenance,
        )

    no_sha = _write_manifest(tmp_path / "no-sha.json", notes="### Added\n\n- No SHA.")
    with pytest.raises(bundle.ReleaseBundleError, match="full source SHA"):
        bundle.prepare_bundle(
            dist_dir=dist,
            bundle_dir=tmp_path / "bundle",
            manifest_path=no_sha,
            version=VERSION,
            source_sha=SOURCE_SHA,
            sbom_path=sbom,
            provenance_path=provenance,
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
            sbom_path=sbom,
            provenance_path=provenance,
        )


def test_prepare_bundle_rejects_tampered_evidence(tmp_path: Path) -> None:
    bundle = _load_bundle()
    dist = tmp_path / "dist"
    dist.mkdir()
    wheel = _write_wheel(dist)
    sdist = _write_sdist(dist)
    sbom, provenance = _evidence(tmp_path, wheel=wheel, sdist=sdist)
    manifest = _write_manifest(tmp_path / "manifest.json")

    sbom.write_text(
        sbom.read_text(encoding="utf-8").replace(SOURCE_SHA, "d" * 40), encoding="utf-8"
    )
    with pytest.raises(bundle.ReleaseBundleError, match="SBOM property"):
        bundle.prepare_bundle(
            dist_dir=dist,
            bundle_dir=tmp_path / "bundle",
            manifest_path=manifest,
            version=VERSION,
            source_sha=SOURCE_SHA,
            sbom_path=sbom,
            provenance_path=provenance,
        )

    sbom, provenance = _evidence(tmp_path, wheel=wheel, sdist=sdist)
    provenance.write_text(
        provenance.read_text(encoding="utf-8").replace(SOURCE_SHA, "d" * 40),
        encoding="utf-8",
    )
    with pytest.raises(bundle.ReleaseBundleError, match="source_sha"):
        bundle.prepare_bundle(
            dist_dir=dist,
            bundle_dir=tmp_path / "bundle",
            manifest_path=manifest,
            version=VERSION,
            source_sha=SOURCE_SHA,
            sbom_path=sbom,
            provenance_path=provenance,
        )


def test_prepare_bundle_cli_fails_closed(tmp_path: Path, capsys: Any) -> None:
    bundle = _load_bundle()
    dist = tmp_path / "dist"
    dist.mkdir()
    wheel = _write_wheel(dist, metadata_version="9.9.9")
    sdist = _write_sdist(dist)
    sbom, provenance = _evidence(tmp_path, wheel=wheel, sdist=sdist)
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
            "--sbom",
            str(sbom),
            "--provenance",
            str(provenance),
        ]
    )

    assert code == 1
    assert "release bundle failed" in capsys.readouterr().err
    assert not (output / "pyitambox-1.0.0rc1-py3-none-any.whl").exists()
