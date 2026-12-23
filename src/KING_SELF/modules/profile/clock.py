"""
TREXY SELF - Profile Clock Module
Updates the account first_name with current time using selected font.
"""

from datetime import datetime
from loguru import logger

from core.client import clients
from database.db import db
from modules.profile.fonts import apply_font


async def update_profile_clock():
    """Main job: update Telegram profile name with current time."""
    if not clients.is_user_connected or not clients.user_client:
        return

    try:
        profile = await db.get_profile()
        if not int(profile.get("clock_enabled") or 0):
            return

        me = await clients.user_client.get_me()
        if not me:
            return

        # Base name (prefer original backup)
        base_name = (profile.get("original_first_name") or me.first_name or "User").strip()

        # Remove previous time if present (simple heuristic)
        if ":" in base_name:
            parts = base_name.rsplit(" ", 1)
            if len(parts) == 2 and ":" in parts[1] and len(parts[1]) <= 8:
                base_name = parts[0].strip()

        font_id = int(profile.get("font_id") or 0)
        template = profile.get("clock_template") or "{name} {time}"

        now = datetime.now().strftime("%H:%M")
        styled_name = apply_font(base_name, font_id)
        styled_time = apply_font(now, font_id)

        new_first_name = template.format(name=styled_name, time=styled_time)
        new_first_name = new_first_name[:64]  # Telegram limit

        if me.first_name != new_first_name:
            from telethon.tl.functions.account import UpdateProfileRequest
            await clients.user_client(UpdateProfileRequest(first_name=new_first_name))
            logger.debug(f"Profile clock updated → {new_first_name}")

    except Exception as e:
        logger.error(f"Profile clock update failed: {e}")


async def enable_clock(interval_seconds: int = 60):
    """Enable clock and schedule it."""
    from scheduler.tasks import scheduler

    if clients.is_user_connected and clients.user_client:
        me = await clients.user_client.get_me()
        profile = await db.get_profile()
        if me and not profile.get("original_first_name"):
            await db.update_profile(original_first_name=me.first_name or "")

    await db.update_profile(clock_enabled=1, update_interval=interval_seconds)
    await db.set_module_enabled("profile_clock", True)

    await scheduler.add_or_update_task(
        task_id="profile_clock",
        task_type="profile_clock",
        interval_seconds=max(30, interval_seconds),  # minimum 30s for safety
        start_immediately=True,
    )
    logger.info(f"Profile clock enabled (every {interval_seconds}s)")


async def disable_clock(restore_name: bool = True):
    """Disable clock and optionally restore original name."""
    from scheduler.tasks import scheduler

    await db.update_profile(clock_enabled=0)
    await db.set_module_enabled("profile_clock", False)
    await scheduler.stop_task("profile_clock")

    if restore_name and clients.is_user_connected and clients.user_client:
        profile = await db.get_profile()
        original = profile.get("original_first_name")
        if original:
            try:
                from telethon.tl.functions.account import UpdateProfileRequest
                await clients.user_client(UpdateProfileRequest(first_name=original))
                logger.info("Original name restored")
            except Exception as e:
                logger.error(f"Failed to restore name: {e}")

    logger.info("Profile clock disabled")
