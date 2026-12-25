# Writes and ETags

ITAMbox uses ETags as a mutation precondition. `pyitambox` sends `If-Match` only for the operations that explicitly require it; it never guesses a stale value.

## Detail record save

A detail record returned by `.get(identifier)` carries its response ETag. `save()` sends only fields changed since construction:

```python
asset = client.assets.assets.get(7)
asset.name = "Loaner Laptop"
asset.save()
```

A successful response refreshes the record's values and current ETag. A record with no changes returns `False` and sends no request. A list-origin record has no detail ETag; when it has local changes, `save()` fetches the detail first, keeps those local changes, then PATCHes them with the fetched ETag. If that acquisition response has no ETag, the client raises `PreconditionRequiredError` before attempting the PATCH.

## Delete

```python
asset = client.assets.assets.get(7)
asset.delete()
```

`delete()` uses the current ETag and accepts the server's successful `200`, `202`, or `204` response. A list-origin record acquires a detail ETag first. If no usable ETag can be obtained, it raises `PreconditionRequiredError` before the DELETE.

A stale `If-Match` is surfaced as `PreconditionFailedError`. The exception exposes the server-provided current ETag through `current_etag`/`etag` when available. A server response requiring a precondition is represented by `PreconditionRequiredError`.

## Create and bulk operations

Create one record with fields or pass a list payload for the server's bulk create contract:

```python
created = client.assets.assets.create(name="Laptop", serial="example-001")
created_many = client.assets.assets.create(
    [
        {"name": "Dock", "serial": "example-002"},
        {"name": "Monitor", "serial": "example-003"},
    ]
)
```

Bulk update accepts records or mappings with IDs. Bulk delete accepts records, mappings, or scalar IDs:

```python
first = client.assets.assets.get(7)
second = client.assets.assets.get(8)
first.name = "Updated one"
second.name = "Updated two"
client.assets.assets.update([first, second])
client.assets.assets.delete([first, second])
client.assets.assets.delete([7, 8])
```

The ITAMbox bulk contract uses one `If-Match` header containing all required item ETags for each bulk request. Supplied valid ETags use a fast path without a detail GET. List-origin records, mappings without an ETag, and scalar delete IDs first acquire their matching detail ETags; if any detail response lacks a usable ETag, the collection mutation is not sent. `RecordSet.update()` and `RecordSet.delete()` operate on records already buffered in that set and acquire detail ETags as needed.

An ETag on a collection or bulk-list response is not a detail ETag and is never copied to each returned member. Only an explicitly supplied per-item ETag or a matching detail response can authorize a member mutation.

## Lifecycle actions

The generic primitive is available on every detail record:

```python
result = asset.action(
    "checkout",
    method="POST",
    data={"holder_id": 9},
    etag=True,
)
```

`etag=True` uses the record's current ETag; an explicit non-empty ETag string can be supplied instead. Omitting `etag` sends no `If-Match`. Typed wrappers cover the schema-defined actions for assets, webhooks, purchase orders, and subscriptions. The subscription status action is exposed as `set_status(...)` to preserve the ordinary `status` field while still calling the schema action `status` with `PATCH`.

Action return values follow the actual response: records and record lists are mapped when IDs are present, plain mappings and text are preserved, and `204` returns `None` while still refreshing the record ETag when the response supplies one.

Beta.6 added typed wrappers for `AssetDisposals.cancel`, the `AssetTypes` composition/category-default/specification actions, `Categories.default_fieldsets`/`replace_default_fieldsets`, and `CustomFieldChoiceSets`/`CustomFieldChoices` actions (`choices`, `deprecate`, `reorder`). They use the same `invoke_action` primitive and the same ETag/response-shape rules as the earlier lifecycle wrappers.

## Read-only resources

`compliance.custody-receipts` is read-only in the pinned ITAMbox 1.3.0 contract. Collection/detail GET remains available, but all seven former collection/detail write operations raise `ReadOnlyResourceError` before transport. High-level save, delete, bulk, and action helpers fail before ETag acquisition; generic and low-level requests are stopped by the transport guard as well. Other resources retain the ETag behavior above.

## Token boundaries and safety

Use a write-enabled token only for a workflow that needs mutation. Keep tokens tenant-bound and least-privileged. No write guide contains a real credential, and the test suite uses response mocks rather than a persistent ITAMbox environment.

## Compatibility and non-goals

These semantics target the `v0.3.0rc2` release candidate, ITAMbox `1.3.0`, and source/OpenAPI SHA `21ce9213fc4d6277c4d84c13ee1470ac9fc178c2`. See [Compatibility](compatibility.md) for the full support statement. GraphQL, SCIM, async transport, generated schema-model bulk, retries, plugin discovery, signature-provider configuration, automatic release publication, and live demo writes remain deferred; PyPI publication is prepared behind explicit approval in [Publishing](publishing.md) and has not occurred.
