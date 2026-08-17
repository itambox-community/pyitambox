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

from typing import TYPE_CHECKING

from .endpoint import Endpoint

if TYPE_CHECKING:
    from ..api import Api


class App:
    """Namespace for one ITAMbox application."""

    def __init__(self, api: Api, name: str) -> None:
        self.api = api
        self.name = name
        self._endpoints: dict[str, Endpoint] = {}

    def __getattr__(self, name: str) -> Endpoint:
        if name.startswith("_"):
            raise AttributeError(name)
        try:
            return self._endpoints[name]
        except KeyError:
            endpoint = Endpoint(self.api, self, name)
            self._endpoints[name] = endpoint
            return endpoint

    def endpoint(self, name: str) -> Endpoint:
        """Return an endpoint using the supplied URL slug literally."""
        cache_key = f"literal:{name}"
        try:
            return self._endpoints[cache_key]
        except KeyError:
            endpoint = Endpoint(self.api, self, name, literal_name=True)
            self._endpoints[cache_key] = endpoint
            return endpoint

    def __repr__(self) -> str:
        return f"App({self.name!r})"
