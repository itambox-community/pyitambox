# Guarded release preparation

`.github/workflows/release.yml` prepares a pyitambox release candidate only when a maintainer manually dispatches it from `main` with an exact reviewed commit. It never runs on a branch push, never creates or pushes a tag, never publishes a GitHub Release on its own, and never uploads to PyPI. This implements the release workflow design in issue #10. PyPI publication is isolated in `.github/workflows/publish-pypi.yml` and documented in [Publishing](publishing.md).

## Metadata authority

Every release run is bound to one commit, one version, and one tag:

| Field | Authority | Rule |
|---|---|---|
| Version | `pyproject.toml` `[project].version` at the exact source commit | Must be a normalized PEP 440 version (parsed with `packaging`, rejecting invalid or non-canonical forms), and `src/pyitambox/__init__.py` `__version__` must match it. `CHANGELOG.md` must have a section for it. |
| Tag | Derived from the version | Must equal `v<version>` exactly, for example `v1.0.0rc1`. |
| Source | `source_sha` workflow input | Must be the full 40-character lowercase hexadecimal commit SHA. Branch names, tags, abbreviations, and shallow references are rejected. |
| Review | `main` history at validation time | The source commit must exist as a commit object and be an ancestor of `main`. A commit that exists only on an unmerged branch is rejected. |
| Changelog | `CHANGELOG.md` at the exact source commit | Must contain exactly one non-empty section headed `## [<version>] - YYYY-MM-DD` or `## [<version>] - Unreleased`. The section body becomes the draft release notes. |
| Existing tag | `refs/tags/<tag>` when present | Must be an annotated tag object whose peeled commit is exactly `source_sha`. A lightweight tag or a tag pointing at another commit is rejected. |

The workflow itself never creates a tag. If the tag does not exist before the run, a later draft GitHub Release is created with `--target <source_sha>`, and the tag becomes available only if a maintainer publishes that draft. Creating the tag and publishing the release remain separate maintainer actions outside this workflow.

## Required checks

Before dispatching a release run, the exact `source_sha` must have all mandatory checks green on its GitHub Actions run:

- `Unit tests (Python 3.12)`, `Unit tests (Python 3.13)`, `Unit tests (Python 3.14)`;
- `Quality and branch coverage` (Ruff format, Ruff lint, strict mypy, branch coverage at least 95%);
- `Windows development smoke (Python 3.12)`;
- `Build, validate, and clean-install the wheel`;
- `PyPI Trusted Publishing rehearsal`;
- `Dependency vulnerability scan`;
- `Secret scan`;
- `CodeQL (python)` and `CodeQL (actions)`.

Branch protection and rulesets are unavailable on this private GitHub Free repository, so the workflow cannot query a required-status gate. The maintainer must verify those check runs on the exact commit SHA before dispatch; the workflow enforces the commit identity, metadata, and permission boundaries it can prove from the repository and Git history.

## Workflow inputs and modes

The `Guarded release` workflow is triggered only by `workflow_dispatch` and must be run from the `main` ref. Any other dispatch ref fails the validation job before checkout.

| Input | Required | Meaning |
|---|---|---|
| `source_sha` | yes | Full 40-character lowercase SHA of the reviewed commit on `main`. |
| `tag` | yes | `v<version>` matching `pyproject.toml` at `source_sha`. |
| `mode` | yes | `rehearsal` (default) or `draft-release`. |

Modes:

- **`rehearsal`** validates the metadata, builds the wheel and sdist from the exact validated commit, runs `twine check`, verifies the built distribution metadata, writes release notes and checksums, and uploads a revision-bound workflow artifact retained for 7 days. It creates no GitHub Release, tag, PyPI upload, or other external write.
- **`draft-release`** runs the same validation and build, then additionally creates one **draft** GitHub Release for the validated tag targeting the exact `source_sha`, with the changelog-derived notes and the wheel, sdist, and checksum file attached. For PEP 440 prerelease versions (`a`, `b`, `rc`, or `.dev`) the draft is also marked prerelease. The job refuses to run when any release or draft already exists for the tag, and it never publishes the draft, pushes a tag, or uploads to PyPI.

The workflow declares a top-level `concurrency` group keyed by the requested tag with `cancel-in-progress: false`. Runs for the same tag are serialized, so two dispatches cannot both pass the existing-release guard and race to create a draft for one tag; a later dispatch waits for the earlier run to finish and then observes its result.

## Artifact naming and checksums

The build job checks out `source_sha` directly and asserts that `git rev-parse HEAD` equals it before building. Hatch produces:

- `pyitambox-<version>-py3-none-any.whl`
- `pyitambox-<version>.tar.gz`

