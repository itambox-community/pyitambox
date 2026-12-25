from __future__ import annotations

import responses


def test_successful_204_action_refreshes_record_etag_before_returning_none() -> None:
    from pyitambox import api

    action_url = "https://itambox.example.com/api/assets/assets/7/checkin/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.POST,
            action_url,
            status=204,
            headers={"ETag": 'W/"v2"'},
        )
        record = api("https://itambox.example.com").assets.assets.return_obj(
            {"id": 7, "name": "Asset"}, etag='W/"v1"'
        )

        result = record.action("checkin")

    assert result is None
    assert record.etag == 'W/"v2"'


def test_asset_disposal_cancel_refreshes_etag_and_returns_record() -> None:
    from pyitambox import api

    action_url = "https://itambox.example.com/api/assets/asset-disposals/20/cancel/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.POST,
            action_url,
            json={"id": 20, "status": "cancelled"},
            headers={"ETag": 'W/"v2"'},
            status=200,
        )
        record = api("https://itambox.example.com").assets.asset_disposals.return_obj(
            {"id": 20, "status": "disposed"}, etag='W/"v1"'
        )

        result = record.cancel(reason="logged in error", etag=True)
        request = mocked.calls[0].request

    assert request.headers["If-Match"] == 'W/"v1"'
    assert result.id == 20
    assert result.etag == 'W/"v2"'


def test_category_default_fieldsets_put_maps_409_to_conflict_error() -> None:
    import pytest

    from pyitambox import api
    from pyitambox.exceptions import ConflictError

    action_url = "https://itambox.example.com/api/assets/categories/40/default-fieldsets/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.PUT,
            action_url,
            json={"detail": "stale fieldset selection"},
            status=409,
        )
        record = api("https://itambox.example.com").assets.categories.return_obj({"id": 40})

        with pytest.raises(ConflictError):
            record.replace_default_fieldsets(fieldsets=[1, 2])
