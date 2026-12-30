"""
TREXY SELF - Games Panel
Per-game independent interval, master on/off, text cycles.
"""

from aiogram.types import CallbackQuery
from core.ui import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

from database.db import db
from core.callback_utils import edit_callback_message

import time as _time
from core.pending import set_pending, clear_pending, has_pending, touch_pending

_chico_draft = {}
_CHICO_TIMEOUT = 3600


def has_chico_draft(user_id: int) -> bool:
    d = _chico_draft.get(user_id)
    if not d:
        return False
    if _time.time() - d.get("_ts", 0) > _CHICO_TIMEOUT:
        _chico_draft.pop(user_id, None)
        clear_pending(user_id)
        return False
    return True


def _set_chico_draft(user_id: int, data: dict):
    data = dict(data)
    data["_ts"] = _time.time()
    _chico_draft[user_id] = data
    set_pending(user_id, "chico", data, on_clear=lambda: _chico_draft.pop(user_id, None))


GAMES = {
    "trex": {"title": "🦖 تیرکسی", "command": "غرش", "emoji": "🦖", "cmd": "تیرکسی"},
    "meowie": {"title": "🐱 میویی", "command": "میو", "emoji": "🐱", "cmd": "میویی"},
    "piu_piu": {"title": "🔫 پیو پیو", "command": "پیو پیو", "emoji": "🔫", "cmd": "پیوپیو"},
    "chico": {"title": "🐥 چیکو", "command": "پروفیت", "emoji": "🐥", "cmd": "چیکو"},
    "catcher": {"title": "🎯 کچر", "command": "کچ", "emoji": "🎯", "cmd": "کچر"},
}

PIU_TEXTS = ["شلیک", "بنگ بنگ", "پیو پیو"]
MEOW_TEXTS = ["Meow", "مع", "میو", "میاو"]
CHICO_LOVE_TEXTS = ["بوس", "ماچ", "بغل", "های", "سلام", "رندوم"]

CATCHER_QUALITIES = [
    "Divine", "CrossVerse", "SUPREME", "Cataphract", "Mystical",
    "Legendary", "Rare", "Uncommon", "Common",
]


