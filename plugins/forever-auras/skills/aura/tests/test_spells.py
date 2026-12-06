"""Tests for forever_auras.spells: seed building, search, loading and refresh."""

import email.message
import json
import urllib.error
import urllib.request
from io import BytesIO
from pathlib import Path

import pytest

from forever_auras.spells import (
    DEFAULT_SEED_PATH,
    DEFAULT_URL,
    Seed,
    SpellRecord,
    SpellSearchError,
    build_seed,
    load_seed,
    refresh,
    save_seed,
    search,
    serialize_seed,
    user_agent,
)

FIXTURE = Path(__file__).parent / "fixtures" / "talentsforever-sample.json"

# Every kind of match for one query: exact, prefix, two word-prefixes, substring and a miss.
RANKING_EXPORT: dict[str, object] = {
    "spell_desc": {
        "Warrior|Alpha|": {"id": 1},
        "Warrior|Alpha Strike|Rank 1": {"id": 2},
        "Warrior|Beta Alpha|": {"id": 3},
        "Warrior|Gamma Alpha One|": {"id": 4},
        "Warrior|Xalphax|": {"id": 5},
        "Warrior|Zebra|": {"id": 6},
    }
}


@pytest.fixture(scope="module")
def sample() -> dict[str, object]:
    data: dict[str, object] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return data


@pytest.fixture(scope="module")
def sample_seed(sample: dict[str, object]) -> Seed:
    return build_seed(sample)


@pytest.fixture(scope="session")
def shipped() -> Seed:
    return load_seed()


def _names(
    seed: Seed, query: str, *, class_name: str | None = None, limit: int = 10
) -> list[tuple[str, str]]:
    return [
        (record.class_name, record.name)
        for record in search(seed, query, class_name=class_name, limit=limit)
    ]


def _record(seed: Seed, class_name: str, name: str) -> SpellRecord:
    for record in seed.spells:
        if record.class_name == class_name and record.name == name:
            return record
    raise AssertionError(f"{class_name}|{name} is not in the seed")


def _spell_obj(record: SpellRecord) -> dict[str, object]:
    """The JSON object ``serialize_seed`` writes for one record."""
    parsed: object = json.loads(serialize_seed(Seed("s", "g", "b", (record,))))
    assert isinstance(parsed, dict)
    spells: object = parsed["spells"]
    assert isinstance(spells, list) and len(spells) == 1
    spell: object = spells[0]
    assert isinstance(spell, dict)
    return spell


def _object_keys_sorted(pairs: list[tuple[str, object]]) -> dict[str, object]:
    keys = [key for key, _ in pairs]
    assert keys == sorted(keys)
    return dict(pairs)


# --- build_seed --------------------------------------------------------------------------------


def test_build_seed_header(sample: dict[str, object], sample_seed: Seed) -> None:
    assert sample_seed.source == DEFAULT_URL
    assert sample_seed.generated == "2026-12-05"
    assert sample_seed.client_build == "1.60.1.70755"  # the export has no top-level build
    assert sample_seed.license == "CC-BY-4.0"
    assert sample_seed.attribution == "Data from talentsforever.com (https://talentsforever.com)"
    assert build_seed(sample, source="https://example.org/data.json").source == (
        "https://example.org/data.json"
    )


def test_build_seed_groups_ranks(sample_seed: Seed) -> None:
    record = _record(sample_seed, "Druid", "Rejuvenation")
    assert record.class_name == "Druid"
    assert record.name == "Rejuvenation"
    assert record.ids == (774, 1058, 1430)
    assert record.ranks == ((1, 774), (2, 1058), (3, 1430))
    assert record.levels == (4, 10, 16)
    assert record.level == 4
    assert record.top_id == 1430
    assert record.school == "Nature"
    assert record.variants == () and record.aliases == ()
    assert len(sample_seed.spells) == 16  # 31 entries, grouped by class and name


def test_build_seed_top_id_is_highest_rank_not_largest_id(sample_seed: Seed) -> None:
    record = _record(sample_seed, "Paladin", "Hammer of Wrath")
    assert record.ids == (24275, 24274, 24239)
    assert max(record.ids) == 24275
    assert record.top_id == 24239
    assert record.ranks == ((1, 24275), (2, 24274), (3, 24239))
    assert record.levels == (44, 52, 60)


