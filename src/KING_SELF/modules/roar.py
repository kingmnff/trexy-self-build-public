"""
TREXY SELF - Roar (غرش) Module
Periodic message sending capability.
"""

from loguru import logger
from database.db import db
from core.client import clients


async def do_roar():
    """Execute one roar action (placeholder - can be customized)."""
    if not clients.is_user_connected or not clients.user_client:
        return

    config = await db.get_module_config("roar")
    target = config.get("target_chat")  # can be None = saved messages or specific
    text = config.get("text", "🔥 غرش!")

    try:
        if target:
            await clients.user_client.send_message(target, text)
        else:
            # Send to saved messages by default
            await clients.user_client.send_message("me", text)
        logger.debug("Roar executed")
    except Exception as e:
        logger.error(f"Roar failed: {e}")


async def enable_roar(interval_seconds: int, text: str = "🔥 غرش!"):
    from scheduler.tasks import scheduler

    await db.set_module_enabled("roar", True)
    await db.set_module_config("roar", {"text": text, "interval": interval_seconds})
    await scheduler.add_or_update_task(
        task_id="roar",
        task_type="roar",
        interval_seconds=max(30, interval_seconds),
        start_immediately=False,
    )
    logger.info(f"Roar enabled every {interval_seconds}s")


async def disable_roar():
    from scheduler.tasks import scheduler
    await db.set_module_enabled("roar", False)
    await scheduler.stop_task("roar")
    logger.info("Roar disabled")
