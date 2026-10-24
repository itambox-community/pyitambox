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

from .assets import AssetDisposals, Assets, AssetTypes, Categories
from .extras import CustomFieldChoices, CustomFieldChoiceSets, WebhookDeliveries, WebhookEndpoints
from .mapper import ENDPOINT_RECORD_MAPPER, record_class_for
from .procurement import PurchaseOrders
from .subscriptions import Subscriptions

__all__ = [
    "ENDPOINT_RECORD_MAPPER",
    "AssetDisposals",
    "AssetTypes",
    "Assets",
    "Categories",
    "CustomFieldChoiceSets",
    "CustomFieldChoices",
    "PurchaseOrders",
    "Subscriptions",
    "WebhookDeliveries",
    "WebhookEndpoints",
    "record_class_for",
]