def test_build_seed_single_spell(sample_seed: Seed) -> None:
    record = _record(sample_seed, "Mage", "Ice Block")
    assert record.ids == (11958,)
    assert record.top_id == 11958
    assert record.ranks == () and record.levels == ()
    assert record.variants == () and record.aliases == ()
    assert record.school == "Frost"
    assert record.level == 25
    single_rank = _record(sample_seed, "Paladin", "Blessing of Might")
    assert single_rank.ids == (19740,) and single_rank.ranks == ((1, 19740),)


def test_build_seed_skips_entries_without_integer_id(sample_seed: Seed) -> None:
    names = {(record.class_name, record.name) for record in sample_seed.spells}
    assert ("Rogue", "Pick Lock") not in names
    assert ("Mage", "Comprehend Scroll") not in names
    # Integer strings are accepted; anything else counts as missing.
    export: dict[str, object] = {
        "spell_desc": {
            "Mage|As Text|": {"id": "42"},
            "Mage|As Float|": {"id": 7.5},
            "Mage|As Bool|": {"id": True},
            "Mage|Missing|": {},
        }
    }
    seed = build_seed(export)
    assert [(r.name, r.ids) for r in seed.spells] == [("As Text", (42,))]


def test_build_seed_labelled_variants(sample_seed: Seed) -> None:
    polymorph = _record(sample_seed, "Mage", "Polymorph")
    assert polymorph.ranks == ((1, 118), (2, 12824))
    assert polymorph.variants == (("Pig", 28272), ("Turtle", 28271))
    assert polymorph.ids == (118, 12824, 28272, 28271)
    assert polymorph.top_id == 12824  # rank 2, not one of the larger variant ids
    passive = _record(sample_seed, "Hunter", "Dual Wield")
    assert passive.ids == (674,) and passive.variants == (("Passive", 674),)
    assert passive.ranks == () and passive.level is None and passive.school == ""
    shapeshift = _record(sample_seed, "Druid", "Bear Form")
    assert shapeshift.variants == (("Shapeshift", 5487),) and shapeshift.level == 10


def test_build_seed_former_names_become_aliases(sample_seed: Seed) -> None:
    bane = _record(sample_seed, "Warlock", "Bane of Agony")
    assert bane.aliases == ("Curse of Agony",)
    assert bane.ids == (980, 1014) and bane.top_id == 1014
    assert _record(sample_seed, "Warlock", "Bane of Doom").aliases == ("Curse of Doom",)


def test_build_seed_is_sorted_and_deterministic(sample: dict[str, object]) -> None:
    first = build_seed(sample)
    second = build_seed(sample)
    assert serialize_seed(first) == serialize_seed(second)
    keys = [(record.class_name, record.name) for record in first.spells]
    assert keys == sorted(keys)
    assert len(keys) == len(set(keys))


def test_build_seed_rejects_unusable_exports() -> None:
    with pytest.raises(SpellSearchError, match="spell_desc"):
        build_seed({"generated": "2026-12-05"})
    with pytest.raises(SpellSearchError, match="spell_desc"):
        build_seed({"spell_desc": []})
    with pytest.raises(SpellSearchError, match="no entry with a spell id"):
        build_seed({"spell_desc": {"Mage|Gone|": {"id": None}}})
    with pytest.raises(SpellSearchError, match="Class\\|Spell\\|Rank"):
        build_seed({"spell_desc": {"Mage|No Label": {"id": 1}}})
    with pytest.raises(SpellSearchError, match="JSON object"):
        build_seed({"spell_desc": {"Mage|Null|": None}})
    with pytest.raises(SpellSearchError, match="generated"):
        build_seed({"spell_desc": {"Mage|X|": {"id": 1}}, "generated": 20261205})
    with pytest.raises(SpellSearchError, match="same rank"):
        build_seed({"spell_desc": {"Mage|X|Rank 1": {"id": 1}, "Mage|X|Rank 01": {"id": 2}}})


