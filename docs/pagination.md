# Pagination and counts

Queries are lazy: building `.all()` or `.filter()` does not contact the server. The first iteration performs the collection request.

## Keyset pagination

Keyset pagination is the default:

```python
client = api("https://itambox.example.com", token="opaque-token", pagination="keyset")
for asset in client.assets.assets.filter(status="active"):
    print(asset.id)
```

The client follows the server-provided `next` URL, whether it is relative or absolute, and preserves the query contract supplied by the server. It does not invent a page-number loop. The initial keyset request uses the server's accepted `start` control and subsequent requests follow `next` exactly. Every target must stay within the configured origin and API base path; URL userinfo is rejected before transport, and explicit default ports are normalized when comparing origins.

A `RecordSet` is single-pass and buffers records as it iterates. It can be converted to a list when repeated access is needed.

## Explicit offset pages

Select offset mode when a caller needs an explicit one-page offset request:

```python
client = api("https://itambox.example.com", token="opaque-token", pagination="offset")
page = client.assets.assets.all(offset=100, limit=50)
assets = list(page)
```

An explicit `offset` is one page; the client does not automatically walk later offsets. `start` and `offset` are mutually exclusive and are rejected before a request is sent.

Pagination controls with value `None` are ignored. For example, `all(offset=None)` remains keyset mode and sends the default `start=0`; only a non-`None` `offset` selects the explicit one-page mode.

The supported pagination controls are `limit`, `offset`, and `start`; strict-filter mode also checks them against the selected collection GET operation. Free-form `q` is available through `.filter("search text")`. The 1.3.0 schema does not define `brief`, `fields`, or `omit`, so the client rejects those controls before network I/O in both strict and non-strict modes.

## Counts and capped counts

```python
exact = client.assets.assets.count(status="active")
```

If ITAMbox returns an exact integer count, `.count()` returns it. If the server reports a capped lower bound, `.count()` raises `CountCappedError`; inspect its `lower_bound` instead of treating the bound as exact:

```python
from pyitambox import CountCappedError

try:
    total = client.assets.assets.count()
except CountCappedError as exc:
    print(f"At least {exc.lower_bound} records exist")
```

`len(record_set)` is deliberately different: it fully drains the lazy set and returns the number of records actually iterated. This avoids claiming an exact server count when only a capped lower bound was available.

## Detail lookup

`endpoint.get(identifier)` performs one detail request and captures the response ETag. `endpoint.get(**filters)` resolves a unique filtered record and raises if multiple records match. A missing detail record returns `None` for a `404`.

## Compatibility

The pagination and count behavior is tied to the `v0.3.0rc1` release candidate, ITAMbox `1.3.0`, and source/OpenAPI SHA `21ce9213fc4d6277c4d84c13ee1470ac9fc178c2`. See [Compatibility](compatibility.md) for the full support statement. The contract can evolve; strict validation is the opt-in guard against accepting unsupported query parameters.
