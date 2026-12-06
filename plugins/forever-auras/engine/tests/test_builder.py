"""Builder: spec → ForeverAuras display tables."""

from typing import Any

import pytest

from forever_auras import builder, defaults
from forever_auras.specs import SpecError

Table = dict[str, Any]

ICON_SPEC: Table = {
    "specVersion": 1,
    "id": "Ice Barrier",
    "regionType": "icon",
    "trigger": {
        "kind": "buff",
        "spell": 11426,
        "gained": True,
        "remaining": {"op": "<", "value": 5},
    },
    "display": {"x": 0, "y": -150, "width": 64},
    "glow": {"enabled": True, "type": "Pixel"},
}


def _first_trigger(display: Table) -> Table:
    first: Table = display["triggers"][1]
    trigger: Table = first["trigger"]
    return trigger


def test_modern_icon_matches_addon_shape() -> None:
    result = builder.build(ICON_SPEC)
    display = result.display
    assert display["id"] == "Ice Barrier"
    assert display["regionType"] == "icon"
    assert display["internalVersion"] == 93
    assert display["tocversion"] == 16001
    assert len(display["uid"]) == 11
    assert set(display["uid"]) <= set(defaults.UID_ALPHABET)
    assert display["cooldownTextDisabled"] is True
    assert display["xOffset"] == 0 and display["yOffset"] == -150 and display["width"] == 64
    assert display["useAdjustededMax"] is False and display["useAdjustededMin"] is False
    assert [s["type"] for s in display["subRegions"]] == ["subbackground", "subtext", "subglow"]
    assert display["triggers"]["activeTriggerMode"] == 1
    assert display["blizzardAuraDisplay"]["sharedDisplay"] is True
    assert "parent" not in display
    assert result.children == []


def test_modern_trigger_fields() -> None:
    trig = _first_trigger(builder.build(ICON_SPEC).display)
    assert trig["type"] == "secretAura"
    assert trig["auraTracking"] == "native"
    assert trig["unit"] == "player"
    assert trig["debuffType"] == "HELPFUL"
    assert trig["useExactSpellId"] is True
    assert trig["secretUseSpellIDs"] is True
    assert trig["auraspellids"] == ["11426"]
    assert trig["secretGained"] is True and trig["secretGainedSeconds"] == 1.5
    assert trig["secretUseRem"] is True
    assert trig["secretRemOperator"] == "<" and trig["secretRem"] == "5"
    assert "secretShowOn" not in trig
    # Window defaults are always present on a Modern trigger.
    assert trig["secretStacksOperator"] == ">="


def test_modern_stacks_missing_and_rank_family() -> None:
    spec: Table = {
        "id": "SR",
        "regionType": "icon",
        "trigger": {
            "kind": "buff",
            "spell": [29170, 25299],
            "type": "HARMFUL",
            "unit": "target",
            "showOn": "missing",
            "stacks": {"op": ">=", "value": 3},
            "ranks": "family",
        },
    }
    trig = _first_trigger(builder.build(spec).display)
    assert trig["debuffType"] == "HARMFUL"
    assert trig["secretShowOn"] == "showOnMissing"
    assert trig["secretUseStacks"] is True
    assert trig["secretStacksOperator"] == ">=" and trig["secretStacks"] == "3"
    assert trig["secretUseRankSpellIDs"] is True
    assert trig["auraRankSpellIDs"] == ["25299"]
    assert "secretUseRem" not in trig
    spec["trigger"]["remaining"] = {"op": "<", "value": 2}
    with pytest.raises(SpecError):
        builder.build(spec)


def test_legacy_buff_trigger_lists_all_ranks() -> None:
    spec = {
        "id": "Rejuv",
        "regionType": "aurabar",
        "trigger": {"kind": "buff", "spell": [774, 1058], "legacy": True, "ownOnly": False},
    }
    display = builder.build(spec).display
    trig = _first_trigger(display)
    assert trig["type"] == "aura2"
    assert trig["auraTracking"] == "readable"
    assert trig["auraspellids"] == ["774", "1058"]
    assert "useName" not in trig
    assert trig["ownOnly"] is False
    assert trig["matchesShowOn"] == "showOnActive"
    assert "blizzardAuraDisplay" not in display
    assert [s["type"] for s in display["subRegions"]] == ["subtext", "subtext"]
    assert display["subRegions"][0]["anchor_point"] == "INNER_LEFT"
    assert display["subRegions"][1]["text_text"] == "%n"


