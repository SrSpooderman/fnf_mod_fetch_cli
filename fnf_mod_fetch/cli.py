"""Command line entry point: interactive interface or script subcommands."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from fnf_mod_fetch import __version__, archives, config, detect, engines, installer
from fnf_mod_fetch.config import ConfigError, Game, Settings
from fnf_mod_fetch.gamebanana import GameBananaClient, GameBananaError, ModDetails, ModFile


class CliError(Exception):
    """Error shown to the user without a traceback."""


def _size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return str(n)


def _interactive() -> bool:
    return sys.stdin.isatty()


def _ask(question: str) -> str:
    try:
        return input(question).strip()
    except EOFError:
        return ""


def _confirm(question: str, args: argparse.Namespace | None = None) -> bool:
    if args is not None and getattr(args, "yes", False):
        return True
    return _ask(f"{question} [s/N] ").lower() in ("s", "si", "sí", "y", "yes")


def _has_override(args: argparse.Namespace) -> bool:
    return bool(args.mods_dir or os.environ.get(config.ENV_VAR))


# ------------------------------------------------------------------ game and folder

def _game(args: argparse.Namespace, required: bool = True) -> Game | None:
    game = config.resolve_game(config.load(), args.game, args.mods_dir)
    if game is None and required:
        raise CliError(
            "No hay ningún juego configurado. Opciones:\n"
            "  fnf-mod-fetch config detect                  (ver juegos encontrados)\n"
            "  fnf-mod-fetch config add NOMBRE --engine psych --mods-dir RUTA\n"
            f"  --mods-dir RUTA o la variable {config.ENV_VAR} para una sola ejecución\n"
            "  fnf-mod-fetch                                (interfaz, con asistente)"
        )
    return game


def ensure_mods_dir(path: Path, create: bool = False) -> Path:
    """Make sure ``path`` exists, asking the user what to do if it does not.

    Why it exists: a missing mods folder is never created silently (RF-16).
    With a terminal the user chooses to create it, enter another path or
    cancel; ``create=True`` (the ``--create`` option) creates it directly.
    Without a terminal it raises CliError with instructions. Returns the path
    that exists in the end, which may differ from ``path``.
    """
    while not path.is_dir():
        if create:
            path.mkdir(parents=True)
            print(f"Carpeta creada: {path}")
            break
        if not _interactive():
            raise CliError(f"La carpeta de mods no existe: {path}\n"
                           "Créala, indica otra con --mods-dir o, en 'config add', añade --create.")
        print(f"La carpeta de mods no existe: {path}")
        choice = _ask("[c] Crearla  [o] Elegir otra ubicación  [n] Cancelar: ").lower()
        if choice == "c":
            path.mkdir(parents=True)
            print(f"Carpeta creada: {path}")
        elif choice == "o":
            new = _ask("Nueva ruta: ")
            if new:
                path = Path(new).expanduser()
        else:
            raise CliError("Cancelado.")
    return path


def _game_with_existing_dir(args: argparse.Namespace) -> Game:
    """Resolve the game and make sure its folder exists.

    If the user picked another folder for a saved game, the configuration is
    updated; a one-off ``--mods-dir`` is never saved.
    """
    game = _game(args)
    path = ensure_mods_dir(game.mods_dir)
    if path != game.mods_dir:
        settings = config.load()
        if settings and settings.get(game.name) and not _has_override(args):
            settings.upsert(game.with_mods_dir(path.resolve()), game.name)
            config.save(settings)
            print(f"Carpeta de {game.name} actualizada en la configuración.")
        game = game.with_mods_dir(path)
    return game


# ------------------------------------------------------------------ mods commands

def cmd_search(args: argparse.Namespace, client: GameBananaClient) -> int:
    game = _game(args, required=False)
    engine = None if args.all or game is None else game.engine
    mods, more = client.search(" ".join(args.query), args.page, engine)
    print(f"Buscando en: {engines.label(engine) if engine else 'todo FNF'}\n")
    if not mods:
        print("Sin resultados.")
        return 0
    for m in mods:
        tag = engines.tag(m.engine)
        show = tag and m.engine != engine
        print(f"{m.id:>8}  {m.name}{f' [{tag}]' if show else ''}  — {m.author}")
    if more:
        print(f"\nHay más resultados: --page {args.page + 1}")
    return 0


def _print_files(details: ModDetails) -> None:
    tag = engines.tag(details.engine)
    print(f"{details.name} — {details.author} ({details.category}{f', {tag}' if tag else ''})\n{details.url}")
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


def _games_dir(interactive_setup: bool = True) -> Path:
    """Return an existing games folder, asking for it the first time (RF-21)."""
    settings = config.load() or Settings()
    path = settings.games_dir
    if path is None:
        default = config.default_games_dir()
        if not (interactive_setup and _interactive()):
            raise CliError("No hay carpeta de juegos configurada. Usa:\n"
                           f"  fnf-mod-fetch config games-dir {default} --create")
        answer = _ask(f"Carpeta para juegos completos [{default}]: ")
        path = Path(answer).expanduser() if answer else default
    final = ensure_mods_dir(path)
    if settings.games_dir != final.resolve():
        settings.games_dir = final.resolve()
        config.save(settings)
        print(f"Carpeta de juegos guardada: {settings.games_dir}")
    return settings.games_dir


def _choose_file(args: argparse.Namespace, details: ModDetails) -> ModFile | None:
    if not details.files:
        _print_files(details)
        return None
    if args.file is None and len(details.files) > 1:
        _print_files(details)
        print("\nEl mod tiene varios archivos: elige uno con --file N.")
        return None
    index = (args.file or 1) - 1
    if not 0 <= index < len(details.files):
        print(f"--file debe estar entre 1 y {len(details.files)}.")
        return None
    return details.files[index]


def _install_game(args: argparse.Namespace, details: ModDetails, file: ModFile) -> int:
    reason = installer.format_reason(details, file)
    if reason:
        print(reason)
        return 1
    games_dir = _games_dir()
    target = games_dir / installer.safe_folder_name(details.name)
    if target.exists() and not args.force and not _confirm(f"Ya existe {target.name}. ¿Sobrescribir?", args):
        print("Cancelado.")
        return 1
    print(f"Juego completo. Descargando {file.name} ({_size(file.size)}) en {games_dir}…")
    path = installer.install_game(details, file, games_dir, overwrite=True, progress=_Progress())
    print("\n" + installer.launch_help(path, installer.find_executables(path)))
    return 0


def cmd_install(args: argparse.Namespace, client: GameBananaClient) -> int:
    details = client.details(args.id)
    file = _choose_file(args, details)
    if file is None:
        return 1
    warning = installer.analysis_warning(file)
    if warning and not _confirm(f"{warning} ¿Continuar?", args):
        print("Cancelado.")
        return 1
    if details.is_executable:
        return _install_game(args, details, file)
    game = _game(args)
    reason = installer.blocking_reason(details, file)
    if reason:
        print(reason)
        return 1
    mismatch = installer.engine_mismatch(details, game.engine)
    if mismatch and not _confirm(f"{mismatch} ¿Instalar igualmente?", args):
        print("Cancelado.")
        return 1
    game = _game_with_existing_dir(args)
    target = game.mods_dir / installer.safe_folder_name(details.name)
    if target.exists() and not args.force and not _confirm(f"Ya existe {target.name}. ¿Sobrescribir?", args):
        print("Cancelado.")
        return 1
    print(f"Descargando {file.name} ({_size(file.size)}) en {game.name}…")
    path = installer.install_mod(details, file, game.mods_dir, overwrite=True, progress=_Progress())
    print(f"\nInstalado en {path}")
    return 0


def _target_dir(args: argparse.Namespace) -> tuple[str, Path]:
    """Folder that ``list``/``remove`` work on: the game's mods/ or the games folder."""
    if args.games:
        return "Juegos completos", _games_dir(interactive_setup=False)
    game = _game_with_existing_dir(args)
    return f"{game.name} ({engines.label(game.engine)})", game.mods_dir


