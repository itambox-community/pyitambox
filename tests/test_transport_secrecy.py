from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import requests

import pyitambox

_PACKAGE_ROOT = Path(pyitambox.__file__).resolve().parent


def _is_library_filename(filename: str) -> bool:
    return Path(filename).resolve().is_relative_to(_PACKAGE_ROOT)


def _assert_library_frames_exclude(error: BaseException, *markers: str) -> None:
    traceback_entry = error.__traceback__
    assert traceback_entry is not None
    while traceback_entry is not None:
        frame = traceback_entry.tb_frame
        if _is_library_filename(frame.f_code.co_filename):
            for name, value in frame.f_locals.items():
                if name == "self":
                    continue
                rendered = repr(value)
                for marker in markers:
                    assert marker not in rendered, (frame.f_code.co_name, name)
        traceback_entry = traceback_entry.tb_next


def test_library_frame_filter_uses_the_loaded_package_root() -> None:
    assert _is_library_filename(str(_PACKAGE_ROOT / "api.py"))
    assert _is_library_filename(str(_PACKAGE_ROOT / "core" / "query.py"))
    assert not _is_library_filename(__file__)
    test_name = Path(__file__).name
    assert not _is_library_filename(str(_PACKAGE_ROOT.parent / "tests" / test_name))
    checkout_test = _PACKAGE_ROOT.parent.parent / "pyitambox" / "tests" / test_name
    assert not _is_library_filename(str(checkout_test))


class _ErrorSession:
    def _response(self, url: str) -> requests.Response:
        response = requests.Response()
        response.status_code = 400
        response.url = url
        response._content = b'{"detail":"bad"}'
        return response

    def get(self, url: str, **kwargs: object) -> requests.Response:
        return self._response(url)

    def post(self, url: str, **kwargs: object) -> requests.Response:
        return self._response(url)

    def put(self, url: str, **kwargs: object) -> requests.Response:
        return self._response(url)

    def patch(self, url: str, **kwargs: object) -> requests.Response:
        return self._response(url)

    def delete(self, url: str, **kwargs: object) -> requests.Response:
        return self._response(url)


def test_transport_error_omits_prepared_request_and_header_material() -> None:
    from pyitambox import api
    from pyitambox.exceptions import TransportError

    class RaisingSession:
        def get(self, url: str, **kwargs: object) -> object:
            raise requests.RequestException(
                "PreparedRequest(method='GET', url='https://itambox.example.com/api/status/', "
                "headers={'Authorization': 'Token super-secret', "
                "'Cookie': 'session=secret-cookie'})"
            )

    with pytest.raises(TransportError) as error:
        api(
            "https://itambox.example.com",
            token="super-secret",
            session=RaisingSession(),  # type: ignore[arg-type]
        ).status()

    text = str(error.value)
    assert "super-secret" not in text
    assert "Authorization" not in text
    assert "Cookie" not in text
    assert "PreparedRequest" not in text
    assert "headers=" not in text
    assert "GET https://itambox.example.com/api/status/" in text


def test_transport_error_severs_raw_exception_chain_and_request() -> None:
    import traceback

    from pyitambox import api
    from pyitambox.exceptions import TransportError

    secret = "cause-chain-secret"

    class RaisingSession:
        def get(self, url: str, **kwargs: object) -> object:
            prepared = requests.Request(
                "GET",
                url,
                headers={"Authorization": f"Token {secret}"},
            ).prepare()
            error = requests.RequestException(
                f"prepared request failed with Authorization: Token {secret}; "
                f"Cookie: session={secret}; {prepared!r}"
            )
            error.request = prepared
            raise error

    with pytest.raises(TransportError) as captured:
        api(
            "https://itambox.example.com",
            token=secret,
            session=RaisingSession(),  # type: ignore[arg-type]
        ).status()

    error = captured.value
    public_text = str(error)
    rendered = "".join(traceback.format_exception(error))
    forbidden = (secret, "Authorization", "Cookie", "headers", "PreparedRequest")

    assert all(value not in public_text for value in forbidden)
    assert error.__cause__ is None
    assert error.__context__ is None
    assert all(value not in rendered for value in forbidden)
    assert getattr(error, "request", None) is None


