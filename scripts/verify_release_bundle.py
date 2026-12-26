#!/usr/bin/env python3
"""Verify a pyitambox release bundle without repository write access."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
import tarfile
import time
import uuid
import zipfile
from email.parser import Parser
from pathlib import Path, PurePosixPath
from typing import Any

PACKAGE_NAME = "pyitambox"
REPOSITORY_URL = "https://github.com/itambox-community/pyitambox"
DEFAULT_BUILDER_ID = f"{REPOSITORY_URL}/.github/workflows/release.yml@refs/heads/main"
SOURCE_DATE_EPOCH = 1580601600
SBOM_SPEC_VERSION = "1.6"
IN_TOTO_STATEMENT_TYPE = "https://in-toto.io/Statement/v1"
SLSA_PROVENANCE_PREDICATE = "https://slsa.dev/provenance/v1"
SHA_PATTERN = re.compile(r"^[0-9a-f]{40}$")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
CHECKSUM_LINE_PATTERN = re.compile(r"^([0-9a-f]{64})  ([^/\s]+)$")
REQUIREMENT_NAME_PATTERN = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


class BundleVerificationError(ValueError):
    """Raised when a release bundle fails an integrity or identity check."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise BundleVerificationError(message)


def normalize_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def wheel_name(version: str) -> str:
    return f"{PACKAGE_NAME}-{version}-py3-none-any.whl"


def sdist_name(version: str) -> str:
    return f"{PACKAGE_NAME}-{version}.tar.gz"


def sbom_name(version: str) -> str:
    return f"{PACKAGE_NAME}-{version}.cdx.json"


def provenance_name(version: str) -> str:
    return f"{PACKAGE_NAME}-{version}.provenance.json"


def sbom_serial_number(source_sha: str, version: str) -> str:
    value = uuid.uuid5(uuid.NAMESPACE_URL, f"{REPOSITORY_URL}@{source_sha}/sbom/{version}")
    return f"urn:uuid:{value}"


def is_prerelease(version: str) -> bool:
    public_version = version.split("+", 1)[0]
    return bool(re.search(r"(?:a|b|rc)[0-9]+|\.dev[0-9]+", public_version))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_json(path: Path, label: str) -> dict[str, Any]:
    _require(path.is_file(), f"{label} {path.name!r} is missing")
    try:
        value: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BundleVerificationError(f"cannot read {label} {path.name!r}: {exc}") from exc
    _require(isinstance(value, dict), f"{label} {path.name!r} must be a JSON object")
    return value


def _metadata_fields(text: str) -> tuple[str | None, str | None]:
    message = Parser().parsestr(text, headersonly=True)
    return message.get("Name"), message.get("Version")


def _verify_wheel(path: Path, version: str, epoch: int) -> list[str]:
    _require(path.name == wheel_name(version), f"unexpected wheel filename {path.name!r}")
    expected_timestamp = time.gmtime(epoch)[:6]
    try:
        with zipfile.ZipFile(path) as archive:
            members = archive.infolist()
            names = [member.filename for member in members]
            _require(len(names) == len(set(names)), f"wheel {path.name!r} has duplicate entries")
            metadata_members = [name for name in names if name.endswith(".dist-info/METADATA")]
            _require(
                len(metadata_members) == 1,
                f"wheel {path.name!r} must contain exactly one METADATA file",
            )
            metadata = archive.read(metadata_members[0]).decode("utf-8")
    except (OSError, UnicodeDecodeError, zipfile.BadZipFile) as exc:
        raise BundleVerificationError(f"cannot read wheel {path.name!r}: {exc}") from exc

    for member in members:
        _require(
            member.date_time == expected_timestamp,
            f"wheel entry {member.filename!r} timestamp {member.date_time!r} is not normalized "
            f"to {expected_timestamp!r}",
        )
    _require(
        f"{PACKAGE_NAME}/py.typed" in names,
        f"wheel {path.name!r} does not contain py.typed",
    )
    name, metadata_version = _metadata_fields(metadata)
    _require(
        name == PACKAGE_NAME and metadata_version == version,
        f"wheel {path.name!r} metadata is {name!r} {metadata_version!r}, "
        f"expected {PACKAGE_NAME!r} {version!r}",
    )

    message = Parser().parsestr(metadata)
    dependency_names: set[str] = set()
    for header in message.get_all("Requires-Dist", []):
        requirement, _, marker = header.partition(";")
        if re.search(r"\bextra\b", marker):
            continue
        match = REQUIREMENT_NAME_PATTERN.match(requirement)
        _require(match is not None, f"wheel METADATA has unparseable Requires-Dist {header!r}")
        assert match is not None
        dependency_names.add(normalize_name(match.group(1)))
    return sorted(dependency_names)


