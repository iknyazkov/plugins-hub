"""Import-string codec for ForeverAuras 1.4.x (``!WA:2!`` / ``!FA:2!`` strings).

A pure-Python, stdlib-only port of the addon's wire format:

* the LibSerialize v1 object stream (``Libs/LibSerialize/LibSerialize.lua``),
* raw DEFLATE at level 9 (``LibDeflate:CompressDeflate``),
* the 6-bit "print" alphabet (``LibDeflate:EncodeForPrint`` / ``DecodeForPrint``),
* the ``!<WA|FA>:<N>!`` envelope (``Transmission.lua`` ``TableToString`` /
  ``StringToTable``).

Python <-> Lua values
---------------------
=====  =======================================================================
Lua    Python
=====  =======================================================================
nil    ``None``
bool   ``bool``
number ``int`` when integral, ``float`` otherwise. Lua numbers are doubles and
       the stream cannot tell ``1`` from ``1.0``, so integral numbers are always
       normalized to ``int``.
string ``str``: raw Lua bytes decoded as UTF-8 with ``surrogateescape``, which
       keeps the decode/encode round trip exact for any byte string. ``bytes``
       are accepted as input and written verbatim.
table  :class:`LTable`. Boolean keys are wrapped in :class:`BKey` because
       ``True == 1`` in Python.
=====  =======================================================================

Byte-identical re-encoding of an existing string is not a goal (the Lua writer
depends on ``pairs()`` order); what matters is that the addon's decoder accepts
our output and recovers the same data.
"""

import math
import re
import struct
import zlib
from collections.abc import Iterator
from typing import TypeVar

__all__ = [
    "BKey",
    "CodecError",
    "LTable",
    "decode_import",
    "decode_print",
    "deserialize",
    "encode_import",
    "encode_print",
    "from_jsonable",
    "serialize",
    "to_jsonable",
]


class CodecError(ValueError):
    """Raised for malformed or unsupported input: bad import strings, corrupt streams."""


class BKey:
    """A Lua boolean table key.

    ``True == 1`` and ``False == 0`` in Python, so raw bools would collide with
    number keys inside :attr:`LTable.h`.
    """

    __slots__ = ("v",)

    v: bool

    def __init__(self, v: bool) -> None:
        if not isinstance(v, bool):
            raise TypeError(f"BKey expects a bool, got {type(v).__name__}")
        self.v = v

    def __eq__(self, other: object) -> bool:
        return isinstance(other, BKey) and other.v is self.v

    def __hash__(self) -> int:
        return hash(("BKey", self.v))

    def __repr__(self) -> str:
        return f"BKey({self.v!r})"


class LTable:
    """A Lua table.

    :attr:`h` holds the array and hash parts together; the array part uses the
    integer keys ``1..n``. Equality and hashing are identity-based like Lua
    tables, so tables can be keys of other tables and can be cyclic. Boolean
    keys must be :class:`BKey` instances (the item accessors wrap them for you).
    """

    __slots__ = ("h",)

    h: dict[object, object]

    def __init__(self, h: dict[object, object] | None = None) -> None:
        self.h = {} if h is None else dict(h)

    def __eq__(self, other: object) -> bool:
        return self is other

    def __hash__(self) -> int:
        return object.__hash__(self)

    def __len__(self) -> int:
        return len(self.h)

    def __bool__(self) -> bool:
        # Only nil and false are falsy in Lua: an empty table is still "set".
        return True

    def __contains__(self, key: object) -> bool:
        return _lua_key(key) in self.h

    def __iter__(self) -> Iterator[object]:
        return iter(self.h)

    def __getitem__(self, key: object) -> object:
        return self.h[_lua_key(key)]

    def __setitem__(self, key: object, value: object) -> None:
        k = _lua_key(key)
        if value is None:
            # t[k] = nil removes the key in Lua.
            self.h.pop(k, None)
        else:
            self.h[k] = value

    def __delitem__(self, key: object) -> None:
        del self.h[_lua_key(key)]

    def get(self, key: object, default: object = None) -> object:
        return self.h.get(_lua_key(key), default)

    def __repr__(self) -> str:
        parts = []
        for i, (k, v) in enumerate(self.h.items()):
            if i == 6:
                parts.append("...")
                break
            parts.append(f"{k!r}: {_short_repr(v)}")
        return f"LTable({{{', '.join(parts)}}})"


