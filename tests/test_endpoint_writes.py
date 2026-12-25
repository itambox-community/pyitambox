from __future__ import annotations

import json

import pytest
import responses


def test_record_save_patches_only_changes_with_etag_and_refreshes_record() -> None:
    from pyitambox import api

    detail_url = "https://itambox.example.com/api/assets/assets/7/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET,
            detail_url,
            json={"id": 7, "name": "Laptop", "status": "active"},
            headers={"ETag": 'W/"v1"'},
            status=200,
        )
        mocked.add(
            responses.PATCH,
            detail_url,
            json={"id": 7, "name": "Laptop", "status": "retired"},
            headers={"ETag": 'W/"v2"'},
            status=200,
        )
        client = api("https://itambox.example.com", token="opaque-token")
        record = client.assets.assets.get(7)
        record.status = "retired"

        result = record.save()
        patch_request = mocked.calls[1].request

    assert result is record
    assert record.status == "retired"
    assert record.etag == 'W/"v2"'
    assert patch_request.headers["If-Match"] == 'W/"v1"'
    assert patch_request.body == b'{"status": "retired"}'


def test_record_save_without_changes_returns_false_without_request() -> None:
    from pyitambox import api

    detail_url = "https://itambox.example.com/api/assets/assets/7/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET,
            detail_url,
            json={"id": 7, "name": "Laptop", "status": "active"},
            headers={"ETag": 'W/"v1"'},
            status=200,
        )
        client = api("https://itambox.example.com", token="opaque-token")
        record = client.assets.assets.get(7)

        result = record.save()

        call_count = len(mocked.calls)

    assert result is False
    assert call_count == 1


def test_list_origin_save_fetches_detail_etag_without_losing_local_changes() -> None:
    from pyitambox import api

    collection_url = "https://itambox.example.com/api/assets/assets/"
    detail_url = f"{collection_url}7/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET,
            collection_url,
            json={
                "count": 1,
                "count_capped": False,
                "next": None,
                "previous": None,
                "results": [{"id": 7, "name": "Laptop", "status": "active"}],
            },
            status=200,
        )
        mocked.add(
            responses.GET,
            detail_url,
            json={"id": 7, "name": "Laptop", "status": "active"},
            headers={"ETag": 'W/"v1"'},
            status=200,
        )
        mocked.add(
            responses.PATCH,
            detail_url,
            json={"id": 7, "name": "Laptop", "status": "retired"},
            headers={"ETag": 'W/"v2"'},
            status=200,
        )
        client = api("https://itambox.example.com", token="opaque-token")
        record = next(client.assets.assets.all())
        record.status = "retired"

        record.save()
        patch_request = mocked.calls[2].request

    assert patch_request.headers["If-Match"] == 'W/"v1"'
    assert patch_request.body == b'{"status": "retired"}'
    assert record.etag == 'W/"v2"'


def test_record_delete_uses_current_etag_and_accepts_no_content() -> None:
    from pyitambox import api

    detail_url = "https://itambox.example.com/api/assets/assets/7/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET,
            detail_url,
            json={"id": 7, "name": "Laptop"},
            headers={"ETag": 'W/"v1"'},
            status=200,
        )
        mocked.add(responses.DELETE, detail_url, status=204)
        client = api("https://itambox.example.com", token="opaque-token")
        record = client.assets.assets.get(7)

        result = record.delete()
        delete_request = mocked.calls[1].request

    assert result is True
    assert delete_request.headers["If-Match"] == 'W/"v1"'


def test_record_save_exposes_current_etag_on_stale_precondition() -> None:
    from pyitambox import api
    from pyitambox.exceptions import PreconditionFailedError

    detail_url = "https://itambox.example.com/api/assets/assets/7/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET,
            detail_url,
            json={"id": 7, "name": "Laptop", "status": "active"},
            headers={"ETag": 'W/"v1"'},
            status=200,
        )
        mocked.add(
            responses.PATCH,
            detail_url,
            json={"detail": "stale"},
            headers={"ETag": 'W/"v3"'},
            status=412,
        )
        client = api("https://itambox.example.com", token="opaque-token")
        record = client.assets.assets.get(7)
        record.status = "retired"

        with pytest.raises(PreconditionFailedError) as error:
            record.save()

    assert error.value.current_etag == 'W/"v3"'


def test_record_delete_exposes_distinct_precondition_required_error() -> None:
    from pyitambox import api
    from pyitambox.exceptions import PreconditionRequiredError

    detail_url = "https://itambox.example.com/api/assets/assets/7/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET,
            detail_url,
            json={"id": 7, "name": "Laptop"},
            headers={"ETag": 'W/"v1"'},
            status=200,
        )
        mocked.add(
            responses.DELETE,
            detail_url,
            json={"detail": "missing if-match"},
            status=428,
        )
        client = api("https://itambox.example.com", token="opaque-token")
        record = client.assets.assets.get(7)

        with pytest.raises(PreconditionRequiredError):
            record.delete()


def test_endpoint_create_returns_record_from_post_response() -> None:
    from pyitambox import api

    url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.POST,
            url,
            json={"id": 9, "name": "Desk"},
            headers={"ETag": 'W/"v9"'},
            status=201,
        )
        client = api("https://itambox.example.com", token="opaque-token")

        record = client.assets.assets.create(name="Desk")
        request = mocked.calls[0].request

    assert record.id == 9
    assert record.name == "Desk"
    assert record.etag == 'W/"v9"'
    assert request.body == b'{"name": "Desk"}'