def _fmt_interval(seconds: int) -> str:
    m = max(1, int(seconds) // 60)
    return f"{m} دقیقه"


def _next_in_cycle(current: str, options: list) -> str:
    cur = (current or options[0]).strip()
    try:
        idx = options.index(cur)
    except ValueError:
        # fuzzy
        for i, o in enumerate(options):
            if o.lower() == cur.lower():
                idx = i
                break
        else:
            idx = 0
    return options[(idx + 1) % len(options)]


async def show_games_list(callback: CallbackQuery):
    user_id = await db.resolve_owner_id(callback.from_user.id)
    session = await db.get_user_session(user_id)

    if not session:
        await callback.answer("ابتدا اکانت خود را وصل کنید", show_alert=True)
        return

    tasks = await db.get_active_game_tasks(session["id"])
    active_map = {}
    for t in tasks:
        active_map.setdefault(t["game_type"], []).append(t)

    text = (
        "<b>🎮 بازی‌ها</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "روی هر بازی بزن تا تنظیماتش را ببینی.\n"
        "دکمه روشن/خاموش فقط فعالیت را قطع می‌کند؛ گپ‌های ذخیره‌شده پاک نمی‌شوند.\n\n"
        "فعال‌سازی در گروه:\n"
        "<code>.تیرکسی اینجا</code> · <code>.میویی اینجا</code>\n"
        "<code>.پیوپیو اینجا</code> · <code>.چیکو اینجا</code>\n"
        "<code>.کچر اینجا</code> · حذف: <code>.حذف کچر اینجا</code>"
    )

    builder = InlineKeyboardBuilder()
    for gid, info in GAMES.items():
        count = len(active_map.get(gid, []))
        enabled = await db.get_game_switch(session["id"], gid)
        master = "🟢" if enabled else "⏸"
        if gid == "catcher":
            label = f"{master} {info['title']} · رویدادمحور"
        else:
            interval = await db.get_game_interval(session["id"], gid)
            label = f"{master} {info['title']} · {_fmt_interval(interval)}"
        if count:
            label += f" ({count})"
        builder.row(
            InlineKeyboardButton(text=label, callback_data=f"games:info:{gid}")
        )

    builder.row(InlineKeyboardButton(text="🔙 بازگشت", callback_data="panel:home"))
    await edit_callback_message(callback, text, reply_markup=builder.as_markup())
    await callback.answer()


async def show_game_info(callback: CallbackQuery, game_id: str):
    info = GAMES.get(game_id)
    if not info:
        await callback.answer()
        return

    user_id = await db.resolve_owner_id(callback.from_user.id)
    session = await db.get_user_session(user_id)
    if not session:
        await callback.answer("اکانت متصل نیست", show_alert=True)
        return

    tasks = await db.get_active_game_tasks(session["id"])
    game_tasks = [t for t in tasks if t["game_type"] == game_id]
    interval = await db.get_game_interval(session["id"], game_id)
    st = await db.get_session_settings(session["id"])
    enabled = await db.get_game_switch(session["id"], game_id)

    msg_preview = info["command"]
    if game_id == "trex":
        msg_preview = st.get("roar_text") or "غرش"
    elif game_id == "piu_piu":
        msg_preview = st.get("piu_text") or "پیو پیو"
    elif game_id == "meowie":
        msg_preview = st.get("meow_text") or "میو"

    if game_id == "catcher":
        is_vip = await db.is_subscription_active(user_id)
        if is_vip:
            delay_line = "⭐ مکث کچ: <b>۴ تا ۷.۵ ثانیه</b> (اشتراک VIP فعال · تصادفی برای هر اکانت)"
        else:
            delay_line = (
                "⏱ مکث کچ: <b>۶ تا ۱۰ ثانیه</b>\n"
                "چون اشتراک VIP نداری با ۶ تا ۱۰ ثانیه مکث کچ می‌شود (تصادفی برای هر اکانت)."
            )
        second_raw = st.get("catcher_second_bot")
        second_on = bool(int(second_raw)) if second_raw is not None else True
        text = (
            f"<b>{info['title']}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"وضعیت کلی: <b>{'🟢 روشن' if enabled else '⏸ خاموش'}</b>\n"
            f"فعال‌سازی: <code>.کچر اینجا</code>\n"
            f"حذف تکی: <code>.حذف کچر اینجا</code>\n"
            f"حالت: <b>رویدادمحور</b>\n"
            f"ربات دوم: <b>{'🟢 فعال' if second_on else '🔴 غیرفعال'}</b>\n"
            f"{delay_line}\n\n"
            "گپ‌ها با خاموش کردن پاک نمی‌شوند.\n\n"
        )
    else:
        text = (
            f"<b>{info['title']}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"وضعیت کلی: <b>{'🟢 روشن' if enabled else '⏸ خاموش'}</b>\n"
            f"دستور: <code>.{info['cmd']} اینجا</code>\n"
            f"حذف تکی: <code>.حذف {info['cmd']} اینجا</code>\n"
            f"پیام ارسالی: <b>{msg_preview}</b>\n"
            f"فاصله فعلی: <b>{_fmt_interval(interval)}</b>\n\n"
        )

    if game_id == "meowie":
        text += (
            f"مینی‌اپ میویی (@MeowieeeQBot): "
            f"<b>{'🟢 روشن' if st.get('meowie_miniapp_enabled') else '⏸ خاموش'}</b>\n\n"
        )

    if game_tasks:
        text += "<b>گروه‌های ذخیره‌شده:</b>\n"
        for t in game_tasks:
            text += f"• {t.get('chat_title') or t['chat_id']}\n"
    else:
        text += "هنوز گروهی ذخیره نشده.\n"

    builder = InlineKeyboardBuilder()
    # Master on/off — does NOT clear chats
    builder.row(
        InlineKeyboardButton(
            text=("⏸ خاموش کردن فعالیت" if enabled else "🟢 روشن کردن فعالیت"),
            callback_data=f"games:switch:{game_id}",
        )
    )

    if game_id == "catcher":
        builder.row(
            InlineKeyboardButton(text="📂 گروه بازی", callback_data="games:catcher_groups"),
            InlineKeyboardButton(text="💎 کیفیت ربات اول", callback_data="games:catcher_quality"),
        )
        builder.row(
            InlineKeyboardButton(text="💠 کیفیت ربات دوم", callback_data="games:catcher_quality2"),
            InlineKeyboardButton(
                text=("🤖 ربات دوم: 🟢 فعال" if second_on else "🤖 ربات دوم: 🔴 غیرفعال"),
                callback_data="games:catcher_second_toggle",
                style="success" if second_on else "danger",
            )
        )
        builder.row(
            InlineKeyboardButton(text="🎁 گرفتن CCT", callback_data="games:cct"),
        )
    elif game_id != "catcher":
        builder.row(
            InlineKeyboardButton(text="➖ ۵ دقیقه", callback_data=f"games:interval:{game_id}:-5"),
            InlineKeyboardButton(text=f"⏱ {_fmt_interval(interval)}", callback_data=f"games:info:{game_id}"),
            InlineKeyboardButton(text="➕ ۵ دقیقه", callback_data=f"games:interval:{game_id}:+5"),
        )

    if game_id == "trex":
        current = st.get("roar_text") or "غرش"
        other = "roar" if current == "غرش" else "غرش"
        builder.row(
            InlineKeyboardButton(
                text=f"🔄 متن غرش: {current} → {other}",
                callback_data="games:toggle_roar",
            )
        )
        builder.row(
            InlineKeyboardButton(text="📂 گروه بازی", callback_data="games:trex_groups"),
        )

    if game_id == "piu_piu":
        current = st.get("piu_text") or "پیو پیو"
        nxt = _next_in_cycle(current, PIU_TEXTS)
        builder.row(
            InlineKeyboardButton(
                text=f"🔄 متن پیو: {current} → {nxt}",
                callback_data="games:cycle_piu",
            )
        )
        dog_on = bool(st.get("dog_food_enabled"))
        builder.row(
            InlineKeyboardButton(
                text=("🟢 غذای سگ: روشن" if dog_on else "🔴 غذای سگ: خاموش"),
                callback_data="games:dog_food",
            )
        )
        rev_on = bool(st.get("piu_revenge"))
        builder.row(
            InlineKeyboardButton(
                text=("🟢 انتقام خودکار: روشن" if rev_on else "🔴 انتقام خودکار: خاموش"),
                callback_data="games:revenge",
            )
        )
        builder.row(
            InlineKeyboardButton(text="📂 گروه بازی", callback_data="games:piu_groups"),
        )

    if game_id == "meowie":
        current = st.get("meow_text") or "میو"
        nxt = _next_in_cycle(current, MEOW_TEXTS)
        builder.row(
            InlineKeyboardButton(
                text=f"🔄 متن میو: {current} → {nxt}",
                callback_data="games:cycle_meow",
            )
        )
        pishi_on = bool(st.get("meowie_pishi_enabled"))
        fish_on = bool(st.get("meowie_fish_enabled"))
        builder.row(
            InlineKeyboardButton(
                text=("🟢 پیشی برداشت: روشن" if pishi_on else "🔴 پیشی برداشت: خاموش"),
                callback_data="games:meowie_pishi_toggle",
            )
        )
        builder.row(
            InlineKeyboardButton(
                text=("🟢 ماهی: روشن" if fish_on else "🔴 ماهی: خاموش"),
                callback_data="games:meowie_fish_toggle",
            )
        )
        builder.row(
            InlineKeyboardButton(text="🎯 اولویت ماهی", callback_data="games:meowie_fish_priority"),
        )
        builder.row(
            InlineKeyboardButton(text="❄️ اولویت یخچال", callback_data="games:meowie_fridge_priority"),
        )
        miniapp_on = bool(st.get("meowie_miniapp_enabled"))
        builder.row(
            InlineKeyboardButton(
                text=("🟢 مینی اپ: روشن" if miniapp_on else "🔴 مینی اپ: خاموش"),
                callback_data="games:meowie_miniapp_toggle",
                style="success" if miniapp_on else "danger",
            )
        )
        builder.row(
            InlineKeyboardButton(text="🔍 بررسی مینی‌اپ", callback_data="games:meowie_probe"),
        )
        builder.row(
            InlineKeyboardButton(text="📂 گروه بازی", callback_data="games:meowie_groups"),
        )

    if game_id == "chico":
        love_on = bool(st.get("chico_love_enabled"))
        spouse_on = bool(st.get("chico_spouse_enabled"))
        machine_on = bool(st.get("chico_machine_enabled")) or bool(st.get("chico_smuggle_enabled"))
        work_on = bool(st.get("chico_work_enabled"))
        lesson_on = bool(st.get("chico_lesson_enabled"))
        profit_raw = st.get("chico_profit_enabled")
        profit_on = bool(int(profit_raw if profit_raw is not None else 1))
        builder.row(
            InlineKeyboardButton(
                text=("🟢 پروفیت: روشن" if profit_on else "🔴 پروفیت: خاموش"),
                callback_data="games:chico_profit_toggle",
            )
        )
        builder.row(
            InlineKeyboardButton(
                text=f"💞 محبت {'🟢' if love_on or spouse_on else '🔴'}",
                callback_data="games:chico_love_menu",
            )
        )
        builder.row(
            InlineKeyboardButton(
                text=f"🚗 ماشین {'🟢' if machine_on else '🔴'}",
                callback_data="games:chico_machine_menu",
            )
        )
        builder.row(
            InlineKeyboardButton(
                text=("🟢 کار: روشن" if work_on else "🔴 کار: خاموش"),
                callback_data="games:chico_work_toggle",
            )
        )
        builder.row(
            InlineKeyboardButton(
                text=("🟢 درس: روشن" if lesson_on else "🔴 درس: خاموش"),
                callback_data="games:chico_lesson_toggle",
            )
        )
        builder.row(
            InlineKeyboardButton(text="📂 گروه بازی", callback_data="games:chico_groups"),
        )

    # Group list + delete-all only for games that don't have their own groups submenu
    if game_tasks and game_id not in ("catcher", "chico", "meowie", "trex", "piu_piu"):
        for tsk in game_tasks[:8]:
            title = (tsk.get("chat_title") or str(tsk["chat_id"]))[:28]
            builder.row(
                InlineKeyboardButton(
                    text=f"🗑 حذف: {title}",
                    callback_data=f"games:stopone:{tsk['id']}",
                )
            )
        builder.row(
            InlineKeyboardButton(
                text="🔴 حذف همه گروه‌های این بازی",
                callback_data=f"games:stopall:{game_id}",
            )
        )
    builder.row(
        InlineKeyboardButton(text="🔙 بازگشت به بازی‌ها", callback_data="panel:games"),
        InlineKeyboardButton(text="🏠 منوی اصلی", callback_data="panel:home"),
    )

    try:
        await edit_callback_message(callback, text, reply_markup=builder.as_markup())
    except Exception:
        pass
    await callback.answer()


async def _show_chico_love_menu(callback: CallbackQuery, session_id: int):
    st = await db.get_session_settings(session_id)
    love_on = bool(st.get("chico_love_enabled"))
    love_text = st.get("chico_love_text") or "بوس"
    spouse_on = bool(st.get("chico_spouse_enabled"))
    spouse_name = (st.get("chico_spouse_name") or "").strip() or "نداری"
    nxt = _next_in_cycle(love_text, CHICO_LOVE_TEXTS)
    text = (
        "<b>💞 بخش محبت (چیکو)</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"محبت خودکار: <b>{'🟢 روشن' if love_on else '🔴 خاموش'}</b>\n"
        f"متن محبت: <b>{love_text}</b>\n"
        f"همسر: <b>{'🟢 روشن' if spouse_on else '🔴 خاموش'}</b> — {spouse_name}"
    )
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text=("🟢 محبت: روشن" if love_on else "🔴 محبت: خاموش"),
            callback_data="games:chico_love_toggle",
        )
    )
    builder.row(
        InlineKeyboardButton(
            text=f"💞 متن محبت: {love_text} → {nxt}",
            callback_data="games:chico_love_cycle",
        )
    )
    builder.row(
        InlineKeyboardButton(
            text=("🟢 همسر: روشن" if spouse_on else "🔴 همسر: خاموش"),
            callback_data="games:chico_spouse_toggle",
        )
    )
    builder.row(
        InlineKeyboardButton(
            text=f"💍 همسر: {spouse_name}",
            callback_data="games:chico_spouse_set",
        )
    )
    builder.row(InlineKeyboardButton(text="🔙 بازگشت به چیکو", callback_data="games:info:chico"))
    await edit_callback_message(callback, text, reply_markup=builder.as_markup())


