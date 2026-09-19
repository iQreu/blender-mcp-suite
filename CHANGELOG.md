# Changelog

## [Unreleased]

## [0.3.0] - 2026-09-19

- **`figurine` category** - personalized vinyl-style figurines from a photo or
  concept image, with no paid vision/3D API: the driving multimodal model
  fills a declarative FigureSpec, the addon builds it
  - `figurine_spec`: schema + photo-reading instructions, offline validation
    (all errors at once, closest-match suggestions, clamping warnings), read
    back the spec stored on a figurine
  - `figurine_build`: parametric watertight geometry generated from math
    (superellipsoid head, 13 hair styles, facial hair, glasses, headwear,
    5 tops / 3 bottoms, per-arm poses, head turn/tilt, labeled base);
    `update=True` merges a partial spec over the stored one; rebuilds keep
    the figure's placement and any attached custom objects
  - `figurine_compare`: reference image + named orthographic/perspective
    views (front, three_quarter, side, back, face) with a likeness checklist;
    renders bypass the AgX/Filmic tone curve so colors can be judged
  - `figurine_attach`: mount any object on hand/head/chest/back anchors with
    fit-to-size - the hook for custom props and image-to-3D results
  - `figurine_studio`: seamless backdrop, three-point lighting scaled to the
    figure, 85 mm camera fitted to the render aspect
  - `figurine_print_prep`: voxel-remesh union into watertight solids,
    optional head/body split with peg and socket, loose-fragment cleanup,
    too-coarse-voxel warnings, measured facts and binary STL export in mm
- New pure-python `figurespec` module (schema, color parsing, sRGB->linear,
  deep merge) and addon `figurine_geo` bmesh primitives (superellipsoid,
  parallel-transport tube/lathe with Catmull-Rom smoothing, cone, box)
- Tool surface grows from 67 to 73 tools across 13 lazy categories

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
