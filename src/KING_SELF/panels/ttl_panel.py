"""
TREXY SELF - TTL Media Save Panel (ذخیره تایمی)
"""

from aiogram.types import CallbackQuery
from core.ui import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

from database.db import db
from core.callback_utils import edit_callback_message


SCOPE_LABELS = {
    "private": "شخصی (پیوی)",
    "group": "گروه",
    "channel": "چنل",
    "all": "همه",
}


async def show_ttl_panel(callback: CallbackQuery):
    user_id = await db.resolve_owner_id(callback.from_user.id)
    if not await db.has_nft_access(user_id):
        text = (
            "<b>⏳ ذخیره تایمی</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "برای فعال کردن این بخش درخواست بده.\n"
            "از دکمه زیر به ادمین پیام بده."
        )
        builder = InlineKeyboardBuilder()
        builder.row(
            InlineKeyboardButton(
                text="📩 درخواست فعال‌سازی",
                url="https://t.me/KING_MN_FF",
            )
        )
        builder.row(InlineKeyboardButton(text="🔙 بازگشت", callback_data="panel:features"))
        await edit_callback_message(callback, text, reply_markup=builder.as_markup())
        await callback.answer()
        return

    session = await db.get_user_session(user_id)
    if not session:
        await callback.answer("ابتدا اکانت وصل کنید", show_alert=True)
        return

    st = await db.get_session_settings(session["id"])
    enabled = bool(st.get("ttl_save_enabled"))
    scope = st.get("ttl_save_scope") or "private"
    scope_label = SCOPE_LABELS.get(scope, scope)

    text = (
        "<b>⏳ ذخیره تایمی</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"وضعیت: {'🟢 روشن' if enabled else '🔴 خاموش'}\n"
        f"محدوده: <b>{scope_label}</b>\n\n"
        "وقتی کسی عکس یا ویدیو <b>تایم‌دار</b> برات بفرسته، "
        "سلف بدون باز کردن پیام، فایل رو توی <b>پیام‌های ذخیره‌شده</b> برات کپی می‌کنه.\n\n"
        "<i>فعلاً فقط حالت «شخصی» فعال است.</i>"
    )

    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text=("🟢 روشن — کلیک برای خاموش" if enabled else "🔴 خاموش — کلیک برای روشن"),
            callback_data="ttl:toggle",
        )
    )
    # Scope buttons (only private fully supported for now)
    builder.row(
        InlineKeyboardButton(
            text=("✅ شخصی" if scope == "private" else "شخصی"),
            callback_data="ttl:scope:private",
        ),
        InlineKeyboardButton(
            text=("✅ گروه" if scope == "group" else "گروه (به‌زودی)"),
            callback_data="ttl:scope:group",
        ),
    )
    builder.row(
        InlineKeyboardButton(
            text=("✅ چنل" if scope == "channel" else "چنل (به‌زودی)"),
            callback_data="ttl:scope:channel",
        ),
        InlineKeyboardButton(
            text=("✅ همه" if scope == "all" else "همه (به‌زودی)"),
            callback_data="ttl:scope:all",
        ),
    )
    builder.row(InlineKeyboardButton(text="🔙 بازگشت به امکانات", callback_data="panel:features"))
    builder.row(InlineKeyboardButton(text="🏠 منوی اصلی", callback_data="panel:home"))

    await edit_callback_message(callback, text, reply_markup=builder.as_markup())
    await callback.answer()


async def handle_ttl(callback: CallbackQuery):
    data = callback.data or ""
    user_id = await db.resolve_owner_id(callback.from_user.id)

    if data == "panel:ttl_save" or data == "ttl:main":
        await show_ttl_panel(callback)
        return

    if not await db.has_nft_access(user_id):
        await show_ttl_panel(callback)
        return

    session = await db.get_user_session(user_id)
    if not session:
        await callback.answer("اکانت متصل نیست", show_alert=True)
        return
    sid = session["id"]

    if data == "ttl:toggle":
        st = await db.get_session_settings(sid)
        new_val = 0 if st.get("ttl_save_enabled") else 1
        await db.update_session_settings(sid, ttl_save_enabled=new_val)
        await callback.answer("ذخیره تایمی روشن شد ✅" if new_val else "ذخیره تایمی خاموش شد")
        await show_ttl_panel(callback)
        return

    if data.startswith("ttl:scope:"):
        scope = data.split(":")[-1]
        if scope not in SCOPE_LABELS:
            await callback.answer()
            return
        # Only private fully supported for now
        if scope != "private":
            await callback.answer("این محدوده به‌زودی اضافه می‌شود", show_alert=True)
            return
        await db.update_session_settings(sid, ttl_save_scope=scope)
        await callback.answer(f"محدوده: {SCOPE_LABELS[scope]}")
        await show_ttl_panel(callback)
        return

    await callback.answer()
