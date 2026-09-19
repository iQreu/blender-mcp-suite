"""FigureSpec: the declarative description of a stylized vinyl-style figurine.

Pure python (no Blender, no network) so it is unit-testable like scenediff.
The driving model looks at a photo or concept image, fills a FigureSpec, and
the addon builds the figurine from it. This module owns the schema, the
defaults, validation with actionable errors, color parsing and spec merging.

Two representations:
- the *full spec*: every field present, colors canonical '#rrggbb' strings.
  This is what gets stored on the figurine and merged on partial updates.
- the *resolved spec*: same shape, colors as linear-RGB float triples ready
  for a Principled BSDF. This is what goes over the wire to the addon.
"""

import copy
import difflib

SKIN_TONES = {
    "porcelain": "#f6e0d0",
    "fair": "#f1c9a5",
    "light": "#e8b894",
    "medium": "#d19d75",
    "olive": "#c08e60",
    "tan": "#a9744f",
    "brown": "#7d4f32",
    "dark": "#4f3222",
}

HAIR_COLORS = {
    "black": "#15110f",
    "dark_brown": "#2e1e14",
    "brown": "#4f3422",
    "light_brown": "#7a5535",
    "auburn": "#6e2f1b",
    "red": "#a1401c",
    "ginger": "#c4652a",
    "blonde": "#d9b46a",
    "platinum": "#ece0c0",
    "gray": "#8d8d8d",
    "white": "#ececec",
}

NAMED_COLORS = {
    "black": "#111111",
    "white": "#f2f2f2",
    "gray": "#808080",
    "grey": "#808080",
    "red": "#c62828",
    "green": "#2e7d32",
    "blue": "#1e56b0",
    "navy": "#1a2a4f",
    "teal": "#00796b",
    "yellow": "#f2c81e",
    "orange": "#ef7d1a",
    "purple": "#6a3aa2",
    "pink": "#e86aa0",
    "brown": "#6b4423",
    "beige": "#d8c3a5",
    "maroon": "#6d1b1b",
    "olive": "#6b6b2a",
    "gold": "#c9a227",
    "silver": "#b8bcc2",
    "denim": "#3b5f8a",
    "khaki": "#b3a26a",
}

# Token meaning "follow hair.color" (eyebrows, facial hair).
FOLLOW_HAIR = "hair"


def _enum(options, default, help_text):
    return {"type": "enum", "options": options, "default": default, "help": help_text}


def _num(lo, hi, default, help_text):
    return {"type": "number", "min": lo, "max": hi, "default": default, "help": help_text}


def _bool(default, help_text):
    return {"type": "bool", "default": default, "help": help_text}


def _color(default, help_text, palette="general", follow_hair=False):
    return {
        "type": "color",
        "default": default,
        "palette": palette,
        "follow_hair": follow_hair,
        "help": help_text,
    }


def _text(default, max_len, help_text):
    return {"type": "string", "default": default, "max_len": max_len, "help": help_text}


