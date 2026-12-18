"""
TREXY SELF - Command & Callback Router
Handles text commands (with {.} prefix) and routes callbacks.
"""

from typing import Optional, Callable, Dict, List
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.filters import Command, CommandStart
from loguru import logger

from config import settings
from core.security import is_main_admin, require_admin, admin_only
from core.panel_manager import panel_manager, CB_MAIN


# Prefix for text commands
CMD_PREFIX = "."


class CommandRouter:
    """Modular command registration system."""

    def __init__(self):
        self.commands: Dict[str, Callable] = {}
        self.router = Router(name="trexy_commands")

    def register(self, command: str, handler: Callable, admin_only: bool = False):
        """
        Register a text command.
        command: without the prefix, e.g. "پنل" or "وضعیت"
        """
        key = command.strip().lower()
        self.commands[key] = {"handler": handler, "admin_only": admin_only}
        logger.debug(f"Command registered: {CMD_PREFIX}{command}")

    def get_handler(self, text: str) -> Optional[dict]:
        """Find matching command handler from message text."""
        if not text.startswith(CMD_PREFIX):
            return None

        # Remove prefix and split
        body = text[len(CMD_PREFIX):].strip()
        if not body:
            return None

        # Exact match first
        lower_body = body.lower()
        if lower_body in self.commands:
            return self.commands[lower_body]

        # First word match (for commands with arguments)
        first_word = body.split()[0].lower()
        if first_word in self.commands:
            return self.commands[first_word]

        return None


# Global instances
command_router = CommandRouter()
main_router = Router(name="main")


def setup_routers() -> Router:
    """Create and return the root router with all handlers."""
    from core.panel_manager import panel_manager

    @main_router.message(CommandStart())
    async def cmd_start(message: Message):
        if not is_main_admin(message.from_user.id if message.from_user else None):
            await message.answer("⛔️ این ربات فقط برای ادمین اصلی قابل استفاده است.")
            return
        await message.answer(
            f"<b>👑 {settings.PROJECT_NAME}</b>\n"
            f"نسخه: <code>{settings.VERSION}</code>\n\n"
            f"برای باز کردن پنل اصلی از دستور زیر استفاده کنید:\n"
            f"<code>{CMD_PREFIX}پنل</code>",
        )

    @main_router.message(F.text.startswith(CMD_PREFIX))
    async def handle_text_commands(message: Message):
        if not message.text:
            return

        # Only admin can use commands for now
        if not is_main_admin(message.from_user.id if message.from_user else None):
            await message.answer("⛔️ دسترسی غیرمجاز.")
            return

        cmd_info = command_router.get_handler(message.text)
        if not cmd_info:
            # Unknown command - ignore or soft reply
            return

        if cmd_info["admin_only"] and not is_main_admin(message.from_user.id):
            await message.answer("⛔️ این دستور فقط برای ادمین اصلی است.")
            return

        try:
            await cmd_info["handler"](message)
        except Exception as e:
            logger.exception(f"Error in command handler: {e}")
            await message.answer("❌ خطایی در اجرای دستور رخ داد.")

    @main_router.callback_query()
    async def handle_all_callbacks(callback: CallbackQuery):
        # Strict admin check for all sensitive callbacks
        if not is_main_admin(callback.from_user.id if callback.from_user else None):
            await callback.answer("⛔️ دسترسی غیرمجاز", show_alert=True)
            return

        handled = await panel_manager.handle(callback)
        if not handled:
            # Fallback for unregistered callbacks
            data = callback.data or ""
            if data.startswith(f"{CB_MAIN}:"):
                # Handled by main panel handlers (registered later)
                pass
            else:
                await callback.answer("این بخش هنوز پیاده‌سازی نشده است.", show_alert=True)

    return main_router
