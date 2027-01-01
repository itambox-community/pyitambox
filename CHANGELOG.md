# Changelog

All notable changes to pyitambox are documented here.

## [1.0.0rc4] - Unreleased

### Added

- Exact ITAMbox `1.4.0` contract at `945b87eaa44f5cde5585b44d2a3c7c86107c6c68` (tag `v1.4.0`), including authoritative schema SHA-256 `d6bad9f045976bb6592894fdd46157fa9871ed6fd00b71707eabdaa0ed11363a` and pinned component-schema evidence for the discovery upsert surface, webhook payload profiles/formats, and nullable component specs.
- Contract and mock tests for the `POST /api/assets/discovery/upsert/` collection action (`client.assets.discovery.action("upsert", data=...)`), including the `dry_run`, mode, atomic, and software-sync request fields, structured per-item results, and `409 ConflictError` handling.
- Contract and mock tests for webhook endpoint `payload_profile`/`payload_format` fields and webhook delivery `target_payload_profile`/`target_payload_format` snapshot fields.

### Changed

- Regenerated the compact contract from ITAMbox `1.4.0`; 70 resources, 30 detail actions, and two collection actions are recorded. The only added path is `POST /api/assets/discovery/upsert/`; no path, resource, parameter, or action was removed. 17 component schemas were added and 7 changed (webhook payload fields; nullable component `specs`).
- Compatibility documentation now pins ITAMbox `1.4.0` and describes the supported discovery upsert and webhook payload surfaces, with server-side matching, validation, and payload rendering called out as unverified by this client.
- Rejected projection-control errors name the pinned ITAMbox `1.4.0` contract; `brief`, `fields`, and `omit` remain absent from the 1.4.0 schema.

### Compatibility

- Client candidate: `1.0.0rc4`; tag `v1.0.0rc4` is created only by the guarded release workflow from the reviewed commit.
- Supported ITAMbox server revision: exactly `1.4.0` / `945b87eaa44f5cde5585b44d2a3c7c86107c6c68`.
- Offline schema and mock evidence only; no runtime compatibility certification or live writes.

## [1.0.0rc3] - 2026-12-26

### Changed

- Re-cut the `v1.0.0` release candidate from the reviewed `main` commit with the release-notes source provenance fix; the annotated tag and prerelease GitHub Release record the exact full client source SHA.
- Release validation appends a deterministic `### Release source` block with the release tag and full 40-character client source SHA to the changelog-derived release notes; bundle preparation and clean-consumer verification fail closed when `release-notes.md` does not contain that SHA.

### Compatibility

- Supported client release: `v1.0.0rc3` with its recorded full source SHA.
- Supported ITAMbox server revision: exactly `1.3.0` / `21ce9213fc4d6277c4d84c13ee1470ac9fc178c2`.
- Offline schema and mock evidence only; no runtime compatibility certification or live writes.

## [0.3.0rc3] - 2026-12-26

### Changed

- Re-cut the `v0.3.0` release candidate from the reviewed `main` commit with the release-notes source provenance fix; the annotated tag and prerelease GitHub Release record the exact full client source SHA.
- Release validation now appends a deterministic `### Release source` block with the release tag and full 40-character client source SHA to the changelog-derived release notes; bundle preparation and clean-consumer verification fail closed when `release-notes.md` does not contain that SHA.

### Compatibility

- Supported client release: `v0.3.0rc3` with its recorded full source SHA.
- Supported ITAMbox server revision: exactly `1.3.0` / `21ce9213fc4d6277c4d84c13ee1470ac9fc178c2`.
- Offline schema and mock evidence only; no runtime compatibility certification or live writes.

## [1.0.0rc2] - 2026-12-25

### Changed

- Re-cut the `v1.0.0` release candidate from the reviewed `main` commit that includes the public documentation and release-preparation corrections; the annotated tag and prerelease GitHub Release record the exact client source SHA.
- Updated documentation and metadata for public repository visibility: installation, security, compatibility, and provenance guidance now reflect the public repository identity; the Git install URL is `itambox-community/pyitambox`; release documentation points to the current prerelease tag.
- Documented that CodeQL results remain in the workflow artifact-and-gate path by design.
- Corrected release-preparation statements for the `pypi` environment, workflow artifact versus release asset retention, and branch protection prerequisites.

### Compatibility

- Supported client release: `v1.0.0rc2` with its recorded full source SHA.
- Supported ITAMbox server revision: exactly `1.3.0` / `21ce9213fc4d6277c4d84c13ee1470ac9fc178c2`.
- Offline schema and mock evidence only; no runtime compatibility certification or live writes.

## [0.3.0rc2] - 2026-12-25

### Changed

