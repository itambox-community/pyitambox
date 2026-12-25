from __future__ import annotations


def test_record_supports_mapping_reads_and_safe_nested_parsing() -> None:
    from pyitambox import api

    client = api("https://itambox.example.com")
    record = client.assets.assets.return_obj(
        {
            "id": 7,
            "name": "Laptop",
            "owner": {
                "id": 3,
                "name": "Alex",
                "url": "https://itambox.example.com/api/users/users/3/",
            },
            "raw_json": {"id": "not-a-resource", "arbitrary": [1, 2]},
        }
    )

    assert record.name == "Laptop"
    assert record["name"] == "Laptop"
    assert record.owner.name == "Alex"
    assert record.raw_json == {"id": "not-a-resource", "arbitrary": [1, 2]}
    assert dict(record)["owner"] == {
        "id": 3,
        "name": "Alex",
        "url": "https://itambox.example.com/api/users/users/3/",
    }
    assert repr(record) == "Laptop"


def test_record_updates_track_changes_and_serialize_nested_ids_safely() -> None:
    from pyitambox import api

    client = api("https://itambox.example.com")
    record = client.assets.assets.return_obj(
        {
            "id": 7,
            "name": "Laptop",
            "description": "old",
            "nullable": "present",
            "owner": {
                "id": 3,
                "name": "Alex",
                "url": "https://itambox.example.com/api/users/users/3/",
            },
            "raw_json": {"arbitrary": [1, {"value": True}]},
            "url": "https://itambox.example.com/api/assets/assets/7/",
        }
    )
    record.description = "new"
    record.nullable = None
    record.owner = client.assets.assets.return_obj({"id": 9, "name": "Sam"})
    record.client_only = "ignored?"

    assert record.updates() == {
        "description": "new",
        "nullable": None,
        "owner": 9,
        "client_only": "ignored?",
    }
    assert "url" not in record.serialize()
    assert record.updates() == record.updates()
