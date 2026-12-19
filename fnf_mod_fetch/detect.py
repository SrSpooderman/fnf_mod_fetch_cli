"""Detection of installed FNF games to propose default settings."""

from __future__ import annotations

import os
from pathlib import Path

from fnf_mod_fetch.config import Game
from fnf_mod_fetch.engines import DEFAULT_ENGINE, ENGINES

MAX_DEPTH = 3
EXEC_SUFFIXES = ("", ".exe", ".x86_64", ".appimage")
SKIP_DIRS = {"mods", "assets", "node_modules", ".git", "plugins", "manifest", "__pycache__"}


def search_roots(home: Path) -> list[Path]:
    return [home / "Games", home / "Applications", home / "Descargas", home / "Downloads",
            home / ".local/share/Steam/steamapps/common"]


def _engine_of(file_name: str) -> tuple[str, str] | None:
    """Return (engine key, executable name without extension) or None."""
    lowered = file_name.lower()
    for suffix in EXEC_SUFFIXES:
        if suffix and not lowered.endswith(suffix):
            continue
        cut = len(file_name) - len(suffix)
        for engine in ENGINES.values():
            if lowered[:cut] in engine.executables:
                return engine.key, file_name[:cut]
    return None


def detect_games(home: Path | None = None) -> list[Game]:
    """Find game folders that contain a known engine executable.

    Why it exists: the first run proposes real settings instead of an empty
    form. It looks at most MAX_DEPTH levels below a few usual folders, skips
    asset and mods folders to stay fast, and never fails: unreadable folders
    are ignored. The proposed ``mods/`` folder may not exist yet.
    """
    home = home or Path.home()
    found: dict[Path, Game] = {}
    for root in search_roots(home):
        if not root.is_dir():
            continue
        stack = [(root, 0)]
        while stack:
            folder, depth = stack.pop()
            try:
                entries = list(os.scandir(folder))
            except OSError:
                continue
            for entry in entries:
                try:
                    if entry.is_file():
                        match = _engine_of(entry.name)
                        if match and folder not in found:
                            found[folder] = Game(match[1], match[0], folder / "mods")
                    elif entry.is_dir(follow_symlinks=False) and depth < MAX_DEPTH \
                            and entry.name.lower() not in SKIP_DIRS and not entry.name.startswith("."):
                        stack.append((Path(entry.path), depth + 1))
                except OSError:
                    continue
    games = sorted(found.values(), key=lambda g: (g.engine != DEFAULT_ENGINE, g.name.lower()))
    return _unique_names(games)


def _unique_names(games: list[Game]) -> list[Game]:
    seen: dict[str, int] = {}
    result = []
    for game in games:
        name = game.name
        if name in seen:
            seen[name] += 1
            name = f"{name} ({seen[game.name]})"
        else:
            seen[name] = 1
        result.append(Game(name, game.engine, game.mods_dir))
    return result


def default_game(home: Path | None = None) -> Game:
    return Game("FNF", DEFAULT_ENGINE, (home or Path.home()) / "Games" / "fnf" / "mods")


def proposals(home: Path | None = None) -> list[Game]:
    """Detected games, or the default proposal if none was found."""
    return detect_games(home) or [default_game(home)]