@pytest.mark.parametrize("control", ["\x00", "\x0b", "\x7f"])
@pytest.mark.parametrize("scheme", ["https", "http", "ftp", "ws"])
def test_public_errors_redact_userinfo_around_ignored_authority_controls(
    scheme: str, control: str
) -> None:
    from pyitambox.exceptions import (
        ReadOnlyResourceError,
        RequestError,
        TransportError,
        sanitize_url,
    )

    url = f"{scheme}:/{control}/user:password@itambox.example.com/api/"
    errors = [
        RequestError(method="GET", url=url, status_code=400),
        TransportError(method="GET", url=url, reason="timeout"),
        ReadOnlyResourceError(method="DELETE", url=url),
    ]

    public_values = [
        sanitize_url(url),
        *(error.url for error in errors),
        *(str(error) for error in errors),
    ]
    for public in public_values:
        assert "user" not in public
        assert "password" not in public


def test_http_error_severs_raw_response_from_library_traceback_frames() -> None:
    import gc
    import traceback
    import weakref

    from pyitambox import api
    from pyitambox.exceptions import RequestError

    secret = "http-error-response-secret"
    response = requests.Response()
    response.status_code = 500
    response.url = "https://itambox.example.com/api/status/"
    response.reason = "Server Error"
    response.headers["Content-Type"] = "text/html"
    response._content = f"<html>{secret}</html>".encode()
    response_ref = weakref.ref(response)

    class ErrorSession:
        def get(self, url: str, **kwargs: object) -> requests.Response:
            return response

    client = api(
        "https://itambox.example.com",
        token=secret,
        session=ErrorSession(),  # type: ignore[arg-type]
    )
    with pytest.raises(RequestError) as captured:
        client.status()

    error = captured.value
    rendered = "".join(traceback.format_exception(error))
    assert secret not in str(error)
    assert secret not in rendered
    assert response_ref() is not None
    traceback_entry = error.__traceback__
    while traceback_entry is not None:
        if _is_library_filename(traceback_entry.tb_frame.f_code.co_filename):
            assert not any(
                isinstance(value, requests.Response)
                for value in traceback_entry.tb_frame.f_locals.values()
            )
        traceback_entry = traceback_entry.tb_next

    captured.value.__traceback__ = None
    del error
    del captured
    response = None  # type: ignore[assignment]
    gc.collect()
    assert response_ref() is None


def test_unexpected_response_parser_error_severs_raw_response_and_request() -> None:
    import gc
    import weakref

    from pyitambox import api

    secret = "parser-error-traceback-secret"
    response = requests.Response()
    response.status_code = 500
    response.url = "https://itambox.example.com/api/status/"
    response.headers["Content-Type"] = "application/json"
    response._content = b"[" * 10000
    response.request = requests.Request(
        "GET",
        response.url,
        headers={"Authorization": f"Token {secret}"},
    ).prepare()
    response_ref = weakref.ref(response)
    request_ref = weakref.ref(response.request)

    class ErrorSession:
        def get(self, url: str, **kwargs: object) -> requests.Response:
            return response

    client = api(
        "https://itambox.example.com",
        token=secret,
        session=ErrorSession(),  # type: ignore[arg-type]
    )
    with pytest.raises(Exception) as captured:
        client.status()

    error = captured.value
    assert not isinstance(error, RecursionError)
    assert secret not in str(error)
    traceback_entry = error.__traceback__
    while traceback_entry is not None:
        frame = traceback_entry.tb_frame
        assert "requests/" not in frame.f_code.co_filename
        if _is_library_filename(frame.f_code.co_filename):
            assert not any(
                isinstance(value, (requests.Response, requests.PreparedRequest))
                for value in frame.f_locals.values()
            )
        traceback_entry = traceback_entry.tb_next

    captured.value.__traceback__ = None
    del error
    del captured
    response = None  # type: ignore[assignment]
    gc.collect()
    assert response_ref() is None
    assert request_ref() is None


