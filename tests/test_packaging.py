from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_py_typed_marker_exists_and_is_not_excluded_from_the_wheel() -> None:
    marker = ROOT / "src" / "pyitambox" / "py.typed"
    assert marker.is_file()

    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    wheel_config = pyproject["tool"]["hatch"]["build"]["targets"]["wheel"]
    excluded = wheel_config.get("exclude", [])
    assert not any("py.typed" in pattern for pattern in excluded)
