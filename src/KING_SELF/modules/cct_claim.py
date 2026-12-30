"""TREXY SELF - «گرفتن CCT» (بررسی مینی‌اپ @CCT_MARKETPLACE_BOT با اکانت سلف).

این ماژول فقط کشف و تحلیل است: به ربات /start می‌دهیم، دکمهٔ مینی‌اپ را پیدا
می‌کنیم، RequestWebViewRequest را می‌زنیم و نتیجهٔ کامل (URL و query_id) را
از طریق modules.miniapp_probe دریافت و تحلیل می‌کنیم. هیچ Gate/Spin/تبلیغی
اجرا نمی‌شود و مقدار tgWebAppData در لاگ چاپ نمی‌شود.
"""
from __future__ import annotations

from loguru import logger

from modules.miniapp_probe import CCT_BOT, probe_miniapp, summarize_report


async def run_cct_claim(session_id: int) -> str:
    try:
        report = await probe_miniapp(session_id, CCT_BOT, wait_seconds=90)
        return summarize_report(report)
    except Exception as e:
        logger.warning(f"cct probe failed: {type(e).__name__}: {e}")
        return f"بررسی مینی‌اپ CCT ناموفق بود: {type(e).__name__}"
