"""PolyHaven integration (lazy category 'polyhaven').

Free CC0 HDRIs, PBR texture sets and models — no API key required. HTTP and
downloads run in the MCP server process; only final file paths are handed to
Blender for import/setup.
"""

import json
import os

import httpx

from ..config import CONFIG
from ..registry import Category

API_BASE = "https://api.polyhaven.com"
CDN_TIMEOUT = 300.0

TOOLS = [
    "polyhaven_search",
    "polyhaven_download_hdri",
    "polyhaven_download_texture",
    "polyhaven_download_model",
]

# PolyHaven file-map keys -> material_texture_setup parameter names
_TEXTURE_MAP_PARAMS = {
    "Diffuse": "diffuse_path",
    "nor_gl": "normal_path",
    "Rough": "roughness_path",
    "Metal": "metallic_path",
    "Displacement": "displacement_path",
}


def _http_get_json(url: str, params: dict | None = None) -> dict:
    response = httpx.get(url, params=params, timeout=30.0, follow_redirects=True)
    response.raise_for_status()
    return response.json()


def search_assets(asset_type: str, categories: str = "", limit: int = 20) -> list[dict]:
    """Query the PolyHaven asset index. asset_type: hdris | textures | models."""
    params: dict = {"type": asset_type}
    if categories:
        params["categories"] = categories
    data = _http_get_json(f"{API_BASE}/assets", params)
    results = []
    for asset_id, info in list(data.items())[:limit]:
        results.append(
            {
                "id": asset_id,
                "name": info.get("name", asset_id),
                "categories": info.get("categories", []),
                "download_count": info.get("download_count", 0),
            }
        )
    return results


def get_files(asset_id: str) -> dict:
    """Fetch the per-resolution file map for one asset."""
    return _http_get_json(f"{API_BASE}/files/{asset_id}")


def download_file(url: str, dest_path: str) -> str:
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    if os.path.exists(dest_path) and os.path.getsize(dest_path) > 0:
        return dest_path  # cached
    with httpx.stream("GET", url, timeout=CDN_TIMEOUT, follow_redirects=True) as response:
        response.raise_for_status()
        tmp_path = dest_path + ".part"
        with open(tmp_path, "wb") as fh:
            for chunk in response.iter_bytes(65536):
                fh.write(chunk)
    os.replace(tmp_path, dest_path)
    return dest_path


def register(mcp, conn) -> None:
    @mcp.tool()
    def polyhaven_search(
        asset_type: str = "hdris", categories: str = "", limit: int = 20
    ) -> str:
        """Search PolyHaven's free CC0 library. asset_type: 'hdris' |
        'textures' | 'models'. categories is a comma-separated filter,
        e.g. 'outdoor,sunset' or 'wood' or 'furniture'."""
        return json.dumps(search_assets(asset_type, categories, limit))

    @mcp.tool()
    def polyhaven_download_hdri(
        asset_id: str, resolution: str = "2k", set_as_world: bool = True
    ) -> str:
        """Download an HDRI (resolution: 1k/2k/4k/8k) and optionally set it
        as the world environment immediately."""
        files = get_files(asset_id)
        hdri_files = files.get("hdri", {})
        res_map = hdri_files.get(resolution) or next(iter(hdri_files.values()), {})
        entry = res_map.get("hdr") or res_map.get("exr")
        if not entry:
            return json.dumps({"error": f"no HDRI file found for '{asset_id}'"})
        ext = "hdr" if "hdr" in res_map else "exr"
        dest = os.path.join(CONFIG.download_dir, "hdris", f"{asset_id}_{resolution}.{ext}")
        download_file(entry["url"], dest)
        result: dict = {"path": dest}
        if set_as_world:
            result["world"] = conn.send_command(
                "world_environment",
                {"color": None, "strength": 1.0, "hdri_path": dest, "rotation_z": 0.0},
            )
        return json.dumps(result)

    @mcp.tool()
    def polyhaven_download_texture(
        asset_id: str,
        resolution: str = "2k",
        material_name: str = "",
        assign_to: list[str] | None = None,
    ) -> str:
        """Download a PBR texture set (diffuse/normal/roughness/metal/
        displacement) and build a ready material from it. Optionally assign
        it to the given objects."""
        files = get_files(asset_id)
        material_name = material_name or asset_id
        setup_params = {"material_name": material_name, "scale": 1.0}
        downloaded = {}
        for map_key, param in _TEXTURE_MAP_PARAMS.items():
            res_map = files.get(map_key, {}).get(resolution, {})
            entry = res_map.get("jpg") or res_map.get("png")
            if not entry:
                continue
            ext = "jpg" if "jpg" in res_map else "png"
            dest = os.path.join(
                CONFIG.download_dir, "textures", asset_id, f"{map_key}_{resolution}.{ext}"
            )
            download_file(entry["url"], dest)
            setup_params[param] = dest
            downloaded[map_key] = dest
        if not downloaded:
            return json.dumps({"error": f"no texture maps found for '{asset_id}'"})
        result = {
            "downloaded": downloaded,
            "material": conn.send_command("material_texture_setup", setup_params),
        }
        if assign_to:
            result["assigned"] = conn.send_command(
                "material_assign",
                {"material_name": material_name, "object_names": assign_to, "slot": -1},
            )
        return json.dumps(result)

    @mcp.tool()
    def polyhaven_download_model(asset_id: str, resolution: str = "2k") -> str:
        """Download a model as glTF (with its textures) and import it into
        the scene. Returns imported object names."""
        files = get_files(asset_id)
        gltf_res = files.get("gltf", {}).get(resolution) or next(
            iter(files.get("gltf", {}).values()), {}
        )
        entry = gltf_res.get("gltf")
        if not entry:
            return json.dumps({"error": f"no glTF file found for '{asset_id}'"})
        base_dir = os.path.join(CONFIG.download_dir, "models", asset_id)
        main_path = os.path.join(base_dir, f"{asset_id}.gltf")
        download_file(entry["url"], main_path)
        for rel_path, include in entry.get("include", {}).items():
            download_file(include["url"], os.path.normpath(os.path.join(base_dir, rel_path)))
        imported = conn.send_command(
            "import_asset", {"path": main_path, "format": "gltf"}, timeout=300.0
        )
        return json.dumps({"path": main_path, "imported": imported})


def category() -> Category:
    return Category(
        name="polyhaven",
        description="PolyHaven free CC0 assets: search, HDRIs (auto world env), PBR texture sets (auto material), models",
        tool_names=TOOLS,
        register=register,
    )
