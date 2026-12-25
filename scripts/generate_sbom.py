#!/usr/bin/env python3
"""Generate a deterministic CycloneDX SBOM for a pyitambox release."""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
import uuid
from collections import deque
from pathlib import Path
from typing import Any

PACKAGE_NAME = "pyitambox"
REPOSITORY_URL = "https://github.com/itambox-community/pyitambox"
SOURCE_DATE_EPOCH = 1580601600
SBOM_SPEC_VERSION = "1.6"
SHA_PATTERN = re.compile(r"^[0-9a-f]{40}$")
REQUIREMENT_NAME_PATTERN = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


class SbomError(ValueError):
    """Raised when project metadata cannot produce a consistent SBOM."""


def normalize_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def requirement_name(requirement: str) -> str:
    match = REQUIREMENT_NAME_PATTERN.match(requirement)
    if match is None:
        raise SbomError(f"cannot parse dependency requirement {requirement!r}")
    return normalize_name(match.group(1))


def sbom_serial_number(source_sha: str, version: str) -> str:
    value = uuid.uuid5(uuid.NAMESPACE_URL, f"{REPOSITORY_URL}@{source_sha}/sbom/{version}")
    return f"urn:uuid:{value}"


def _load_project(root: Path) -> tuple[str, str, str, list[str]]:
    path = root / "pyproject.toml"
    try:
        document = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise SbomError(f"cannot read pyproject.toml: {exc}") from exc
    project = document.get("project")
    if not isinstance(project, dict):
        raise SbomError("pyproject.toml must declare [project]")
    name = project.get("name")
    version = project.get("version")
    description = project.get("description", "")
    dependencies = project.get("dependencies", [])
    if not isinstance(name, str) or not name:
        raise SbomError("pyproject.toml must declare [project].name")
    if not isinstance(version, str) or not version:
        raise SbomError("pyproject.toml must declare [project].version")
    if not isinstance(description, str):
        raise SbomError("pyproject.toml [project].description must be a string")
    if not isinstance(dependencies, list) or not all(
        isinstance(requirement, str) for requirement in dependencies
    ):
        raise SbomError("pyproject.toml [project].dependencies must be a list of strings")
    return name, version, description, dependencies


def _load_lock(root: Path) -> dict[str, dict[str, Any]]:
    path = root / "uv.lock"
    try:
        document = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise SbomError(f"cannot read uv.lock: {exc}") from exc
    raw_packages = document.get("package")
    if not isinstance(raw_packages, list):
        raise SbomError("uv.lock must declare [[package]] entries")
    packages: dict[str, dict[str, Any]] = {}
    for entry in raw_packages:
        if not isinstance(entry, dict):
            raise SbomError("uv.lock package entry must be a table")
        name = entry.get("name")
        version = entry.get("version")
        dependencies = entry.get("dependencies", [])
        if not isinstance(name, str) or not isinstance(version, str):
            raise SbomError("uv.lock package entry must declare name and version")
        if not isinstance(dependencies, list):
            raise SbomError(f"uv.lock package {name!r} dependencies must be a list")
        dependency_names: set[str] = set()
        for dependency in dependencies:
            if not isinstance(dependency, dict) or not isinstance(dependency.get("name"), str):
                raise SbomError(f"uv.lock package {name!r} has an invalid dependency entry")
            dependency_names.add(normalize_name(dependency["name"]))
        key = normalize_name(name)
        if key in packages:
            raise SbomError(f"uv.lock contains multiple resolutions for package {key!r}")
        packages[key] = {
            "name": key,
            "version": version,
            "dependencies": sorted(dependency_names),
        }
    return packages


def _runtime_graph(
    packages: dict[str, dict[str, Any]], root_key: str
) -> tuple[set[str], dict[str, list[str]]]:
    root = packages[root_key]
    included: set[str] = set()
    queue = deque(root["dependencies"])
    while queue:
        name = queue.popleft()
        if name in included:
            continue
        package = packages.get(name)
        if package is None:
            raise SbomError(f"uv.lock has no package entry for runtime dependency {name!r}")
        included.add(name)
        queue.extend(package["dependencies"])
    graph: dict[str, list[str]] = {"": list(root["dependencies"])}
    for name in sorted(included):
        graph[name] = sorted(
            dependency for dependency in packages[name]["dependencies"] if dependency in included
        )
    return included, graph


