"""
TREXY SELF - Admin Commands & Panel (/ad)
"""

from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.filters import Command
from aiogram.utils.keyboard import InlineKeyboardBuilder
from core.ui import InlineKeyboardButton
from loguru import logger

from config import settings
from database.db import db

_admin_draft = {}

from core.security import is_main_admin
from core.client import clients

router = Router(name="admin")

_nft_access_pending: dict[int, str] = {}


def _admin_only(user_id) -> bool:
    return is_main_admin(user_id)


# ========== /ad  /admin ==========

@router.message(Command("ad", "admin"))
async def cmd_admin(message: Message):
    if not _admin_only(message.from_user.id):
        await message.answer("⛔️ فقط ادمین اصلی به پنل ادمین دسترسی دارد.")
        return
    try:
        await show_admin_panel(message)
    except Exception as e:
        logger.exception("show_admin_panel failed")
        await message.answer(f"❌ خطا در نمایش پنل ادمین:\n<code>{e}</code>")


async def show_admin_panel(event: Message | CallbackQuery):
    import aiosqlite
    async with aiosqlite.connect(db.db_path) as conn:
        cur = await conn.execute("SELECT COUNT(*) FROM users")
        users_count = (await cur.fetchone())[0]
        cur = await conn.execute("SELECT COUNT(*) FROM user_sessions WHERE is_active = 1")
        sessions_count = (await cur.fetchone())[0]
        cur = await conn.execute("SELECT COUNT(*) FROM game_tasks WHERE is_active = 1")
        games_count = (await cur.fetchone())[0]

    text = (
        "<b>🛠 پنل ادمین TREXY SELF</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"👥 کاربران: <b>{users_count}</b>\n"
        f"🔌 سشن فعال: <b>{sessions_count}</b>\n"
        f"🎮 بازی فعال: <b>{games_count}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━"
    )

    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="📋 سلف‌های فعال", callback_data="ad:sessions"),
        InlineKeyboardButton(text="👤 مدیریت کاربر", callback_data="ad:user_menu"),
    )
    builder.row(
        InlineKeyboardButton(text="💎 دادن اشتراک", callback_data="ad:sub_menu"),
        InlineKeyboardButton(text="💠 دادن الماس", callback_data="ad:give_diamonds"),
        InlineKeyboardButton(text="📊 آمار", callback_data="ad:stats"),
    )
    builder.row(
        InlineKeyboardButton(text="⏱ تایم اشتراک پیش‌فرض", callback_data="ad:default_sub"),
        InlineKeyboardButton(text="📊 صفحه الماس کاربران", callback_data="ad:page2"),
        InlineKeyboardButton(text="👤 آیدی پشتیبانی الماس", callback_data="ad:set_support"),
    )
    builder.row(
        InlineKeyboardButton(text="⬆️ ارتقا کاربر", callback_data="ad:nft_access"),
    )
    builder.row(
        InlineKeyboardButton(text="📢 پیام همگانی", callback_data="ad:broadcast_help"),
        InlineKeyboardButton(text="🔗 اداجباری", callback_data="ad:force_help"),
    )
    builder.row(
        InlineKeyboardButton(text="❌ بستن", callback_data="ad:close"),
    )

    if isinstance(event, CallbackQuery):
        await event.message.edit_text(text, reply_markup=builder.as_markup())
        await event.answer()
    else:
        await event.answer(text, reply_markup=builder.as_markup())


