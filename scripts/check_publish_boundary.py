#!/usr/bin/env python3
"""Verify a release bundle and trusted-publisher configuration at the upload boundary.

This script never contacts PyPI and never uploads anything. In ``rehearsal`` mode it proves
that the validated distribution bundle and the trusted-publishing workflow reach the upload
boundary with publishing disabled. In ``pypi-publish`` mode it performs the same local
checks immediately before the dedicated upload action runs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from prepare_release_bundle import verify_sdist, verify_wheel  # noqa: E402

PACKAGE_NAME = "pyitambox"
PYPI_PROJECT_NAME = "pyitambox"
GITHUB_OWNER = "itambox-community"
GITHUB_REPOSITORY = "pyitambox"
PUBLISH_WORKFLOW_NAME = "publish-pypi.yml"
PUBLISH_WORKFLOW_PATH = f".github/workflows/{PUBLISH_WORKFLOW_NAME}"
PUBLISH_ENVIRONMENT = "pypi"
PYPI_UPLOAD_URL = "https://upload.pypi.org/legacy/"
OIDC_AUDIENCE = "pypi"
OIDC_SUBJECT = f"repo:{GITHUB_OWNER}/{GITHUB_REPOSITORY}:environment:{PUBLISH_ENVIRONMENT}"
PUBLISH_ACTION = "pypa/gh-action-pypi-publish@7245906fb61fa33a13554f9d5fb856fe61758086"
ALLOWED_MODES = ("rehearsal", "pypi-publish")
SHA_PATTERN = re.compile(r"^[0-9a-f]{40}$")
CHECKSUM_LINE = re.compile(r"^([0-9a-f]{64})  ([^/\\]+)$")

LONG_LIVED_CREDENTIAL_VARIABLES = (
    "TWINE_PASSWORD",
    "TWINE_USERNAME",
    "TWINE_API_TOKEN",
    "PYPI_API_TOKEN",
    "PYPI_TOKEN",
    "UV_PUBLISH_TOKEN",
    "UV_PUBLISH_USERNAME",
    "UV_PUBLISH_PASSWORD",
    "HATCH_INDEX_AUTH",
    "HATCH_INDEX_USER",
    "POETRY_PYPI_TOKEN_PYPI",
    "POETRY_HTTP_BASIC_PYPI_USERNAME",
    "POETRY_HTTP_BASIC_PYPI_PASSWORD",
)
LONG_LIVED_CREDENTIAL_PREFIXES = (
    "TWINE_",
    "UV_PUBLISH_",
    "HATCH_INDEX_",
    "POETRY_PYPI_",
    "POETRY_HTTP_BASIC_PYPI_",
)

REQUIRED_WORKFLOW_FRAGMENTS = (
    "name: Publish to PyPI",
    "workflow_dispatch:",
    "default: rehearsal",
    f"url: https://pypi.org/p/{PYPI_PROJECT_NAME}",
    "id-token: write",
    "contents: read",
    "if: ${{ inputs.mode == 'pypi-publish' }}",
    "needs: [validate, build]",
    "packages-dir: publish-dist",
    "attestations: true",
    "verify-metadata: true",
    "skip-existing: false",
    PUBLISH_ACTION,
)

FORBIDDEN_WORKFLOW_FRAGMENTS = (
    "secrets.",
    "pull_request_target",
    "issue_comment",
    "TWINE_PASSWORD",
    "TWINE_USERNAME",
    "PYPI_API_TOKEN",
    "PYPI_TOKEN",
    "UV_PUBLISH_TOKEN",
    "HATCH_INDEX_AUTH",
    "POETRY_PYPI_TOKEN_PYPI",
    "skip-existing: true",
    "repository-url:",
)


class PublishBoundaryError(ValueError):
    """Raised when the publication boundary cannot be proven from local evidence."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_manifest(manifest_path: Path, mode: str) -> dict[str, Any]:
    try:
        manifest: Any = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PublishBoundaryError(f"cannot read release manifest: {exc}") from exc
    if not isinstance(manifest, dict):
        raise PublishBoundaryError("release manifest must be a JSON object")

    version = manifest.get("version")
    tag = manifest.get("tag")
    source_sha = manifest.get("source_sha")
    main_sha = manifest.get("main_sha")
    notes = manifest.get("release_notes")
    prerelease = manifest.get("prerelease")
    manifest_mode = manifest.get("mode")

    if not isinstance(version, str) or not version:
        raise PublishBoundaryError("release manifest has no version")
    if tag != f"v{version}":
        raise PublishBoundaryError(f"release manifest tag {tag!r} must equal 'v{version}'")
    if not isinstance(source_sha, str) or not SHA_PATTERN.fullmatch(source_sha):
        raise PublishBoundaryError("release manifest source_sha must be a full 40-character SHA")
    if not isinstance(main_sha, str) or not SHA_PATTERN.fullmatch(main_sha):
        raise PublishBoundaryError("release manifest main_sha must be a full 40-character SHA")
    if not isinstance(prerelease, bool):
        raise PublishBoundaryError("release manifest prerelease must be a boolean")
    if manifest_mode not in ALLOWED_MODES:
        raise PublishBoundaryError(
            f"release manifest mode {manifest_mode!r} must be one of: {', '.join(ALLOWED_MODES)}"
        )
    if manifest_mode != mode:
        raise PublishBoundaryError(
            f"release manifest mode {manifest_mode!r} does not match requested mode {mode!r}"
        )
    if not isinstance(notes, str) or not notes.strip():
        raise PublishBoundaryError("release manifest has no release notes")
    return manifest


