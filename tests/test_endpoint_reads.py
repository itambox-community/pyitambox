from __future__ import annotations

import pytest
import responses


def test_all_query_is_lazy_until_iteration() -> None:
    from pyitambox import api

    with responses.RequestsMock() as mocked:
        client = api("https://itambox.example.com", token="opaque-token")
        record_set = client.assets.assets.all()

        assert len(mocked.calls) == 0
        assert record_set is not None


def test_keyset_iteration_fetches_first_page_and_parses_records() -> None:
    from pyitambox import api

    url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET,
            url,
            json={
                "count": 1,
                "count_capped": False,
                "next": None,
                "previous": None,
                "results": [{"id": 7, "name": "Laptop", "status": None}],
            },
            status=200,
        )
        client = api("https://itambox.example.com", token="opaque-token")

        records = list(client.assets.assets.all(limit=2))
        request = mocked.calls[0].request

    assert len(records) == 1
    assert records[0].id == 7
    assert records[0].name == "Laptop"
    assert request.params == {"limit": "2", "start": "0"}
    assert request.headers["Authorization"] == "Token opaque-token"


def test_keyset_iteration_follows_server_next_and_preserves_filter_query() -> None:
    from pyitambox import api

    url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET,
            url,
            json={
                "count": None,
                "count_capped": True,
                "next": "/api/assets/assets/?status=active&limit=1&start=37",
                "previous": None,
                "results": [{"id": 7, "name": "Laptop"}],
            },
            status=200,
        )
        mocked.add(
            responses.GET,
            "https://itambox.example.com/api/assets/assets/?status=active&limit=1&start=37",
            json={
                "count": None,
                "count_capped": True,
                "next": None,
                "previous": "/api/assets/assets/?status=active&limit=1&start=37",
                "results": [{"id": 37, "name": "Dock"}],
            },
            status=200,
        )
        client = api("https://itambox.example.com", token="opaque-token")

        records = list(client.assets.assets.all(status="active", limit=1))
        call_count = len(mocked.calls)
        first_params = mocked.calls[0].request.params
        second_url = mocked.calls[1].request.url

    assert [record.id for record in records] == [7, 37]
    assert call_count == 2
    assert first_params == {
        "status": "active",
        "limit": "1",
        "start": "0",
    }
    assert second_url == (
        "https://itambox.example.com/api/assets/assets/?status=active&limit=1&start=37"
    )


def test_start_and_offset_conflict_is_rejected_before_network_io() -> None:
    from pyitambox import api
    from pyitambox.exceptions import ParameterValidationError

    with responses.RequestsMock() as mocked:
        client = api("https://itambox.example.com", token="opaque-token")

        with pytest.raises(ParameterValidationError, match="mutually exclusive"):
            client.assets.assets.all(limit=2, start=0, offset=2)

        assert len(mocked.calls) == 0


def test_filter_combines_freeform_query_named_filters_and_controls() -> None:
    from pyitambox import api

    url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET,
            url,
            json={
                "count": 1,
                "count_capped": False,
                "next": None,
                "previous": None,
                "results": [{"id": 7, "name": "Laptop"}],
            },
            status=200,
        )
        client = api("https://itambox.example.com", token="opaque-token")

        records = list(client.assets.assets.filter("laptop", status="active", limit=5))
        params = mocked.calls[0].request.params

    assert [record.id for record in records] == [7]
    assert params == {
        "q": "laptop",
        "status": "active",
        "limit": "5",
        "start": "0",
    }


def test_explicit_offset_fetches_one_page_without_start_or_next_follow() -> None:
    from pyitambox import api

    url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET,
            url,
            json={
                "count": 99,
                "count_capped": False,
                "next": "https://itambox.example.com/api/assets/assets/?offset=4&limit=2",
                "previous": None,
                "results": [{"id": 4, "name": "Monitor"}],
            },
            status=200,
        )
        client = api("https://itambox.example.com", token="opaque-token")

        records = list(client.assets.assets.all(limit=2, offset=4))
        params = mocked.calls[0].request.params
        call_count = len(mocked.calls)

    assert [record.id for record in records] == [4]
    assert params == {"limit": "2", "offset": "4"}
    assert call_count == 1


def test_get_by_id_returns_record_with_detail_etag_and_maps_404_to_none() -> None:
    from pyitambox import api

    detail_url = "https://itambox.example.com/api/assets/assets/7/"
    missing_url = "https://itambox.example.com/api/assets/assets/404/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET,
            detail_url,
            json={"id": 7, "name": "Laptop"},
            headers={"ETag": '"asset-v7"'},
            status=200,
        )
        mocked.add(responses.GET, missing_url, json={"detail": "not found"}, status=404)
        client = api("https://itambox.example.com", token="opaque-token")

        record = client.assets.assets.get(7)
        missing = client.assets.assets.get(404)

        first_url = mocked.calls[0].request.url

    assert record.id == 7
    assert record.etag == '"asset-v7"'
    assert missing is None
    assert first_url == detail_url


