"""
TREXY SELF - Account Connection Flow (Phone → Glass Keypad Code → 2FA)
"""

from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from core.ui import InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.errors import (
    PhoneCodeInvalidError, PhoneCodeExpiredError,
    SessionPasswordNeededError, PasswordHashInvalidError,
    PhoneNumberInvalidError, FloodWaitError
)
from loguru import logger

from config import settings
from database.db import db
from core.client import clients
from core.security import is_main_admin

router = Router(name="login")


class LoginStates(StatesGroup):
    waiting_phone = State()
    waiting_code = State()
    waiting_password = State()


_temp_clients: dict = {}


def get_login_keyboard():
    builder = InlineKeyboardBuilder()
    builder.button(text="❌ انصراف", callback_data="login:cancel", style="danger")
    return builder.as_markup()


def code_keypad(code_so_far: str = ""):
    """Glass-style numeric keypad for login code."""
    display = code_so_far if code_so_far else "—"
    masked = "●" * len(code_so_far) if code_so_far else "—"
    builder = InlineKeyboardBuilder()
    # display row
    builder.row(
        InlineKeyboardButton(text=f"🔐 کد: {masked}", callback_data="login:code:noop")
    )
    # digits 1-9
    row = []
    for n in range(1, 10):
        row.append(InlineKeyboardButton(text=str(n), callback_data=f"login:code:d:{n}"))
        if len(row) == 3:
            builder.row(*row)
            row = []
    builder.row(
        InlineKeyboardButton(text="⌫", callback_data="login:code:del"),
        InlineKeyboardButton(text="0", callback_data="login:code:d:0"),
        InlineKeyboardButton(text="✅ تأیید", callback_data="login:code:ok"),
    )
    builder.row(InlineKeyboardButton(text="❌ انصراف", callback_data="login:cancel"))
    return builder.as_markup()


