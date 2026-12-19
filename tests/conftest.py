"""Shared fixtures: a local HTTP server that imitates the GameBanana API."""

from __future__ import annotations

import hashlib
import io
import json
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

from fnf_mod_fetch.gamebanana import GameBananaClient

PSYCH, VSLICE, CODENAME, EXE, LEGACY = 28367, 29202, 34764, 3827, 43772
CATEGORY_NAMES = {PSYCH: "Psych Mod Folders", VSLICE: "Base Game Mod Folders",
                  CODENAME: "Codename Mod Folders", EXE: "Executables", LEGACY: "Legacy"}


def make_zip(files: dict[str, bytes | str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


class FakeGameBanana:
    """Routes keyed by URL path. Values are bytes, dicts (JSON) or (status, bytes)."""

    def __init__(self) -> None:
        self.routes: dict[str, object] = {}
        self.requests: list[str] = []
        handler = self._handler()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def _handler(self):
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # keep test output clean
                pass

            def do_GET(self):
                fake.requests.append(self.path)
                url = urlparse(self.path)
                route = fake.routes.get(url.path)
                if callable(route):
                    route = route({k: v[0] for k, v in parse_qs(url.query).items()})
                status, body = 200, b""
                if route is None:
                    status, body = 404, b"not found"
                elif isinstance(route, tuple):
                    status, body = route
                elif isinstance(route, (dict, list)):
                    body = json.dumps(route).encode()
                else:
                    body = route
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        return Handler

    def add_mod(self, mod_id: int, name: str, files: dict[str, bytes], category: int = PSYCH,
                bad_md5: bool = False) -> None:
        """Register ProfilePage plus download routes for a mod."""
        entries = []
        for i, (fname, content) in enumerate(files.items()):
            file_id = mod_id * 10 + i
            self.routes[f"/dl/{file_id}"] = content
            entries.append({
                "_idRow": file_id,
                "_sFile": fname,
                "_nFilesize": len(content),
                "_sDownloadUrl": f"{self.url}/dl/{file_id}",
                "_sMd5Checksum": "0" * 32 if bad_md5 else hashlib.md5(content).hexdigest(),
                "_sAnalysisResult": "ok",
                "_sDescription": f"archivo {i + 1}",
            })
        self.routes[f"/apiv11/Mod/{mod_id}/ProfilePage"] = {
            "_idRow": mod_id,
            "_sName": name,
            "_aSubmitter": {"_sName": "autor"},
            "_aCategory": {"_idRow": category, "_sName": CATEGORY_NAMES.get(category, "Otra")},
            "_sProfileUrl": f"https://gamebanana.com/mods/{mod_id}",
            "_sText": "<p>Un mod de <b>prueba</b></p>",
            "_nDownloadCount": 5,
            "_nLikeCount": 1,
            "_aFiles": entries,
        }

    @staticmethod
    def _feed(records: list[tuple[int, str, int]], complete: bool = True) -> dict:
        return {
            "_aMetadata": {"_bIsComplete": complete},
            "_aRecords": [
                {
                    "_idRow": mod_id,
                    "_sModelName": "Mod",
                    "_sName": name,
                    "_aSubmitter": {"_sName": "autor"},
                    "_aRootCategory": {"_sName": "Mod Folders"},
                    "_aSubCategory": {"_sName": CATEGORY_NAMES.get(category, "Otra"),
                                      "_sProfileUrl": f"https://gamebanana.com/mods/cats/{category}"},
                    "_sProfileUrl": f"https://gamebanana.com/mods/{mod_id}",
                    "_bHasFiles": True,
                }
                for mod_id, name, category in records
            ],
        }

    def set_search(self, records: list[tuple[int, str, int]], complete: bool = True,
                   legacy: list[tuple[int, str, int]] | None = None,
                   games: list[tuple[int, str, int]] | None = None) -> None:
        """Results for the all-FNF feed and the per-engine index.

        Like the real API, results only carry the category name and URL. The
        index answers the Legacy and Executables categories with ``legacy`` and
        ``games`` (empty by default).
        """
        main = self._feed(records, complete)
        legacy_feed = self._feed(legacy or [])
        self.routes["/apiv11/Game/8694/Subfeed"] = main
        games_feed = self._feed(games or [])

        def index(q: dict) -> dict:
            category = q.get("_aFilters[Generic_Category]")
            return {str(LEGACY): legacy_feed, str(EXE): games_feed}.get(category, main)

        self.routes["/apiv11/Mod/Index"] = index


@pytest.fixture
def fake_gb():
    fake = FakeGameBanana()
    yield fake
    fake.server.shutdown()


@pytest.fixture
def client(fake_gb) -> GameBananaClient:
    return GameBananaClient(base_url=fake_gb.url, timeout=5)


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    """Never read or write the real user config or scan the real home."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.delenv("FNF_MODS_DIR", raising=False)


@pytest.fixture
def mods_dir(tmp_path):
    path = tmp_path / "mods"
    path.mkdir()
    return path
