"""
TREXY SELF - Account automation: always-online + fake typing activity
"""

import random
from loguru import logger
from database.db import db
from core.client import clients


async def run_always_online():
    """Keep enabled sessions appearing online."""
    sessions = await db.get_all_active_sessions()
    for sess in sessions:
        try:
            sid = sess["id"]
            st = await db.get_session_settings(sid)
            if not st.get("self_enabled") or not st.get("always_online"):
                continue
            client = clients.get_client(sid)
            if not client:
                continue
            from telethon.tl.functions.account import UpdateStatusRequest
            await client(UpdateStatusRequest(offline=False))
        except Exception as e:
            logger.debug(f"always_online session {sess['id']}: {e}")


async def run_fake_activity():
    """
    Show typing indicator in a random recent dialog without sending any message.
    Purely cosmetic — no text is written or sent.
    """
    sessions = await db.get_all_active_sessions()
    for sess in sessions:
        try:
            sid = sess["id"]
            st = await db.get_session_settings(sid)
            if not st.get("self_enabled") or not st.get("fake_activity"):
                continue
            client = clients.get_client(sid)
            if not client:
                continue

            # Prefer chats where a game is active; else random recent dialog
            targets = []
            tasks = await db.get_active_game_tasks(sid)
            for t in tasks:
                targets.append(t["chat_id"])

            if not targets:
                dialogs = await client.get_dialogs(limit=15)
                for d in dialogs:
                    if d.is_user or d.is_group or d.is_channel:
                        # skip self / bots roughly
                        targets.append(d.id)

            if not targets:
                continue

            peer = random.choice(targets)
            from telethon.tl.functions.messages import SetTypingRequest
            from telethon.tl.types import SendMessageTypingAction
            await client(SetTypingRequest(peer, SendMessageTypingAction()))
            logger.debug(f"Fake typing session {sid} → {peer}")
        except Exception as e:
            logger.debug(f"fake_activity session {sess['id']}: {e}")
