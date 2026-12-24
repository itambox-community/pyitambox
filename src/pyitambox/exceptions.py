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
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit

_URL_IGNORED_CONTROLS = "".join(chr(value) for value in [*range(0x20), 0x7F])
_URL_IGNORED_CONTROL_TRANSLATION = {ord(character): None for character in _URL_IGNORED_CONTROLS}
_MAX_REDACTION_DEPTH = 100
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
    if _nested_depth(value) > _MAX_REDACTION_DEPTH:
        return None
    return _redact_value(value, secrets)


def _redact_value(value: Any, secrets: tuple[str, ...]) -> Any:
    if isinstance(value, Mapping):
        return {
            str(key): (
                "[REDACTED]"
                if str(key).lower() in _SENSITIVE_KEYS
                else _redact_value(item, secrets)
            )
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        items = [_redact_value(item, secrets) for item in value]
        return items if isinstance(value, list) else tuple(items)
    if isinstance(value, str):
        redacted = value
        for secret in secrets:
            if secret:
                redacted = redacted.replace(secret, "[REDACTED]")
        return redacted
    return value


def _nested_depth(value: Any) -> int:
    maximum = 0
    pending = [(value, 1)]
    while pending:
        current, depth = pending.pop()
        maximum = max(maximum, depth)
        if maximum > _MAX_REDACTION_DEPTH:
            return maximum
        if isinstance(current, Mapping):
            pending.extend((item, depth + 1) for item in current.values())
        elif isinstance(current, (list, tuple)):
            pending.extend((item, depth + 1) for item in current)
    return maximum


def sanitize_url(url: str, secrets: tuple[str, ...] = ()) -> str:
    """Remove URL credentials and sensitive query values from diagnostics."""
    candidate = str(url).strip().translate(_URL_IGNORED_CONTROL_TRANSLATION)
    if _has_ambiguous_userinfo(candidate):
        return "[REDACTED URL]"
    try:
        sanitized = _sanitize_parsed_url(candidate, secrets)
    except ValueError:
        sanitized = _sanitize_malformed_url(candidate)
    return _redact_url_secrets(sanitized, secrets)


def _sanitize_parsed_url(url: str, secrets: tuple[str, ...]) -> str:
    parsed = urlsplit(url)
    hostname = parsed.hostname or ""
    if ":" in hostname and not hostname.startswith("["):
        hostname = f"[{hostname}]"
    if parsed.port is not None:
        hostname = f"{hostname}:{parsed.port}"
    query = urlencode(
        [
            (
                key,
                "[REDACTED]"
                if key.lower() in _SENSITIVE_KEYS
                else _redact_url_secrets(value, secrets),
            )
            for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        ]
    )
    sanitized = urlunsplit((parsed.scheme, hostname, parsed.path, query, ""))
    if any(character in sanitized for character in _URL_IGNORED_CONTROLS):
        return _sanitize_malformed_url(sanitized)
    return sanitized


def _has_ambiguous_userinfo(url: str) -> bool:
    candidate = url.translate(_URL_IGNORED_CONTROL_TRANSLATION)
    scheme = re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", candidate)
    remainder = candidate[scheme.end() :] if scheme else candidate
    if not scheme and not remainder.startswith(("/", "\\", ":")):
        return False
    marker_match = re.match(r"^[:/\\]*", remainder)
    marker = marker_match.group(0) if marker_match else ""
    authority_and_path = remainder[len(marker) :]
    if scheme and scheme.group(0).lower() == "mailto:":
        return ":" in authority_and_path.split("@", 1)[0]
    if marker in {"", "/", "\\"} and scheme:
        return "@" in authority_and_path
    if not marker or (marker in {"/", "\\"} and not scheme):
        return False
    if "@" not in authority_and_path:
        return not authority_and_path and len(marker) >= 2 and ":" not in marker
    authority = re.split(r"[/\\]", authority_and_path, maxsplit=1)[0]
    userinfo = authority_and_path.split("@", 1)[0]
    return (
        marker != "//"
        or "\\" in authority_and_path[: authority_and_path.find("@")]
        or "?" in userinfo
        or "#" in userinfo
        or not authority
    )


def _redact_url_secrets(url: str, secrets: tuple[str, ...]) -> str:
    sanitized = url
    for secret in secrets:
        if not secret:
            continue
        sanitized = str(redact(sanitized, (secret,)))
        try:
            decoded = unquote(sanitized)
        except ValueError:
            continue
        if secret in decoded:
            return "[REDACTED URL]"
    return sanitized


def _sanitize_malformed_url(url: str) -> str:
    candidate = url.translate(_URL_IGNORED_CONTROL_TRANSLATION)
    candidate = candidate.split("#", 1)[0].split("?", 1)[0].rstrip()
    scheme = re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", candidate)
    authority_start = scheme.end() if scheme else 0
    if candidate[authority_start : authority_start + 2] == "//":
        authority_start += 2
        authority_end = candidate.find("/", authority_start)
        if authority_end < 0:
            authority_end = len(candidate)
        authority = candidate[authority_start:authority_end]
        if "@" in authority:
            host_port = authority.rsplit("@", 1)[1]
            candidate = candidate[:authority_start] + host_port + candidate[authority_end:]
    return candidate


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
        self.url = sanitize_url(url, secrets)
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
        self.url = sanitize_url(url, secrets)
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


class ReadOnlyResourceError(PyItamboxError):
    """The pinned server contract does not permit this resource mutation."""

    def __init__(self, *, method: str, url: str, secrets: tuple[str, ...] = ()) -> None:
        self.method = method.upper()
        self.url = sanitize_url(url, secrets)
        self.message = f"{self.method} {self.url} is unsupported: this resource is read-only."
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
