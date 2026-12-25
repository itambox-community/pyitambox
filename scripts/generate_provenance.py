#!/usr/bin/env python3
"""Generate a deterministic unsigned in-toto SLSA v1 provenance statement."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

PACKAGE_NAME = "pyitambox"
REPOSITORY_URL = "https://github.com/itambox-community/pyitambox"
SOURCE_DATE_EPOCH = 1580601600
IN_TOTO_STATEMENT_TYPE = "https://in-toto.io/Statement/v1"
SLSA_PROVENANCE_PREDICATE = "https://slsa.dev/provenance/v1"
BUILD_TYPE = f"{REPOSITORY_URL}/release-build/v1"
SHA_PATTERN = re.compile(r"^[0-9a-f]{40}$")


class ProvenanceError(ValueError):
    """Raised when provenance inputs cannot form a consistent statement."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _artifact_subject(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ProvenanceError(f"artifact {str(path)!r} is missing or not a file")
    return {"name": path.name, "digest": {"sha256": sha256_file(path)}}


def build_provenance(
    *,
    artifacts: Sequence[Path],
    version: str,
    tag: str,
    source_sha: str,
    main_sha: str,
    builder_id: str,
    repository: str = REPOSITORY_URL,
    source_date_epoch: int = SOURCE_DATE_EPOCH,
) -> dict[str, Any]:
    if not version or version != version.strip():
        raise ProvenanceError("version must be a non-empty trimmed string")
    if tag != f"v{version}":
        raise ProvenanceError(f"tag {tag!r} must equal 'v{version}'")
    if not SHA_PATTERN.fullmatch(source_sha):
        raise ProvenanceError("source_sha must be the full 40-character lowercase commit SHA")
    if not SHA_PATTERN.fullmatch(main_sha):
        raise ProvenanceError("main_sha must be the full 40-character lowercase commit SHA")
    if not repository.strip() or any(character.isspace() for character in repository):
        raise ProvenanceError("repository must be a non-empty URL without whitespace")
    if not builder_id.strip() or any(character.isspace() for character in builder_id):
        raise ProvenanceError("builder_id must be a non-empty identifier without whitespace")
    if source_date_epoch < 0:
        raise ProvenanceError("source_date_epoch must not be negative")
    if not artifacts:
        raise ProvenanceError("at least one artifact is required")

    subjects = [_artifact_subject(path) for path in artifacts]
    names = [subject["name"] for subject in subjects]
    if len(set(names)) != len(names):
        raise ProvenanceError("artifact names in the provenance statement must be unique")
    subjects.sort(key=lambda subject: subject["name"])

    return {
        "_type": IN_TOTO_STATEMENT_TYPE,
        "subject": subjects,
        "predicateType": SLSA_PROVENANCE_PREDICATE,
        "predicate": {
            "buildDefinition": {
                "buildType": BUILD_TYPE,
                "externalParameters": {
                    "repository": repository,
                    "source_sha": source_sha,
                    "main_sha": main_sha,
                    "version": version,
                    "tag": tag,
                    "source_date_epoch": source_date_epoch,
                },
                "internalParameters": {
                    "package": PACKAGE_NAME,
                    "build_backend": "hatchling",
                    "source_date_epoch": source_date_epoch,
                    "release_tooling": "scripts/generate_provenance.py",
                    "signing": "unsigned",
                },
                "resolvedDependencies": [
                    {
                        "uri": f"git+{repository}@{source_sha}",
                        "digest": {"sha1": source_sha},
                    }
                ],
            },
            "runDetails": {
                "builder": {"id": builder_id},
            },
        },
    }


def write_provenance(statement: dict[str, Any], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(statement, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--artifact",
        dest="artifacts",
        action="append",
        required=True,
        help="built artifact covered by the statement (repeatable)",
    )
    parser.add_argument("--version", required=True, help="validated package version")
    parser.add_argument("--tag", required=True, help="validated release tag")
    parser.add_argument("--source-sha", required=True, help="validated source commit SHA")
    parser.add_argument("--main-sha", required=True, help="validated main commit SHA")
    parser.add_argument(
        "--builder-id",
        required=True,
        help="builder identifier for runDetails.builder.id",
    )
    parser.add_argument(
        "--repository",
        default=REPOSITORY_URL,
        help="source repository URL recorded in the statement",
    )
    parser.add_argument(
        "--source-date-epoch",
        type=int,
        default=SOURCE_DATE_EPOCH,
        help="pinned SOURCE_DATE_EPOCH recorded in the statement",
    )
    parser.add_argument("--output", required=True, help="provenance output path")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        statement = build_provenance(
            artifacts=[Path(value) for value in args.artifacts],
            version=args.version,
            tag=args.tag,
            source_sha=args.source_sha,
            main_sha=args.main_sha,
            builder_id=args.builder_id,
            repository=args.repository,
            source_date_epoch=args.source_date_epoch,
        )
        write_provenance(statement, Path(args.output))
    except (ProvenanceError, OSError) as exc:
        print(f"provenance generation failed: {exc}", file=sys.stderr)
        return 1
    print(
        f"in-toto provenance statement written for {len(statement['subject'])} artifacts "
        f"at {args.source_sha}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
