"""Bot UI localization backed by static key/value catalogs in locales/."""

from __future__ import annotations

from akinator_bot.locales import CATALOG

_CATALOG: dict[str, dict[str, str]] = CATALOG

UI_LANGUAGES: dict[str, str] = {
    "ar": "العربية",
    "cn": "中文",
    "de": "Deutsch",
    "en": "English",
    "es": "Español",
    "fr": "Français",
    "hi": "हिन्दी",
    "id": "Bahasa Indonesia",
    "il": "עברית",
    "it": "Italiano",
    "jp": "日本語",
    "kr": "한국어",
    "nl": "Nederlands",
    "pl": "Polski",
    "pt": "Português",
    "ru": "Русский",
    "tr": "Türkçe",
}


def normalize_ui_lang(lang: str | None) -> str:
    return lang if lang in _CATALOG else "en"


def t(code: str | None, key: str, **kwargs: object) -> str:
    normalized = normalize_ui_lang(code)
    template = _CATALOG.get(normalized, {}).get(key)
    if template is None:
        template = _CATALOG["en"].get(key, key)
    return template.format(**kwargs) if kwargs else template


def ui_lang_label(lang: str | None) -> str:
    return UI_LANGUAGES.get(normalize_ui_lang(lang), "English")
