"""Default tables of a ForeverAuras 1.4.33 display.

Every value here mirrors the addon source (RegionTypes/*.lua, Types.lua
``Private.data_stub``, SubRegionTypes/*.lua) so that a generated aura carries the
same keys the in-game options window would have created.
"""

from collections.abc import Callable
from copy import deepcopy
from typing import Any

Table = dict[str, Any]

INTERNAL_VERSION = 93
TOC_VERSION = 16001
ADDON_VERSION = "1.4.33"
DEFAULT_FONT = "Friz Quadrata TT"
DEFAULT_FONT_SIZE = 12
UID_ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789()"
UID_LENGTH = 11

REGION_TYPES: tuple[str, ...] = (
    "icon",
    "aurabar",
    "text",
    "texture",
    "progresstexture",
    "stopmotion",
    "model",
    "empty",
    "group",
    "dynamicgroup",
)
GROUP_TYPES: tuple[str, ...] = ("group", "dynamicgroup")

_POSITION: Table = {
    "selfPoint": "CENTER",
    "anchorPoint": "CENTER",
    "anchorFrameType": "SCREEN",
    "xOffset": 0,
    "yOffset": 0,
    "frameStrata": 1,
}

_PROGRESS: Table = {
    "progressSource": [-1, ""],
    "adjustedMax": "",
    "adjustedMin": "",
    "useAdjustededMax": False,
    "useAdjustededMin": False,
}


def _animation() -> Table:
    return {
        "start": {
            "type": "none",
            "duration_type": "seconds",
            "easeType": "none",
            "easeStrength": 3,
        },
        "main": {"type": "none", "duration_type": "seconds", "easeType": "none", "easeStrength": 3},
        "finish": {
            "type": "none",
            "duration_type": "seconds",
            "easeType": "none",
            "easeStrength": 3,
        },
    }


def data_stub() -> Table:
    """``Private.data_stub`` (Types.lua): the minimal skeleton of every display."""
    return {
        "triggers": {
            1: {
                "trigger": {
                    "type": "aura2",
                    "names": {},
                    "event": "Health",
                    "subeventPrefix": "SPELL",
                    "subeventSuffix": "_CAST_START",
                    "spellIds": {},
                    "unit": "player",
                    "debuffType": "HELPFUL",
                },
                "untrigger": {},
            },
            "activeTriggerMode": 1,
        },
        "load": {
            "size": {"multi": {}},
            "spec": {"multi": {}},
            "class": {"multi": {}},
            "talent": {"multi": {}},
        },
        "actions": {"init": {}, "start": {}, "finish": {}},
        "animation": _animation(),
        "conditions": {},
        "config": {},
        "authorOptions": {},
        "information": {},
    }


def _icon() -> Table:
    return {
        "icon": True,
        "desaturate": False,
        "iconSource": -1,
        **deepcopy(_PROGRESS),
        "inverse": False,
        "width": 64,
        "height": 64,
        "color": [1, 1, 1, 1],
        "xOffset": 0,
        "yOffset": 0,
        "zoom": 0,
        "keepAspectRatio": False,
        "cooldown": True,
        "cooldownTextDisabled": False,
        "cooldownSwipe": True,
        "cooldownEdge": False,
        "useCooldownModRate": True,
        **deepcopy(_POSITION),
        "alpha": 1,
    }


def _aurabar() -> Table:
    return {
        "icon": False,
        "desaturate": False,
        "iconSource": -1,
        **deepcopy(_PROGRESS),
        "texture": "Blizzard",
        "textureSource": "LSM",
        "width": 200,
        "height": 15,
        "orientation": "HORIZONTAL",
        "inverse": False,
        "barColor": [1.0, 0.0, 0.0, 1.0],
        "barColor2": [1.0, 1.0, 0.0, 1.0],
        "enableGradient": False,
        "gradientOrientation": "HORIZONTAL",
        "backgroundColor": [0.0, 0.0, 0.0, 0.5],
        "spark": False,
        "sparkWidth": 10,
        "sparkHeight": 30,
        "sparkColor": [1.0, 1.0, 1.0, 1.0],
        "sparkTexture": "Interface\\CastingBar\\UI-CastingBar-Spark",
        "sparkBlendMode": "ADD",
        "sparkOffsetX": 0,
        "sparkOffsetY": 0,
        "sparkRotationMode": "AUTO",
        "sparkRotation": 0,
        "sparkHidden": "NEVER",
        "xOffset": 0,
        "yOffset": 0,
        "icon_side": "RIGHT",
        "icon_color": [1.0, 1.0, 1.0, 1.0],
        "zoom": 0,
        **deepcopy(_POSITION),
        "alpha": 1,
    }


def _text() -> Table:
    return {
        "displayText": "%p",
        "outline": "OUTLINE",
        "color": [1, 1, 1, 1],
        "justify": "LEFT",
        "xOffset": 0,
        "yOffset": 0,
        "font": DEFAULT_FONT,
        "fontSize": DEFAULT_FONT_SIZE,
        "customTextUpdate": "event",
        "automaticWidth": "Auto",
        "fixedWidth": 200,
        "wordWrap": "WordWrap",
        "shadowColor": [0, 0, 0, 1],
        "shadowXOffset": 1,
        "shadowYOffset": -1,
        **{**deepcopy(_POSITION), "selfPoint": "BOTTOM"},
        "alpha": 1,
    }


def _group() -> Table:
    return {
        "controlledChildren": [],
        **deepcopy(_POSITION),
        "border": False,
        "borderColor": [0, 0, 0, 1],
        "backdropColor": [1, 1, 1, 0.5],
        "borderEdge": "Square Full White",
        "borderOffset": 4,
        "borderInset": 1,
        "borderSize": 2,
        "borderBackdrop": "Blizzard Tooltip",
        "scale": 1,
        "alpha": 1,
    }