- Re-cut the `v0.3.0` release candidate from the reviewed `main` commit that includes the public documentation and release-preparation corrections; the annotated tag and prerelease GitHub Release record the exact client source SHA.
- Updated documentation and metadata for public repository visibility: installation, security, compatibility, and provenance guidance now reflect the public repository identity; the Git install URL is `itambox-community/pyitambox`; release documentation points to the current prerelease tag.
- Documented that CodeQL results remain in the workflow artifact-and-gate path by design.
- Corrected release-preparation statements for the `pypi` environment, workflow artifact versus release asset retention, and branch protection prerequisites.

### Compatibility

- Supported client release: `v0.3.0rc2` with its recorded full source SHA.
- Supported ITAMbox server revision: exactly `1.3.0` / `21ce9213fc4d6277c4d84c13ee1470ac9fc178c2`.
- Offline schema and mock evidence only; no runtime compatibility certification or live writes.

## [1.0.0rc1] - 2026-12-25

### Added

- Immutable prerelease identity `v1.0.0rc1`, recorded by the annotated tag and prerelease GitHub Release at the approved client source SHA.
- Guarded manually dispatched release workflow (`.github/workflows/release.yml`) with exact-commit and normalized PEP 440 metadata validation (`scripts/validate_release.py`), checksummed rehearsal bundles verified with trusted tooling from the validated `main` commit (`scripts/prepare_release_bundle.py`), tag-scoped concurrency, and an explicit draft-only GitHub Release mode; permissions, required checks, and rollback behavior are documented in `docs/releasing.md`.
- Reproducible release artifacts with pinned `SOURCE_DATE_EPOCH=1580601600` and `hatchling==1.33.0`: the guarded workflow and CI rebuild the reviewed commit twice from clean `git archive` exports with different checkout mtimes and require identical wheel and sdist hashes (`scripts/verify_reproducible_build.py`).
- Machine-checkable release evidence bound to the exact source commit: deterministic CycloneDX 1.6 SBOM generated from `pyproject.toml` and the `uv.lock` runtime closure (`scripts/generate_sbom.py`), an unsigned deterministic in-toto Statement v1 with SLSA provenance v1 predicate covering the wheel, sdist, and SBOM (`scripts/generate_provenance.py`), extended `release.json` manifest with repository, epoch, and artifact sizes/digests, and `SHA256SUMS` covering every bundle file.
- Read-only, standard-library clean-consumer verifier for downloaded release bundles (`scripts/verify_release_bundle.py`); `docs/releasing.md` documents the reproducibility expectations, bundle contents, unsigned provenance limitations, verification commands, retention, and failure semantics.
- PyPI Trusted Publishing preparation (`docs/publishing.md`, `.github/workflows/publish-pypi.yml`, `scripts/check_publish_boundary.py`, and the `pypi-rehearsal` CI job): documented pending-publisher and OIDC mapping, a dedicated `pypi` environment and upload job isolated from build and rehearsal jobs, a network-free rehearsal that reaches the upload boundary with publishing disabled, and separate PyPI-versus-source rollback procedures. No PyPI project or upload exists and no long-lived upload token is stored or required.

### Changed

- Replaced non-reserved example hostnames with reserved `example.com` names across documentation, CI smoke examples, and tests; scheme, paths, credentials, assertions, and behavior are unchanged.
- Updated development dependencies in `uv.lock`: mypy 2.5.0 with explicit typing for the nested record value mapping, pytest 9.2.0, PyYAML 6.0.5, responses 0.26.3, and types-requests 2.33.0.20261030.

### Compatibility

- Supported client release: `v1.0.0rc1` with its recorded full source SHA.
- Supported ITAMbox server revision: exactly `1.3.0` / `21ce9213fc4d6277c4d84c13ee1470ac9fc178c2`.
- Offline schema and mock evidence only; no runtime compatibility certification or live writes.

## [0.3.0rc1] - 2026-12-24

### Added

- Immutable prerelease identity `v0.3.0rc1`, recorded by the annotated tag and prerelease GitHub Release at the approved client source SHA.
- Exact ITAMbox `1.3.0` contract at `21ce9213fc4d6277c4d84c13ee1470ac9fc178c2`, including authoritative schema SHA-256 and pinned component-schema evidence.
- Offline 1.3.0 mocks for status, auth check, OpenAPI discovery, asset list/detail, keyset/offset pagination, exact/capped counts, nullable license assignments, and custody-receipt reads.
- `ReadOnlyResourceError` and client-side enforcement for every custody-receipt write path.

### Changed

- Regenerated the contract from ITAMbox `1.3.0`; 70 resources are recorded, with `compliance.signature-provider-configs` present in the schema but explicitly unsupported by this client.
- `asset_tag` is optional and defaults to `""`; `LicenseSeatAssignment.license` is nullable; custody-receipt responses no longer contain signing `token`.
- Unsupported `brief`, `fields`, and `omit` controls are rejected before network I/O and removed from supported examples.

