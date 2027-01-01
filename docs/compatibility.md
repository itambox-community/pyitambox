# Compatibility

## Immutable client and server identities

`pyitambox` `1.0.0rc4` is the client release candidate for the ITAMbox `1.4.0` contract refresh. Its immutable client identity is `v1.0.0rc4`; the annotated tag and prerelease GitHub Release are created only by the guarded release process from the reviewed commit. Until that tag and release exist, install a reviewed full commit SHA from `main`. A package version without a tag/SHA pair is not a released client identity.

The client targets exactly ITAMbox `1.4.0`, source revision:

`945b87eaa44f5cde5585b44d2a3c7c86107c6c68` (`itambox-community/itambox-webapp`, tag `v1.4.0`)

The authoritative `itambox/schema.yaml` at that revision has SHA-256 `d6bad9f045976bb6592894fdd46157fa9871ed6fd00b71707eabdaa0ed11363a`. The generated contract records the repository, full source SHA, schema SHA-256, OpenAPI version, and server version. This is an exact pin, not a range. Other server revisions are untested and may accept or reject different filters, fields, and operations.

The previously released `v1.0.0rc3` identity remains immutable and pinned to ITAMbox `1.3.0` (`21ce9213fc4d6277c4d84c13ee1470ac9fc178c2`, schema SHA-256 `dd6e540acf988059f9e2d578764a394f9d01e7442853aafbe55b52a6dff3a6dc`). This document describes the `1.4.0` refresh and does not retroactively change that release.

Package API compatibility is separate from server compatibility. No runtime request was made to a demo, qualification, or production system for this refresh; the evidence is the pinned source schema plus offline contract tests and HTTP mocks.

## Supported Python

Python 3.12, 3.13, and 3.14, matching the CI matrix and `requires-python` in `pyproject.toml`. The full suite runs on Linux for all three versions and on Windows for Python 3.12.

## ITAMbox 1.4.0 contract assessment

Comparing the authoritative 1.3.0 and 1.4.0 schemas and the generated compact contracts shows one added path and no removals at the resource, operation, parameter, or detail-action level:

- added `POST /api/assets/discovery/upsert/` (`assets.discovery.upsert` collection action);
- unchanged 70 resources across the built-in applications, unchanged 30 detail-action operations, and one added collection action (two collection actions total);
- 17 new component schemas (`Discovery*`, `ActionEnum`, `ModeEnum`, `SoftwareSyncModeEnum`, `WebhookPayloadProfileEnum`, `WebhookPayloadFormatEnum`);
- 7 changed component schemas: `WebhookEndpoint`, `WebhookEndpointRequest`, `PatchedWebhookEndpointRequest`, and `WebhookDelivery` add payload profile/format fields, and `Component`, `ComponentRequest`, and `PatchedComponentRequest` make `specs` nullable;
- the schema document no longer emits the `x-itambox-maturity: stable` extension on 122 operations; the compact contract and client do not consume that extension.

## Supported and conditional surfaces

**Covered by 1.4.0 contract and mock tests:**

- `status()`, `auth_check()`, and cached OpenAPI discovery;
- lazy collection/detail reads, keyset and offset pagination, exact and capped counts;
- strict validation against the exact deployed collection GET operation;
- asset list/detail responses where `asset_tag` may be omitted; the server schema defines its default as `""` and the client does not invent a local value;
- license-assignment list/detail responses where `license` may be `null`;
- custody-receipt list/detail reads without a signing `token` field;
- the unchanged 30 detail-action operations and both collection-action operations at path/method level;
- the 1.4.0 discovery upsert collection action through `client.assets.discovery.action("upsert", data=...)`: the request fields (`source`, `items`, `dry_run`, `mode`, `atomic`, `software_sync_mode`, `create_missing_catalog`, `default_status`, per-item fields, `specification_patch`, and `installed_software`) are sent as provided, and the structured response (`dry_run`, `source`, `tenant`, `atomic`, `summary`, `results`) is preserved as a mapping because it has no top-level `id`. `dry_run` is sent in the request body; the optional equivalent `dry_run` query parameter is not exposed separately by `Endpoint.action()`, and the server requires both to agree when both are supplied. A `409` response raises `ConflictError` with the response body preserved in `.data`;
- webhook endpoint records and writes, which preserve `payload_profile` (`metadata`, `summary`, `detailed`), `payload_format` (`auto`, `standard`, `slack`, `teams`), and the read-only `payload_profile_display`/`payload_format_display` fields;
- webhook delivery records, which preserve the read-only delivery snapshot fields `target_payload_profile`, `target_payload_format`, and their display fields;
- component records and requests, where `specs` may be `null`.

