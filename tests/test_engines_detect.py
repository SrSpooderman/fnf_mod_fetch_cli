import pytest

from fnf_mod_fetch import detect, engines
from fnf_mod_fetch.config import Game


@pytest.mark.parametrize("cat_id,name,expected", [
    (28367, None, "psych"),
    (43788, "Psych Online Skins", "psych"),
    (43775, None, "vslice"),
    (43792, None, "codename"),
    (3827, None, "exe"),
    (99999, "Nueva categoría (Psych)", "psych"),
    (99999, "Algo (Base)", "vslice"),
    (None, "Codename Mod Folders", "codename"),
    (43772, "_(DON'T UPLOAD) Legacy Categories (DON'T UPLOAD)_", "legacy"),
    (7863, "Boyfriend", "legacy"),
    (None, "_(DON'T UPLOAD) Legacy Categories (DON'T UPLOAD)_", "legacy"),
    (3046, "Other/Misc", None),
    (None, None, None),
])
def test_engine_for_category(cat_id, name, expected):
    assert engines.engine_for_category(cat_id, name) == expected


def test_mentions_engine():
    assert engines.mentions_engine("Skin [PSYCHE ENGINE]", "psych")
    assert engines.mentions_engine("port V Slice", "vslice")
    assert not engines.mentions_engine("Skin normal", "codename")


def test_category_id_from_url():
    assert engines.category_id_from_url("https://gamebanana.com/mods/cats/43788") == 43788
    assert engines.category_id_from_url(None) is None


def touch(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("")


def test_detect_games_in_fake_home(tmp_path):
    home = tmp_path / "h"
    touch(home / "Games/psych-online/linuxBuild/PsychOnline")
    touch(home / "Games/oficial/Funkin.exe")
    touch(home / "Descargas/codename/CodenameEngine.exe")
    touch(home / "Games/indie-cross/Indie Cross.exe")          # full game, not an engine
    touch(home / "Games/a/b/c/d/PsychEngine")                  # deeper than MAX_DEPTH
    touch(home / "Games/x/mods/otro/PsychEngine")              # inside mods/: skipped
    games = detect.detect_games(home)
    assert games == [
        Game("PsychOnline", "psych", home / "Games/psych-online/linuxBuild/mods"),
        Game("CodenameEngine", "codename", home / "Descargas/codename/mods"),
        Game("Funkin", "vslice", home / "Games/oficial/mods"),
    ]


def test_duplicate_names_are_numbered(tmp_path):
    home = tmp_path / "h"
    touch(home / "Games/a/PsychEngine")
    touch(home / "Games/b/PsychEngine.exe")
    assert sorted(g.name for g in detect.detect_games(home)) == ["PsychEngine", "PsychEngine (2)"]


def test_default_proposal_when_nothing_found(tmp_path):
    assert detect.proposals(tmp_path) == [Game("FNF", "psych", tmp_path / "Games/fnf/mods")]
