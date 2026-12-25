from __future__ import annotations

import json

import pytest
import responses


def test_record_action_posts_to_detail_action_and_returns_mapping_shape() -> None:
    from pyitambox import api

    action_url = "https://itambox.example.com/api/assets/assets/7/checkout/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.POST,
            action_url,
            json={"status": "success", "message": "Asset checked out."},
            status=200,
        )
        client = api("https://itambox.example.com", token="opaque-token")
        record = client.assets.assets.return_obj({"id": 7, "name": "Laptop"})

        result = record.action(
            "checkout",
            method="POST",
            data={"holder_id": 9, "notes": "Loan"},
        )
        request = mocked.calls[0].request

    assert result == {"status": "success", "message": "Asset checked out."}
    assert request.method == "POST"
    assert request.url == action_url
    assert request.body == b'{"holder_id": 9, "notes": "Loan"}'
    assert "If-Match" not in request.headers


def test_record_action_can_send_explicit_current_etag_and_refresh_response_etag() -> None:
    from pyitambox import api

    action_url = "https://itambox.example.com/api/assets/assets/7/checkout/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.POST,
            action_url,
            json={"id": 7, "name": "Laptop"},
            headers={"ETag": 'W/"v2"'},
            status=200,
        )
        client = api("https://itambox.example.com", token="opaque-token")
        record = client.assets.assets.return_obj({"id": 7, "name": "Laptop"}, etag='W/"v1"')

        result = record.action("checkout", etag=True)
        request = mocked.calls[0].request

    assert result.id == 7
    assert result.etag == 'W/"v2"'
    assert record.etag == 'W/"v2"'
    assert request.headers["If-Match"] == 'W/"v1"'


def test_record_action_maps_json_list_items_with_ids_to_records() -> None:
    from pyitambox import api

    action_url = "https://itambox.example.com/api/assets/assets/7/checkout/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.POST,
            action_url,
            json=[{"id": 8, "name": "Dock"}, {"id": 9, "name": "Monitor"}],
            status=200,
        )
        client = api("https://itambox.example.com", token="opaque-token")
        record = client.assets.assets.return_obj({"id": 7, "name": "Laptop"})

        result = record.action("checkout")

    assert [item.id for item in result] == [8, 9]
    assert [item.name for item in result] == ["Dock", "Monitor"]


def test_record_action_preserves_plain_text_response() -> None:
    from pyitambox import api

    action_url = "https://itambox.example.com/api/assets/assets/7/checkout/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.POST,
            action_url,
            body="accepted",
            content_type="text/plain",
            status=200,
        )
        client = api("https://itambox.example.com", token="opaque-token")
        record = client.assets.assets.return_obj({"id": 7, "name": "Laptop"})

        result = record.action("checkout")

    assert result == "accepted"


def test_record_action_maps_no_content_to_none() -> None:
    from pyitambox import api

    action_url = "https://itambox.example.com/api/assets/assets/7/checkout/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.POST, action_url, status=204)
        client = api("https://itambox.example.com", token="opaque-token")
        record = client.assets.assets.return_obj({"id": 7, "name": "Laptop"})

        result = record.action("checkout")

    assert result is None


