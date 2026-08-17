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
