"""Build ForeverAuras display tables from a validated spec.

The output is plain JSON-compatible Python data (dicts, lists, ints, floats,
strings, booleans).  A Lua table that mixes array and hash parts — only
``triggers`` does — is represented as a dict with integer keys
(``{1: {...}, 2: {...}, "activeTriggerMode": 1}``).
"""

import hashlib
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

from . import defaults, specs
from .specs import SpecError

Table = dict[str, Any]

_CONDITION_FIELDS: dict[str, str] = {
    "always": "use_alwaystrue",
    "inCombat": "use_incombat",
    "pvp": "use_pvpflagged",
    "alive": "use_alive",
    "mounted": "use_mounted",
    "hasPet": "use_HasPet",
    "moving": "use_ismoving",
    "afk": "use_afk",
    "inGroup": "use_ingroup",
    "vehicle": "use_vehicle",
    "resting": "use_resting",
}

_LOAD_FIELDS: dict[str, str] = {
    "combat": "combat",
    "alive": "alive",
    "encounter": "encounter",
    "mounted": "mounted",
    "never": "never",
}

_SHOW_ON: dict[str, str] = {
    "active": "showOnActive",
    "missing": "showOnMissing",
    "always": "showAlways",
}

_COOLDOWN_SHOW_ON: dict[str, str] = {
    "cooldown": "showOnCooldown",
    "ready": "showOnReady",
    "always": "showAlways",
}

FOREVER_SPEC_TREES: dict[str, tuple[str, ...]] = {
    "DRUID": ("DRUID_BALANCE", "DRUID_FERAL_COMBAT", "DRUID_RESTORATION"),
    "HUNTER": ("HUNTER_BEAST_MASTERY", "HUNTER_MARKSMANSHIP", "HUNTER_SURVIVAL"),
    "MAGE": ("MAGE_ARCANE", "MAGE_FIRE", "MAGE_FROST"),
    "PALADIN": ("PALADIN_HOLY", "PALADIN_PROTECTION", "PALADIN_RETRIBUTION"),
    "PRIEST": ("PRIEST_DISCIPLINE", "PRIEST_HOLY", "PRIEST_SHADOW"),
    "ROGUE": ("ROGUE_ASSASSINATION", "ROGUE_COMBAT", "ROGUE_SUBTLETY"),
    "SHAMAN": ("SHAMAN_ELEMENTAL", "SHAMAN_ENHANCEMENT", "SHAMAN_RESTORATION"),
    "WARLOCK": ("WARLOCK_AFFLICTION", "WARLOCK_DEMONOLOGY", "WARLOCK_DESTRUCTION"),
    "WARRIOR": ("WARRIOR_ARMS", "WARRIOR_FURY", "WARRIOR_PROTECTION"),
}


@dataclass
class BuildResult:
    """A built aura: the top-level display and, for groups, its children."""

    display: Table
    children: list[Table] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def displays(self) -> list[Table]:
        """Children first (leaf-to-root order, as the in-game importer adds them)."""
        return [*self.children, self.display]


def uid_for(aura_id: str) -> str:
    """Deterministic 11-character uid from the aura id (the addon accepts any string)."""
    digest = hashlib.sha256(aura_id.encode("utf-8")).digest()
    return "".join(defaults.UID_ALPHABET[digest[i] & 63] for i in range(defaults.UID_LENGTH))


def validate_fill(data: Table, default: Table) -> None:
    """``Private.validate``: fill missing keys (recursively) from a default table."""
    for key, default_value in default.items():
        current = data.get(key)
        if isinstance(default_value, dict):
            if not isinstance(current, dict):
                data[key] = {}
            validate_fill(data[key], default_value)
        elif isinstance(default_value, list):
            if not isinstance(current, list):
                data[key] = list(default_value)
        elif current is None or type(current) is not type(default_value):
            data[key] = default_value


