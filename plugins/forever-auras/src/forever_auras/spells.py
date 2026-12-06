"""Offline spell seed for ForeverAuras.

Auras reference spells by numeric spell ID. This module ships a small seed derived from the
talentsforever.com data export (``https://talentsforever.com/data.json``, CC BY 4.0) and offers
name search over it, so a natural-language request can be resolved to a spell ID without any
network access. ``refresh()`` re-downloads the export and regenerates the seed.

Seed file schema (compact JSON, keys sorted)::

    {
      "source": "https://talentsforever.com/data.json",
      "license": "CC-BY-4.0",
      "attribution": "Data from talentsforever.com (https://talentsforever.com)",
      "generated": "2026-12-05",
      "client_build": "1.60.1.70755",
      "spells": [
        {
          "class": "Druid",
          "name": "Rejuvenation",
          "ids": [774, 1058, 1430],
          "top_id": 1430,
          "ranks": {"1": 774, "2": 1058, "3": 1430},
          "levels": [4, 10, 16],
          "level": 4,
          "school": "Nature"
        }
      ]
    }

There is one record per ``(class, name)``. ``ids`` lists the numbered ranks from lowest to
highest, then the unlabelled entry if there is one, then any labelled variants (``"Passive"``,
``"Turtle"``, ...) by label. ``top_id`` is the id of the highest numbered rank (ids are not
monotonic in the source), or the only id.
``ranks`` maps a rank number to its id and ``levels`` holds the level each rank is learned at,
parallel to ``ranks``. ``level`` is the level of the first rank, or of the single spell.
``variants`` maps a non-rank label to its id, ``aliases`` lists former names and ``school`` is
the spell school. ``ranks``, ``levels``, ``variants``, ``aliases``, ``level`` and ``school`` are
omitted when unknown or empty.
"""

import importlib.metadata
import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import cached_property
from http.client import HTTPException
from pathlib import Path
from typing import Final, TypeAlias

__all__ = [
    "DEFAULT_ATTRIBUTION",
    "DEFAULT_LICENSE",
    "DEFAULT_SEED_PATH",
    "DEFAULT_URL",
    "FUZZY_CUTOFF",
    "LICENSE_URL",
    "PACKAGE_NAME",
    "Seed",
    "SpellRecord",
    "SpellSearchError",
    "build_seed",
    "load_seed",
    "refresh",
    "save_seed",
    "search",
    "serialize_seed",
    "user_agent",
]

PACKAGE_NAME: Final = "forever-auras"
DEFAULT_URL: Final = "https://talentsforever.com/data.json"
DEFAULT_LICENSE: Final = "CC-BY-4.0"
LICENSE_URL: Final = "https://creativecommons.org/licenses/by/4.0/"
DEFAULT_ATTRIBUTION: Final = "Data from talentsforever.com (https://talentsforever.com)"
DEFAULT_SEED_PATH: Final = Path(__file__).resolve().parent / "data" / "spells.json"
FUZZY_CUTOFF: Final = 0.6

_RANK_LABEL: Final = re.compile(r"Rank (\d+)")
_LEVEL_TEXT: Final = re.compile(r"\blevel (\d+)\b")
_CLIENT_BUILD: Final = re.compile(r"(?:game|beta) client (\d+(?:\.\d+)+)")
_WORD: Final = re.compile(r"\w+")

_TIER_EXACT: Final = 5
_TIER_PREFIX: Final = 4
_TIER_WORD_PREFIX: Final = 3
_TIER_SUBSTRING: Final = 2
_TIER_FUZZY: Final = 1
_NAME_MATCH: Final = 1
_ALIAS_MATCH: Final = 0

# (tier, name-or-alias, similarity): larger tuples are better matches.
_Score: TypeAlias = tuple[int, int, float]
_Match: TypeAlias = tuple[int, float]


class SpellSearchError(Exception):
    """A spell seed could not be read, built, downloaded or written."""