def test_get_by_unique_filter_returns_one_and_rejects_multiple_results() -> None:
    from pyitambox import api

    url = "https://itambox.example.com/api/assets/assets/"
    one_page = {
        "count": 1,
        "count_capped": False,
        "next": None,
        "previous": None,
        "results": [{"id": 7, "name": "Laptop"}],
    }
    many_page = {
        "count": 2,
        "count_capped": False,
        "next": None,
        "previous": None,
        "results": [{"id": 7, "name": "Laptop"}, {"id": 8, "name": "Laptop"}],
    }
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, url, json=one_page, status=200)
        client = api("https://itambox.example.com", token="opaque-token")
        record = client.assets.assets.get(name="Laptop")
        unique_params = mocked.calls[0].request.params

    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, url, json=many_page, status=200)
        client = api("https://itambox.example.com", token="opaque-token")
        with pytest.raises(ValueError, match="more than one"):
            client.assets.assets.get(name="Laptop")

    assert record.id == 7
    assert unique_params == {"name": "Laptop", "start": "0"}


def test_exact_count_and_capped_count_contracts_are_explicit() -> None:
    from pyitambox import api

    url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET,
            url,
            json={
                "count": 12,
                "count_capped": False,
                "next": None,
                "previous": None,
                "results": [],
            },
            status=200,
        )
        client = api("https://itambox.example.com", token="opaque-token")
        record_set = client.assets.assets.all(limit=1)
        assert len(record_set) == 12

    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET,
            url,
            json={
                "count": 1000,
                "count_capped": True,
                "next": None,
                "previous": None,
                "results": [],
            },
            status=200,
        )
        client = api("https://itambox.example.com", token="opaque-token")
        record_set = client.assets.assets.all(limit=1)
        assert len(record_set) == 0


def test_endpoint_count_returns_filtered_server_count() -> None:
    from pyitambox import api

    url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET,
            url,
            json={
                "count": 42,
                "count_capped": False,
                "next": None,
                "previous": None,
                "results": [],
            },
            status=200,
        )
        client = api("https://itambox.example.com", token="opaque-token")

        result = client.assets.assets.count(status="active")
        params = mocked.calls[0].request.params

    assert result == 42
    assert params == {"status": "active", "limit": "1"}


def test_endpoint_count_raises_with_reported_lower_bound_when_capped() -> None:
    from pyitambox import api
    from pyitambox.exceptions import CountCappedError

    url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET,
            url,
            json={"count": 1000, "count_capped": True, "results": []},
            status=200,
        )
        client = api("https://itambox.example.com", token="opaque-token")

        with pytest.raises(CountCappedError) as error:
            client.assets.assets.count(status="active")

    assert error.value.lower_bound == 1000


def test_strict_filters_reject_unknown_parameter_before_collection_request() -> None:
    from pyitambox import api
    from pyitambox.exceptions import ParameterValidationError

    schema_url = "https://itambox.example.com/api/schema/openapi.json"
    collection_url = "https://itambox.example.com/api/assets/assets/"
    schema = {
        "openapi": "3.0.3",
        "paths": {
            "/api/assets/assets/": {"get": {"parameters": [{"name": "status", "in": "query"}]}}
        },
    }
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, schema_url, json=schema, status=200)
        client = api("https://itambox.example.com", token="opaque-token", strict_filters=True)

        with pytest.raises(ParameterValidationError, match="unknown_filter"):
            client.assets.assets.filter(status="active", unknown_filter="x")

        assert len(mocked.calls) == 1
        assert mocked.calls[0].request.url == schema_url
        assert not any(call.request.url == collection_url for call in mocked.calls)


