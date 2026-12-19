"""Minimal client for the public GameBanana API (apiv11)."""

from __future__ import annotations

import html
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from fnf_mod_fetch import __version__
from fnf_mod_fetch.engines import ENGINES, EXECUTABLES, category_id_from_url, engine_for_category

BASE_URL = "https://gamebanana.com"
FNF_GAME_ID = 8694
PER_PAGE = 15
USER_AGENT = f"fnf-mod-fetch/{__version__} (+https://github.com/SrSpooderman/fnf_mod_fetch_cli)"
TIMEOUT = 20


class GameBananaError(Exception):
    """Network failure or unexpected response from GameBanana."""


@dataclass(frozen=True)
class ModSummary:
    id: int
    name: str
    author: str
    category: str
    url: str
    has_files: bool = True
    category_id: int | None = None

    @property
    def engine(self) -> str | None:
        """Engine key, ``"exe"`` for full games, or None if unknown."""
        return engine_for_category(self.category_id, self.category)

    @property
    def is_executable(self) -> bool:
        return self.engine == EXECUTABLES


@dataclass(frozen=True)
class ModFile:
    id: int
    name: str
    size: int
    url: str
    md5: str | None
    analysis: str
    description: str = ""

    @property
    def is_zip(self) -> bool:
        return self.name.lower().endswith(".zip")


@dataclass(frozen=True)
class ModDetails:
    id: int
    name: str
    author: str
    category: str
    url: str
    description: str
    downloads: int
    likes: int
    files: list[ModFile] = field(default_factory=list)
    category_id: int | None = None

    @property
    def engine(self) -> str | None:
        """Engine key, ``"exe"`` for full games, or None if unknown."""
        return engine_for_category(self.category_id, self.category)

    @property
    def is_executable(self) -> bool:
        return self.engine == EXECUTABLES


def _html_to_text(markup: str, limit: int = 1500) -> str:
    """Turn the HTML body of a mod page into short plain text."""
    text = re.sub(r"<\s*(br|/p|/li|/h\d)\s*/?>", "\n", markup or "", flags=re.I)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    return text if len(text) <= limit else text[:limit].rstrip() + "…"


class GameBananaClient:
    def __init__(self, base_url: str = BASE_URL, timeout: float = TIMEOUT) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        url = self.base_url + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = response.read()
        except urllib.error.HTTPError as exc:
            raise GameBananaError(f"GameBanana respondió {exc.code} en {path}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise GameBananaError(f"No se pudo conectar con GameBanana: {exc}") from exc
        try:
            data = json.loads(body)
        except ValueError as exc:
            raise GameBananaError("GameBanana devolvió una respuesta que no es JSON") from exc
        if isinstance(data, dict) and data.get("_sErrorCode"):
            raise GameBananaError(data.get("_sErrorMessage") or data["_sErrorCode"])
        return data

    def search(self, query: str = "", page: int = 1, engine: str | None = None) -> tuple[list[ModSummary], bool]:
        """Search FNF mods. Returns the results and whether more pages exist.

        With ``engine`` only mods of that engine's GameBanana category are
        returned; without it, all FNF mods (including legacy ones). An empty
        query lists the most recent mods.
        """
        query = query.strip()
        if engine is not None:
            if engine not in ENGINES:
                raise GameBananaError(f"Motor desconocido: {engine}")
            params: dict[str, Any] = {
                "_nPerpage": PER_PAGE, "_nPage": page, "_sSort": "Generic_Newest",
                "_aFilters[Generic_Category]": ENGINES[engine].category_id,
            }
            if query:
                params["_aFilters[Generic_Name]"] = f"contains,{query}"
            data = self._get_json("/apiv11/Mod/Index", params)
        else:
            params = {"_nPage": page, "_csvModelInclusions": "Mod"}
            if query:
                params["_sName"] = query
            data = self._get_json(f"/apiv11/Game/{FNF_GAME_ID}/Subfeed", params)
        mods = [self._summary(r) for r in data.get("_aRecords") or [] if r.get("_sModelName", "Mod") == "Mod"]
        more = not (data.get("_aMetadata") or {}).get("_bIsComplete", True)
        return mods, more

    @staticmethod
    def _summary(r: dict) -> ModSummary:
        # The deepest category identifies the engine; fall back to the root.
        category = r.get("_aSubCategory") or r.get("_aRootCategory") or {}
        return ModSummary(
            id=int(r["_idRow"]),
            name=r.get("_sName", "?"),
            author=(r.get("_aSubmitter") or {}).get("_sName", "?"),
            category=category.get("_sName", ""),
            url=r.get("_sProfileUrl", f"{BASE_URL}/mods/{r['_idRow']}"),
            has_files=bool(r.get("_bHasFiles", True)),
            category_id=category.get("_idRow") or category_id_from_url(category.get("_sProfileUrl")),
        )

    def details(self, mod_id: int) -> ModDetails:
        d = self._get_json(f"/apiv11/Mod/{int(mod_id)}/ProfilePage")
        files = [
            ModFile(
                id=int(f["_idRow"]),
                name=f.get("_sFile", "archivo"),
                size=int(f.get("_nFilesize") or 0),
                url=f["_sDownloadUrl"],
                md5=f.get("_sMd5Checksum") or None,
                analysis=f.get("_sAnalysisResult") or "?",
                description=f.get("_sDescription") or "",
            )
            for f in d.get("_aFiles") or []
            if f.get("_sDownloadUrl")
        ]
        return ModDetails(
            id=int(d["_idRow"]),
            name=d.get("_sName", "?"),
            author=(d.get("_aSubmitter") or {}).get("_sName", "?"),
            category=(d.get("_aCategory") or {}).get("_sName", ""),
            url=d.get("_sProfileUrl", f"{BASE_URL}/mods/{mod_id}"),
            description=_html_to_text(d.get("_sText", "")),
            downloads=int(d.get("_nDownloadCount") or 0),
            likes=int(d.get("_nLikeCount") or 0),
            files=files,
            category_id=(d.get("_aCategory") or {}).get("_idRow"),
        )
