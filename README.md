# pyitambox

`pyitambox` is a synchronous Python 3.12+ REST client for ITAMbox.

This project is v0.2, private, and **not published on PyPI**. It targets ITAMbox `1.0.0-beta.6` and the inspected API/OpenAPI source revision `7b904805064cab5dbf83966439b3da2661c6a01c`. The client is intentionally dynamic: records follow the API response instead of shipping generated schema models. See [docs/compatibility.md](docs/compatibility.md) for the full support statement, including what is Stable vs. Beta in this client.

## Installation

The only supported installation path today is a reviewed commit from the private Git repository — there is no PyPI release. Install it through the repository access method already configured for your environment, for example SSH:

```bash
python -m pip install "git+ssh://git@github.com/itambox-community/pyitambox.git@<reviewed-commit>"
```

Pin `<reviewed-commit>` to a specific commit SHA or tag, not a branch name, so the installed client's contract pin matches a known state. Do not put an access token in a shell history, URL, README, issue, or source file. Use your normal private-Git credential and SSH-key controls.

## Public factory and client construction

```python smoke
from pyitambox import api

client = api(
    "https://itam.example.test",
    token="opaque-token",
    timeout=15,
    pagination="keyset",
)
assert client.base_url == "https://itam.example.test/api/"
```

The public `api()` factory and `Api` class normalize the base URL to the ITAMbox `/api/` segment. Built-in applications are available as attributes, and unknown application or endpoint names can be requested dynamically:

```python
from pyitambox import Api

client = Api("https://itam.example.test", token="opaque-token")
assets = client.assets.assets
custom_endpoint = client.app("some-app").endpoint("some-resource")
```

The construction examples above do not contact a server. Requests happen when a status/auth/OpenAPI helper or a record query is used.

`pyitambox.Record` and `pyitambox.RecordSet` are the actual runtime record and lazy-collection classes. Values returned by `.get()`, `.filter()`, `.all()`, and `.create()` use those public types.

Base URLs may contain deployment subpaths, including paths that contain an earlier `/api/` segment. Query strings and fragments are rejected because they would make helper and resource URLs ambiguous.

## Authentication and tenant boundaries

The client sends the token using the exact header form expected by ITAMbox:

```text
Authorization: Token opaque-token
```

Use a token supplied by your secret-management or process environment, never a literal production credential:

```python
import os

from pyitambox import api

client = api(
    "https://itam.example.test",
    token=os.environ["ITAMBOX_TOKEN"],
)
```

Tenant binding is an authorization concern of ITAMbox and the token. `pyitambox` does not invent a tenant header or silently switch tenants. Bind a service account/token to exactly the tenant and permissions it needs. Prefer read-only tokens for reporting and discovery; use a separate write-enabled token only for workflows that need create, update, delete, or lifecycle actions. Keep service accounts least-privileged and rotate their credentials through the environment's secret-management process.

## What is covered

- lazy `.all()` and `.filter()` record sets;
- keyset pagination following the server's `next` link;
- explicit one-page offset queries;
- `.get()`, `.count()`, and `OPTIONS`-based `.choices()`;
- capped-count handling via `CountCappedError`;
- change tracking, ETag-safe detail writes, and bulk mutations;
- schema-defined lifecycle actions such as asset check-in/check-out, webhook redelivery, purchase-order transitions, subscription transitions, asset-disposal cancellation, asset-type category-defaults/composition/specification actions (including the nested `specification-history/cleanup` paths), category default-fieldsets, and custom-field-choice(-set) deprecate/choices/reorder; collection-level actions without a record ID go through `Endpoint.action()`;
- optional strict filter validation against the exact collection GET operation in the OpenAPI document, including the `specification` and `supplier`/`is_active` filters added in `1.0.0-beta.6`.

Nested JSON objects are preserved recursively. A nested object is exposed with attribute-style reads only when it carries an explicit detail `url`; such a nested representation is read-only and cannot save, delete, or invoke an action. Arbitrary mappings, including objects with integer `id` and `name` fields, remain mappings. Changes inside nested data are included in the parent record's `.updates()` result.

Collection and bulk-list response ETags are not detail ETags and are never copied to member records. List-origin records and mappings without a usable ETag acquire the matching detail ETag before a mutation. Bulk delete also accepts scalar IDs such as `endpoint.delete([1, 2])`; each ID is resolved with a detail GET before the single collection DELETE. A missing detail ETag stops the mutation.

Transport exceptions expose only the HTTP method, sanitized URL, exception type, and a generic reason. They never include the token, `Authorization` or `Cookie` headers, raw header mappings, or a prepared-request representation.

See the focused guides:

- [Compatibility](docs/compatibility.md)
- [Usage and configuration](docs/usage.md)
- [Pagination and counts](docs/pagination.md)
- [Writes and ETags](docs/writes-and-etags.md)
- [Security analysis and alert handling](docs/security.md)
- [Documentation index](docs/index.md)

## Compatibility and provenance

Compatibility is intentionally limited to ITAMbox `1.0.0-beta.6` and the inspected source/OpenAPI revision `7b904805064cab5dbf83966439b3da2661c6a01c`. Strict filter validation uses a compact deterministic contract fixture generated from that source revision; normal tests do not fetch the full schema. Package API compatibility (this client's public surface) and ITAMbox server compatibility (the server revision it talks to) are tracked separately — see [docs/compatibility.md](docs/compatibility.md).

The layering selectively adapts the proven pynetbox architecture rather than copying a repository. Apache-2.0 licensing and the derived-code attribution are recorded in `LICENSE` and `NOTICE`.

## Security boundaries

- **Token handling**: the token is sent only as `Authorization: Token <token>`; `Api.__repr__` and all public exceptions redact the token, `Authorization`, and `Cookie` headers, and never expose a raw header mapping or prepared-request text.
- **No retries**: the client makes exactly one attempt per request. It does not retry on timeouts, 5xx responses, or transient network failures — build retry policy at a higher boundary if your workflow needs one.
- **Transport error mapping**: network/timeout failures before a response is received become `TransportError`, exposing only the HTTP method, a sanitized URL, the exception type name, and a generic reason — never exception internals that might carry header or credential material.

## v0.2 non-goals

This release does not include GraphQL, SCIM, asynchronous transport, generated schema-model bulk, retries, plugin discovery, PyPI publication, release automation, GitHub Releases, or live writes against a persistent demo environment.
