"""Download, verification and installation of mods (``mods/``) and full games."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import os
import stat
import tempfile
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from fnf_mod_fetch import archives, engines
from fnf_mod_fetch.gamebanana import TIMEOUT, USER_AGENT, ModDetails, ModFile

MARKER = ".fnf-mod-fetch.json"
CHUNK = 64 * 1024

# Folders that belong to the content of a Psych Engine mod. A zip whose only
# top-level entry is one of these must not be flattened.
CONTENT_DIRS = {
    "data", "songs", "images", "music", "sounds", "shaders", "scripts",
    "characters", "stages", "weeks", "videos", "fonts", "custom_events",
    "custom_notetypes", "options",
}

IGNORED_NAMES = {"__MACOSX", ".DS_Store", "Thumbs.db", "desktop.ini"}
DOC_SUFFIXES = {".txt", ".md", ".url", ".html", ".htm", ".pdf", ".rtf", ".lnk"}

ProgressCallback = Callable[[int, int], None]


class InstallError(Exception):
    """The mod cannot be installed. The message is meant for the user."""


class MissingModsDirError(InstallError):
    """The mods (or games) folder does not exist. It is never created implicitly."""

    def __init__(self, path: Path, what: str = "mods") -> None:
        super().__init__(f"La carpeta de {what} no existe: {path}")
        self.path = path


class ModExistsError(InstallError):
    """The target folder already exists and overwriting was not allowed."""

    def __init__(self, path: Path) -> None:
        super().__init__(f"Ya existe {path.name} en {path.parent}")
        self.path = path


@dataclass(frozen=True)
class Executable:
    path: Path
    windows: bool


@dataclass(frozen=True)
class InstalledMod:
    folder: str
    mod_id: int | None = None
    name: str | None = None


def safe_folder_name(name: str) -> str:
    """Turn a mod name into a folder name valid on any filesystem."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    return cleaned[:80].rstrip(" .") or "mod"


def blocking_reason(details: ModDetails, file: ModFile) -> str | None:
    """Return why a file cannot be installed as a mod, or None if it can.

    Full games are not refused for good: they go through install_game.
    """
    if details.is_executable:
        return "Este mod es un juego completo (categoría Executables): se instala en la carpeta de juegos."
    return format_reason(details, file)


def format_reason(details: ModDetails, file: ModFile) -> str | None:
    """Return why the file's archive format cannot be extracted here, or None."""
    reason = archives.can_extract(file.name)
    return f"{reason}\nTambién puedes descargarlo desde {details.url}." if reason else None


def analysis_warning(file: ModFile) -> str | None:
    """Warn when GameBanana's file analysis is not "ok" (RF-25)."""
    if file.analysis.lower() == "ok":
        return None
    return (f"El análisis de GameBanana de {file.name} no es «ok» (resultado: {file.analysis}). "
            "Puede contener algo no deseado.")


def engine_mismatch(details: ModDetails, game_engine: str) -> str | None:
    """Return a warning if the mod targets another engine than the game.

    Mods whose engine is unknown (legacy or other categories) give no warning.
    """
    mod_engine = details.engine
    if mod_engine in engines.ENGINES and mod_engine != game_engine:
        return (
            f"Este mod es para {engines.label(mod_engine)} y el juego activo usa "
            f"{engines.label(game_engine)}. Puede que no funcione."
        )
    return None


def require_mods_dir(mods_dir: Path, what: str = "mods") -> None:
    if not mods_dir.is_dir():
        raise MissingModsDirError(mods_dir, what)


