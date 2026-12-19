from pathlib import Path

from fnf_mod_fetch import config


def test_nothing_configured_returns_none():
    assert config.resolve_mods_dir() is None


def test_priority_cli_over_env_over_file(tmp_path, monkeypatch):
    config.save_mods_dir(tmp_path / "file")
    assert config.resolve_mods_dir() == tmp_path / "file"
    monkeypatch.setenv(config.ENV_VAR, str(tmp_path / "env"))
    assert config.resolve_mods_dir() == tmp_path / "env"
    assert config.resolve_mods_dir(str(tmp_path / "cli")) == tmp_path / "cli"


def test_save_roundtrip_with_special_characters(tmp_path):
    path = tmp_path / 'juego "raro" \\ ñ' / "mods"
    config.save_mods_dir(path)
    assert config.resolve_mods_dir() == path


def test_tilde_is_expanded(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert config.resolve_mods_dir("~/mods") == tmp_path / "mods"


def test_broken_config_file_is_ignored():
    target = config.config_path()
    target.parent.mkdir(parents=True)
    target.write_text("esto no es = toml [", encoding="utf-8")
    assert config.resolve_mods_dir() is None


def test_fallback_parser_without_tomllib(monkeypatch, tmp_path):
    import builtins

    config.save_mods_dir(tmp_path / "con \"comillas\"")
    real_import = builtins.__import__

    def no_tomllib(name, *args, **kwargs):
        if name == "tomllib":
            raise ImportError
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_tomllib)
    assert config.resolve_mods_dir() == Path(tmp_path / "con \"comillas\"")
