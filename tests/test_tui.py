"""Interface tests with Textual's pilot against the fake GameBanana server."""

from __future__ import annotations

from textual.widgets import Input, Label, OptionList, Select, Static

from fnf_mod_fetch import config
from fnf_mod_fetch.config import Game, Settings
from fnf_mod_fetch.tui.app import FnfModFetchApp, FullGamesList, GamesList, InstalledList, ResultsList
from fnf_mod_fetch.tui.dialogs import (ConfirmDialog, GameFormDialog, GamePickerDialog, InstallDialog,
                                       MessageDialog, MissingDirDialog, PathDialog)
from tests.conftest import EXE, PSYCH, VSLICE, make_zip

SIZE = (130, 45)


async def click_when_ready(pilot, selector):
    """Click once the target is laid out; a click right after a modal opens can miss."""
    await pilot.pause(0.1)
    await pilot.wait_for_scheduled_animations()
    await pilot.click(selector)


async def wait_for(pilot, condition, tries=100):
    for _ in range(tries):
        await pilot.pause(0.05)
        if condition():
            return
    raise AssertionError("la condición no se cumplió a tiempo")


def settings_for(*games: Game, active: str | None = None) -> Settings:
    s = Settings()
    for g in games:
        s.upsert(g)
    if active:
        s.active = active
    config.save(s)
    return s


def setup_mods(fake_gb):
    fake_gb.set_search([(1, "Mod Uno", PSYCH), (2, "Juego Dos", EXE), (3, "Mod Tres", PSYCH),
                        (4, "Mod Vslice", VSLICE)], complete=False)
    fake_gb.add_mod(1, "Mod Uno", {"uno.zip": make_zip({"Uno/data/x.json": "1"})})
    fake_gb.add_mod(2, "Juego Dos", {"juego.zip": b"x"}, category=EXE)
    fake_gb.add_mod(3, "Mod Tres", {"a.zip": make_zip({"data/a": "1"}), "b.zip": make_zip({"data/b": "1"})})
    fake_gb.add_mod(4, "Mod Vslice", {"v.zip": make_zip({"data/v": "1"})}, category=VSLICE)


def psych_app(client, mods_dir, **kw):
    return FnfModFetchApp(client, settings_for(Game("Psych", "psych", mods_dir)), **kw)


def results(app):
    return app.query_one("#results", ResultsList)


def prompts(app):
    r = results(app)
    return [str(r.get_option_at_index(i).prompt) for i in range(r.option_count)]


async def ready(pilot, app, count=4):
    await wait_for(pilot, lambda: results(app).option_count == count)
    results(app).focus()


# ------------------------------------------------------------------ search
async def test_search_by_engine_and_toggle_scope(fake_gb, client, mods_dir):
    setup_mods(fake_gb)
    app = psych_app(client, mods_dir)
    async with app.run_test(size=SIZE) as pilot:
        await ready(pilot, app)
        assert any("/Mod/Index" in r for r in fake_gb.requests) and "Psych" in app.sub_title
        assert "[EXE]" in prompts(app)[1] and "[V-Slice]" in prompts(app)[3]
        await wait_for(pilot, lambda: "Mod Uno" in str(app.query_one("#detail", Static).render()))
        await pilot.press("t")
        await wait_for(pilot, lambda: any("/Subfeed" in r for r in fake_gb.requests))
        assert "todo FNF" in app.sub_title and config.load().scope == "all"
        await pilot.press("slash", *"sonic", "enter")
        await wait_for(pilot, lambda: any("_sName=sonic" in r for r in fake_gb.requests))


async def test_typing_letters_in_search_does_not_trigger_shortcuts(fake_gb, client, mods_dir):
    setup_mods(fake_gb)
    app = psych_app(client, mods_dir)
    async with app.run_test(size=SIZE) as pilot:
        await pilot.press("slash", "q", "t", "g", "c")
        await pilot.pause()
        assert app.is_running and app.query_one("#query", Input).value == "qtgc"
        assert app.scope == "engine"


async def test_next_page_with_right_arrow(fake_gb, client, mods_dir):
    setup_mods(fake_gb)
    app = psych_app(client, mods_dir)
    async with app.run_test(size=SIZE) as pilot:
        await ready(pilot, app)
        await pilot.press("right")
        await wait_for(pilot, lambda: app.page == 2 and any("_nPage=2" in r for r in fake_gb.requests))
        await wait_for(pilot, lambda: "Página 2" in str(app.query_one("#page-info", Label).render()))


