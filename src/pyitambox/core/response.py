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

import re
from collections.abc import Callable, Iterator, Mapping
from functools import wraps
from typing import Any, cast

_ACTION_SEGMENT_PATTERN = re.compile(r"^[A-Za-z0-9._~-]+$")


def public_boundary[Return, **Parameters](
    function: Callable[Parameters, Return],
) -> Callable[Parameters, Return]:
    @wraps(function)
    def bounded(*args: Parameters.args, **kwargs: Parameters.kwargs) -> Return:
        try:
            return function(*args, **kwargs)
        except (KeyboardInterrupt, SystemExit, GeneratorExit):
            raise
        except BaseException as error:
            BaseException.__setattr__(error, "__traceback__", None)
            raise
        finally:
            args = None  # type: ignore[assignment]
            kwargs = None  # type: ignore[assignment]

    return bounded


def validate_action_path(name: str) -> str:
    """Validate one schema-defined action path made of literal segments."""
    from ..exceptions import ParameterValidationError

    segments = name.split("/") if isinstance(name, str) else []
    if not segments or any(
        not segment or segment in {".", ".."} or _ACTION_SEGMENT_PATTERN.fullmatch(segment) is None
        for segment in segments
    ):
        raise ParameterValidationError(
            "action name must be one or more non-empty, literal path segments"
        )
    return "/".join(segments)


def _is_nested_resource(value: Mapping[str, Any]) -> bool:
    return isinstance(value.get("url"), str) and bool(value["url"])


class _NestedRecord(Mapping[str, Any]):
    """Read-only API representation nested inside a top-level record."""

    _values: dict[str, Any]

    def __init__(self, values: Mapping[str, Any]) -> None:
        object.__setattr__(
            self,
            "_values",
            {key: self._parse_value(item) for key, item in values.items()},
        )

    @classmethod
    def _parse_value(cls, value: Any) -> Any:
        if isinstance(value, Mapping):
            if _is_nested_resource(value):
                return cls(value)
            return {key: cls._parse_value(item) for key, item in value.items()}
        if isinstance(value, list):
            return [cls._parse_value(item) for item in value]
        return value

    def __getattr__(self, key: str) -> Any:
        try:
            return self._values[key]
        except KeyError as exc:
            raise AttributeError(key) from exc

    def __setattr__(self, key: str, value: Any) -> None:
        if key.startswith("_"):
            object.__setattr__(self, key, value)
        else:
            self._values[key] = value

    def __getitem__(self, key: str) -> Any:
        return self._values[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)

    def __repr__(self) -> str:
        return repr(self._values)


def _plain_value(value: Any) -> Any:
    if isinstance(value, _NestedRecord):
        return {key: _plain_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_plain_value(item) for item in value]
    if isinstance(value, Mapping):
        return {key: _plain_value(item) for key, item in value.items()}
    return value


