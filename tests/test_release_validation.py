from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parents[1]
VALIDATION_SCRIPT = ROOT / "scripts" / "validate_release.py"


def _load_validation() -> Any:
    spec = importlib.util.spec_from_file_location("validate_release", VALIDATION_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Release Test",
            "-c",
            "user.email=release@example.com",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _write_tree(
    repo: Path,
    *,
    version: str = "1.0.0rc1",
    changelog: str | None = None,
    package_version: str | None = None,
) -> None:
    (repo / "pyproject.toml").write_text(
        f'[project]\nname = "pyitambox"\nversion = "{version}"\n', encoding="utf-8"
    )
    package_dir = repo / "src" / "pyitambox"
    package_dir.mkdir(parents=True, exist_ok=True)
    (package_dir / "__init__.py").write_text(
        f'__version__ = "{package_version or version}"\n', encoding="utf-8"
    )
    if changelog is None:
        changelog = f"# Changelog\n\n## [{version}] - 2026-12-24\n\n### Added\n\n- Release note.\n"
    (repo / "CHANGELOG.md").write_text(changelog, encoding="utf-8")


def _commit_all(repo: Path, message: str) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def _init_repo(
    base: Path,
    *,
    version: str = "1.0.0rc1",
    changelog: str | None = None,
    package_version: str | None = None,
) -> tuple[Path, str]:
    repo = base / "repo"
    repo.mkdir(parents=True)
    _git(repo, "init", "-b", "main")
    _write_tree(repo, version=version, changelog=changelog, package_version=package_version)
    return repo, _commit_all(repo, "Initial commit")


def test_release_validation_accepts_exact_reviewed_commit(tmp_path: Path) -> None:
    validation = _load_validation()
    repo, sha = _init_repo(tmp_path)

    manifest = validation.validate_release(
        repo,
        source_sha=sha,
        tag="v1.0.0rc1",
        mode="rehearsal",
        main_ref="main",
    )

    assert manifest["version"] == "1.0.0rc1"
    assert manifest["tag"] == "v1.0.0rc1"
    assert manifest["source_sha"] == sha
    assert manifest["short_sha"] == sha[:12]
    assert manifest["main_sha"] == sha
    assert manifest["mode"] == "rehearsal"
    assert manifest["prerelease"] is True
    assert manifest["artifact_name"] == f"pyitambox-release-1.0.0rc1-{sha[:12]}"
    assert manifest["release_notes"] == (
        "### Added\n\n- Release note.\n\n"
        "### Release source\n\n"
        "- Release tag: `v1.0.0rc1`\n"
        f"- Client source SHA: `{sha}`"
    )


def test_release_validation_marks_stable_versions_and_accepts_unreleased_heading(
    tmp_path: Path,
) -> None:
    validation = _load_validation()
    repo, sha = _init_repo(
        tmp_path,
        version="1.0.0",
        changelog="# Changelog\n\n## [1.0.0] - Unreleased\n\n### Added\n\n- Stable work.\n",
    )

    manifest = validation.validate_release(
        repo,
        source_sha=sha,
        tag="v1.0.0",
        mode="draft-release",
        main_ref="main",
    )

    assert manifest["prerelease"] is False
    assert manifest["release_notes"] == (
        "### Added\n\n- Stable work.\n\n"
        "### Release source\n\n"
        "- Release tag: `v1.0.0`\n"
        f"- Client source SHA: `{sha}`"
    )


def test_release_validation_accepts_pypi_publish_mode(tmp_path: Path) -> None:
    validation = _load_validation()
    repo, sha = _init_repo(tmp_path)

    manifest = validation.validate_release(
        repo,
        source_sha=sha,
        tag="v1.0.0rc1",
        mode="pypi-publish",
        main_ref="main",
    )

    assert manifest["mode"] == "pypi-publish"
    assert manifest["source_sha"] == sha


def test_release_validation_cli_writes_manifest_and_github_output(
    tmp_path: Path, capsys: Any
) -> None:
    validation = _load_validation()
    repo, sha = _init_repo(tmp_path)
    manifest_path = tmp_path / "out" / "release.json"
    github_output = tmp_path / "github-output.txt"

    code = validation.main(
        [
            "--root",
            str(repo),
            "--source-sha",
            sha,
            "--tag",
            "v1.0.0rc1",
            "--mode",
            "rehearsal",
            "--main-ref",
            "main",
            "--manifest",
            str(manifest_path),
            "--github-output",
            str(github_output),
        ]
    )

    assert code == 0
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert payload["source_sha"] == sha
    assert payload["artifact_name"] == f"pyitambox-release-1.0.0rc1-{sha[:12]}"
    output_lines = github_output.read_text(encoding="utf-8").splitlines()
    assert "version=1.0.0rc1" in output_lines
    assert "tag=v1.0.0rc1" in output_lines
    assert f"source_sha={sha}" in output_lines
    assert f"short_sha={sha[:12]}" in output_lines
    assert f"main_sha={sha}" in output_lines
    assert "prerelease=true" in output_lines
    assert f"artifact_name=pyitambox-release-1.0.0rc1-{sha[:12]}" in output_lines
    assert "release validation passed" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("source_sha", "tag", "mode", "message"),
    [
        ("a" * 39, "v1.0.0rc1", "rehearsal", "full 40-character"),
        ("A" * 40, "v1.0.0rc1", "rehearsal", "full 40-character"),
        (None, "v9.9.9", "rehearsal", "must equal"),
        (None, "1.0.0rc1", "rehearsal", "must equal"),
        (None, "v1.0.0rc1", "publish", "must be one of"),
    ],
)
def test_release_validation_rejects_mismatched_inputs(
    tmp_path: Path,
    source_sha: str | None,
    tag: str,
    mode: str,
    message: str,
) -> None:
    validation = _load_validation()
    repo, sha = _init_repo(tmp_path)

    with pytest.raises(validation.ReleaseValidationError, match=message):
        validation.validate_release(
            repo,
            source_sha=source_sha if source_sha is not None else sha,
            tag=tag,
            mode=mode,
            main_ref="main",
        )


