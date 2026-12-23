# Compatibility

## Supported ITAMbox server revision

`pyitambox` 0.2.x targets exactly ITAMbox `1.0.0-beta.6`, as represented by the inspected source/OpenAPI revision:

`7b904805064cab5dbf83966439b3da2661c6a01c` (`itambox-community/itambox-webapp`)

This is a pin, not a range. Package API compatibility is a separate concern from ITAMbox server compatibility: a client upgrade that only adds typed wrappers or documentation is still bound to the one server revision recorded in `tests/fixtures/openapi_contract.json`. Running against an older or newer ITAMbox deployment is untested and may silently accept or reject the wrong filters, especially under `strict_filters=True`.

## Supported Python

Python 3.12, 3.13, and 3.14, matching the CI build matrix and the `requires-python` constraint in `pyproject.toml`. The full suite runs on Linux for all three versions; the native Windows development path is smoked on Python 3.12 in CI.

## Stable, Beta, and deferred in this client

**Stable** (covered by behavior tests against response mocks, used as documented):

- lazy `.all()`/`.filter()` collections, keyset and offset pagination, `.get()`, `.count()`;
- detail `save()`/`delete()` with ETag preconditions, bulk `update()`/`delete()`;
- the generic `Record.action()` primitive and the typed lifecycle wrappers the client shipped before 0.2;
- typed exceptions and the transport/credential redaction they rely on.

**Beta** (present and tested, but newer and more likely to shift as the server's beta surface evolves):

- the `1.0.0-beta.6` action set added in this release: `AssetDisposals.cancel`, the `AssetTypes` composition/category-default/specification actions (including the nested `specification-history/cleanup` and `cleanup-preview` paths), `Assets.specification_history_cleanup` and `specification_history_cleanup_preview`, `Categories.default_fieldsets`/`replace_default_fieldsets`, and the `CustomFieldChoiceSets`/`CustomFieldChoices` actions;
- collection-level actions without a record ID through `Endpoint.action()`, currently `assets.asset-types.create-preview`;
- the `specification` collection filter on `assets.assets` and `assets.asset-types`, and the `supplier`/`is_active` filter additions.

The contract fixture records 30 detail action operations and one collection action. SCIM (`/api/providers/...`, `/api/tenants/...`), the `/api/users/` entry point, GraphQL, plugin panels, and UI-only surfaces are outside the contract by design and stay deferred.

**Deferred** (explicitly out of scope for this client, not partially implemented): GraphQL, SCIM, asynchronous transport, generated schema-model bulk, automatic retries, plugin discovery, PyPI publication, release automation, GitHub Releases, and live writes against a persistent demo environment.

## Versioning and deprecation

The package follows Semantic Versioning 2.0.0 and publishes prerelease identifiers in PEP 440 form where tooling requires it. The package version is never the server version: a hyphenated server identity such as `1.0.0-beta.6` stays in the contract fixture's `source.version`, while the package keeps its own `0.x`/`1.x` line. While the major version is `0`, a minor bump may contain a breaking change to the public API; the CHANGELOG names it under **Changed** or **Removed**.

The public API is exactly `pyitambox.__all__` plus the documented `Api`, `App`, `Endpoint`, `Record`, and `RecordSet` members used in this documentation. Module internals, `models.mapper` helpers, and `core.query.Request` are implementation details and may change in any release. `tests/test_public_api.py` pins the export list, so removing one fails the suite before it can ship unnoticed.

Deprecation policy:

1. A deprecated public member stays importable and functional for at least one minor release.
2. The CHANGELOG records it under **Deprecated** with the replacement and the removal target.
3. Where a member can warn without breaking callers, it emits `DeprecationWarning`.
4. Removal happens only in a release that names the member under **Removed**.

Package API compatibility is separate from ITAMbox server compatibility: a client release may add typed wrappers for a newer server revision without changing the guarantees of the package API, and running against a server revision outside the pin stays untested regardless of the package version.

## Contract-refresh procedure

The compact contract fixture is generated, not hand-edited:

1. Regenerate it from an authoritative ITAMbox `schema.yaml` and the server commit it was exported from:

   ```bash
   python scripts/update_openapi_contract.py --schema-path <path/to/schema.yaml> --source-sha <commit-sha>
   ```

2. Review the semantic diff of `tests/fixtures/openapi_contract.json` (resources added/removed, actions added/removed, collection filter changes) before touching any client code.
3. Update `tests/test_openapi_contract.py` to pin the new truth explicitly — the test must restate the expected source block and action inventory, not just re-read the fixture it is checking.
4. Add or adjust typed wrappers and filter tests for whatever the diff actually changed; do not speculatively add surface the schema does not define.
5. To roll back, revert the fixture (and the matching pin test) to the prior commit; the generator is deterministic for a given schema and SHA, so reverting the fixture is equivalent to reverting the regeneration.

## Determinism

Running the generator twice against the same `schema.yaml` and `--source-sha` produces byte-identical output. The generator sorts paths and actions, iterates the built-in apps in a fixed order, and serialises with a fixed indent and key order (`sort_keys=False` only preserves the order the generator itself constructed). A fixture diff therefore reflects a semantic change in the schema, not incidental formatting; if only whitespace or key order changed between two runs, the input schema changed between runs.
