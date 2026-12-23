"""
Helpers for CallbackQuery messages that may come from normal chat OR inline mode (via @bot).

When the panel is sent via Inline Mode, callback.message is often unavailable and
edits must use inline_message_id instead of chat_id/message_id.
"""

from typing import Optional

from aiogram.types import CallbackQuery, InlineKeyboardMarkup
from loguru import logger


async def edit_callback_message(
    callback: CallbackQuery,
    text: str,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
    **kwargs,
) -> bool:
    """
    Edit the message that triggered the callback.
    Works for both ordinary bot messages and messages sent via inline mode.
    Returns True on success.
    """
    try:
        if callback.inline_message_id:
            bot = callback.bot
            await bot.edit_message_text(
                text=text,
                inline_message_id=callback.inline_message_id,
                reply_markup=reply_markup,
                **kwargs,
            )
            return True

        if callback.message:
            await callback.message.edit_text(
                text,
                reply_markup=reply_markup,
                **kwargs,
            )
            return True
    except Exception as e:
        err = str(e).lower()
        # Same content / not modified → treat as success, never send a new message
        if "message is not modified" in err or "exactly the same" in err:
            return True
        logger.debug(f"edit_callback_message failed: {e}")
        # Do NOT send a new message on dashboard refresh; only log
    return False


async def delete_callback_message(callback: CallbackQuery) -> bool:
    """Delete the message that triggered the callback (inline or normal)."""
    try:
        if callback.inline_message_id:
            bot = callback.bot
            await bot.edit_message_text(
                text="❌ پنل بسته شد.",
                inline_message_id=callback.inline_message_id,
                reply_markup=None,
            )
            return True
        if callback.message:
            await callback.message.delete()
            return True
    except Exception as e:
        logger.debug(f"delete_callback_message failed: {e}")
        try:
            if callback.inline_message_id:
                await callback.bot.edit_message_reply_markup(
                    inline_message_id=callback.inline_message_id,
                    reply_markup=None,
                )
                return True
        except Exception:
            pass
    return False
