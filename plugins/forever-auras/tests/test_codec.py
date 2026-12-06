"""Tests for the import-string codec: fixtures, LibSerialize stream, print codec, envelope."""

import json
import struct
import zlib
from pathlib import Path

import pytest
from conftest import fixture_files, read_fixture

from forever_auras.codec import (
    BKey,
    CodecError,
    LTable,
    decode_import,
    decode_print,
    deserialize,
    encode_import,
    encode_print,
    from_jsonable,
    serialize,
    to_jsonable,
)

HEADER = b"\x01"  # LibSerialize v1 stream header
FIXTURES = fixture_files()


def fixture_id(path: Path) -> str:
    return path.name


def double(x: float) -> bytes:
    return struct.pack(">d", x)


def raw_deflate(data: bytes) -> bytes:
    compressor = zlib.compressobj(9, zlib.DEFLATED, -15)
    return compressor.compress(data) + compressor.flush()


def import_string(stream: bytes, prefix: str = "!WA:2!") -> str:
    """Wrap a raw LibSerialize stream into an import string the way TableToString does."""
    return prefix + encode_print(raw_deflate(stream))


def roundtrip(value: object, use_cache: bool = True) -> object:
    results = deserialize(serialize(value, use_cache=use_cache))
    assert len(results) == 1
    return results[0]


def plain(value: object) -> object:
    """LTable trees as plain dicts (no key rules), for == comparisons."""
    if isinstance(value, LTable):
        return {plain(k): plain(v) for k, v in value.h.items()}
    if isinstance(value, list):
        return [plain(v) for v in value]
    return value


def first(stream: bytes) -> object:
    """The first value of a serialized stream, as plain data."""
    return plain(deserialize(stream)[0])


def mixed_table(array_count: int, map_count: int) -> LTable:
    """A table with the array part ``1..array_count`` plus ``map_count`` string keys."""
    table = LTable()
    for i in range(1, array_count + 1):
        table.h[i] = i
    for i in range(1, map_count + 1):
        table.h[f"k{i}"] = i
    return table


def string_map(count: int) -> LTable:
    table = LTable()
    for i in range(1, count + 1):
        table.h[f"k{i}"] = i
    return table


def triggers() -> LTable:
    """``triggers = { {...}, {...}, activeTriggerMode = 1 }``: a mixed Lua table."""
    table = LTable()
    table.h[1] = LTable({"trigger": LTable({"type": "aura2", "spellId": 12345})})
    table.h[2] = LTable({"trigger": LTable({"type": "status"})})
    table.h["activeTriggerMode"] = 1
    return table


def json_envelope(path: Path) -> dict[str, object]:
    value = to_jsonable(decode_import(read_fixture(path)))
    assert isinstance(value, dict)
    return value


def fixture_by_name(name: str) -> Path:
    return next(path for path in FIXTURES if path.name == name)


# --------------------------------------------------------------------------- public fixtures
def test_fixture_set_is_varied_and_small() -> None:
    assert len(FIXTURES) >= 12
    assert sum(path.stat().st_size for path in FIXTURES) <= 600_000
    assert {read_fixture(path).split(":", 1)[0] for path in FIXTURES} == {"!WA", "!FA"}
    assert {json_envelope(path)["v"] for path in FIXTURES} == {1421, 2000}


@pytest.mark.parametrize("path", FIXTURES, ids=fixture_id)
def test_fixture_file_holds_exactly_one_bare_string(path: Path) -> None:
    text = path.read_bytes().decode("ascii")
    assert text.startswith(("!WA:", "!FA:"))
    assert "\n" not in text and "\r" not in text and " " not in text


@pytest.mark.parametrize("path", FIXTURES, ids=fixture_id)
def test_fixture_round_trip(path: Path) -> None:
    text = read_fixture(path)
    envelope = decode_import(text)
    assert isinstance(envelope, LTable)
    first = to_jsonable(envelope)
    reencoded = encode_import(from_jsonable(first))
    assert reencoded.startswith("!WA:2!")
    second = to_jsonable(decode_import(reencoded))
    assert first == second
    # JSON text is stricter than ==: 64 and 64.0 would not compare equal here
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)
    # envelope sanity
    assert isinstance(first, dict)
    assert first["m"] == "d"
    assert first["v"] in (1421, 2000)
    assert isinstance(first["s"], str)
    aura = first["d"]
    assert isinstance(aura, dict)
    assert isinstance(aura["regionType"], str)


def test_fixture_round_trip_without_string_cache() -> None:
    path = fixture_by_name("fa-research-test-icon.txt")
    envelope = decode_import(read_fixture(path))
    reencoded = encode_import(envelope, use_cache=False)
    assert to_jsonable(decode_import(reencoded)) == to_jsonable(envelope)


