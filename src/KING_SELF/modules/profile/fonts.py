"""
TREXY SELF - Unicode Font Styles for Profile Name / Clock
Styles 0–15 (focused on digits for time display)
"""

from typing import Dict, List

# Digit maps for each style (primary use: clock HH:MM)
# Letters included where meaningful.

def _dmap(digits: str) -> Dict[str, str]:
    """Build 0-9 mapping from a 10-char string."""
    return {str(i): digits[i] for i in range(10)}


FONT_MAPS: List[Dict[str, str]] = [
    # 0 · معمولی
    {},
    # 1 · حبابی تیره  ➊➋:➌➍
    _dmap("➊➋➌➍➎➏➐➑➒⓪"),  # 0 often ⓪
    # 2 · زیرنویس  ₁₂:₃₄
    _dmap("₀₁₂₃₄₅₆₇₈₉"),
    # 3 · بالانویس  ¹²:³⁴
    _dmap("⁰¹²³⁴⁵⁶⁷⁸⁹"),
    # 4 · تمام‌عرض  １２:３４
    _dmap("０１２３４５６７８９"),
    # 5 · دوخطی  𝟙𝟚:𝟛𝟜
    _dmap("𝟘𝟙𝟚𝟛𝟜𝟝𝟞𝟟𝟠𝟡"),
    # 6 · ضخیم  𝟏𝟐:𝟑𝟒
    _dmap("𝟎𝟏𝟐𝟑𝟒𝟓𝟔𝟕𝟖𝟗"),
    # 7 · سنس ضخیم  𝟭𝟮:𝟯𝟰
    _dmap("𝟬𝟭𝟮𝟯𝟰𝟱𝟲𝟳𝟴𝟵"),
    # 8 · سنس  𝟣𝟤:𝟥𝟦
    _dmap("𝟢𝟣𝟤𝟥𝟦𝟧𝟨𝟩𝟪𝟫"),
    # 9 · تک‌فاصله  𝟷𝟸:𝟹𝟺
    _dmap("𝟶𝟷𝟸𝟹𝟺𝟻𝟼𝟽𝟾𝟿"),
    # 10 · دایره‌ای ضخیم  ❶❷:❸❹
    _dmap("⓿❶❷❸❹❺❻❼❽❾"),
    # 11 · دایره‌ای روشن  ①②:③④
    _dmap("⓪①②③④⑤⑥⑦⑧⑨"),
    # 12 · پرانتزی  ⑴⑵:⑶⑷
    _dmap("⑺⑴⑵⑶⑷⑸⑹⑺⑻⑼"),  # fallback; better map below
    # 13 · نقطه‌دار  ⒈⒉:⒊⒋
    _dmap("⒈⒉⒊⒋⒌⒍⒎⒏⒐⒑"),  # 0 approx
    # 14 · کلیدی  1️⃣2️⃣:3️⃣4️⃣  (keycap needs VS16+combining)
    {},  # special handled in apply_font
    # 15 · مربعی  ⓵⓶:⓷⓸
    _dmap("⓪⓵⓶⓷⓸⓹⓺⓻⓼⓽"),
]

# Fix style 12 properly (parenthesized)
FONT_MAPS[12] = {
    "0": "⑽", "1": "⑴", "2": "⑵", "3": "⑶", "4": "⑷",
    "5": "⑸", "6": "⑹", "7": "⑺", "8": "⑻", "9": "⑼",
}

# Style 13 dotted
FONT_MAPS[13] = {
    "0": "０", "1": "⒈", "2": "⒉", "3": "⒊", "4": "⒋",
    "5": "⒌", "6": "⒍", "7": "⒎", "8": "⒏", "9": "⒐",
}

# Style 1 fix 0
FONT_MAPS[1] = {
    "0": "⓪", "1": "➊", "2": "➋", "3": "➌", "4": "➍",
    "5": "➎", "6": "➏", "7": "➐", "8": "➑", "9": "➒",
}

# Style 10
FONT_MAPS[10] = {
    "0": "⓿", "1": "❶", "2": "❷", "3": "❸", "4": "❹",
    "5": "❺", "6": "❻", "7": "❼", "8": "❽", "9": "❾",
}

# Style 15
FONT_MAPS[15] = {
    "0": "⓪", "1": "⓵", "2": "⓶", "3": "⓷", "4": "⓸",
    "5": "⓹", "6": "⓺", "7": "⓻", "8": "⓼", "9": "⓽",
}

FONT_NAMES = [
    "0 · معمولی",
    "1 · حبابی تیره",
    "2 · زیرنویس",
    "3 · بالانویس",
    "4 · تمام‌عرض",
    "5 · دوخطی",
    "6 · ضخیم",
    "7 · سنس ضخیم",
    "8 · سنس",
    "9 · تک‌فاصله",
    "10 · دایره‌ای ضخیم",
    "11 · دایره‌ای روشن",
    "12 · پرانتزی",
    "13 · نقطه‌دار",
    "14 · کلیدی",
    "15 · مربعی",
]

# Keycap sequence for style 14
_KEYCAP = {
    "0": "0⃣", "1": "1⃣", "2": "2⃣", "3": "3⃣", "4": "4⃣",
    "5": "5⃣", "6": "6⃣", "7": "7⃣", "8": "8⃣", "9": "9⃣",
}


def apply_font(text: str, font_id: int) -> str:
    """Apply selected unicode font to the text (mainly digits for clock)."""
    if font_id <= 0 or font_id >= len(FONT_MAPS):
        return text

    if font_id == 14:
        return "".join(_KEYCAP.get(ch, ch) for ch in text)

    mapping = FONT_MAPS[font_id]
    if not mapping:
        return text

    return "".join(mapping.get(ch, ch) for ch in text)


def list_fonts() -> List[str]:
    return FONT_NAMES


def font_preview(font_id: int, sample: str = "12:34") -> str:
    return apply_font(sample, font_id)
