# Security analysis and alert handling

This repository runs repository-native security gates in GitHub Actions. Each gate runs on the pull request head commit and fails the run on its own error; nothing depends on a local checkout or a long-lived credential.

## CodeQL analysis (Python and GitHub Actions)

`.github/workflows/codeql.yml` analyses the client (`python`) and the workflow files (`actions`) on every pull request, on pushes to `main`, and on a weekly schedule. The workflow grants `contents: read` at the top level and adds `actions: read` to the analysis job, which the CodeQL action needs to look up the workflow run; no step holds a write permission. It runs `github/codeql-action/init` and `github/codeql-action/analyze` with `upload: never`:

- The workflow deliberately keeps the SARIF results as workflow artifacts (`codeql-sarif-python` and `codeql-sarif-actions`, retained for 30 days) and gates the job with `scripts/check_codeql_sarif.py`, so every run is evaluated by the repository's fail-closed gate without granting a write permission.
- The gate fails the job when the SARIF contains a result with level `error` or `warning` and no accepted suppression; a result without a level counts as `warning`. It prints one `ruleId at file:line` line per actionable finding and never prints code snippets, secrets, or raw SARIF.

Code scanning is available for public repositories, but this workflow does not upload SARIF to the GitHub code-scanning surface. To enable that surface as well, switch the `analyze` step to `upload: always`, add `security-events: write` to the workflow permissions, and drop the artifact and gate steps. The query set and the analysis scope stay unchanged.

### Triage procedure for a CodeQL result

1. Open the failing job and read the gate output. Each line names the rule and the location, for example `py/clear-text-logging-sensitive-data at src/pyitambox/core/endpoint.py:42`.
2. Download the `codeql-sarif-*` artifact from the same workflow run only when the location line is not enough; the artifact is the full result record.
3. Fix the finding in the pull request. When the query is a false positive or the risk is accepted, suppress it at the smallest possible scope and record it in the table below.
4. Record every accepted result with the rule, the location, the reason, the owner, and the review date. Re-review an accepted result whenever the file it points to changes.

### Accepted results

| Rule | Location | Justification | Owner | Reviewed |
|---|---|---|---|---|
| generic-api-key | `.gitleaks.toml` | Public current ITAMbox contract commit `945b87eaa44f5cde5585b44d2a3c7c86107c6c68`, not a credential | René Rettig | 2027-01-01 |
| generic-api-key | `.gitleaks.toml` | Public historical ITAMbox contract commit `21ce9213fc4d6277c4d84c13ee1470ac9fc178c2`, retained for changelog and compatibility history | René Rettig | 2027-01-01 |
| generic-api-key | `.gitleaks.toml` | Public historical ITAMbox contract commit `7b904805064cab5dbf83966439b3da2661c6a01c`, retained for changelog evidence | René Rettig | 2026-12-24 |

Workflow-level exclusions (`paths-ignore`, query filters in a CodeQL configuration file, or changes to the executed query suite) require an entry in this table explaining why the narrower scope is correct. Blanket suppressions are not accepted.

## Dependency scanning

- `.github/dependabot.yml` configures weekly Dependabot updates for the `uv` ecosystem, which updates `pyproject.toml` and `uv.lock` together so `uv sync --locked` keeps working, and for `github-actions`. Dependabot alerts and security updates are enabled for the repository.
- The `dependencies` job in `.github/workflows/ci.yml` exports the locked dependency set (`uv export --frozen --all-groups --no-hashes --no-emit-project`) and runs `pip-audit` 2.10.1 against it with `--strict`. A known vulnerability, an unresolved requirement, or an audit error fails the job.
- The gate has no ignore list. Remediation is `uv lock --upgrade-package <name>` followed by the full suite; an advisory that cannot be fixed that way needs a row in the accepted-results table above with the advisory ID, the affected package, the owner, and a review date.

## Secret scanning

- The `secrets` job in `.github/workflows/ci.yml` installs gitleaks 8.30.1 from its GitHub release, verifies the archive against the release checksum file before extracting it, and runs `gitleaks detect --no-git --source . --config .gitleaks.toml --redact --exit-code 1`.
- Before the repository scan, the job plants a synthetic AWS access key in a temporary directory outside the checkout, asserts that gitleaks rejects it (exit code 1), and asserts that the redacted output does not contain the key. A gate that stops failing or starts echoing the secret fails the job.
- `.gitleaks.toml` extends the default rule set and allowlists only three public ITAMbox contract revision SHAs: current `945b87eaa44f5cde5585b44d2a3c7c86107c6c68` and historical `21ce9213fc4d6277c4d84c13ee1470ac9fc178c2` and `7b904805064cab5dbf83966439b3da2661c6a01c`. The generic API-key rule mistakes these public commit identifiers for credentials. The historical values remain only to keep prior changelog and compatibility evidence intact. Any further allowlist entry needs a row in the accepted-results table above with a justification and a review date.

## Trust boundaries

- No gate stores a long-lived credential. The CodeQL action uses the workflow token with read-only permissions, gitleaks is pinned to a release whose archive checksum is verified inside the job, and pip-audit only reads the exported requirement set.
- Outbound network access from the scan jobs goes to the GitHub release download, the OSV advisory data used by pip-audit, and PyPI metadata for the installed packages.
- None of the scan jobs writes to the repository or to a deployed ITAMbox instance.
