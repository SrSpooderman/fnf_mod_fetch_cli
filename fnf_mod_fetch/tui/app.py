"""Main Textual application: search, installed mods and configuration tabs."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import (Button, Footer, Header, Input, Label, OptionList, Static, TabbedContent,
                             TabPane)
from textual.widgets.option_list import Option
from textual.worker import get_current_worker

from fnf_mod_fetch import config, detect, engines, installer
from fnf_mod_fetch.config import ConfigError, Game, Settings
from fnf_mod_fetch.gamebanana import GameBananaClient, GameBananaError, ModDetails, ModFile, ModSummary
from fnf_mod_fetch.tui.dialogs import (ConfirmDialog, GameFormDialog, GamePickerDialog, InstallDialog,
                                       MessageDialog, MissingDirDialog, PathDialog)


def human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return str(n)


class ResultsList(OptionList):
    BINDINGS = [
        Binding("left", "app.change_page(-1)", "Página anterior"),
        Binding("right", "app.change_page(1)", "Página siguiente"),
    ]


class InstalledList(OptionList):
    BINDINGS = [Binding("delete", "app.remove_selected", "Eliminar")]


class FullGamesList(OptionList):
    BINDINGS = [Binding("delete", "app.remove_full_game", "Eliminar juego")]


class GamesList(OptionList):
    BINDINGS = [Binding("delete", "app.delete_game", "Quitar juego"), Binding("e", "app.edit_game", "Editar")]


class FnfModFetchApp(App):
    TITLE = "fnf-mod-fetch"
    CSS_PATH = "app.tcss"
    BINDINGS = [
        Binding("slash", "focus_search", "Buscar"),
        Binding("t", "toggle_scope", "Motor/Todo"),
        Binding("g", "pick_game", "Juego"),
        Binding("o", "open_page", "Navegador"),
        Binding("c", "show_config", "Configuración"),
        Binding("q", "quit", "Salir"),
    ]

    def __init__(self, client: GameBananaClient, settings: Settings | None,
                 override: Game | None = None, home: Path | None = None) -> None:
        super().__init__()
        self.client = client
        self.first_run = settings is None or not settings.games
        self.settings = settings or Settings()
        self.override = override  # one-off --game/--mods-dir, never saved
        self.home = home
        self.scope = self.settings.scope
        self.query_text = ""
        self.page = 1
        self.has_more = False
        self.mods: list[ModSummary] = []
        self.details_cache: dict[int, ModDetails] = {}
        self.current: ModDetails | None = None
        self.installed: set[int] = set()
        self.installed_games: set[int] = set()

    @property
    def game(self) -> Game | None:
        return self.override or self.settings.active_game

    @property
    def search_engine(self) -> str | None:
        return self.game.engine if self.game and self.scope == "engine" else None

    # ---------------------------------------------------------------- layout
    def compose(self) -> ComposeResult:
        yield Header()
        with TabbedContent(id="tabs"):
            with TabPane("Buscar", id="tab-search"):
                yield Input(placeholder="Buscar mods (Enter). Vacío: más recientes", id="query")
                with Horizontal(id="main"):
                    with Vertical(id="left"):
                        yield ResultsList(id="results")
                        yield Label("", id="page-info")
                    with Vertical(id="right"):
                        with VerticalScroll(id="detail-scroll"):
                            yield Static("Selecciona un mod para ver sus detalles.", id="detail")
                        yield Label("Archivos", classes="section")
                        yield OptionList(id="files")
            with TabPane("Instalados", id="tab-installed"):
                yield Label("", id="installed-info")
                yield InstalledList(id="installed")
            with TabPane("Juegos completos", id="tab-fullgames"):
                yield Label("", id="fullgames-info")
                yield FullGamesList(id="fullgames")
            with TabPane("Configuración", id="tab-config"):
                yield Label("Juegos configurados (● = activo). Enter activa, e edita, Supr quita.", id="config-help")
                yield GamesList(id="games")
                with Horizontal(id="config-buttons"):
                    yield Button("Añadir", id="game-add", variant="primary")
                    yield Button("Editar", id="game-edit")
                    yield Button("Activar", id="game-activate")
                    yield Button("Quitar", id="game-delete", variant="error")
                    yield Button("", id="scope-toggle")
                    yield Button("Carpeta de juegos", id="games-dir")
                yield Label("", id="games-dir-info")
                yield Label("", id="config-file")
        yield Footer()

    def on_mount(self) -> None:
        self._refresh_all()
        if self.game is None:
            self._first_run()
        else:
            self._check_game_dir(self.game)
        self.run_search()

    def _refresh_all(self) -> None:
        game = self.game
        scope = engines.label(self.search_engine) if self.search_engine else "todo FNF"
        if game:
            extra = " (temporal)" if self.override else ""
            self.sub_title = f"{game.name}{extra} · {engines.label(game.engine)} · búsqueda: {scope}"
        else:
            self.sub_title = "sin juego configurado (pulsa c)"
        self._refresh_installed()
        self._refresh_games()
        self._refresh_full_games()

    # ---------------------------------------------------------------- games and folders
    @work(thread=True, exclusive=True, group="detect")
    def _first_run(self) -> None:
        proposals = detect.proposals(self.home)
        self.call_from_thread(self._open_game_form, None, proposals, "Primer arranque: configura tu juego")

    def _open_game_form(self, game: Game | None = None, proposals: list[Game] | None = None,
                        title: str = "Juego", then: Callable[[Game], None] | None = None) -> None:
        """Show the game form; on save, check the folder and store the game."""
        old_name = game.name if game and self.settings.get(game.name) else None

        def submitted(result: Game | None) -> None:
            if result is None:
                if self.game is None:
                    self.notify("Sin juego configurado no se puede instalar. Pulsa c para configurarlo.",
                                severity="warning")
                return

            def saved(final: Game) -> None:
                try:
                    self.settings.upsert(final, old_name)
                    config.save(self.settings)
                except (ConfigError, OSError) as exc:
                    self.notify(str(exc), severity="error")
                    return
                self.notify(f"Guardado {final.name}")
                self._game_changed()
                if then:
                    then(final)

            self._ensure_dir(result, saved, retry=lambda g: self._open_game_form(g, None, title, then))

        self.push_screen(GameFormDialog(game, proposals, {g.name for g in self.settings.games}, title), submitted)

    def _ensure_dir(self, game: Game, ok: Callable[[Game], None], retry: Callable[[Game], None]) -> None:
        """Call ``ok`` once the game's folder exists, asking the user if not.

        Why it exists: RF-16 says a missing folder is never created silently.
        The dialog offers create (then ``ok``), choose another location
        (``retry``, which reopens the form) or cancel (nothing happens).
        """
        if game.mods_dir.is_dir():
            ok(game)
            return

        def chosen(choice: str | None) -> None:
            if choice == "create":
                try:
                    game.mods_dir.mkdir(parents=True)
                except OSError as exc:
                    self.notify(f"No se pudo crear: {exc}", severity="error")
                    return
                self.notify(f"Carpeta creada: {game.mods_dir}")
                ok(game)
            elif choice == "other":
                retry(game)

        self.push_screen(MissingDirDialog(game.mods_dir), chosen)

    def _check_game_dir(self, game: Game, then: Callable[[Game], None] | None = None) -> None:
        """Make sure the active game's folder exists before using it."""
        def ok(final: Game) -> None:
            if self.override is not None:
                self.override = final
            self._game_changed()
            if then:
                then(final)

        def retry(g: Game) -> None:
            if self.override is not None:
                # One-off folder (--mods-dir): ask again, but never save it.
                self.push_screen(GameFormDialog(g, title="Carpeta para esta ejecución"),
                                 lambda r: self._set_override(r, then) if r else None)
            else:
                self._open_game_form(g, title=f"Editar {g.name}", then=then)

        self._ensure_dir(game, ok, retry)

    def _set_override(self, game: Game, then: Callable[[Game], None] | None) -> None:
        self.override = game
        self._check_game_dir(game, then)

    def _game_changed(self) -> None:
        self._refresh_all()
        self.run_search()

    def action_pick_game(self) -> None:
        if not self.settings.games:
            self.action_add_game()
            return

        def picked(name: str | None) -> None:
            if name:
                self._activate(name)

        self.push_screen(GamePickerDialog(self.settings.games, self.settings.active), picked)

    def _activate(self, name: str) -> None:
        self.override = None
        self.settings.active = name
        config.save(self.settings)
        game = self.settings.get(name)
        self.notify(f"Juego activo: {name}")
        if game:
            self._check_game_dir(game)
        self._game_changed()

    def action_toggle_scope(self) -> None:
        self.scope = "all" if self.scope == "engine" else "engine"
        self.settings.scope = self.scope
        if self.settings.games:
            config.save(self.settings)
        self.page = 1
        self._game_changed()

    def action_show_config(self) -> None:
        self.query_one("#tabs", TabbedContent).active = "tab-config"
        self.query_one("#games", GamesList).focus()

    # ---------------------------------------------------------------- configuration tab
    def _refresh_games(self) -> None:
        games = self.query_one("#games", GamesList)
        keep = games.highlighted
        games.clear_options()
        for g in self.settings.games:
            line = Text()
            line.append("● " if g.name == self.settings.active else "  ", style="bold green")
            line.append(g.name, style="bold")
            line.append(f"  [{engines.label(g.engine)}]", style="cyan")
            line.append(f"\n    {g.mods_dir}", style="dim")
            if not g.mods_dir.is_dir():
                line.append("  (no existe)", style="bold yellow")
            games.add_option(Option(line, id=g.name))
        if self.settings.games:
            games.highlighted = min(keep or 0, len(self.settings.games) - 1)
        scope = "Búsqueda: motor del juego" if self.scope == "engine" else "Búsqueda: todo FNF"
        self.query_one("#scope-toggle", Button).label = scope
        self.query_one("#config-file", Label).update(f"Archivo: {config.config_path()}")
        games_dir = self.settings.games_dir
        self.query_one("#games-dir-info", Label).update(
            f"Carpeta de juegos completos: {games_dir}" if games_dir
            else f"Carpeta de juegos completos: sin configurar (se propondrá {config.default_games_dir(self.home)})")

    def _selected_game(self) -> Game | None:
        games = self.query_one("#games", GamesList)
        if games.highlighted is None or not self.settings.games:
            return None
        return self.settings.get(games.get_option_at_index(games.highlighted).id)

    def action_add_game(self) -> None:
        self._open_game_form(None, detect.proposals(self.home) if not self.settings.games else None, "Añadir juego")

    def action_edit_game(self) -> None:
        game = self._selected_game()
        if game:
            self._open_game_form(game, title=f"Editar {game.name}")

    def action_delete_game(self) -> None:
        game = self._selected_game()
        if not game:
            return

        def confirmed(ok: bool | None) -> None:
            if ok:
                self.settings.remove(game.name)
                config.save(self.settings)
                self._game_changed()

        self.push_screen(ConfirmDialog(f"¿Quitar {game.name} de la configuración? No se borra ningún archivo.",
                                       "Quitar"), confirmed)

    @on(OptionList.OptionSelected, "#games")
    def _game_selected(self, event: OptionList.OptionSelected) -> None:
        self._activate(event.option.id)

    @on(Button.Pressed, "#config-buttons Button")
    def _config_button(self, event: Button.Pressed) -> None:
        actions = {
            "game-add": self.action_add_game,
            "game-edit": self.action_edit_game,
            "game-delete": self.action_delete_game,
            "scope-toggle": self.action_toggle_scope,
            "games-dir": lambda: self.choose_games_dir(),
        }
        if event.button.id == "game-activate":
            game = self._selected_game()
            if game:
                self._activate(game.name)
        elif event.button.id in actions:
            actions[event.button.id]()

    # ---------------------------------------------------------------- search
    def action_focus_search(self) -> None:
        self.query_one("#tabs", TabbedContent).active = "tab-search"
        self.query_one("#query", Input).focus()

    @on(Input.Submitted, "#query")
    def _search_submitted(self, event: Input.Submitted) -> None:
        self.query_text = event.value
        self.page = 1
        self.run_search()
        self.query_one("#results", ResultsList).focus()

    def action_change_page(self, delta: int) -> None:
        new_page = self.page + delta
        if new_page < 1 or (delta > 0 and not self.has_more):
            return
        self.page = new_page
        self.run_search()

    @work(thread=True, exclusive=True, group="search")
    def run_search(self) -> None:
        worker = get_current_worker()
        query, page, engine = self.query_text, self.page, self.search_engine
        self.call_from_thread(self.query_one("#page-info", Label).update, "Buscando…")
        try:
            mods, more = self.client.search(query, page, engine)
        except GameBananaError as exc:
            if not worker.is_cancelled:
                self.call_from_thread(self.query_one("#page-info", Label).update, f"Error: {exc}")
            return
        if not worker.is_cancelled:
            self.call_from_thread(self._show_results, mods, more)

    def _result_prompt(self, mod: ModSummary) -> Text:
        text = Text(mod.name)
        if mod.id in self.installed or mod.id in self.installed_games:
            text.append("  ✓", style="bold green")
        tag = engines.tag(mod.engine)
        if mod.is_executable:
            text.append("  [EXE]", style="bold yellow")
        elif tag and self.game and mod.engine != self.game.engine:
            text.append(f"  [{tag}]", style="bold magenta")
        text.append(f"\n  {mod.author}", style="dim")
        return text

    def _show_results(self, mods: list[ModSummary], more: bool) -> None:
        self.mods, self.has_more = mods, more
        results = self.query_one("#results", ResultsList)
        results.clear_options()
        results.add_options([Option(self._result_prompt(m), id=str(m.id)) for m in mods])
        nav = ("‹ " if self.page > 1 else "  ") + f"Página {self.page}" + (" ›" if more else "")
        self.query_one("#page-info", Label).update(nav if mods else "Sin resultados")
        if mods:
            results.highlighted = 0
        else:
            self.current = None
            self.query_one("#detail", Static).update("Sin resultados. Prueba con otro texto o pulsa t para buscar en todo FNF.")
            self.query_one("#files", OptionList).clear_options()

    def _refresh_result_marks(self) -> None:
        results = self.query_one("#results", ResultsList)
        for index, mod in enumerate(self.mods):
            results.replace_option_prompt_at_index(index, self._result_prompt(mod))

    # ---------------------------------------------------------------- details
    @on(OptionList.OptionHighlighted, "#results")
    def _result_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        mod_id = int(event.option.id)
        if mod_id in self.details_cache:
            self._show_details(self.details_cache[mod_id])
        else:
            self.query_one("#detail", Static).update("Cargando…")
            self.query_one("#files", OptionList).clear_options()
            self.load_details(mod_id)

    @work(thread=True, exclusive=True, group="details")
    def load_details(self, mod_id: int, then_install: bool = False) -> None:
        worker = get_current_worker()
        try:
            details = self.client.details(mod_id)
        except GameBananaError as exc:
            if not worker.is_cancelled:
                self.call_from_thread(self.query_one("#detail", Static).update, f"Error: {exc}")
            return
        self.details_cache[mod_id] = details
        if worker.is_cancelled:
            return
        self.call_from_thread(self._show_details, details)
        if then_install:
            self.call_from_thread(self.install_from_details, details)

    def _show_details(self, d: ModDetails) -> None:
        self.current = d
        text = Text()
        text.append(d.name + "\n", style="bold")
        engine = d.engine
        kind = "Juego completo" if d.is_executable else (
            engines.label(engine) if engine in engines.ENGINES else d.category or "Sin categoría")
        text.append(f"{d.author} · {kind} · {d.downloads} descargas · {d.likes} me gusta\n", style="dim")
        if d.is_executable:
            text.append("Juego completo: Enter lo instala en la carpeta de juegos, fuera del juego activo.\n",
                        style="bold yellow")
        elif d.engine == engines.LEGACY:
            text.append("Mod antiguo (Legacy): puede sustituir archivos del juego base en vez de ser una "
                        "carpeta de mod. Si no aparece en el menú Mods, instálalo a mano.\n", style="yellow")
        elif self.game and installer.engine_mismatch(d, self.game.engine):
            text.append(f"Es para {engines.label(engine)}: puede no funcionar en {self.game.name}.\n",
                        style="bold magenta")
        if d.id in self.installed or d.id in self.installed_games:
            text.append("Instalado.\n", style="bold green")
        text.append(d.url + "\n\n", style="underline")
        text.append(d.description or "Sin descripción.")
        self.query_one("#detail", Static).update(text)
        self.query_one("#detail-scroll", VerticalScroll).scroll_home(animate=False)
        files = self.query_one("#files", OptionList)
        files.clear_options()
        if not d.files:
            files.add_option(Option("Sin archivos en GameBanana: pulsa o para abrir la página", disabled=True))
        for f in d.files:
            line = Text(f.name)
            line.append(f"  {human_size(f.size)}", style="dim")
            line.append(f"  análisis: {f.analysis}", style="green" if f.analysis == "ok" else "yellow")
            if f.description:
                line.append(f"\n  {f.description}", style="dim")
            files.add_option(Option(line, id=str(f.id)))

    # ---------------------------------------------------------------- install
    @on(OptionList.OptionSelected, "#results")
    def _result_selected(self, event: OptionList.OptionSelected) -> None:
        mod_id = int(event.option.id)
        if mod_id in self.details_cache:
            self.install_from_details(self.details_cache[mod_id])
        else:
            self.load_details(mod_id, then_install=True)

    def install_from_details(self, details: ModDetails) -> None:
        if not details.files:
            self.push_screen(MessageDialog(
                "Sin archivos", f"Este mod no tiene archivos en GameBanana.\nDescárgalo desde {details.url}"))
        elif len(details.files) == 1:
            self.start_install(details, details.files[0])
        else:
            files = self.query_one("#files", OptionList)
            files.focus()
            files.highlighted = 0
            self.notify("Este mod tiene varios archivos: elige uno y pulsa Enter.")

    @on(OptionList.OptionSelected, "#files")
    def _file_selected(self, event: OptionList.OptionSelected) -> None:
        if self.current is None or event.option.id is None:
            return
        file = next((f for f in self.current.files if str(f.id) == event.option.id), None)
        if file:
            self.start_install(self.current, file)

    def start_install(self, details: ModDetails, file: ModFile) -> None:
        """Run the checks of the install flow, then the download dialog."""
        reason = installer.format_reason(details, file)
        if reason:
            self.push_screen(MessageDialog("No se puede instalar", reason))
            return
        warning = installer.analysis_warning(file)
        target = self.start_game_install if details.is_executable else self._start_mod_install
        if warning:
            self.push_screen(ConfirmDialog(f"{warning}\n¿Continuar?", "Continuar"),
                             lambda ok: target(details, file) if ok else None)
        else:
            target(details, file)

    def _start_mod_install(self, details: ModDetails, file: ModFile) -> None:
        game = self.game
        if game is None:
            self._open_game_form(None, detect.proposals(self.home), "Configura tu juego",
                                 then=lambda _: self._start_mod_install(details, file))
            return
        warning = installer.engine_mismatch(details, game.engine)
        if warning:
            def accepted(ok: bool | None) -> None:
                if ok:
                    self._check_game_dir(game, lambda g: self._confirm_overwrite(details, file, g.mods_dir, False))

            self.push_screen(ConfirmDialog(f"{warning}\n¿Instalar igualmente?", "Instalar"), accepted)
        else:
            self._check_game_dir(game, lambda g: self._confirm_overwrite(details, file, g.mods_dir, False))

    # ---------------------------------------------------------------- full games
    def start_game_install(self, details: ModDetails, file: ModFile) -> None:
        """Full game (RF-20): make sure the games folder exists, then install."""
        self.with_games_dir(lambda games_dir: self._confirm_overwrite(details, file, games_dir, True))

    def with_games_dir(self, then: Callable[[Path], None]) -> None:
        """Call ``then`` with an existing games folder, asking for it if needed."""
        current = self.settings.games_dir
        if current is None:
            self.choose_games_dir(then, first_time=True)
            return
        self._ensure_dir(Game("juegos", "psych", current), lambda g: then(g.mods_dir),
                         retry=lambda g: self.choose_games_dir(then))

    def choose_games_dir(self, then: Callable[[Path], None] | None = None, first_time: bool = False) -> None:
        value = self.settings.games_dir or config.default_games_dir(self.home)
        text = ("Los juegos completos (por ejemplo Vs. Sonic.exe) se instalan aquí, cada uno en su carpeta."
                if first_time else "Carpeta donde se instalan los juegos completos.")

        def chosen(path: Path | None) -> None:
            if path is None:
                return

            def ok(game: Game) -> None:
                self.settings.games_dir = game.mods_dir.resolve()
                config.save(self.settings)
                self._refresh_games()
                self._refresh_full_games()
                self.notify(f"Carpeta de juegos: {self.settings.games_dir}")
                if then:
                    then(self.settings.games_dir)

            self._ensure_dir(Game("juegos", "psych", path), ok, retry=lambda g: self.choose_games_dir(then))

        self.push_screen(PathDialog("Carpeta de juegos completos", text, value), chosen)

    def _refresh_full_games(self) -> None:
        games_dir = self.settings.games_dir
        exists = bool(games_dir and games_dir.is_dir())
        items = installer.list_installed(games_dir) if exists else []
        lst = self.query_one("#fullgames", FullGamesList)
        lst.clear_options()
        for item in items:
            prompt = Text(item.folder)
            if item.mod_id:
                prompt.append(f"  GameBanana {item.mod_id}", style="dim")
            lst.add_option(Option(prompt, id=item.folder))
        if games_dir is None:
            info = "Sin carpeta de juegos: se pedirá al instalar el primer juego completo ([EXE])."
        elif not exists:
            info = f"La carpeta {games_dir} no existe."
        else:
            info = f"{games_dir}\n" + ("Enter muestra cómo abrirlo, Supr lo elimina." if items
                                      else "No hay juegos completos instalados.")
        self.query_one("#fullgames-info", Label).update(info)
        self.installed_games = {i.mod_id for i in items if i.mod_id is not None}

    @on(OptionList.OptionSelected, "#fullgames")
    def _full_game_selected(self, event: OptionList.OptionSelected) -> None:
        folder = self.settings.games_dir / event.option.id
        self.push_screen(MessageDialog(event.option.id,
                                       installer.launch_help(folder, installer.find_executables(folder))))

    def action_remove_full_game(self) -> None:
        lst = self.query_one("#fullgames", FullGamesList)
        games_dir = self.settings.games_dir
        if lst.highlighted is None or games_dir is None:
            return
        folder = lst.get_option_at_index(lst.highlighted).id

        def confirmed(ok: bool | None) -> None:
            if not ok:
                return
            try:
                installer.remove_mod(games_dir, folder)
            except (installer.InstallError, OSError) as exc:
                self.notify(str(exc), severity="error")
            else:
                self.notify(f"Eliminado {folder}")
            self._refresh_full_games()
            self._refresh_result_marks()

        self.push_screen(ConfirmDialog(f"¿Eliminar el juego {folder}? Se borra su carpeta.", "Eliminar"),
                         confirmed)

    # ---------------------------------------------------------------- download
    def _confirm_overwrite(self, details: ModDetails, file: ModFile, parent: Path, full_game: bool) -> None:
        target = parent / installer.safe_folder_name(details.name)
        if target.exists():
            def confirmed(ok: bool | None) -> None:
                if ok:
                    self._run_install(details, file, parent, full_game, overwrite=True)

            self.push_screen(ConfirmDialog(f"Ya existe {target.name} en {parent}. ¿Sobrescribirlo?",
                                           "Sobrescribir"), confirmed)
        else:
            self._run_install(details, file, parent, full_game, overwrite=False)

    def _run_install(self, details: ModDetails, file: ModFile, parent: Path, full_game: bool,
                     overwrite: bool) -> None:
        install = installer.install_game if full_game else installer.install_mod

        def job(progress, cancelled) -> Path:
            return install(details, file, parent, overwrite=overwrite, progress=progress, cancelled=cancelled)

        def done(path: Path | None) -> None:
            self._refresh_installed()
            self._refresh_full_games()
            self._refresh_result_marks()
            if path is None:
                return
            if full_game:
                self.push_screen(MessageDialog("Juego instalado",
                                               installer.launch_help(path, installer.find_executables(path))))
            else:
                self.notify(f"Instalado en {path.name}. Actívalo en el menú Mods del juego.")

        title = f"{'Juego completo' if full_game else 'Instalando'}: {details.name}"
        self.push_screen(InstallDialog(title, file.name, file.size, job), done)

    def action_open_page(self) -> None:
        if self.current is not None:
            self.open_url(self.current.url)

    # ---------------------------------------------------------------- installed
    def _refresh_installed(self) -> None:
        game = self.game
        exists = bool(game and game.mods_dir.is_dir())
        mods = installer.list_installed(game.mods_dir) if exists else []
        self.installed = {m.mod_id for m in mods if m.mod_id is not None}
        lst = self.query_one("#installed", InstalledList)
        lst.clear_options()
        for m in mods:
            prompt = Text(m.folder)
            if m.mod_id:
                prompt.append(f"  GameBanana {m.mod_id}", style="dim")
            lst.add_option(Option(prompt, id=m.folder))
        if game is None:
            info = "No hay juego configurado. Pulsa c."
        elif not exists:
            info = f"{game.name}: la carpeta {game.mods_dir} no existe."
        else:
            info = f"{game.name} · {game.mods_dir}\n" + ("Supr para eliminar el mod seleccionado."
                                                        if mods else "No hay mods instalados.")
        self.query_one("#installed-info", Label).update(info)
        self._refresh_result_marks()
        if self.current is not None:
            self._show_details(self.current)

    def action_remove_selected(self) -> None:
        lst = self.query_one("#installed", InstalledList)
        game = self.game
        if lst.highlighted is None or game is None:
            return
        folder = lst.get_option_at_index(lst.highlighted).id

        def confirmed(ok: bool | None) -> None:
            if not ok:
                return
            try:
                installer.remove_mod(game.mods_dir, folder)
            except (installer.InstallError, OSError) as exc:
                self.notify(str(exc), severity="error")
            else:
                self.notify(f"Eliminado {folder}")
            self._refresh_installed()

        self.push_screen(ConfirmDialog(f"¿Eliminar {folder}? Se borra su carpeta.", "Eliminar"), confirmed)
