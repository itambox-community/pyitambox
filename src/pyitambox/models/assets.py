"""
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

from __future__ import annotations

from typing import Any

from ..core.response import Record


def invoke_action(
    record: Record,
    action_name: str,
    *,
    method: str = "POST",
    data: Any = None,
    etag: str | bool | None = None,
    fields: dict[str, Any] | None = None,
) -> Any:
    fields = fields or {}
    if data is not None and fields:
        raise ValueError("pass either data or keyword fields to an action")
    payload = fields if data is None and fields else data
    return record.action(action_name, method=method, data=payload, etag=etag)


class Assets(Record):
    def checkout(self, data: Any = None, *, etag: str | bool | None = None, **fields: Any) -> Any:
        return invoke_action(self, "checkout", data=data, etag=etag, fields=fields)

    def checkin(self, data: Any = None, *, etag: str | bool | None = None, **fields: Any) -> Any:
        return invoke_action(self, "checkin", data=data, etag=etag, fields=fields)
