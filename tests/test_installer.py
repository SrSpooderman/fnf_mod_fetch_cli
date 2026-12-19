import io
import json
import stat
import zipfile
from pathlib import Path

import pytest

from fnf_mod_fetch import installer
from fnf_mod_fetch.gamebanana import ModDetails, ModFile
from tests.conftest import CODENAME, EXE, LEGACY, PSYCH, VSLICE, make_zip


def details(category_id=PSYCH, files=None, name="Mi Mod"):
    return ModDetails(1, name, "autor", "", "https://gamebanana.com/mods/1", "", 0, 0, files or [],
                      category_id=category_id)


def mod_file(name="mod.zip", url="http://x/dl", md5=None):
    return ModFile(1, name, 10, url, md5, "ok")


def install(tmp_path, files, **kw):
    zip_path = tmp_path / "in.zip"
    zip_path.write_bytes(make_zip(files))
    mods = tmp_path / "mods"
    mods.mkdir(exist_ok=True)
    return installer.install_zip(zip_path, mods, "Mi Mod", **kw), mods


# --------------------------------------------------------------- names and checks
@pytest.mark.parametrize("raw,expected", [
    ("Vs. Sonic.Exe: UPDATE/2?", "Vs. Sonic.Exe UPDATE2"),
    ("  ...  ", "mod"),
    ("a" * 200, "a" * 80),
    ("Mod [Psych]", "Mod [Psych]"),
])
def test_safe_folder_name(raw, expected):
    assert installer.safe_folder_name(raw) == expected


def test_blocking_reason(monkeypatch):
    assert "carpeta de juegos" in installer.blocking_reason(details(EXE), mod_file())
    assert installer.blocking_reason(details(), mod_file("mod.exe")) is not None
    assert installer.blocking_reason(details(), mod_file("MOD.ZIP")) is None
    monkeypatch.setattr("fnf_mod_fetch.archives.find_tools", lambda suffix: [])
    assert "unrar" in installer.blocking_reason(details(), mod_file("mod.rar"))


def test_analysis_warning():
    assert installer.analysis_warning(mod_file()) is None
    suspicious = ModFile(1, "x.zip", 1, "u", None, "suspicious")
    assert "suspicious" in installer.analysis_warning(suspicious)


@pytest.mark.parametrize("category,game_engine,warns", [
    (PSYCH, "psych", False),
    (VSLICE, "psych", True),
    (CODENAME, "vslice", True),
    (LEGACY, "psych", False),
])
def test_engine_mismatch(category, game_engine, warns):
    assert (installer.engine_mismatch(details(category), game_engine) is not None) == warns


def test_missing_mods_dir_is_never_created(fake_gb, client, tmp_path):
    fake_gb.add_mod(5, "Mod", {"mod.zip": make_zip({"data/x": "1"})})
    d = client.details(5)
    before = len(fake_gb.requests)
    with pytest.raises(installer.MissingModsDirError):
        installer.install_mod(d, d.files[0], tmp_path / "no-existe")
    assert not (tmp_path / "no-existe").exists()
    assert len(fake_gb.requests) == before  # nothing downloaded


# --------------------------------------------------------------- folder layout
@pytest.mark.parametrize("files", [
    {"data/x.json": "1", "songs/a.ogg": "2"},
    {"Wrapper/data/x.json": "1", "Wrapper/songs/a.ogg": "2"},
    {"mods/Wrapper/data/x.json": "1", "mods/Wrapper/songs/a.ogg": "2"},
    {"mods/data/x.json": "1", "mods/songs/a.ogg": "2", "LEEME.txt": "hola"},
    {"__MACOSX/._x": "", "Wrapper/data/x.json": "1", "Wrapper/songs/a.ogg": "2"},
])
def test_content_ends_directly_in_mod_folder(tmp_path, files):
    target, _ = install(tmp_path, files)
    assert (target / "data" / "x.json").read_text() == "1"
    assert (target / "songs" / "a.ogg").exists()
    assert not (target / "__MACOSX").exists()