def cmd_list(args: argparse.Namespace, client: GameBananaClient) -> int:
    title, folder = _target_dir(args)
    items = installer.list_installed(folder)
    print(f"{title}: {folder}\n")
    if not items:
        print("No hay nada instalado.")
    for m in items:
        print(f"{m.folder}" + (f"  (GameBanana {m.mod_id})" if m.mod_id else ""))
    return 0


def cmd_remove(args: argparse.Namespace, client: GameBananaClient) -> int:
    title, folder = _target_dir(args)
    if not _confirm(f"¿Eliminar {args.folder} de {title}?", args):
        print("Cancelado.")
        return 1
    installer.remove_mod(folder, args.folder)
    print(f"Eliminado {args.folder}")
    return 0


# ------------------------------------------------------------------ config commands

def _describe(game: Game, active: bool) -> str:
    state = "" if game.mods_dir.is_dir() else "  (la carpeta no existe)"
    return f"{'*' if active else ' '} {game.name}  [{engines.label(game.engine)}]  {game.mods_dir}{state}"


def cmd_config_show(args: argparse.Namespace, client: GameBananaClient) -> int:
    settings = config.load() or Settings()
    print(f"Archivo: {config.config_path()}")
    print(f"Búsqueda por defecto: {'motor del juego' if settings.scope == 'engine' else 'todo FNF'}")
    print(f"Carpeta de juegos completos: {settings.games_dir or 'sin configurar'}\n")
    if not settings.games:
        print("No hay juegos configurados. Usa 'config detect' o 'config add'.")
    for game in settings.games:
        print(_describe(game, game.name == settings.active))
    return 0


