"""Command line interface: ``forever-auras <command> …`` (JSON on stdout)."""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from . import bridge, builder, defaults, registry, specs
from .builder import BuildResult
from .registry import AuraRecord
from .specs import SpecError

Table = dict[str, Any]

EXIT_OK = 0
EXIT_ERROR = 1


class CliError(RuntimeError):
    """A user-facing error; its message is printed as JSON on stderr."""


def _emit(payload: object, stream: Any = None) -> None:
    (stream or sys.stdout).write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def _fail(message: str, details: object = None) -> int:
    payload: Table = {"error": message}
    if details is not None:
        payload["details"] = details
    _emit(payload, sys.stderr)
    return EXIT_ERROR


def _read_text_arg(value: str | None) -> str:
    if value is None or value == "-":
        return sys.stdin.read()
    path = Path(value).expanduser()
    if path.is_file():
        return path.read_text(encoding="utf-8")
    return value


def _load_json(text: str, what: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise CliError(f"{what}: invalid JSON: {exc}") from exc


def _load_spec(value: str) -> Table:
    text = _read_text_arg(value)
    spec = _load_json(text, f"spec {value}")
    if not isinstance(spec, dict):
        raise CliError(f"spec {value}: expected a JSON object")
    if not isinstance(spec.get("id"), str):
        raise CliError(f"spec {value}: 'id' (the aura name) is required")
    return spec


def _build(spec: Table) -> BuildResult:
    try:
        return builder.build(spec)
    except SpecError as exc:
        raise CliError(str(exc)) from exc


def _envelope(result: BuildResult) -> Table:
    envelope: Table = {
        "m": "d",
        "d": result.display,
        "v": 2000 if result.children else 1421,
        "s": defaults.ADDON_VERSION,
    }
    if result.children:
        envelope["c"] = result.children
    return envelope


# --------------------------------------------------------------------------- commands


def cmd_setup(args: argparse.Namespace) -> int:
    game_dir = registry.resolve_game_dir(args.game_dir)
    reg = registry.load_registry()
    result = bridge.install(game_dir, reg)
    registry.save_config(registry.Config(game_dir=game_dir))
    _emit(
        {
            "game_dir": str(game_dir),
            "bridge_dir": str(result.path),
            "core_updated": result.core_updated,
            "toc_written": result.toc_written,
            "changed": result.changed,
            "next": "restart the game if FABridge was just added"
            if result.changed
            else "nothing to do",
        }
    )
    return EXIT_OK


def _describe(result: BuildResult, record: AuraRecord, path: Path, game_dir: Path) -> Table:
    display = result.display
    trigger = None
    first = display["triggers"].get(1) if isinstance(display.get("triggers"), dict) else None
    if isinstance(first, dict) and isinstance(first.get("trigger"), dict):
        trigger = {
            k: v
            for k, v in first["trigger"].items()
            if k in ("type", "event", "unit", "auraspellids", "spellName", "debuffType")
        }
    return {
        "id": display["id"],
        "regionType": display["regionType"],
        "trigger": trigger,
        "children": [child["id"] for child in result.children],
        "file": str(path),
        "hash": record.hash,
        "warnings": result.warnings,
        "bridge_installed": bridge.is_installed(game_dir),
        "next": "/reload" if bridge.is_installed(game_dir) else "run `forever-auras setup` first",
    }


def cmd_build(args: argparse.Namespace) -> int:
    game_dir = registry.resolve_game_dir(args.game_dir)
    if not bridge.is_installed(game_dir):
        raise CliError("FABridge is not installed in the game; run `forever-auras setup` first")
    reg = registry.load_registry()
    built: list[Table] = []
    for value in args.specs:
        spec = _load_spec(value)
        result = _build(spec)
        previous = reg.get(result.display["id"])
        stem = registry.choose_file_stem(
            result.display["id"], reg, previous.file if previous else None
        )
        digest = bridge.content_hash(result)
        path = bridge.write_aura(game_dir, stem, result, digest)
        record = registry.record_for(result, spec, stem, digest, previous)
        reg.put(record)
        summary = _describe(result, record, path, game_dir)
        summary["replaced"] = previous is not None
        summary["changed"] = previous is None or previous.hash != digest
        built.append(summary)
    reg.save()
    bridge.write_toc(game_dir, reg)
    _emit(built if len(built) > 1 else built[0])
    return EXIT_OK


def cmd_decode(args: argparse.Namespace) -> int:
    from .codec import CodecError, decode_import, to_jsonable

    text = _read_text_arg(args.value).strip()
    try:
        table = decode_import(text)
    except CodecError as exc:
        raise CliError(f"decode failed: {exc}") from exc
    _emit(to_jsonable(table))
    return EXIT_OK


def cmd_encode(args: argparse.Namespace) -> int:
    from .codec import CodecError, encode_import, from_jsonable

    data = _load_json(_read_text_arg(args.value), f"aura {args.value}")
    if not isinstance(data, dict):
        raise CliError("expected a JSON object: an envelope {m, d, v, s, c} or a bare display")
    envelope = (
        data if "d" in data else {**{"m": "d", "v": 1421, "s": defaults.ADDON_VERSION}, "d": data}
    )
    try:
        text = encode_import(from_jsonable(envelope), prefix=args.prefix)
    except (CodecError, ValueError) as exc:
        raise CliError(f"encode failed: {exc}") from exc
    if args.raw:
        sys.stdout.write(text + "\n")
    else:
        _emit({"prefix": args.prefix, "length": len(text), "string": text})
    return EXIT_OK


def cmd_export(args: argparse.Namespace) -> int:
    from .codec import CodecError, encode_import

    reg = registry.load_registry()
    record = reg.get(args.id)
    if record is None:
        raise CliError(f"unknown aura id {args.id!r}; see `forever-auras list`")
    result = _build(record.spec)
    try:
        text = encode_import(_envelope(result), prefix=args.prefix)
    except (CodecError, ValueError) as exc:
        raise CliError(f"encode failed: {exc}") from exc
    if args.raw:
        sys.stdout.write(text + "\n")
    else:
        _emit({"id": record.id, "prefix": args.prefix, "length": len(text), "string": text})
    return EXIT_OK


def cmd_delete(args: argparse.Namespace) -> int:
    game_dir = registry.resolve_game_dir(args.game_dir)
    reg = registry.load_registry()
    removed = []
    for aura_id in args.ids:
        record = reg.remove(aura_id)
        if record is None:
            raise CliError(f"unknown aura id {aura_id!r}; see `forever-auras list`")
        bridge.remove_aura(game_dir, record.file)
        removed.append({"id": aura_id, "file": record.file})
    reg.save()
    bridge.write_toc(game_dir, reg)
    _emit({"deleted": removed, "next": "/reload"})
    return EXIT_OK


def cmd_show(args: argparse.Namespace) -> int:
    reg = registry.load_registry()
    record = reg.get(args.id)
    if record is None:
        raise CliError(f"unknown aura id {args.id!r}; see `forever-auras list`")
    _emit(
        {
            "id": record.id,
            "file": record.file,
            "hash": record.hash,
            "created": record.created,
            "updated": record.updated,
            "warnings": record.warnings,
            "spec": record.spec,
        }
    )
    return EXIT_OK


def cmd_list(args: argparse.Namespace) -> int:
    reg = registry.load_registry()
    _emit(
        [
            {
                "id": rec.id,
                "regionType": rec.spec.get("regionType"),
                "file": rec.file,
                "hash": rec.hash,
                "updated": rec.updated,
                "children": [
                    c.get("id") for c in rec.spec.get("children", []) if isinstance(c, dict)
                ],
            }
            for rec in reg.entries()
        ]
    )
    return EXIT_OK


def cmd_status(args: argparse.Namespace) -> int:
    from . import spells

    config = registry.load_config()
    payload: Table = {
        "version": _package_version(),
        "data_dir": str(registry.data_dir()),
        "default_game_dir": str(registry.DEFAULT_GAME_DIR),
        "configured_game_dir": str(config.game_dir) if config else None,
    }
    try:
        game_dir = registry.resolve_game_dir(args.game_dir)
        payload["game_dir"] = str(game_dir)
        payload["bridge_installed"] = bridge.is_installed(game_dir)
        payload["bridge_dir"] = str(bridge.addon_dir(game_dir))
        payload["bridge_files"] = bridge.list_installed_auras(game_dir)
    except registry.RegistryError as exc:
        payload["game_dir_error"] = str(exc)
    reg = registry.load_registry()
    payload["auras"] = [rec.id for rec in reg.entries()]
    try:
        seed = spells.load_seed()
        payload["spell_seed"] = {
            "source": seed.source,
            "generated": seed.generated,
            "client_build": seed.client_build,
            "spells": len(seed.spells),
        }
    except Exception as exc:  # the seed is optional metadata here
        payload["spell_seed_error"] = str(exc)
    _emit(payload)
    return EXIT_OK


def _package_version() -> str:
    try:
        from importlib.metadata import version

        return version("forever-auras")
    except Exception:
        return "0.0.0"


def cmd_spells(args: argparse.Namespace) -> int:
    from . import spells

    if args.spells_command == "refresh":
        seed = spells.refresh()
        _emit({"refreshed": True, "generated": seed.generated, "spells": len(seed.spells)})
        return EXIT_OK
    seed = spells.load_seed()
    if args.spells_command == "show":
        record = seed.by_id(args.spell_id)
        if record is None:
            raise CliError(
                f"spell id {args.spell_id} is not in the seed (class spellbook spells only)"
            )
        _emit(_record_json(record))
        return EXIT_OK
    hits = spells.search(seed, args.query, class_name=args.class_name, limit=args.limit)
    _emit([_record_json(hit) for hit in hits])
    return EXIT_OK


def _record_json(record: Any) -> Table:
    from dataclasses import asdict

    return asdict(record)


def cmd_schema(args: argparse.Namespace) -> int:
    _emit(
        {
            "specVersion": specs.SPEC_VERSION,
            "spec_keys": sorted(specs.SPEC_KEYS),
            "region_types": sorted(specs.REGION_TYPES),
            "group_layouts": sorted(specs.LAYOUTS),
            "trigger_kinds": sorted(specs.TRIGGER_KINDS),
            "units": sorted(specs.UNITS),
            "show_on": sorted(specs.SHOW_ON),
            "cooldown_show_on": sorted(specs.COOLDOWN_SHOW_ON),
            "operators": sorted(specs.OPERATORS),
            "anchor_points": sorted(specs.ANCHOR_POINTS),
            "glow_types": sorted(specs.GLOW_TYPES),
            "orientations": sorted(specs.ORIENTATIONS),
            "condition_flags": list(specs.CONDITION_FLAGS),
            "load_flags": list(specs.LOAD_FLAGS),
            "display_keys": sorted(specs.DISPLAY_KEYS),
            "text_keys": sorted(specs.TEXT_KEYS),
            "glow_keys": sorted(specs.GLOW_KEYS),
            "grow": sorted(specs.GROW),
            "flow_growth": sorted(specs.FLOW_GROWTH),
            "align": sorted(specs.ALIGN),
            "sort": sorted(specs.SORT),
            "check_modes": sorted(specs.CHECK_MODES),
            "forever_spec_trees": builder.FOREVER_SPEC_TREES,
            "text_placeholders": {
                "%p": "remaining time",
                "%t": "total duration",
                "%n": "spell name",
                "%s": "stacks",
                "%i": "icon",
            },
        }
    )
    return EXIT_OK


# --------------------------------------------------------------------------- parser


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="forever-auras",
        description="Generate ForeverAuras auras and install them into World of Warcraft: Forever.",
    )
    parser.add_argument(
        "--version", action="version", version=f"forever-auras {_package_version()}"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def add_game_dir(p: argparse.ArgumentParser) -> None:
        p.add_argument("--game-dir", type=Path, help="World of Warcraft: Forever install directory")

    p = sub.add_parser("setup", help="install or update the FABridge addon in the game")
    add_game_dir(p)
    p.set_defaults(func=cmd_setup)

    p = sub.add_parser("build", help="build spec file(s) into auras and install them")
    add_game_dir(p)
    p.add_argument("specs", nargs="+", metavar="SPEC", help="spec JSON file or '-' for stdin")
    p.set_defaults(func=cmd_build)

    p = sub.add_parser(
        "decode", help="import string (argument, file path or stdin) → JSON envelope"
    )
    p.add_argument("value", nargs="?", help="import string, path to a file with it, or '-' (stdin)")
    p.set_defaults(func=cmd_decode)

    p = sub.add_parser("encode", help="JSON envelope or display → import string")
    p.add_argument("value", nargs="?", help="JSON file or '-' (stdin)")
    p.add_argument("--prefix", default="!WA:2!", help="import string prefix (default !WA:2!)")
    p.add_argument("--raw", action="store_true", help="print only the string")
    p.set_defaults(func=cmd_encode)

    p = sub.add_parser("export", help="import string of a generated aura")
    p.add_argument("id", help="aura id (name shown in /fa)")
    p.add_argument("--prefix", default="!WA:2!", help="import string prefix (default !WA:2!)")
    p.add_argument("--raw", action="store_true", help="print only the string")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("delete", help="delete generated aura(s) from the game and the registry")
    add_game_dir(p)
    p.add_argument("ids", nargs="+", metavar="ID")
    p.set_defaults(func=cmd_delete)

    p = sub.add_parser("list", help="list generated auras")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("show", help="stored spec of a generated aura")
    p.add_argument("id", help="aura id (name shown in /fa)")
    p.set_defaults(func=cmd_show)

    p = sub.add_parser("status", help="show paths, bridge state and seed info")
    add_game_dir(p)
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("schema", help="show the spec fields this version accepts")
    p.set_defaults(func=cmd_schema)

    p = sub.add_parser("spells", help="spell seed: search, show, refresh")
    sp = p.add_subparsers(dest="spells_command", required=True)
    s = sp.add_parser("search", help="find class spellbook spells by (English) name")
    s.add_argument("query")
    s.add_argument("--class", dest="class_name", help="class name filter, e.g. mage")
    s.add_argument("--limit", type=int, default=10)
    s.set_defaults(func=cmd_spells)
    s = sp.add_parser("show", help="show one spell by id")
    s.add_argument("spell_id", type=int)
    s.set_defaults(func=cmd_spells)
    s = sp.add_parser("refresh", help="re-download talentsforever.com data and rebuild the seed")
    s.set_defaults(func=cmd_spells)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    func = args.func
    try:
        return int(func(args))
    except CliError as exc:
        return _fail(str(exc))
    except (SpecError, registry.RegistryError, bridge.BridgeError) as exc:
        return _fail(str(exc))
    except FileNotFoundError as exc:
        return _fail(f"file not found: {exc.filename}")
    except KeyboardInterrupt:
        return 130
