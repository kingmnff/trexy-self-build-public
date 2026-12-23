"""
TREXY SELF - Text spam panel (اسپم متن به تعداد دلخواه)
"""

import time

from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from core.ui import InlineKeyboardButton

from database.db import db
from core.callback_utils import edit_callback_message
from core.pending import set_pending, clear_pending, touch_pending

_spam_draft = {}
_SPAM_TIMEOUT = 3600


def has_spam_draft(user_id: int) -> bool:
    d = _spam_draft.get(user_id)
    if not d:
        return False
    if time.time() - d.get("_ts", 0) > _SPAM_TIMEOUT:
        _spam_draft.pop(user_id, None)
        clear_pending(user_id)
        return False
    return True


def _set_draft(user_id: int, field: str):
    _spam_draft[user_id] = {"field": field, "_ts": time.time()}
    set_pending(
        user_id, "spam", {"field": field},
        on_clear=lambda: _spam_draft.pop(user_id, None),
    )


async def show_spam_panel(callback: CallbackQuery):
    user_id = await db.resolve_owner_id(callback.from_user.id)
    session = await db.get_user_session(user_id)
    if not session:
        await callback.answer("اکانت متصل نیست", show_alert=True)
        return
    st = await db.get_session_settings(session["id"])
    text = (st.get("spam_text") or "").strip() or "تنظیم نشده"
    count = int(st.get("spam_count") or 5)
    lines = [
        "<b>📨 اسپم متن</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        f"متن: <b>{text}</b>",
        f"تعداد: <b>{count}</b>",
        "",
        "برای ارسال: در هر چتی بنویس <code>.اسپم</code>",
        "همچنین می‌توانی مستقیم بنویسی <code>.اسپم متن | 10</code>",
    ]
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✏️ تنظیم متن", callback_data="spam:set_text"),
    )
    builder.row(
        InlineKeyboardButton(text="➖ ۵", callback_data="spam:count:-5", style="danger"),
        InlineKeyboardButton(text=f"🔢 {count}", callback_data="spam:count:noop"),
        InlineKeyboardButton(text="➕ ۵", callback_data="spam:count:+5", style="success"),
    )
    builder.row(InlineKeyboardButton(text="🔙 بازگشت به امکانات", callback_data="panel:features"))
    await edit_callback_message(callback, "\n".join(lines), reply_markup=builder.as_markup())
    await callback.answer()


async def handle_spam_panel(callback: CallbackQuery):
    data = callback.data or ""
    user_id = await db.resolve_owner_id(callback.from_user.id)
    session = await db.get_user_session(user_id)
    if not session:
        await callback.answer("اکانت متصل نیست", show_alert=True)
        return

    if data == "panel:spam":
        await show_spam_panel(callback)
        return

    if data == "spam:set_text":
        _set_draft(callback.from_user.id, "text")
        await callback.message.answer(
            "<b>✏️ متن اسپم را بفرست</b>\n"
            "بعد از ذخیره، در هر چتی با <code>.اسپم</code> همان متن به تعداد تنظیم‌شده فرستاده می‌شود."
        )
        await callback.answer()
        return

    if data.startswith("spam:count:"):
        action = data.rsplit(":", 1)[-1]
        if action == "noop":
            await callback.answer()
            return
        st = await db.get_session_settings(session["id"])
        cur = int(st.get("spam_count") or 5)
        if action == "+5":
            cur = min(100, cur + 5)
        elif action == "-5":
            cur = max(1, cur - 5)
        await db.update_session_settings(session["id"], spam_count=cur)
        await callback.answer(f"تعداد: {cur}")
        await show_spam_panel(callback)
        return

    await callback.answer()


async def handle_spam_text(message: Message) -> bool:
    tg_id = message.from_user.id if message.from_user else 0
    if not has_spam_draft(tg_id):
        return False
    draft = _spam_draft.get(tg_id) or {}
    text = (message.text or "").strip()
    if text.lower() in ("/cancel", "cancel", "لغو", "/لغو"):
        _spam_draft.pop(tg_id, None)
        clear_pending(tg_id)
        await message.answer("لغو شد.")
        return True
    touch_pending(tg_id)
    user_id = await db.resolve_owner_id(tg_id)
    session = await db.get_user_session(user_id)
    _spam_draft.pop(tg_id, None)
    clear_pending(tg_id)
    if not session:
        await message.answer("اکانت متصل نیست.")
        return True
    if not text:
        await message.answer("متن خالی است.")
        return True
    await db.update_session_settings(session["id"], spam_text=text[:1000])
    await message.answer(
        f"✅ متن اسپم ذخیره شد:\n{text[:1000]}\n\n"
        "برای ارسال در هر چتی بنویس: <code>.اسپم</code>"
    )
    return True
