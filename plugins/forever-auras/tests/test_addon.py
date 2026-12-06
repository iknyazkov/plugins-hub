"""FABridge game addon: install, .toc rendering and aura data files."""

import shutil
import subprocess
from pathlib import Path

import pytest

from forever_auras import addon, builder
from forever_auras.registry import Registry

SPEC = {
    "id": "Ice Barrier",
    "regionType": "icon",
    "trigger": {"kind": "buff", "spell": 11426},
    "glow": {"enabled": True},
}


def _fake_game(tmp_path: Path) -> Path:
    game = tmp_path / "World of Warcraft" / "_forever_"
    (game / "Interface" / "AddOns" / "ForeverAuras").mkdir(parents=True)
    (game / "WTF").mkdir()
    return game


def test_install_copies_core_and_writes_toc(tmp_path: Path) -> None:
    game = _fake_game(tmp_path)
    assert not addon.is_installed(game)
    result = addon.install(game, Registry(path=tmp_path / "registry.json"))
    target = game / "Interface" / "AddOns" / "FABridge"
    assert result.changed and result.core_updated and result.toc_written
    assert (target / "Core.lua").read_text(encoding="utf-8") == (
        addon.template_dir() / "Core.lua"
    ).read_text(encoding="utf-8")
    toc = (target / "FABridge.toc").read_text(encoding="utf-8")
    assert toc.startswith("## Interface: 16001\n")
    assert "## Dependencies: ForeverAuras" in toc and "## SavedVariables: FABridgeSaved" in toc
    assert toc.rstrip().endswith("Core.lua")
    assert (target / "Auras").is_dir()
    assert addon.is_installed(game)
    again = addon.install(game, Registry(path=tmp_path / "registry.json"))
    assert not again.changed


def test_toc_lists_aura_files_sorted() -> None:
    toc = addon.render_toc(["b-aura", "a-aura"])
    lines = toc.strip().splitlines()
    assert lines[-3:] == ["Core.lua", "Auras\\a-aura.lua", "Auras\\b-aura.lua"]


def test_data_file_is_valid_lua_and_hash_is_stable(tmp_path: Path) -> None:
    game = _fake_game(tmp_path)
    result = builder.build(SPEC)
    digest = addon.content_hash(result)
    assert digest == addon.content_hash(builder.build(SPEC))
    assert len(digest) == 16
    path = addon.write_aura(game, "ice-barrier", result, digest)
    text = path.read_text(encoding="utf-8")
    assert text.startswith(addon.DATA_FILE_HEADER)
    assert 'FABridgeData["Ice Barrier"] = {' in text
    if shutil.which("luajit"):
        script = (
            "FABridgeData = {} local f = assert(loadfile(arg[0])) f() "
            'local e = FABridgeData["Ice Barrier"] '
            "print(e.hash, e.display.id, e.display.triggers[1].trigger.type, e.display.xOffset, "
            "#e.children, e.display.subRegions[2].text_text)"
        )
        out = subprocess.run(
            ["luajit", "-e", script, str(path)], capture_output=True, text=True, check=True
        )
        assert out.stdout.split() == [digest, "Ice", "Barrier", "secretAura", "0", "0", "%p"]
    addon.remove_aura(game, "ice-barrier")
    assert addon.list_installed_auras(game) == []
    assert addon.remove_aura(game, "ice-barrier") is False


def test_group_data_file_keeps_children(tmp_path: Path) -> None:
    game = _fake_game(tmp_path)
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
    }
    result = builder.build(spec)
    text = addon.render_data_file(result, addon.content_hash(result))
    assert '["children"] = {[1] = {' in text and '["parent"] = "Buffs"' in text
    assert '["controlledChildren"] = {[1] = "Ice Barrier"' in text
    if shutil.which("luajit"):
        script = (
            "FABridgeData = {} local f = assert(loadfile(arg[0])) f() "
            "local e = FABridgeData['Buffs'] "
            "print(string.format('%d|%s|%s', #e.children, e.children[2].id, "
            "e.display.controlledChildren[1]))"
        )
        out = subprocess.run(
            ["luajit", "-e", script, str(addon.write_aura(game, "buffs", result, "h"))],
            capture_output=True,
            text=True,
            check=True,
        )
        assert out.stdout.strip() == "2|Ice Block CD|Ice Barrier"


def test_install_outside_an_addons_dir_is_reported(tmp_path: Path) -> None:
    with pytest.raises(addon.AddonError):
        addon.install(tmp_path / "nowhere", registry=None)  # type: ignore[arg-type]
