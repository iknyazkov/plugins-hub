"""Validation of the high-level aura *spec* the builder consumes.

A spec is a JSON document (see ``skills/aura/references/spec-schema.md``).  This
module only checks shape and allowed values; it never touches the addon tables.
"""

from collections.abc import Set as AbstractSet
from typing import Any, TypeGuard

Table = dict[str, Any]

SPEC_VERSION = 1
MAX_ID_LENGTH = 80

REGION_TYPES: frozenset[str] = frozenset({"icon", "aurabar", "text", "group"})
LAYOUTS: frozenset[str] = frozenset({"flow", "dynamic", "static"})
TRIGGER_KINDS: frozenset[str] = frozenset(
    {"buff", "cooldown", "health", "power", "conditions", "custom"}
)

UNITS: frozenset[str] = frozenset(
    {
        "player",
        "target",
        "focus",
        "pet",
        "party",
        "raid",
        "group",
        "boss",
        "arena",
        "nameplate",
        "member",
        "multi",
        "targettarget",
        "focustarget",
        "pettarget",
        "softenemy",
        "softfriend",
    }
)
UNIT_TRIGGER_UNITS: frozenset[str] = frozenset(
    {"player", "target", "focus", "pet", "party", "raid", "boss", "arena", "nameplate", "member"}
)
BUFF_TYPES: frozenset[str] = frozenset({"HELPFUL", "HARMFUL"})
SHOW_ON: frozenset[str] = frozenset({"active", "missing", "always"})
COOLDOWN_SHOW_ON: frozenset[str] = frozenset({"cooldown", "ready", "always"})
TRACK_MODES: frozenset[str] = frozenset({"auto", "charges", "cooldown"})
OPERATORS: frozenset[str] = frozenset({">=", ">", "<=", "<", "==", "!="})
ANCHOR_POINTS: frozenset[str] = frozenset(
    {
        "CENTER",
        "TOP",
        "BOTTOM",
        "LEFT",
        "RIGHT",
        "TOPLEFT",
        "TOPRIGHT",
        "BOTTOMLEFT",
        "BOTTOMRIGHT",
    }
)
GLOW_TYPES: frozenset[str] = frozenset({"buttonOverlay", "Pixel", "ACShine", "Proc"})
ORIENTATIONS: frozenset[str] = frozenset({"HORIZONTAL", "VERTICAL"})
ICON_SIDES: frozenset[str] = frozenset({"LEFT", "RIGHT"})
JUSTIFY: frozenset[str] = frozenset({"LEFT", "CENTER", "RIGHT"})
OUTLINES: frozenset[str] = frozenset({"NONE", "OUTLINE", "THICKOUTLINE", "MONOCHROME"})
GROW: frozenset[str] = frozenset(
    {
        "LEFT",
        "RIGHT",
        "UP",
        "DOWN",
        "HORIZONTAL",
        "VERTICAL",
        "CIRCLE",
        "COUNTERCIRCLE",
        "GRID",
        "CUSTOM",
    }
)
FLOW_GROWTH: frozenset[str] = frozenset({"RIGHT", "LEFT", "UP", "DOWN"})
ALIGN: frozenset[str] = frozenset({"LEFT", "CENTER", "RIGHT"})
SORT: frozenset[str] = frozenset({"none", "hybrid", "ascending", "descending", "custom"})
CHECK_MODES: frozenset[str] = frozenset({"event", "state", "update"})
CUSTOM_MODES: frozenset[str] = frozenset({"status", "event"})
CONDITION_FLAGS: tuple[str, ...] = (
    "always",
    "inCombat",
    "pvp",
    "alive",
    "mounted",
    "hasPet",
    "moving",
    "afk",
    "inGroup",
    "vehicle",
    "resting",
)
LOAD_FLAGS: tuple[str, ...] = ("combat", "alive", "encounter", "mounted", "never")

SPEC_KEYS: frozenset[str] = frozenset(
    {
        "specVersion",
        "id",
        "regionType",
        "layout",
        "trigger",
        "display",
        "text",
        "glow",
        "border",
        "load",
        "children",
        "overrides",
        "notes",
    }
)
DISPLAY_KEYS: frozenset[str] = frozenset(
    {
        "x",
        "y",
        "anchor",
        "selfPoint",
        "strata",
        "alpha",
        "width",
        "height",
        "color",
        "cooldown",
        "cooldownSwipe",
        "cooldownText",
        "zoom",
        "desaturate",
        "icon",
        "inverse",
        "orientation",
        "barColor",
        "backgroundColor",
        "texture",
        "iconSide",
        "text",
        "fontSize",
        "font",
        "outline",
        "justify",
        "grow",
        "growth",
        "align",
        "space",
        "spacing",
        "sort",
        "perRow",
        "rowGrowth",
        "limit",
        "maxIcons",
    }
)
TEXT_KEYS: frozenset[str] = frozenset(
    {"text", "fontSize", "color", "anchor", "dx", "dy", "visible", "precision"}
)
GLOW_KEYS: frozenset[str] = frozenset(
    {"enabled", "type", "color", "frequency", "lines", "duration", "thickness", "length", "scale"}
)
LOAD_KEYS: frozenset[str] = frozenset({"class", "spec", "talent", *LOAD_FLAGS})

