# Import-string fixtures

Curated public ForeverAuras / WeakAuras import strings, one per `*.txt` file,
containing exactly the string (ASCII, no trailing newline). They are copied
verbatim from their sources and are never re-encoded; the tests decode them,
re-encode the result in Python and check it against the addon's own Lua decoder
(`tests/oracle/oracle.lua`). Only the `*.txt` files are import-string fixtures;
other files in this directory belong to other test modules.

Each string is an export envelope `{m = "d", d = <display>, v = <version>,
s = <exporting addon version>, c = <children>, wagoID = ...}`.

## Provenance

- `muchamiel-auras.json` - the Muchamiel aura catalog
  (`https://raw.githubusercontent.com/muchamielwow/muchamielwow.github.io/main/en/assets/auras.json`),
  keyed by wago id.
- `test-strings.tsv` - 46 public strings, two tab-separated columns per line;
  the first column is used. Lines 1-39 are the same strings as the catalog
  (byte-identical), lines 40-45 are wago.io exports, line 46 is a local
  ForeverAuras 1.4.33 export.
- Both were collected on 2026-12-05/06. The strings are data only: nothing in
  them is executed.

## Files

Length is the string length in characters (one ASCII byte each).
"Regions" counts region types of the display and of its children,
"Triggers" counts trigger types over the display and its children.

| File | Source (wago id, URL) | Length | `v` | `s` | Regions | Triggers | Children |
|---|---|---:|---:|---|---|---|---:|
| `fa-research-test-icon.txt` | no wago id - `test-strings.tsv` line 46, aura "FA Research Test Icon" (`!FA:2!` prefix) | 640 | 1421 | 1.4.33 | icon | secretAura, aura2 | 0 |
| `qwbJeq41k-icon.txt` | `qwbJeq41k` - https://wago.io/qwbJeq41k | 1472 | 1421 | 0.3.3-BETA | icon | unit | 0 |
| `A-hUk309B-icon.txt` | `A-hUk309B` - https://wago.io/A-hUk309B | 1486 | 1421 | 0.3.3-BETA | icon | item | 0 |
| `KGAWqY4be-icon.txt` | `KGAWqY4be` - https://wago.io/KGAWqY4be | 1612 | 1421 | 0.3.3-BETA | icon | spell | 0 |
| `XXzDjgfQx-group.txt` | `XXzDjgfQx` - https://wago.io/XXzDjgfQx | 2401 | 1421 | 0.90.23-BETA | group, text, texture | aura2, unit | 2 |
| `waFCRHi4J-group.txt` | `waFCRHi4J` - https://wago.io/waFCRHi4J (non-ASCII display id) | 2837 | 1421 | 0.92.7-BETA | group, icon x2 | aura2, secretAura | 2 |
| `7G3EH5yzr-group.txt` | `7G3EH5yzr` - https://wago.io/7G3EH5yzr | 2968 | 1421 | 1.4.8 | group, texture x16 | aura2, unit, secretAura | 16 |
| `MX8RN6DVQ-group.txt` | `MX8RN6DVQ` - https://wago.io/MX8RN6DVQ | 3133 | 2000 | 0.74.5-BETA | group, icon x12 | aura2, secretAura, spell | 12 |
| `K1QPQlbev-group.txt` | `K1QPQlbev` - https://wago.io/K1QPQlbev | 3680 | 2000 | 0.70.12-BETA.1 | group x3, texture x13 | aura2, item | 15 |
| `GqIa5R4w7-text.txt` | `GqIa5R4w7` - https://wago.io/GqIa5R4w7 | 4402 | 1421 | 0.70.29-BETA.1 | text | custom | 0 |
| `M9VhbS1jh-group.txt` | `M9VhbS1jh` - https://wago.io/M9VhbS1jh | 5520 | 2000 | 0.60.2-BETA.1 | group x2, dynamicgroup, icon x17, aurabar x2, text | unit, spell, secretAura | 22 |
| `2e-DnshTA-group.txt` | `2e-DnshTA` - https://wago.io/2e-DnshTA | 6605 | 2000 | 5.22.0 | group x3, dynamicgroup x5, text x3, icon x40, aurabar x3 | aura2, secretAura, unit, spell, item, event | 53 |
| `BNHNVYoJN-aurabar.txt` | `BNHNVYoJN` - https://wago.io/BNHNVYoJN | 6785 | 1421 | 0.74.5-BETA | aurabar | custom | 0 |
| `dU0YxA6Vx-dynamicgroup.txt` | `dU0YxA6Vx` - https://wago.io/dU0YxA6Vx | 7770 | 1421 | 1.4.3 | dynamicgroup, icon x2 | aura2, custom | 2 |
| `56iVcdFkm-group.txt` | `56iVcdFkm` - https://wago.io/56iVcdFkm | 13818 | 2000 | 0.74.6-BETA | group, dynamicgroup x2, aurabar x2 | aura2, custom | 4 |

Total: 15 files, 65,129 bytes. Ten strings use envelope version 1421 and five
use 2000. The trigger types covered are `aura2`, `secretAura`, `unit`, `spell`,
`item`, `event` and `custom` (the catalog has no other type). Standalone
`texture` displays do not exist in the sources (textures only occur inside
groups), so texture coverage comes from the group exports.

None of these strings contains a table key that is a canonical decimal
*string* (such as `load.itemtypeequipped.multi = { ["1030"] = true }`, present
in the public auras `Od4lLx-ZB` and `S1Y3E72MZ`, which are therefore not
included). That keeps the Lua-table <-> JSON mapping of the codec exact for
the whole set, which `tests/test_oracle.py` relies on.
