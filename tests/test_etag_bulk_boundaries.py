from __future__ import annotations

import json

import pytest
import responses


def _page(results: list[dict[str, object]]) -> dict[str, object]:
    return {
        "count": len(results),
        "count_capped": False,
        "next": None,
        "previous": None,
        "results": results,
    }


def test_collection_and_bulk_response_etags_are_not_detail_etags() -> None:
    from pyitambox import api

    collection_url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET,
            collection_url,
            json=_page([{"id": 1, "name": "Desk"}]),
            headers={"ETag": 'W/"collection"'},
            status=200,
        )
        mocked.add(
            responses.PATCH,
            collection_url,
            json=[{"id": 1, "name": "Desk 2"}],
            headers={"ETag": 'W/"bulk"'},
            status=200,
        )
        client = api("https://itambox.example.com", token="opaque-token")
        listed = next(client.assets.assets.all())
        updated = client.assets.assets.update(
            [client.assets.assets.return_obj({"id": 1, "name": "Desk"}, etag='W/"v1"')]
        )
        call_count = len(mocked.calls)

    assert listed.etag is None
    assert updated[0].etag is None
    assert call_count == 2


def test_scalar_id_bulk_delete_fetches_each_detail_etag_before_one_mutation() -> None:
    from pyitambox import api

    collection_url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        for identifier, etag in ((1, 'W/"v1"'), (2, 'W/"v2"')):
            mocked.add(
                responses.GET,
                f"{collection_url}{identifier}/",
                json={"id": identifier, "name": f"Asset {identifier}"},
                headers={"ETag": etag},
                status=200,
            )
        mocked.add(responses.DELETE, collection_url, status=204)
        client = api("https://itambox.example.com", token="opaque-token")

        result = client.assets.assets.delete([1, 2])
        request = mocked.calls[2].request
        methods = [call.request.method for call in mocked.calls]

    assert result is True
    assert methods == ["GET", "GET", "DELETE"]
    assert request.headers["If-Match"] == 'W/"v1",W/"v2"'
    assert json.loads(request.body) == [{"id": 1}, {"id": 2}]


def test_list_origin_bulk_mutations_acquire_detail_etags_without_losing_changes() -> None:
    from pyitambox import api

    collection_url = "https://itambox.example.com/api/assets/assets/"
    detail_url = f"{collection_url}1/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET, collection_url, json=_page([{"id": 1, "name": "Desk"}]), status=200
        )
        mocked.add(
            responses.GET,
            detail_url,
            json={"id": 1, "name": "Desk"},
            headers={"ETag": 'W/"v1"'},
            status=200,
        )
        mocked.add(responses.PATCH, collection_url, json=[{"id": 1, "name": "Desk 2"}], status=200)
        mocked.add(
            responses.GET,
            f"{collection_url}2/",
            json={"id": 2, "name": "Chair"},
            headers={"ETag": 'W/"v2"'},
            status=200,
        )
        mocked.add(responses.DELETE, collection_url, status=204)
        client = api("https://itambox.example.com", token="opaque-token")

        record = next(client.assets.assets.all())
        record.name = "Desk 2"
        client.assets.assets.update([record])
        client.assets.assets.delete([{"id": 2, "name": "Chair"}])

        patch_request = mocked.calls[2].request
        delete_request = mocked.calls[4].request

    assert patch_request.headers["If-Match"] == 'W/"v1"'
    assert json.loads(patch_request.body) == [{"id": 1, "name": "Desk 2"}]
    assert delete_request.headers["If-Match"] == 'W/"v2"'


def test_supplied_etags_use_bulk_fast_path_without_detail_gets() -> None:
    from pyitambox import api

    collection_url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.PATCH, collection_url, json={"id": 1, "name": "Desk 2"}, status=200)
        mocked.add(responses.DELETE, collection_url, status=204)
        client = api("https://itambox.example.com", token="opaque-token")

        client.assets.assets.update([{"id": 1, "name": "Desk 2", "etag": 'W/"v1"'}])
        client.assets.assets.delete([{"id": 2, "etag": 'W/"v2"'}])
        calls = list(mocked.calls)

    assert [call.request.method for call in calls] == ["PATCH", "DELETE"]


def test_missing_detail_etag_fails_before_collection_mutation() -> None:
    from pyitambox import api
    from pyitambox.exceptions import ParameterValidationError

    collection_url = "https://itambox.example.com/api/assets/assets/"
    detail_url = f"{collection_url}1/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, detail_url, json={"id": 1, "name": "Desk"}, status=200)
        client = api("https://itambox.example.com", token="opaque-token")

        with pytest.raises(ParameterValidationError, match="ETag"):
            client.assets.assets.delete([1])

        assert [call.request.method for call in mocked.calls] == ["GET"]


def test_unsupported_bulk_items_raise_parameter_validation_errors() -> None:
    from pyitambox import api
    from pyitambox.exceptions import ParameterValidationError

    client = api("https://itambox.example.com")

    with pytest.raises(ParameterValidationError):
        client.assets.assets.update([1])
    with pytest.raises(ParameterValidationError):
        client.assets.assets.delete([object()])
