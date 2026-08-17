from __future__ import annotations

import json

import pytest
import responses


def test_record_action_posts_to_detail_action_and_returns_mapping_shape() -> None:
    from pyitambox import api

    action_url = "https://itam.example.test/api/assets/assets/7/checkout/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.POST,
            action_url,
            json={"status": "success", "message": "Asset checked out."},
            status=200,
        )
        client = api("https://itam.example.test", token="opaque-token")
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

    action_url = "https://itam.example.test/api/assets/assets/7/checkout/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.POST,
            action_url,
            json={"id": 7, "name": "Laptop"},
            headers={"ETag": 'W/"v2"'},
            status=200,
        )
        client = api("https://itam.example.test", token="opaque-token")
        record = client.assets.assets.return_obj({"id": 7, "name": "Laptop"}, etag='W/"v1"')

        result = record.action("checkout", etag=True)
        request = mocked.calls[0].request

    assert result.id == 7
    assert result.etag == 'W/"v2"'
    assert record.etag == 'W/"v2"'
    assert request.headers["If-Match"] == 'W/"v1"'


def test_record_action_maps_json_list_items_with_ids_to_records() -> None:
    from pyitambox import api

    action_url = "https://itam.example.test/api/assets/assets/7/checkout/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.POST,
            action_url,
            json=[{"id": 8, "name": "Dock"}, {"id": 9, "name": "Monitor"}],
            status=200,
        )
        client = api("https://itam.example.test", token="opaque-token")
        record = client.assets.assets.return_obj({"id": 7, "name": "Laptop"})

        result = record.action("checkout")

    assert [item.id for item in result] == [8, 9]
    assert [item.name for item in result] == ["Dock", "Monitor"]


def test_record_action_preserves_plain_text_response() -> None:
    from pyitambox import api

    action_url = "https://itam.example.test/api/assets/assets/7/checkout/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.POST,
            action_url,
            body="accepted",
            content_type="text/plain",
            status=200,
        )
        client = api("https://itam.example.test", token="opaque-token")
        record = client.assets.assets.return_obj({"id": 7, "name": "Laptop"})

        result = record.action("checkout")

    assert result == "accepted"


def test_record_action_maps_no_content_to_none() -> None:
    from pyitambox import api

    action_url = "https://itam.example.test/api/assets/assets/7/checkout/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.POST, action_url, status=204)
        client = api("https://itam.example.test", token="opaque-token")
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
        f"https://itam.example.test/api/{app}/{resource.replace('_', '-')}/{identifier}/"
        f"{action_name}/"
    )
    with responses.RequestsMock() as mocked:
        mocked.add(responses.Response(method, action_url, json=response, status=status_code))
        client = api("https://itam.example.test", token="opaque-token")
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