def _short_repr(v: object) -> str:
    if isinstance(v, LTable):
        return f"LTable({len(v.h)} keys)"
    return repr(v)


def _lua_key(key: object) -> object:
    return BKey(key) if isinstance(key, bool) else key


# --------------------------------------------------------------------------- LibSerialize tokens
_VERSION = 1  # LibSerialize MINOR: the single header byte

# Token indices (``LibSerialize._ReaderIndex``).
_NIL = 0
_NUM16P, _NUM16N, _NUM24P, _NUM24N, _NUM32P, _NUM32N, _NUM64P, _NUM64N = range(1, 9)
_NUM_FLOAT, _NUM_FLOATSTR_P, _NUM_FLOATSTR_N = 9, 10, 11
_BOOL_T, _BOOL_F = 12, 13
_STR8, _STR16, _STR24 = 14, 15, 16
_TAB8, _TAB16, _TAB24 = 17, 18, 19
_ARR8, _ARR16, _ARR24 = 20, 21, 22
_MIX8, _MIX16, _MIX24 = 23, 24, 25
_SREF8, _SREF16, _SREF24 = 26, 27, 28
_TREF8, _TREF16, _TREF24 = 29, 30, 31

# Payload width (bytes) of each typed integer token.
_NUM_WIDTH = {1: 2, 2: 2, 3: 3, 4: 3, 5: 4, 6: 4, 7: 7, 8: 7}
_NUM_TOKEN_BY_WIDTH = {2: _NUM16P, 3: _NUM24P, 4: _NUM32P, 7: _NUM64P}
_STR_BY_WIDTH = {1: _STR8, 2: _STR16, 3: _STR24}
_ARR_BY_WIDTH = {1: _ARR8, 2: _ARR16, 3: _ARR24}
_MIX_BY_WIDTH = {1: _MIX8, 2: _MIX16, 3: _MIX24}
_SREF_BY_WIDTH = {1: _SREF8, 2: _SREF16, 3: _SREF24}
_TREF_BY_WIDTH = {1: _TREF8, 2: _TREF16, 3: _TREF24}

_OBJECT_LIMIT = 16777216  # counts, lengths and reference indexes are at most 3 bytes
_DOUBLE_EXACT_LIMIT = 2**53  # beyond this a Lua (double) number cannot hold an int exactly

# What ``tonumber`` accepts for a FLOATSTR payload written by LibSerialize
# (``tostring`` of a non-negative fractional double: digits, optional dot,
# optional exponent). Anything else means the stream is corrupt.
_FLOATSTR_RE = re.compile(r"^(?:[0-9]*\.?[0-9]+|[0-9]+\.?)(?:[eE][-+]?[0-9]+)?$")

_T = TypeVar("_T")


def _count_width(n: int) -> int:
    """Bytes needed for a length / count / reference index (LibSerialize GetRequiredBytes)."""
    if n < 256:
        return 1
    if n < 65536:
        return 2
    if n < _OBJECT_LIMIT:
        return 3
    raise CodecError(f"LibSerialize object limit exceeded ({n} needs more than 3 bytes)")


def _canon_number(x: float) -> int | float:
    """Lua has one number type; represent integral doubles as ``int``."""
    return int(x) if x.is_integer() else x


