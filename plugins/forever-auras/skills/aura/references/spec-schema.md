# Spec schema (specVersion 1)

A **spec** is the JSON document the builder turns into a ForeverAuras aura. Write it to a
file and run `forever-auras build <file>`. Run `forever-auras schema` for the exact lists of
accepted values of the installed version.

Everything optional has a sensible default; emit only what the request asked for.

## Top level

| Key | Required | Meaning |
| --- | --- | --- |
| `specVersion` | no (`1`) | schema version |
| `id` | **yes** | aura name as shown in `/fa` (any language, ≤ 80 chars). Must be unique; rebuilding the same `id` replaces the aura |
| `regionType` | **yes** | `icon` · `aurabar` · `text` · `group` |
| `trigger` | yes (not for groups) | one trigger object, see below |
| `display` | no | position, size, colours — keys depend on `regionType` |
| `text` | no | list of text sub-elements; **replaces** the default texts of the region |
| `glow` | no | glow sub-element |
| `border` | no | groups only: draw the group border |
| `load` | no | load conditions (class/spec/talent/combat…) |
| `children` | groups | list of child specs (`group` children cannot be groups) |
| `layout` | groups | `flow` (default, Modern Aura Group — gap-less row) · `dynamic` (dynamic group) · `static` (plain container) |
| `overrides` | no | `{ "dotted.path": value }` for fields the spec does not cover; the path must exist in the built aura (e.g. `triggers.1.trigger.unit`) |
| `notes` | no | free text, stored in the registry only |

## Triggers — `trigger.kind`

