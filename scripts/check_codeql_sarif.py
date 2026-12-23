#!/usr/bin/env python3
"""Fail a CodeQL job when its SARIF output contains actionable findings."""

from __future__ import annotations

import json
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

ACTIONABLE_LEVELS = frozenset({"error", "warning"})


def _sarif_files(target: Path) -> list[Path]:
    if target.is_file():
        return [target]
    return sorted(target.rglob("*.sarif"))


def _iter_results(documents: Iterable[dict[str, Any]]) -> Iterable[dict[str, Any]]:
    for document in documents:
        for run in document.get("runs", []):
            yield from run.get("results", [])


def _result_level(result: dict[str, Any]) -> str:
    level = result.get("level")
    if isinstance(level, str):
        return level.lower()
    # SARIF defaults a missing level to the rule's default configuration, which is
    # treated as warning here so an incomplete result can never pass the gate.
    return "warning"


def _is_accepted(result: dict[str, Any]) -> bool:
    suppressions = result.get("suppressions", [])
    return any(
        isinstance(suppression, dict) and suppression.get("status") == "accepted"
        for suppression in suppressions
    )


def _describe(result: dict[str, Any]) -> str:
    rule_id = result.get("ruleId", "<unknown rule>")
    locations = result.get("locations") or []
    if not locations:
        return f"{rule_id} (no location)"
    physical = locations[0].get("physicalLocation", {})
    uri = physical.get("artifactLocation", {}).get("uri", "<unknown file>")
    line = physical.get("region", {}).get("startLine", "?")
    return f"{rule_id} at {uri}:{line}"


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        print("usage: check_codeql_sarif.py <sarif-file-or-directory>", file=sys.stderr)
        return 2

    target = Path(args[0])
    files = _sarif_files(target)
    if not files:
        print(f"no SARIF files found under {target}", file=sys.stderr)
        return 2

    documents = [json.loads(path.read_text(encoding="utf-8")) for path in files]
    results = list(_iter_results(documents))
    accepted = [result for result in results if _is_accepted(result)]
    actionable = [
        result
        for result in results
        if not _is_accepted(result) and _result_level(result) in ACTIONABLE_LEVELS
    ]

    for result in actionable:
        print(f"actionable CodeQL finding: {_describe(result)}")

    if actionable:
        print(
            f"CodeQL gate failed: {len(actionable)} actionable finding(s), "
            f"{len(accepted)} accepted, {len(results)} total"
        )
        return 1

    print(
        f"CodeQL gate passed: no actionable findings "
        f"({len(accepted)} accepted, {len(results)} total)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
