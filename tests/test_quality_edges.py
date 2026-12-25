from __future__ import annotations

import io

import pytest
import responses


def test_api_and_app_validation_edges_are_explicit() -> None:
    from pyitambox import api

    client = api("https://itambox.example.com")
    assert client._headers() == {"Accept": "application/json"}
    assert repr(client.assets) == "App('assets')"

    with pytest.raises(ValueError, match="app name"):
        client.app("")
    with pytest.raises(AttributeError):
        client.assets.__getattr__("_private")
    with pytest.raises(ValueError, match="url"):
        api("")
    with pytest.raises(ValueError, match="scheme"):
        api("itambox.example.com")


def test_non_json_http_error_is_mapped_without_response_json() -> None:
    from pyitambox import api
    from pyitambox.core.query import Request
    from pyitambox.exceptions import ValidationError

    url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.PATCH, url, body="invalid", status=400)
        client = api("https://itambox.example.com", token="opaque-token")

        with pytest.raises(ValidationError) as raised:
            Request(client, url).patch({"name": "Desk"})

    assert raised.value.status_code == 400
    assert raised.value.response_data is None


def test_request_helpers_cover_non_mapping_tuple_files_and_action_verb_validation() -> None:
    from pyitambox import api
    from pyitambox.core.query import Request, extract_files

    assert extract_files("plain") == ("plain", None)
    upload = io.BytesIO(b"data")
    clean, files = extract_files({"upload": ("photo.txt", upload)})
    assert clean == {}
    assert files == {"upload": ("photo.txt", upload)}

    url = "https://itambox.example.com/api/assets/assets/7/ping/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, url, json={"ok": True}, status=200)
        client = api("https://itambox.example.com")
        response = Request(client, url).send("GET")
        with pytest.raises(ValueError, match="Unsupported action"):
            Request(client, url).send("TRACE")
        call_count = len(mocked.calls)

        assert response.data == '{"ok": true}'
        assert call_count == 1


def test_openapi_parameter_resolution_reports_invalid_references() -> None:
    from pyitambox import api

    endpoint = api("https://itambox.example.com").assets.assets
    with pytest.raises(ValueError, match="must be mappings"):
        endpoint._resolve_parameter([], {})
    with pytest.raises(ValueError, match="Only local"):
        endpoint._resolve_parameter({"$ref": "#/components/schemas/Thing"}, {})
    with pytest.raises(ValueError, match="Unknown OpenAPI"):
        endpoint._resolve_parameter(
            {"$ref": "#/components/parameters/Missing"},
            {"components": {"parameters": {}}},
        )


def test_strict_filter_requires_an_exact_collection_get_operation() -> None:
    from pyitambox import api

    schema_url = "https://itambox.example.com/api/schema/openapi.json"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, schema_url, json={"paths": {}}, status=200)
        client = api("https://itambox.example.com", strict_filters=True)

        with pytest.raises(ValueError, match="collection GET"):
            client.assets.assets.filter(status="active")
        call_count = len(mocked.calls)

    assert call_count == 1


def test_get_reraises_non_404_and_returns_none_for_non_mapping_success() -> None:
    from pyitambox import api
    from pyitambox.exceptions import RequestError

    detail_url = "https://itambox.example.com/api/assets/assets/7/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, detail_url, json={"detail": "broken"}, status=500)
        client = api("https://itambox.example.com")
        with pytest.raises(RequestError):
            client.assets.assets.get(7)

    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, detail_url, json=[{"id": 7}], status=200)
        client = api("https://itambox.example.com")
        assert client.assets.assets.get(7) is None
        assert len(mocked.calls) == 1


def test_filter_and_count_reject_multiple_freeform_arguments() -> None:
    from pyitambox import api
    from pyitambox.exceptions import ParameterValidationError

    endpoint = api("https://itambox.example.com").assets.assets
    with pytest.raises(ParameterValidationError, match="at most one"):
        endpoint.filter("one", "two")
    with pytest.raises(ParameterValidationError, match="at most one"):
        endpoint.count("one", "two")
    with pytest.raises(ParameterValidationError, match="mutually exclusive"):
        endpoint.filter(start=0, offset=1)


