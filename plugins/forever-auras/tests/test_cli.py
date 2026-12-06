"""End-to-end CLI runs against a fake game directory."""

import json
from pathlib import Path
from typing import Any

import pytest

from forever_auras import cli, registry

SPEC = {
    "specVersion": 1,
    "id": "Ice Barrier",
    "regionType": "icon",
    "trigger": {"kind": "buff", "spell": 11426, "gained": True},
    "display": {"y": -120},
    "glow": {"enabled": True},
}


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    home = tmp_path / "state"
    monkeypatch.setenv(registry.ENV_HOME, str(home))
    monkeypatch.delenv(registry.ENV_GAME_DIR, raising=False)
    game = tmp_path / "game"
    (game / "Interface" / "AddOns" / "ForeverAuras").mkdir(parents=True)
    (game / "WTF").mkdir()
    return {"home": home, "game": game, "spec": tmp_path / "spec.json"}


def _run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, Any, str]:
    code = cli.main(list(argv))
    out = capsys.readouterr()
    try:
        payload: Any = json.loads(out.out) if out.out.strip() else None
    except json.JSONDecodeError:
        payload = out.out.strip()  # --raw output
    return code, payload, out.err


def test_full_flow(env: dict[str, Path], capsys: pytest.CaptureFixture[str]) -> None:
    game = env["game"]
    env["spec"].write_text(json.dumps(SPEC), encoding="utf-8")
    addon = game / "Interface" / "AddOns" / "FABridge"

    # build before setup is refused with a hint
    code, payload, err = _run(capsys, "build", "--game-dir", str(game), str(env["spec"]))
    assert code == 1 and "setup" in json.loads(err)["error"]

    code, payload, _ = _run(capsys, "setup", "--game-dir", str(game))
    assert code == 0 and payload["changed"] is True
    assert registry.load_config() is not None

    code, payload, _ = _run(capsys, "build", str(env["spec"]))
    assert code == 0
    assert payload["id"] == "Ice Barrier" and payload["changed"] is True
    assert payload["next"] == "/reload"
    data_file = addon / "Auras" / "ice-barrier.lua"
    assert data_file.is_file()
    assert "Auras\\ice-barrier.lua" in (addon / "FABridge.toc").read_text(encoding="utf-8")

    # rebuilding the same spec changes nothing; a change is detected
    code, payload, _ = _run(capsys, "build", str(env["spec"]))
    assert code == 0 and payload["changed"] is False and payload["replaced"] is True
    spec = {**SPEC, "display": {"y": -200}}
    env["spec"].write_text(json.dumps(spec), encoding="utf-8")
    code, payload, _ = _run(capsys, "build", str(env["spec"]))
    assert payload["changed"] is True

    code, payload, _ = _run(capsys, "list")
    assert code == 0 and [a["id"] for a in payload] == ["Ice Barrier"]

    code, exported, _ = _run(capsys, "export", "Ice Barrier")
    assert code == 0 and exported["string"].startswith("!WA:2!")

    code, decoded, _ = _run(capsys, "decode", exported["string"])
    assert code == 0 and decoded["m"] == "d" and decoded["v"] == 1421
    assert decoded["d"]["id"] == "Ice Barrier" and decoded["d"]["yOffset"] == -200
    assert decoded["d"]["triggers"]["1"]["trigger"]["secretGained"] is True

    code, payload, _ = _run(capsys, "show", "Ice Barrier")
    assert code == 0 and payload["spec"]["display"] == {"y": -200}

    code, payload, _ = _run(capsys, "status")
    assert code == 0 and payload["bridge_installed"] is True and payload["auras"] == ["Ice Barrier"]

    code, payload, _ = _run(capsys, "delete", "Ice Barrier")
    assert code == 0 and not data_file.exists()
    assert "ice-barrier" not in (addon / "FABridge.toc").read_text(encoding="utf-8")
    code, _, err = _run(capsys, "export", "Ice Barrier")
    assert code == 1 and "unknown aura id" in json.loads(err)["error"]


def _decode(capsys: pytest.CaptureFixture[str], text: object) -> Any:
    code, payload, _ = _run(capsys, "decode", str(text))
    assert code == 0
    return payload


def test_encode_decode_round_trip(env: dict[str, Path], capsys: pytest.CaptureFixture[str]) -> None:
    env["spec"].write_text(json.dumps(SPEC), encoding="utf-8")
    _run(capsys, "setup", "--game-dir", str(env["game"]))
    _run(capsys, "build", str(env["spec"]))
    code, exported, _ = _run(capsys, "export", "Ice Barrier", "--prefix", "!FA:2!")
    assert code == 0 and exported["prefix"] == "!FA:2!"
    decoded = _decode(capsys, exported["string"])
    assert decoded["d"]["id"] == "Ice Barrier"
    envelope_path = env["home"] / "aura.json"
    envelope_path.write_text(json.dumps(decoded), encoding="utf-8")
    code, again, _ = _run(capsys, "encode", str(envelope_path), "--raw")
    assert code == 0 and again.startswith("!WA:2!")
    assert _decode(capsys, again) == decoded


def test_invalid_spec_and_missing_files(
    env: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    _run(capsys, "setup", "--game-dir", str(env["game"]))
    env["spec"].write_text(
        json.dumps({"id": "x", "regionType": "icon", "trigger": {"kind": "buff"}}), encoding="utf-8"
    )
    code, _, err = _run(capsys, "build", str(env["spec"]))
    assert code == 1 and "trigger.spell" in json.loads(err)["error"]
    code, _, err = _run(capsys, "build", str(env["home"] / "missing.json"))
    assert code == 1
    env["spec"].write_text("{not json", encoding="utf-8")
    code, _, err = _run(capsys, "build", str(env["spec"]))
    assert code == 1 and "invalid JSON" in json.loads(err)["error"]


def test_schema_and_version(capsys: pytest.CaptureFixture[str]) -> None:
    code, payload, _ = _run(capsys, "schema")
    assert code == 0 and payload["trigger_kinds"][0] == "buff"
    with pytest.raises(SystemExit) as exc:
        cli.main(["--version"])
    assert exc.value.code == 0