def test_http_error_severs_request_headers_and_body_from_library_frames() -> None:
    from pyitambox import api
    from pyitambox.exceptions import RequestError

    token = "traceback-credential-marker"
    body_secret = "traceback-request-body-marker"
    url = "https://itambox.example.com/api/assets/assets/"

    class ErrorSession:
        def post(self, url: str, **kwargs: object) -> requests.Response:
            response = requests.Response()
            response.status_code = 400
            response.url = url
            response._content = b'{"detail":"bad"}'
            return response

    client = api(
        "https://itambox.example.com",
        token=token,
        session=ErrorSession(),  # type: ignore[arg-type]
    )
    with pytest.raises(RequestError) as captured:
        client._request("POST", url, json_body={"password": body_secret})

    traceback_entry = captured.value.__traceback__
    while traceback_entry is not None:
        frame = traceback_entry.tb_frame
        if _is_library_filename(frame.f_code.co_filename):
            for name, value in frame.f_locals.items():
                if name == "self":
                    continue
                rendered = repr(value)
                assert token not in rendered, (frame.f_code.co_name, name)
                assert body_secret not in rendered, (frame.f_code.co_name, name)
        traceback_entry = traceback_entry.tb_next


@pytest.mark.parametrize("operation", ["create", "action", "update", "delete"])
def test_public_endpoint_writes_sever_payloads_from_library_frames(operation: str) -> None:
    from pyitambox import api
    from pyitambox.exceptions import RequestError

    token = "public-write-token-marker"
    body_secret = "public-write-body-marker"
    header_secret = "public-write-header-marker"
    client = api(
        "https://itambox.example.com",
        token=token,
        session=_ErrorSession(),  # type: ignore[arg-type]
    )
    endpoint = client.assets.assets

    with pytest.raises(RequestError) as captured:
        if operation == "create":
            endpoint.create({"password": body_secret})
        elif operation == "action":
            endpoint.action("restart", data={"password": body_secret}, etag=header_secret)
        elif operation == "update":
            endpoint.update([{"id": 1, "etag": header_secret, "password": body_secret}])
        else:
            endpoint.delete([{"id": 1, "etag": header_secret, "password": body_secret}])

    _assert_library_frames_exclude(captured.value, token, body_secret, header_secret)


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete", "send"])
def test_low_level_writes_sever_payloads_from_library_frames(method: str) -> None:
    from pyitambox import api
    from pyitambox.core.query import Request
    from pyitambox.exceptions import RequestError

    token = "low-level-token-marker"
    body_secret = "low-level-body-marker"
    header_secret = "low-level-header-marker"
    url = "https://itambox.example.com/api/assets/assets/"
    client = api(
        "https://itambox.example.com",
        token=token,
        session=_ErrorSession(),  # type: ignore[arg-type]
    )
    request = Request(client, url)

    with pytest.raises(RequestError) as captured:
        if method == "send":
            request.send("POST", {"password": body_secret}, headers={"X-Secret": header_secret})
        else:
            getattr(request, method)({"password": body_secret}, headers={"X-Secret": header_secret})

    _assert_library_frames_exclude(captured.value, token, body_secret, header_secret)


def test_record_action_and_save_sever_changes_from_library_frames() -> None:
    from pyitambox import api
    from pyitambox.exceptions import RequestError

    token = "record-token-marker"
    body_secret = "record-body-marker"
    header_secret = "record-header-marker"
    client = api(
        "https://itambox.example.com",
        token=token,
        session=_ErrorSession(),  # type: ignore[arg-type]
    )
    record = client.assets.assets.return_obj(
        {"id": 1, "name": "before", "password": "initial"}, etag=header_secret
    )

    with pytest.raises(RequestError) as action_error:
        record.action("restart", data={"password": body_secret}, etag=header_secret)
    _assert_library_frames_exclude(action_error.value, token, body_secret, header_secret)

    record.password = body_secret
    with pytest.raises(RequestError) as save_error:
        record.save()
    _assert_library_frames_exclude(save_error.value, token, body_secret, header_secret)


def test_guard_errors_sever_payloads_and_filter_values_from_library_frames() -> None:
    from pyitambox import api
    from pyitambox.exceptions import ParameterValidationError, ReadOnlyResourceError

    token = "guard-token-marker"
    body_secret = "guard-body-marker"
    header_secret = "guard-header-marker"
    filter_secret = "guard-filter-marker"
    client = api(
        "https://itambox.example.com",
        token=token,
        session=_ErrorSession(),  # type: ignore[arg-type]
    )

    with pytest.raises(ReadOnlyResourceError) as read_only_error:
        client._request(
            "POST",
            "https://itambox.example.com/api/compliance/custody-receipts/",
            json_body={"password": body_secret},
            headers={"X-Secret": header_secret},
        )
    _assert_library_frames_exclude(read_only_error.value, token, body_secret, header_secret)

    with pytest.raises(ParameterValidationError) as filter_error:
        client.assets.assets.filter(brief=filter_secret)
    _assert_library_frames_exclude(filter_error.value, token, filter_secret)