@router.callback_query(F.data.startswith("ad:"))
async def admin_callbacks(callback: CallbackQuery):
    if not _admin_only(callback.from_user.id):
        await callback.answer("دسترسی ندارید", show_alert=True)
        return

    data = callback.data or ""

    if data == "ad:close":
        try:
            await callback.message.delete()
        except Exception:
            pass
        await callback.answer()
        return

    if data == "ad:home" or data == "ad:back_main":
        await show_admin_panel(callback)
        return

    if data == "ad:page2":
        users = await db.list_users_by_diamonds(40)
        lines_txt = ["<b>📊 موجودی الماس کاربران</b>", "━━━━━━━━━━━━━━━━━━━━", ""]
        for i_u, u in enumerate(users, 1):
            un = f"@{u['username']}" if u.get("username") else str(u["user_id"])
            lines_txt.append(f"{i_u}. {un} — <b>{int(u.get('diamonds') or 0)}</b> 💠")
        if not users:
            lines_txt.append("کاربری نیست.")
        lines_txt.append("")
        lines_txt.append("برای جستجو از دکمه زیر استفاده کن.")
        builder = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(text="🔍 سرچ یوزرنیم", callback_data="ad:search_user"))
        builder.row(InlineKeyboardButton(text="🔙 پنل ادمین", callback_data="ad:home"))
        await callback.message.edit_text("\n".join(lines_txt), reply_markup=builder.as_markup())
        await callback.answer()
        return

    if data == "ad:search_user":
        _admin_draft[callback.from_user.id] = {"step": "search_user"}
        await callback.message.answer("یوزرنیم کاربر را بفرست (مثلاً @user):\n/cancel برای لغو")
        await callback.answer()
        return

    if data == "ad:set_support":
        _admin_draft[callback.from_user.id] = {"step": "set_support"}
        cur = await db.get_diamond_support_id()
        await callback.message.answer(
            f"آیدی عددی پشتیبانی (خرید الماس و اشتراک) را بفرست.\nفعلی: <code>{cur or '—'}</code>\n/cancel برای لغو"
        )
        await callback.answer()
        return

    if data == "ad:give_diamonds":
        _admin_draft[callback.from_user.id] = {"step": "give_diamonds_user"}
        await callback.message.answer(
            "آیدی عددی یا @یوزرنیم گیرنده الماس را بفرست:\n/cancel برای لغو"
        )
        await callback.answer()
        return

    if data == "ad:stats":
        import aiosqlite
        async with aiosqlite.connect(db.db_path) as conn:
            cur = await conn.execute("SELECT COUNT(*) FROM users")
            users_count = (await cur.fetchone())[0]
            cur = await conn.execute("SELECT COUNT(*) FROM user_sessions WHERE is_active = 1")
            sessions_count = (await cur.fetchone())[0]
            cur = await conn.execute("SELECT COUNT(*) FROM game_tasks WHERE is_active = 1")
            games_count = (await cur.fetchone())[0]
        text = (
            f"<b>📊 آمار</b>\n\n"
            f"کاربران: <b>{users_count}</b>\n"
            f"سشن فعال: <b>{sessions_count}</b>\n"
            f"بازی فعال: <b>{games_count}</b>"
        )
        builder = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(text="🔙 بازگشت", callback_data="ad:home"))
        await callback.message.edit_text(text, reply_markup=builder.as_markup())
        await callback.answer()
        return

    if data.startswith("ad:code:"):
        sid = int(data.split(":")[-1])
        s = await db.get_session_by_id(sid)
        if not s:
            await callback.answer("سشن پیدا نشد", show_alert=True)
            return
        import html as _html
        sess_str = _html.escape(s.get("session_string") or "")
        text = (
            f"<b>🔑 کد سشن #{sid}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"اکانت: <b>{_html.escape(str(s.get('tg_first_name') or '—'))}</b>\n"
            f"یوزرنیم: @{_html.escape(str(s.get('tg_username') or '—'))}\n"
            f"شماره: <code>{_html.escape(str(s.get('phone') or '—'))}</code>\n\n"
            f"<b>Session String:</b>\n"
            f"<code>{sess_str}</code>"
        )
        builder = InlineKeyboardBuilder()
        builder.row(
            InlineKeyboardButton(
                text="🔙 برگشت به تنظیمات سشن", callback_data=f"ad:sess:{sid}"
            )
        )
        await callback.message.edit_text(text, reply_markup=builder.as_markup())
        await callback.answer()
        return

    if data == "ad:sessions":
        sessions = await db.get_all_active_sessions()
        text = (
            "<b>📋 سلف‌های فعال</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "روی هر اکانت بزن تا تنظیمات همان سلف را تغییر بدهی.\n"
            "هر اکانت سلف مستقل دارد.\n"
        )
        builder = InlineKeyboardBuilder()
        builder.row(
            InlineKeyboardButton(text="➕ افزودن سلف جدید", callback_data="ad:add_self")
        )
        if not sessions:
            text += "\nهنوز سلف فعالی ثبت نشده."
        else:
            for s in sessions[:40]:
                st = await db.get_session_settings(s["id"])
                alive = await clients.is_session_alive(s["id"])
                self_on = bool(st.get("self_enabled")) and alive
                status = "🟢" if self_on else ("🟡" if alive else "🔴")
                name = s.get("tg_first_name") or "—"
                uname = s.get("tg_username") or "—"
                phone = s.get("phone") or "—"
                # نام اکانت روی دکمه اصلی
                label = f"{status} {name} (@{uname})"
                builder.row(
                    InlineKeyboardButton(
                        text=label,
                        callback_data=f"ad:sess:{s['id']}"
                    )
                )
                # زیر پایین‌تر: اطلاعات سشن
                sess_label = f"    ↳ سشن #{s['id']} · {phone} · owner:{s['owner_id']}"
                builder.row(
                    InlineKeyboardButton(
                        text=sess_label,
                        callback_data=f"ad:sess:{s['id']}"
                    )
                )
        builder.row(InlineKeyboardButton(text="🔙 بازگشت", callback_data="ad:home"))
        await callback.message.edit_text(text, reply_markup=builder.as_markup())
        await callback.answer()
        return

    if data == "ad:add_self":
        text = (
            "<b>➕ افزودن سلف جدید</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "برای اتصال اکانت جدید (ادمین می‌تواند چند اکانت همزمان داشته باشد):\n\n"
            "۱. دکمه زیر را بزن\n"
            "۲. شماره را با + وارد کن\n"
            "۳. کد و در صورت نیاز رمز دو مرحله‌ای\n\n"
            "بعد از اتصال، سلف جدید در لیست ظاهر می‌شود و تنظیماتش جداست."
        )
        builder = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(text="📱 شروع اتصال اکانت", callback_data="login:start"))
        builder.row(InlineKeyboardButton(text="🔙 لیست سلف‌ها", callback_data="ad:sessions"))
        await callback.message.edit_text(text, reply_markup=builder.as_markup())
        await callback.answer()
        return

    if data.startswith("ad:sess:"):
        sid = int(data.split(":")[-1])
        s = await db.get_session_by_id(sid)
        if not s:
            await callback.answer("سشن پیدا نشد", show_alert=True)
            return
        st = await db.get_session_settings(sid)
        alive = await clients.is_session_alive(sid)
        days = await db.get_subscription_days_left(s["owner_id"])
        phone = s.get("phone") or "—"
        sess_str = (s.get("session_string") or "")
        sess_preview = (sess_str[:24] + "…") if len(sess_str) > 28 else sess_str
        text = (
            f"<b>تنظیمات سلف #{sid}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"نام: <b>{s.get('tg_first_name')}</b>\n"
            f"یوزرنیم: @{s.get('tg_username') or '—'}\n"
            f"شماره: <code>{phone}</code>\n"
            f"مالک (user_id): <code>{s['owner_id']}</code>\n"
            f"سشن: {'🟢 زنده' if alive else '🔴 قطع'}\n"
            f"سلف: {'🟢 روشن' if st.get('self_enabled') else '🔴 خاموش'}\n"
            f"ساعت: {'🟢' if st.get('clock_enabled') else '🔴'}\n"
            f"اشتراک مالک: <b>{days}</b> روز\n"
            f"متن غرش: <code>{st.get('roar_text') or 'غرش'}</code>\n\n"
            f"<b>لینک سشن (بدون کد):</b>\n"
            f"<code>{sess_str}</code>"
        )
        builder = InlineKeyboardBuilder()
        toggle_label = "🔴 خاموش کردن سلف" if st.get("self_enabled") else "🟢 روشن کردن سلف"
        builder.row(
            InlineKeyboardButton(text=toggle_label, callback_data=f"ad:toggle_self:{sid}")
        )
        builder.row(
            InlineKeyboardButton(text="🔑 کد سشن", callback_data=f"ad:code:{sid}"),
            InlineKeyboardButton(text="🟢 بررسی زنده بودن", callback_data=f"admin:check_session:{sid}"),
        )
        builder.row(
            InlineKeyboardButton(text="💎 +۷ روز اشتراک", callback_data=f"ad:addsub:{s['owner_id']}:7"),
            InlineKeyboardButton(text="💎 +۳۰ روز", callback_data=f"ad:addsub:{s['owner_id']}:30"),
        )
        builder.row(
            InlineKeyboardButton(text="🔌 قطع سشن", callback_data=f"ad:kill:{sid}"),
        )
        builder.row(
            InlineKeyboardButton(text="🔙 لیست سلف‌ها", callback_data="ad:sessions"),
            InlineKeyboardButton(text="🏠 منوی ادمین", callback_data="ad:home"),
        )
        await callback.message.edit_text(text, reply_markup=builder.as_markup())
        await callback.answer()
        return

    if data.startswith("ad:toggle_self:"):
        sid = int(data.split(":")[-1])
        st = await db.get_session_settings(sid)
        new_val = 0 if st.get("self_enabled") else 1
        await db.update_session_settings(sid, self_enabled=new_val)
        await callback.answer("✅ سلف روشن شد" if new_val else "🔴 سلف خاموش شد")
        callback.data = f"ad:sess:{sid}"
        await admin_callbacks(callback)
        return

    if data.startswith("ad:addsub:"):
        # ad:addsub:USER_ID:DAYS
        parts = data.split(":")
        uid = int(parts[2])
        days = int(parts[3])
        await db.get_or_create_user(uid)
        await db.add_subscription_days(uid, days)
        left = await db.get_subscription_days_left(uid)
        await callback.answer(f"+{days} روز → باقی‌مانده: {left}", show_alert=True)
        return

    if data.startswith("ad:kill:"):
        sid = int(data.split(":")[-1])
        await clients.stop_user_client(sid)
        await db.deactivate_session(sid)
        await callback.answer("سشن قطع شد", show_alert=True)
        callback.data = "ad:sessions"
        await admin_callbacks(callback)
        return

    if data == "ad:user_menu":
        text = (
            "<b>👤 مدیریت کاربر</b>\n\n"
            "برای دادن اشتراک یا مدیریت، یکی از روش‌ها:\n"
            "• از «سلف‌های فعال» کاربر را انتخاب کن\n"
            "• یا دستور:\n"
            "<code>/addsub USER_ID DAYS</code>\n"
            "مثال: <code>/addsub 123456789 30</code>"
        )
        builder = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(text="📋 سلف‌های فعال", callback_data="ad:sessions"))
        builder.row(InlineKeyboardButton(text="🔙 بازگشت", callback_data="ad:home"))
        await callback.message.edit_text(text, reply_markup=builder.as_markup())
        await callback.answer()
        return

    if data == "ad:sub_menu":
        text = (
            "<b>💎 دادن اشتراک</b>\n\n"
            "دستور:\n"
            "<code>/addsub USER_ID DAYS</code>\n\n"
            "یا از لیست سلف‌های فعال روی کاربر بزن و دکمه +۷ / +۳۰ را بزن.\n"
            "برای نامحدود: <code>/addsub USER_ID 666</code>"
        )
        builder = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(text="📋 سلف‌های فعال", callback_data="ad:sessions"))
        builder.row(InlineKeyboardButton(text="🔙 بازگشت", callback_data="ad:home"))
        await callback.message.edit_text(text, reply_markup=builder.as_markup())
        await callback.answer()
        return

    if data == "ad:default_sub":
        current = await db.get_default_sub_days()
        cur_label = "نامحدود" if current == 666 else f"{current} روز"
        text = (
            "<b>⏱ تایم اشتراک پیش‌فرض کاربران جدید</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"مقدار فعلی: <b>{cur_label}</b>\n\n"
            "برای تغییر، دستور زیر را بفرست:\n"
            "<code>/setdefaultsub DAYS</code>\n\n"
            "مثال‌ها:\n"
            "• <code>/setdefaultsub 7</code> → ۷ روز\n"
            "• <code>/setdefaultsub 30</code> → ۳۰ روز\n"
            "• <code>/setdefaultsub 666</code> → نامحدود"
        )
        builder = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(text="🔙 بازگشت", callback_data="ad:home"))
        await callback.message.edit_text(text, reply_markup=builder.as_markup())
        await callback.answer()
        return

    
    if data == "ad:nft_access":
        text = (
            "<b>⬆️ ارتقا کاربر</b>\n\n"
            "با فعال‌سازی، این بخش‌ها برای کاربر باز می‌شود:\n"
            "• 🎁 خرید NFT / گیفت\n"
            "• ⏳ ذخیره تایمی\n\n"
            "دکمه زیر را بزن یا دستور بفرست:\n"
            "<code>/nftaccess @username on</code>\n"
            "<code>/nftaccess 123456789 off</code>"
        )
        builder = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(text="➕ دادن / گرفتن دسترسی", callback_data="ad:nft_access_start"))
        builder.row(InlineKeyboardButton(text="🔙 بازگشت", callback_data="ad:home"))
        await callback.message.edit_text(text, reply_markup=builder.as_markup())
        await callback.answer()
        return

    if data == "ad:nft_access_start":
        _nft_access_pending[callback.from_user.id] = "await_user"
        await callback.message.answer(
            "آیدی عددی یا @یوزرنیم کاربر را بفرست:\n(لغو: /cancel)"
        )
        await callback.answer()
        return

    if data == "ad:broadcast_help":
        text = (
            "<b>📢 پیام همگانی</b>\n\n"
            "دستور:\n"
            "<code>/broadcast متن پیام</code>\n\n"
            "پیام به همه کاربران ربات ارسال می‌شود."
        )
        builder = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(text="🔙 بازگشت", callback_data="ad:home"))
        await callback.message.edit_text(text, reply_markup=builder.as_markup())
        await callback.answer()
        return

    if data == "ad:force_help":
        text = (
            "<b>🔗 اداجباری</b>\n\n"
            "<code>/addforce</code> — ریپلای روی فوروارد کانال یا لینک\n"
            "<code>/listforce</code>\n"
            "<code>/delforce CHAT_ID</code>"
        )
        builder = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(text="🔙 بازگشت", callback_data="ad:home"))
        await callback.message.edit_text(text, reply_markup=builder.as_markup())
        await callback.answer()
        return

    await callback.answer()


