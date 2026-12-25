from __future__ import annotations

import requests
import responses
from pytest import raises


def test_public_package_exports_are_available() -> None:
    import pyitambox

    assert callable(pyitambox.api)
    assert pyitambox.Api is not None
    assert pyitambox.Record is not None
    assert pyitambox.RecordSet is not None
    assert pyitambox.__version__


def test_public_exceptions_are_exported() -> None:
    import pyitambox

    assert pyitambox.RequestError is not None
    assert pyitambox.ContentError is not None
    assert pyitambox.ParameterValidationError is not None
    assert pyitambox.PreconditionFailedError is not None
    assert pyitambox.ReadOnlyResourceError is not None
    assert pyitambox.CountCappedError is not None


def test_package_version_is_consistent_across_release_metadata() -> None:
    import tomllib
    from pathlib import Path

    import pyitambox

    root = Path(__file__).parents[1]
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    lock = tomllib.loads((root / "uv.lock").read_text(encoding="utf-8"))
    locked_version = next(
        package["version"] for package in lock["package"] if package["name"] == "pyitambox"
    )

    assert pyitambox.__version__ == "0.3.0rc2"
    assert project["project"]["version"] == pyitambox.__version__
    assert locked_version == pyitambox.__version__


def test_api_normalizes_subpath_and_accepts_custom_session() -> None:
    import pyitambox

    session = requests.Session()
    client = pyitambox.api(
        "https://itambox.example.com/tenant/api/",
        session=session,
    )

    assert client.base_url == "https://itambox.example.com/tenant/api/"
    assert client.http_session is session
    assert client.timeout == 30


def test_api_sends_token_header_and_default_timeout() -> None:
    import pyitambox

    class Session:
        def __init__(self) -> None:
            self.calls: list[tuple[str, dict[str, object]]] = []

        def get(self, url: str, **kwargs: object) -> requests.Response:
            self.calls.append((url, kwargs))
            response = requests.Response()
            response.status_code = 200
            response.url = url
            response._content = b'{"ok": true}'
            response.headers["Content-Type"] = "application/json"
            return response

    session = Session()
    client = pyitambox.api("https://itambox.example.com", token="opaque-token", session=session)  # type: ignore[arg-type]

    assert client.status() == {"ok": True}
    url, kwargs = session.calls[0]
    assert url == "https://itambox.example.com/api/status/"
    assert kwargs["timeout"] == 30
    assert kwargs["headers"]["Authorization"] == "Token opaque-token"  # type: ignore[index]


@responses.activate
def test_auth_check_uses_api_path_and_repr_redacts_token() -> None:
    import pyitambox

    responses.add(
        responses.GET,
        "https://itambox.example.com/api/auth-check/",
        json={"authenticated": True},
        status=200,
    )
    client = pyitambox.api("https://itambox.example.com", token="opaque-token")

    assert client.auth_check() == {"authenticated": True}
    assert "opaque-token" not in repr(client)
    assert responses.calls[0].request.headers["Authorization"] == "Token opaque-token"


@responses.activate
def test_openapi_fetch_is_authenticated_and_cached_per_client() -> None:
    import pyitambox

    schema = {"openapi": "3.0.3", "paths": {}}
    responses.add(
        responses.GET,
        "https://itambox.example.com/api/schema/openapi.json",
        json=schema,
        status=200,
    )
    client = pyitambox.api("https://itambox.example.com", token="opaque-token")

    first = client.openapi()
    second = client.openapi()

    assert first == schema
    assert second is first
    assert len(responses.calls) == 1
    assert responses.calls[0].request.headers["Authorization"] == "Token opaque-token"


def test_api_rejects_unsupported_pagination_and_non_positive_timeout() -> None:
    import pyitambox

    with raises(ValueError, match="pagination"):
        pyitambox.api("https://itambox.example.com", pagination="cursor")
    with raises(ValueError, match="timeout"):
        pyitambox.api("https://itambox.example.com", timeout=0)
