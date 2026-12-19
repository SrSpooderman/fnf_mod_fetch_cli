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
    assert [m.engine for m in mods] == ["psych", "exe", "vslice", "legacy"]
    path, query = last_query(fake_gb)
    assert path.endswith("/Subfeed") and query["_sName"] == "sonic" and query["_nPage"] == "2"


def queries(fake_gb, start=0):
    result = []
    for raw in fake_gb.requests[start:]:
        url = urlparse(raw)
        result.append((url.path, {k: v[0] for k, v in parse_qs(url.query).items()}))
    return result


def test_search_by_engine_uses_category_games_and_legacy(fake_gb, client):
    fake_gb.set_search([(1, "Mod A", PSYCH)],
                       games=[(8, "Juego completo", EXE)],
                       legacy=[(5, "Skin X [Psych Online]", LEGACY), (6, "Skin para V-Slice", LEGACY),
                               (1, "Mod A psych duplicado", LEGACY)])
    mods, _ = client.search("skin", 1, "psych")
    (p1, q1), (p2, q2), (p3, q3) = queries(fake_gb)
    assert p1 == p2 == p3 == "/apiv11/Mod/Index"
    assert q1["_aFilters[Generic_Category]"] == "28367" and q1["_aFilters[Generic_Name]"] == "contains,skin"
    assert q2["_aFilters[Generic_Category]"] == "3827" and q2["_aFilters[Generic_Name]"] == "contains,skin"
    assert q3["_aFilters[Generic_Category]"] == "43772" and q3["_nPerpage"] == "50"
    # engine, then full games, then Legacy mentioning the engine; no duplicates
    assert [(m.id, m.engine) for m in mods] == [(1, "psych"), (8, "exe"), (5, "legacy")]


def test_empty_engine_search_uses_keyword_for_legacy(fake_gb, client):
    fake_gb.set_search([], legacy=[(7, "Algo vslice", LEGACY)])
    mods, _ = client.search("", 1, "vslice")
    (_, q1), (_, q2), (_, q3) = queries(fake_gb)
    assert "_aFilters[Generic_Name]" not in q1 and "_aFilters[Generic_Name]" not in q2
    assert q3["_aFilters[Generic_Name]"] == "contains,v-slice" and q3["_nPerpage"] == "15"
    assert [m.id for m in mods] == [7]


def test_more_pages_if_either_source_has_more(fake_gb, client):
    fake_gb.set_search([(1, "A", PSYCH)], complete=True)
    assert client.search("", 1, "psych")[1] is False
    fake_gb.routes["/apiv11/Mod/Index"] = lambda q: fake_gb._feed(
        [], complete=q.get("_aFilters[Generic_Category]") != str(LEGACY))
    assert client.search("", 1, "psych")[1] is True


def test_search_by_engine_rejects_unknown_engine(client):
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