# --------------------------------------------------------------------------- writing
class _Writer:
    __slots__ = ("_buf", "_srefs", "_tids", "_tobjs", "_use_cache")

    def __init__(self, use_cache: bool) -> None:
        self._buf = bytearray()
        self._use_cache = use_cache
        self._srefs: dict[bytes, int] = {}  # string -> 1-based reference index
        self._tids: dict[int, int] = {}  # id(table) -> 1-based reference index
        self._tobjs: list[object] = []  # keeps the tables alive so ids stay unique

    def write(self, o: object) -> None:
        buf = self._buf
        if o is None:
            buf.append(8 * _NIL)
        elif isinstance(o, bool):
            buf.append(8 * (_BOOL_T if o else _BOOL_F))
        elif isinstance(o, BKey):
            self.write(o.v)
        elif isinstance(o, (int, float)):
            self._number(o)
        elif isinstance(o, str):
            self._string(_to_utf8(o))
        elif isinstance(o, (bytes, bytearray)):
            self._string(bytes(o))
        elif isinstance(o, (LTable, list, dict)):
            self._table(o)
        else:
            raise TypeError(f"cannot serialize a value of type {type(o).__name__}")

    def _number(self, num: int | float) -> None:
        buf = self._buf
        if isinstance(num, float):
            if not math.isfinite(num) or not num.is_integer():
                self._double(num)
                return
            n = int(num)
        else:
            n = num
        if -4096 < n < 4096:
            if 0 <= n < 128:
                buf.append(n * 2 + 1)  # 7-bit unsigned
            else:
                packed = abs(n) * 16 + (8 if n < 0 else 0) + 4  # 12-bit signed, low byte first
                buf.append(packed & 0xFF)
                buf.append(packed >> 8)
            return
        magnitude = abs(n)
        if magnitude >= _DOUBLE_EXACT_LIMIT:
            # Lua could not hold this integer exactly; send the double it would have.
            self._double(float(n))
            return
        sign = 8 if n < 0 else 0
        if magnitude < 65536:
            width = 2
        elif magnitude < _OBJECT_LIMIT:
            width = 3
        elif magnitude < 2**32:
            width = 4
        else:
            width = 7
        buf.append(8 * _NUM_TOKEN_BY_WIDTH[width] + sign)
        buf += magnitude.to_bytes(width, "big")

    def _double(self, num: float) -> None:
        buf = self._buf
        if math.isfinite(num):
            sign = 8 if num < 0 else 0
            magnitude = -num if num < 0 else num
            # Lua writes "%.14g" when it is shorter than 8 bytes and round-trips.
            text = f"{magnitude:.14g}"
            if len(text) < 7 and float(text) == magnitude:
                buf.append(8 * _NUM_FLOATSTR_P + sign)
                buf.append(len(text))
                buf += text.encode("ascii")
                return
        buf.append(8 * _NUM_FLOAT)
        buf += struct.pack(">d", num)

    def _string(self, s: bytes) -> None:
        buf = self._buf
        if self._use_cache:
            ref = self._srefs.get(s)
            if ref is not None:
                self._write_index(_SREF_BY_WIDTH, ref)
                return
        n = len(s)
        if n < 16:
            buf.append(16 * n + 2)
        else:
            width = _count_width(n)
            buf.append(8 * _STR_BY_WIDTH[width])
            buf += n.to_bytes(width, "big")
        buf += s
        # Strings of at most 2 bytes are never cached; keys and values share one cache.
        if self._use_cache and n > 2:
            self._srefs[s] = len(self._srefs) + 1

    def write_byte(self, value: int) -> None:
        self._buf.append(value)

    def _table(self, t: LTable | list[object] | dict[object, object]) -> None:
        tid = self._tids.get(id(t))
        if tid is not None:
            self._write_index(_TREF_BY_WIDTH, tid)
            return
        index = len(self._tobjs) + 1  # the reference index is checked when first needed
        _count_width(index)
        self._tids[id(t)] = index
        self._tobjs.append(t)  # registered before the children: pre-order, cycles allowed
        array, pairs = _split_table(t)
        buf = self._buf
        if not pairs:
            n = len(array)
            if n < 16:
                buf.append(16 * n + 10)
            else:
                width = _count_width(n)
                buf.append(8 * _ARR_BY_WIDTH[width])
                buf += n.to_bytes(width, "big")
            for v in array:
                self.write(v)
        elif array:
            na, nm = len(array), len(pairs)
            if nm < 5 and na < 5:
                buf.append(16 * ((nm - 1) * 4 + (na - 1)) + 14)
            else:
                width = max(_count_width(na), _count_width(nm))  # both counts, same width
                buf.append(8 * _MIX_BY_WIDTH[width])
                buf += na.to_bytes(width, "big")  # arrayCount first
                buf += nm.to_bytes(width, "big")  # then mapCount
            for v in array:
                self.write(v)
            for k, v in pairs:
                self.write(k)
                self.write(v)
        else:
            nm = len(pairs)
            if nm < 16:
                buf.append(16 * nm + 6)
            else:
                width = _count_width(nm)
                buf.append(8 * (_TAB8 + width - 1))
                buf += nm.to_bytes(width, "big")
            for k, v in pairs:
                self.write(k)
                self.write(v)

    def _write_index(self, tokens: dict[int, int], index: int) -> None:
        width = _count_width(index)
        self._buf.append(8 * tokens[width])
        self._buf += index.to_bytes(width, "big")


