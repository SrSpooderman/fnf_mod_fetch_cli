import pytest

from fnf_mod_fetch.gamebanana import GameBananaError, _html_to_text


def test_search_parses_records_and_pagination(fake_gb, client):
    fake_gb.set_search([(1, "Mod A", "Mod Folders"), (2, "Juego B", "Executables")], complete=False)
    mods, more = client.search("sonic", 2)
    assert [m.name for m in mods] == ["Mod A", "Juego B"]
    assert more is True
    assert [m.is_executable for m in mods] == [False, True]
    assert "_sName=sonic" in fake_gb.requests[-1] and "_nPage=2" in fake_gb.requests[-1]


def test_empty_query_does_not_send_name(fake_gb, client):
    fake_gb.set_search([])
    assert client.search("  ", 1) == ([], False)
    assert "_sName" not in fake_gb.requests[-1]


def test_details_parses_files(fake_gb, client):
    fake_gb.add_mod(7, "Mi mod", {"a.zip": b"123", "b.rar": b"45"})
    d = client.details(7)
    assert d.name == "Mi mod" and d.author == "autor" and d.description == "Un mod de prueba"
    assert [(f.name, f.size, f.is_zip) for f in d.files] == [("a.zip", 3, True), ("b.rar", 2, False)]


@pytest.mark.parametrize("route", [(500, b"boom"), b"<html>no json</html>", {"_sErrorCode": "X", "_sErrorMessage": "malo"}])
def test_errors_become_gamebanana_error(fake_gb, client, route):
    fake_gb.routes["/apiv11/Mod/1/ProfilePage"] = route
    with pytest.raises(GameBananaError):
        client.details(1)


def test_connection_refused_is_gamebanana_error():
    from fnf_mod_fetch.gamebanana import GameBananaClient

    with pytest.raises(GameBananaError):
        GameBananaClient(base_url="http://127.0.0.1:9", timeout=2).search()


def test_html_to_text_strips_markup_and_truncates():
    assert _html_to_text("<p>Hola &amp; <b>adiós</b></p><br>fin") == "Hola & adiós\n\nfin"
    assert _html_to_text("x" * 50, limit=10) == "x" * 10 + "…"
