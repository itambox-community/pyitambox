# Compatibility

## Immutable client and server identities

`pyitambox` `1.0.0rc1` uses the reserved immutable client identity `v1.0.0rc1`. After review and green mandatory checks, an annotated tag and prerelease GitHub Release must be created from the approved head and record its complete client source SHA. Until that release exists, install only a reviewed full commit SHA; a package version without the tag/SHA pair is not a supported release identity.

The client targets exactly ITAMbox `1.3.0`, source revision:

`21ce9213fc4d6277c4d84c13ee1470ac9fc178c2` (`itambox-community/itambox-webapp`, tag `v1.3.0`)

The authoritative `itambox/schema.yaml` at that revision has SHA-256 `dd6e540acf988059f9e2d578764a394f9d01e7442853aafbe55b52a6dff3a6dc`. The generated contract records the repository, full source SHA, schema SHA-256, OpenAPI version, and server version. This is an exact pin, not a range. Other server revisions are untested and may accept or reject different filters, fields, and operations.

Package API compatibility is separate from server compatibility. No runtime request was made to a demo, qualification, or production system for this refresh; the evidence is the pinned source schema plus offline contract tests and HTTP mocks.

## Supported Python

Python 3.12, 3.13, and 3.14, matching the CI matrix and `requires-python` in `pyproject.toml`. The full suite runs on Linux for all three versions and on Windows for Python 3.12.

## Supported and conditional surfaces

**Covered by 1.3.0 contract and mock tests:**

- `status()`, `auth_check()`, and cached OpenAPI discovery;
- lazy collection/detail reads, keyset and offset pagination, exact and capped counts;
- strict validation against the exact deployed collection GET operation;
- asset list/detail responses where `asset_tag` may be omitted; the server schema defines its default as `""` and the client does not invent a local value;
- license-assignment list/detail responses where `license` may be `null`;
- custody-receipt list/detail reads without a signing `token` field;
- the unchanged 30 detail-action operations and one collection-action operation at path/method level.

Dynamic records preserve additive fields, omitted properties, and null values. Callers must still handle an omitted/empty `asset_tag`, a null `license`, and the absence of `receipt.token`; parsing successfully does not make caller assumptions safe. Custody-receipt payloads can contain sensitive signature and evidence data, so callers should minimize logging and retention.

**Read-only by client enforcement:** `compliance.custody-receipts`. The 1.3.0 schema retains only collection/detail GET. All seven former writes—collection POST/PUT/PATCH/DELETE and detail PUT/PATCH/DELETE—raise `ReadOnlyResourceError` before transport. High-level helpers fail before ETag-acquisition GETs, and the transport guard also covers generic actions and low-level requests. GET remains available. This is a client compatibility guard, not a substitute for server authorization.

**New but unsupported:** `compliance.signature-provider-configs` exists in the 1.3.0 schema but is not part of the supported client surface. It is not covered by wrappers or compatibility claims, particularly because provider configuration can contain write-only secrets.

**Rejected query controls:** `brief`, `fields`, and `omit` are absent from the authoritative 1.3.0 schema. The client rejects them before network I/O in both strict and non-strict modes; documentation does not present them as supported projection controls.

**Deferred:** GraphQL, SCIM, plugin discovery, the `/api/users/` entry point, asynchronous transport, generated schema-model bulk, automatic retries, and live writes against persistent environments. No compatibility claim is made for these surfaces.

## Versioning and deprecation

The package follows Semantic Versioning 2.0.0 and uses PEP 440 prerelease identifiers. The package version is never the server version. Releases before `1.0.0` allowed breaking public API changes in minor releases; from `1.0.0` onward, a breaking public API change requires a new major version. The CHANGELOG identifies breaking changes under **Changed** or **Removed**.

The public API is exactly `pyitambox.__all__` plus the documented `Api`, `App`, `Endpoint`, `Record`, and `RecordSet` members. `tests/test_public_api.py` pins the export list.

Deprecation policy:

1. A deprecated public member stays importable and functional for at least one minor release.
2. The CHANGELOG records it under **Deprecated** with replacement and removal target.
3. Where a member can warn without breaking callers, it emits `DeprecationWarning`.
4. Removal happens only in a release that names the member under **Removed**.

The 1.3.0 server contract requires immediate removal of custody-receipt write support and unsupported projection controls; retaining those calls would present operations as supported that the pinned server no longer defines.

## Contract-refresh procedure

The compact contract fixture is generated, not hand-edited:

1. Export the authoritative `itambox/schema.yaml` at the exact server tag/commit and verify its SHA-256 independently.
2. Regenerate from that local file:

   ```bash
   python scripts/update_openapi_contract.py --schema-path <path/to/schema.yaml> --source-sha <full-commit-sha>
   ```

3. Review resource, operation, parameter, action, security, and pinned-component diffs before changing client code. Explain every removal.
4. Update `tests/test_openapi_contract.py` with independent source, operation, and action expectations; do not merely re-read the generated fixture.
5. Add mock evidence for changed response/request shapes and explicit guards for removed operations. Never claim runtime verification from mocks.
6. Run the generator twice and require byte-identical output. Reverting the fixture and matching independent pins reverts the refresh.

The generator requires the five component schemas affected by the beta.6-to-1.3.0 assessment and records the two removed custody-receipt request schemas as explicitly absent. The schema digest is computed from the input bytes by the CLI; callers of `build_contract()` must supply the digest of those same bytes. This keeps the observed semantic changes reviewable without embedding the full normative schema.

## Determinism

For identical schema bytes and source SHA, the generator produces byte-identical output. It sorts paths/actions, uses fixed app/component ordering, and records the input SHA-256. Formatting-only fixture differences therefore indicate different generator logic or input, not an incidental serialization change.