@pytest.mark.parametrize(
    (
        "app",
        "resource",
        "identifier",
        "action_name",
        "method",
        "payload",
        "response",
        "record_response",
        "status_code",
    ),
    [
        (
            "assets",
            "assets",
            7,
            "checkout",
            "POST",
            {"holder_id": 9},
            {"status": "success", "message": "ok"},
            False,
            200,
        ),
        (
            "assets",
            "assets",
            7,
            "checkin",
            "POST",
            {"notes": "done"},
            {"status": "success", "message": "ok"},
            False,
            200,
        ),
        (
            "extras",
            "webhook_deliveries",
            8,
            "redeliver",
            "POST",
            None,
            {"id": 80, "delivery_id": "delivery-80"},
            True,
            202,
        ),
        (
            "extras",
            "webhook_endpoints",
            9,
            "test",
            "POST",
            None,
            {"id": 90, "delivery_id": "delivery-90"},
            True,
            202,
        ),
        (
            "procurement",
            "purchase_orders",
            10,
            "approve",
            "POST",
            None,
            {"message": "approved"},
            False,
            200,
        ),
        (
            "procurement",
            "purchase_orders",
            10,
            "cancel",
            "POST",
            None,
            {"message": "cancelled"},
            False,
            200,
        ),
        (
            "procurement",
            "purchase_orders",
            10,
            "order",
            "POST",
            None,
            {"message": "ordered"},
            False,
            200,
        ),
        (
            "procurement",
            "purchase_orders",
            10,
            "receive",
            "POST",
            {"line_quantities": {"12": 3}},
            {"message": "received"},
            False,
            200,
        ),
        (
            "procurement",
            "purchase_orders",
            10,
            "reopen",
            "POST",
            None,
            {"message": "reopened"},
            False,
            200,
        ),
        (
            "subscriptions",
            "subscriptions",
            11,
            "cancel",
            "POST",
            {"reason": "budget"},
            {"id": 11, "name": "SaaS", "status": "cancelled"},
            True,
            200,
        ),
        (
            "subscriptions",
            "subscriptions",
            11,
            "renew",
            "POST",
            {"renewal_date": "2027-01-01"},
            {"id": 11, "name": "SaaS", "status": "active"},
            True,
            200,
        ),
        (
            "subscriptions",
            "subscriptions",
            11,
            "resume",
            "POST",
            None,
            {"id": 11, "name": "SaaS", "status": "active"},
            True,
            200,
        ),
        (
            "subscriptions",
            "subscriptions",
            11,
            "status",
            "PATCH",
            {"status": "suspended"},
            {"id": 11, "name": "SaaS", "status": "suspended"},
            True,
            200,
        ),
        (
            "subscriptions",
            "subscriptions",
            11,
            "suspend",
            "POST",
            None,
            {"id": 11, "name": "SaaS", "status": "suspended"},
            True,
            200,
        ),
    ],
)
def test_typed_lifecycle_wrappers_match_schema_actions(
    app: str,
    resource: str,
    identifier: int,
    action_name: str,
    method: str,
    payload: dict[str, object] | None,
    response: dict[str, object],
    record_response: bool,
    status_code: int,
) -> None:
    from pyitambox import api

    action_url = (
        f"https://itambox.example.com/api/{app}/{resource.replace('_', '-')}/{identifier}/"
        f"{action_name}/"
    )
    with responses.RequestsMock() as mocked:
        mocked.add(responses.Response(method, action_url, json=response, status=status_code))
        client = api("https://itambox.example.com", token="opaque-token")
        endpoint = getattr(getattr(client, app), resource)
        record = endpoint.return_obj({"id": identifier, "name": "Target"})

        wrapper = getattr(record, "set_status" if action_name == "status" else action_name)
        result = wrapper(data=payload) if payload is not None else wrapper()
        request = mocked.calls[0].request

    assert request.method == method
    assert request.url == action_url
    if payload is None:
        assert request.body in (None, b"")
    else:
        assert json.loads(request.body) == payload
    if record_response:
        assert result.id == response["id"]
    else:
        assert result == response


