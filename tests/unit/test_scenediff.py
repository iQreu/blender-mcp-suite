"""Pure diff logic: added/removed/modified, float tolerance, summaries."""

from blender_mcp_suite.scenediff import diff_states


def _obj(**overrides):
    obj = {
        "type": "MESH",
        "location": [0.0, 0.0, 0.0],
        "rotation_euler": [0.0, 0.0, 0.0],
        "scale": [1.0, 1.0, 1.0],
        "dimensions": [2.0, 2.0, 2.0],
        "parent": None,
        "visible": True,
        "vert_count": 8,
        "face_count": 6,
        "materials": [],
        "modifiers": [],
    }
    obj.update(overrides)
    return obj


def _capture(objects=None, **scene_overrides):
    objects = objects or {}
    scene = {
        "object_count": len(objects),
        "material_count": 0,
        "frame_current": 1,
    }
    scene.update(scene_overrides)
    return {"objects": objects, "scene": scene}


def test_identical_states_no_changes():
    state = _capture({"Cube": _obj()})
    diff = diff_states(state, state)
    assert diff["added"] == [] and diff["removed"] == []
    assert diff["modified"] == {} and diff["scene"] == {}
    assert diff["summary"] == "no changes"


def test_added_object():
    before = _capture({"Cube": _obj()})
    after = _capture({"Cube": _obj(), "Sphere": _obj(vert_count=482, face_count=512)})
    diff = diff_states(before, after)
    assert diff["added"] == ["Sphere"]
    assert diff["removed"] == [] and diff["modified"] == {}
    assert diff["scene"]["object_count"] == {"before": 1, "after": 2}
    assert "1 added (Sphere)" in diff["summary"]


def test_removed_object():
    before = _capture({"Cube": _obj(), "Lamp": _obj(type="LIGHT")})
    after = _capture({"Cube": _obj()})
    diff = diff_states(before, after)
    assert diff["removed"] == ["Lamp"] and diff["added"] == []
    assert "1 removed (Lamp)" in diff["summary"]


def test_modified_location_reports_before_and_after():
    before = _capture({"Cube": _obj()})
    after = _capture({"Cube": _obj(location=[3.0, 0.0, 0.0])})
    diff = diff_states(before, after)
    assert diff["modified"] == {
        "Cube": {
            "location": {"before": [0.0, 0.0, 0.0], "after": [3.0, 0.0, 0.0]}
        }
    }
    assert "Cube: location" in diff["summary"]


def test_float_change_within_tolerance_ignored():
    before = _capture({"Cube": _obj(location=[1.0, 2.0, 3.0])})
    after = _capture({"Cube": _obj(location=[1.000001, 2.0, 2.999999])})
    assert diff_states(before, after)["modified"] == {}


def test_float_change_beyond_tolerance_detected():
    before = _capture({"Cube": _obj(scale=[1.0, 1.0, 1.0])})
    after = _capture({"Cube": _obj(scale=[1.0, 1.0, 1.00002])})
    diff = diff_states(before, after)
    assert "scale" in diff["modified"]["Cube"]


def test_custom_tolerance():
    before = _capture({"Cube": _obj(location=[0.0, 0.0, 0.0])})
    after = _capture({"Cube": _obj(location=[0.005, 0.0, 0.0])})
    assert diff_states(before, after, tolerance=0.01)["modified"] == {}
    assert "location" in diff_states(before, after)["modified"]["Cube"]


def test_vector_elementwise_single_axis():
    before = _capture({"Cube": _obj(rotation_euler=[0.0, 0.0, 0.0])})
    after = _capture({"Cube": _obj(rotation_euler=[0.0, 0.0, 1.5708])})
    change = diff_states(before, after)["modified"]["Cube"]["rotation_euler"]
    assert change == {"before": [0.0, 0.0, 0.0], "after": [0.0, 0.0, 1.5708]}


def test_material_list_change():
    before = _capture({"Cube": _obj(materials=["Steel"])})
    after = _capture({"Cube": _obj(materials=["Steel", "Rubber"])})
    diff = diff_states(before, after)
    assert diff["modified"]["Cube"]["materials"] == {
        "before": ["Steel"],
        "after": ["Steel", "Rubber"],
    }


def test_modifier_list_change():
    before = _capture({"Cube": _obj(modifiers=[])})
    after = _capture({"Cube": _obj(modifiers=["BEVEL:Bevel"])})
    assert "modifiers" in diff_states(before, after)["modified"]["Cube"]


def test_parent_and_visibility_change():
    before = _capture({"Cube": _obj(parent=None, visible=True)})
    after = _capture({"Cube": _obj(parent="Empty", visible=False)})
    changes = diff_states(before, after)["modified"]["Cube"]
    assert changes["parent"] == {"before": None, "after": "Empty"}
    assert changes["visible"] == {"before": True, "after": False}


def test_vert_count_change():
    before = _capture({"Cube": _obj(vert_count=8, face_count=6)})
    after = _capture({"Cube": _obj(vert_count=26, face_count=24)})
    changes = diff_states(before, after)["modified"]["Cube"]
    assert changes["vert_count"] == {"before": 8, "after": 26}
    assert changes["face_count"] == {"before": 6, "after": 24}


def test_scene_only_change():
    before = _capture({"Cube": _obj()}, frame_current=1)
    after = _capture({"Cube": _obj()}, frame_current=42)
    diff = diff_states(before, after)
    assert diff["modified"] == {}
    assert diff["scene"] == {"frame_current": {"before": 1, "after": 42}}
    assert diff["summary"] == "scene: frame_current"


def test_field_missing_on_one_side_reported():
    before = _capture({"Cube": _obj()})
    stripped = _obj()
    del stripped["dimensions"]
    after = _capture({"Cube": stripped})
    changes = diff_states(before, after)["modified"]["Cube"]
    assert changes["dimensions"] == {"before": [2.0, 2.0, 2.0], "after": None}


def test_mixed_changes_summary():
    before = _capture({"Cube": _obj(), "Lamp": _obj(type="LIGHT")})
    after = _capture(
        {"Cube": _obj(location=[1.0, 0.0, 0.0]), "Sphere": _obj()},
        material_count=2,
    )
    diff = diff_states(before, after)
    assert diff["added"] == ["Sphere"]
    assert diff["removed"] == ["Lamp"]
    assert list(diff["modified"]) == ["Cube"]
    for fragment in ("1 added (Sphere)", "1 removed (Lamp)", "Cube: location", "scene:"):
        assert fragment in diff["summary"]


def test_summary_caps_long_name_lists():
    before = _capture({})
    after = _capture({f"Obj{i:02d}": _obj() for i in range(12)})
    summary = diff_states(before, after)["summary"]
    assert "12 added" in summary and "+4 more" in summary
