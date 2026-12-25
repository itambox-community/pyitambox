#!/usr/bin/env python3
"""Verify built distributions and assemble a checksummed release bundle."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tarfile
import zipfile
from email.parser import Parser
from pathlib import Path, PurePosixPath
from typing import Any

PACKAGE_NAME = "pyitambox"


class ReleaseBundleError(ValueError):
    """Raised when built artifacts or the release manifest are inconsistent."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _metadata_fields(text: str) -> tuple[str | None, str | None]:
    message = Parser().parsestr(text, headersonly=True)
    return message.get("Name"), message.get("Version")


def verify_wheel(path: Path, expected_version: str) -> None:
    expected_name = f"{PACKAGE_NAME}-{expected_version}-py3-none-any.whl"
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
    expected_name = f"{PACKAGE_NAME}-{expected_version}.tar.gz"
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


def prepare_bundle(
    *,
    dist_dir: Path,
    bundle_dir: Path,
    manifest_path: Path,
    version: str,
    source_sha: str,
) -> list[str]:
    try:
        manifest: Any = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReleaseBundleError(f"cannot read release manifest: {exc}") from exc
    if not isinstance(manifest, dict):
        raise ReleaseBundleError("release manifest must be a JSON object")
    if manifest.get("version") != version or manifest.get("source_sha") != source_sha:
        raise ReleaseBundleError(
            "release manifest version/source_sha do not match the build arguments"
        )
    notes = manifest.get("release_notes")
    if not isinstance(notes, str) or not notes.strip():
        raise ReleaseBundleError("release manifest has no release notes")

    wheels = sorted(dist_dir.glob("*.whl"))
    sdists = sorted(dist_dir.glob("*.tar.gz"))
    if len(wheels) != 1 or len(sdists) != 1:
        raise ReleaseBundleError(
            "dist directory must contain exactly one wheel and one sdist; "
            f"found {len(wheels)} wheel(s) and {len(sdists)} sdist(s)"
        )
    verify_wheel(wheels[0], version)
    verify_sdist(sdists[0], version)

    bundle_dir.mkdir(parents=True, exist_ok=True)
    artifacts: list[Path] = []
    for source in (wheels[0], sdists[0]):
        target = bundle_dir / source.name
        if source.resolve() != target.resolve():
            shutil.copy2(source, target)
        artifacts.append(target)

    manifest_target = bundle_dir / "release.json"
    if manifest_path.resolve() != manifest_target.resolve():
        manifest_target.write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    (bundle_dir / "release-notes.md").write_text(notes.rstrip() + "\n", encoding="utf-8")

    ordered = sorted(artifacts, key=lambda path: path.name)
    checksum_lines = [f"{_sha256(path)}  {path.name}" for path in ordered]
    (bundle_dir / "SHA256SUMS").write_text("\n".join(checksum_lines) + "\n", encoding="utf-8")
    return [path.name for path in ordered]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dist-dir", required=True, help="directory containing built distributions"
    )
    parser.add_argument("--bundle-dir", required=True, help="directory for the release bundle")
    parser.add_argument("--manifest", required=True, help="validated release manifest JSON")
    parser.add_argument("--version", required=True, help="validated package version")
    parser.add_argument("--source-sha", required=True, help="validated source commit SHA")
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