def test_build_seed_orders_ranks_plain_entry_and_variants() -> None:
    export: dict[str, object] = {
        "spell_desc": {
            "Mage|Form|Turtle": {"id": 30, "sc": "Arcane"},
            "Mage|Form|": {"id": 20, "lv": "Learned at level 10"},
            "Mage|Form|Rank 1": {"id": 10, "lv": "Learned at level 4", "sc": "Frost"},
            "Mage|Form|Rank 2": {"id": 11, "lv": "Learned at level 4"},  # same level is fine
        }
    }
    (record,) = build_seed(export).spells
    assert record.ids == (10, 11, 20, 30)
    assert record.top_id == 11
    assert record.ranks == ((1, 10), (2, 11))
    assert record.levels == (4, 4)
    assert record.variants == (("Turtle", 30),)
    assert record.level == 4 and record.school == "Frost"
    assert _spell_obj(record) == {
        "class": "Mage",
        "name": "Form",
        "ids": [10, 11, 20, 30],
        "top_id": 11,
        "ranks": {"1": 10, "2": 11},
        "levels": [4, 4],
        "variants": {"Turtle": 30},
        "school": "Frost",
        "level": 4,
    }


def test_build_seed_client_build_fallbacks() -> None:
    export: dict[str, object] = {
        "spell_desc": {
            "Mage|Fireball|Rank 1": {"id": 1, "src": "game client 1.60.1.70755"},
            "Mage|Frostbolt|": {"id": 2, "src": "beta client 1.60.1.70170, spell 2"},
            "Mage|Arcane Brilliance|": {"id": 3, "src": "Read in game, 17 Sep 2026"},
        }
    }
    assert build_seed(export).client_build == "1.60.1.70170,1.60.1.70755"
    export["spellbooks"] = {"Mage": {"build": "1.60.1.70000"}}
    assert build_seed(export).client_build == "1.60.1.70000"
    export["client build"] = "9.9.9"
    assert build_seed(export).client_build == "9.9.9"
    del export["spellbooks"]
    assert build_seed(export).client_build == "9.9.9"
    assert build_seed({"spell_desc": {"Mage|X|": {"id": 1}}}).client_build == ""


# --- serialize_seed, load_seed ----------------------------------------------------------------


def test_serialize_seed_is_compact_with_sorted_keys(sample_seed: Seed) -> None:
    text = serialize_seed(sample_seed)
    assert "\n" not in text and "\t" not in text
    assert text == json.dumps(json.loads(text), sort_keys=True, separators=(",", ":"))
    parsed: object = json.loads(text, object_pairs_hook=_object_keys_sorted)
    assert isinstance(parsed, dict)
    assert set(parsed) == {
        "source",
        "license",
        "attribution",
        "generated",
        "client_build",
        "spells",
    }
    spells: object = parsed["spells"]
    assert isinstance(spells, list) and spells
    first: object = spells[0]
    assert isinstance(first, dict)
    assert first == {
        "class": "Druid",
        "name": "Bear Form",
        "ids": [5487],
        "top_id": 5487,
        "variants": {"Shapeshift": 5487},
        "school": "Physical",
        "level": 10,
    }
    assert _spell_obj(_record(sample_seed, "Druid", "Rejuvenation")) == {
        "class": "Druid",
        "name": "Rejuvenation",
        "ids": [774, 1058, 1430],
        "top_id": 1430,
        "ranks": {"1": 774, "2": 1058, "3": 1430},
        "levels": [4, 10, 16],
        "school": "Nature",
        "level": 4,
    }
    assert _spell_obj(_record(sample_seed, "Priest", "Attack")) == {
        "class": "Priest",
        "name": "Attack",
        "ids": [6603],
        "top_id": 6603,
    }


def test_seed_round_trips_through_file(sample_seed: Seed, tmp_path: Path) -> None:
    path = tmp_path / "seed.json"
    assert save_seed(sample_seed, path) == path
    assert path.read_bytes() == serialize_seed(sample_seed).encode("utf-8")
    loaded = load_seed(path)
    assert loaded == sample_seed
    assert load_seed(path) is loaded  # cached per path
    assert load_seed(tmp_path / "seed.json") is loaded
    rewritten = tmp_path / "sub" / "dir" / "seed.json"
    save_seed(sample_seed, rewritten)
    assert load_seed(rewritten) == sample_seed


