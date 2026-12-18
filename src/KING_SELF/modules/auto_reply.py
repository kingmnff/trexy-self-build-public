"""
TREXY SELF - Auto Reply Module (Basic)
"""

from loguru import logger
from database.db import db
from core.client import clients


async def handle_incoming_message(event):
    """
    This will be connected to Telethon events later.
    For now it's a placeholder that can be expanded.
    """
    if not await db.is_module_enabled("auto_reply"):
        return

    config = await db.get_module_config("auto_reply")
    # Future: match keywords, reply with templates, etc.
    pass


async def enable_auto_reply():
    await db.set_module_enabled("auto_reply", True)
    logger.info("Auto-reply enabled")


async def disable_auto_reply():
    await db.set_module_enabled("auto_reply", False)
    logger.info("Auto-reply disabled")
