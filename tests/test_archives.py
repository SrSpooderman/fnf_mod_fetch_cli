import shutil
import subprocess

import pytest

from fnf_mod_fetch import archives
from tests.conftest import make_zip

SEVEN = next((tool for tool in archives.find_tools(".7z") if tool.name in ("7zz", "7z", "7za")), None)
HAS_7Z = SEVEN is not None
needs_7z = pytest.mark.skipif(not HAS_7Z, reason="7-Zip no disponible")


def seven_zip(tmp_path, build, name="a.7z", extra=()):
    src = tmp_path / "src"
    src.mkdir()
    build(src)
    out = tmp_path / name
    subprocess.run([SEVEN.path, "a", "-bd", "-y", *extra, str(out), "."], cwd=src,
                   check=True, capture_output=True)
    return out


def test_can_extract(monkeypatch):
    assert archives.can_extract("x.ZIP") is None
    assert "no soportado" in archives.can_extract("x.exe")
    monkeypatch.setattr(archives.shutil, "which", lambda name: None)
    assert "unrar" in archives.can_extract("x.rar")
    assert "7zip" in archives.can_extract("x.7z")
    with pytest.raises(archives.MissingToolError):
        archives._extract_external(__import__("pathlib").Path("x.7z"), __import__("pathlib").Path("."))


def test_zip_extracts(tmp_path):
    archive = tmp_path / "a.bin"
    archive.write_bytes(make_zip({"d/x.txt": "1"}))
    dest = tmp_path / "out"
    dest.mkdir()
    archives.extract(archive, dest, "original.zip")
    assert (dest / "d" / "x.txt").read_text() == "1"


@needs_7z
def test_7z_extracts(tmp_path):
    def build(src):
        (src / "Juego").mkdir()
        (src / "Juego" / "a.txt").write_text("hola")

    archive = seven_zip(tmp_path, build)
    dest = tmp_path / "out"
    dest.mkdir()
    archives.extract(archive, dest)
    assert (dest / "Juego" / "a.txt").read_text() == "hola"


@needs_7z
def test_7z_with_symlink_is_rejected(tmp_path):
    def build(src):
        (src / "link").symlink_to("/etc/passwd")

    archive = seven_zip(tmp_path, build, extra=("-snl",))
    dest = tmp_path / "out"
    dest.mkdir()
    with pytest.raises(archives.ArchiveError, match="enlace"):
        archives.extract(archive, dest)


@needs_7z
def test_dangerous_names_listed_by_tool_are_rejected(tmp_path, monkeypatch):
    archive = tmp_path / "a.7z"
    archive.write_bytes(b"")
    monkeypatch.setattr(archives, "list_members", lambda tool, path: ["bien.txt", "../fuera.txt"])
    with pytest.raises(archives.ArchiveError, match="peligrosa"):
        archives.extract(archive, tmp_path)


@needs_7z
def test_corrupt_archive_reports_error(tmp_path):
    archive = tmp_path / "roto.7z"
    archive.write_bytes(b"esto no es 7z")
    dest = tmp_path / "out"
    dest.mkdir()
    with pytest.raises(archives.ArchiveError):
        archives.extract(archive, dest)


def test_unsupported_format(tmp_path):
    with pytest.raises(archives.ArchiveError, match="no soportado"):
        archives.extract(tmp_path / "x.tar", tmp_path)


def test_tool_order_depends_on_format(monkeypatch):
    monkeypatch.setattr(archives.shutil, "which", lambda name: f"/usr/bin/{name}")
    assert archives.find_tool(".rar").name == "unrar"
    assert archives.find_tool(".7z").name == "7zz"


def test_falls_back_to_next_tool(monkeypatch, tmp_path):
    tools = [archives.Tool("7z", "/x/7z"), archives.Tool("unar", "/x/unar")]
    monkeypatch.setattr(archives, "find_tools", lambda suffix: tools)
    used = []

    def fake_extract(tool, archive, dest):
        used.append(tool.name)
        (dest / "parcial").write_text("x")
        if tool.name == "7z":
            raise archives.ArchiveError("7z no pudo leer el archivo")
        (dest / "ok.txt").write_text("1")

    monkeypatch.setattr(archives, "_extract_with", fake_extract)
    archives._extract_external(tmp_path / "a.rar", tmp_path, ".rar")
    assert used == ["7z", "unar"] and (tmp_path / "ok.txt").exists()


def test_dangerous_name_does_not_try_other_tools(monkeypatch, tmp_path):
    tools = [archives.Tool("7z", "/x/7z"), archives.Tool("unar", "/x/unar")]
    monkeypatch.setattr(archives, "find_tools", lambda suffix: tools)
    monkeypatch.setattr(archives, "list_members", lambda tool, path: ["../fuera"])
    with pytest.raises(archives.ArchiveError, match="peligrosa"):
        archives._extract_external(tmp_path / "a.7z", tmp_path, ".7z")


def test_all_tools_failing_reports_errors(monkeypatch, tmp_path):
    tools = [archives.Tool("7z", "/x/7z"), archives.Tool("unar", "/x/unar")]
    monkeypatch.setattr(archives, "find_tools", lambda suffix: tools)

    def fail(tool, archive, dest):
        raise archives.ArchiveError(f"{tool.name} falló")

    monkeypatch.setattr(archives, "_extract_with", fail)
    with pytest.raises(archives.ArchiveError, match="Ninguna herramienta"):
        archives._extract_external(tmp_path / "a.rar", tmp_path, ".rar")