def test_release_validation_cli_fails_closed_without_writing_manifest(
    tmp_path: Path, capsys: Any
) -> None:
    validation = _load_validation()
    repo, sha = _init_repo(tmp_path)
    manifest_path = tmp_path / "release.json"

    code = validation.main(
        [
            "--root",
            str(repo),
            "--source-sha",
            sha,
            "--tag",
            "v9.9.9",
            "--mode",
            "rehearsal",
            "--main-ref",
            "main",
            "--manifest",
            str(manifest_path),
        ]
    )

    assert code == 1
    assert not manifest_path.exists()
    assert "release validation failed" in capsys.readouterr().err


def test_release_validation_rejects_unknown_and_unmerged_commits(tmp_path: Path) -> None:
    validation = _load_validation()
    repo, main_sha = _init_repo(tmp_path)

    with pytest.raises(validation.ReleaseValidationError, match="does not resolve to a commit"):
        validation.validate_release(
            repo,
            source_sha="0" * 40,
            tag="v1.0.0rc1",
            mode="rehearsal",
            main_ref="main",
        )

    _git(repo, "switch", "-c", "feature")
    (repo / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [1.0.0rc1] - 2026-12-24\n\n### Added\n\n- Unreviewed change.\n",
        encoding="utf-8",
    )
    feature_sha = _commit_all(repo, "Unreviewed feature commit")
    _git(repo, "switch", "main")

    with pytest.raises(validation.ReleaseValidationError, match="not reachable from main"):
        validation.validate_release(
            repo,
            source_sha=feature_sha,
            tag="v1.0.0rc1",
            mode="rehearsal",
            main_ref="main",
        )
    manifest = validation.validate_release(
        repo,
        source_sha=main_sha,
        tag="v1.0.0rc1",
        mode="rehearsal",
        main_ref="main",
    )
    assert manifest["source_sha"] == main_sha


@pytest.mark.parametrize(
    ("changelog", "message"),
    [
        ("# Changelog\n\n## [0.9.0] - 2026-12-24\n\n- Wrong version.\n", "no section for"),
        ("# Changelog\n\n## [1.0.0rc1] - 2026-12-24\n", "is empty"),
        ("# Changelog\n\n## [1.0.0rc1] - someday\n\n- Bad heading.\n", "heading for"),
        (
            "# Changelog\n\n## [1.0.0rc1] - 2026-12-24\n\n- First.\n\n"
            "## [1.0.0rc1] - 2026-12-25\n\n- Second.\n",
            "duplicate sections",
        ),
    ],
)
def test_release_validation_rejects_invalid_changelog_sections(
    tmp_path: Path, changelog: str, message: str
) -> None:
    validation = _load_validation()
    repo, sha = _init_repo(tmp_path, changelog=changelog)

    with pytest.raises(validation.ReleaseValidationError, match=message):
        validation.validate_release(
            repo,
            source_sha=sha,
            tag="v1.0.0rc1",
            mode="rehearsal",
            main_ref="main",
        )


def test_release_validation_rejects_package_version_mismatch(tmp_path: Path) -> None:
    validation = _load_validation()
    repo, sha = _init_repo(tmp_path, package_version="0.9.0")

    with pytest.raises(validation.ReleaseValidationError, match="must equal pyproject.toml"):
        validation.validate_release(
            repo,
            source_sha=sha,
            tag="v1.0.0rc1",
            mode="rehearsal",
            main_ref="main",
        )


