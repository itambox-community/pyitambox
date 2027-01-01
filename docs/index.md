# pyitambox documentation

`pyitambox` is a synchronous Python 3.12+ client for the ITAMbox REST API.

## Compatibility

This `1.0.0rc4` documentation describes the client release candidate `v1.0.0rc4`, whose annotated tag and prerelease GitHub Release are created by the guarded release process from the reviewed commit, and targets exactly ITAMbox `1.4.0` at source/OpenAPI revision:

`945b87eaa44f5cde5585b44d2a3c7c86107c6c68`

See [Compatibility](compatibility.md) for the supported server revision, supported Python versions, supported/conditional/deferred surfaces, and the contract-refresh procedure.

The API is still prerelease. The client uses dynamic records and a compact contract fixture rather than generated models. Enable strict filter validation when a schema-backed query contract is desired.

## Guides

- [Compatibility](compatibility.md) — supported server revision, supported Python, supported/conditional/deferred surfaces, contract-refresh procedure.
- [Usage and configuration](usage.md) — installation, public imports, authentication, tenant boundaries, sessions, timeouts, choices, and actions.
- [Pagination and counts](pagination.md) — lazy iteration, keyset/offset selection, query controls, and capped counts.
- [Writes and ETags](writes-and-etags.md) — detail writes, list-origin records, preconditions, bulk operations, and lifecycle mutations.
- [Security analysis and alert handling](security.md) — CodeQL analysis, gate output, triage procedure, and accepted results.
- [Guarded release preparation](releasing.md) — metadata authority, manual workflow inputs, reproducible builds, SBOM and provenance evidence, artifact checksums, clean-consumer verification, permissions, and rollback.
- [PyPI Trusted Publishing rehearsal and publication](publishing.md) — trusted publisher mapping, environment approval, rehearsal boundary, and separate PyPI versus source rollback.

## Safety boundaries

Use a read-only token for discovery and reporting. Use a separate least-privileged write token only for required mutations. No guide contains a real credential, and no documentation test contacts an ITAMbox server.

GraphQL, SCIM, async transport, generated schema-model bulk, retries, plugin discovery, signature-provider configuration, and persistent demo writes are outside v1.0. Release candidates are prepared only through the manual guarded workflow in [Releasing](releasing.md); PyPI publication is prepared in [Publishing](publishing.md) behind explicit approval and Trusted Publishing, and automatic publication from branch pushes is not supported.