_POWER_TYPES: dict[int, str] = {
    0: "Mana",
    1: "Rage",
    2: "Focus",
    3: "Energy",
    4: "Combo Points",
    7: "Soul Shards",
    11: "Holy Power",
    13: "Chi",
    16: "Arcane Charges",
    99: "Stagger",
}


class SpecError(ValueError):
    """Raised by the builder when a spec cannot be turned into an aura."""


def _is_int(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: object) -> TypeGuard[int | float]:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_color(value: object) -> bool:
    return (
        isinstance(value, list)
        and len(value) == 4
        and all(_is_number(v) and 0 <= v <= 1 for v in value)
    )


def _spell_ids(value: object) -> list[int] | None:
    """Normalize ``spell`` (positive int or non-empty list of positive ints)."""
    candidates: list[object]
    if _is_int(value):
        candidates = [value]
    elif isinstance(value, list) and value:
        candidates = list(value)
    else:
        return None
    values: list[int] = []
    for item in candidates:
        if not _is_int(item) or item <= 0:
            return None
        values.append(item)
    return values


def _check_threshold(where: str, value: object, errors: list[str]) -> None:
    if value is None:
        return
    if not isinstance(value, dict) or set(value) - {"op", "value"}:
        errors.append(f"{where}: expected an object {{op, value}}")
        return
    if value.get("op") not in OPERATORS:
        errors.append(f"{where}.op: must be one of {sorted(OPERATORS)}")
    if not _is_number(value.get("value")):
        errors.append(f"{where}.value: must be a number")


def _check_color(where: str, value: object, errors: list[str]) -> None:
    if value is not None and not _is_color(value):
        errors.append(f"{where}: must be [r, g, b, a] with components in 0..1")


def _check_keys(where: str, table: Table, allowed: AbstractSet[str], errors: list[str]) -> None:
    unknown = sorted(set(table) - allowed)
    if unknown:
        errors.append(f"{where}: unknown keys {unknown}; allowed: {sorted(allowed)}")


