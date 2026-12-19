"""FNF engines and how GameBanana categories map to them."""

from __future__ import annotations

import re
from dataclasses import dataclass

EXECUTABLES_CATEGORY_ID = 3827
EXECUTABLES = "exe"
LEGACY_CATEGORY_ID = 43772
LEGACY = "legacy"


@dataclass(frozen=True)
class Engine:
    key: str
    label: str
    tag: str
    category_id: int
    # Lowercase executable names (without extension) that identify a game
    # folder of this engine during detection.
    executables: tuple[str, ...]
    # Lowercase words that identify this engine in the name of a Legacy mod.
    legacy_keywords: tuple[str, ...] = ()


ENGINES: dict[str, Engine] = {
    e.key: e
    for e in (
        Engine("psych", "Psych Engine / Psych Online", "Psych", 28367,
               ("psychengine", "psychonline", "psych engine", "psych online"), ("psych",)),
        Engine("vslice", "V-Slice (FNF oficial)", "V-Slice", 29202,
               ("funkin", "friday night funkin'", "friday night funkin"), ("v-slice", "vslice", "v slice")),
        Engine("codename", "Codename Engine", "Codename", 34764,
               ("codenameengine", "codename engine", "codename"), ("codename",)),
    )
}
DEFAULT_ENGINE = "psych"

# Every category below each engine root, as of 2026-12. New subcategories
# are still recognised by the name suffix fallback in engine_for_category.
_CATEGORY_IDS: dict[str, set[int]] = {
    "psych": {28367, 38077, 43804, 43782, 43789, 43783, 43784, 43786, 43785, 43788, 43787, 43807},
    "vslice": {29202, 43803, 43774, 43780, 43775, 43776, 43778, 43777, 43779, 43808},
    "codename": {34764, 43793, 43796, 43795, 43797, 43791, 43794, 43792, 43806},
}
# Legacy root and its subcategories (songs, weeks, skins…), as of 2026-12.
_LEGACY_IDS = {
    43772, 3819, 3830, 3831, 3832, 3834, 3835, 3842, 3889, 3821, 3836, 3837, 3838, 3839, 3840,
    3843, 3890, 3825, 3826, 3833, 7863, 7865, 34516, 7866, 7870, 7869, 34471, 7862, 7871, 7868,
    7872, 7867, 7864, 5064, 7874, 1931,
}
_SUFFIXES = {"(psych)": "psych", "(base)": "vslice", "(codename)": "codename"}
_NAMES = {
    "psych mod folders": "psych",
    "psych online skins": "psych",
    "base game mod folders": "vslice",
    "codename mod folders": "codename",
    "executables": EXECUTABLES,
    "_(don't upload) legacy categories (don't upload)_": LEGACY,
}


def engine_for_category(category_id: int | None, name: str | None = None) -> str | None:
    """Return the engine key of a category, ``"exe"``, ``"legacy"`` or None.

    Why it exists: search results only carry the deepest category of a mod
    (for example "Psych Online Skins"), not the engine. Known IDs are checked
    first; for categories added after this table was written, the name and
    its "(Psych)"/"(Base)"/"(Codename)" suffix are used. ``"legacy"`` marks
    mods uploaded before GameBanana split engines; None means unknown.
    """
    if category_id == EXECUTABLES_CATEGORY_ID:
        return EXECUTABLES
    if category_id in _LEGACY_IDS:
        return LEGACY
    for key, ids in _CATEGORY_IDS.items():
        if category_id in ids:
            return key
    lowered = (name or "").strip().lower()
    if lowered in _NAMES:
        return _NAMES[lowered]
    for suffix, key in _SUFFIXES.items():
        if lowered.endswith(suffix):
            return key
    return None


def category_id_from_url(url: str | None) -> int | None:
    match = re.search(r"/cats/(\d+)", url or "")
    return int(match.group(1)) if match else None


def tag(engine: str | None) -> str | None:
    if engine == EXECUTABLES:
        return "EXE"
    if engine == LEGACY:
        return "Legacy"
    return ENGINES[engine].tag if engine in ENGINES else None


def mentions_engine(name: str, engine: str) -> bool:
    """Whether a mod name contains one of the engine's Legacy keywords."""
    lowered = name.lower()
    return any(word in lowered for word in ENGINES[engine].legacy_keywords)


def label(engine: str) -> str:
    return ENGINES[engine].label if engine in ENGINES else engine
