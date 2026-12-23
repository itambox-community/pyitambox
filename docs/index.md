# pyitambox documentation

`pyitambox` is a synchronous Python 3.12+ client for the ITAMbox REST API.

## Compatibility

This v0.2 documentation describes ITAMbox `1.0.0-beta.6` as represented by the inspected source/OpenAPI revision:

`7b904805064cab5dbf83966439b3da2661c6a01c`

See [Compatibility](compatibility.md) for the supported server revision, supported Python versions, the Stable/Beta/deferred split, and the contract-refresh procedure.

The API is still prerelease. The client uses dynamic records and a compact contract fixture rather than generated models. Enable strict filter validation when a schema-backed query contract is desired.

## Guides

- [Compatibility](compatibility.md) — supported server revision, supported Python, Stable vs. Beta vs. deferred, contract-refresh procedure.
- [Usage and configuration](usage.md) — installation, public imports, authentication, tenant boundaries, sessions, timeouts, choices, and actions.
- [Pagination and counts](pagination.md) — lazy iteration, keyset/offset selection, query controls, and capped counts.
- [Writes and ETags](writes-and-etags.md) — detail writes, list-origin records, preconditions, bulk operations, and lifecycle mutations.
- [Security analysis and alert handling](security.md) — CodeQL analysis, gate output, triage procedure, and accepted results.

## Safety boundaries

Use a read-only token for discovery and reporting. Use a separate least-privileged write token only for required mutations. No guide contains a real credential, and no documentation test contacts an ITAMbox server.

GraphQL, SCIM, async transport, generated schema-model bulk, retries, plugin discovery, PyPI publication, release automation, GitHub Releases, and persistent demo writes are outside v0.1.
