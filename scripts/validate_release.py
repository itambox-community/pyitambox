#!/usr/bin/env python3
"""Validate release metadata against an exact reviewed commit before building."""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

from packaging.version import InvalidVersion, Version

ALLOWED_MODES = ("rehearsal", "draft-release", "pypi-publish")
REPOSITORY_URL = "https://github.com/itambox-community/pyitambox"
SOURCE_DATE_EPOCH = 1580601600
SHA_PATTERN = re.compile(r"^[0-9a-f]{40}$")


class ReleaseValidationError(ValueError):
    """Raised when release metadata does not satisfy the guarded release rules."""


def _run_git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        raise ReleaseValidationError(f"git is unavailable: {exc}") from exc


def _resolve_commit(root: Path, revision: str, label: str) -> str:
    result = _run_git(root, "rev-parse", "--verify", "--quiet", f"{revision}^{{commit}}")
    if result.returncode != 0:
        raise ReleaseValidationError(f"{label} {revision!r} does not resolve to a commit")
    return result.stdout.strip()


def validate_mode(mode: str) -> None:
    if mode not in ALLOWED_MODES:
        allowed = ", ".join(ALLOWED_MODES)
        raise ReleaseValidationError(f"mode {mode!r} must be one of: {allowed}")


def validate_source_sha(source_sha: str) -> None:
    if not SHA_PATTERN.fullmatch(source_sha):
        raise ReleaseValidationError(
            "source_sha must be the full 40-character lowercase hexadecimal commit SHA"
        )


def validate_version(version: str) -> Version:
    try:
        parsed = Version(version)
    except InvalidVersion as exc:
        raise ReleaseValidationError(
            f"pyproject.toml version {version!r} must be a normalized PEP 440 release version"
        ) from exc
    if str(parsed) != version:
        raise ReleaseValidationError(
            f"pyproject.toml version {version!r} must be a normalized PEP 440 release version; "
            f"the normalized form is {str(parsed)!r}"
        )
    return parsed


def read_version(root: Path, source_sha: str) -> str:
    result = _run_git(root, "show", f"{source_sha}:pyproject.toml")
    if result.returncode != 0:
        raise ReleaseValidationError(f"pyproject.toml is missing from source_sha {source_sha}")
    try:
        document = tomllib.loads(result.stdout)
    except tomllib.TOMLDecodeError as exc:
        raise ReleaseValidationError(f"pyproject.toml is not valid TOML: {exc}") from exc
    project = document.get("project")
    version = project.get("version") if isinstance(project, dict) else None
    if not isinstance(version, str) or not version:
        raise ReleaseValidationError("pyproject.toml must declare [project].version")
    validate_version(version)
    return version


def validate_package_version(root: Path, source_sha: str, version: str) -> None:
    result = _run_git(root, "show", f"{source_sha}:src/pyitambox/__init__.py")
    if result.returncode != 0:
        raise ReleaseValidationError(
            f"src/pyitambox/__init__.py is missing from source_sha {source_sha}"
        )
    try:
        module = ast.parse(result.stdout)
    except SyntaxError as exc:
        raise ReleaseValidationError(
            f"src/pyitambox/__init__.py is not valid Python: {exc}"
        ) from exc
    package_version: str | None = None
    for node in module.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "__version__" for target in node.targets
        ):
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                package_version = node.value.value
            break
    if package_version != version:
        raise ReleaseValidationError(
            f"src/pyitambox/__init__.py __version__ {package_version!r} "
            f"must equal pyproject.toml version {version!r}"
        )


def validate_tag(tag: str, version: str) -> None:
    expected = f"v{version}"
    if tag != expected:
        raise ReleaseValidationError(
            f"tag {tag!r} must equal {expected!r} derived from pyproject.toml"
        )


def read_changelog_notes(root: Path, source_sha: str, version: str) -> str:
    result = _run_git(root, "show", f"{source_sha}:CHANGELOG.md")
    if result.returncode != 0:
        raise ReleaseValidationError(f"CHANGELOG.md is missing from source_sha {source_sha}")

    lines = result.stdout.splitlines()
    marker = f"## [{version}]"
    matches = [index for index, line in enumerate(lines) if line.startswith(marker)]
    if not matches:
        raise ReleaseValidationError(f"CHANGELOG.md has no section for version {version!r}")
    if len(matches) > 1:
        raise ReleaseValidationError(f"CHANGELOG.md has duplicate sections for version {version!r}")

    start = matches[0]
    heading = re.compile(
        rf"^## \[{re.escape(version)}\] - (?:\d{{4}}-\d{{2}}-\d{{2}}|Unreleased)\s*$"
    )
    if not heading.fullmatch(lines[start]):
        raise ReleaseValidationError(
            f"CHANGELOG.md heading for {version!r} must be "
            f"'## [{version}] - YYYY-MM-DD' or '## [{version}] - Unreleased'"
        )

    end = start + 1
    while end < len(lines) and not lines[end].startswith("## "):
        end += 1
    notes = "\n".join(lines[start + 1 : end]).strip()
    if not notes:
        raise ReleaseValidationError(f"CHANGELOG.md section for version {version!r} is empty")
    return notes