def _ids(value: int | list[int]) -> list[str]:
    values = [value] if isinstance(value, int) else list(value)
    return [str(v) for v in values]


def _threshold(table: Table, name: str, spec_value: Table | None) -> None:
    if spec_value is None:
        return
    table[f"use_{name}"] = True
    table[f"{name}_operator"] = spec_value["op"]
    table[name] = spec_value["value"]


def _trigger_buff(trigger: Table) -> Table:
    unit = trigger.get("unit", "player")
    buff_type = trigger.get("type", "HELPFUL")
    show_on = trigger.get("showOn", "active")
    spell_ids = trigger["spell"]
    ranks = trigger.get("ranks", "list")
    trig: Table = {"unit": unit, "debuffType": buff_type}
    if trigger.get("legacy", False):
        trig["type"] = "aura2"
        trig["auraTracking"] = "readable"
        trig["useExactSpellId"] = True
        trig["auraspellids"] = _ids(spell_ids)
        trig["matchesShowOn"] = _SHOW_ON[show_on]
        trig["ownOnly"] = trigger.get("ownOnly", True)
        if trigger.get("unitExists", False):
            trig["unitExists"] = True
        _threshold(trig, "stacks", trigger.get("stacks"))
    else:
        trig["type"] = "secretAura"
        trig["auraTracking"] = "native"
        trig["useExactSpellId"] = True
        trig["auraReadableSettings"] = {"debuffType": buff_type}
        trig["secretUseSpellIDs"] = True
        trig["secretUseRankSpellIDs"] = False
        if ranks == "family":
            trig["secretUseRankSpellIDs"] = True
            trig["auraRankSpellIDs"] = _ids(spell_ids[-1])
            trig["auraspellids"] = _ids(spell_ids[-1])
        else:
            trig["auraspellids"] = _ids(spell_ids)
        if show_on != "active":
            trig["secretShowOn"] = _SHOW_ON[show_on]
        if trigger.get("gained", False):
            trig["secretGained"] = True
            trig["secretGainedSeconds"] = trigger.get("gainedSeconds", 1.5)
        if trigger.get("unitExists", False):
            trig["unitExists"] = True
        # Field names of the options window; the operator/value defaults are
        # always present on a Modern trigger, as the window leaves them.
        trig["secretStacksOperator"] = ">="
        if trigger.get("stacks") is not None:
            trig["secretUseStacks"] = True
            trig["secretStacksOperator"] = trigger["stacks"]["op"]
            trig["secretStacks"] = str(trigger["stacks"]["value"])
        trig["secretRemOperator"] = "<"
        trig["secretRem"] = "5"
        if show_on == "active":
            if trigger.get("remaining") is not None:
                trig["secretUseRem"] = True
                trig["secretRemOperator"] = trigger["remaining"]["op"]
                trig["secretRem"] = str(trigger["remaining"]["value"])
        elif trigger.get("remaining") is not None:
            raise SpecError("trigger.remaining applies only with showOn 'active'")
    trig.update(deepcopy(trigger.get("raw", {})))
    return trig


def _trigger_cooldown(trigger: Table) -> Table:
    show_on = trigger.get("showOn", "cooldown")
    trig: Table = {
        "type": "spell",
        "event": "Cooldown Progress (Spell)",
        "spellName": str(trigger["spell"]),
        "use_genericShowOn": True,
        "genericShowOn": _COOLDOWN_SHOW_ON[show_on],
        "use_exact_spellName": bool(trigger.get("exact", False)),
    }
    track = trigger.get("track", "auto")
    if track != "auto":
        trig["use_track"] = True
        trig["track"] = track
    _threshold(trig, "remaining", trigger.get("remaining"))
    _threshold(trig, "charges", trigger.get("charges"))
    trig.update(deepcopy(trigger.get("raw", {})))
    return trig