def validate_trigger(trigger: object, region_type: str, errors: list[str]) -> None:
    where = "trigger"
    if not isinstance(trigger, dict):
        errors.append(f"{where}: must be an object")
        return
    kind = trigger.get("kind")
    if kind not in TRIGGER_KINDS:
        errors.append(f"{where}.kind: must be one of {sorted(TRIGGER_KINDS)}")
        return
    common = {"kind", "raw"}
    if kind == "buff":
        _check_keys(
            where,
            trigger,
            common
            | {
                "spell",
                "unit",
                "type",
                "showOn",
                "ownOnly",
                "stacks",
                "remaining",
                "gained",
                "gainedSeconds",
                "legacy",
                "unitExists",
                "ranks",
            },
            errors,
        )
        if _spell_ids(trigger.get("spell")) is None:
            errors.append(
                f"{where}.spell: required, a positive spell ID or a non-empty list of them"
            )
        if trigger.get("unit", "player") not in UNITS:
            errors.append(f"{where}.unit: must be one of {sorted(UNITS)}")
        if trigger.get("type", "HELPFUL") not in BUFF_TYPES:
            errors.append(f"{where}.type: must be HELPFUL or HARMFUL")
        if trigger.get("showOn", "active") not in SHOW_ON:
            errors.append(f"{where}.showOn: must be one of {sorted(SHOW_ON)}")
        if trigger.get("ranks", "list") not in {"list", "family"}:
            errors.append(f"{where}.ranks: must be 'list' or 'family'")
        _check_threshold(f"{where}.stacks", trigger.get("stacks"), errors)
        _check_threshold(f"{where}.remaining", trigger.get("remaining"), errors)
        for key in ("ownOnly", "gained", "legacy", "unitExists"):
            if key in trigger and not isinstance(trigger[key], bool):
                errors.append(f"{where}.{key}: must be a boolean")
        if "gainedSeconds" in trigger and not _is_number(trigger["gainedSeconds"]):
            errors.append(f"{where}.gainedSeconds: must be a number")
    elif kind == "cooldown":
        _check_keys(
            where,
            trigger,
            common | {"spell", "showOn", "track", "exact", "remaining", "charges"},
            errors,
        )
        if _spell_ids(trigger.get("spell")) is None:
            errors.append(f"{where}.spell: required, a positive spell ID")
        if trigger.get("showOn", "cooldown") not in COOLDOWN_SHOW_ON:
            errors.append(f"{where}.showOn: must be one of {sorted(COOLDOWN_SHOW_ON)}")
        if trigger.get("track", "auto") not in TRACK_MODES:
            errors.append(f"{where}.track: must be one of {sorted(TRACK_MODES)}")
        _check_threshold(f"{where}.remaining", trigger.get("remaining"), errors)
        _check_threshold(f"{where}.charges", trigger.get("charges"), errors)
        if "exact" in trigger and not isinstance(trigger["exact"], bool):
            errors.append(f"{where}.exact: must be a boolean")
    elif kind in ("health", "power"):
        _check_keys(
            where,
            trigger,
            common | {"unit", "percent", "health", "power", "powerType", "requirePowerType"},
            errors,
        )
        if trigger.get("unit", "player") not in UNIT_TRIGGER_UNITS:
            errors.append(f"{where}.unit: must be one of {sorted(UNIT_TRIGGER_UNITS)}")
        _check_threshold(f"{where}.percent", trigger.get("percent"), errors)
        if kind == "health":
            _check_threshold(f"{where}.health", trigger.get("health"), errors)
            if trigger.get("percent") is None and trigger.get("health") is None:
                errors.append(f"{where}: needs 'percent' or 'health'")
        else:
            _check_threshold(f"{where}.power", trigger.get("power"), errors)
            if trigger.get("percent") is None and trigger.get("power") is None:
                errors.append(f"{where}: needs 'percent' or 'power'")
        if "powerType" in trigger and not _is_int(trigger["powerType"]):
            errors.append(
                f"{where}.powerType: must be an integer power type (0 = mana, 3 = energy, ...)"
            )
    elif kind == "conditions":
        _check_keys(where, trigger, common | {"unit", *CONDITION_FLAGS}, errors)
        if trigger.get("unit", "player") not in UNIT_TRIGGER_UNITS:
            errors.append(f"{where}.unit: must be one of {sorted(UNIT_TRIGGER_UNITS)}")
        if not any(flag in trigger for flag in CONDITION_FLAGS):
            errors.append(
                f"{where}: at least one condition flag is required, e.g. {CONDITION_FLAGS[:3]}"
            )
        for flag in CONDITION_FLAGS:
            if flag in trigger and not isinstance(trigger[flag], bool):
                errors.append(f"{where}.{flag}: must be a boolean (false = negated)")
    else:  # custom
        _check_keys(
            where,
            trigger,
            common
            | {
                "events",
                "mode",
                "check",
                "duration",
                "code",
                "untriggerCode",
                "name",
                "icon",
                "stacks",
                "throttle",
            },
            errors,
        )
        if not isinstance(trigger.get("events"), str) or not trigger["events"].strip():
            errors.append(f"{where}.events: required, a whitespace-separated list of game events")
        if not isinstance(trigger.get("code"), str) or not trigger["code"].strip():
            errors.append(f"{where}.code: required, the Lua trigger function body")
        if trigger.get("mode", "status") not in CUSTOM_MODES:
            errors.append(f"{where}.mode: must be one of {sorted(CUSTOM_MODES)}")
        if trigger.get("check", "event") not in CHECK_MODES:
            errors.append(f"{where}.check: must be one of {sorted(CHECK_MODES)}")
        for key in ("duration", "throttle"):
            if key in trigger and not _is_number(trigger[key]):
                errors.append(f"{where}.{key}: must be a number")
        for key in ("untriggerCode", "name", "icon", "stacks"):
            if key in trigger and not isinstance(trigger[key], str):
                errors.append(f"{where}.{key}: must be a string")
    if "raw" in trigger and not isinstance(trigger["raw"], dict):
        errors.append(f"{where}.raw: must be an object of raw trigger fields")