@pytest.mark.parametrize(
    ("version", "expected_prerelease"),
    [
        ("1.0.0", False),
        ("1.0.0rc1", True),
        ("1.0.0a1", True),
        ("1.0.0b2", True),
        ("1.0.0.post1", False),
        ("1.0.0.dev1", True),
        ("1.0.0rc1.post1.dev2", True),
        ("1!1.0.0", False),
        ("1.0.0+local.1", False),
    ],
)
def test_release_validation_accepts_normalized_pep440_versions(
    tmp_path: Path, version: str, expected_prerelease: bool
) -> None:
    validation = _load_validation()
    repo, sha = _init_repo(
        tmp_path,
        version=version,
        changelog=f"# Changelog\n\n## [{version}] - 2026-12-24\n\n- Release note.\n",
    )

    manifest = validation.validate_release(
        repo,
        source_sha=sha,
        tag=f"v{version}",
        mode="rehearsal",
        main_ref="main",
    )

    assert manifest["version"] == version
    assert manifest["prerelease"] is expected_prerelease


@pytest.mark.parametrize(
    "version",
    [
        "1.0.0-rc1",
        "01.0.0",
        "1.0.0rc01",
        "1.0.0a1b2",
        "1.0.0.post1.post2",
        "1.0.0.dev1.post1",
        "1.0.0+ABC",
        "1.0.0+local.01",
        "not-a-version",
    ],
)
def test_release_validation_rejects_invalid_or_non_normalized_versions(
    tmp_path: Path, version: str
) -> None:
    validation = _load_validation()
    repo, sha = _init_repo(tmp_path, version=version)

    with pytest.raises(validation.ReleaseValidationError, match="normalized PEP 440"):
        validation.validate_release(
            repo,
            source_sha=sha,
            tag="v1.0.0rc1",
            mode="rehearsal",
            main_ref="main",
        )


def test_release_validation_rejects_missing_metadata_files(tmp_path: Path) -> None:
    validation = _load_validation()
    repo, _ = _init_repo(tmp_path / "no-pyproject")
    (repo / "pyproject.toml").unlink()
    missing_pyproject_sha = _commit_all(repo, "Remove pyproject")

    with pytest.raises(validation.ReleaseValidationError, match="pyproject.toml is missing"):
        validation.validate_release(
            repo,
            source_sha=missing_pyproject_sha,
            tag="v1.0.0rc1",
            mode="rehearsal",
            main_ref="main",
        )

    repo, _ = _init_repo(tmp_path / "no-changelog")
    (repo / "CHANGELOG.md").unlink()
    missing_changelog_sha = _commit_all(repo, "Remove changelog")

    with pytest.raises(validation.ReleaseValidationError, match="CHANGELOG.md is missing"):
        validation.validate_release(
            repo,
            source_sha=missing_changelog_sha,
            tag="v1.0.0rc1",
            mode="rehearsal",
            main_ref="main",
        )


def test_release_validation_accepts_existing_annotated_tag_for_source(tmp_path: Path) -> None:
    validation = _load_validation()
    repo, sha = _init_repo(tmp_path)
    _git(repo, "tag", "-a", "v1.0.0rc1", "-m", "Release v1.0.0rc1", sha)

    manifest = validation.validate_release(
        repo,
        source_sha=sha,
        tag="v1.0.0rc1",
        mode="rehearsal",
        main_ref="main",
    )

    assert manifest["source_sha"] == sha


def test_release_validation_rejects_lightweight_or_mispointed_tags(tmp_path: Path) -> None:
    validation = _load_validation()

    lightweight_repo, lightweight_sha = _init_repo(tmp_path / "lightweight")
    _git(lightweight_repo, "tag", "v1.0.0rc1", lightweight_sha)
    with pytest.raises(validation.ReleaseValidationError, match="annotated tag object"):
        validation.validate_release(
            lightweight_repo,
            source_sha=lightweight_sha,
            tag="v1.0.0rc1",
            mode="rehearsal",
            main_ref="main",
        )

    mispointed_repo, earlier_sha = _init_repo(tmp_path / "mispointed")
    (mispointed_repo / "README.md").write_text("later commit\n", encoding="utf-8")
    later_sha = _commit_all(mispointed_repo, "Later reviewed commit")
    _git(mispointed_repo, "tag", "-a", "v1.0.0rc1", "-m", "Later tag", later_sha)
    with pytest.raises(validation.ReleaseValidationError, match="does not dereference"):
        validation.validate_release(
            mispointed_repo,
            source_sha=earlier_sha,
            tag="v1.0.0rc1",
            mode="rehearsal",
            main_ref="main",
        )