def test_load_seed_reports_bad_files(tmp_path: Path) -> None:
    with pytest.raises(SpellSearchError, match="could not read spell seed"):
        load_seed(tmp_path / "missing.json")
    (tmp_path / "broken.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(SpellSearchError, match="not valid JSON"):
        load_seed(tmp_path / "broken.json")
    header = {"source": "s", "license": "l", "attribution": "a", "generated": "g"}
    incomplete = json.dumps({**header, "spells": []})
    (tmp_path / "incomplete.json").write_text(incomplete, encoding="utf-8")
    with pytest.raises(SpellSearchError, match="client_build"):
        load_seed(tmp_path / "incomplete.json")
    record = {"class": "Mage", "name": "X", "ids": [], "top_id": 1}
    (tmp_path / "wrong.json").write_text(
        json.dumps({**header, "client_build": "b", "spells": [record]}), encoding="utf-8"
    )
    with pytest.raises(SpellSearchError, match="ids"):
        load_seed(tmp_path / "wrong.json")
    (tmp_path / "empty.json").write_text(
        json.dumps({**header, "client_build": "b", "spells": []}), encoding="utf-8"
    )
    empty = load_seed(tmp_path / "empty.json")
    assert empty.spells == () and empty.by_id(1) is None and search(empty, "x") == []


# --- search -----------------------------------------------------------------------------------


def test_search_exact_beats_prefix_beats_substring() -> None:
    seed = build_seed(RANKING_EXPORT)
    assert _names(seed, "alpha") == [
        ("Warrior", "Alpha"),  # exact
        ("Warrior", "Alpha Strike"),  # prefix
        ("Warrior", "Beta Alpha"),  # word-prefix, then by name
        ("Warrior", "Gamma Alpha One"),  # word-prefix
        ("Warrior", "Xalphax"),  # substring
    ]
    assert _names(seed, "ALPHA") == _names(seed, "alpha")  # case-insensitive
    assert _names(seed, "  alpha  ") == _names(seed, "alpha")  # whitespace-insensitive
    assert [record.top_id for record in search(seed, "alpha")] == [1, 2, 3, 4, 5]


def test_search_fuzzy_matches_typos(sample_seed: Seed) -> None:
    assert _names(sample_seed, "iceblock") == [("Mage", "Ice Block")]
    assert _names(sample_seed, "ice barrer") == [("Mage", "Ice Barrier")]
    assert _names(sample_seed, "Ice Barrier") == [("Mage", "Ice Barrier")]
    assert _names(sample_seed, "ice") == [("Mage", "Ice Block"), ("Mage", "Ice Barrier")]
    assert _names(sample_seed, "block") == [("Mage", "Ice Block")]  # word-prefix
    assert _names(sample_seed, "polymorph turtle") == [("Mage", "Polymorph")]
    assert _names(sample_seed, "zzzz") == []


def test_search_class_filter(sample_seed: Seed) -> None:
    assert _names(sample_seed, "charge") == [("Warrior", "Charge"), ("Hunter", "Charge")]
    assert _names(sample_seed, "charge", class_name="hunter") == [("Hunter", "Charge")]
    assert _names(sample_seed, "CHARGE", class_name="Warrior") == [("Warrior", "Charge")]
    assert _names(sample_seed, "charge", class_name="  HuNtEr  ") == [("Hunter", "Charge")]
    assert _names(sample_seed, "charge", class_name="death knight") == []
    assert _names(sample_seed, "charge", class_name="") == _names(sample_seed, "charge")
    assert _names(sample_seed, "dual wield", class_name="warrior") == [("Warrior", "Dual Wield")]


def test_search_empty_query_and_limits(sample_seed: Seed) -> None:
    assert search(sample_seed, "") == []
    assert search(sample_seed, "   ") == []
    assert search(sample_seed, "charge", limit=0) == []
    assert search(sample_seed, "charge", limit=-1) == []
    assert len(search(sample_seed, "charge", limit=1)) == 1
    assert len(search(sample_seed, "charge", limit=99)) == 2


def test_search_stable_ordering_and_fresh_list(sample_seed: Seed) -> None:
    # Same name, same id, same score: the tie is broken by seed order (class, name).
    assert _names(sample_seed, "attack") == [("Priest", "Attack"), ("Warrior", "Attack")]
    first = search(sample_seed, "charge")
    second = search(sample_seed, "charge")
    assert first == second and first is not second
    first.clear()
    assert len(second) == 2
    assert isinstance(first, list)


def test_search_former_names(sample_seed: Seed) -> None:
    # An exact hit on a former name comes first; "Curse of Doom" (alias) is a fuzzy second.
    assert _names(sample_seed, "curse of agony") == [
        ("Warlock", "Bane of Agony"),
        ("Warlock", "Bane of Doom"),
    ]
    export: dict[str, object] = {
        "spell_desc": {
            "Warlock|Bane of Agony|Rank 1": {"id": 1, "was": "Curse of Agony"},
            "Warlock|Curse of Agony|": {"id": 2},
        }
    }
    seed = build_seed(export)
    # A real name beats a former name with the same match.
    assert _names(seed, "curse of agony") == [
        ("Warlock", "Curse of Agony"),
        ("Warlock", "Bane of Agony"),
    ]


def test_search_never_raises(sample_seed: Seed, shipped: Seed) -> None:
    for query in ["", " ", "|", "(()", "\x00", "😀", "a" * 1000, "ice block|Rank 1"]:
        for seed in (sample_seed, shipped):
            results = search(seed, query, class_name=None, limit=5)
            assert isinstance(results, list)
            assert search(seed, query, class_name="nosuchclass") == []
    assert search(Seed("s", "g", "b", ()), "anything") == []


# --- by_id ------------------------------------------------------------------------------------


def test_by_id(sample_seed: Seed) -> None:
    rejuvenation = _record(sample_seed, "Druid", "Rejuvenation")
    assert sample_seed.by_id(774) is rejuvenation
    assert sample_seed.by_id(1430) is rejuvenation
    assert sample_seed.by_id(11958) == _record(sample_seed, "Mage", "Ice Block")
    assert sample_seed.by_id(28271) == _record(sample_seed, "Mage", "Polymorph")
    assert sample_seed.by_id(6603) == _record(sample_seed, "Priest", "Attack")  # first wins
    assert sample_seed.by_id(674) == _record(sample_seed, "Hunter", "Dual Wield")
    assert sample_seed.by_id(1) is None
    assert sample_seed.by_id(0) is None


# --- the shipped seed -------------------------------------------------------------------------


def test_shipped_seed_loads_and_is_consistent(shipped: Seed) -> None:
    # The export has ~1761 distinct ids but only ~578 class/name groups; records are grouped.
    assert len(shipped.spells) >= 500
    ids = {spell_id for record in shipped.spells for spell_id in record.ids}
    assert len(ids) >= 1700
    assert shipped.source == DEFAULT_URL
    assert shipped.license
    assert shipped.attribution == "Data from talentsforever.com (https://talentsforever.com)"
    assert shipped.generated and shipped.client_build
    keys = [(record.class_name, record.name) for record in shipped.spells]
    assert keys == sorted(keys)
    assert len(keys) == len(set(keys))
    for record in shipped.spells:
        assert record.ids and record.top_id in record.ids
        assert len(set(record.ids)) == len(record.ids)
        assert record.ids[0] > 0
        if record.ranks:
            ranks = [rank for rank, _ in record.ranks]
            assert ranks == sorted(ranks) and len(set(ranks)) == len(ranks)
            assert len(record.levels) == len(record.ranks)
            assert record.top_id == record.ranks[-1][1]
            assert record.level == record.levels[0]
        else:
            assert record.levels == () and record.top_id == record.ids[0]
        for spell_id in record.ids:
            owner = shipped.by_id(spell_id)
            assert owner is not None and spell_id in owner.ids
    assert any(record.top_id != max(record.ids) for record in shipped.spells)


def test_shipped_seed_matches_shipped_bytes(shipped: Seed) -> None:
    text = serialize_seed(shipped)
    assert text.encode("utf-8") == DEFAULT_SEED_PATH.read_bytes()
    assert "\n" not in text
    assert len(text) < 150 * 1024
    assert load_seed(Path(DEFAULT_SEED_PATH)) is shipped


def test_shipped_seed_search(shipped: Seed) -> None:
    assert _names(shipped, "ice block")[:1] == [("Mage", "Ice Block")]
    assert _names(shipped, "iceblock")[:1] == [("Mage", "Ice Block")]
    assert _names(shipped, "ice barrer")[:1] == [("Mage", "Ice Barrier")]
    assert _names(shipped, "rejuvination")[:1] == [("Druid", "Rejuvenation")]
    assert _names(shipped, "curse of agony")[:1] == [("Warlock", "Bane of Agony")]
    assert _names(shipped, "charge", class_name="warrior") == [("Warrior", "Charge")]
    assert _names(shipped, "charge", class_name="hunter") == [("Hunter", "Charge")]
    assert _names(shipped, "charge", class_name="priest") == []
    rejuvenation = search(shipped, "rejuvenation")[0]
    assert rejuvenation.name == "Rejuvenation"
    assert len(rejuvenation.ids) >= 5 and rejuvenation.top_id == rejuvenation.ranks[-1][1]
    hammer = search(shipped, "hammer of wrath")[0]
    assert hammer.top_id == 24239 != max(hammer.ids)  # the highest rank has the lowest id
    assert shipped.by_id(11958) is search(shipped, "ice block")[0]


# --- refresh ----------------------------------------------------------------------------------


def test_refresh_from_file_url(sample: dict[str, object], tmp_path: Path) -> None:
    dest = tmp_path / "seed.json"
    url = FIXTURE.as_uri()
    seed = refresh(url, dest)
    assert seed.source == url
    assert seed == build_seed(sample, source=url)
    assert dest.read_bytes() == serialize_seed(seed).encode("utf-8")
    assert load_seed(dest) is seed
    assert [path.name for path in tmp_path.iterdir()] == ["seed.json"]  # no temp file left
    refreshed = refresh(url, dest)
    assert refreshed == seed


def test_refresh_leaves_destination_untouched_on_failure(tmp_path: Path) -> None:
    dest = tmp_path / "seed.json"
    dest.write_text("old seed", encoding="utf-8")
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"license": "CC-BY-4.0"}), encoding="utf-8")  # no spell_desc
    with pytest.raises(SpellSearchError, match="spell_desc"):
        refresh(bad.as_uri(), dest)
    bad.write_text("<html>not json</html>", encoding="utf-8")
    with pytest.raises(SpellSearchError, match="not valid JSON"):
        refresh(bad.as_uri(), dest)
    bad.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(SpellSearchError, match="not a JSON object"):
        refresh(bad.as_uri(), dest)
    with pytest.raises(SpellSearchError, match="could not fetch"):
        refresh((tmp_path / "missing.json").as_uri(), dest)
    assert dest.read_text(encoding="utf-8") == "old seed"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["bad.json", "seed.json"]


