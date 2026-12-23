from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "codeql.yml"
GATE_SCRIPT = ROOT / "scripts" / "check_codeql_sarif.py"

CODEQL_ACTIONS = {
    "actions/checkout@v7",
    "actions/upload-artifact@v7",
    "github/codeql-action/analyze@v4",
    "github/codeql-action/init@v4",
}


def _workflow() -> dict[str, Any]:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def _gate() -> Any:
    spec = importlib.util.spec_from_file_location("check_codeql_sarif", GATE_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _sarif(*results: dict[str, Any]) -> dict[str, Any]:
    return {
        "version": "2.1.0",
        "runs": [{"tool": {"driver": {"name": "CodeQL"}}, "results": list(results)}],
    }


def _result(level: str | None = "error", **extra: Any) -> dict[str, Any]:
    result: dict[str, Any] = {
        "ruleId": "py/test-rule",
        "message": {"text": "finding"},
        "locations": [
            {
                "physicalLocation": {
                    "artifactLocation": {"uri": "src/pyitambox/api.py"},
                    "region": {"startLine": 12},
                }
            }
        ],
    }
    if level is not None:
        result["level"] = level
    result.update(extra)
    return result


def _write_sarif(directory: Path, document: dict[str, Any], name: str = "python.sarif") -> Path:
    path = directory / name
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def test_codeql_workflow_analyses_python_and_actions() -> None:
    workflow = _workflow()

    assert workflow["name"] == "CodeQL"
    assert set(workflow["on"]) == {"push", "pull_request", "schedule", "workflow_dispatch"}

    job = workflow["jobs"]["analyze"]
    assert job["strategy"]["matrix"]["language"] == ["python", "actions"]
    steps = {step["uses"]: step for step in job["steps"] if "uses" in step}
    assert set(steps) == CODEQL_ACTIONS

    init = steps["github/codeql-action/init@v4"]
    assert init["with"] == {"languages": "${{ matrix.language }}", "build-mode": "none"}

    analyze = steps["github/codeql-action/analyze@v4"]
    assert analyze["id"] == "analyze"
    assert analyze["with"]["upload"] == "never"

    upload = steps["actions/upload-artifact@v7"]
    assert upload["with"]["name"] == "codeql-sarif-${{ matrix.language }}"
    assert "sarif-output" in upload["with"]["path"]

    gate_runs = [step.get("run", "") for step in job["steps"]]
    assert any("python3 scripts/check_codeql_sarif.py" in run for run in gate_runs)


def test_codeql_workflow_keeps_minimal_permissions_and_no_code_scanning_upload() -> None:
    workflow = _workflow()

    assert workflow["permissions"] == {"contents": "read"}
    assert workflow["jobs"]["analyze"]["permissions"] == {
        "actions": "read",
        "contents": "read",
    }
    assert "security-events" not in WORKFLOW.read_text(encoding="utf-8")


def test_gate_fails_on_an_actionable_result(tmp_path: Path, capsys: Any) -> None:
    _write_sarif(tmp_path, _sarif(_result("error")))

    assert _gate().main([str(tmp_path)]) == 1

    output = capsys.readouterr().out
    assert "actionable CodeQL finding: py/test-rule at src/pyitambox/api.py:12" in output
    assert "CodeQL gate failed: 1 actionable finding(s), 0 accepted, 1 total" in output


def test_gate_passes_on_note_level_results(tmp_path: Path) -> None:
    _write_sarif(tmp_path, _sarif(_result("note")))

    assert _gate().main([str(tmp_path)]) == 0


def test_gate_treats_a_missing_level_as_actionable(tmp_path: Path) -> None:
    _write_sarif(tmp_path, _sarif(_result(None)))

    assert _gate().main([str(tmp_path)]) == 1


def test_gate_counts_accepted_suppressions_separately(tmp_path: Path, capsys: Any) -> None:
    accepted = _result(
        "error",
        suppressions=[{"kind": "inSource", "status": "accepted", "justification": "reviewed"}],
    )
    _write_sarif(tmp_path, _sarif(accepted))

    assert _gate().main([str(tmp_path)]) == 0
    assert (
        "CodeQL gate passed: no actionable findings (1 accepted, 1 total)"
        in capsys.readouterr().out
    )


def test_gate_requires_a_sarif_input(tmp_path: Path) -> None:
    assert _gate().main([str(tmp_path)]) == 2
    assert _gate().main([]) == 2
