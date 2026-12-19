"""Interface tests with Textual's pilot against the fake GameBanana server."""

from __future__ import annotations

from textual.widgets import Input, Label, OptionList, Static

from fnf_mod_fetch import config
from fnf_mod_fetch.tui.app import FnfModFetchApp, InstalledList, ResultsList
from fnf_mod_fetch.tui.dialogs import ConfirmDialog, InstallDialog, MessageDialog, ModsDirDialog
from tests.conftest import make_zip

SIZE = (120, 40)


async def wait_for(pilot, condition, tries=100):
    for _ in range(tries):
        await pilot.pause(0.05)
        if condition():
            return
    raise AssertionError("la condición no se cumplió a tiempo")


def setup_mods(fake_gb):
    fake_gb.set_search([(1, "Mod Uno", "Mod Folders"), (2, "Juego Dos", "Executables"), (3, "Mod Tres", "Mod Folders")], complete=False)
    fake_gb.add_mod(1, "Mod Uno", {"uno.zip": make_zip({"Uno/data/x.json": "1"})})
    fake_gb.add_mod(2, "Juego Dos", {"juego.zip": b"x"}, category="Executables")
    fake_gb.add_mod(3, "Mod Tres", {"a.zip": make_zip({"data/a": "1"}), "b.zip": make_zip({"data/b": "1"})})


def result_prompts(app):
    results = app.query_one("#results", ResultsList)
    return [str(results.get_option_at_index(i).prompt) for i in range(results.option_count)]


async def test_search_shows_results_and_details(fake_gb, client, tmp_path):
    setup_mods(fake_gb)
    app = FnfModFetchApp(client, tmp_path)
    async with app.run_test(size=SIZE) as pilot:
        await wait_for(pilot, lambda: app.query_one("#results", ResultsList).option_count == 3)
        assert "[EXE]" in result_prompts(app)[1]
        await wait_for(pilot, lambda: "Mod Uno" in str(app.query_one("#detail", Static).render()))
        assert app.query_one("#files", OptionList).option_count == 1

        await pilot.press("slash")
        await pilot.press(*"sonic", "enter")
        await wait_for(pilot, lambda: any("_sName=sonic" in r for r in fake_gb.requests))
        assert app.query_one("#query", Input).value == "sonic"


async def test_typing_q_in_search_does_not_quit(fake_gb, client, tmp_path):
    setup_mods(fake_gb)
    app = FnfModFetchApp(client, tmp_path)
    async with app.run_test(size=SIZE) as pilot:
        await pilot.press("slash", "q")
        await pilot.pause()
        assert app.is_running and app.query_one("#query", Input).value == "q"


async def test_next_page_with_right_arrow(fake_gb, client, tmp_path):
    setup_mods(fake_gb)
    app = FnfModFetchApp(client, tmp_path)
    async with app.run_test(size=SIZE) as pilot:
        await wait_for(pilot, lambda: app.query_one("#results", ResultsList).option_count == 3)
        app.query_one("#results", ResultsList).focus()
        await pilot.press("right")
        await wait_for(pilot, lambda: app.page == 2 and any("_nPage=2" in r for r in fake_gb.requests))
        await wait_for(pilot, lambda: "Página 2" in str(app.query_one("#page-info", Label).render()))


async def test_enter_installs_and_marks_result(fake_gb, client, tmp_path):
    setup_mods(fake_gb)
    app = FnfModFetchApp(client, tmp_path)
    async with app.run_test(size=SIZE) as pilot:
        await wait_for(pilot, lambda: app.query_one("#results", ResultsList).option_count == 3)
        app.query_one("#results", ResultsList).focus()
        await pilot.press("enter")
        await wait_for(pilot, lambda: (tmp_path / "Mod Uno" / "data" / "x.json").exists())
        await wait_for(pilot, lambda: not isinstance(app.screen, InstallDialog))
        assert "✓" in result_prompts(app)[0]
        assert app.query_one("#installed", InstalledList).option_count == 1


