from __future__ import annotations

import gzip
import hashlib
import importlib.util
import io
import json
import re
import subprocess
import tarfile
import tomllib
import zipfile
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parents[1]
SCRIPTS = ROOT / "scripts"
SOURCE_SHA = "a" * 40
MAIN_SHA = "b" * 40
REPOSITORY = "https://github.com/itambox-community/pyitambox"
SOURCE_DATE_EPOCH = 1580601600
BUILDER_ID = f"{REPOSITORY}/.github/workflows/release.yml@refs/heads/main"
NORMALIZED_ZIP_TIMESTAMP = (2020, 2, 2, 0, 0, 0)

PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
VERSION = str(PROJECT["project"]["version"])
TAG = f"v{VERSION}"
DIRECT_DEPENDENCIES = list(PROJECT["project"]["dependencies"])


def _is_prerelease(version: str) -> bool:
    return bool(re.search(r"(?:a|b|rc)[0-9]+|\.dev[0-9]+", version.split("+", 1)[0]))


def _release_notes(source_sha: str = SOURCE_SHA) -> str:
    return (
        "### Added\n\n- Evidence test note.\n\n"
        "### Release source\n\n"
        f"- Client source SHA: `{source_sha}`"
    )


def _load_script(name: str) -> Any:
    filename = {
        "sbom": "generate_sbom.py",
        "provenance": "generate_provenance.py",
        "prepare": "prepare_release_bundle.py",
        "verify": "verify_release_bundle.py",
        "reproducible": "verify_reproducible_build.py",
    }[name]
    spec = importlib.util.spec_from_file_location(f"script_{name}", SCRIPTS / filename)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _normalized_wheel(
    directory: Path,
    *,
    version: str = VERSION,
    dependencies: list[str] | None = None,
    metadata_version: str | None = None,
    include_typed: bool = True,
    timestamp: tuple[int, int, int, int, int, int] = NORMALIZED_ZIP_TIMESTAMP,
) -> Path:
    path = directory / f"pyitambox-{version}-py3-none-any.whl"
    lines = [
        "Metadata-Version: 2.1",
        "Name: pyitambox",
        f"Version: {metadata_version or version}",
    ]
    for dependency in dependencies if dependencies is not None else DIRECT_DEPENDENCIES:
        lines.append(f"Requires-Dist: {dependency}")
    metadata = "\n".join(lines) + "\n"

    def add(archive: zipfile.ZipFile, name: str, data: str) -> None:
        info = zipfile.ZipInfo(name, date_time=timestamp)
        archive.writestr(info, data)

    with zipfile.ZipFile(path, "w") as archive:
        add(archive, f"pyitambox-{version}.dist-info/METADATA", metadata)
        if include_typed:
            add(archive, "pyitambox/py.typed", "")
    return path


def _normalized_sdist(
    directory: Path,
    *,
    version: str = VERSION,
    metadata_version: str | None = None,
    member_mtime: int = SOURCE_DATE_EPOCH,
    gzip_mtime: int = SOURCE_DATE_EPOCH,
    uid: int = 0,
    gid: int = 0,
    uname: str = "",
    gname: str = "",
) -> Path:
    path = directory / f"pyitambox-{version}.tar.gz"
    data = (
        f"Metadata-Version: 2.1\nName: pyitambox\nVersion: {metadata_version or version}\n"
    ).encode()
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        info = tarfile.TarInfo(f"pyitambox-{version}/PKG-INFO")
        info.size = len(data)
        info.mtime = member_mtime
        info.uid = uid
        info.gid = gid
        info.uname = uname
        info.gname = gname
        archive.addfile(info, io.BytesIO(data))
    path.write_bytes(gzip.compress(buffer.getvalue(), mtime=gzip_mtime))
    return path


