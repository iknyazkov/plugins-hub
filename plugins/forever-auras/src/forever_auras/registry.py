"""Plugin state: data directory, config and the registry of generated auras."""

import json
import os
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .builder import BuildResult

Table = dict[str, Any]

APP_NAME = "forever-auras"
DEFAULT_GAME_DIR = Path("/Applications/World of Warcraft/_forever_")
ENV_HOME = "FOREVER_AURAS_HOME"
ENV_GAME_DIR = "FOREVER_GAME_DIR"

_CYRILLIC: dict[str, str] = {
    "а": "a",
    "б": "b",
    "в": "v",
    "г": "g",
    "д": "d",
    "е": "e",
    "ё": "yo",
    "ж": "zh",
    "з": "z",
    "и": "i",
    "й": "y",
    "к": "k",
    "л": "l",
    "м": "m",
    "н": "n",
    "о": "o",
    "п": "p",
    "р": "r",
    "с": "s",
    "т": "t",
    "у": "u",
    "ф": "f",
    "х": "kh",
    "ц": "ts",
    "ч": "ch",
    "ш": "sh",
    "щ": "shch",
    "ъ": "",
    "ы": "y",
    "ь": "",
    "э": "e",
    "ю": "yu",
    "я": "ya",
}


class RegistryError(RuntimeError):
    """Raised for missing or broken plugin state."""


def data_dir() -> Path:
    override = os.environ.get(ENV_HOME)
    if override:
        return Path(override).expanduser()
    return Path.home() / "Library" / "Application Support" / APP_NAME


@dataclass
class Config:
    game_dir: Path


@dataclass
class AuraRecord:
    id: str
    file: str
    hash: str
    spec: Table
    created: str
    updated: str
    warnings: list[str] = field(default_factory=list)


@dataclass
class Registry:
    path: Path
    auras: dict[str, AuraRecord] = field(default_factory=dict)

    def get(self, aura_id: str) -> AuraRecord | None:
        return self.auras.get(aura_id)

    def put(self, record: AuraRecord) -> None:
        self.auras[record.id] = record

    def remove(self, aura_id: str) -> AuraRecord | None:
        return self.auras.pop(aura_id, None)

    def entries(self) -> list[AuraRecord]:
        return [self.auras[key] for key in sorted(self.auras)]

    def files(self) -> dict[str, str]:
        """file stem → aura id, for slug collision checks."""
        return {record.file: record.id for record in self.auras.values()}

    def save(self) -> None:
        payload = {
            "version": 1,
            "auras": {
                aura_id: {
                    "id": rec.id,
                    "file": rec.file,
                    "hash": rec.hash,
                    "spec": rec.spec,
                    "created": rec.created,
                    "updated": rec.updated,
                    "warnings": rec.warnings,
                }
                for aura_id, rec in sorted(self.auras.items())
            },
        }
        _write_json(self.path, payload)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _read_json(path: Path) -> Any:
    try:
        with path.open(encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError as exc:
        raise RegistryError(f"{path} not found") from exc
    except json.JSONDecodeError as exc:
        raise RegistryError(f"{path} is not valid JSON: {exc}") from exc


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def config_path() -> Path:
    return data_dir() / "config.json"


def load_config() -> Config | None:
    path = config_path()
    if not path.exists():
        return None
    payload = _read_json(path)
    game_dir = payload.get("game_dir") if isinstance(payload, dict) else None
    if not isinstance(game_dir, str) or not game_dir:
        return None
    return Config(game_dir=Path(game_dir).expanduser())


def save_config(config: Config) -> None:
    _write_json(config_path(), {"game_dir": str(config.game_dir)})


def looks_like_game_dir(path: Path) -> bool:
    return (path / "Interface" / "AddOns").is_dir() and (path / "WTF").is_dir()


def resolve_game_dir(explicit: Path | None = None) -> Path:
    """Explicit flag → config → ``FOREVER_GAME_DIR`` → the default install path."""
    candidates: list[Path] = []
    if explicit is not None:
        candidates.append(explicit.expanduser())
    config = load_config()
    if config is not None:
        candidates.append(config.game_dir)
    env = os.environ.get(ENV_GAME_DIR)
    if env:
        candidates.append(Path(env).expanduser())
    candidates.append(DEFAULT_GAME_DIR)
    for candidate in candidates:
        if looks_like_game_dir(candidate):
            return candidate
    raise RegistryError(
        "World of Warcraft: Forever install not found; tried: "
        + ", ".join(str(c) for c in candidates)
        + ". Pass --game-dir or set "
        + ENV_GAME_DIR
        + "."
    )


def registry_path() -> Path:
    return data_dir() / "registry.json"


def load_registry() -> Registry:
    path = registry_path()
    registry = Registry(path=path)
    if not path.exists():
        return registry
    payload = _read_json(path)
    if not isinstance(payload, dict) or not isinstance(payload.get("auras"), dict):
        raise RegistryError(f"{path}: unexpected registry layout")
    auras: dict[object, object] = payload["auras"]
    for aura_id, raw in auras.items():
        if not isinstance(aura_id, str) or not isinstance(raw, dict):
            continue
        spec = raw.get("spec")
        raw_warnings = raw.get("warnings")
        warnings = [str(w) for w in raw_warnings] if isinstance(raw_warnings, list) else []
        registry.auras[aura_id] = AuraRecord(
            id=aura_id,
            file=str(raw.get("file", "")),
            hash=str(raw.get("hash", "")),
            spec=spec if isinstance(spec, dict) else {},
            created=str(raw.get("created", "")),
            updated=str(raw.get("updated", "")),
            warnings=warnings,
        )
    return registry


def slugify(text: str) -> str:
    """ASCII file stem for an aura id (Cyrillic is transliterated)."""
    lowered = text.lower()
    translit = "".join(_CYRILLIC.get(ch, ch) for ch in lowered)
    folded = unicodedata.normalize("NFKD", translit)
    ascii_text = folded.encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    return slug or "aura"


def choose_file_stem(aura_id: str, registry: Registry, current: str | None = None) -> str:
    """A unique ``Auras/<stem>.lua`` stem for the aura; stable across rebuilds."""
    if current and registry.files().get(current) in (None, aura_id):
        return current
    base = slugify(aura_id)[:48]
    files = registry.files()
    if base not in files or files[base] == aura_id:
        return base
    for n in range(2, 1000):
        candidate = f"{base}-{n}"
        if candidate not in files or files[candidate] == aura_id:
            return candidate
    raise RegistryError(f"cannot pick a file name for {aura_id!r}")


def record_for(
    result: BuildResult,
    spec: Table,
    file_stem: str,
    content_hash: str,
    previous: AuraRecord | None = None,
) -> AuraRecord:
    now = _now()
    return AuraRecord(
        id=result.display["id"],
        file=file_stem,
        hash=content_hash,
        spec=spec,
        created=previous.created if previous else now,
        updated=now,
        warnings=list(result.warnings),
    )