def test_http_errors_sever_raw_urls_and_tokens_from_library_frames() -> None:
    from pyitambox import api
    from pyitambox.exceptions import RequestError

    token = "raw-url-token-marker"
    url_secret = "raw-url-query-marker"
    url = f"https://itambox.example.com/api/assets/assets/?token={url_secret}"
    client = api(
        "https://itambox.example.com",
        token=token,
        session=_ErrorSession(),  # type: ignore[arg-type]
    )

    with pytest.raises(RequestError) as captured:
        client._request("GET", url)

    assert url_secret not in str(captured.value)
    _assert_library_frames_exclude(captured.value, token, url_secret)


def test_typed_action_wrapper_severs_payloads_from_library_frames() -> None:
    from pyitambox import api
    from pyitambox.exceptions import RequestError

    token = "typed-action-token-marker"
    body_secret = "typed-action-body-marker"
    client = api(
        "https://itambox.example.com",
        token=token,
        session=_ErrorSession(),  # type: ignore[arg-type]
    )
    record = client.assets.assets.return_obj({"id": 1, "name": "asset"}, etag="etag")

    with pytest.raises(RequestError) as captured:
        record.checkout({"password": body_secret})

    _assert_library_frames_exclude(captured.value, token, body_secret)


def test_action_response_decoder_error_severs_raw_response_from_library_frames() -> None:
    from pyitambox import api

    secret = "action-response-marker"

    class ActionSession(_ErrorSession):
        def post(self, url: str, **kwargs: object) -> requests.Response:
            response = requests.Response()
            response.status_code = 200
            response.url = url
            response.headers["Content-Type"] = "application/json"
            response._content = f"bad-json-{secret}".encode()
            return response

    client = api(
        "https://itambox.example.com",
        session=ActionSession(),  # type: ignore[arg-type]
    )
    from pyitambox.exceptions import ContentError

    with pytest.raises(ContentError) as captured:
        client.assets.assets.action("restart")

    assert secret not in repr(captured.value.__dict__)
    assert captured.value.__context__ is None
    _assert_library_frames_exclude(captured.value, secret)


def test_file_extraction_error_severs_payload_from_library_frames() -> None:
    from pyitambox import api

    secret = "file-extraction-marker"

    class BadFile:
        @property
        def name(self) -> str:
            raise ValueError("invalid filename")

        def read(self) -> bytes:
            return b"content"

    client = api("https://itambox.example.com", session=_ErrorSession())  # type: ignore[arg-type]
    with pytest.raises(ValueError) as captured:
        client.assets.assets.create({"upload": BadFile(), "password": secret})

    _assert_library_frames_exclude(captured.value, secret)


def test_choices_format_error_severs_response_from_library_frames() -> None:
    from pyitambox import api

    secret = "choices-response-marker"

    class ChoicesSession(_ErrorSession):
        def options(self, url: str, **kwargs: object) -> requests.Response:
            response = requests.Response()
            response.status_code = 200
            response.url = url
            response._content = f'{{"actions":null,"secret":"{secret}"}}'.encode()
            return response

    client = api("https://itambox.example.com", session=ChoicesSession())  # type: ignore[arg-type]
    with pytest.raises(ValueError) as captured:
        client.assets.assets.choices()

    _assert_library_frames_exclude(captured.value, secret)


def test_successful_deep_record_construction_severs_values_from_library_frames() -> None:
    from pyitambox import api

    secret = "deep-record-marker"
    value: Any = secret
    for _ in range(2000):
        value = [value]

    class CreateSession(_ErrorSession):
        def post(self, url: str, **kwargs: object) -> requests.Response:
            response = requests.Response()
            response.status_code = 201
            response.url = url
            response.headers["Content-Type"] = "application/json"
            response._content = (
                b'{"id":1,"nested":'
                + b"[" * 2000
                + b'"'
                + secret.encode()
                + b'"'
                + b"]" * 2000
                + b"}"
            )
            return response

    client = api("https://itambox.example.com", session=CreateSession())  # type: ignore[arg-type]
    with pytest.raises(RecursionError) as captured:
        client.assets.assets.create({"unused": value})

    _assert_library_frames_exclude(captured.value, secret)


