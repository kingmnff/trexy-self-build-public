"""TREXY SELF - «گرفتن CCT» (باز کردن مینی‌اپ @CCT_MARKETPLACE_BOT با اکانت سلف).

روش کار: به ربات CCT پیام /start می‌دهیم، تا یک دقیقه منتظر منوی تبلیغی‌اش
می‌مانیم، اولین دکمهٔ وب‌اپ (مینی‌اپ) را پیدا می‌کنیم و با RequestWebViewRequest
بازش می‌کنیم. کلیک‌های داخل خودِ مینی‌اپ (Gate / دایره / WATCH AD) در WebView
تلگرام انجام می‌شود و از سمت سلف‌بوت قابل زدن نیست.
"""
from __future__ import annotations

import asyncio
import time

from loguru import logger

from core.client import clients

CCT_BOT = "CCT_MARKETPLACE_BOT"


async def run_cct_claim(session_id: int) -> str:
    client = clients.get_client(session_id)
    if not client:
        return "اکانت وصل نیست"
    try:
        bot = await client.get_entity(CCT_BOT)
    except Exception as e:
        logger.warning(f"cct: entity error {e}")
        return f"ربات CCT پیدا نشد: {e}"

    try:
        await client.send_message(bot, "/start")
    except Exception as e:
        logger.warning(f"cct: /start failed {e}")

    url = None
    deadline = time.time() + 90          # منوی ربات تبلیغی تا یک دقیقه ممکن است دیر بیاید
    while time.time() < deadline and not url:
        await asyncio.sleep(3)
        try:
            async for m in client.iter_messages(bot, limit=6):
                if m.out or not getattr(m, "reply_markup", None):
                    continue
                rows = getattr(m.reply_markup, "rows", None) or []
                for row in rows:
                    for b in getattr(row, "buttons", []) or []:
                        u = getattr(b, "url", None)
                        if u:
                            url = u
                            break
                    if url:
                        break
                if url:
                    break
        except Exception as e:
            logger.debug(f"cct: wait menu {e}")

    if not url:
        return "دکمهٔ مینی‌اپ CCT پیدا نشد"

    try:
        from telethon.tl.functions.messages import RequestWebViewRequest
        await client(RequestWebViewRequest(
            peer=bot,
            bot=bot,
            platform="android",
            from_bot_menu=False,
            url=url,
            start_param="",
        ))
        logger.success("cct: mini app opened")
        return "مینی‌اپ CCT باز شد"
    except Exception as e:
        logger.warning(f"cct: RequestWebView failed {e}")
        return f"باز کردن مینی‌اپ ناموفق: {e}"
