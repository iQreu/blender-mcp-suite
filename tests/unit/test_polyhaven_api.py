"""PolyHaven API client with mocked httpx."""

from unittest import mock

from blender_mcp_suite.tools import polyhaven


def _response(payload):
    response = mock.Mock()
    response.json.return_value = payload
    response.raise_for_status.return_value = None
    return response


def test_search_assets_limits_and_shapes():
    payload = {
        f"asset_{i}": {"name": f"Asset {i}", "categories": ["outdoor"], "download_count": i}
        for i in range(30)
    }
    with mock.patch.object(polyhaven.httpx, "get", return_value=_response(payload)) as get:
        results = polyhaven.search_assets("hdris", categories="outdoor", limit=5)
    assert len(results) == 5
    assert results[0] == {
        "id": "asset_0",
        "name": "Asset 0",
        "categories": ["outdoor"],
        "download_count": 0,
    }
    args, kwargs = get.call_args
    assert kwargs["params"] == {"type": "hdris", "categories": "outdoor"}


def test_get_files_hits_files_endpoint():
    with mock.patch.object(
        polyhaven.httpx, "get", return_value=_response({"hdri": {}})
    ) as get:
        files = polyhaven.get_files("sunset_field")
    assert files == {"hdri": {}}
    assert get.call_args[0][0].endswith("/files/sunset_field")


def test_download_file_uses_cache(tmp_path):
    dest = tmp_path / "cached.hdr"
    dest.write_bytes(b"existing")
    with mock.patch.object(polyhaven.httpx, "stream") as stream:
        result = polyhaven.download_file("http://example.com/x.hdr", str(dest))
    assert result == str(dest)
    stream.assert_not_called()  # cache hit: no network
