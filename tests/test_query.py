from __future__ import annotations

import io
import json

import pytest
import requests
import responses


def test_request_returns_json_and_response_metadata() -> None:
    from pyitambox import api
    from pyitambox.core.query import Request

    url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET,
            url,
            json={"id": 7, "name": "Laptop"},
            headers={"ETag": '"asset-v7"'},
            status=200,
        )
        client = api("https://itambox.example.com", token="opaque-token")

        response = Request(client, url).get()

    assert response.data == {"id": 7, "name": "Laptop"}
    assert response.status_code == 200
    assert response.etag == '"asset-v7"'
    assert response.method == "GET"


def test_request_supports_json_verbs_options_and_no_content() -> None:
    from pyitambox import api
    from pyitambox.core.query import Request

    base = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.POST, base, json={"id": 1}, status=201)
        mocked.add(responses.PUT, base, json={"id": 1, "name": "Desk"}, status=200)
        mocked.add(responses.PATCH, base, json={"id": 1, "name": "Table"}, status=200)
        mocked.add(responses.DELETE, base, status=204)
        mocked.add(responses.OPTIONS, base, json={"actions": {}}, status=200)
        client = api("https://itambox.example.com", token="opaque-token")
        request = Request(client, base)

        created = request.post({"name": "Desk"})
        replaced = request.put({"name": "Desk"})
        changed = request.patch({"name": "Table"})
        deleted = request.delete()
        options = request.options()
        first_request = mocked.calls[0].request

    assert created.data == {"id": 1}
    assert replaced.data == {"id": 1, "name": "Desk"}
    assert changed.data == {"id": 1, "name": "Table"}
    assert deleted.data is None
    assert options.data == {"actions": {}}
    assert json.loads(first_request.body) == {"name": "Desk"}
    assert first_request.headers["Authorization"] == "Token opaque-token"


def test_request_extracts_file_like_values_for_multipart_uploads() -> None:
    from pyitambox import api
    from pyitambox.core.query import Request

    url = "https://itambox.example.com/api/extras/attachments/"
    upload = io.BytesIO(b"hello")
    upload.name = "photo.txt"  # type: ignore[attr-defined]
    with responses.RequestsMock() as mocked:
        mocked.add(responses.POST, url, json={"id": 3}, status=201)
        client = api("https://itambox.example.com", token="opaque-token")

        result = Request(client, url).post({"title": "Photo", "file": upload})
        request = mocked.calls[0].request

    assert result.data == {"id": 3}
    assert request.headers["Content-Type"].startswith("multipart/form-data;")
    assert b"photo.txt" in request.body
    assert b"hello" in request.body


def test_non_json_success_response_raises_safe_content_error() -> None:
    from pyitambox import api
    from pyitambox.core.query import Request
    from pyitambox.exceptions import ContentError

    url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, url, body="<html>not an api</html>", status=200)
        client = api("https://itambox.example.com", token="opaque-token")

        with pytest.raises(ContentError) as raised:
            Request(client, url).get()

    assert raised.value.status_code == 200
    assert "opaque-token" not in str(raised.value)
    assert "Authorization" not in repr(raised.value)


@pytest.mark.parametrize(
    ("status", "exception"),
    [
        (400, "ValidationError"),
        (401, "AuthenticationError"),
        (403, "AuthorizationError"),
        (409, "ConflictError"),
        (412, "PreconditionFailedError"),
        (428, "PreconditionRequiredError"),
        (500, "RequestError"),
    ],
)
def test_http_errors_are_mapped_and_redacted(status: int, exception: str) -> None:
    import pyitambox.exceptions as exception_module
    from pyitambox import api
    from pyitambox.core.query import Request

    url = "https://itambox.example.com/api/assets/assets/"
    expected_type = getattr(exception_module, exception)
    with responses.RequestsMock() as mocked:
        headers = {"ETag": '"current-v8"'} if status == 412 else {}
        mocked.add(
            responses.PATCH,
            url,
            json={"detail": "opaque-token leaked", "token": "opaque-token"},
            headers=headers,
            status=status,
        )
        client = api("https://itambox.example.com", token="opaque-token")

        with pytest.raises(expected_type) as raised:
            Request(client, url).patch({"name": "new"})

    assert raised.value.status_code == status
    assert "opaque-token" not in str(raised.value)
    assert "Authorization: Token" not in repr(raised.value)
    if status == 412:
        assert raised.value.current_etag == '"current-v8"'


def test_transport_failures_are_safe_and_explicit_timeout_is_forwarded() -> None:
    from pyitambox import api
    from pyitambox.core.query import Request
    from pyitambox.exceptions import TransportError

    class Session:
        def __init__(self) -> None:
            self.timeout: object | None = None

        def get(self, url: str, **kwargs: object) -> requests.Response:
            self.timeout = kwargs["timeout"]
            raise requests.Timeout("opaque-token timeout")

    session = Session()
    client = api(
        "https://itambox.example.com",
        token="opaque-token",
        session=session,  # type: ignore[arg-type]
        timeout=30,
    )

    with pytest.raises(TransportError) as raised:
        Request(client, "https://itambox.example.com/api/assets/assets/").get(timeout=2)

    assert session.timeout == 2
    assert "opaque-token" not in str(raised.value)
    assert raised.value.method == "GET"
