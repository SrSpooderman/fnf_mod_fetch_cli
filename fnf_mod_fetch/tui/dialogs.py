"""Modal dialogs: confirmation, messages, mods folder and install progress."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, OptionList, ProgressBar, Select
from textual.widgets.option_list import Option
from textual.worker import get_current_worker

from fnf_mod_fetch import engines, installer
from fnf_mod_fetch.config import Game


class ConfirmDialog(ModalScreen[bool]):
    BINDINGS = [Binding("escape", "dismiss(False)", "Cancelar")]

    def __init__(self, text: str, yes: str = "Sí", no: str = "Cancelar") -> None:
        super().__init__()
        self.text, self.yes, self.no = text, yes, no

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label(self.text, classes="dialog-text")
            with Horizontal(classes="dialog-buttons"):
                yield Button(self.yes, id="yes", variant="warning")
                yield Button(self.no, id="no")

    def on_mount(self) -> None:
        self.query_one("#no", Button).focus()

    @on(Button.Pressed)
    def _pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "yes")


class MessageDialog(ModalScreen[None]):
    BINDINGS = [Binding("escape", "dismiss", "Cerrar"), Binding("enter", "dismiss", "Cerrar", show=False)]

    def __init__(self, title: str, text: str) -> None:
        super().__init__()
        self.title_text, self.text = title, text

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label(self.title_text, classes="dialog-title")
            yield Label(self.text, classes="dialog-text")
            with Horizontal(classes="dialog-buttons"):
                yield Button("Cerrar", id="close", variant="primary")

    def on_mount(self) -> None:
        self.query_one(Button).focus()

    @on(Button.Pressed)
    def _pressed(self) -> None:
        self.dismiss()


class MissingDirDialog(ModalScreen[str]):
    """The mods folder does not exist: dismisses with create, other or cancel."""

    BINDINGS = [Binding("escape", "dismiss('cancel')", "Cancelar")]

    def __init__(self, path: Path, allow_other: bool = True) -> None:
        super().__init__()
        self.path, self.allow_other = path, allow_other

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label("La carpeta de mods no existe", classes="dialog-title")
            yield Label(str(self.path), classes="dialog-text")
            yield Label("¿Quieres crearla o está en otro sitio?", classes="dialog-text")
            with Horizontal(classes="dialog-buttons"):
                yield Button("Crear carpeta", id="create", variant="primary")
                if self.allow_other:
                    yield Button("Elegir otra ubicación", id="other")
                yield Button("Cancelar", id="cancel")

    def on_mount(self) -> None:
        self.query_one("#create", Button).focus()

    @on(Button.Pressed)
    def _pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id or "cancel")


class GameFormDialog(ModalScreen["Game | None"]):
    """Add or edit a game. Dismisses with the Game (folder may not exist) or None.

    ``proposals`` are detected games shown as suggestions that fill the form.
    """

    BINDINGS = [Binding("escape", "dismiss(None)", "Cancelar")]

    def __init__(self, game: Game | None = None, proposals: list[Game] | None = None,
                 taken_names: set[str] | None = None, title: str = "Juego") -> None:
        super().__init__()
        self.game = game
        self.proposals = proposals or []
        self.taken = (taken_names or set()) - ({game.name} if game else set())
        self.title_text = title

    def compose(self) -> ComposeResult:
        game = self.game or (self.proposals[0] if self.proposals else None)
        with Vertical(classes="dialog wide"):
            yield Label(self.title_text, classes="dialog-title")
            if self.proposals:
                yield Label("Encontrados en el equipo (Enter para usar uno):", classes="dialog-text")
                yield OptionList(*[Option(f"{g.name}  [{engines.label(g.engine)}]  {g.mods_dir}", id=str(i))
                                   for i, g in enumerate(self.proposals)], id="proposals")
            yield Label("Nombre")
            yield Input(game.name if game else "", id="name")
            yield Label("Motor")
            yield Select([(e.label, e.key) for e in engines.ENGINES.values()],
                         value=game.engine if game else engines.DEFAULT_ENGINE, allow_blank=False, id="engine")
            yield Label("Carpeta mods/ (la que está junto al ejecutable del juego)")
            yield Input(str(game.mods_dir) if game else "", placeholder="/ruta/al/juego/mods", id="path")
            yield Label("", id="error", classes="dialog-error")
            with Horizontal(classes="dialog-buttons"):
                yield Button("Guardar", id="save", variant="primary")
                yield Button("Cancelar", id="cancel")

    def on_mount(self) -> None:
        self.query_one("#name", Input).focus()

    @on(OptionList.OptionSelected, "#proposals")
    def _use_proposal(self, event: OptionList.OptionSelected) -> None:
        game = self.proposals[int(event.option.id)]
        self.query_one("#name", Input).value = game.name
        self.query_one("#engine", Select).value = game.engine
        self.query_one("#path", Input).value = str(game.mods_dir)
        self.query_one("#path", Input).focus()

    def _submit(self) -> None:
        name = self.query_one("#name", Input).value.strip()
        raw = self.query_one("#path", Input).value.strip()
        error = self.query_one("#error", Label)
        if not name:
            error.update("Escribe un nombre.")
        elif name in self.taken:
            error.update(f"Ya hay un juego llamado {name}.")
        elif not raw:
            error.update("Escribe la ruta de la carpeta mods/.")
        else:
            engine = self.query_one("#engine", Select).value
            self.dismiss(Game(name, str(engine), Path(raw).expanduser()))

    @on(Input.Submitted)
    def _submitted(self) -> None:
        self._submit()

    @on(Button.Pressed)
    def _pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "save":
            self._submit()
        else:
            self.dismiss(None)


class GamePickerDialog(ModalScreen["str | None"]):
    """Choose the active game. Dismisses with its name or None."""

    BINDINGS = [Binding("escape", "dismiss(None)", "Cancelar")]

    def __init__(self, games: list[Game], active: str | None) -> None:
        super().__init__()
        self.games, self.active = games, active

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog wide"):
            yield Label("Juego activo", classes="dialog-title")
            yield OptionList(*[
                Option(f"{'● ' if g.name == self.active else '  '}{g.name}  [{engines.label(g.engine)}]", id=g.name)
                for g in self.games
            ], id="games")

    def on_mount(self) -> None:
        games = self.query_one("#games", OptionList)
        games.focus()
        names = [g.name for g in self.games]
        games.highlighted = names.index(self.active) if self.active in names else 0

    @on(OptionList.OptionSelected)
    def _selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(event.option.id)


class PathDialog(ModalScreen["Path | None"]):
    """Ask for a folder path; dismisses with the expanded Path or None."""

    BINDINGS = [Binding("escape", "dismiss(None)", "Cancelar")]

    def __init__(self, title: str, text: str, value: Path | None) -> None:
        super().__init__()
        self.title_text, self.text, self.value = title, text, value

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog wide"):
            yield Label(self.title_text, classes="dialog-title")
            yield Label(self.text, classes="dialog-text")
            yield Input(str(self.value or ""), id="path")
            yield Label("", id="error", classes="dialog-error")
            with Horizontal(classes="dialog-buttons"):
                yield Button("Guardar", id="save", variant="primary")
                yield Button("Cancelar", id="cancel")

    def on_mount(self) -> None:
        self.query_one(Input).focus()

    def _submit(self) -> None:
        raw = self.query_one(Input).value.strip()
        if not raw:
            self.query_one("#error", Label).update("Escribe una ruta.")
            return
        self.dismiss(Path(raw).expanduser())

    @on(Input.Submitted)
    def _submitted(self) -> None:
        self._submit()

    @on(Button.Pressed)
    def _pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "save":
            self._submit()
        else:
            self.dismiss(None)


Job = Callable[[Callable[[int, int], None], Callable[[], bool]], Path]


class InstallDialog(ModalScreen["Path | None"]):
    """Run a download-and-install job, showing progress.

    ``job(progress, cancelled)`` does the work in a thread and returns the
    installed folder. Dismisses with that folder, or None if it failed or was
    cancelled (the error stays visible until the user closes the dialog).
    """

    BINDINGS = [Binding("escape", "cancel", "Cancelar")]

    def __init__(self, title: str, file_name: str, size: int, job: Job) -> None:
        super().__init__()
        self.title_text, self.file_name, self.file_size, self.job = title, file_name, size, job
        self._cancel = False
        self._failed = False

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label(self.title_text, classes="dialog-title")
            yield Label(self.file_name, id="status", classes="dialog-text")
            yield ProgressBar(total=self.file_size or None, show_eta=True, id="bar")
            with Horizontal(classes="dialog-buttons"):
                yield Button("Cancelar", id="cancel", variant="error")

    def on_mount(self) -> None:
        self._run()

    def action_cancel(self) -> None:
        if self._failed:
            self.dismiss(None)
        else:
            self._cancel = True
            self.query_one("#status", Label).update("Cancelando…")

    @on(Button.Pressed)
    def _pressed(self) -> None:
        self.action_cancel()

    def _progress(self, received: int, total: int) -> None:
        bar = self.query_one("#bar", ProgressBar)
        bar.update(total=total or None, progress=received)
        if total and received >= total:
            self.query_one("#status", Label).update("Extrayendo…")

    def _finish(self, path: Path | None, error: str | None) -> None:
        button = self.query_one("#cancel", Button)
        if error:
            self._failed = True
            self.query_one("#status", Label).update(f"Error: {error}")
            button.label, button.variant = "Cerrar", "default"
            button.focus()
        else:
            self.dismiss(path)

    @work(thread=True, exclusive=True, group="install")
    def _run(self) -> None:
        worker = get_current_worker()
        last = 0.0

        def progress(received: int, total: int) -> None:
            nonlocal last
            now = time.monotonic()
            if now - last >= 0.1 or received == total:
                last = now
                self.app.call_from_thread(self._progress, received, total)

        try:
            path = self.job(progress, lambda: self._cancel or worker.is_cancelled)
        except installer.InstallError as exc:
            self.app.call_from_thread(self._finish, None, str(exc))
        except Exception as exc:  # unexpected: show it instead of crashing the UI
            self.app.call_from_thread(self._finish, None, f"{type(exc).__name__}: {exc}")
        else:
            self.app.call_from_thread(self._finish, path, None)