# ------------------------------------------------------------------ install
async def test_enter_installs_and_marks_result(fake_gb, client, mods_dir):
    setup_mods(fake_gb)
    app = psych_app(client, mods_dir)
    async with app.run_test(size=SIZE) as pilot:
        await ready(pilot, app)
        await pilot.press("enter")
        await wait_for(pilot, lambda: (mods_dir / "Mod Uno" / "data" / "x.json").exists())
        await wait_for(pilot, lambda: not isinstance(app.screen, InstallDialog))
        assert "✓" in prompts(app)[0]
        assert app.query_one("#installed", InstalledList).option_count == 1


async def test_full_game_first_time_asks_games_dir_and_installs(fake_gb, client, mods_dir, tmp_path):
    setup_mods(fake_gb)
    fake_gb.add_mod(2, "Juego Dos", {"juego.zip": make_zip({"JuegoDos/JuegoDos.exe": "MZ"})}, category=EXE)
    app = psych_app(client, mods_dir, home=tmp_path / "home")
    games = tmp_path / "home" / "Games" / "FNF"
    async with app.run_test(size=SIZE) as pilot:
        await ready(pilot, app)
        await pilot.press("down", "enter")
        await wait_for(pilot, lambda: isinstance(app.screen, PathDialog))
        assert app.screen.query_one(Input).value == str(games)  # proposed default
        await click_when_ready(pilot, "#save")
        await wait_for(pilot, lambda: isinstance(app.screen, MissingDirDialog))
        await click_when_ready(pilot, "#create")
        await wait_for(pilot, lambda: isinstance(app.screen, MessageDialog) and "Proton" in app.screen.text)
        assert (games / "Juego Dos" / "JuegoDos.exe").exists()
        assert not (mods_dir / "Juego Dos").exists()
        await pilot.press("escape")
        await wait_for(pilot, lambda: "✓" in prompts(app)[1])
        assert app.query_one("#fullgames", FullGamesList).option_count == 1
    assert config.load().games_dir == games.resolve()


async def test_full_games_tab_shows_help_and_deletes(fake_gb, client, mods_dir, tmp_path):
    setup_mods(fake_gb)
    games = tmp_path / "g"
    (games / "Viejo Juego").mkdir(parents=True)
    (games / "Viejo Juego" / "Viejo.exe").write_text("MZ")
    settings = settings_for(Game("Psych", "psych", mods_dir))
    settings.games_dir = games
    config.save(settings)
    app = FnfModFetchApp(client, settings)
    async with app.run_test(size=SIZE) as pilot:
        app.query_one("#tabs").active = "tab-fullgames"
        lst = app.query_one("#fullgames", FullGamesList)
        await wait_for(pilot, lambda: lst.option_count == 1)
        lst.focus()
        lst.highlighted = 0
        await pilot.press("enter")
        await wait_for(pilot, lambda: isinstance(app.screen, MessageDialog) and "Viejo.exe" in app.screen.text)
        await pilot.press("escape")
        await pilot.press("delete")
        await wait_for(pilot, lambda: isinstance(app.screen, ConfirmDialog))
        await click_when_ready(pilot, "#yes")
        await wait_for(pilot, lambda: not (games / "Viejo Juego").exists())


async def test_suspicious_file_asks_before_downloading(fake_gb, client, mods_dir):
    setup_mods(fake_gb)
    fake_gb.routes["/apiv11/Mod/1/ProfilePage"]["_aFiles"][0]["_sAnalysisResult"] = "suspicious"
    app = psych_app(client, mods_dir)
    async with app.run_test(size=SIZE) as pilot:
        await ready(pilot, app)
        await pilot.press("enter")
        await wait_for(pilot, lambda: isinstance(app.screen, ConfirmDialog) and "análisis" in app.screen.text)
        await pilot.press("escape")
        await pilot.pause()
        assert not any("/dl/" in r for r in fake_gb.requests)


async def test_other_engine_asks_and_can_install(fake_gb, client, mods_dir):
    setup_mods(fake_gb)
    app = psych_app(client, mods_dir)
    async with app.run_test(size=SIZE) as pilot:
        await ready(pilot, app)
        await pilot.press("down", "down", "down", "enter")
        await wait_for(pilot, lambda: isinstance(app.screen, ConfirmDialog))
        assert "V-Slice" in app.screen.text
        await pilot.press("escape")
        await pilot.pause()
        assert not (mods_dir / "Mod Vslice").exists()
        await pilot.press("enter")
        await wait_for(pilot, lambda: isinstance(app.screen, ConfirmDialog))
        await click_when_ready(pilot, "#yes")
        await wait_for(pilot, lambda: (mods_dir / "Mod Vslice" / "data" / "v").exists())


