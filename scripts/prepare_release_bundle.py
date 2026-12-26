#!/usr/bin/env python3
"""Verify built distributions and assemble a checksummed release bundle."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import tarfile
import zipfile
from email.parser import Parser
from pathlib import Path, PurePosixPath
from typing import Any

PACKAGE_NAME = "pyitambox"
REPOSITORY_URL = "https://github.com/itambox-community/pyitambox"
SOURCE_DATE_EPOCH = 1580601600
SBOM_SPEC_VERSION = "1.6"
IN_TOTO_STATEMENT_TYPE = "https://in-toto.io/Statement/v1"
SLSA_PROVENANCE_PREDICATE = "https://slsa.dev/provenance/v1"
SHA_PATTERN = re.compile(r"^[0-9a-f]{40}$")


class ReleaseBundleError(ValueError):
    """Raised when built artifacts or release evidence are inconsistent."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _size(path: Path) -> int:
    return path.stat().st_size


def _metadata_fields(text: str) -> tuple[str | None, str | None]:
    message = Parser().parsestr(text, headersonly=True)
    return message.get("Name"), message.get("Version")


def wheel_name(version: str) -> str:
    return f"{PACKAGE_NAME}-{version}-py3-none-any.whl"


def sdist_name(version: str) -> str:
    return f"{PACKAGE_NAME}-{version}.tar.gz"


def sbom_name(version: str) -> str:
    return f"{PACKAGE_NAME}-{version}.cdx.json"


def provenance_name(version: str) -> str:
    return f"{PACKAGE_NAME}-{version}.provenance.json"


def verify_wheel(path: Path, expected_version: str) -> None:
    expected_name = wheel_name(expected_version)
    if path.name != expected_name:
        raise ReleaseBundleError(f"wheel filename {path.name!r} must be {expected_name!r}")
    try:
        with zipfile.ZipFile(path) as archive:
            member_names = archive.namelist()
            metadata_members = [
                name for name in member_names if name.endswith(".dist-info/METADATA")
            ]
            if len(metadata_members) != 1:
                raise ReleaseBundleError(
                    f"wheel {path.name!r} must contain exactly one METADATA file"
                )
            metadata = archive.read(metadata_members[0]).decode("utf-8")
            if f"{PACKAGE_NAME}/py.typed" not in member_names:
                raise ReleaseBundleError(f"wheel {path.name!r} does not contain py.typed")
    except (OSError, UnicodeDecodeError, zipfile.BadZipFile) as exc:
        raise ReleaseBundleError(f"cannot read wheel {path.name!r}: {exc}") from exc

    name, version = _metadata_fields(metadata)
    if name != PACKAGE_NAME or version != expected_version:
        raise ReleaseBundleError(
            f"wheel {path.name!r} metadata is {name!r} {version!r}, "
            f"expected {PACKAGE_NAME!r} {expected_version!r}"
        )


def verify_sdist(path: Path, expected_version: str) -> None:
    expected_name = sdist_name(expected_version)
    if path.name != expected_name:
        raise ReleaseBundleError(f"sdist filename {path.name!r} must be {expected_name!r}")
    expected_member = (f"{PACKAGE_NAME}-{expected_version}", "PKG-INFO")
    try:
        with tarfile.open(path, "r:gz") as archive:
            member = next(
                (
                    candidate
                    for candidate in archive.getmembers()
                    if candidate.isfile() and PurePosixPath(candidate.name).parts == expected_member
                ),
                None,
            )
            if member is None:
                raise ReleaseBundleError(f"sdist {path.name!r} does not contain PKG-INFO")
            extracted = archive.extractfile(member)
            if extracted is None:
                raise ReleaseBundleError(f"sdist {path.name!r} PKG-INFO is unreadable")
            metadata = extracted.read().decode("utf-8")
    except (OSError, UnicodeDecodeError, tarfile.TarError) as exc:
        raise ReleaseBundleError(f"cannot read sdist {path.name!r}: {exc}") from exc

    name, version = _metadata_fields(metadata)
    if name != PACKAGE_NAME or version != expected_version:
        raise ReleaseBundleError(
            f"sdist {path.name!r} metadata is {name!r} {version!r}, "
            f"expected {PACKAGE_NAME!r} {expected_version!r}"
        )


