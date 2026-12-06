"""Shared helpers for the test suite.

Kept deliberately small: where the curated import-string fixtures live, how the
installed ForeverAuras addon directory is resolved, and a thin wrapper for
running LuaJIT. Test modules import what they need (``from conftest import ...``).
"""

import os
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
FIXTURES_DIR = TESTS_DIR / "fixtures"
ORACLE_LUA = TESTS_DIR / "oracle" / "oracle.lua"

GAME_DIR_ENV = "FOREVER_GAME_DIR"
DEFAULT_GAME_DIR = Path("/Applications/World of Warcraft/_forever_")
ADDON_NAME = "ForeverAuras"


def fixture_files() -> list[Path]:
    """The curated public import strings (``tests/fixtures/*.txt``), sorted by name."""
    return sorted(FIXTURES_DIR.glob("*.txt"))


def read_fixture(path: Path) -> str:
    """An import string exactly as stored (ASCII, no trailing newline)."""
    return path.read_text(encoding="ascii")


def game_dir() -> Path:
    """The game directory: ``$FOREVER_GAME_DIR`` when set, else the default install."""
    env = os.environ.get(GAME_DIR_ENV)
    return Path(env).expanduser() if env else DEFAULT_GAME_DIR


def addon_dir() -> Path | None:
    """The installed ForeverAuras addon directory, or None when its libraries are missing."""
    directory = game_dir() / "Interface" / "AddOns" / ADDON_NAME
    libs = directory / "Libs"
    if (libs / "LibDeflate" / "LibDeflate.lua").is_file() and (
        libs / "LibSerialize" / "LibSerialize.lua"
    ).is_file():
        return directory
    return None


def luajit() -> str | None:
    """Path of the ``luajit`` binary, or None when it is not on PATH."""
    return shutil.which("luajit")


def run_luajit(args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    """Run ``luajit <args>`` with captured output; the return code is left to the caller."""
    executable = luajit()
    if executable is None:
        raise RuntimeError("luajit is not on PATH")
    return subprocess.run([executable, *args], capture_output=True, text=True, check=False)
