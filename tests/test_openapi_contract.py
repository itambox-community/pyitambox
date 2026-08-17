from __future__ import annotations

import json
from pathlib import Path

from pyitambox.api import BUILT_IN_APPS

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "openapi_contract.json"
SOURCE_SHA = "3472438926276c3dc580f2d7559a7bdeefb7a01c"
EXPECTED_ACTIONS = [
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


def test_contract_fixture_pins_source_inventory_and_lifecycle_actions() -> None:
    contract = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))

    assert contract["source"] == {
        "repository": "itambox/itambox-webapp",
        "sha": SOURCE_SHA,
        "openapi": "3.0.3",
        "version": "1.0.0-beta.1",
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
            "start",
            "status",
            "supplier",
            "tags",
            "tenant",
        ],
    }
    assert contract["actions"] == EXPECTED_ACTIONS