async def test_executable_shows_warning(fake_gb, client, tmp_path):
    setup_mods(fake_gb)
    app = FnfModFetchApp(client, tmp_path)
    async with app.run_test(size=SIZE) as pilot:
        await wait_for(pilot, lambda: app.query_one("#results", ResultsList).option_count == 3)
        app.query_one("#results", ResultsList).focus()
        await pilot.press("down", "enter")
        await wait_for(pilot, lambda: isinstance(app.screen, MessageDialog))
        await pilot.press("escape")
        assert not (tmp_path / "Juego Dos").exists()


async def test_several_files_focus_file_list(fake_gb, client, tmp_path):
    setup_mods(fake_gb)
    app = FnfModFetchApp(client, tmp_path)
    async with app.run_test(size=SIZE) as pilot:
        await wait_for(pilot, lambda: app.query_one("#results", ResultsList).option_count == 3)
        app.query_one("#results", ResultsList).focus()
        await pilot.press("down", "down", "enter")
        await wait_for(pilot, lambda: app.focused is app.query_one("#files", OptionList))
        await pilot.press("down", "enter")
        await wait_for(pilot, lambda: (tmp_path / "Mod Tres" / "data" / "b").exists())


async def test_overwrite_asks_and_cancel_keeps_old(fake_gb, client, tmp_path):
    setup_mods(fake_gb)
    (tmp_path / "Mod Uno").mkdir()
    (tmp_path / "Mod Uno" / "viejo").write_text("x")
    app = FnfModFetchApp(client, tmp_path)
    async with app.run_test(size=SIZE) as pilot:
        await wait_for(pilot, lambda: app.query_one("#results", ResultsList).option_count == 3)
        app.query_one("#results", ResultsList).focus()
        await pilot.press("enter")
        await wait_for(pilot, lambda: isinstance(app.screen, ConfirmDialog))
        await pilot.press("escape")
        await pilot.pause()
        assert (tmp_path / "Mod Uno" / "viejo").exists()


async def test_delete_from_installed_tab(fake_gb, client, tmp_path):
    setup_mods(fake_gb)
    (tmp_path / "Viejo Mod" / "data").mkdir(parents=True)
    app = FnfModFetchApp(client, tmp_path)
    async with app.run_test(size=SIZE) as pilot:
        app.query_one("#tabs").active = "tab-installed"
        installed = app.query_one("#installed", InstalledList)
        await wait_for(pilot, lambda: installed.option_count == 1)
        installed.focus()
        installed.highlighted = 0
        await pilot.press("delete")
        await wait_for(pilot, lambda: isinstance(app.screen, ConfirmDialog))
        await pilot.click("#yes")
        await wait_for(pilot, lambda: not (tmp_path / "Viejo Mod").exists())
        assert installed.option_count == 0


async def test_first_run_asks_for_mods_dir_and_saves_it(fake_gb, client, tmp_path):
    setup_mods(fake_gb)
    mods = tmp_path / "juego" / "mods"
    mods.mkdir(parents=True)
    app = FnfModFetchApp(client, None)
    async with app.run_test(size=SIZE) as pilot:
        await wait_for(pilot, lambda: isinstance(app.screen, ModsDirDialog))
        await pilot.press(*"/no/existe", "enter")
        await pilot.pause()
        assert isinstance(app.screen, ModsDirDialog)
        app.screen.query_one(Input).value = str(mods)
        await pilot.press("enter")
        await wait_for(pilot, lambda: app.mods_dir == mods.resolve())
    assert config.resolve_mods_dir() == mods.resolve()


async def test_install_error_is_shown_in_dialog(fake_gb, client, tmp_path):
    setup_mods(fake_gb)
    fake_gb.add_mod(1, "Mod Uno", {"uno.zip": make_zip({"data/x": "1"})}, bad_md5=True)
    app = FnfModFetchApp(client, tmp_path)
    async with app.run_test(size=SIZE) as pilot:
        await wait_for(pilot, lambda: app.query_one("#results", ResultsList).option_count == 3)
        app.query_one("#results", ResultsList).focus()
        await pilot.press("enter")
        await wait_for(pilot, lambda: isinstance(app.screen, InstallDialog)
                       and "MD5" in str(app.screen.query_one("#status", Label).render()))
        await pilot.press("escape")
        await wait_for(pilot, lambda: not isinstance(app.screen, InstallDialog))
        assert not (tmp_path / "Mod Uno").exists()