async def _show_chico_machine_menu(callback: CallbackQuery, session_id: int):
    st = await db.get_session_settings(session_id)
    collect_on = bool(st.get("chico_machine_enabled"))
    smuggle_on = bool(st.get("chico_smuggle_enabled"))
    text = (
        "<b>🚗 بخش ماشین (چیکو)</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"برداشت خودکار: <b>{'🟢 روشن' if collect_on else '🔴 خاموش'}</b>\n"
        f"قاچاق: <b>{'🟢 روشن' if smuggle_on else '🔴 خاموش'}</b>\n\n"
        "هر حدود یک ساعت دستور <code>ماشین</code> ارسال می‌شود.\n"
        "اول دکمه <b>جمع کن</b> و سپس در صورت روشن بودن <b>قاچاق</b> زده می‌شود."
    )
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text=("🟢 برداشت خودکار: روشن" if collect_on else "🔴 برداشت خودکار: خاموش"),
            callback_data="games:chico_machine_toggle",
        )
    )
    builder.row(
        InlineKeyboardButton(
            text=("🟢 قاچاق: روشن" if smuggle_on else "🔴 قاچاق: خاموش"),
            callback_data="games:chico_smuggle_toggle",
        )
    )
    builder.row(InlineKeyboardButton(text="🔙 بازگشت به چیکو", callback_data="games:info:chico"))
    await edit_callback_message(callback, text, reply_markup=builder.as_markup())