def render_release_notes(notes: str, *, tag: str, source_sha: str) -> str:
    return (
        f"{notes}\n\n"
        "### Release source\n\n"
        f"- Release tag: `{tag}`\n"
        f"- Client source SHA: `{source_sha}`"
    )


def _validate_existing_tag(root: Path, tag: str, source_sha: str) -> None:
    tag_ref = f"refs/tags/{tag}"
    exists = _run_git(root, "show-ref", "--verify", "--quiet", tag_ref)
    if exists.returncode == 1:
        return
    if exists.returncode != 0:
        raise ReleaseValidationError(f"cannot inspect whether tag {tag!r} exists")

    object_type = _run_git(root, "cat-file", "-t", tag_ref)
    if object_type.returncode != 0 or object_type.stdout.strip() != "tag":
        raise ReleaseValidationError(f"existing tag {tag!r} must be an annotated tag object")

    tagged = _run_git(root, "rev-parse", f"{tag_ref}^{{commit}}")
    if tagged.returncode != 0 or tagged.stdout.strip() != source_sha:
        raise ReleaseValidationError(
            f"existing tag {tag!r} does not dereference to source_sha {source_sha}"
        )


def is_prerelease(version: str) -> bool:
    return Version(version).is_prerelease


def validate_release(
    root: Path,
    *,
    source_sha: str,
    tag: str,
    mode: str,
    main_ref: str = "origin/main",
) -> dict[str, Any]:
    validate_mode(mode)
    validate_source_sha(source_sha)

    resolved = _resolve_commit(root, source_sha, "source_sha")
    if resolved != source_sha:
        raise ReleaseValidationError(
            f"source_sha {source_sha!r} must name a commit object directly, not {resolved!r}"
        )
    main_sha = _resolve_commit(root, main_ref, "main ref")

    ancestry = _run_git(root, "merge-base", "--is-ancestor", source_sha, main_sha)
    if ancestry.returncode == 1:
        raise ReleaseValidationError(
            f"source_sha {source_sha} is not reachable from {main_ref} ({main_sha})"
        )
    if ancestry.returncode != 0:
        raise ReleaseValidationError(
            f"cannot verify whether source_sha {source_sha} is reachable from {main_ref}"
        )

    version = read_version(root, source_sha)
    validate_package_version(root, source_sha, version)
    validate_tag(tag, version)
    notes = render_release_notes(
        read_changelog_notes(root, source_sha, version),
        tag=tag,
        source_sha=source_sha,
    )
    _validate_existing_tag(root, tag, source_sha)

    short_sha = source_sha[:12]
    return {
        "version": version,
        "tag": tag,
        "source_sha": source_sha,
        "short_sha": short_sha,
        "main_ref": main_ref,
        "main_sha": main_sha,
        "repository": REPOSITORY_URL,
        "source_date_epoch": SOURCE_DATE_EPOCH,
        "mode": mode,
        "prerelease": is_prerelease(version),
        "artifact_name": f"pyitambox-release-{version}-{short_sha}",
        "release_notes": notes,
    }


def _write_github_output(path: Path, manifest: dict[str, Any]) -> None:
    lines = [
        f"version={manifest['version']}",
        f"tag={manifest['tag']}",
        f"source_sha={manifest['source_sha']}",
        f"short_sha={manifest['short_sha']}",
        f"main_sha={manifest['main_sha']}",
        f"prerelease={'true' if manifest['prerelease'] else 'false'}",
        f"artifact_name={manifest['artifact_name']}",
    ]
    with path.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".", help="repository checkout root")
    parser.add_argument("--source-sha", required=True, help="full reviewed commit SHA")
    parser.add_argument("--tag", required=True, help="release tag in v<version> form")
    parser.add_argument("--mode", required=True, help="rehearsal, draft-release, or pypi-publish")
    parser.add_argument("--main-ref", default="origin/main", help="reviewed main ref")
    parser.add_argument("--manifest", help="write the validated manifest JSON to this path")
    parser.add_argument("--github-output", help="append step outputs to this GitHub output file")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        manifest = validate_release(
            Path(args.root).resolve(),
            source_sha=args.source_sha,
            tag=args.tag,
            mode=args.mode,
            main_ref=args.main_ref,
        )
        if args.manifest:
            manifest_path = Path(args.manifest)
            manifest_path.parent.mkdir(parents=True, exist_ok=True)
            manifest_path.write_text(
                json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
                newline="\n",
            )
        if args.github_output:
            _write_github_output(Path(args.github_output), manifest)
    except (ReleaseValidationError, OSError) as exc:
        print(f"release validation failed: {exc}", file=sys.stderr)
        return 1

    print(
        f"release validation passed: pyitambox {manifest['version']} ({manifest['tag']}) "
        f"from {manifest['source_sha']} reviewed on {manifest['main_ref']} "
        f"({manifest['main_sha']}) in {manifest['mode']} mode"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
