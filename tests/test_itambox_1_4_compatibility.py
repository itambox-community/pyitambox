from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import requests
import responses

ROOT = Path(__file__).parents[1]
FIXTURE_PATH = ROOT / "tests" / "fixtures" / "openapi_contract.json"
BASE_URL = "https://itambox.example.com"
COLLECTION_URL = f"{BASE_URL}/api/compliance/custody-receipts/"
DETAIL_URL = f"{COLLECTION_URL}7/"


def _contract() -> dict[str, Any]:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def _empty_page(results: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "count": len(results or []),
        "count_capped": False,
        "next": None,
        "previous": None,
        "results": results or [],
    }


def test_pinned_component_schemas_cover_the_1_3_baseline() -> None:
    contract = _contract()
    schemas = contract["component_schemas"]

    assert {
        "AssetResource",
        "AssetResourceRequest",
        "PatchedAssetResourceRequest",
        "CustodyReceipt",
        "LicenseSeatAssignment",
    } <= set(schemas)
    for name in ("AssetResource", "AssetResourceRequest", "PatchedAssetResourceRequest"):
        schema = schemas[name]
        assert schema["properties"]["asset_tag"]["default"] == ""
        assert "asset_tag" not in schema.get("required", [])
    assert schemas["LicenseSeatAssignment"]["properties"]["license"]["nullable"] is True
    receipt_properties = schemas["CustodyReceipt"]["properties"]
    assert "token" not in receipt_properties
    assert {"signature_provider", "signature_data", "evidence_version"} <= set(receipt_properties)
    assert contract["absent_component_schemas"] == [
        "CustodyReceiptRequest",
        "PatchedCustodyReceiptRequest",
    ]


def test_pinned_component_schemas_cover_the_1_4_0_discovery_and_webhook_surface() -> None:
    contract = _contract()
    schemas = contract["component_schemas"]

    assert set(schemas) == {
        "AssetResource",
        "AssetResourceRequest",
        "PatchedAssetResourceRequest",
        "CustodyReceipt",
        "LicenseSeatAssignment",
        "DiscoveryUpsertInputRequest",
        "DiscoveryItemRequest",
        "DiscoveryInstalledSoftwareRequest",
        "DiscoverySpecificationPatchRequest",
        "DiscoveryUpsertResponse",
        "DiscoverySummaryResponse",
        "DiscoveryResultResponse",
        "DiscoveryConflictResponse",
        "DiscoveryConflictCandidateResponse",
        "DiscoveryErrorResponse",
        "DiscoveryTenantResponse",
        "DiscoverySoftwareSummaryResponse",
        "ActionEnum",
        "ModeEnum",
        "SoftwareSyncModeEnum",
        "WebhookEndpoint",
        "WebhookEndpointRequest",
        "PatchedWebhookEndpointRequest",
        "WebhookDelivery",
        "WebhookPayloadProfileEnum",
        "WebhookPayloadFormatEnum",
        "Component",
        "ComponentRequest",
        "PatchedComponentRequest",
    }
    discovery_request = schemas["DiscoveryUpsertInputRequest"]
    assert discovery_request["required"] == ["items", "source"]
    properties = discovery_request["properties"]
    assert properties["source"]["minLength"] == 1
    assert properties["source"]["maxLength"] == 64
    assert properties["dry_run"] == {"type": "boolean", "default": False}
    assert properties["mode"]["allOf"] == [{"$ref": "#/components/schemas/ModeEnum"}]
    assert properties["mode"]["default"] == "upsert"
    assert properties["atomic"] == {"type": "boolean", "default": False}
    assert properties["software_sync_mode"]["allOf"] == [
        {"$ref": "#/components/schemas/SoftwareSyncModeEnum"}
    ]
    assert properties["software_sync_mode"]["default"] == "merge"
    assert properties["create_missing_catalog"] == {"type": "boolean", "default": False}
    assert properties["default_status"] == {"type": "string", "nullable": True}
    assert properties["items"]["items"] == {"$ref": "#/components/schemas/DiscoveryItemRequest"}
    assert properties["items"]["minItems"] == 1
    assert properties["items"]["maxItems"] == 200
    item_properties = schemas["DiscoveryItemRequest"]["properties"]
    assert item_properties["specification_patch"]["allOf"] == [
        {"$ref": "#/components/schemas/DiscoverySpecificationPatchRequest"}
    ]
    assert item_properties["installed_software"]["items"] == {
        "$ref": "#/components/schemas/DiscoveryInstalledSoftwareRequest"
    }
    assert schemas["DiscoverySpecificationPatchRequest"]["properties"]["clear"] == {
        "type": "array",
        "items": {"type": "string"},
        "nullable": True,
    }
    response = schemas["DiscoveryUpsertResponse"]
    assert response["required"] == ["atomic", "dry_run", "results", "source", "summary", "tenant"]
    assert response["properties"]["summary"] == {
        "$ref": "#/components/schemas/DiscoverySummaryResponse"
    }
    assert response["properties"]["tenant"] == {
        "$ref": "#/components/schemas/DiscoveryTenantResponse"
    }
    assert response["properties"]["results"]["items"] == {
        "$ref": "#/components/schemas/DiscoveryResultResponse"
    }
    assert schemas["DiscoverySummaryResponse"]["required"] == [
        "conflicts",
        "created",
        "errors",
        "skipped",
        "software_removed",
        "software_upserted",
        "total",
        "unchanged",
        "updated",
    ]
    assert schemas["DiscoveryResultResponse"]["properties"]["action"] == {
        "$ref": "#/components/schemas/ActionEnum"
    }
    assert schemas["ActionEnum"]["enum"] == [
        "create",
        "update",
        "unchanged",
        "skipped",
        "conflict",
        "error",
    ]
    assert schemas["ModeEnum"]["enum"] == ["upsert", "update_only"]
    assert schemas["SoftwareSyncModeEnum"]["enum"] == ["merge", "replace", "ignore"]

    endpoint = schemas["WebhookEndpoint"]
    assert {"payload_format_display", "payload_profile_display"} <= set(endpoint["required"])
    assert endpoint["properties"]["payload_format"]["allOf"] == [
        {"$ref": "#/components/schemas/WebhookPayloadFormatEnum"}
    ]
    assert endpoint["properties"]["payload_profile"]["allOf"] == [
        {"$ref": "#/components/schemas/WebhookPayloadProfileEnum"}
    ]
    assert endpoint["properties"]["payload_format_display"]["readOnly"] is True
    assert endpoint["properties"]["payload_profile_display"]["readOnly"] is True
    for name in ("WebhookEndpointRequest", "PatchedWebhookEndpointRequest"):
        assert {"payload_format", "payload_profile"} <= set(schemas[name]["properties"])
    delivery = schemas["WebhookDelivery"]
    snapshot_fields = (
        "target_payload_format",
        "target_payload_format_display",
        "target_payload_profile",
        "target_payload_profile_display",
    )
    assert set(snapshot_fields) <= set(delivery["required"])
    for name in snapshot_fields:
        assert delivery["properties"][name]["readOnly"] is True
    assert schemas["WebhookPayloadProfileEnum"]["enum"] == ["metadata", "summary", "detailed"]
    assert schemas["WebhookPayloadFormatEnum"]["enum"] == ["auto", "standard", "slack", "teams"]
    for name in ("Component", "ComponentRequest", "PatchedComponentRequest"):
        assert schemas[name]["properties"]["specs"] == {"nullable": True}