# ========== Text commands kept ==========

@router.message(Command("listforce"))
async def cmd_listforce(message: Message):
    if not _admin_only(message.from_user.id):
        return
    items = await db.get_forced_joins()
    if not items:
        await message.answer("هیچ اداجباری فعالی وجود ندارد.")
        return
    text = "<b>📋 لیست اداجباری‌ها:</b>\n\n"
    for i, f in enumerate(items, 1):
        text += (
            f"{i}. {f.get('chat_title') or '—'}\n"
            f"   ID: <code>{f['chat_id']}</code>\n"
            f"   لینک: {f.get('invite_link') or f.get('chat_username') or '—'}\n\n"
        )
    await message.answer(text)


@router.message(Command("delforce"))
async def cmd_delforce(message: Message):
    if not _admin_only(message.from_user.id):
        return
    parts = message.text.split()
    if len(parts) < 2:
        await message.answer("فرمت: <code>/delforce CHAT_ID</code>")
        return
    try:
        chat_id = int(parts[1])
        await db.remove_forced_join(chat_id)
        await message.answer(f"✅ اداجباری <code>{chat_id}</code> حذف شد.")
    except ValueError:
        await message.answer("CHAT_ID باید عدد باشد.")


@router.message(Command("addforce"))
async def cmd_addforce(message: Message):
    if not _admin_only(message.from_user.id):
        return

    if message.reply_to_message and message.reply_to_message.forward_from_chat:
        chat = message.reply_to_message.forward_from_chat
        chat_id = chat.id
        title = chat.title
        username = chat.username
        link = f"https://t.me/{username}" if username else None
        await db.add_forced_join(chat_id, title=title, username=username, link=link)
        await message.answer(f"✅ اداجباری اضافه شد:\n{title}\n<code>{chat_id}</code>")
        return

    text = (message.text or "").replace("/addforce", "").strip()
    if text.startswith("https://t.me/") or text.startswith("@"):
        try:
            chat = await clients.bot.get_chat(text)
            await db.add_forced_join(
                chat.id,
                title=getattr(chat, "title", None),
                username=getattr(chat, "username", None),
                link=text if text.startswith("http") else f"https://t.me/{text.lstrip('@')}"
            )
            await message.answer(f"✅ اداجباری اضافه شد:\n{getattr(chat, 'title', text)}\n<code>{chat.id}</code>")
        except Exception as e:
            await message.answer(f"❌ خطا: {e}\nربات باید عضو/ادمین کانال باشد.")
        return

    await message.answer(
        "روش استفاده:\n"
        "۱. پیام از کانال فوروارد کن و ریپلای کن با /addforce\n"
        "۲. یا بنویس: <code>/addforce @channelusername</code>\n"
        "۳. یا بنویس: <code>/addforce https://t.me/channel</code>"
    )


