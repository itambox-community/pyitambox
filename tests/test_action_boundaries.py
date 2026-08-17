from __future__ import annotations

import responses


def test_successful_204_action_refreshes_record_etag_before_returning_none() -> None:
    from pyitambox import api

    action_url = "https://itam.example.test/api/assets/assets/7/checkin/"
    with responses.RequestsMock() as mocked:
        mocked.add(
            responses.POST,
            action_url,
            status=204,
            headers={"ETag": 'W/"v2"'},
        )
        record = api("https://itam.example.test").assets.assets.return_obj(
            {"id": 7, "name": "Asset"}, etag='W/"v1"'
        )

        result = record.action("checkin")

    assert result is None
    assert record.etag == 'W/"v2"'