def test_real_aura_triggers_are_a_mixed_table() -> None:
    aura = json_envelope(fixture_by_name("qwbJeq41k-icon.txt"))["d"]
    assert isinstance(aura, dict)
    table_triggers = aura["triggers"]
    assert isinstance(table_triggers, dict)  # a list would mean a pure array
    assert "1" in table_triggers and "activeTriggerMode" in table_triggers
    assert isinstance(table_triggers["1"], dict)


def test_fixture_with_non_ascii_id_round_trips_as_utf8() -> None:
    aura = json_envelope(fixture_by_name("waFCRHi4J-group.txt"))["d"]
    assert isinstance(aura, dict)
    assert aura["id"] == "战斗怒吼提醒 - Forever - B站八厉害"


# --------------------------------------------------------------------------- LTable / BKey
def test_ltable_equality_and_hash_are_identity_based() -> None:
    first = LTable({"a": 1})
    second = LTable({"a": 1})
    assert first != second
    assert first == first
    assert len({first, second, first}) == 2
    assert hash(first) == hash(first)


def test_ltable_accessors_wrap_boolean_keys() -> None:
    table = LTable({1: "one"})
    table[True] = "yes"
    table[False] = "no"
    assert set(table.h) == {1, BKey(True), BKey(False)}
    assert table[True] == "yes"
    assert table[1] == "one"
    assert True in table
    assert 2 not in table
    assert table.get(2) is None
    assert table.get(1) == "one"
    table[1] = None  # t[1] = nil removes the key
    assert 1 not in table
    del table[True]
    assert set(table.h) == {BKey(False)}
    assert bool(LTable())  # only nil and false are falsy in Lua
    assert len(table) == 1
    assert repr(LTable({"a": LTable()})) == "LTable({'a': LTable(0 keys)})"
    cyclic = LTable({"name": "self"})
    cyclic.h["self"] = cyclic
    assert repr(cyclic) == "LTable({'name': 'self', 'self': LTable(2 keys)})"


def test_bkey() -> None:
    assert BKey(True) == BKey(True)
    assert BKey(True) != BKey(False)
    assert BKey(True) != 1
    assert True not in {BKey(True), BKey(False)}
    assert hash(BKey(True)) != hash(True)
    assert repr(BKey(False)) == "BKey(False)"
    with pytest.raises(TypeError):
        BKey(1)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- numbers
@pytest.mark.parametrize(
    ("value", "token"),
    [
        (0, b"\x01"),  # 7-bit unsigned
        (1, b"\x03"),
        (127, b"\xff"),
        (128, b"\x04\x08"),  # 12-bit signed, low byte first
        (255, b"\xf4\x0f"),
        (4095, b"\xf4\xff"),
        (-1, b"\x1c\x00"),
        (-128, b"\x0c\x08"),
        (-4095, b"\xfc\xff"),
        (4096, b"\x08\x10\x00"),  # NUM_16_POS
        (65535, b"\x08\xff\xff"),
        (-4096, b"\x10\x10\x00"),  # NUM_16_NEG
        (-65536, b"\x20\x01\x00\x00"),  # NUM_24_NEG
        (70000, b"\x18\x01\x11\x70"),  # NUM_24_POS
        (-70000, b"\x20\x01\x11\x70"),
        (2**24, b"\x28\x01\x00\x00\x00"),  # NUM_32_POS
        (2**32 - 1, b"\x28\xff\xff\xff\xff"),
        (-(2**32), b"\x40\x00\x00\x01\x00\x00\x00\x00"),  # NUM_64_NEG: 7 bytes
        (2**53 - 1, b"\x38\x1f\xff\xff\xff\xff\xff\xff"),  # NUM_64_POS: 7 bytes
    ],
)
def test_integer_tokens(value: int, token: bytes) -> None:
    assert serialize(value) == HEADER + token
    assert deserialize(HEADER + token) == [value]


@pytest.mark.parametrize(
    ("value", "token"),
    [
        (256, b"\x08\x01\x00"),  # NUM_16_POS
        (-256, b"\x10\x01\x00"),  # NUM_16_NEG
        (65536, b"\x18\x01\x00\x00"),  # NUM_24_POS
        (-65536, b"\x20\x01\x00\x00"),
        (2**24, b"\x28\x01\x00\x00\x00"),  # NUM_32_POS
        (-(2**24), b"\x30\x01\x00\x00\x00"),
        (2**48, b"\x38" + b"\01" + b"\x00" * 6),  # NUM_64_POS
        (-(2**48), b"\x40\x01" + b"\x00" * 6),  # NUM_64_NEG
        (2**56 - 1, b"\x38" + b"\xff" * 7),  # the largest value the 7-byte form holds
        (2**32, b"\x38\x00\x00\x01\x00\x00\x00\x00"),  # 4 bytes are not enough for 2**32
    ],
)
def test_typed_integer_tokens_decode(value: int, token: bytes) -> None:
    assert deserialize(HEADER + token) == [value]
    if 4096 <= abs(value) < 2**53:  # smaller: embedded forms; larger: sent as doubles
        assert serialize(value) == HEADER + token