def test_count_supports_list_empty_mapping_and_freeform_query_shapes() -> None:
    from pyitambox import api

    url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, url, json=[{"id": 1}, {"id": 2}], status=200)
        mocked.add(responses.GET, url, json={}, status=200)
        mocked.add(responses.GET, url, json="not-a-count", status=200)
        client = api("https://itambox.example.com")

        list_count = client.assets.assets.count("laptop")
        empty_count = client.assets.assets.count()
        scalar_count = client.assets.assets.count()
        first_params = mocked.calls[0].request.params

    assert list_count == 2
    assert empty_count == 0
    assert scalar_count == 0
    assert first_params == {"q": "laptop", "limit": "1"}


def test_choices_rejects_unknown_options_shape() -> None:
    from pyitambox import api

    url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.OPTIONS, url, json={"actions": {}}, status=200)
        client = api("https://itambox.example.com")

        with pytest.raises(ValueError, match="Unexpected OPTIONS"):
            client.assets.assets.choices()
        call_count = len(mocked.calls)

    assert call_count == 1


def test_create_and_bulk_update_cover_wrapped_and_conflicting_payloads() -> None:
    from pyitambox import api
    from pyitambox.exceptions import ParameterValidationError

    url = "https://itambox.example.com/api/assets/assets/"
    endpoint = api("https://itambox.example.com").assets.assets
    with pytest.raises(ParameterValidationError, match="either"):
        endpoint.create({"name": "Desk"}, name="Chair")
    with pytest.raises(ParameterValidationError, match="non-empty"):
        endpoint.update([])
    with pytest.raises(ParameterValidationError, match="ID"):
        endpoint.update([{"etag": 'W/"v1"'}])
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET,
            f"{url}1/",
            json={"id": 1, "name": "Desk"},
            status=200,
        )
        with pytest.raises(ParameterValidationError, match="ETag"):
            endpoint.update([{"id": 1}])
        methods = [call.request.method for call in mocked.calls]

    assert methods == ["GET"]

    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.POST,
            url,
            json={"results": [{"id": 1, "name": "Desk"}]},
            status=201,
        )
        mocked.add(
            responses.PATCH,
            url,
            json={"id": 1, "name": "Desk 2"},
            status=200,
        )
        client = api("https://itambox.example.com")
        created = client.assets.assets.create(name="Desk")
        updated = client.assets.assets.update([{"id": 1, "etag": 'W/"v1"', "name": "Desk 2"}])

    assert created[0].id == 1
    assert updated.id == 1


def test_bulk_delete_validates_and_accepts_mapping_items() -> None:
    from pyitambox import api
    from pyitambox.exceptions import ParameterValidationError

    endpoint = api("https://itambox.example.com").assets.assets
    with pytest.raises(ParameterValidationError, match="non-empty"):
        endpoint.delete([])
    with pytest.raises(ParameterValidationError, match="ID"):
        endpoint.delete([{"etag": 'W/"v1"'}])
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.GET,
            "https://itambox.example.com/api/assets/assets/1/",
            json={"id": 1, "name": "Desk"},
            status=200,
        )
        with pytest.raises(ParameterValidationError, match="ETag"):
            endpoint.delete([{"id": 1}])
        methods = [call.request.method for call in mocked.calls]

    assert methods == ["GET"]

    url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.DELETE, url, json={}, status=200)
        result = endpoint.delete([{"id": 1, "etag": 'W/"v1"'}])
        request = mocked.calls[0].request

    assert result is True
    assert request.headers["If-Match"] == 'W/"v1"'