def _load_json_object(path: Path, label: str) -> dict[str, Any]:
    try:
        value: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ReleaseBundleError(f"cannot read {label} {path.name!r}: {exc}") from exc
    if not isinstance(value, dict):
        raise ReleaseBundleError(f"{label} {path.name!r} must be a JSON object")
    return value


def _sbom_properties(sbom: dict[str, Any]) -> dict[str, str]:
    metadata = sbom.get("metadata")
    if not isinstance(metadata, dict):
        raise ReleaseBundleError("SBOM metadata must be a JSON object")
    raw_properties = metadata.get("properties")
    if not isinstance(raw_properties, list):
        raise ReleaseBundleError("SBOM metadata must declare properties")
    properties: dict[str, str] = {}
    for item in raw_properties:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("name"), str)
            or not isinstance(item.get("value"), str)
        ):
            raise ReleaseBundleError("SBOM metadata contains an invalid property")
        properties[item["name"]] = item["value"]
    return properties


def verify_sbom_identity(
    sbom: dict[str, Any],
    *,
    version: str,
    tag: str,
    source_sha: str,
    repository: str,
    source_date_epoch: int,
) -> None:
    if sbom.get("bomFormat") != "CycloneDX":
        raise ReleaseBundleError("SBOM bomFormat must be 'CycloneDX'")
    if sbom.get("specVersion") != SBOM_SPEC_VERSION:
        raise ReleaseBundleError(f"SBOM specVersion must be {SBOM_SPEC_VERSION!r}")
    if sbom.get("version") != 1:
        raise ReleaseBundleError("SBOM version must be 1")
    metadata = sbom.get("metadata")
    if not isinstance(metadata, dict):
        raise ReleaseBundleError("SBOM metadata must be a JSON object")
    component = metadata.get("component")
    if not isinstance(component, dict):
        raise ReleaseBundleError("SBOM metadata.component must be a JSON object")
    expected_purl = f"pkg:pypi/{PACKAGE_NAME}@{version}"
    if component.get("name") != PACKAGE_NAME or component.get("version") != version:
        raise ReleaseBundleError(f"SBOM component must identify {PACKAGE_NAME!r} {version!r}")
    if component.get("purl") != expected_purl:
        raise ReleaseBundleError(f"SBOM component purl must be {expected_purl!r}")

    properties = _sbom_properties(sbom)
    expected_properties = {
        "pyitambox:release:version": version,
        "pyitambox:release:tag": tag,
        "pyitambox:source:repository": repository,
        "pyitambox:source:commit": source_sha,
        "pyitambox:source-date-epoch": str(source_date_epoch),
    }
    for key, expected in expected_properties.items():
        if properties.get(key) != expected:
            raise ReleaseBundleError(
                f"SBOM property {key!r} is {properties.get(key)!r}, expected {expected!r}"
            )
    components = sbom.get("components")
    if not isinstance(components, list) or not components:
        raise ReleaseBundleError("SBOM must list runtime components")
    dependency_graph = sbom.get("dependencies")
    if not isinstance(dependency_graph, list) or not dependency_graph:
        raise ReleaseBundleError("SBOM must declare the dependency graph")


