"""Version-dispatch tests for the addon compat layer, without Blender.

compat.py imports bpy at module top, so a fake bpy module is injected into
sys.modules before loading it directly from its file path (the addon package
__init__ is never imported).
"""

import importlib.util
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

V45 = (4, 5, 3)
V50 = (5, 0, 0)
V51 = (5, 1, 2)
V52 = (5, 2, 0)

_COMPAT_PATH = (
    Path(__file__).resolve().parents[2]
    / "addon"
    / "blender_mcp_suite_addon"
    / "compat.py"
)


def _make_fake_bpy():
    fake = types.ModuleType("bpy")
    fake.app = SimpleNamespace(version=(4, 5, 3), version_string="4.5.3")
    fake.types = SimpleNamespace()  # no anim_utils here by default
    fake.data = SimpleNamespace(grease_pencils="GP_COLLECTION")
    return fake


@pytest.fixture(scope="module")
def compat():
    fake_bpy = _make_fake_bpy()
    saved = sys.modules.get("bpy")
    sys.modules["bpy"] = fake_bpy
    try:
        spec = importlib.util.spec_from_file_location("_compat_under_test", _COMPAT_PATH)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module._fake_bpy = fake_bpy  # for tests that need the injected module
        yield module
    finally:
        if saved is not None:
            sys.modules["bpy"] = saved
        else:
            sys.modules.pop("bpy", None)


# --------------------------------------------------------------------------
# Version predicates and constants
# --------------------------------------------------------------------------

def test_protocol_version_is_2(compat):
    assert compat.PROTOCOL_VERSION == 2


def test_is_5x(compat):
    assert not compat.is_5x(V45)
    assert compat.is_5x(V50)
    assert compat.is_5x(V52)


def test_is_52_plus(compat):
    assert not compat.is_52_plus(V45)
    assert not compat.is_52_plus(V50)
    assert not compat.is_52_plus(V51)
    assert compat.is_52_plus(V52)
    assert compat.is_52_plus((6, 0, 0))


def test_defaults_use_running_version(compat):
    # Fake bpy reports 4.5.3, so the zero-argument defaults take 4.x paths.
    assert not compat.is_5x()
    assert not compat.is_52_plus()
    assert compat.eevee_engine_id() == "BLENDER_EEVEE_NEXT"


# --------------------------------------------------------------------------
# Action F-Curves
# --------------------------------------------------------------------------

def test_get_action_fcurves_45_returns_flat_collection(compat):
    action = SimpleNamespace(fcurves=["fc1", "fc2"])
    assert compat.get_action_fcurves(action, version=V45) is action.fcurves


def test_get_action_fcurves_50_uses_channelbag_with_explicit_slot(compat, monkeypatch):
    class Action:  # no .fcurves attribute -> 5.0 removed it
        slots = ["slot0"]

    bag = SimpleNamespace(fcurves=["fc-from-bag"])
    calls = []

    def action_get_channelbag_for_slot(action, slot):
        calls.append((action, slot))
        return bag

    fake_extras = types.ModuleType("bpy_extras")
    fake_extras.anim_utils = SimpleNamespace(
        action_get_channelbag_for_slot=action_get_channelbag_for_slot
    )
    monkeypatch.setitem(sys.modules, "bpy_extras", fake_extras)

    action = Action()
    result = compat.get_action_fcurves(action, slot="explicit_slot", version=V50)
    assert result == ["fc-from-bag"]
    assert calls == [(action, "explicit_slot")]


def test_get_action_fcurves_50_falls_back_to_first_slot(compat, monkeypatch):
    class Action:
        slots = ["first_slot", "second_slot"]

    bag = SimpleNamespace(fcurves=["fc"])
    calls = []
    fake_extras = types.ModuleType("bpy_extras")
    fake_extras.anim_utils = SimpleNamespace(
        action_get_channelbag_for_slot=lambda a, s: (calls.append(s), bag)[1]
    )
    monkeypatch.setitem(sys.modules, "bpy_extras", fake_extras)

    assert compat.get_action_fcurves(Action(), version=V50) == ["fc"]
    assert calls == ["first_slot"]


def test_get_action_fcurves_50_without_anim_utils_returns_empty(compat, monkeypatch):
    class Action:
        slots = ["slot0"]

    monkeypatch.delitem(sys.modules, "bpy_extras", raising=False)
    # fake bpy.types has no anim_utils either -> defensive empty result
    assert compat.get_action_fcurves(Action(), version=V50) == ()


def test_get_action_fcurves_50_prefers_flat_collection_if_present(compat):
    # Forward-compat guard: if a 5.x build still exposes .fcurves, use it.
    action = SimpleNamespace(fcurves=["fc"])
    assert compat.get_action_fcurves(action, version=V50) is action.fcurves


# --------------------------------------------------------------------------
# Geometry Nodes modifier inputs
# --------------------------------------------------------------------------

class LegacyModifier(dict):
    """4.x-5.1 style: inputs are ID properties, modifier["Socket_2"] = x."""


class RnaInputEntry:
    def __init__(self, value=None):
        self.value = value