def validate_display(display: object, region_type: str, errors: list[str]) -> None:
    where = "display"
    if not isinstance(display, dict):
        errors.append(f"{where}: must be an object")
        return
    _check_keys(where, display, DISPLAY_KEYS, errors)
    for key in ("x", "y"):
        if key in display and not _is_number(display[key]):
            errors.append(f"{where}.{key}: must be a number")
    for key in ("width", "height", "fontSize", "space", "spacing", "zoom"):
        if key in display and not _is_number(display[key]):
            errors.append(f"{where}.{key}: must be a number")
    if "strata" in display and not (_is_int(display["strata"]) and 1 <= display["strata"] <= 9):
        errors.append(f"{where}.strata: must be an integer 1..9")
    if "alpha" in display and not (_is_number(display["alpha"]) and 0 <= display["alpha"] <= 1):
        errors.append(f"{where}.alpha: must be in 0..1")
    if display.get("anchor", "CENTER") not in ANCHOR_POINTS:
        errors.append(f"{where}.anchor: must be one of {sorted(ANCHOR_POINTS)}")
    if display.get("selfPoint", "CENTER") not in ANCHOR_POINTS:
        errors.append(f"{where}.selfPoint: must be one of {sorted(ANCHOR_POINTS)}")
    for key in ("color", "barColor", "backgroundColor"):
        _check_color(f"{where}.{key}", display.get(key), errors)
    for key in ("cooldown", "cooldownSwipe", "cooldownText", "desaturate", "inverse"):
        if key in display and not isinstance(display[key], bool):
            errors.append(f"{where}.{key}: must be a boolean")
    if region_type == "aurabar":
        if display.get("orientation", "HORIZONTAL") not in ORIENTATIONS:
            errors.append(f"{where}.orientation: HORIZONTAL or VERTICAL")
        if display.get("iconSide", "RIGHT") not in ICON_SIDES:
            errors.append(f"{where}.iconSide: LEFT or RIGHT")
    if region_type == "text":
        if "text" in display and not isinstance(display["text"], str):
            errors.append(f"{where}.text: must be a string")
        if display.get("outline", "OUTLINE") not in OUTLINES:
            errors.append(f"{where}.outline: must be one of {sorted(OUTLINES)}")
        if display.get("justify", "LEFT") not in JUSTIFY:
            errors.append(f"{where}.justify: must be one of {sorted(JUSTIFY)}")
        if "font" in display and not isinstance(display["font"], str):
            errors.append(f"{where}.font: must be a font name")
    if region_type == "group":
        if display.get("align", "CENTER") not in ALIGN:
            errors.append(f"{where}.align: must be one of {sorted(ALIGN)}")
        if display.get("sort", "none") not in SORT:
            errors.append(f"{where}.sort: must be one of {sorted(SORT)}")
        if "grow" in display and display["grow"] not in GROW:
            errors.append(f"{where}.grow: must be one of {sorted(GROW)}")
        if "growth" in display and display["growth"] not in FLOW_GROWTH:
            errors.append(f"{where}.growth: must be one of {sorted(FLOW_GROWTH)}")
        for key in ("perRow", "rowGrowth", "limit", "maxIcons"):
            if key in display and not _is_int(display[key]):
                errors.append(f"{where}.{key}: must be an integer")
    icon_value = display.get("icon")
    if icon_value is not None and not (
        isinstance(icon_value, str)
        and icon_value.strip()
        or (region_type == "aurabar" and isinstance(icon_value, bool))
    ):
        errors.append(
            f"{where}.icon: must be a texture path"
            + (" or a boolean" if region_type == "aurabar" else "")
        )


def validate_load(load: object, errors: list[str]) -> None:
    where = "load"
    if not isinstance(load, dict):
        errors.append(f"{where}: must be an object")
        return
    _check_keys(where, load, LOAD_KEYS, errors)
    for flag in LOAD_FLAGS:
        if flag in load and not isinstance(load[flag], bool):
            errors.append(f"{where}.{flag}: must be a boolean")
    for key in ("class", "spec"):
        if key in load and not (
            isinstance(load[key], list)
            and load[key]
            and all(isinstance(v, str) and v for v in load[key])
        ):
            errors.append(f"{where}.{key}: must be a non-empty list of names")
    if "talent" in load and not (
        isinstance(load["talent"], list)
        and load["talent"]
        and all(_is_int(v) and v > 0 for v in load["talent"])
    ):
        errors.append(f"{where}.talent: must be a non-empty list of talent spell IDs")