def verify_provenance_identity(
    statement: dict[str, Any],
    *,
    version: str,
    tag: str,
    source_sha: str,
    main_sha: str,
    repository: str,
    source_date_epoch: int,
    expected_subjects: dict[str, str],
) -> None:
    if statement.get("_type") != IN_TOTO_STATEMENT_TYPE:
        raise ReleaseBundleError(f"provenance _type must be {IN_TOTO_STATEMENT_TYPE!r}")
    if statement.get("predicateType") != SLSA_PROVENANCE_PREDICATE:
        raise ReleaseBundleError(f"provenance predicateType must be {SLSA_PROVENANCE_PREDICATE!r}")
    raw_subjects = statement.get("subject")
    if not isinstance(raw_subjects, list):
        raise ReleaseBundleError("provenance subject must be a list")
    subjects: dict[str, str] = {}
    for subject in raw_subjects:
        if not isinstance(subject, dict):
            raise ReleaseBundleError("provenance subject entry must be a JSON object")
        name = subject.get("name")
        digest = subject.get("digest")
        if (
            not isinstance(name, str)
            or not isinstance(digest, dict)
            or not isinstance(digest.get("sha256"), str)
        ):
            raise ReleaseBundleError("provenance subject entry is malformed")
        if name in subjects:
            raise ReleaseBundleError(f"provenance subject {name!r} is duplicated")
        subjects[name] = digest["sha256"]
    if subjects != expected_subjects:
        raise ReleaseBundleError("provenance subjects do not match the built artifacts and SBOM")

    predicate = statement.get("predicate")
    if not isinstance(predicate, dict):
        raise ReleaseBundleError("provenance predicate must be a JSON object")
    build_definition = predicate.get("buildDefinition")
    if not isinstance(build_definition, dict):
        raise ReleaseBundleError("provenance buildDefinition must be a JSON object")
    expected_build_type = f"{repository}/release-build/v1"
    if build_definition.get("buildType") != expected_build_type:
        raise ReleaseBundleError(f"provenance buildType must be {expected_build_type!r}")
    external = build_definition.get("externalParameters")
    if not isinstance(external, dict):
        raise ReleaseBundleError("provenance externalParameters must be a JSON object")
    expected_external = {
        "repository": repository,
        "source_sha": source_sha,
        "main_sha": main_sha,
        "version": version,
        "tag": tag,
        "source_date_epoch": source_date_epoch,
    }
    for key, expected in expected_external.items():
        if external.get(key) != expected:
            raise ReleaseBundleError(
                f"provenance externalParameters.{key} is {external.get(key)!r}, "
                f"expected {expected!r}"
            )
    internal = build_definition.get("internalParameters")
    if not isinstance(internal, dict) or internal.get("signing") != "unsigned":
        raise ReleaseBundleError("provenance must declare an unsigned statement")
    resolved = build_definition.get("resolvedDependencies")
    expected_dependency = {
        "uri": f"git+{repository}@{source_sha}",
        "digest": {"sha1": source_sha},
    }
    if not isinstance(resolved, list) or expected_dependency not in resolved:
        raise ReleaseBundleError("provenance must bind the resolved source commit")
    run_details = predicate.get("runDetails")
    if not isinstance(run_details, dict):
        raise ReleaseBundleError("provenance runDetails must be a JSON object")
    builder = run_details.get("builder")
    if (
        not isinstance(builder, dict)
        or not isinstance(builder.get("id"), str)
        or not builder["id"].strip()
    ):
        raise ReleaseBundleError("provenance runDetails.builder.id must not be empty")