@pytest.mark.parametrize(
    ("value", "token"),
    [
        (0.5, b"\x50\x030.5"),  # FLOATSTR: "%.14g" is shorter than 7 chars and exact
        (-0.5, b"\x58\x030.5"),
        (0.1, b"\x50\x030.1"),
        (99.5, b"\x50\x0499.5"),
        (1e-7, b"\x50\x051e-07"),
        (-1e-7, b"\x58\x051e-07"),
        (123.456, b"\x48" + double(123.456)),  # otherwise an 8-byte double
        (1 / 3, b"\x48" + double(1 / 3)),
        (64.0, b"\x81"),  # integral floats take the integer path, like Lua
    ],
)
def test_float_tokens(value: float, token: bytes) -> None:
    assert serialize(value) == HEADER + token
    assert deserialize(HEADER + token) == [value]
    assert roundtrip(value) == value


def test_numbers_beyond_double_precision_are_sent_as_doubles() -> None:
    # Lua numbers are doubles: an int beyond 2**53 cannot be held exactly, so the
    # double Lua would have is sent instead (the Lua writer would emit garbage).
    assert serialize(2**53) == HEADER + b"\x48" + double(2.0**53)
    assert serialize(-(2**53)) == HEADER + b"\x48" + double(-(2.0**53))
    assert serialize(10**16) == HEADER + b"\x50\x05" + b"1e+16"  # a short exact FLOATSTR
    assert deserialize(serialize(2**53)) == [2**53]
    assert deserialize(serialize(-(2**53) - 2)) == [-(2**53) - 2]  # still exactly representable
    assert deserialize(serialize(2**53 + 1)) == [2**53]  # rounds to the nearest double
    assert isinstance(deserialize(serialize(10**16))[0], int)


def test_nan_infinity_and_negative_zero() -> None:
    nan = deserialize(HEADER + b"\x48" + double(float("nan")))[0]
    assert isinstance(nan, float) and nan != nan
    assert serialize(float("inf")) == HEADER + b"\x48\x7f\xf0" + b"\x00" * 6
    assert serialize(float("-inf")) == HEADER + b"\x48\xff\xf0" + b"\x00" * 6
    assert deserialize(HEADER + b"\x48\x7f\xf0" + b"\x00" * 6) == [float("inf")]
    assert serialize(-0.0) == HEADER + b"\x01"  # -0.0 is the integer 0 in Lua
    with pytest.raises(TypeError):
        serialize(1j)


def test_bool_and_nil_tokens() -> None:
    assert serialize(True) == HEADER + b"\x60"
    assert serialize(False) == HEADER + b"\x68"
    assert serialize(None) == HEADER + b"\x00"
    assert deserialize(HEADER + b"\x60\x68\x00") == [True, False, None]


def test_crafted_float_tokens_decode() -> None:
    restored = deserialize(HEADER + b"\x48" + double(64.0))
    assert restored == [64] and type(restored[0]) is int  # integral double -> int
    assert deserialize(HEADER + b"\x50\x030.5") == [0.5]
    assert deserialize(HEADER + b"\x58\x030.5") == [-0.5]
    assert deserialize(HEADER + b"\x50\x050.125") == [0.125]  # a longer text than Lua writes
    with pytest.raises(CodecError):
        deserialize(HEADER + b"\x50\x02hi")
    with pytest.raises(CodecError):
        deserialize(HEADER + b"\x50\x05")  # truncated number text


# --------------------------------------------------------------------------- strings
@pytest.mark.parametrize(
    ("value", "token"),
    [
        (b"", b"\x02"),
        (b"a", b"\x12a"),
        (b"ab", b"\x22ab"),
        (b"abc", b"\x32abc"),
        (b"x" * 15, b"\xf2" + b"x" * 15),  # last embedded length
        (b"x" * 16, b"\x70\x10" + b"x" * 16),  # STR_8
        (b"x" * 255, b"\x70\xff" + b"x" * 255),
        (b"x" * 256, b"\x78\x01\x00" + b"x" * 256),  # STR_16
        (b"x" * 65536, b"\x80\x01\x00\x00" + b"x" * 65536),  # STR_24
    ],
)
def test_string_tokens(value: bytes, token: bytes) -> None:
    assert serialize(value, use_cache=False) == HEADER + token
    assert deserialize(HEADER + token) == [value.decode("ascii")]