class RecordSet:
    """A lazily evaluated collection returned by list endpoints."""

    def __init__(
        self,
        endpoint: Any,
        *,
        filters: dict[str, Any] | None = None,
        controls: dict[str, Any] | None = None,
    ) -> None:
        self.endpoint = endpoint
        self.filters = dict(filters or {})
        self.controls = dict(controls or {})
        self._records: list[Record] = []
        self._position = 0
        self._exhausted = False
        self._page_results: list[Any] = []
        self._page_position = 0
        self._current_url: str | None = None
        self._raw_next_url: Any = None
        self._first_request = True
        self._offset = False
        self.count: int | None = None
        self.count_capped = False

    def __iter__(self) -> Iterator[Record]:
        while True:
            try:
                yield next(self)
            except StopIteration:
                return

    @public_boundary
    def __next__(self) -> Record:
        if self._position < len(self._records):
            record = self._records[self._position]
            self._position += 1
            return record
        record = self._next_record()
        self._records.append(record)
        self._position += 1
        return record

    def __length_hint__(self) -> int:
        return 0

    @public_boundary
    def __len__(self) -> int:
        if self.count_capped and not self._exhausted:
            while not self._exhausted:
                try:
                    self._records.append(self._next_record())
                except StopIteration:
                    self._exhausted = True
            return len(self._records)
        if self.count is None and not self._exhausted:
            while self.count is None and not self.count_capped and not self._exhausted:
                try:
                    self._records.append(self._next_record())
                except StopIteration:
                    self._exhausted = True
        if self.count_capped:
            while not self._exhausted:
                try:
                    self._records.append(self._next_record())
                except StopIteration:
                    self._exhausted = True
            return len(self._records)
        if self.count is not None:
            return self.count
        return len(self._records)

    def update(self) -> Any:
        """Bulk-update the records already loaded in this collection."""
        return self.endpoint.update(list(self._records))

    def delete(self) -> bool:
        """Bulk-delete the records already loaded in this collection."""
        return cast(bool, self.endpoint.delete(list(self._records)))

    def _next_record(self) -> Record:
        while True:
            if self._page_position >= len(self._page_results) and self._raw_next_url is not None:
                self._advance_next_url()
            if self._page_position < len(self._page_results):
                item = self._page_results[self._page_position]
                if isinstance(item, Mapping):
                    record = cast(Record, self.endpoint.return_obj(dict(item)))
                    self._page_position += 1
                    return record
                self._page_position += 1
                continue
            if not self._first_request and self._current_url is None:
                self._exhausted = True
                raise StopIteration
            self._load_next_page()

    def _advance_next_url(self) -> None:
        current_url = self._current_url
        raw_next_url = self._raw_next_url
        next_url: str | None = None
        try:
            if current_url is not None and raw_next_url is not None:
                next_url = self.endpoint.api._pagination_url(current_url, str(raw_next_url))
                self._current_url = next_url
            self._raw_next_url = None
        finally:
            current_url = None
            raw_next_url = None
            next_url = None

    def _load_next_page(self) -> None:
        from .query import Request

        params: dict[str, Any] = {}
        current_url: str | None = None
        next_url: str | None = None
        response: Any = None
        payload: Any = None
        results: list[Any] = []
        raw_next_url: Any = None
        try:
            if self._first_request:
                params = {**self.filters, **self.controls}
                self._offset = "offset" in params
                if self.endpoint.api.pagination == "keyset" and not self._offset:
                    params.setdefault("start", 0)
                current_url = self.endpoint.url
            else:
                current_url = self._current_url
            if current_url is None:
                self._exhausted = True
                self._page_results = []
                return
            response = Request(self.endpoint.api, current_url).get(
                params=params if self._first_request else None
            )
            self._first_request = False
            payload = response.data
            if isinstance(payload, Mapping) and "results" in payload:
                count = payload.get("count")
                self.count = int(count) if isinstance(count, int) else None
                self.count_capped = bool(payload.get("count_capped", False))
                raw_results = payload.get("results") or []
                results = list(raw_results) if isinstance(raw_results, list) else []
                raw_next_url = payload.get("next")
            elif isinstance(payload, list):
                self.count = len(payload)
                self.count_capped = False
                results = payload
                raw_next_url = None
            else:
                self.count = 1
                self.count_capped = False
                results = [payload]
                raw_next_url = None
            self._page_results = results
            self._page_position = 0
            if self._offset or not raw_next_url:
                self._current_url = None
                self._raw_next_url = None
            else:
                next_url = current_url
                self._current_url = next_url
                self._raw_next_url = raw_next_url
            self._exhausted = self._current_url is None and not results
        finally:
            params = None  # type: ignore[assignment]
            current_url = None
            next_url = None
            response = None
            payload = None
            results = None  # type: ignore[assignment]
            raw_next_url = None


