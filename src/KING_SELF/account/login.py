"""
TREXY SELF - Secure Local Login for Telethon
Run this ONCE from terminal to create the session.
Never send phone code or 2FA password through the management bot.
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError
from loguru import logger
from config import settings


async def interactive_login():
    if not settings.API_ID or not settings.API_HASH:
        print("❌ API_ID و API_HASH در فایل .env تنظیم نشده‌اند.")
        print("از سایت my.telegram.org بگیرید و در .env قرار دهید.")
        return False

    session_file = settings.sessions_path / "trexy_self"
    client = TelegramClient(
        str(session_file),
        settings.API_ID,
        settings.API_HASH,
        device_model="TREXY SELF",
        system_version="Linux",
        app_version=settings.VERSION,
        lang_code="fa",
    )

    await client.connect()

    if await client.is_user_authorized():
        me = await client.get_me()
        print(f"✅ قبلاً لاگین شده‌اید: {me.first_name} (@{me.username}) - ID: {me.id}")
        await client.disconnect()
        return True

    print("=== ورود به اکانت تلگرام (TREXY SELF) ===\n")
    phone = input("شماره تلفن (با کد کشور، مثال +98912...): ").strip()
    await client.send_code_request(phone)

    code = input("کد ورود تلگرام را وارد کنید: ").strip()

    try:
        await client.sign_in(phone, code)
    except SessionPasswordNeededError:
        password = input("رمز دو مرحله‌ای (2FA) را وارد کنید: ").strip()
        await client.sign_in(password=password)

    me = await client.get_me()
    print(f"\n✅ لاگین موفق!\nنام: {me.first_name}\nیوزرنیم: @{me.username}\nشناسه: {me.id}")
    print(f"Session در مسیر زیر ذخیره شد:\n{session_file}.session")
    await client.disconnect()
    return True


if __name__ == "__main__":
    asyncio.run(interactive_login())
