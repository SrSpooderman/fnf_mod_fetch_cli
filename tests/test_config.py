from pathlib import Path

import pytest

from fnf_mod_fetch import config
from fnf_mod_fetch.config import ConfigError, Game, Settings


def two_games(tmp_path):
    s = Settings()
    s.upsert(Game("Psych", "psych", tmp_path / "psych"))
    s.upsert(Game("Oficial", "vslice", tmp_path / "vslice"))
    return s


def test_no_file_means_no_settings():
    assert config.load() is None


def test_roundtrip_several_games(tmp_path):
    s = two_games(tmp_path)
    s.active, s.scope = "Oficial", "all"
    config.save(s)
    loaded = config.load()
    assert loaded.games == s.games and loaded.active == "Oficial" and loaded.scope == "all"


def test_special_characters_roundtrip(tmp_path):
    s = Settings()
    s.upsert(Game('Juego "raro" ñ \\', "codename", tmp_path / 'ruta "rara" \\ ñ'))
    config.save(s)
    assert config.load().games == s.games


def test_fallback_parser_matches_tomllib(tmp_path, monkeypatch):
    import builtins

    s = two_games(tmp_path)
    s.upsert(Game('Con "comillas" # y almohadilla', "psych", tmp_path / "x"))
    text = config.dumps(s)
    expected = config._parse_toml(text)
    real_import = builtins.__import__

    def no_tomllib(name, *args, **kwargs):
        if name == "tomllib":
            raise ImportError
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_tomllib)
    assert config._parse_toml(text) == expected
    with pytest.raises(ValueError):
        config._parse_toml("numero = 3")


def test_migrates_0_1_0_file(tmp_path):
    path = config.config_path()
    path.parent.mkdir(parents=True)
    path.write_text(f'mods_dir = "{tmp_path / "mods"}"\n', encoding="utf-8")
    s = config.load()
    assert s.games == [Game("Psych", "psych", tmp_path / "mods")] and s.active == "Psych"


@pytest.mark.parametrize("text", [
    "esto no es toml [",
    '[[games]]\nname = "x"\n',  # missing mods_dir
    '[[games]]\nname = "x"\nengine = "otro"\nmods_dir = "/m"\n',
])
def test_invalid_files_raise_config_error(text):
    path = config.config_path()
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError):
        config.load()


def test_unknown_active_falls_back_to_first(tmp_path):
    path = config.config_path()
    path.parent.mkdir(parents=True)
    path.write_text(f'active = "nadie"\n[[games]]\nname = "A"\nengine = "psych"\nmods_dir = "{tmp_path}"\n')
    assert config.load().active == "A"


def test_upsert_rename_remove(tmp_path):
    s = two_games(tmp_path)
    assert s.active == "Psych"
    s.upsert(Game("Psych Online", "psych", tmp_path / "po"), old_name="Psych")
    assert s.active == "Psych Online" and [g.name for g in s.games] == ["Psych Online", "Oficial"]
    with pytest.raises(ConfigError):
        s.upsert(Game("Oficial", "psych", tmp_path), old_name="Psych Online")
    with pytest.raises(ConfigError):
        s.upsert(Game("Nuevo", "inventado", tmp_path))
    s.remove("Psych Online")
    assert s.active == "Oficial"
    with pytest.raises(ConfigError):
        s.remove("Psych Online")


def test_resolve_priority(tmp_path, monkeypatch):
    s = two_games(tmp_path)
    assert config.resolve_game(s).name == "Psych"
    assert config.resolve_game(s, "Oficial").engine == "vslice"
    with pytest.raises(ConfigError):
        config.resolve_game(s, "No existe")
    # --mods-dir keeps the engine of the chosen game
    game = config.resolve_game(s, "Oficial", str(tmp_path / "otra"))
    assert game == Game("Oficial", "vslice", tmp_path / "otra")
    monkeypatch.setenv(config.ENV_VAR, str(tmp_path / "env"))
    assert config.resolve_game(s).mods_dir == tmp_path / "env"
    assert config.resolve_game(None) == Game("mods", "psych", tmp_path / "env")


def test_resolve_without_anything_is_none():
    assert config.resolve_game(None) is None
    assert config.resolve_game(Settings()) is None


def test_tilde_is_expanded(tmp_path):
    assert config.resolve_game(None, mods_dir="~/mods").mods_dir == Path.home() / "mods"
