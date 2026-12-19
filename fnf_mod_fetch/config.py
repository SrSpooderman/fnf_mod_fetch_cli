"""Resolution and storage of the mods folder path."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

ENV_VAR = "FNF_MODS_DIR"


def config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "fnf-mod-fetch" / "config.toml"


def _read_mods_dir(path: Path) -> str | None:
    """Read the ``mods_dir`` key from the config file.

    Why it exists: ``tomllib`` is only available from Python 3.11, and the tool
    supports 3.10. The file only ever holds one string key, so a regex fallback
    covers 3.10 without adding a dependency. Returns None if the file or the key
    is missing or unreadable.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    try:
        import tomllib

        value = tomllib.loads(text).get("mods_dir")
        return value if isinstance(value, str) else None
    except ImportError:
        match = re.search(r'^\s*mods_dir\s*=\s*"((?:[^"\\]|\\.)*)"', text, re.M)
        return json.loads(f'"{match.group(1)}"') if match else None
    except ValueError:
        return None


def resolve_mods_dir(cli_value: str | None = None) -> Path | None:
    """Return the configured mods folder, or None if none is configured.

    Priority: command line option, then the ``FNF_MODS_DIR`` environment
    variable, then the config file.
    """
    for value in (cli_value, os.environ.get(ENV_VAR), _read_mods_dir(config_path())):
        if value:
            return Path(value).expanduser()
    return None


def save_mods_dir(path: Path) -> Path:
    """Store the mods folder in the config file and return the file path."""
    target = config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    # JSON string escaping is valid TOML basic-string escaping.
    target.write_text(f"mods_dir = {json.dumps(str(path))}\n", encoding="utf-8")
    return target
