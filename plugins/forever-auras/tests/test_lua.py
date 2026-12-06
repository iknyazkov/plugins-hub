"""Tests for the Lua literal writer, including a load check under LuaJIT."""

import shutil
from pathlib import Path

import pytest
from conftest import run_luajit

from forever_auras.lua import lua_string, to_lua_literal

needs_luajit = pytest.mark.skipif(shutil.which("luajit") is None, reason="luajit is not on PATH")

# usage: luajit lua_check.lua <literal-file> <expected-file|-> <strings-dir|->
# Loads the literal with loadstring, compares the table with the expected Lua
# expression by deep equality, and writes every string in ``got.strings`` as raw
# bytes to ``<strings-dir>/<index>``.
LUA_CHECK = r"""
local literal_path, expected_path, strings_dir = ...
local function fail(message)
  io.stderr:write("lua_check: " .. tostring(message) .. "\n")
  os.exit(1)
end
local function read(path)
  local file = assert(io.open(path, "rb"))
  local data = file:read("*a")
  file:close()
  return data
end
local function load_literal(path)
  local chunk, err = loadstring("return " .. read(path))
  if not chunk then fail("loadstring failed: " .. tostring(err)) end
  local ok, value = pcall(chunk)
  if not ok then fail("running the literal failed: " .. tostring(value)) end
  return value
end
local function deepeq(a, b, seen)
  local ta, tb = type(a), type(b)
  if ta ~= tb then return false end
  if ta == "number" then return a == b or (a ~= a and b ~= b) end
  if ta ~= "table" then return a == b end
  if a == b then return true end
  seen = seen or {}
  if seen[a] and seen[a][b] then return true end
  seen[a] = seen[a] or {}
  seen[a][b] = true
  local count = 0
  for k, v in pairs(a) do
    if not deepeq(v, b[k], seen) then return false end
    count = count + 1
  end
  for _ in pairs(b) do count = count - 1 end
  return count == 0
end
local got = load_literal(literal_path)
if expected_path ~= "-" and not deepeq(got, load_literal(expected_path)) then
  fail("the literal differs from the expected value")
end
if strings_dir ~= "-" then
  for i, s in ipairs(got.strings) do
    local file = assert(io.open(strings_dir .. "/" .. i, "wb"))
    file:write(s)
    file:close()
  end
end
print("OK")
"""


def lua_check(
    tmp_path: Path, literal: str, expected_lua: str | None, strings_dir: Path | None
) -> None:
    script = tmp_path / "lua_check.lua"
    script.write_text(LUA_CHECK, encoding="utf-8")
    literal_file = tmp_path / "literal.lua"
    literal_file.write_text(literal, encoding="utf-8", newline="")
    expected_arg = "-"
    if expected_lua is not None:
        expected_file = tmp_path / "expected.lua"
        expected_file.write_text(expected_lua, encoding="utf-8", newline="")
        expected_arg = str(expected_file)
    result = run_luajit([str(script), str(literal_file), expected_arg, str(strings_dir or "-")])
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "OK"


AURA: dict[str, object] = {
    "id": "abc123defg",
    "regionType": "aurabar",
    "width": 64,
    "alpha": 0.5,
    "tiny": 1e-05,
    "color": [1, 0.5, 0.25, 1],
    "cooldown": True,
    "triggers": {
        "1": {"trigger": {"type": "aura2", "spellId": 12345}, "untrigger": {"type": "aura2"}},
        "2": {"trigger": {"type": "status", "event": "HEALTH"}},
        "activeTriggerMode": 1,
        "disjunctive": True,
    },
    "subRegions": [
        {"type": "subbackground", "color": [1, 0.5, 0.25, 1]},
        {"type": "subforeground", "offset": 2},
    ],
    "information": {},
    "sort": {2: "second", 1: "first", "hybrid": True},  # int keys: a mixed Lua table
    'key with "quotes"': "line1\nline2\ttab",
    "path": "C:\\dir\\file",
}

