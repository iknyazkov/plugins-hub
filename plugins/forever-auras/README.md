# forever-auras

Generate [ForeverAuras](https://github.com/neroxrw/foreverauras) auras for **World of Warcraft: Forever**
from a natural-language request and install them straight into the game.

- **Skill**: `/forever-auras:aura <request>` (also triggers on its own when you talk about auras) —
  asks one batch of clarifying questions with defaults, resolves spell IDs, writes a *spec*, builds
  the aura and installs it. After `/reload` it shows up in `/fa` like any other aura.
- **CLI**: `forever-auras` (`setup`, `build`, `decode`, `encode`, `export`, `delete`, `list`,
  `spells`, `status`, `schema`) — JSON on stdout.

## How it works

```
request ──► spec JSON ──► builder ──► ForeverAuras display table(s)
                                              │
                        ┌─────────────────────┴──────────────────────┐
                        ▼                                            ▼
          Auras\<name>.lua in the FABridge addon          `!WA:2!` import string
          (installed by the game on /reload)              (`export`, for sharing)
```

- **Codec** — pure-Python port of the addon's import format (LibSerialize → raw DEFLATE →
  LibDeflate print encoding). Round-trips against the addon's own Lua libraries in the tests.
- **Builder** — fills the same defaults the in-game options window would create, so generated
  auras are fully editable in `/fa`. Buff/debuff auras default to the *Modern* trigger
  (`secretAura`, works in combat); the *Legacy* trigger (`aura2`) is opt-in.
- **Spells** — auras reference spells by numeric ID. The bundled seed is derived from
  [talentsforever.com](https://talentsforever.com) (the nine class spellbooks — trainer,
  talent-granted and pet spells — English names);
  anything else is asked from the user, never guessed.
- **FABridge** — a tiny companion addon the plugin installs into `Interface/AddOns`. Its `.toc`
  lists one generated data file per aura; at login it calls `WeakAuras.Add` for auras whose
  content changed, and removes the ones the plugin deleted.

## Requirements

- macOS (the game path is auto-detected), [uv](https://docs.astral.sh/uv/) (Python ≥ 3.11 is
  fetched automatically on the first run).
- World of Warcraft: Forever with ForeverAuras ≥ 1.4.33.

## Install

```bash
claude plugin marketplace add ~/Documents/plugins-hub   # once per machine
claude plugin install forever-auras@plugins-hub
```

Then, in Claude Code: `forever-auras setup` (or just ask for an aura — the skill runs `setup`
first). The first `setup` adds a new addon folder, so **restart the game once**; later auras only
need `/reload`.

## CLI

| Command | What it does |
| --- | --- |
| `forever-auras setup [--game-dir PATH]` | install/update FABridge, remember the game directory |
| `forever-auras build SPEC.json…` | build spec file(s) into auras (installs them into the game) |
| `forever-auras decode <string\|file>` | import string → JSON envelope |
| `forever-auras encode <file> [--raw]` | JSON envelope or display → import string |
| `forever-auras export <id> [--raw]` | import string of a generated aura |
| `forever-auras delete <id>…` | remove generated aura(s) from the game and the registry |
| `forever-auras list` / `status` / `schema` | registry, environment, accepted spec fields |
| `forever-auras spells search <name> [--class C]` / `show <id>` / `refresh` | the spell seed |

State lives in `~/Library/Application Support/forever-auras/` (`FOREVER_AURAS_HOME` overrides);
the game directory can be set with `--game-dir` or `FOREVER_GAME_DIR`.

## Development

```bash
cd skills/aura
make install   # uv sync
make test      # pytest (codec round-trips on public strings, LuaJIT oracle, builder goldens)
make lint      # ruff + mypy --strict
```

The Python sources live inside the skill (`skills/aura/src/`, per the Agent Skills
layout: the skill is the self-contained unit). Standard library only at runtime.
The spec format is documented in `skills/aura/references/spec-schema.md`; the
FABridge addon template is a build asset at `skills/aura/assets/FABridge/`.

## Credits

- Spell seed: Data from [talentsforever.com](https://talentsforever.com), CC BY 4.0 — see `NOTICE.md`.
- Import-string format and aura schema reverse-engineered from ForeverAuras 1.4.33 (GPL-2.0);
  no addon code is bundled — the Lua libraries are only *read* by the optional test oracle.