def _verify_sdist(path: Path, version: str, epoch: int) -> None:
    _require(path.name == sdist_name(version), f"unexpected sdist filename {path.name!r}")
    try:
        with path.open("rb") as handle:
            header = handle.read(10)
    except OSError as exc:
        raise BundleVerificationError(f"cannot read sdist {path.name!r}: {exc}") from exc
    _require(
        len(header) == 10 and header[:2] == b"\x1f\x8b",
        f"sdist {path.name!r} is not a gzip archive",
    )
    _require(
        struct.unpack("<I", header[4:8])[0] == epoch,
        f"sdist {path.name!r} gzip header mtime is not normalized to {epoch}",
    )

    expected_pkg_info = (f"{PACKAGE_NAME}-{version}", "PKG-INFO")
    try:
        with tarfile.open(path, "r:gz") as archive:
            members = archive.getmembers()
            for member in members:
                _require(
                    member.type in {tarfile.REGTYPE, tarfile.DIRTYPE},
                    f"sdist member {member.name!r} has unsupported type {member.type!r}",
                )
                _require(
                    member.mtime == epoch,
                    f"sdist member {member.name!r} mtime {member.mtime!r} is not "
                    f"normalized to {epoch}",
                )
                _require(
                    member.uid == 0
                    and member.gid == 0
                    and member.uname == ""
                    and member.gname == "",
                    f"sdist member {member.name!r} ownership is not normalized",
                )
            pkg_info = next(
                (
                    member
                    for member in members
                    if member.isfile() and PurePosixPath(member.name).parts == expected_pkg_info
                ),
                None,
            )
            _require(pkg_info is not None, f"sdist {path.name!r} does not contain PKG-INFO")
            extracted = archive.extractfile(pkg_info)
            _require(extracted is not None, f"sdist {path.name!r} PKG-INFO is unreadable")
            assert extracted is not None
            metadata = extracted.read().decode("utf-8")
    except (OSError, UnicodeDecodeError, tarfile.TarError) as exc:
        raise BundleVerificationError(f"cannot read sdist {path.name!r}: {exc}") from exc

    name, metadata_version = _metadata_fields(metadata)
    _require(
        name == PACKAGE_NAME and metadata_version == version,
        f"sdist {path.name!r} metadata is {name!r} {metadata_version!r}, "
        f"expected {PACKAGE_NAME!r} {version!r}",
    )


def _sbom_properties(sbom: dict[str, Any]) -> dict[str, str]:
    metadata = sbom.get("metadata")
    _require(isinstance(metadata, dict), "SBOM metadata must be a JSON object")
    assert isinstance(metadata, dict)
    raw_properties = metadata.get("properties")
    _require(isinstance(raw_properties, list), "SBOM metadata must declare properties")
    properties: dict[str, str] = {}
    for item in raw_properties:
        _require(
            isinstance(item, dict)
            and isinstance(item.get("name"), str)
            and isinstance(item.get("value"), str),
            "SBOM metadata contains an invalid property",
        )
        properties[item["name"]] = item["value"]
    return properties


