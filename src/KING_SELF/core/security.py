"""
TREXY SELF - Security & Access Control
Strict ID-based authorization. Buttons alone are never enough.
"""

from functools import wraps
from typing import Callable, Any, Optional
from aiogram.types import Message, CallbackQuery
from loguru import logger

from config import settings


def is_main_admin(user_id: Optional[int]) -> bool:
    """Check if the given user_id is the main administrator."""
    if user_id is None:
        return False
    return int(user_id) == int(settings.ADMIN_ID)


async def require_admin(event: Message | CallbackQuery) -> bool:
    """
    Return True if the sender is the main admin.
    Otherwise answer with access denied and return False.
    """
    user = event.from_user
    if not user or not is_main_admin(user.id):
        text = "⛔️ دسترسی غیرمجاز.\nفقط ادمین اصلی به این بخش دسترسی دارد."
        if isinstance(event, CallbackQuery):
            await event.answer(text, show_alert=True)
        else:
            await event.answer(text)
        logger.warning(
            f"Unauthorized access attempt by user_id={user.id if user else 'unknown'}"
        )
        return False
    return True


def admin_only(func: Callable) -> Callable:
    """Decorator for handlers that must be restricted to main admin."""

    @wraps(func)
    async def wrapper(event: Message | CallbackQuery, *args, **kwargs):
        if not await require_admin(event):
            return
        return await func(event, *args, **kwargs)

    return wrapper


def get_user_id(event: Message | CallbackQuery) -> Optional[int]:
    """Safely extract user_id from event."""
    if event.from_user:
        return event.from_user.id
    return None