def test_python_str_is_written_as_utf8() -> None:
    assert serialize("é") == HEADER + b"\x22\xc3\xa9"
    assert roundtrip("你好 🙂") == "你好 🙂"
    with pytest.raises(TypeError):
        serialize("\ud800")  # a lone surrogate outside the surrogateescape range
    with pytest.raises(CodecError):
        serialize(b"x" * 2**24)  # three length bytes are not enough


def test_bytes_round_trip_through_utf8_with_surrogateescape() -> None:
    raw = [b"\xff\xfe\xc3", b"caf\xe9 \xc3\xa9", b"\x80nul\x00"]
    restored = roundtrip(raw)
    assert plain(restored) == {1: "\udcff\udcfe\udcc3", 2: "caf\udce9 é", 3: "\udc80nul\x00"}
    # the decoded strings re-encode to exactly the original bytes
    assert serialize(restored) == serialize(raw)
    assert to_jsonable(restored) == ["\udcff\udcfe\udcc3", "caf\udce9 é", "\udc80nul\x00"]
    assert json.loads(json.dumps(to_jsonable(restored))) == to_jsonable(restored)


def test_string_cache_skips_strings_up_to_two_bytes() -> None:
    assert serialize(["ab", "ab", "ab"]) == HEADER + b"\x3a" + b"\x22ab" * 3
    assert serialize(["a", "a", {"b": "b"}]) == HEADER + b"\x3a\x12a\x12a\x16\x12b\x12b"


def test_string_cache_uses_references_for_longer_strings() -> None:
    assert serialize(["abc", "abc"]) == HEADER + b"\x2a\x32abc\xd0\x01"  # STRINGREF_8
    assert serialize(["abc", "abc"], use_cache=False) == HEADER + b"\x2a\x32abc\x32abc"
    # keys and values share one cache, in first-occurrence order
    assert serialize({"key": "value", "value": "key"}) == HEADER + (
        b"\x26\x32key\x52value\xd0\x02\xd0\x01"
    )
    assert serialize({"abc": "x", "y": "abc"}) == HEADER + b"\x26\x32abc\x12x\x12y\xd0\x01"
    # FLOATSTR digits bypass the string writer and are not cached
    assert serialize([0.5, "0.5"]) == HEADER + b"\x2a\x50\x030.5\x320.5"


def test_string_reference_widths() -> None:
    strings = [f"s{i:03d}" for i in range(256)]
    assert serialize([*strings[:255], "s254"]).endswith(b"\xd0\xff")  # STRINGREF_8, index 255
    assert serialize([*strings, "s255"]).endswith(b"\xd8\x01\x00")  # STRINGREF_16, index 256
    assert to_jsonable(roundtrip([*strings, "s255"])) == [*strings, "s255"]


def test_string_reference_decoding() -> None:
    assert deserialize(HEADER + b"\x32abc\xe0\x00\x00\x01") == ["abc", "abc"]  # STRINGREF_24
    assert deserialize(HEADER + b"\x32abc\xd8\x00\x01") == ["abc", "abc"]  # STRINGREF_16
    with pytest.raises(CodecError):
        deserialize(HEADER + b"\xd0\x00")  # references are 1-based
    with pytest.raises(CodecError):
        deserialize(HEADER + b"\xd0\x01")  # nothing cached yet
    with pytest.raises(CodecError):
        deserialize(HEADER + b"\x22ab\xd0\x01")  # "ab" is too short to be cached


# --------------------------------------------------------------------------- tables
def test_empty_table() -> None:
    assert serialize(LTable()) == HEADER + b"\x0a"
    assert serialize({}) == HEADER + b"\x0a"
    assert serialize([]) == HEADER + b"\x0a"
    restored = deserialize(HEADER + b"\x0a\x0a")
    assert all(isinstance(table, LTable) and len(table) == 0 for table in restored)


def test_array_tokens_at_the_embedded_boundary() -> None:
    assert serialize(list(range(15))) == HEADER + b"\xfa" + bytes(2 * i + 1 for i in range(15))
    assert serialize(list(range(16))).startswith(HEADER + b"\xa0\x10")  # ARRAY_8
    assert serialize([0] * 256).startswith(HEADER + b"\xa8\x01\x00")  # ARRAY_16
    assert plain(deserialize(HEADER + b"\xb0\x00\x00\x02\x03\x05")) == [{1: 1, 2: 2}]  # ARRAY_24
    assert plain(deserialize(HEADER + b"\xa8\x00\x02\x03\x05")) == [{1: 1, 2: 2}]  # ARRAY_16
    assert plain(roundtrip(list(range(300)))) == {i + 1: i for i in range(300)}
    with pytest.raises(TypeError):
        serialize([1, None])  # a Python list cannot hold a nil hole
    with pytest.raises(TypeError):
        serialize([[[None]]])


