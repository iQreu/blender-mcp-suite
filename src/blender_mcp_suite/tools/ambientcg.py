"""ambientCG integration (lazy category 'ambientcg').

Free CC0 PBR material sets and HDRIs from https://ambientcg.com — no API key
required. HTTP and downloads run in the MCP server process (zips are extracted
here too); only final file paths are handed to Blender for material/world setup.
"""

import json
import os
import zipfile

import httpx

from ..config import CONFIG
from ..registry import Category

API_URL = "https://ambientcg.com/api/v2/full_json"
CDN_TIMEOUT = 300.0
# The API author asks for a descriptive User-Agent on every request.
USER_AGENT = "blender-mcp-suite/1.0 (https://github.com/iQreu/blender-mcp-suite)"

TOOLS = [
    "ambientcg_search",
    "ambientcg_download_texture",
    "ambientcg_download_hdri",
]

# ambientCG map-name suffixes -> material_texture_setup parameter names
_MAP_SUFFIX_PARAMS = {
    "Color": "diffuse_path",
    "NormalGL": "normal_path",
    "Roughness": "roughness_path",
    "Metalness": "metallic_path",
    "Displacement": "displacement_path",
}

# File extensions worth extracting from asset zips (skip .blend/.usdc/etc.).
_IMAGE_EXTS = (".jpg", ".png", ".exr", ".hdr")


def _http_get_json(params: dict) -> dict:
    response = httpx.get(
        API_URL,
        params=params,
        headers={"User-Agent": USER_AGENT},
        timeout=30.0,
        follow_redirects=True,
    )
    response.raise_for_status()
    return response.json()


def iter_downloads(asset: dict) -> list[dict]:
    """Flatten an asset's downloadFolders tree into a list of download dicts."""
    downloads: list[dict] = []
    for folder in (asset.get("downloadFolders") or {}).values():
        for filetype in (folder.get("downloadFiletypeCategories") or {}).values():
            downloads.extend(filetype.get("downloads") or [])
    return downloads


def search_assets(query: str = "", asset_type: str = "Material", limit: int = 20) -> list[dict]:
    """Query the ambientCG index. asset_type: Material | HDRI."""
    params: dict = {
        "type": asset_type,
        "limit": limit,
        "include": "tagData,downloadData",
    }
    if query:
        params["q"] = query
    data = _http_get_json(params)
    results = []
    for asset in data.get("foundAssets", []):
        attributes = sorted({d.get("attribute", "") for d in iter_downloads(asset)})
        results.append(
            {
                "id": asset.get("assetId"),
                "name": asset.get("displayName") or asset.get("assetId"),
                "tags": asset.get("tags", []),
                "resolutions": [a for a in attributes if a],
            }
        )
    return results


def fetch_asset(asset_id: str) -> dict | None:
    """Fetch one asset with its download data, or None if the id is unknown."""
    data = _http_get_json({"id": asset_id, "limit": 1, "include": "downloadData"})
    assets = data.get("foundAssets") or []
    return assets[0] if assets else None


def select_download(downloads: list[dict], resolution: str) -> dict | None:
    """Pick the download for a resolution: material zips carry attributes like
    '2K-JPG'/'2K-PNG' (JPG preferred), HDRI zips a plain '2K'."""
    by_attribute = {d.get("attribute"): d for d in downloads}
    for attribute in (f"{resolution}-JPG", f"{resolution}-PNG", resolution):
        if attribute in by_attribute:
            return by_attribute[attribute]
    for download in downloads:  # last resort: any attribute at that resolution
        if str(download.get("attribute", "")).startswith(resolution):
            return download
    return None


def download_file(url: str, dest_path: str) -> str:
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    if os.path.exists(dest_path) and os.path.getsize(dest_path) > 0:
        return dest_path  # cached
    with httpx.stream(
        "GET", url, headers={"User-Agent": USER_AGENT}, timeout=CDN_TIMEOUT, follow_redirects=True
    ) as response:
        response.raise_for_status()
        tmp_path = dest_path + ".part"
        with open(tmp_path, "wb") as fh:
            for chunk in response.iter_bytes(65536):
                fh.write(chunk)
    os.replace(tmp_path, dest_path)
    return dest_path


def extract_zip(zip_path: str, dest_dir: str) -> list[str]:
    """Extract image files (jpg/png/exr/hdr) from an asset zip. Returns paths."""
    extracted = []
    with zipfile.ZipFile(zip_path) as zf:
        for member in zf.namelist():
            if not member.lower().endswith(_IMAGE_EXTS):
                continue
            zf.extract(member, dest_dir)
            extracted.append(os.path.normpath(os.path.join(dest_dir, member)))
    return extracted