class Record:
    """A dynamic resource record parsed from an API mapping."""

    _METADATA_FIELDS = frozenset({"url", "etag"})

    @public_boundary
    def __init__(
        self,
        values: Mapping[str, Any],
        api: Any,
        endpoint: Any,
        *,
        etag: str | None = None,
    ) -> None:
        self._api = api
        self._endpoint = endpoint
        self._etag = etag
        self._initial = dict(values)
        for key, value in values.items():
            setattr(self, key, self._parse_value(value))
        self._initial_serialized = self.serialize()

    def _parse_value(self, value: Any) -> Any:
        if isinstance(value, Mapping):
            if _is_nested_resource(value):
                return _NestedRecord(value)
            return {key: self._parse_value(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self._parse_value(item) for item in value]
        return value

    @staticmethod
    def _mapping_value(value: Any) -> Any:
        if isinstance(value, Record):
            return dict(value)
        return _plain_value(value)

    @staticmethod
    def _serialize_value(value: Any) -> Any:
        if isinstance(value, Record):
            identifier = getattr(value, "id", None)
            return identifier if identifier is not None else dict(value)
        if isinstance(value, _NestedRecord):
            return _plain_value(value)
        if isinstance(value, list):
            return [Record._serialize_value(item) for item in value]
        if isinstance(value, Mapping):
            return {key: Record._serialize_value(item) for key, item in value.items()}
        return value

    @public_boundary
    def serialize(self) -> dict[str, Any]:
        """Serialize current public fields for a request payload."""
        keys = list(self._initial)
        keys.extend(key for key in self.__dict__ if not key.startswith("_") and key not in keys)
        return {
            key: self._serialize_value(getattr(self, key))
            for key in keys
            if key not in self._METADATA_FIELDS and hasattr(self, key)
        }

    @public_boundary
    def updates(self) -> dict[str, Any]:
        """Return only fields changed since record construction."""
        current = self.serialize()
        return {
            key: value
            for key, value in current.items()
            if self._initial_serialized.get(key, object()) != value
        }

    @property
    def etag(self) -> str | None:
        return self._etag

    @public_boundary
    def action(
        self,
        name: str,
        *,
        method: str = "POST",
        data: Any = None,
        etag: str | bool | None = None,
    ) -> Any:
        """Invoke one schema-defined detail action.

        Nested action paths such as ``specification-history/cleanup`` are
        accepted when every segment is a literal path segment.
        """
        from ..exceptions import ParameterValidationError
        from .query import Request

        headers: dict[str, str] | None = None
        response: Any = None
        etag_value: str | None = None
        try:
            identifier = getattr(self, "id", None)
            if identifier is None:
                raise ParameterValidationError("a record ID is required for action()")
            action_path = validate_action_path(name)
            self._endpoint._reject_read_only_mutation(
                method, f"{self._endpoint.url}{identifier}/{action_path}/"
            )
            verb = method.upper()
            if verb not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
                raise ParameterValidationError(f"unsupported action HTTP method: {method}")
            if etag is True:
                etag_value = self._etag
                if etag_value is None:
                    raise ParameterValidationError("action(etag=True) requires a current ETag")
            elif etag is None or etag is False:
                etag_value = None
            elif isinstance(etag, str) and etag:
                etag_value = etag
            else:
                raise ParameterValidationError("action ETag must be a non-empty string or True")
            headers = {"If-Match": etag_value} if etag_value is not None else None
            response = Request(self._api, f"{self._endpoint.url}{identifier}/{action_path}/").send(
                verb, data, headers=headers
            )
            if response.etag is not None:
                self._etag = response.etag
            return self._endpoint._action_response_data(response)
        finally:
            data = None
            etag = None
            etag_value = None
            headers = None
            response = None

    @public_boundary
    def save(self) -> Record | bool:
        """Patch explicit changes using the current detail ETag."""
        from .query import Request

        changes: dict[str, Any] = {}
        local_values: dict[str, Any] = {}
        detail_response: Any = None
        response: Any = None
        try:
            changes = self.updates()
            if not changes:
                return False
            identifier = getattr(self, "id", None)
            if identifier is None:
                from ..exceptions import ParameterValidationError

                raise ParameterValidationError("a record ID is required for save()")
            self._endpoint._reject_read_only_mutation("PATCH", f"{self._endpoint.url}{identifier}/")
            if self._etag is None:
                detail_response = Request(self._api, f"{self._endpoint.url}{identifier}/").get()
                local_values = {key: getattr(self, key) for key in changes}
                if isinstance(detail_response.data, Mapping):
                    server_values = dict(detail_response.data)
                    self._initial = server_values
                    for key, value in server_values.items():
                        setattr(self, key, self._parse_value(value))
                    self._initial_serialized = self.serialize()
                    for key, value in local_values.items():
                        setattr(self, key, value)
                self._etag = detail_response.etag
                if self._etag is None:
                    from ..exceptions import PreconditionRequiredError

                    raise PreconditionRequiredError(
                        method="PATCH",
                        url=f"{self._endpoint.url}{identifier}/",
                        status_code=428,
                        message="The detail response did not provide an ETag.",
                    )
            response = Request(self._api, f"{self._endpoint.url}{identifier}/").patch(
                changes, headers={"If-Match": self._etag}
            )
            if isinstance(response.data, Mapping):
                for key, value in response.data.items():
                    setattr(self, key, self._parse_value(value))
                self._initial = dict(response.data)
                self._initial_serialized = self.serialize()
            self._etag = response.etag or self._etag
            return self
        finally:
            changes = None  # type: ignore[assignment]
            local_values = None  # type: ignore[assignment]
            detail_response = None
            response = None

    @public_boundary
    def delete(self) -> bool:
        """Delete this detail record using its current ETag."""
        from .query import Request

        identifier = getattr(self, "id", None)
        if identifier is None:
            from ..exceptions import ParameterValidationError

            raise ParameterValidationError("a record ID is required for delete()")
        self._endpoint._reject_read_only_mutation("DELETE", f"{self._endpoint.url}{identifier}/")
        if self._etag is None:
            detail_response = Request(self._api, f"{self._endpoint.url}{identifier}/").get()
            self._etag = detail_response.etag
        if self._etag is None:
            from ..exceptions import PreconditionRequiredError

            raise PreconditionRequiredError(
                method="DELETE",
                url=f"{self._endpoint.url}{identifier}/",
                status_code=428,
                message="The detail response did not provide an ETag.",
            )
        response = Request(self._api, f"{self._endpoint.url}{identifier}/").delete(
            headers={"If-Match": self._etag}
        )
        return response.status_code in {200, 202, 204}

    @public_boundary
    def __getitem__(self, key: str) -> Any:
        return getattr(self, key)

    def __iter__(self) -> Iterator[tuple[str, Any]]:
        for key in self._initial:
            yield key, self._mapping_value(getattr(self, key))

    def __repr__(self) -> str:
        for key in ("name", "label", "display", "id"):
            if hasattr(self, key):
                return str(getattr(self, key))
        return f"Record({self._endpoint.name})"

    def __str__(self) -> str:
        return repr(self)
