"""
TREXY SELF - Delete Chat backup panel (دیلیت چت)
هر پیامی که در پیوی سلف فرستاده و بعد پاک شود، در پیام‌های ذخیره‌شده نگه داشته می‌شود.
"""

from aiogram.types import CallbackQuery
from core.ui import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

from database.db import db
from core.callback_utils import edit_callback_message


FIELDS = {
    "private": "delchat_private",
    "group": "delchat_group",
    "channel": "delchat_channel",
}


async def show_delchat_panel(callback: CallbackQuery):
    user_id = await db.resolve_owner_id(callback.from_user.id)
    session = await db.get_user_session(user_id)
    if not session:
        await callback.answer("ابتدا اکانت وصل کنید", show_alert=True)
        return
    st = await db.get_session_settings(session["id"])
    priv = bool(st.get("delchat_private"))
    grp = bool(st.get("delchat_group"))
    chan = bool(st.get("delchat_channel"))

    text = (
        "<b>🗑️ دیلیت چت</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"پیوی: {'🟢 روشن' if priv else '🔴 خاموش'}\n"
        f"گروه: {'🟢 روشن' if grp else '🔴 خاموش'}\n"
        f"چنل: {'🟢 روشن' if chan else '🔴 خاموش'}\n\n"
        "اگر طرف مقابل پیامی بفرستد و بعد پاکش کند، سلف همان لحظه "
        "متن، عکس یا فایلش را در <b>پیام‌های ذخیره‌شده</b> نگه می‌دارد.\n\n"
        "<i>فعلاً پیوی فعال است.</i>"
    )

    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text=("🟢 پیوی روشن" if priv else "🔴 پیوی خاموش"),
            callback_data="delchat:toggle:private",
            style="success" if priv else "danger",
        ),
    )
    builder.row(
        InlineKeyboardButton(
            text=("🟢 گروه روشن" if grp else "🔴 گروه"),
            callback_data="delchat:toggle:group",
            style="success" if grp else "danger",
        ),
        InlineKeyboardButton(
            text=("🟢 چنل روشن" if chan else "🔴 چنل"),
            callback_data="delchat:toggle:channel",
            style="success" if chan else "danger",
        ),
    )
    builder.row(InlineKeyboardButton(text="🔙 بازگشت به امکانات", callback_data="panel:features"))
    await edit_callback_message(callback, text, reply_markup=builder.as_markup())
    await callback.answer()


async def handle_delchat(callback: CallbackQuery):
    data = callback.data or ""
    if data in ("panel:deletechat", "delchat:main"):
        await show_delchat_panel(callback)
        return

    user_id = await db.resolve_owner_id(callback.from_user.id)
    session = await db.get_user_session(user_id)
    if not session:
        await callback.answer("اکانت متصل نیست", show_alert=True)
        return
    sid = session["id"]

    if data.startswith("delchat:toggle:"):
        which = data.split(":")[-1]
        field = FIELDS.get(which)
        if not field:
            await callback.answer()
            return
        st = await db.get_session_settings(sid)
        new_val = 0 if st.get(field) else 1
        await db.update_session_settings(sid, **{field: new_val})
        await callback.answer("روشن شد ✅" if new_val else "خاموش شد")
        await show_delchat_panel(callback)
        return

    await callback.answer()
