# Changelog

## [Unreleased]

## [0.2.0] - 2026-08-19

- **`transactions` category**: `transaction` tool — snapshot the scene to a temp
  .blend, edit, dry-run `diff` (server-side, pure-python state diffing), then
  `commit` (returns the diff) or bulletproof `rollback` (file reload; the TCP
  bridge survives it)
- **`vision` category**: `render_turntable` (multi-angle offscreen renders
  returned as a series of images) and `inspect_visual` (renders plus measured
  facts — bounding-box interpenetrations, below-ground objects, missing
  materials — with a critique checklist that tells the model to trust numbers
  over pixels)
- **`ambientcg` category**: search and download free CC0 assets from ambientCG
  (PBR texture sets with automatic material setup, HDRIs with automatic world
  environment) — no API key required
- **Blender 5.x forward compatibility**: new addon `compat.py` layer keyed on
  `bpy.app.version` covering the 5.0–5.2 breaking changes (slotted-action
  fcurves, geometry-nodes RNA modifier inputs, EEVEE engine id, compositor
  node-group move); behavior on 4.2–4.5 LTS is unchanged
- **Protocol handshake**: addon and server now negotiate a protocol version on
  connect (one ping per connection); mismatches fail with an actionable
  message instead of undefined behavior
- Tool surface grows from 61 to 67 tools across 12 lazy categories

## [0.1.0] - 2026-07-02

Initial release.

- MCP server with 15 always-on core tools and 9 lazy-loaded categories (58 tools total)
- Blender addon with TCP socket server and thread-safe main-thread execution
- Ground-truth verification tools (`scene_measure`, `scene_assert`)
- Viewport screenshots returned as MCP images (headless render fallback)
- PolyHaven integration: HDRIs, PBR textures, models — no API key required
