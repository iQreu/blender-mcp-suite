"""Pure scene-state diffing: compare two JSON state captures.

No bpy, no mcp imports — unit-testable anywhere. Captures come from the
addon's transaction handlers and look like:
{"objects": {name: {type, location, ...}}, "scene": {object_count, ...}}.
"""

FLOAT_TOLERANCE = 1e-5


def _equal(a, b, tolerance):
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= tolerance
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(_equal(x, y, tolerance) for x, y in zip(a, b))
    return a == b


def diff_states(before: dict, after: dict, tolerance: float = FLOAT_TOLERANCE) -> dict:
    """Diff two state captures; reports only what changed.

    Returns {added: [names], removed: [names],
    modified: {name: {field: {before, after}}},
    scene: {field: {before, after}}, summary: str}.
    Numeric fields compare within tolerance (element-wise for vectors).
    """
    before_objects = before.get("objects", {})
    after_objects = after.get("objects", {})
    added = sorted(n for n in after_objects if n not in before_objects)
    removed = sorted(n for n in before_objects if n not in after_objects)

    modified = {}
    for name in sorted(n for n in before_objects if n in after_objects):
        b, a = before_objects[name], after_objects[name]
        fields = {}
        for field in sorted(set(b) | set(a)):
            if not _equal(b.get(field), a.get(field), tolerance):
                fields[field] = {"before": b.get(field), "after": a.get(field)}
        if fields:
            modified[name] = fields

    scene_changes = {}
    b_scene, a_scene = before.get("scene", {}), after.get("scene", {})
    for field in sorted(set(b_scene) | set(a_scene)):
        if not _equal(b_scene.get(field), a_scene.get(field), tolerance):
            scene_changes[field] = {
                "before": b_scene.get(field),
                "after": a_scene.get(field),
            }

    return {
        "added": added,
        "removed": removed,
        "modified": modified,
        "scene": scene_changes,
        "summary": _summary(added, removed, modified, scene_changes),
    }


def _names(names, cap=8):
    shown = ", ".join(names[:cap])
    extra = len(names) - cap
    return shown + (f", +{extra} more" if extra > 0 else "")


def _summary(added, removed, modified, scene_changes) -> str:
    parts = []
    if added:
        parts.append(f"{len(added)} added ({_names(added)})")
    if removed:
        parts.append(f"{len(removed)} removed ({_names(removed)})")
    if modified:
        details = _names(
            [f"{name}: {'/'.join(fields)}" for name, fields in modified.items()]
        )
        parts.append(f"{len(modified)} modified ({details})")
    if scene_changes:
        parts.append("scene: " + ", ".join(scene_changes))
    return "; ".join(parts) if parts else "no changes"