@dataclass(frozen=True)
class SpellRecord:
    """One spell of one class, with every spell ID the source knows for it.

    Attributes:
        class_name: Class the spell belongs to, e.g. ``"Mage"``.
        name: English spell name, e.g. ``"Rejuvenation"``.
        ids: Every spell ID: numbered ranks from lowest to highest, the unlabelled entry, then
            labelled variants by label.
        top_id: ID of the highest numbered rank, or the only ID. The default ID to use.
        ranks: ``(rank, id)`` pairs in ascending rank order; empty when the spell has no ranks.
        levels: Level each rank of ``ranks`` is learned at, parallel to ``ranks``; ``None`` where
            the source gives none.
        variants: ``(label, id)`` pairs for entries that are not numbered ranks, sorted by label,
            e.g. ``(("Passive", 674),)``.
        aliases: Former names of the spell (the source's ``was`` field), sorted.
        school: Spell school, e.g. ``"Frost"``; empty when unknown.
        level: Level the first rank, or the single spell, is learned at; ``None`` when unknown.
    """

    class_name: str
    name: str
    ids: tuple[int, ...]
    top_id: int
    ranks: tuple[tuple[int, int], ...] = ()
    levels: tuple[int | None, ...] = ()
    variants: tuple[tuple[str, int], ...] = ()
    aliases: tuple[str, ...] = ()
    school: str = ""
    level: int | None = None


@dataclass(frozen=True)
class Seed:
    """A spell seed: its provenance and its records, sorted by class and name.

    Attributes:
        source: URL the data was taken from.
        generated: Generation date of the source data, e.g. ``"2026-12-05"``; empty if unknown.
        client_build: Game client build of the source data, e.g. ``"1.60.1.70755"``; several
            builds are joined with commas; empty if unknown.
        spells: The records, sorted by class and name.
        license: License of the source data, as the source states it.
        attribution: Credit line required by the license.
    """

    source: str
    generated: str
    client_build: str
    spells: tuple[SpellRecord, ...]
    license: str = DEFAULT_LICENSE
    attribution: str = DEFAULT_ATTRIBUTION

    @cached_property
    def _index(self) -> dict[int, SpellRecord]:
        index: dict[int, SpellRecord] = {}
        for record in self.spells:
            for spell_id in record.ids:
                index.setdefault(spell_id, record)
        return index

    def by_id(self, spell_id: int) -> SpellRecord | None:
        """Return the record that has ``spell_id`` among its ids (any rank), or ``None``.

        A few generic skills (Attack, Dodge, ...) share one ID across classes; the first record
        in seed order wins.
        """
        return self._index.get(spell_id)


# Loaded seeds, keyed by resolved path.
_CACHE: dict[Path, Seed] = {}


def user_agent() -> str:
    """Value of the ``User-Agent`` header sent by :func:`refresh`."""
    try:
        version = importlib.metadata.version(PACKAGE_NAME)
    except importlib.metadata.PackageNotFoundError:
        version = "unknown"
    python = f"{sys.version_info.major}.{sys.version_info.minor}"
    return f"{PACKAGE_NAME}/{version} (Python-urllib/{python})"


def build_seed(data: Mapping[str, object], *, source: str = DEFAULT_URL) -> Seed:
    """Build a :class:`Seed` from a parsed talentsforever.com export.

    ``data`` is the export as decoded from JSON. Its ``spell_desc`` object, keyed
    ``"Class|Spell|Rank"``, is turned into records; the header fields supply the license, the
    attribution, the ``generated`` date and the client build. Entries without an integer ``id``
    are skipped.

    Raises:
        SpellSearchError: If ``spell_desc`` is missing, malformed, or has no entry with an id.
    """
    spell_desc = data.get("spell_desc")
    if not isinstance(spell_desc, Mapping):
        raise SpellSearchError("talentsforever data has no 'spell_desc' object")
    groups: dict[tuple[str, str], list[_Entry]] = {}
    for raw_key, raw_entry in spell_desc.items():
        class_name, name, label = _split_key(raw_key)
        where = f"spell_desc[{raw_key!r}]"
        entry_obj = _need_mapping(raw_entry, where)
        spell_id = _spell_id(entry_obj.get("id"))
        if spell_id is None:
            continue
        groups.setdefault((class_name, name), []).append(
            _Entry(
                label=label,
                spell_id=spell_id,
                level=_level(entry_obj.get("lv")),
                school=_optional_str(entry_obj.get("sc"), f"{where}.sc"),
                alias=_optional_str(entry_obj.get("was"), f"{where}.was"),
            )
        )
    if not groups:
        raise SpellSearchError("talentsforever 'spell_desc' has no entry with a spell id")
    records = tuple(
        _make_record(cls, name, entries) for (cls, name), entries in sorted(groups.items())
    )
    return Seed(
        source=source,
        generated=_header_str(data, "generated"),
        client_build=_client_build(data, spell_desc),
        spells=records,
        license=_header_str(data, "license") or DEFAULT_LICENSE,
        attribution=_header_str(data, "attribution") or DEFAULT_ATTRIBUTION,
    )