def test_initialization_and_detail_get_errors_sever_secrets_from_library_frames() -> None:
    from pyitambox import api
    from pyitambox.exceptions import RequestError

    secret = "initialization-marker"
    with pytest.raises(ValueError) as init_error:
        api(f"https://user:{secret}@itambox.example.com", token=secret)
    _assert_library_frames_exclude(init_error.value, secret)

    client = api(
        "https://itambox.example.com",
        token=secret,
        session=_ErrorSession(),  # type: ignore[arg-type]
    )
    with pytest.raises(RequestError) as get_error:
        client.assets.assets.get(secret)
    _assert_library_frames_exclude(get_error.value, secret)


def test_pagination_does_not_suspend_with_response_locals() -> None:
    import responses

    from pyitambox import api

    secret = "pagination-response-marker"
    first_url = "https://itambox.example.com/api/assets/assets/"
    second_url = f"{first_url}?start=1&token={secret}"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET,
            first_url,
            json={"count": 2, "next": second_url, "results": [{"id": 1, "name": secret}]},
        )
        mocked.add(responses.GET, second_url, json={"results": [{"id": 2}]}, status=500)
        record_set = api("https://itambox.example.com").assets.assets.all()
        assert next(record_set).id == 1
        assert not hasattr(record_set, "_iterator")
        with pytest.raises(Exception) as captured:
            next(record_set)

    _assert_library_frames_exclude(captured.value, secret)


def test_public_boundary_preserves_exception_type_attributes_and_signature() -> None:
    import inspect

    from pyitambox import api
    from pyitambox.core.response import public_boundary

    class CustomError(Exception):
        pass

    error = CustomError("safe")
    error.__traceback__ = None

    @public_boundary
    def fail(value: str, *, option: int = 1) -> None:
        raise error

    with pytest.raises(CustomError) as captured:
        fail("value", option=2)
    assert captured.value is error
    assert captured.value.__context__ is None
    assert str(inspect.signature(api("https://itambox.example.com").status)) == "() -> 'Any'"


def test_pagination_continues_through_empty_intermediate_pages() -> None:
    import responses

    from pyitambox import api

    first_url = "https://itambox.example.com/api/assets/assets/"
    second_url = f"{first_url}?start=1"
    third_url = f"{first_url}?start=2"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, first_url, json={"next": second_url, "results": [{"id": 1}]})
        mocked.add(responses.GET, second_url, json={"next": third_url, "results": []})
        mocked.add(responses.GET, third_url, json={"next": None, "results": [{"id": 2}]})
        record_set = api("https://itambox.example.com").assets.assets.all()
        assert [record.id for record in record_set] == [1, 2]
        assert len(mocked.calls) == 3


def test_pagination_len_drains_capped_pages_until_exact_count() -> None:
    import responses

    from pyitambox import api

    first_url = "https://itambox.example.com/api/assets/assets/"
    second_url = f"{first_url}?start=1"
    third_url = f"{first_url}?start=2"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET,
            first_url,
            json={"count": 1000, "count_capped": True, "next": second_url, "results": [{"id": 1}]},
        )
        mocked.add(
            responses.GET,
            second_url,
            json={"count": 2, "count_capped": False, "next": third_url, "results": [{"id": 2}]},
        )
        mocked.add(responses.GET, third_url, json={"next": None, "results": [{"id": 3}]})
        record_set = api("https://itambox.example.com").assets.assets.all()
        assert len(record_set) == 3
        assert len(mocked.calls) == 3


def test_pagination_preserves_valid_records_before_a_later_construction_error() -> None:
    import responses

    from pyitambox import api

    url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, url, json={"results": [{"id": 1}, {"id": 2}]})
        record_set = api("https://itambox.example.com").assets.assets.all()
        original = record_set.endpoint.return_obj

        def fail_second(values: dict[str, Any], *, etag: str | None = None) -> Any:
            if values["id"] == 2:
                raise ValueError("invalid record")
            return original(values, etag=etag)

        record_set.endpoint.return_obj = fail_second
        assert next(record_set).id == 1
        with pytest.raises(ValueError):
            next(record_set)


