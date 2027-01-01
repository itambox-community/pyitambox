# Usage and configuration

## Install from Git

The package is not published on PyPI. Install a reviewed commit (or, once the guarded release has run, the `v1.0.0rc4` release tag) from `itambox-community/pyitambox`:

```bash
python -m pip install "git+ssh://git@github.com/itambox-community/pyitambox.git@<reviewed-commit>"
```

Do not embed credentials in VCS URLs or commit them. Use your configured Git credential helper or SSH key for repository access.

## Public imports and URL normalization

```python
from pyitambox import Api, api

client = api("https://itambox.example.com", token="opaque-token")
assert client.base_url == "https://itambox.example.com/api/"

same_client_shape = Api("https://itambox.example.com/api/")
```

The factory accepts `url`, an optional token, and keyword options for `session`, `timeout`, `pagination`, and `strict_filters`. A URL that already ends in `/api/` is not given a second API segment. URL subpaths are preserved, including subpaths that contain an earlier `/api/` segment. Query strings, fragments, and URL userinfo are rejected rather than concatenated into API request URLs. Request targets must remain within the configured API base path; encoded or literal path separators that could change resource routing are rejected before transport.

`pyitambox.Record` and `pyitambox.RecordSet` are the runtime classes used by returned detail records, created records, and lazy collections:

```python
from pyitambox import Record, RecordSet, api

client = api("https://itambox.example.com")
records = client.assets.assets.all()
assert isinstance(records, RecordSet)
```

The examples in this guide use a reserved `example.com` host and do not contact a server; requests happen only when a query, status, auth, or OpenAPI helper is invoked.

## Authentication, tenant binding, and least privilege

When a token is present, every appropriate request includes:

```text
Authorization: Token opaque-token
```

Use a process-provided value in real code:

```python
import os

from pyitambox import api

client = api("https://itambox.example.com", token=os.environ["ITAMBOX_TOKEN"])
```

The token is the tenant and permission boundary enforced by ITAMbox. The client does not add a made-up tenant header or select a tenant implicitly. Create separate service accounts where possible:

- read-only token for status, schema discovery, reports, and read queries;
- write-enabled token only for the specific create/update/delete or lifecycle workflow;
- least privilege, rotation, and audit controls handled by the deployment's secret-management process.

`Api.__repr__` and public request exceptions deliberately avoid exposing credentials or transport header material. Transport failures retain only the method, sanitized URL, exception type, and a generic reason; they do not include the token, `Authorization`/`Cookie` headers, raw header mappings, or a prepared request. URL sanitization removes userinfo and fragments and redacts sensitive query values, including for malformed URLs that cannot be parsed normally.

Nested JSON mappings are preserved recursively. A nested object with an explicit detail `url` supports attribute-style reads, but it is a read-only representation and has no `save()`, `delete()`, or `action()` transport. A mapping without that resource signal remains ordinary mapping data, even when it contains `id`, `name`, or `label` keys. Mutating nested data is reflected by the parent record's `.updates()`.

## Sessions and timeouts

Pass a configured `requests.Session` when connection pooling, proxies, or organization-specific transport configuration is needed. The default timeout is 30 seconds; set a positive per-client value explicitly:

```python
import requests

from pyitambox import api

session = requests.Session()
client = api(
    "https://itambox.example.com",
    token="opaque-token",
    session=session,
    timeout=10,
)
```

The client is synchronous. It does not implement retries, automatic redirects, or asynchronous transport; callers should make retry and redirect policy explicit at a higher boundary if they need them. Redirect responses are returned as HTTP errors rather than followed to an unvalidated target.

## Applications, endpoints, choices, and strict filters

Built-in applications are available as attributes, for example `client.assets.assets` and `client.subscriptions.subscriptions`. Dynamic access is available through `client.app(name)` or an application attribute for endpoints not known in advance.

Collection `OPTIONS` metadata can advertise field choices. `.choices()` sends one `OPTIONS` request, extracts the actual DRF `actions.POST` choices shape (falling back to `actions.PUT`), and caches the result:

