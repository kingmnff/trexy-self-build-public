"""
TREXY SELF - Messages Management Panel (Skeleton)
"""

from aiogram.types import CallbackQuery
from core.panel_manager import panel_manager, CB_MESSAGES, CB_MAIN, PanelManager
from core.callback_utils import edit_callback_message


async def show_messages(callback: CallbackQuery):
    text = (
        "<b>💬 مدیریت پیام‌ها</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "این بخش در مراحل بعدی تکمیل می‌شود.\n\n"
        "امکانات برنامه‌ریزی‌شده:\n"
        "• تنظیمات اختصاصی هر چت\n"
        "• مدیریت دستورات\n"
        "• مشاهده وضعیت"
    )
    keyboard = PanelManager.back_keyboard(back_to=f"{CB_MAIN}:panel")
    await edit_callback_message(callback, text, reply_markup=keyboard)
    await callback.answer()


async def handle_messages(callback: CallbackQuery):
    if (callback.data or "").startswith(f"{CB_MESSAGES}:"):
        await show_messages(callback)


panel_manager.register(f"{CB_MESSAGES}:main", handle_messages)
