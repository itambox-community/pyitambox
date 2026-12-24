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

from ..core.response import Record, public_boundary
from .assets import invoke_action


class WebhookDeliveries(Record):
    @public_boundary
    def redeliver(self, data: Any = None, *, etag: str | bool | None = None, **fields: Any) -> Any:
        return invoke_action(self, "redeliver", data=data, etag=etag, fields=fields)


class WebhookEndpoints(Record):
    @public_boundary
    def test(self, data: Any = None, *, etag: str | bool | None = None, **fields: Any) -> Any:
        return invoke_action(self, "test", data=data, etag=etag, fields=fields)


class CustomFieldChoiceSets(Record):
    @public_boundary
    def choices(self, data: Any = None, *, etag: str | bool | None = None, **fields: Any) -> Any:
        return invoke_action(self, "choices", data=data, etag=etag, fields=fields)

    @public_boundary
    def deprecate(self, data: Any = None, *, etag: str | bool | None = None, **fields: Any) -> Any:
        return invoke_action(self, "deprecate", data=data, etag=etag, fields=fields)

    @public_boundary
    def reorder(self, data: Any = None, *, etag: str | bool | None = None, **fields: Any) -> Any:
        return invoke_action(self, "reorder", data=data, etag=etag, fields=fields)


class CustomFieldChoices(Record):
    @public_boundary
    def deprecate(self, data: Any = None, *, etag: str | bool | None = None, **fields: Any) -> Any:
        return invoke_action(self, "deprecate", data=data, etag=etag, fields=fields)
