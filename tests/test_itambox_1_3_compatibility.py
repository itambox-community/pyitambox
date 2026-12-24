from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import responses

ROOT = Path(__file__).parents[1]
FIXTURE_PATH = ROOT / "tests" / "fixtures" / "openapi_contract.json"
BASE_URL = "https://itam.example.test"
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


def test_pinned_component_schemas_cover_the_observed_1_3_changes() -> None:
    contract = _contract()
    schemas = contract["component_schemas"]

    assert set(schemas) == {
        "AssetResource",
        "AssetResourceRequest",
        "PatchedAssetResourceRequest",
        "CustodyReceipt",
        "LicenseSeatAssignment",
    }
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


def test_contract_source_includes_the_authoritative_schema_digest() -> None:
    source = _contract()["source"]

    assert source["schema_sha256"] == (
        "dd6e540acf988059f9e2d578764a394f9d01e7442853aafbe55b52a6dff3a6dc"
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
        "info": {"version": "1.3.0"},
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
def test_1_3_status_auth_and_openapi_discovery_use_read_only_mock_fixtures() -> None:
    from pyitambox import api

    schema = {"openapi": "3.0.3", "info": {"version": "1.3.0"}, "paths": {}}
    responses.add(responses.GET, f"{BASE_URL}/api/status/", json={"version": "1.3.0"})
    responses.add(responses.GET, f"{BASE_URL}/api/auth-check/", json={"authenticated": True})
    responses.add(responses.GET, f"{BASE_URL}/api/schema/openapi.json", json=schema)
    client = api(BASE_URL, token="opaque-token")

    assert client.status() == {"version": "1.3.0"}
    assert client.auth_check() == {"authenticated": True}
    assert client.openapi() is client.openapi()
    assert len(responses.calls) == 3


@responses.activate
def test_1_3_asset_keyset_offset_and_count_mock_fixtures() -> None:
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
            "https://user:url-password@itam.example.test/api/compliance/"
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
    malformed = sanitize_url("https://user:password@itam.example.test:bad/api/")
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
            "next": "https://other.example.test/api/assets/assets/?start=1",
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
