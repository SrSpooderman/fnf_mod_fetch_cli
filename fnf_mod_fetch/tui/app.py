"""Main Textual application: search tab and installed mods tab."""

from __future__ import annotations

from pathlib import Path

from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Footer, Header, Input, Label, OptionList, Static, TabbedContent, TabPane
from textual.widgets.option_list import Option
from textual.worker import get_current_worker

from fnf_mod_fetch import config, installer
from fnf_mod_fetch.gamebanana import GameBananaClient, GameBananaError, ModDetails, ModFile, ModSummary
from fnf_mod_fetch.tui.dialogs import ConfirmDialog, InstallDialog, MessageDialog, ModsDirDialog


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


class FnfModFetchApp(App):
    TITLE = "fnf-mod-fetch"
    CSS_PATH = "app.tcss"
    BINDINGS = [
        Binding("slash", "focus_search", "Buscar"),
        Binding("o", "open_page", "Abrir en navegador"),
        Binding("m", "choose_mods_dir", "Carpeta de mods"),
        Binding("q", "quit", "Salir"),
    ]

    def __init__(self, client: GameBananaClient, mods_dir: Path | None) -> None:
        super().__init__()
        self.client = client
        self.mods_dir = mods_dir
        self.query_text = ""
        self.page = 1
        self.has_more = False
        self.mods: list[ModSummary] = []
        self.details_cache: dict[int, ModDetails] = {}
        self.current: ModDetails | None = None
        self.installed: set[int] = set()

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
        yield Footer()

    def on_mount(self) -> None:
        self._update_subtitle()
        if self.mods_dir is None:
            self.push_screen(ModsDirDialog(), self._mods_dir_chosen)
        else:
            self._refresh_installed()
        self.run_search()

    def _update_subtitle(self) -> None:
        self.sub_title = f"mods: {self.mods_dir}" if self.mods_dir else "sin carpeta de mods (pulsa m)"

    # ---------------------------------------------------------------- mods folder
    def _mods_dir_chosen(self, path: Path | None) -> None:
        if path is None:
            if self.mods_dir is None:
                self.notify("Sin carpeta de mods no se puede instalar. Pulsa m para elegirla.", severity="warning")
            return
        self.mods_dir = path
        config.save_mods_dir(path)
        self._update_subtitle()
        self._refresh_installed()
        self.notify(f"Carpeta guardada: {path}")

    def action_choose_mods_dir(self) -> None:
        self.push_screen(ModsDirDialog(self.mods_dir), self._mods_dir_chosen)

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
        query, page = self.query_text, self.page
        self.call_from_thread(self.query_one("#page-info", Label).update, "Buscando…")
        try:
            mods, more = self.client.search(query, page)
        except GameBananaError as exc:
            if not worker.is_cancelled:
                self.call_from_thread(self.query_one("#page-info", Label).update, f"Error: {exc}")
            return
        if not worker.is_cancelled:
            self.call_from_thread(self._show_results, mods, more)

    def _result_prompt(self, mod: ModSummary) -> Text:
        text = Text(mod.name)
        if mod.id in self.installed:
            text.append("  ✓", style="bold green")
        if mod.is_executable:
            text.append("  [EXE]", style="bold yellow")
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
        text.append(f"{d.author} · {d.category} · {d.downloads} descargas · {d.likes} me gusta\n", style="dim")
        if d.is_executable:
            text.append("Juego completo: no se instala como mod.\n", style="bold yellow")
        if d.id in self.installed:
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
        if self.mods_dir is None:
            def chosen(path: Path | None) -> None:
                self._mods_dir_chosen(path)
                if path is not None:
                    self.start_install(details, file)

            self.push_screen(ModsDirDialog(), chosen)
            return
        reason = installer.blocking_reason(details, file)
        if reason:
            self.push_screen(MessageDialog("No se puede instalar", reason))
            return
        target = self.mods_dir / installer.safe_folder_name(details.name)
        if target.exists():
            def confirmed(ok: bool | None) -> None:
                if ok:
                    self._run_install(details, file, overwrite=True)

            self.push_screen(ConfirmDialog(f"Ya existe {target.name} en mods/. ¿Sobrescribirlo?", "Sobrescribir"), confirmed)
        else:
            self._run_install(details, file, overwrite=False)

    def _run_install(self, details: ModDetails, file: ModFile, overwrite: bool) -> None:
        def done(path: Path | None) -> None:
            if path is not None:
                self.notify(f"Instalado en {path.name}. Actívalo en el menú Mods del juego.")
            self._refresh_installed()

        self.push_screen(InstallDialog(details, file, self.mods_dir, overwrite), done)

    def action_open_page(self) -> None:
        if self.current is not None:
            self.open_url(self.current.url)

    # ---------------------------------------------------------------- installed
    def _refresh_installed(self) -> None:
        mods = installer.list_installed(self.mods_dir) if self.mods_dir else []
        self.installed = {m.mod_id for m in mods if m.mod_id is not None}
        lst = self.query_one("#installed", InstalledList)
        lst.clear_options()
        for m in mods:
            prompt = Text(m.folder)
            if m.mod_id:
                prompt.append(f"  GameBanana {m.mod_id}", style="dim")
            lst.add_option(Option(prompt, id=m.folder))
        info = "Supr para eliminar el mod seleccionado." if mods else "No hay mods instalados."
        self.query_one("#installed-info", Label).update(info)
        self._refresh_result_marks()
        if self.current is not None:
            self._show_details(self.current)

    def action_remove_selected(self) -> None:
        lst = self.query_one("#installed", InstalledList)
        if lst.highlighted is None or self.mods_dir is None:
            return
        folder = lst.get_option_at_index(lst.highlighted).id

        def confirmed(ok: bool | None) -> None:
            if not ok:
                return
            try:
                installer.remove_mod(self.mods_dir, folder)
            except (installer.InstallError, OSError) as exc:
                self.notify(str(exc), severity="error")
            else:
                self.notify(f"Eliminado {folder}")
            self._refresh_installed()

        self.push_screen(ConfirmDialog(f"¿Eliminar {folder}? Se borra su carpeta.", "Eliminar"), confirmed)