@router.message(Command("stats"))
async def cmd_stats(message: Message):
    if not _admin_only(message.from_user.id):
        return
    import aiosqlite
    async with aiosqlite.connect(db.db_path) as conn:
        cur = await conn.execute("SELECT COUNT(*) FROM users")
        users_count = (await cur.fetchone())[0]
        cur = await conn.execute("SELECT COUNT(*) FROM user_sessions WHERE is_active = 1")
        sessions_count = (await cur.fetchone())[0]
        cur = await conn.execute("SELECT COUNT(*) FROM game_tasks WHERE is_active = 1")
        games_count = (await cur.fetchone())[0]

    await message.answer(
        f"<b>📊 آمار TREXY SELF</b>\n\n"
        f"کاربران ربات: <b>{users_count}</b>\n"
        f"سشن‌های فعال: <b>{sessions_count}</b>\n"
        f"بازی‌های فعال: <b>{games_count}</b>"
    )


@router.message(Command("addsub"))
async def cmd_addsub(message: Message):
    if not _admin_only(message.from_user.id):
        return
    parts = (message.text or "").split()
    if len(parts) < 3:
        await message.answer("فرمت: <code>/addsub USER_ID DAYS</code>\nبرای نامحدود DAYS=666")
        return
    try:
        uid = int(parts[1])
        days = int(parts[2])
        await db.get_or_create_user(uid)
        await db.add_subscription_days(uid, days)
        left_txt = await db.format_subscription_left(uid)
        day_label = "نامحدود" if days == 666 else f"{days} روز"
        await message.answer(
            f"✅ به کاربر <code>{uid}</code> مقدار <b>{day_label}</b> اعمال شد.\n"
            f"باقی‌مانده: <b>{left_txt}</b>"
        )
    except ValueError:
        await message.answer("USER_ID و DAYS باید عدد باشند.")


