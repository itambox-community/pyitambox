from __future__ import annotations

import responses


def test_public_exports_are_runtime_types_used_by_api_objects() -> None:
    import pyitambox
    from pyitambox.core.response import Record as RuntimeRecord
    from pyitambox.core.response import RecordSet as RuntimeRecordSet

    assert pyitambox.Record is RuntimeRecord
    assert pyitambox.RecordSet is RuntimeRecordSet

    collection_url = "https://itam.example.test/api/assets/assets/"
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
        client = pyitambox.api("https://itam.example.test")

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
