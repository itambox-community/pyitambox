# pyitambox

`pyitambox` is a synchronous Python 3.12+ REST client for ITAMbox.

This project is v0.1, private, and unpublished. It targets ITAMbox `1.0.0-beta.1` and the inspected API/OpenAPI source revision `3472438926276c3dc580f2d7559a7bdeefb7a01c`. The client is intentionally dynamic: records follow the API response instead of shipping generated schema models.

## Installation from the private Git repository

The package is not on PyPI. Install a reviewed commit through the repository access method already configured for your environment, for example SSH:

```bash
python -m pip install "git+ssh://git@github.com/itambox/pyitambox.git@<reviewed-commit>"
```

Do not put an access token in a shell history, URL, README, issue, or source file. Use your normal private-Git credential and SSH-key controls.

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
- schema-defined lifecycle actions such as asset check-in/check-out, webhook redelivery, purchase-order transitions, and subscription transitions;
- optional strict filter validation against the exact collection GET operation in the OpenAPI document.

Nested JSON objects are preserved recursively. A nested object is exposed with attribute-style reads only when it carries an explicit detail `url`; such a nested representation is read-only and cannot save, delete, or invoke an action. Arbitrary mappings, including objects with integer `id` and `name` fields, remain mappings. Changes inside nested data are included in the parent record's `.updates()` result.

Collection and bulk-list response ETags are not detail ETags and are never copied to member records. List-origin records and mappings without a usable ETag acquire the matching detail ETag before a mutation. Bulk delete also accepts scalar IDs such as `endpoint.delete([1, 2])`; each ID is resolved with a detail GET before the single collection DELETE. A missing detail ETag stops the mutation.

Transport exceptions expose only the HTTP method, sanitized URL, exception type, and a generic reason. They never include the token, `Authorization` or `Cookie` headers, raw header mappings, or a prepared-request representation.

See the focused guides:

- [Usage and configuration](docs/usage.md)
- [Pagination and counts](docs/pagination.md)
- [Writes and ETags](docs/writes-and-etags.md)
- [Documentation index](docs/index.md)

## Compatibility and provenance

Compatibility is intentionally limited to ITAMbox `1.0.0-beta.1` and the inspected source/OpenAPI revision `3472438926276c3dc580f2d7559a7bdeefb7a01c`. Strict filter validation uses a compact deterministic contract fixture generated from that source revision; normal tests do not fetch the full schema.

The layering selectively adapts the proven pynetbox architecture rather than copying a repository. Apache-2.0 licensing and the derived-code attribution are recorded in `LICENSE` and `NOTICE`.

## v0.1 non-goals

The first release does not include GraphQL, SCIM, asynchronous transport, generated schema-model bulk, retries, plugin discovery, PyPI publication, release automation, GitHub Releases, or live writes against a persistent demo environment.
