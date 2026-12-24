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

import io
import os
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..api import Api

from .response import public_boundary


def _is_file_like(value: Any) -> bool:
    return isinstance(value, (io.IOBase,)) or (
        not isinstance(value, (str, bytes)) and callable(getattr(value, "read", None))
    )


def extract_files(data: Any) -> tuple[Any, dict[str, Any] | None]:
    """Split top-level file-like values from a request payload."""
    if not isinstance(data, dict):
        return data, None
    clean_data: dict[str, Any] = {}
    files: dict[str, Any] = {}
    for key, value in data.items():
        if _is_file_like(value):
            filename = os.path.basename(str(getattr(value, "name", key)))
            files[key] = (filename, value)
        elif isinstance(value, tuple) and len(value) >= 2 and _is_file_like(value[1]):
            files[key] = value
        else:
            clean_data[key] = value
    return clean_data, files or None


@dataclass(frozen=True)
class ResponseData:
    """Safe response data and transport metadata used by the client layers."""

    data: Any
    status_code: int
    headers: dict[str, str]
    url: str
    method: str

    @property
    def etag(self) -> str | None:
        return self.headers.get("ETag") or self.headers.get("etag")


class Request:
    """Low-level request wrapper bound to one :class:`~pyitambox.api.Api`."""

    def __init__(self, api: Api, url: str) -> None:
        self.api = api
        self.url = url

    @staticmethod
    def _body_kwargs(data: Any, files: Any) -> dict[str, Any]:
        clean_data, extracted = extract_files(data)
        if extracted is None:
            return {"json_body": data, "files": files}
        merged_files = dict(extracted)
        if files:
            merged_files.update(files)
        return {"form_body": clean_data, "files": merged_files}

    @public_boundary
    def get(
        self,
        *,
        params: dict[Any, Any] | None = None,
        url: str | None = None,
        timeout: float | None = None,
    ) -> ResponseData:
        try:
            return self.api._request(
                "GET",
                url or self.url,
                params=params,
                timeout=timeout,
            )
        finally:
            params = None
            url = None

    @public_boundary
    def post(
        self,
        data: Any = None,
        *,
        headers: dict[str, str] | None = None,
        files: Any = None,
        timeout: float | None = None,
    ) -> ResponseData:
        try:
            return self.api._request(
                "POST",
                self.url,
                **self._body_kwargs(data, files),
                headers=headers,
                timeout=timeout,
            )
        finally:
            data = None
            headers = None
            files = None

    @public_boundary
    def put(
        self,
        data: Any = None,
        *,
        headers: dict[str, str] | None = None,
        files: Any = None,
        timeout: float | None = None,
    ) -> ResponseData:
        try:
            return self.api._request(
                "PUT",
                self.url,
                **self._body_kwargs(data, files),
                headers=headers,
                timeout=timeout,
            )
        finally:
            data = None
            headers = None
            files = None

    @public_boundary
    def patch(
        self,
        data: Any = None,
        *,
        headers: dict[str, str] | None = None,
        files: Any = None,
        timeout: float | None = None,
    ) -> ResponseData:
        try:
            return self.api._request(
                "PATCH",
                self.url,
                **self._body_kwargs(data, files),
                headers=headers,
                timeout=timeout,
            )
        finally:
            data = None
            headers = None
            files = None

    @public_boundary
    def delete(
        self,
        data: Any = None,
        *,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> ResponseData:
        try:
            return self.api._request(
                "DELETE",
                self.url,
                json_body=data,
                headers=headers,
                timeout=timeout,
            )
        finally:
            data = None
            headers = None

    @public_boundary
    def send(
        self,
        method: str,
        data: Any = None,
        *,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> ResponseData:
        """Send an explicit action request while preserving JSON or text bodies."""
        try:
            verb = method.upper()
            if verb == "GET":
                return self.api._request(
                    verb,
                    self.url,
                    headers=headers,
                    expect_json=False,
                    timeout=timeout,
                )
            if verb not in {"POST", "PUT", "PATCH", "DELETE"}:
                raise ValueError(f"Unsupported action HTTP method: {method}")
            return self.api._request(
                verb,
                self.url,
                **self._body_kwargs(data, None),
                headers=headers,
                expect_json=False,
                timeout=timeout,
            )
        finally:
            data = None
            headers = None

    @public_boundary
    def options(self, *, timeout: float | None = None) -> ResponseData:
        return self.api._request("OPTIONS", self.url, timeout=timeout)
