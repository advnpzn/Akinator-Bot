"""Small UI translation catalog (bot interface; Akinator questions use /language)."""

from __future__ import annotations

UI_LANGUAGES: dict[str, str] = {
    "en": "English",
    "hi": "हिन्दी",
    "es": "Español",
}

_CATALOG: dict[str, dict[str, str]] = {
    "en": {
        "BTN_PLAY": "Play",
        "BTN_LEADERBOARD": "Leaderboard",
        "BTN_ME": "Me",
        "BTN_SHARE": "Share",
        "BTN_SHARE_RESULT": "Share result",
        "BTN_PLAY_OTHER_CHAT": "Play in another chat",
        "BTN_LANGUAGE": "Language",
        "BTN_THEME": "Theme",
        "BTN_CHILD_MODE": "Child mode",
        "BTN_UI_LANG": "UI language",
        "BTN_HISTORY": "History",
        "BTN_PLAY_AGAIN": "Play again",
        "BTN_REPORT_PROBLEM": "Report problem",
        "BTN_YES": "Yes",
        "BTN_NO": "No",
        "BTN_PROBABLY": "Probably",
        "BTN_DONT_KNOW": "I don't know",
        "BTN_PROBABLY_NOT": "Probably not",
        "BTN_BACK": "Back",
        "BTN_CANCEL": "Cancel",
        "BTN_TODAY": "Today",
        "BTN_WEEK": "Week",
        "BTN_ALL": "All time",
        "BTN_CHAT": "This chat",
        "BTN_GLOBAL": "Global",
        "BTN_STREAK": "Streak",
        "START_MSG": (
            "Hello <b>{name}</b>!\n\n"
            "I'm <b>Akinator</b> - think of a real or fictional character and I'll try to "
            "guess who it is.\n\n"
            "- <code>/play</code> - start a game here\n"
            "- Type <code>@{bot}</code> in any chat to play via inline mode\n"
            "- <code>/language</code> | <code>/theme</code> | <code>/childmode</code> | "
            "<code>/me</code> | <code>/leaderboard</code> | <code>/history</code>"
        ),
        "HELP_MSG": (
            "<b>Commands</b>\n"
            "/play - start guessing\n"
            "/me - your stats\n"
            "/history - your recent games\n"
            "/leaderboard - rankings\n"
            "/language - question language\n"
            "/theme - characters, animals, or objects\n"
            "/childmode - hide NSFW content\n"
            "/uilang - bot interface language\n"
            "/report - report a problem\n"
            "/cancel - abandon current game\n"
            "/help - this message\n\n"
            "<b>Inline</b>\n"
            "In any group or chat, type <code>@{bot} play</code> and pick "
            "<b>Play Akinator</b>."
        ),
        "ME_MSG": (
            "<b>Your profile</b>\n\n"
            "<b>Name</b>: <code>{name}</code>\n"
            "<b>Username</b>: <code>{username}</code>\n"
            "<b>ID</b>: <code>{user_id}</code>\n"
            "<b>Question language</b>: <code>{lang}</code>\n"
            "<b>Theme</b>: <code>{theme}</code>\n"
            "<b>Child mode</b>: <code>{child}</code>\n"
            "<b>UI language</b>: <code>{ui_lang}</code>\n\n"
            "<b>Games</b>: <code>{total}</code>\n"
            "Correct: <code>{correct}</code>\n"
            "Wrong: <code>{wrong}</code>\n"
            "Unfinished: <code>{unfinished}</code>\n"
            "Questions answered: <code>{questions}</code>\n"
            "Win rate: <code>{win_rate:.1f}%</code>\n"
            "<b>Streak</b>: <code>{current_streak}</code> days "
            "(best: <code>{longest_streak}</code>)"
        ),
        "LANG_MSG": (
            "Change Akinator <b>question language</b>.\n"
            "<i>This does not change the bot interface language.</i>\n\n"
            "<b>Current:</b> <code>{lang}</code>"
        ),
        "UI_LANG_MSG": (
            "Change the bot <b>interface language</b>.\n"
            "<i>This does not change Akinator question language.</i>\n\n"
            "<b>Current:</b> <code>{lang}</code>"
        ),
        "CHILD_MSG": (
            "<b>Child mode</b> filters NSFW characters when enabled.\n\n"
            "<b>Status:</b> <code>{status}</code>"
        ),
        "THEME_MSG": (
            "Choose what Akinator should guess.\n"
            "Availability depends on your question language.\n\n"
            "<b>Current:</b> <code>{theme}</code>"
        ),
        "LEAD_INTRO": "<b>Leaderboard</b>\nPick a category:",
        "LEAD_HEADER": "<b>{scope}Top {title}</b>\n\n",
        "SCOPE_DAY": "Today's ",
        "SCOPE_WEEK": "This week's ",
        "SCOPE_ALL": "",
        "LEAD_TITLE_correct_guess": "correct guesses",
        "LEAD_TITLE_total_guess": "games played",
        "LEAD_TITLE_wrong_guess": "wrong guesses",
        "LEAD_TITLE_total_questions": "questions answered",
        "LEAD_TITLE_win_rate": "win rate",
        "LEAD_TITLE_current_streak": "streaks",
        "LEAD_EMPTY": "<i>No scores yet - be the first with /play!</i>",
        "LEAD_PAGE": "\n<i>Page {page}</i>",
        "FIRST_QUESTION": "This is the first question - you can't go further back!",
        "GAME_BUSY": "Still thinking... please wait a moment.",
        "GAME_EXPIRED": "This game session expired. Start a new one with /play",
        "NOT_YOUR_GAME": (
            "This isn't your game. Only the person who started it can play. "
            "Start your own with /play or @{bot}"
        ),
        "LOADING": "Loading...",
        "STARTING_GAME": "Starting your game...",
        "WIN_CAPTION": "I think it's <b>{name}</b>!\n<i>{desc}</i>\n\nWas I correct?",
        "CORRECT_CAPTION": "Answer: <b>{name}</b>\n{desc}Result: <b>correct</b>",
        "WRONG_CAPTION": "Guess: <b>{name}</b>\n{desc}Result: <b>incorrect</b>",
        "CANCEL_CAPTION": "Game cancelled. Use /play when you're ready again.",
        "GAME_ENDED": "This game has ended. Use /play to start again.",
        "CHILD_BLOCKED": (
            "This character is hidden by child mode. Start a new game or change /childmode."
        ),
        "SOUNDLIKE": "Akinator has no more guesses. Thanks for playing!",
        "AKI_GUESSED": "Akinator guessed <b>{name}</b>!",
        "GAME_ENDED_THANKS": "The game has ended. Thanks for playing!",
        "IS_IT": "Is it <b>{name}</b>?\n<i>{desc}</i>",
        "QUESTION_HEADER": "<b>Q{step}</b> | {progress:.0f}%",
        "ERR_UPSTREAM_BUSY": "The bot is busy. Please try again shortly.",
        "ERR_BACK": "You are already at the first question.",
        "ERR_INVALID": "Invalid answer. Please use the current buttons.",
        "ERR_BLOCKED": "Akinator is temporarily unavailable. Please try a new game later.",
        "ERR_SOLVER": "The challenge solver failed. Please start a new game.",
        "ERR_EXPIRED": "This game expired or could not be confirmed. Please start a new game.",
        "ERR_GENERIC": "Akinator could not confirm this action. Please start a new game.",
        "HISTORY_TITLE": "<b>Your recent games</b>\n",
        "HISTORY_EMPTY": "<i>No games yet. Start one with /play!</i>",
        "HISTORY_LINE": "{icon} <code>{when}</code> {status} · {questions} questions\n",
        "GAME_STATUS_correct": "✅ correct",
        "GAME_STATUS_wrong": "❌ wrong",
        "GAME_STATUS_cancelled": "🚫 cancelled",
        "GAME_STATUS_expired": "⌛ expired",
        "GAME_STATUS_failed": "⚠️ failed",
        "GAME_STATUS_blocked": "🔒 blocked",
        "GAME_STATUS_soundlike": "🔔 no more guesses",
        "GAME_STATUS_playing": "▶️ playing",
        "REPORT_PROMPT": (
            "Please send a short description of the problem in one message. "
            "Send /report cancel to stop."
        ),
        "REPORT_PRIVATE_ONLY": "Please message me privately to send a report.",
        "REPORT_CANCELLED": "Report cancelled.",
        "REPORT_EMPTY": "Report is empty. Send /report followed by what went wrong.",
        "REPORT_TOO_LONG": "Report is too long. Please keep it under {limit} characters.",
        "REPORT_COOLDOWN": "You're sending reports too quickly. Try again in {seconds}s.",
        "REPORT_SENT": "Thanks! Report #{report_id} was sent to the admin.",
        "BANNED": "You are currently restricted from using this bot.",
        "CHALLENGE_TITLE": (
            "🎯 <b>Challenge from {name}</b>\n\n"
            "Beat their latest game: {record}\n\n"
            "Tap <b>Accept challenge</b> to play!"
        ),
        "CHALLENGE_NO_RECORD": "Play a game and set a score to beat!",
        "CHALLENGE_ACCEPT": "Accept challenge",
        "CHALLENGE_UNKNOWN": "Challenge player not found.",
        "SHARE_RESULT_TITLE": "My Akinator stats",
        "SHARE_RESULT_DESC": "Share your stats and challenge friends",
        "SHARE_RESULT_TEXT": (
            "🎭 <b>Akinator stats</b>\n\n"
            "🎮 Games: <b>{total}</b>\n"
            "✅ Correct: <b>{correct}</b>\n"
            "🏆 Win rate: <b>{win_rate:.1f}%</b>\n"
            "🔥 Streak: <b>{current_streak}</b> days (best {longest_streak})\n\n"
            "Can you beat me? Tap below to play!"
        ),
        "CHALLENGE_BUTTON": "Challenge me",
        "PLAY_BUTTON": "Play",
        "UI_LANG_SET": "Interface language set to <b>{lang}</b>.",
        "UNKNOWN_LANG": "Unknown language",
        "UNKNOWN_THEME": "That theme is not available for your question language.",
        "THEME_SET": "Theme set to <b>{theme}</b>.",
        "CHILD_SET": "Child mode is now <b>{status}</b>.",
        "CHALLENGE_RESULT_TITLE": "🎯 Challenge result",
        "WRAPPED_MSG": (
            "🎁 <b>Your {year} Akinator Wrapped</b>\n\n"
            "<b>{name}</b>, here is your year in guesses:\n\n"
            "🎮 <b>{games}</b> games started\n"
            "✅ <b>{wins}</b> correct · ❌ <b>{losses}</b> wrong\n"
            "🏆 Win rate: <b>{win_rate:.1f}%</b>\n"
            "❓ Questions answered: <b>{questions}</b>\n"
            "📅 Active days: <b>{active_days}</b>\n"
            "🔥 Longest streak: <b>{streak}</b> days\n"
            "🎭 Favorite theme: <b>{theme}</b>\n"
            "🌍 Favorite language: <b>{language}</b>\n"
            "⚡ Fastest win: <b>{fastest}</b>\n\n"
            "See you in {next_year}! 🎉"
        ),
    },
    "hi": {
        "BTN_PLAY": "खेलें",
        "BTN_LEADERBOARD": "लीडरबोर्ड",
        "BTN_ME": "मेरी जानकारी",
        "BTN_SHARE": "शेयर करें",
        "BTN_SHARE_RESULT": "परिणाम शेयर करें",
        "BTN_PLAY_OTHER_CHAT": "दूसरी चैट में खेलें",
        "BTN_LANGUAGE": "भाषा",
        "BTN_THEME": "थीम",
        "BTN_CHILD_MODE": "चाइल्ड मोड",
        "BTN_UI_LANG": "इंटरफ़ेस भाषा",
        "BTN_HISTORY": "इतिहास",
        "BTN_PLAY_AGAIN": "फिर खेलें",
        "BTN_REPORT_PROBLEM": "समस्या बताएं",
        "BTN_YES": "हाँ",
        "BTN_NO": "नहीं",
        "BTN_PROBABLY": "शायद",
        "BTN_DONT_KNOW": "पता नहीं",
        "BTN_PROBABLY_NOT": "शायद नहीं",
        "BTN_BACK": "वापस",
        "BTN_CANCEL": "रद्द करें",
        "BTN_TODAY": "आज",
        "BTN_WEEK": "इस हफ़्ते",
        "BTN_ALL": "अब तक",
        "BTN_CHAT": "यह चैट",
        "BTN_GLOBAL": "ग्लोबल",
        "BTN_STREAK": "स्ट्रीक",
        "START_MSG": (
            "नमस्ते <b>{name}</b>!\n\n"
            "मैं <b>Akinator</b> हूँ - किसी असली या काल्पनिक किरदार के बारे में सोचें, "
            "मैं उसे पहचानने की कोशिश करूँगा।\n\n"
            "- <code>/play</code> - यहाँ खेल शुरू करें\n"
            "- किसी भी चैट में <code>@{bot}</code> टाइप करके इनलाइन मोड में खेलें\n"
            "- <code>/language</code> | <code>/theme</code> | <code>/childmode</code> | "
            "<code>/me</code> | <code>/leaderboard</code> | <code>/history</code>"
        ),
        "HELP_MSG": (
            "<b>कमांड</b>\n"
            "/play - खेल शुरू करें\n"
            "/me - आपकी जानकारी\n"
            "/history - हाल के खेल\n"
            "/leaderboard - रैंकिंग\n"
            "/language - सवालों की भाषा\n"
            "/theme - किरदार, जानवर या चीज़ें\n"
            "/childmode - NSFW सामग्री छिपाएं\n"
            "/uilang - बॉट की इंटरफ़ेस भाषा\n"
            "/report - समस्या बताएं\n"
            "/cancel - चालू खेल छोड़ें\n"
            "/help - यह संदेश\n\n"
            "<b>इनलाइन</b>\n"
            "किसी भी ग्रुप या चैट में <code>@{bot} play</code> टाइप करें और "
            "<b>Play Akinator</b> चुनें।"
        ),
        "ME_MSG": (
            "<b>आपकी प्रोफ़ाइल</b>\n\n"
            "<b>नाम</b>: <code>{name}</code>\n"
            "<b>यूज़रनेम</b>: <code>{username}</code>\n"
            "<b>आईडी</b>: <code>{user_id}</code>\n"
            "<b>सवालों की भाषा</b>: <code>{lang}</code>\n"
            "<b>थीम</b>: <code>{theme}</code>\n"
            "<b>चाइल्ड मोड</b>: <code>{child}</code>\n"
            "<b>इंटरफ़ेस भाषा</b>: <code>{ui_lang}</code>\n\n"
            "<b>खेल</b>: <code>{total}</code>\n"
            "सही: <code>{correct}</code>\n"
            "गलत: <code>{wrong}</code>\n"
            "अधूरे: <code>{unfinished}</code>\n"
            "जवाब दिए: <code>{questions}</code>\n"
            "जीत दर: <code>{win_rate:.1f}%</code>\n"
            "<b>स्ट्रीक</b>: <code>{current_streak}</code> दिन "
            "(सबसे अच्छी: <code>{longest_streak}</code>)"
        ),
        "LANG_MSG": (
            "Akinator के <b>सवालों की भाषा</b> बदलें।\n"
            "<i>इससे बॉट की इंटरफ़ेस भाषा नहीं बदलती।</i>\n\n"
            "<b>अभी:</b> <code>{lang}</code>"
        ),
        "UI_LANG_MSG": (
            "बॉट की <b>इंटरफ़ेस भाषा</b> बदलें।\n"
            "<i>इससे Akinator के सवालों की भाषा नहीं बदलती।</i>\n\n"
            "<b>अभी:</b> <code>{lang}</code>"
        ),
        "CHILD_MSG": (
            "चालू होने पर <b>चाइल्ड मोड</b> NSFW किरदारों को छिपाता है।\n\n"
            "<b>स्थिति:</b> <code>{status}</code>"
        ),
        "THEME_MSG": (
            "चुनें कि Akinator क्या पहचाने।\n"
            "उपलब्धता आपकी सवाल भाषा पर निर्भर करती है।\n\n"
            "<b>अभी:</b> <code>{theme}</code>"
        ),
        "LEAD_INTRO": "<b>लीडरबोर्ड</b>\nश्रेणी चुनें:",
        "LEAD_HEADER": "<b>{scope}टॉप {title}</b>\n\n",
        "SCOPE_DAY": "आज के ",
        "SCOPE_WEEK": "इस हफ़्ते के ",
        "SCOPE_ALL": "",
        "LEAD_TITLE_correct_guess": "सही जवाब",
        "LEAD_TITLE_total_guess": "खेले गए खेल",
        "LEAD_TITLE_wrong_guess": "गलत जवाब",
        "LEAD_TITLE_total_questions": "दिए गए जवाब",
        "LEAD_TITLE_win_rate": "जीत दर",
        "LEAD_TITLE_current_streak": "स्ट्रीक",
        "LEAD_EMPTY": "<i>अभी कोई स्कोर नहीं - /play से पहले खेलें!</i>",
        "LEAD_PAGE": "\n<i>पेज {page}</i>",
        "FIRST_QUESTION": "यह पहला सवाल है - इससे पीछे नहीं जा सकते!",
        "GAME_BUSY": "सोच रहा हूँ... कृपया थोड़ा इंतज़ार करें।",
        "GAME_EXPIRED": "यह खेल समाप्त हो गया। /play से नया शुरू करें",
        "NOT_YOUR_GAME": (
            "यह आपका खेल नहीं है। इसे केवल शुरू करने वाला ही खेल सकता है। /play या @{bot} से अपना खेल शुरू करें"
        ),
        "LOADING": "लोड हो रहा है...",
        "STARTING_GAME": "आपका खेल शुरू हो रहा है...",
        "WIN_CAPTION": "मुझे लगता है यह <b>{name}</b> है!\n<i>{desc}</i>\n\nक्या मैं सही हूँ?",
        "CORRECT_CAPTION": "जवाब: <b>{name}</b>\n{desc}परिणाम: <b>सही</b>",
        "WRONG_CAPTION": "अनुमान: <b>{name}</b>\n{desc}परिणाम: <b>गलत</b>",
        "CANCEL_CAPTION": "खेल रद्द। तैयार हों तो /play से शुरू करें।",
        "GAME_ENDED": "यह खेल समाप्त हो गया। /play से फिर शुरू करें।",
        "CHILD_BLOCKED": ("यह किरदार चाइल्ड मोड में छिपा है। नया खेल शुरू करें या /childmode बदलें।"),
        "SOUNDLIKE": "Akinator के पास और अनुमान नहीं हैं। खेलने के लिए धन्यवाद!",
        "AKI_GUESSED": "Akinator ने <b>{name}</b> का अनुमान लगाया!",
        "GAME_ENDED_THANKS": "खेल समाप्त। खेलने के लिए धन्यवाद!",
        "IS_IT": "क्या यह <b>{name}</b> है?\n<i>{desc}</i>",
        "QUESTION_HEADER": "<b>सवाल {step}</b> | {progress:.0f}%",
        "ERR_UPSTREAM_BUSY": "बॉट व्यस्त है। कृपया थोड़ी देर बाद फिर कोशिश करें।",
        "ERR_BACK": "आप पहले सवाल पर ही हैं।",
        "ERR_INVALID": "गलत जवाब। कृपया वर्तमान बटन इस्तेमाल करें।",
        "ERR_BLOCKED": "Akinator अभी उपलब्ध नहीं है। बाद में नया खेल शुरू करें।",
        "ERR_SOLVER": "चैलेंज सॉल्वर विफल रहा। कृपया नया खेल शुरू करें।",
        "ERR_EXPIRED": "यह खेल समाप्त हो गया या पुष्टि नहीं हो सकी। नया खेल शुरू करें।",
        "ERR_GENERIC": "Akinator इस कार्रवाई की पुष्टि नहीं कर सका। नया खेल शुरू करें।",
        "HISTORY_TITLE": "<b>आपके हाल के खेल</b>\n",
        "HISTORY_EMPTY": "<i>अभी कोई खेल नहीं। /play से शुरू करें!</i>",
        "HISTORY_LINE": "{icon} <code>{when}</code> {status} · {questions} सवाल\n",
        "GAME_STATUS_correct": "✅ सही",
        "GAME_STATUS_wrong": "❌ गलत",
        "GAME_STATUS_cancelled": "🚫 रद्द",
        "GAME_STATUS_expired": "⌛ समाप्त",
        "GAME_STATUS_failed": "⚠️ विफल",
        "GAME_STATUS_blocked": "🔒 छिपा",
        "GAME_STATUS_soundlike": "🔔 अनुमान खत्म",
        "GAME_STATUS_playing": "▶️ चालू",
        "REPORT_PROMPT": ("कृपया समस्या का छोटा विवरण एक संदेश में भेजें। रोकने के लिए /report cancel भेजें।"),
        "REPORT_PRIVATE_ONLY": "रिपोर्ट भेजने के लिए कृपया मुझे निजी संदेश करें।",
        "REPORT_CANCELLED": "रिपोर्ट रद्द।",
        "REPORT_EMPTY": "रिपोर्ट खाली है। /report के बाद समस्या लिखें।",
        "REPORT_TOO_LONG": "रिपोर्ट बहुत लंबी है। {limit} अक्षरों से कम रखें।",
        "REPORT_COOLDOWN": "आप बहुत जल्दी रिपोर्ट भेज रहे हैं। {seconds} सेकंड बाद कोशिश करें।",
        "REPORT_SENT": "धन्यवाद! रिपोर्ट #{report_id} एडमिन को भेज दी गई।",
        "BANNED": "आपको अभी इस बॉट का उपयोग करने से रोका गया है।",
        "CHALLENGE_TITLE": (
            "🎯 <b>{name} की चुनौती</b>\n\n"
            "उनका पिछला खेल हराएं: {record}\n\n"
            "खेलने के लिए <b>चुनौती स्वीकार करें</b> दबाएं!"
        ),
        "CHALLENGE_NO_RECORD": "खेल खेलकर स्कोर बनाएं!",
        "CHALLENGE_ACCEPT": "चुनौती स्वीकार करें",
        "CHALLENGE_UNKNOWN": "चुनौती देने वाला खिलाड़ी नहीं मिला।",
        "SHARE_RESULT_TITLE": "मेरे Akinator आंकड़े",
        "SHARE_RESULT_DESC": "अपने आंकड़े शेयर करें और दोस्तों को चुनौती दें",
        "SHARE_RESULT_TEXT": (
            "🎭 <b>Akinator आंकड़े</b>\n\n"
            "🎮 खेल: <b>{total}</b>\n"
            "✅ सही: <b>{correct}</b>\n"
            "🏆 जीत दर: <b>{win_rate:.1f}%</b>\n"
            "🔥 स्ट्रीक: <b>{current_streak}</b> दिन (सर्वश्रेष्ठ {longest_streak})\n\n"
            "क्या आप मुझे हरा सकते हैं? नीचे दबाकर खेलें!"
        ),
        "CHALLENGE_BUTTON": "चुनौती दें",
        "PLAY_BUTTON": "खेलें",
        "UI_LANG_SET": "इंटरफ़ेस भाषा <b>{lang}</b> पर सेट।",
        "UNKNOWN_LANG": "अज्ञात भाषा",
        "UNKNOWN_THEME": "यह थीम आपकी सवाल भाषा के लिए उपलब्ध नहीं है।",
        "THEME_SET": "थीम <b>{theme}</b> पर सेट।",
        "CHILD_SET": "चाइल्ड मोड अब <b>{status}</b> है।",
        "CHALLENGE_RESULT_TITLE": "🎯 चुनौती परिणाम",
        "WRAPPED_MSG": (
            "🎁 <b>आपका {year} Akinator Wrapped</b>\n\n"
            "<b>{name}</b>, आपके साल का सफ़र:\n\n"
            "🎮 <b>{games}</b> खेल शुरू\n"
            "✅ <b>{wins}</b> सही · ❌ <b>{losses}</b> गलत\n"
            "🏆 जीत दर: <b>{win_rate:.1f}%</b>\n"
            "❓ दिए गए जवाब: <b>{questions}</b>\n"
            "📅 सक्रिय दिन: <b>{active_days}</b>\n"
            "🔥 सबसे लंबी स्ट्रीक: <b>{streak}</b> दिन\n"
            "🎭 पसंदीदा थीम: <b>{theme}</b>\n"
            "🌍 पसंदीदा भाषा: <b>{language}</b>\n"
            "⚡ सबसे तेज़ जीत: <b>{fastest}</b>\n\n"
            "{next_year} में फिर मिलेंगे! 🎉"
        ),
    },
    "es": {
        "BTN_PLAY": "Jugar",
        "BTN_LEADERBOARD": "Clasificación",
        "BTN_ME": "Mi perfil",
        "BTN_SHARE": "Compartir",
        "BTN_SHARE_RESULT": "Compartir resultado",
        "BTN_PLAY_OTHER_CHAT": "Jugar en otro chat",
        "BTN_LANGUAGE": "Idioma",
        "BTN_THEME": "Tema",
        "BTN_CHILD_MODE": "Modo infantil",
        "BTN_UI_LANG": "Idioma de interfaz",
        "BTN_HISTORY": "Historial",
        "BTN_PLAY_AGAIN": "Jugar de nuevo",
        "BTN_REPORT_PROBLEM": "Reportar problema",
        "BTN_YES": "Sí",
        "BTN_NO": "No",
        "BTN_PROBABLY": "Probablemente",
        "BTN_DONT_KNOW": "No sé",
        "BTN_PROBABLY_NOT": "Probablemente no",
        "BTN_BACK": "Atrás",
        "BTN_CANCEL": "Cancelar",
        "BTN_TODAY": "Hoy",
        "BTN_WEEK": "Semana",
        "BTN_ALL": "Histórico",
        "BTN_CHAT": "Este chat",
        "BTN_GLOBAL": "Global",
        "BTN_STREAK": "Racha",
        "START_MSG": (
            "¡Hola <b>{name}</b>!\n\n"
            "Soy <b>Akinator</b> - piensa en un personaje real o ficticio e intentaré "
            "adivinarlo.\n\n"
            "- <code>/play</code> - empezar una partida\n"
            "- Escribe <code>@{bot}</code> en cualquier chat para jugar en línea\n"
            "- <code>/language</code> | <code>/theme</code> | <code>/childmode</code> | "
            "<code>/me</code> | <code>/leaderboard</code> | <code>/history</code>"
        ),
        "HELP_MSG": (
            "<b>Comandos</b>\n"
            "/play - empezar a adivinar\n"
            "/me - tus estadísticas\n"
            "/history - tus partidas recientes\n"
            "/leaderboard - clasificación\n"
            "/language - idioma de preguntas\n"
            "/theme - personajes, animales u objetos\n"
            "/childmode - ocultar contenido NSFW\n"
            "/uilang - idioma de la interfaz\n"
            "/report - reportar un problema\n"
            "/cancel - cancelar partida actual\n"
            "/help - este mensaje\n\n"
            "<b>En línea</b>\n"
            "En cualquier chat, escribe <code>@{bot} play</code> y elige "
            "<b>Play Akinator</b>."
        ),
        "ME_MSG": (
            "<b>Tu perfil</b>\n\n"
            "<b>Nombre</b>: <code>{name}</code>\n"
            "<b>Usuario</b>: <code>{username}</code>\n"
            "<b>ID</b>: <code>{user_id}</code>\n"
            "<b>Idioma de preguntas</b>: <code>{lang}</code>\n"
            "<b>Tema</b>: <code>{theme}</code>\n"
            "<b>Modo infantil</b>: <code>{child}</code>\n"
            "<b>Idioma de interfaz</b>: <code>{ui_lang}</code>\n\n"
            "<b>Partidas</b>: <code>{total}</code>\n"
            "Correctas: <code>{correct}</code>\n"
            "Incorrectas: <code>{wrong}</code>\n"
            "Sin terminar: <code>{unfinished}</code>\n"
            "Preguntas respondidas: <code>{questions}</code>\n"
            "Tasa de acierto: <code>{win_rate:.1f}%</code>\n"
            "<b>Racha</b>: <code>{current_streak}</code> días "
            "(mejor: <code>{longest_streak}</code>)"
        ),
        "LANG_MSG": (
            "Cambiar el <b>idioma de preguntas</b> de Akinator.\n"
            "<i>Esto no cambia el idioma de la interfaz.</i>\n\n"
            "<b>Actual:</b> <code>{lang}</code>"
        ),
        "UI_LANG_MSG": (
            "Cambiar el <b>idioma de la interfaz</b> del bot.\n"
            "<i>Esto no cambia el idioma de las preguntas.</i>\n\n"
            "<b>Actual:</b> <code>{lang}</code>"
        ),
        "CHILD_MSG": (
            "El <b>modo infantil</b> filtra personajes NSFW cuando está activado.\n\n"
            "<b>Estado:</b> <code>{status}</code>"
        ),
        "THEME_MSG": (
            "Elige qué debe adivinar Akinator.\n"
            "La disponibilidad depende del idioma de preguntas.\n\n"
            "<b>Actual:</b> <code>{theme}</code>"
        ),
        "LEAD_INTRO": "<b>Clasificación</b>\nElige una categoría:",
        "LEAD_HEADER": "<b>{scope}Top {title}</b>\n\n",
        "SCOPE_DAY": "Hoy: ",
        "SCOPE_WEEK": "Esta semana: ",
        "SCOPE_ALL": "",
        "LEAD_TITLE_correct_guess": "aciertos",
        "LEAD_TITLE_total_guess": "partidas jugadas",
        "LEAD_TITLE_wrong_guess": "fallos",
        "LEAD_TITLE_total_questions": "preguntas respondidas",
        "LEAD_TITLE_win_rate": "tasa de acierto",
        "LEAD_TITLE_current_streak": "rachas",
        "LEAD_EMPTY": "<i>Aún no hay puntuaciones - ¡juega con /play!</i>",
        "LEAD_PAGE": "\n<i>Página {page}</i>",
        "FIRST_QUESTION": "Esta es la primera pregunta - ¡no puedes volver atrás!",
        "GAME_BUSY": "Pensando... espera un momento.",
        "GAME_EXPIRED": "Esta partida expiró. Empieza otra con /play",
        "NOT_YOUR_GAME": (
            "Esta partida no es tuya. Solo quien la empezó puede jugar. "
            "Empieza la tuya con /play o @{bot}"
        ),
        "LOADING": "Cargando...",
        "STARTING_GAME": "Empezando tu partida...",
        "WIN_CAPTION": "Creo que es <b>{name}</b>!\n<i>{desc}</i>\n\n¿Acerté?",
        "CORRECT_CAPTION": "Respuesta: <b>{name}</b>\n{desc}Resultado: <b>correcto</b>",
        "WRONG_CAPTION": "Suposición: <b>{name}</b>\n{desc}Resultado: <b>incorrecto</b>",
        "CANCEL_CAPTION": "Partida cancelada. Usa /play cuando quieras jugar.",
        "GAME_ENDED": "Esta partida terminó. Usa /play para empezar otra.",
        "CHILD_BLOCKED": (
            "Este personaje está oculto por el modo infantil. Empieza otra partida o "
            "cambia /childmode."
        ),
        "SOUNDLIKE": "Akinator no tiene más suposiciones. ¡Gracias por jugar!",
        "AKI_GUESSED": "¡Akinator adivinó <b>{name}</b>!",
        "GAME_ENDED_THANKS": "La partida terminó. ¡Gracias por jugar!",
        "IS_IT": "¿Es <b>{name}</b>?\n<i>{desc}</i>",
        "QUESTION_HEADER": "<b>P{step}</b> | {progress:.0f}%",
        "ERR_UPSTREAM_BUSY": "El bot está ocupado. Inténtalo de nuevo en un momento.",
        "ERR_BACK": "Ya estás en la primera pregunta.",
        "ERR_INVALID": "Respuesta inválida. Usa los botones actuales.",
        "ERR_BLOCKED": "Akinator no está disponible temporalmente. Prueba más tarde.",
        "ERR_SOLVER": "El solucionador de desafíos falló. Empieza una nueva partida.",
        "ERR_EXPIRED": "Esta partida expiró o no se pudo confirmar. Empieza otra.",
        "ERR_GENERIC": "Akinator no pudo confirmar esta acción. Empieza otra partida.",
        "HISTORY_TITLE": "<b>Tus partidas recientes</b>\n",
        "HISTORY_EMPTY": "<i>Aún no hay partidas. ¡Empieza con /play!</i>",
        "HISTORY_LINE": "{icon} <code>{when}</code> {status} · {questions} preguntas\n",
        "GAME_STATUS_correct": "✅ correcto",
        "GAME_STATUS_wrong": "❌ incorrecto",
        "GAME_STATUS_cancelled": "🚫 cancelada",
        "GAME_STATUS_expired": "⌛ expirada",
        "GAME_STATUS_failed": "⚠️ fallida",
        "GAME_STATUS_blocked": "🔒 bloqueado",
        "GAME_STATUS_soundlike": "🔔 sin más suposiciones",
        "GAME_STATUS_playing": "▶️ jugando",
        "REPORT_PROMPT": (
            "Envía una breve descripción del problema en un mensaje. "
            "Envía /report cancel para detener."
        ),
        "REPORT_PRIVATE_ONLY": "Escríbeme en privado para enviar un reporte.",
        "REPORT_CANCELLED": "Reporte cancelado.",
        "REPORT_EMPTY": "El reporte está vacío. Usa /report seguido del problema.",
        "REPORT_TOO_LONG": "El reporte es demasiado largo. Máximo {limit} caracteres.",
        "REPORT_COOLDOWN": "Envías reportes muy rápido. Espera {seconds}s.",
        "REPORT_SENT": "¡Gracias! El reporte #{report_id} fue enviado al admin.",
        "BANNED": "Actualmente tienes restringido el uso de este bot.",
        "CHALLENGE_TITLE": (
            "🎯 <b>Reto de {name}</b>\n\n"
            "Supera su última partida: {record}\n\n"
            "¡Pulsa <b>Aceptar reto</b> para jugar!"
        ),
        "CHALLENGE_NO_RECORD": "¡Juega una partida para tener una marca que superar!",
        "CHALLENGE_ACCEPT": "Aceptar reto",
        "CHALLENGE_UNKNOWN": "Jugador del reto no encontrado.",
        "SHARE_RESULT_TITLE": "Mis estadísticas de Akinator",
        "SHARE_RESULT_DESC": "Comparte tus estadísticas y reta a tus amigos",
        "SHARE_RESULT_TEXT": (
            "🎭 <b>Estadísticas de Akinator</b>\n\n"
            "🎮 Partidas: <b>{total}</b>\n"
            "✅ Aciertos: <b>{correct}</b>\n"
            "🏆 Tasa de acierto: <b>{win_rate:.1f}%</b>\n"
            "🔥 Racha: <b>{current_streak}</b> días (mejor {longest_streak})\n\n"
            "¿Puedes superarme? ¡Pulsa abajo para jugar!"
        ),
        "CHALLENGE_BUTTON": "Retarme",
        "PLAY_BUTTON": "Jugar",
        "UI_LANG_SET": "Idioma de interfaz cambiado a <b>{lang}</b>.",
        "UNKNOWN_LANG": "Idioma desconocido",
        "UNKNOWN_THEME": "Ese tema no está disponible para tu idioma de preguntas.",
        "THEME_SET": "Tema cambiado a <b>{theme}</b>.",
        "CHILD_SET": "Modo infantil ahora <b>{status}</b>.",
        "CHALLENGE_RESULT_TITLE": "🎯 Resultado del reto",
        "WRAPPED_MSG": (
            "🎁 <b>Tu {year} Akinator Wrapped</b>\n\n"
            "<b>{name}</b>, este fue tu año adivinando:\n\n"
            "🎮 <b>{games}</b> partidas iniciadas\n"
            "✅ <b>{wins}</b> correctas · ❌ <b>{losses}</b> incorrectas\n"
            "🏆 Tasa de acierto: <b>{win_rate:.1f}%</b>\n"
            "❓ Preguntas respondidas: <b>{questions}</b>\n"
            "📅 Días activos: <b>{active_days}</b>\n"
            "🔥 Racha más larga: <b>{streak}</b> días\n"
            "🎭 Tema favorito: <b>{theme}</b>\n"
            "🌍 Idioma favorito: <b>{language}</b>\n"
            "⚡ Victoria más rápida: <b>{fastest}</b>\n\n"
            "¡Nos vemos en {next_year}! 🎉"
        ),
    },
}


def normalize_ui_lang(lang: str | None) -> str:
    return lang if lang in UI_LANGUAGES else "en"


def t(lang: str | None, key: str, **kwargs: object) -> str:
    code = normalize_ui_lang(lang)
    template = _CATALOG.get(code, {}).get(key)
    if template is None:
        template = _CATALOG["en"].get(key, key)
    return template.format(**kwargs) if kwargs else template


def ui_lang_label(lang: str | None) -> str:
    return UI_LANGUAGES.get(normalize_ui_lang(lang), "English")
