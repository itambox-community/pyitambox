"""
(c) 2017 DigitalOcean

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

  http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
"""

from __future__ import annotations

from typing import Any

from ..core.response import Record
from .assets import AssetDisposals, Assets, AssetTypes, Categories
from .extras import CustomFieldChoices, CustomFieldChoiceSets, WebhookDeliveries, WebhookEndpoints
from .procurement import PurchaseOrders
from .subscriptions import Subscriptions

ENDPOINT_RECORD_MAPPER: dict[tuple[str, str], type[Record]] = {
    ("assets", "asset-disposals"): AssetDisposals,
    ("assets", "asset-types"): AssetTypes,
    ("assets", "assets"): Assets,
    ("assets", "categories"): Categories,
    ("extras", "custom-field-choice-sets"): CustomFieldChoiceSets,
    ("extras", "custom-field-choices"): CustomFieldChoices,
    ("extras", "webhook-deliveries"): WebhookDeliveries,
    ("extras", "webhook-endpoints"): WebhookEndpoints,
    ("procurement", "purchase-orders"): PurchaseOrders,
    ("subscriptions", "subscriptions"): Subscriptions,
}


def record_class_for(app: Any, resource: str) -> type[Record]:
    app_name = app.name if hasattr(app, "name") else str(app)
    return ENDPOINT_RECORD_MAPPER.get((app_name, resource), Record)
