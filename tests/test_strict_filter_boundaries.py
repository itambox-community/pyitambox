from __future__ import annotations

import responses


def test_strict_filters_use_the_final_api_root_after_an_api_subpath() -> None:
    from pyitambox import api

    client = api("https://itambox.example.com/api/prefix", strict_filters=True)
    client._openapi_cache = {
        "paths": {
            "/api/assets/assets/": {
                "get": {
                    "parameters": [
                        {"in": "query", "name": "status"},
                        {"in": "query", "name": "start"},
                    ]
                }
            }
        }
    }
    request_url = "https://itambox.example.com/api/prefix/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET,
            request_url,
            json={
                "count": 1,
                "count_capped": False,
                "next": None,
                "previous": None,
                "results": [{"id": 1, "name": "Desk"}],
            },
            status=200,
        )

        records = list(client.assets.assets.all(status="active"))
        request = mocked.calls[0].request

    assert [record.id for record in records] == [1]
    assert request.url == request_url + "?status=active&start=0"