def list_installed(mods_dir: Path) -> list[InstalledMod]:
    if not mods_dir.is_dir():
        return []
    result = []
    for entry in sorted(mods_dir.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        mod_id = name = None
        try:
            info = json.loads((entry / MARKER).read_text(encoding="utf-8"))
            mod_id, name = int(info["id"]), info.get("name")
        except (OSError, ValueError, KeyError, TypeError):
            pass
        result.append(InstalledMod(entry.name, mod_id, name))
    return result


def installed_ids(mods_dir: Path) -> set[int]:
    return {m.mod_id for m in list_installed(mods_dir) if m.mod_id is not None}


def _inside(mods_dir: Path, folder: str) -> Path:
    target = (mods_dir / folder).resolve()
    if target.parent != mods_dir.resolve() or folder in ("", ".", ".."):
        raise InstallError(f"Nombre de carpeta no válido: {folder!r}")
    return target


def remove_mod(mods_dir: Path, folder: str) -> None:
    target = _inside(mods_dir, folder)
    if not target.is_dir():
        raise InstallError(f"No existe el mod {folder}")
    shutil.rmtree(target)


def download(url: str, dest: Path, expected_md5: str | None = None,
             progress: ProgressCallback | None = None,
             cancelled: Callable[[], bool] | None = None) -> Path:
    """Download ``url`` to ``dest`` and verify its MD5 checksum.

    Why it exists: GameBanana publishes an MD5 per file, so a truncated or
    altered download is detected before anything is extracted. Raises
    InstallError on network errors, cancellation or checksum mismatch; the
    partial file is deleted in every failure case.
    """
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    digest = hashlib.md5()
    received = 0
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response, dest.open("wb") as out:
            total = int(response.headers.get("Content-Length") or 0)
            while chunk := response.read(CHUNK):
                if cancelled and cancelled():
                    raise InstallError("Descarga cancelada")
                out.write(chunk)
                digest.update(chunk)
                received += len(chunk)
                if progress:
                    progress(received, total)
    except InstallError:
        dest.unlink(missing_ok=True)
        raise
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        dest.unlink(missing_ok=True)
        raise InstallError(f"Error al descargar: {exc}") from exc
    if expected_md5 and digest.hexdigest().lower() != expected_md5.lower():
        dest.unlink(missing_ok=True)
        raise InstallError("La suma MD5 no coincide: la descarga está dañada")
    return dest


def _content_root(extracted: Path, allow_exe: bool = False) -> Path:
    """Find the folder that holds the content inside an extracted archive.

    Why it exists: many archives wrap the mod in one or more extra folders
    (for example ``ModName/`` or ``mods/ModName/``), sometimes next to a loose
    readme; Psych Engine only sees the mod if its content sits directly in
    ``mods/<folder>/``. A wrapper is a single folder that is not a content
    folder such as ``songs``; loose documentation files beside it are ignored
    when deciding and moved into it. For mods (``allow_exe`` False) raises
    InstallError if the archive looks like a whole game (it contains an .exe).
    """
    root = extracted
    while True:
        entries = [e for e in root.iterdir() if e.name not in IGNORED_NAMES]
        docs = [e for e in entries if e.is_file() and e.suffix.lower() in DOC_SUFFIXES]
        rest = [e for e in entries if e not in docs]
        if len(rest) == 1 and rest[0].is_dir() and rest[0].name.lower() not in CONTENT_DIRS:
            for doc in docs:
                if not (rest[0] / doc.name).exists():
                    doc.rename(rest[0] / doc.name)
            root = rest[0]
            continue
        break
    if not allow_exe and any(e.suffix.lower() == ".exe" for e in root.iterdir() if e.is_file()):
        raise InstallError("El archivo contiene un ejecutable: parece un juego completo, no un mod")
    return root


def install_archive(archive_path: Path, parent: Path, folder: str, overwrite: bool = False,
                    marker: dict | None = None, file_name: str | None = None,
                    allow_exe: bool = False, what: str = "mods") -> Path:
    """Extract an archive into ``parent/folder`` and return the final path.

    ``file_name`` is the original name and decides the format (.zip, .rar,
    .7z). Raises MissingModsDirError if ``parent`` does not exist,
    ModExistsError if the folder exists and ``overwrite`` is False, and
    InstallError for invalid or unsafe archives. The existing folder is only
    replaced after the new content was extracted successfully.
    """
    require_mods_dir(parent, what)
    target = _inside(parent, folder)
    if target.exists() and not overwrite:
        raise ModExistsError(target)
    with tempfile.TemporaryDirectory(prefix=".fnf-mod-fetch-", dir=parent) as tmp:
        extracted = Path(tmp) / "x"
        extracted.mkdir()
        try:
            archives.extract(archive_path, extracted, file_name or archive_path.name)
        except archives.ArchiveError as exc:
            raise InstallError(str(exc)) from exc
        if not any(extracted.iterdir()):
            raise InstallError("El archivo está vacío")
        root = _content_root(extracted, allow_exe)
        if marker is not None:
            (root / MARKER).write_text(json.dumps(marker, ensure_ascii=False), encoding="utf-8")
        if target.exists():
            shutil.rmtree(target)
        shutil.move(str(root), str(target))
    return target


def install_zip(zip_path: Path, mods_dir: Path, folder: str, overwrite: bool = False,
                marker: dict | None = None) -> Path:
    """Extract a mod zip into ``mods_dir/folder`` (see install_archive)."""
    return install_archive(zip_path, mods_dir, folder, overwrite, marker, file_name="mod.zip")


def _download_and_install(details: ModDetails, file: ModFile, parent: Path, overwrite: bool,
                          progress: ProgressCallback | None, cancelled: Callable[[], bool] | None,
                          allow_exe: bool, what: str) -> Path:
    reason = format_reason(details, file)
    if reason:
        raise InstallError(reason)
    require_mods_dir(parent, what)
    folder = safe_folder_name(details.name)
    if (parent / folder).exists() and not overwrite:
        raise ModExistsError(parent / folder)
    # Download next to the destination: /tmp is often RAM-backed and files can
    # be hundreds of MB.
    with tempfile.TemporaryDirectory(prefix=".fnf-mod-fetch-dl-", dir=parent) as tmp:
        archive = download(file.url, Path(tmp) / ("download" + archives.suffix_of(file.name)),
                           file.md5, progress, cancelled)
        marker = {"id": details.id, "name": details.name, "file": file.name, "url": details.url}
        return install_archive(archive, parent, folder, overwrite=overwrite, marker=marker,
                               file_name=file.name, allow_exe=allow_exe, what=what)


def install_mod(details: ModDetails, file: ModFile, mods_dir: Path, overwrite: bool = False,
                progress: ProgressCallback | None = None,
                cancelled: Callable[[], bool] | None = None) -> Path:
    """Check, download and install one file of a mod. Returns the mod folder.

    Raises MissingModsDirError before downloading if ``mods_dir`` is missing.
    """
    reason = blocking_reason(details, file)
    if reason:
        raise InstallError(reason)
    return _download_and_install(details, file, mods_dir, overwrite, progress, cancelled,
                                 allow_exe=False, what="mods")


def install_game(details: ModDetails, file: ModFile, games_dir: Path, overwrite: bool = False,
                 progress: ProgressCallback | None = None,
                 cancelled: Callable[[], bool] | None = None) -> Path:
    """Download and extract a full game into ``games_dir/<name>``.

    Linux executables found inside get the executable permission. Raises
    MissingModsDirError (what="juegos") before downloading if ``games_dir`` is
    missing.
    """
    target = _download_and_install(details, file, games_dir, overwrite, progress, cancelled,
                                   allow_exe=True, what="juegos")
    find_executables(target, make_executable=True)
    return target


# Executables that are installers or helpers, not the game itself.
_HELPER_EXE = re.compile(r"(unins\d*|crash|vc_?redist|dxsetup|directx|setup)", re.I)
_LINUX_SUFFIXES = {"", ".x86_64", ".appimage", ".sh"}


def _is_elf(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            return handle.read(4) == b"\x7fELF"
    except OSError:
        return False


def find_executables(folder: Path, make_executable: bool = False, max_depth: int = 2) -> list[Executable]:
    """Find the game executables in ``folder``, shallowest first.

    Why it exists: after extracting a full game the user needs to know which
    file to launch. ``.exe`` files are Windows games (installer helpers are
    skipped); Linux games are ELF files without a library extension, or
    ``.x86_64``/``.AppImage``/``.sh``. With ``make_executable`` the Linux ones
    get ``chmod +x``, since zip archives often lose that permission.
    """
    found: list[tuple[int, Executable]] = []
    base_depth = len(folder.parts)
    for current, dirs, files in os.walk(folder):
        depth = len(Path(current).parts) - base_depth
        if depth >= max_depth:
            dirs[:] = []
        dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in ("assets", "mods")]
        for name in files:
            path = Path(current) / name
            suffix = path.suffix.lower()
            if suffix == ".exe":
                if not _HELPER_EXE.search(path.stem):
                    found.append((depth, Executable(path, True)))
            elif suffix in _LINUX_SUFFIXES and (suffix in (".x86_64", ".appimage", ".sh") or _is_elf(path)):
                if make_executable:
                    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
                found.append((depth, Executable(path, False)))
    return [e for _, e in sorted(found, key=lambda item: (item[0], str(item[1].path).lower()))]


def launch_help(folder: Path, executables: list[Executable]) -> str:
    """Text explaining how to start an installed full game."""
    if not executables:
        return (f"Instalado en {folder}.\nNo se ha encontrado ningún ejecutable: revisa la carpeta "
                "y las instrucciones del mod.")
    lines = [f"Instalado en {folder}.", ""]
    linux = [e for e in executables if not e.windows]
    windows = [e for e in executables if e.windows]
    if linux:
        lines.append("Ejecutable de Linux (ya tiene permiso de ejecución):")
        lines += [f"  {e.path}" for e in linux[:3]]
        lines.append("")
    if windows:
        lines.append("Ejecutable de Windows:")
        lines += [f"  {e.path}" for e in windows[:3]]
        lines += [
            "",
            "Para jugarlo en Linux con Steam: Juegos → Añadir un juego que no es de Steam → "
            "Examinar y elige el .exe; después Propiedades → Compatibilidad → activa Proton.",
            "Con Lutris: Añadir juego → Añadir juego instalado localmente → runner Wine.",
        ]
    return "\n".join(lines).rstrip()
