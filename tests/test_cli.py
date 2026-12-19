from urllib.parse import unquote

import pytest

from fnf_mod_fetch import cli, config
from fnf_mod_fetch.config import Game, Settings
from tests.conftest import EXE, PSYCH, VSLICE, make_zip


def run(capsys, client, *argv):
    code = cli.main(list(argv), client=client)
    out = capsys.readouterr()
    return code, out.out + out.err


def save_game(mods_dir, engine="psych", name="Psych"):
    s = config.load() or Settings()
    s.upsert(Game(name, engine, mods_dir))
    config.save(s)


@pytest.fixture
def tty(monkeypatch):
    """Pretend stdin is a terminal and feed answers to input()."""
    class Answers(list):
        prompts: list[str] = []

    answers = Answers()

    def fake_input(prompt):
        answers.prompts.append(prompt)
        return answers.pop(0)

    monkeypatch.setattr(cli, "_interactive", lambda: True)
    monkeypatch.setattr("builtins.input", fake_input)
    return answers


# ------------------------------------------------------------------ search
def test_search_uses_engine_of_active_game(fake_gb, client, capsys, mods_dir):
    save_game(mods_dir, "vslice")
    fake_gb.set_search([(1, "Mod A", VSLICE)])
    code, out = run(capsys, client, "search", "algo")
    assert code == 0 and "V-Slice" in out and "Mod A" in out
    assert any("/Mod/Index" in r and "29202" in unquote(r) for r in fake_gb.requests)


def test_search_by_engine_marks_legacy(fake_gb, client, capsys, mods_dir):
    save_game(mods_dir)
    fake_gb.set_search([(1, "Mod A", PSYCH)], legacy=[(9, "Viejo [Psych]", 43772)])
    code, out = run(capsys, client, "search")
    assert "Mod A  —" in out and "Viejo [Psych] [Legacy]" in out


def test_search_all_marks_engines(fake_gb, client, capsys, mods_dir):
    save_game(mods_dir)
    fake_gb.set_search([(1, "Mod A", PSYCH), (2, "Juego", EXE), (3, "Otro", VSLICE)], complete=False)
    code, out = run(capsys, client, "search", "--all", "algo")
    assert "todo FNF" in out and "Juego [EXE]" in out and "Otro [V-Slice]" in out and "--page 2" in out
    assert "/Subfeed" in fake_gb.requests[-1]


def test_search_without_config_searches_everything(fake_gb, client, capsys):
    fake_gb.set_search([(1, "Mod A", PSYCH)])
    code, out = run(capsys, client, "search")
    assert code == 0 and "todo FNF" in out


# ------------------------------------------------------------------ install / list / remove
def test_install_list_remove(fake_gb, client, capsys, mods_dir):
    save_game(mods_dir)
    fake_gb.add_mod(3, "Mi Mod", {"mod.zip": make_zip({"data/x": "1"})})
    code, out = run(capsys, client, "install", "3")
    assert code == 0 and "Instalado" in out
    code, out = run(capsys, client, "list")
    assert "Mi Mod  (GameBanana 3)" in out
    code, out = run(capsys, client, "remove", "-y", "Mi Mod")
    assert code == 0 and not (mods_dir / "Mi Mod").exists()


def test_install_without_game_explains_options(fake_gb, client, capsys):
    fake_gb.add_mod(3, "Mi Mod", {"mod.zip": make_zip({"data/x": "1"})})
    code, out = run(capsys, client, "install", "3")
    assert code == 1 and "config add" in out and config.ENV_VAR in out


def test_mods_dir_option_is_not_saved(fake_gb, client, capsys, mods_dir, tmp_path):
    save_game(tmp_path / "otra")
    fake_gb.add_mod(3, "Mi Mod", {"mod.zip": make_zip({"data/x": "1"})})
    code, _ = run(capsys, client, "--mods-dir", str(mods_dir), "install", "3")
    assert code == 0 and (mods_dir / "Mi Mod").exists()
    assert config.load().games[0].mods_dir == tmp_path / "otra"