def test_loose_readme_is_kept(tmp_path):
    target, _ = install(tmp_path, {"mods/data/x.json": "1", "LEEME.txt": "hola"})
    assert (target / "LEEME.txt").read_text() == "hola"


def test_single_content_folder_is_not_flattened(tmp_path):
    target, _ = install(tmp_path, {"songs/a.ogg": "1"})
    assert (target / "songs" / "a.ogg").exists()


def test_marker_is_written_and_listed(tmp_path):
    target, mods = install(tmp_path, {"data/x.json": "1"}, marker={"id": 42, "name": "Mi Mod"})
    assert json.loads((target / installer.MARKER).read_text())["id"] == 42
    assert installer.list_installed(mods) == [installer.InstalledMod("Mi Mod", 42, "Mi Mod")]
    assert installer.installed_ids(mods) == {42}


def test_temporary_folders_are_cleaned(tmp_path):
    _, mods = install(tmp_path, {"data/x.json": "1"})
    assert [p.name for p in mods.iterdir()] == ["Mi Mod"]


# --------------------------------------------------------------- unsafe archives
@pytest.mark.parametrize("name", ["../fuera.txt", "/abs.txt", "a/../../fuera.txt", "C:/win.txt", "..\\fuera.txt"])
def test_dangerous_paths_are_rejected(tmp_path, name):
    with pytest.raises(installer.InstallError, match="peligrosa"):
        install(tmp_path, {name: "x"})
    assert not (tmp_path / "fuera.txt").exists()


def test_symlinks_are_rejected(tmp_path):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        info = zipfile.ZipInfo("link")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive.writestr(info, "/etc/passwd")
    zip_path = tmp_path / "in.zip"
    zip_path.write_bytes(buffer.getvalue())
    (tmp_path / "mods").mkdir()
    with pytest.raises(installer.InstallError, match="enlace"):
        installer.install_zip(zip_path, tmp_path / "mods", "Mi Mod")


def test_full_game_zip_is_rejected(tmp_path):
    with pytest.raises(installer.InstallError, match="ejecutable"):
        install(tmp_path, {"Juego/Juego.exe": "MZ", "Juego/assets/a": "1"})


def test_invalid_and_empty_zip(tmp_path):
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"no soy un zip")
    (tmp_path / "mods").mkdir()
    with pytest.raises(installer.InstallError, match="zip válido"):
        installer.install_zip(bad, tmp_path / "mods", "Mi Mod")
    with pytest.raises(installer.InstallError, match="vacío"):
        install(tmp_path, {})


# --------------------------------------------------------------- overwrite and remove
def test_existing_mod_requires_overwrite(tmp_path):
    install(tmp_path, {"data/old.json": "1"})
    with pytest.raises(installer.ModExistsError):
        install(tmp_path, {"data/new.json": "2"})
    target, _ = install(tmp_path, {"data/new.json": "2"}, overwrite=True)
    assert (target / "data" / "new.json").exists() and not (target / "data" / "old.json").exists()


def test_failed_overwrite_keeps_old_mod(tmp_path):
    target, _ = install(tmp_path, {"data/old.json": "1"})
    with pytest.raises(installer.InstallError):
        install(tmp_path, {"../x": "2"}, overwrite=True)
    assert (target / "data" / "old.json").exists()


def test_remove_mod_and_reject_escapes(tmp_path):
    target, mods = install(tmp_path, {"data/x.json": "1"})
    for bad in ("..", "", "../mods", "/etc"):
        with pytest.raises(installer.InstallError):
            installer.remove_mod(mods, bad)
    installer.remove_mod(mods, "Mi Mod")
    assert not target.exists()
    with pytest.raises(installer.InstallError):
        installer.remove_mod(mods, "Mi Mod")


def test_list_installed_ignores_files_and_hidden(tmp_path):
    mods = tmp_path / "mods"
    (mods / "B").mkdir(parents=True)
    (mods / "a").mkdir()
    (mods / ".oculto").mkdir()
    (mods / "readme.txt").write_text("x")
    assert [m.folder for m in installer.list_installed(mods)] == ["a", "B"]
    assert installer.list_installed(tmp_path / "no-existe") == []