def _dynamicgroup() -> Table:
    return {
        "controlledChildren": [],
        "border": False,
        "borderColor": [0, 0, 0, 1],
        "backdropColor": [1, 1, 1, 0.5],
        "borderEdge": "Square Full White",
        "borderOffset": 4,
        "borderInset": 1,
        "borderSize": 2,
        "borderBackdrop": "Blizzard Tooltip",
        "grow": "DOWN",
        **{**deepcopy(_POSITION), "selfPoint": "TOP"},
        "align": "CENTER",
        "space": 2,
        "stagger": 0,
        "sort": "none",
        "animate": False,
        "radius": 200,
        "rotation": 0,
        "stepAngle": 15,
        "fullCircle": True,
        "arcLength": 360,
        "constantFactor": "RADIUS",
        "scale": 1,
        "useLimit": False,
        "limit": 5,
        "gridType": "RD",
        "centerType": "LR",
        "gridWidth": 5,
        "rowSpace": 1,
        "columnSpace": 1,
        "alpha": 1,
    }


_REGION_DEFAULTS: dict[str, Callable[[], Table]] = {
    "icon": _icon,
    "aurabar": _aurabar,
    "text": _text,
    "group": _group,
    "dynamicgroup": _dynamicgroup,
}


def region_default(region_type: str) -> Table:
    """A fresh copy of the registered default table of a region type."""
    try:
        factory = _REGION_DEFAULTS[region_type]
    except KeyError as exc:
        raise ValueError(f"unsupported region type: {region_type!r}") from exc
    return factory()


def subbackground() -> Table:
    return {"type": "subbackground"}


def subtext(parent_type: str, text: str = "%p") -> Table:
    """Default ``subtext`` sub-region as the options window adds it for a parent type."""
    if parent_type == "icon":
        base: Table = {
            "text_text": text,
            "text_color": [1, 1, 1, 1],
            "text_font": DEFAULT_FONT,
            "text_fontSize": 16,
            "text_fontType": "OUTLINE",
            "text_visible": True,
            "text_justify": "CENTER",
            "text_selfPoint": "AUTO",
            "anchor_point": "CENTER",
            "anchorXOffset": 0,
            "anchorYOffset": 0,
            "text_shadowColor": [0, 0, 0, 1],
            "text_shadowXOffset": 0,
            "text_shadowYOffset": 0,
            "rotateText": "NONE",
            "text_automaticWidth": "Auto",
            "text_fixedWidth": 64,
            "text_wordWrap": "WordWrap",
            "text_alpha": 1,
            "text_anchorXOffset": 0,
            "text_anchorYOffset": 0,
        }
    else:
        base = {
            "text_text": text,
            "text_color": [1, 1, 1, 1],
            "text_font": DEFAULT_FONT,
            "text_fontSize": 12,
            "text_fontType": "None",
            "text_visible": True,
            "text_justify": "CENTER",
            "text_selfPoint": "AUTO",
            "anchor_point": "INNER_RIGHT" if parent_type == "aurabar" else "BOTTOMLEFT",
            "anchorXOffset": 0,
            "anchorYOffset": 0,
            "text_shadowColor": [0, 0, 0, 1],
            "text_shadowXOffset": 1,
            "text_shadowYOffset": -1,
            "rotateText": "NONE",
            "text_automaticWidth": "Auto",
            "text_fixedWidth": 64,
            "text_wordWrap": "WordWrap",
            "text_alpha": 1,
            "text_anchorXOffset": 0,
            "text_anchorYOffset": 0,
        }
    base["type"] = "subtext"
    _add_text_formats(base)
    return base


def _add_text_formats(element: Table) -> None:
    """Per-placeholder format keys the options window writes for ``%p`` / ``%t``."""
    text = str(element.get("text_text", ""))
    if "%p" in text:
        element["text_text_format_p_format"] = "timed"
        element["text_text_format_p_time_precision"] = 1
        element["text_text_format_p_time_dynamic_threshold"] = 60
        element["text_text_format_p_time_legacy_floor"] = False
        element["text_text_format_p_time_format"] = 0
        element["text_text_format_p_time_mod_rate"] = True
    if "%t" in text:
        element["text_text_format_t_format"] = "timed"
        element["text_text_format_t_time_precision"] = 1
        element["text_text_format_t_time_dynamic_threshold"] = 60
        element["text_text_format_t_time_legacy_floor"] = False
        element["text_text_format_t_time_format"] = 0
        element["text_text_format_t_time_mod_rate"] = True


def subglow(parent_type: str) -> Table:
    """Default ``subglow`` sub-region (Glow.lua)."""
    glow: Table = {
        "type": "subglow",
        "glow": False,
        "useGlowColor": False,
        "glowColor": [1, 1, 1, 1],
        "glowType": "buttonOverlay",
        "glowLines": 8,
        "glowFrequency": 0.25,
        "glowDuration": 1,
        "glowLength": 10,
        "glowThickness": 1,
        "glowScale": 1,
        "glowBorder": False,
        "glowXOffset": 0,
        "glowYOffset": 0,
    }
    if parent_type == "aurabar":
        glow["glowType"] = "Pixel"
        glow["anchor_area"] = "bar"
    return glow


def blizzard_aura_display() -> Table:
    """``data.blizzardAuraDisplay`` as the Modern appearance set-up leaves it."""
    return {
        "sharedDisplay": True,
        "actionSounds": True,
        "auraStart": {"type": "fade"},
        "auraMain": {},
    }