def test_map_tokens_at_the_embedded_boundary() -> None:
    assert serialize(string_map(15)).startswith(HEADER + b"\xf6")
    assert serialize(string_map(16)).startswith(HEADER + b"\x88\x10")  # TABLE_8
    assert serialize(string_map(256)).startswith(HEADER + b"\x90\x01\x00")  # TABLE_16
    assert plain(deserialize(HEADER + b"\x98\x00\x00\x01\x12a\x03")) == [{"a": 1}]  # TABLE_24
    assert plain(deserialize(HEADER + b"\x90\x00\x01\x12a\x03")) == [{"a": 1}]  # TABLE_16
    assert plain(roundtrip(string_map(300))) == {f"k{i}": i for i in range(1, 301)}


@pytest.mark.parametrize(
    ("array_count", "map_count", "token"),
    [
        (1, 1, b"\x0e"),  # embedded MIXED: (1,1) is the smallest
        (4, 4, b"\xfe"),  # embedded MIXED: (4,4) is the largest
        (5, 4, b"\xb8\x05\x04"),  # MIXED_8: arrayCount first, then mapCount
        (4, 5, b"\xb8\x04\x05"),
        (1, 256, b"\xc0\x00\x01\x01\x00"),  # MIXED_16: both counts at the widest width
        (256, 1, b"\xc0\x01\x00\x00\x01"),
    ],
)
def test_mixed_tokens(array_count: int, map_count: int, token: bytes) -> None:
    table = mixed_table(array_count, map_count)
    assert serialize(table).startswith(HEADER + token)
    assert plain(roundtrip(table)) == plain(table)


def test_mixed_table_writes_array_values_before_pairs() -> None:
    table = LTable({1: "a", 3: "c"})  # ipairs stops at the missing key 2, so 3 is a map key
    assert serialize(table) == HEADER + b"\x0e\x12a\x07\x12c"
    assert plain(roundtrip(table)) == {1: "a", 3: "c"}
    assert plain(deserialize(HEADER + b"\xc8\x00\x00\x01\x00\x00\x01\x03\x12a\x05")) == [
        {1: 1, "a": 2}
    ]  # MIXED_24
    assert plain(deserialize(HEADER + b"\xc0\x00\x01\x00\x01\x03\x12a\x05")) == [{1: 1, "a": 2}]


def test_nil_values_and_holes_follow_lua_semantics() -> None:
    assert plain(roundtrip({"a": 1, "b": None})) == {"a": 1}  # t.b = nil: the key is absent
    holey = LTable({1: "a", 2: None, 3: "c"})
    assert serialize(holey) == HEADER + b"\x0e\x12a\x07\x12c"
    assert plain(roundtrip(holey)) == {1: "a", 3: "c"}
    assert first(HEADER + b"\x3a\x03\x00\x07") == {1: 1, 3: 3}  # {1, nil, 3}
    assert first(HEADER + b"\x16\x12a\x00") == {}  # {a = nil}


def test_boolean_keys_stay_apart_from_number_keys() -> None:
    table = LTable({BKey(True): "t", BKey(False): "f", 1: "one", 0: "zero"})
    assert plain(roundtrip(table)) == {BKey(True): "t", BKey(False): "f", 1: "one", 0: "zero"}
    assert serialize(LTable({True: "t"})) == HEADER + b"\x16\x60\x12t"  # a raw bool key
    assert first(HEADER + b"\x16\x68\x12f") == {BKey(False): "f"}
    assert first(HEADER + b"\x0e\x03\x60\x07") == {1: 1, BKey(True): 3}


def test_shared_and_cyclic_tables_keep_their_identity() -> None:
    shared = LTable({"n": 1})
    assert serialize(LTable({1: shared, 2: LTable({})})) == HEADER + b"\x2a\x16\x12n\x03\x0a"
    assert serialize(LTable({1: shared, 2: shared})) == HEADER + b"\x2a\x16\x12n\x03\xe8\x02"
    root = LTable({"a": shared, "b": shared, "list": LTable({1: shared, 2: shared})})
    restored = roundtrip(root)
    assert isinstance(restored, LTable)
    first = restored.h["a"]
    second = restored.h["b"]
    inner = restored.h["list"]
    assert isinstance(first, LTable) and isinstance(second, LTable)
    assert isinstance(inner, LTable)
    assert first is second
    assert inner.h[1] is first
    assert inner.h[2] is first
    cyclic = LTable({"name": "self"})
    cyclic.h["self"] = cyclic
    back = roundtrip(cyclic)
    assert isinstance(back, LTable)
    assert back.h["self"] is back
    keyed = LTable({"child": LTable({"x": 1})})
    child = keyed.h["child"]
    assert isinstance(child, LTable)
    keyed.h[child] = "by table key"
    restored_keyed = roundtrip(keyed)
    assert isinstance(restored_keyed, LTable)
    restored_child = restored_keyed.h["child"]
    assert isinstance(restored_child, LTable)
    assert restored_keyed.h[restored_child] == "by table key"


