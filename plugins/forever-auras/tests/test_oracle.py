"""Oracle test: the addon's own Lua decoder must accept strings re-encoded in Python.

For every fixture the addon's ``LibDeflate`` / ``LibSerialize`` (the files installed
with the game, run under LuaJIT) decode the original string and the string that
Python re-encoded from its own decode; both must give byte-identical canonical dumps
(see ``oracle.lua``). Skipped when ``luajit`` or the addon directory is unavailable.
"""

import shutil
from pathlib import Path

import pytest
from conftest import ORACLE_LUA, addon_dir, fixture_files, luajit, read_fixture, run_luajit

from forever_auras.codec import decode_import, encode_import, from_jsonable, to_jsonable

pytestmark = pytest.mark.skipif(
    luajit() is None or addon_dir() is None,
    reason="needs luajit on PATH and the ForeverAuras addon (set FOREVER_GAME_DIR)",
)


def fixture_id(path: Path) -> str:
    return path.name


def oracle_dump(path: Path) -> str:
    result = run_luajit([str(ORACLE_LUA), str(addon_dir()), str(path)])
    assert result.returncode == 0, result.stderr
    assert result.stdout.endswith("\n")
    assert result.stdout.count("\n") == 1  # the dump is a single line
    return result.stdout


@pytest.mark.parametrize("via_json", [False, True], ids=["direct", "via-json"])
@pytest.mark.parametrize("use_cache", [True, False], ids=["cache", "nocache"])
@pytest.mark.parametrize("path", fixture_files(), ids=fixture_id)
def test_lua_decoder_gets_the_same_data_from_the_reencoded_string(
    path: Path, tmp_path: Path, use_cache: bool, via_json: bool
) -> None:
    original = oracle_dump(path)
    assert original.startswith("t1{")
    data: object = decode_import(read_fixture(path))
    if via_json:
        # The fixtures hold no canonical-decimal string keys (see the README in
        # tests/fixtures), so the JSON form is exact for all of them.
        data = from_jsonable(to_jsonable(data))
    reencoded = tmp_path / "reencoded.txt"
    reencoded.write_text(encode_import(data, use_cache=use_cache), encoding="ascii", newline="")
    assert oracle_dump(reencoded) == original


@pytest.mark.parametrize("path", fixture_files(), ids=fixture_id)
def test_jsonable_has_the_shape_of_the_envelope(path: Path) -> None:
    envelope = to_jsonable(decode_import(read_fixture(path)))
    assert isinstance(envelope, dict)
    assert set(envelope) <= {"m", "d", "v", "s", "c", "wagoID"}
    assert envelope["m"] == "d"
    assert envelope["v"] in (1421, 2000)
    assert isinstance(envelope["s"], str)
    aura = envelope["d"]
    assert isinstance(aura, dict)
    assert isinstance(aura["id"], str)
    assert isinstance(aura["regionType"], str)
    assert isinstance(aura["uid"], str)
    if "c" in envelope:
        assert isinstance(envelope["c"], list)


def test_oracle_reports_failures_with_a_nonzero_exit_code(tmp_path: Path) -> None:
    broken = tmp_path / "broken.txt"
    broken.write_text("!WA:2!not-a-valid-string~", encoding="ascii", newline="")
    result = run_luajit([str(ORACLE_LUA), str(addon_dir()), str(broken)])
    assert result.returncode != 0
    assert result.stderr.startswith("oracle: ")
    missing = tmp_path / "missing-dir"
    result = run_luajit([str(ORACLE_LUA), str(missing), str(broken)])
    assert result.returncode != 0
    assert "addon file not found" in result.stderr
    assert shutil.which("luajit") is not None  # reached only when the oracle runs