def test_other_engine_asks_confirmation(fake_gb, client, capsys, mods_dir, tty):
    save_game(mods_dir, "psych")
    fake_gb.add_mod(3, "Mod V", {"mod.zip": make_zip({"data/x": "1"})}, category=VSLICE)
    tty.append("n")
    code, out = run(capsys, client, "install", "3")
    assert code == 1 and "V-Slice" in tty.prompts[-1] and not (mods_dir / "Mod V").exists()
    code, _ = run(capsys, client, "install", "3", "-y")
    assert code == 0 and (mods_dir / "Mod V").exists()


def test_install_asks_before_overwriting(fake_gb, client, capsys, mods_dir, tty):
    save_game(mods_dir)
    fake_gb.add_mod(3, "Mi Mod", {"mod.zip": make_zip({"data/x": "1"})})
    (mods_dir / "Mi Mod").mkdir()
    tty.append("n")
    before = len(fake_gb.requests)
    code, out = run(capsys, client, "install", "3")
    assert code == 1 and "Cancelado" in out
    assert not any("/dl/" in r for r in fake_gb.requests[before:])


def test_several_files_and_executables(fake_gb, client, capsys, mods_dir):
    save_game(mods_dir)
    fake_gb.add_mod(4, "Varios", {"a.zip": make_zip({"data/a": "1"}), "b.zip": make_zip({"data/b": "1"})})
    fake_gb.add_mod(9, "Juego", {"j.zip": b"x"}, category=EXE)
    code, out = run(capsys, client, "install", "4")
    assert code == 1 and "--file" in out
    code, _ = run(capsys, client, "install", "4", "--file", "2")
    assert code == 0 and (mods_dir / "Varios" / "data" / "b").exists()
    assert run(capsys, client, "install", "4", "--file", "9")[0] == 1
    code, out = run(capsys, client, "install", "9")
    assert code == 1 and "config games-dir" in out  # no games folder and no terminal


# ------------------------------------------------------------------ missing folder (RF-16)
def test_missing_folder_without_terminal_fails_and_creates_nothing(fake_gb, client, capsys, tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "_interactive", lambda: False)
    save_game(tmp_path / "no-existe")
    fake_gb.add_mod(3, "Mi Mod", {"mod.zip": make_zip({"data/x": "1"})})
    code, out = run(capsys, client, "install", "3")
    assert code == 1 and "no existe" in out and not (tmp_path / "no-existe").exists()


def test_missing_folder_create(fake_gb, client, capsys, tmp_path, tty):
    save_game(tmp_path / "nueva" / "mods")
    fake_gb.add_mod(3, "Mi Mod", {"mod.zip": make_zip({"data/x": "1"})})
    tty.append("c")
    code, _ = run(capsys, client, "install", "3")
    assert code == 0 and (tmp_path / "nueva" / "mods" / "Mi Mod").exists()


def test_missing_folder_other_location_is_saved(fake_gb, client, capsys, tmp_path, mods_dir, tty):
    save_game(tmp_path / "no-existe")
    tty.extend(["o", str(mods_dir)])
    code, out = run(capsys, client, "list")
    assert code == 0 and "actualizada" in out
    assert config.load().games[0].mods_dir == mods_dir.resolve()


def test_missing_folder_cancel(client, capsys, tmp_path, tty):
    save_game(tmp_path / "no-existe")
    tty.append("n")
    code, out = run(capsys, client, "list")
    assert code == 1 and "Cancelado" in out and not (tmp_path / "no-existe").exists()


