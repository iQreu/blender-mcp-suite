"""Blender version compatibility layer.

Every handler that touches an API which changed between Blender 4.x and 5.x
goes through the small helpers in this module. Each helper takes an explicit
``version`` tuple (defaulting to the running Blender's ``bpy.app.version``)
so the dispatch logic is unit-testable without Blender.

Known breaking changes covered here:

- 5.0: ``action.fcurves`` / ``action.groups`` removed -> slotted-action
  channelbags (``anim_utils.action_get_channelbag_for_slot``).
- 5.0: ``scene.node_tree`` -> ``scene.compositing_node_group``;
  ``scene.use_nodes`` deprecated.
- 5.0: render engine id ``BLENDER_EEVEE_NEXT`` renamed back to
  ``BLENDER_EEVEE``.
- 5.0: ``bpy.data.grease_pencils`` -> ``bpy.data.annotations``.
- 5.2: Geometry Nodes modifier inputs became real RNA;
  ``modifier["Socket_N"] = value`` no longer works ->
  ``modifier.properties.inputs``.

The 5.x code paths are written defensively (hasattr second guards) because
they cannot be exercised on the locally installed 4.5 LTS.
"""

import bpy

# Version of the addon<->server wire protocol. Must match PROTOCOL_VERSION in
# src/blender_mcp_suite/connection.py. Bump both together.
PROTOCOL_VERSION = 2

_RUNNING_VERSION = tuple(bpy.app.version)


def is_5x(version: tuple = _RUNNING_VERSION) -> bool:
    """True on Blender 5.0 and later."""
    return tuple(version) >= (5, 0, 0)


def is_52_plus(version: tuple = _RUNNING_VERSION) -> bool:
    """True on Blender 5.2 and later (real-RNA geometry nodes inputs)."""
    return tuple(version) >= (5, 2, 0)


# --------------------------------------------------------------------------
# Animation: action F-Curves
# --------------------------------------------------------------------------

def get_action_fcurves(action, slot=None, version: tuple = _RUNNING_VERSION):
    """Return the F-Curve collection of an action.

    On 4.x this is simply ``action.fcurves``. On 5.x, actions are slotted and
    the flat ``fcurves`` collection is gone; the curves live in a channelbag
    per slot. ``slot`` should be the animated ID's ``animation_data.action_slot``
    when available; otherwise the action's first slot is used.

    Returns an empty tuple when no curves can be resolved (never raises just
    because a 5.x action has no channelbag yet).
    """
    if not is_5x(version):
        return action.fcurves

    # Blender 5.x: prefer the flat collection if it still exists (forward
    # compat safety), otherwise resolve the slot's channelbag.
    if hasattr(action, "fcurves"):
        return action.fcurves

    anim_utils = _anim_utils()
    if slot is None:
        slots = getattr(action, "slots", None)
        if slots:
            slot = slots[0]
    if anim_utils is not None and slot is not None:
        getter = getattr(anim_utils, "action_get_channelbag_for_slot", None)
        if getter is not None:
            channelbag = getter(action, slot)
            if channelbag is not None:
                return channelbag.fcurves
    return ()


def _anim_utils():
    """Import the anim_utils module, tolerating relocation across versions."""
    try:
        from bpy_extras import anim_utils
        return anim_utils
    except ImportError:
        pass
    return getattr(bpy.types, "anim_utils", None)


# --------------------------------------------------------------------------
# Geometry Nodes modifier inputs
# --------------------------------------------------------------------------

def _gn_rna_inputs(modifier):
    """Return the 5.2+ real-RNA inputs collection of a NODES modifier, or None."""
    properties = getattr(modifier, "properties", None)
    if properties is None:
        return None
    return getattr(properties, "inputs", None)


def set_gn_modifier_input(modifier, key, value, version: tuple = _RUNNING_VERSION):
    """Set a Geometry Nodes modifier input by socket identifier (or name).

    4.x-5.1: legacy ID-property style ``modifier[key] = value``.
    5.2+: inputs are real RNA under ``modifier.properties.inputs``.
    """
    if not is_52_plus(version):
        modifier[key] = value
        return

    inputs = _gn_rna_inputs(modifier)
    if inputs is not None:
        entry = inputs.get(key) if hasattr(inputs, "get") else None
        if entry is not None and hasattr(entry, "value"):
            entry.value = value
            return
        try:
            inputs[key] = value
            return
        except (KeyError, TypeError):
            pass
    # Defensive fallback: legacy path still present.
    modifier[key] = value


def get_gn_modifier_input(modifier, key, version: tuple = _RUNNING_VERSION):
    """Read a Geometry Nodes modifier input by socket identifier (or name)."""
    if not is_52_plus(version):
        return modifier[key]

    inputs = _gn_rna_inputs(modifier)
    if inputs is not None:
        entry = inputs.get(key) if hasattr(inputs, "get") else None
        if entry is not None and hasattr(entry, "value"):
            return entry.value
        try:
            return inputs[key]
        except (KeyError, TypeError):
            pass
    return modifier[key]


# --------------------------------------------------------------------------
# Render engine ids
# --------------------------------------------------------------------------

def eevee_engine_id(version: tuple = _RUNNING_VERSION) -> str:
    """The EEVEE render engine identifier for this Blender version."""
    return "BLENDER_EEVEE" if is_5x(version) else "BLENDER_EEVEE_NEXT"


def normalize_engine(engine: str, version: tuple = _RUNNING_VERSION) -> str:
    """Map a requested render engine id to one valid for this version.

    On 5.x, ``BLENDER_EEVEE_NEXT`` (the 4.2-4.5 id) is translated to
    ``BLENDER_EEVEE``. On 4.x the id passes through untouched so behavior is
    identical to before this compatibility layer existed.
    """
    if is_5x(version) and engine == "BLENDER_EEVEE_NEXT":
        return "BLENDER_EEVEE"
    return engine


# --------------------------------------------------------------------------
# Compositor node tree
# --------------------------------------------------------------------------

def get_compositor_tree(scene, version: tuple = _RUNNING_VERSION):
    """Return the scene's compositor node tree (may be None).

    4.x: ``scene.node_tree`` (populated once ``scene.use_nodes`` is set).
    5.x: ``scene.compositing_node_group``.
    """
    if is_5x(version):
        if hasattr(scene, "compositing_node_group"):
            return scene.compositing_node_group
        return getattr(scene, "node_tree", None)
    return scene.node_tree


def ensure_compositor_enabled(scene, version: tuple = _RUNNING_VERSION) -> None:
    """Enable compositor nodes on the scene where that concept still exists.

    4.x: sets ``scene.use_nodes = True``. 5.x: ``use_nodes`` is deprecated
    and unnecessary; this is a no-op (guarded by hasattr for safety).
    """
    if not is_5x(version):
        scene.use_nodes = True
    # 5.x: nothing to do; compositing_node_group is always usable.


# --------------------------------------------------------------------------
# Grease pencil annotations
# --------------------------------------------------------------------------

def get_annotations(data=None, version: tuple = _RUNNING_VERSION):
    """Return the annotation datablock collection.

    4.x: ``bpy.data.grease_pencils``. 5.x: ``bpy.data.annotations``.
    ``data`` defaults to ``bpy.data``; injectable for tests.
    """
    if data is None:
        data = bpy.data
    if is_5x(version):
        if hasattr(data, "annotations"):
            return data.annotations
        return getattr(data, "grease_pencils", None)
    return data.grease_pencils
