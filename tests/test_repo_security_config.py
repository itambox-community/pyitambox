from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).parents[1]
DEPENDABOT = ROOT / ".github" / "dependabot.yml"
GITLEAKS_CONFIG = ROOT / ".gitleaks.toml"
CONTRACT_REVISION = "945b87eaa44f5cde5585b44d2a3c7c86107c6c68"
HISTORICAL_CONTRACT_REVISIONS = (
    "21ce9213fc4d6277c4d84c13ee1470ac9fc178c2",
    "7b904805064cab5dbf83966439b3da2661c6a01c",
)


def _dependabot() -> dict[str, Any]:
    return yaml.safe_load(DEPENDABOT.read_text(encoding="utf-8"))


def test_dependabot_tracks_uv_and_github_actions_weekly() -> None:
    config = _dependabot()

    assert config["version"] == 2
    updates = {entry["package-ecosystem"]: entry for entry in config["updates"]}
    assert set(updates) == {"uv", "github-actions"}

    for entry in updates.values():
        assert entry["directory"] == "/"
        assert entry["schedule"]["interval"] == "weekly"
        assert entry["open-pull-requests-limit"] == 5


def test_gitleaks_allowlist_is_limited_to_public_contract_revision_shas() -> None:
    config = tomllib.loads(GITLEAKS_CONFIG.read_text(encoding="utf-8"))

    assert config["extend"]["useDefault"] is True
    allowlist = config["allowlist"]
    assert allowlist["regexTarget"] == "line"
    assert allowlist["regexes"] == [CONTRACT_REVISION, *HISTORICAL_CONTRACT_REVISIONS]
    assert set(allowlist) == {"description", "regexTarget", "regexes"}