# --------------------------------------------------------------- download (HTTP)
def test_full_install_from_server(fake_gb, client, mods_dir):
    fake_gb.add_mod(5, "Mod: Real", {"mod.zip": make_zip({"Mod/data/x.json": "1"})})
    d = client.details(5)
    seen = []
    target = installer.install_mod(d, d.files[0], mods_dir, progress=lambda r, t: seen.append((r, t)))
    assert target.name == "Mod Real" and (target / "data" / "x.json").exists()
    assert seen[-1][0] == seen[-1][1] > 0
    assert [p.name for p in mods_dir.iterdir()] == ["Mod Real"]


def test_md5_mismatch_is_rejected_and_cleaned(fake_gb, client, mods_dir):
    fake_gb.add_mod(6, "Roto", {"mod.zip": make_zip({"data/x": "1"})}, bad_md5=True)
    d = client.details(6)
    with pytest.raises(installer.InstallError, match="MD5"):
        installer.install_mod(d, d.files[0], mods_dir)
    assert list(mods_dir.iterdir()) == []


def test_download_http_error_and_cancel(fake_gb, tmp_path):
    with pytest.raises(installer.InstallError, match="descargar"):
        installer.download(f"{fake_gb.url}/no-existe", tmp_path / "f")
    fake_gb.routes["/big"] = b"x" * (installer.CHUNK * 3)
    with pytest.raises(installer.InstallError, match="cancelada"):
        installer.download(f"{fake_gb.url}/big", tmp_path / "f", cancelled=lambda: True)
    assert not (tmp_path / "f").exists()


def test_install_mod_refuses_executables_before_downloading(fake_gb, client, tmp_path):
    fake_gb.add_mod(8, "Juego", {"juego.zip": b"x"}, category=EXE)
    d = client.details(8)
    before = len(fake_gb.requests)
    with pytest.raises(installer.InstallError, match="juego completo"):
        installer.install_mod(d, d.files[0], tmp_path / "mods")
    assert len(fake_gb.requests) == before


# --------------------------------------------------------------- full games
ELF = b"\x7fELF" + b"\0" * 60


def test_install_game_keeps_exe_and_marks_linux_executables(fake_gb, client, tmp_path):
    games = tmp_path / "games"
    games.mkdir()
    fake_gb.add_mod(20, "Vs Juego", {"juego.zip": make_zip({
        "VsJuego/VsJuego.exe": "MZ", "VsJuego/unins000.exe": "MZ", "VsJuego/lime.ndll": ELF,
        "VsJuego/VsJuegoLinux": ELF, "VsJuego/assets/x.png": "1"})}, category=EXE)
    d = client.details(20)
    target = installer.install_game(d, d.files[0], games)
    assert target == games / "Vs Juego" and (target / "VsJuego.exe").exists()
    exes = installer.find_executables(target)
    assert [(e.path.name, e.windows) for e in exes] == [("VsJuego.exe", True), ("VsJuegoLinux", False)]
    assert (target / "VsJuegoLinux").stat().st_mode & stat.S_IXUSR
    assert not (target / "lime.ndll").stat().st_mode & stat.S_IXUSR
    assert installer.list_installed(games)[0].mod_id == 20


def test_install_game_requires_games_dir(fake_gb, client, tmp_path):
    fake_gb.add_mod(21, "Juego", {"j.zip": make_zip({"a.exe": "MZ"})}, category=EXE)
    d = client.details(21)
    with pytest.raises(installer.MissingModsDirError, match="juegos"):
        installer.install_game(d, d.files[0], tmp_path / "no-existe")


def test_launch_help():
    folder = Path("/juegos/X")
    text = installer.launch_help(folder, [installer.Executable(folder / "X.exe", True)])
    assert "Proton" in text and "/juegos/X/X.exe" in text
    linux = installer.launch_help(folder, [installer.Executable(folder / "X", False)])
    assert "Linux" in linux and "Proton" not in linux
    assert "ningún ejecutable" in installer.launch_help(folder, [])