def cmd_config_add(args: argparse.Namespace, client: GameBananaClient) -> int:
    settings = config.load() or Settings()
    path = ensure_mods_dir(Path(args.path).expanduser(), create=args.create)
    settings.upsert(Game(args.name, args.engine, path.resolve()))
    if args.activate:
        settings.active = args.name
    print(f"Guardado en {config.save(settings)}")
    return 0


def cmd_config_use(args: argparse.Namespace, client: GameBananaClient) -> int:
    settings = config.load()
    if not settings or not settings.get(args.name):
        raise CliError(f"No hay ningún juego llamado {args.name!r}")
    settings.active = args.name
    config.save(settings)
    print(f"Juego activo: {args.name}")
    return 0


def cmd_config_remove(args: argparse.Namespace, client: GameBananaClient) -> int:
    settings = config.load() or Settings()
    settings.remove(args.name)
    config.save(settings)
    print(f"Quitado {args.name} de la configuración (no se ha borrado ningún archivo).")
    return 0


def cmd_config_scope(args: argparse.Namespace, client: GameBananaClient) -> int:
    settings = config.load() or Settings()
    settings.scope = args.scope
    config.save(settings)
    print(f"Búsqueda por defecto: {'motor del juego' if args.scope == 'engine' else 'todo FNF'}")
    return 0


def cmd_config_games_dir(args: argparse.Namespace, client: GameBananaClient) -> int:
    settings = config.load() or Settings()
    path = ensure_mods_dir(Path(args.path).expanduser(), create=args.create)
    settings.games_dir = path.resolve()
    config.save(settings)
    print(f"Carpeta de juegos completos: {settings.games_dir}")
    return 0


def cmd_config_detect(args: argparse.Namespace, client: GameBananaClient) -> int:
    games = detect.detect_games()
    if not games:
        print(f"No se ha encontrado ningún juego. Propuesta por defecto:\n{_describe(detect.default_game(), False)}")
        return 0
    print("Juegos encontrados (añádelos con 'config add'):")
    for game in games:
        print(_describe(game, False))
    return 0