def _trigger_health(trigger: Table) -> Table:
    trig: Table = {"type": "unit", "event": "Health", "unit": trigger.get("unit", "player")}
    _threshold(trig, "percenthealth", trigger.get("percent"))
    _threshold(trig, "health", trigger.get("health"))
    trig.update(deepcopy(trigger.get("raw", {})))
    return trig


def _trigger_power(trigger: Table) -> Table:
    trig: Table = {"type": "unit", "event": "Power", "unit": trigger.get("unit", "player")}
    if "powerType" in trigger:
        trig["use_powertype"] = True
        trig["powertype"] = trigger["powerType"]
        trig["use_requirePowerType"] = True
    _threshold(trig, "percentpower", trigger.get("percent"))
    _threshold(trig, "power", trigger.get("power"))
    trig.update(deepcopy(trigger.get("raw", {})))
    return trig


def _trigger_conditions(trigger: Table) -> Table:
    trig: Table = {"type": "unit", "event": "Conditions", "unit": trigger.get("unit", "player")}
    for flag, field_name in _CONDITION_FIELDS.items():
        if flag in trigger:
            trig[field_name] = bool(trigger[flag])
    trig.update(deepcopy(trigger.get("raw", {})))
    return trig


def _trigger_custom(trigger: Table) -> Table:
    mode = trigger.get("mode", "status")
    trig: Table = {
        "type": "custom",
        "custom_type": "status" if mode == "status" else "event",
        "events": trigger["events"],
        "custom": trigger["code"],
    }
    if mode == "status":
        check = trigger.get("check", "event")
        trig["check"] = check
        if check == "update":
            trig["onUpdateThrottle"] = trigger.get("throttle", 0.1)
    else:
        trig["custom_hide"] = "timed"
        trig["duration"] = trigger.get("duration", 2.0)
    if "untriggerCode" in trigger:
        trig["_untrigger"] = trigger["untriggerCode"]
    if "name" in trigger:
        trig["customName"] = trigger["name"]
    if "icon" in trigger:
        trig["customIcon"] = trigger["icon"]
    if "stacks" in trigger:
        trig["customStacks"] = trigger["stacks"]
    trig.update(deepcopy(trigger.get("raw", {})))
    return trig


_TRIGGER_BUILDERS = {
    "buff": _trigger_buff,
    "cooldown": _trigger_cooldown,
    "health": _trigger_health,
    "power": _trigger_power,
    "conditions": _trigger_conditions,
    "custom": _trigger_custom,
}


def build_trigger(trigger: Table, stub_trigger: Table) -> tuple[Table, Table]:
    """Return ``(trigger_table, untrigger_table)`` for a spec trigger object."""
    trig = deepcopy(stub_trigger)
    built = _TRIGGER_BUILDERS[trigger["kind"]](trigger)
    trig.update(built)
    untrigger_code = trig.pop("_untrigger", None)
    untrigger: Table = {}
    if untrigger_code is not None:
        untrigger["custom"] = untrigger_code
    return trig, untrigger


