"""
TREXY SELF - Main Panel (Dashboard style) — سلف تیرکسی
"""

import html

from aiogram.types import (
    CallbackQuery, Message,
    InlineQuery, InlineQueryResultArticle, InputTextMessageContent,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder
from core.ui import InlineKeyboardButton

from config import settings
from database.db import db
from core.client import clients
from core.callback_utils import edit_callback_message, delete_callback_message


BRAND = "سلف تیرکسی"


async def _uid(telegram_id: int) -> int:
    """Resolve bot-owner id (handles self account callbacks)."""
    return await db.resolve_owner_id(telegram_id)


async def build_status_text(user_id: int) -> str:
    user_id = await _uid(user_id)
    session = await db.get_user_session(user_id)
    sub_text = await db.format_subscription_left(user_id)
    diamonds = await db.get_diamonds(user_id)
    toman = await db.diamonds_to_toman(diamonds)

    self_status = "🔴 خاموش"
    account_name = "اکانت متصل نشده"
    username = "—"
    phone_mask = "—"
    ready_pct = "۰٪"
    connection_status = "قطع"
    on_flag = "OFF"

    if session:
        alive = await clients.is_session_alive(session["id"])
        st = await db.get_session_settings(session["id"])
        connection_status = "متصل" if alive else "قطع"
        if st.get("self_enabled") and alive:
            self_status = "🟢 روشن و آماده"
            ready_pct = "۸۵٪"
            on_flag = "ON"
        elif alive:
            self_status = "🟡 متصل، اما خاموش"
            ready_pct = "۴۰٪"
        else:
            self_status = "🔴 سشن قطع است"

        account_name = session.get("tg_first_name") or "—"
        username = f"@{session['tg_username']}" if session.get("tg_username") else "بدون یوزرنیم"
        phone = session.get("phone") or ""
        if phone and len(phone) > 6:
            phone_mask = phone[:4] + "****" + phone[-2:]
        elif phone:
            phone_mask = phone

    account_name = html.escape(str(account_name))
    username = html.escape(str(username))
    phone_mask = html.escape(str(phone_mask))
    return (
        f"🦖 <b>{BRAND} | داشبورد کنترل حساب</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"📱 <b>شماره:</b> <code>{phone_mask}</code>  <b>({on_flag} · {connection_status})</b>\n"
        f"⚡ <b>وضعیت سلف:</b> {self_status}\n"
        f"📊 <b>آمادگی:</b> <b>{ready_pct}</b>\n"
        f"⭐ <b>اشتراک:</b> <b>{sub_text}</b>\n"
        f"💎 <b>الماس:</b> <b>{diamonds}</b>\n"
        f"👤 <b>اکانت:</b> {account_name}\n"
        f"🔗 <b>شناسه:</b> {username}\n"
        "━━━━━━━━━━━━━━━━━━━━"
    )


async def get_main_keyboard(user_id: int):
    user_id = await _uid(user_id)
    session = await db.get_user_session(user_id)
    has_session = bool(session)
    self_on = False
    if has_session:
        alive = await clients.is_session_alive(session["id"])
        st = await db.get_session_settings(session["id"])
        self_on = bool(st.get("self_enabled")) and alive

    builder = InlineKeyboardBuilder()

    if has_session:
        self_label = "🟢 سلف روشن — کلیک برای خاموش" if self_on else "🔴 سلف خاموش — کلیک برای روشن"
        builder.row(InlineKeyboardButton(text=self_label, callback_data="panel:toggle_self"))
    else:
        builder.row(InlineKeyboardButton(text="📱 اتصال اکانت", callback_data="login:start"))

    builder.row(
        InlineKeyboardButton(text="👤 حساب من", callback_data="panel:my_account"),
        InlineKeyboardButton(text="🤖 اتوماسیون حساب", callback_data="panel:automation"),
    )
    builder.row(
        InlineKeyboardButton(text="🎮 بازی‌ها", callback_data="panel:games"),
        InlineKeyboardButton(text="✨ امکانات", callback_data="panel:features"),
    )
    builder.row(
        InlineKeyboardButton(text="💎 اشتراک", callback_data="panel:subscription"),
        InlineKeyboardButton(text="📖 راهنما و دستورها", callback_data="panel:help"),
    )

    webapp_url = (getattr(settings, "WEBAPP_URL", "") or "").strip()
    if webapp_url:
        try:
            from aiogram.types import WebAppInfo
            builder.row(InlineKeyboardButton(
                text="🌐 مینی‌اپ", web_app=WebAppInfo(url=webapp_url), style=False,
            ))
        except Exception as e:
            from loguru import logger
            logger.warning(f"webapp button skipped: {e}")

    builder.row(InlineKeyboardButton(text="🔄 تازه‌سازی داشبورد", callback_data="panel:home"))
    builder.row(InlineKeyboardButton(text="❌ بستن پنل", callback_data="panel:close"))
    return builder.as_markup()


async def show_main_panel(event: Message | CallbackQuery):
    user_id = await _uid(event.from_user.id)
    text = await build_status_text(user_id)
    keyboard = await get_main_keyboard(user_id)
    diamonds = await db.get_diamonds(user_id)
    if diamonds <= 0:
        warn = (
            "⚠️ <b>الماس ندارید</b> — کاربر دعوت کنید یا الماس خریداری کنید.\n"
            "دکمه‌ها در دسترس‌اند؛ برای روشن ماندن سلف به الماس نیاز دارید.\n\n"
        )
        text = warn + text

    if isinstance(event, CallbackQuery):
        await edit_callback_message(event, text, reply_markup=keyboard)
        await event.answer()
    else:
        try:
            await event.edit_text(text, reply_markup=keyboard)
        except Exception:
            await event.answer(text, reply_markup=keyboard)


async def send_panel_to_chat(chat_id: int, user_id: int) -> bool:
    if not clients.bot:
        return False
    try:
        text = await build_status_text(user_id)
        keyboard = await get_main_keyboard(user_id)
        await clients.bot.send_message(chat_id, text, reply_markup=keyboard)
        return True
    except Exception as e:
        from loguru import logger
        logger.debug(f"send_panel_to_chat failed chat={chat_id}: {e}")
        return False


async def answer_panel_inline(inline_query: InlineQuery):
    """Inline mode so panel can appear with via @bot in Saved Messages / any chat."""
    requester_id = inline_query.from_user.id if inline_query.from_user else None
    if not requester_id:
        await inline_query.answer([], cache_time=1, is_personal=True)
        return
    user_id = await _uid(requester_id)

    text = await build_status_text(user_id)
    keyboard = await get_main_keyboard(user_id)

    # Inline query answers have no chat_id for the outgoing request middleware,
    # so bind their buttons here to the user who requested this panel.
    suffix = f":owner:{requester_id}"
    bound_rows = []
    for row in keyboard.inline_keyboard:
        bound_row = []
        for button in row:
            callback_data = button.callback_data
            if callback_data and ":owner:" not in callback_data:
                candidate = callback_data + suffix
                if len(candidate.encode("utf-8")) <= 64:
                    button = button.model_copy(update={"callback_data": candidate})
            bound_row.append(button)
        bound_rows.append(bound_row)
    keyboard = keyboard.model_copy(update={"inline_keyboard": bound_rows})

    result = InlineQueryResultArticle(
        id="panel",
        title=f"🦖 {BRAND} | باز کردن پنل",
        description="وضعیت حساب و دکمه‌های مدیریت را داخل همین چت بفرست",
        input_message_content=InputTextMessageContent(message_text=text, parse_mode="HTML"),
        reply_markup=keyboard,
    )
    await inline_query.answer([result], cache_time=1, is_personal=True)


async def handle_panel_callbacks(callback: CallbackQuery):
    data = callback.data or ""
    # Strip owner suffix if middleware did not (safety)
    if ":owner:" in data:
        data = data.rsplit(":owner:", 1)[0]
    user_id = await _uid(callback.from_user.id)
    try:
        await _handle_panel_callbacks_inner(callback, data, user_id)
    except Exception as e:
        from loguru import logger
        logger.exception(f"panel callback error data={data!r}: {e}")
        try:
            await callback.answer("خطا در اجرای دکمه. دوباره تلاش کنید.", show_alert=True)
        except Exception:
            pass


async def _handle_panel_callbacks_inner(callback: CallbackQuery, data: str, user_id: int):

    if data == "panel:close":
        await delete_callback_message(callback)
        await callback.answer()
        return

    if data == "panel:home":
        await show_main_panel(callback)
        return

    if data == "panel:toggle_self":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("ابتدا اکانت وصل کنید", show_alert=True)
            return
        st = await db.get_session_settings(session["id"])
        if st.get("self_enabled"):
            await db.update_session_settings(session["id"], self_enabled=0)
            await callback.answer("سلف خاموش شد")
        else:
            has_sub = await db.is_subscription_active(user_id)
            if not has_sub:
                diamonds = await db.get_diamonds(user_id)
                if diamonds < 2:
                    await callback.answer(
                        "الماس کافي نيست (حداقل 2). دعوت کنيد يا الماس بخريد.",
                        show_alert=True,
                    )
                    await show_main_panel(callback)
                    return
                await db.add_diamonds(user_id, -2)
                from datetime import datetime, timezone
                await db.update_session_settings(
                    session["id"],
                    self_enabled=1,
                    last_diamond_charge=datetime.now(timezone.utc).isoformat(),
                )
                left = await db.get_diamonds(user_id)
                await callback.answer(f"سلف روشن شد (-2 الماس | موجودي: {left})")
            else:
                from datetime import datetime, timezone
                await db.update_session_settings(
                    session["id"],
                    self_enabled=1,
                    last_diamond_charge=datetime.now(timezone.utc).isoformat(),
                )
                await callback.answer("سلف روشن شد (با اشتراک فعال)")
        await show_main_panel(callback)
        return

    if data == "panel:disconnect":
        session = await db.get_user_session(user_id)
        if session:
            await clients.stop_user_client(session["id"])
            await db.deactivate_session(session["id"])
            await callback.answer("اکانت با موفقیت قطع شد", show_alert=True)
        await show_main_panel(callback)
        return

    if data == "panel:subscription":
        diamonds = await db.get_diamonds(user_id)
        toman = await db.diamonds_to_toman(diamonds)
        bot_me = await clients.bot.me()
        ref_link = f"https://t.me/{bot_me.username}?start=ref_{user_id}"
        support_id = await db.get_diamond_support_id()
        sub_left = await db.format_subscription_left(user_id)
        has_sub = await db.is_subscription_active(user_id)
        status = "Active" if has_sub else "Inactive"
        text = (
            "<b>💎 اشتراک و الماس</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"<blockquote>📊 وضعیت اشتراک: <b>{status}</b>\n"
            f"⏱ باقی‌مانده: <b>{sub_left}</b>\n"
            f"💠 موجودی الماس: <b>{diamonds}</b>\n"
            f"💵 معادل: <b>{toman:,}</b> تومان</blockquote>\n\n"
            "<b>قوانین مصرف</b>\n"
            "<blockquote>⏱ هر 60 دقیقه روشن بودن سلف: <b>-2</b> الماس\n"
            "✅ با اشتراک فعال: <b>الماس کم نمی‌شود</b>\n"
            "🎁 دعوت موفق (بعد عضویت اجباری): <b>+50</b> الماس\n"
            "📦 1440 الماس برای یک ماه ≈ <b>100.000</b> تومان</blockquote>\n\n"
            f"🔗 لینک دعوت:\n<code>{ref_link}</code>"
        )
        builder = InlineKeyboardBuilder()
        builder.row(
            InlineKeyboardButton(
                text=f"موجودی الماس: {diamonds}",
                callback_data="panel:sub_noop",
                style=False,
            ),
            InlineKeyboardButton(
                text=f"{toman:,} تومان",
                callback_data="panel:sub_noop",
                style=False,
            ),
        )
        if support_id:
            builder.row(
                InlineKeyboardButton(
                    text="🛒 خرید اشتراک",
                    url=f"tg://user?id={support_id}",
                    style="primary",
                ),
                InlineKeyboardButton(
                    text="💎 خرید الماس",
                    url=f"tg://user?id={support_id}",
                    style="success",
                ),
            )
        else:
            builder.row(
                InlineKeyboardButton(text="🛒 خرید اشتراک", callback_data="panel:buy_sub", style="primary")
            )
            builder.row(
                InlineKeyboardButton(
                    text="💎 خرید الماس (تنظیم نشده)",
                    callback_data="panel:sub_noop",
                    style=False,
                )
            )
        builder.row(InlineKeyboardButton(text="🔙 بازگشت", callback_data="panel:home", style="primary"))
        await edit_callback_message(callback, text, reply_markup=builder.as_markup())
        await callback.answer()
        return

    if data == "panel:sub_noop":
        await callback.answer()
        return

    if data == "panel:buy_sub":
        support_id = await db.get_diamond_support_id()
        diamonds = await db.get_diamonds(user_id)
        text = (
            "<b>🛒 خرید اشتراک</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "قیمت ماهانه: <b>100.000 تومان</b>\n"
            "معادل: <b>1440 الماس</b>\n\n"
            f"موجودی فعلی: <b>{diamonds}</b> الماس\n"
            "پرداخت به‌صورت دستی انجام می‌شود."
        )
        builder = InlineKeyboardBuilder()
        if support_id:
            builder.row(
                InlineKeyboardButton(
                    text="💬 ارتباط با پشتیبانی",
                    url=f"tg://user?id={support_id}",
                    style="success",
                )
            )
        else:
            builder.row(
                InlineKeyboardButton(
                    text="پشتیبانی تنظیم نشده",
                    callback_data="panel:sub_noop",
                    style=False,
                )
            )
        builder.row(InlineKeyboardButton(text="🔙 بازگشت", callback_data="panel:subscription", style="primary"))
        await edit_callback_message(callback, text, reply_markup=builder.as_markup())
        await callback.answer()
        return

    if data == "panel:my_account":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانتی متصل نیست", show_alert=True)
            return
        alive = await clients.is_session_alive(session["id"])
        st = await db.get_session_settings(session["id"])
        text = (
            f"<b>👤 حساب متصل</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"✨ نام: <b>{session.get('tg_first_name')}</b>\n"
            f"🔗 یوزرنیم: @{session.get('tg_username') or '—'}\n"
            f"🆔 آیدی: <code>{session.get('tg_user_id')}</code>\n"
            f"{'✅' if alive else '❌'} وضعیت سشن: <b>{'فعال' if alive else 'قطع'}</b>\n"
            f"{'🟢' if st.get('self_enabled') else '🔴'} سلف: <b>{'روشن' if st.get('self_enabled') else 'خاموش'}</b>\n"
            f"{'🕐' if st.get('clock_enabled') else '⏱'} ساعت: <b>{'روشن' if st.get('clock_enabled') else 'خاموش'}</b>\n"
            f"📅 تاریخ اتصال: {session.get('connected_at', '—')}"
        )
        builder = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(text="🔌 قطع اتصال اکانت", callback_data="panel:disconnect"))
        builder.row(InlineKeyboardButton(text="🔙 بازگشت", callback_data="panel:home"))
        await edit_callback_message(callback, text, reply_markup=builder.as_markup())
        await callback.answer()
        return

    if data == "panel:help":
        text = (
            f"<b>📖 راهنمای دستورات {BRAND}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "<b>فعال‌سازی بازی در گروه:</b>\n"
            "• <code>.تیرکسی اینجا</code> ← غرش / roar\n"
            "• <code>.میویی اینجا</code> ← میو\n"
            "• <code>.پیوپیو اینجا</code> ← شلیک\n"
            "• <code>.چیکو اینجا</code> ← پروفیت\n\n"
            "با ارسال مجدد همان دستور، بازی در آن گروه متوقف می‌شود.\n\n"
            "<b>دستورات عمومی (از خود اکانت، هر جا):</b>\n"
            "• <code>.پنل</code> ← باز کردن پنل دکمه‌ای (با via)\n"
            "• <code>.ساعت روشن</code> / <code>.ساعت خاموش</code>\n"
            "• <code>.وضعیت</code> · <code>.راهنما</code>\n"
        )
        builder = InlineKeyboardBuilder()
        builder.button(text="🔙 بازگشت", callback_data="panel:home", style="primary")
        await edit_callback_message(callback, text, reply_markup=builder.as_markup())
        await callback.answer()
        return

    if data == "panel:features":
        text = (
            f"<b>✨ امکانات {BRAND}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "• ساعت روی پروفایل با ۱۶ فونت\n"
            "• تبچی — ارسال خودکار پیام به مقصد\n"
            "• ذخیره خودکار عکس/ویدیو تایم‌دار\n"
            "• پنل دکمه‌ای با <code>.پنل</code> از خود اکانت (via ربات)\n"
        )
        builder = InlineKeyboardBuilder()
        builder.row(
            InlineKeyboardButton(text="🕒 ساعت", callback_data="panel:clock"),
            InlineKeyboardButton(text="📢 تبچی", callback_data="panel:tabchi"),
        )
        builder.row(
            InlineKeyboardButton(text="⏳ ذخیره تایمی", callback_data="panel:ttl_save"),
            InlineKeyboardButton(text="🎁 خرید NFT", callback_data="panel:nft"),
        )
        builder.row(
            InlineKeyboardButton(text="✨ استایل پیام", callback_data="panel:style"),
            InlineKeyboardButton(text="💬 کامنت‌گذار کانال", callback_data="panel:autocomment"),
        )
        builder.row(
            InlineKeyboardButton(text="⚡ پاسخ سریع پیوی", callback_data="panel:quickreply"),
            InlineKeyboardButton(text="📨 اسپم متن", callback_data="panel:spam"),
        )
        builder.row(
            InlineKeyboardButton(text="🗑️ دیلیت چت", callback_data="panel:deletechat"),
        )
        builder.row(InlineKeyboardButton(text="🔙 بازگشت", callback_data="panel:home", style="danger"))
        await edit_callback_message(callback, text, reply_markup=builder.as_markup())
        await callback.answer()
        return

    if data == "panel:autocomment":
        from panels.comment_panel import show_comment_panel
        await show_comment_panel(callback)
        return

    if data == "panel:quickreply":
        from panels.quickreply_panel import show_qr_panel
        await show_qr_panel(callback)
        return

    if data == "panel:spam":
        from panels.spam_panel import show_spam_panel
        await show_spam_panel(callback)
        return

    if data == "panel:deletechat" or data.startswith("delchat:"):
        from panels.deletechat_panel import handle_delchat
        await handle_delchat(callback)
        return

    if data == "panel:tabchi" or data.startswith("tabchi:"):
        from panels.tabchi_panel import handle_tabchi
        await handle_tabchi(callback)
        return

    if data == "panel:style" or data.startswith("style:"):
        from panels.style_panel import handle_style
        await handle_style(callback)
        return

    if data == "panel:nft" or data.startswith("nft:"):
        from panels.nft_panel import handle_nft
        await handle_nft(callback)
        return

    if data == "panel:ttl_save" or data.startswith("ttl:"):
        from panels.ttl_panel import handle_ttl
        await handle_ttl(callback)
        return

    if data == "panel:settings":
        # Compatibility for older cached panels: clock and games now live under Features.
        builder = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(text="✨ مشاهده امکانات", callback_data="panel:features"))
        builder.row(InlineKeyboardButton(text="👤 حساب من", callback_data="panel:my_account"))
        builder.row(InlineKeyboardButton(text="🔙 بازگشت", callback_data="panel:home"))
        await edit_callback_message(
            callback,
            "<b>⚙️ تنظیمات</b>\nساعت و بازی‌ها به بخش «امکانات» منتقل شده‌اند.",
            reply_markup=builder.as_markup(),
        )
        await callback.answer()
        return

    if data == "panel:games":
        from panels.games_panel import show_games_list
        await show_games_list(callback)
        return

    if data == "panel:automation":
        from panels.automation_panel import show_automation
        await show_automation(callback)
        return

    if data == "panel:clock":
        from panels.profile_panel import show_profile_main
        await show_profile_main(callback)
        return

    # Fallback so Telegram does not keep the button spinning
    await callback.answer("این بخش در دسترس نیست یا منقضی شده است.", show_alert=False)
