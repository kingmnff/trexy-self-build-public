"""
TREXY SELF - Groups Management Panel (Skeleton)
"""

from aiogram.types import CallbackQuery
from core.panel_manager import panel_manager, CB_GROUPS, CB_MAIN, PanelManager
from core.callback_utils import edit_callback_message


async def show_groups(callback: CallbackQuery):
    text = (
        "<b>👥 مدیریت گروه‌ها</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "این بخش در مراحل بعدی تکمیل می‌شود.\n\n"
        "امکانات برنامه‌ریزی‌شده:\n"
        "• تنظیمات اختصاصی گروه‌ها\n"
        "• مدیریت دسترسی‌ها\n"
        "• فعال/غیرفعال کردن قابلیت‌ها"
    )
    keyboard = PanelManager.back_keyboard(back_to=f"{CB_MAIN}:panel")
    await edit_callback_message(callback, text, reply_markup=keyboard)
    await callback.answer()


async def handle_groups(callback: CallbackQuery):
    if (callback.data or "").startswith(f"{CB_GROUPS}:"):
        await show_groups(callback)


panel_manager.register(f"{CB_GROUPS}:main", handle_groups)