def test_cooldown_trigger() -> None:
    spec: Table = {
        "id": "Ice Block CD",
        "regionType": "icon",
        "trigger": {
            "kind": "cooldown",
            "spell": 11958,
            "showOn": "ready",
            "remaining": {"op": "<=", "value": 3},
        },
    }
    trig = _first_trigger(builder.build(spec).display)
    assert trig["type"] == "spell"
    assert trig["event"] == "Cooldown Progress (Spell)"
    assert trig["spellName"] == "11958"
    assert trig["genericShowOn"] == "showOnReady"
    assert trig["use_genericShowOn"] is True
    assert trig["use_exact_spellName"] is False
    assert (
        trig["use_remaining"] is True
        and trig["remaining_operator"] == "<="
        and trig["remaining"] == 3
    )
    assert "track" not in trig
    spec["trigger"]["track"] = "charges"
    trig = _first_trigger(builder.build(spec).display)
    assert trig["use_track"] is True and trig["track"] == "charges"


def test_health_power_conditions_triggers() -> None:
    health = _first_trigger(
        builder.build(
            {
                "id": "HP",
                "regionType": "aurabar",
                "trigger": {"kind": "health", "percent": {"op": "<", "value": 50}},
            }
        ).display
    )
    assert health["type"] == "unit" and health["event"] == "Health"
    assert health["use_percenthealth"] is True and health["percenthealth"] == 50
    assert health["percenthealth_operator"] == "<"
    power = _first_trigger(
        builder.build(
            {
                "id": "Mana",
                "regionType": "text",
                "trigger": {"kind": "power", "powerType": 0, "percent": {"op": ">=", "value": 20}},
            }
        ).display
    )
    assert power["event"] == "Power" and power["use_powertype"] is True and power["powertype"] == 0
    assert power["use_percentpower"] is True
    cond = _first_trigger(
        builder.build(
            {
                "id": "Combat",
                "regionType": "icon",
                "trigger": {"kind": "conditions", "inCombat": True, "mounted": False},
            }
        ).display
    )
    assert cond["event"] == "Conditions"
    assert cond["use_incombat"] is True and cond["use_mounted"] is False
    assert "use_alive" not in cond


def test_custom_trigger() -> None:
    spec = {
        "id": "Low health flash",
        "regionType": "text",
        "trigger": {
            "kind": "custom",
            "mode": "event",
            "events": "UNIT_HEALTH player",
            "duration": 2,
            "code": "return UnitHealth('player') / UnitHealthMax('player') < 0.3",
            "untriggerCode": "return false",
            "name": "Low!",
        },
    }
    trig = _first_trigger(builder.build(spec).display)
    assert trig["type"] == "custom" and trig["custom_type"] == "event"
    assert trig["custom_hide"] == "timed" and trig["duration"] == 2
    assert trig["customName"] == "Low!"
    assert builder.build(spec).display["triggers"][1]["untrigger"] == {"custom": "return false"}


def test_text_region_and_display_options() -> None:
    spec = {
        "id": "Mana text",
        "regionType": "text",
        "trigger": {"kind": "power", "percent": {"op": ">=", "value": 0}},
        "display": {
            "text": "%p",
            "fontSize": 18,
            "color": [0, 0.5, 1, 1],
            "width": 120,
            "anchor": "BOTTOM",
        },
    }
    display = builder.build(spec).display
    assert display["displayText"] == "%p" and display["fontSize"] == 18
    assert display["color"] == [0, 0.5, 1, 1]
    assert display["fixedWidth"] == 120 and display["automaticWidth"] == "Fixed"
    assert display["anchorPoint"] == "BOTTOM"
    assert display["subRegions"] == []


def test_group_children_and_layouts() -> None:
    spec = {
        "id": "Buffs",
        "regionType": "group",
        "children": [
            {
                "id": "Ice Barrier",
                "regionType": "icon",
                "trigger": {"kind": "buff", "spell": 11426},
            },
            {
                "id": "Ice Block CD",
                "regionType": "icon",
                "trigger": {"kind": "cooldown", "spell": 11958},
            },
        ],
        "display": {"growth": "DOWN", "spacing": 4},
    }
    result = builder.build(spec)
    group = result.display
    assert group["regionType"] == "group"
    assert group["blizzardFlow"] is True and group["blizzardFlowGrowth"] == "DOWN"
    assert group["blizzardFlowSpacing"] == 4 and group["blizzardFlowOrigin"] == "group"
    assert group["borderPixelPerfect"] is True
    assert group["controlledChildren"] == ["Ice Barrier", "Ice Block CD"]
    assert [c["parent"] for c in result.children] == ["Buffs", "Buffs"]
    assert result.displays()[-1] is group
    dynamic = builder.build(
        {**spec, "layout": "dynamic", "display": {"grow": "RIGHT", "space": 10}}
    )
    assert dynamic.display["regionType"] == "dynamicgroup"
    assert dynamic.display["grow"] == "RIGHT" and dynamic.display["space"] == 10
    assert "blizzardFlow" not in dynamic.display