def _to_utf8(s: str) -> bytes:
    try:
        return s.encode("utf-8", "surrogateescape")
    except UnicodeEncodeError as exc:
        raise TypeError(
            "string contains an unpaired surrogate that cannot be encoded as UTF-8"
        ) from exc


def _normalize_key(k: object) -> object:
    """Bring a Python table key into its Lua form (bool -> BKey, integral float -> int)."""
    if k is None:
        raise TypeError("None cannot be a Lua table key")
    if isinstance(k, bool):
        return BKey(k)
    if isinstance(k, (BKey, int)):
        return k
    if isinstance(k, float):
        if math.isnan(k):
            raise CodecError("NaN cannot be a Lua table key")
        return int(k) if math.isfinite(k) and k.is_integer() else k
    if isinstance(k, str):
        return k
    if isinstance(k, (bytes, bytearray)):
        return bytes(k).decode("utf-8", "surrogateescape")
    if isinstance(k, LTable):
        return k
    raise TypeError(f"a value of type {type(k).__name__} cannot be a Lua table key")


def _split_table(
    t: LTable | list[object] | dict[object, object],
) -> tuple[list[object], list[tuple[object, object]]]:
    """Split a table into its ipairs prefix and the remaining key/value pairs."""
    if isinstance(t, list):
        for i, v in enumerate(t):
            if v is None:
                raise TypeError(
                    f"None at index {i} of a list cannot be stored in a Lua array "
                    "(use LTable for tables with holes)"
                )
        return list(t), []
    items: dict[object, object] = {}
    for k, v in (t.h if isinstance(t, LTable) else t).items():
        nk = _normalize_key(k)
        if nk in items:
            raise CodecError(f"table keys {k!r} and another key collide as {nk!r}")
        items[nk] = v
    array_count = 0
    while items.get(array_count + 1) is not None:  # like ipairs: stops at the first nil
        array_count += 1
    array = [items[i] for i in range(1, array_count + 1)]
    pairs = [
        (k, v)
        for k, v in items.items()
        # A nil value means the key is absent in Lua, so it is simply not written.
        if v is not None and not (isinstance(k, int) and 1 <= k <= array_count)
    ]
    return array, pairs


def serialize(obj: object, *, use_cache: bool = True) -> bytes:
    """Serialize one value to a LibSerialize v1 stream (including the ``0x01`` header byte).

    Accepts None, bool, int, float, str, bytes, LTable, list (pure array) and
    dict (Lua table). Tables may be shared and cyclic. With ``use_cache`` the
    per-stream string cache of the Lua writer is emulated; without it every
    string is written in full (the reader accepts both).
    """
    writer = _Writer(use_cache)
    writer.write_byte(_VERSION)
    writer.write(obj)
    return bytes(writer._buf)


