# Guarded release preparation

`.github/workflows/release.yml` prepares a pyitambox release candidate only when a maintainer manually dispatches it from `main` with an exact reviewed commit. It never runs on a branch push, never creates or pushes a tag, never publishes a GitHub Release on its own, and never uploads to PyPI. This implements the guarded release workflow and the reproducible-artifact, checksum, SBOM, and provenance requirements tracked in [issue #6](https://github.com/itambox-community/pyitambox/issues/6), the v1.0.0-rc.1 Release Candidate roadmap. PyPI publication is isolated in `.github/workflows/publish-pypi.yml` and documented in [Publishing](publishing.md).

## Metadata authority

Every release run is bound to one commit, one version, and one tag:

| Field | Authority | Rule |
|---|---|---|
| Version | `pyproject.toml` `[project].version` at the exact source commit | Must be a normalized PEP 440 version (parsed with `packaging`, rejecting invalid or non-canonical forms), and `src/pyitambox/__init__.py` `__version__` must match it. `CHANGELOG.md` must have a section for it. |
| Tag | Derived from the version | Must equal `v<version>` exactly, for example `v1.0.0rc4`. |
| Source | `source_sha` workflow input | Must be the full 40-character lowercase hexadecimal commit SHA. Branch names, tags, abbreviations, and shallow references are rejected. |
| Review | `main` history at validation time | The source commit must exist as a commit object and be an ancestor of `main`. A commit that exists only on an unmerged branch is rejected. |
| Changelog | `CHANGELOG.md` at the exact source commit | Must contain exactly one non-empty section headed `## [<version>] - YYYY-MM-DD` or `## [<version>] - Unreleased`. The section body, extended with a generated `### Release source` block that records the release tag and the full 40-character client source SHA, becomes the draft release notes and GitHub Release body. |
| Existing tag | `refs/tags/<tag>` when present | Must be an annotated tag object whose peeled commit is exactly `source_sha`. A lightweight tag or a tag pointing at another commit is rejected. |
| Evidence | Built distributions, validated manifest, and trusted tooling from `main` | The build job binds the wheel, sdist, CycloneDX SBOM, and unsigned in-toto provenance statement to `source_sha` and `main_sha`, records sizes and SHA-256 digests in `release.json`, and checksums every bundle file in `SHA256SUMS`. |

The workflow itself never creates a tag. If the tag does not exist before the run, a later draft GitHub Release is created with `--target <source_sha>`, and the tag becomes available only if a maintainer publishes that draft. Creating the tag and publishing the release remain separate maintainer actions outside this workflow.

## Reproducibility expectations

Release distributions are expected to be byte-reproducible from the same committed source tree, the locked dependency set, and the pinned build inputs:

- `[build-system] requires` pins the build backend to `hatchling==1.33.0`.
- `SOURCE_DATE_EPOCH` is pinned to `1580601600` (`2020-02-02T00:00:00Z`) and `TZ` to `UTC` in `.github/workflows/release.yml` and on the CI build job. A different epoch intentionally produces different bytes.
- Hatchling normalizes every wheel ZIP entry timestamp to `2020-02-02 00:00:00`, every sdist tar member mtime to `1580601600` with `uid=0`, `gid=0`, empty `uname` and `gname`, and the sdist gzip header mtime to `1580601600`. `uv build` output contains exactly `pyitambox-<version>-py3-none-any.whl` and `pyitambox-<version>.tar.gz`.
- The SBOM and provenance JSON are deterministic: sorted keys, sorted components and dependency edges, a UUIDv5 serial derived from the source commit and version, and no wall-clock timestamps, run IDs, hostnames, or runner paths.
- Changing the source commit, dependency lock, build backend version, file modes, or `SOURCE_DATE_EPOCH` may change artifact hashes. Byte identity across different Python, uv, or hatchling versions is not claimed; the release workflow pins the backend and epoch and uses the locked environment.

`scripts/verify_reproducible_build.py` exports the exact committed tree of `source_sha` twice with `git archive`, stamps the two checkouts with different mtimes (`2000-01-01T00:00:00Z` and `2010-01-01T00:00:00Z`), builds each with `uv build` and the pinned `SOURCE_DATE_EPOCH`, checks the wheel/sdist normalization, and requires both hash sets to match. In CI and in the release build job the freshly built `dist/` is compared as well, so two clean rebuilds and the distributed files must agree. Any mismatch fails closed.

Local reproduction from a repository checkout:

```bash
export SOURCE_DATE_EPOCH=1580601600 TZ=UTC
uv build --out-dir dist
python3 scripts/verify_reproducible_build.py \
  --source-root . \
  --source-sha <source_sha> \
  --compare-dir dist
```

The script prints the verified SHA-256 digest of the wheel and sdist and exits non-zero on the first differing artifact or unnormalized entry.

## Required checks

Before dispatching a release run, the exact `source_sha` must have all mandatory checks green on its GitHub Actions run:

- `Unit tests (Python 3.12)`, `Unit tests (Python 3.13)`, `Unit tests (Python 3.14)`;
- `Quality and branch coverage` (Ruff format, Ruff lint, strict mypy, branch coverage at least 95%);
- `Windows development smoke (Python 3.12)`;
- `Build, validate, and clean-install the wheel` (also runs the two-clean-build reproducibility check and compares it with the built distributions);
- `PyPI Trusted Publishing rehearsal`;
- `Dependency vulnerability scan`;
- `Secret scan`;
- `CodeQL (python)` and `CodeQL (actions)`.

Branch protection or repository rulesets on `main` are the enforcement layer for required status
checks. As of 2026-12-26 no classic branch protection is configured, and the active
`main-protection` repository ruleset requires one approving pull-request review, the required
status checks listed above with strict up-to-date evaluation, resolved review conversations, and
squash merges. The workflow itself does not query that gate from inside a run, so the maintainer must
still verify every required check run on the exact commit SHA before dispatch. The workflow
enforces the commit identity, metadata, and permission boundaries it can prove from the repository
and Git history.

## Workflow inputs and modes

The `Guarded release` workflow is triggered only by `workflow_dispatch` and must be run from the `main` ref. Any other dispatch ref fails the validation job before checkout.

| Input | Required | Meaning |
|---|---|---|
| `source_sha` | yes | Full 40-character lowercase SHA of the reviewed commit on `main`. |
| `tag` | yes | `v<version>` matching `pyproject.toml` at `source_sha`. |
| `mode` | yes | `rehearsal` (default) or `draft-release`. |

Modes:

- **`rehearsal`** validates the metadata, builds the wheel and sdist from the exact validated commit, runs `twine check`, verifies reproducibility, generates the SBOM and unsigned provenance statement, verifies the built distribution metadata, writes release notes and checksums, verifies the assembled bundle as a clean consumer, and uploads revision-bound workflow artifacts retained for 7 days. It creates no GitHub Release, tag, PyPI upload, or other external write.
- **`draft-release`** runs the same validation, build, evidence, and verification, then additionally creates one **draft** GitHub Release for the validated tag targeting the exact `source_sha`, with the changelog-derived notes extended with the full client source SHA and all seven bundle files attached: wheel, sdist, CycloneDX SBOM, provenance statement, `release.json`, `release-notes.md`, and `SHA256SUMS`. For PEP 440 prerelease versions (`a`, `b`, `rc`, or `.dev`) the draft is also marked prerelease. The job refuses to run when any release or draft already exists for the tag, and it never publishes the draft, pushes a tag, or uploads to PyPI.

The workflow declares a top-level `concurrency` group keyed by the requested tag with `cancel-in-progress: false`. Runs for the same tag are serialized, so two dispatches cannot both pass the existing-release guard and race to create a draft for one tag; a later dispatch waits for the earlier run to finish and then observes its result.

## Artifact naming and checksums

The build job checks out `source_sha` directly and asserts that `git rev-parse HEAD` equals it before building. Hatch produces:

- `pyitambox-<version>-py3-none-any.whl`
- `pyitambox-<version>.tar.gz`

Artifact verification and evidence generation use release tooling from the validated `main` commit, not from the released commit: after building and checking distributions with `twine`, the build job checks out `main` into `tooling/`, asserts that its `HEAD` equals `main_sha` (the exact commit resolved during validation, failing closed if `main` moved meanwhile), and runs the trusted scripts under `tooling/scripts/`. This keeps verification trusted at `main` and allows rehearsing older reviewed commits that predate newer release scripts. The job runs, in order:

1. `tooling/scripts/verify_reproducible_build.py` to rebuild `source_sha` twice from clean archives and compare with `dist/`.
2. `tooling/scripts/generate_sbom.py` to write `pyitambox-<version>.cdx.json`.
3. `tooling/scripts/generate_provenance.py` to write `pyitambox-<version>.provenance.json` over the wheel, sdist, and SBOM.
4. `tooling/scripts/prepare_release_bundle.py` to verify both filenames, the wheel `METADATA` and sdist `PKG-INFO` `Name` and `Version`, the presence of `pyitambox/py.typed` in the wheel, the SBOM and provenance identity, and the exact artifact set, then assemble the bundle.
5. `tooling/scripts/verify_release_bundle.py` to verify the assembled bundle as a clean consumer before anything is uploaded.

The bundle contains exactly seven files:

- `pyitambox-<version>-py3-none-any.whl`
- `pyitambox-<version>.tar.gz`
- `pyitambox-<version>.cdx.json` (CycloneDX 1.6 SBOM)
- `pyitambox-<version>.provenance.json` (unsigned in-toto/SLSA v1 statement)
- `release.json`: the validated manifest extended with `repository`, `source_date_epoch`, and `artifacts` entries `{name, kind, sha256, size}` sorted by filename. `kind` is one of `wheel`, `sdist`, `sbom`, `provenance`.
- `release-notes.md`: the changelog-derived notes extended with the `### Release source` block recording the release tag and full client source SHA. `scripts/prepare_release_bundle.py` fails closed if the full source SHA is missing.
- `SHA256SUMS`: one `<sha256>  <filename>` line per file, sorted by filename, covering the other six bundle files with LF line endings. Verify a downloaded bundle with `cd <bundle> && sha256sum -c SHA256SUMS`.

Two workflow artifacts are produced, both retained for 7 days:

- `release-manifest-<short_sha>`: `release.json`, the validated manifest (version, tag, source SHA, main SHA, mode, prerelease flag, notes).
- `pyitambox-release-<version>-<short_sha>`: the complete seven-file bundle.

Workflow artifacts follow the repository's 7-day retention policy for transient workflow output; no artifact is uploaded to any unrelated third-party service. Release assets, including assets attached to a draft release, are not deleted after 7 days: they persist until the release, or the individual asset, is deleted. The draft release asset set is the complete bundle so a consumer can verify it without repository write access.

## SBOM and provenance

The SBOM is a CycloneDX 1.6 JSON document generated by `scripts/generate_sbom.py` from `pyproject.toml` and `uv.lock` at `source_sha` (with the tooling executed from `main`). Its metadata component is `pyitambox` at the release version; `components` are the runtime dependency closure reachable from the root package in `uv.lock`, sorted by normalized name; `dependencies` contains the root and every component with sorted edges. `serialNumber` is deterministic (`urn:uuid:` UUIDv5 of the repository URL, source commit, and version), and metadata properties record the release version, tag, repository URL, source commit, and `SOURCE_DATE_EPOCH`. The document contains no timestamps or environment paths.

The provenance statement is an unsigned in-toto Statement v1 (`_type: https://in-toto.io/Statement/v1`) carrying a SLSA provenance v1 predicate (`predicateType: https://slsa.dev/provenance/v1`). It records:

- `subject`: SHA-256 digests of the wheel, sdist, and SBOM, sorted by name;
- `buildDefinition.buildType`: `https://github.com/itambox-community/pyitambox/release-build/v1`;
- `buildDefinition.externalParameters`: `repository`, `source_sha`, `main_sha`, `version`, `tag`, `source_date_epoch`;
- `buildDefinition.internalParameters`: package name, `hatchling` build backend, epoch, release tooling path, and `signing: "unsigned"`;
- `buildDefinition.resolvedDependencies`: `git+<repository>@<source_sha>` with the commit SHA in `digest.sha1`;
- `runDetails.builder.id`: `https://github.com/itambox-community/pyitambox/.github/workflows/release.yml@refs/heads/main`.

Provenance limitations are explicit: the statement is unsigned and self-contained. The workflow intentionally adds no signing key, stores no repository secret, grants no `id-token` or `attestations` permission, and does not upload to a third-party attestation service, so it produces no GitHub artifact attestations or Sigstore signatures; enabling them would be a separate, permission-expanding change. The statement is deterministic and covered by `SHA256SUMS`; it proves internal consistency and exact source-commit binding to anyone who downloaded the bundle, but it is not a cryptographic signature and does not by itself prove who produced the files. Authenticity relies on the bundle coming from the `Guarded release` workflow run in this repository and on maintainer review of the exact source commit. Do not describe these files as signed, attested, or verified by GitHub attestations.

## Clean-consumer verification

`scripts/verify_release_bundle.py` is a read-only, standard-library-only Python 3.12+ verifier. A consumer needs read access to the bundle and the script, but no repository write access, GitHub token, credentials, network calls, or installed project dependencies. Download the script from the repository (for example `https://raw.githubusercontent.com/itambox-community/pyitambox/main/scripts/verify_release_bundle.py`) or use an existing checkout.

Download all seven bundle files from the workflow artifact or draft release assets into one flat directory (for example `bundle/`), and keep `verify_release_bundle.py` outside that directory so the bundle contains only the expected seven files. From the parent directory:

```bash
(cd bundle && sha256sum -c SHA256SUMS)
python3 verify_release_bundle.py \
  --bundle bundle \
  --expected-source-sha <reviewed_source_sha> \
  --expected-tag v<version> \
  --expected-version <version> \
  --expected-builder-id https://github.com/itambox-community/pyitambox/.github/workflows/release.yml@refs/heads/main
```

The verifier fails closed (exit code 1) unless all of the following hold: the directory contains exactly the seven expected files; `SHA256SUMS` is well formed, sorted, and matches every file; `release.json` records the expected source commit, tag, version, repository, pinned epoch, valid prerelease flag, artifact sizes, and digests; the wheel and sdist carry the expected `Name`, `Version`, and normalized timestamps/ownership; the wheel includes `py.typed`; the SBOM matches the deterministic serial, metadata properties, sorted component graph, and wheel direct dependencies; the provenance subjects match the actual wheel, sdist, and SBOM digests, with the expected source commit, main commit, tag, version, builder ID, and unsigned marker; and `release-notes.md` matches `release.json` and records the full release source SHA. Omit `--expected-tag` or `--expected-version` only when they should be derived from the manifest. `--expected-builder-id` defaults to the workflow builder ID shown above.

## Permissions

The workflow uses least-privilege permissions and no stored secrets:

- Top-level permission: `contents: read`.
- `validate` and `build` jobs: `contents: read` only, with `persist-credentials: false` on every checkout (including the `tooling/` checkout of `main`). They have no `packages`, `id-token`, `attestations`, or `security-events` permission and cannot write repository or release state.
- `draft-release` job: `contents: write`, granted only to that job, only in `draft-release` mode, and only after `validate` and `build` succeed. It authenticates with the short-lived GitHub token (`${{ github.token }}`) and never prints it.
- No repository secret, PyPI trusted-publishing identity, or long-lived credential is configured or referenced by this workflow.
- No artifact or evidence is uploaded to an unrelated third-party service.

The workflow never invokes `uv publish`, `twine upload`, `git push`, or `git tag`, and no step creates a published GitHub Release. PyPI publication is isolated in `.github/workflows/publish-pypi.yml`; its trusted publisher mapping, rehearsal boundary, and rollback semantics are documented in [Publishing](publishing.md).

## Failure and rollback semantics

The workflow fails closed: any validation mismatch, reproducibility mismatch, evidence mismatch, command failure, missing artifact, or API error stops the run before a later stage runs.

- **Validation failure** (malformed SHA, non-ancestor commit, tag/version mismatch, missing or empty changelog section, invalid mode, existing tag ambiguity, or non-`main` dispatch ref): no checkout of the source commit, build, artifact, or external write occurs. Fix the input, changelog, or tag state and dispatch again.
- **Build failure or reproducibility mismatch**: the run stops before evidence is accepted and before `draft-release`. Only the manifest workflow artifact may exist; it is disposable and expires after 7 days. Nothing external changed, so there is nothing to roll back.
- **Evidence or bundle verification failure** (SBOM/provenance identity mismatch, checksum mismatch, unexpected file, or failed clean-consumer verification): no bundle is uploaded and `draft-release` does not run. Fix the tooling or inputs and dispatch again; no external state changed.
- **Concurrent dispatches**: the tag-scoped `concurrency` group queues a second run for the same tag instead of cancelling it. Once a draft exists, that queued run fails closed at the existing-release check and changes nothing.
- **`draft-release` failure before creation**: the existing-release check fails closed on API errors, so the draft step does not run. Nothing external changed.
- **Partial draft release**: the `draft-release` job is the only step that changes external state. If draft creation or asset upload fails after a draft was created, delete that draft in the GitHub UI or with `gh release delete <tag> --yes` after confirming it is still a draft, then rerun `draft-release` with the same validated inputs. The workflow never pushes a tag, so no tag cleanup is required; an existing validated annotated tag is left untouched.
- **After publication**: publishing a draft creates the tag and release outside this workflow. Published tags and releases are immutable; do not delete or retag them to correct a problem. Prepare a new version with a new tag instead. Because this workflow does not publish to PyPI, there is no PyPI artifact to yank or roll back; PyPI release rollback is documented separately in [Publishing](publishing.md).

Workflow artifacts are disposable and expire automatically after 7 days; delete them manually if a rehearsal bundle should not remain until expiry. No rollback action ever rewrites the reviewed source history.

## Maintainer checklist

1. Confirm `source_sha` is the exact reviewed commit on `main` and that every required check is green on that SHA.
2. Ensure `pyproject.toml` has the intended normalized version and `CHANGELOG.md` has the matching non-empty section.
3. Dispatch `Guarded release` from `main` with `mode: rehearsal`; download the bundle, inspect `release-notes.md`, run `sha256sum -c SHA256SUMS` and `verify_release_bundle.py` with the reviewed `--expected-source-sha`, and record the verified artifact hashes.
4. Dispatch again with `mode: draft-release` only when the maintainer approval for creating a draft is recorded; confirm all seven bundle files are attached to the draft.
5. Review the draft release in GitHub; publish it, create/push tags, or publish distributions to PyPI only through the separate approval-gated Trusted Publishing workflow described in [Publishing](publishing.md).