async def handle_games(callback: CallbackQuery):
    data = callback.data or ""
    user_id = await db.resolve_owner_id(callback.from_user.id)

    if data == "panel:games" or data == "games:list":
        await show_games_list(callback)
        return

    if data.startswith("games:info:"):
        gid = data.split(":")[-1]
        await show_game_info(callback, gid)
        return

    if data.startswith("games:switch:"):
        gid = data.split(":")[-1]
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        current = await db.get_game_switch(session["id"], gid)
        await db.set_game_switch(session["id"], gid, not current)
        await callback.answer("روشن شد ✅" if not current else "خاموش شد — گپ‌ها حفظ شدند")
        await show_game_info(callback, gid)
        return

    if data == "games:toggle_roar":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        st = await db.get_session_settings(session["id"])
        current = st.get("roar_text") or "غرش"
        new_text = "roar" if current == "غرش" else "غرش"
        await db.update_session_settings(session["id"], roar_text=new_text)
        await callback.answer(f"متن غرش: {new_text}")
        await show_game_info(callback, "trex")
        return



    if data == "games:revenge":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        st = await db.get_session_settings(session["id"])
        new_val = 0 if st.get("piu_revenge") else 1
        await db.update_session_settings(session["id"], piu_revenge=new_val)
        await callback.answer("انتقام خودکار روشن شد" if new_val else "انتقام خودکار خاموش شد")
        await show_game_info(callback, "piu_piu")
        return

    if data == "games:dog_food":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        st = await db.get_session_settings(session["id"])
        new_val = 0 if st.get("dog_food_enabled") else 1
        await db.update_session_settings(session["id"], dog_food_enabled=new_val)
        await callback.answer("غذای سگ روشن شد 🥩" if new_val else "غذای سگ خاموش شد")
        await show_game_info(callback, "piu_piu")
        return

    if data == "games:cycle_piu":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        st = await db.get_session_settings(session["id"])
        current = st.get("piu_text") or "پیو پیو"
        new_text = _next_in_cycle(current, PIU_TEXTS)
        await db.update_session_settings(session["id"], piu_text=new_text)
        await callback.answer(f"متن پیو: {new_text}")
        await show_game_info(callback, "piu_piu")
        return

    if data == "games:cycle_meow":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        st = await db.get_session_settings(session["id"])
        current = st.get("meow_text") or "میو"
        new_text = _next_in_cycle(current, MEOW_TEXTS)
        await db.update_session_settings(session["id"], meow_text=new_text)
        await callback.answer(f"متن میو: {new_text}")
        await show_game_info(callback, "meowie")
        return

    if data.startswith("games:stopone:"):
        task_id = int(data.split(":")[-1])
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        tasks = await db.get_active_game_tasks(session["id"])
        gid = "catcher"
        for t in tasks:
            if t["id"] == task_id:
                gid = t["game_type"]
                break
        await db.set_game_task_active(task_id, False)
        await callback.answer("از این گروه حذف شد")
        await show_game_info(callback, gid)
        return

    if data.startswith("games:interval:"):
        parts = data.split(":")
        if len(parts) < 4:
            await callback.answer()
            return
        gid = parts[2]
        delta_min = int(parts[3])
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        current = await db.get_game_interval(session["id"], gid)
        new_sec = max(60, min(3600, current + delta_min * 60))
        await db.update_game_interval(session["id"], gid, new_sec)
        await callback.answer(f"تایم: {_fmt_interval(new_sec)}")
        await show_game_info(callback, gid)
        return

    if data.startswith("games:stopall:"):
        gid = data.split(":")[-1]
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        tasks = await db.get_active_game_tasks(session["id"])
        for t in tasks:
            if t["game_type"] == gid:
                await db.set_game_task_active(t["id"], False)
        await callback.answer("همه حذف شدند")
        await show_game_info(callback, gid)
        return


    async def _show_game_groups(gid: str, title_fa: str, activate_cmd: str, back_cb: str):
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        tasks = await db.get_active_game_tasks(session["id"])
        game_tasks = [x for x in tasks if x["game_type"] == gid]
        lines = [
            f"<b>📂 گروه‌های بازی {title_fa}</b>",
            "━━━━━━━━━━━━━━━━━━━━",
            f"تعداد: <b>{len(game_tasks)}</b>",
            f"فعال‌سازی: <code>.{activate_cmd} اینجا</code>",
            f"حذف تکی: <code>.حذف {activate_cmd} اینجا</code>",
        ]
        if not game_tasks:
            lines.append("")
            lines.append("هنوز گروهی ثبت نشده.")
        text = "\n".join(lines)
        builder = InlineKeyboardBuilder()
        if game_tasks:
            for tsk in game_tasks[:15]:
                title = (tsk.get("chat_title") or str(tsk["chat_id"]))[:28]
                builder.row(
                    InlineKeyboardButton(
                        text=f"🗑 حذف: {title}",
                        callback_data=f"games:stopone:{tsk['id']}",
                    )
                )
            builder.row(
                InlineKeyboardButton(
                    text=f"🔴 حذف همه گروه‌های {title_fa}",
                    callback_data=f"games:stopall:{gid}",
                )
            )
        builder.row(InlineKeyboardButton(text=f"🔙 بازگشت به {title_fa}", callback_data=back_cb))
        await edit_callback_message(callback, text, reply_markup=builder.as_markup())
        await callback.answer()

    if data == "games:catcher_groups":
        await _show_game_groups("catcher", "کچر", "کچر", "games:info:catcher")
        return

    if data == "games:trex_groups":
        await _show_game_groups("trex", "تیرکسی", "تیرکسی", "games:info:trex")
        return

    if data == "games:piu_groups":
        await _show_game_groups("piu_piu", "پیو پیو", "پیوپیو", "games:info:piu_piu")
        return

    # legacy catcher_groups body kept for compatibility path above
    if False and data == "games:catcher_groups":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        tasks = await db.get_active_game_tasks(session["id"])
        game_tasks = [x for x in tasks if x["game_type"] == "catcher"]
        lines = [
            "<b>📂 گروه‌های بازی کچر</b>",
            "━━━━━━━━━━━━━━━━━━━━",
            f"تعداد: <b>{len(game_tasks)}</b>",
            "فعال‌سازی: <code>.کچر اینجا</code>",
            "حذف تکی: <code>.حذف کچر اینجا</code>",
        ]
        if not game_tasks:
            lines.append("")
            lines.append("هنوز گروهی ثبت نشده.")
        text = "\n".join(lines)
        builder = InlineKeyboardBuilder()
        if game_tasks:
            for tsk in game_tasks[:15]:
                title = (tsk.get("chat_title") or str(tsk["chat_id"]))[:28]
                builder.row(
                    InlineKeyboardButton(
                        text=f"🗑 حذف: {title}",
                        callback_data=f"games:stopone:{tsk['id']}",
                    )
                )
            builder.row(
                InlineKeyboardButton(
                    text="🔴 حذف همه گروه‌های کچر",
                    callback_data="games:stopall:catcher",
                )
            )
        builder.row(InlineKeyboardButton(text="🔙 بازگشت به کچر", callback_data="games:info:catcher"))
        await edit_callback_message(callback, text, reply_markup=builder.as_markup())
        await callback.answer()
        return

    if data == "games:catcher_second_toggle":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        st = await db.get_session_settings(session["id"])
        raw = st.get("catcher_second_bot")
        cur = bool(int(raw)) if raw is not None else True
        new_val = 0 if cur else 1
        await db.update_session_settings(session["id"], catcher_second_bot=new_val)
        await callback.answer("ربات دوم فعال شد 🤖" if new_val else "ربات دوم غیرفعال شد")
        await show_game_info(callback, "catcher")
        return

    if data == "games:cct":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        await callback.answer("در حال بررسی مینی‌اپ CCT…")
        async def _run_cct_probe():
            try:
                from modules.cct_claim import run_cct_claim
                text = await run_cct_claim(session["id"])
                if callback.message:
                    await callback.message.answer(text)
            except Exception as e:
                from loguru import logger as _log
                _log.warning(f"cct probe task: {e}")
        try:
            import asyncio as _aio
            _aio.create_task(_run_cct_probe())
        except Exception as e:
            from loguru import logger as _log
            _log.warning(f"cct task: {e}")
        return

    if data == "games:meowie_probe":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        await callback.answer("در حال بررسی مینی‌اپ میویی…")
        async def _run_meowie_probe():
            try:
                from modules.miniapp_probe import run_meowie_probe
                text = await run_meowie_probe(session["id"])
                if callback.message:
                    await callback.message.answer(text)
            except Exception as e:
                from loguru import logger as _log
                _log.warning(f"meowie probe task: {e}")
        try:
            import asyncio as _aio
            _aio.create_task(_run_meowie_probe())
        except Exception as e:
            from loguru import logger as _log
            _log.warning(f"meowie probe task: {e}")
        return

    if (data in ("games:catcher_quality", "games:catcher_quality2")
            or data.startswith("games:cq:") or data.startswith("games:cq2:")):
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        import json
        st = await db.get_session_settings(session["id"])
        # each bot keeps its own list so the two never overwrite each other
        second = data == "games:catcher_quality2" or data.startswith("games:cq2:")
        field = "catcher_qualities_second" if second else "catcher_qualities"
        try:
            quals = json.loads(st.get(field) or "{}")
        except Exception:
            quals = {}
        for q in CATCHER_QUALITIES:
            if q not in quals:
                quals[q] = 1

        prefix = "games:cq2:" if second else "games:cq:"
        if data.startswith("games:cq:") or data.startswith("games:cq2:"):
            key = data.split(":", 2)[-1]
            if key == "all_on":
                quals = {q: 1 for q in CATCHER_QUALITIES}
            elif key == "all_off":
                quals = {q: 0 for q in CATCHER_QUALITIES}
            elif key in CATCHER_QUALITIES:
                quals[key] = 0 if quals.get(key) else 1
            await db.update_session_settings(
                session["id"], **{field: json.dumps(quals, ensure_ascii=False)}
            )

        on_n = sum(1 for q in CATCHER_QUALITIES if quals.get(q))
        which = "ربات دوم" if second else "ربات اول (مارکت)"
        text = "\n".join([
            f"<b>💎 کیفیت کاراکتر — {which}</b>",
            "━━━━━━━━━━━━━━━━━━━━",
            f"روشن: <b>{on_n}/{len(CATCHER_QUALITIES)}</b>",
            "",
            "هر ربات فهرست کیفیت خودش را دارد و روی دیگری اثر نمی‌گذارد.",
        ])
        builder = InlineKeyboardBuilder()
        row = []
        for q in CATCHER_QUALITIES:
            on = bool(quals.get(q))
            label = f"{'✅' if on else '❌'} {q}"
            row.append(
                InlineKeyboardButton(
                    text=label,
                    callback_data=prefix + q,
                    style="success" if on else "danger",
                )
            )
            if len(row) == 2:
                builder.row(*row)
                row = []
        if row:
            builder.row(*row)
        builder.row(
            InlineKeyboardButton(text="فعال‌کردن همه", callback_data=prefix + "all_on",
                                 style="success"),
            InlineKeyboardButton(text="خاموش‌کردن همه", callback_data=prefix + "all_off",
                                 style="danger"),
        )
        builder.row(InlineKeyboardButton(
            text=("🔁 کیفیت ربات اول" if second else "🔁 کیفیت ربات دوم"),
            callback_data=("games:catcher_quality" if second else "games:catcher_quality2")
        ))
        builder.row(InlineKeyboardButton(text="🔙 بازگشت به کچر", callback_data="games:info:catcher"))
        await edit_callback_message(callback, text, reply_markup=builder.as_markup())
        await callback.answer()
        return


    if data == "games:chico_love_toggle":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        st = await db.get_session_settings(session["id"])
        new_val = 0 if st.get("chico_love_enabled") else 1
        await db.update_session_settings(session["id"], chico_love_enabled=new_val)
        await callback.answer("محبت روشن شد" if new_val else "محبت خاموش شد")
        await _show_chico_love_menu(callback, session["id"])
        return

    if data == "games:chico_love_cycle":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        st = await db.get_session_settings(session["id"])
        current = st.get("chico_love_text") or "بوس"
        new_text = _next_in_cycle(current, CHICO_LOVE_TEXTS)
        await db.update_session_settings(session["id"], chico_love_text=new_text)
        await callback.answer(f"متن محبت: {new_text}")
        await _show_chico_love_menu(callback, session["id"])
        return

    if data == "games:chico_spouse_toggle":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        st = await db.get_session_settings(session["id"])
        if not st.get("chico_spouse_id") and not st.get("chico_spouse_enabled"):
            await callback.answer("اول همسر را تنظیم کن", show_alert=True)
            return
        new_val = 0 if st.get("chico_spouse_enabled") else 1
        await db.update_session_settings(session["id"], chico_spouse_enabled=new_val)
        await callback.answer("همسر روشن شد" if new_val else "همسر خاموش شد")
        await _show_chico_love_menu(callback, session["id"])
        return

    if data == "games:chico_spouse_set":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        _set_chico_draft(callback.from_user.id, {"session_id": session["id"], "step": "spouse"})
        await callback.message.answer(
            "یوزرنیم یا آیدی عددی همسر را بفرست.\nمثال: @username یا 123456789\n/cancel برای لغو"
        )
        await callback.answer()
        return

    # ---- Chico: محبت submenu ----
    if data == "games:chico_love_menu":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        await _show_chico_love_menu(callback, session["id"])
        await callback.answer()
        return

    # ---- Chico: ماشین submenu ----
    if data == "games:chico_machine_menu":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        await _show_chico_machine_menu(callback, session["id"])
        await callback.answer()
        return

    if data == "games:chico_machine_toggle":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        st = await db.get_session_settings(session["id"])
        new_val = 0 if st.get("chico_machine_enabled") else 1
        await db.update_session_settings(session["id"], chico_machine_enabled=new_val)
        await callback.answer("برداشت خودکار روشن شد ✅" if new_val else "برداشت خودکار خاموش شد")
        await _show_chico_machine_menu(callback, session["id"])
        return

    if data == "games:chico_smuggle_toggle":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        st = await db.get_session_settings(session["id"])
        new_val = 0 if st.get("chico_smuggle_enabled") else 1
        await db.update_session_settings(session["id"], chico_smuggle_enabled=new_val)
        await callback.answer("قاچاق روشن شد ✅" if new_val else "قاچاق خاموش شد")
        await _show_chico_machine_menu(callback, session["id"])
        return

    if data == "games:chico_profit_toggle":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        st = await db.get_session_settings(session["id"])
        cur = st.get("chico_profit_enabled")
        cur_on = bool(int(cur if cur is not None else 1))
        new_val = 0 if cur_on else 1
        await db.update_session_settings(session["id"], chico_profit_enabled=new_val)
        await callback.answer("پروفیت روشن شد ✅" if new_val else "پروفیت خاموش شد")
        await show_game_info(callback, "chico")
        return

    if data == "games:chico_work_toggle":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        st = await db.get_session_settings(session["id"])
        new_val = 0 if st.get("chico_work_enabled") else 1
        await db.update_session_settings(session["id"], chico_work_enabled=new_val)
        await callback.answer("کار روشن شد ✅" if new_val else "کار خاموش شد")
        await show_game_info(callback, "chico")
        return

    if data == "games:chico_lesson_toggle":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        st = await db.get_session_settings(session["id"])
        new_val = 0 if st.get("chico_lesson_enabled") else 1
        await db.update_session_settings(session["id"], chico_lesson_enabled=new_val)
        await callback.answer("درس روشن شد ✅" if new_val else "درس خاموش شد")
        await show_game_info(callback, "chico")
        return

    # ---- Chico: گروه بازی ----
    if data == "games:chico_groups":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        tasks = await db.get_active_game_tasks(session["id"])
        game_tasks = [x for x in tasks if x["game_type"] == "chico"]
        lines = [
            "<b>📂 گروه‌های بازی چیکو</b>",
            "━━━━━━━━━━━━━━━━━━━━",
            f"تعداد: <b>{len(game_tasks)}</b>",
            "فعال‌سازی: <code>.چیکو اینجا</code>",
            "حذف تکی: <code>.حذف چیکو اینجا</code>",
        ]
        if not game_tasks:
            lines.append("")
            lines.append("هنوز گروهی ثبت نشده.")
        text = "\n".join(lines)
        builder = InlineKeyboardBuilder()
        if game_tasks:
            for tsk in game_tasks[:15]:
                title = (tsk.get("chat_title") or str(tsk["chat_id"]))[:28]
                builder.row(
                    InlineKeyboardButton(
                        text=f"🗑 حذف: {title}",
                        callback_data=f"games:stopone:{tsk['id']}",
                    )
                )
            builder.row(
                InlineKeyboardButton(
                    text="🔴 حذف همه گروه‌های چیکو",
                    callback_data="games:stopall:chico",
                )
            )
        builder.row(InlineKeyboardButton(text="🔙 بازگشت به چیکو", callback_data="games:info:chico"))
        await edit_callback_message(callback, text, reply_markup=builder.as_markup())
        await callback.answer()
        return

    # ---- Meowie: toggles & groups & priority ----
    if data == "games:meowie_pishi_toggle":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        st = await db.get_session_settings(session["id"])
        new_val = 0 if st.get("meowie_pishi_enabled") else 1
        await db.update_session_settings(session["id"], meowie_pishi_enabled=new_val)
        await callback.answer("پیشی برداشت روشن شد 🐱" if new_val else "پیشی برداشت خاموش شد")
        await show_game_info(callback, "meowie")
        return

    if data == "games:meowie_fish_toggle":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        st = await db.get_session_settings(session["id"])
        new_val = 0 if st.get("meowie_fish_enabled") else 1
        await db.update_session_settings(session["id"], meowie_fish_enabled=new_val)
        await callback.answer("ماهی روشن شد 🐟" if new_val else "ماهی خاموش شد")
        await show_game_info(callback, "meowie")
        return

    if data == "games:meowie_miniapp_toggle":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        st = await db.get_session_settings(session["id"])
        new_val = 0 if st.get("meowie_miniapp_enabled") else 1
        await db.update_session_settings(session["id"], meowie_miniapp_enabled=new_val)
        await callback.answer("مینی‌اپ میویی روشن شد" if new_val else "مینی‌اپ میویی خاموش شد")
        await show_game_info(callback, "meowie")
        return

    if data == "games:meowie_groups":
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        tasks = await db.get_active_game_tasks(session["id"])
        game_tasks = [x for x in tasks if x["game_type"] == "meowie"]
        lines = [
            "<b>📂 گروه‌های بازی میویی</b>",
            "━━━━━━━━━━━━━━━━━━━━",
            f"تعداد: <b>{len(game_tasks)}</b>",
            "فعال‌سازی: <code>.میویی اینجا</code>",
            "حذف تکی: <code>.حذف میویی اینجا</code>",
        ]
        if not game_tasks:
            lines.append("")
            lines.append("هنوز گروهی ثبت نشده.")
        text = "\n".join(lines)
        builder = InlineKeyboardBuilder()
        if game_tasks:
            for tsk in game_tasks[:15]:
                title = (tsk.get("chat_title") or str(tsk["chat_id"]))[:28]
                builder.row(
                    InlineKeyboardButton(
                        text=f"🗑 حذف: {title}",
                        callback_data=f"games:stopone:{tsk['id']}",
                    )
                )
            builder.row(
                InlineKeyboardButton(
                    text="🔴 حذف همه گروه‌های میویی",
                    callback_data="games:stopall:meowie",
                )
            )
        builder.row(InlineKeyboardButton(text="🔙 بازگشت به میویی", callback_data="games:info:meowie"))
        await edit_callback_message(callback, text, reply_markup=builder.as_markup())
        await callback.answer()
        return

    if data == "games:meowie_fish_priority" or data.startswith("games:mfp:"):
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        import json as _json
        st = await db.get_session_settings(session["id"])
        default_prio = ["یخچال", "بده پیشی بخوره", "بده بچه بخوره", "فروش"]
        try:
            prio = _json.loads(st.get("meowie_fish_priority") or "[]")
            if not isinstance(prio, list) or not prio:
                prio = list(default_prio)
        except Exception:
            prio = list(default_prio)

        if data.startswith("games:mfp:"):
            action = data.split(":", 2)[-1]
            if action == "reset":
                prio = list(default_prio)
            elif action.startswith("up_") or action.startswith("dn_"):
                idx = int(action.split("_")[1])
                if 0 <= idx < len(prio):
                    if action.startswith("up_") and idx > 0:
                        prio[idx - 1], prio[idx] = prio[idx], prio[idx - 1]
                    elif action.startswith("dn_") and idx < len(prio) - 1:
                        prio[idx + 1], prio[idx] = prio[idx], prio[idx + 1]
            await db.update_session_settings(
                session["id"], meowie_fish_priority=_json.dumps(prio, ensure_ascii=False)
            )

        lines = [
            "<b>🎯 اولویت دکمه‌های ماهی</b>",
            "━━━━━━━━━━━━━━━━━━━━",
            "سلف اولین دکمه‌ای که در لیست هست و در منوی ربات وجود دارد را می‌زند.",
            "اگر «یخچال» انتخاب شود، بعداً چرخه پخت/تغذیه هم اجرا می‌شود.",
            "",
            "<b>ترتیب فعلی:</b>",
        ]
        for i, name in enumerate(prio):
            lines.append(f"{i + 1}. {name}")
        text = "\n".join(lines)
        builder = InlineKeyboardBuilder()
        for i, name in enumerate(prio):
            row_btns = []
            if i > 0:
                row_btns.append(InlineKeyboardButton(text="⬆️", callback_data=f"games:mfp:up_{i}"))
            row_btns.append(InlineKeyboardButton(text=f"{i + 1}. {name}", callback_data="games:meowie_fish_priority"))
            if i < len(prio) - 1:
                row_btns.append(InlineKeyboardButton(text="⬇️", callback_data=f"games:mfp:dn_{i}"))
            builder.row(*row_btns)
        builder.row(InlineKeyboardButton(text="🔄 بازنشانی ترتیب پیش‌فرض", callback_data="games:mfp:reset"))
        builder.row(InlineKeyboardButton(text="🔙 بازگشت به میویی", callback_data="games:info:meowie"))
        await edit_callback_message(callback, text, reply_markup=builder.as_markup())
        await callback.answer()
        return

    if data == "games:meowie_fridge_priority" or data.startswith("games:mfrp:"):
        session = await db.get_user_session(user_id)
        if not session:
            await callback.answer("اکانت متصل نیست", show_alert=True)
            return
        import json as _json
        st = await db.get_session_settings(session["id"])
        default_prio = ["بده پیشی بخوره", "بده بچه بخوره", "فروش", "بپوخش"]
        try:
            prio = _json.loads(st.get("meowie_fridge_priority") or "[]")
            if not isinstance(prio, list) or not prio:
                prio = list(default_prio)
        except Exception:
            prio = list(default_prio)

        if data.startswith("games:mfrp:"):
            action = data.split(":", 2)[-1]
            if action == "reset":
                prio = list(default_prio)
            elif action.startswith("up_") or action.startswith("dn_"):
                idx = int(action.split("_")[1])
                if 0 <= idx < len(prio):
                    if action.startswith("up_") and idx > 0:
                        prio[idx - 1], prio[idx] = prio[idx], prio[idx - 1]
                    elif action.startswith("dn_") and idx < len(prio) - 1:
                        prio[idx + 1], prio[idx] = prio[idx], prio[idx + 1]
            await db.update_session_settings(
                session["id"], meowie_fridge_priority=_json.dumps(prio, ensure_ascii=False)
            )

        lines = [
            "<b>❄️ اولویت دکمه‌های یخچال</b>",
            "━━━━━━━━━━━━━━━━━━━━",
            "وقتی «یخچال میویی» باز می‌شود، سلف اولین دکمه‌ای که در لیست هست و در منوی یخچال وجود دارد را می‌زند.",
            "اگر ماهی پخته نشده باشد، اول «بپوخش» و تایید (✅) را می‌زند و بعد طبق همین اولویت پیش می‌رود.",
            "",
            "<b>ترتیب فعلی:</b>",
        ]
        for i, name in enumerate(prio):
            lines.append(f"{i + 1}. {name}")
        text = "\n".join(lines)
        builder = InlineKeyboardBuilder()
        for i, name in enumerate(prio):
            row_btns = []
            if i > 0:
                row_btns.append(InlineKeyboardButton(text="⬆️", callback_data=f"games:mfrp:up_{i}"))
            row_btns.append(InlineKeyboardButton(
                text=f"{i + 1}. {name}", callback_data="games:meowie_fridge_priority"
            ))
            if i < len(prio) - 1:
                row_btns.append(InlineKeyboardButton(text="⬇️", callback_data=f"games:mfrp:dn_{i}"))
            builder.row(*row_btns)
        builder.row(InlineKeyboardButton(
            text="🔄 بازنشانی ترتیب پیش‌فرض", callback_data="games:mfrp:reset"
        ))
        builder.row(InlineKeyboardButton(
            text="🔙 بازگشت به میویی", callback_data="games:info:meowie"
        ))
        await edit_callback_message(callback, text, reply_markup=builder.as_markup())
        await callback.answer()
        return

    await callback.answer()


