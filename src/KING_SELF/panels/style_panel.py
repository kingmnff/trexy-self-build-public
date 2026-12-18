"""
TREXY SELF - Auto message style panel
Outgoing plain messages are edited into selected styles.
"""

from aiogram.types import CallbackQuery
from core.ui import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

from database.db import db
from core.callback_utils import edit_callback_message

STYLE_KEYS = [
    ("msg_style_bold", "بولد", "bold"),
    ("msg_style_italic", "ایتالیک", "italic"),
    ("msg_style_underline", "زیرخط", "underline"),
    ("msg_style_strike", "خط‌خورده", "strike"),
    ("msg_style_spoiler", "اسپویلر", "spoiler"),
    ("msg_style_quote", "نقل‌قول", "quote"),
]


def _status_line(st: dict) -> str:
    lines = []
    any_on = False
    for key, title, _ in STYLE_KEYS:
        on = bool(st.get(key))
        any_on = any_on or on
        lines.append(f"• پیام {title}: {'روشن' if on else 'خاموش'}")
    head = "هیچکدام" if not any_on else "فعال"
    return f"• استایل فعال: {head}\n" + "\n".join(lines)


async def show_style_panel(callback: CallbackQuery):
    user_id = await db.resolve_owner_id(callback.from_user.id)
    session = await db.get_user_session(user_id)
    if not session:
        await callback.answer("ابتدا اکانت وصل کنید", show_alert=True)
        return
    st = await db.get_session_settings(session["id"])
    text = (
        "<b># استایل خودکار پیام‌ها</b>\n\n"
        f"{_status_line(st)}\n\n"
        "💡 هر استایل را روشن کن تا پیام‌های خروجی خودکار با همان قالب ارسال شوند.\n"
        "می‌توانی چند استایل را هم‌زمان فعال کنی."
    )
    builder = InlineKeyboardBuilder()
    # 2-column toggles matching screenshot order
    row = []
    for key, title, short in STYLE_KEYS:
        on = bool(st.get(key))
        label = f"{'روشن' if on else 'خاموش'} | {title}"
        row.append(InlineKeyboardButton(text=label, callback_data=f"style:toggle:{short}"))
        if len(row) == 2:
            builder.row(*row)
            row = []
    if row:
        builder.row(*row)
    builder.row(
        InlineKeyboardButton(text="فعال‌کردن همه", callback_data="style:all_on"),
        InlineKeyboardButton(text="خاموش‌کردن همه", callback_data="style:all_off"),
    )
    builder.row(InlineKeyboardButton(text="راهنمای این بخش", callback_data="style:help"))
    builder.row(InlineKeyboardButton(text="بازگشت به پیام‌ها", callback_data="panel:features"))
    await edit_callback_message(callback, text, reply_markup=builder.as_markup())
    await callback.answer()


SHORT_TO_KEY = {
    "bold": "msg_style_bold",
    "italic": "msg_style_italic",
    "underline": "msg_style_underline",
    "strike": "msg_style_strike",
    "spoiler": "msg_style_spoiler",
    "quote": "msg_style_quote",
}


async def handle_style(callback: CallbackQuery):
    data = callback.data or ""
    user_id = await db.resolve_owner_id(callback.from_user.id)
    session = await db.get_user_session(user_id)
    if not session:
        await callback.answer("اکانت متصل نیست", show_alert=True)
        return
    sid = session["id"]

    if data in ("panel:style", "style:main"):
        await show_style_panel(callback)
        return

    if data == "style:help":
        await callback.answer(
            "پیام عادی بفرست؛ اگر استایلی روشن باشد سلف همان پیام را ادیت می‌کند.",
            show_alert=True,
        )
        return

    if data == "style:all_on":
        kwargs = {k: 1 for k, _, _ in STYLE_KEYS}
        await db.update_session_settings(sid, **kwargs)
        await callback.answer("همه روشن شد")
        await show_style_panel(callback)
        return

    if data == "style:all_off":
        kwargs = {k: 0 for k, _, _ in STYLE_KEYS}
        await db.update_session_settings(sid, **kwargs)
        await callback.answer("همه خاموش شد")
        await show_style_panel(callback)
        return

    if data.startswith("style:toggle:"):
        short = data.split(":")[-1]
        key = SHORT_TO_KEY.get(short)
        if not key:
            await callback.answer()
            return
        st = await db.get_session_settings(sid)
        new_val = 0 if st.get(key) else 1
        await db.update_session_settings(sid, **{key: new_val})
        await callback.answer("روشن" if new_val else "خاموش")
        await show_style_panel(callback)
        return

    await callback.answer()
