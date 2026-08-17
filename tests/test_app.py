from __future__ import annotations

BUILT_IN_APPS = (
    "assets",
    "compliance",
    "core",
    "extras",
    "inventory",
    "licenses",
    "organization",
    "procurement",
    "software",
    "subscriptions",
    "users",
)


def test_api_exposes_all_itambox_apps_and_dynamic_endpoints() -> None:
    import pyitambox

    client = pyitambox.api("https://itam.example.test")

    for app_name in BUILT_IN_APPS:
        app = getattr(client, app_name)
        assert app.name == app_name

    endpoint = client.assets.asset_types
    assert endpoint.url == "https://itam.example.test/api/assets/asset-types/"
    assert client.assets.asset_types is endpoint


def test_dynamic_app_supports_literal_endpoint_names_without_plugin_discovery() -> None:
    import pyitambox

    client = pyitambox.api("https://itam.example.test")

    plugin_app = client.app("plugins/example")
    assert plugin_app.name == "plugins/example"
    assert plugin_app.endpoint("custom_endpoint").url == (
        "https://itam.example.test/api/plugins/example/custom_endpoint/"
    )
    assert plugin_app.custom_endpoint.url == (
        "https://itam.example.test/api/plugins/example/custom-endpoint/"
    )