def test_record_set_handles_list_and_scalar_collection_payloads() -> None:
    from pyitambox import api

    url = "https://itambox.example.com/api/assets/assets/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, url, json=[{"id": 1, "name": "Desk"}], status=200)
        client = api("https://itambox.example.com")
        record_set = client.assets.assets.all()
        assert record_set.__length_hint__() == 0
        records = list(record_set)
        list_length = len(record_set)

    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, url, json="plain", status=200)
        client = api("https://itambox.example.com")
        scalar_set = client.assets.assets.all()
        scalar_records = list(scalar_set)
        scalar_length = len(scalar_set)
        scalar_call_count = len(mocked.calls)

    assert [record.id for record in records] == [1]
    assert list_length == 1
    assert scalar_records == []
    assert scalar_length == 1
    assert scalar_call_count == 1


def test_action_save_and_delete_validation_edges() -> None:
    from pyitambox import api
    from pyitambox.exceptions import ParameterValidationError, PreconditionRequiredError

    endpoint = api("https://itambox.example.com").assets.assets
    no_id = endpoint.return_obj({"name": "No ID"})
    no_id.name = "Changed"
    with pytest.raises(ParameterValidationError, match="record ID"):
        no_id.save()
    with pytest.raises(ParameterValidationError, match="record ID"):
        no_id.delete()

    record = endpoint.return_obj({"id": 7, "name": "Desk"})
    for kwargs in (
        {"name": ""},
        {"name": "../secret"},
        {"name": "ping", "method": "TRACE"},
        {"name": "ping", "etag": True},
        {"name": "ping", "etag": ""},
    ):
        with pytest.raises(ParameterValidationError):
            record.action(**kwargs)

    detail_url = "https://itambox.example.com/api/assets/assets/7/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, detail_url, json=[], status=200)
        record.name = "Updated"
        with pytest.raises(PreconditionRequiredError, match="ETag"):
            record.save()
        call_count = len(mocked.calls)

    assert call_count == 1


def test_save_accepts_empty_response_and_delete_requires_list_origin_etag() -> None:
    from pyitambox import api
    from pyitambox.exceptions import PreconditionRequiredError

    detail_url = "https://itambox.example.com/api/assets/assets/7/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.PATCH, detail_url, status=204)
        client = api("https://itambox.example.com")
        record = client.assets.assets.return_obj({"id": 7, "name": "Desk"}, etag='W/"v1"')
        record.name = "Updated"
        assert record.save() is record

    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, detail_url, json={"id": 7, "name": "Desk"}, status=200)
        client = api("https://itambox.example.com")
        record = client.assets.assets.return_obj({"id": 7, "name": "Desk"})
        with pytest.raises(PreconditionRequiredError, match="ETag"):
            record.delete()
        call_count = len(mocked.calls)

    assert call_count == 1


def test_record_fallback_repr_and_keyword_action_wrapper() -> None:
    from pyitambox import api

    url = "https://itambox.example.com/api/assets/assets/7/checkin/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.POST, url, json={"status": "ok"}, status=200)
        client = api("https://itambox.example.com")
        record = client.assets.assets.return_obj({"id": 7, "name": "Desk"})
        result = record.checkin(notes="done")
        call_count = len(mocked.calls)

    fallback = client.assets.assets.return_obj({"custom": "value"})
    assert result == {"status": "ok"}
    assert repr(fallback) == "Record(assets)"
    assert str(fallback) == "Record(assets)"
    assert call_count == 1


def test_redaction_covers_nested_sequences_and_explicit_messages() -> None:
    from pyitambox.exceptions import RequestError, redact

    value = {"items": [{"token": "secret"}, ("secret", "safe")], "plain": "secret"}
    redacted = redact(value, ("secret",))
    assert redacted == {
        "items": [{"token": "[REDACTED]"}, ("[REDACTED]", "safe")],
        "plain": "[REDACTED]",
    }

    error = RequestError(
        method="GET",
        url="https://itambox.example.com/?token=secret",
        status_code=400,
        message="custom secret",
        secrets=("secret",),
    )
    assert str(error) == "custom [REDACTED]"
