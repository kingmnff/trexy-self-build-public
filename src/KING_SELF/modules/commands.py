"""
TREXY SELF - Text Commands Registration
All {.} commands are registered here.
"""

import re
from aiogram.types import Message
from loguru import logger

from core.router import command_router
from database.db import db
from modules.profile.clock import enable_clock, disable_clock
from modules.roar import enable_roar, disable_roar
from core.client import clients
from panels.main_panel import show_main_panel


def parse_time(text: str) -> int | None:
    """Parse time strings like '20 ثانیه', '5 دقیقه', '2 ساعت' to seconds."""
    text = text.strip().lower()
    patterns = [
        (r"(\d+)\s*ثانیه", 1),
        (r"(\d+)\s*دقیقه", 60),
        (r"(\d+)\s*ساعت", 3600),
        (r"(\d+)\s*min", 60),
        (r"(\d+)\s*h", 3600),
        (r"(\d+)\s*s", 1),
    ]
    for pattern, multiplier in patterns:
        m = re.search(pattern, text)
        if m:
            return int(m.group(1)) * multiplier
    # pure number = seconds
    if text.isdigit():
        return int(text)
    return None


async def cmd_status(message: Message):
    clock = await db.is_module_enabled("profile_clock")
    roar = await db.is_module_enabled("roar")
    auto = await db.is_module_enabled("auto_reply")
    user_ok = clients.is_user_connected

    text = (
        f"<b>📊 وضعیت TREXY SELF</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"یوزربات: {'🟢 متصل' if user_ok else '🔴 قطع'}\n"
        f"ساعت پروفایل: {'🟢' if clock else '🔴'}\n"
        f"غرش: {'🟢' if roar else '🔴'}\n"
        f"پاسخ خودکار: {'🟢' if auto else '🔴'}\n"
    )
    await message.answer(text)


async def cmd_clock_on(message: Message):
    # {.نام ساعت روشن} or {.ساعت روشن}
    profile = await db.get_profile()
    interval = int(profile.get("update_interval") or 60)
    await enable_clock(interval)
    await message.answer(f"✅ ساعت پروفایل روشن شد (هر {interval} ثانیه)")


async def cmd_clock_off(message: Message):
    await disable_clock(restore_name=True)
    await message.answer("✅ ساعت پروفایل خاموش شد و نام اصلی بازگردانده شد")


async def cmd_set_font(message: Message):
    # {.فونت 3}
    parts = message.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.answer("فرمت صحیح: <code>{.فونت 3}</code>")
        return
    from modules.profile.fonts import FONT_NAMES
    font_id = int(parts[1])
    if font_id < 0 or font_id >= len(FONT_NAMES):
        await message.answer(f"شماره فونت باید بین ۰ تا {len(FONT_NAMES) - 1} باشد.")
        return
    await db.update_profile(font_id=font_id)
    await message.answer(f"✅ فونت شماره <b>{font_id}</b> انتخاب شد")


async def cmd_set_roar(message: Message):
    # {.تنظیم غرش 20 ثانیه} or {.تنظیم غرش 5 دقیقه}
    body = message.text.split(maxsplit=1)
    if len(body) < 2:
        await message.answer("فرمت: <code>{.تنظیم غرش 20 ثانیه}</code>")
        return
    seconds = parse_time(body[1])
    if not seconds or seconds < 30:
        await message.answer("زمان نامعتبر است. حداقل ۳۰ ثانیه.")
        return
    await enable_roar(seconds)
    await message.answer(f"✅ غرش هر <b>{seconds}</b> ثانیه فعال شد")


async def cmd_stop_roar(message: Message):
    await disable_roar()
    await message.answer("✅ غرش متوقف شد")


async def cmd_help(message: Message):
    text = (
        "<b>📖 راهنمای دستورات TREXY SELF</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "<code>{.پنل}</code> — باز کردن پنل اصلی\n"
        "<code>{.وضعیت}</code> — وضعیت قابلیت‌ها\n"
        "<code>{.نام ساعت روشن}</code> — فعال کردن ساعت\n"
        "<code>{.نام ساعت خاموش}</code> — خاموش کردن ساعت\n"
        "<code>{.فونت 3}</code> — انتخاب فونت (۰ تا ۱۵)\n"
        "<code>{.تنظیم غرش 20 ثانیه}</code>\n"
        "<code>{.تنظیم غرش 5 دقیقه}</code>\n"
        "<code>{.توقف غرش}</code>\n"
        "<code>{.راهنما}</code> — همین پیام\n"
    )
    await message.answer(text)


def register_all_commands():
    """Call this once at startup."""
    command_router.register("پنل", show_main_panel, admin_only=True)
    command_router.register("panel", show_main_panel, admin_only=True)
    command_router.register("وضعیت", cmd_status, admin_only=True)
    command_router.register("status", cmd_status, admin_only=True)
    command_router.register("نام ساعت روشن", cmd_clock_on, admin_only=True)
    command_router.register("ساعت روشن", cmd_clock_on, admin_only=True)
    command_router.register("نام ساعت خاموش", cmd_clock_off, admin_only=True)
    command_router.register("ساعت خاموش", cmd_clock_off, admin_only=True)
    command_router.register("فونت", cmd_set_font, admin_only=True)
    command_router.register("تنظیم غرش", cmd_set_roar, admin_only=True)
    command_router.register("توقف غرش", cmd_stop_roar, admin_only=True)
    command_router.register("راهنما", cmd_help, admin_only=True)
    command_router.register("help", cmd_help, admin_only=True)
    logger.info("All text commands registered")