Dynamic records preserve additive fields, omitted properties, and null values. Callers must still handle an omitted/empty `asset_tag`, a null `license`, a null `specs`, and the absence of `receipt.token`; parsing successfully does not make caller assumptions safe. Custody-receipt payloads can contain sensitive signature and evidence data, so callers should minimize logging and retention. Discovery upsert requests can carry asset, user, and installed-software inventory; callers should minimize logging and retention of request and result payloads as well.

**Server-side behavior not validated by this client:** discovery matching rules (`source`/`external_id` and serial-number matching), per-item validation, conflict resolution, catalog creation, atomicity, and software sync semantics are implemented by ITAMbox and are not re-implemented or pre-validated by `pyitambox`; the client only transmits the documented request and surfaces the response or `ConflictError`. Similarly, webhook payload rendering for Slack Block Kit and Microsoft Teams Adaptive Cards, event-rule condition evaluation, and notification delivery are server-side behavior outside the client contract. The client does not validate enum membership for `payload_profile`, `payload_format`, or discovery request enums before transport.

**Read-only by client enforcement:** `compliance.custody-receipts`. The 1.4.0 schema retains only collection/detail GET. All seven former writes—collection POST/PUT/PATCH/DELETE and detail PUT/PATCH/DELETE—raise `ReadOnlyResourceError` before transport. High-level helpers fail before ETag-acquisition GETs, and the transport guard also covers generic actions and low-level requests. GET remains available. This is a client compatibility guard, not a substitute for server authorization.

**New but unsupported:** `compliance.signature-provider-configs` exists in the 1.4.0 schema but is not part of the supported client surface. It is not covered by wrappers or compatibility claims, particularly because provider configuration can contain write-only secrets.

**Rejected query controls:** `brief`, `fields`, and `omit` are absent from the authoritative 1.4.0 schema. The client rejects them before network I/O in both strict and non-strict modes; documentation does not present them as supported projection controls.

**Deferred:** GraphQL, SCIM, plugin discovery, the `/api/users/` entry point, asynchronous transport, generated schema-model bulk, automatic retries, live writes against persistent environments, and Admin Config UI, SSO/LDAP, and Intune configuration workflows. No compatibility claim is made for these surfaces.

## Versioning and deprecation

The package follows Semantic Versioning 2.0.0 and uses PEP 440 prerelease identifiers. The package version is never the server version. Releases before `1.0.0` allowed breaking public API changes in minor releases; from `1.0.0` onward, a breaking public API change requires a new major version. The CHANGELOG identifies breaking changes under **Changed** or **Removed**.

The public API is exactly `pyitambox.__all__` plus the documented `Api`, `App`, `Endpoint`, `Record`, and `RecordSet` members. `tests/test_public_api.py` pins the export list.

Deprecation policy:

1. A deprecated public member stays importable and functional for at least one minor release.
2. The CHANGELOG records it under **Deprecated** with replacement and removal target.
3. Where a member can warn without breaking callers, it emits `DeprecationWarning`.
4. Removal happens only in a release that names the member under **Removed**.

The 1.3.0 server contract required immediate removal of custody-receipt write support and unsupported projection controls; the 1.4.0 schema retains those constraints. Retaining those calls would present operations as supported that the pinned server does not define.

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

The generator requires the pinned component schemas covering the 1.3.0 baseline and the 1.4.0 discovery upsert, webhook payload profile/format, and nullable component specification changes; it records the two removed custody-receipt request schemas as explicitly absent. The schema digest is computed from the input bytes by the CLI; callers of `build_contract()` must supply the digest of those same bytes. This keeps the observed semantic changes reviewable without embedding the full normative schema.

## Determinism

For identical schema bytes and source SHA, the generator produces byte-identical output. It sorts paths/actions, uses fixed app/component ordering, and records the input SHA-256. Formatting-only fixture differences therefore indicate different generator logic or input, not an incidental serialization change.
