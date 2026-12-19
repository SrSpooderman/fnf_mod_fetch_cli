"""Modal dialogs: confirmation, messages, mods folder and install progress."""

from __future__ import annotations

import time
from pathlib import Path

from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, ProgressBar
from textual.worker import get_current_worker

from fnf_mod_fetch import installer
from fnf_mod_fetch.gamebanana import ModDetails, ModFile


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


class ModsDirDialog(ModalScreen["Path | None"]):
    """Ask for the ``mods/`` folder; dismisses with the path or None."""

    BINDINGS = [Binding("escape", "dismiss(None)", "Cancelar")]

    def __init__(self, current: Path | None = None) -> None:
        super().__init__()
        self.current = current

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label("Carpeta de mods", classes="dialog-title")
            yield Label(
                "Ruta de la carpeta mods/ de Psych Engine o Psych Online "
                "(la que está junto al ejecutable del juego).",
                classes="dialog-text",
            )
            yield Input(str(self.current or ""), placeholder="/ruta/al/juego/mods", id="path")
            yield Label("", id="error", classes="dialog-error")
            with Horizontal(classes="dialog-buttons"):
                yield Button("Guardar", id="save", variant="primary")
                yield Button("Cancelar", id="cancel")

    def on_mount(self) -> None:
        self.query_one(Input).focus()

    def _submit(self) -> None:
        raw = self.query_one(Input).value.strip()
        path = Path(raw).expanduser() if raw else None
        if path is None or not path.is_dir():
            self.query_one("#error", Label).update("Esa carpeta no existe.")
            return
        self.dismiss(path.resolve())

    @on(Input.Submitted)
    def _submitted(self) -> None:
        self._submit()

    @on(Button.Pressed)
    def _pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "save":
            self._submit()
        else:
            self.dismiss(None)


class InstallDialog(ModalScreen["Path | None"]):
    """Download and install one file, showing progress.

    Dismisses with the installed folder, or None if it failed or was cancelled.
    """

    BINDINGS = [Binding("escape", "cancel", "Cancelar")]

    def __init__(self, details: ModDetails, file: ModFile, mods_dir: Path, overwrite: bool) -> None:
        super().__init__()
        self.details, self.file, self.mods_dir, self.overwrite = details, file, mods_dir, overwrite
        self._cancel = False
        self._failed = False

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label(f"Instalando {self.details.name}", classes="dialog-title")
            yield Label(self.file.name, id="status", classes="dialog-text")
            yield ProgressBar(total=self.file.size or None, show_eta=True, id="bar")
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
        self.query_one("#bar", ProgressBar).update(total=total or None, progress=received)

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
            path = installer.install_mod(
                self.details, self.file, self.mods_dir, overwrite=self.overwrite,
                progress=progress, cancelled=lambda: self._cancel or worker.is_cancelled,
            )
        except installer.InstallError as exc:
            self.app.call_from_thread(self._finish, None, str(exc))
        except Exception as exc:  # unexpected: show it instead of crashing the UI
            self.app.call_from_thread(self._finish, None, f"{type(exc).__name__}: {exc}")
        else:
            self.app.call_from_thread(self._finish, path, None)
