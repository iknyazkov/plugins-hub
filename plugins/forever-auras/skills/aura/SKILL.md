---
name: aura
description: >-
  Generate a ForeverAuras aura for World of Warcraft: Forever from a plain-language request —
  a buff/debuff tracker, a cooldown icon, a timer bar, a health/power alert, a combat-state
  indicator, or a row of several icons — and install it straight into the game. Use it whenever
  the user talks about auras, WeakAuras, ForeverAuras, /fa, "show an icon when…", "tell me when
  my buff drops", "track my cooldown", "make a bar for…", even if the words "aura" or
  "WeakAuras" never appear. Also use it to edit, export or delete auras this plugin made, and
  to inspect or rebuild a pasted !WA:2! import string.
compatibility: "Requires uv, macOS, and World of Warcraft: Forever with ForeverAuras >= 1.4.33 installed. First use copies the FABridge addon into the game folder (needs the user's OK) and a game restart."
metadata:
  author: fivecoil
  version: "0.1.0"
---

# Aura

Turn a request into a ForeverAuras aura that is already installed in the game.
One request produces **one** aura — several elements (an icon plus a bar, a set of
cooldowns) become one group with children, never several independent auras.

The whole mechanics live in the CLI `forever-auras` (on PATH; if that fails call
`${CLAUDE_PLUGIN_ROOT}/bin/forever-auras`). It prints JSON on stdout and errors as
`{"error": …}` on stderr. Everything you need to know about the spec format is in
`references/spec-schema.md` — read it before writing your first spec; `forever-auras schema`
lists the exact enums of the installed version.

## Why the plugin works the way it does

- Auras are not text you can paste: the game only accepts them through import strings or
  its own API. The plugin writes a Lua data file into its companion addon **FABridge**; at
  login FABridge calls `WeakAuras.Add`, so the aura appears in `/fa` like a hand-made one and
  stays fully editable there.
- In WoW: Forever the combat log is closed to addons, so nothing can be triggered by
  "spell cast events". Auras track *states*: buffs/debuffs on a unit, cooldowns, health,
  power, combat flags. Frame requests in those terms.
- Buff/debuff tracking has two systems: **Modern** (`secretAura`, the default here) works in
  combat and is drawn by the game's own containers; **Legacy** (`aura2`) has every WeakAuras
  feature but is unreliable in combat. Use Legacy only when the user asks for it or needs
  something Modern lacks (conditions, tick marks, dynamic-group sorting).
- Auras match spells by **numeric ID**. The bundled seed covers the nine class spellbooks
  (trainer spells, talent-granted spells, pet abilities) with English names; items, NPC
  abilities, racials and brand-new content are not in it.

## Before the first aura

Run `forever-auras status`. If `bridge_installed` is `false`, ask the user for permission to
add an addon folder to their game directory (quote `game_dir`), then run `forever-auras setup`
(or `forever-auras setup --game-dir PATH` when the game lives elsewhere). After the first
`setup` the game must be **restarted once**; later auras only need `/reload`.

## Workflow for a new aura

1. **Decide the shape.** Icon with a buff → `icon` + `buff`; cooldown → `icon` + `cooldown`;
  timer bar → `aurabar` + `buff`; "text on screen" → `text`; several things that move together
  → `group` with children. Give the aura an `id` in the user's language — it is the name shown
  in `/fa`.
2. **Resolve spells.** Translate the spell the user named into its English class-spell name and
   run `forever-auras spells search "Ice Barrier" --class mage`. Each hit has `class_name`,
   `name`, `ids` (every rank) and `top_id`; use the **whole `ids` list** as `spell` so the
   aura keeps working when the character learns the next rank. Several plausible candidates, or
   nothing found: show the candidates and ask. Never invent an ID; if the user insists on a
   number you could not verify, use it and say "ID не проверен" (unverified) in the reply.
3. **Ask once, with defaults.** If the request leaves parameters open — where on screen, size,
   what the text shows, glow, which unit — ask **all** of them in one message, each with a
   suggested default, so "ок" accepts everything. Only blocking unknowns (which spell, whose
   buff) and genuinely ambiguous choices need a question; a fully specified request needs none.
4. **Write the spec** (`references/spec-schema.md`) and build it from stdin:

   ```bash
   forever-auras build - <<'EOF'
   { "id": "Ледяная преграда", "regionType": "icon",
     "trigger": { "kind": "buff", "spell": [11426, 13031, 13032, 13033], "remaining": { "op": "<", "value": 5 } },
     "display": { "y": -150 }, "glow": { "enabled": true } }
   EOF
   ```

   An error lists every problem at once; fix and rebuild. Rebuilding the same `id` replaces the
   aura — when the output says `replaced: true`, tell the user that edits made in game are
   overwritten.
5. **Report** in the user's language: the aura name, in one line what it does and when it
   shows, the defaults you assumed, and that `/reload` (or a game restart after the first
   `setup`) makes it appear in `/fa`.

## Editing

- Plugin-made aura: `forever-auras list` → `forever-auras show <id>` gives the stored spec;
  change the spec, `build -` again.
- Pasted `!WA:2!` string or a hand-made aura: `forever-auras decode "<string>"` prints the
  display as JSON (triggers, spell ids, position, sub-regions). Read what it does, express it
  as a spec with the requested change, build. The result is a plugin-owned copy with a new `id`.
- Delete only what the plugin made, and confirm first: `forever-auras delete <id>`. The aura
  disappears from the game on the next `/reload`.
- To share an aura: `forever-auras export <id> --raw` prints the import string.

## Things that go wrong

- `FABridge is not installed` → run `setup` (ask first), see "Before the first aura".
- `trigger.spell: required` → the spell was not resolved; go back to step 2.
- `overrides.<path>: no such field` → the path must name an existing field of the built aura
  (`forever-auras show <id>` / `decode` show the real field names); use `trigger.raw` for extra
  trigger fields instead.
- The aura exists in `/fa` but shows nothing → check in game: the load conditions (`load`),
  the unit, and whether the spell id really is the one the character has (ranks differ).