def test_refresh_sends_user_agent_and_timeout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: list[tuple[str | None, str | None, float | None]] = []

    def fake_urlopen(request: urllib.request.Request, timeout: float | None = None) -> BytesIO:
        seen.append((request.get_header("User-agent"), request.get_header("Accept"), timeout))
        return BytesIO(FIXTURE.read_bytes())

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    seed = refresh(DEFAULT_URL, tmp_path / "seed.json", timeout=7.5)
    assert len(seen) == 1
    agent, accept, timeout = seen[0]
    assert agent == user_agent()
    assert agent is not None and agent.startswith("forever-auras/")
    assert agent is not None and "urllib" in agent
    assert accept == "application/json"
    assert timeout == 7.5
    assert seed.source == DEFAULT_URL


def test_refresh_reports_http_errors(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def fake_not_found(request: urllib.request.Request, timeout: float | None = None) -> BytesIO:
        raise urllib.error.HTTPError(
            request.full_url, 404, "Not Found", email.message.Message(), None
        )

    def fake_offline(request: urllib.request.Request, timeout: float | None = None) -> BytesIO:
        raise urllib.error.URLError("connection refused")

    with monkeypatch.context() as patched:
        patched.setattr(urllib.request, "urlopen", fake_not_found)
        with pytest.raises(SpellSearchError, match="HTTP 404 Not Found"):
            refresh(DEFAULT_URL, tmp_path / "a.json")
    with monkeypatch.context() as patched:
        patched.setattr(urllib.request, "urlopen", fake_offline)
        with pytest.raises(SpellSearchError, match="could not fetch"):
            refresh(DEFAULT_URL, tmp_path / "b.json")
    with pytest.raises(SpellSearchError, match="could not fetch"):
        refresh("not a url", tmp_path / "c.json")
    assert list(tmp_path.iterdir()) == []


def test_user_agent() -> None:
    agent = user_agent()
    assert agent.startswith("forever-auras/")
    assert "urllib" in agent
    assert agent == user_agent()