def _verify_sbom(
    path: Path,
    *,
    version: str,
    tag: str,
    source_sha: str,
    repository: str,
    epoch: int,
    direct_dependencies: list[str],
) -> int:
    _require(path.name == sbom_name(version), f"unexpected SBOM filename {path.name!r}")
    sbom = _load_json(path, "SBOM")
    _require(sbom.get("bomFormat") == "CycloneDX", "SBOM bomFormat must be 'CycloneDX'")
    _require(
        sbom.get("specVersion") == SBOM_SPEC_VERSION,
        f"SBOM specVersion must be {SBOM_SPEC_VERSION!r}",
    )
    _require(sbom.get("version") == 1, "SBOM version must be 1")
    expected_serial = sbom_serial_number(source_sha, version)
    _require(
        sbom.get("serialNumber") == expected_serial,
        f"SBOM serialNumber must be the deterministic {expected_serial!r}",
    )
    metadata = sbom.get("metadata")
    _require(isinstance(metadata, dict), "SBOM metadata must be a JSON object")
    assert isinstance(metadata, dict)
    component = metadata.get("component")
    _require(isinstance(component, dict), "SBOM metadata.component must be a JSON object")
    assert isinstance(component, dict)
    root_ref = f"pkg:pypi/{PACKAGE_NAME}@{version}"
    _require(
        component.get("name") == PACKAGE_NAME and component.get("version") == version,
        f"SBOM component must identify {PACKAGE_NAME!r} {version!r}",
    )
    _require(
        component.get("bom-ref") == root_ref and component.get("purl") == root_ref,
        f"SBOM component reference must be {root_ref!r}",
    )
    properties = _sbom_properties(sbom)
    expected_properties = {
        "pyitambox:release:version": version,
        "pyitambox:release:tag": tag,
        "pyitambox:source:repository": repository,
        "pyitambox:source:commit": source_sha,
        "pyitambox:source-date-epoch": str(epoch),
    }
    for key, expected in expected_properties.items():
        _require(
            properties.get(key) == expected,
            f"SBOM property {key!r} is {properties.get(key)!r}, expected {expected!r}",
        )

    components = sbom.get("components")
    _require(
        isinstance(components, list) and len(components) > 0,
        "SBOM must list runtime components",
    )
    component_names: list[str] = []
    component_refs: set[str] = set()
    for entry in components:
        _require(isinstance(entry, dict), "SBOM component entry must be a JSON object")
        name = entry.get("name")
        component_version = entry.get("version")
        _require(
            isinstance(name, str)
            and name
            and normalize_name(name) == name
            and isinstance(component_version, str)
            and component_version,
            "SBOM component must declare a normalized name and version",
        )
        expected_purl = f"pkg:pypi/{name}@{component_version}"
        _require(
            entry.get("type") == "library"
            and entry.get("purl") == expected_purl
            and entry.get("bom-ref") == expected_purl,
            f"SBOM component {name!r} must be a library referenced by {expected_purl!r}",
        )
        component_names.append(name)
        component_refs.add(expected_purl)
    _require(
        len(component_names) == len(set(component_names)),
        "SBOM component names must be unique",
    )
    _require(
        component_names == sorted(component_names),
        "SBOM components must be sorted by name for determinism",
    )

    dependency_graph = sbom.get("dependencies")
    _require(
        isinstance(dependency_graph, list) and len(dependency_graph) > 0,
        "SBOM must declare the dependency graph",
    )
    edges: dict[str, list[str]] = {}
    for node in dependency_graph:
        _require(isinstance(node, dict), "SBOM dependency node must be a JSON object")
        ref = node.get("ref")
        depends_on = node.get("dependsOn", [])
        _require(isinstance(ref, str), "SBOM dependency node must declare a ref")
        _require(
            isinstance(depends_on, list) and all(isinstance(item, str) for item in depends_on),
            f"SBOM dependency node {ref!r} must declare a list of dependsOn references",
        )
        _require(ref not in edges, f"SBOM dependency node {ref!r} is duplicated")
        _require(
            depends_on == sorted(depends_on),
            f"SBOM dependency node {ref!r} dependsOn must be sorted for determinism",
        )
        edges[ref] = depends_on
    known_refs = component_refs | {root_ref}
    _require(
        set(edges) == known_refs,
        "SBOM dependency graph must cover the root and every component exactly once",
    )
    for ref, depends_on in edges.items():
        for target in depends_on:
            _require(
                target in known_refs,
                f"SBOM dependency node {ref!r} references unknown component {target!r}",
            )
    root_dependencies = {target.rsplit("/", 1)[1].split("@", 1)[0] for target in edges[root_ref]}
    for dependency in direct_dependencies:
        _require(
            dependency in component_names,
            f"wheel dependency {dependency!r} is missing from the SBOM components",
        )
        _require(
            dependency in root_dependencies,
            f"wheel dependency {dependency!r} is missing from the SBOM dependency graph",
        )
    return len(component_names)