def test_table_reference_widths() -> None:
    tables = [LTable() for _ in range(256)]
    root = LTable()
    for i, table in enumerate(tables, 1):
        root.h[i] = table
    root.h["again"] = tables[-1]
    assert serialize(root).endswith(b"\x52again\xf0\x01\x01")  # TABLEREF_16, index 257
    with pytest.raises(CodecError):
        deserialize(HEADER + b"\xf8\x00\x00\x01")  # TABLEREF_24: there is no table 1
    with pytest.raises(CodecError):
        deserialize(HEADER + b"\xe8\x01")  # TABLEREF_8: there is no table 1
    twice = deserialize(HEADER + b"\x0a\xe8\x01")
    assert twice[0] is twice[1]


def test_table_key_errors() -> None:
    with pytest.raises(CodecError):
        deserialize(HEADER + b"\x16\x00\x03")  # nil key
    with pytest.raises(TypeError):
        serialize({None: 1})
    with pytest.raises(TypeError):
        serialize({(1, 2): "x"})


def test_integral_float_keys_are_normalized() -> None:
    table = LTable({1.0: "a", "1": "string one"})
    assert serialize(table) == HEADER + b"\x0e\x12a\x121\xa2string one"
    restored = roundtrip(table)
    assert isinstance(restored, LTable)
    assert restored.h == {1: "a", "1": "string one"}
    assert plain(roundtrip(LTable({2.5: "pi"}))) == {2.5: "pi"}  # fractional keys stay floats


def test_stream_level_rules() -> None:
    assert deserialize(HEADER) == []
    assert deserialize(HEADER + b"\x03\x05\x03") == [1, 2, 1]  # objects until the end
    with pytest.raises(CodecError):
        deserialize(b"")
    with pytest.raises(CodecError):
        deserialize(b"\x02\x03")  # the header must be 0x01
    with pytest.raises(CodecError):
        deserialize(HEADER + b"\x32ab")  # truncated string
    with pytest.raises(CodecError):
        deserialize(HEADER + b"\x32")  # truncated string
    with pytest.raises(CodecError):
        deserialize(HEADER + b"\x3a" * 3000 + b"\x03")  # nested too deeply


# --------------------------------------------------------------------------- JSON form
def test_jsonable_mixed_table_rule() -> None:
    assert to_jsonable(triggers()) == {
        "1": {"trigger": {"type": "aura2", "spellId": 12345}},
        "2": {"trigger": {"type": "status"}},
        "activeTriggerMode": 1,
    }
    restored = from_jsonable(to_jsonable(triggers()))
    assert isinstance(restored, LTable)
    assert set(restored.h) == {1, 2, "activeTriggerMode"}
    assert plain(restored) == plain(triggers())


def test_jsonable_sequence_map_and_empty_table() -> None:
    assert to_jsonable(LTable({1: "a", 2: "b"})) == ["a", "b"]
    assert to_jsonable([1, 2]) == [1, 2]
    empty = to_jsonable(LTable())
    assert empty == {} and type(empty) is dict
    assert to_jsonable(LTable({0: "zero", 2: "two"})) == {"0": "zero", "2": "two"}
    assert to_jsonable(LTable({1: "a", 2: "b", 4: "d"})) == {"1": "a", "2": "b", "4": "d"}
    assert to_jsonable(LTable({"1": "string one", 2: "two"})) == {"1": "string one", "2": "two"}
    assert to_jsonable({1: "one", 2: "two", "x": 1}) == {"1": "one", "2": "two", "x": 1}
    assert to_jsonable({"1": "a", "2": "b"}) == {"1": "a", "2": "b"}  # string keys stay strings


def test_jsonable_scalar_rules() -> None:
    table = LTable({"i": 64.0, "f": 0.5, "b": b"caf\xc3\xa9", "t": True, "n": None})
    value = to_jsonable(table)
    assert isinstance(value, dict)
    assert value == {"i": 64, "f": 0.5, "b": "café", "t": True, "n": None}
    assert type(value["i"]) is int
    assert type(value["f"]) is float
    assert to_jsonable(LTable({"big": 1e300})) == {"big": int(1e300)}
    assert to_jsonable(b"\xff") == "\udcff"
    nan = to_jsonable(float("nan"))
    assert isinstance(nan, float) and nan != nan


