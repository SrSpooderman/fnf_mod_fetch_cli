"""Safe extraction of .zip (standard library) and .rar/.7z (system tool)."""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

ZIP_SUFFIXES = (".zip",)
EXTERNAL_SUFFIXES = (".rar", ".7z")
SUPPORTED_SUFFIXES = ZIP_SUFFIXES + EXTERNAL_SUFFIXES
# Preference per format. Some 7-Zip builds (Fedora's 7zip package, for
# example) cannot open RAR, so .rar tries unrar/unar first and every
# available tool is tried in order until one can read the archive.
TOOLS = {
    ".rar": ("unrar", "unar", "7zz", "7z", "7za", "bsdtar"),
    ".7z": ("7zz", "7z", "7za", "unar", "bsdtar"),
}
TOOL_TIMEOUT = 3600


class ArchiveError(Exception):
    """The archive cannot be extracted safely. The message is meant for the user."""


class MissingToolError(ArchiveError):
    def __init__(self, suffix: str) -> None:
        packages = "unrar o unar" if suffix == ".rar" else "7zip (o p7zip) o unar"
        super().__init__(
            f"Para extraer archivos {suffix} hace falta una herramienta del sistema. "
            f"Instala {packages} con el gestor de paquetes de tu sistema."
        )


@dataclass(frozen=True)
class Tool:
    name: str
    path: str


def suffix_of(file_name: str) -> str:
    return Path(file_name.lower()).suffix


def is_supported(file_name: str) -> bool:
    return suffix_of(file_name) in SUPPORTED_SUFFIXES


def find_tools(suffix: str = ".7z") -> list[Tool]:
    """Available tools for ``suffix``, in order of preference."""
    tools = []
    for name in TOOLS.get(suffix, ()):
        path = shutil.which(name)
        if path:
            tools.append(Tool(name, path))
    return tools


def find_tool(suffix: str = ".7z") -> Tool | None:
    tools = find_tools(suffix)
    return tools[0] if tools else None


def can_extract(file_name: str) -> str | None:
    """Return why ``file_name`` cannot be extracted here, or None if it can.

    Checked before downloading, so a missing tool never wastes a download.
    """
    suffix = suffix_of(file_name)
    if suffix in ZIP_SUFFIXES:
        return None
    if suffix in EXTERNAL_SUFFIXES:
        return None if find_tools(suffix) else str(MissingToolError(suffix))
    return f"{file_name}: formato no soportado (solo .zip, .rar y .7z)."


def check_member_name(name: str) -> None:
    normalized = name.replace("\\", "/")
    parts = PurePosixPath(normalized).parts
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized) or ".." in parts:
        raise ArchiveError(f"El archivo contiene una ruta peligrosa: {name}")


def _run(args: list[str]) -> str:
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=TOOL_TIMEOUT,
                                env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ArchiveError(f"No se pudo ejecutar {args[0]}: {exc}") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip().splitlines()[-1:] or [""]
        raise ArchiveError(f"{Path(args[0]).name} no pudo leer el archivo: {detail[0]}")
    return result.stdout


def list_members(tool: Tool, archive: Path) -> list[str]:
    """List the paths inside an archive with the given external tool."""
    if tool.name in ("7zz", "7z", "7za"):
        out = _run([tool.path, "l", "-slt", "-ba", "-p", str(archive)])
        return [line[7:] for line in out.splitlines() if line.startswith("Path = ")]
    if tool.name == "unrar":
        return [line for line in _run([tool.path, "lb", "-p-", str(archive)]).splitlines() if line]
    if tool.name == "unar":
        lsar = shutil.which("lsar")
        if not lsar:
            raise ArchiveError("Falta lsar (viene con unar) para revisar el archivo antes de extraerlo")
        data = json.loads(_run([lsar, "-j", str(archive)]))
        return [entry.get("XADFileName", "") for entry in data.get("lsarContents", [])]
    return [line for line in _run([tool.path, "-tf", str(archive)]).splitlines() if line]


def _extract_with(tool: Tool, archive: Path, dest: Path) -> None:
    for name in list_members(tool, archive):
        check_member_name(name)
    if tool.name in ("7zz", "7z", "7za"):
        _run([tool.path, "x", "-y", "-p", "-bd", f"-o{dest}", str(archive)])
    elif tool.name == "unrar":
        _run([tool.path, "x", "-o+", "-p-", "-y", str(archive), f"{dest}{os.sep}"])
    elif tool.name == "unar":
        _run([tool.path, "-q", "-f", "-D", "-o", str(dest), str(archive)])
    else:
        _run([tool.path, "-xf", str(archive), "-C", str(dest)])


def _extract_external(archive: Path, dest: Path, suffix: str | None = None) -> None:
    """Extract with the first available tool that can read the archive.

    Why it exists: tool support differs by build (RAR5 is missing from some
    7-Zip packages). A tool that fails to read the archive is skipped and the
    next one is tried; partial output is removed between attempts. Dangerous
    member names stop immediately instead of trying another tool.
    """
    suffix = suffix or archive.suffix.lower()
    tools = find_tools(suffix)
    if not tools:
        raise MissingToolError(suffix)
    errors = []
    for tool in tools:
        try:
            _extract_with(tool, archive, dest)
            return
        except ArchiveError as exc:
            if "peligrosa" in str(exc):
                raise
            errors.append(str(exc))
            for child in dest.iterdir():
                shutil.rmtree(child) if child.is_dir() and not child.is_symlink() else child.unlink()
    raise ArchiveError(errors[-1] if len(errors) == 1 else
                       "Ninguna herramienta pudo leer el archivo: " + " | ".join(errors))


def _extract_zip(archive: Path, dest: Path) -> None:
    try:
        with zipfile.ZipFile(archive) as zf:
            for info in zf.infolist():
                check_member_name(info.filename)
                if stat.S_ISLNK(info.external_attr >> 16):
                    raise ArchiveError(f"El archivo contiene un enlace simbólico: {info.filename}")
            zf.extractall(dest)
    except zipfile.BadZipFile as exc:
        raise ArchiveError("El archivo descargado no es un zip válido") from exc


def _check_tree(dest: Path) -> None:
    """Reject links and anything outside ``dest`` after extraction.

    Why it exists: external tools are trusted less than zipfile; whatever they
    wrote is checked again so a crafted archive cannot leave a link pointing
    outside the extraction folder.
    """
    root = dest.resolve()
    for current, dirs, files in os.walk(dest):
        for name in dirs + files:
            path = Path(current) / name
            if path.is_symlink():
                raise ArchiveError(f"El archivo contiene un enlace simbólico: {path.relative_to(dest)}")
            if root not in path.resolve().parents:
                raise ArchiveError(f"El archivo escribe fuera de su carpeta: {name}")


def extract(archive: Path, dest: Path, file_name: str | None = None) -> None:
    """Extract ``archive`` into the existing folder ``dest``.

    ``file_name`` (the original name) decides the format, because downloads are
    stored under a temporary name. Raises ArchiveError (or MissingToolError).
    """
    suffix = suffix_of(file_name or archive.name)
    if suffix in ZIP_SUFFIXES:
        _extract_zip(archive, dest)
    elif suffix in EXTERNAL_SUFFIXES:
        _extract_external(archive, dest, suffix)
    else:
        raise ArchiveError(f"Formato no soportado: {suffix or 'sin extensión'}")
    _check_tree(dest)