### Removed

- All seven custody-receipt write operations: collection POST/PUT/PATCH/DELETE and detail PUT/PATCH/DELETE. Reads remain supported.
- Presentation of `brief`, `fields`, and `omit` as supported query controls.

### Compatibility

- Supported client release: `v0.3.0rc1` with its recorded full source SHA.
- Supported ITAMbox server revision: exactly `1.3.0` / `21ce9213fc4d6277c4d84c13ee1470ac9fc178c2`.
- Offline schema and mock evidence only; no runtime compatibility certification or live writes.

## [0.2.0] - Unreleased

### Added

- CI: `twine check` metadata validation for the built distributions, a clean-environment wheel install with a public API smoke test, a Windows development smoke job on Python 3.12, Node 24 action majors, and a workflow contract test that pins these jobs.
- CodeQL analysis for Python and GitHub Actions (`codeql.yml`): SARIF results are kept as workflow artifacts and gated by `scripts/check_codeql_sarif.py`, so the scan runs with read-only permissions and every run is evaluated by the repository's fail-closed gate; `docs/security.md` records the triage procedure.
- Dependency scanning: the `dependencies` CI job exports the locked dependency set and fails on any `pip-audit` finding; `.github/dependabot.yml` enables weekly `uv` and `github-actions` updates.
- Secret scanning: the `secrets` CI job installs checksum-verified gitleaks 8.30.1, proves fail-closed redaction with a planted synthetic key, and scans the repository with `.gitleaks.toml`.
- Typed action wrappers for the ITAMbox `1.0.0-beta.6` surface:
  - `AssetDisposals.cancel`;
  - `AssetTypes.apply_category_defaults`, `apply_category_defaults_preview`, `composition` (PUT), `composition_preview`, `specification_definition` (GET), `specification_history_cleanup`, `specification_history_cleanup_preview`;
  - `Assets.specification_history_cleanup` and `Assets.specification_history_cleanup_preview`;
  - `Categories.default_fieldsets` (GET) and `Categories.replace_default_fieldsets` (PUT), two names for the schema's one `default-fieldsets` action path;
  - `CustomFieldChoiceSets.choices`, `deprecate`, `reorder`;
  - `CustomFieldChoices.deprecate`.
- `Endpoint.action()` for collection-level actions that have no record ID, currently `assets.asset-types.create-preview`.
- `Record.action()` accepts nested action paths such as `specification-history/cleanup`; every segment is validated as a literal path segment before the request is built.
- New resources exposed by the client: `extras.custom-field-choice-sets` and `extras.custom-field-choices`.
- `specification` collection filter support on `assets.assets` and `assets.asset-types`; `is_active` on `assets.suppliers`.
- `src/pyitambox/py.typed`, shipped in both the wheel and the sdist, plus a CI build-job step and a unit test that fail if the marker is dropped or excluded.
- `docs/compatibility.md`: supported server revision, supported Python, Stable/Beta/deferred client surface, and the contract-refresh procedure.

### Changed

- Locked `certifi` to `2026.11.20` and `urllib3` to `2.8.1` to clear PYSEC-2026-4320, PYSEC-2026-4175, PYSEC-2026-4176, and PYSEC-2026-4177; the new dependency gate fails on the previous versions.
- Regenerated `tests/fixtures/openapi_contract.json` from ITAMbox `1.0.0-beta.6` (commit `7b904805064cab5dbf83966439b3da2661c6a01c`), re-pinning `tests/test_openapi_contract.py` to the new source block, 30 detail action operations, and one collection action. The generator now captures nested detail action paths and collection-level actions instead of dropping them silently.
- `scripts/update_openapi_contract.py` now records `source.repository` as `itambox-community/itambox-webapp`, matching the upstream repository rename.
- The `provider` filter on `assets.warranties` and `subscriptions.subscriptions` was renamed to `supplier` by the server; strict-filter validation follows the rename.
- `extras.custom-fieldsets` collection filters changed to `label`, `namespace`, `slug` (plus `limit`/`offset`/`q`/`start`).
- README, `docs/index.md`, `docs/usage.md`, `docs/pagination.md`, and `docs/writes-and-etags.md` updated to the `1.0.0-beta.6` pin and the new action surface; README installation guidance now states explicitly that PyPI is not published.

### Removed

- `subscriptions.providers` resource, removed by the server in `1.0.0-beta.6`.

### Compatibility

- Supported ITAMbox server revision: `1.0.0-beta.6` only. Supported Python: 3.12, 3.13, 3.14.
- This is a contract re-pin, not a promise of compatibility with any other ITAMbox revision.

## [0.1.0] - Unreleased

- Initial synchronous ITAMbox REST client development release.