# --------------------------------------------------------------------------- reading
class _Reader:
    __slots__ = ("_data", "_pos", "_srefs", "_trefs")

    def __init__(self, data: bytes, pos: int = 0) -> None:
        self._data = data
        self._pos = pos
        self._srefs: list[str] = []  # 1-based: index i is at i - 1
        self._trefs: list[LTable] = []

    @property
    def at_end(self) -> bool:
        return self._pos >= len(self._data)

    def _read(self, n: int) -> bytes:
        end = self._pos + n
        if end > len(self._data):
            raise CodecError("truncated LibSerialize stream")
        chunk = self._data[self._pos : end]
        self._pos = end
        return chunk

    def _uint(self, n: int) -> int:
        return int.from_bytes(self._read(n), "big")

    def _sized(self, width_index: int) -> int:
        return self._uint(width_index + 1)

    def _string(self, n: int) -> str:
        s = self._read(n).decode("utf-8", "surrogateescape")
        if n > 2:
            self._srefs.append(s)
        return s

    def _deref(self, refs: list[_T], index: int, kind: str) -> _T:
        if not 1 <= index <= len(refs):
            raise CodecError(f"invalid {kind} reference {index}")
        return refs[index - 1]

    def _float_from_text(self, sign: int) -> int | float:
        text = self._read(self._read(1)[0]).decode("latin-1")
        if not _FLOATSTR_RE.match(text):
            raise CodecError(f"invalid number text {text!r} in LibSerialize stream")
        return _canon_number(sign * float(text))

    def new_table(self) -> LTable:
        t = LTable()
        self._trefs.append(t)
        return t

    def fill_table(self, count: int, value: LTable) -> LTable:
        h = value.h
        for _ in range(count):
            k = self.object()
            v = self.object()
            if k is None:
                raise CodecError("nil LibSerialize table key")
            if isinstance(k, bool):
                k = BKey(k)
            elif isinstance(k, float) and math.isnan(k):
                raise CodecError("NaN LibSerialize table key")
            if v is None:  # t[k] = nil removes the key in Lua
                h.pop(k, None)
            else:
                h[k] = v
        return value

    def fill_array(self, count: int, value: LTable) -> LTable:
        h = value.h
        for i in range(1, count + 1):
            v = self.object()
            if v is not None:
                h[i] = v
        return value

    def mixed(self, array_count: int, map_count: int) -> LTable:
        t = self.new_table()
        self.fill_array(array_count, t)
        self.fill_table(map_count, t)
        return t

    def object(self) -> object:
        b = self._read(1)[0]
        if b & 1:
            return b >> 1  # 7-bit unsigned integer
        if b & 3 == 2:
            typ = (b - 2) >> 2
            count = typ >> 2
            typ &= 3
            if typ == 0:
                return self._string(count)
            if typ == 1:
                return self.fill_table(count, self.new_table())
            if typ == 2:
                return self.fill_array(count, self.new_table())
            return self.mixed((count & 3) + 1, (count >> 2) + 1)
        if b & 7 == 4:
            packed = (self._read(1)[0] << 8) | b  # 12-bit signed integer, low byte first
            return -((packed - 12) >> 4) if b & 15 == 12 else (packed - 4) >> 4
        typ = b >> 3
        if typ == _NIL:
            return None
        if 1 <= typ <= 8:
            n = self._uint(_NUM_WIDTH[typ])
            return -n if typ % 2 == 0 else n
        if typ == _NUM_FLOAT:
            return _canon_number(struct.unpack(">d", self._read(8))[0])
        if typ == _NUM_FLOATSTR_P:
            return self._float_from_text(1)
        if typ == _NUM_FLOATSTR_N:
            return self._float_from_text(-1)
        if typ == _BOOL_T:
            return True
        if typ == _BOOL_F:
            return False
        if _STR8 <= typ <= _STR24:
            return self._string(self._sized(typ - _STR8))
        if _TAB8 <= typ <= _TAB24:
            return self.fill_table(self._sized(typ - _TAB8), self.new_table())
        if _ARR8 <= typ <= _ARR24:
            return self.fill_array(self._sized(typ - _ARR8), self.new_table())
        if typ == _MIX8:
            return self.mixed(self._read(1)[0], self._read(1)[0])
        if typ == _MIX16:
            return self.mixed(self._uint(2), self._uint(2))
        if typ == _MIX24:
            return self.mixed(self._uint(3), self._uint(3))
        if _SREF8 <= typ <= _SREF24:
            return self._deref(self._srefs, self._sized(typ - _SREF8), "string")
        if _TREF8 <= typ <= _TREF24:
            return self._deref(self._trefs, self._sized(typ - _TREF8), "table")
        raise CodecError(f"invalid LibSerialize token index {typ}")


