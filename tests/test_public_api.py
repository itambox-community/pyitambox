from __future__ import annotations

import responses


def test_public_exports_are_runtime_types_used_by_api_objects() -> None:
    import pyitambox
    from pyitambox.core.response import Record as RuntimeRecord
    from pyitambox.core.response import RecordSet as RuntimeRecordSet

    assert pyitambox.Record is RuntimeRecord
    assert pyitambox.RecordSet is RuntimeRecordSet

    collection_url = "https://itambox.example.com/api/assets/assets/"
    detail_url = f"{collection_url}7/"
    with responses.RequestsMock() as mocked:
        mocked.add(responses.GET, detail_url, json={"id": 7, "name": "Laptop"}, status=200)
        mocked.add(
            responses.GET,
            collection_url,
            json={
                "count": 1,
                "count_capped": False,
                "next": None,
                "previous": None,
                "results": [{"id": 7, "name": "Laptop"}],
            },
            status=200,
        )
        mocked.add(responses.POST, collection_url, json={"id": 8, "name": "Desk"}, status=201)
        client = pyitambox.api("https://itambox.example.com")

        fetched = client.assets.assets.get(7)
        record_set = client.assets.assets.all()
        listed = next(record_set)
        created = client.assets.assets.create(name="Desk")

    assert isinstance(fetched, pyitambox.Record)
    assert isinstance(record_set, pyitambox.RecordSet)
    assert isinstance(listed, pyitambox.Record)
    assert isinstance(created, pyitambox.Record)


def test_api_declares_every_built_in_app_namespace_for_type_checkers() -> None:
    from pyitambox.api import BUILT_IN_APPS, Api

    assert set(Api.__annotations__) == set(BUILT_IN_APPS)


EXPECTED_PUBLIC_EXPORTS = [
    "Api",
    "AuthenticationError",
    "AuthorizationError",
    "ConflictError",
    "ContentError",
    "CountCappedError",
    "ParameterValidationError",
    "PreconditionFailedError",
    "PreconditionRequiredError",
    "ReadOnlyResourceError",
    "Record",
    "RecordSet",
    "RequestError",
    "TransportError",
    "ValidationError",
    "__version__",
    "api",
]


def test_public_export_list_is_pinned_so_a_removal_fails_the_suite() -> None:
    import pyitambox

    assert sorted(pyitambox.__all__) == sorted(EXPECTED_PUBLIC_EXPORTS)
    for name in EXPECTED_PUBLIC_EXPORTS:
        assert hasattr(pyitambox, name), name
