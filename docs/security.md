# Security analysis and alert handling

This repository runs repository-native security gates in GitHub Actions. Each gate runs on the pull request head commit and fails the run on its own error; nothing depends on a local checkout or a long-lived credential.

## CodeQL analysis (Python and GitHub Actions)

`.github/workflows/codeql.yml` analyses the client (`python`) and the workflow files (`actions`) on every pull request, on pushes to `main`, and on a weekly schedule. The workflow grants `contents: read` at the top level and adds `actions: read` to the analysis job, which the CodeQL action needs to look up the workflow run; no step holds a write permission. It runs `github/codeql-action/init` and `github/codeql-action/analyze` with `upload: never`:

- Code scanning, the GitHub alerting surface, requires GitHub Advanced Security. The `itambox-community` organization is on the Free plan and this repository is private, so code scanning is not available.
- The workflow therefore keeps the SARIF results as workflow artifacts (`codeql-sarif-python` and `codeql-sarif-actions`, retained for 30 days) and gates the job with `scripts/check_codeql_sarif.py`.
- The gate fails the job when the SARIF contains a result with level `error` or `warning` and no accepted suppression; a result without a level counts as `warning`. It prints one `ruleId at file:line` line per actionable finding and never prints code snippets, secrets, or raw SARIF.

When code scanning becomes available, either through GitHub Advanced Security for the repository or by making the repository public, switch the `analyze` step to `upload: always`, add `security-events: write` to the workflow permissions, and drop the artifact and gate steps. The query set and the analysis scope stay unchanged.

### Triage procedure for a CodeQL result

1. Open the failing job and read the gate output. Each line names the rule and the location, for example `py/clear-text-logging-sensitive-data at src/pyitambox/core/endpoint.py:42`.
2. Download the `codeql-sarif-*` artifact from the same workflow run only when the location line is not enough; the artifact is the full result record.
3. Fix the finding in the pull request. When the query is a false positive or the risk is accepted, suppress it at the smallest possible scope and record it in the table below.
4. Record every accepted result with the rule, the location, the reason, the owner, and the review date. Re-review an accepted result whenever the file it points to changes.

### Accepted results

| Rule | Location | Justification | Owner | Reviewed |
|---|---|---|---|---|
| _none_ | | | | |

Workflow-level exclusions (`paths-ignore`, query filters in a CodeQL configuration file, or changes to the executed query suite) require an entry in this table explaining why the narrower scope is correct. Blanket suppressions are not accepted.