EXPECTED_AURA_LUA = r"""
{
  id = "abc123defg", regionType = "aurabar", width = 64, alpha = 0.5, tiny = 1e-05,
  color = {1, 0.5, 0.25, 1},
  cooldown = true,
  -- string keys "1"/"2" stay strings; only int keys become array entries
  triggers = {
    ["1"] = {trigger = {type = "aura2", spellId = 12345}, untrigger = {type = "aura2"}},
    ["2"] = {trigger = {type = "status", event = "HEALTH"}},
    activeTriggerMode = 1,
    disjunctive = true,
  },
  subRegions = {
    {type = "subbackground", color = {1, 0.5, 0.25, 1}},
    {type = "subforeground", offset = 2},
  },
  information = {},
  sort = {[1] = "first", [2] = "second", hybrid = true},
  ["key with \"quotes\""] = "line1\nline2\ttab",
  path = "C:\\dir\\file",
}
"""

STRINGS = [
    "",
    "plain",
    'a"b',
    "a\\b",
    "a\nb\r\tc",
    "a\x00b\x01",
    "\x7f",
    "\x0123",  # a decimal escape followed by digits
    "é",
    "你好 🙂",
    "quote'and\"backslash\\",
    "\udcff\udcc3",  # the invalid UTF-8 bytes FF C3, via surrogateescape
]


# --------------------------------------------------------------------------- text level
def test_scalars() -> None:
    assert to_lua_literal(64) == "64"
    assert to_lua_literal(64.0) == "64.0"
    assert to_lua_literal(0.5) == "0.5"
    assert to_lua_literal(1e-05) == "1e-05"
    assert to_lua_literal(1e16) == "1e+16"
    assert to_lua_literal(-3) == "-3"
    assert to_lua_literal(0) == "0"
    assert to_lua_literal(True) == "true"
    assert to_lua_literal(False) == "false"
    assert to_lua_literal("x") == '"x"'
    assert to_lua_literal([]) == "{}"
    assert to_lua_literal({}) == "{}"


def test_every_entry_has_an_explicit_key() -> None:
    assert to_lua_literal({"a": 1, "b": [10, 20]}) == '{["a"] = 1, ["b"] = {[1] = 10, [2] = 20,},}'
    assert to_lua_literal({1: "one", "x": 2}) == '{[1] = "one", ["x"] = 2,}'
    assert to_lua_literal([[1], {"a": {}}]) == '{[1] = {[1] = 1,}, [2] = {["a"] = {},},}'


def test_indent_gives_one_entry_per_line() -> None:
    assert to_lua_literal({"a": 1, "b": {"c": []}}, indent=2) == (
        '{\n  ["a"] = 1,\n  ["b"] = {\n    ["c"] = {},\n  },\n}'
    )
    assert to_lua_literal([1, 2], indent=4) == "{\n    [1] = 1,\n    [2] = 2,\n}"
    with pytest.raises(ValueError):
        to_lua_literal({}, indent=-1)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", '""'),
        ("plain", '"plain"'),
        ('a"b', '"a\\"b"'),
        ("a\\b", '"a\\\\b"'),
        ("a\nb", '"a\\nb"'),
        ("a\rb", '"a\\rb"'),
        ("a\tb", '"a\\tb"'),
        ("a\x00b\x01", '"a\\000b\\001"'),
        ("\x7f", '"\\127"'),
        ("\x012", '"\\0012"'),  # always three digits, so a following digit stays literal
        ("é", '"\\195\\169"'),
        ("你好", '"\\228\\189\\160\\229\\165\\189"'),
        ("'", '"\'"'),
        ("%s %d |cFF00FF00color|r", '"%s %d |cFF00FF00color|r"'),
    ],
)
def test_lua_string_escaping(text: str, expected: str) -> None:
    assert lua_string(text) == expected
    assert to_lua_literal(text) == expected


@pytest.mark.parametrize(
    "value",
    [
        None,
        {"a": None},
        [None],
        {"a": [1, {"b": None}]},
    ],
)
def test_none_is_rejected_everywhere(value: object) -> None:
    with pytest.raises(ValueError, match="None"):
        to_lua_literal(value)


