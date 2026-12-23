"""Inline keyboards."""

from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from akinator_bot.i18n import t
from akinator_bot.strings import AKI_LANG_CODE


def back_row(lang: str = "en") -> list[InlineKeyboardButton]:
    return [InlineKeyboardButton(f"‹ {t(lang, 'BTN_BACK')}", callback_data="menu:home")]


def back_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([back_row(lang)])


def start_keyboard(bot_username: str, lang: str = "en") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(t(lang, "BTN_PLAY"), callback_data="menu:play"),
                InlineKeyboardButton(t(lang, "BTN_LEADERBOARD"), callback_data="menu:lead"),
            ],
            [
                InlineKeyboardButton(t(lang, "BTN_ME"), callback_data="menu:me"),
                InlineKeyboardButton(t(lang, "BTN_HISTORY"), callback_data="menu:history"),
            ],
            [
                InlineKeyboardButton(
                    t(lang, "BTN_PLAY_OTHER_CHAT"),
                    switch_inline_query="play",
                ),
            ],
            [
                InlineKeyboardButton(t(lang, "BTN_LANGUAGE"), callback_data="menu:lang"),
                InlineKeyboardButton(t(lang, "BTN_THEME"), callback_data="menu:theme"),
            ],
            [
                InlineKeyboardButton(t(lang, "BTN_CHILD_MODE"), callback_data="menu:child"),
            ],
        ]
    )


def theme_keyboard(available: list[str], current: str, lang: str = "en") -> InlineKeyboardMarkup:
    from akinator_bot.themes import THEME_LABELS

    row: list[InlineKeyboardButton] = []
    for code in available:
        label = THEME_LABELS.get(code, code)
        if code == current:
            label = f"* {label}"
        row.append(InlineKeyboardButton(label, callback_data=f"theme:{code}"))
    return InlineKeyboardMarkup([row, back_row(lang)] if row else [back_row(lang)])


def language_keyboard(current: str, lang: str = "en") -> InlineKeyboardMarkup:
    codes = list(AKI_LANG_CODE.keys())
    rows: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for code in codes:
        label = AKI_LANG_CODE[code]
        if code == current:
            label = f"* {label}"
        row.append(InlineKeyboardButton(label, callback_data=f"lang:{code}"))
        if len(row) == 4:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append(back_row(lang))
    return InlineKeyboardMarkup(rows)


def childmode_keyboard(enabled: bool, lang: str = "en") -> InlineKeyboardMarkup:
    enable = "Enable" if lang == "en" else t(lang, "BTN_YES")
    disable = "Disable" if lang == "en" else t(lang, "BTN_NO")
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    f"[on] {enable}" if enabled else enable,
                    callback_data="child:1",
                ),
                InlineKeyboardButton(
                    f"[on] {disable}" if not enabled else disable,
                    callback_data="child:0",
                ),
            ],
            back_row(lang),
        ]
    )


def play_keyboard(session_id: str, revision: int = 0, lang: str = "en") -> InlineKeyboardMarkup:
    s = session_id
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(t(lang, "BTN_YES"), callback_data=f"a:{s}:{revision}:0"),
                InlineKeyboardButton(t(lang, "BTN_NO"), callback_data=f"a:{s}:{revision}:1"),
                InlineKeyboardButton(t(lang, "BTN_PROBABLY"), callback_data=f"a:{s}:{revision}:3"),
            ],
            [
                InlineKeyboardButton(t(lang, "BTN_DONT_KNOW"), callback_data=f"a:{s}:{revision}:2"),
                InlineKeyboardButton(
                    t(lang, "BTN_PROBABLY_NOT"), callback_data=f"a:{s}:{revision}:4"
                ),
            ],
            [
                InlineKeyboardButton(t(lang, "BTN_BACK"), callback_data=f"a:{s}:{revision}:b"),
                InlineKeyboardButton(t(lang, "BTN_CANCEL"), callback_data=f"x:{s}"),
            ],
        ]
    )


def win_keyboard(session_id: str, revision: int = 0, lang: str = "en") -> InlineKeyboardMarkup:
    s = session_id
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(t(lang, "BTN_YES"), callback_data=f"w:{s}:{revision}:y"),
                InlineKeyboardButton(t(lang, "BTN_NO"), callback_data=f"w:{s}:{revision}:n"),
            ]
        ]
    )


LEAD_CATEGORIES = (
    "correct_guess",
    "win_rate",
    "total_guess",
    "total_questions",
    "wrong_guess",
    "current_streak",
)