async def test_several_files_focus_file_list(fake_gb, client, mods_dir):
    setup_mods(fake_gb)
    app = psych_app(client, mods_dir)
    async with app.run_test(size=SIZE) as pilot:
        await ready(pilot, app)
        await pilot.press("down", "down", "enter")
        await wait_for(pilot, lambda: app.focused is app.query_one("#files", OptionList))
        await pilot.press("down", "enter")
        await wait_for(pilot, lambda: (mods_dir / "Mod Tres" / "data" / "b").exists())


async def test_overwrite_asks_and_cancel_keeps_old(fake_gb, client, mods_dir):
    setup_mods(fake_gb)
    (mods_dir / "Mod Uno").mkdir()
    (mods_dir / "Mod Uno" / "viejo").write_text("x")
    app = psych_app(client, mods_dir)
    async with app.run_test(size=SIZE) as pilot:
        await ready(pilot, app)
        await pilot.press("enter")
        await wait_for(pilot, lambda: isinstance(app.screen, ConfirmDialog))
        await pilot.press("escape")
        await pilot.pause()
        assert (mods_dir / "Mod Uno" / "viejo").exists()


async def test_install_error_is_shown_in_dialog(fake_gb, client, mods_dir):
    setup_mods(fake_gb)
    fake_gb.add_mod(1, "Mod Uno", {"uno.zip": make_zip({"data/x": "1"})}, bad_md5=True)
    app = psych_app(client, mods_dir)
    async with app.run_test(size=SIZE) as pilot:
        await ready(pilot, app)
        await pilot.press("enter")
        await wait_for(pilot, lambda: isinstance(app.screen, InstallDialog)
                       and "MD5" in str(app.screen.query_one("#status", Label).render()))
        await pilot.press("escape")
        await wait_for(pilot, lambda: not isinstance(app.screen, InstallDialog))
        assert not (mods_dir / "Mod Uno").exists()


async def test_delete_from_installed_tab(fake_gb, client, mods_dir):
    setup_mods(fake_gb)
    (mods_dir / "Viejo Mod" / "data").mkdir(parents=True)
    app = psych_app(client, mods_dir)
    async with app.run_test(size=SIZE) as pilot:
        app.query_one("#tabs").active = "tab-installed"
        installed = app.query_one("#installed", InstalledList)
        await wait_for(pilot, lambda: installed.option_count == 1)
        installed.focus()
        installed.highlighted = 0
        await pilot.press("delete")
        await wait_for(pilot, lambda: isinstance(app.screen, ConfirmDialog))
        await click_when_ready(pilot, "#yes")
        await wait_for(pilot, lambda: not (mods_dir / "Viejo Mod").exists())
        assert installed.option_count == 0


# ------------------------------------------------------------------ first run and folders
async def test_first_run_proposes_detected_game(fake_gb, client, tmp_path):
    setup_mods(fake_gb)
    home = tmp_path / "home"
    exe = home / "Games" / "po" / "PsychOnline"
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    app = FnfModFetchApp(client, None, home=home)
    async with app.run_test(size=SIZE) as pilot:
        await wait_for(pilot, lambda: isinstance(app.screen, GameFormDialog))
        form = app.screen
        assert form.query_one("#name", Input).value == "PsychOnline"
        assert form.query_one("#path", Input).value == str(home / "Games" / "po" / "mods")
        assert config.load() is None  # nothing saved yet
        await click_when_ready(pilot, "#save")
        await wait_for(pilot, lambda: isinstance(app.screen, MissingDirDialog))
        await click_when_ready(pilot, "#create")
        await wait_for(pilot, lambda: (home / "Games" / "po" / "mods").is_dir())
    saved = config.load()
    assert saved.games == [Game("PsychOnline", "psych", home / "Games" / "po" / "mods")]


async def test_first_run_default_proposal_and_cancel(fake_gb, client, tmp_path):
    setup_mods(fake_gb)
    app = FnfModFetchApp(client, None, home=tmp_path / "vacio")
    async with app.run_test(size=SIZE) as pilot:
        await wait_for(pilot, lambda: isinstance(app.screen, GameFormDialog))
        assert app.screen.query_one("#path", Input).value == str(tmp_path / "vacio" / "Games" / "fnf" / "mods")
        await pilot.press("escape")
        await pilot.pause()
        assert app.game is None and config.load() is None
        assert "sin juego" in app.sub_title


async def test_missing_folder_at_start_choose_other(fake_gb, client, tmp_path, mods_dir):
    setup_mods(fake_gb)
    app = FnfModFetchApp(client, settings_for(Game("Psych", "psych", tmp_path / "no-existe")))
    async with app.run_test(size=SIZE) as pilot:
        await wait_for(pilot, lambda: isinstance(app.screen, MissingDirDialog))
        await click_when_ready(pilot, "#other")
        await wait_for(pilot, lambda: isinstance(app.screen, GameFormDialog))
        app.screen.query_one("#path", Input).value = str(mods_dir)
        await click_when_ready(pilot, "#save")
        await wait_for(pilot, lambda: app.game.mods_dir == mods_dir)
    assert config.load().games[0].mods_dir == mods_dir
    assert not (tmp_path / "no-existe").exists()


