"""
TREXY SELF - Settings Panel (Admin only) - Full
"""

from aiogram.types import CallbackQuery, Message
from core.ui import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from loguru import logger

from config import settings, reload_settings
from core.panel_manager import panel_manager, CB_SETTINGS, CB_MAIN
from core.security import is_main_admin
from core.client import clients
from database.db import db
from account.session_manager import session_exists, delete_session
from core.callback_utils import edit_callback_message


class SettingsStates(StatesGroup):
    waiting_api_id = State()
    waiting_api_hash = State()
    waiting_bot_token = State()


async def show_settings(callback: CallbackQuery):
    if not is_main_admin(callback.from_user.id):
        await callback.answer("⛔️ دسترسی غیرمجاز", show_alert=True)
        return

    api_id = await db.get_setting("api_id", settings.API_ID)
    api_hash = await db.get_setting("api_hash", settings.API_HASH)
    bot_token = await db.get_setting("bot_token", settings.BOT_TOKEN)

    # Mask sensitive data
    masked_hash = (api_hash[:6] + "****" + api_hash[-4:]) if api_hash and len(api_hash) > 10 else "تنظیم نشده"
    masked_token = (bot_token[:10] + "****") if bot_token and len(bot_token) > 15 else "تنظیم نشده"

    text = (
        f"<b>⚙️ تنظیمات اصلی — {settings.PROJECT_NAME}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🔑 API ID: <code>{api_id or 'تنظیم نشده'}</code>\n"
        f"🔐 API HASH: <code>{masked_hash}</code>\n"
        f"🤖 Bot Token: <code>{masked_token}</code>\n"
        f"📱 Session: {'✅ وجود دارد' if session_exists() else '❌ وجود ندارد'}\n"
        f"👤 یوزربات: {'🟢 متصل' if clients.is_user_connected else '🔴 قطع'}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"<i>فقط ادمین اصلی به این بخش دسترسی دارد.</i>"
    )

    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="🔑 تغییر API ID", callback_data=f"{CB_SETTINGS}:set_api_id"),
        InlineKeyboardButton(text="🔐 تغییر API HASH", callback_data=f"{CB_SETTINGS}:set_api_hash"),
    )
    builder.row(
        InlineKeyboardButton(text="🤖 تغییر Bot Token", callback_data=f"{CB_SETTINGS}:set_token"),
    )
    builder.row(
        InlineKeyboardButton(text="📱 مدیریت Session", callback_data=f"{CB_SETTINGS}:session"),
    )
    builder.row(
        InlineKeyboardButton(text="🧩 مدیریت ماژول‌ها", callback_data=f"{CB_SETTINGS}:modules"),
    )
    builder.row(
        InlineKeyboardButton(text="🔙 بازگشت", callback_data=f"{CB_MAIN}:panel"),
        InlineKeyboardButton(text="🏠 منوی اصلی", callback_data=f"{CB_MAIN}:panel"),
    )

    await edit_callback_message(callback, text, reply_markup=builder.as_markup())
    await callback.answer()


async def show_session_menu(callback: CallbackQuery):
    text = (
        "<b>📱 مدیریت Session</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"وضعیت فایل Session: {'✅ موجود' if session_exists() else '❌ موجود نیست'}\n"
        f"وضعیت اتصال: {'🟢 متصل' if clients.is_user_connected else '🔴 قطع'}\n\n"
        "برای ساخت Session جدید باید از طریق ترمینال (CLI) لاگین کنید:\n"
        "<code>python -m account.login</code>\n\n"
        "⚠️ حذف Session باعث قطع شدن یوزربات می‌شود."
    )
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="🔄 تلاش برای اتصال مجدد", callback_data=f"{CB_SETTINGS}:reconnect"),
    )
    if session_exists():
        builder.row(
            InlineKeyboardButton(text="🗑 حذف Session", callback_data=f"{CB_SETTINGS}:delete_session"),
        )
    builder.row(
        InlineKeyboardButton(text="🔙 بازگشت", callback_data=f"{CB_SETTINGS}:main"),
    )
    await edit_callback_message(callback, text, reply_markup=builder.as_markup())
    await callback.answer()


async def show_modules(callback: CallbackQuery):
    modules = ["profile_clock", "roar", "auto_reply", "games"]
    text = "<b>🧩 مدیریت ماژول‌ها</b>\n━━━━━━━━━━━━━━━━━━━━\n"
    builder = InlineKeyboardBuilder()

    for m in modules:
        enabled = await db.is_module_enabled(m)
        status = "🟢" if enabled else "🔴"
        builder.row(
            InlineKeyboardButton(
                text=f"{status} {m}",
                callback_data=f"{CB_SETTINGS}:toggle_mod:{m}",
            )
        )

    builder.row(
        InlineKeyboardButton(text="🔙 بازگشت", callback_data=f"{CB_SETTINGS}:main"),
    )
    await edit_callback_message(callback, text, reply_markup=builder.as_markup())
    await callback.answer()


async def handle_settings(callback: CallbackQuery):
    data = callback.data or ""

    if not is_main_admin(callback.from_user.id):
        await callback.answer("⛔️ دسترسی غیرمجاز", show_alert=True)
        return

    if data == f"{CB_SETTINGS}:main":
        await show_settings(callback)
        return

    if data == f"{CB_SETTINGS}:session":
        await show_session_menu(callback)
        return

    if data == f"{CB_SETTINGS}:modules":
        await show_modules(callback)
        return

    if data == f"{CB_SETTINGS}:reconnect":
        try:
            ok = await clients.connect_user()
            await callback.answer("متصل شد ✅" if ok else "اتصال برقرار نشد ❌", show_alert=True)
        except Exception as e:
            await callback.answer(f"خطا: {e}", show_alert=True)
        await show_session_menu(callback)
        return

    if data == f"{CB_SETTINGS}:delete_session":
        await clients.disconnect_user()
        deleted = delete_session()
        await callback.answer("Session حذف شد" if deleted else "Session یافت نشد", show_alert=True)
        await show_session_menu(callback)
        return

    if data.startswith(f"{CB_SETTINGS}:toggle_mod:"):
        mod = data.split(":")[-1]
        current = await db.is_module_enabled(mod)
        await db.set_module_enabled(mod, not current)
        await callback.answer(f"{mod} {'فعال' if not current else 'غیرفعال'} شد")
        await show_modules(callback)
        return

    if data in (f"{CB_SETTINGS}:set_api_id", f"{CB_SETTINGS}:set_api_hash", f"{CB_SETTINGS}:set_token"):
        await callback.answer(
            "برای تغییر این مقادیر، فایل .env را ویرایش کنید یا از دستورات متنی استفاده کنید.\n"
            "تغییر مستقیم از پنل در نسخه بعدی کامل می‌شود.",
            show_alert=True,
        )
        return

    await callback.answer()


# Register
for key in ["main", "session", "modules", "reconnect", "delete_session",
            "set_api_id", "set_api_hash", "set_token"]:
    panel_manager.register(f"{CB_SETTINGS}:{key}", handle_settings)

for mod in ["profile_clock", "roar", "auto_reply", "games"]:
    panel_manager.register(f"{CB_SETTINGS}:toggle_mod:{mod}", handle_settings)