# ------------------------------------------------------------------ config commands
def test_config_add_use_remove_and_show(client, capsys, tmp_path, mods_dir, monkeypatch):
    monkeypatch.setattr(cli, "_interactive", lambda: False)
    code, out = run(capsys, client, "config", "add", "Uno", "--mods-dir", str(mods_dir))
    assert code == 0
    code, out = run(capsys, client, "config", "add", "Dos", "--engine", "vslice",
                    "--mods-dir", str(tmp_path / "dos"))
    assert code == 1 and "--create" in out and config.load().get("Dos") is None
    code, _ = run(capsys, client, "config", "add", "Dos", "--engine", "vslice",
                  "--mods-dir", str(tmp_path / "dos"), "--create")
    assert code == 0 and (tmp_path / "dos").is_dir()
    assert run(capsys, client, "config", "use", "Dos")[0] == 0
    assert config.load().active == "Dos"
    code, out = run(capsys, client, "config")
    assert "* Dos  [V-Slice (FNF oficial)]" in out and "  Uno  [Psych" in out
    assert run(capsys, client, "config", "use", "Nadie")[0] == 1
    assert run(capsys, client, "config", "remove", "Dos")[0] == 0
    assert config.load().active == "Uno" and (tmp_path / "dos").is_dir()  # files are kept
    assert run(capsys, client, "config", "scope", "all")[0] == 0
    assert config.load().scope == "all"


def test_config_detect(client, capsys, tmp_path):
    home = tmp_path / "home"
    exe = home / "Games" / "pe" / "PsychEngine"
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    code, out = run(capsys, client, "config", "detect")
    assert code == 0 and "PsychEngine" in out and "(la carpeta no existe)" in out


def test_game_option(fake_gb, client, capsys, mods_dir, tmp_path):
    save_game(tmp_path / "no-se-usa", name="A")
    save_game(mods_dir, "codename", name="B")
    fake_gb.set_search([])
    run(capsys, client, "--game", "B", "search")
    assert any("34764" in unquote(r) for r in fake_gb.requests)
    code, out = run(capsys, client, "--game", "Nadie", "search")
    assert code == 1 and "Nadie" in out


def test_broken_config_is_reported(client, capsys):
    path = config.config_path()
    path.parent.mkdir(parents=True)
    path.write_text("roto [")
    code, out = run(capsys, client, "config")
    assert code == 1 and "no es válido" in out


def test_errors_are_reported_without_traceback(fake_gb, client, capsys):
    code, out = run(capsys, client, "files", "404")
    assert code == 1 and out.startswith("\nError:")


# ------------------------------------------------------------------ full games
def test_install_full_game_asks_games_dir_first_time(fake_gb, client, capsys, tmp_path, tty):
    fake_gb.add_mod(9, "Juego", {"j.zip": make_zip({"Juego/Juego.exe": "MZ"})}, category=EXE)
    games = tmp_path / "mis-juegos"
    tty.extend([str(games), "c"])  # path, then create it
    code, out = run(capsys, client, "install", "9")
    assert code == 0 and (games / "Juego" / "Juego.exe").exists()
    assert "Proton" in out and config.load().games_dir == games.resolve()
    code, out = run(capsys, client, "list", "--games")
    assert "Juego  (GameBanana 9)" in out
    code, _ = run(capsys, client, "remove", "--games", "-y", "Juego")
    assert code == 0 and not (games / "Juego").exists()


def test_install_full_game_with_configured_dir(fake_gb, client, capsys, tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "_interactive", lambda: False)
    games = tmp_path / "g"
    assert run(capsys, client, "config", "games-dir", str(games), "--create")[0] == 0
    fake_gb.add_mod(9, "Juego", {"j.zip": make_zip({"Juego.exe": "MZ"})}, category=EXE)
    code, out = run(capsys, client, "install", "9")
    assert code == 0 and (games / "Juego" / "Juego.exe").exists()
    assert "Carpeta de juegos completos: " + str(games.resolve()) in run(capsys, client, "config")[1]


def test_suspicious_file_asks_confirmation(fake_gb, client, capsys, mods_dir, tty):
    save_game(mods_dir)
    fake_gb.add_mod(3, "Raro", {"mod.zip": make_zip({"data/x": "1"})})
    fake_gb.routes["/apiv11/Mod/3/ProfilePage"]["_aFiles"][0]["_sAnalysisResult"] = "suspicious"
    tty.append("n")
    code, out = run(capsys, client, "install", "3")
    assert code == 1 and "análisis" in tty.prompts[-1] and not (mods_dir / "Raro").exists()
