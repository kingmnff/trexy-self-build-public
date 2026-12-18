"""
TREXY SELF - Account Automation Panel
همیشه آنلاین + فعالیت نمایشی
"""

from aiogram.types import CallbackQuery
from core.ui import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder
from database.db import db
from core.callback_utils import edit_callback_message


async def show_automation(callback: CallbackQuery):
    user_id = await db.resolve_owner_id(callback.from_user.id)
    session = await db.get_user_session(user_id)
    if not session:
        await callback.answer("ابتدا اکانت وصل کنید", show_alert=True)
        return

    st = await db.get_session_settings(session["id"])
    online = bool(st.get("always_online"))
    fake = bool(st.get("fake_activity"))

    text = (
        "<b>🤖 اتوماسیون حساب</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"• همیشه آنلاین: {'🟢 روشن' if online else '🔴 خاموش'}\n"
        f"• فعالیت نمایشی: {'🟢 روشن' if fake else '🔴 خاموش'}\n\n"
        "<b>همیشه آنلاین:</b>\n"
        "اکانت همیشه وضعیت آنلاین نشان می‌دهد.\n\n"
        "<b>فعالیت نمایشی:</b>\n"
        "گاهی در چت‌ها نشان می‌دهد «در حال نوشتن…» "
        "بدون اینکه واقعاً پیامی تایپ یا ارسال شود."
    )

    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text=("🟢 همیشه آنلاین — کلیک برای خاموش" if online else "🔴 همیشه آنلاین — کلیک برای روشن"),
            callback_data="auto:toggle_online",
        )
    )
    builder.row(
        InlineKeyboardButton(
            text=("🟢 فعالیت نمایشی — کلیک برای خاموش" if fake else "🔴 فعالیت نمایشی — کلیک برای روشن"),
            callback_data="auto:toggle_fake",
        )
    )
    builder.row(InlineKeyboardButton(text="🔙 بازگشت", callback_data="panel:home"))

    await edit_callback_message(callback, text, reply_markup=builder.as_markup())
    await callback.answer()


async def handle_automation(callback: CallbackQuery):
    data = callback.data or ""
    user_id = await db.resolve_owner_id(callback.from_user.id)
    session = await db.get_user_session(user_id)
    if not session:
        await callback.answer("اکانت متصل نیست", show_alert=True)
        return
    sid = session["id"]

    if data == "panel:automation" or data == "auto:main":
        await show_automation(callback)
        return

    if data == "auto:toggle_online":
        st = await db.get_session_settings(sid)
        new_val = 0 if st.get("always_online") else 1
        await db.update_session_settings(sid, always_online=new_val)
        await callback.answer("همیشه آنلاین روشن شد ✅" if new_val else "همیشه آنلاین خاموش شد")
        await show_automation(callback)
        return

    if data == "auto:toggle_fake":
        st = await db.get_session_settings(sid)
        new_val = 0 if st.get("fake_activity") else 1
        await db.update_session_settings(sid, fake_activity=new_val)
        await callback.answer("فعالیت نمایشی روشن شد ✅" if new_val else "فعالیت نمایشی خاموش شد")
        await show_automation(callback)
        return

    await callback.answer()