Artifact verification and bundle assembly use release tooling from the validated `main` commit, not from the released commit: after building, the build job checks out `main` into `tooling/`, asserts that its `HEAD` equals `main_sha` (the exact commit resolved during validation, failing closed if `main` moved meanwhile), and runs `tooling/scripts/prepare_release_bundle.py`. This keeps verification trusted at `main` and allows rehearsing older reviewed commits that predate the release scripts. The script verifies both filenames, the wheel `METADATA` and sdist `PKG-INFO` `Name` and `Version`, and the presence of `pyitambox/py.typed` in the wheel. It rejects missing, extra, or metadata-mismatched distributions.

Two workflow artifacts are produced, both retained for 7 days:

- `release-manifest-<short_sha>`: `release.json`, the validated manifest (version, tag, source SHA, main SHA, mode, prerelease flag, notes).
- `pyitambox-release-<version>-<short_sha>`: the bundle containing the wheel, the sdist, `release.json`, `release-notes.md`, and `SHA256SUMS`.

`SHA256SUMS` is deterministic: one `<sha256>  <filename>` line per distribution file, sorted by filename, covering the wheel and sdist attached to the draft release (the checksum file itself is also attached). Verify a downloaded bundle with `cd <bundle> && sha256sum -c SHA256SUMS`.

## Permissions

The workflow uses least-privilege permissions and no stored secrets:

- Top-level permission: `contents: read`.
- `validate` and `build` jobs: `contents: read` only, with `persist-credentials: false` on every checkout (including the `tooling/` checkout of `main`). They have no `packages`, `id-token`, `attestations`, or `security-events` permission and cannot write repository or release state.
- `draft-release` job: `contents: write`, granted only to that job, only in `draft-release` mode, and only after `validate` and `build` succeed. It authenticates with the short-lived GitHub token (`${{ github.token }}`) and never prints it.
- No repository secret, PyPI trusted-publishing identity, or long-lived credential is configured or referenced by this workflow.

The workflow never invokes `uv publish`, `twine upload`, `git push`, or `git tag`, and no step creates a published GitHub Release. PyPI publication is isolated in `.github/workflows/publish-pypi.yml`; its trusted publisher mapping, rehearsal boundary, and rollback semantics are documented in [Publishing](publishing.md).

## Failure and rollback semantics

The workflow fails closed: any validation mismatch, command failure, missing artifact, or API error stops the run before a later stage runs.

- **Validation failure** (malformed SHA, non-ancestor commit, tag/version mismatch, missing or empty changelog section, invalid mode, existing tag ambiguity, or non-`main` dispatch ref): no checkout of the source commit, build, artifact, or external write occurs. Fix the input, changelog, or tag state and dispatch again.
- **Build failure**: the run stops before `draft-release`. Only the manifest workflow artifact may exist; it is disposable and expires after 7 days. Nothing external changed, so there is nothing to roll back.
- **Concurrent dispatches**: the tag-scoped `concurrency` group queues a second run for the same tag instead of cancelling it. Once a draft exists, that queued run fails closed at the existing-release check and changes nothing.
- **`draft-release` failure before creation**: the existing-release check fails closed on API errors, so the draft step does not run. Nothing external changed.
- **Partial draft release**: the `draft-release` job is the only step that changes external state. If draft creation or asset upload fails after a draft was created, delete that draft in the GitHub UI or with `gh release delete <tag> --yes` after confirming it is still a draft, then rerun `draft-release` with the same validated inputs. The workflow never pushes a tag, so no tag cleanup is required; an existing validated annotated tag is left untouched.
- **After publication**: publishing a draft creates the tag and release outside this workflow. Published tags and releases are immutable; do not delete or retag them to correct a problem. Prepare a new version with a new tag instead. Because this workflow does not publish to PyPI, there is no PyPI artifact to yank or roll back; PyPI release rollback is documented separately in [Publishing](publishing.md).

Workflow artifacts are disposable and expire automatically; delete them manually if a rehearsal bundle should not remain until expiry. No rollback action ever rewrites the reviewed source history.

## Maintainer checklist

1. Confirm `source_sha` is the exact reviewed commit on `main` and that every required check is green on that SHA.
2. Ensure `pyproject.toml` has the intended normalized version and `CHANGELOG.md` has the matching non-empty section.
3. Dispatch `Guarded release` from `main` with `mode: rehearsal`; download the bundle, inspect `release-notes.md`, and verify `SHA256SUMS`.
4. Dispatch again with `mode: draft-release` only when the maintainer approval for creating a draft is recorded.
5. Review the draft release in GitHub; publish it, create/push tags, or publish distributions to PyPI only through the separate approval-gated Trusted Publishing workflow described in [Publishing](publishing.md).