def test_text_elements_replace_defaults_and_keep_order() -> None:
    spec = {
        **ICON_SPEC,
        "text": [{"text": "%s stacks", "fontSize": 20, "dx": 0, "dy": -40}, {"text": "%p"}],
    }
    display = builder.build(spec).display
    types = [s["type"] for s in display["subRegions"]]
    assert types == ["subbackground", "subtext", "subtext", "subglow"]
    first = display["subRegions"][1]
    assert first["text_text"] == "%s stacks" and first["text_fontSize"] == 20
    assert first["anchorYOffset"] == -40 and first["text_anchorYOffset"] == -40
    assert "text_text_format_p_format" not in first
    assert display["subRegions"][2]["text_text_format_p_format"] == "timed"
    glow = display["subRegions"][3]
    assert glow["glow"] is True and glow["glowType"] == "Pixel"


def test_glow_on_aurabar_appends_subglow() -> None:
    spec = {
        "id": "Bar",
        "regionType": "aurabar",
        "trigger": {"kind": "buff", "spell": 774},
        "glow": {"enabled": True, "color": [1, 0, 0, 1]},
        "display": {"orientation": "VERTICAL", "barColor": [0, 1, 0, 1], "icon": True},
    }
    display = builder.build(spec).display
    assert display["subRegions"][-1]["type"] == "subglow"
    assert display["subRegions"][-1]["glowType"] == "Pixel"
    assert display["subRegions"][-1]["glowColor"] == [1, 0, 0, 1]
    assert display["subRegions"][-1]["useGlowColor"] is True
    assert display["orientation"] == "VERTICAL" and display["barColor"] == [0, 1, 0, 1]
    assert display["icon"] is True


def test_load_conditions() -> None:
    spec = {
        **ICON_SPEC,
        "load": {"class": ["mage"], "combat": True, "talent": [11129], "spec": ["MAGE_FROST"]},
    }
    load = builder.build(spec).display["load"]
    assert load["combat"] is True
    assert load["use_forever_spec"] is False
    assert set(load["forever_spec"]["multi"]) == {"MAGE_ARCANE", "MAGE_FIRE", "MAGE_FROST"}
    assert load["use_talent"] is False and load["talent"]["multi"] == {11129: True}
    with pytest.raises(SpecError):
        builder.build({**ICON_SPEC, "load": {"class": ["necromancer"]}})


def test_overrides_must_point_to_existing_fields() -> None:
    spec = {
        **ICON_SPEC,
        "overrides": {
            "width": 99,
            "triggers.1.trigger.unit": "target",
            "subRegions.2.text_fontSize": 8,
        },
    }
    display = builder.build(spec).display
    assert display["width"] == 99
    assert _first_trigger(display)["unit"] == "target"
    assert display["subRegions"][1]["text_fontSize"] == 8
    with pytest.raises(SpecError, match="does not exist"):
        builder.build({**ICON_SPEC, "overrides": {"triggers.2.trigger.unit": "target"}})
    with pytest.raises(SpecError, match="no such field"):
        builder.build({**ICON_SPEC, "overrides": {"widht": 99}})
    with pytest.raises(SpecError, match="no such field under 'subRegions.1'"):
        builder.build({**ICON_SPEC, "overrides": {"subRegions.1.text_fontSize": 8}})


def test_uid_is_deterministic_and_validation_errors_are_listed() -> None:
    assert builder.uid_for("Ice Barrier") == builder.uid_for("Ice Barrier")
    assert builder.uid_for("Ice Barrier") != builder.uid_for("Ice Barrier 2")
    with pytest.raises(SpecError, match="trigger.kind"):
        builder.build({"id": "x", "regionType": "icon", "trigger": {"kind": "nope"}})
    with pytest.raises(SpecError, match="nested groups"):
        builder.build(
            {
                "id": "g",
                "regionType": "group",
                "children": [
                    {
                        "id": "inner",
                        "regionType": "group",
                        "children": [
                            {
                                "id": "leaf",
                                "regionType": "icon",
                                "trigger": {"kind": "buff", "spell": 1},
                            }
                        ],
                    }
                ],
            }
        )


def test_validate_fill_mirrors_addon_validate() -> None:
    data: Table = {"a": 1, "nested": {"x": 1}}
    builder.validate_fill(data, {"a": 2, "nested": {"x": 5, "y": 6}, "list": [1, 2]})
    assert data["a"] == 1
    assert data["nested"] == {"x": 1, "y": 6}
    assert data["list"] == [1, 2]
    builder.validate_fill(data, {"a": "text"})
    assert data["a"] == "text"  # type mismatch takes the default