def find_pbr_maps(paths: list[str]) -> dict:
    """Map extracted files to material_texture_setup params by their ambientCG
    suffix (Color/NormalGL/Roughness/Metalness/Displacement). Missing maps are
    simply absent from the result."""
    found: dict = {}
    for path in paths:
        stem = os.path.splitext(os.path.basename(path))[0].lower()
        for suffix, param in _MAP_SUFFIX_PARAMS.items():
            if stem.endswith("_" + suffix.lower()):
                found.setdefault(param, path)
    return found


def find_hdri_file(paths: list[str]) -> str | None:
    """First .exr/.hdr among extracted files (skips tonemapped jpg previews)."""
    for path in paths:
        if path.lower().endswith((".exr", ".hdr")):
            return path
    return None


def register(mcp, conn) -> None:
    @mcp.tool()
    def ambientcg_search(query: str = "", asset_type: str = "Material", limit: int = 20) -> str:
        """Search ambientCG's free CC0 library. asset_type: 'Material' |
        'HDRI'. query is keywords, e.g. 'bricks' or 'night sky'. Each result
        lists the downloadable resolutions (e.g. '2K-JPG' or plain '2K')."""
        return json.dumps(search_assets(query, asset_type, limit))

    @mcp.tool()
    def ambientcg_download_texture(
        asset_id: str,
        resolution: str = "2K",
        material_name: str = "",
        assign_to: list[str] | None = None,
    ) -> str:
        """Download an ambientCG PBR texture set (resolution: 1K/2K/4K/8K),
        extract its maps (color/normal/roughness/metalness/displacement) and
        build a ready material from them. Optionally assign it to the given
        objects."""
        asset = fetch_asset(asset_id)
        if asset is None:
            return json.dumps({"error": f"asset '{asset_id}' not found on ambientCG"})
        download = select_download(iter_downloads(asset), resolution)
        if download is None:
            return json.dumps(
                {"error": f"no download found for '{asset_id}' at resolution '{resolution}'"}
            )
        base_dir = os.path.join(CONFIG.download_dir, "ambientcg", asset_id)
        zip_path = os.path.join(base_dir, download["fileName"])
        download_file(download["downloadLink"], zip_path)
        maps = find_pbr_maps(extract_zip(zip_path, base_dir))
        if not maps:
            return json.dumps({"error": f"no texture maps found in '{download['fileName']}'"})
        material_name = material_name or asset_id
        setup_params = {"material_name": material_name, "scale": 1.0, **maps}
        result = {
            "downloaded": maps,
            "material": conn.send_command("material_texture_setup", setup_params),
        }
        if assign_to:
            result["assigned"] = conn.send_command(
                "material_assign",
                {"material_name": material_name, "object_names": assign_to, "slot": -1},
            )
        return json.dumps(result)

    @mcp.tool()
    def ambientcg_download_hdri(
        asset_id: str, resolution: str = "2K", set_as_world: bool = True
    ) -> str:
        """Download an ambientCG HDRI (resolution: 1K/2K/4K/8K), extract the
        .exr and optionally set it as the world environment immediately."""
        asset = fetch_asset(asset_id)
        if asset is None:
            return json.dumps({"error": f"asset '{asset_id}' not found on ambientCG"})
        download = select_download(iter_downloads(asset), resolution)
        if download is None:
            return json.dumps(
                {"error": f"no download found for '{asset_id}' at resolution '{resolution}'"}
            )
        base_dir = os.path.join(CONFIG.download_dir, "ambientcg", asset_id)
        file_path = os.path.join(base_dir, download["fileName"])
        download_file(download["downloadLink"], file_path)
        if file_path.lower().endswith(".zip"):
            hdri_path = find_hdri_file(extract_zip(file_path, base_dir))
        else:
            hdri_path = file_path  # direct .exr/.hdr download
        if not hdri_path:
            return json.dumps({"error": f"no .exr/.hdr found in '{download['fileName']}'"})
        result: dict = {"path": hdri_path}
        if set_as_world:
            result["world"] = conn.send_command(
                "world_environment",
                {"color": None, "strength": 1.0, "hdri_path": hdri_path, "rotation_z": 0.0},
            )
        return json.dumps(result)


def category() -> Category:
    return Category(
        name="ambientcg",
        description="ambientCG free CC0 assets: search, PBR texture sets (auto material), HDRIs (auto world env)",
        tool_names=TOOLS,
        register=register,
    )