def _apply_display(data: Table, display: Table, region_type: str, result: BuildResult) -> None:
    if "x" in display:
        data["xOffset"] = display["x"]
    if "y" in display:
        data["yOffset"] = display["y"]
    if "anchor" in display:
        data["anchorPoint"] = display["anchor"]
    if "selfPoint" in display:
        data["selfPoint"] = display["selfPoint"]
    if "strata" in display:
        data["frameStrata"] = display["strata"]
    if "alpha" in display:
        data["alpha"] = display["alpha"]
    if region_type in ("icon", "aurabar", "text"):
        if "width" in display:
            data["fixedWidth" if region_type == "text" else "width"] = display["width"]
            if region_type == "text":
                data["automaticWidth"] = "Fixed"
        if "height" in display and region_type != "text":
            data["height"] = display["height"]
    if "color" in display and region_type != "aurabar":
        data["color"] = list(display["color"])
    if region_type == "icon":
        if "cooldown" in display:
            data["cooldown"] = bool(display["cooldown"])
        if "cooldownSwipe" in display:
            data["cooldownSwipe"] = bool(display["cooldownSwipe"])
        if "cooldownText" in display:
            data["cooldownTextDisabled"] = not bool(display["cooldownText"])
        if "zoom" in display:
            data["zoom"] = display["zoom"]
        if "desaturate" in display:
            data["desaturate"] = bool(display["desaturate"])
        if "inverse" in display:
            data["inverse"] = bool(display["inverse"])
        if "icon" in display:
            data["iconSource"] = 0
            data["displayIcon"] = display["icon"]
    elif region_type == "aurabar":
        if "orientation" in display:
            data["orientation"] = display["orientation"]
        if "barColor" in display:
            data["barColor"] = list(display["barColor"])
        if "backgroundColor" in display:
            data["backgroundColor"] = list(display["backgroundColor"])
        if "texture" in display:
            data["texture"] = display["texture"]
        if "inverse" in display:
            data["inverse"] = bool(display["inverse"])
        if "icon" in display:
            if isinstance(display["icon"], bool):
                data["icon"] = display["icon"]
            else:
                data["icon"] = True
                data["iconSource"] = 0
                data["displayIcon"] = display["icon"]
        if "iconSide" in display:
            data["icon_side"] = display["iconSide"]
    elif region_type == "text":
        if "text" in display:
            data["displayText"] = display["text"]
        if "fontSize" in display:
            data["fontSize"] = display["fontSize"]
        if "font" in display:
            data["font"] = display["font"]
        if "outline" in display:
            data["outline"] = display["outline"]
        if "justify" in display:
            data["justify"] = display["justify"]
    elif region_type in ("group", "dynamicgroup"):
        if region_type == "dynamicgroup":
            if "grow" in display:
                data["grow"] = display["grow"]
            if "space" in display:
                data["space"] = display["space"]
        else:
            if "spacing" in display:
                data["blizzardFlowSpacing"] = display["spacing"]
            if "growth" in display:
                data["blizzardFlowGrowth"] = display["growth"]
            if "perRow" in display:
                data["blizzardFlowGrid"] = True
                data["blizzardFlowPerRow"] = display["perRow"]
                if "rowGrowth" in display:
                    data["blizzardFlowRowGrowth"] = display["rowGrowth"]
        if "align" in display:
            data["align"] = display["align"]
        if "sort" in display:
            data["sort"] = display["sort"]
        if "limit" in display:
            data["useLimit"] = True
            data["limit"] = display["limit"]
        unused = [
            k
            for k in ("grow", "growth")
            if k in display and k not in ("grow" if region_type == "dynamicgroup" else "growth")
        ]
        if unused:
            result.warnings.append(f"display.{unused[0]} is not used by a {region_type}")


def _apply_texts(data: Table, texts: list[Table], region_type: str) -> None:
    """Replace the default text sub-regions with the spec's text elements."""
    sub_regions = [s for s in data["subRegions"] if s["type"] != "subtext"]
    new_texts: list[Table] = []
    for element in texts:
        sub = defaults.subtext(region_type, element["text"])
        sub["text_fontSize"] = element.get("fontSize", sub["text_fontSize"])
        if "color" in element:
            sub["text_color"] = list(element["color"])
        if "anchor" in element:
            sub["anchor_point"] = element["anchor"]
        sub["anchorXOffset"] = element.get("dx", 0)
        sub["anchorYOffset"] = element.get("dy", 0)
        sub["text_anchorXOffset"] = sub["anchorXOffset"]
        sub["text_anchorYOffset"] = sub["anchorYOffset"]
        if "visible" in element:
            sub["text_visible"] = bool(element["visible"])
        if "precision" in element and "text_text_format_p_time_precision" in sub:
            sub["text_text_format_p_time_precision"] = element["precision"]
        new_texts.append(sub)
    # Keep the window's order: background, texts, glow.
    ordered: list[Table] = []
    inserted = False
    for sub in sub_regions:
        if sub["type"] == "subglow" and not inserted:
            ordered.extend(new_texts)
            inserted = True
        ordered.append(sub)
    if not inserted:
        ordered.extend(new_texts)
    data["subRegions"] = ordered


