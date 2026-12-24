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

import json
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from .response import Record, RecordSet, public_boundary, validate_action_path

if TYPE_CHECKING:
    from ..api import Api
    from .app import App


class Endpoint:
    """URL and resource metadata for one collection endpoint."""

    def __init__(
        self,
        api: Api,
        app: App,
        name: str,
        *,
        literal_name: bool = False,
    ) -> None:
        self.api = api
        self.app = app
        self.original_name = name
        self.name = name if literal_name else name.replace("_", "-")
        self.url = f"{api.base_url}{app.name}/{self.name}/"
        self._choices: dict[str, list[Any]] | None = None
        self._allowed_filter_names: frozenset[str] | None = None

    def _reject_read_only_mutation(self, method: str, url: str | None = None) -> None:
        self.api._reject_resource_mutation(method, url or self.url)

    @public_boundary
    def return_obj(self, values: dict[str, Any], *, etag: str | None = None) -> Record:
        from ..models.mapper import record_class_for

        record_class = record_class_for(self.app, self.name)
        return record_class(values, self.api, self, etag=etag)

    def _resolve_parameter(self, parameter: Any, document: Mapping[str, Any]) -> Mapping[str, Any]:
        if not isinstance(parameter, Mapping):
            raise ValueError("OpenAPI parameters must be mappings")
        reference = parameter.get("$ref")
        if reference is None:
            return parameter
        prefix = "#/components/parameters/"
        if not isinstance(reference, str) or not reference.startswith(prefix):
            raise ValueError(f"Only local OpenAPI parameter references are supported: {reference}")
        name = reference.removeprefix(prefix)
        components = document.get("components")
        parameters = components.get("parameters") if isinstance(components, Mapping) else None
        resolved = parameters.get(name) if isinstance(parameters, Mapping) else None
        if not isinstance(resolved, Mapping):
            raise ValueError(f"Unknown OpenAPI parameter reference: {reference}")
        return self._resolve_parameter(resolved, document)

    def _validate_filter_names(self, names: Mapping[str, Any]) -> None:
        try:
            self.api._validate_request_target("GET", self.url, dict(names))
            if not self.api.strict_filters:
                return
            if self._allowed_filter_names is None:
                document = self.api.openapi()
                path = urlsplit(self.url).path
                api_prefix = path.rfind("/api/")
                if api_prefix >= 0:
                    path = path[api_prefix:]
                paths = document.get("paths") if isinstance(document, Mapping) else None
                path_item = paths.get(path) if isinstance(paths, Mapping) else None
                get_operation = path_item.get("get") if isinstance(path_item, Mapping) else None
                if not isinstance(path_item, Mapping) or not isinstance(get_operation, Mapping):
                    raise ValueError(f"OpenAPI has no collection GET operation for {path}")
                parameters = [
                    *path_item.get("parameters", []),
                    *get_operation.get("parameters", []),
                ]
                allowed: set[str] = set()
                for parameter in parameters:
                    resolved = self._resolve_parameter(parameter, document)
                    if resolved.get("in") == "query" and isinstance(resolved.get("name"), str):
                        allowed.add(resolved["name"])
                self._allowed_filter_names = frozenset(allowed)
            unknown = sorted(
                name
                for name, value in names.items()
                if value is not None and name not in self._allowed_filter_names
            )
            if unknown:
                from ..exceptions import ParameterValidationError

                raise ParameterValidationError("Unknown filter parameters: " + ", ".join(unknown))
        finally:
            names = None  # type: ignore[assignment]

    @public_boundary
    def get(self, id: Any = None, **unique_filters: Any) -> Record | None:
        """Return one detail record or resolve one unique filtered result."""
        from .query import Request

        if id is not None:
            from ..exceptions import RequestError

            try:
                response = Request(self.api, f"{self.url}{id}/").get()
            except RequestError as exc:
                if exc.status_code == 404:
                    return None
                raise
            if isinstance(response.data, dict):
                return self.return_obj(response.data, etag=response.etag)
            return None
        record_set = self.filter(**unique_filters)
        record = next(record_set, None)
        if record is None:
            return None
        if next(record_set, None) is not None:
            raise ValueError("get() returned more than one result; use filter() or all() instead")
        return record

    @public_boundary
    def filter(self, *args: Any, **filters: Any) -> RecordSet:
        """Build a lazy filtered collection query."""
        controls: dict[str, Any] = {}
        validation_controls: dict[str, Any] = {}
        key: Any = None
        value: Any = None
        try:
            if len(args) > 1:
                from ..exceptions import ParameterValidationError

                raise ParameterValidationError("filter accepts at most one freeform query")
            if args:
                filters["q"] = args[0]
            control_names = {"limit", "offset", "start", "brief", "fields", "omit"}
            for key in tuple(filters):
                if key in control_names:
                    value = filters.pop(key)
                    if value is not None:
                        controls[key] = value
            if controls.get("start") is not None and controls.get("offset") is not None:
                from ..exceptions import ParameterValidationError

                raise ParameterValidationError("start and offset are mutually exclusive")
            validation_controls = dict(controls)
            if self.api.pagination == "keyset" and validation_controls.get("offset") is None:
                validation_controls.setdefault("start", 0)
            self._validate_filter_names({**filters, **validation_controls})
            return RecordSet(self, filters=filters, controls=controls)
        finally:
            args = None  # type: ignore[assignment]
            filters = None  # type: ignore[assignment]
            controls = None  # type: ignore[assignment]
            validation_controls = None  # type: ignore[assignment]
            key = None
            value = None

    @public_boundary
    def all(self, **controls: Any) -> RecordSet:
        """Build a lazy collection query for this endpoint."""
        validation_controls: dict[str, Any] = {}
        try:
            controls = {key: value for key, value in controls.items() if value is not None}
            if controls.get("start") is not None and controls.get("offset") is not None:
                from ..exceptions import ParameterValidationError

                raise ParameterValidationError("start and offset are mutually exclusive")
            validation_controls = dict(controls)
            if self.api.pagination == "keyset" and validation_controls.get("offset") is None:
                validation_controls.setdefault("start", 0)
            self._validate_filter_names(validation_controls)
            return RecordSet(self, controls=controls)
        finally:
            controls = None  # type: ignore[assignment]
            validation_controls = None  # type: ignore[assignment]

    @public_boundary
    def count(self, *args: Any, **filters: Any) -> int:
        """Return the server-reported count for a filtered collection."""
        from .query import Request

        response: Any = None
        payload: Any = None
        try:
            if len(args) > 1:
                from ..exceptions import ParameterValidationError

                raise ParameterValidationError("count accepts at most one freeform query")
            if args:
                filters["q"] = args[0]
            filters.pop("limit", None)
            self._validate_filter_names({**filters, "limit": 1})
            response = Request(self.api, self.url).get(params={**filters, "limit": 1})
            payload = response.data
            if isinstance(payload, dict) and payload.get("count_capped"):
                from ..exceptions import CountCappedError

                raise CountCappedError(int(payload.get("count") or 0))
            if isinstance(payload, dict) and isinstance(payload.get("count"), int):
                return int(payload["count"])
            if isinstance(payload, list):
                return len(payload)
            return 0
        finally:
            args = None  # type: ignore[assignment]
            filters = None  # type: ignore[assignment]
            response = None
            payload = None

    @public_boundary
    def choices(self) -> dict[str, list[Any]]:
        """Return field choices advertised by the collection OPTIONS response."""
        if self._choices is not None:
            return self._choices
        from .query import Request

        response = Request(self.api, self.url).options()
        payload = response.data
        actions = payload.get("actions") if isinstance(payload, Mapping) else None
        action_fields = None
        if isinstance(actions, Mapping):
            action_fields = actions.get("POST") or actions.get("PUT")
        if not isinstance(action_fields, Mapping):
            raise ValueError(f"Unexpected OPTIONS response format at {self.url}")
        self._choices = {
            field: definition["choices"]
            for field, definition in action_fields.items()
            if isinstance(definition, Mapping) and isinstance(definition.get("choices"), list)
        }
        return self._choices

    @public_boundary
    def create(self, data: Any = None, **fields: Any) -> Record | list[Record] | None:
        """Create one or more resources on the collection endpoint."""
        from .query import Request

        payload: Any = None
        response: Any = None
        result: Any = None
        try:
            self._reject_read_only_mutation("POST")
            if data is not None and fields:
                from ..exceptions import ParameterValidationError

                raise ParameterValidationError("create accepts either a payload or keyword fields")
            payload = fields if data is None else data
            response = Request(self.api, self.url).post(payload)
            result = response.data
            if isinstance(result, Mapping) and "results" in result:
                result = result["results"]
            if isinstance(result, list):
                return [self.return_obj(dict(item)) for item in result if isinstance(item, Mapping)]
            if isinstance(result, Mapping):
                return self.return_obj(dict(result), etag=response.etag)
            return None
        finally:
            data = None
            fields = None  # type: ignore[assignment]
            payload = None
            response = None
            result = None

    @public_boundary
    def action(
        self,
        name: str,
        *,
        method: str = "POST",
        data: Any = None,
        etag: str | None = None,
    ) -> Any:
        """Invoke one schema-defined collection action without a record ID."""
        from ..exceptions import ParameterValidationError
        from .query import Request

        headers: dict[str, str] | None = None
        response: Any = None
        try:
            action_path = validate_action_path(name)
            self._reject_read_only_mutation(method, f"{self.url}{action_path}/")
            verb = method.upper()
            if verb not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
                raise ParameterValidationError(f"unsupported action HTTP method: {method}")
            headers = {"If-Match": etag} if etag else None
            response = Request(self.api, f"{self.url}{action_path}/").send(
                verb, data, headers=headers
            )
            return self._action_response_data(response)
        finally:
            data = None
            etag = None
            headers = None
            response = None

    def _action_response_data(self, response: Any) -> Any:
        """Decode one action response while preserving JSON, text, and 204 shapes."""
        raw_result: Any = None
        result: Any = None
        decode_error: BaseException | None = None
        try:
            if response.status_code == 204:
                return None
            raw_result = response.data
            if "json" in response.headers.get("Content-Type", "").lower():
                if isinstance(raw_result, str):
                    try:
                        result = json.loads(raw_result)
                    except (ValueError, RecursionError) as error:
                        decode_error = error
                    if decode_error is not None:
                        from ..exceptions import ContentError

                        content_error = ContentError(
                            method=response.method,
                            url=response.url,
                            status_code=response.status_code,
                            reason="",
                            headers=response.headers,
                            secrets=(self.api.token,) if self.api.token else (),
                        )
                        decode_error = None
                        raise content_error from None
                else:
                    result = raw_result
            else:
                result = raw_result
            return self._action_result(result, response.etag)
        finally:
            raw_result = None
            result = None
            decode_error = None

    def _action_result(self, result: Any, etag: str | None) -> Any:
        if isinstance(result, Mapping):
            values = dict(result)
            if values.get("id") is not None:
                return self.return_obj(values, etag=etag)
            return values
        if isinstance(result, list):
            return [
                self.return_obj(dict(item))
                if isinstance(item, Mapping) and item.get("id") is not None
                else dict(item)
                if isinstance(item, Mapping)
                else item
                for item in result
            ]
        return result

    def _detail_etag(self, identifier: Any) -> str:
        from ..exceptions import ParameterValidationError
        from .query import Request

        detail_url = f"{self.url}{identifier}/"
        response = Request(self.api, detail_url).get()
        if not isinstance(response.etag, str) or not response.etag:
            raise ParameterValidationError(
                f"bulk mutation item {identifier} requires a usable detail ETag"
            )
        return response.etag

    @public_boundary
    def update(self, items: list[Any]) -> Record | list[Record] | None:
        """Bulk-patch records with one optimistic-concurrency header."""
        from .query import Request

        payload: list[dict[str, Any]] = []
        etags: list[str] = []
        response: Any = None
        item: Any = None
        identifier: Any = None
        etag: Any = None
        values: dict[str, Any] = {}
        try:
            self._reject_read_only_mutation("PATCH")
            if not isinstance(items, list) or not items:
                from ..exceptions import ParameterValidationError

                raise ParameterValidationError("update requires a non-empty list")
            for item in items:
                identifier = None
                etag = None
                values = {}
                if isinstance(item, Record):
                    identifier = getattr(item, "id", None)
                    etag = item.etag
                    values = {"id": identifier, **item.updates()}
                elif isinstance(item, Mapping):
                    identifier = item.get("id")
                    etag = item.get("etag") or item.get("_etag")
                    values = {
                        key: value
                        for key, value in item.items()
                        if key not in {"etag", "_etag", "url"}
                    }
                else:
                    from ..exceptions import ParameterValidationError

                    raise ParameterValidationError(
                        "bulk update items must be Records or mappings with an ID"
                    )
                if identifier is None:
                    from ..exceptions import ParameterValidationError

                    raise ParameterValidationError("every bulk update item requires an ID")
                if not isinstance(etag, str) or not etag:
                    etag = self._detail_etag(identifier)
                    if isinstance(item, Record):
                        item._etag = etag
                payload.append(values)
                etags.append(etag)
                item = None
                values = None  # type: ignore[assignment]
            response = Request(self.api, self.url).patch(
                payload, headers={"If-Match": ",".join(etags)}
            )
            return self._records_from_response(response.data, response.etag)
        finally:
            items = None  # type: ignore[assignment]
            item = None
            identifier = None
            etag = None
            values = None  # type: ignore[assignment]
            payload = None  # type: ignore[assignment]
            etags = None  # type: ignore[assignment]
            response = None

    def _records_from_response(
        self, result: Any, etag: str | None = None
    ) -> Record | list[Record] | None:
        if isinstance(result, Mapping) and "results" in result:
            result = result["results"]
        if isinstance(result, list):
            return [self.return_obj(dict(item)) for item in result if isinstance(item, Mapping)]
        if isinstance(result, Mapping):
            return self.return_obj(dict(result), etag=etag)
        return None

    @public_boundary
    def delete(self, items: Any) -> bool:
        """Bulk-delete records with one ETag header."""
        from .query import Request

        payload: list[dict[str, Any]] = []
        etags: list[str] = []
        response: Any = None
        item: Any = None
        identifier: Any = None
        etag: Any = None
        try:
            self._reject_read_only_mutation("DELETE")
            if isinstance(items, RecordSet):
                items = list(items)
            if not isinstance(items, list) or not items:
                from ..exceptions import ParameterValidationError

                raise ParameterValidationError("delete requires a non-empty list or RecordSet")
            for item in items:
                identifier = None
                etag = None
                if isinstance(item, Record):
                    identifier = getattr(item, "id", None)
                    etag = item.etag
                elif isinstance(item, Mapping):
                    identifier = item.get("id")
                    etag = item.get("etag") or item.get("_etag")
                elif isinstance(item, (int, str)) and not isinstance(item, bool):
                    identifier = item
                else:
                    from ..exceptions import ParameterValidationError

                    raise ParameterValidationError(
                        "bulk delete items must be scalar IDs, Records, or mappings"
                    )
                if identifier is None:
                    from ..exceptions import ParameterValidationError

                    raise ParameterValidationError("every bulk delete item requires an ID")
                if not isinstance(etag, str) or not etag:
                    etag = self._detail_etag(identifier)
                    if isinstance(item, Record):
                        item._etag = etag
                payload.append({"id": identifier})
                etags.append(etag)
                item = None
            response = Request(self.api, self.url).delete(
                payload, headers={"If-Match": ",".join(etags)}
            )
            return response.status_code in {200, 202, 204}
        finally:
            items = None
            item = None
            identifier = None
            etag = None
            payload = None  # type: ignore[assignment]
            etags = None  # type: ignore[assignment]
            response = None

    def __repr__(self) -> str:
        return f"Endpoint({self.url!r})"
