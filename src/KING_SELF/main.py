"""
TREXY SELF - Multi-user Selfbot Management System
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from loguru import logger
from aiogram import F
from aiogram.dispatcher.middlewares.base import BaseMiddleware
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, CallbackQuery

from config import settings
from database.db import db
from core.client import clients
from core.security import is_main_admin
from scheduler.tasks import start_scheduler, stop_scheduler
from handlers.login import router as login_router
from handlers.admin import router as admin_router
from panels.main_panel import show_main_panel, handle_panel_callbacks
from panels.games_panel import handle_games
from panels.profile_panel import handle_clock, show_profile_main
from modules.userbot_handlers import register_handlers_for_session
from modules.premium_emoji import premium_emoji_middleware
from handlers.mapping import router as mapping_router
from handlers.remote_manager import router as remote_manager_router


class PanelOwnerMiddleware(BaseMiddleware):
    """Reject callbacks on private-chat keyboards by anyone except the recipient."""

    async def __call__(self, handler, event, data):
        raw = getattr(event, "data", None) or ""
        marker = ":owner:"
        if marker in raw:
            callback_data, owner_text = raw.rsplit(marker, 1)
            try:
                owner_id = int(owner_text)
            except ValueError:
                await event.answer("❌ این دکمه معتبر نیست.", show_alert=True)
                return
            if not event.from_user or event.from_user.id != owner_id:
                await event.answer("⛔️ این پنل متعلق به کاربر دیگری است.", show_alert=True)
                return
            # Mutate in a way that works for both pydantic model and plain object
            try:
                object.__setattr__(event, "data", callback_data)
            except Exception:
                try:
                    event.data = callback_data
                except Exception:
                    pass
            data["event_update"] = data.get("event_update")  # no-op keep context
        return await handler(event, data)


def setup_logging():
    logger.remove()
    logger.add(
        sys.stderr,
        level=settings.LOG_LEVEL,
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
    )
    log_file = settings.logs_path / "trexy_self.log"
    logger.add(log_file, level="DEBUG", rotation="10 MB", retention="14 days", encoding="utf-8")


async def check_forced_joins(user_id: int) -> tuple[bool, list]:
    """
    Check if user is member of all forced channels/groups.
    Returns (is_member_of_all, list_of_missing)
    Bot must be admin in those chats to check.
    """
    forced = await db.get_forced_joins()
    if not forced:
        return True, []

    missing = []
    for item in forced:
        try:
            member = await clients.bot.get_chat_member(item["chat_id"], user_id)
            if member.status in ("left", "kicked"):
                missing.append(item)
        except Exception as e:
            # If bot can't check (not admin), we treat as missing for safety
            logger.warning(f"Cannot check membership for {item['chat_id']}: {e}")
            missing.append(item)
    return len(missing) == 0, missing



async def maybe_reward_referrer(user_id: int, bot):
    """After forced joins OK, grant +50 diamonds to referrer once."""
    user = await db.get_user(user_id)
    if not user or not user.get("referrer_id"):
        return
    referrer_id = int(user["referrer_id"])
    if referrer_id == user_id:
        return
    ok = await db.grant_referral_reward(referrer_id, user_id, 50)
    if not ok:
        return
    uname = user.get("username")
    label = f"@{uname}" if uname else str(user_id)
    try:
        await bot.send_message(
            referrer_id,
            f"🎉 کاربر {label} را دعوت کردید.\n+۵۰ الماس به موجودی شما اضافه شد.",
        )
    except Exception:
        pass


async def on_startup():
    logger.info(f"🚀 Starting {settings.PROJECT_NAME} v{settings.VERSION}")
    await db.connect()
    await premium_emoji_middleware.load()

    # Restore all active sessions
    sessions = await db.get_all_active_sessions()
    loaded = 0
    for sess in sessions:
        client = await clients.start_user_client(sess["id"], sess["session_string"])
        if client:
            await register_handlers_for_session(sess["id"], client)
            loaded += 1

    await start_scheduler()
    logger.success(f"Startup complete — {loaded}/{len(sessions)} sessions loaded")


async def on_shutdown():
    logger.info("Shutting down...")
    await stop_scheduler()
    await clients.stop_all()
    await db.close()
    if clients.bot:
        await clients.bot.session.close()
    logger.info("Shutdown complete")


async def main():
    setup_logging()

    if not settings.BOT_TOKEN:
        logger.error("BOT_TOKEN is missing in .env")
        sys.exit(1)

    if not settings.API_ID or not settings.API_HASH:
        logger.warning("API_ID / API_HASH not set — users will not be able to connect accounts")

    bot, dp = clients.init_bot()
    dp.callback_query.outer_middleware(PanelOwnerMiddleware())

    # Routers
    dp.include_router(login_router)
    dp.include_router(mapping_router)
    dp.include_router(remote_manager_router)
    dp.include_router(admin_router)

    # NFT draft text input — only when user has an active draft (never steals /commands)
    from aiogram import Router as _Router
    from panels.nft_panel import has_nft_draft, handle_nft_text
    _nft_router = _Router(name="nft_text")

    @_nft_router.message(F.text, lambda m: has_nft_draft(m.from_user.id if m.from_user else 0))
    async def _nft_text_handler(message: Message):
        await handle_nft_text(message)

    
    dp.include_router(_nft_router)

    from panels.games_panel import has_chico_draft, handle_chico_text
    _chico_router = _Router(name="chico_text")

    @_chico_router.message(F.text, lambda m: has_chico_draft(m.from_user.id if m.from_user else 0))
    async def _chico_text_handler(message: Message):
        await handle_chico_text(message)

    dp.include_router(_chico_router)

    from panels.tabchi_panel import has_tabchi_draft, handle_tabchi_text
    _tabchi_router = _Router(name="tabchi_text")

    @_tabchi_router.message(F.text, lambda m: has_tabchi_draft(m.from_user.id if m.from_user else 0))
    async def _tabchi_text_handler(message: Message):
        await handle_tabchi_text(message)

    dp.include_router(_tabchi_router)

    from panels.comment_panel import has_comment_draft, handle_comment_text
    _comment_router = _Router(name="comment_text")

    @_comment_router.message(F.text, lambda m: has_comment_draft(m.from_user.id if m.from_user else 0))
    async def _comment_text_handler(message: Message):
        await handle_comment_text(message)

    dp.include_router(_comment_router)

    from panels.quickreply_panel import has_qr_draft, handle_qr_text
    _qr_router = _Router(name="qr_text")

    @_qr_router.message(F.text, lambda m: has_qr_draft(m.from_user.id if m.from_user else 0))
    async def _qr_text_handler(message: Message):
        await handle_qr_text(message)

    dp.include_router(_qr_router)

    from panels.spam_panel import has_spam_draft, handle_spam_text
    _spam_router = _Router(name="spam_text")

    @_spam_router.message(F.text, lambda m: has_spam_draft(m.from_user.id if m.from_user else 0))
    async def _spam_text_handler(message: Message):
        await handle_spam_text(message)

    dp.include_router(_spam_router)


    # ===== /start =====
    @dp.message(CommandStart())
    async def cmd_start(message: Message):
        user = message.from_user
        referrer_id = None
        if message.text and "ref_" in message.text:
            try:
                referrer_id = int(message.text.split("ref_")[-1])
                if referrer_id == user.id:
                    referrer_id = None
            except Exception:
                pass

        await db.get_or_create_user(
            user.id,
            username=user.username,
            full_name=user.full_name,
            referrer_id=referrer_id,
        )

        ok, missing = await check_forced_joins(user.id)
        if ok:
            await maybe_reward_referrer(user.id, message.bot)
        if not ok:
            text = "⚠️ <b>برای استفاده از ربات ابتدا عضو کانال/گروه‌های زیر شوید:</b>\n\n"
            for f in missing:
                title = f.get("chat_title") or "کانال"
                link = f.get("invite_link")
                if not link and f.get("chat_username"):
                    link = f"https://t.me/{f['chat_username']}"
                if link:
                    text += f"• <a href=\"{link}\">{title}</a>\n"
                else:
                    text += f"• {title} (<code>{f['chat_id']}</code>)\n"
            text += "\nبعد از عضویت دوباره /start را ارسال کنید."
            await message.answer(text, disable_web_page_preview=True)
            return

        days = await db.get_subscription_days_left(user.id)
        await message.answer(
            f"سلام <b>{user.first_name}</b> 👋\n\n"
            f"به <b>{settings.PROJECT_NAME}</b> خوش آمدید.\n"
            f"اشتراک شما: <b>{days}</b> روز باقی‌مانده"
        )
        # Send the interactive panel as a separate message, not as the /start reply.
        from panels.main_panel import send_panel_to_chat
        sent = await send_panel_to_chat(user.id, user.id)
        if not sent:
            await message.answer("❌ ارسال پنل با خطا مواجه شد. دوباره /start را بفرستید.")

    # ===== .پنل =====
    @dp.message(F.text.regexp(r"^\.(پنل|panel)$"))
    async def cmd_panel(message: Message):
        user_id = message.from_user.id

        if not await db.is_subscription_active(user_id):
            await message.answer("❌ اشتراک شما به پایان رسیده است.\nبا دعوت دوستان می‌توانید روزهای بیشتری بگیرید.")
            return

        ok, missing = await check_forced_joins(user_id)
        if ok:
            await maybe_reward_referrer(user_id, message.bot)
        if not ok:
            await message.answer("⚠️ ابتدا در کانال‌های اجباری عضو شوید و دوباره /start بزنید.")
            return

        # در پیوی ربات فقط خود ربات جواب می‌دهد (بدون via)
        await show_main_panel(message)

    # ===== Callbacks =====
    @dp.callback_query(F.data.startswith("panel:"))
    async def panel_cb(callback: CallbackQuery):
        await handle_panel_callbacks(callback)

    @dp.callback_query(F.data.startswith("games:"))
    async def games_cb(callback: CallbackQuery):
        await handle_games(callback)

    @dp.callback_query(F.data.startswith("clock:"))
    async def clock_cb(callback: CallbackQuery):
        await handle_clock(callback)

    @dp.callback_query(F.data.startswith("auto:"))
    async def auto_cb(callback: CallbackQuery):
        from panels.automation_panel import handle_automation
        await handle_automation(callback)

    @dp.callback_query(F.data.startswith("ttl:"))
    async def ttl_cb(callback: CallbackQuery):
        from panels.ttl_panel import handle_ttl
        await handle_ttl(callback)

    @dp.callback_query(F.data.startswith("style:"))
    async def style_cb(callback: CallbackQuery):
        from panels.style_panel import handle_style
        await handle_style(callback)

    @dp.callback_query(F.data.startswith("nft:"))
    async def nft_cb(callback: CallbackQuery):
        from panels.nft_panel import handle_nft
        await handle_nft(callback)

    @dp.callback_query(F.data.startswith("tabchi:"))
    async def tabchi_cb(callback: CallbackQuery):
        from panels.tabchi_panel import handle_tabchi
        await handle_tabchi(callback)

    @dp.callback_query(F.data.startswith("comment:"))
    async def comment_cb(callback: CallbackQuery):
        from panels.comment_panel import handle_comment
        await handle_comment(callback)

    @dp.callback_query(F.data.startswith("qr:"))
    async def qr_cb(callback: CallbackQuery):
        from panels.quickreply_panel import handle_qr
        await handle_qr(callback)

    @dp.callback_query(F.data.startswith("spam:"))
    async def spam_cb(callback: CallbackQuery):
        from panels.spam_panel import handle_spam_panel
        await handle_spam_panel(callback)

    @dp.callback_query(F.data.startswith("admin:check_session:"))
    async def check_session_cb(callback: CallbackQuery):
        if not is_main_admin(callback.from_user.id):
            await callback.answer("دسترسی ندارید", show_alert=True)
            return
        sid = int(callback.data.split(":")[-1])
        alive = await clients.is_session_alive(sid)
        await callback.answer("🟢 سشن فعال است" if alive else "🔴 سشن قطع است", show_alert=True)

    # ===== Inline mode (for .پنل via @bot in Saved Messages) =====
    from aiogram.types import InlineQuery
    from panels.main_panel import answer_panel_inline

    @dp.inline_query()
    async def inline_panel(query: InlineQuery):
        await answer_panel_inline(query)

    # Lifecycle
    dp.startup.register(on_startup)
    dp.shutdown.register(on_shutdown)

    logger.info("Bot is starting polling...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Stopped by user")