@router.message(Command("setdefaultsub"))
async def cmd_setdefaultsub(message: Message):
    if not _admin_only(message.from_user.id):
        return
    parts = (message.text or "").split()
    if len(parts) < 2:
        current = await db.get_default_sub_days()
        cur_label = "نامحدود" if current == 666 else f"{current} روز"
        await message.answer(
            f"مقدار فعلی پیش‌فرض: <b>{cur_label}</b>\n"
            "فرمت: <code>/setdefaultsub DAYS</code>\n"
            "مثال: <code>/setdefaultsub 7</code> یا <code>/setdefaultsub 666</code> (نامحدود)"
        )
        return
    try:
        days = int(parts[1])
        if days < 0:
            await message.answer("عدد نمی‌تواند منفی باشد.")
            return
        await db.set_default_sub_days(days)
        label = "نامحدود" if days == 666 else f"{days} روز"
        await message.answer(f"✅ تایم اشتراک پیش‌فرض کاربران جدید: <b>{label}</b>")
    except ValueError:
        await message.answer("DAYS باید عدد باشد.")


@router.message(Command("broadcast"))
async def cmd_broadcast(message: Message):
    if not _admin_only(message.from_user.id):
        return
    text = (message.text or "").replace("/broadcast", "", 1).strip()
    if not text:
        await message.answer("فرمت: <code>/broadcast متن پیام</code>")
        return
    import aiosqlite
    sent = 0
    fail = 0
    async with aiosqlite.connect(db.db_path) as conn:
        cur = await conn.execute("SELECT user_id FROM users")
        rows = await cur.fetchall()
    for (uid,) in rows:
        try:
            await clients.bot.send_message(uid, text)
            sent += 1
        except Exception:
            fail += 1
    await message.answer(f"ارسال شد: {sent} | ناموفق: {fail}")


