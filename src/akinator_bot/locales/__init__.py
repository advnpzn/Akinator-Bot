"""Static bot UI translation catalogs loaded from JSON files."""

from __future__ import annotations

import json
from importlib.resources import files

_LOCALE_CODES = (
    "ar",
    "cn",
    "de",
    "en",
    "es",
    "fr",
    "hi",
    "id",
    "il",
    "it",
    "jp",
    "kr",
    "nl",
    "pl",
    "pt",
    "ru",
    "tr",
)


def _load_catalog() -> dict[str, dict[str, str]]:
    base = files(__package__)
    catalog: dict[str, dict[str, str]] = {}
    for code in _LOCALE_CODES:
        data = json.loads(base.joinpath(f"{code}.json").read_text(encoding="utf-8"))
        catalog[code] = {str(key): str(value) for key, value in data.items()}
    return catalog


CATALOG: dict[str, dict[str, str]] = _load_catalog()
