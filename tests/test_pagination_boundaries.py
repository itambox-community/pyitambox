from __future__ import annotations

import responses


def _page() -> dict[str, object]:
    return {
        "count": 1,
        "count_capped": False,
        "next": None,
        "previous": None,
        "results": [{"id": 1, "name": "Desk"}],
    }


def test_none_pagination_controls_are_ignored_in_keyset_requests() -> None:
    from pyitambox import api

    url = "https://itam.example.test/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, url, json=_page(), status=200)
        client = api("https://itam.example.test")

        list(client.assets.assets.all(limit=2, offset=None, start=None, brief=None))
        params = mocked.calls[0].request.params

    assert params == {"limit": "2", "start": "0"}


def test_none_offset_does_not_disable_explicit_non_none_start() -> None:
    from pyitambox import api

    url = "https://itam.example.test/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, url, json=_page(), status=200)
        client = api("https://itam.example.test")

        list(client.assets.assets.filter(status="active", start=9, offset=None))
        params = mocked.calls[0].request.params

    assert params == {"status": "active", "start": "9"}