def deserialize(data: bytes) -> list[object]:
    """Read every value from a LibSerialize v1 stream (the header byte included)."""
    if not data:
        raise CodecError("empty LibSerialize stream")
    version = data[0]
    if version != _VERSION:
        raise CodecError(f"unsupported LibSerialize stream version {version} (expected {_VERSION})")
    reader = _Reader(data, 1)
    out: list[object] = []
    try:
        while not reader.at_end:
            out.append(reader.object())
    except RecursionError:
        raise CodecError("LibSerialize stream is nested too deeply") from None
    return out


# --------------------------------------------------------------------------- LibDeflate print codec
_PRINT_ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789()"
_PRINT_TO_VALUE = {c: i for i, c in enumerate(_PRINT_ALPHABET)}
_INVALID = 255
# bytes.translate() table: ASCII code -> 6-bit value, anything else -> _INVALID
_PRINT_TRANS = bytes(_PRINT_TO_VALUE.get(chr(b), _INVALID) for b in range(256))
# 4096-entry tables for the low / high 12 bits of a 3-byte group -> two alphabet chars
_PRINT_PAIRS = tuple(_PRINT_ALPHABET[i & 63] + _PRINT_ALPHABET[(i >> 6) & 63] for i in range(4096))
_PRINT_LOW = _PRINT_PAIRS  # two alphabet chars for the low 12 bits of a 3-byte group
_PRINT_HIGH = _PRINT_PAIRS  # the same table serves the high 12 bits
# DecodeForPrint strips leading/trailing control characters and spaces.
_PRINT_EDGE_JUNK = re.compile(r"^[\x00-\x1f\x7f ]+|[\x00-\x1f\x7f ]+$")
_BAD_PRINT_CHARS = "print-encoded payload contains a character outside the alphabet"


def encode_print(data: bytes) -> str:
    """``LibDeflate:EncodeForPrint``: LSB-first 6-bit groups, no padding, no escapes."""
    out: list[str] = []
    full = len(data) - len(data) % 3
    for i in range(0, full, 3):
        x2 = data[i + 1]
        # 24-bit little-endian group x1 + x2*256 + x3*65536, emitted as four 6-bit groups.
        out.append(_PRINT_LOW[data[i] | ((x2 & 15) << 8)])
        out.append(_PRINT_HIGH[(x2 >> 4) | (data[i + 2] << 4)])
    cache = 0
    bitlen = 0
    for b in data[full:]:
        cache |= b << bitlen
        bitlen += 8
    while bitlen > 0:
        out.append(_PRINT_ALPHABET[cache & 63])
        cache >>= 6
        bitlen -= 6
    return "".join(out)


def decode_print(text: str) -> bytes:
    """``LibDeflate:DecodeForPrint``; raises :class:`CodecError` instead of returning nil."""
    s = _PRINT_EDGE_JUNK.sub("", text)
    n = len(s)
    if n == 1:
        raise CodecError("invalid print-encoded payload (a single character)")
    try:
        codes = s.encode("ascii").translate(_PRINT_TRANS)
    except UnicodeEncodeError:
        raise CodecError(_BAD_PRINT_CHARS) from None
    if _INVALID in codes:
        raise CodecError(_BAD_PRINT_CHARS)
    out = bytearray()
    full = n - n % 4
    for i in range(0, full, 4):
        cache = codes[i] | (codes[i + 1] << 6) | (codes[i + 2] << 12) | (codes[i + 3] << 18)
        out += cache.to_bytes(3, "little")
    cache = 0
    bitlen = 0
    for c in codes[full:]:
        cache |= c << bitlen
        bitlen += 6
    while bitlen >= 8:  # the fewer than 8 leftover bits are discarded, as in the Lua decoder
        out.append(cache & 0xFF)
        cache >>= 8
        bitlen -= 8
    return bytes(out)


