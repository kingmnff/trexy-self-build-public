"""
TREXY SELF - Tabchi Panel
Scheduled auto-messages to a target (group / channel / user).
Max 2 concurrent active tabchis per session. Min interval 5 minutes.
"""

from __future__ import annotations

import re
from typing import Optional

from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from core.ui import InlineKeyboardButton
from core.callback_utils import edit_callback_message
from database.db import db
from loguru import logger

_tabchi_draft: dict = {}

MIN_INTERVAL_SEC = 300  # 5 minutes
MAX_ACTIVE = 2

INTERVAL_PRESETS = [
    (5, "۵ دقیقه"),
    (10, "۱۰ دقیقه"),
    (15, "۱۵ دقیقه"),
    (30, "۳۰ دقیقه"),
    (60, "۱ ساعت"),
    (120, "۲ ساعت"),
]


def has_tabchi_draft(user_id: int) -> bool:
    d = _tabchi_draft.get(user_id)
    if not d:
        return False
    import time as _time
    ts = d.get("_ts") if isinstance(d, dict) else None
    if ts and _time.time() - float(ts) > 3600:
        _tabchi_draft.pop(user_id, None)
        return False
    return True


def _fmt_interval(seconds: int) -> str:
    m = max(1, int(seconds) // 60)
    if m < 60:
        return f"{m} دقیقه"
    h = m // 60
    rem = m % 60
    if rem:
        return f"{h}س {rem}د"
    return f"{h} ساعت"


def _preview(text: str, n: int = 40) -> str:
    t = (text or "").replace("\n", " ").strip()
    if len(t) <= n:
        return t or "—"
    return t[: n - 1] + "…"


async def show_tabchi_list(callback: CallbackQuery):
    user_id = await db.resolve_owner_id(callback.from_user.id)
    session = await db.get_user_session(user_id)
    if not session:
        await callback.answer("ابتدا اکانت خود را وصل کنید", show_alert=True)
        return

    items = await db.list_tabchi(session["id"])
    active_n = sum(1 for x in items if x.get("is_active"))
    text = (
        "<b>📢 تبچی</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "ارسال خودکار پیام به گپ / کانال / پیوی با فاصله زمانی.\n\n"
        f"فعال همزمان: <b>{active_n}/{MAX_ACTIVE}</b>\n"
        f"حداقل فاصله: <b>۵ دقیقه</b>\n"
        f"تعداد ذخیره‌شده: <b>{len(items)}</b>\n"
    )
    if not items:
        text += "\nهنوز تبچی‌ای نساختی. روی «تبچی جدید» بزن."

    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="➕ تبچی جدید", callback_data="tabchi:new"),
    )
    for item in items[:12]:
        status = "🟢" if item.get("is_active") else "⏸"
        name = (item.get("name") or f"#{item['id']}")[:20]
        label = f"{status} {name} · {_fmt_interval(item.get('interval_seconds') or 300)}"
        builder.row(
            InlineKeyboardButton(text=label, callback_data=f"tabchi:view:{item['id']}")
        )
    builder.row(
        InlineKeyboardButton(text="🔙 بازگشت", callback_data="panel:features"),
        InlineKeyboardButton(text="🏠 منوی اصلی", callback_data="panel:home"),
    )
    await edit_callback_message(callback, text, reply_markup=builder.as_markup())
    await callback.answer()