def test_strict_filters_resolve_path_and_operation_parameter_refs() -> None:
    from pyitambox import api

    schema_url = "https://itambox.example.com/api/schema/openapi.json"
    collection_url = "https://itambox.example.com/api/assets/assets/"
    schema = {
        "openapi": "3.0.3",
        "components": {
            "parameters": {
                "Status": {"name": "status", "in": "query"},
                "Limit": {"name": "limit", "in": "query"},
                "Start": {"name": "start", "in": "query"},
            }
        },
        "paths": {
            "/api/assets/assets/": {
                "parameters": [{"$ref": "#/components/parameters/Status"}],
                "get": {
                    "parameters": [
                        {"$ref": "#/components/parameters/Limit"},
                        {"$ref": "#/components/parameters/Start"},
                        {"name": "status", "in": "query"},
                    ]
                },
            }
        },
    }
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, schema_url, json=schema, status=200)
        mocked.add(
            responses.GET,
            collection_url,
            json={
                "count": 1,
                "count_capped": False,
                "next": None,
                "previous": None,
                "results": [{"id": 7, "name": "Laptop"}],
            },
            status=200,
        )
        client = api("https://itambox.example.com", token="opaque-token", strict_filters=True)

        records = list(client.assets.assets.filter(status="active", limit=2))
        request = mocked.calls[1].request

    assert [record.id for record in records] == [7]
    assert request.params == {
        "status": "active",
        "limit": "2",
        "start": "0",
    }


def test_strict_filters_match_openapi_paths_when_api_is_mounted_under_subpath() -> None:
    from pyitambox import api

    schema_url = "https://itambox.example.com/prefix/api/schema/openapi.json"
    collection_url = "https://itambox.example.com/prefix/api/assets/assets/"
    schema = {
        "openapi": "3.0.3",
        "paths": {
            "/api/assets/assets/": {
                "get": {
                    "parameters": [
                        {"name": "limit", "in": "query"},
                        {"name": "start", "in": "query"},
                        {"name": "status", "in": "query"},
                    ]
                }
            }
        },
    }
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, schema_url, json=schema, status=200)
        mocked.add(
            responses.GET,
            collection_url,
            json={"count": 0, "count_capped": False, "next": None, "results": []},
            status=200,
        )
        client = api(
            "https://itambox.example.com/prefix",
            token="opaque-token",
            strict_filters=True,
        )

        assert list(client.assets.assets.filter(status="active", limit=1)) == []


def test_strict_filters_accept_the_beta6_specification_filter_on_assets() -> None:
    from pyitambox import api

    schema_url = "https://itambox.example.com/api/schema/openapi.json"
    collection_url = "https://itambox.example.com/api/assets/assets/"
    schema = {
        "openapi": "3.0.3",
        "paths": {
            "/api/assets/assets/": {
                "get": {
                    "parameters": [
                        {"name": "limit", "in": "query"},
                        {"name": "start", "in": "query"},
                        {"name": "specification", "in": "query"},
                    ]
                }
            }
        },
    }
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, schema_url, json=schema, status=200)
        mocked.add(
            responses.GET,
            collection_url,
            json={"count": 0, "count_capped": False, "next": None, "results": []},
            status=200,
        )
        client = api("https://itambox.example.com", token="opaque-token", strict_filters=True)

        assert list(client.assets.assets.filter(specification="ram=16gb")) == []


def test_strict_filters_accept_supplier_but_reject_the_retired_provider_name() -> None:
    from pyitambox import api
    from pyitambox.exceptions import ParameterValidationError

    schema_url = "https://itambox.example.com/api/schema/openapi.json"
    collection_url = "https://itambox.example.com/api/assets/warranties/"
    schema = {
        "openapi": "3.0.3",
        "paths": {
            "/api/assets/warranties/": {
                "get": {
                    "parameters": [
                        {"name": "limit", "in": "query"},
                        {"name": "start", "in": "query"},
                        {"name": "supplier", "in": "query"},
                    ]
                }
            }
        },
    }
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, schema_url, json=schema, status=200)
        mocked.add(
            responses.GET,
            collection_url,
            json={"count": 0, "count_capped": False, "next": None, "results": []},
            status=200,
        )
        client = api("https://itambox.example.com", token="opaque-token", strict_filters=True)

        assert list(client.assets.warranties.filter(supplier=3)) == []

        with pytest.raises(ParameterValidationError, match="provider"):
            client.assets.warranties.filter(provider=3)


def test_strict_filters_accept_the_beta6_suppliers_is_active_filter() -> None:
    from pyitambox import api

    schema_url = "https://itambox.example.com/api/schema/openapi.json"
    collection_url = "https://itambox.example.com/api/assets/suppliers/"
    schema = {
        "openapi": "3.0.3",
        "paths": {
            "/api/assets/suppliers/": {
                "get": {
                    "parameters": [
                        {"name": "limit", "in": "query"},
                        {"name": "start", "in": "query"},
                        {"name": "is_active", "in": "query"},
                    ]
                }
            }
        },
    }
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, schema_url, json=schema, status=200)
        mocked.add(
            responses.GET,
            collection_url,
            json={"count": 0, "count_capped": False, "next": None, "results": []},
            status=200,
        )
        client = api("https://itambox.example.com", token="opaque-token", strict_filters=True)

        assert list(client.assets.suppliers.filter(is_active=True)) == []