def test_contract_source_includes_the_authoritative_schema_digest() -> None:
    source = _contract()["source"]

    assert source["schema_sha256"] == (
        "d6bad9f045976bb6592894fdd46157fa9871ed6fd00b71707eabdaa0ed11363a"
    )


def test_generator_requires_all_pinned_component_schemas() -> None:
    import importlib.util

    script_path = ROOT / "scripts" / "update_openapi_contract.py"
    spec = importlib.util.spec_from_file_location("update_openapi_contract", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    document = {
        "openapi": "3.0.3",
        "info": {"version": "1.4.0"},
        "paths": {},
        "components": {"schemas": {}},
    }

    with pytest.raises(ValueError, match="Pinned component schemas"):
        module.build_contract(document, "source-sha", schema_sha256="schema-sha")


def test_generator_reproduces_compact_inventory_from_a_normalized_schema() -> None:
    import importlib.util

    script_path = ROOT / "scripts" / "update_openapi_contract.py"
    spec = importlib.util.spec_from_file_location("update_openapi_contract", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fixture = _contract()
    document = {
        "openapi": fixture["source"]["openapi"],
        "info": {"version": fixture["source"]["version"]},
        "paths": {},
        "components": {"schemas": fixture["component_schemas"]},
    }
    for resources in fixture["resources"].values():
        for resource in resources.values():
            for operation in resource.values():
                parameters = [{"name": name, "in": "query"} for name in operation["parameters"]]
                path_item: dict[str, Any] = {"parameters": parameters}
                path_item.update(
                    {method.lower(): {"parameters": []} for method in operation["methods"]}
                )
                document["paths"][operation["path"]] = path_item
    for action in [*fixture["actions"], *fixture["collection_actions"]]:
        path_item = document["paths"].setdefault(action["path"], {})
        path_item[action["method"].lower()] = {"parameters": []}

    regenerated = module.build_contract(
        document,
        fixture["source"]["sha"],
        schema_sha256=fixture["source"]["schema_sha256"],
    )

    assert regenerated == fixture


@responses.activate
def test_asset_list_and_detail_accept_an_empty_defaulted_asset_tag() -> None:
    from pyitambox import api

    collection_url = f"{BASE_URL}/api/assets/assets/"
    responses.add(responses.GET, collection_url, json=_empty_page([{"id": 7}]))
    responses.add(
        responses.GET,
        f"{collection_url}7/",
        json={"id": 7, "name": "Laptop"},
        headers={"ETag": '"asset-7"'},
    )
    client = api(BASE_URL)

    listed = next(client.assets.assets.all())
    detail = client.assets.assets.get(7)

    assert not hasattr(listed, "asset_tag")
    assert detail is not None
    assert not hasattr(detail, "asset_tag")


@responses.activate
def test_license_assignment_list_and_detail_preserve_a_null_license() -> None:
    from pyitambox import api

    collection_url = f"{BASE_URL}/api/licenses/assignments/"
    responses.add(
        responses.GET,
        collection_url,
        json=_empty_page([{"id": 11, "license": None, "asset": 7}]),
    )
    responses.add(
        responses.GET,
        f"{collection_url}11/",
        json={"id": 11, "license": None, "asset": 7},
    )
    client = api(BASE_URL)

    listed = next(client.licenses.assignments.all())
    detail = client.licenses.assignments.get(11)

    assert listed.license is None
    assert detail is not None
    assert detail.license is None


@responses.activate
def test_custody_receipt_reads_do_not_require_a_signing_token() -> None:
    from pyitambox import api

    receipt = {
        "id": 7,
        "accepted": True,
        "signature_provider": "internal",
        "signature_data": "sensitive-example",
        "evidence_version": 1,
    }
    responses.add(responses.GET, COLLECTION_URL, json=_empty_page([receipt]))
    responses.add(responses.GET, DETAIL_URL, json=receipt, headers={"ETag": '"receipt-7"'})
    client = api(BASE_URL)

    listed = next(client.compliance.custody_receipts.all())
    detail = client.compliance.custody_receipts.get(7)

    assert listed.signature_provider == "internal"
    assert detail is not None
    assert detail.evidence_version == 1
    assert not hasattr(detail, "token")
    assert detail.etag == '"receipt-7"'


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_all_four_collection_custody_receipt_writes_are_rejected_before_transport(
    method: str,
) -> None:
    from pyitambox import ReadOnlyResourceError, api
    from pyitambox.core.query import Request

    with responses.RequestsMock(assert_all_requests_are_fired=False) as mocked:
        client = api(BASE_URL)
        with pytest.raises(ReadOnlyResourceError, match="read-only"):
            Request(client, COLLECTION_URL).send(method, {"id": 7})
        assert len(mocked.calls) == 0


@pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE"])
def test_all_three_detail_custody_receipt_writes_are_rejected_before_transport(
    method: str,
) -> None:
    from pyitambox import ReadOnlyResourceError, api
    from pyitambox.core.query import Request

    with responses.RequestsMock(assert_all_requests_are_fired=False) as mocked:
        client = api(BASE_URL)
        with pytest.raises(ReadOnlyResourceError, match="read-only"):
            Request(client, DETAIL_URL).send(method, {"id": 7})
        assert len(mocked.calls) == 0


@pytest.mark.parametrize(
    ("operation", "expected_method"),
    [
        (lambda endpoint: endpoint.create(name="receipt"), "POST"),
        (lambda endpoint: endpoint.action("replace", method="PUT"), "PUT"),
        (lambda endpoint: endpoint.update([{"id": 7, "etag": '"v1"'}]), "PATCH"),
        (lambda endpoint: endpoint.delete([{"id": 7, "etag": '"v1"'}]), "DELETE"),
    ],
)
def test_high_level_collection_writes_fail_before_any_network_io(
    operation: Callable[[Any], Any], expected_method: str
) -> None:
    from pyitambox import ReadOnlyResourceError, api

    with responses.RequestsMock(assert_all_requests_are_fired=False) as mocked:
        client = api(f"{BASE_URL}/tenant")
        with pytest.raises(ReadOnlyResourceError) as error:
            operation(client.compliance.custody_receipts)
        assert error.value.method == expected_method
        assert len(mocked.calls) == 0


def test_high_level_detail_save_and_delete_fail_before_etag_acquisition() -> None:
    from pyitambox import ReadOnlyResourceError, api

    with responses.RequestsMock(assert_all_requests_are_fired=False) as mocked:
        client = api(BASE_URL)
        endpoint = client.compliance.custody_receipts
        record = endpoint.return_obj({"id": 7, "accepted": False})
        record.accepted = True

        with pytest.raises(ReadOnlyResourceError):
            record.save()
        with pytest.raises(ReadOnlyResourceError):
            record.delete()
        with pytest.raises(ReadOnlyResourceError):
            record.action("resign", method="POST")
        assert len(mocked.calls) == 0


@responses.activate
def test_read_only_guard_is_narrow_and_preserves_get_and_other_resources() -> None:
    from pyitambox import api

    responses.add(responses.GET, DETAIL_URL, json={"id": 7, "accepted": True})
    responses.add(
        responses.GET,
        f"{BASE_URL}/api/compliance/custody-receipts-archive/",
        json=_empty_page(),
    )
    responses.add(
        responses.POST,
        f"{BASE_URL}/api/assets/assets/",
        json={"id": 8, "name": "Desk"},
        status=201,
    )
    client = api(BASE_URL)

    assert client.compliance.custody_receipts.get(7) is not None
    assert list(client.compliance.endpoint("custody-receipts-archive").all()) == []
    assert client.assets.assets.create(name="Desk").id == 8
    assert [call.request.method for call in responses.calls] == ["GET", "GET", "POST"]


@responses.activate
def test_1_4_status_auth_and_openapi_discovery_use_read_only_mock_fixtures() -> None:
    from pyitambox import api

    schema = {"openapi": "3.0.3", "info": {"version": "1.4.0"}, "paths": {}}
    responses.add(responses.GET, f"{BASE_URL}/api/status/", json={"version": "1.4.0"})
    responses.add(responses.GET, f"{BASE_URL}/api/auth-check/", json={"authenticated": True})
    responses.add(responses.GET, f"{BASE_URL}/api/schema/openapi.json", json=schema)
    client = api(BASE_URL, token="opaque-token")

    assert client.status() == {"version": "1.4.0"}
    assert client.auth_check() == {"authenticated": True}
    assert client.openapi() is client.openapi()
    assert len(responses.calls) == 3


@responses.activate
def test_1_4_asset_keyset_offset_and_count_mock_fixtures() -> None:
    from pyitambox import CountCappedError, api

    collection_url = f"{BASE_URL}/api/assets/assets/"
    responses.add(
        responses.GET,
        collection_url,
        json={
            "count": 2,
            "count_capped": False,
            "next": f"{collection_url}?start=1&limit=1",
            "results": [{"id": 7, "asset_tag": ""}],
        },
    )
    responses.add(
        responses.GET,
        f"{collection_url}?start=1&limit=1",
        json=_empty_page([{"id": 8, "asset_tag": "A-8"}]),
    )
    responses.add(responses.GET, collection_url, json=_empty_page([{"id": 9}]))
    responses.add(responses.GET, collection_url, json={"count": 42, "count_capped": False})
    responses.add(responses.GET, collection_url, json={"count": 1000, "count_capped": True})
    client = api(BASE_URL)

    assert [record.id for record in client.assets.assets.all(limit=1)] == [7, 8]
    assert responses.calls[1].request.url == f"{collection_url}?start=1&limit=1"
    offset_client = api(BASE_URL, pagination="offset")
    assert [record.id for record in offset_client.assets.assets.all(offset=2, limit=1)] == [9]
    assert offset_client.assets.assets.count() == 42
    with pytest.raises(CountCappedError) as error:
        offset_client.assets.assets.count()
    assert error.value.lower_bound == 1000


def test_contract_records_the_1_4_0_discovery_upsert_collection_action() -> None:
    contract = _contract()

    discovery_actions = [
        action
        for action in contract["collection_actions"]
        if action["app"] == "assets" and action["resource"] == "discovery"
    ]
    assert discovery_actions == [
        {
            "app": "assets",
            "resource": "discovery",
            "name": "upsert",
            "method": "POST",
            "path": "/api/assets/discovery/upsert/",
        }
    ]
    assert "discovery" not in contract["resources"]["assets"]


@responses.activate
def test_discovery_upsert_action_posts_the_1_4_0_request_and_preserves_the_response() -> None:
    from pyitambox import api

    url = f"{BASE_URL}/api/assets/discovery/upsert/"
    response_payload = {
        "dry_run": True,
        "source": "mdm-example",
        "tenant": {"id": 3, "slug": "acme"},
        "atomic": False,
        "summary": {
            "total": 1,
            "created": 0,
            "updated": 1,
            "unchanged": 0,
            "skipped": 0,
            "conflicts": 0,
            "errors": 0,
            "software_upserted": 1,
            "software_removed": 0,
        },
        "results": [
            {
                "index": 0,
                "external_id": "ext-1",
                "serial_number": "SER-1",
                "action": "update",
                "matched_by": "external_id",
                "asset_id": 7,
                "asset_tag": "A-7",
                "changes": {"name": {"from": "Old", "to": "New"}},
                "specification_changes": {},
                "facts_updated": ["last_seen_at"],
                "software": {"created": 1, "updated": 0, "unchanged": 0, "removed": 0},
                "warnings": [],
                "conflict": None,
                "errors": None,
            }
        ],
    }
    responses.add(responses.POST, url, json=response_payload, status=200)
    request_payload = {
        "source": "mdm-example",
        "dry_run": True,
        "mode": "update_only",
        "software_sync_mode": "replace",
        "items": [
            {
                "external_id": "ext-1",
                "serial_number": "SER-1",
                "name": "New",
                "specification_patch": {"set": {"cpu": "M3"}, "clear": ["ram"]},
                "installed_software": [
                    {"name": "Example Agent", "version": "1.2.3"},
                ],
            }
        ],
    }
    client = api(BASE_URL, token="opaque-token")

    result = client.assets.discovery.action("upsert", data=request_payload)

    assert result == response_payload
    assert isinstance(result, dict)
    assert len(responses.calls) == 1
    request = responses.calls[0].request
    assert request.method == "POST"
    assert request.url == url
    assert json.loads(request.body) == request_payload
    assert request.headers["Authorization"] == "Token opaque-token"


@responses.activate
def test_discovery_upsert_conflict_response_is_surfaced_as_conflict_error() -> None:
    from pyitambox import ConflictError, api

    url = f"{BASE_URL}/api/assets/discovery/upsert/"
    conflict_payload = {
        "dry_run": False,
        "source": "mdm-example",
        "tenant": {"id": 3, "slug": "acme"},
        "atomic": True,
        "summary": {
            "total": 1,
            "created": 0,
            "updated": 0,
            "unchanged": 0,
            "skipped": 0,
            "conflicts": 1,
            "errors": 0,
            "software_upserted": 0,
            "software_removed": 0,
        },
        "results": [
            {
                "index": 0,
                "external_id": None,
                "serial_number": "SER-1",
                "action": "conflict",
                "matched_by": None,
                "asset_id": None,
                "asset_tag": None,
                "changes": {},
                "specification_changes": {},
                "facts_updated": [],
                "software": None,
                "warnings": [],
                "conflict": {
                    "code": "ambiguous_serial_number",
                    "detail": "serial number matched more than one asset",
                    "candidates": [
                        {"asset_id": 7, "asset_tag": "A-7", "matched_on": "serial_number"}
                    ],
                },
                "errors": None,
            }
        ],
    }
    responses.add(responses.POST, url, json=conflict_payload, status=409)
    client = api(BASE_URL, token="opaque-token")

    with pytest.raises(ConflictError) as error:
        client.assets.discovery.action("upsert", data={"source": "mdm-example", "items": [{}]})

    assert error.value.status_code == 409
    assert error.value.data == conflict_payload
    assert "Token opaque-token" not in str(error.value)


@responses.activate
def test_webhook_endpoint_records_and_requests_preserve_payload_profile_and_format() -> None:
    from pyitambox import api

    collection_url = f"{BASE_URL}/api/extras/webhook-endpoints/"
    endpoint = {
        "id": 4,
        "name": "Ops",
        "url": "https://hooks.example.com/ops",
        "target_url": "https://hooks.example.com/ops",
        "http_method_display": "POST",
        "payload_profile": "summary",
        "payload_profile_display": "Curated summary",
        "payload_format": "slack",
        "payload_format_display": "Slack Block Kit",
        "created_at": "2027-01-01T10:00:00Z",
        "updated_at": "2027-01-01T10:00:00Z",
    }
    responses.add(responses.GET, collection_url, json=_empty_page([endpoint]))
    responses.add(
        responses.GET,
        f"{collection_url}4/",
        json=endpoint,
        headers={"ETag": '"webhook-4"'},
    )
    responses.add(
        responses.POST,
        collection_url,
        json={**endpoint, "payload_profile": "detailed", "payload_format": "teams"},
        status=201,
    )
    client = api(BASE_URL)

    listed = next(client.extras.webhook_endpoints.all())
    detail = client.extras.webhook_endpoints.get(4)
    created = client.extras.webhook_endpoints.create(
        name="Ops",
        target_url="https://hooks.example.com/ops",
        payload_profile="detailed",
        payload_format="teams",
    )

    assert listed.payload_profile == "summary"
    assert listed.payload_profile_display == "Curated summary"
    assert listed.payload_format == "slack"
    assert listed.payload_format_display == "Slack Block Kit"
    assert detail is not None
    assert detail.payload_profile == "summary"
    assert detail.payload_format == "slack"
    assert created is not None
    assert created.payload_profile == "detailed"
    assert created.payload_format == "teams"
    create_request = responses.calls[-1].request
    assert json.loads(create_request.body) == {
        "name": "Ops",
        "target_url": "https://hooks.example.com/ops",
        "payload_profile": "detailed",
        "payload_format": "teams",
    }


@responses.activate
def test_webhook_delivery_records_preserve_the_payload_snapshot_fields() -> None:
    from pyitambox import api

    collection_url = f"{BASE_URL}/api/extras/webhook-deliveries/"
    delivery = {
        "id": 12,
        "delivery_id": "delivery-12",
        "endpoint": 4,
        "endpoint_name": "Ops",
        "target_payload_profile": "detailed",
        "target_payload_profile_display": "Curated detailed",
        "target_payload_format": "teams",
        "target_payload_format_display": "Microsoft Teams Adaptive Card",
        "status": "success",
    }
    responses.add(responses.GET, collection_url, json=_empty_page([delivery]))
    responses.add(
        responses.GET,
        f"{collection_url}12/",
        json=delivery,
        headers={"ETag": '"delivery-12"'},
    )
    client = api(BASE_URL)

    listed = next(client.extras.webhook_deliveries.all())
    detail = client.extras.webhook_deliveries.get(12)

    assert listed.target_payload_profile == "detailed"
    assert listed.target_payload_profile_display == "Curated detailed"
    assert listed.target_payload_format == "teams"
    assert listed.target_payload_format_display == "Microsoft Teams Adaptive Card"
    assert detail is not None
    assert detail.target_payload_profile == "detailed"
    assert detail.target_payload_format == "teams"


@pytest.mark.parametrize("control", ["brief", "fields", "omit"])
@pytest.mark.parametrize("strict_filters", [False, True])
def test_unsupported_projection_controls_are_rejected_by_the_client(
    control: str, strict_filters: bool
) -> None:
    from pyitambox import ParameterValidationError, api

    with responses.RequestsMock(assert_all_requests_are_fired=False) as mocked:
        client = api(BASE_URL, strict_filters=strict_filters)
        with pytest.raises(ParameterValidationError, match=control):
            client.assets.assets.filter(status="active", **{control: True})
        with pytest.raises(ParameterValidationError, match=control):
            client.assets.assets.all(**{control: True})
        with pytest.raises(ParameterValidationError, match=control):
            client.assets.assets.count(**{control: True})
        assert len(mocked.calls) == 0


@pytest.mark.parametrize(
    "path",
    [
        "/api/compliance/./custody-receipts/",
        "/api/compliance/../compliance/custody-receipts/",
        "/api/compliance/%2e/custody-receipts/",
        "/%61pi/compliance/custody-receipts/",
        "/api/compliance/custody%2dreceipts/",
    ],
)
def test_read_only_guard_canonicalizes_transport_equivalent_paths(path: str) -> None:
    from pyitambox import ReadOnlyResourceError, api
    from pyitambox.core.query import Request

    with responses.RequestsMock(assert_all_requests_are_fired=False) as mocked:
        client = api(BASE_URL)
        with pytest.raises(ReadOnlyResourceError):
            Request(client, f"{BASE_URL}{path}").post({})
        assert len(mocked.calls) == 0


def test_dynamic_dot_segment_endpoint_cannot_bypass_read_only_guard() -> None:
    from pyitambox import ReadOnlyResourceError, api

    with responses.RequestsMock(assert_all_requests_are_fired=False) as mocked:
        client = api(BASE_URL)
        with pytest.raises(ReadOnlyResourceError):
            client.compliance.endpoint("./custody-receipts").create(name="receipt")
        assert len(mocked.calls) == 0


def test_read_only_error_redacts_credentials_and_decodes_resource_paths() -> None:
    from pyitambox import ReadOnlyResourceError, api
    from pyitambox.core.query import Request

    client = api(BASE_URL, token="opaque-token")
    url = f"{BASE_URL}/api/compliance/custody%2Dreceipts/7/?token=opaque-token"
    with pytest.raises(ReadOnlyResourceError) as error:
        Request(client, url).delete()

    assert "opaque-token" not in str(error.value)
    assert "opaque-token" not in error.value.url
    assert "opaque-token" not in repr(error.value.args)


def test_request_target_rejects_out_of_base_paths_and_encoded_separators() -> None:
    from pyitambox import ParameterValidationError, api
    from pyitambox.core.query import Request

    client = api(f"{BASE_URL}/tenant")
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mocked:
        with pytest.raises(ParameterValidationError, match="outside"):
            Request(client, f"{BASE_URL}/api/assets/assets/").get()
        with pytest.raises(ParameterValidationError, match="separators"):
            Request(
                client,
                f"{BASE_URL}/tenant/api/compliance/custody-receipts%2f7/",
            ).post({})
        assert len(mocked.calls) == 0


def test_public_errors_remove_userinfo_and_sensitive_query_values() -> None:
    from pyitambox import ReadOnlyResourceError

    error = ReadOnlyResourceError(
        method="POST",
        url=(
            "https://user:url-password@itambox.example.com/api/compliance/"
            "custody-receipts/?access_token=url-secret&status=active"
        ),
        secrets=("configured-secret",),
    )

    public = f"{error} {error.url} {error.args!r}"
    assert "url-password" not in public
    assert "url-secret" not in public
    assert "user@" not in public
    assert "access_token=%5BREDACTED%5D" in error.url
    assert "status=active" in error.url


def test_url_sanitizer_handles_ipv6_blank_values_and_malformed_ports() -> None:
    from pyitambox.exceptions import sanitize_url

    assert sanitize_url("https://[::1]:8443/api/status/?token=&q=hello world") == (
        "https://[::1]:8443/api/status/?token=%5BREDACTED%5D&q=hello+world"
    )
    malformed = sanitize_url("https://user:password@itambox.example.com:bad/api/")
    assert "password" not in malformed
    assert "user" not in malformed


def test_transport_rejects_projection_controls_in_mutated_state_and_next_links() -> None:
    from pyitambox import ParameterValidationError, api
    from pyitambox.core.query import Request
    from pyitambox.core.response import RecordSet

    with responses.RequestsMock(assert_all_requests_are_fired=False) as mocked:
        client = api(BASE_URL, strict_filters=True)
        with pytest.raises(ParameterValidationError, match="brief"):
            Request(client, f"{BASE_URL}/api/assets/assets/?brief=true").get()
        record_set = RecordSet(client.assets.assets, controls={"fields": "id", "start": 0})
        with pytest.raises(ParameterValidationError, match="fields"):
            next(record_set)
        record_set = RecordSet(client.assets.assets, controls={"start": 0})
        record_set.controls["omit"] = "secret"
        with pytest.raises(ParameterValidationError, match="omit"):
            next(record_set)
        assert len(mocked.calls) == 0


@responses.activate
def test_pagination_rejects_cross_origin_and_projection_next_links() -> None:
    from pyitambox import ParameterValidationError, api

    collection_url = f"{BASE_URL}/api/assets/assets/"
    responses.add(
        responses.GET,
        collection_url,
        json={
            "count": 2,
            "next": "https://other.example.com/api/assets/assets/?start=1",
            "results": [{"id": 7}],
        },
    )
    client = api(BASE_URL, token="opaque-token")
    record_set = client.assets.assets.all()
    assert next(record_set).id == 7
    with pytest.raises(ParameterValidationError, match="origin"):
        next(record_set)
    assert len(responses.calls) == 1

    responses.reset()
    responses.add(
        responses.GET,
        collection_url,
        json={
            "count": 2,
            "next": f"{collection_url}?start=1&brief=true",
            "results": [{"id": 7}],
        },
    )
    record_set = client.assets.assets.all()
    assert next(record_set).id == 7
    with pytest.raises(ParameterValidationError, match="brief"):
        next(record_set)
    assert len(responses.calls) == 1


@pytest.mark.parametrize(
    ("base_url", "path"),
    [
        (BASE_URL, "/api/compliance/custody-receipts/api/"),
        (f"{BASE_URL}/tenant", "/tenant/api/compliance/custody-receipts/api/"),
        (BASE_URL, "/api/compliance/custody-receipts/7/api/"),
    ],
)
def test_read_only_guard_uses_the_configured_api_prefix(base_url: str, path: str) -> None:
    from pyitambox import ReadOnlyResourceError, api
    from pyitambox.core.query import Request

    with responses.RequestsMock(assert_all_requests_are_fired=False) as mocked:
        client = api(base_url)
        with pytest.raises(ReadOnlyResourceError):
            Request(client, f"{BASE_URL}{path}").post({})
        assert len(mocked.calls) == 0


@pytest.mark.parametrize(
    "separator",
    ["%252f", "%255c", "%252F", "%255C", "\\", "%5c", "%255c%252f"],
)
def test_read_only_guard_rejects_encoded_path_separators(separator: str) -> None:
    from pyitambox import ParameterValidationError, api
    from pyitambox.core.query import Request

    with responses.RequestsMock(assert_all_requests_are_fired=False) as mocked:
        client = api(BASE_URL)
        url = f"{COLLECTION_URL}{separator}7/"
        with pytest.raises(ParameterValidationError, match="path"):
            Request(client, url).post({})
        assert len(mocked.calls) == 0


@pytest.mark.parametrize(
    "next_url",
    [
        "https://attacker:pw@itambox.example.com/api/assets/assets/?start=1",
        "https://attacker@itambox.example.com/api/assets/assets/?start=1",
        "https://:pw@itambox.example.com/api/assets/assets/?start=1",
    ],
)
@responses.activate
def test_pagination_rejects_url_userinfo_before_transport(next_url: str) -> None:
    from pyitambox import ParameterValidationError, api

    collection_url = f"{BASE_URL}/api/assets/assets/"
    responses.add(
        responses.GET,
        collection_url,
        json={"count": 2, "next": next_url, "results": [{"id": 7}]},
    )
    record_set = api(BASE_URL, token="opaque-token").assets.assets.all()

    assert next(record_set).id == 7
    with pytest.raises(ParameterValidationError, match="userinfo"):
        next(record_set)
    assert len(responses.calls) == 1


def test_request_path_rejects_nested_percent_encoding() -> None:
    from pyitambox import ParameterValidationError, api
    from pyitambox.core.query import Request

    with responses.RequestsMock(assert_all_requests_are_fired=False) as mocked:
        with pytest.raises(ParameterValidationError, match="Nested"):
            Request(api(BASE_URL), f"{BASE_URL}/api/assets/assets/100%25/").get()
        assert len(mocked.calls) == 0


def test_transport_normalization_cannot_bypass_read_only_guard() -> None:
    from pyitambox import ReadOnlyResourceError, api

    with responses.RequestsMock(assert_all_requests_are_fired=False) as mocked:
        client = api(BASE_URL)
        with pytest.raises(ReadOnlyResourceError):
            client.compliance.endpoint("/../custody-receipts").create(name="receipt")
        assert len(mocked.calls) == 0


def test_origin_comparison_preserves_ipv6_zone_identifier_case() -> None:
    from pyitambox import ParameterValidationError, api

    client = api("https://[fe80::1%25eth0]")
    with pytest.raises(ParameterValidationError, match="origin"):
        client._validate_request_target("GET", "https://[fe80::1%25ETH0]/api/assets/assets/")


def test_url_sanitizer_handles_invalid_unicode_without_leaking_credentials() -> None:
    from pyitambox import RequestError
    from pyitambox.exceptions import sanitize_url

    error = RequestError(
        method="GET",
        url="https://user:password@itambox.example.com/api/?q=\ud800",
        status_code=400,
    )

    assert "user" not in error.url
    assert "password" not in error.url
    assert sanitize_url("https://itambox.example.com/api/", ("\ud800",)) == (
        "https://itambox.example.com/api/"
    )


def test_transport_rejects_byte_and_session_level_projection_controls() -> None:
    from collections import UserDict

    import requests

    from pyitambox import ParameterValidationError, api
    from pyitambox.core.query import Request

    with responses.RequestsMock(assert_all_requests_are_fired=False) as mocked:
        client = api(BASE_URL)
        with pytest.raises(ParameterValidationError, match="brief"):
            Request(client, f"{BASE_URL}/api/assets/assets/").get(params={b"brief": "true"})
        for params in ({b"fields": "id"}, UserDict({"omit": "secret"})):
            session = requests.Session()
            session.params = params
            with pytest.raises(ParameterValidationError):
                api(BASE_URL, session=session).assets.assets.all()
        assert len(mocked.calls) == 0


def test_validation_errors_do_not_echo_raw_urls_or_credentials() -> None:
    from pyitambox import ParameterValidationError, api
    from pyitambox.core.query import Request

    client = api(BASE_URL, token="opaque-token")
    for url in (
        "/api/assets/assets/?token=opaque-token",
        "https://user:password@/api/assets/assets/",
    ):
        with pytest.raises(ParameterValidationError) as error:
            Request(client, url).get()
        public = "".join(
            str(value)
            for value in (
                error.value,
                error.value.__context__,
                error.value.__cause__,
            )
        )
        assert "opaque-token" not in public
        assert "user" not in public
        assert "password" not in public


def test_validation_error_chain_does_not_retain_raw_request_exceptions() -> None:
    from pyitambox import ParameterValidationError, api
    from pyitambox.core.query import Request

    client = api(BASE_URL, token="opaque-token")
    with pytest.raises(ParameterValidationError) as captured:
        Request(client, "https://user:password@itambox.example.com:99999/api/").get()

    error = captured.value
    assert error.__cause__ is None
    context = error.__context__
    assert context is None or isinstance(context, ValueError)
    assert not isinstance(context, requests.RequestException)
    assert context is None or context.__context__ is None
    assert "user" not in str(error)
    assert "password" not in str(error)


def test_url_sanitizer_redacts_mixed_case_percent_encoded_secrets() -> None:
    from pyitambox.exceptions import sanitize_url

    sanitized = sanitize_url("https://itambox.example.com/api/A%2bB/", ("A+B",))

    assert "A+B" not in sanitized
    assert "A%2bB" not in sanitized
    assert "[REDACTED URL]" in sanitized


@pytest.mark.parametrize(
    "url",
    [
        "https:///user:password@itambox.example.com/api/",
        "https:////user:password@itambox.example.com/api/",
        "https://user:pa?ss@itambox.example.com:bad/api/",
        "https:/user:password@itambox.example.com/api/",
        "https:\\user:password@itambox.example.com\\api\\",
        "https:\\\\user:password@itambox.example.com\\\\api\\\\",
        r"https://\/user:password@itambox.example.com/api/",
        "https:::/user:password@itambox.example.com/api/",
        "https:user:password@itambox.example.com/api/",
        "https:/username@itambox.example.com/api/",
        "https:username@itambox.example.com/api/",
        "https:\\username@itambox.example.com\\api\\",
        "ftp:///user:password@itambox.example.com/api/",
        "ftp:/user:password@itambox.example.com/api/",
        "ftp:user:password@itambox.example.com/api/",
        "ftp:\\user:password@itambox.example.com\\api\\",
        "mailto:///user:password@itambox.example.com/api/",
        "mailto:user:password@itambox.example.com",
        "mailto:/user:password@itambox.example.com",
        "https:///user\\name:password@itambox.example.com/api/",
        "https:/\x00/user:password@itambox.example.com/api/",
        "http:/\x0b/user:password@itambox.example.com/api/",
        "ftp:/\x7f/user:password@itambox.example.com/api/",
        "ws:/\x00/user:password@itambox.example.com/api/",
        "://user:password@itambox.example.com/api/",
    ],
)
def test_url_sanitizer_removes_userinfo_from_ambiguous_authorities(url: str) -> None:
    from pyitambox.exceptions import sanitize_url

    sanitized = sanitize_url(url)

    assert "user" not in sanitized
    assert "password" not in sanitized
    assert "pa?ss" not in sanitized


@pytest.mark.parametrize(
    "url",
    [
        "@users",
        "user@example.com",
        "mailto:user@example.com",
        "/user@example.com",
        "mailto:/user@example.com",
        "/api/users/user@example.com/",
        "https://itambox.example.com/api/users/user@example.com/",
    ],
)
def test_url_sanitizer_preserves_non_authority_at_signs(url: str) -> None:
    from pyitambox.exceptions import sanitize_url

    assert sanitize_url(url) == url


def test_url_sanitizer_redacts_secrets_in_every_component_without_reparsing() -> None:
    from pyitambox import TransportError

    error = TransportError(
        method="GET",
        url=(
            "https://opaque-token.example.com/api/a%2bb/"
            "?q=x%26token%3Da%252bb#access_token=fragment-secret"
        ),
        reason="ConnectionError: request failed",
        secrets=("opaque-token", "a+b"),
    )

    public = str(error)
    assert "opaque-token" not in public
    assert "a+b" not in public.lower()
    assert "a%2bb" not in public.lower()
    assert "fragment-secret" not in public
    assert "token=a" not in public


def test_url_sanitizer_malformed_path_redacts_percent_encoded_secret() -> None:
    from pyitambox import TransportError

    error = TransportError(
        method="GET",
        url="https://[::1/api/A%2BB/",
        reason="ConnectionError: request failed",
        secrets=("A+B",),
    )

    assert "A+B" not in str(error)
    assert "a%2bb" not in str(error).lower()


def test_url_sanitizer_discards_fragment_before_authority_cleanup() -> None:
    from pyitambox import RequestError

    error = RequestError(
        method="GET",
        url="https://user:password#@itambox.example.com:bad/api/",
        status_code=400,
    )

    assert "user" not in str(error)
    assert "password" not in str(error)


def test_internationalized_base_url_matches_its_prepared_request_target() -> None:
    from pyitambox import api

    client = api("https://bücher.example.com")
    client._validate_request_target("GET", f"{client.base_url}status/")


def test_url_sanitizer_ignores_empty_secrets() -> None:
    from pyitambox.exceptions import sanitize_url

    assert sanitize_url("https://itambox.example.com/api/", ("",)) == (
        "https://itambox.example.com/api/"
    )


def test_none_projection_control_value_is_ignored() -> None:
    from pyitambox import api

    client = api(BASE_URL)
    client._validate_request_target("GET", f"{BASE_URL}/api/assets/assets/", {"brief": None})


def test_canonical_path_preserves_root_dotdot_behavior() -> None:
    from pyitambox.api import _canonical_path

    assert _canonical_path("/../api/assets/") == "/api/assets/"


def test_transport_error_redacts_lowercase_percent_encoded_token() -> None:
    import requests

    from pyitambox import TransportError, api
    from pyitambox.core.query import Request

    class RaisingSession(requests.Session):
        def send(self, request: requests.PreparedRequest, **kwargs: Any) -> requests.Response:
            raise requests.ConnectionError("offline")

    client = api(BASE_URL, token="a+b", session=RaisingSession())
    with pytest.raises(TransportError) as error:
        Request(client, f"{BASE_URL}/api/a%2bb/").get()

    assert "a+b" not in str(error.value)
    assert "a%2bb" not in str(error.value).lower()


@responses.activate
def test_redirect_status_without_location_is_an_http_error() -> None:
    from pyitambox import RequestError, api

    url = f"{BASE_URL}/api/assets/assets/"
    responses.add(responses.GET, url, status=302, json={"results": []})

    with pytest.raises(RequestError) as error:
        list(api(BASE_URL).assets.assets.all())

    assert error.value.status_code == 302
    assert len(responses.calls) == 1


@pytest.mark.parametrize(
    "path",
    [
        "/outside/%252e%252e/api/assets/assets/",
        "/api/assets/%252e%252e/assets/",
        "/api/compliance%255ccustody%25252dreceipts/",
        "/api/compliance%255ccustody-receipts/",
        "/api/compliance%25%32%66custody-receipts/",
        "/api/assets/%25%32%65%25%32%65/assets/",
    ],
)
def test_request_rejects_nested_encoding_that_changes_the_transmitted_path(
    path: str,
) -> None:
    from pyitambox import ParameterValidationError, api
    from pyitambox.core.query import Request

    with responses.RequestsMock(assert_all_requests_are_fired=False) as mocked:
        client = api(BASE_URL)
        with pytest.raises(ParameterValidationError):
            Request(client, f"{BASE_URL}{path}").post({})
        assert len(mocked.calls) == 0


@responses.activate
def test_redirects_are_not_followed_to_unvalidated_transport_targets() -> None:
    from pyitambox import RequestError, api
    from pyitambox.core.query import Request

    start = f"{BASE_URL}/api/assets/assets/"
    target = COLLECTION_URL
    responses.add(
        responses.POST,
        start,
        status=307,
        headers={"Location": target},
    )
    responses.add(responses.POST, target, json={"ok": True})

    with pytest.raises(RequestError) as error:
        Request(api(BASE_URL, token="opaque-token"), start).post({"name": "x"})

    assert error.value.status_code == 307
    assert len(responses.calls) == 1
    assert responses.calls[0].request.url == start


def test_low_level_request_rejects_url_userinfo_before_transport() -> None:
    from pyitambox import ParameterValidationError, api
    from pyitambox.core.query import Request

    with responses.RequestsMock(assert_all_requests_are_fired=False) as mocked:
        client = api(BASE_URL, token="opaque-token")
        with pytest.raises(ParameterValidationError, match="userinfo"):
            Request(
                client,
                "https://attacker:pw@itambox.example.com/api/assets/assets/",
            ).get()
        assert len(mocked.calls) == 0


@responses.activate
def test_pagination_normalizes_default_ports_for_same_origin_links() -> None:
    from pyitambox import api

    for scheme, port in (("https", 443), ("http", 80)):
        responses.reset()
        base_url = f"{scheme}://itambox.example.com:{port}"
        collection_url = f"{base_url}/api/assets/assets/"
        next_url = f"{scheme}://itambox.example.com/api/assets/assets/?start=1"
        responses.add(
            responses.GET,
            collection_url,
            json={"count": 2, "next": next_url, "results": [{"id": 7}]},
        )
        responses.add(responses.GET, next_url, json=_empty_page([{"id": 8}]))

        assert [record.id for record in api(base_url).assets.assets.all()] == [7, 8]
        assert len(responses.calls) == 2


def test_pagination_still_rejects_a_non_default_port_mismatch() -> None:
    from pyitambox import ParameterValidationError, api

    client = api(f"{BASE_URL}:443")
    with pytest.raises(ParameterValidationError, match="origin"):
        client._pagination_url(
            f"{BASE_URL}:443/api/assets/assets/",
            f"{BASE_URL}:444/api/assets/assets/?start=1",
        )


def test_url_sanitizer_drops_fragments_and_redacts_sensitive_query_values() -> None:
    from pyitambox.exceptions import sanitize_url

    sanitized = sanitize_url(
        "https://itambox.example.com/api/status/?token=query-secret#access_token=fragment-secret"
    )

    assert sanitized == "https://itambox.example.com/api/status/?token=%5BREDACTED%5D"
    assert "query-secret" not in sanitized
    assert "fragment-secret" not in sanitized


@pytest.mark.parametrize(
    "url",
    [
        "HTTPS://user:password@itambox.example.com:bad/api/",
        "ftp://user:password@itambox.example.com:bad/api/",
        "//user:password@itambox.example.com:bad/api/",
        "  HTTPS://user:password@itambox.example.com:bad/api/",
        "\x00https://user:password@itambox.example.com:bad/api/",
        "\x7fhttps://user:password@itambox.example.com:bad/api/",
        "ht\x00tp://user:password@itambox.example.com/api/",
        "https://user:password@extra@itambox.example.com:bad/api/",
        "https://user@foo@itambox.example.com:bad/api/",
    ],
)
def test_url_sanitizer_malformed_fallback_removes_userinfo_for_any_scheme(url: str) -> None:
    from pyitambox.exceptions import sanitize_url

    sanitized = sanitize_url(url)

    assert "user" not in sanitized
    assert "password" not in sanitized
