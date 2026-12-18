"""
TREXY SELF - System Status Panel
"""

from aiogram.types import CallbackQuery
from core.panel_manager import panel_manager, CB_STATUS, CB_MAIN, PanelManager
from core.client import clients
from database.db import db
from config import settings
from account.session_manager import session_exists
from core.callback_utils import edit_callback_message


async def show_status(callback: CallbackQuery):
    user_status = "🟢 متصل" if clients.is_user_connected else "🔴 قطع"
    me = await clients.get_user_me()
    account_info = ""
    if me:
        account_info = f"\nاکانت: <b>{me.first_name}</b> (@{me.username or '—'})\nشناسه: <code>{me.id}</code>"

    modules = {
        "profile_clock": "ساعت پروفایل",
        "roar": "غرش",
        "auto_reply": "پاسخ خودکار",
        "games": "بازی‌ها",
    }
    mod_lines = []
    for key, title in modules.items():
        enabled = await db.is_module_enabled(key)
        mod_lines.append(f"{'🟢' if enabled else '🔴'} {title}")

    text = (
        f"<b>📊 وضعیت سیستم — {settings.PROJECT_NAME}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"نسخه: <code>{settings.VERSION}</code>\n"
        f"یوزربات: {user_status}"
        f"{account_info}\n"
        f"Session: {'✅' if session_exists() else '❌'}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>ماژول‌ها:</b>\n" + "\n".join(mod_lines) + "\n"
        f"━━━━━━━━━━━━━━━━━━━━"
    )

    keyboard = PanelManager.back_keyboard(back_to=f"{CB_MAIN}:panel")
    await edit_callback_message(callback, text, reply_markup=keyboard)
    await callback.answer()


async def handle_status(callback: CallbackQuery):
    if (callback.data or "").startswith(f"{CB_STATUS}:"):
        await show_status(callback)


panel_manager.register(f"{CB_STATUS}:main", handle_status)
