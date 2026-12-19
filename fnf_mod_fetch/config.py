"""Configured games (engine and mods folder), stored in config.toml."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field, replace
from pathlib import Path

from fnf_mod_fetch.engines import DEFAULT_ENGINE, ENGINES

ENV_VAR = "FNF_MODS_DIR"
SCOPES = ("engine", "all")


class ConfigError(Exception):
    """Invalid configuration value. The message is meant for the user."""


@dataclass(frozen=True)
class Game:
    name: str
    engine: str
    mods_dir: Path

    def with_mods_dir(self, path: Path) -> "Game":
        return replace(self, mods_dir=path)


@dataclass
class Settings:
    games: list[Game] = field(default_factory=list)
    active: str | None = None
    scope: str = "engine"
    games_dir: Path | None = None  # full games (Executables), RF-21

    def get(self, name: str) -> Game | None:
        return next((g for g in self.games if g.name == name), None)

    @property
    def active_game(self) -> Game | None:
        return (self.get(self.active) if self.active else None) or (self.games[0] if self.games else None)

    def upsert(self, game: Game, old_name: str | None = None) -> None:
        """Add a game, or replace the one called ``old_name`` (or ``game.name``)."""
        validate_game(game)
        target = old_name or game.name
        clash = self.get(game.name)
        if clash is not None and game.name != target:
            raise ConfigError(f"Ya hay un juego llamado {game.name!r}")
        for i, existing in enumerate(self.games):
            if existing.name == target:
                self.games[i] = game
                break
        else:
            self.games.append(game)
        if self.active in (None, target):
            self.active = game.name

    def remove(self, name: str) -> None:
        if self.get(name) is None:
            raise ConfigError(f"No hay ningún juego llamado {name!r}")
        self.games = [g for g in self.games if g.name != name]
        if self.active == name:
            self.active = self.games[0].name if self.games else None


def validate_game(game: Game) -> None:
    if not game.name.strip():
        raise ConfigError("El nombre no puede estar vacío")
    if game.engine not in ENGINES:
        raise ConfigError(f"Motor desconocido {game.engine!r}. Opciones: {', '.join(ENGINES)}")
    if not str(game.mods_dir).strip():
        raise ConfigError("La carpeta de mods no puede estar vacía")


def default_games_dir(home: Path | None = None) -> Path:
    return (home or Path.home()) / "Games" / "FNF"


def config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "fnf-mod-fetch" / "config.toml"


# ------------------------------------------------------------------ TOML

def _parse_toml(text: str) -> dict:
    """Parse config.toml with tomllib, or a small fallback on Python 3.10.

    Why it exists: ``tomllib`` arrived in Python 3.11 and the tool supports
    3.10 without extra dependencies (a conditional ``tomli`` would be missing
    from the .pyz built on a newer Python). The fallback only understands what
    ``save`` writes: ``key = "string"`` pairs and ``[[games]]`` tables. Raises
    ValueError on anything else.
    """
    try:
        import tomllib
    except ImportError:
        pass
    else:
        return tomllib.loads(text)
    data: dict = {}
    current = data
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line == "[[games]]":
            current = {}
            data.setdefault("games", []).append(current)
            continue
        match = re.fullmatch(r'([A-Za-z_]+)\s*=\s*"((?:[^"\\]|\\.)*)"\s*(#.*)?', line)
        if not match:
            raise ValueError(f"línea {number} no válida")
        current[match.group(1)] = json.loads(f'"{match.group(2)}"')
    return data


def _toml_str(value: str) -> str:
    # JSON string escaping is valid TOML basic-string escaping.
    return json.dumps(value, ensure_ascii=False)


def dumps(settings: Settings) -> str:
    lines = []
    if settings.active:
        lines.append(f"active = {_toml_str(settings.active)}")
    lines.append(f"scope = {_toml_str(settings.scope)}")
    if settings.games_dir:
        lines.append(f"games_dir = {_toml_str(str(settings.games_dir))}")
    for game in settings.games:
        lines += ["", "[[games]]", f"name = {_toml_str(game.name)}",
                  f"engine = {_toml_str(game.engine)}", f"mods_dir = {_toml_str(str(game.mods_dir))}"]
    return "\n".join(lines) + "\n"


def load(path: Path | None = None) -> Settings | None:
    """Read the settings, or return None if there is no config file.

    A 0.1.0 file (a single top-level ``mods_dir``) becomes one Psych game.
    Raises ConfigError if the file exists but cannot be understood.
    """
    path = path or config_path()
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise ConfigError(f"No se puede leer {path}: {exc}") from exc
    try:
        data = _parse_toml(text)
    except ValueError as exc:
        raise ConfigError(f"{path} no es válido: {exc}") from exc
    settings = Settings(scope=data.get("scope") if data.get("scope") in SCOPES else "engine")
    if isinstance(data.get("games_dir"), str) and data["games_dir"].strip():
        settings.games_dir = Path(data["games_dir"]).expanduser()
    for item in data.get("games") or []:
        try:
            game = Game(str(item["name"]), str(item.get("engine", DEFAULT_ENGINE)), Path(item["mods_dir"]).expanduser())
            validate_game(game)
        except (KeyError, TypeError, ConfigError) as exc:
            raise ConfigError(f"{path}: juego no válido ({exc})") from exc
        settings.games.append(game)
    if not settings.games and isinstance(data.get("mods_dir"), str):
        settings.games.append(Game("Psych", DEFAULT_ENGINE, Path(data["mods_dir"]).expanduser()))
    active = data.get("active")
    settings.active = active if isinstance(active, str) and settings.get(active) else (
        settings.games[0].name if settings.games else None)
    return settings


def save(settings: Settings, path: Path | None = None) -> Path:
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(dumps(settings), encoding="utf-8")
    tmp.replace(path)
    return path


def resolve_game(settings: Settings | None, game_name: str | None = None,
                 mods_dir: str | None = None) -> Game | None:
    """Pick the game for this run without changing the config file.

    Priority: ``--mods-dir`` (or the ``FNF_MODS_DIR`` variable), which keeps
    the engine of the selected game; then ``--game``; then the active game.
    Raises ConfigError if ``--game`` names an unknown game.
    """
    base: Game | None = None
    if game_name:
        base = settings.get(game_name) if settings else None
        if base is None:
            raise ConfigError(f"No hay ningún juego llamado {game_name!r}. Ver: fnf-mod-fetch config")
    elif settings:
        base = settings.active_game
    override = mods_dir or os.environ.get(ENV_VAR)
    if override:
        path = Path(override).expanduser()
        return base.with_mods_dir(path) if base else Game("mods", DEFAULT_ENGINE, path)
    return base