@router.message(Command("adminhelp", "ahelp"))
async def cmd_adminhelp(message: Message):
    if not _admin_only(message.from_user.id):
        return
    text = (
        "<b>🛠 راهنمای دستورات ادمین</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "<b>پنل و مدیریت:</b>\n"
        "• <code>/ad</code> یا <code>/admin</code> — پنل ادمین\n"
        "• <code>/adminhelp</code> — همین راهنما\n"
        "• <code>/stats</code> — آمار سریع\n\n"
        "<b>اشتراک:</b>\n"
        "• <code>/addsub USER_ID DAYS</code>\n"
        "  مثال: <code>/addsub 123456789 30</code>\n"
        "  نامحدود: <code>/addsub USER_ID 666</code>\n"
        "• <code>/setdefaultsub DAYS</code> — تایم پیش‌فرض کاربران جدید\n"
        "  (۶۶۶ = نامحدود)\n\n"
        "<b>پیام همگانی:</b>\n"
        "• <code>/broadcast متن پیام</code>\n\n"
        "<b>اداجباری:</b>\n"
        "• <code>/addforce</code> — ریپلای روی فوروارد کانال یا لینک\n"
        "• <code>/listforce</code> — لیست کانال‌های اجباری\n"
        "• <code>/delforce CHAT_ID</code>\n\n"
        "<b>نگاشت ایموجی پرمیوم:</b>\n"
        "• <code>/mapping</code> — شروع ثبت نگاشت\n"
        "• <code>/mapping list</code> — نمایش نگاشت‌ها\n"
        "• <code>/mapping cancel</code> — لغو فرایند\n\n"
        "<b>نکته:</b> از پنل <code>/ad</code> می‌توانید سلف‌های فعال را ببینید، "
        "روی نام اکانت بزنید تا سشن و تنظیمات همان اکانت را مدیریت کنید."
    )
    await message.answer(text)



async def _resolve_user_ref(ref: str) -> int | None:
    """Resolve numeric id or @username / t.me link to Telegram user id."""
    ref = (ref or "").strip()
    if not ref:
        return None
    # t.me links
    for prefix in ("https://t.me/", "http://t.me/", "t.me/"):
        if ref.lower().startswith(prefix):
            ref = ref[len(prefix):]
            break
    ref = ref.split("?")[0].split("/")[0].strip()
    if ref.startswith("@"):
        ref = ref[1:]
    ref = ref.strip()
    if not ref:
        return None
    if ref.isdigit() or (ref.startswith("-") and ref[1:].isdigit()):
        return int(ref)

    # 1) Bot API get_chat
    for candidate in (ref, "@" + ref):
        try:
            chat = await clients.bot.get_chat(candidate)
            return int(chat.id)
        except Exception:
            pass

    # 2) Any connected userbot client (works even if user never started the bot)
    try:
        sessions = await db.get_all_active_sessions()
        for sess in sessions[:5]:
            client = clients.get_client(sess["id"])
            if not client:
                continue
            try:
                ent = await client.get_entity(ref)
                uid = getattr(ent, "id", None)
                if uid:
                    return int(uid)
            except Exception:
                try:
                    ent = await client.get_entity("@" + ref)
                    uid = getattr(ent, "id", None)
                    if uid:
                        return int(uid)
                except Exception:
                    continue
    except Exception as e:
        logger.warning(f"resolve via userbot failed {ref!r}: {e}")

    logger.warning(f"resolve user ref failed {ref!r}")
    return None


@router.message(Command("nftaccess"))
async def cmd_nftaccess(message: Message):
    if not _admin_only(message.from_user.id):
        await message.answer("⛔️ فقط ادمین.")
        return
    parts = (message.text or "").split()
    if len(parts) < 3:
        await message.answer(
            "فرمت:\n"
            "<code>/nftaccess USER_ID on|off</code>\n"
            "<code>/nftaccess @username on|off</code>\n"
            "مثال: <code>/nftaccess @ali on</code>"
        )
        return
    uid = await _resolve_user_ref(parts[1])
    if not uid:
        await message.answer("❌ کاربر پیدا نشد. آیدی عددی یا @یوزرنیم معتبر بفرست.")
        return
    flag = parts[2].lower()
    if flag not in ("on", "off", "1", "0"):
        await message.answer("on یا off")
        return
    active = flag in ("on", "1")
    await db.get_or_create_user(uid)
    await db.set_nft_access(uid, active, granted_by=message.from_user.id)
    await message.answer(
        f"{'✅ دسترسی NFT داده شد' if active else '🔴 دسترسی NFT گرفته شد'} برای <code>{uid}</code>"
    )