SCHEMA = {
    "name": _text("Fig", 40, "Blender name prefix for every part of this figurine"),
    "proportions": {
        "head_scale": _num(0.8, 1.3, 1.0, "head size multiplier; the head is ~half the figure"),
        "build": _enum(["slim", "average", "stocky"], "average", "body width"),
    },
    "head": {
        "shape": _enum(
            ["classic", "round", "square", "oval"], "classic",
            "classic = rounded box (the vinyl look); pick others only for a strong face shape",
        ),
        "skin_tone": _color("light", "skin color: preset name or '#rrggbb' sampled from the photo", "skin"),
        "ears": _bool(True, "visible ears (hidden anyway by bob/long hair)"),
        "nose": _enum(["none", "small", "round"], "small", "tiny nose bump"),
        "blush": _bool(False, "pink cheek discs"),
    },
    "eyes": {
        "size": _num(0.6, 1.6, 1.0, "eye disc size multiplier"),
        "spacing": _num(0.7, 1.3, 1.0, "distance between the eyes multiplier"),
        "color": _color("#0b0b0b", "eye disc color; near-black is the classic look"),
        "highlight": _bool(True, "small white catch-light dot"),
    },
    "eyebrows": {
        "style": _enum(
            ["none", "straight", "arched", "thick", "angry", "sad"], "straight", "eyebrow shape"
        ),
        "color": _color(FOLLOW_HAIR, "'hair' follows hair.color", "hair", follow_hair=True),
    },
    "mouth": {
        "style": _enum(["none", "smile", "line"], "none", "classic vinyl figures have no mouth"),
    },
    "hair": {
        "style": _enum(
            [
                "bald", "buzz", "short", "side_part", "spiky", "curly", "afro",
                "mohawk", "bob", "long", "ponytail", "pigtails", "bun",
            ],
            "short",
            "closest silhouette; hair is the strongest likeness cue after glasses",
        ),
        "color": _color("dark_brown", "hair color: preset name or '#rrggbb'", "hair"),
    },
    "facial_hair": {
        "style": _enum(
            ["none", "stubble", "mustache", "goatee", "full_beard"], "none", "facial hair"
        ),
        "color": _color(FOLLOW_HAIR, "'hair' follows hair.color", "hair", follow_hair=True),
    },
    "glasses": {
        "style": _enum(["none", "round", "square", "sunglasses"], "none", "eyewear"),
        "color": _color("black", "frame color"),
    },
    "headwear": {
        "style": _enum(["none", "cap", "beanie", "top_hat", "party_hat"], "none", "hat"),
        "color": _color("navy", "main hat color"),
        "secondary_color": _color("white", "brim button / cuff / band / pom color"),
    },
    "outfit": {
        "top": {
            "style": _enum(
                ["tshirt", "longsleeve", "hoodie", "suit", "dress"], "tshirt", "upper garment"
            ),
            "color": _color("blue", "main garment color"),
            "secondary_color": _color("white", "collar / shirt under suit / hoodie strings"),
            "accent_color": _color("red", "tie (suit) or pocket (hoodie)"),
        },
        "bottom": {
            "style": _enum(["pants", "shorts", "skirt"], "pants", "ignored when top is 'dress'"),
            "color": _color("denim", "bottom garment color"),
        },
        "shoes": {"color": _color("black", "shoe color")},
    },
    "pose": {
        "arm_left": _enum(["down", "hips", "up", "forward"], "down", "the figure's own left arm"),
        "arm_right": _enum(["down", "hips", "up", "forward"], "down", "the figure's own right arm"),
        "head_turn_deg": _num(-35.0, 35.0, 0.0, "head yaw; positive turns to the figure's left"),
        "head_tilt_deg": _num(-20.0, 20.0, 0.0, "head roll toward a shoulder"),
    },
    "base": {
        "enabled": _bool(True, "display base under the feet"),
        "shape": _enum(["round", "square"], "round", "base outline"),
        "color": _color("#1c1c1c", "base color"),
        "label": _text("", 18, "name embossed on the front of the base (empty = none)"),
        "label_color": _color("white", "label color"),
    },
}

FILL_INSTRUCTIONS = (
    "Look at the reference photo/visualization and fill a FigureSpec. "
    "1) Name the 3-5 traits that make this person recognizable (hair silhouette, "
    "glasses, facial hair, signature clothing, headwear) - those matter most; a "
    "stylized figure reads through silhouette and color, not facial anatomy. "
    "2) Pick the closest enum for each trait. 3) Sample colors from the image as "
    "'#rrggbb' (skin from a lit cheek/forehead, hair from a mid-tone, clothing "
    "from a flat area away from shadows) or use a preset name. 4) Leave anything "
    "not visible at its default. 5) Omitted fields take defaults, so send only "
    "what you decided. Then call figurine_build, check with figurine_compare, "
    "and iterate with figurine_build(update=True, spec={only the changed fields}). "
    "Traits the schema cannot express (a guitar, a pet, a logo) can be modeled "
    "or imported separately and mounted with figurine_attach."
)


