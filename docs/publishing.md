# PyPI Trusted Publishing rehearsal and publication

pyitambox is **not published on PyPI**. No PyPI project exists for `pyitambox`, no upload has been
performed, and no PyPI API token is stored in this repository or its GitHub configuration. This
guide defines the least-secret publication path tracked in
[issue #6](https://github.com/itambox-community/pyitambox/issues/6), the v1.0.0-rc.1 Release
Candidate roadmap: a dedicated workflow that can reach the upload boundary in a rehearsal that
cannot publish, and that uploads only through PyPI Trusted Publishing after explicit approval.

## Publication path at a glance

| Stage | Workflow | External write | Default |
|---|---|---|---|
| Rehearsal | `.github/workflows/publish-pypi.yml`, `mode: rehearsal` | None | Yes |
| Rehearsal in CI | `.github/workflows/ci.yml`, job `PyPI Trusted Publishing rehearsal` | None | Runs on every push and pull request |
| Publication | `.github/workflows/publish-pypi.yml`, `mode: pypi-publish` | PyPI upload through Trusted Publishing | Explicit manual dispatch only |

`Guarded release` (`.github/workflows/release.yml`) remains a preparation-only workflow. It never
uploads to PyPI. Publication is isolated in `publish-pypi.yml`, so the workflow registered with PyPI
has one narrow responsibility and does not share a file with draft-release or build-only paths.

## Trusted publisher mapping

PyPI matches the short-lived GitHub Actions OIDC token against the configured publisher. The
following mapping is fixed for this repository; changing the workflow file name, environment name,
repository owner, or repository name requires updating the PyPI publisher first.

| Publisher field | Value |
|---|---|
| PyPI project name | `pyitambox` |
| PyPI owner | The PyPI account or organization that registers the pending publisher; it must have two-factor authentication enabled |
| GitHub repository owner | `itambox-community` |
| GitHub repository name | `pyitambox` |
| Workflow file name | `publish-pypi.yml` |
| Environment name | `pypi` |
| OIDC issuer | `https://token.actions.githubusercontent.com` |
| OIDC audience | `pypi` |
| OIDC subject | `repo:itambox-community/pyitambox:environment:pypi` |
| Workflow identity claim | `itambox-community/pyitambox/.github/workflows/publish-pypi.yml@refs/heads/main` |
| Upload endpoint | `https://upload.pypi.org/legacy/` |

The workflow is a direct `workflow_dispatch` workflow, not a reusable workflow, and runs only from
`refs/heads/main`. PyPI rejects reusable workflows and unsafe triggers such as
`pull_request_target` and `issue_comment`; the boundary check rejects those triggers in the publish
workflow.

PyPI exchanges the OIDC token for a project-scoped API token that expires after at most 15 minutes.
No user name, password, or API token is supplied by the workflow.

## GitHub environment `pypi`

The `publish` job in `publish-pypi.yml` declares `environment: pypi`. The environment is the manual
approval gate for the first and every later upload. It is not created by this repository's code; a
repository administrator must configure it before the first publication:

1. Create the environment `pypi`.
2. Add at least one required reviewer who is not the person dispatching the workflow.
3. Restrict deployment branches and tags to `main` only.
4. Store no environment secrets. Trusted Publishing uses only the job-scoped `id-token: write`
   permission.

As of 2026-12-25 the repository has zero environments and zero Actions secrets
(`gh api repos/itambox-community/pyitambox/environments` and
`gh api repos/itambox-community/pyitambox/actions/secrets` both report `total_count: 0`). Creating
the environment and enabling reviewer approval is a release-governance action outside the
repository and is intentionally not automated here.

## PyPI pending publisher

Because the project does not exist yet, the trusted publisher must be registered as a **pending
publisher** from the PyPI account that will own the project (`Account settings` → `Publishing` →
`Add a new pending publisher` → `GitHub Actions`):

| Form field | Value |
|---|---|
| PyPI Project Name | `pyitambox` |
| Owner | The PyPI account or organization registering the publisher |
| Repository name | `pyitambox` |
| Repository owner | `itambox-community` |
| Workflow name | `publish-pypi.yml` |
| Environment name | `pypi` |

Important constraints:

- A pending publisher does not create or reserve the project name. The first successful upload
  creates the project and converts the pending publisher into a normal trusted publisher. Another
  party could claim the name before that upload, so register the pending publisher only after the
  stable-release approval that authorizes the first upload.
- The project name configured on PyPI must exactly match `[project].name` in `pyproject.toml`.
- Registering the pending publisher and creating the PyPI project are approval-gated external
  actions. This task does not perform either action and does not upload a package.
- After the first publication, add a second ITAMbox maintainer as a project owner so ownership does
  not depend on one PyPI account.

## Workflow inputs and modes

`Publish to PyPI` is manually dispatched from `main` with the same metadata authority as
`Guarded release`:

| Input | Required | Meaning |
|---|---|---|
| `source_sha` | yes | Full 40-character lowercase SHA of the reviewed commit on `main`. |
| `tag` | yes | `v<version>` matching `pyproject.toml` at `source_sha`. |
| `mode` | yes | `rehearsal` (default) or `pypi-publish`. |

Both modes run the same `validate` and `build` jobs:

- Validate commit ancestry on `main`, version consistency across `pyproject.toml`,
  `src/pyitambox/__init__.py`, `CHANGELOG.md`, and the tag, using
  `scripts/validate_release.py`.
- Check out the exact validated commit, verify its SHA, build the wheel and sdist with `uv build`
  under the pinned `SOURCE_DATE_EPOCH=1580601600` and `TZ=UTC`, run `twine check`, and verify
  reproducibility with `scripts/verify_reproducible_build.py`, as described in
  [Releasing](releasing.md).
- Generate the deterministic CycloneDX 1.6 SBOM (`scripts/generate_sbom.py`) and the unsigned
  in-toto/SLSA provenance statement (`scripts/generate_provenance.py`) bound to the exact source
  commit, then verify metadata and evidence and assemble the seven-file checksummed bundle with
  `scripts/prepare_release_bundle.py` from a trusted `main` tooling checkout.
- Verify the assembled bundle as a clean consumer with `scripts/verify_release_bundle.py` using
  the builder ID for `.github/workflows/publish-pypi.yml@refs/heads/main` before it is uploaded as a
  workflow artifact.

Mode-specific behavior:

- **`rehearsal`** downloads the bundle, verifies `SHA256SUMS`, and runs
  `scripts/check_publish_boundary.py` in `rehearsal` mode. The job has `contents: read` only, no
  environment, no `id-token: write`, and no secrets. It uploads only a disposable boundary report
  artifact and cannot publish.
- **`pypi-publish`** additionally requires the annotated release tag to exist and point at
  `source_sha`, then enters the `pypi` environment before running the same boundary check in
  `pypi-publish` mode. Only after the check passes does it stage the verified wheel and sdist and
  invoke `pypa/gh-action-pypi-publish` pinned to commit
  `7245906fb61fa33a13554f9d5fb856fe61758086` (v1.14.3). Duplicate uploads fail loudly
  (`skip-existing: false`), metadata is re-verified, and PEP 740 attestations are generated from the
  same OIDC identity.

The publish job grants `id-token: write` only to that job, and only in `pypi-publish` mode. The
upload action is invoked without a user name or password.

## Boundary rehearsal

`scripts/check_publish_boundary.py` is the upload-boundary gate. It makes no network requests and
never invokes an uploader. It verifies, and records in a JSON report:

- the release manifest matches the requested mode, version, tag, full source SHA, main SHA, and
  release notes;
- the bundle contains exactly the expected wheel, sdist, `pyitambox-<version>.cdx.json` SBOM,
  `pyitambox-<version>.provenance.json` provenance statement, `release.json`, `release-notes.md`,
  and `SHA256SUMS`, with matching metadata, `py.typed`, normalized distribution timestamps,
  sorted SHA-256 checksums, and the complete evidence verification performed by
  `scripts/verify_release_bundle.py` (SBOM identity and dependency graph, unsigned provenance
  identity, subjects, source commit, main commit, and builder ID);
- the publish workflow declares exactly one `environment` named `pypi`, grants `id-token: write`
  exactly once inside the `publish` job, pins the upload action, uses the default PyPI endpoint, and
  contains no `secrets.`, password, long-lived token variable, or unsafe trigger;
- no long-lived PyPI or upload credential environment variables are present in the process
  environment.

In `rehearsal` mode the report records `publishing_enabled: false`, emits
`upload boundary reached: publishing disabled in rehearsal mode; no network request was sent`, and
the workflow stops there. In `pypi-publish` mode the same checks record
`publishing_enabled: true`; the script still sends nothing and hands off to the separately scoped
upload action.

The CI job `PyPI Trusted Publishing rehearsal` runs this rehearsal on every push and pull request
against the latest annotated release tag. It validates the tagged commit with `--main-ref HEAD`,
builds reproducibly from that exact commit, generates the SBOM and provenance evidence, prepares the
seven-file bundle, runs the boundary check, and uploads the report artifact for 7 days. This
provides repeatable log evidence that the workflow path reaches the upload boundary without
crossing it.

To run the same rehearsal locally:

```sh
TAG="$(git for-each-ref --format='%(refname:short) %(objecttype)' refs/tags \
  --sort=-v:refname | awk '$2 == "tag" {print $1; exit}')"
SOURCE_SHA="$(git rev-list -n 1 "$TAG")"
VERSION="${TAG#v}"
mkdir -p rehearsal/source
uv sync --locked --all-groups
uv run --frozen python scripts/validate_release.py \
  --source-sha "$SOURCE_SHA" --tag "$TAG" --mode rehearsal --main-ref HEAD \
  --manifest rehearsal/release.json
git archive "$SOURCE_SHA" | tar -x -C rehearsal/source
(cd rehearsal/source && SOURCE_DATE_EPOCH=1580601600 TZ=UTC \
  uv sync --locked --all-groups && SOURCE_DATE_EPOCH=1580601600 TZ=UTC uv build && \
  uvx --from twine==7.0.0 twine check dist/*)
SOURCE_DATE_EPOCH=1580601600 TZ=UTC \
python3 scripts/verify_reproducible_build.py \
  --source-root rehearsal/source --source-sha "$SOURCE_SHA" \
  --compare-dir rehearsal/source/dist --source-date-epoch 1580601600
mkdir -p rehearsal/release-bundle
python3 scripts/generate_sbom.py \
  --root rehearsal/source --version "$VERSION" --tag "$TAG" \
  --source-sha "$SOURCE_SHA" --source-date-epoch 1580601600 \
  --output "rehearsal/release-bundle/pyitambox-$VERSION.cdx.json"
python3 scripts/generate_provenance.py \
  --artifact rehearsal/source/dist/*.whl \
  --artifact rehearsal/source/dist/*.tar.gz \
  --artifact "rehearsal/release-bundle/pyitambox-$VERSION.cdx.json" \
  --version "$VERSION" --tag "$TAG" --source-sha "$SOURCE_SHA" \
  --main-sha "$(python3 -c 'import json; print(json.load(open("rehearsal/release.json"))["main_sha"])')" \
  --builder-id "https://github.com/itambox-community/pyitambox/.github/workflows/publish-pypi.yml@refs/heads/main" \
  --source-date-epoch 1580601600 \
  --output "rehearsal/release-bundle/pyitambox-$VERSION.provenance.json"
python3 scripts/prepare_release_bundle.py \
  --dist-dir rehearsal/source/dist \
  --bundle-dir rehearsal/release-bundle \
  --manifest rehearsal/release.json \
  --version "$VERSION" \
  --source-sha "$SOURCE_SHA" \
  --sbom "rehearsal/release-bundle/pyitambox-$VERSION.cdx.json" \
  --provenance "rehearsal/release-bundle/pyitambox-$VERSION.provenance.json"
python3 scripts/check_publish_boundary.py \
  --bundle-dir rehearsal/release-bundle \
  --manifest rehearsal/release-bundle/release.json \
  --workflow .github/workflows/publish-pypi.yml \
  --mode rehearsal \
  --report rehearsal/pypi-boundary.json
```

## No long-lived upload credentials

- No PyPI API token, `twine` password, or `UV_PUBLISH_TOKEN` is created, stored, or referenced.
- GitHub Actions has no environments and no Actions secrets (`total_count: 0` for both as of
  2026-12-25).
  The `pypi` environment is not created yet; as described above, a repository administrator must
  create it before the first upload with at least one required reviewer and a `main`-only deployment
  branch rule. It uses no environment secrets.
- The only credential is the short-lived GitHub OIDC token minted inside the `publish` job through
  `id-token: write` and exchanged by PyPI for a project-scoped upload token valid for at most 15
  minutes.
- The workflow checkout steps use `persist-credentials: false`, and the upload uses a pinned action
  commit.

## Rollback: PyPI release versus source

PyPI rollback and source rollback are separate operations. A source fix or revert never removes or
replaces an already uploaded PyPI file, and a PyPI yank never rewrites Git history.

### Source rollback

Source history is corrected by reverting or fixing forward on `main` in a new reviewed commit.
Published tags and releases are immutable; never delete or retag a published version. Prepare a new
version and tag (for example `v1.0.0rc2`) through the guarded release and publication workflows.

### PyPI release rollback

PyPI does not allow an existing version's files to be replaced or deleted. Plan rollback before the
first upload:

- **Rehearsal (current state)**: nothing external exists to roll back. Rehearsal artifacts are
  disposable and expire after 7 days; delete local `dist/`, `rehearsal/`, and bundle directories if
  they should not persist. No PyPI project, release, or tag was created by the rehearsal.
- **Failure before the upload action**: the boundary check or environment approval failed, so no
  request reached PyPI. Fix the metadata, tag, environment, or workflow input and dispatch again.
  Nothing external changed.
- **Failure during upload before any file is accepted**: if the OIDC exchange or upload is rejected,
  inspect the PyPI release page. If no files exist, correct the publisher mapping or metadata and
  retry the same approved version. The short-lived token has already expired and requires no
  revocation.
- **Partial upload**: if one artifact is present and another failed, do not upload a modified file
  under the same version. Either complete the upload immediately with the exact reviewed artifacts
  that match the approved `SHA256SUMS`, or treat the release as broken and yank it. A release with
  missing files can confuse installers, so yanking and preparing a new version is the safer default.
- **Wrong or broken release of an immutable version**: yank the release in PyPI
  (`Manage` → `Releases` → select release → `Yank`), record the reason, and publish a new version
  from a new commit and tag. Yanking hides the version from dependency resolution while still
  allowing exact pins that explicitly request it; it does not delete files. State the reason in the
  GitHub release notes and `CHANGELOG.md`, and decide separately whether an exact pin must be
  blocked. If a yank was applied in error, unyank it and record that decision.
- **Compromised or misconfigured trusted publisher**: remove the trusted publisher from the PyPI
  project's `Publishing` settings (or delete the pending publisher from account settings if the
  project was never created), remove or tighten the GitHub `pypi` environment approval and branch
  rules, audit recent workflow runs and artifacts, yank affected releases, and publish a new clean
  version. There is no long-lived PyPI token to rotate; if any token was ever created manually it
  must be revoked immediately.
- **Project created with the wrong name or metadata**: correct the pending publisher or project
  configuration before another upload. PyPI does not allow reusing an existing version, so bump the
  version for the corrected release. Deleting a production project is a PyPI support action, not a
  routine rollback.

No rollback step rewrites the reviewed source history or reuses a published version number.

## Approval gates before first upload

1. `pypi-rehearsal` CI and the `Publish to PyPI` workflow in `rehearsal` mode pass on the reviewed
   candidate commit.
2. Maintainer review of the exact `source_sha`, `tag`, `CHANGELOG.md` notes, and `SHA256SUMS` is
   recorded.
3. The GitHub `pypi` environment exists with required reviewers and `main`-only deployment rules.
4. The PyPI pending publisher is registered with the exact mapping above.
5. Explicit stable-release approval authorizes the first upload; only then dispatch
   `Publish to PyPI` with `mode: pypi-publish`.

Because the OIDC exchange with PyPI can only be exercised by an actual upload, the first approved
publication is also the first live verification of the PyPI side of the mapping. Keep the approval
window short, verify the uploaded files' SHA-256 values against the approved `SHA256SUMS`, and keep
the rollback steps above available.