def _apply_glow(data: Table, glow: Table, region_type: str) -> None:
    glows = [s for s in data["subRegions"] if s["type"] == "subglow"]
    if glows:
        sub = glows[0]
    else:
        sub = defaults.subglow(region_type)
        data["subRegions"].append(sub)
    sub["glow"] = bool(glow.get("enabled", True))
    if "type" in glow:
        sub["glowType"] = glow["type"]
    if "color" in glow:
        sub["glowColor"] = list(glow["color"])
        sub["useGlowColor"] = True
    if "frequency" in glow:
        sub["glowFrequency"] = glow["frequency"]
    if "lines" in glow:
        sub["glowLines"] = glow["lines"]
    if "duration" in glow:
        sub["glowDuration"] = glow["duration"]
    if "thickness" in glow:
        sub["glowThickness"] = glow["thickness"]
    if "length" in glow:
        sub["glowLength"] = glow["length"]
    if "scale" in glow:
        sub["glowScale"] = glow["scale"]


def _apply_load(data: Table, load: Table) -> None:
    target = data["load"]
    for flag, field_name in _LOAD_FIELDS.items():
        if flag in load:
            target[field_name] = bool(load[flag])
    trees: list[str] = []
    for class_name in load.get("class", []):
        key = class_name.upper()
        if key not in FOREVER_SPEC_TREES:
            raise SpecError(f"load.class: unknown class {class_name!r}")
        trees.extend(FOREVER_SPEC_TREES[key])
    trees.extend(load.get("spec", []))
    if trees:
        target["use_forever_spec"] = False
        target["forever_spec"] = {"multi": {tree: True for tree in trees}}
    if "talent" in load:
        target["use_talent"] = False
        target["talent"] = {"multi": {talent: True for talent in load["talent"]}}


def _child_key(node: Any, segment: str) -> int | str | None:
    """Key for ``segment`` inside ``node`` (list indices are 1-based like Lua)."""
    if isinstance(node, list):
        return int(segment) - 1 if segment.isdigit() else None
    if isinstance(node, dict):
        return int(segment) if segment.isdigit() else segment
    return None


def _has_key(node: Any, key: int | str | None) -> bool:
    if key is None:
        return False
    if isinstance(node, dict):
        return key in node
    if isinstance(node, list):
        return isinstance(key, int) and 0 <= key < len(node)
    return False


def _apply_overrides(data: Table, overrides: Table, warnings: list[str]) -> None:
    """Set existing fields through dotted paths (``triggers.1.trigger.unit``)."""
    for path, value in overrides.items():
        segments = path.split(".")
        node: Any = data
        for depth, segment in enumerate(segments[:-1]):
            key = _child_key(node, segment)
            if not _has_key(node, key):
                raise SpecError(
                    f"overrides.{path}: '{'.'.join(segments[: depth + 1])}' does not exist"
                    f" (available: {_keys_hint(node)})"
                )
            node = node[key]
        key = _child_key(node, segments[-1])
        if not _has_key(node, key):
            parent = ".".join(segments[:-1]) or "<root>"
            raise SpecError(
                f"overrides.{path}: no such field under '{parent}' (available: {_keys_hint(node)})"
            )
        node[key] = deepcopy(value)


def _keys_hint(node: Any) -> str:
    if isinstance(node, dict):
        keys = [str(k) for k in node.keys()]
    elif isinstance(node, list):
        keys = [str(i) for i in range(1, len(node) + 1)]
    else:
        keys = []
    shown = ", ".join(sorted(keys)[:40])
    return shown + (" ..." if len(keys) > 40 else "")