class SpecError(ValueError):
    """The spec has problems the model can fix; message lists all of them."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("invalid FigureSpec: " + "; ".join(errors))


def _is_leaf(node: dict) -> bool:
    return "type" in node and "default" in node


def describe_schema() -> dict:
    """Schema trimmed for the model: options/ranges/defaults/help per field."""

    def walk(node):
        if _is_leaf(node):
            out = {"type": node["type"], "default": node["default"], "help": node["help"]}
            if node["type"] == "enum":
                out["options"] = node["options"]
            elif node["type"] == "number":
                out["range"] = [node["min"], node["max"]]
            elif node["type"] == "color":
                palette = _palette(node["palette"])
                out["presets"] = sorted(palette)
                if node["follow_hair"]:
                    out["presets"].append(FOLLOW_HAIR)
            elif node["type"] == "string":
                out["max_len"] = node["max_len"]
            return out
        return {key: walk(child) for key, child in node.items()}

    return walk(SCHEMA)


def _palette(kind: str) -> dict:
    if kind == "skin":
        return {**NAMED_COLORS, **SKIN_TONES}
    if kind == "hair":
        return {**NAMED_COLORS, **HAIR_COLORS}
    return NAMED_COLORS


def parse_color(value, palette: str = "general") -> str:
    """Normalize a color to canonical '#rrggbb'. Accepts '#rgb', '#rrggbb',
    a preset name, or an [r, g, b] list (0-1 floats or 0-255 ints, sRGB)."""
    if isinstance(value, str):
        text = value.strip().lower()
        named = _palette(palette).get(text.replace(" ", "_").replace("-", "_"))
        if named:
            return named
        digits = text.lstrip("#")
        if len(digits) == 3:
            digits = "".join(ch * 2 for ch in digits)
        if len(digits) == 6 and all(ch in "0123456789abcdef" for ch in digits):
            return "#" + digits
        close = difflib.get_close_matches(text, list(_palette(palette)), n=3)
        hint = f" (did you mean {close}?)" if close else ""
        raise ValueError(f"unknown color '{value}'{hint}; use '#rrggbb' or a preset name")
    if isinstance(value, (list, tuple)) and len(value) in (3, 4):
        channels = [float(c) for c in value[:3]]
        if any(c < 0 for c in channels):
            raise ValueError(f"color channels must be >= 0, got {value}")
        if max(channels) > 1.0:
            channels = [c / 255.0 for c in channels]
        return "#" + "".join(f"{round(min(1.0, c) * 255):02x}" for c in channels)
    raise ValueError(f"cannot read color {value!r}; use '#rrggbb', a preset name or [r, g, b]")


def srgb_hex_to_linear(hex_color: str) -> list[float]:
    """'#rrggbb' (sRGB) -> linear RGB floats, as the Principled BSDF expects."""
    digits = hex_color.lstrip("#")
    out = []
    for i in (0, 2, 4):
        c = int(digits[i : i + 2], 16) / 255.0
        out.append(round(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4, 6))
    return out


def deep_merge(base: dict, patch: dict) -> dict:
    """Recursive dict merge: patch wins, base is not mutated."""
    merged = copy.deepcopy(base)
    for key, value in (patch or {}).items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def _normalize_leaf(path: str, node: dict, value, errors: list, warnings: list):
    kind = node["type"]
    if kind == "enum":
        text = str(value).strip().lower().replace(" ", "_").replace("-", "_")
        if text in node["options"]:
            return text
        close = difflib.get_close_matches(text, node["options"], n=3)
        hint = f" (closest: {close})" if close else ""
        errors.append(f"{path}: '{value}' is not one of {node['options']}{hint}")
        return node["default"]
    if kind == "number":
        try:
            number = float(value)
        except (TypeError, ValueError):
            errors.append(f"{path}: expected a number, got {value!r}")
            return node["default"]
        clamped = max(node["min"], min(node["max"], number))
        if clamped != number:
            warnings.append(
                f"{path}: {number} clamped to {clamped} (range {node['min']}..{node['max']})"
            )
        return clamped
    if kind == "bool":
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().lower() in ("true", "false", "yes", "no"):
            return value.strip().lower() in ("true", "yes")
        errors.append(f"{path}: expected true/false, got {value!r}")
        return node["default"]
    if kind == "string":
        text = str(value).strip()
        if len(text) > node["max_len"]:
            warnings.append(f"{path}: truncated to {node['max_len']} characters")
            text = text[: node["max_len"]]
        return text
    if kind == "color":
        if node["follow_hair"] and isinstance(value, str) and value.strip().lower() == FOLLOW_HAIR:
            return FOLLOW_HAIR
        try:
            return parse_color(value, node["palette"])
        except ValueError as exc:
            errors.append(f"{path}: {exc}")
            return node["default"]
    raise AssertionError(f"unhandled schema type {kind}")


def _normalize_group(path: str, schema: dict, values, errors: list, warnings: list) -> dict:
    if values is None:
        values = {}
    if not isinstance(values, dict):
        errors.append(f"{path or 'spec'}: expected an object, got {type(values).__name__}")
        values = {}
    for key in values:
        if key not in schema:
            close = difflib.get_close_matches(key, list(schema), n=3)
            hint = f" (did you mean {close}?)" if close else f" (valid: {sorted(schema)})"
            errors.append(f"{path + '.' if path else ''}{key}: unknown field{hint}")
    out = {}
    for key, node in schema.items():
        child_path = f"{path}.{key}" if path else key
        if _is_leaf(node):
            if key in values and values[key] is not None:
                out[key] = _normalize_leaf(child_path, node, values[key], errors, warnings)
            else:
                out[key] = _normalize_leaf(child_path, node, node["default"], errors, warnings)
        else:
            out[key] = _normalize_group(child_path, node, values.get(key), errors, warnings)
    return out


_TALL_HAIR = {"afro", "mohawk", "bun", "spiky", "curly", "pigtails", "ponytail"}


def normalize(spec: dict | None) -> tuple[dict, list[str]]:
    """Validate and complete a (partial) spec.

    Returns (full_spec, warnings). Raises SpecError listing every problem at
    once so the model can fix them in one round trip."""
    errors: list[str] = []
    warnings: list[str] = []
    full = _normalize_group("", SCHEMA, spec, errors, warnings)
    if errors:
        raise SpecError(errors)

    if not full["name"]:
        full["name"] = SCHEMA["name"]["default"]
    hat = full["headwear"]["style"]
    hair = full["hair"]["style"]
    if hat != "none" and hair in _TALL_HAIR:
        warnings.append(
            f"headwear '{hat}' will intersect hair style '{hair}'; "
            "consider 'short', 'bob' or 'long' under a hat"
        )
    if full["outfit"]["top"]["style"] == "dress" and "bottom" in (spec or {}).get("outfit", {}):
        warnings.append("outfit.bottom is ignored when outfit.top.style is 'dress'")
    if full["glasses"]["style"] != "none" and not full["head"]["ears"]:
        warnings.append("glasses temples end at the ears; head.ears is false")
    return full, warnings


def resolve(full_spec: dict) -> dict:
    """Full spec -> wire payload: every color becomes linear RGB floats."""
    hair_hex = full_spec["hair"]["color"]

    def walk(schema, values):
        out = {}
        for key, node in schema.items():
            if _is_leaf(node):
                value = values[key]
                if node["type"] == "color":
                    value = srgb_hex_to_linear(hair_hex if value == FOLLOW_HAIR else value)
                out[key] = value
            else:
                out[key] = walk(node, values[key])
        return out

    return walk(SCHEMA, full_spec)


LIKENESS_CHECKLIST = [
    "hair_silhouette",
    "hair_color",
    "skin_tone",
    "glasses_and_facial_hair",
    "headwear",
    "outfit_colors_and_type",
    "pose_and_attitude",
    "signature_trait_present",
]

LIKENESS_INSTRUCTIONS = (
    "Compare the reference (first image, when given) with the figurine renders. "
    "Score each checklist item match / close / off. This is a stylized vinyl "
    "figure: do NOT chase facial anatomy - judge silhouette, colors and the "
    "signature traits a friend would recognize at arm's length. For every item "
    "that is 'off', change only those spec fields and rebuild with "
    "figurine_build(update=True). Stop when nothing is 'off'; wrap risky "
    "iterations in a transaction so a worse result can be rolled back."
)
