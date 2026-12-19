"""Command line entry point: interactive interface or script subcommands."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from fnf_mod_fetch import __version__, config, installer
from fnf_mod_fetch.gamebanana import GameBananaClient, GameBananaError, ModDetails, ModFile


def _size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return str(n)


def _require_mods_dir(args: argparse.Namespace) -> Path:
    mods_dir = config.resolve_mods_dir(args.mods_dir)
    if mods_dir is None:
        raise SystemExit(
            "No hay carpeta de mods configurada. Usa --mods-dir RUTA, la variable "
            f"{config.ENV_VAR} o ejecuta fnf-mod-fetch sin argumentos para configurarla."
        )
    return mods_dir


def _confirm(question: str) -> bool:
    try:
        return input(f"{question} [s/N] ").strip().lower() in ("s", "si", "sí", "y", "yes")
    except EOFError:
        return False


def cmd_search(args: argparse.Namespace, client: GameBananaClient) -> int:
    mods, more = client.search(" ".join(args.query), args.page)
    if not mods:
        print("Sin resultados.")
        return 0
    for m in mods:
        tag = " [EXE]" if m.is_executable else ""
        print(f"{m.id:>8}  {m.name}{tag}  — {m.author} ({m.category})")
    if more:
        print(f"\nHay más resultados: --page {args.page + 1}")
    return 0


def _print_files(details: ModDetails) -> None:
    print(f"{details.name} — {details.author} ({details.category})\n{details.url}")
    if not details.files:
        print("\nNo tiene archivos alojados en GameBanana. Descárgalo desde la página del mod.")
        return
    for i, f in enumerate(details.files, 1):
        print(f"  {i}. {f.name}  {_size(f.size)}  análisis: {f.analysis}  {f.description}".rstrip())


def cmd_files(args: argparse.Namespace, client: GameBananaClient) -> int:
    _print_files(client.details(args.id))
    return 0


class _Progress:
    """Print download progress on one line, only when the percentage changes."""

    def __init__(self) -> None:
        self.last = -1

    def __call__(self, received: int, total: int) -> None:
        if total:
            pct = received * 100 // total
            if pct != self.last:
                self.last = pct
                print(f"\r  {pct:3d}%  {_size(received)} / {_size(total)}", end="", flush=True)
        elif received // (1024 * 1024) != self.last:
            self.last = received // (1024 * 1024)
            print(f"\r  {_size(received)}", end="", flush=True)


def cmd_install(args: argparse.Namespace, client: GameBananaClient) -> int:
    mods_dir = _require_mods_dir(args)
    details = client.details(args.id)
    if not details.files:
        _print_files(details)
        return 1
    if args.file is None and len(details.files) > 1:
        _print_files(details)
        print("\nEl mod tiene varios archivos: elige uno con --file N.")
        return 1
    index = (args.file or 1) - 1
    if not 0 <= index < len(details.files):
        print(f"--file debe estar entre 1 y {len(details.files)}.")
        return 1
    file: ModFile = details.files[index]
    reason = installer.blocking_reason(details, file)
    if reason:
        print(reason)
        return 1
    target = mods_dir / installer.safe_folder_name(details.name)
    if target.exists() and not args.force and not _confirm(f"Ya existe {target.name}. ¿Sobrescribir?"):
        print("Cancelado.")
        return 1
    print(f"Descargando {file.name} ({_size(file.size)})…")
    path = installer.install_mod(details, file, mods_dir, overwrite=True, progress=_Progress())
    print(f"\nInstalado en {path}")
    return 0


def cmd_list(args: argparse.Namespace, client: GameBananaClient) -> int:
    mods = installer.list_installed(_require_mods_dir(args))
    if not mods:
        print("No hay mods instalados.")
    for m in mods:
        print(f"{m.folder}" + (f"  (GameBanana {m.mod_id})" if m.mod_id else ""))
    return 0


def cmd_remove(args: argparse.Namespace, client: GameBananaClient) -> int:
    mods_dir = _require_mods_dir(args)
    if not args.yes and not _confirm(f"¿Eliminar {args.folder}?"):
        print("Cancelado.")
        return 1
    installer.remove_mod(mods_dir, args.folder)
    print(f"Eliminado {args.folder}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fnf-mod-fetch",
        description="Busca, descarga e instala mods de FNF desde GameBanana. "
        "Sin subórdenes abre la interfaz interactiva.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--mods-dir", help="carpeta mods/ de Psych Engine o Psych Online")
    sub = parser.add_subparsers(dest="command")

    p = sub.add_parser("search", help="buscar mods")
    p.add_argument("query", nargs="*", help="texto a buscar (vacío: mods recientes)")
    p.add_argument("--page", type=int, default=1)
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("files", help="ver los archivos de un mod")
    p.add_argument("id", type=int)
    p.set_defaults(func=cmd_files)

    p = sub.add_parser("install", help="instalar un mod")
    p.add_argument("id", type=int)
    p.add_argument("--file", type=int, help="número de archivo (ver 'files')")
    p.add_argument("--force", action="store_true", help="sobrescribir sin preguntar")
    p.set_defaults(func=cmd_install)

    p = sub.add_parser("list", help="listar mods instalados")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("remove", help="eliminar un mod instalado")
    p.add_argument("folder", help="nombre de la carpeta (ver 'list')")
    p.add_argument("-y", "--yes", action="store_true", help="no pedir confirmación")
    p.set_defaults(func=cmd_remove)
    return parser


def main(argv: list[str] | None = None, client: GameBananaClient | None = None) -> int:
    args = build_parser().parse_args(argv)
    client = client or GameBananaClient()
    if args.command is None:
        from fnf_mod_fetch.tui.app import FnfModFetchApp

        FnfModFetchApp(client, config.resolve_mods_dir(args.mods_dir)).run()
        return 0
    try:
        return args.func(args, client)
    except (GameBananaError, installer.InstallError) as exc:
        print(f"\nError: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCancelado.", file=sys.stderr)
        return 130
