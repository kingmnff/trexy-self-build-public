"""Telegram UI for the cPanel-Cron based TREXY process manager."""
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup
from core.ui import InlineKeyboardButton
from loguru import logger

from config import settings
from core.security import is_main_admin

router = Router(name="remote_manager")
ROOT = Path(__file__).resolve().parent.parent
QUEUE_DIR = ROOT / "runtime" / "remote_queue"
QUEUE_DIR.mkdir(parents=True, exist_ok=True)


def _keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="▶️ اجرای main", callback_data="rm:start"),
            InlineKeyboardButton(text="🔄 راه‌اندازی مجدد", callback_data="rm:restart"),
        ],
        [
            InlineKeyboardButton(text="⏹ توقف main", callback_data="rm:confirm_stop"),
            InlineKeyboardButton(text="📊 وضعیت اجرا", callback_data="rm:status"),
        ],
        [
            InlineKeyboardButton(text="📄 آخرین لاگ‌ها", callback_data="rm:logs"),
            InlineKeyboardButton(text="🗄 پشتیبان دیتابیس", callback_data="rm:backup"),
        ],
    ])


def _enqueue(action: str, chat_id: int) -> str:
    if action not in {"start", "stop", "restart", "status", "logs", "backup"}:
        raise ValueError("Unsupported action")
    request_id = uuid.uuid4().hex
    payload = {
        "request_id": request_id,
        "action": action,
        "admin_id": int(settings.ADMIN_ID),
        "chat_id": int(chat_id),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    QUEUE_DIR.mkdir(parents=True, exist_ok=True)
    target = QUEUE_DIR / f"{request_id}.json"
    temporary = QUEUE_DIR / f".{request_id}.tmp"
    temporary.write_text(json.dumps(payload), encoding="utf-8")
    temporary.replace(target)
    return request_id


@router.message(Command("deploy"))
async def remote_manager_command(message: Message):
    user_id = message.from_user.id if message.from_user else None
    if not is_main_admin(user_id):
        await message.answer("⛔️ دسترسی غیرمجاز.")
        return
    await message.answer(
        "<b>🖥 مدیریت اجرای TREXY SELF</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "از این پنل می‌توانی پردازش main.py را مدیریت کنی.\n"
        "درخواست‌ها توسط Cron هاست بررسی می‌شوند؛ پاسخ ممکن است تا حدود یک دقیقه زمان ببرد.\n\n"
        "⚠️ این پنل فقط پروژه TREXY SELF را کنترل می‌کند.",
        reply_markup=_keyboard(),
    )


@router.callback_query(F.data.startswith("rm:"))
async def remote_manager_callback(callback: CallbackQuery):
    user_id = callback.from_user.id if callback.from_user else None
    if not is_main_admin(user_id):
        await callback.answer("⛔️ فقط ادمین اصلی مجاز است.", show_alert=True)
        return

    action = (callback.data or "").split(":", 1)[1]
    if action == "confirm_stop":
        await callback.message.edit_text(
            "⚠️ مطمئنی می‌خواهی پردازش main.py متوقف شود؟",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="بله، متوقف کن", callback_data="rm:stop"),
                InlineKeyboardButton(text="انصراف", callback_data="rm:menu"),
            ]]),
        )
        await callback.answer()
        return
    if action == "menu":
        await callback.message.edit_text(
            "<b>🖥 مدیریت اجرای TREXY SELF</b>\nعملیات موردنظر را انتخاب کن:",
            reply_markup=_keyboard(),
        )
        await callback.answer()
        return
    if action not in {"start", "stop", "restart", "status", "logs", "backup"}:
        await callback.answer("درخواست نامعتبر است.", show_alert=True)
        return

    try:
        _enqueue(action, callback.message.chat.id)
    except Exception:
        logger.exception("Could not enqueue remote manager request")
        await callback.answer("ثبت درخواست ناموفق بود.", show_alert=True)
        return

    labels = {
        "start": "اجرای main.py", "stop": "توقف main.py",
        "restart": "راه‌اندازی مجدد main.py", "status": "بررسی وضعیت",
        "logs": "دریافت آخرین لاگ‌ها", "backup": "پشتیبان‌گیری از دیتابیس",
    }
    await callback.message.answer(
        f"⏳ درخواست «{labels[action]}» ثبت شد.\n"
        "Cron هاست آن را بررسی می‌کند و نتیجه را همین‌جا می‌فرستد."
    )
    await callback.answer("درخواست ثبت شد.")
