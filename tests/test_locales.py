import re

import pytest

from akinator_bot.i18n import CATALOG, UI_LANGUAGES, t
from akinator_bot.strings import AKI_LANG_CODE

PLACEHOLDER = re.compile(r"\{[^{}]+\}")


def test_every_akinator_language_has_complete_static_catalog():
    en = CATALOG["en"]
    for code in AKI_LANG_CODE:
        assert code in CATALOG, f"missing locale {code}"
        assert code in UI_LANGUAGES
        catalog = CATALOG[code]
        assert set(catalog) == set(en), f"key mismatch for {code}"
        for key, value in catalog.items():
            assert sorted(PLACEHOLDER.findall(value)) == sorted(PLACEHOLDER.findall(en[key])), (
                f"placeholder mismatch {code}.{key}"
            )


@pytest.mark.parametrize("code", ["fr", "de", "es", "jp", "ru", "ar", "hi"])
def test_static_catalogs_translate_core_ui(code):
    assert t(code, "BTN_PLAY") != "Play"
    assert t(
        code,
        "ME_MSG",
        name="A",
        username="u",
        user_id=1,
        lang="x",
        theme="y",
        child="on",
        total=1,
        correct=1,
        wrong=0,
        unfinished=0,
        questions=2,
        win_rate=50.0,
        current_streak=1,
        longest_streak=2,
    )