def test_jsonable_rejects_unrepresentable_keys_and_values() -> None:
    with pytest.raises(CodecError, match="boolean"):
        to_jsonable(LTable({BKey(True): 1}))
    with pytest.raises(CodecError, match="boolean"):
        to_jsonable({True: 1})
    with pytest.raises(CodecError, match="float"):
        to_jsonable(LTable({1.5: "x"}))
    with pytest.raises(CodecError, match="negative"):
        to_jsonable(LTable({-1: "x"}))
    with pytest.raises(CodecError, match="LTable"):
        to_jsonable(LTable({LTable(): "x"}))
    with pytest.raises(CodecError, match="'1'"):
        to_jsonable(LTable({1: "number one", "1": "string one"}))
    with pytest.raises(CodecError, match="cyclic"):
        table = LTable()
        table.h["self"] = table
        to_jsonable(table)
    with pytest.raises(CodecError, match="BKey"):
        to_jsonable([BKey(True)])
    with pytest.raises(CodecError, match="object"):
        to_jsonable(object())


def test_from_jsonable_rules() -> None:
    restored = from_jsonable({"1": "a", "2": "b", "01": "pad", "1.0": "float", "x": [1, 2]})
    assert isinstance(restored, LTable)
    assert plain(restored) == {1: "a", 2: "b", "01": "pad", "1.0": "float", "x": {1: 1, 2: 2}}
    empties: tuple[list[object], dict[object, object]] = ([], {})
    for empty in empties:
        restored_empty = from_jsonable(empty)
        assert isinstance(restored_empty, LTable) and len(restored_empty) == 0
    for scalar in (None, True, 3, 2.5, "s"):
        assert from_jsonable(scalar) == scalar
    assert plain(from_jsonable({1: "int key", "a": {"b": [True]}})) == {
        1: "int key",
        "a": {"b": {1: True}},
    }
    with pytest.raises(CodecError):
        from_jsonable({"a": {True: 1}})
    with pytest.raises(CodecError):
        from_jsonable({1.5: "x"})
    with pytest.raises(CodecError):
        from_jsonable([object()])
    with pytest.raises(CodecError, match="cyclic"):
        loop: dict[str, object] = {}
        loop["self"] = loop
        from_jsonable(loop)


def test_jsonable_cannot_tell_a_decimal_string_key_from_a_number_key() -> None:
    # A few public auras carry string keys such as load.itemtypeequipped.multi =
    # { ["1030"] = true }; the addon reads them with tonumber/arithmetic, so the
    # number key that from_jsonable produces is harmless there.
    table = LTable({"multi": LTable({"1030": True}), "1030": "number key"})
    assert to_jsonable(table) == {"multi": {"1030": True}, "1030": "number key"}
    restored = from_jsonable(to_jsonable(table))
    assert isinstance(restored, LTable)
    multi = restored.h["multi"]
    assert isinstance(multi, LTable)
    assert set(multi.h) == {1030}  # the string key became the number key


def test_jsonable_round_trip_is_identity_on_json_data() -> None:
    data: dict[str, object] = {
        "m": "d",
        "v": 1421,
        "d": {"id": "abc", "regionType": "icon", "width": 64, "color": [1, 0.5, 0.25, 1]},
        "c": [],
    }
    # an empty list and an empty object are both the empty table, which comes back as {}
    assert to_jsonable(from_jsonable(data)) == {**data, "c": {}}
    nested = {"triggers": {"1": {"trigger": {"type": "aura2"}}, "activeTriggerMode": 1}}
    assert to_jsonable(from_jsonable(nested)) == nested
    # an object holding exactly "1".."n" is read as the sequence 1..n and comes back a list
    assert to_jsonable(from_jsonable({"1": "a", "2": "b"})) == ["a", "b"]


# --------------------------------------------------------------------------- print codec
def test_encode_print_groups_three_bytes_lsb_first() -> None:
    assert encode_print(b"") == ""
    assert encode_print(b"\x00") == "aa"
    assert encode_print(b"\xff") == ")d"
    assert encode_print(b"\xff\xff") == "))p"
    assert encode_print(b"\x01\x02\x03") == "biWa"
    assert encode_print(b"abc") == "Hj2y"
    assert encode_print(b"abcd") == "Hj2yKb"
    assert len(encode_print(b"x" * 10)) == 14  # 4 * (10 // 3) + 2 for the single leftover byte


@pytest.mark.parametrize("length", range(0, 70))
def test_print_codec_round_trip(length: int) -> None:
    data = bytes((i * 37 + 11) % 256 for i in range(length))
    encoded = encode_print(data)
    assert encoded.isascii()
    assert set(encoded) <= set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789()")
    assert decode_print(encoded) == data
    assert decode_print(f" \t\n{encoded}\r\x00 ") == data  # edge junk is stripped