def serialize_seed(seed: Seed) -> str:
    """Return ``seed`` as compact JSON text with sorted keys.

    The same seed always gives the same text.
    """
    return json.dumps(_seed_to_obj(seed), sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def load_seed(path: Path | None = None) -> Seed:
    """Load the seed at ``path``, the packaged ``data/spells.json`` by default.

    Seeds are cached per resolved path, so repeated calls return the same object.

    Raises:
        SpellSearchError: If the file cannot be read, is not JSON, or is not a valid seed.
    """
    target = DEFAULT_SEED_PATH if path is None else Path(path)
    key = target.resolve()
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    try:
        text = target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise SpellSearchError(f"could not read spell seed {target}: {exc}") from exc
    seed = _seed_from_text(text, str(target))
    _CACHE[key] = seed
    return seed


def save_seed(seed: Seed, dest: Path | None = None) -> Path:
    """Write ``seed`` to ``dest``, the packaged ``data/spells.json`` by default.

    The text goes to a temporary file in the same directory that then replaces ``dest``, so
    readers never see a half-written seed. Returns the path written.
    """
    target = DEFAULT_SEED_PATH if dest is None else Path(dest)
    _write_atomic(target, serialize_seed(seed).encode("utf-8"))
    _CACHE[target.resolve()] = seed
    return target


def refresh(url: str = DEFAULT_URL, dest: Path | None = None, *, timeout: float = 30.0) -> Seed:
    """Download the talentsforever.com export, rebuild the seed and write it to ``dest``.

    Returns:
        The new seed, which is also what :func:`load_seed` returns for ``dest`` afterwards.

    Raises:
        SpellSearchError: If the download fails or the document is not a usable export. A seed
            already at ``dest`` is left untouched in that case.
    """
    raw = _download(url, timeout)
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise SpellSearchError(f"{url}: response is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise SpellSearchError(f"{url}: response is not a JSON object")
    seed = build_seed(data, source=url)
    save_seed(seed, dest)
    return seed


def search(
    seed: Seed,
    query: str,
    *,
    class_name: str | None = None,
    limit: int = 10,
) -> list[SpellRecord]:
    """Return the records of ``seed`` that match ``query``, best first.

    Matching is case-insensitive and ignores extra whitespace. Each record is scored against its
    name and, slightly lower, its former names (``aliases``). From best to worst, a match is:

    1. exact: the query equals the name;
    2. prefix: the name starts with the query;
    3. word-prefix: a word of the name starts with the query (``"block"`` finds ``Ice Block``);
    4. substring: the query occurs anywhere in the name;
    5. fuzzy: a ``difflib.SequenceMatcher`` similarity of at least :data:`FUZZY_CUTOFF`, tried
       as typed and with spaces removed (``"iceblock"`` finds ``Ice Block``).

    Results are ordered by match kind, then by similarity, then by name, then by ``top_id``.
    ``class_name`` keeps only that class; it is compared case-insensitively, ignoring spaces and
    punctuation (``"mage"``, ``"death knight"`` and ``"DeathKnight"`` all work). At most ``limit``
    records are returned in a new list; an empty query, a non-positive ``limit`` or no match
    gives an empty list. This function never raises.
    """
    wanted = _norm(query)
    if not wanted or limit <= 0:
        return []
    wanted_class = _class_key(class_name) if class_name else ""
    scored: list[tuple[_Score, SpellRecord]] = []
    for record in seed.spells:
        if wanted_class and _class_key(record.class_name) != wanted_class:
            continue
        score = _best_score(wanted, record)
        if score is not None:
            scored.append((score, record))
    scored.sort(key=_result_order)
    return [record for _, record in scored[:limit]]


def _result_order(item: tuple[_Score, SpellRecord]) -> tuple[int, int, float, str, int]:
    score, record = item
    return (-score[0], -score[1], -score[2], record.name.casefold(), record.top_id)


# --- building a seed from the talentsforever.com export -------------------------------------


@dataclass(frozen=True)
class _Entry:
    """One ``spell_desc`` entry: the third part of its key plus the fields the seed keeps."""

    label: str
    spell_id: int
    level: int | None
    school: str
    alias: str


def _split_key(raw_key: object) -> tuple[str, str, str]:
    key = _need_str(raw_key, "spell_desc key")
    parts = key.split("|")
    if len(parts) != 3 or not parts[0] or not parts[1]:
        raise SpellSearchError(f"unexpected spell_desc key {key!r}; expected 'Class|Spell|Rank'")
    class_name, name, label = parts
    return class_name, name, label


def _spell_id(value: object) -> int | None:
    """The entry's ``id`` as an int, or ``None`` when it is missing or not an integer."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value)
    return None


def _level(value: object) -> int | None:
    """The level an entry's ``lv`` field names, e.g. ``"Learned at level 4"``, or ``None``."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        match = _LEVEL_TEXT.search(value)
        if match:
            return int(match.group(1))
    return None


def _client_build(data: Mapping[str, object], spell_desc: Mapping[object, object]) -> str:
    """Client build of the export.

    Taken from an explicit ``client build`` field when the export has one, else from the build
    each class spellbook was read from, else from the builds named in the ``src`` of the spell
    entries. Several builds are joined with commas; empty when none is known.
    """
    for key in ("client build", "client_build"):
        value = data.get(key)
        if isinstance(value, str) and value:
            return value
    builds: set[str] = set()
    spellbooks = data.get("spellbooks")
    if isinstance(spellbooks, Mapping):
        for book in spellbooks.values():
            if isinstance(book, Mapping):
                build = book.get("build")
                if isinstance(build, str) and build:
                    builds.add(build)
    if not builds:
        for entry in spell_desc.values():
            if isinstance(entry, Mapping):
                src = entry.get("src")
                if isinstance(src, str):
                    builds.update(_CLIENT_BUILD.findall(src))
    return ",".join(sorted(builds))


def _make_record(class_name: str, name: str, entries: list[_Entry]) -> SpellRecord:
    ranked: list[tuple[int, _Entry]] = []
    others: list[_Entry] = []  # labelled entries that are not numbered ranks
    plain: list[_Entry] = []  # entries without a label
    for entry in entries:
        match = _RANK_LABEL.fullmatch(entry.label)
        if match:
            ranked.append((int(match.group(1)), entry))
        elif entry.label:
            others.append(entry)
        else:
            plain.append(entry)
    ranked.sort(key=lambda item: (item[0], item[1].spell_id))
    others.sort(key=lambda entry: entry.label)
    plain.sort(key=lambda entry: entry.spell_id)
    ordered = [entry for _, entry in ranked] + plain + others
    if len({rank for rank, _ in ranked}) != len(ranked):
        raise SpellSearchError(f"{class_name}|{name} has two entries for the same rank")

    ids: list[int] = []
    for entry in ordered:
        if entry.spell_id not in ids:
            ids.append(entry.spell_id)

    return SpellRecord(
        class_name=class_name,
        name=name,
        ids=tuple(ids),
        top_id=ranked[-1][1].spell_id if ranked else ids[0],
        ranks=tuple((rank, entry.spell_id) for rank, entry in ranked),
        levels=tuple(entry.level for _, entry in ranked),
        variants=tuple((entry.label, entry.spell_id) for entry in others),
        aliases=tuple(sorted({entry.alias for entry in ordered if entry.alias})),
        school=next((entry.school for entry in ordered if entry.school), ""),
        level=ordered[0].level,
    )


# --- seed JSON ------------------------------------------------------------------------------


def _seed_to_obj(seed: Seed) -> dict[str, object]:
    return {
        "source": seed.source,
        "license": seed.license,
        "attribution": seed.attribution,
        "generated": seed.generated,
        "client_build": seed.client_build,
        "spells": [_record_to_obj(record) for record in seed.spells],
    }


def _record_to_obj(record: SpellRecord) -> dict[str, object]:
    obj: dict[str, object] = {
        "class": record.class_name,
        "name": record.name,
        "ids": list(record.ids),
        "top_id": record.top_id,
    }
    if record.ranks:
        obj["ranks"] = {str(rank): spell_id for rank, spell_id in record.ranks}
        if any(level is not None for level in record.levels):
            obj["levels"] = list(record.levels)
    if record.variants:
        obj["variants"] = dict(record.variants)
    if record.aliases:
        obj["aliases"] = list(record.aliases)
    if record.school:
        obj["school"] = record.school
    if record.level is not None:
        obj["level"] = record.level
    return obj


def _seed_from_text(text: str, origin: str) -> Seed:
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise SpellSearchError(f"{origin} is not valid JSON: {exc}") from exc
    return _seed_from_obj(data, origin)


def _seed_from_obj(data: object, origin: str) -> Seed:
    root = _need_mapping(data, origin)
    spells = root.get("spells")
    if not isinstance(spells, list):
        raise SpellSearchError(f"{origin}: 'spells' must be an array")
    return Seed(
        source=_need_str(root.get("source"), f"{origin}: 'source'"),
        generated=_need_str(root.get("generated"), f"{origin}: 'generated'"),
        client_build=_need_str(root.get("client_build"), f"{origin}: 'client_build'"),
        spells=tuple(
            _record_from_obj(item, f"{origin}: spells[{index}]")
            for index, item in enumerate(spells)
        ),
        license=_need_str(root.get("license"), f"{origin}: 'license'"),
        attribution=_need_str(root.get("attribution"), f"{origin}: 'attribution'"),
    )


def _record_from_obj(data: object, where: str) -> SpellRecord:
    obj = _need_mapping(data, where)
    ids = _int_list(obj.get("ids"), f"{where}: 'ids'")
    if not ids:
        raise SpellSearchError(f"{where}: 'ids' must not be empty")
    ranks = _rank_map(obj.get("ranks", {}), f"{where}: 'ranks'")
    levels = _level_list(obj.get("levels", [None] * len(ranks)), len(ranks), f"{where}: 'levels'")
    aliases = obj.get("aliases", [])
    if not isinstance(aliases, list):
        raise SpellSearchError(f"{where}: 'aliases' must be an array")
    level = obj.get("level")
    return SpellRecord(
        class_name=_need_str(obj.get("class"), f"{where}: 'class'"),
        name=_need_str(obj.get("name"), f"{where}: 'name'"),
        ids=ids,
        top_id=_need_int(obj.get("top_id"), f"{where}: 'top_id'"),
        ranks=ranks,
        levels=levels,
        variants=_label_map(obj.get("variants", {}), f"{where}: 'variants'"),
        aliases=tuple(_need_str(alias, f"{where}: 'aliases' item") for alias in aliases),
        school=_optional_str(obj.get("school"), f"{where}: 'school'"),
        level=None if level is None else _need_int(level, f"{where}: 'level'"),
    )


# --- validation helpers ---------------------------------------------------------------------


def _type_name(value: object) -> str:
    return "null" if value is None else type(value).__name__


def _need_mapping(value: object, what: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise SpellSearchError(f"{what} must be a JSON object, got {_type_name(value)}")
    return value


def _need_str(value: object, what: str) -> str:
    if not isinstance(value, str):
        raise SpellSearchError(f"{what} must be a string, got {_type_name(value)}")
    return value


def _optional_str(value: object, what: str) -> str:
    return "" if value is None else _need_str(value, what)


def _need_int(value: object, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise SpellSearchError(f"{what} must be an integer, got {_type_name(value)}")
    return value


def _header_str(data: Mapping[str, object], key: str) -> str:
    value = data.get(key)
    return "" if value is None else _need_str(value, f"talentsforever {key!r}")


def _int_list(value: object, what: str) -> tuple[int, ...]:
    if not isinstance(value, list):
        raise SpellSearchError(f"{what} must be an array of integers, got {_type_name(value)}")
    return tuple(_need_int(item, what) for item in value)


def _rank_map(value: object, what: str) -> tuple[tuple[int, int], ...]:
    """Read ``{"1": 774, ...}`` as ``((1, 774), ...)`` in ascending rank order."""
    ranks: list[tuple[int, int]] = []
    for key, item in _need_mapping(value, what).items():
        if not (isinstance(key, str) and key.strip().isdigit()):
            raise SpellSearchError(f"{what} keys must be rank numbers, got {key!r}")
        ranks.append((int(key), _need_int(item, what)))
    return tuple(sorted(ranks))


def _label_map(value: object, what: str) -> tuple[tuple[str, int], ...]:
    """Read ``{"Turtle": 28271, ...}`` as ``(("Turtle", 28271), ...)`` sorted by label."""
    labels: list[tuple[str, int]] = []
    for key, item in _need_mapping(value, what).items():
        labels.append((_need_str(key, f"{what} key"), _need_int(item, what)))
    return tuple(sorted(labels))


def _level_list(value: object, rank_count: int, what: str) -> tuple[int | None, ...]:
    if not isinstance(value, list):
        raise SpellSearchError(f"{what} must be an array, got {_type_name(value)}")
    levels = tuple(None if item is None else _need_int(item, what) for item in value)
    if len(levels) != rank_count:
        raise SpellSearchError(f"{what} must have one item per rank, got {len(levels)}")
    return levels


# --- file and network access ----------------------------------------------------------------


def _write_atomic(dest: Path, payload: bytes) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        mode = dest.stat().st_mode & 0o777
    except OSError:
        mode = 0o644
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dest.name}.", suffix=".tmp", dir=dest.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _download(url: str, timeout: float) -> bytes:
    try:
        request = urllib.request.Request(
            url, headers={"User-Agent": user_agent(), "Accept": "application/json"}
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload: bytes = response.read()
    except urllib.error.HTTPError as exc:
        raise SpellSearchError(f"HTTP {exc.code} {exc.reason} while fetching {url}") from exc
    except (urllib.error.URLError, HTTPException, OSError, ValueError) as exc:
        raise SpellSearchError(f"could not fetch {url}: {exc}") from exc
    return payload


# --- search ---------------------------------------------------------------------------------


def _norm(text: str) -> str:
    return " ".join(text.casefold().split())


def _class_key(text: str) -> str:
    return "".join(char for char in text.casefold() if char.isalnum())


def _match(query: str, name: str) -> _Match | None:
    """Tier and similarity of an already normalised ``query`` against a normalised ``name``.

    ``None`` when the query does not match the name at all.
    """
    similarity = SequenceMatcher(None, query, name).ratio()
    if name == query:
        return _TIER_EXACT, similarity
    if name.startswith(query):
        return _TIER_PREFIX, similarity
    if any(word.startswith(query) for word in _WORD.findall(name)):
        return _TIER_WORD_PREFIX, similarity
    if query in name:
        return _TIER_SUBSTRING, similarity
    squashed = SequenceMatcher(None, query.replace(" ", ""), name.replace(" ", "")).ratio()
    fuzzy = max(similarity, squashed)
    if fuzzy >= FUZZY_CUTOFF:
        return _TIER_FUZZY, fuzzy
    return None


def _best_score(query: str, record: SpellRecord) -> _Score | None:
    """Best score of ``query`` over the record's name and aliases.

    A match on the name beats a match of the same kind on an alias.
    """
    candidates: list[_Score] = []
    name_match = _match(query, _norm(record.name))
    if name_match is not None:
        candidates.append((_NAME_MATCH, *name_match))
    for alias in record.aliases:
        alias_match = _match(query, _norm(alias))
        if alias_match is not None:
            candidates.append((_ALIAS_MATCH, *alias_match))
    return max(candidates) if candidates else None
