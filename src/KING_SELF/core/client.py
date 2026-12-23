"""
TREXY SELF - Multi-user Client Manager
Manages Aiogram Bot + multiple Telethon user clients.
"""

from typing import Dict, Optional
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from telethon import TelegramClient
from telethon.sessions import StringSession
from loguru import logger
import asyncio

from config import settings


class ClientManager:
    def __init__(self):
        self.bot: Optional[Bot] = None
        self.dp: Optional[Dispatcher] = None
        # session_id → TelegramClient
        self.user_clients: Dict[int, TelegramClient] = {}
        self._lock = asyncio.Lock()

    def init_bot(self) -> tuple[Bot, Dispatcher]:
        if not settings.BOT_TOKEN:
            raise ValueError("BOT_TOKEN is not set")
        self.bot = Bot(
            token=settings.BOT_TOKEN,
            default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        )
        self.dp = Dispatcher()

        # Apply saved premium-emoji mappings to outgoing bot messages/captions.
        from modules.premium_emoji import premium_emoji_middleware
        self.bot.session.middleware.register(premium_emoji_middleware)

        logger.info("Aiogram Bot initialized")
        return self.bot, self.dp

    async def start_user_client(self, session_id: int, session_string: str) -> Optional[TelegramClient]:
        """Start a Telethon client for a specific session."""
        async with self._lock:
            if session_id in self.user_clients:
                client = self.user_clients[session_id]
                if client.is_connected():
                    return client
                try:
                    await client.disconnect()
                except Exception:
                    pass

            if not settings.API_ID or not settings.API_HASH:
                logger.error("API_ID / API_HASH not configured")
                return None

            client = TelegramClient(
                StringSession(session_string),
                settings.API_ID,
                settings.API_HASH,
                device_model="TREXY SELF",
                system_version="1.0",
                app_version=settings.VERSION,
                lang_code="fa",
                sequential_updates=True,  # fewer concurrent update tasks / lower thread pressure
                flood_sleep_threshold=60,
            )

            try:
                await client.connect()
                if not await client.is_user_authorized():
                    logger.warning(f"Session {session_id} is not authorized")
                    await client.disconnect()
                    return None

                self.user_clients[session_id] = client
                me = await client.get_me()
                logger.success(f"Session {session_id} connected as {me.first_name} (@{me.username})")
                return client
            except Exception as e:
                logger.error(f"Failed to start session {session_id}: {e}")
                return None

    async def stop_user_client(self, session_id: int):
        async with self._lock:
            client = self.user_clients.pop(session_id, None)
            if client:
                try:
                    await client.disconnect()
                except Exception:
                    pass
                logger.info(f"Session {session_id} disconnected")

    def get_client(self, session_id: int) -> Optional[TelegramClient]:
        return self.user_clients.get(session_id)

    async def is_session_alive(self, session_id: int) -> bool:
        client = self.get_client(session_id)
        if not client:
            return False
        try:
            if not client.is_connected():
                await client.connect()
            return await client.is_user_authorized()
        except Exception:
            return False

    async def stop_all(self):
        for sid in list(self.user_clients.keys()):
            await self.stop_user_client(sid)


clients = ClientManager()