@router.message(F.text, lambda m: m.from_user and m.from_user.id in _nft_access_pending)
async def nft_access_followup(message: Message):
    if not _admin_only(message.from_user.id):
        return
    step = _nft_access_pending.get(message.from_user.id)
    if not step:
        return

    raw = (message.text or "").strip()
    if raw.lower() in ("/cancel", "cancel", "لغو", "/لغو"):
        _nft_access_pending.pop(message.from_user.id, None)
        await message.answer("لغو شد.")
        return

    if step == "await_user":
        uid = await _resolve_user_ref(raw)
        if not uid:
            await message.answer(
                "پیدا نشد.\nآیدی عددی، @یوزرنیم یا لینک t.me را بفرست.\nاگر نشناخت، آیدی عددی را از تنظیمات تلگرام بگیر.\n/cancel برای لغو"
            )
            return
        _nft_access_pending[message.from_user.id] = f"await_flag:{uid}"
        await message.answer(
            f"کاربر <code>{uid}</code>\nحالا بفرست: <code>on</code> یا <code>off</code>\n/cancel برای لغو"
        )
        return

    if step.startswith("await_flag:"):
        uid = int(step.split(":")[1])
        flag = raw.lower()
        if flag not in ("on", "off", "1", "0"):
            await message.answer("فقط on یا off — یا /cancel برای لغو")
            return
        active = flag in ("on", "1")
        await db.get_or_create_user(uid)
        await db.set_nft_access(uid, active, granted_by=message.from_user.id)
        _nft_access_pending.pop(message.from_user.id, None)
        status = "✅ ارتقا فعال شد (NFT + ذخیره تایمی)" if active else "🔴 دسترسی گرفته شد"
        await message.answer(f"{status} برای <code>{uid}</code>")

@router.message(Command("cancel"))
async def cmd_cancel(message: Message):
    """Global /cancel — clears all pending drafts across panels."""
    uid = message.from_user.id if message.from_user else 0
    cleared = False
    if uid in _nft_access_pending:
        _nft_access_pending.pop(uid, None)
        cleared = True
    if uid in _admin_draft:
        _admin_draft.pop(uid, None)
        cleared = True
    try:
        from core.pending import clear_all_kinds
        if clear_all_kinds(uid):
            cleared = True
    except Exception:
        pass
    # also clear panel drafts that may not have registered with pending yet
    try:
        from panels.nft_panel import _nft_draft
        if _nft_draft.pop(uid, None) is not None:
            cleared = True
    except Exception:
        pass
    try:
        from panels.games_panel import _chico_draft
        if _chico_draft.pop(uid, None) is not None:
            cleared = True
    except Exception:
        pass
    try:
        from panels.tabchi_panel import _tabchi_draft
        if _tabchi_draft.pop(uid, None) is not None:
            cleared = True
    except Exception:
        pass
    if cleared:
        await message.answer("لغو شد.")
    else:
        await message.answer("هیچ فرایندی برای لغو نبود.")



@router.callback_query(F.data == "ad:page2")
async def ad_page2(callback: CallbackQuery):
    if not _admin_only(callback.from_user.id):
        await callback.answer("دسترسی ندارید", show_alert=True)
        return
    users = await db.list_users_by_diamonds(40)
    lines = ["<b>📊 موجودی الماس کاربران</b>", "━━━━━━━━━━━━━━━━━━━━", ""]
    for i, u in enumerate(users, 1):
        un = f"@{u['username']}" if u.get("username") else str(u["user_id"])
        lines.append(f"{i}. {un} — <b>{int(u.get('diamonds') or 0)}</b> 💠")
    if len(users) == 0:
        lines.append("کاربری نیست.")
    lines.append("\nبرای جستجو: یوزرنیم را در چت بفرست یا از دکمه زیر.")
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔍 سرچ یوزرنیم", callback_data="ad:search_user"))
    builder.row(InlineKeyboardButton(text="🔙 پنل ادمین", callback_data="ad:home"))
    await callback.message.edit_text("\n".join(lines), reply_markup=builder.as_markup())
    await callback.answer()


@router.callback_query(F.data == "ad:search_user")
async def ad_search_user(callback: CallbackQuery):
    if not _admin_only(callback.from_user.id):
        return
    _admin_draft[callback.from_user.id] = {"step": "search_user"}
    await callback.message.answer("یوزرنیم کاربر را بفرست (مثلاً @user):\n/cancel برای لغو")
    await callback.answer()


@router.callback_query(F.data == "ad:set_support")
async def ad_set_support(callback: CallbackQuery):
    if not _admin_only(callback.from_user.id):
        return
    _admin_draft[callback.from_user.id] = {"step": "set_support"}
    cur = await db.get_diamond_support_id()
    await callback.message.answer(
        f"آیدی عددی پشتیبانی الماس را بفرست.\nفعلی: <code>{cur or '—'}</code>\n/cancel برای لغو"
    )
    await callback.answer()


@router.callback_query(F.data == "ad:give_diamonds")
async def ad_give_diamonds(callback: CallbackQuery):
    if not _admin_only(callback.from_user.id):
        return
    _admin_draft[callback.from_user.id] = {"step": "give_diamonds_user"}
    await callback.message.answer(
        "آیدی عددی یا @یوزرنیم گیرنده الماس را بفرست:\n/cancel برای لغو"
    )
    await callback.answer()