# --------------------------------------------------------------------------- import strings
_ENVELOPE = re.compile(r"^!([FW]A):(\d+)!(.+)$")  # no re.S: interior line breaks must fail
_LEGACY_PREFIX = re.compile(r"^![FW]A:(\d+)!")
# The game trims the pasted string (Lua "%s*") before matching; control characters are
# trimmed too because DecodeForPrint would discard them at the edges anyway.
_EDGE_JUNK = re.compile(r"^[\s\x00-\x1f\x7f]+|[\s\x00-\x1f\x7f]+$")
DEFAULT_PREFIX = "!WA:2!"


def _deflate_raw(data: bytes) -> bytes:
    compressor = zlib.compressobj(9, zlib.DEFLATED, -15)
    return compressor.compress(data) + compressor.flush()


def _inflate_raw(data: bytes) -> bytes:
    # Like the Lua inflater, tolerate trailing bytes after the final block.
    decompressor = zlib.decompressobj(-15)
    try:
        out = decompressor.decompress(data)
    except zlib.error as exc:
        raise CodecError(f"corrupt DEFLATE data: {exc}") from None
    if not decompressor.eof:
        raise CodecError("truncated DEFLATE data")
    return out


def encode_import(data: object, *, prefix: str = DEFAULT_PREFIX, use_cache: bool = True) -> str:
    """Encode a value (normally the ``{m="d", d=..., v=..., s=...}`` envelope) for import."""
    return prefix + encode_print(_deflate_raw(serialize(data, use_cache=use_cache)))


def _version_number(version_text: str) -> int:
    try:
        return int(version_text)
    except ValueError:  # e.g. thousands of digits
        raise CodecError(f"invalid import string version {version_text[:20]!r}...") from None


def decode_import(text: str) -> LTable:
    """Decode a ``!WA:N!`` / ``!FA:N!`` import string (N >= 2) to its top-level table."""
    if not isinstance(text, str):
        raise TypeError(f"decode_import expects a str, got {type(text).__name__}")
    stripped = _EDGE_JUNK.sub("", text)
    match = _ENVELOPE.match(stripped)
    if match is None:
        legacy = _LEGACY_PREFIX.match(stripped)
        if legacy is not None and _version_number(legacy.group(1)) < 2:
            raise CodecError("legacy import string not supported")
        raise CodecError(
            "not a ForeverAuras import string (expected '!WA:2!' or '!FA:2!' followed "
            "by the payload on a single line)"
        )
    if _version_number(match.group(2)) < 2:
        raise CodecError("legacy import string not supported")
    values = deserialize(_inflate_raw(decode_print(match.group(3))))
    if not values or not isinstance(values[0], LTable):
        raise CodecError("import string does not contain a table")
    return values[0]


# --------------------------------------------------------------------------- JSON-compatible form
_CANONICAL_INT = re.compile(r"^(?:0|[1-9][0-9]*)$")


def _check_cycle(value: object, stack: tuple[int, ...]) -> None:
    if id(value) in stack:
        raise CodecError("cyclic tables cannot be represented in JSON")


def _json_key(key: object) -> int | str:
    """Validate a Lua table key for the JSON form (returned unchanged)."""
    if isinstance(key, (bool, BKey)):
        raise CodecError("boolean table keys cannot be represented in JSON")
    if isinstance(key, int):
        if key < 0:
            raise CodecError(f"negative integer table key {key} cannot be represented in JSON")
        return key
    if isinstance(key, str):
        return key
    raise CodecError(f"{type(key).__name__} table keys cannot be represented in JSON")


