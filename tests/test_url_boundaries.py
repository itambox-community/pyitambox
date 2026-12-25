from __future__ import annotations

import pytest


@pytest.mark.parametrize(
    ("url", "component"),
    [
        ("https://itambox.example.com?tenant=one", "query"),
        ("https://itambox.example.com#status", "fragment"),
    ],
)
def test_base_url_rejects_query_and_fragment_components(url: str, component: str) -> None:
    from pyitambox import api

    with pytest.raises(ValueError, match=component):
        api(url)


def test_base_url_keeps_subpath_and_deduplicates_api_segment() -> None:
    from pyitambox import api

    assert api("https://itambox.example.com/prefix/api").base_url == (
        "https://itambox.example.com/prefix/api/"
    )
    assert api("https://itambox.example.com/prefix/api/").base_url == (
        "https://itambox.example.com/prefix/api/"
    )


def test_base_url_rejects_userinfo_before_it_can_reach_repr_or_transport() -> None:
    from pyitambox import api

    with pytest.raises(ValueError, match="userinfo"):
        api("https://user:password@itambox.example.com")
