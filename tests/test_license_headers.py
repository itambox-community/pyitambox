from __future__ import annotations

from pathlib import Path

EXPECTED_APACHE_NOTICE = '''"""
(c) 2017 DigitalOcean

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

  http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
"""
'''


def test_every_package_source_has_the_exact_upstream_apache_notice() -> None:
    source_files = sorted(Path("src/pyitambox").rglob("*.py"))

    assert len(source_files) == 14
    assert all(
        path.read_text(encoding="utf-8").startswith(EXPECTED_APACHE_NOTICE) for path in source_files
    )