def _verify_bundle(bundle_dir: Path, manifest: dict[str, Any]) -> list[dict[str, str]]:
    version = manifest["version"]
    wheel_name = f"{PACKAGE_NAME}-{version}-py3-none-any.whl"
    sdist_name = f"{PACKAGE_NAME}-{version}.tar.gz"
    expected_names = {
        wheel_name,
        sdist_name,
        "release.json",
        "release-notes.md",
        "SHA256SUMS",
    }
    if not bundle_dir.is_dir():
        raise PublishBoundaryError(f"release bundle directory {bundle_dir} does not exist")
    entries = {entry.name for entry in bundle_dir.iterdir()}
    if entries != expected_names:
        missing = sorted(expected_names - entries)
        extra = sorted(entries - expected_names)
        raise PublishBoundaryError(
            f"release bundle contents mismatch; missing={missing}, extra={extra}"
        )

    wheel = bundle_dir / wheel_name
    sdist = bundle_dir / sdist_name
    try:
        verify_wheel(wheel, version)
        verify_sdist(sdist, version)
    except ValueError as exc:
        raise PublishBoundaryError(str(exc)) from exc

    try:
        bundled_manifest: Any = json.loads(
            (bundle_dir / "release.json").read_text(encoding="utf-8")
        )
    except (OSError, json.JSONDecodeError) as exc:
        raise PublishBoundaryError(f"cannot read bundled release manifest: {exc}") from exc
    if bundled_manifest != manifest:
        raise PublishBoundaryError("bundled release.json does not match the validated manifest")

    expected_notes = manifest["release_notes"].rstrip() + "\n"
    if (bundle_dir / "release-notes.md").read_text(encoding="utf-8") != expected_notes:
        raise PublishBoundaryError("bundled release-notes.md does not match the manifest notes")

    artifacts = sorted((wheel, sdist), key=lambda path: path.name)
    expected_hashes = {path.name: _sha256(path) for path in artifacts}
    try:
        checksum_lines = (bundle_dir / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise PublishBoundaryError(f"cannot read SHA256SUMS: {exc}") from exc
    parsed: list[tuple[str, str]] = []
    for line in checksum_lines:
        match = CHECKSUM_LINE.fullmatch(line)
        if match is None:
            raise PublishBoundaryError(f"malformed SHA256SUMS line: {line!r}")
        parsed.append((match.group(2), match.group(1)))
    if parsed != [(path.name, expected_hashes[path.name]) for path in artifacts]:
        raise PublishBoundaryError("SHA256SUMS does not match the bundled distributions")

    return [{"filename": path.name, "sha256": expected_hashes[path.name]} for path in artifacts]


def _verify_workflow(workflow_path: Path) -> dict[str, Any]:
    if workflow_path.name != PUBLISH_WORKFLOW_NAME:
        raise PublishBoundaryError(
            f"trusted-publishing workflow must be named {PUBLISH_WORKFLOW_NAME!r}, "
            f"got {workflow_path.name!r}"
        )
    try:
        text = workflow_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise PublishBoundaryError(f"cannot read publish workflow: {exc}") from exc

    for fragment in FORBIDDEN_WORKFLOW_FRAGMENTS:
        if fragment in text:
            raise PublishBoundaryError(
                f"publish workflow contains forbidden configuration: {fragment!r}"
            )
    for fragment in REQUIRED_WORKFLOW_FRAGMENTS:
        if fragment not in text:
            raise PublishBoundaryError(
                f"publish workflow is missing required configuration: {fragment!r}"
            )
    if not re.search(r"(?m)^\s+- pypi-publish\s*$", text):
        raise PublishBoundaryError("publish workflow must offer the pypi-publish mode")
    if re.search(r"(?m)^\s*password:\s*\S", text):
        raise PublishBoundaryError("publish workflow must not configure an upload password")

    if text.count("id-token: write") != 1:
        raise PublishBoundaryError("publish workflow must grant id-token: write exactly once")
    if len(re.findall(r"(?m)^\s*environment:\s*$", text)) != 1:
        raise PublishBoundaryError(
            "publish workflow must declare exactly one protected environment"
        )
    publish_job = re.search(r"(?m)^  publish:\s*$", text)
    if publish_job is None:
        raise PublishBoundaryError("publish workflow must define a publish job")
    before_publish = text[: publish_job.start()]
    after_publish = text[publish_job.start() :]
    if any(
        marker in before_publish
        for marker in ("id-token: write", "environment:", "pypa/gh-action-pypi-publish@")
    ):
        raise PublishBoundaryError(
            "id-token, environment, and PyPI upload action must be scoped to the publish job"
        )
    for required in ("id-token: write", "environment:", PUBLISH_ACTION):
        if required not in after_publish:
            raise PublishBoundaryError(
                f"publish job must contain required configuration: {required!r}"
            )
    if not re.search(rf"(?m)^\s+name: {re.escape(PUBLISH_ENVIRONMENT)}\s*$", after_publish):
        raise PublishBoundaryError(f"publish job environment must be named {PUBLISH_ENVIRONMENT!r}")
    if f"url: https://pypi.org/p/{PYPI_PROJECT_NAME}" not in after_publish:
        raise PublishBoundaryError("publish job environment must point at the PyPI project page")

    return {
        "publisher": "github-actions-oidc",
        "pypi_project": PYPI_PROJECT_NAME,
        "github_owner": GITHUB_OWNER,
        "github_repository": GITHUB_REPOSITORY,
        "workflow": PUBLISH_WORKFLOW_PATH,
        "environment": PUBLISH_ENVIRONMENT,
        "oidc_audience": OIDC_AUDIENCE,
        "oidc_subject": OIDC_SUBJECT,
        "upload_url": PYPI_UPLOAD_URL,
        "action": PUBLISH_ACTION,
        "long_lived_credentials": "not-configured",
    }


def _verify_environment(environ: dict[str, str]) -> None:
    present = sorted(
        name
        for name in environ
        if environ.get(name)
        and (
            name in LONG_LIVED_CREDENTIAL_VARIABLES
            or name.startswith(LONG_LIVED_CREDENTIAL_PREFIXES)
        )
    )
    if present:
        raise PublishBoundaryError(
            "long-lived upload credential environment variables must be absent: "
            + ", ".join(present)
        )


def check_publish_boundary(
    *,
    bundle_dir: Path,
    manifest_path: Path,
    workflow_path: Path,
    mode: str,
    environ: dict[str, str] | None = None,
) -> dict[str, Any]:
    if mode not in ALLOWED_MODES:
        raise PublishBoundaryError(f"mode {mode!r} must be one of: {', '.join(ALLOWED_MODES)}")
    _verify_environment(os.environ if environ is None else environ)
    manifest = _read_manifest(manifest_path, mode)
    distributions = _verify_bundle(bundle_dir, manifest)
    trusted_publisher = _verify_workflow(workflow_path)
    publishing_enabled = mode == "pypi-publish"
    return {
        "status": "upload-boundary-reached",
        "mode": mode,
        "publishing_enabled": publishing_enabled,
        "network_request_sent": False,
        "project": PYPI_PROJECT_NAME,
        "version": manifest["version"],
        "tag": manifest["tag"],
        "source_sha": manifest["source_sha"],
        "prerelease": manifest["prerelease"],
        "trusted_publisher": trusted_publisher,
        "distributions": distributions,
        "checks": {
            "distribution_metadata": "passed",
            "checksums": "passed",
            "release_manifest": "passed",
            "workflow_permissions": "passed",
            "long_lived_credentials": "absent",
        },
        "note": (
            "No network request was sent. Upload is disabled in rehearsal mode."
            if not publishing_enabled
            else "No network request was sent by this check; the next step is the "
            "trusted-publishing upload action."
        ),
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--bundle-dir", required=True, help="directory containing the release bundle"
    )
    parser.add_argument(
        "--manifest", required=True, help="validated release manifest JSON inside the bundle"
    )
    parser.add_argument(
        "--workflow",
        default=PUBLISH_WORKFLOW_PATH,
        help="path to the dedicated trusted-publishing workflow",
    )
    parser.add_argument(
        "--mode",
        required=True,
        choices=ALLOWED_MODES,
        help="rehearsal stops at the boundary; pypi-publish hands off to the upload action",
    )
    parser.add_argument("--report", help="write the boundary report JSON to this path")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        report = check_publish_boundary(
            bundle_dir=Path(args.bundle_dir),
            manifest_path=Path(args.manifest),
            workflow_path=Path(args.workflow),
            mode=args.mode,
        )
        if args.report:
            report_path = Path(args.report)
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(
                json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
    except (PublishBoundaryError, OSError) as exc:
        print(f"pypi publish boundary check failed: {exc}", file=sys.stderr)
        return 1

    publisher = report["trusted_publisher"]
    print(
        f"pypi publish boundary check passed: {report['project']} {report['version']} "
        f"({report['tag']}) from {report['source_sha']}"
    )
    print(
        "trusted publisher: github-actions-oidc "
        f"repo={publisher['github_owner']}/{publisher['github_repository']} "
        f"workflow={publisher['workflow']} environment={publisher['environment']} "
        f"subject={publisher['oidc_subject']} audience={publisher['oidc_audience']}"
    )
    print(f"upload endpoint: {publisher['upload_url']}")
    for distribution in report["distributions"]:
        print(f"artifact: {distribution['filename']} sha256={distribution['sha256']}")
    if report["publishing_enabled"]:
        print(
            "upload boundary reached: publishing enabled; "
            "next step is the trusted-publishing upload action"
        )
    else:
        print(
            "upload boundary reached: publishing disabled in rehearsal mode; "
            "no network request was sent"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