async def test_missing_folder_cancel_creates_nothing(fake_gb, client, tmp_path):
    setup_mods(fake_gb)
    app = FnfModFetchApp(client, settings_for(Game("Psych", "psych", tmp_path / "no-existe")))
    async with app.run_test(size=SIZE) as pilot:
        await wait_for(pilot, lambda: isinstance(app.screen, MissingDirDialog))
        await click_when_ready(pilot, "#cancel")
        await pilot.pause()
        assert not (tmp_path / "no-existe").exists()
        assert "no existe" in str(app.query_one("#installed-info", Label).render())


async def test_override_folder_is_not_saved(fake_gb, client, tmp_path, mods_dir):
    setup_mods(fake_gb)
    settings = settings_for(Game("Psych", "psych", tmp_path / "guardada"))
    (tmp_path / "guardada").mkdir()
    app = FnfModFetchApp(client, settings, override=Game("Psych", "psych", mods_dir))
    async with app.run_test(size=SIZE) as pilot:
        await ready(pilot, app)
        assert "temporal" in app.sub_title
        await pilot.press("enter")
        await wait_for(pilot, lambda: (mods_dir / "Mod Uno").exists())
    assert config.load().games[0].mods_dir == tmp_path / "guardada"


# ------------------------------------------------------------------ configuration tab
async def test_config_tab_add_and_switch_game(fake_gb, client, tmp_path, mods_dir):
    setup_mods(fake_gb)
    other = tmp_path / "oficial"
    other.mkdir()
    app = psych_app(client, mods_dir)
    async with app.run_test(size=SIZE) as pilot:
        await ready(pilot, app)
        await pilot.press("c")
        games = app.query_one("#games", GamesList)
        assert games.option_count == 1
        await click_when_ready(pilot, "#game-add")
        await wait_for(pilot, lambda: isinstance(app.screen, GameFormDialog))
        form = app.screen
        form.query_one("#name", Input).value = "Oficial"
        form.query_one("#engine", Select).value = "vslice"
        form.query_one("#path", Input).value = str(other)
        await click_when_ready(pilot, "#save")
        await wait_for(pilot, lambda: games.option_count == 2)
        assert app.game.name == "Psych"  # adding does not change the active game

        await pilot.press("g")
        await wait_for(pilot, lambda: isinstance(app.screen, GamePickerDialog))
        await pilot.press("down", "enter")
        await wait_for(pilot, lambda: app.game.name == "Oficial")
        await wait_for(pilot, lambda: any("29202" in r for r in fake_gb.requests))
    assert config.load().active == "Oficial"


async def test_config_tab_rejects_duplicate_name_and_removes_game(fake_gb, client, tmp_path, mods_dir):
    setup_mods(fake_gb)
    app = FnfModFetchApp(client, settings_for(Game("A", "psych", mods_dir), Game("B", "codename", mods_dir)))
    async with app.run_test(size=SIZE) as pilot:
        await pilot.press("c")
        await click_when_ready(pilot, "#game-add")
        await wait_for(pilot, lambda: isinstance(app.screen, GameFormDialog))
        app.screen.query_one("#name", Input).value = "A"
        app.screen.query_one("#path", Input).value = str(mods_dir)
        await click_when_ready(pilot, "#save")
        await pilot.pause()
        assert "Ya hay" in str(app.screen.query_one("#error", Label).render())
        await pilot.press("escape")
        games = app.query_one("#games", GamesList)
        games.focus()
        games.highlighted = 1
        await pilot.press("delete")
        await wait_for(pilot, lambda: isinstance(app.screen, ConfirmDialog))
        await click_when_ready(pilot, "#yes")
        await wait_for(pilot, lambda: games.option_count == 1)
    assert [g.name for g in config.load().games] == ["A"] and mods_dir.is_dir()


async def test_empty_results_clear_details(fake_gb, client, mods_dir):
    setup_mods(fake_gb)
    app = psych_app(client, mods_dir)
    async with app.run_test(size=SIZE) as pilot:
        await ready(pilot, app)
        await wait_for(pilot, lambda: "Mod Uno" in str(app.query_one("#detail", Static).render()))
        fake_gb.set_search([])
        await pilot.press("slash", *"nada", "enter")
        await wait_for(pilot, lambda: "Sin resultados" in str(app.query_one("#detail", Static).render()))
        assert app.current is None and app.query_one("#files", OptionList).option_count == 0