def prepare_bundle(
    *,
    dist_dir: Path,
    bundle_dir: Path,
    manifest_path: Path,
    version: str,
    source_sha: str,
    sbom_path: Path,
    provenance_path: Path,
    source_date_epoch: int = SOURCE_DATE_EPOCH,
) -> list[str]:
    manifest = _load_json_object(manifest_path, "release manifest")
    if manifest.get("version") != version or manifest.get("source_sha") != source_sha:
        raise ReleaseBundleError(
            "release manifest version/source_sha do not match the build arguments"
        )
    if manifest.get("tag") != f"v{version}":
        raise ReleaseBundleError("release manifest tag does not match the version")
    main_sha = manifest.get("main_sha")
    if not isinstance(main_sha, str) or not SHA_PATTERN.fullmatch(main_sha):
        raise ReleaseBundleError("release manifest must record a full main_sha")
    repository = manifest.get("repository", REPOSITORY_URL)
    if repository != REPOSITORY_URL:
        raise ReleaseBundleError(
            f"release manifest repository {repository!r} must be {REPOSITORY_URL!r}"
        )
    if manifest.get("source_date_epoch") != source_date_epoch:
        raise ReleaseBundleError(
            "release manifest source_date_epoch does not match the pinned build epoch"
        )
    notes = manifest.get("release_notes")
    if not isinstance(notes, str) or not notes.strip():
        raise ReleaseBundleError("release manifest has no release notes")
    if source_sha not in notes:
        raise ReleaseBundleError("release notes must record the full source SHA")

    wheels = sorted(dist_dir.glob("*.whl"))
    sdists = sorted(dist_dir.glob("*.tar.gz"))
    if len(wheels) != 1 or len(sdists) != 1:
        raise ReleaseBundleError(
            "dist directory must contain exactly one wheel and one sdist; "
            f"found {len(wheels)} wheel(s) and {len(sdists)} sdist(s)"
        )
    verify_wheel(wheels[0], version)
    verify_sdist(sdists[0], version)

    if sbom_path.name != sbom_name(version):
        raise ReleaseBundleError(f"SBOM filename {sbom_path.name!r} must be {sbom_name(version)!r}")
    sbom = _load_json_object(sbom_path, "SBOM")
    verify_sbom_identity(
        sbom,
        version=version,
        tag=f"v{version}",
        source_sha=source_sha,
        repository=repository,
        source_date_epoch=source_date_epoch,
    )
    if provenance_path.name != provenance_name(version):
        raise ReleaseBundleError(
            f"provenance filename {provenance_path.name!r} must be {provenance_name(version)!r}"
        )
    statement = _load_json_object(provenance_path, "provenance statement")
    verify_provenance_identity(
        statement,
        version=version,
        tag=f"v{version}",
        source_sha=source_sha,
        main_sha=main_sha,
        repository=repository,
        source_date_epoch=source_date_epoch,
        expected_subjects={
            wheels[0].name: _sha256(wheels[0]),
            sdists[0].name: _sha256(sdists[0]),
            sbom_path.name: _sha256(sbom_path),
        },
    )

    bundle_dir.mkdir(parents=True, exist_ok=True)
    copies = {
        "wheel": (wheels[0], bundle_dir / wheels[0].name),
        "sdist": (sdists[0], bundle_dir / sdists[0].name),
        "sbom": (sbom_path, bundle_dir / sbom_path.name),
        "provenance": (provenance_path, bundle_dir / provenance_path.name),
    }
    for source, target in copies.values():
        if source.resolve() != target.resolve():
            shutil.copy2(source, target)

    artifacts = [
        {
            "name": target.name,
            "kind": kind,
            "sha256": _sha256(target),
            "size": _size(target),
        }
        for kind, (_, target) in copies.items()
    ]
    artifacts.sort(key=lambda artifact: artifact["name"])
    manifest["repository"] = repository
    manifest["source_date_epoch"] = source_date_epoch
    manifest["artifacts"] = artifacts
    manifest_target = bundle_dir / "release.json"
    manifest_target.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    notes_target = bundle_dir / "release-notes.md"
    notes_target.write_text(notes.rstrip() + "\n", encoding="utf-8", newline="\n")

    checksummed = sorted(
        [
            copies["wheel"][1],
            copies["sdist"][1],
            copies["sbom"][1],
            copies["provenance"][1],
            manifest_target,
            notes_target,
        ],
        key=lambda path: path.name,
    )
    checksum_lines = [f"{_sha256(path)}  {path.name}" for path in checksummed]
    (bundle_dir / "SHA256SUMS").write_text(
        "\n".join(checksum_lines) + "\n", encoding="utf-8", newline="\n"
    )
    return [artifact["name"] for artifact in artifacts]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dist-dir", required=True, help="directory containing built distributions"
    )
    parser.add_argument("--bundle-dir", required=True, help="directory for the release bundle")
    parser.add_argument("--manifest", required=True, help="validated release manifest JSON")
    parser.add_argument("--version", required=True, help="validated package version")
    parser.add_argument("--source-sha", required=True, help="validated source commit SHA")
    parser.add_argument("--sbom", required=True, help="generated CycloneDX SBOM JSON")
    parser.add_argument(
        "--provenance", required=True, help="generated in-toto provenance statement JSON"
    )
    parser.add_argument(
        "--source-date-epoch",
        type=int,
        default=SOURCE_DATE_EPOCH,
        help="pinned SOURCE_DATE_EPOCH recorded in the release manifest",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        artifacts = prepare_bundle(
            dist_dir=Path(args.dist_dir),
            bundle_dir=Path(args.bundle_dir),
            manifest_path=Path(args.manifest),
            version=args.version,
            source_sha=args.source_sha,
            sbom_path=Path(args.sbom),
            provenance_path=Path(args.provenance),
            source_date_epoch=args.source_date_epoch,
        )
    except (ReleaseBundleError, OSError) as exc:
        print(f"release bundle failed: {exc}", file=sys.stderr)
        return 1

    print(f"release bundle prepared for {args.version} at {args.source_sha}")
    for artifact in artifacts:
        print(f"artifact: {artifact}")
    print("artifact: SHA256SUMS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
