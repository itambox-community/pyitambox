from __future__ import annotations

import pytest
import requests


def test_transport_error_omits_prepared_request_and_header_material() -> None:
    from pyitambox import api
    from pyitambox.exceptions import TransportError

    class RaisingSession:
        def get(self, url: str, **kwargs: object) -> object:
            raise requests.RequestException(
                "PreparedRequest(method='GET', url='https://itam.example.test/api/status/', "
                "headers={'Authorization': 'Token super-secret', "
                "'Cookie': 'session=secret-cookie'})"
            )

    with pytest.raises(TransportError) as error:
        api(
            "https://itam.example.test",
            token="super-secret",
            session=RaisingSession(),  # type: ignore[arg-type]
        ).status()

    text = str(error.value)
    assert "super-secret" not in text
    assert "Authorization" not in text
    assert "Cookie" not in text
    assert "PreparedRequest" not in text
    assert "headers=" not in text
    assert "GET https://itam.example.test/api/status/" in text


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
            "https://itam.example.test",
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


def test_content_error_severs_raw_response_and_exception_context() -> None:
    import traceback

    import responses

    from pyitambox import api
    from pyitambox.core.query import Request
    from pyitambox.exceptions import ContentError

    secret = "content-error-response-secret"
    url = "https://itam.example.test/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, url, body=f"token={secret}", status=200)
        client = api("https://itam.example.test", token=secret)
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
        if traceback_entry.tb_frame.f_code.co_filename.endswith("/pyitambox/api.py"):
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

    url = "https://itam.example.test/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, url, body="not-json", status=200)
        client = api("https://itam.example.test")
        with pytest.raises(ContentError) as captured:
            Request(client, url).get()

    assert captured.value.__cause__ is None
    context = captured.value.__context__
    assert context is None or not isinstance(context, requests.RequestException)