def test_decode_print_rejects_bad_input() -> None:
    assert decode_print("") == b""
    assert decode_print("aaa") == b"\x00\x00"  # 18 bits: the last 2 are discarded
    assert decode_print("aak") == b"\x00\xa0"  # 18 bits: only the last 2 are discarded
    assert decode_print("aa") == decode_print("ae") == decode_print("ai")  # top 4 bits dropped
    with pytest.raises(CodecError):
        decode_print("a")  # a single character cannot encode anything
    with pytest.raises(CodecError):
        decode_print("abc-")  # not in the alphabet
    with pytest.raises(CodecError):
        decode_print("ab c")  # interior whitespace is not stripped
    with pytest.raises(CodecError):
        decode_print("aé")


# --------------------------------------------------------------------------- import strings
def sample() -> str:
    return encode_import({"m": "d", "v": 1421, "d": {"id": "abc", "regionType": "icon"}})


def test_encode_and_decode_import() -> None:
    text = sample()
    assert text.startswith("!WA:2!")
    payload = text[len("!WA:2!") :]
    assert set(payload) <= set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789()")
    envelope = {"m": "d", "v": 1421, "d": {"id": "abc", "regionType": "icon"}}
    inflated = zlib.decompressobj(-15).decompress(decode_print(payload))
    assert inflated == serialize(envelope)
    assert plain(decode_import(text)) == envelope
    assert encode_import(LTable(), prefix="!FA:2!").startswith("!FA:2!")
    assert len(decode_import(encode_import(LTable(), prefix="!FA:2!"))) == 0


def test_import_string_prefixes() -> None:
    for prefix in ("!WA:2!", "!FA:2!", "!WA:3!", "!FA:12!"):
        assert plain(decode_import(encode_import({"n": 1}, prefix=prefix))) == {"n": 1}
    with pytest.raises(TypeError):
        decode_import(b"!WA:2!abc")  # type: ignore[arg-type]


def test_import_string_edge_whitespace_is_trimmed_like_the_game() -> None:
    expected = plain(decode_import(sample()))
    for padded in ("  " + sample() + "\n", "\t\n" + sample() + "\r\n ", "\x00" + sample() + "\x7f"):
        assert plain(decode_import(padded)) == expected


def test_import_string_rejects_interior_line_breaks() -> None:
    text = read_fixture(fixture_by_name("qwbJeq41k-icon.txt"))
    for broken in (
        text[:100] + "\n" + text[100:],
        text[:100] + "\r\n" + text[100:],
        text[:100] + "\r" + text[100:],
        text[:100] + " " + text[100:],
    ):
        with pytest.raises(CodecError):
            decode_import(broken)
    # only the edges are trimmed; a line break is never allowed inside
    assert plain(decode_import(" !WA:2!" + text[len("!WA:2!") :])) == plain(decode_import(text))


def test_import_string_rejects_legacy_versions() -> None:
    for legacy in ("!WA:1!abc", "!FA:1!abc", "!WA:0!abc", "!WA:1!", "!FA:1!", "!WA:1!a\nbc"):
        with pytest.raises(CodecError, match="legacy"):
            decode_import(legacy)
    with pytest.raises(CodecError, match="not a ForeverAuras"):
        decode_import("!XX:2!abc")
    with pytest.raises(CodecError, match="not a ForeverAuras"):
        decode_import("abc")
    with pytest.raises(CodecError):
        decode_import("!WA:" + "9" * 5000 + "!x")  # version number too large to parse


def test_import_string_rejects_garbage() -> None:
    text = sample()
    for garbage in (
        "",
        "hello",
        "!WA:2!",  # empty payload
        "!WA:2!x",  # a single character decodes to nothing
        "!WA:2!a-b",  # outside the alphabet
        "!WA:2!aaaaaaaa",  # valid alphabet, corrupt DEFLATE
        "!WA:2!" + text[len("!WA:2!") : -8],  # truncated DEFLATE
        "!XX:2!" + text[len("!WA:2!") :],
        "!wa:2!" + text[len("!WA:2!") :],
        text[len("!WA:2!") :],  # missing prefix
        "!WA:2!" + text[len("!WA:2!") :] + "\x00x",  # junk after a NUL is interior
    ):
        with pytest.raises(CodecError):
            decode_import(garbage)


def test_import_string_without_string_cache() -> None:
    data = from_jsonable(to_jsonable(decode_import(read_fixture(FIXTURES[0]))))
    cached = encode_import(data)
    plain_text = encode_import(data, use_cache=False)
    assert len(cached) < len(plain_text)
    assert plain(decode_import(cached)) == plain(decode_import(plain_text))


def test_decode_import_returns_the_first_table_of_the_stream() -> None:
    stream = serialize(LTable({"a": 1})) + serialize("ignored") + serialize(LTable({"b": 2}))
    assert plain(decode_import(import_string(stream))) == {"a": 1}
    with pytest.raises(CodecError):
        decode_import(import_string(serialize(42)))  # not a table
    with pytest.raises(CodecError):
        decode_import(import_string(HEADER))  # no object at all
