"""
TREXY SELF - Profile Clock Panel (Multi-user)
"""
from datetime import datetime

from aiogram.types import CallbackQuery
from core.ui import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder
from database.db import db
from modules.profile.fonts import FONT_NAMES, apply_font
from core.callback_utils import edit_callback_message


def _clean_profile_names(me, settings: dict, strip_clock_from_name):
    """Return the saved clean names, healing older records with stacked clock suffixes."""
    first_saved = (settings.get("original_first_name") or "").strip()
    last_saved = (settings.get("original_last_name") or "").strip()
    first = strip_clock_from_name(first_saved if first_saved else (me.first_name or ""))
    last = strip_clock_from_name(last_saved if last_saved else (me.last_name or ""))
    return first, last


def _with_clock(base: str, font_id: int) -> str:
    styled_time = apply_font(datetime.now().strftime("%H:%M"), font_id)
    if base and base not in ("User", "user", "—", "-"):
        return f"{base} {styled_time}".strip()[:64]
    return styled_time[:64]


async def show_profile_main(callback: CallbackQuery):
    user_id = await db.resolve_owner_id(callback.from_user.id)
    session = await db.get_user_session(user_id)
    if not session:
        await callback.answer("ابتدا اکانت وصل کنید", show_alert=True)
        return

    st = await db.get_session_settings(session["id"])
    clock_on = bool(st.get("clock_enabled"))
    font_id = int(st.get("clock_font") or 0)
    target = st.get("clock_target") or "first_name"
    preview = apply_font("Mahdi 14:30", font_id)

    text = (
        f"<b>🕒 ساعت پروفایل</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"وضعیت: {'🟢 فعال' if clock_on else '🔴 غیرفعال'}\n"
        f"محل نمایش: <b>{'نام (First Name)' if target == 'first_name' else 'فامیلی (Last Name)'}</b>\n"
        f"فونت: <code>{font_id}</code> — {FONT_NAMES[font_id] if 0 <= font_id < len(FONT_NAMES) else '?'}\n"
        f"پیش‌نمایش: <b>{preview}</b>\n"
    )

    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(
        text="🔴 خاموش کردن" if clock_on else "🟢 روشن کردن",
        callback_data="clock:toggle",
    ))
    builder.row(
        InlineKeyboardButton(text="📝 روی نام", callback_data="clock:target:first_name"),
        InlineKeyboardButton(text="📝 روی فامیلی", callback_data="clock:target:last_name"),
    )
    builder.row(
        InlineKeyboardButton(text="📄 روی بیوگرافی", callback_data="clock:target:about"),
    )
    builder.row(InlineKeyboardButton(text="🔤 انتخاب فونت", callback_data="clock:fonts"))
    builder.row(InlineKeyboardButton(text="🔙 بازگشت", callback_data="panel:features"))

    await edit_callback_message(callback, text, reply_markup=builder.as_markup())
    await callback.answer()


