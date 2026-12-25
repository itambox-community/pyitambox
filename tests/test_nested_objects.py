from __future__ import annotations

import pytest
import responses


def test_nested_resources_are_read_only_and_arbitrary_mappings_track_changes() -> None:
    from pyitambox import api

    client = api("https://itambox.example.com")
    parent = client.assets.assets.return_obj(
        {
            "id": 1,
            "owner": {
                "id": 2,
                "name": "Nested",
                "url": "https://itambox.example.com/api/users/users/2/",
            },
            "config": {"id": 4, "name": "embedded", "extra": True},
            "items": [{"id": 5, "name": "raw", "extra": {"enabled": False}}],
        }
    )

    assert parent.owner.name == "Nested"
    assert isinstance(parent.config, dict)
    assert parent.config == {"id": 4, "name": "embedded", "extra": True}

    parent.owner.name = "Changed"
    parent.config["extra"] = False
    parent.items[0]["extra"]["enabled"] = True

    assert parent.updates()["owner"] == {
        "id": 2,
        "name": "Changed",
        "url": "https://itambox.example.com/api/users/users/2/",
    }
    assert parent.updates()["config"] == {"id": 4, "name": "embedded", "extra": False}
    assert parent.updates()["items"] == [{"id": 5, "name": "raw", "extra": {"enabled": True}}]

    with responses.RequestsMock() as mocked:
        for operation in ("save", "delete", "action"):
            with pytest.raises(AttributeError):
                getattr(parent.owner, operation)
        assert len(mocked.calls) == 0