async def show_tabchi_detail(callback: CallbackQuery, tabchi_id: int):
    user_id = await db.resolve_owner_id(callback.from_user.id)
    session = await db.get_user_session(user_id)
    if not session:
        await callback.answer("اکانت متصل نیست", show_alert=True)
        return
    item = await db.get_tabchi(tabchi_id)
    if not item or item["session_id"] != session["id"]:
        await callback.answer("یافت نشد", show_alert=True)
        return

    active = bool(item.get("is_active"))
    target = item.get("target_title") or item.get("target_link") or item.get("target_chat_id") or "—"
    text = (
        f"<b>📢 تبچی · {item.get('name') or f'#{tabchi_id}'}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"وضعیت: <b>{'🟢 در حال اجرا' if active else '⏸ متوقف'}</b>\n"
        f"فاصله: <b>{_fmt_interval(item.get('interval_seconds') or 300)}</b>\n"
        f"مقصد: <b>{target}</b>\n"
        f"پیام:\n<code>{_preview(item.get('message_text') or '', 120)}</code>\n"
    )
    builder = InlineKeyboardBuilder()
    if active:
        builder.row(
            InlineKeyboardButton(text="⏹ توقف", callback_data=f"tabchi:stop:{tabchi_id}"),
        )
    else:
        builder.row(
            InlineKeyboardButton(text="▶️ شروع", callback_data=f"tabchi:start:{tabchi_id}"),
        )
    builder.row(
        InlineKeyboardButton(text="✏️ متن", callback_data=f"tabchi:edit_text:{tabchi_id}"),
        InlineKeyboardButton(text="⏱ تایم", callback_data=f"tabchi:edit_time:{tabchi_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="🎯 مقصد", callback_data=f"tabchi:edit_target:{tabchi_id}"),
        InlineKeyboardButton(text="🏷 نام", callback_data=f"tabchi:edit_name:{tabchi_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="🗑 حذف", callback_data=f"tabchi:delete:{tabchi_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="🔙 لیست تبچی", callback_data="panel:tabchi"),
        InlineKeyboardButton(text="🏠 منوی اصلی", callback_data="panel:home"),
    )
    await edit_callback_message(callback, text, reply_markup=builder.as_markup())
    await callback.answer()


def _start_draft(user_id: int, session_id: int, step: str, **extra):
    import time as _time
    _tabchi_draft[user_id] = {"session_id": session_id, "step": step, "_ts": _time.time(), **extra}


def _store_panel_ref(user_id: int, callback: CallbackQuery):
    """Remember which panel message to refresh after text input."""
    d = _tabchi_draft.get(user_id)
    if not d or not callback.message:
        return
    d["panel_chat_id"] = callback.message.chat.id
    d["panel_message_id"] = callback.message.message_id


async def _refresh_panel_after_edit(user_id: int, bot, tabchi_id: int | None = None):
    """Edit the original panel message back to detail/list; avoid stacking menus."""
    d = _tabchi_draft.pop(user_id, None) or {}
    chat_id = d.get("panel_chat_id")
    msg_id = d.get("panel_message_id")
    if not chat_id or not msg_id or not bot:
        return
    try:
        # Build detail or list text+keyboard via a fake minimal path
        from aiogram.types import InlineKeyboardMarkup
        session_id = d.get("session_id")
        if tabchi_id:
            item = await db.get_tabchi(tabchi_id)
            if not item:
                return
            active = bool(item.get("is_active"))
            target = item.get("target_title") or item.get("target_link") or item.get("target_chat_id") or "—"
            text = (
                f"<b>📢 تبچی · {item.get('name') or f'#{tabchi_id}'}</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"وضعیت: <b>{'🟢 در حال اجرا' if active else '⏸ متوقف'}</b>\n"
                f"فاصله: <b>{_fmt_interval(item.get('interval_seconds') or 300)}</b>\n"
                f"مقصد: <b>{target}</b>\n"
                f"پیام:\n<code>{_preview(item.get('message_text') or '', 120)}</code>\n"
            )
            builder = InlineKeyboardBuilder()
            if active:
                builder.row(InlineKeyboardButton(text="⏹ توقف", callback_data=f"tabchi:stop:{tabchi_id}"))
            else:
                builder.row(InlineKeyboardButton(text="▶️ شروع", callback_data=f"tabchi:start:{tabchi_id}"))
            builder.row(
                InlineKeyboardButton(text="✏️ متن", callback_data=f"tabchi:edit_text:{tabchi_id}"),
                InlineKeyboardButton(text="⏱ تایم", callback_data=f"tabchi:edit_time:{tabchi_id}"),
            )
            builder.row(
                InlineKeyboardButton(text="🎯 مقصد", callback_data=f"tabchi:edit_target:{tabchi_id}"),
                InlineKeyboardButton(text="🏷 نام", callback_data=f"tabchi:edit_name:{tabchi_id}"),
            )
            builder.row(InlineKeyboardButton(text="🗑 حذف", callback_data=f"tabchi:delete:{tabchi_id}"))
            builder.row(
                InlineKeyboardButton(text="🔙 لیست تبچی", callback_data="panel:tabchi"),
                InlineKeyboardButton(text="🏠 منوی اصلی", callback_data="panel:home"),
            )
            await bot.edit_message_text(
                text,
                chat_id=chat_id,
                message_id=msg_id,
                reply_markup=builder.as_markup(),
            )
        else:
            # fall back to list-like refresh not needed
            pass
    except Exception as e:
        logger.debug(f"tabchi refresh panel: {e}")


async def handle_tabchi(callback: CallbackQuery):
    data = callback.data or ""
    user_id = await db.resolve_owner_id(callback.from_user.id)

    # If panel was opened via inline (via @bot) and user tries to activate/create tabchi,
    # redirect them to the bot private chat.
    msg = callback.message
    is_via = bool(getattr(msg, "via_bot", None)) if msg else False
    if is_via and (
        data == "tabchi:new"
        or data.startswith("tabchi:start:")
        or data.startswith("tabchi:edit_")
        or data.startswith("tabchi:del:")
    ):
        me = await callback.bot.get_me()
        uname = me.username or ""
        builder = InlineKeyboardBuilder()
        if uname:
            builder.row(
                InlineKeyboardButton(
                    text="📩 ورود به پیوی ربات",
                    url=f"https://t.me/{uname}?start=tabchi",
                )
            )
        await callback.answer()
        try:
            await callback.message.answer(
                "⚠️ فعال‌سازی/ویرایش تبچی از حالت <b>via</b> پشتیبانی نمی‌شود.\n"
                "از خود ربات (پیوی) این کار را انجام بده.",
                reply_markup=builder.as_markup(),
            )
        except Exception:
            await callback.answer("از پیوی ربات تبچی را فعال کن", show_alert=True)
        return

    if data in ("panel:tabchi", "tabchi:list"):
        await show_tabchi_list(callback)
        return

    if data == "tabchi:new":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        _start_draft(callback.from_user.id, session["id"], "new_text", owner_id=user_id)
        await callback.message.answer(
            "📝 <b>متن پیام تبچی</b> را بفرست.\n"
            "همین متن هر بار به مقصد ارسال می‌شود.\n"
            "/cancel برای لغو"
        )
        await callback.answer()
        return

    if data.startswith("tabchi:view:"):
        tid = int(data.split(":")[-1])
        await show_tabchi_detail(callback, tid)
        return

    if data.startswith("tabchi:start:"):
        tid = int(data.split(":")[-1])
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        item = await db.get_tabchi(tid)
        if not item or item["session_id"] != session["id"]:
            await callback.answer("یافت نشد", show_alert=True)
            return
        if not (item.get("message_text") or "").strip():
            await callback.answer("اول متن پیام را تنظیم کن", show_alert=True)
            return
        if not item.get("target_chat_id") and not item.get("target_link"):
            await callback.answer("اول مقصد را تنظیم کن", show_alert=True)
            return
        active_n = await db.count_active_tabchi(session["id"])
        if active_n >= MAX_ACTIVE and not item.get("is_active"):
            await callback.answer(f"حداکثر {MAX_ACTIVE} تبچی همزمان فعال می‌شود", show_alert=True)
            return
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc)
        await db.update_tabchi(
            tid,
            is_active=1,
            next_run_at=now.isoformat(),  # fire soon
        )
        await callback.answer("▶️ تبچی شروع شد")
        await show_tabchi_detail(callback, tid)
        return

    if data.startswith("tabchi:stop:"):
        tid = int(data.split(":")[-1])
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        item = await db.get_tabchi(tid)
        if not item or item["session_id"] != session["id"]:
            await callback.answer("یافت نشد", show_alert=True)
            return
        await db.update_tabchi(tid, is_active=0)
        await callback.answer("⏹ متوقف شد")
        await show_tabchi_detail(callback, tid)
        return

    if data.startswith("tabchi:delete:"):
        tid = int(data.split(":")[-1])
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        item = await db.get_tabchi(tid)
        if not item or item["session_id"] != session["id"]:
            await callback.answer("یافت نشد", show_alert=True)
            return
        await db.delete_tabchi(tid)
        await callback.answer("حذف شد")
        await show_tabchi_list(callback)
        return

    if data.startswith("tabchi:edit_text:"):
        tid = int(data.split(":")[-1])
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        _start_draft(callback.from_user.id, session["id"], "edit_text", tabchi_id=tid)
        _store_panel_ref(callback.from_user.id, callback)
        await callback.answer("متن جدید را بفرست", show_alert=True)
        return

    if data.startswith("tabchi:edit_name:"):
        tid = int(data.split(":")[-1])
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        _start_draft(callback.from_user.id, session["id"], "edit_name", tabchi_id=tid)
        _store_panel_ref(callback.from_user.id, callback)
        await callback.answer("نام جدید را بفرست", show_alert=True)
        return

    if data.startswith("tabchi:edit_target:"):
        tid = int(data.split(":")[-1])
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        _start_draft(callback.from_user.id, session["id"], "edit_target", tabchi_id=tid)
        _store_panel_ref(callback.from_user.id, callback)
        await callback.answer("لینک یا آیدی مقصد را بفرست", show_alert=True)
        return

    if data.startswith("tabchi:edit_time:"):
        tid = int(data.split(":")[-1])
        await _show_time_picker(callback, tid)
        return

    if data.startswith("tabchi:set_time:"):
        # tabchi:set_time:{id}:{minutes}
        parts = data.split(":")
        if len(parts) < 4:
            await callback.answer()
            return
        tid = int(parts[2])
        minutes = int(parts[3])
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        item = await db.get_tabchi(tid)
        if not item or item["session_id"] != session["id"]:
            await callback.answer("یافت نشد", show_alert=True)
            return
        sec = max(MIN_INTERVAL_SEC, minutes * 60)
        await db.update_tabchi(tid, interval_seconds=sec)
        await callback.answer(f"تایم: {_fmt_interval(sec)}")
        await show_tabchi_detail(callback, tid)
        return

    if data.startswith("tabchi:time_custom:"):
        tid = int(data.split(":")[-1])
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        _start_draft(callback.from_user.id, session["id"], "edit_time", tabchi_id=tid)
        _store_panel_ref(callback.from_user.id, callback)
        await callback.answer("تعداد دقیقه را به عدد بفرست (حداقل ۵)", show_alert=True)
        return

    # new flow time pick after create draft stored target
    if data.startswith("tabchi:new_time:"):
        minutes = int(data.split(":")[-1])
        draft = _tabchi_draft.get(callback.from_user.id)
        if not draft or draft.get("step") != "new_time":
            await callback.answer("پیش‌نویس منقضی شده؛ دوباره شروع کن", show_alert=True)
            return
        sec = max(MIN_INTERVAL_SEC, minutes * 60)
        draft["interval_seconds"] = sec
        draft["step"] = "new_target"
        await callback.message.answer(
            f"✅ فاصله: <b>{_fmt_interval(sec)}</b>\n\n"
            "🎯 حالا لینک یا آیدی مقصد را بفرست.\n"
            "مثال: <code>@group</code> یا <code>-100...</code> یا لینک t.me\n"
            "/cancel برای لغو"
        )
        await callback.answer()
        return

    if data == "tabchi:new_time_custom":
        draft = _tabchi_draft.get(callback.from_user.id)
        if not draft or draft.get("step") != "new_time":
            await callback.answer("پیش‌نویس منقضی شده", show_alert=True)
            return
        draft["step"] = "new_time_custom"
        await callback.message.answer(
            "⏱ تعداد <b>دقیقه</b> را به عدد بفرست (حداقل ۵).\n/cancel برای لغو"
        )
        await callback.answer()
        return

    await callback.answer()


async def _show_time_picker(callback: CallbackQuery, tabchi_id: int):
    text = (
        "<b>⏱ انتخاب فاصله ارسال</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "حداقل ۵ دقیقه. یکی از گزینه‌ها را بزن یا عدد دلخواه بفرست."
    )
    builder = InlineKeyboardBuilder()
    row = []
    for mins, label in INTERVAL_PRESETS:
        row.append(
            InlineKeyboardButton(
                text=label,
                callback_data=f"tabchi:set_time:{tabchi_id}:{mins}",
            )
        )
        if len(row) == 2:
            builder.row(*row)
            row = []
    if row:
        builder.row(*row)
    builder.row(
        InlineKeyboardButton(text="⌨️ عدد دلخواه", callback_data=f"tabchi:time_custom:{tabchi_id}")
    )
    builder.row(InlineKeyboardButton(text="🔙 بازگشت", callback_data=f"tabchi:view:{tabchi_id}"))
    await edit_callback_message(callback, text, reply_markup=builder.as_markup())
    await callback.answer()


async def _show_new_time_picker(message: Message):
    text = (
        "<b>⏱ فاصله ارسال تبچی</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "حداقل ۵ دقیقه."
    )
    builder = InlineKeyboardBuilder()
    row = []
    for mins, label in INTERVAL_PRESETS:
        row.append(
            InlineKeyboardButton(text=label, callback_data=f"tabchi:new_time:{mins}")
        )
        if len(row) == 2:
            builder.row(*row)
            row = []
    if row:
        builder.row(*row)
    builder.row(
        InlineKeyboardButton(text="⌨️ عدد دلخواه", callback_data="tabchi:new_time_custom")
    )
    await message.answer(text, reply_markup=builder.as_markup())


async def _resolve_target(client, raw: str) -> tuple[Optional[int], str, str]:
    """Return (chat_id, link, title)."""
    raw = (raw or "").strip()
    if not raw:
        return None, "", ""
    link = raw
    # numeric id
    if re.fullmatch(r"-?\d+", raw):
        cid = int(raw)
        title = str(cid)
        try:
            entity = await client.get_entity(cid)
            title = getattr(entity, "title", None) or getattr(entity, "first_name", None) or title
            uname = getattr(entity, "username", None)
            if uname:
                link = f"@{uname}"
        except Exception:
            pass
        return cid, link, str(title)[:128]

    # t.me links
    m = re.search(r"(?:t\.me/|telegram\.me/)(\+?[A-Za-z0-9_]+)", raw)
    if m:
        part = m.group(1)
        if part.startswith("+"):
            # invite hash — try Join then resolve is hard; store link, try get_entity
            try:
                entity = await client.get_entity(raw)
                cid = int(entity.id)
                # channel ids often need -100 prefix for bots; Telethon uses positive for channels
                if hasattr(entity, "megagroup") or hasattr(entity, "broadcast"):
                    cid = int(f"-100{entity.id}") if entity.id > 0 else int(entity.id)
                title = getattr(entity, "title", None) or part
                return cid, raw, str(title)[:128]
            except Exception as e:
                logger.debug(f"tabchi resolve invite fail: {e}")
                return None, raw, part
        username = part
    elif raw.startswith("@"):
        username = raw[1:]
    else:
        username = raw

    try:
        entity = await client.get_entity(username)
        cid = int(entity.id)
        if getattr(entity, "megagroup", False) or getattr(entity, "broadcast", False):
            if cid > 0:
                cid = int(f"-100{cid}")
        title = getattr(entity, "title", None) or getattr(entity, "first_name", None) or username
        uname = getattr(entity, "username", None)
        link = f"@{uname}" if uname else raw
        return cid, link, str(title)[:128]
    except Exception as e:
        logger.debug(f"tabchi resolve fail {raw}: {e}")
        return None, raw, username


async def handle_tabchi_text(message: Message) -> bool:
    tg_id = message.from_user.id if message.from_user else 0
    draft = _tabchi_draft.get(tg_id)
    if not draft:
        return False

    text = (message.text or "").strip()
    if text.lower() in ("/cancel", "cancel", "لغو", "/لغو"):
        _tabchi_draft.pop(tg_id, None)
        await message.answer("لغو شد.")
        return True

    step = draft.get("step")
    session_id = draft.get("session_id")

    if step == "new_text":
        draft["message_text"] = text
        draft["step"] = "new_time"
        await message.answer("✅ متن ذخیره شد.")
        await _show_new_time_picker(message)
        return True

    if step == "new_time_custom":
        if not text.isdigit() or int(text) < 5:
            await message.answer("عدد معتبر بفرست (حداقل ۵ دقیقه).")
            return True
        draft["interval_seconds"] = max(MIN_INTERVAL_SEC, int(text) * 60)
        draft["step"] = "new_target"
        await message.answer(
            f"✅ فاصله: <b>{_fmt_interval(draft['interval_seconds'])}</b>\n\n"
            "🎯 لینک یا آیدی مقصد را بفرست.\n/cancel برای لغو"
        )
        return True

    if step == "new_target":
        from core.client import clients
        client = clients.get_client(session_id)
        if not client:
            await message.answer("اکانت متصل نیست. دوباره تلاش کن.")
            _tabchi_draft.pop(tg_id, None)
            return True
        cid, link, title = await _resolve_target(client, text)
        if not cid and not link:
            await message.answer("مقصد پیدا نشد. لینک یا آیدی معتبر بفرست.")
            return True
        name = (title or "تبچی")[:32]
        tid = await db.create_tabchi(
            session_id=session_id,
            owner_id=draft.get("owner_id") or 0,
            name=name,
            message_text=draft.get("message_text") or "",
            target_chat_id=cid,
            target_link=link,
            target_title=title,
            interval_seconds=draft.get("interval_seconds") or MIN_INTERVAL_SEC,
        )
        _tabchi_draft.pop(tg_id, None)
        dest = title or link or cid
        await message.answer(
            f"✅ تبچی ساخته شد: <b>{name}</b>\n"
            f"مقصد: <b>{dest}</b>\n"
            f"فاصله: <b>{_fmt_interval(draft.get('interval_seconds') or MIN_INTERVAL_SEC)}</b>\n\n"
            "از لیست تبچی می‌تونی شروعش کنی."
        )
        return True

    if step == "edit_text":
        tid = draft.get("tabchi_id")
        await db.update_tabchi(tid, message_text=text)
        await _refresh_panel_after_edit(tg_id, message.bot, tabchi_id=tid)
        try:
            await message.delete()
        except Exception:
            pass
        conf = await message.answer("✅ متن به‌روز شد.")
        try:
            import asyncio
            await asyncio.sleep(2)
            await conf.delete()
        except Exception:
            pass
        return True

    if step == "edit_name":
        tid = draft.get("tabchi_id")
        await db.update_tabchi(tid, name=text[:64])
        await _refresh_panel_after_edit(tg_id, message.bot, tabchi_id=tid)
        try:
            await message.delete()
        except Exception:
            pass
        conf = await message.answer(f"✅ نام: <b>{text[:64]}</b>")
        try:
            import asyncio
            await asyncio.sleep(2)
            await conf.delete()
        except Exception:
            pass
        return True

    if step == "edit_time":
        if not text.isdigit() or int(text) < 5:
            await message.answer("عدد معتبر بفرست (حداقل ۵ دقیقه).")
            return True
        tid = draft.get("tabchi_id")
        sec = max(MIN_INTERVAL_SEC, int(text) * 60)
        await db.update_tabchi(tid, interval_seconds=sec)
        await _refresh_panel_after_edit(tg_id, message.bot, tabchi_id=tid)
        try:
            await message.delete()
        except Exception:
            pass
        conf = await message.answer(f"✅ فاصله: <b>{_fmt_interval(sec)}</b>")
        try:
            import asyncio
            await asyncio.sleep(2)
            await conf.delete()
        except Exception:
            pass
        return True

    if step == "edit_target":
        from core.client import clients
        client = clients.get_client(session_id)
        if not client:
            await message.answer("اکانت متصل نیست.")
            _tabchi_draft.pop(tg_id, None)
            return True
        cid, link, title = await _resolve_target(client, text)
        if not cid and not link:
            await message.answer("مقصد پیدا نشد. دوباره بفرست.")
            return True
        tid = draft.get("tabchi_id")
        await db.update_tabchi(
            tid,
            target_chat_id=cid,
            target_link=link,
            target_title=title,
        )
        await _refresh_panel_after_edit(tg_id, message.bot, tabchi_id=tid)
        try:
            await message.delete()
        except Exception:
            pass
        conf = await message.answer(f"✅ مقصد: <b>{title or link or cid}</b>")
        try:
            import asyncio
            await asyncio.sleep(2)
            await conf.delete()
        except Exception:
            pass
        return True

    return False