def _build_single(spec: Table, parent: str | None, result: BuildResult) -> Table:
    region_type = spec["regionType"]
    aura_id = spec["id"]
    data: Table = {"id": aura_id, "regionType": region_type, "uid": uid_for(aura_id)}
    if region_type == "icon":
        data["cooldownTextDisabled"] = True
    stub = defaults.data_stub()
    for key, value in stub.items():
        data.setdefault(key, deepcopy(value))
    validate_fill(data, defaults.region_default(region_type))
    data["internalVersion"] = defaults.INTERNAL_VERSION
    data["tocversion"] = defaults.TOC_VERSION
    if region_type in defaults.GROUP_TYPES:
        data["borderPixelPerfect"] = True
    if parent is not None:
        data["parent"] = parent

    # Sub-regions as the options window adds them.
    if region_type == "icon":
        data["subRegions"] = [
            defaults.subbackground(),
            defaults.subtext("icon", "%p"),
            defaults.subglow("icon"),
        ]
    elif region_type == "aurabar":
        left = defaults.subtext("aurabar", "%p")
        left["anchor_point"] = "INNER_LEFT"
        right = defaults.subtext("aurabar", "%n")
        right["anchor_point"] = "INNER_RIGHT"
        data["subRegions"] = [left, right]
    else:
        data["subRegions"] = []

    trigger_spec = spec.get("trigger")
    if trigger_spec is not None:
        trig, untrigger = build_trigger(trigger_spec, stub["triggers"][1]["trigger"])
        data["triggers"] = {1: {"trigger": trig, "untrigger": untrigger}, "activeTriggerMode": 1}
        if trig["type"] == "secretAura":
            display_side = defaults.blizzard_aura_display()
            display_spec = spec.get("display", {})
            for key in ("growth", "spacing", "maxIcons"):
                if key in display_spec:
                    display_side[key] = display_spec[key]
            data["blizzardAuraDisplay"] = display_side
    else:
        data["triggers"] = deepcopy(stub["triggers"])

    if "text" in spec:
        _apply_texts(data, spec["text"], region_type)
    if "glow" in spec:
        _apply_glow(data, spec["glow"], region_type)
    if "display" in spec:
        _apply_display(data, spec["display"], region_type, result)
    if region_type in defaults.GROUP_TYPES and spec.get("border", False):
        data["border"] = True
    if "load" in spec:
        _apply_load(data, spec["load"])
    if "overrides" in spec:
        _apply_overrides(data, spec["overrides"], result.warnings)
    return data


def build(spec: Table) -> BuildResult:
    """Build a spec into displays. Raises ``SpecError`` when the spec is invalid."""
    errors = specs.validate_spec(spec)
    if errors:
        raise SpecError("invalid spec:\n  - " + "\n  - ".join(errors))
    result = BuildResult(display={})
    if spec["regionType"] != "group":
        result.display = _build_single(spec, None, result)
        return result

    layout = spec.get("layout", "flow")
    group_spec = dict(spec)
    group_spec["regionType"] = "dynamicgroup" if layout == "dynamic" else "group"
    group = _build_single(group_spec, None, result)
    if layout == "flow":
        group["blizzardFlow"] = True
        group.setdefault("blizzardFlowGrowth", "RIGHT")
        group.setdefault("blizzardFlowOrigin", "group")
        group.setdefault("blizzardFlowSpacing", 2)
    children: list[Table] = []
    seen: set[str] = set()
    for child_spec in spec["children"]:
        child = _build_single(child_spec, group["id"], result)
        if child["id"] in seen or child["id"] == group["id"]:
            raise SpecError(f"duplicate aura id {child['id']!r} in group")
        seen.add(child["id"])
        children.append(child)
    group["controlledChildren"] = [child["id"] for child in children]
    result.display = group
    result.children = children
    return result