@pytest.mark.parametrize(
    "value",
    [
        {True: 1},
        {False: 1},
        {0: "zero"},
        {-1: "minus"},
        {1.0: "float"},
        {None: 1},
        {b"k": 1},
        {(1, 2): 1},
        {1: "ok", "a": {2: "ok", True: "bad"}},
    ],
)
def test_unsupported_keys_are_rejected(value: object) -> None:
    with pytest.raises(ValueError, match="key"):
        to_lua_literal(value)


def test_non_finite_numbers_are_rejected() -> None:
    for number in (float("inf"), float("-inf"), float("nan")):
        with pytest.raises(ValueError, match="literal"):
            to_lua_literal({"x": number})


@pytest.mark.parametrize("value", [b"bytes", (1, 2), {"a": object()}, [1j], {1: {2: [set()]}}])
def test_unsupported_values_are_rejected(value: object) -> None:
    with pytest.raises(ValueError, match="cannot be written to Lua"):
        to_lua_literal(value)


def test_unpaired_surrogates_are_rejected() -> None:
    with pytest.raises(ValueError, match="surrogate"):
        lua_string("\ud800")
    with pytest.raises(ValueError, match="surrogate"):
        to_lua_literal(["\udfff"])


def test_cyclic_data_is_rejected() -> None:
    loop: dict[str, object] = {}
    loop["self"] = loop
    with pytest.raises(ValueError, match="cyclic"):
        to_lua_literal(loop)
    shared: list[object] = []
    tree: dict[str, object] = {"a": shared, "b": shared}
    shared.append(tree)
    with pytest.raises(ValueError, match="cyclic"):
        to_lua_literal(tree)


def test_output_is_deterministic() -> None:
    first = {"b": 1, "a": 2, 10: "x", 2: "y", "B": 3, "á": 4}
    second = {"á": 4, "B": 3, 2: "y", 10: "x", "a": 2, "b": 1}
    literal = to_lua_literal(first)
    assert literal == to_lua_literal(first)
    assert literal == to_lua_literal(second)
    # ints ascending first, then strings by code point; keys are escaped like strings
    assert literal == (
        '{[2] = "y", [10] = "x", ["B"] = 3, ["a"] = 2, ["b"] = 1, ["\\195\\161"] = 4,}'
    )
    assert to_lua_literal(first, indent=2) == to_lua_literal(second, indent=2)


# --------------------------------------------------------------------------- under LuaJIT
@needs_luajit
@pytest.mark.parametrize("indent", [0, 2, 4])
def test_luajit_loads_the_sample_aura(tmp_path: Path, indent: int) -> None:
    lua_check(tmp_path, to_lua_literal(AURA, indent=indent), EXPECTED_AURA_LUA, None)


@needs_luajit
@pytest.mark.parametrize(
    ("value", "expected_lua"),
    [
        (7, "7"),
        (64.0, "64.0"),
        (1e-05, "1e-05"),
        (1e16, "1e+16"),
        (-2.5, "-2.5"),
        (True, "true"),
        (False, "false"),
        ("x", '"x"'),
        ([], "{}"),
        ({}, "{}"),
        ([1, 2], "{1, 2}"),
        ({"a": [1]}, "{a = {1}}"),
        ({2: "b", 1: "a"}, "{[1] = 'a', [2] = 'b'}"),
        ({"n": 123456789012345678901234567890}, "{n = 1.2345678901234568e+29}"),
    ],
)
def test_luajit_value_round_trip(tmp_path: Path, value: object, expected_lua: str) -> None:
    lua_check(tmp_path, to_lua_literal(value), expected_lua, None)


@needs_luajit
def test_luajit_gets_the_exact_string_bytes(tmp_path: Path) -> None:
    strings_dir = tmp_path / "strings"
    strings_dir.mkdir()
    lua_check(tmp_path, to_lua_literal({"strings": STRINGS}), None, strings_dir)
    for index, text in enumerate(STRINGS, 1):
        assert (strings_dir / str(index)).read_bytes() == text.encode("utf-8", "surrogateescape")


@needs_luajit
def test_luajit_sees_no_difference_between_int_and_integral_float_literals(tmp_path: Path) -> None:
    # Lua has one number type; the textual distinction only matters to readers of the file.
    lua_check(tmp_path, to_lua_literal({"a": 64, "b": 64.0}), "{a = 64.0, b = 64}", None)