async def handle_chico_text(message) -> bool:
    """Process spouse username/id input. Returns True if consumed."""
    tg_id = message.from_user.id if message.from_user else 0
    if not has_chico_draft(tg_id):
        return False
    draft = _chico_draft.get(tg_id)
    if not draft:
        return False
    text = (message.text or "").strip()
    if text.lower() in ("/cancel", "cancel", "لغو", "/لغو"):
        _chico_draft.pop(tg_id, None)
        clear_pending(tg_id)
        await message.answer("لغو شد.")
        return True
    touch_pending(tg_id)
    raw = text.strip()
    if raw.startswith("https://t.me/"):
        raw = raw.rstrip("/").split("/")[-1]
    if raw.startswith("t.me/"):
        raw = raw.split("/")[-1]
    uname = raw[1:] if raw.startswith("@") else raw
    uname = uname.strip()
    spouse_id = None
    spouse_name = None
    if uname.lstrip("-").isdigit():
        spouse_id = int(uname)
        try:
            chat = await message.bot.get_chat(spouse_id)
            spouse_name = getattr(chat, "first_name", None) or getattr(chat, "title", None) or str(spouse_id)
            if getattr(chat, "username", None):
                spouse_name = chat.username
        except Exception:
            spouse_name = str(spouse_id)
    else:
        # try username resolution more carefully
        try:
            chat = await message.bot.get_chat(f"@{uname}")
            spouse_id = int(chat.id)
            spouse_name = getattr(chat, "username", None) or getattr(chat, "first_name", None) or uname
        except Exception:
            # fallback: DB search
            try:
                u = await db.search_user_by_username(uname)
                if u:
                    spouse_id = int(u["user_id"])
                    spouse_name = u.get("username") or uname
            except Exception:
                pass
        if not spouse_id:
            await message.answer("کاربر پیدا نشد. دوباره بفرست یا /cancel")
            return True
    sid = draft["session_id"]
    await db.update_session_settings(
        sid,
        chico_spouse_id=spouse_id,
        chico_spouse_name=str(spouse_name)[:64],
        chico_spouse_enabled=1,
    )
    _chico_draft.pop(tg_id, None)
    clear_pending(tg_id)
    await message.answer(f"✅ همسر تنظیم شد: <b>{spouse_name}</b> (<code>{spouse_id}</code>)")
    return True
