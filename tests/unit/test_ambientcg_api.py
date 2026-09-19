"""ambientCG API client with mocked httpx (no network, no Blender)."""

import json
import os
import zipfile
from unittest import mock

from blender_mcp_suite.tools import ambientcg


def _response(payload):
    response = mock.Mock()
    response.json.return_value = payload
    response.raise_for_status.return_value = None
    return response


def _downloads(*attributes):
    return {
        "default": {
            "title": "default",
            "downloadFiletypeCategories": {
                "zip": {
                    "title": "zip",
                    "downloads": [
                        {
                            "downloadLink": f"https://ambientcg.com/get?file=X_{attr}.zip",
                            "fileName": f"X_{attr}.zip",
                            "attribute": attr,
                            "filetype": "zip",
                        }
                        for attr in attributes
                    ],
                }
            },
        }
    }


def _asset_payload(asset_id="Bricks104", *attributes):
    return {
        "numberOfResults": 1,
        "foundAssets": [
            {
                "assetId": asset_id,
                "displayName": "Bricks 104",
                "tags": ["bricks", "red"],
                "downloadFolders": _downloads(*attributes),
            }
        ],
    }


def test_search_assets_shapes_and_params():
    payload = _asset_payload("Bricks104", "1K-JPG", "2K-JPG", "2K-PNG")
    with mock.patch.object(ambientcg.httpx, "get", return_value=_response(payload)) as get:
        results = ambientcg.search_assets("bricks", asset_type="Material", limit=5)
    assert results == [
        {
            "id": "Bricks104",
            "name": "Bricks 104",
            "tags": ["bricks", "red"],
            "resolutions": ["1K-JPG", "2K-JPG", "2K-PNG"],
        }
    ]
    args, kwargs = get.call_args
    assert kwargs["params"] == {
        "type": "Material",
        "limit": 5,
        "include": "tagData,downloadData",
        "q": "bricks",
    }
    assert "blender-mcp-suite" in kwargs["headers"]["User-Agent"]


def test_search_assets_omits_empty_query():
    with mock.patch.object(
        ambientcg.httpx, "get", return_value=_response({"foundAssets": []})
    ) as get:
        assert ambientcg.search_assets("", asset_type="HDRI", limit=3) == []
    assert "q" not in get.call_args[1]["params"]
    assert get.call_args[1]["params"]["type"] == "HDRI"


def test_fetch_asset_not_found_returns_none():
    payload = {"numberOfResults": 0, "foundAssets": []}
    with mock.patch.object(ambientcg.httpx, "get", return_value=_response(payload)):
        assert ambientcg.fetch_asset("NopeNope999") is None


def test_select_download_prefers_jpg_then_png_then_plain():
    downloads = ambientcg.iter_downloads({"downloadFolders": _downloads("2K-JPG", "2K-PNG", "4K-PNG", "2K")})
    assert ambientcg.select_download(downloads, "2K")["attribute"] == "2K-JPG"
    assert ambientcg.select_download(downloads, "4K")["attribute"] == "4K-PNG"
    # plain attribute (HDRI zips) matched when no -JPG/-PNG variant exists
    hdri = ambientcg.iter_downloads({"downloadFolders": _downloads("1K", "2K", "8K")})
    assert ambientcg.select_download(hdri, "8K")["attribute"] == "8K"
    assert ambientcg.select_download(hdri, "16K") is None


def test_download_file_uses_cache(tmp_path):
    dest = tmp_path / "cached.zip"
    dest.write_bytes(b"existing")
    with mock.patch.object(ambientcg.httpx, "stream") as stream:
        result = ambientcg.download_file("http://example.com/x.zip", str(dest))
    assert result == str(dest)
    stream.assert_not_called()  # cache hit: no network


def test_download_file_404_leaves_no_file(tmp_path):
    dest = tmp_path / "missing.zip"
    response = mock.MagicMock()
    response.raise_for_status.side_effect = ambientcg.httpx.HTTPStatusError(
        "404", request=mock.Mock(), response=mock.Mock(status_code=404)
    )
    stream_cm = mock.MagicMock()
    stream_cm.__enter__.return_value = response
    with mock.patch.object(ambientcg.httpx, "stream", return_value=stream_cm):
        try:
            ambientcg.download_file("http://example.com/gone.zip", str(dest))
        except ambientcg.httpx.HTTPStatusError:
            pass
        else:
            raise AssertionError("expected HTTPStatusError")
    assert not dest.exists()