def _verify_provenance(
    path: Path,
    *,
    version: str,
    tag: str,
    source_sha: str,
    main_sha: str,
    repository: str,
    epoch: int,
    expected_builder_id: str,
    expected_subjects: dict[str, str],
) -> None:
    _require(
        path.name == provenance_name(version),
        f"unexpected provenance filename {path.name!r}",
    )
    statement = _load_json(path, "provenance statement")
    _require(
        statement.get("_type") == IN_TOTO_STATEMENT_TYPE,
        f"provenance _type must be {IN_TOTO_STATEMENT_TYPE!r}",
    )
    _require(
        statement.get("predicateType") == SLSA_PROVENANCE_PREDICATE,
        f"provenance predicateType must be {SLSA_PROVENANCE_PREDICATE!r}",
    )
    subjects = statement.get("subject")
    _require(isinstance(subjects, list), "provenance subject must be a list")
    subject_names: list[str] = []
    subject_digests: dict[str, str] = {}
    for subject in subjects:
        _require(isinstance(subject, dict), "provenance subject entry must be a JSON object")
        name = subject.get("name")
        digest = subject.get("digest")
        _require(
            isinstance(name, str)
            and isinstance(digest, dict)
            and isinstance(digest.get("sha256"), str)
            and SHA256_PATTERN.fullmatch(digest["sha256"]) is not None,
            "provenance subject entry is malformed",
        )
        assert isinstance(name, str)
        subject_names.append(name)
        subject_digests[name] = subject["digest"]["sha256"]
    _require(
        subject_names == sorted(subject_names),
        "provenance subjects must be sorted by name for determinism",
    )
    _require(
        subject_digests == expected_subjects,
        "provenance subjects do not match the actual wheel, sdist, and SBOM hashes",
    )

    predicate = statement.get("predicate")
    _require(isinstance(predicate, dict), "provenance predicate must be a JSON object")
    assert isinstance(predicate, dict)
    build_definition = predicate.get("buildDefinition")
    _require(
        isinstance(build_definition, dict),
        "provenance buildDefinition must be a JSON object",
    )
    assert isinstance(build_definition, dict)
    expected_build_type = f"{repository}/release-build/v1"
    _require(
        build_definition.get("buildType") == expected_build_type,
        f"provenance buildType must be {expected_build_type!r}",
    )
    external = build_definition.get("externalParameters")
    _require(
        isinstance(external, dict),
        "provenance externalParameters must be a JSON object",
    )
    assert isinstance(external, dict)
    expected_external = {
        "repository": repository,
        "source_sha": source_sha,
        "main_sha": main_sha,
        "version": version,
        "tag": tag,
        "source_date_epoch": epoch,
    }
    for key, expected in expected_external.items():
        _require(
            external.get(key) == expected,
            f"provenance externalParameters.{key} is {external.get(key)!r}, expected {expected!r}",
        )
    internal = build_definition.get("internalParameters")
    _require(
        isinstance(internal, dict),
        "provenance internalParameters must be a JSON object",
    )
    assert isinstance(internal, dict)
    _require(
        internal.get("package") == PACKAGE_NAME
        and internal.get("build_backend") == "hatchling"
        and internal.get("source_date_epoch") == epoch
        and internal.get("signing") == "unsigned",
        "provenance internalParameters do not describe the expected unsigned build",
    )
    resolved = build_definition.get("resolvedDependencies")
    expected_dependency = {
        "uri": f"git+{repository}@{source_sha}",
        "digest": {"sha1": source_sha},
    }
    _require(
        isinstance(resolved, list) and expected_dependency in resolved,
        "provenance must bind the resolved source commit",
    )
    run_details = predicate.get("runDetails")
    _require(isinstance(run_details, dict), "provenance runDetails must be a JSON object")
    assert isinstance(run_details, dict)
    builder = run_details.get("builder")
    _require(isinstance(builder, dict), "provenance runDetails.builder must be a JSON object")
    assert isinstance(builder, dict)
    _require(
        builder.get("id") == expected_builder_id,
        f"provenance builder id is {builder.get('id')!r}, expected {expected_builder_id!r}",
    )


def _parse_checksums(path: Path, expected_names: set[str]) -> dict[str, str]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        raise BundleVerificationError(f"cannot read SHA256SUMS: {exc}") from exc
    _require(len(lines) > 0, "SHA256SUMS is empty")
    checksums: dict[str, str] = {}
    for line in lines:
        match = CHECKSUM_LINE_PATTERN.fullmatch(line)
        _require(match is not None, f"SHA256SUMS has a malformed line: {line!r}")
        assert match is not None
        digest, name = match.group(1), match.group(2)
        _require(name not in checksums, f"SHA256SUMS lists {name!r} more than once")
        checksums[name] = digest
    _require(
        set(checksums) == expected_names,
        "SHA256SUMS must cover exactly " + ", ".join(sorted(expected_names)),
    )
    return checksums