def test_endpoint_create_accepts_bulk_payload_and_returns_records() -> None:
    from pyitambox import api

    url = "https://itambox.example.com/api/assets/assets/"
    payload = [{"name": "Desk"}, {"name": "Chair"}]
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.POST,
            url,
            json=[{"id": 9, "name": "Desk"}, {"id": 10, "name": "Chair"}],
            status=201,
        )
        client = api("https://itambox.example.com", token="opaque-token")

        records = client.assets.assets.create(payload)
        request = mocked.calls[0].request

    assert [record.id for record in records] == [9, 10]
    assert json.loads(request.body) == payload


def test_endpoint_bulk_update_sends_all_record_etags_and_changed_fields() -> None:
    from pyitambox import api

    url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.PATCH,
            url,
            json=[{"id": 1, "name": "Desk 2"}, {"id": 2, "name": "Chair 2"}],
            headers={"ETag": 'W/"bulk"'},
            status=200,
        )
        client = api("https://itambox.example.com", token="opaque-token")
        first = client.assets.assets.return_obj({"id": 1, "name": "Desk"}, etag='W/"v1"')
        second = client.assets.assets.return_obj({"id": 2, "name": "Chair"}, etag='W/"v2"')
        first.name = "Desk 2"
        second.name = "Chair 2"

        result = client.assets.assets.update([first, second])
        request = mocked.calls[0].request

    assert [record.id for record in result] == [1, 2]
    assert request.headers["If-Match"] == 'W/"v1",W/"v2"'
    assert json.loads(request.body) == [
        {"id": 1, "name": "Desk 2"},
        {"id": 2, "name": "Chair 2"},
    ]


def test_endpoint_bulk_delete_sends_ids_and_all_record_etags() -> None:
    from pyitambox import api

    url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.DELETE, url, status=204)
        client = api("https://itambox.example.com", token="opaque-token")
        first = client.assets.assets.return_obj({"id": 1, "name": "Desk"}, etag='W/"v1"')
        second = client.assets.assets.return_obj({"id": 2, "name": "Chair"}, etag='W/"v2"')

        result = client.assets.assets.delete([first, second])
        request = mocked.calls[0].request

    assert result is True
    assert request.headers["If-Match"] == 'W/"v1",W/"v2"'
    assert json.loads(request.body) == [{"id": 1}, {"id": 2}]


def test_bulk_mutations_reject_missing_etags_before_network_io() -> None:
    from pyitambox import api
    from pyitambox.exceptions import ParameterValidationError

    with responses.RequestsMock() as mocked:
        detail_url = "https://itambox.example.com/api/assets/assets/1/"
        mocked.add(responses.GET, detail_url, json={"id": 1, "name": "Desk"}, status=200)
        mocked.add(responses.GET, detail_url, json={"id": 1, "name": "Desk"}, status=200)
        client = api("https://itambox.example.com", token="opaque-token")
        record = client.assets.assets.return_obj({"id": 1, "name": "Desk"})

        with pytest.raises(ParameterValidationError, match="ETag"):
            client.assets.assets.update([record])
        with pytest.raises(ParameterValidationError, match="ETag"):
            client.assets.assets.delete([record])

        methods = [call.request.method for call in mocked.calls]

    assert methods == ["GET", "GET"]


def test_record_set_update_delegates_cached_records_to_bulk_endpoint() -> None:
    from pyitambox import api

    collection_url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET,
            collection_url,
            json={
                "count": 2,
                "count_capped": False,
                "next": None,
                "previous": None,
                "results": [{"id": 1, "name": "Desk"}, {"id": 2, "name": "Chair"}],
            },
            headers={"ETag": 'W/"collection"'},
            status=200,
        )
        mocked.add(
            responses.GET,
            f"{collection_url}1/",
            json={"id": 1, "name": "Desk"},
            headers={"ETag": 'W/"v1"'},
            status=200,
        )
        mocked.add(
            responses.GET,
            f"{collection_url}2/",
            json={"id": 2, "name": "Chair"},
            headers={"ETag": 'W/"v2"'},
            status=200,
        )
        mocked.add(
            responses.PATCH,
            collection_url,
            json=[{"id": 1, "name": "Desk 2"}, {"id": 2, "name": "Chair 2"}],
            status=200,
        )
        client = api("https://itambox.example.com", token="opaque-token")
        record_set = client.assets.assets.all()
        records = list(record_set)
        records[0].name = "Desk 2"
        records[1].name = "Chair 2"

        result = record_set.update()
        call_count = len(mocked.calls)

    assert [record.id for record in result] == [1, 2]
    assert call_count == 4


def test_record_set_delete_delegates_cached_records_to_bulk_endpoint() -> None:
    from pyitambox import api

    collection_url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET,
            collection_url,
            json={
                "count": 2,
                "count_capped": False,
                "next": None,
                "previous": None,
                "results": [{"id": 1, "name": "Desk"}, {"id": 2, "name": "Chair"}],
            },
            headers={"ETag": 'W/"collection"'},
            status=200,
        )
        mocked.add(
            responses.GET,
            f"{collection_url}1/",
            json={"id": 1, "name": "Desk"},
            headers={"ETag": 'W/"v1"'},
            status=200,
        )
        mocked.add(
            responses.GET,
            f"{collection_url}2/",
            json={"id": 2, "name": "Chair"},
            headers={"ETag": 'W/"v2"'},
            status=200,
        )
        mocked.add(responses.DELETE, collection_url, status=204)
        client = api("https://itambox.example.com", token="opaque-token")
        record_set = client.assets.assets.all()
        list(record_set)

        result = record_set.delete()
        call_count = len(mocked.calls)

    assert result is True
    assert call_count == 4
