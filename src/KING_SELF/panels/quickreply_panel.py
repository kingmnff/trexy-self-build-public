"""
TREXY SELF - Private quick replies panel (پاسخ سریع پیوی)
"""

import json
import time

from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from core.ui import InlineKeyboardButton

from database.db import db
from core.callback_utils import edit_callback_message
from core.pending import set_pending, clear_pending, touch_pending

_qr_draft = {}
_QR_TIMEOUT = 3600


def has_qr_draft(user_id: int) -> bool:
    d = _qr_draft.get(user_id)
    if not d:
        return False
    if time.time() - d.get("_ts", 0) > _QR_TIMEOUT:
        _qr_draft.pop(user_id, None)
        clear_pending(user_id)
        return False
    return True


def _set_draft(user_id: int):
    _qr_draft[user_id] = {"_ts": time.time()}
    set_pending(user_id, "qr", {}, on_clear=lambda: _qr_draft.pop(user_id, None))


def _load_rules(st: dict) -> list:
    try:
        rules = json.loads(st.get("quick_replies") or "[]")
        if not isinstance(rules, list):
            return []
        return [r for r in rules if isinstance(r, dict) and (r.get("t") or "").strip()]
    except Exception:
        return []


async def show_qr_panel(callback: CallbackQuery):
    user_id = await db.resolve_owner_id(callback.from_user.id)
    session = await db.get_user_session(user_id)
    if not session:
        await callback.answer("اکانت متصل نیست", show_alert=True)
        return
    st = await db.get_session_settings(session["id"])
    rules = _load_rules(st)

    lines = [
        "<b>⚡ پاسخ سریع پیوی</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        f"تعداد: <b>{len(rules)}</b>",
        "",
        "در پیوی، هر کس دقیقاً کلمهٔ کلیدی را بنویسد، سلف درجا جواب ذخیره‌شده را می‌دهد.",
        "افزودن: <code>.پاسخ سریع کلمه | جواب</code>",
    ]
    if not rules:
        lines.append("")
        lines.append("هنوز چیزی ذخیره نشده.")

    builder = InlineKeyboardBuilder()
    for i, r in enumerate(rules[:20]):
        trig = (r.get("t") or "").strip()
        ans = (r.get("a") or "").strip()
        label = f"🗑 «{trig}» → {ans}"[:60]
        builder.row(InlineKeyboardButton(
            text=label,
            callback_data=f"qr:del:{i}",
            style="danger",
        ))
    builder.row(InlineKeyboardButton(
        text="➕ افزودن پاسخ سریع", callback_data="qr:add", style="success"
    ))
    if rules:
        builder.row(InlineKeyboardButton(
            text="🧹 پاک کردن همه", callback_data="qr:clear", style="danger"
        ))
    builder.row(InlineKeyboardButton(
        text="🔙 بازگشت به امکانات", callback_data="panel:features"
    ))
    await edit_callback_message(callback, "\n".join(lines), reply_markup=builder.as_markup())
    await callback.answer()


async def handle_qr(callback: CallbackQuery):
    data = callback.data or ""
    user_id = await db.resolve_owner_id(callback.from_user.id)
    session = await db.get_user_session(user_id)
    if not session:
        await callback.answer("اکانت متصل نیست", show_alert=True)
        return

    if data == "panel:quickreply":
        await show_qr_panel(callback)
        return

    st = await db.get_session_settings(session["id"])
    rules = _load_rules(st)

    if data == "qr:add":
        _set_draft(callback.from_user.id)
        await callback.message.answer(
            "<b>⚡ افزودن پاسخ سریع پیوی</b>\n"
            "کلمه و جواب را با | جدا کن؛ مثال:\n"
            "<code>سلام | سلام چطوری</code>"
        )
        await callback.answer()
        return

    if data.startswith("qr:del:"):
        try:
            idx = int(data.rsplit(":", 1)[-1])
        except Exception:
            idx = -1
        if 0 <= idx < len(rules):
            removed = rules.pop(idx)
            await db.update_session_settings(
                session["id"], quick_replies=json.dumps(rules, ensure_ascii=False)
            )
            await callback.answer(f"🗑 «{removed.get('t')}» حذف شد")
        else:
            await callback.answer("پیدا نشد", show_alert=True)
        await show_qr_panel(callback)
        return

    if data == "qr:clear":
        await db.update_session_settings(session["id"], quick_replies="[]")
        await callback.answer("همه پاک شد")
        await show_qr_panel(callback)
        return

    await callback.answer()


async def handle_qr_text(message: Message) -> bool:
    tg_id = message.from_user.id if message.from_user else 0
    if not has_qr_draft(tg_id):
        return False
    text = (message.text or "").strip()
    if text.lower() in ("/cancel", "cancel", "لغو", "/لغو"):
        _qr_draft.pop(tg_id, None)
        clear_pending(tg_id)
        await message.answer("لغو شد.")
        return True
    touch_pending(tg_id)
    user_id = await db.resolve_owner_id(tg_id)
    session = await db.get_user_session(user_id)
    if not session:
        _qr_draft.pop(tg_id, None)
        clear_pending(tg_id)
        await message.answer("اکانت متصل نیست.")
        return True
    _qr_draft.pop(tg_id, None)
    clear_pending(tg_id)
    if "|" not in text:
        await message.answer("فرمت: <code>کلمه | جواب</code>")
        return True
    trigger, answer = [x.strip() for x in text.split("|", 1)]
    if not trigger or not answer:
        await message.answer("فرمت: <code>کلمه | جواب</code>")
        return True
    st = await db.get_session_settings(session["id"])
    rules = _load_rules(st)
    rules = [r for r in rules if (r.get("t") or "").strip().lower() != trigger.lower()]
    rules.append({"t": trigger[:100], "a": answer[:500]})
    await db.update_session_settings(
        session["id"], quick_replies=json.dumps(rules, ensure_ascii=False)
    )
    await message.answer(f"✅ پاسخ سریع ذخیره شد:\n«{trigger}» → {answer}")
    return True