class RnaModifier:
    """5.2+ style: real RNA under modifier.properties.inputs."""

    def __init__(self, keys=("Socket_2",)):
        self.properties = SimpleNamespace(
            inputs={k: RnaInputEntry() for k in keys}
        )
        self.legacy = {}

    def __setitem__(self, key, value):  # legacy path must NOT be used on 5.2
        self.legacy[key] = value

    def __getitem__(self, key):
        return self.legacy[key]


@pytest.mark.parametrize("version", [V45, V50, V51])
def test_set_gn_input_pre_52_uses_item_assignment(compat, version):
    modifier = LegacyModifier()
    compat.set_gn_modifier_input(modifier, "Socket_2", 7.5, version=version)
    assert modifier["Socket_2"] == 7.5


@pytest.mark.parametrize("version", [V45, V50, V51])
def test_get_gn_input_pre_52_uses_item_access(compat, version):
    modifier = LegacyModifier(Socket_2=3)
    assert compat.get_gn_modifier_input(modifier, "Socket_2", version=version) == 3


def test_set_gn_input_52_uses_rna_inputs(compat):
    modifier = RnaModifier()
    compat.set_gn_modifier_input(modifier, "Socket_2", 42, version=V52)
    assert modifier.properties.inputs["Socket_2"].value == 42
    assert modifier.legacy == {}  # legacy path untouched


def test_get_gn_input_52_reads_rna_inputs(compat):
    modifier = RnaModifier()
    modifier.properties.inputs["Socket_2"].value = "hello"
    assert compat.get_gn_modifier_input(modifier, "Socket_2", version=V52) == "hello"


def test_set_gn_input_52_falls_back_to_legacy_without_rna(compat):
    # Defensive: a 5.2 build where .properties.inputs is missing.
    modifier = LegacyModifier()
    compat.set_gn_modifier_input(modifier, "Socket_2", 1.0, version=V52)
    assert modifier["Socket_2"] == 1.0


def test_get_gn_input_52_falls_back_to_legacy_without_rna(compat):
    modifier = LegacyModifier(Socket_2=9)
    assert compat.get_gn_modifier_input(modifier, "Socket_2", version=V52) == 9


# --------------------------------------------------------------------------
# Render engine ids
# --------------------------------------------------------------------------

def test_eevee_engine_id(compat):
    assert compat.eevee_engine_id(V45) == "BLENDER_EEVEE_NEXT"
    assert compat.eevee_engine_id(V50) == "BLENDER_EEVEE"
    assert compat.eevee_engine_id(V52) == "BLENDER_EEVEE"


def test_normalize_engine_is_passthrough_on_4x(compat):
    # 4.5 behavior must be byte-identical: nothing is rewritten.
    for engine in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE", "CYCLES", "BLENDER_WORKBENCH"):
        assert compat.normalize_engine(engine, version=V45) == engine


def test_normalize_engine_maps_eevee_next_on_5x(compat):
    assert compat.normalize_engine("BLENDER_EEVEE_NEXT", version=V50) == "BLENDER_EEVEE"
    assert compat.normalize_engine("BLENDER_EEVEE_NEXT", version=V52) == "BLENDER_EEVEE"
    assert compat.normalize_engine("CYCLES", version=V50) == "CYCLES"
    assert compat.normalize_engine("BLENDER_EEVEE", version=V50) == "BLENDER_EEVEE"


# --------------------------------------------------------------------------
# Compositor tree
# --------------------------------------------------------------------------

def test_get_compositor_tree_45(compat):
    scene = SimpleNamespace(node_tree="TREE_4X")
    assert compat.get_compositor_tree(scene, version=V45) == "TREE_4X"


def test_get_compositor_tree_50(compat):
    scene = SimpleNamespace(compositing_node_group="TREE_5X", node_tree="OLD")
    assert compat.get_compositor_tree(scene, version=V50) == "TREE_5X"


def test_get_compositor_tree_50_fallback_to_node_tree(compat):
    scene = SimpleNamespace(node_tree="OLD")  # no compositing_node_group
    assert compat.get_compositor_tree(scene, version=V50) == "OLD"


def test_ensure_compositor_enabled_45_sets_use_nodes(compat):
    scene = SimpleNamespace(use_nodes=False)
    compat.ensure_compositor_enabled(scene, version=V45)
    assert scene.use_nodes is True


def test_ensure_compositor_enabled_50_is_noop(compat):
    scene = SimpleNamespace()  # no use_nodes attribute at all
    compat.ensure_compositor_enabled(scene, version=V50)  # must not raise
    assert not hasattr(scene, "use_nodes")


# --------------------------------------------------------------------------
# Grease pencil / annotations
# --------------------------------------------------------------------------

def test_get_annotations_45(compat):
    data = SimpleNamespace(grease_pencils="GP")
    assert compat.get_annotations(data, version=V45) == "GP"


def test_get_annotations_50(compat):
    data = SimpleNamespace(annotations="ANN", grease_pencils="GP")
    assert compat.get_annotations(data, version=V50) == "ANN"


def test_get_annotations_50_fallback(compat):
    data = SimpleNamespace(grease_pencils="GP")  # no .annotations
    assert compat.get_annotations(data, version=V50) == "GP"


def test_get_annotations_defaults_to_bpy_data(compat):
    assert compat.get_annotations(version=V45) == "GP_COLLECTION"