def test_pagination_len_drains_the_entire_final_page() -> None:
    import responses

    from pyitambox import api

    url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET,
            url,
            json={
                "count": 1000,
                "count_capped": True,
                "next": None,
                "results": [{"id": 1}, {"id": 2}, {"id": 3}],
            },
        )
        record_set = api("https://itambox.example.com").assets.assets.all()
        assert len(record_set) == 3
        assert [record.id for record in record_set] == [1, 2, 3]


def test_pagination_retries_a_record_after_construction_error() -> None:
    import responses

    from pyitambox import api

    url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, url, json={"results": [{"id": 1}, {"id": 2}, {"id": 3}]})
        record_set = api("https://itambox.example.com").assets.assets.all()
        original = record_set.endpoint.return_obj
        failed = False

        def fail_once(values: dict[str, Any], *, etag: str | None = None) -> Any:
            nonlocal failed
            if values["id"] == 2 and not failed:
                failed = True
                raise ValueError("invalid record")
            return original(values, etag=etag)

        record_set.endpoint.return_obj = fail_once
        assert next(record_set).id == 1
        with pytest.raises(ValueError):
            next(record_set)
        assert next(record_set).id == 2
        assert next(record_set).id == 3


def test_stop_iteration_does_not_retain_raw_page_values() -> None:
    import responses

    from pyitambox import api

    secret = "stop-iteration-secret"
    url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, url, json={"results": [secret]})
        record_set = api("https://itambox.example.com").assets.assets.all()
        with pytest.raises(StopIteration) as captured:
            next(record_set)

    _assert_library_frames_exclude(captured.value, secret)


def test_deep_http_error_data_is_discarded_without_retaining_raw_values() -> None:
    import traceback

    import responses

    from pyitambox import api
    from pyitambox.exceptions import RequestError

    secret = "deep-error-response-secret"
    url = "https://itambox.example.com/api/status/"
    depth = 2000
    body = b"[" * depth + f'"{secret}"'.encode() + b"]" * depth
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, url, body=body, status=500)
        client = api("https://itambox.example.com", token=secret)
        with pytest.raises(RequestError) as captured:
            client.status()

    error = captured.value
    assert error.response_data is None
    assert secret not in str(error)
    rendered = "".join(traceback.format_exception(error))
    assert secret not in rendered
    traceback_entry = error.__traceback__
    while traceback_entry is not None:
        frame = traceback_entry.tb_frame
        assert "requests/" not in frame.f_code.co_filename
        if _is_library_filename(frame.f_code.co_filename):
            assert not any(
                isinstance(value, (requests.Response, requests.PreparedRequest))
                for value in frame.f_locals.values()
            )
        traceback_entry = traceback_entry.tb_next


def test_content_error_severs_raw_response_and_exception_context() -> None:
    import traceback

    import responses

    from pyitambox import api
    from pyitambox.core.query import Request
    from pyitambox.exceptions import ContentError

    secret = "content-error-response-secret"
    url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, url, body=f"token={secret}", status=200)
        client = api("https://itambox.example.com", token=secret)
        with pytest.raises(ContentError) as captured:
            Request(client, url).get()

    error = captured.value
    rendered = "".join(traceback.format_exception(error))
    assert error.__cause__ is None
    assert error.__context__ is None
    assert secret not in str(error)
    assert secret not in rendered
    assert not isinstance(error.__cause__, requests.RequestException)
    assert not isinstance(error.__context__, requests.RequestException)
    traceback_entry = error.__traceback__
    while traceback_entry is not None:
        if _is_library_filename(traceback_entry.tb_frame.f_code.co_filename):
            assert not any(
                isinstance(value, requests.Response)
                for value in traceback_entry.tb_frame.f_locals.values()
            )
        traceback_entry = traceback_entry.tb_next


def test_content_error_does_not_chain_its_own_json_decode_failure() -> None:
    import responses

    from pyitambox import api
    from pyitambox.core.query import Request
    from pyitambox.exceptions import ContentError

    url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, url, body="not-json", status=200)
        client = api("https://itambox.example.com")
        with pytest.raises(ContentError) as captured:
            Request(client, url).get()

    assert captured.value.__cause__ is None
    context = captured.value.__context__
    assert context is None or not isinstance(context, requests.RequestException)
