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
from typing import Any

_SENSITIVE_KEYS = {
    "authorization",
    "cookie",
    "password",
    "secret",
    "token",
    "access_token",
    "refresh_token",
}


def redact(value: Any, secrets: tuple[str, ...] = ()) -> Any:
    """Return a recursively redacted copy suitable for diagnostics."""
    if isinstance(value, Mapping):
        return {
            str(key): "[REDACTED]" if str(key).lower() in _SENSITIVE_KEYS else redact(item, secrets)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item, secrets) for item in value]
    if isinstance(value, tuple):
        return tuple(redact(item, secrets) for item in value)
    if isinstance(value, str):
        redacted = value
        for secret in secrets:
            if secret:
                redacted = redacted.replace(secret, "[REDACTED]")
        return redacted
    return value


def _safe_transport_reason(reason: str) -> str:
    candidate = str(reason).split(":", 1)[0].strip()
    sensitive = ("authorization", "cookie", "header", "prepared", "request")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*", candidate) or any(
        marker in candidate.lower() for marker in sensitive
    ):
        return "request failed"
    return f"{candidate}: request failed"


class PyItamboxError(Exception):
    """Base class for all public pyitambox exceptions."""


class RequestError(PyItamboxError):
    """HTTP failure with only safe response information attached."""

    def __init__(
        self,
        *,
        method: str,
        url: str,
        status_code: int,
        data: Any = None,
        reason: str = "",
        headers: Mapping[str, str] | None = None,
        secrets: tuple[str, ...] = (),
        message: str | None = None,
    ) -> None:
        self.method = method.upper()
        self.url = redact(url, secrets)
        self.status_code = status_code
        self.reason = redact(reason, secrets)
        self.response_data = redact(data, secrets)
        self.data = self.response_data
        safe_headers = {str(key): str(value) for key, value in (headers or {}).items()}
        self.current_etag = safe_headers.get("ETag") or safe_headers.get("etag")
        self.etag = self.current_etag
        if message is None:
            detail = f": {self.response_data!r}" if self.response_data is not None else ""
            message = f"{self.method} {self.url} failed with HTTP {status_code}{detail}"
        self.message = str(redact(message, secrets))
        super().__init__(self.message)

    def __str__(self) -> str:
        return self.message


class TransportError(PyItamboxError):
    """Network or timeout failure before an HTTP response was received."""

    def __init__(
        self, *, method: str, url: str, reason: str, secrets: tuple[str, ...] = ()
    ) -> None:
        self.method = method.upper()
        self.url = redact(url, secrets)
        self.reason = _safe_transport_reason(reason)
        self.message = f"{self.method} {self.url} transport failed: {self.reason}"
        super().__init__(self.message)

    def __str__(self) -> str:
        return self.message


class ContentError(RequestError):
    """A response that was expected to contain JSON did not contain JSON."""


class AuthenticationError(RequestError):
    """The server rejected authentication credentials."""


class AuthorizationError(RequestError):
    """The authenticated principal lacks permission for the operation."""


class ValidationError(RequestError):
    """The server rejected request data as invalid."""


class ConflictError(RequestError):
    """The server reported a write conflict."""


class PreconditionRequiredError(RequestError):
    """The server requires an If-Match precondition."""


class PreconditionFailedError(RequestError):
    """The supplied If-Match value is stale."""


class ParameterValidationError(PyItamboxError):
    """Client-side filter or parameter validation failure."""

    def __init__(self, message: str | list[str]) -> None:
        self.errors = message if isinstance(message, list) else [message]
        self.message = "The request parameters are invalid: " + "; ".join(self.errors)
        super().__init__(self.message)

    def __str__(self) -> str:
        return self.message


class CountCappedError(PyItamboxError):
    """The API reported only a lower bound for a collection count."""

    def __init__(self, lower_bound: int) -> None:
        self.lower_bound = lower_bound
        self.count = lower_bound
        super().__init__(
            f"The API count is capped at {lower_bound}; an exact count is unavailable."
        )


# Descriptive aliases for callers that prefer the HTTP terminology.
HTTPError = RequestError
APIError = RequestError
