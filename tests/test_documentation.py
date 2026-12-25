from __future__ import annotations

import re
from pathlib import Path

README = Path(__file__).parents[1] / "README.md"


def test_readme_public_smoke_snippet_runs_without_network() -> None:
    source = README.read_text(encoding="utf-8")
    match = re.search(r"```python smoke\n(.*?)\n```", source, re.DOTALL)
    assert match is not None, "README must contain a python smoke snippet"

    namespace: dict[str, object] = {}
    exec(compile(match.group(1), str(README), "exec"), namespace)

    client = namespace["client"]
    assert client.base_url == "https://itambox.example.com/api/"