def leaderboard_keyboard(
    active: str | None = None,
    *,
    period: str = "all",
    scope: str = "g",
    is_group: bool = False,
    lang: str = "en",
) -> InlineKeyboardMarkup:
    category = active if active in LEAD_CATEGORIES else "correct_guess"

    def label(key: str, text: str) -> str:
        return f"[{text}]" if active == key else text

    rows: list[list[InlineKeyboardButton]] = []
    rows.append(
        [
            InlineKeyboardButton(
                ("[" + t(lang, "BTN_TODAY") + "]") if period == "day" else t(lang, "BTN_TODAY"),
                callback_data=f"lead:day:{scope}:{category}:0",
            ),
            InlineKeyboardButton(
                ("[" + t(lang, "BTN_WEEK") + "]") if period == "week" else t(lang, "BTN_WEEK"),
                callback_data=f"lead:week:{scope}:{category}:0",
            ),
            InlineKeyboardButton(
                ("[" + t(lang, "BTN_ALL") + "]") if period == "all" else t(lang, "BTN_ALL"),
                callback_data=f"lead:all:{scope}:{category}:0",
            ),
        ]
    )
    if is_group:
        rows.append(
            [
                InlineKeyboardButton(
                    ("[" + t(lang, "BTN_CHAT") + "]") if scope == "c" else t(lang, "BTN_CHAT"),
                    callback_data=f"lead:{period}:c:{category}:0",
                ),
                InlineKeyboardButton(
                    ("[" + t(lang, "BTN_GLOBAL") + "]") if scope == "g" else t(lang, "BTN_GLOBAL"),
                    callback_data=f"lead:{period}:g:{category}:0",
                ),
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(
                label("correct_guess", t(lang, "LEAD_TITLE_correct_guess")),
                callback_data=f"lead:{period}:{scope}:correct_guess:0",
            ),
            InlineKeyboardButton(
                label("win_rate", t(lang, "LEAD_TITLE_win_rate")),
                callback_data=f"lead:{period}:{scope}:win_rate:0",
            ),
        ]
    )
    rows.append(
        [
            InlineKeyboardButton(
                label("total_guess", t(lang, "LEAD_TITLE_total_guess")),
                callback_data=f"lead:{period}:{scope}:total_guess:0",
            ),
            InlineKeyboardButton(
                label("total_questions", t(lang, "LEAD_TITLE_total_questions")),
                callback_data=f"lead:{period}:{scope}:total_questions:0",
            ),
        ]
    )
    rows.append(
        [
            InlineKeyboardButton(
                label("wrong_guess", t(lang, "LEAD_TITLE_wrong_guess")),
                callback_data=f"lead:{period}:{scope}:wrong_guess:0",
            ),
            InlineKeyboardButton(
                label("current_streak", t(lang, "LEAD_TITLE_current_streak")),
                callback_data=f"lead:{period}:{scope}:current_streak:0",
            ),
        ]
    )
    rows.append(back_row(lang))
    return InlineKeyboardMarkup(rows)


def leaderboard_page_keyboard(
    category: str,
    page: int,
    has_more: bool,
    *,
    period: str = "all",
    scope: str = "g",
    is_group: bool = False,
    lang: str = "en",
) -> InlineKeyboardMarkup:
    base = leaderboard_keyboard(
        active=category,
        period=period,
        scope=scope,
        is_group=is_group,
        lang=lang,
    )
    nav: list[InlineKeyboardButton] = []
    if page > 0:
        nav.append(
            InlineKeyboardButton(
                "Prev", callback_data=f"lead:{period}:{scope}:{category}:{page - 1}"
            )
        )
    if has_more:
        nav.append(
            InlineKeyboardButton(
                "Next", callback_data=f"lead:{period}:{scope}:{category}:{page + 1}"
            )
        )
    rows = list(base.inline_keyboard)
    if nav:
        rows.insert(-1, nav)
    return InlineKeyboardMarkup(rows)


def running_game_keyboard(session_id: str, lang: str = "en") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(t(lang, "BTN_CONTINUE"), callback_data=f"g:c:{session_id}"),
                InlineKeyboardButton(t(lang, "BTN_CANCEL"), callback_data=f"g:x:{session_id}"),
            ]
        ]
    )


def inline_start_keyboard(session_id: str, owner_id: int) -> InlineKeyboardMarkup:
    """Start button encodes the owner so others cannot hijack a pending game.

    callback_data budget is 64 bytes; sid is 8 hex chars, owner fits easily.
    """
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "Start game",
                    callback_data=f"is:{session_id}:{owner_id}",
                )
            ]
        ]
    )


def play_again_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(t(lang, "BTN_PLAY_AGAIN"), callback_data="menu:play"),
                InlineKeyboardButton(t(lang, "BTN_SHARE"), switch_inline_query="play"),
                InlineKeyboardButton(t(lang, "BTN_HISTORY"), callback_data="menu:history"),
            ]
        ]
    )


def result_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(t(lang, "BTN_PLAY_AGAIN"), callback_data="menu:play"),
                InlineKeyboardButton(t(lang, "BTN_SHARE_RESULT"), switch_inline_query="result"),
            ],
            [
                InlineKeyboardButton(t(lang, "BTN_HISTORY"), callback_data="menu:history"),
                InlineKeyboardButton(t(lang, "BTN_SHARE"), switch_inline_query="play"),
            ],
        ]
    )


def error_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(t(lang, "BTN_PLAY_AGAIN"), callback_data="menu:play"),
                InlineKeyboardButton(t(lang, "BTN_SHARE"), switch_inline_query="play"),
                InlineKeyboardButton(t(lang, "BTN_HISTORY"), callback_data="menu:history"),
            ],
            [InlineKeyboardButton(t(lang, "BTN_REPORT_PROBLEM"), callback_data="report:new")],
        ]
    )


def challenge_keyboard(code: str, lang: str = "en") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    t(lang, "CHALLENGE_ACCEPT"),
                    callback_data=f"chp:{code}",
                )
            ]
        ]
    )