def _make_zip(path, names):
    os.makedirs(os.path.dirname(str(path)) or ".", exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        for name in names:
            zf.writestr(name, b"data")


def test_extract_zip_keeps_only_images(tmp_path):
    zip_path = tmp_path / "Bricks104_2K-JPG.zip"
    _make_zip(
        zip_path,
        [
            "Bricks104_2K-JPG_Color.jpg",
            "Bricks104_2K-JPG_NormalGL.jpg",
            "Bricks104_2K-JPG.blend",
            "Bricks104_2K-JPG.usdc",
        ],
    )
    extracted = ambientcg.extract_zip(str(zip_path), str(tmp_path / "out"))
    names = sorted(p.split("\\")[-1].split("/")[-1] for p in extracted)
    assert names == ["Bricks104_2K-JPG_Color.jpg", "Bricks104_2K-JPG_NormalGL.jpg"]


def test_find_pbr_maps_handles_missing_maps(tmp_path):
    paths = [
        str(tmp_path / "X_2K-JPG_Color.jpg"),
        str(tmp_path / "X_2K-JPG_NormalGL.jpg"),
        str(tmp_path / "X_2K-JPG_NormalDX.jpg"),  # DirectX normal must be ignored
        str(tmp_path / "X_2K-JPG_Roughness.jpg"),
        str(tmp_path / "X_2K-JPG_AmbientOcclusion.jpg"),  # unused by setup
    ]
    maps = ambientcg.find_pbr_maps(paths)
    assert set(maps) == {"diffuse_path", "normal_path", "roughness_path"}
    assert maps["normal_path"].endswith("_NormalGL.jpg")
    assert ambientcg.find_pbr_maps([str(tmp_path / "readme.txt")]) == {}


def test_find_hdri_file_skips_tonemapped_jpg():
    paths = ["a/DaySky_1K_TONEMAPPED.jpg", "a/DaySky_1K_HDR.exr", "a/DaySky.png"]
    assert ambientcg.find_hdri_file(paths) == "a/DaySky_1K_HDR.exr"
    assert ambientcg.find_hdri_file(["a/preview.jpg"]) is None


class _FakeMCP:
    def __init__(self):
        self.tools = {}

    def tool(self):
        def decorator(fn):
            self.tools[fn.__name__] = fn
            return fn

        return decorator


def _register():
    mcp, conn = _FakeMCP(), mock.Mock()
    ambientcg.register(mcp, conn)
    return mcp, conn


def test_download_texture_unknown_asset_is_graceful():
    mcp, conn = _register()
    payload = {"numberOfResults": 0, "foundAssets": []}
    with mock.patch.object(ambientcg.httpx, "get", return_value=_response(payload)):
        result = json.loads(mcp.tools["ambientcg_download_texture"]("NopeNope999"))
    assert "not found" in result["error"]
    conn.send_command.assert_not_called()


def test_download_texture_builds_material_and_assigns(tmp_path, monkeypatch):
    mcp, conn = _register()
    conn.send_command.return_value = {"ok": True}
    monkeypatch.setattr(ambientcg.CONFIG, "download_dir", str(tmp_path))
    payload = _asset_payload("Bricks104", "2K-JPG")

    def fake_download(url, dest_path):
        _make_zip(
            dest_path,
            ["Bricks104_2K-JPG_Color.jpg", "Bricks104_2K-JPG_Roughness.jpg"],
        )
        return dest_path

    with mock.patch.object(ambientcg.httpx, "get", return_value=_response(payload)):
        with mock.patch.object(ambientcg, "download_file", side_effect=fake_download):
            result = json.loads(
                mcp.tools["ambientcg_download_texture"]("Bricks104", assign_to=["Cube"])
            )
    assert set(result["downloaded"]) == {"diffuse_path", "roughness_path"}
    setup_call = conn.send_command.call_args_list[0]
    assert setup_call[0][0] == "material_texture_setup"
    assert setup_call[0][1]["material_name"] == "Bricks104"
    assert setup_call[0][1]["diffuse_path"].endswith("_Color.jpg")
    assert "normal_path" not in setup_call[0][1]  # missing map handled gracefully
    assign_call = conn.send_command.call_args_list[1]
    assert assign_call[0][0] == "material_assign"
    assert assign_call[0][1]["object_names"] == ["Cube"]


def test_download_hdri_extracts_exr_and_sets_world(tmp_path, monkeypatch):
    mcp, conn = _register()
    conn.send_command.return_value = {"ok": True}
    monkeypatch.setattr(ambientcg.CONFIG, "download_dir", str(tmp_path))
    payload = {
        "numberOfResults": 1,
        "foundAssets": [
            {
                "assetId": "DaySkyHDRI067B",
                "displayName": "Day Sky HDRI 067 B",
                "tags": [],
                "downloadFolders": _downloads("1K", "2K"),
            }
        ],
    }

    def fake_download(url, dest_path):
        _make_zip(
            dest_path,
            ["DaySkyHDRI067B_2K_HDR.exr", "DaySkyHDRI067B_2K_TONEMAPPED.jpg"],
        )
        return dest_path

    with mock.patch.object(ambientcg.httpx, "get", return_value=_response(payload)):
        with mock.patch.object(ambientcg, "download_file", side_effect=fake_download):
            result = json.loads(mcp.tools["ambientcg_download_hdri"]("DaySkyHDRI067B"))
    assert result["path"].endswith("_HDR.exr")
    world_call = conn.send_command.call_args
    assert world_call[0][0] == "world_environment"
    assert world_call[0][1]["hdri_path"].endswith("_HDR.exr")
    assert world_call[0][1]["strength"] == 1.0


def test_download_hdri_missing_resolution_is_graceful(tmp_path, monkeypatch):
    mcp, conn = _register()
    monkeypatch.setattr(ambientcg.CONFIG, "download_dir", str(tmp_path))
    payload = _asset_payload("DaySkyHDRI067B", "1K", "2K")
    with mock.patch.object(ambientcg.httpx, "get", return_value=_response(payload)):
        result = json.loads(
            mcp.tools["ambientcg_download_hdri"]("DaySkyHDRI067B", resolution="16K")
        )
    assert "no download found" in result["error"]
    conn.send_command.assert_not_called()
