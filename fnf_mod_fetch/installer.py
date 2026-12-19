"""Download, verification and installation of mods into a ``mods/`` folder."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import stat
import tempfile
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from fnf_mod_fetch import engines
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
    """The mods folder does not exist. It is never created implicitly."""

    def __init__(self, path: Path) -> None:
        super().__init__(f"La carpeta de mods no existe: {path}")
        self.path = path


class ModExistsError(InstallError):
    """The target folder already exists and overwriting was not allowed."""

    def __init__(self, path: Path) -> None:
        super().__init__(f"Ya existe {path.name} en la carpeta de mods")
        self.path = path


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
    """Return why a file cannot be installed as a mod, or None if it can."""
    if details.is_executable:
        return (
            "Este mod es un juego completo (categoría Executables), no un mod para "
            f"Psych Engine. Descárgalo desde {details.url} y ejecútalo por separado."
        )
    if not file.is_zip:
        return (
            f"{file.name} no es un .zip y no se puede extraer automáticamente. "
            f"Descárgalo desde {details.url}."
        )
    return None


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


def require_mods_dir(mods_dir: Path) -> None:
    if not mods_dir.is_dir():
        raise MissingModsDirError(mods_dir)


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


def _check_members(archive: zipfile.ZipFile) -> None:
    for info in archive.infolist():
        name = info.filename.replace("\\", "/")
        parts = PurePosixPath(name).parts
        if name.startswith("/") or re.match(r"^[A-Za-z]:", name) or ".." in parts:
            raise InstallError(f"El zip contiene una ruta peligrosa: {info.filename}")
        if stat.S_ISLNK(info.external_attr >> 16):
            raise InstallError(f"El zip contiene un enlace simbólico: {info.filename}")


def _content_root(extracted: Path) -> Path:
    """Find the folder that holds the mod content inside an extracted zip.

    Why it exists: many zips wrap the mod in one or more extra folders (for
    example ``ModName/`` or ``mods/ModName/``), sometimes next to a loose
    readme; Psych Engine only sees the mod if its content sits directly in
    ``mods/<folder>/``. A wrapper is a single folder that is not a content
    folder such as ``songs``; loose documentation files beside it are ignored
    when deciding and moved into it. Raises InstallError if the zip looks like
    a whole game (it contains an .exe).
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
    if any(e.suffix.lower() == ".exe" for e in root.iterdir() if e.is_file()):
        raise InstallError("El zip contiene un ejecutable: parece un juego completo, no un mod")
    return root


def install_zip(zip_path: Path, mods_dir: Path, folder: str, overwrite: bool = False,
                marker: dict | None = None) -> Path:
    """Extract a mod zip into ``mods_dir/folder`` and return the final path.

    Raises MissingModsDirError if ``mods_dir`` does not exist, ModExistsError
    if the folder exists and ``overwrite`` is False, and InstallError for
    invalid or unsafe archives. The existing folder is only replaced after the
    new content was extracted successfully.
    """
    require_mods_dir(mods_dir)
    target = _inside(mods_dir, folder)
    if target.exists() and not overwrite:
        raise ModExistsError(target)
    with tempfile.TemporaryDirectory(prefix=".fnf-mod-fetch-", dir=mods_dir) as tmp:
        extracted = Path(tmp) / "x"
        try:
            with zipfile.ZipFile(zip_path) as archive:
                _check_members(archive)
                archive.extractall(extracted)
        except zipfile.BadZipFile as exc:
            raise InstallError("El archivo descargado no es un zip válido") from exc
        if not extracted.exists() or not any(extracted.iterdir()):
            raise InstallError("El zip está vacío")
        root = _content_root(extracted)
        if marker is not None:
            (root / MARKER).write_text(json.dumps(marker, ensure_ascii=False), encoding="utf-8")
        if target.exists():
            shutil.rmtree(target)
        shutil.move(str(root), str(target))
    return target


def install_mod(details: ModDetails, file: ModFile, mods_dir: Path, overwrite: bool = False,
                progress: ProgressCallback | None = None,
                cancelled: Callable[[], bool] | None = None) -> Path:
    """Check, download and install one file of a mod. Returns the mod folder.

    Raises MissingModsDirError before downloading if ``mods_dir`` is missing.
    """
    reason = blocking_reason(details, file)
    if reason:
        raise InstallError(reason)
    require_mods_dir(mods_dir)
    folder = safe_folder_name(details.name)
    target = mods_dir / folder
    if target.exists() and not overwrite:
        raise ModExistsError(target)
    # Download next to the destination: /tmp is often RAM-backed and mods can
    # be hundreds of MB.
    with tempfile.TemporaryDirectory(prefix=".fnf-mod-fetch-dl-", dir=mods_dir) as tmp:
        zip_path = download(file.url, Path(tmp) / "mod.zip", file.md5, progress, cancelled)
        marker = {"id": details.id, "name": details.name, "file": file.name, "url": details.url}
        return install_zip(zip_path, mods_dir, folder, overwrite=overwrite, marker=marker)