def validate_spec(
    spec: object, errors: list[str] | None = None, *, nested: bool = False
) -> list[str]:
    """Return the list of problems with a spec (empty when it is valid)."""
    if errors is None:
        errors = []
    where = "children" if nested else "spec"
    if not isinstance(spec, dict):
        errors.append(f"{where}: must be an object")
        return errors
    prefix = "children" if nested else "spec"
    if not nested:
        if spec.get("specVersion", SPEC_VERSION) != SPEC_VERSION:
            errors.append(f"{prefix}.specVersion: must be {SPEC_VERSION}")
    _check_keys(prefix, spec, SPEC_KEYS, errors)
    aura_id = spec.get("id")
    if not isinstance(aura_id, str) or not aura_id.strip() or len(aura_id) > MAX_ID_LENGTH:
        errors.append(f"{prefix}.id: required, 1..{MAX_ID_LENGTH} characters")
    region_type = spec.get("regionType")
    if region_type not in REGION_TYPES:
        errors.append(f"{prefix}.regionType: must be one of {sorted(REGION_TYPES)}")
        return errors
    if region_type == "group":
        if "layout" in spec and spec["layout"] not in LAYOUTS:
            errors.append(f"{prefix}.layout: must be one of {sorted(LAYOUTS)}")
        if "trigger" in spec:
            errors.append(f"{prefix}.trigger: groups take no trigger in v1")
        children = spec.get("children")
        if not isinstance(children, list) or not children:
            errors.append(f"{prefix}.children: required, a non-empty list of child specs")
        elif len(children) > 40:
            errors.append(f"{prefix}.children: at most 40 children")
        else:
            for index, child in enumerate(children, 1):
                validate_spec(child, errors, nested=True)
                if isinstance(child, dict) and child.get("regionType") == "group":
                    errors.append(f"children[{index}]: nested groups are not supported in v1")
    else:
        if "children" in spec:
            errors.append(f"{prefix}.children: only groups have children")
        if "layout" in spec:
            errors.append(f"{prefix}.layout: only groups have a layout")
        if "trigger" not in spec:
            errors.append(f"{prefix}.trigger: required")
        else:
            validate_trigger(spec["trigger"], region_type, errors)
    if "display" in spec:
        validate_display(spec["display"], region_type, errors)
    if "text" in spec:
        if region_type == "group":
            errors.append(f"{prefix}.text: groups have no text elements")
        texts = spec["text"]
        if not isinstance(texts, list):
            errors.append(f"{prefix}.text: must be a list of text elements")
        else:
            for index, element in enumerate(texts, 1):
                if not isinstance(element, dict):
                    errors.append(f"{prefix}.text[{index}]: must be an object")
                    continue
                _check_keys(f"{prefix}.text[{index}]", element, TEXT_KEYS, errors)
                if not isinstance(element.get("text"), str):
                    errors.append(f'{prefix}.text[{index}].text: required string, e.g. "%p"')
                _check_color(f"{prefix}.text[{index}].color", element.get("color"), errors)
                for key in ("dx", "dy"):
                    if key in element and not _is_number(element[key]):
                        errors.append(f"{prefix}.text[{index}].{key}: must be a number")
                if "fontSize" in element and not _is_number(element["fontSize"]):
                    errors.append(f"{prefix}.text[{index}].fontSize: must be a number")
                if "precision" in element and not _is_int(element["precision"]):
                    errors.append(f"{prefix}.text[{index}].precision: must be an integer")
    if "glow" in spec:
        glow = spec["glow"]
        if region_type == "group":
            errors.append(f"{prefix}.glow: groups have no glow")
        if not isinstance(glow, dict):
            errors.append(f"{prefix}.glow: must be an object")
        else:
            _check_keys(f"{prefix}.glow", glow, GLOW_KEYS, errors)
            if glow.get("type", "buttonOverlay") not in GLOW_TYPES:
                errors.append(f"{prefix}.glow.type: must be one of {sorted(GLOW_TYPES)}")
            _check_color(f"{prefix}.glow.color", glow.get("color"), errors)
            for key in ("frequency", "duration", "thickness", "length", "scale"):
                if key in glow and not _is_number(glow[key]):
                    errors.append(f"{prefix}.glow.{key}: must be a number")
            if "lines" in glow and not _is_int(glow["lines"]):
                errors.append(f"{prefix}.glow.lines: must be an integer")
    if "border" in spec:
        if region_type != "group":
            errors.append(f"{prefix}.border: only groups have a border in v1")
        elif not isinstance(spec["border"], bool):
            errors.append(f"{prefix}.border: must be a boolean")
    if "load" in spec:
        validate_load(spec["load"], errors)
    if "overrides" in spec and not isinstance(spec["overrides"], dict):
        errors.append(f"{prefix}.overrides: must be an object of {{path: value}}")
    if "notes" in spec and not isinstance(spec["notes"], str):
        errors.append(f"{prefix}.notes: must be a string")
    return errors