Common: every trigger accepts `raw: {…}` — extra fields copied verbatim into the trigger table
(use for options the spec does not model; names must be the addon's field names).

### `buff` — aura (buff/debuff) on a unit. Default: Modern (`secretAura`), works in combat.

| Key | Default | Notes |
| --- | --- | --- |
| `spell` | **required** | spell ID or list of IDs (positive ints). Pass **all ranks** of ranked spells |
| `unit` | `player` | player, target, focus, pet, party, raid, boss, arena, nameplate, … |
| `type` | `HELPFUL` | `HELPFUL` (buff) or `HARMFUL` (debuff) |
| `showOn` | `active` | `active` (shown while present) · `missing` (shown while absent) · `always` |
| `gained` / `gainedSeconds` | off / `1.5` | Modern only: highlight for N seconds after the aura appears |
| `remaining` | off | `{op, value}` — only with `showOn: active`; e.g. `{"<", 5}` shows the last 5 seconds |
| `stacks` | off | `{op, value}`, e.g. `{">=", 5}` |
| `ownOnly` | `true` | Legacy only: cast by the player |
| `legacy` | `false` | `true` → Legacy `aura2` trigger (full WeakAuras feature set, unreliable in combat) |
| `ranks` | `list` | `family` → match every spell sharing the name (`secretUseRankSpellIDs`) |
| `unitExists` | `false` | keep the region visible when the unit does not exist (for `missing`) |

### `cooldown` — spell cooldown / ready state

`spell` (required, one ID), `showOn`: `cooldown` (default) · `ready` · `always`; `track`:
`auto` · `charges` · `cooldown`; `exact` (default `false`: any rank of the spell matches);
`remaining`, `charges`: `{op, value}` filters.

### `health` / `power` — unit resource

`unit` (default `player`); `percent` or `health` / `power` as `{op, value}` (one of them is
required). Power adds `powerType` (0 mana, 1 rage, 3 energy, 6 runic power, …). Progress = value / max.

### `conditions` — state flags

`unit` (default `player`) plus one or more booleans: `always`, `inCombat`, `pvp`, `alive`,
`mounted`, `hasPet`, `moving`, `afk`, `inGroup`, `vehicle`, `resting`. `false` means "must not".

### `custom` — Lua trigger (opt-in, not covered by tests)

`events` (required, e.g. `"UNIT_HEALTH player"`), `code` (required, function body returning
true/false), `mode`: `status` (default: shown while the code returns true) · `event` (timed:
shown for `duration` seconds after the event), `check`: `event` · `state` · `update`,
`duration`, `throttle`, `untriggerCode`, `name`, `icon`, `stacks` (Lua strings for custom
name/icon/stacks). The code runs in the ForeverAuras sandbox: no combat-log events.

## `display` by region type

Common: `x`, `y` (pixels; positive `y` is up), `anchor` (anchor point on screen, default
`CENTER`), `selfPoint`, `strata` (1–9), `alpha` (0–1), `width`, `height`.

| Region | Extra keys |
| --- | --- |
| `icon` | `color` `[r,g,b,a]`, `cooldown` (on), `cooldownSwipe` (on), `cooldownText` (off), `zoom`, `desaturate`, `icon` (manual texture path), `inverse` |
| `aurabar` | `orientation` (`HORIZONTAL`/`VERTICAL`), `barColor`, `backgroundColor`, `texture`, `icon` (true or texture path), `iconSide` (`LEFT`/`RIGHT`), `inverse` |
| `text` | `text` (default `%p`), `fontSize`, `font`, `outline`, `color`, `justify`, `width` (fixed width) |
| `group` | flow: `growth` (`RIGHT`…), `spacing`, `perRow`, `rowGrowth`; dynamic: `grow`, `space`; both: `align`, `sort`, `limit`; Modern buff icons: `maxIcons` |

Colours are `[r, g, b, a]` with components in 0–1.

## `text` — text sub-elements

List of `{ text, fontSize, color, anchor, dx, dy, visible, precision }`. `text` uses the
addon's placeholders: `%p` remaining time, `%t` total duration, `%n` spell name, `%s` stacks,
`%i` icon. Default texts: icon → one `%p` in the centre; bar → `%p` left, `%n` right.

## `glow`

`{ enabled, type, color, frequency, lines, duration, thickness, length, scale }` —
`type`: `buttonOverlay` (default) · `Pixel` · `ACShine` · `Proc`.

## `load` — load conditions

`combat`, `alive`, `encounter`, `mounted`, `never` (booleans); `class: ["MAGE"]` (all trees of
the class), `spec: ["MAGE_FROST"]` (a Forever talent tree key), `talent: [spell IDs]`.

## Examples

Modern buff icon with a 5-second highlight and a glow:

```json
{
  "id": "Ice Barrier",
  "regionType": "icon",
  "trigger": { "kind": "buff", "spell": 11426, "gained": true, "remaining": { "op": "<", "value": 5 } },
  "display": { "x": 0, "y": -150, "width": 64 },
  "glow": { "enabled": true, "type": "Pixel" }
}
```

Debuff bar on the target with a stack count, only in combat, only for a shadow priest
(pass every rank ID of a ranked spell; `589` is Shadow Word: Pain rank 1):

```json
{
  "id": "SW:Pain",
  "regionType": "aurabar",
  "trigger": { "kind": "buff", "spell": [589], "type": "HARMFUL", "unit": "target", "stacks": { "op": ">=", "value": 1 } },
  "text": [{ "text": "%p" }, { "text": "%s", "anchor": "INNER_RIGHT" }],
  "load": { "combat": true, "spec": ["PRIEST_SHADOW"] }
}
```

Cooldown icon next to it, and a gap-less row of both:

```json
{
  "id": "Mage cooldowns",
  "regionType": "group",
  "display": { "growth": "RIGHT", "spacing": 8, "x": 200, "y": -150 },
  "children": [
    { "id": "Ice Barrier", "regionType": "icon", "trigger": { "kind": "buff", "spell": 11426 } },
    { "id": "Ice Block", "regionType": "icon", "trigger": { "kind": "cooldown", "spell": 11958, "showOn": "ready" } }
  ]
}
```

Low-health text and a custom trigger:

```json
{ "id": "Low health", "regionType": "text", "trigger": { "kind": "health", "percent": { "op": "<", "value": 30 } }, "display": { "text": "%p", "fontSize": 24, "color": [1, 0.2, 0.2, 1] } }
```

```json
{ "id": "Critical health", "regionType": "icon", "trigger": { "kind": "custom", "mode": "event", "events": "UNIT_HEALTH player", "duration": 3, "code": "return UnitHealth('player') / UnitHealthMax('player') < 0.15", "untriggerCode": "return false" }, "display": { "icon": "Interface\\Icons\\Spell_Frost_FrostArmor02" } }
```
