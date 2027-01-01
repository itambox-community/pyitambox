from __future__ import annotations

import json
from pathlib import Path

from pyitambox.api import BUILT_IN_APPS

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "openapi_contract.json"
SOURCE_SHA = "945b87eaa44f5cde5585b44d2a3c7c86107c6c68"
EXPECTED_ACTIONS = [
    {
        "app": "assets",
        "resource": "asset-disposals",
        "name": "cancel",
        "method": "POST",
        "path": "/api/assets/asset-disposals/{id}/cancel/",
    },
    {
        "app": "assets",
        "resource": "asset-types",
        "name": "apply-category-defaults-preview",
        "method": "POST",
        "path": "/api/assets/asset-types/{id}/apply-category-defaults-preview/",
    },
    {
        "app": "assets",
        "resource": "asset-types",
        "name": "apply-category-defaults",
        "method": "POST",
        "path": "/api/assets/asset-types/{id}/apply-category-defaults/",
    },
    {
        "app": "assets",
        "resource": "asset-types",
        "name": "composition-preview",
        "method": "POST",
        "path": "/api/assets/asset-types/{id}/composition-preview/",
    },
    {
        "app": "assets",
        "resource": "asset-types",
        "name": "composition",
        "method": "PUT",
        "path": "/api/assets/asset-types/{id}/composition/",
    },
    {
        "app": "assets",
        "resource": "asset-types",
        "name": "specification-definition",
        "method": "GET",
        "path": "/api/assets/asset-types/{id}/specification-definition/",
    },
    {
        "app": "assets",
        "resource": "asset-types",
        "name": "specification-history/cleanup-preview",
        "method": "POST",
        "path": "/api/assets/asset-types/{id}/specification-history/cleanup-preview/",
    },
    {
        "app": "assets",
        "resource": "asset-types",
        "name": "specification-history/cleanup",
        "method": "POST",
        "path": "/api/assets/asset-types/{id}/specification-history/cleanup/",
    },
    {
        "app": "assets",
        "resource": "assets",
        "name": "checkin",
        "method": "POST",
        "path": "/api/assets/assets/{id}/checkin/",
    },
    {
        "app": "assets",
        "resource": "assets",
        "name": "checkout",
        "method": "POST",
        "path": "/api/assets/assets/{id}/checkout/",
    },
    {
        "app": "assets",
        "resource": "assets",
        "name": "specification-history/cleanup-preview",
        "method": "POST",
        "path": "/api/assets/assets/{id}/specification-history/cleanup-preview/",
    },
    {
        "app": "assets",
        "resource": "assets",
        "name": "specification-history/cleanup",
        "method": "POST",
        "path": "/api/assets/assets/{id}/specification-history/cleanup/",
    },
    {
        "app": "assets",
        "resource": "categories",
        "name": "default-fieldsets",
        "method": "GET",
        "path": "/api/assets/categories/{id}/default-fieldsets/",
    },
    {
        "app": "assets",
        "resource": "categories",
        "name": "default-fieldsets",
        "method": "PUT",
        "path": "/api/assets/categories/{id}/default-fieldsets/",
    },
    {
        "app": "extras",
        "resource": "custom-field-choice-sets",
        "name": "choices",
        "method": "POST",
        "path": "/api/extras/custom-field-choice-sets/{id}/choices/",
    },
    {
        "app": "extras",
        "resource": "custom-field-choice-sets",
        "name": "deprecate",
        "method": "POST",
        "path": "/api/extras/custom-field-choice-sets/{id}/deprecate/",
    },
    {
        "app": "extras",
        "resource": "custom-field-choice-sets",
        "name": "reorder",
        "method": "POST",
        "path": "/api/extras/custom-field-choice-sets/{id}/reorder/",
    },
    {
        "app": "extras",
        "resource": "custom-field-choices",
        "name": "deprecate",
        "method": "POST",
        "path": "/api/extras/custom-field-choices/{id}/deprecate/",
    },
    {
        "app": "extras",
        "resource": "webhook-deliveries",
        "name": "redeliver",
        "method": "POST",
        "path": "/api/extras/webhook-deliveries/{id}/redeliver/",
    },
    {
        "app": "extras",
        "resource": "webhook-endpoints",
        "name": "test",
        "method": "POST",
        "path": "/api/extras/webhook-endpoints/{id}/test/",
    },
    {
        "app": "procurement",
        "resource": "purchase-orders",
        "name": "approve",
        "method": "POST",
        "path": "/api/procurement/purchase-orders/{id}/approve/",
    },
    {
        "app": "procurement",
        "resource": "purchase-orders",
        "name": "cancel",
        "method": "POST",
        "path": "/api/procurement/purchase-orders/{id}/cancel/",
    },
    {
        "app": "procurement",
        "resource": "purchase-orders",
        "name": "order",
        "method": "POST",
        "path": "/api/procurement/purchase-orders/{id}/order/",
    },
    {
        "app": "procurement",
        "resource": "purchase-orders",
        "name": "receive",
        "method": "POST",
        "path": "/api/procurement/purchase-orders/{id}/receive/",
    },
    {
        "app": "procurement",
        "resource": "purchase-orders",
        "name": "reopen",
        "method": "POST",
        "path": "/api/procurement/purchase-orders/{id}/reopen/",
    },
    {
        "app": "subscriptions",
        "resource": "subscriptions",
        "name": "cancel",
        "method": "POST",
        "path": "/api/subscriptions/subscriptions/{id}/cancel/",
    },
    {
        "app": "subscriptions",
        "resource": "subscriptions",
        "name": "renew",
        "method": "POST",
        "path": "/api/subscriptions/subscriptions/{id}/renew/",
    },
    {
        "app": "subscriptions",
        "resource": "subscriptions",
        "name": "resume",
        "method": "POST",
        "path": "/api/subscriptions/subscriptions/{id}/resume/",
    },
    {
        "app": "subscriptions",
        "resource": "subscriptions",
        "name": "status",
        "method": "PATCH",
        "path": "/api/subscriptions/subscriptions/{id}/status/",
    },
    {
        "app": "subscriptions",
        "resource": "subscriptions",
        "name": "suspend",
        "method": "POST",
        "path": "/api/subscriptions/subscriptions/{id}/suspend/",
    },
]

