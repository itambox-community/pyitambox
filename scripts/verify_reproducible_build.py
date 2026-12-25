#!/usr/bin/env python3
"""Rebuild a commit twice from clean exports and compare distribution hashes."""

from __future__ import annotations

import argparse
import hashlib
import io
import os
import re
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile
from datetime import UTC, datetime
from pathlib import Path

SOURCE_DATE_EPOCH = 1580601600
EXPORT_MTIMES = (946684800, 1262304000)
SHA_PATTERN = re.compile(r"^[0-9a-f]{40}$")


class ReproducibilityError(ValueError):
    """Raised when clean rebuilds do not produce identical distributions."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _format_timestamp(value: int) -> str:
    return datetime.fromtimestamp(value, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def export_source(source_root: Path, source_sha: str, destination: Path, mtime: int) -> None:
    """Export exactly the committed tree of source_sha and apply a chosen mtime."""
    command = ["git", "-C", str(source_root), "archive", "--format=tar", source_sha]
    try:
        completed = subprocess.run(command, check=False, capture_output=True)
    except OSError as exc:
        raise ReproducibilityError(f"cannot run git archive: {exc}") from exc
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", errors="replace").strip()
        raise ReproducibilityError(
            f"git archive for {source_sha} failed with exit code {completed.returncode}: {detail}"
        )
    try:
        with tarfile.open(fileobj=io.BytesIO(completed.stdout)) as archive:
            archive.extractall(path=destination, filter="data")
    except (tarfile.TarError, OSError) as exc:
        raise ReproducibilityError(f"cannot extract exported source tree: {exc}") from exc
    for path in [destination, *destination.rglob("*")]:
        os.utime(path, (mtime, mtime), follow_symlinks=False)


def build_distribution(
    source_dir: Path,
    dist_dir: Path,
    *,
    source_date_epoch: int,
    uv: str = "uv",
) -> None:
    """Build wheel and sdist from a source tree with the pinned epoch."""
    environment = dict(os.environ)
    environment["SOURCE_DATE_EPOCH"] = str(source_date_epoch)
    environment["TZ"] = "UTC"
    command = [uv, "build", "--out-dir", str(dist_dir)]
    try:
        completed = subprocess.run(
            command,
            cwd=source_dir,
            env=environment,
            check=False,
            text=True,
            capture_output=True,
        )
    except OSError as exc:
        raise ReproducibilityError(f"cannot run {uv} build: {exc}") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout).strip()
        raise ReproducibilityError(
            f"build in {source_dir} failed with exit code {completed.returncode}: {detail}"
        )


def distribution_hashes(dist_dir: Path) -> dict[str, str]:
    """Return SHA-256 hashes for the single wheel and single sdist in dist_dir."""
    if not dist_dir.is_dir():
        raise ReproducibilityError(f"distribution directory {str(dist_dir)!r} does not exist")
    wheels = sorted(path for path in dist_dir.iterdir() if path.is_file() and path.suffix == ".whl")
    sdists = sorted(
        path for path in dist_dir.iterdir() if path.is_file() and path.name.endswith(".tar.gz")
    )
    if len(wheels) != 1 or len(sdists) != 1:
        raise ReproducibilityError(
            f"{str(dist_dir)!r} must contain exactly one wheel and one sdist; "
            f"found {len(wheels)} wheel(s) and {len(sdists)} sdist(s)"
        )
    return {path.name: _sha256(path) for path in [*wheels, *sdists]}


def compare_hashes(
    label_a: str, hashes_a: dict[str, str], label_b: str, hashes_b: dict[str, str]
) -> None:
    if set(hashes_a) != set(hashes_b):
        raise ReproducibilityError(
            f"{label_a} artifacts {sorted(hashes_a)!r} do not match "
            f"{label_b} artifacts {sorted(hashes_b)!r}"
        )
    differences = [
        f"{name}: {label_a}={hashes_a[name]} {label_b}={hashes_b[name]}"
        for name in sorted(hashes_a)
        if hashes_a[name] != hashes_b[name]
    ]
    if differences:
        raise ReproducibilityError(
            f"{label_a} and {label_b} hashes differ: " + "; ".join(differences)
        )


def normalization_issues(dist_dir: Path, source_date_epoch: int) -> list[str]:
    """Report distribution entries whose metadata is not pinned to the epoch."""
    expected_timestamp = time.gmtime(source_date_epoch)[:6]
    issues: list[str] = []
    for wheel in sorted(dist_dir.glob("*.whl")):
        try:
            with zipfile.ZipFile(wheel) as archive:
                for info in archive.infolist():
                    if info.date_time != expected_timestamp:
                        issues.append(
                            f"{wheel.name}:{info.filename} timestamp {info.date_time!r} "
                            f"is not {expected_timestamp!r}"
                        )
        except (OSError, zipfile.BadZipFile) as exc:
            issues.append(f"{wheel.name} cannot be inspected as a wheel: {exc}")
    epoch_bytes = struct.pack("<I", source_date_epoch)
    for sdist in sorted(dist_dir.glob("*.tar.gz")):
        try:
            with sdist.open("rb") as handle:
                header = handle.read(10)
        except OSError as exc:
            issues.append(f"{sdist.name} cannot be read: {exc}")
            continue
        if len(header) != 10 or header[:2] != b"\x1f\x8b":
            issues.append(f"{sdist.name} is not a gzip archive")
            continue
        if header[4:8] != epoch_bytes:
            issues.append(
                f"{sdist.name} gzip header mtime {struct.unpack('<I', header[4:8])[0]} "
                f"is not {source_date_epoch}"
            )
        try:
            with tarfile.open(sdist, "r:gz") as archive:
                for member in archive.getmembers():
                    if member.mtime != source_date_epoch:
                        issues.append(
                            f"{sdist.name}:{member.name} mtime {member.mtime} "
                            f"is not {source_date_epoch}"
                        )
                    if member.uid != 0 or member.gid != 0 or member.uname or member.gname:
                        issues.append(
                            f"{sdist.name}:{member.name} ownership is not normalized "
                            f"(uid={member.uid}, gid={member.gid}, "
                            f"uname={member.uname!r}, gname={member.gname!r})"
                        )
        except (OSError, tarfile.TarError) as exc:
            issues.append(f"{sdist.name} cannot be inspected as a tar archive: {exc}")
    return issues


def verify_reproducible_build(
    *,
    source_root: Path,
    source_sha: str,
    compare_dir: Path | None = None,
    source_date_epoch: int = SOURCE_DATE_EPOCH,
    uv: str = "uv",
) -> dict[str, str]:
    """Build two mtime-varied clean exports and verify identical distribution hashes."""
    if not SHA_PATTERN.fullmatch(source_sha):
        raise ReproducibilityError("source_sha must be the full 40-character lowercase commit SHA")
    if source_date_epoch < 0:
        raise ReproducibilityError("source_date_epoch must not be negative")
    if not source_root.is_dir():
        raise ReproducibilityError(f"source root {str(source_root)!r} does not exist")

    with tempfile.TemporaryDirectory(prefix="pyitambox-reproducible-") as temporary:
        workspace = Path(temporary)
        hashes: list[dict[str, str]] = []
        for index, mtime in enumerate(EXPORT_MTIMES, start=1):
            export_dir = workspace / f"source-{index}"
            export_dir.mkdir()
            export_source(source_root, source_sha, export_dir, mtime)
            dist_dir = workspace / f"dist-{index}"
            dist_dir.mkdir()
            build_distribution(
                export_dir,
                dist_dir,
                source_date_epoch=source_date_epoch,
                uv=uv,
            )
            issues = normalization_issues(dist_dir, source_date_epoch)
            if issues:
                raise ReproducibilityError(
                    f"build {index} is not normalized to SOURCE_DATE_EPOCH={source_date_epoch}: "
                    + "; ".join(issues)
                )
            hashes.append(distribution_hashes(dist_dir))

        compare_hashes("build 1", hashes[0], "build 2", hashes[1])
        if compare_dir is not None:
            compare_hashes(
                "clean rebuild",
                hashes[0],
                f"compare directory {str(compare_dir)!r}",
                distribution_hashes(compare_dir),
            )
        return hashes[0]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", default=".", help="git repository containing source_sha")
    parser.add_argument(
        "--source-sha", required=True, help="full 40-character commit SHA to rebuild"
    )
    parser.add_argument(
        "--compare-dir",
        help="optional distribution directory whose hashes must match the clean rebuilds",
    )
    parser.add_argument(
        "--source-date-epoch",
        type=int,
        default=SOURCE_DATE_EPOCH,
        help="pinned SOURCE_DATE_EPOCH applied to both rebuilds",
    )
    parser.add_argument("--uv", default="uv", help="uv executable used for builds")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        hashes = verify_reproducible_build(
            source_root=Path(args.source_root).resolve(),
            source_sha=args.source_sha,
            compare_dir=Path(args.compare_dir).resolve() if args.compare_dir else None,
            source_date_epoch=args.source_date_epoch,
            uv=args.uv,
        )
    except (ReproducibilityError, OSError) as exc:
        print(f"reproducibility check failed: {exc}", file=sys.stderr)
        return 1

    mtime_labels = ", ".join(_format_timestamp(value) for value in EXPORT_MTIMES)
    print(
        f"rebuilt {args.source_sha} twice from clean git archives with checkout mtimes "
        f"{mtime_labels} and SOURCE_DATE_EPOCH={args.source_date_epoch}"
    )
    print(
        "normalization verified: wheel zip timestamps, sdist tar mtime/ownership, "
        f"and gzip header mtime pinned to {args.source_date_epoch}"
    )
    for name in sorted(hashes):
        print(f"reproducible: {name} sha256={hashes[name]}")
    if args.compare_dir is not None:
        print(f"matches compare directory {args.compare_dir}: {len(hashes)} artifacts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