def build_sbom(
    *,
    root: Path,
    version: str,
    source_sha: str,
    tag: str,
    source_date_epoch: int = SOURCE_DATE_EPOCH,
) -> dict[str, Any]:
    if not version or version != version.strip():
        raise SbomError("version must be a non-empty trimmed string")
    if not SHA_PATTERN.fullmatch(source_sha):
        raise SbomError("source_sha must be the full 40-character lowercase commit SHA")
    if tag != f"v{version}":
        raise SbomError(f"tag {tag!r} must equal 'v{version}'")
    if source_date_epoch < 0:
        raise SbomError("source_date_epoch must not be negative")

    project_name, project_version, description, dependencies = _load_project(root)
    if normalize_name(project_name) != normalize_name(PACKAGE_NAME):
        raise SbomError(f"pyproject.toml project name {project_name!r} must be {PACKAGE_NAME!r}")
    if project_version != version:
        raise SbomError(f"pyproject.toml version {project_version!r} does not match {version!r}")

    packages = _load_lock(root)
    root_key = normalize_name(PACKAGE_NAME)
    root_package = packages.get(root_key)
    if root_package is None:
        raise SbomError(f"uv.lock has no package entry for {PACKAGE_NAME!r}")
    if root_package["version"] != version:
        raise SbomError(f"uv.lock version {root_package['version']!r} does not match {version!r}")
    direct_dependencies = sorted({requirement_name(item) for item in dependencies})
    if root_package["dependencies"] != direct_dependencies:
        raise SbomError(
            "uv.lock runtime dependencies of pyitambox do not match pyproject.toml: "
            f"lock={root_package['dependencies']!r}, project={direct_dependencies!r}"
        )

    included, graph = _runtime_graph(packages, root_key)
    root_ref = f"pkg:pypi/{PACKAGE_NAME}@{version}"
    refs = {name: f"pkg:pypi/{name}@{packages[name]['version']}" for name in included}
    components = [
        {
            "type": "library",
            "bom-ref": refs[name],
            "name": name,
            "version": packages[name]["version"],
            "purl": refs[name],
        }
        for name in sorted(included)
    ]
    dependency_graph = [
        {
            "ref": root_ref,
            "dependsOn": sorted(refs[name] for name in graph[""]),
        }
    ]
    dependency_graph.extend(
        {
            "ref": refs[name],
            "dependsOn": sorted(refs[dependency] for dependency in graph[name]),
        }
        for name in sorted(included)
    )

    properties = [
        {"name": "pyitambox:release:version", "value": version},
        {"name": "pyitambox:release:tag", "value": tag},
        {"name": "pyitambox:source:repository", "value": REPOSITORY_URL},
        {"name": "pyitambox:source:commit", "value": source_sha},
        {"name": "pyitambox:source-date-epoch", "value": str(source_date_epoch)},
    ]
    return {
        "bomFormat": "CycloneDX",
        "specVersion": SBOM_SPEC_VERSION,
        "serialNumber": sbom_serial_number(source_sha, version),
        "version": 1,
        "metadata": {
            "component": {
                "type": "library",
                "bom-ref": root_ref,
                "name": PACKAGE_NAME,
                "version": version,
                "description": description,
                "purl": root_ref,
                "licenses": [{"license": {"id": "Apache-2.0"}}],
                "externalReferences": [
                    {
                        "type": "vcs",
                        "url": REPOSITORY_URL,
                        "comment": f"source commit {source_sha}",
                    }
                ],
            },
            "properties": properties,
        },
        "components": components,
        "dependencies": dependency_graph,
    }


def write_sbom(sbom: dict[str, Any], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(sbom, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".", help="repository checkout root")
    parser.add_argument("--version", required=True, help="validated package version")
    parser.add_argument("--source-sha", required=True, help="validated source commit SHA")
    parser.add_argument("--tag", required=True, help="validated release tag")
    parser.add_argument(
        "--source-date-epoch",
        type=int,
        default=SOURCE_DATE_EPOCH,
        help="pinned SOURCE_DATE_EPOCH recorded in the SBOM",
    )
    parser.add_argument("--output", required=True, help="SBOM output path")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        sbom = build_sbom(
            root=Path(args.root).resolve(),
            version=args.version,
            source_sha=args.source_sha,
            tag=args.tag,
            source_date_epoch=args.source_date_epoch,
        )
        write_sbom(sbom, Path(args.output))
    except (SbomError, OSError) as exc:
        print(f"SBOM generation failed: {exc}", file=sys.stderr)
        return 1
    components = len(sbom.get("components", []))
    print(
        f"CycloneDX {SBOM_SPEC_VERSION} SBOM written for {PACKAGE_NAME} {args.version} "
        f"at {args.source_sha}: {components} runtime components"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
