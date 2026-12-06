"""Registry, config and path resolution."""

from pathlib import Path

import pytest

from forever_auras import builder, registry
from forever_auras.registry import Config, Registry, RegistryError


def test_data_dir_override(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(registry.ENV_HOME, raising=False)
    assert registry.data_dir().name == registry.APP_NAME
    monkeypatch.setenv(registry.ENV_HOME, str(tmp_path))
    assert registry.data_dir() == tmp_path


def test_config_roundtrip_and_game_dir_resolution(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    home, game = tmp_path / "home", tmp_path / "game"
    monkeypatch.setenv(registry.ENV_HOME, str(home))
    monkeypatch.delenv(registry.ENV_GAME_DIR, raising=False)
    monkeypatch.setattr(registry, "DEFAULT_GAME_DIR", tmp_path / "no-default-install")
    (game / "Interface" / "AddOns").mkdir(parents=True)
    (game / "WTF").mkdir()
    assert registry.load_config() is None
    with pytest.raises(RegistryError, match="not found"):
        registry.resolve_game_dir(None)
    assert registry.resolve_game_dir(game) == game
    registry.save_config(Config(game_dir=game))
    assert registry.load_config() is not None and registry.load_config().game_dir == game  # type: ignore[union-attr]
    assert registry.resolve_game_dir(None) == game
    # A configured path that no longer looks like a game falls through to the default.
    registry.save_config(Config(game_dir=tmp_path / "gone"))
    monkeypatch.setenv(registry.ENV_GAME_DIR, str(game))
    assert registry.resolve_game_dir(None) == game


def test_registry_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(registry.ENV_HOME, str(tmp_path))
    reg = registry.load_registry()
    assert reg.entries() == []
    spec = {"id": "Ice Barrier", "regionType": "icon", "trigger": {"kind": "buff", "spell": 11426}}
    result = builder.build(spec)
    rec = registry.record_for(result, spec, "ice-barrier", "abc", None)
    reg.put(rec)
    reg.save()
    again = registry.load_registry()
    assert again.get("Ice Barrier") is not None
    assert again.get("Ice Barrier").file == "ice-barrier"  # type: ignore[union-attr]
    assert again.get("Ice Barrier").spec == spec  # type: ignore[union-attr]
    assert reg.remove("Ice Barrier") is not None and reg.get("Ice Barrier") is None


def test_broken_registry_is_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(registry.ENV_HOME, str(tmp_path))
    tmp_path.joinpath("registry.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(RegistryError, match="not valid JSON"):
        registry.load_registry()
    tmp_path.joinpath("registry.json").write_text('{"auras": []}', encoding="utf-8")
    with pytest.raises(RegistryError, match="unexpected registry layout"):
        registry.load_registry()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Ice Barrier", "ice-barrier"),
        ("Ледяная преграда", "ledyanaya-pregrada"),
        ("Щит  /  Блок!", "shchit-blok"),
        ("!!!", "aura"),
        ("A" * 60, "a" * 60),
    ],
)
def test_slugify(text: str, expected: str) -> None:
    assert registry.slugify(text) == expected


def test_choose_file_stem_avoids_collisions_and_is_stable() -> None:
    reg = Registry(path=Path("x"))
    spec = {"id": "ice barrier", "regionType": "icon", "trigger": {"kind": "buff", "spell": 1}}
    rec = registry.record_for(builder.build(spec), spec, "ice-barrier", "h", None)
    reg.put(rec)
    assert registry.choose_file_stem("Ice Barrier", reg) == "ice-barrier-2"
    assert registry.choose_file_stem("ice barrier", reg, "ice-barrier") == "ice-barrier"
    assert registry.choose_file_stem("Other", reg, "custom-stem") == "custom-stem"