# ------------------------------------------------------------------ parser

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fnf-mod-fetch",
        description="Busca, descarga e instala mods de FNF desde GameBanana para Psych Engine, "
        "V-Slice o Codename Engine. Sin subórdenes abre la interfaz interactiva.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--game", help="juego configurado que se usa en esta ejecución")
    parser.add_argument("--mods-dir", help="carpeta mods/ para esta ejecución (no cambia la configuración)")
    sub = parser.add_subparsers(dest="command")

    p = sub.add_parser("search", help="buscar mods (por defecto, del motor del juego)")
    p.add_argument("query", nargs="*", help="texto a buscar (vacío: mods recientes)")
    p.add_argument("--page", type=int, default=1)
    p.add_argument("--all", action="store_true", help="buscar en todo FNF, no solo en el motor del juego")
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("files", help="ver los archivos de un mod")
    p.add_argument("id", type=int)
    p.set_defaults(func=cmd_files)

    p = sub.add_parser("install", help="instalar un mod")
    p.add_argument("id", type=int)
    p.add_argument("--file", type=int, help="número de archivo (ver 'files')")
    p.add_argument("--force", action="store_true", help="sobrescribir sin preguntar")
    p.add_argument("-y", "--yes", action="store_true", help="aceptar todas las confirmaciones")
    p.set_defaults(func=cmd_install)

    p = sub.add_parser("list", help="listar mods instalados")
    p.add_argument("--games", action="store_true", help="listar los juegos completos instalados")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("remove", help="eliminar un mod instalado")
    p.add_argument("folder", help="nombre de la carpeta (ver 'list')")
    p.add_argument("--games", action="store_true", help="eliminar un juego completo")
    p.add_argument("-y", "--yes", action="store_true", help="no pedir confirmación")
    p.set_defaults(func=cmd_remove)

    p = sub.add_parser("config", help="ver y cambiar los juegos configurados")
    p.set_defaults(func=cmd_config_show)
    csub = p.add_subparsers(dest="config_command")
    c = csub.add_parser("add", help="añadir o actualizar un juego")
    c.add_argument("name")
    c.add_argument("--engine", choices=list(engines.ENGINES), default=engines.DEFAULT_ENGINE)
    c.add_argument("--mods-dir", dest="path", required=True, help="carpeta mods/ del juego")
    c.add_argument("--create", action="store_true", help="crear la carpeta si no existe, sin preguntar")
    c.add_argument("--activate", action="store_true", help="marcarlo como juego activo")
    c.set_defaults(func=cmd_config_add)
    c = csub.add_parser("use", help="cambiar el juego activo")
    c.add_argument("name")
    c.set_defaults(func=cmd_config_use)
    c = csub.add_parser("remove", help="quitar un juego (no borra archivos)")
    c.add_argument("name")
    c.set_defaults(func=cmd_config_remove)
    c = csub.add_parser("scope", help="alcance de búsqueda por defecto en la interfaz")
    c.add_argument("scope", choices=list(config.SCOPES))
    c.set_defaults(func=cmd_config_scope)
    c = csub.add_parser("games-dir", help="carpeta donde se instalan los juegos completos")
    c.add_argument("path")
    c.add_argument("--create", action="store_true", help="crear la carpeta si no existe, sin preguntar")
    c.set_defaults(func=cmd_config_games_dir)
    c = csub.add_parser("detect", help="mostrar juegos encontrados en el equipo")
    c.set_defaults(func=cmd_config_detect)
    return parser


def main(argv: list[str] | None = None, client: GameBananaClient | None = None) -> int:
    args = build_parser().parse_args(argv)
    client = client or GameBananaClient()
    try:
        if args.command is None:
            from fnf_mod_fetch.tui.app import FnfModFetchApp

            settings = config.load()
            override = None
            if args.game or _has_override(args):
                override = config.resolve_game(settings, args.game, args.mods_dir)
            FnfModFetchApp(client, settings, override=override).run()
            return 0
        return args.func(args, client)
    except (GameBananaError, installer.InstallError, ConfigError, CliError, archives.ArchiveError) as exc:
        print(f"\nError: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCancelado.", file=sys.stderr)
        return 130