async def _resolve_target_id(bot, text: str):
    """Resolve @username or numeric id to user id via Bot API / DB."""
    raw = (text or "").strip()
    if not raw:
        return None
    # normalize links and @
    raw = raw.replace("https://", "").replace("http://", "")
    if raw.startswith("t.me/"):
        raw = raw.split("/", 1)[-1]
    raw = raw.split("?")[0].split("/")[0].strip()
    uname = raw[1:] if raw.startswith("@") else raw
    uname = uname.strip().lstrip("@")
    if not uname:
        return None
    # numeric
    if uname.lstrip("-").isdigit():
        return int(uname)
    # DB first (case-insensitive)
    try:
        u = await db.search_user_by_username(uname)
        if u:
            return int(u["user_id"])
    except Exception:
        pass
    # Telegram API
    try:
        chat = await bot.get_chat(f"@{uname}")
        return int(chat.id)
    except Exception:
        pass
    # try without case sensitivity via active sessions if available
    try:
        from core.client import clients
        for sid, client in list(getattr(clients, "_clients", {}).items()) if hasattr(clients, "_clients") else []:
            try:
                ent = await client.get_entity(uname)
                if getattr(ent, "id", None):
                    return int(ent.id)
            except Exception:
                continue
    except Exception:
        pass
    return None


from aiogram.filters import BaseFilter

class AdminDraftFilter(BaseFilter):
    async def __call__(self, message: Message) -> bool:
        if not message.from_user:
            return False
        return message.from_user.id in _admin_draft


@router.message(AdminDraftFilter())
async def ad_draft_text(message: Message):
    """Handle admin diamond/support drafts — works for text and /cancel."""
    uid = message.from_user.id
    # accept both _is_admin and _admin_only naming
    if not _admin_only(uid):
        return

    draft = _admin_draft.get(uid)
    if not draft:
        return

    text = (message.text or "").strip()
    low = text.lower().strip()
    if low in ("/cancel", "cancel", "لغو", "/لغو"):
        _admin_draft.pop(uid, None)
        await message.answer("لغو شد.")
        return

    step = draft.get("step")

    if step == "set_support":
        sid = await _resolve_target_id(message.bot, text)
        if not sid:
            await message.answer("شناسه پیدا نشد. @یوزرنیم یا آیدی عددی بفرست.\n/cancel برای لغو")
            return
        await db.set_diamond_support_id(sid)
        _admin_draft.pop(uid, None)
        await message.answer(f"✅ آیدی پشتیبانی: <code>{sid}</code>")
        return

    if step == "search_user":
        sid = await _resolve_target_id(message.bot, text)
        u = await db.get_user(sid) if sid else None
        if not u and sid:
            # not in bot users — still show id
            _admin_draft.pop(uid, None)
            await message.answer(
                f"کاربر در ربات ثبت نشده.\nآیدی: <code>{sid}</code>\nالماس: <b>0</b>"
            )
            return
        _admin_draft.pop(uid, None)
        if not u:
            await message.answer("پیدا نشد. دوباره تلاش کن یا /cancel")
            return
        await message.answer(
            f"کاربر: @{u.get('username') or '—'} | <code>{u['user_id']}</code>\n"
            f"الماس: <b>{int(u.get('diamonds') or 0)}</b>"
        )
        return

    if step == "give_diamonds_user":
        target = await _resolve_target_id(message.bot, text)
        if not target:
            await message.answer("آیدی یا یوزرنیم معتبر بفرست.\n/cancel برای لغو")
            return
        # ensure user row exists so diamonds can be stored
        try:
            await db.get_or_create_user(target)
        except Exception:
            pass
        draft["target"] = target
        draft["step"] = "give_diamonds_amount"
        _admin_draft[uid] = draft
        await message.answer(f"چند الماس به <code>{target}</code> اضافه شود؟\n/cancel برای لغو")
        return

    if step == "give_diamonds_amount":
        try:
            amount = int(text.replace(",", "").replace("٬", "").strip())
        except ValueError:
            await message.answer("عدد معتبر بفرست.\n/cancel برای لغو")
            return
        if amount == 0:
            await message.answer("صفر بی‌معنی است.")
            return
        target = int(draft["target"])
        try:
            await db.get_or_create_user(target)
        except Exception:
            pass
        new_bal = await db.add_diamonds(target, amount)
        _admin_draft.pop(uid, None)
        await message.answer(
            f"✅ {amount:+d} الماس برای <code>{target}</code>\nموجودی جدید: <b>{new_bal}</b>"
        )
        try:
            await message.bot.send_message(
                target,
                f"💠 از طرف ادمین <b>{amount}</b> الماس دریافت کردی.\nموجودی: <b>{new_bal}</b>",
            )
        except Exception:
            pass
        return

@router.callback_query(F.data == "ad:back_main")
async def ad_back_main(callback: CallbackQuery):
    if not _admin_only(callback.from_user.id):
        return
    await show_admin_panel(callback)
