"""
TREXY SELF - Panel Manager
Central place for building and navigating between panels.
Designed for easy extension of new sections.
"""

from typing import Optional, Callable, Awaitable, Dict, Any
from aiogram.types import InlineKeyboardMarkup, CallbackQuery, Message
from core.ui import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder
from loguru import logger


# Callback data prefixes
CB_MAIN = "main"
CB_BACK = "back"
CB_GAMES = "games"
CB_PROFILE = "profile"
CB_MESSAGES = "messages"
CB_GROUPS = "groups"
CB_SETTINGS = "settings"
CB_STATUS = "status"
CB_AUTO_REPLY = "auto_reply"


class PanelManager:
    """Manages all panels and navigation."""

    def __init__(self):
        self._handlers: Dict[str, Callable] = {}

    def register(self, callback_data: str, handler: Callable):
        """Register a panel handler."""
        self._handlers[callback_data] = handler
        logger.debug(f"Panel registered: {callback_data}")

    async def handle(self, callback: CallbackQuery) -> bool:
        """Route callback to the appropriate panel handler."""
        data = callback.data or ""
        # Exact match first
        if data in self._handlers:
            await self._handlers[data](callback)
            return True

        # Prefix match for sub-panels (e.g. games:trex)
        for prefix, handler in self._handlers.items():
            if data.startswith(prefix + ":"):
                await handler(callback)
                return True

        return False

    # ========== Keyboard Builders ==========

    @staticmethod
    def main_panel_keyboard() -> InlineKeyboardMarkup:
        """Build the main control panel keyboard."""
        builder = InlineKeyboardBuilder()

        builder.row(
            InlineKeyboardButton(text="🎮 بازی‌ها", callback_data=f"{CB_GAMES}:list", style=False),
            InlineKeyboardButton(text="🕒 ساعت و پروفایل", callback_data=f"{CB_PROFILE}:main", style=False),
        )
        builder.row(
            InlineKeyboardButton(text="💬 مدیریت پیام‌ها", callback_data=f"{CB_MESSAGES}:main", style=False),
            InlineKeyboardButton(text="👥 مدیریت گروه‌ها", callback_data=f"{CB_GROUPS}:main", style=False),
        )
        builder.row(
            InlineKeyboardButton(text="🤖 پاسخ خودکار", callback_data=f"{CB_AUTO_REPLY}:main", style=False),
            InlineKeyboardButton(text="⚙️ تنظیمات", callback_data=f"{CB_SETTINGS}:main", style=False),
        )
        builder.row(
            InlineKeyboardButton(text="📊 وضعیت سیستم", callback_data=f"{CB_STATUS}:main", style=False),
        )

        return builder.as_markup()

    @staticmethod
    def back_keyboard(
        back_to: str = f"{CB_MAIN}:panel",
        extra_buttons: Optional[list] = None,
    ) -> InlineKeyboardMarkup:
        """Standard back + home keyboard."""
        builder = InlineKeyboardBuilder()

        if extra_buttons:
            for btn in extra_buttons:
                builder.row(btn)

        builder.row(
            InlineKeyboardButton(text="🔙 بازگشت", callback_data=back_to),
            InlineKeyboardButton(text="🏠 منوی اصلی", callback_data=f"{CB_MAIN}:panel"),
        )
        return builder.as_markup()

    @staticmethod
    def confirm_keyboard(confirm_data: str, cancel_data: str = f"{CB_MAIN}:panel") -> InlineKeyboardMarkup:
        builder = InlineKeyboardBuilder()
        builder.row(
            InlineKeyboardButton(text="✅ تأیید", callback_data=confirm_data),
            InlineKeyboardButton(text="❌ انصراف", callback_data=cancel_data),
        )
        return builder.as_markup()


# Global instance
panel_manager = PanelManager()
