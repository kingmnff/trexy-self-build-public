"""
TREXY SELF - Channel Auto-Comment Panel (کامنت‌گذار کانال)
"""

import time

from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from core.ui import InlineKeyboardButton

from database.db import db
from core.callback_utils import edit_callback_message
from core.pending import set_pending, clear_pending, touch_pending

_comment_draft = {}
_COMMENT_TIMEOUT = 3600


def has_comment_draft(user_id: int) -> bool:
    d = _comment_draft.get(user_id)
    if not d:
        return False
    if time.time() - d.get("_ts", 0) > _COMMENT_TIMEOUT:
        _comment_draft.pop(user_id, None)
        clear_pending(user_id)
        return False
    return True


def _set_draft(user_id: int, field: str):
    _comment_draft[user_id] = {"field": field, "_ts": time.time()}
    set_pending(
        user_id, "comment", {"field": field},
        on_clear=lambda: _comment_draft.pop(user_id, None),
    )


async def show_comment_panel(callback: CallbackQuery):
    user_id = await db.resolve_owner_id(callback.from_user.id)
    session = await db.get_user_session(user_id)
    if not session:
        await callback.answer("اکانت متصل نیست", show_alert=True)
        return
    st = await db.get_session_settings(session["id"])
    enabled = bool(int(st.get("comment_enabled") or 0))
    channel = (st.get("comment_channel") or "").strip() or "تنظیم نشده"
    text_c = (st.get("comment_text") or "").strip() or "تنظیم نشده"
    lines = [
        "<b>💬 کامنت‌گذار خودکار کانال</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        f"وضعیت: <b>{'🟢 روشن' if enabled else '🔴 خاموش'}</b>",
        f"کانال: <code>{channel}</code>",
        f"متن کامنت: <b>{text_c}</b>",
        "",
        "با جدا کردن چند متن با |، سلف هر بار تصادفی یکی را می‌فرستد.",
        "کامنت بعد از چند ثانیه تاخیر طبیعی فرستاده می‌شود.",
    ]
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(
        text=("🔴 خاموش کردن" if enabled else "🟢 روشن کردن"),
        callback_data="comment:toggle",
        style="danger" if enabled else "success",
    ))
    builder.row(
        InlineKeyboardButton(text="📝 تنظیم کانال", callback_data="comment:set_channel"),
        InlineKeyboardButton(text="✏️ تنظیم متن", callback_data="comment:set_text"),
    )
    builder.row(InlineKeyboardButton(text="🔙 بازگشت", callback_data="panel:features"))
    await edit_callback_message(callback, "\n".join(lines), reply_markup=builder.as_markup())
    await callback.answer()


async def handle_comment(callback: CallbackQuery):
    data = callback.data or ""
    user_id = await db.resolve_owner_id(callback.from_user.id)
    session = await db.get_user_session(user_id)
    if not session:
        await callback.answer("اکانت متصل نیست", show_alert=True)
        return

    if data == "comment:toggle":
        st = await db.get_session_settings(session["id"])
        cur = bool(int(st.get("comment_enabled") or 0))
        if not cur:
            if not (st.get("comment_channel") or "").strip():
                await callback.answer("اول کانال را تنظیم کن.", show_alert=True)
                return
            if not (st.get("comment_text") or "").strip():
                await callback.answer("اول متن کامنت را تنظیم کن.", show_alert=True)
                return
        new_val = 0 if cur else 1
        await db.update_session_settings(session["id"], comment_enabled=new_val)
        await callback.answer("کامنت‌گذار روشن شد 💬" if new_val else "کامنت‌گذار خاموش شد")
        await show_comment_panel(callback)
        return

    if data == "comment:set_channel":
        _set_draft(callback.from_user.id, "channel")
        await callback.message.answer(
            "<b>📝 کانال را بفرست</b>\n"
            "لینک یا @یوزرنیم یا آیدی کانال؛ مثال:\n"
            "<code>@mychannel</code> یا <code>https://t.me/mychannel</code>"
        )
        await callback.answer()
        return

    if data == "comment:set_text":
        _set_draft(callback.from_user.id, "text")
        await callback.message.answer(
            "<b>✏️ متن کامنت را بفرست</b>\n"
            "می‌توانی چند متن را با | جدا کنی تا تصادفی انتخاب شود؛ مثال:\n"
            "<code>عالی بود 🔥 | چه خفن</code>"
        )
        await callback.answer()
        return

    await callback.answer()


async def handle_comment_text(message: Message) -> bool:
    tg_id = message.from_user.id if message.from_user else 0
    if not has_comment_draft(tg_id):
        return False
    draft = _comment_draft.get(tg_id)
    if not draft:
        return False
    text = (message.text or "").strip()
    if text.lower() in ("/cancel", "cancel", "لغو", "/لغو"):
        _comment_draft.pop(tg_id, None)
        clear_pending(tg_id)
        await message.answer("لغو شد.")
        return True
    touch_pending(tg_id)
    user_id = await db.resolve_owner_id(tg_id)
    session = await db.get_user_session(user_id)
    if not session:
        _comment_draft.pop(tg_id, None)
        clear_pending(tg_id)
        await message.answer("اکانت متصل نیست.")
        return True
    field = draft.get("field")
    if field == "channel":
        # ذخیرهٔ آیدی عددی کانال (resolve با سشن متصل)
        raw = text[:200]
        channel_id = None
        channel_title = None
        try:
            from core.client import clients
            from telethon import utils as tl_utils
            client = clients.get_client(session["id"])
            if client:
                ent = await client.get_entity(raw)
                channel_id = tl_utils.get_peer_id(ent)
                channel_title = getattr(ent, "title", None) or getattr(ent, "username", None)
        except Exception as e:
            channel_id = None
        if channel_id is not None:
            await db.update_session_settings(
                session["id"],
                comment_channel=str(channel_id),
                comment_channel_title=str(channel_title or "")[:120],
            )
            extra = f"\nنام: <b>{channel_title}</b>" if channel_title else ""
            await message.answer(f"✅ آیدی کانال ذخیره شد:\n<code>{channel_id}</code>{extra}")
        elif raw.lstrip("-").isdigit():
            await db.update_session_settings(
                session["id"],
                comment_channel=str(int(raw)),
                comment_channel_title="",
            )
            await message.answer(f"✅ آیدی کانال ذخیره شد:\n<code>{raw}</code>")
        else:
            await db.update_session_settings(
                session["id"],
                comment_channel=raw,
                comment_channel_title="",
            )
            await message.answer(
                f"⚠️ آیدی عددی پیدا نشد؛ همان متن ذخیره شد:\n<code>{raw}</code>\n"
                "برای اطمینان از «ایدی @یوزرنیم» استفاده کن یا آیدی عددی کانال را بفرست."
            )
    else:
        await db.update_session_settings(session["id"], comment_text=text[:1000])
        await message.answer(f"✅ متن کامنت ثبت شد:\n{text[:1000]}")
    _comment_draft.pop(tg_id, None)
    clear_pending(tg_id)
    return True
