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

import re
from typing import Any, cast
from urllib.parse import parse_qsl, urljoin, urlsplit, urlunsplit

import requests
from requests.utils import unquote_unreserved

from .core.app import App
from .core.query import ResponseData

_MISSING = object()
_READ_ONLY_RESOURCES = frozenset({("compliance", "custody-receipts")})
_WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_UNSUPPORTED_QUERY_CONTROLS = frozenset({"brief", "fields", "omit"})


BUILT_IN_APPS = (
    "assets",
    "compliance",
    "core",
    "extras",
    "inventory",
    "licenses",
    "organization",
    "procurement",
    "software",
    "subscriptions",
    "users",
)


class Api:
    """Connection configuration for an ITAMbox REST API."""

    # The namespaces are created in __init__; these annotations make them
    # visible to static type checkers instead of only to runtime attribute
    # access. Keep the list aligned with BUILT_IN_APPS.
    assets: App
    compliance: App
    core: App
    extras: App
    inventory: App
    licenses: App
    organization: App
    procurement: App
    software: App
    subscriptions: App
    users: App

    def __init__(
        self,
        url: str,
        token: str | None = None,
        *,
        session: requests.Session | None = None,
        timeout: float = 30,
        pagination: str = "keyset",
        strict_filters: bool = False,
    ) -> None:
        if pagination not in {"keyset", "offset"}:
            raise ValueError("pagination must be 'keyset' or 'offset'")
        if timeout <= 0:
            raise ValueError("timeout must be greater than zero")
        self.base_url = _normalize_base_url(url)
        self.token = token
        self.http_session = session if session is not None else requests.Session()
        self.timeout = timeout
        self.pagination = pagination
        self.strict_filters = strict_filters
        self._openapi_cache: Any = _MISSING
        self._apps: dict[str, App] = {}
        for app_name in BUILT_IN_APPS:
            app_object = App(self, app_name)
            self._apps[app_name] = app_object
            setattr(self, app_name, app_object)

    def __repr__(self) -> str:
        return (
            f"Api(base_url={self.base_url!r}, "
            f"authenticated={self.token is not None}, timeout={self.timeout!r})"
        )

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Token {self.token}"
        return headers

    def _request_json(self, method: str, url: str, *, timeout: float | None = None) -> Any:
        return self._request(method, url, timeout=timeout).data

    def _reject_resource_mutation(self, method: str, url: str) -> None:
        self._validate_request_target(method, url)

    def _pagination_url(self, current_url: str, next_url: str) -> str:
        candidate = urljoin(current_url, next_url)
        self._validate_request_target("GET", candidate)
        return candidate

    def _validate_request_target(
        self,
        method: str,
        url: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        secrets = (self.token,) if self.token else ()
        try:
            _reject_read_only_mutation(method, url, secrets=secrets)
            _reject_unsupported_query_controls(url, params)
            base = urlsplit(self.base_url)
            candidate = urlsplit(url)
            if candidate.scheme or candidate.netloc:
                if (candidate.scheme.lower(), candidate.hostname, candidate.port) != (
                    base.scheme.lower(),
                    base.hostname,
                    base.port,
                ):
                    from .exceptions import ParameterValidationError

                    raise ParameterValidationError(
                        "Request URL origin does not match the configured ITAMbox API"
                    )
                base_path = _canonical_path(base.path)
                candidate_path = _canonical_path(candidate.path)
                if not candidate_path.startswith(base_path):
                    from .exceptions import ParameterValidationError

                    raise ParameterValidationError(
                        "Request URL path is outside the configured ITAMbox API"
                    )
        except ValueError as exc:
            from .exceptions import ParameterValidationError

            raise ParameterValidationError(f"Invalid request URL: {exc}") from None

    def _request(
        self,
        method: str,
        url: str,
        *,
        json_body: Any = None,
        form_body: Any = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        files: Any = None,
        expect_json: bool = True,
        timeout: float | None = None,
    ) -> ResponseData:
        self._validate_request_target(method, url, params)
        request_headers = self._headers()
        if headers:
            request_headers.update(headers)
        kwargs: dict[str, Any] = {
            "headers": request_headers,
            "timeout": self.timeout if timeout is None else timeout,
        }
        if params:
            kwargs["params"] = params
        if form_body is not None:
            kwargs["data"] = form_body
        elif json_body is not None:
            kwargs["json"] = json_body
        if files is not None:
            kwargs["files"] = files
        transport_error: Any = None
        try:
            response = getattr(self.http_session, method.lower())(url, **kwargs)
        except requests.RequestException as exc:
            from .exceptions import TransportError

            transport_error = TransportError(
                method=method,
                url=url,
                reason=f"{type(exc).__name__}: request failed",
                secrets=(self.token,) if self.token else (),
            )
        if transport_error is not None:
            raise transport_error
        if not response.ok:
            from .exceptions import (
                AuthenticationError,
                AuthorizationError,
                ConflictError,
                PreconditionFailedError,
                PreconditionRequiredError,
                RequestError,
                ValidationError,
            )

            try:
                error_data = response.json()
            except ValueError:
                error_data = None
            error_types = {
                400: ValidationError,
                401: AuthenticationError,
                403: AuthorizationError,
                409: ConflictError,
                412: PreconditionFailedError,
                428: PreconditionRequiredError,
            }
            error_type = error_types.get(response.status_code, RequestError)
            raise error_type(
                method=method,
                url=response.url or url,
                status_code=response.status_code,
                data=error_data,
                reason=response.reason or "",
                headers=response.headers,
                secrets=(self.token,) if self.token else (),
            )
        data = response.text if not expect_json else None
        if expect_json and response.status_code != 204:
            try:
                data = response.json()
            except ValueError as exc:
                from .exceptions import ContentError

                raise ContentError(
                    method=method,
                    url=response.url or url,
                    status_code=response.status_code,
                    reason=response.reason or "",
                    headers=response.headers,
                    secrets=(self.token,) if self.token else (),
                ) from exc
        return ResponseData(
            data=data,
            status_code=response.status_code,
            headers=dict(response.headers),
            url=response.url or url,
            method=method.upper(),
        )

    def app(self, name: str) -> App:
        """Return a cached application namespace by its literal path."""
        if not isinstance(name, str) or not name.strip():
            raise ValueError("app name must be a non-empty string")
        try:
            return self._apps[name]
        except KeyError:
            app_object = App(self, name.strip("/"))
            self._apps[name] = app_object
            return app_object

    def status(self) -> Any:
        """Return the server status document."""
        return self._request_json("GET", f"{self.base_url}status/")

    def auth_check(self) -> Any:
        """Return the server's authentication check document."""
        return self._request_json("GET", f"{self.base_url}auth-check/")

    def openapi(self) -> dict[str, Any]:
        """Fetch and cache the authenticated OpenAPI document for this client."""
        if self._openapi_cache is _MISSING:
            self._openapi_cache = self._request_json("GET", f"{self.base_url}schema/openapi.json")
        return cast(dict[str, Any], self._openapi_cache)


def _canonical_path(path: str) -> str:
    decoded = unquote_unreserved(path)
    if re.search(r"%(?:2f|5c)", decoded, flags=re.IGNORECASE):
        raise ValueError("Encoded path separators are not supported")
    trailing_slash = decoded.endswith("/")
    segments: list[str] = []
    for segment in decoded.split("/"):
        if segment in {"", "."}:
            continue
        if segment == "..":
            if segments:
                segments.pop()
            continue
        segments.append(segment)
    canonical = "/" + "/".join(segments)
    if trailing_slash and not canonical.endswith("/"):
        canonical += "/"
    return canonical


def _reject_read_only_mutation(method: str, url: str, *, secrets: tuple[str, ...] = ()) -> None:
    verb = method.upper()
    if verb not in _WRITE_METHODS:
        return
    path = _canonical_path(urlsplit(url).path)
    api_index = path.rfind("/api/")
    if api_index < 0:
        return
    segments = [segment for segment in path[api_index:].split("/") if segment]
    if len(segments) >= 3 and (segments[1], segments[2]) in _READ_ONLY_RESOURCES:
        from .exceptions import ReadOnlyResourceError

        raise ReadOnlyResourceError(method=verb, url=url, secrets=secrets)


def _reject_unsupported_query_controls(url: str, params: dict[str, Any] | None = None) -> None:
    names = {key for key, _ in parse_qsl(urlsplit(url).query, keep_blank_values=True)}
    names.update(key for key, value in (params or {}).items() if value is not None)
    unsupported = sorted(names & _UNSUPPORTED_QUERY_CONTROLS)
    if unsupported:
        from .exceptions import ParameterValidationError

        raise ParameterValidationError(
            "Query controls are not in the pinned ITAMbox 1.3.0 contract: " + ", ".join(unsupported)
        )


def _normalize_base_url(url: str) -> str:
    """Append the ITAMbox API segment once while preserving URL subpaths."""
    if not isinstance(url, str) or not url.strip():
        raise ValueError("url must be a non-empty string")
    parsed = urlsplit(url.strip())
    if not parsed.scheme or not parsed.netloc:
        raise ValueError("url must include a scheme and host")
    if parsed.query:
        raise ValueError("url must not contain a query string")
    if parsed.fragment:
        raise ValueError("url must not contain a fragment")
    path = parsed.path.rstrip("/")
    if path.split("/")[-1].lower() != "api":
        path = f"{path}/api"
    return urlunsplit((parsed.scheme, parsed.netloc, f"{path}/", parsed.query, parsed.fragment))


def api(
    url: str,
    token: str | None = None,
    *,
    session: requests.Session | None = None,
    timeout: float = 30,
    pagination: str = "keyset",
    strict_filters: bool = False,
) -> Api:
    """Create an :class:`Api` client."""
    return Api(
        url,
        token,
        session=session,
        timeout=timeout,
        pagination=pagination,
        strict_filters=strict_filters,
    )
