from urllib.parse import parse_qs, urlparse

import pytest

from fnf_mod_fetch.gamebanana import GameBananaError, _html_to_text
from tests.conftest import EXE, LEGACY, PSYCH, VSLICE


def last_query(fake_gb):
    url = urlparse(fake_gb.requests[-1])
    return url.path, {k: v[0] for k, v in parse_qs(url.query).items()}


def test_search_all_parses_records_engines_and_pagination(fake_gb, client):
    fake_gb.set_search([(1, "Mod A", PSYCH), (2, "Juego B", EXE), (3, "C", VSLICE), (4, "D", LEGACY)],
                       complete=False)
    mods, more = client.search("sonic", 2)
    assert [m.name for m in mods] == ["Mod A", "Juego B", "C", "D"]
    assert more is True
    assert [m.engine for m in mods] == ["psych", "exe", "vslice", None]
    path, query = last_query(fake_gb)
    assert path.endswith("/Subfeed") and query["_sName"] == "sonic" and query["_nPage"] == "2"


def test_search_by_engine_uses_category_filter(fake_gb, client):
    fake_gb.set_search([(1, "Mod A", PSYCH)])
    client.search("sonic", 1, "vslice")
    path, query = last_query(fake_gb)
    assert path == "/apiv11/Mod/Index"
    assert query["_aFilters[Generic_Category]"] == "29202"
    assert query["_aFilters[Generic_Name]"] == "contains,sonic"
    client.search("", 1, "psych")
    assert "_aFilters[Generic_Name]" not in last_query(fake_gb)[1]
    with pytest.raises(GameBananaError):
        client.search("x", 1, "inventado")


def test_empty_query_does_not_send_name(fake_gb, client):
    fake_gb.set_search([])
    assert client.search("  ", 1) == ([], False)
    assert "_sName" not in fake_gb.requests[-1]


def test_details_parses_files(fake_gb, client):
    fake_gb.add_mod(7, "Mi mod", {"a.zip": b"123", "b.rar": b"45"})
    d = client.details(7)
    assert d.engine == "psych" and d.category_id == PSYCH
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