def _build_bundle(
    directory: Path,
    *,
    wheel_timestamp: tuple[int, int, int, int, int, int] = NORMALIZED_ZIP_TIMESTAMP,
    wheel_dependencies: list[str] | None = None,
    sdist_member_mtime: int = SOURCE_DATE_EPOCH,
    sdist_gzip_mtime: int = SOURCE_DATE_EPOCH,
    builder_id: str = BUILDER_ID,
    mode: str = "rehearsal",
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    dist = directory / "dist"
    dist.mkdir()
    wheel = _normalized_wheel(
        dist,
        dependencies=wheel_dependencies,
        timestamp=wheel_timestamp,
    )
    sdist = _normalized_sdist(
        dist,
        member_mtime=sdist_member_mtime,
        gzip_mtime=sdist_gzip_mtime,
    )

    sbom_module = _load_script("sbom")
    evidence = directory / "evidence"
    evidence.mkdir()
    sbom_path = evidence / f"pyitambox-{VERSION}.cdx.json"
    sbom = sbom_module.build_sbom(
        root=ROOT,
        version=VERSION,
        source_sha=SOURCE_SHA,
        tag=TAG,
    )
    sbom_module.write_sbom(sbom, sbom_path)

    provenance_module = _load_script("provenance")
    provenance_path = evidence / f"pyitambox-{VERSION}.provenance.json"
    statement = provenance_module.build_provenance(
        artifacts=[wheel, sdist, sbom_path],
        version=VERSION,
        tag=TAG,
        source_sha=SOURCE_SHA,
        main_sha=MAIN_SHA,
        builder_id=builder_id,
    )
    provenance_module.write_provenance(statement, provenance_path)

    manifest_path = directory / "release-manifest.json"
    manifest = {
        "version": VERSION,
        "tag": TAG,
        "source_sha": SOURCE_SHA,
        "short_sha": SOURCE_SHA[:12],
        "main_ref": "HEAD",
        "main_sha": MAIN_SHA,
        "repository": REPOSITORY,
        "source_date_epoch": SOURCE_DATE_EPOCH,
        "mode": mode,
        "prerelease": _is_prerelease(VERSION),
        "artifact_name": f"pyitambox-release-{VERSION}-{SOURCE_SHA[:12]}",
        "release_notes": _release_notes(),
    }
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    bundle = directory / "bundle"
    prepare_module = _load_script("prepare")
    prepare_module.prepare_bundle(
        dist_dir=dist,
        bundle_dir=bundle,
        manifest_path=manifest_path,
        version=VERSION,
        source_sha=SOURCE_SHA,
        sbom_path=sbom_path,
        provenance_path=provenance_path,
    )
    return bundle


def test_generate_sbom_is_deterministic_and_binds_source(tmp_path: Path) -> None:
    module = _load_script("sbom")

    first = module.build_sbom(
        root=ROOT,
        version=VERSION,
        source_sha=SOURCE_SHA,
        tag=TAG,
    )
    second = module.build_sbom(
        root=ROOT,
        version=VERSION,
        source_sha=SOURCE_SHA,
        tag=TAG,
    )

    assert first == second
    assert first["bomFormat"] == "CycloneDX"
    assert first["specVersion"] == "1.6"
    assert first["serialNumber"] == module.sbom_serial_number(SOURCE_SHA, VERSION)
    component_names = [component["name"] for component in first["components"]]
    assert component_names == sorted(component_names)
    assert "requests" in component_names
    assert all(name == module.normalize_name(name) for name in component_names)
    root_ref = f"pkg:pypi/pyitambox@{VERSION}"
    root_node = first["dependencies"][0]
    assert root_node["ref"] == root_ref
    assert any(node["dependsOn"] for node in first["dependencies"])
    assert {node["ref"] for node in first["dependencies"]} == {
        root_ref,
        *(component["bom-ref"] for component in first["components"]),
    }
    properties = {item["name"]: item["value"] for item in first["metadata"]["properties"]}
    assert properties == {
        "pyitambox:release:version": VERSION,
        "pyitambox:release:tag": TAG,
        "pyitambox:source:repository": REPOSITORY,
        "pyitambox:source:commit": SOURCE_SHA,
        "pyitambox:source-date-epoch": str(SOURCE_DATE_EPOCH),
    }
    other = module.build_sbom(
        root=ROOT,
        version=VERSION,
        source_sha="c" * 40,
        tag=TAG,
    )
    assert other["serialNumber"] != first["serialNumber"]

    output = tmp_path / "sbom.json"
    code = module.main(
        [
            "--root",
            str(ROOT),
            "--version",
            VERSION,
            "--source-sha",
            SOURCE_SHA,
            "--tag",
            TAG,
            "--output",
            str(output),
        ]
    )
    assert code == 0
    assert json.loads(output.read_text(encoding="utf-8")) == first


def test_generate_sbom_rejects_invalid_inputs(tmp_path: Path, capsys: Any) -> None:
    module = _load_script("sbom")

    with pytest.raises(module.SbomError, match="source_sha"):
        module.build_sbom(root=ROOT, version=VERSION, source_sha="abc", tag=TAG)
    with pytest.raises(module.SbomError, match="must equal"):
        module.build_sbom(
            root=ROOT,
            version=VERSION,
            source_sha=SOURCE_SHA,
            tag="v9.9.9",
        )
    with pytest.raises(module.SbomError, match="does not match"):
        module.build_sbom(root=ROOT, version="9.9.9", source_sha=SOURCE_SHA, tag="v9.9.9")
    with pytest.raises(module.SbomError, match="negative"):
        module.build_sbom(
            root=ROOT,
            version=VERSION,
            source_sha=SOURCE_SHA,
            tag=TAG,
            source_date_epoch=-1,
        )
    assert module.normalize_name("Foo_Bar.Baz") == "foo-bar-baz"
    assert module.requirement_name("requests[socks]>=2") == "requests"
    with pytest.raises(module.SbomError, match="cannot parse"):
        module.requirement_name(">=2.0")

    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(module.SbomError, match="pyproject.toml"):
        module.build_sbom(root=empty, version=VERSION, source_sha=SOURCE_SHA, tag=TAG)
    code = module.main(
        [
            "--root",
            str(empty),
            "--version",
            VERSION,
            "--source-sha",
            SOURCE_SHA,
            "--tag",
            TAG,
            "--output",
            str(tmp_path / "out.json"),
        ]
    )
    assert code == 1
    assert "SBOM generation failed" in capsys.readouterr().err


def test_generate_provenance_is_deterministic_and_sorted(tmp_path: Path) -> None:
    module = _load_script("provenance")
    first_artifact = tmp_path / "b.whl"
    second_artifact = tmp_path / "a.tar.gz"
    first_artifact.write_bytes(b"wheel")
    second_artifact.write_bytes(b"sdist")

    statement = module.build_provenance(
        artifacts=[first_artifact, second_artifact],
        version=VERSION,
        tag=TAG,
        source_sha=SOURCE_SHA,
        main_sha=MAIN_SHA,
        builder_id=BUILDER_ID,
    )
    repeated = module.build_provenance(
        artifacts=[second_artifact, first_artifact],
        version=VERSION,
        tag=TAG,
        source_sha=SOURCE_SHA,
        main_sha=MAIN_SHA,
        builder_id=BUILDER_ID,
    )

    assert statement == repeated
    assert statement["_type"] == "https://in-toto.io/Statement/v1"
    assert statement["predicateType"] == "https://slsa.dev/provenance/v1"
    assert [subject["name"] for subject in statement["subject"]] == [
        second_artifact.name,
        first_artifact.name,
    ]
    assert (
        statement["subject"][0]["digest"]["sha256"]
        == hashlib.sha256(second_artifact.read_bytes()).hexdigest()
    )
    build_definition = statement["predicate"]["buildDefinition"]
    assert build_definition["buildType"] == f"{REPOSITORY}/release-build/v1"
    assert build_definition["externalParameters"] == {
        "repository": REPOSITORY,
        "source_sha": SOURCE_SHA,
        "main_sha": MAIN_SHA,
        "version": VERSION,
        "tag": TAG,
        "source_date_epoch": SOURCE_DATE_EPOCH,
    }
    assert build_definition["internalParameters"]["signing"] == "unsigned"
    assert build_definition["resolvedDependencies"] == [
        {
            "uri": f"git+{REPOSITORY}@{SOURCE_SHA}",
            "digest": {"sha1": SOURCE_SHA},
        }
    ]
    assert statement["predicate"]["runDetails"]["builder"] == {"id": BUILDER_ID}

    output = tmp_path / "provenance.json"
    code = module.main(
        [
            "--artifact",
            str(first_artifact),
            "--artifact",
            str(second_artifact),
            "--version",
            VERSION,
            "--tag",
            TAG,
            "--source-sha",
            SOURCE_SHA,
            "--main-sha",
            MAIN_SHA,
            "--builder-id",
            BUILDER_ID,
            "--output",
            str(output),
        ]
    )
    assert code == 0
    assert json.loads(output.read_text(encoding="utf-8")) == statement


def test_generate_provenance_rejects_invalid_inputs(tmp_path: Path, capsys: Any) -> None:
    module = _load_script("provenance")
    artifact = tmp_path / "artifact.whl"
    artifact.write_bytes(b"artifact")
    other_dir = tmp_path / "other"
    other_dir.mkdir()
    duplicate = other_dir / "artifact.whl"
    duplicate.write_bytes(b"duplicate")

    def call(**overrides: Any) -> dict[str, Any]:
        arguments: dict[str, Any] = {
            "artifacts": [artifact],
            "version": VERSION,
            "tag": TAG,
            "source_sha": SOURCE_SHA,
            "main_sha": MAIN_SHA,
            "builder_id": BUILDER_ID,
        }
        arguments.update(overrides)
        return module.build_provenance(**arguments)

    with pytest.raises(module.ProvenanceError, match="at least one artifact"):
        call(artifacts=[])
    with pytest.raises(module.ProvenanceError, match="missing"):
        call(artifacts=[tmp_path / "missing.whl"])
    with pytest.raises(module.ProvenanceError, match="unique"):
        call(artifacts=[artifact, duplicate])
    with pytest.raises(module.ProvenanceError, match="version"):
        call(version="")
    with pytest.raises(module.ProvenanceError, match="must equal"):
        call(tag="v9.9.9")
    with pytest.raises(module.ProvenanceError, match="source_sha"):
        call(source_sha="not-a-sha")
    with pytest.raises(module.ProvenanceError, match="main_sha"):
        call(main_sha="not-a-sha")
    with pytest.raises(module.ProvenanceError, match="builder_id"):
        call(builder_id=" ")
    with pytest.raises(module.ProvenanceError, match="repository"):
        call(repository="https://example.invalid/has space")
    with pytest.raises(module.ProvenanceError, match="negative"):
        call(source_date_epoch=-1)

    code = module.main(
        [
            "--artifact",
            str(tmp_path / "missing.whl"),
            "--version",
            VERSION,
            "--tag",
            TAG,
            "--source-sha",
            SOURCE_SHA,
            "--main-sha",
            MAIN_SHA,
            "--builder-id",
            BUILDER_ID,
            "--output",
            str(tmp_path / "out.json"),
        ]
    )
    assert code == 1
    assert "provenance generation failed" in capsys.readouterr().err


def test_verify_release_bundle_accepts_complete_bundle(tmp_path: Path, capsys: Any) -> None:
    verifier = _load_script("verify")
    bundle = _build_bundle(tmp_path)

    summary = verifier.verify_bundle(
        bundle,
        expected_source_sha=SOURCE_SHA,
        expected_tag=TAG,
        expected_version=VERSION,
        expected_builder_id=BUILDER_ID,
    )

    assert summary["version"] == VERSION
    assert summary["tag"] == TAG
    assert summary["source_sha"] == SOURCE_SHA
    assert summary["main_sha"] == MAIN_SHA
    assert summary["repository"] == REPOSITORY
    assert summary["builder_id"] == BUILDER_ID
    assert summary["checked_files"] == 7
    assert summary["components"] > 0
    expected_files = {
        f"pyitambox-{VERSION}-py3-none-any.whl",
        f"pyitambox-{VERSION}.tar.gz",
        f"pyitambox-{VERSION}.cdx.json",
        f"pyitambox-{VERSION}.provenance.json",
        "release.json",
        "release-notes.md",
        "SHA256SUMS",
    }
    assert {path.name for path in bundle.iterdir()} == expected_files
    assert {artifact["name"] for artifact in summary["artifacts"].values()} == expected_files - {
        "release.json",
        "release-notes.md",
        "SHA256SUMS",
    }

    code = verifier.main(
        [
            "--bundle",
            str(bundle),
            "--expected-source-sha",
            SOURCE_SHA,
            "--expected-tag",
            TAG,
            "--expected-version",
            VERSION,
        ]
    )
    assert code == 0
    stdout = capsys.readouterr().out
    assert f"verified release bundle: pyitambox {VERSION} ({TAG}) from {SOURCE_SHA}" in stdout
    assert "checksums verified: 7 files in SHA256SUMS" in stdout
    assert "sbom verified: CycloneDX 1.6" in stdout
    assert (
        f"provenance verified: unsigned in-toto SLSA v1 statement from builder {BUILDER_ID}"
        in stdout
    )
    assert f"artifact: pyitambox-{VERSION}-py3-none-any.whl sha256=" in stdout


def test_verify_release_bundle_rejects_wrong_identity_and_cli_failure(
    tmp_path: Path, capsys: Any
) -> None:
    verifier = _load_script("verify")
    bundle = _build_bundle(tmp_path)

    with pytest.raises(verifier.BundleVerificationError, match="source_sha"):
        verifier.verify_bundle(bundle, expected_source_sha="c" * 40)
    with pytest.raises(verifier.BundleVerificationError, match="release tag"):
        verifier.verify_bundle(
            bundle,
            expected_source_sha=SOURCE_SHA,
            expected_tag="v9.9.9",
        )
    with pytest.raises(verifier.BundleVerificationError, match="release version"):
        verifier.verify_bundle(
            bundle,
            expected_source_sha=SOURCE_SHA,
            expected_version="9.9.9",
        )
    with pytest.raises(verifier.BundleVerificationError, match="builder id"):
        verifier.verify_bundle(
            bundle,
            expected_source_sha=SOURCE_SHA,
            expected_builder_id="https://example.invalid/builder",
        )
    with pytest.raises(verifier.BundleVerificationError, match="40-character"):
        verifier.verify_bundle(bundle, expected_source_sha="short")

    code = verifier.main(
        [
            "--bundle",
            str(tmp_path / "missing-bundle"),
            "--expected-source-sha",
            SOURCE_SHA,
        ]
    )
    assert code == 1
    assert "release bundle verification failed" in capsys.readouterr().err


def test_verify_release_bundle_rejects_tampering_and_extra_files(tmp_path: Path) -> None:
    verifier = _load_script("verify")
    bundle = _build_bundle(tmp_path)

    notes = bundle / "release-notes.md"
    notes.write_text("tampered\n", encoding="utf-8")
    with pytest.raises(verifier.BundleVerificationError, match="SHA256SUMS digest"):
        verifier.verify_bundle(bundle, expected_source_sha=SOURCE_SHA)
    notes.write_text(_release_notes() + "\n", encoding="utf-8")

    extra = bundle / "extra.txt"
    extra.write_text("extra\n", encoding="utf-8")
    with pytest.raises(verifier.BundleVerificationError, match="bundle files must be exactly"):
        verifier.verify_bundle(bundle, expected_source_sha=SOURCE_SHA)
    extra.unlink()

    wheel = bundle / f"pyitambox-{VERSION}-py3-none-any.whl"
    wheel.write_bytes(wheel.read_bytes() + b"x")
    with pytest.raises(verifier.BundleVerificationError, match="size does not match"):
        verifier.verify_bundle(bundle, expected_source_sha=SOURCE_SHA)


def test_verify_release_bundle_rejects_manifest_and_checksum_corruption(tmp_path: Path) -> None:
    verifier = _load_script("verify")

    epoch_bundle = _build_bundle(tmp_path / "epoch")
    manifest_path = epoch_bundle / "release.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["source_date_epoch"] = 123
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(verifier.BundleVerificationError, match="source_date_epoch"):
        verifier.verify_bundle(epoch_bundle, expected_source_sha=SOURCE_SHA)

    checksum_bundle = _build_bundle(tmp_path / "checksums")
    (checksum_bundle / "SHA256SUMS").write_text("not a checksum line\n", encoding="utf-8")
    with pytest.raises(verifier.BundleVerificationError, match="malformed line"):
        verifier.verify_bundle(checksum_bundle, expected_source_sha=SOURCE_SHA)

    missing_bundle = _build_bundle(tmp_path / "missing")
    (missing_bundle / f"pyitambox-{VERSION}.cdx.json").unlink()
    with pytest.raises(verifier.BundleVerificationError, match="missing from the bundle"):
        verifier.verify_bundle(missing_bundle, expected_source_sha=SOURCE_SHA)

    no_sha_bundle = _build_bundle(tmp_path / "no-source-sha")
    notes_without_sha = "### Added\n\n- Evidence test note."
    (no_sha_bundle / "release-notes.md").write_text(notes_without_sha + "\n", encoding="utf-8")
    manifest_file = no_sha_bundle / "release.json"
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    manifest["release_notes"] = notes_without_sha
    manifest_file.write_text(json.dumps(manifest), encoding="utf-8")
    checksum_lines = []
    for name in sorted(
        {
            f"pyitambox-{VERSION}-py3-none-any.whl",
            f"pyitambox-{VERSION}.tar.gz",
            f"pyitambox-{VERSION}.cdx.json",
            f"pyitambox-{VERSION}.provenance.json",
            "release.json",
            "release-notes.md",
        }
    ):
        checksum_lines.append(
            f"{hashlib.sha256((no_sha_bundle / name).read_bytes()).hexdigest()}  {name}"
        )
    (no_sha_bundle / "SHA256SUMS").write_text("\n".join(checksum_lines) + "\n", encoding="utf-8")
    with pytest.raises(verifier.BundleVerificationError, match="full release source SHA"):
        verifier.verify_bundle(no_sha_bundle, expected_source_sha=SOURCE_SHA)


def test_verify_release_bundle_rejects_unnormalized_distributions_and_sbom_drift(
    tmp_path: Path,
) -> None:
    verifier = _load_script("verify")

    bad_wheel = _build_bundle(
        tmp_path / "wheel",
        wheel_timestamp=(2024, 1, 1, 0, 0, 0),
    )
    with pytest.raises(verifier.BundleVerificationError, match="timestamp"):
        verifier.verify_bundle(bad_wheel, expected_source_sha=SOURCE_SHA)

    bad_sdist = _build_bundle(
        tmp_path / "sdist",
        sdist_member_mtime=SOURCE_DATE_EPOCH + 1,
        sdist_gzip_mtime=SOURCE_DATE_EPOCH + 1,
    )
    with pytest.raises(verifier.BundleVerificationError, match="gzip header mtime"):
        verifier.verify_bundle(bad_sdist, expected_source_sha=SOURCE_SHA)

    dependency_drift = _build_bundle(
        tmp_path / "dependencies",
        wheel_dependencies=["leftpad>=1.0"],
    )
    with pytest.raises(verifier.BundleVerificationError, match="missing from the SBOM"):
        verifier.verify_bundle(dependency_drift, expected_source_sha=SOURCE_SHA)


def test_export_source_uses_git_archive_and_normalizes_mtimes(tmp_path: Path) -> None:
    module = _load_script("reproducible")
    repository = tmp_path / "repository"
    repository.mkdir()

    def git(*args: str) -> str:
        completed = subprocess.run(
            ["git", "-C", str(repository), *args],
            check=True,
            capture_output=True,
            text=True,
        )
        return completed.stdout.strip()

    git("init", "-q")
    (repository / "pyproject.toml").write_text("name = 'demo'\n", encoding="utf-8")
    git("add", "pyproject.toml")
    git(
        "-c",
        "user.name=Release Test",
        "-c",
        "user.email=release@example.invalid",
        "commit",
        "-q",
        "-m",
        "initial",
    )
    source_sha = git("rev-parse", "HEAD")

    destination = tmp_path / "export"
    destination.mkdir()
    module.export_source(repository, source_sha, destination, 1234567890)

    exported = destination / "pyproject.toml"
    assert exported.read_text(encoding="utf-8") == "name = 'demo'\n"
    assert int(exported.stat().st_mtime) == 1234567890
    assert int(destination.stat().st_mtime) == 1234567890

    with pytest.raises(module.ReproducibilityError, match="git archive"):
        module.export_source(repository, "0" * 40, tmp_path / "bad", 123)


def test_distribution_helpers_compare_hashes_and_normalization(tmp_path: Path) -> None:
    module = _load_script("reproducible")
    good = tmp_path / "good"
    good.mkdir()
    wheel = _normalized_wheel(good)
    sdist = _normalized_sdist(good)

    hashes = module.distribution_hashes(good)
    assert set(hashes) == {wheel.name, sdist.name}
    assert hashes[wheel.name] == hashlib.sha256(wheel.read_bytes()).hexdigest()
    assert module.normalization_issues(good, SOURCE_DATE_EPOCH) == []

    module.compare_hashes("first", hashes, "second", dict(hashes))
    with pytest.raises(module.ReproducibilityError, match="hashes differ"):
        changed = {wheel.name: "0" * 64, sdist.name: hashes[sdist.name]}
        module.compare_hashes("first", hashes, "second", changed)
    with pytest.raises(module.ReproducibilityError, match="do not match"):
        module.compare_hashes("first", hashes, "second", {wheel.name: hashes[wheel.name]})

    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(module.ReproducibilityError, match="exactly one wheel"):
        module.distribution_hashes(empty)
    with pytest.raises(module.ReproducibilityError, match="does not exist"):
        module.distribution_hashes(tmp_path / "missing")

    bad = tmp_path / "bad"
    bad.mkdir()
    _normalized_wheel(bad, timestamp=(2024, 1, 1, 0, 0, 0))
    _normalized_sdist(
        bad,
        member_mtime=SOURCE_DATE_EPOCH + 1,
        gzip_mtime=SOURCE_DATE_EPOCH + 1,
        uid=1000,
        gid=1000,
        uname="user",
        gname="group",
    )
    (bad / "broken.tar.gz").write_bytes(b"not gzip")
    (bad / "broken.whl").write_bytes(b"not zip")
    issues = module.normalization_issues(bad, SOURCE_DATE_EPOCH)
    assert any("timestamp" in issue for issue in issues)
    assert any("gzip header mtime" in issue for issue in issues)
    assert any("ownership is not normalized" in issue for issue in issues)
    assert any("not a gzip archive" in issue for issue in issues)
    assert any("cannot be inspected as a wheel" in issue for issue in issues)

    with pytest.raises(module.ReproducibilityError, match="cannot run"):
        module.build_distribution(
            tmp_path,
            tmp_path / "dist",
            source_date_epoch=SOURCE_DATE_EPOCH,
            uv=str(tmp_path / "missing-uv"),
        )


def test_verify_reproducible_build_compares_two_clean_rebuilds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    module = _load_script("reproducible")
    source_root = tmp_path / "source"
    source_root.mkdir()
    exported_mtimes: list[int] = []
    builds: list[tuple[int, str]] = []

    def fake_export(root: Path, source_sha: str, destination: Path, mtime: int) -> None:
        assert root == source_root
        assert source_sha == SOURCE_SHA
        exported_mtimes.append(mtime)
        (destination / "pyproject.toml").write_text(f"# {mtime}\n", encoding="utf-8")

    def fake_build(
        source_dir: Path,
        dist_dir: Path,
        *,
        source_date_epoch: int,
        uv: str = "uv",
    ) -> None:
        assert (source_dir / "pyproject.toml").is_file()
        builds.append((source_date_epoch, uv))
        _normalized_wheel(dist_dir)
        _normalized_sdist(dist_dir)

    monkeypatch.setattr(module, "export_source", fake_export)
    monkeypatch.setattr(module, "build_distribution", fake_build)
    compare = tmp_path / "compare"
    compare.mkdir()
    _normalized_wheel(compare)
    _normalized_sdist(compare)

    hashes = module.verify_reproducible_build(
        source_root=source_root,
        source_sha=SOURCE_SHA,
        compare_dir=compare,
    )

    assert exported_mtimes == list(module.EXPORT_MTIMES)
    assert builds == [(SOURCE_DATE_EPOCH, "uv"), (SOURCE_DATE_EPOCH, "uv")]
    assert set(hashes) == {
        f"pyitambox-{VERSION}-py3-none-any.whl",
        f"pyitambox-{VERSION}.tar.gz",
    }

    monkeypatch.setattr(
        module,
        "verify_reproducible_build",
        lambda **kwargs: hashes,
    )
    code = module.main(
        [
            "--source-root",
            str(source_root),
            "--source-sha",
            SOURCE_SHA,
            "--compare-dir",
            str(compare),
        ]
    )
    assert code == 0
    stdout = capsys.readouterr().out
    assert f"rebuilt {SOURCE_SHA} twice from clean git archives" in stdout
    assert "normalization verified" in stdout
    assert f"matches compare directory {compare}: 2 artifacts" in stdout
    for name in sorted(hashes):
        assert f"reproducible: {name} sha256={hashes[name]}" in stdout


def test_verify_reproducible_build_fails_closed_on_hash_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    module = _load_script("reproducible")
    source_root = tmp_path / "source"
    source_root.mkdir()

    def fake_export(root: Path, source_sha: str, destination: Path, mtime: int) -> None:
        (destination / "pyproject.toml").write_text("name = 'demo'\n", encoding="utf-8")

    calls = {"count": 0}

    def differing_build(
        source_dir: Path,
        dist_dir: Path,
        *,
        source_date_epoch: int,
        uv: str = "uv",
    ) -> None:
        calls["count"] += 1
        metadata_version = "9.9.9" if calls["count"] == 2 else None
        _normalized_wheel(dist_dir, metadata_version=metadata_version)
        _normalized_sdist(dist_dir)

    monkeypatch.setattr(module, "export_source", fake_export)
    monkeypatch.setattr(module, "build_distribution", differing_build)

    with pytest.raises(module.ReproducibilityError, match="hashes differ"):
        module.verify_reproducible_build(
            source_root=source_root,
            source_sha=SOURCE_SHA,
        )

    monkeypatch.setattr(module, "build_distribution", fake_export_and_build)
    compare = tmp_path / "compare"
    compare.mkdir()
    _normalized_wheel(compare, metadata_version="9.9.9")
    _normalized_sdist(compare)
    with pytest.raises(module.ReproducibilityError, match="compare directory"):
        module.verify_reproducible_build(
            source_root=source_root,
            source_sha=SOURCE_SHA,
            compare_dir=compare,
        )

    with pytest.raises(module.ReproducibilityError, match="40-character"):
        module.verify_reproducible_build(source_root=source_root, source_sha="bad")

    code = module.main(["--source-root", str(source_root), "--source-sha", "bad"])
    assert code == 1
    assert "reproducibility check failed" in capsys.readouterr().err


def fake_export_and_build(
    source_dir: Path,
    dist_dir: Path,
    *,
    source_date_epoch: int,
    uv: str = "uv",
) -> None:
    _normalized_wheel(dist_dir)
    _normalized_sdist(dist_dir)
