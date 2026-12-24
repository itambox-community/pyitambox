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


class PurchaseOrders(Record):
    @public_boundary
    def approve(self, data: Any = None, *, etag: str | bool | None = None, **fields: Any) -> Any:
        return invoke_action(self, "approve", data=data, etag=etag, fields=fields)

    @public_boundary
    def cancel(self, data: Any = None, *, etag: str | bool | None = None, **fields: Any) -> Any:
        return invoke_action(self, "cancel", data=data, etag=etag, fields=fields)

    @public_boundary
    def order(self, data: Any = None, *, etag: str | bool | None = None, **fields: Any) -> Any:
        return invoke_action(self, "order", data=data, etag=etag, fields=fields)

    @public_boundary
    def receive(self, data: Any = None, *, etag: str | bool | None = None, **fields: Any) -> Any:
        return invoke_action(self, "receive", data=data, etag=etag, fields=fields)

    @public_boundary
    def reopen(self, data: Any = None, *, etag: str | bool | None = None, **fields: Any) -> Any:
        return invoke_action(self, "reopen", data=data, etag=etag, fields=fields)