async def handle_clock(callback: CallbackQuery):
    data = callback.data or ""
    user_id = await db.resolve_owner_id(callback.from_user.id)
    session = await db.get_user_session(user_id)
    if not session:
        await callback.answer("اکانت متصل نیست", show_alert=True)
        return
    sid = session["id"]

    if data == "clock:toggle" or data == "panel:clock":
        if data == "panel:clock":
            await show_profile_main(callback)
            return

        st = await db.get_session_settings(sid)
        new_val = 0 if st.get("clock_enabled") else 1
        from core.client import clients
        from scheduler.tasks import strip_clock_from_name
        from telethon.tl.functions.account import UpdateProfileRequest
        client = clients.get_client(sid)

        if client:
            try:
                me = await client.get_me()
                first, last = _clean_profile_names(me, st, strip_clock_from_name)
                target = st.get("clock_target") or "first_name"
                if new_val:
                    font_id = int(st.get("clock_font") or 0)
                    first_value = _with_clock(first, font_id) if target == "first_name" else first
                    last_value = _with_clock(last, font_id) if target == "last_name" else last
                    about_base = strip_clock_from_name((st.get("original_about") or getattr(me, "about", None) or "").strip())
                    about_value = about_base
                    if target == "about":
                        about_value = f"{about_base} {apply_font(datetime.now().strftime('%H:%M'), font_id)}".strip() if about_base else apply_font(datetime.now().strftime("%H:%M"), font_id)
                    kwargs = {"first_name": first_value, "last_name": last_value}
                    if target == "about":
                        kwargs["about"] = about_value[:70]
                    await client(UpdateProfileRequest(**kwargs))
                    await db.update_session_settings(
                        sid,
                        clock_enabled=1,
                        original_first_name=first,
                        original_last_name=last,
                        original_about=about_base,
                    )
                else:
                    about_base = strip_clock_from_name((st.get("original_about") or getattr(me, "about", None) or "").strip())
                    await client(UpdateProfileRequest(first_name=first, last_name=last, about=about_base[:70] if about_base else ""))
                    await db.update_session_settings(
                        sid,
                        clock_enabled=0,
                        original_first_name=first,
                        original_last_name=last,
                        original_about=about_base,
                    )
            except Exception as exc:
                # Keep the setting usable; scheduler can retry once the session is healthy.
                await db.update_session_settings(sid, clock_enabled=new_val)
        else:
            await db.update_session_settings(sid, clock_enabled=new_val)

        await callback.answer("ساعت روشن شد ✅" if new_val else "ساعت خاموش شد 🔴")
        await show_profile_main(callback)
        return

    if data.startswith("clock:target:"):
        target = data.split(":")[-1]
        if target not in ("first_name", "last_name", "about"):
            await callback.answer("محل انتخابی معتبر نیست.", show_alert=True)
            return

        st = await db.get_session_settings(sid)
        old_target = st.get("clock_target") or "first_name"
        if target == old_target:
            await callback.answer("این محل از قبل انتخاب شده است.")
            await show_profile_main(callback)
            return

        from core.client import clients
        from scheduler.tasks import strip_clock_from_name
        from telethon.tl.functions.account import UpdateProfileRequest
        client = clients.get_client(sid)
        if client and st.get("clock_enabled"):
            try:
                me = await client.get_me()
                first, last = _clean_profile_names(me, st, strip_clock_from_name)
                font_id = int(st.get("clock_font") or 0)
                first_value = _with_clock(first, font_id) if target == "first_name" else first
                last_value = _with_clock(last, font_id) if target == "last_name" else last
                # The old field is explicitly restored while the new field receives the clock.
                await client(UpdateProfileRequest(first_name=first_value, last_name=last_value))
                await db.update_session_settings(
                    sid,
                    clock_target=target,
                    original_first_name=first,
                    original_last_name=last,
                )
            except Exception:
                await callback.answer("تغییر محل ساعت انجام نشد؛ اتصال اکانت را بررسی کن.", show_alert=True)
                return
        else:
            await db.update_session_settings(sid, clock_target=target)

        await callback.answer(f"ساعت روی {'نام' if target == 'first_name' else 'فامیلی'} تنظیم شد")
        await show_profile_main(callback)
        return

    if data == "clock:fonts":
        st = await db.get_session_settings(sid)
        current = int(st.get("clock_font") or 0)
        from modules.profile.fonts import font_preview
        builder = InlineKeyboardBuilder()
        for i, name in enumerate(FONT_NAMES):
            mark = "✅ " if i == current else ""
            preview = font_preview(i, "12:34")
            builder.row(InlineKeyboardButton(text=f"{mark}{name}  {preview}", callback_data=f"clock:setfont:{i}"))
        builder.row(InlineKeyboardButton(text="🔙 بازگشت", callback_data="panel:clock"))
        await edit_callback_message(
            callback,
            "<b>🔤 انتخاب فونت ساعت</b>\nهر فونت فقط روی بخش ساعت اعمال می‌شود.",
            reply_markup=builder.as_markup(),
        )
        await callback.answer()
        return

    if data.startswith("clock:setfont:"):
        fid = int(data.split(":")[-1])
        await db.update_session_settings(sid, clock_font=fid)
        await callback.answer(f"فونت {fid} انتخاب شد")
        await show_profile_main(callback)
        return
