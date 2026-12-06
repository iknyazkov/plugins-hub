"""Spec validation: allowed keys and values."""

import pytest

from forever_auras.specs import validate_spec


def test_minimal_valid_specs() -> None:
    assert (
        validate_spec({"id": "a", "regionType": "icon", "trigger": {"kind": "buff", "spell": 1}})
        == []
    )
    assert (
        validate_spec(
            {"id": "b", "regionType": "text", "trigger": {"kind": "conditions", "always": True}}
        )
        == []
    )
    assert (
        validate_spec(
            {
                "id": "c",
                "regionType": "aurabar",
                "trigger": {"kind": "health", "health": {"op": "<", "value": 100}},
            }
        )
        == []
    )
    assert (
        validate_spec(
            {
                "id": "d",
                "regionType": "group",
                "children": [
                    {"id": "d1", "regionType": "icon", "trigger": {"kind": "buff", "spell": 1}}
                ],
            }
        )
        == []
    )


def test_required_fields_and_unknown_keys() -> None:
    errors = validate_spec({"regionType": "icon"})
    assert any("spec.id" in e for e in errors)
    assert any("trigger: required" in e for e in errors)
    errors = validate_spec(
        {
            "id": "a",
            "regionType": "icon",
            "trigger": {"kind": "buff", "spell": 1},
            "colour": [0, 0, 0, 1],
        }
    )
    assert any("unknown keys ['colour']" in e for e in errors)
    errors = validate_spec(
        {"id": "a", "regionType": "button", "trigger": {"kind": "buff", "spell": 1}}
    )
    assert any("regionType" in e for e in errors)


def test_trigger_value_checks() -> None:
    base = {"id": "a", "regionType": "icon"}
    assert validate_spec({**base, "trigger": {"kind": "buff"}}) != []
    assert validate_spec({**base, "trigger": {"kind": "buff", "spell": 0}}) != []
    assert (
        validate_spec({**base, "trigger": {"kind": "buff", "spell": [1, 2], "unit": "nobody"}})
        != []
    )
    assert (
        validate_spec({**base, "trigger": {"kind": "buff", "spell": 1, "showOn": "sometimes"}})
        != []
    )
    assert (
        validate_spec(
            {**base, "trigger": {"kind": "buff", "spell": 1, "stacks": {"op": "~", "value": 1}}}
        )
        != []
    )
    assert validate_spec({**base, "trigger": {"kind": "buff", "spell": 1, "ownOnly": "yes"}}) != []
    assert validate_spec({**base, "trigger": {"kind": "cooldown"}}) != []
    assert validate_spec({**base, "trigger": {"kind": "health"}}) != []
    assert (
        validate_spec(
            {
                **base,
                "trigger": {"kind": "power", "powerType": "mana", "power": {"op": ">", "value": 1}},
            }
        )
        != []
    )
    assert validate_spec({**base, "trigger": {"kind": "conditions"}}) != []
    assert validate_spec({**base, "trigger": {"kind": "conditions", "alive": "true"}}) != []
    assert validate_spec({**base, "trigger": {"kind": "custom", "code": "return true"}}) != []
    assert (
        validate_spec(
            {
                **base,
                "trigger": {
                    "kind": "custom",
                    "events": "X",
                    "code": "return true",
                    "mode": "timer",
                },
            }
        )
        != []
    )
    assert validate_spec({**base, "trigger": {"kind": "buff", "spell": 1, "raw": "x"}}) != []
    assert (
        validate_spec(
            {**base, "trigger": {"kind": "buff", "spell": 1, "raw": {"use_stealable": True}}}
        )
        == []
    )


def test_display_text_glow_load_checks() -> None:
    base = {"id": "a", "regionType": "icon", "trigger": {"kind": "buff", "spell": 1}}
    assert validate_spec({**base, "display": {"anchor": "MIDDLE"}}) != []
    assert validate_spec({**base, "display": {"color": [2, 0, 0, 1]}}) != []
    assert validate_spec({**base, "display": {"alpha": 2}}) != []
    assert validate_spec({**base, "display": {"strata": 12}}) != []
    assert validate_spec({**base, "display": {"cooldown": "yes"}}) != []
    assert validate_spec({**base, "text": [{"fontSize": 12}]}) != []
    assert validate_spec({**base, "text": [{"text": "%p", "color": [0, 0, 0]}]}) != []
    assert validate_spec({**base, "glow": {"type": "Neon"}}) != []
    assert validate_spec({**base, "border": True}) != []
    assert validate_spec({**base, "load": {"talent": [0]}}) != []
    assert validate_spec({**base, "load": {"class": []}}) != []
    assert validate_spec({**base, "load": {"combat": "yes"}}) != []
    assert validate_spec({**base, "overrides": []}) != []
    bar = {"id": "b", "regionType": "aurabar", "trigger": {"kind": "buff", "spell": 1}}
    assert validate_spec({**bar, "display": {"orientation": "DIAGONAL"}}) != []
    group = {"id": "g", "regionType": "group", "children": [base]}
    assert validate_spec({**group, "trigger": {"kind": "buff", "spell": 1}}) != []
    assert validate_spec({**group, "children": []}) != []
    assert validate_spec({**group, "layout": "grid"}) != []
    assert validate_spec({"id": "g", "regionType": "group"}) != []
    assert validate_spec({**base, "children": [base]}) != []
    assert validate_spec({**base, "layout": "flow"}) != []
    assert (
        validate_spec(
            {
                "id": "a",
                "regionType": "icon",
                "trigger": {"kind": "buff", "spell": 1},
                "specVersion": 2,
            }
        )
        != []
    )


@pytest.mark.parametrize("region_type", ["icon", "aurabar", "text"])
def test_every_region_type_accepts_a_buff_trigger(region_type: str) -> None:
    spec = {"id": "a", "regionType": region_type, "trigger": {"kind": "buff", "spell": 1}}
    assert validate_spec(spec) == []