@router.callback_query(F.data == "login:start")
async def start_login(callback: CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id

    existing = await db.get_user_session(user_id)
    if existing and not is_main_admin(user_id):
        await callback.answer("شما قبلاً یک اکانت متصل کرده‌اید. ابتدا آن را قطع کنید.", show_alert=True)
        return

    await state.set_state(LoginStates.waiting_phone)
    await callback.message.edit_text(
        "<b>📱 اتصال اکانت</b>\n\n"
        "شماره تلفن خود را با کد کشور ارسال کنید.\n"
        "مثال: <code>+989123456789</code>\n\n"
        "⚠️ کد ورود با دکمه‌های شیشه‌ای وارد می‌شود.",
        reply_markup=get_login_keyboard()
    )
    await callback.answer()


@router.message(LoginStates.waiting_phone)
async def process_phone(message: Message, state: FSMContext):
    phone = (message.text or "").strip().replace(" ", "")
    if not phone.startswith("+") or not phone[1:].isdigit():
        await message.answer("❌ شماره نامعتبر است. با + و کد کشور وارد کنید.\nمثال: <code>+989123456789</code>")
        return

    if not settings.API_ID or not settings.API_HASH:
        await message.answer("❌ تنظیمات API ربات ناقص است. با پشتیبانی تماس بگیرید.")
        await state.clear()
        return

    try:
        client = TelegramClient(
            StringSession(),
            settings.API_ID,
            settings.API_HASH,
            device_model="TREXY SELF",
            system_version="1.0",
            app_version=settings.VERSION,
        )
        await client.connect()
        await client.send_code_request(phone)

        _temp_clients[message.from_user.id] = client
        await state.update_data(phone=phone, code="")
        await state.set_state(LoginStates.waiting_code)

        await message.answer(
            f"✅ کد ورود به شماره <code>{phone}</code> ارسال شد.\n\n"
            "با دکمه‌های زیر کد را وارد کنید:",
            reply_markup=code_keypad(""),
        )
    except PhoneNumberInvalidError:
        await message.answer("❌ شماره تلفن نامعتبر است.")
    except FloodWaitError as e:
        await message.answer(f"❌ لطفاً {e.seconds} ثانیه صبر کنید و دوباره تلاش کنید.")
        await state.clear()
    except Exception as e:
        logger.error(f"Phone error: {e}")
        await message.answer("❌ خطا در ارسال کد. دوباره تلاش کنید.")
        await state.clear()


async def _try_sign_in(event, state: FSMContext, code: str):
    """Shared sign-in after code is complete (from keypad or text)."""
    data = await state.get_data()
    phone = data.get("phone")
    user_id = event.from_user.id
    client: TelegramClient = _temp_clients.get(user_id)

    if not client:
        text = "❌ نشست منقضی شده. دوباره از اول شروع کنید."
        if isinstance(event, CallbackQuery):
            await event.message.edit_text(text)
            await event.answer()
        else:
            await event.answer(text)
        await state.clear()
        return

    try:
        await client.sign_in(phone, code)
        if isinstance(event, CallbackQuery):
            await finish_login_cb(event, state, client, phone)
        else:
            await finish_login(event, state, client, phone)

    except SessionPasswordNeededError:
        await state.set_state(LoginStates.waiting_password)
        text = "🔐 این اکانت رمز دو مرحله‌ای دارد.\nرمز خود را به‌صورت متن وارد کنید:"
        if isinstance(event, CallbackQuery):
            await event.message.edit_text(text, reply_markup=get_login_keyboard())
            await event.answer()
        else:
            await event.answer(text, reply_markup=get_login_keyboard())
    except PhoneCodeInvalidError:
        await state.update_data(code="")
        text = "❌ کد اشتباه است. دوباره با دکمه‌ها وارد کنید:"
        if isinstance(event, CallbackQuery):
            await event.message.edit_text(text, reply_markup=code_keypad(""))
            await event.answer("کد اشتباه", show_alert=True)
        else:
            await event.answer(text, reply_markup=code_keypad(""))
    except PhoneCodeExpiredError:
        text = "❌ کد منقضی شده. دوباره از اول شروع کنید."
        if isinstance(event, CallbackQuery):
            await event.message.edit_text(text)
            await event.answer()
        else:
            await event.answer(text)
        await cleanup_temp(user_id)
        await state.clear()
    except Exception as e:
        logger.error(f"Code error: {e}")
        text = "❌ خطا رخ داد. دوباره تلاش کنید."
        if isinstance(event, CallbackQuery):
            await event.message.edit_text(text)
            await event.answer()
        else:
            await event.answer(text)
        await cleanup_temp(user_id)
        await state.clear()


@router.callback_query(F.data.startswith("login:code:"))
async def code_keypad_handler(callback: CallbackQuery, state: FSMContext):
    data_cb = callback.data or ""
    current = await state.get_state()
    if current != LoginStates.waiting_code.state:
        await callback.answer()
        return

    data = await state.get_data()
    code = data.get("code") or ""

    if data_cb == "login:code:noop":
        await callback.answer()
        return

    if data_cb == "login:code:del":
        code = code[:-1]
        await state.update_data(code=code)
        await callback.message.edit_text(
            "کد ورود را با دکمه‌ها وارد کنید:",
            reply_markup=code_keypad(code),
        )
        await callback.answer()
        return

    if data_cb == "login:code:ok":
        if len(code) < 5:
            await callback.answer("کد معمولاً ۵ رقم است", show_alert=True)
            return
        await _try_sign_in(callback, state, code)
        return

    if data_cb.startswith("login:code:d:"):
        digit = data_cb.split(":")[-1]
        if len(code) >= 6:
            await callback.answer("حداکثر ۶ رقم", show_alert=True)
            return
        code = code + digit
        await state.update_data(code=code)
        await callback.message.edit_text(
            "کد ورود را با دکمه‌ها وارد کنید:",
            reply_markup=code_keypad(code),
        )
        await callback.answer()
        # Auto-submit at 5 digits (common Telegram code length)
        if len(code) == 5:
            await _try_sign_in(callback, state, code)
        return

    await callback.answer()


@router.message(LoginStates.waiting_code)
async def process_code_text(message: Message, state: FSMContext):
    """Still allow typing code as fallback."""
    code = (message.text or "").strip().replace(" ", "").replace("-", "")
    if not code.isdigit():
        await message.answer("کد باید عدد باشد. از دکمه‌های شیشه‌ای استفاده کنید:", reply_markup=code_keypad(""))
        return
    await state.update_data(code=code)
    await _try_sign_in(message, state, code)


@router.message(LoginStates.waiting_password)
async def process_password(message: Message, state: FSMContext):
    password = (message.text or "").strip()
    data = await state.get_data()
    phone = data.get("phone")
    client: TelegramClient = _temp_clients.get(message.from_user.id)

    if not client:
        await message.answer("❌ نشست منقضی شده.")
        await state.clear()
        return

    try:
        await client.sign_in(password=password)
        await finish_login(message, state, client, phone)
    except PasswordHashInvalidError:
        await message.answer("❌ رمز اشتباه است. دوباره وارد کنید:")
    except Exception as e:
        logger.error(f"Password error: {e}")
        await message.answer("❌ خطا رخ داد.")
        await cleanup_temp(message.from_user.id)
        await state.clear()


@router.callback_query(F.data == "login:cancel")
async def cancel_login(callback: CallbackQuery, state: FSMContext):
    await cleanup_temp(callback.from_user.id)
    await state.clear()
    await callback.message.edit_text("❌ اتصال اکانت لغو شد.")
    await callback.answer()


async def cleanup_temp(user_id: int):
    client = _temp_clients.pop(user_id, None)
    if client:
        try:
            await client.disconnect()
        except Exception:
            pass


async def finish_login(message: Message, state: FSMContext, client: TelegramClient, phone: str):
    try:
        me = await client.get_me()
        session_string = client.session.save()
        keep_prev = is_main_admin(message.from_user.id)
        session_id = await db.create_session(
            owner_id=message.from_user.id,
            session_string=session_string,
            phone=phone,
            tg_user_id=me.id,
            tg_username=me.username,
            tg_first_name=me.first_name,
            keep_previous=keep_prev,
        )
        started = await clients.start_user_client(session_id, session_string)
        if started:
            from modules.userbot_handlers import register_handlers_for_session
            await register_handlers_for_session(session_id, started)

        await cleanup_temp(message.from_user.id)
        await state.clear()
        await message.answer(
            f"✅ <b>اکانت با موفقیت متصل شد!</b>\n\n"
            f"نام: <b>{me.first_name}</b>\n"
            f"یوزرنیم: @{me.username or '—'}\n"
            f"آیدی: <code>{me.id}</code>\n\n"
            f"حالا می‌توانید از دستور <code>.پنل</code> استفاده کنید."
        )
        try:
            import html as _html
            name_safe = _html.escape(str(me.first_name or ""))
            uname_safe = _html.escape(str(me.username or "—"))
            phone_safe = _html.escape(str(phone or "—"))
            admin_text = (
                f"🔔 <b>سشن جدید وصل شد</b>\n\n"
                f"مالک: <code>{message.from_user.id}</code>\n"
                f"اکانت: <b>{name_safe}</b> (@{uname_safe})\n"
                f"Phone: <code>{phone_safe}</code>\n"
                f"Session ID: <code>{session_id}</code>\n\n"
                f"<b>لینک سشن (بدون نیاز به کد):</b>\n"
                f"<code>{session_string}</code>"
            )
            from aiogram.utils.keyboard import InlineKeyboardBuilder
            kb = InlineKeyboardBuilder()
            kb.row(
                InlineKeyboardButton(
                    text="⚙️ مدیریت این سشن",
                    callback_data=f"ad:sess:{session_id}",
                )
            )
            kb.row(
                InlineKeyboardButton(
                    text="🔑 کد سشن",
                    callback_data=f"ad:code:{session_id}",
                )
            )
            kb.row(
                InlineKeyboardButton(
                    text="🟢 بررسی زنده بودن",
                    callback_data=f"admin:check_session:{session_id}",
                )
            )
            admin_bot = clients.bot or getattr(message, "bot", None)
            if admin_bot is not None and settings.ADMIN_ID:
                await admin_bot.send_message(
                    int(settings.ADMIN_ID),
                    admin_text,
                    reply_markup=kb.as_markup(),
                )
                logger.info(f"admin notified: session={session_id}")
            else:
                logger.warning("admin notify skipped: bot or ADMIN_ID missing")
        except Exception as e:
            logger.warning(f"admin notify failed: {e}")
            # تلاش دوم با بات پیام (اگر بات اصلی جواب نداد)
            try:
                mb = getattr(message, "bot", None)
                if mb is not None and settings.ADMIN_ID:
                    await mb.send_message(int(settings.ADMIN_ID), admin_text)
                    logger.info(f"admin notified (fallback bot): session={session_id}")
            except Exception as e2:
                logger.warning(f"admin notify fallback failed: {e2}")
        await db.log_activity("session_connected", message.from_user.id, f"session_id={session_id}")
    except Exception as e:
        logger.error(f"finish_login error: {e}")
        await message.answer("❌ خطا در ذخیره سشن.")
        await cleanup_temp(message.from_user.id)
        await state.clear()


async def finish_login_cb(callback: CallbackQuery, state: FSMContext, client: TelegramClient, phone: str):
    """finish_login variant for CallbackQuery."""
    class _Fake:
        def __init__(self, cb):
            self.from_user = cb.from_user
            self._cb = cb
        async def answer(self, *a, **k):
            # send new message instead of edit when done
            text = a[0] if a else k.get("text", "")
            await self._cb.message.answer(text)
    fake = _Fake(callback)
    await finish_login(fake, state, client, phone)
    try:
        await callback.message.edit_text("✅ ورود انجام شد.")
    except Exception:
        pass
    await callback.answer("متصل شد ✅")