# Collection-level actions have no record ID and are invoked through Endpoint.action().
EXPECTED_COLLECTION_ACTIONS = [
    {
        "app": "assets",
        "resource": "asset-types",
        "name": "create-preview",
        "method": "POST",
        "path": "/api/assets/asset-types/create-preview/",
    },
    {
        "app": "assets",
        "resource": "discovery",
        "name": "upsert",
        "method": "POST",
        "path": "/api/assets/discovery/upsert/",
    },
]


def test_contract_fixture_pins_source_inventory_and_lifecycle_actions() -> None:
    contract = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))

    assert contract["source"] == {
        "repository": "itambox-community/itambox-webapp",
        "sha": SOURCE_SHA,
        "schema_sha256": "d6bad9f045976bb6592894fdd46157fa9871ed6fd00b71707eabdaa0ed11363a",
        "openapi": "3.0.3",
        "version": "1.4.0",
    }
    assert contract["apps"] == list(BUILT_IN_APPS)
    assert contract["resources"]["assets"]["assets"]["collection"] == {
        "path": "/api/assets/assets/",
        "methods": ["GET", "POST", "PUT", "PATCH", "DELETE"],
        "parameters": [
            "asset_role",
            "asset_type",
            "assigned_to",
            "audit_due",
            "category",
            "ean",
            "limit",
            "location",
            "manufacturer",
            "offset",
            "purchase_date_after",
            "purchase_date_before",
            "q",
            "requestable",
            "site",
            "specification",
            "start",
            "status",
            "supplier",
            "tags",
            "tenant",
        ],
    }
    assert contract["resources"]["compliance"]["custody-receipts"] == {
        "collection": {
            "path": "/api/compliance/custody-receipts/",
            "methods": ["GET"],
            "parameters": [
                "acceptance_status",
                "accepted",
                "asset",
                "holder",
                "limit",
                "offset",
                "q",
                "start",
            ],
        },
        "detail": {
            "path": "/api/compliance/custody-receipts/{id}/",
            "methods": ["GET"],
            "parameters": ["id"],
        },
    }
    assert contract["actions"] == EXPECTED_ACTIONS
    assert contract["collection_actions"] == EXPECTED_COLLECTION_ACTIONS


def test_contract_action_inventory_equals_pin_so_drift_fails_loudly() -> None:
    contract = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))

    assert len(contract["actions"]) == 30
    assert len(contract["collection_actions"]) == 2
    fixture_keys = {
        (item["app"], item["resource"], item["name"], item["method"])
        for item in contract["actions"]
    }
    pinned_keys = {
        (item["app"], item["resource"], item["name"], item["method"]) for item in EXPECTED_ACTIONS
    }
    assert len(fixture_keys) == len(contract["actions"]), "duplicate detail action identity"
    assert fixture_keys == pinned_keys

    fixture_collection_keys = {
        (item["app"], item["resource"], item["name"], item["method"])
        for item in contract["collection_actions"]
    }
    pinned_collection_keys = {
        (item["app"], item["resource"], item["name"], item["method"])
        for item in EXPECTED_COLLECTION_ACTIONS
    }
    assert fixture_collection_keys == pinned_collection_keys
