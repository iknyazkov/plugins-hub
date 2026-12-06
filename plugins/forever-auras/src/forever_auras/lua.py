"""Render JSON-compatible Python data as Lua 5.1 table literals.

The companion addon reads Lua data files, so Python data is turned into source
text that ``loadstring`` (Lua 5.1, as in the game client and LuaJIT) loads
directly. Every entry is written with an explicit key (``[1] = v`` /
``["key"] = v``), keys are sorted for determinism, and anything Lua cannot
express (``None``, boolean or non-positive-integer keys, infinities, NaN)
raises :class:`ValueError` instead of being silently dropped.
"""

import math

__all__ = ["lua_string", "to_lua_literal"]


def lua_string(s: str) -> str:
    """Render ``s`` as a double-quoted Lua string literal.

    ``\\\\`` and ``\\"`` are escaped, newline / carriage return / tab become
    ``\\n`` / ``\\r`` / ``\\t``; every other byte outside printable ASCII (after
    UTF-8 encoding) becomes a three-digit decimal escape such as ``\\195``.
    """
    try:
        data = s.encode("utf-8", "surrogateescape")
    except UnicodeEncodeError as exc:
        raise ValueError(
            "string contains an unpaired surrogate that cannot be encoded as UTF-8"
        ) from exc
    out = ['"']
    for byte in data:
        if byte == 0x22:  # "
            out.append('\\"')
        elif byte == 0x5C:  # backslash
            out.append("\\\\")
        elif byte == 0x0A:
            out.append("\\n")
        elif byte == 0x0D:
            out.append("\\r")
        elif byte == 0x09:
            out.append("\\t")
        elif 0x20 <= byte <= 0x7E:
            out.append(chr(byte))
        else:
            out.append(f"\\{byte:03d}")
    out.append('"')
    return "".join(out)


def _number_text(x: float) -> str:
    if not math.isfinite(x):
        raise ValueError(f"{x!r} cannot be written to Lua: infinities and NaN have no literal")
    text = repr(x)
    return text if ("." in text or "e" in text) else text + ".0"


def _sorted_entries(table: dict[object, object]) -> list[tuple[object, str]]:
    """Table keys as ``(key, rendered key)``: positive ints ascending, then strings."""
    ints: list[int] = []
    strs: list[str] = []
    for k in table:
        if isinstance(k, bool):
            raise ValueError(f"boolean key {k!r} cannot be written to Lua")
        if isinstance(k, int):
            if k < 1:
                raise ValueError(
                    f"integer key {k} cannot be written to Lua: only positive integers"
                )
            ints.append(k)
        elif isinstance(k, str):
            strs.append(k)
        else:
            raise ValueError(f"a key of type {type(k).__name__} cannot be written to Lua")
    int_keys: list[tuple[object, str]] = [(k, f"[{k}]") for k in sorted(ints)]
    str_keys: list[tuple[object, str]] = [(k, f"[{lua_string(k)}]") for k in sorted(strs)]
    return int_keys + str_keys


def _wrap(entries: list[str], indent: int, level: int) -> str:
    if not entries:
        return "{}"
    if indent == 0:
        return "{" + " ".join(entries) + "}"
    pad = " " * (indent * level)
    inner_pad = pad + (" " * indent)
    return "{\n" + inner_pad + ("\n" + inner_pad).join(entries) + "\n" + pad + "}"


def _render(value: object, indent: int, level: int, stack: tuple[int, ...]) -> str:
    if value is None:
        raise ValueError("None cannot be written to Lua: nil cannot be stored in a table")
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return _number_text(value)
    if isinstance(value, str):
        return lua_string(value)
    if id(value) in stack:
        raise ValueError("cyclic data cannot be written to Lua")
    inner = stack + (id(value),)
    if isinstance(value, list):
        entries = [
            f"[{i}] = {_render(v, indent, level + 1, inner)}," for i, v in enumerate(value, 1)
        ]
    elif isinstance(value, dict):
        entries = [
            f"{text} = {_render(value[k], indent, level + 1, inner)},"
            for k, text in _sorted_entries(value)
        ]
    else:
        raise ValueError(f"a value of type {type(value).__name__} cannot be written to Lua")
    return _wrap(entries, indent, level)


def to_lua_literal(value: object, *, indent: int = 0) -> str:
    """Render JSON-compatible data (dict / list / str / int / float / bool) as a Lua literal.

    ``indent`` is the number of spaces per nesting level; ``0`` writes a single
    line. Scalars render as plain literals (``64``, ``0.5``, ``"text"``), lists
    and dicts as ``{ ... }`` with explicit keys. ``None`` anywhere raises
    :class:`ValueError`. Two calls with equal data produce identical text.
    """
    if indent < 0:
        raise ValueError("indent must be zero or positive")
    return _render(value, indent, 0, ())
