from __future__ import annotations

import responses


def test_choices_returns_post_field_choices_and_caches_options_response() -> None:
    from pyitambox import api

    url = "https://itambox.example.com/api/assets/assets/"
    metadata = {
        "name": "Asset",
        "actions": {
            "POST": {
                "status": {
                    "type": "choice",
                    "choices": [
                        {"value": "active", "display_name": "Active"},
                        {"value": "retired", "display_name": "Retired"},
                    ],
                },
                "name": {"type": "string"},
            }
        },
    }
    with responses.RequestsMock() as mocked:
        mocked.add(responses.OPTIONS, url, json=metadata, status=200)
        client = api("https://itambox.example.com", token="opaque-token")

        choices = client.assets.assets.choices()
        cached_choices = client.assets.assets.choices()
        call_count = len(mocked.calls)

    assert choices == {
        "status": [
            {"value": "active", "display_name": "Active"},
            {"value": "retired", "display_name": "Retired"},
        ]
    }
    assert cached_choices is choices
    assert call_count == 1


def test_choices_uses_put_metadata_when_post_is_not_advertised() -> None:
    from pyitambox import api

    url = "https://itambox.example.com/api/assets/assets/"
    metadata = {
        "actions": {"PUT": {"status": {"choices": [{"value": "active", "display_name": "Active"}]}}}
    }
    with responses.RequestsMock() as mocked:
        mocked.add(responses.OPTIONS, url, json=metadata, status=200)
        client = api("https://itambox.example.com", token="opaque-token")

        choices = client.assets.assets.choices()

    assert choices == {"status": [{"value": "active", "display_name": "Active"}]}
