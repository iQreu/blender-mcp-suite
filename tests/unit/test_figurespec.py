"""FigureSpec: defaults, validation, color parsing, merging (pure python)."""

import pytest

from blender_mcp_suite import figurespec
from blender_mcp_suite.figurespec import SpecError, normalize, parse_color, resolve


def test_empty_spec_gets_every_default():
    full, warnings = normalize({})
    assert warnings == []
    assert full["name"] == "Fig"
    assert full["hair"] == {"style": "short", "color": "#2e1e14"}
    assert full["head"]["skin_tone"] == figurespec.SKIN_TONES["light"]
    assert full["eyebrows"]["color"] == "hair"
    assert full["outfit"]["top"]["style"] == "tshirt"
    assert full["base"]["enabled"] is True
    # normalizing a full spec is a fixed point
    assert normalize(full)[0] == full


def test_none_spec_is_treated_as_empty():
    assert normalize(None)[0] == normalize({})[0]


def test_partial_spec_keeps_given_values():
    full, _ = normalize({"hair": {"style": "Long", "color": "#AABBCC"}, "name": "Anna"})
    assert full["name"] == "Anna"
    assert full["hair"] == {"style": "long", "color": "#aabbcc"}
    assert full["glasses"]["style"] == "none"


def test_bad_enum_reports_closest_options():
    with pytest.raises(SpecError) as exc:
        normalize({"hair": {"style": "pony_tail"}})
    assert "hair.style" in str(exc.value)
    assert "ponytail" in str(exc.value)


def test_all_errors_reported_at_once():
    with pytest.raises(SpecError) as exc:
        normalize({
            "hair": {"style": "dreadlocks"},
            "glases": {"style": "round"},
            "eyes": {"size": "big"},
            "head": {"skin_tone": "#12345"},
        })
    assert len(exc.value.errors) == 4
    message = str(exc.value)
    assert "glasses" in message  # typo suggestion for the unknown group
    assert "eyes.size" in message and "head.skin_tone" in message


def test_group_must_be_an_object():
    with pytest.raises(SpecError) as exc:
        normalize({"hair": "long"})
    assert "hair: expected an object" in str(exc.value)


def test_numbers_are_clamped_with_a_warning():
    full, warnings = normalize({"proportions": {"head_scale": 3}, "pose": {"head_turn_deg": -90}})
    assert full["proportions"]["head_scale"] == 1.3
    assert full["pose"]["head_turn_deg"] == -35.0
    assert len(warnings) == 2 and "clamped" in warnings[0]


def test_label_is_truncated():
    full, warnings = normalize({"base": {"label": "x" * 40}})
    assert len(full["base"]["label"]) == 18
    assert any("truncated" in w for w in warnings)


@pytest.mark.parametrize(
    "value, palette, expected",
    [
        ("#FFF", "general", "#ffffff"),
        ("1e56b0", "general", "#1e56b0"),
        ("Navy", "general", "#1a2a4f"),
        ("dark brown", "hair", "#2e1e14"),
        ("olive", "skin", figurespec.SKIN_TONES["olive"]),
        ("olive", "general", figurespec.NAMED_COLORS["olive"]),
        ([1.0, 0.5, 0.0], "general", "#ff8000"),
        ([255, 128, 0], "general", "#ff8000"),
        ((0.2, 0.2, 0.2, 1.0), "general", "#333333"),
    ],
)
def test_parse_color(value, palette, expected):
    assert parse_color(value, palette) == expected


@pytest.mark.parametrize("value", ["#12", "notacolor", [1, 2], [-1, 0, 0], 12, None])
def test_parse_color_rejects_garbage(value):
    with pytest.raises(ValueError):
        parse_color(value)


def test_unknown_color_name_suggests_presets():
    with pytest.raises(ValueError, match="blonde"):
        parse_color("blond", "hair")


def test_srgb_to_linear_reference_values():
    assert figurespec.srgb_hex_to_linear("#000000") == [0.0, 0.0, 0.0]
    assert figurespec.srgb_hex_to_linear("#ffffff") == [1.0, 1.0, 1.0]
    assert figurespec.srgb_hex_to_linear("#808080")[0] == pytest.approx(0.21586, abs=1e-4)


def test_resolve_turns_every_color_into_linear_floats():
    full, _ = normalize({"hair": {"color": "#ffffff"}, "facial_hair": {"style": "goatee"}})
    wire = resolve(full)
    assert wire["hair"]["color"] == [1.0, 1.0, 1.0]
    # 'hair' token follows the hair color
    assert wire["eyebrows"]["color"] == [1.0, 1.0, 1.0]
    assert wire["facial_hair"]["color"] == [1.0, 1.0, 1.0]
    assert wire["hair"]["style"] == "short" and wire["base"]["label"] == ""

    def no_strings_left_as_colors(schema, values):
        for key, node in schema.items():
            if "type" in node and "default" in node:
                if node["type"] == "color":
                    assert isinstance(values[key], list) and len(values[key]) == 3
            else:
                no_strings_left_as_colors(node, values[key])

    no_strings_left_as_colors(figurespec.SCHEMA, wire)


def test_explicit_eyebrow_color_overrides_hair():
    full, _ = normalize({"hair": {"color": "blonde"}, "eyebrows": {"color": "black"}})
    wire = resolve(full)
    assert wire["eyebrows"]["color"] != wire["hair"]["color"]


def test_deep_merge_is_recursive_and_pure():
    base = {"hair": {"style": "short", "color": "#111111"}, "name": "A"}
    merged = figurespec.deep_merge(base, {"hair": {"style": "bob"}})
    assert merged == {"hair": {"style": "bob", "color": "#111111"}, "name": "A"}
    assert base["hair"]["style"] == "short"


def test_consistency_warnings():
    _, warnings = normalize({"hair": {"style": "afro"}, "headwear": {"style": "cap"}})
    assert any("intersect" in w for w in warnings)
    _, warnings = normalize(
        {"outfit": {"top": {"style": "dress"}, "bottom": {"style": "shorts"}}}
    )
    assert any("ignored" in w for w in warnings)
    _, warnings = normalize({"glasses": {"style": "round"}, "head": {"ears": False}})
    assert any("ears" in w for w in warnings)


def test_describe_schema_is_model_friendly():
    described = figurespec.describe_schema()
    assert "ponytail" in described["hair"]["style"]["options"]
    assert described["proportions"]["head_scale"]["range"] == [0.8, 1.3]
    assert "hair" in described["eyebrows"]["color"]["presets"]
    assert "tan" in described["head"]["skin_tone"]["presets"]
    assert described["outfit"]["top"]["style"]["default"] == "tshirt"


def test_schema_defaults_are_all_valid():
    """Every default must pass its own validation (guards schema edits)."""
    full, warnings = normalize({})
    assert warnings == []
    resolve(full)
