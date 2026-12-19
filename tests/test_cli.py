from fnf_mod_fetch import cli, config
from tests.conftest import make_zip


def run(capsys, client, *argv):
    code = cli.main(list(argv), client=client)
    out = capsys.readouterr()
    return code, out.out + out.err


def test_search_marks_executables_and_more_pages(fake_gb, client, capsys):
    fake_gb.set_search([(1, "Mod A", "Mod Folders"), (2, "Juego", "Executables")], complete=False)
    code, out = run(capsys, client, "search", "algo")
    assert code == 0 and "Mod A" in out and "Juego [EXE]" in out and "--page 2" in out


def test_install_list_remove(fake_gb, client, capsys, tmp_path):
    fake_gb.add_mod(3, "Mi Mod", {"mod.zip": make_zip({"data/x": "1"})})
    mods = str(tmp_path / "mods")
    code, out = run(capsys, client, "--mods-dir", mods, "install", "3")
    assert code == 0 and "Instalado" in out
    code, out = run(capsys, client, "--mods-dir", mods, "list")
    assert "Mi Mod  (GameBanana 3)" in out
    code, out = run(capsys, client, "--mods-dir", mods, "remove", "-y", "Mi Mod")
    assert code == 0 and not (tmp_path / "mods" / "Mi Mod").exists()


def test_install_asks_before_overwriting(fake_gb, client, capsys, tmp_path, monkeypatch):
    fake_gb.add_mod(3, "Mi Mod", {"mod.zip": make_zip({"data/x": "1"})})
    (tmp_path / "mods" / "Mi Mod").mkdir(parents=True)
    monkeypatch.setattr("builtins.input", lambda _: "n")
    before = len(fake_gb.requests)
    code, out = run(capsys, client, "--mods-dir", str(tmp_path / "mods"), "install", "3")
    assert code == 1 and "Cancelado" in out
    assert not any("/dl/" in r for r in fake_gb.requests[before:])


def test_install_with_several_files_requires_choice(fake_gb, client, capsys, tmp_path):
    fake_gb.add_mod(4, "Varios", {"a.zip": make_zip({"data/a": "1"}), "b.zip": make_zip({"data/b": "1"})})
    mods = str(tmp_path / "mods")
    code, out = run(capsys, client, "--mods-dir", mods, "install", "4")
    assert code == 1 and "--file" in out
    code, _ = run(capsys, client, "--mods-dir", mods, "install", "4", "--file", "2")
    assert code == 0 and (tmp_path / "mods" / "Varios" / "data" / "b").exists()
    code, out = run(capsys, client, "--mods-dir", mods, "install", "4", "--file", "9")
    assert code == 1


def test_executable_is_not_installed(fake_gb, client, capsys, tmp_path):
    fake_gb.add_mod(9, "Juego", {"j.zip": b"x"}, category="Executables")
    code, out = run(capsys, client, "--mods-dir", str(tmp_path / "mods"), "install", "9")
    assert code == 1 and "juego completo" in out


def test_errors_are_reported_without_traceback(fake_gb, client, capsys, tmp_path):
    code, out = run(capsys, client, "files", "404")
    assert code == 1 and out.startswith("\nError:")


def test_missing_mods_dir_explains_how_to_configure(client, capsys):
    try:
        cli.main(["list"], client=client)
    except SystemExit as exc:
        assert config.ENV_VAR in str(exc)
    else:
        raise AssertionError("debería salir con un mensaje")
