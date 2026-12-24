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
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, cast
from urllib.parse import parse_qsl, urljoin, urlsplit, urlunsplit

import requests
from requests.utils import unquote_unreserved

from .core.app import App
from .core.query import ResponseData

if TYPE_CHECKING:
    from .exceptions import ContentError, ParameterValidationError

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
        params: dict[Any, Any] | None = None,
    ) -> None:
        error = self._request_target_error(method, url, params)
        if error is not None:
            raise error

    def _request_target_error(
        self,
        method: str,
        url: str,
        params: dict[Any, Any] | None = None,
    ) -> ParameterValidationError | None:
        from .exceptions import ParameterValidationError

        try:
            self._validate_request_target_details(method, url, params)
        except ValueError as exc:
            from .exceptions import sanitize_url

            secrets = (self.token,) if self.token else ()
            detail = sanitize_url(str(exc), secrets)
            return ParameterValidationError(f"Invalid request URL: {detail}")
        return None

    def _validate_request_target_details(
        self,
        method: str,
        url: str,
        params: dict[Any, Any] | None = None,
    ) -> None:
        secrets = (self.token,) if self.token else ()
        prepared_url = _prepare_request_url(method, url)
        prepared_base_url = _prepare_request_url(method, self.base_url)
        base = urlsplit(prepared_base_url)
        candidate = urlsplit(prepared_url)
        base_path = _canonical_path(base.path)
        candidate_path = _canonical_path(candidate.path)
        if candidate.username is not None or candidate.password is not None:
            from .exceptions import ParameterValidationError

            raise ParameterValidationError("Request URL userinfo is not supported")
        if (candidate.scheme or candidate.netloc) and _normalized_origin(
            candidate
        ) != _normalized_origin(base):
            from .exceptions import ParameterValidationError

            raise ParameterValidationError(
                "Request URL origin does not match the configured ITAMbox API"
            )
        if not _path_is_within_base(candidate_path, base_path):
            from .exceptions import ParameterValidationError

            raise ParameterValidationError("Request URL path is outside the configured ITAMbox API")
        _reject_read_only_mutation(
            method,
            candidate_path,
            base_path=base_path,
            url=url,
            secrets=secrets,
        )
        _reject_unsupported_query_controls(prepared_url, params)
        session_params = getattr(self.http_session, "params", None)
        if isinstance(session_params, Mapping):
            _reject_unsupported_query_controls(prepared_url, session_params)

    def _request(
        self,
        method: str,
        url: str,
        *,
        json_body: Any = None,
        form_body: Any = None,
        params: dict[Any, Any] | None = None,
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
            "allow_redirects": False,
        }
        if params:
            kwargs["params"] = params
        if form_body is not None:
            kwargs["data"] = form_body
        elif json_body is not None:
            kwargs["json"] = json_body
        if files is not None:
            kwargs["files"] = files
        return self._send_and_read_response(
            method,
            url,
            kwargs,
            expect_json=expect_json,
        )

    def _send_and_read_response(
        self,
        method: str,
        url: str,
        kwargs: dict[str, Any],
        *,
        expect_json: bool,
    ) -> ResponseData:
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
        if not response.ok or 300 <= response.status_code < 400:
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
        try:
            return _response_data(
                response,
                method=method,
                url=url,
                expect_json=expect_json,
                secrets=(self.token,) if self.token else (),
            )
        finally:
            response = None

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


def _response_data(
    response: requests.Response,
    *,
    method: str,
    url: str,
    expect_json: bool,
    secrets: tuple[str, ...],
) -> ResponseData:
    try:
        data = response.text if not expect_json else None
        content_error: ContentError | None = None
        if expect_json and response.status_code != 204:
            try:
                data = response.json()
            except ValueError:
                from .exceptions import ContentError

                content_error = ContentError(
                    method=method,
                    url=response.url or url,
                    status_code=response.status_code,
                    reason=response.reason or "",
                    headers=response.headers,
                    secrets=secrets,
                )
        if content_error is not None:
            raise content_error from None
        return ResponseData(
            data=data,
            status_code=response.status_code,
            headers=dict(response.headers),
            url=response.url or url,
            method=method.upper(),
        )
    finally:
        response = None  # type: ignore[assignment]


def _prepare_request_url(method: str, url: str) -> str:
    try:
        return cast(str, requests.Request(method, url).prepare().url)
    except requests.RequestException:
        raise ValueError("Invalid request URL") from None


def _canonical_path(path: str) -> str:
    if "\\" in path or re.search(r"%(?![0-9A-Fa-f]{2})", path):
        raise ValueError("Invalid path encoding")
    if re.search(r"%25", path, flags=re.IGNORECASE):
        raise ValueError("Nested path encoding is not supported")
    decoded = unquote_unreserved(path)
    if "\\" in decoded or re.search(r"%(?:2f|5c)", decoded, flags=re.IGNORECASE):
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


def _path_is_within_base(candidate_path: str, base_path: str) -> bool:
    candidate = candidate_path.rstrip("/")
    base = base_path.rstrip("/")
    return candidate == base or candidate.startswith(f"{base}/")


def _normalized_origin(parsed: Any) -> tuple[str, str | None, int | None]:
    scheme = parsed.scheme.lower()
    hostname = parsed.hostname
    if hostname is not None and "%" not in hostname:
        hostname = hostname.lower()
    port = parsed.port
    if port is None:
        port = {"http": 80, "https": 443}.get(scheme)
    return scheme, hostname, port


def _reject_read_only_mutation(
    method: str,
    path: str,
    *,
    base_path: str,
    url: str,
    secrets: tuple[str, ...] = (),
) -> None:
    verb = method.upper()
    if verb not in _WRITE_METHODS or not _path_is_within_base(path, base_path):
        return
    relative_path = path.rstrip("/")[len(base_path.rstrip("/")) :]
    segments = [segment for segment in relative_path.split("/") if segment]
    if len(segments) >= 2 and (segments[0], segments[1]) in _READ_ONLY_RESOURCES:
        from .exceptions import ReadOnlyResourceError

        raise ReadOnlyResourceError(method=verb, url=url, secrets=secrets)


def _reject_unsupported_query_controls(url: str, params: Mapping[Any, Any] | None = None) -> None:
    names = {key for key, _ in parse_qsl(urlsplit(url).query, keep_blank_values=True)}
    for key, value in (params or {}).items():
        if value is None:
            continue
        if isinstance(key, bytes):
            key = key.decode("utf-8")
        names.add(str(key))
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
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("url must not contain userinfo")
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