```python
choices = client.assets.assets.choices()
# {"status": [{"value": "active", "display_name": "Active"}, ...]}
```

Strict filter validation is opt-in because it may fetch the authenticated OpenAPI document on the first query:

```python
client = api(
    "https://itambox.example.com",
    token="opaque-token",
    strict_filters=True,
)
records = client.assets.assets.filter(status="active", limit=50)
```

The validator uses the exact collection `GET` operation, combines path-level and operation-level query parameters, and resolves local parameter `$ref`s. Unknown names fail before the collection request. The compact fixture and update script are pinned to ITAMbox `1.4.0` source/OpenAPI revision `945b87eaa44f5cde5585b44d2a3c7c86107c6c68`. The schema does not define `brief`, `fields`, or `omit`; the client rejects those controls before network I/O rather than implying projection support.

## Lifecycle actions

The generic detail primitive accepts an action name, HTTP verb, payload, and optional ETag. Typed wrappers cover the published action paths:

```python
asset = client.assets.assets.get(7)
result = asset.checkout(holder_id=9)
subscription = client.subscriptions.subscriptions.get(11)
subscription.set_status(status="suspended")

disposal = client.assets.asset_disposals.get(20)
disposal.cancel(reason="logged in error", etag=True)

asset_type = client.assets.asset_types.get(30)
asset_type.apply_category_defaults(category=5)
asset_type.composition(components=[{"asset_type": 7, "quantity": 2}])

category = client.assets.categories.get(40)
fieldsets = category.default_fieldsets()
category.replace_default_fieldsets(fieldsets=[1, 2, 3])

choice_set = client.extras.custom_field_choice_sets.get(50)
choice_set.choices(value="red", label="Red")
choice_set.reorder(order=[3, 1, 2])

asset.specification_history_cleanup(older_than_days=90)
asset_type.specification_history_cleanup_preview(older_than_days=90)

# Collection-level actions have no record ID and use the endpoint primitive.
created = client.assets.asset_types.action("create-preview", data={"category": 5})

# ITAMbox 1.4.0 discovery upsert; send dry_run in the request body.
preview = client.assets.discovery.action(
    "upsert",
    data={"source": "mdm-example", "dry_run": True, "items": [{"external_id": "ext-1"}]},
)
```

The client preserves response shape: an object with an ID becomes a `Record`, an object without an ID remains a mapping, a list remains a list, plain text remains text, and `204 No Content` becomes `None`. A successful action response ETag is captured even for `204`. `set_status()` avoids colliding with the normal subscription `status` field while invoking the schema action named `status` with `PATCH`. Similarly, `Categories.default_fieldsets()` (GET) and `Categories.replace_default_fieldsets()` (PUT) both call the one schema action path `default-fieldsets`; they are named differently because the schema reuses that path for two methods. Nested action paths such as `specification-history/cleanup` are passed through unchanged after every segment is validated as a literal path segment; `Endpoint.action()` covers the collection-level actions that have no record ID. Discovery upsert responses have no top-level `id` and therefore return as mappings; a `409` response raises `ConflictError` with the structured conflict body in `.data`. Webhook endpoint records and writes pass `payload_profile` and `payload_format` through as ordinary fields; the client does not validate enum membership or render Slack Block Kit / Teams Adaptive Cards payloads.

## Error types

HTTP failures are represented by typed public exceptions. `401` maps to `AuthenticationError`, `403` to `AuthorizationError`, validation failures to `ValidationError`, conflicts to `ConflictError`, stale ETags to `PreconditionFailedError`, and a missing required precondition to `PreconditionRequiredError`. Public transport and HTTP errors never expose credentials, authorization/cookie headers, raw header mappings, or prepared-request text.

## Compatibility

This guide targets the `v1.0.0rc4` release candidate and exactly ITAMbox `1.4.0` at source/OpenAPI SHA `945b87eaa44f5cde5585b44d2a3c7c86107c6c68`. See [Compatibility](compatibility.md) for the full support statement and immutable client release identity. It is not a promise of compatibility with other API revisions.