@pytest.mark.parametrize(
    (
        "app",
        "resource",
        "identifier",
        "action_name",
        "wrapper_name",
        "method",
        "payload",
        "response",
        "record_response",
        "status_code",
    ),
    [
        (
            "assets",
            "asset_disposals",
            20,
            "cancel",
            "cancel",
            "POST",
            {"reason": "logged in error"},
            {"id": 20, "status": "cancelled"},
            True,
            200,
        ),
        (
            "assets",
            "asset_types",
            30,
            "apply-category-defaults",
            "apply_category_defaults",
            "POST",
            {"category": 5},
            {"fields": {"warranty_months": 36}},
            False,
            200,
        ),
        (
            "assets",
            "asset_types",
            30,
            "apply-category-defaults-preview",
            "apply_category_defaults_preview",
            "POST",
            {"category": 5},
            {"fields": {"warranty_months": 36}},
            False,
            200,
        ),
        (
            "assets",
            "asset_types",
            30,
            "composition",
            "composition",
            "PUT",
            {"components": [{"asset_type": 7, "quantity": 2}]},
            {"components": [{"asset_type": 7, "quantity": 2}]},
            False,
            200,
        ),
        (
            "assets",
            "asset_types",
            30,
            "composition-preview",
            "composition_preview",
            "POST",
            {"components": [{"asset_type": 7, "quantity": 2}]},
            {"components": [{"asset_type": 7, "quantity": 2}]},
            False,
            200,
        ),
        (
            "assets",
            "asset_types",
            30,
            "specification-definition",
            "specification_definition",
            "GET",
            None,
            {"fields": []},
            False,
            200,
        ),
        (
            "assets",
            "categories",
            40,
            "default-fieldsets",
            "default_fieldsets",
            "GET",
            None,
            {"fieldsets": [1, 2]},
            False,
            200,
        ),
        (
            "assets",
            "categories",
            40,
            "default-fieldsets",
            "replace_default_fieldsets",
            "PUT",
            {"fieldsets": [1, 2, 3]},
            {"fieldsets": [1, 2, 3]},
            False,
            200,
        ),
        (
            "extras",
            "custom_field_choice_sets",
            50,
            "choices",
            "choices",
            "POST",
            {"value": "red", "label": "Red"},
            {"id": 51, "value": "red", "label": "Red"},
            True,
            201,
        ),
        (
            "extras",
            "custom_field_choice_sets",
            50,
            "deprecate",
            "deprecate",
            "POST",
            None,
            {"id": 50, "status": "deprecated"},
            True,
            200,
        ),
        (
            "extras",
            "custom_field_choice_sets",
            50,
            "reorder",
            "reorder",
            "POST",
            {"order": [3, 1, 2]},
            {"id": 50, "order": [3, 1, 2]},
            True,
            200,
        ),
        (
            "extras",
            "custom_field_choices",
            60,
            "deprecate",
            "deprecate",
            "POST",
            None,
            {"id": 60, "status": "deprecated"},
            True,
            200,
        ),
        (
            "assets",
            "assets",
            7,
            "specification-history/cleanup-preview",
            "specification_history_cleanup_preview",
            "POST",
            {"older_than_days": 90},
            {"entries": [1, 2]},
            False,
            200,
        ),
        (
            "assets",
            "assets",
            7,
            "specification-history/cleanup",
            "specification_history_cleanup",
            "POST",
            {"older_than_days": 90},
            {"cleaned": 3},
            False,
            200,
        ),
        (
            "assets",
            "asset_types",
            30,
            "specification-history/cleanup-preview",
            "specification_history_cleanup_preview",
            "POST",
            None,
            {"entries": []},
            False,
            200,
        ),
        (
            "assets",
            "asset_types",
            30,
            "specification-history/cleanup",
            "specification_history_cleanup",
            "POST",
            None,
            {"cleaned": 0},
            False,
            200,
        ),
    ],
)
def test_beta6_typed_action_wrappers_match_schema_actions(
    app: str,
    resource: str,
    identifier: int,
    action_name: str,
    wrapper_name: str,
    method: str,
    payload: dict[str, object] | None,
    response: dict[str, object],
    record_response: bool,
    status_code: int,
) -> None:
    from pyitambox import api

    action_url = (
        f"https://itambox.example.com/api/{app}/{resource.replace('_', '-')}/{identifier}/"
        f"{action_name}/"
    )
    with responses.RequestsMock() as mocked:
        mocked.add(responses.Response(method, action_url, json=response, status=status_code))
        client = api("https://itambox.example.com", token="opaque-token")
        endpoint = getattr(getattr(client, app), resource)
        record = endpoint.return_obj({"id": identifier, "name": "Target"})

        wrapper = getattr(record, wrapper_name)
        result = wrapper(data=payload) if payload is not None else wrapper()
        request = mocked.calls[0].request

    assert request.method == method
    assert request.url == action_url
    if payload is None:
        assert request.body in (None, b"")
    else:
        assert json.loads(request.body) == payload
    if record_response:
        assert result.id == response["id"]
    else:
        assert result == response


def test_collection_action_posts_without_record_id_and_returns_a_record() -> None:
    from pyitambox import api

    action_url = "https://itambox.example.com/api/assets/asset-types/create-preview/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.POST, action_url, json={"id": 31, "model": "Draft"}, status=201)
        client = api("https://itambox.example.com", token="opaque-token")

        result = client.assets.asset_types.action("create-preview", data={"category": 5})
        request = mocked.calls[0].request

    assert result.id == 31
    assert request.method == "POST"
    assert request.url == action_url
    assert json.loads(request.body) == {"category": 5}


def test_collection_action_returns_none_on_no_content() -> None:
    from pyitambox import api

    action_url = "https://itambox.example.com/api/assets/asset-types/create-preview/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.POST, action_url, status=204)
        client = api("https://itambox.example.com", token="opaque-token")

        result = client.assets.asset_types.action("create-preview", data={"category": 5})
        request = mocked.calls[0].request

    assert result is None
    assert request.url == action_url


def test_collection_action_rejects_unsupported_http_method() -> None:
    from pyitambox import api
    from pyitambox.exceptions import ParameterValidationError

    client = api("https://itambox.example.com", token="opaque-token")

    with pytest.raises(ParameterValidationError):
        client.assets.asset_types.action("create-preview", method="TRACE")


@pytest.mark.parametrize(
    "bad_name",
    [
        "",
        "/leading",
        "trailing/",
        "../escape",
        "a//b",
        ".",
        "..",
        "two words",
        "query?x=1",
        "fragment#x",
        "braced/{id}",
    ],
)
def test_action_paths_reject_unsafe_segments(bad_name: str) -> None:
    from pyitambox import api
    from pyitambox.exceptions import ParameterValidationError

    client = api("https://itambox.example.com", token="opaque-token")
    record = client.assets.assets.return_obj({"id": 7})

    with pytest.raises(ParameterValidationError):
        record.action(bad_name)
    with pytest.raises(ParameterValidationError):
        client.assets.asset_types.action(bad_name)