def _to_jsonable(value: object, stack: tuple[int, ...]) -> object:
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else value
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).decode("utf-8", "surrogateescape")
    if isinstance(value, list):
        _check_cycle(value, stack)
        inner = stack + (id(value),)
        return [_to_jsonable(v, inner) for v in value]
    if isinstance(value, (LTable, dict)):
        _check_cycle(value, stack)
        inner = stack + (id(value),)
        pairs = [
            (_json_key(k), _to_jsonable(v, inner))
            for k, v in (value.h if isinstance(value, LTable) else value).items()
        ]
        keys = [k for k, _ in pairs]
        if (
            keys
            and all(isinstance(k, int) for k in keys)
            and sorted(keys) == list(range(1, len(keys) + 1))
        ):
            by_key = dict(pairs)
            return [by_key[i] for i in range(1, len(keys) + 1)]
        out: dict[str, object] = {}
        for k, v in pairs:
            name = str(k)
            if name in out:
                raise CodecError(
                    f"table has both the number key {name} and the string key {name!r}"
                )
            out[name] = v
        return out
    raise CodecError(f"a value of type {type(value).__name__} cannot be represented in JSON")


def to_jsonable(value: object) -> object:
    """Convert Lua data to JSON-compatible Python data.

    * A table whose keys are exactly the integers ``1..n`` (n >= 1) becomes a
      list.
    * Any other table becomes a dict; integer keys become canonical decimal
      strings, so ``triggers = { {...}, {...}, activeTriggerMode = 1 }`` turns
      into ``{"1": {...}, "2": {...}, "activeTriggerMode": 1}``. String keys
      stay strings, so the string key ``"1"`` and the number key ``1`` in one
      table is an error rather than a silent merge. An empty table becomes
      ``{}``.
    * Strings (bytes) are decoded as UTF-8 with ``surrogateescape`` and integral
      floats (``64.0``) become ints.
    * Boolean or other non-int/non-str keys raise :class:`CodecError`.
    """
    return _to_jsonable(value, ())


def _from_json_key(key: object) -> object:
    if isinstance(key, str):
        return int(key) if _CANONICAL_INT.match(key) else key
    if isinstance(key, int) and not isinstance(key, bool):
        return key
    raise CodecError(f"a dict key of type {type(key).__name__} is not JSON-compatible")


def _from_jsonable(value: object, stack: tuple[int, ...]) -> object:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).decode("utf-8", "surrogateescape")
    if isinstance(value, LTable):
        return value
    if isinstance(value, list):
        _check_cycle(value, stack)
        inner = stack + (id(value),)
        table = LTable()
        for i, v in enumerate(value, 1):
            table.h[i] = _from_jsonable(v, inner)
        return table
    if isinstance(value, dict):
        _check_cycle(value, stack)
        inner = stack + (id(value),)
        table = LTable()
        for k, v in value.items():
            table.h[_from_json_key(k)] = _from_jsonable(v, inner)
        return table
    raise CodecError(f"a value of type {type(value).__name__} is not JSON-compatible")


def from_jsonable(value: object) -> object:
    """Inverse of :func:`to_jsonable`: lists become ``1..n`` tables, dicts become tables.

    Dict keys that are canonical decimal ints (``"1"``, ``"2"``) become integer
    keys, other keys stay strings. Scalars pass through unchanged.
    :func:`from_jsonable` followed by :func:`to_jsonable` reproduces any
    JSON-compatible value, except that an object holding exactly the keys
    ``"1".."n"`` is read as the sequence ``1..n`` and comes back as a list.

    JSON cannot tell the Lua string key ``"1030"`` from the number key ``1030``
    (both are ``"1030"`` in an object), and number keys win. A few public auras
    carry such string keys (``load.itemtypeequipped.multi``,
    ``trigger.formID.multi``); the addon reads those with ``tonumber``/arithmetic,
    so the normalization is harmless there. A string key that is a canonical
    decimal number and must *stay* a string cannot be expressed in this form.
    """
    return _from_jsonable(value, ())