def verify_bundle(
    bundle: Path,
    *,
    expected_source_sha: str,
    expected_tag: str | None = None,
    expected_version: str | None = None,
    expected_builder_id: str = DEFAULT_BUILDER_ID,
    expected_repository: str = REPOSITORY_URL,
) -> dict[str, Any]:
    _require(
        SHA_PATTERN.fullmatch(expected_source_sha) is not None,
        "expected_source_sha must be the full 40-character lowercase commit SHA",
    )
    _require(bundle.is_dir(), f"bundle directory {str(bundle)!r} does not exist")

    manifest = _load_json(bundle / "release.json", "release manifest")
    version = manifest.get("version")
    _require(
        isinstance(version, str) and version and version == version.strip(),
        "release manifest must declare a version",
    )
    assert isinstance(version, str)
    if expected_version is not None:
        _require(
            version == expected_version,
            f"release version is {version!r}, expected {expected_version!r}",
        )
    tag = manifest.get("tag")
    _require(tag == f"v{version}", f"release tag {tag!r} must equal 'v{version}'")
    if expected_tag is not None:
        _require(tag == expected_tag, f"release tag is {tag!r}, expected {expected_tag!r}")
    source_sha = manifest.get("source_sha")
    _require(
        isinstance(source_sha, str) and SHA_PATTERN.fullmatch(source_sha) is not None,
        "release manifest must record a full source_sha",
    )
    _require(
        source_sha == expected_source_sha,
        f"release source_sha is {source_sha!r}, expected {expected_source_sha!r}",
    )
    main_sha = manifest.get("main_sha")
    _require(
        isinstance(main_sha, str) and SHA_PATTERN.fullmatch(main_sha) is not None,
        "release manifest must record a full main_sha",
    )
    repository = manifest.get("repository")
    _require(
        repository == expected_repository,
        f"release repository is {repository!r}, expected {expected_repository!r}",
    )
    epoch = manifest.get("source_date_epoch")
    _require(
        isinstance(epoch, int) and not isinstance(epoch, bool) and epoch == SOURCE_DATE_EPOCH,
        f"release source_date_epoch must be the pinned {SOURCE_DATE_EPOCH}",
    )
    assert isinstance(epoch, int)
    _require(
        manifest.get("mode") in {"rehearsal", "draft-release", "pypi-publish"},
        "release manifest must record a valid mode",
    )
    _require(
        manifest.get("prerelease") is is_prerelease(version),
        "release manifest prerelease flag does not match the version",
    )
    expected_artifact_name = f"pyitambox-release-{version}-{source_sha[:12]}"
    _require(
        manifest.get("artifact_name") == expected_artifact_name,
        f"release artifact_name must be {expected_artifact_name!r}",
    )
    notes = manifest.get("release_notes")
    _require(isinstance(notes, str) and bool(notes.strip()), "release manifest has no notes")

    expected_artifacts = {
        wheel_name(version): "wheel",
        sdist_name(version): "sdist",
        sbom_name(version): "sbom",
        provenance_name(version): "provenance",
    }
    raw_artifacts = manifest.get("artifacts")
    _require(isinstance(raw_artifacts, list), "release manifest must list its artifacts")
    artifact_records: dict[str, dict[str, Any]] = {}
    artifact_order: list[str] = []
    for artifact in raw_artifacts:
        _require(isinstance(artifact, dict), "release artifact entry must be a JSON object")
        name = artifact.get("name")
        kind = artifact.get("kind")
        digest = artifact.get("sha256")
        size = artifact.get("size")
        _require(
            isinstance(name, str)
            and isinstance(kind, str)
            and isinstance(digest, str)
            and SHA256_PATTERN.fullmatch(digest) is not None
            and isinstance(size, int)
            and not isinstance(size, bool)
            and size >= 0,
            "release artifact entry is malformed",
        )
        assert isinstance(name, str)
        _require(name not in artifact_records, f"release artifact {name!r} is duplicated")
        artifact_records[name] = artifact
        artifact_order.append(name)
    _require(
        artifact_order == sorted(artifact_order),
        "release artifacts must be sorted by name",
    )
    _require(
        set(artifact_records) == set(expected_artifacts),
        "release artifacts must be exactly the wheel, sdist, SBOM, and provenance",
    )
    for name, kind in expected_artifacts.items():
        record = artifact_records[name]
        _require(record["kind"] == kind, f"release artifact {name!r} must have kind {kind!r}")
        path = bundle / name
        _require(path.is_file(), f"release artifact {name!r} is missing from the bundle")
        _require(
            path.stat().st_size == record["size"],
            f"release artifact {name!r} size does not match release.json",
        )
        _require(
            _sha256(path) == record["sha256"],
            f"release artifact {name!r} SHA-256 does not match release.json",
        )

    expected_files = set(expected_artifacts) | {"release.json", "release-notes.md", "SHA256SUMS"}
    actual_entries = list(bundle.iterdir())
    _require(
        all(entry.is_file() for entry in actual_entries),
        "bundle must not contain subdirectories",
    )
    actual_files = {entry.name for entry in actual_entries}
    _require(
        actual_files == expected_files,
        "bundle files must be exactly " + ", ".join(sorted(expected_files)),
    )

    checksums = _parse_checksums(bundle / "SHA256SUMS", expected_files - {"SHA256SUMS"})
    for name, digest in checksums.items():
        _require(
            _sha256(bundle / name) == digest,
            f"SHA256SUMS digest for {name!r} does not match the file",
        )
    notes_path = bundle / "release-notes.md"
    try:
        notes_text = notes_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise BundleVerificationError(f"cannot read release-notes.md: {exc}") from exc
    _require(
        notes_text == notes.rstrip() + "\n",
        "release-notes.md does not match release.json release_notes",
    )
    _require(
        source_sha in notes_text,
        "release-notes.md must record the full release source SHA",
    )

    wheel_path = bundle / wheel_name(version)
    direct_dependencies = _verify_wheel(wheel_path, version, epoch)
    _verify_sdist(bundle / sdist_name(version), version, epoch)
    component_count = _verify_sbom(
        bundle / sbom_name(version),
        version=version,
        tag=tag,
        source_sha=source_sha,
        repository=repository,
        epoch=epoch,
        direct_dependencies=direct_dependencies,
    )
    _verify_provenance(
        bundle / provenance_name(version),
        version=version,
        tag=tag,
        source_sha=source_sha,
        main_sha=main_sha,
        repository=repository,
        epoch=epoch,
        expected_builder_id=expected_builder_id,
        expected_subjects={
            wheel_name(version): artifact_records[wheel_name(version)]["sha256"],
            sdist_name(version): artifact_records[sdist_name(version)]["sha256"],
            sbom_name(version): artifact_records[sbom_name(version)]["sha256"],
        },
    )

    return {
        "version": version,
        "tag": tag,
        "source_sha": source_sha,
        "main_sha": main_sha,
        "repository": repository,
        "builder_id": expected_builder_id,
        "components": component_count,
        "checked_files": len(expected_files),
        "artifacts": artifact_records,
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, help="downloadable release bundle directory")
    parser.add_argument(
        "--expected-source-sha",
        required=True,
        help="full reviewed source commit SHA the bundle must be bound to",
    )
    parser.add_argument("--expected-tag", help="optional expected release tag")
    parser.add_argument("--expected-version", help="optional expected package version")
    parser.add_argument(
        "--expected-builder-id",
        default=DEFAULT_BUILDER_ID,
        help="builder id expected in the provenance statement",
    )
    parser.add_argument(
        "--expected-repository",
        default=REPOSITORY_URL,
        help="repository URL expected in the release evidence",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        summary = verify_bundle(
            Path(args.bundle),
            expected_source_sha=args.expected_source_sha,
            expected_tag=args.expected_tag,
            expected_version=args.expected_version,
            expected_builder_id=args.expected_builder_id,
            expected_repository=args.expected_repository,
        )
    except (BundleVerificationError, OSError) as exc:
        print(f"release bundle verification failed: {exc}", file=sys.stderr)
        return 1

    print(
        f"verified release bundle: pyitambox {summary['version']} ({summary['tag']}) "
        f"from {summary['source_sha']}"
    )
    print(f"checksums verified: {summary['checked_files']} files in SHA256SUMS")
    print(
        f"sbom verified: CycloneDX {SBOM_SPEC_VERSION}, {summary['components']} runtime components"
    )
    print(
        f"provenance verified: unsigned in-toto SLSA v1 statement from builder "
        f"{summary['builder_id']}"
    )
    for name in sorted(summary["artifacts"]):
        artifact = summary["artifacts"][name]
        print(f"artifact: {name} sha256={artifact['sha256']} size={artifact['size']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
