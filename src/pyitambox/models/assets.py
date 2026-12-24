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


@public_boundary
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
    @public_boundary
    def checkout(self, data: Any = None, *, etag: str | bool | None = None, **fields: Any) -> Any:
        return invoke_action(self, "checkout", data=data, etag=etag, fields=fields)

    @public_boundary
    def checkin(self, data: Any = None, *, etag: str | bool | None = None, **fields: Any) -> Any:
        return invoke_action(self, "checkin", data=data, etag=etag, fields=fields)

    @public_boundary
    def specification_history_cleanup(
        self, data: Any = None, *, etag: str | bool | None = None, **fields: Any
    ) -> Any:
        return invoke_action(
            self, "specification-history/cleanup", data=data, etag=etag, fields=fields
        )

    @public_boundary
    def specification_history_cleanup_preview(
        self, data: Any = None, *, etag: str | bool | None = None, **fields: Any
    ) -> Any:
        return invoke_action(
            self, "specification-history/cleanup-preview", data=data, etag=etag, fields=fields
        )


class AssetDisposals(Record):
    @public_boundary
    def cancel(self, data: Any = None, *, etag: str | bool | None = None, **fields: Any) -> Any:
        return invoke_action(self, "cancel", data=data, etag=etag, fields=fields)


class AssetTypes(Record):
    @public_boundary
    def apply_category_defaults(
        self, data: Any = None, *, etag: str | bool | None = None, **fields: Any
    ) -> Any:
        return invoke_action(self, "apply-category-defaults", data=data, etag=etag, fields=fields)

    @public_boundary
    def apply_category_defaults_preview(
        self, data: Any = None, *, etag: str | bool | None = None, **fields: Any
    ) -> Any:
        return invoke_action(
            self, "apply-category-defaults-preview", data=data, etag=etag, fields=fields
        )

    @public_boundary
    def composition(
        self, data: Any = None, *, etag: str | bool | None = None, **fields: Any
    ) -> Any:
        return invoke_action(self, "composition", method="PUT", data=data, etag=etag, fields=fields)

    @public_boundary
    def composition_preview(
        self, data: Any = None, *, etag: str | bool | None = None, **fields: Any
    ) -> Any:
        return invoke_action(self, "composition-preview", data=data, etag=etag, fields=fields)

    @public_boundary
    def specification_definition(self, *, etag: str | bool | None = None) -> Any:
        return invoke_action(self, "specification-definition", method="GET", etag=etag)

    @public_boundary
    def specification_history_cleanup(
        self, data: Any = None, *, etag: str | bool | None = None, **fields: Any
    ) -> Any:
        return invoke_action(
            self, "specification-history/cleanup", data=data, etag=etag, fields=fields
        )

    @public_boundary
    def specification_history_cleanup_preview(
        self, data: Any = None, *, etag: str | bool | None = None, **fields: Any
    ) -> Any:
        return invoke_action(
            self, "specification-history/cleanup-preview", data=data, etag=etag, fields=fields
        )


class Categories(Record):
    """Reads and writes use different names: the schema reuses one action
    path (``default-fieldsets``) for both GET and PUT, which would collide
    if both were named ``default_fieldsets``.
    """

    @public_boundary
    def default_fieldsets(self, *, etag: str | bool | None = None) -> Any:
        return invoke_action(self, "default-fieldsets", method="GET", etag=etag)

    @public_boundary
    def replace_default_fieldsets(
        self, data: Any = None, *, etag: str | bool | None = None, **fields: Any
    ) -> Any:
        return invoke_action(
            self, "default-fieldsets", method="PUT", data=data, etag=etag, fields=fields
        )
