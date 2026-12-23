"""
TREXY SELF - NFT (Collectible Gifts) auto-buy panel
Live Telegram resale market via:
  1) payments.getStarGifts
  2) payments.getResaleStarGifts(gift_id, sort_by_price=True) in parallel
"""

import asyncio
import json
from aiogram.types import CallbackQuery, Message
from core.ui import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder
from loguru import logger

from database.db import db
from core.callback_utils import edit_callback_message
from core.client import clients

MIN_NFT_STARS = 125
import time as _time

_nft_draft = {}
_NFT_TIMEOUT = 3600


def has_nft_draft(user_id: int) -> bool:
    d = _nft_draft.get(user_id)
    if not d:
        return False
    ts = d.get("_ts") if isinstance(d, dict) else None
    if ts and _time.time() - float(ts) > _NFT_TIMEOUT:
        _nft_draft.pop(user_id, None)
        return False
    return True


def _stamp(d: dict) -> dict:
    d = dict(d)
    d["_ts"] = _time.time()
    return d


async def _require_access(user_id: int) -> bool:
    return await db.has_nft_access(user_id)


def _extract_stars_price(gift_obj) -> int:
    if gift_obj is None:
        return 0
    for attr in ("resell_stars", "stars", "resell_min_stars"):
        val = getattr(gift_obj, attr, None)
        if val is not None:
            try:
                n = int(val)
                if n > 0:
                    return n
            except Exception:
                pass
    amounts = getattr(gift_obj, "resell_amount", None) or getattr(gift_obj, "amounts", None)
    if amounts is not None:
        seq = amounts if isinstance(amounts, (list, tuple)) else [amounts]
        for amt in seq:
            try:
                n = int(getattr(amt, "amount", amt))
                if n > 0:
                    return n
            except Exception:
                continue
    return 0


def _gift_title(g) -> str:
    return str(
        getattr(g, "title", None)
        or getattr(g, "slug", None)
        or getattr(g, "id", "")
        or "Gift"
    )


def _gift_link(g) -> str | None:
    """Build t.me/nft link without duplicating the number in the slug."""
    slug = getattr(g, "slug", None)
    num = getattr(g, "num", None)
    if not slug:
        return None
    slug = str(slug)
    # If slug already ends with -digits, don't append num again
    if num is not None:
        suffix = f"-{num}"
        if slug.endswith(suffix) or slug.rstrip("0123456789").endswith("-") and slug.split("-")[-1].isdigit():
            # slug already contains number
            if slug.split("-")[-1].isdigit():
                return f"https://t.me/nft/{slug}"
            return f"https://t.me/nft/{slug}-{num}"
        return f"https://t.me/nft/{slug}-{num}"
    return f"https://t.me/nft/{slug}"


async def _get_stars_balance(session_id: int):
    client = clients.get_client(session_id)
    if not client:
        return None
    try:
        from telethon.tl.functions.payments import GetStarsStatusRequest
        from telethon.tl.types import InputPeerSelf
        status = await client(GetStarsStatusRequest(peer=InputPeerSelf()))
        bal = getattr(status, "balance", None)
        if bal is None:
            return None
        if hasattr(bal, "amount"):
            return int(bal.amount)
        return int(bal)
    except Exception as e:
        logger.warning(f"GetStarsStatus failed session={session_id}: {e}")
        return None


async def _get_gram_balance(session_id: int):
    """
    Read TON/Gram balance from the account's payment/wallet side.
    Telegram exposes TON via stars status extended fields or payments.getStarsStatus
    and sometimes via account connected wallets. We try several known paths.
    """
    client = clients.get_client(session_id)
    if not client:
        return None
    try:
        from telethon.tl.functions.payments import GetStarsStatusRequest
        from telethon.tl.types import InputPeerSelf
        status = await client(GetStarsStatusRequest(peer=InputPeerSelf()))
        # Some layers expose ton/nanoton on status or nested balance objects
        for attr in ("ton_balance", "balance_ton", "ton", "grams"):
            val = getattr(status, attr, None)
            if val is not None:
                try:
                    if hasattr(val, "amount"):
                        # TON is often in nanotons
                        amt = int(val.amount)
                        return round(amt / 1e9, 4) if amt > 10_000 else amt
                    return float(val)
                except Exception:
                    pass
        # history / subscriptions sometimes carry currency info — best-effort
        history = getattr(status, "history", None) or []
        for item in history[:5]:
            cur = getattr(item, "currency", None) or getattr(item, "amount", None)
            if cur is None:
                continue
            cname = str(getattr(cur, "currency", "") or "").upper()
            if cname in ("TON", "GRAM", "XTR"):
                try:
                    amt = int(getattr(cur, "amount", 0) or 0)
                    if cname in ("TON", "GRAM") and amt:
                        return round(amt / 1e9, 4) if amt > 10_000 else amt
                except Exception:
                    pass
    except Exception as e:
        logger.debug(f"GetStarsStatus gram path failed session={session_id}: {e}")

    # Fallback: try GetPaymentForm-less wallet via raw request if available
    try:
        from telethon.tl.functions.payments import GetStarsTransactionsRequest
        from telethon.tl.types import InputPeerSelf
        # Some clients list balances in transactions meta
        _ = await client(GetStarsTransactionsRequest(peer=InputPeerSelf(), offset="", limit=1))
    except Exception:
        pass
    return None


def _extract_ton_price(gift_obj) -> float:
    """Extract TON/Gram resale price if present (nanotons → TON)."""
    if gift_obj is None:
        return 0.0
    for attr in ("resell_ton", "ton", "resell_amount_ton", "ton_amount"):
        val = getattr(gift_obj, attr, None)
        if val is not None:
            try:
                n = float(val)
                if n > 10_000:  # likely nanotons
                    return round(n / 1e9, 4)
                if n > 0:
                    return n
            except Exception:
                pass
    amounts = getattr(gift_obj, "resell_amount", None) or getattr(gift_obj, "amounts", None)
    if amounts is not None:
        seq = amounts if isinstance(amounts, (list, tuple)) else [amounts]
        for amt in seq:
            try:
                currency = str(getattr(amt, "currency", "") or "").upper()
                n = float(getattr(amt, "amount", amt) or 0)
                if currency in ("TON", "GRAM") and n > 0:
                    return round(n / 1e9, 4) if n > 10_000 else n
            except Exception:
                continue
    return 0.0


async def _scan_one_resale(client, item: dict):
    """Scan one gift type for cheapest live listing (Stars + TON/Gram). Returns dict or None."""
    try:
        from telethon.tl.functions.payments import GetResaleStarGiftsRequest
        kwargs = dict(gift_id=item["id"], offset="", limit=5, sort_by_price=True)
        # First pass: stars-only if supported
        try:
            res = await client(GetResaleStarGiftsRequest(**kwargs, stars_only=True))
        except TypeError:
            res = await client(GetResaleStarGiftsRequest(**kwargs))
        gifts = list(getattr(res, "gifts", []) or [])

        # Second pass: non-stars (TON) listings if API allows
        ton_gifts = []
        try:
            res_ton = await client(GetResaleStarGiftsRequest(**kwargs, stars_only=False))
            ton_gifts = list(getattr(res_ton, "gifts", []) or [])
        except Exception:
            try:
                # some layers have no stars_only — already got mixed list
                ton_gifts = gifts
            except Exception:
                pass

        best_price = None
        best_link = None
        best_ton = None
        best_ton_link = None
        for rg in gifts:
            price = _extract_stars_price(rg)
            if price > 0 and (best_price is None or price < best_price):
                best_price = price
                best_link = _gift_link(rg)
            ton_p = _extract_ton_price(rg)
            if ton_p > 0 and (best_ton is None or ton_p < best_ton):
                best_ton = ton_p
                best_ton_link = _gift_link(rg)
        for rg in ton_gifts:
            ton_p = _extract_ton_price(rg)
            if ton_p > 0 and (best_ton is None or ton_p < best_ton):
                best_ton = ton_p
                best_ton_link = _gift_link(rg)
            price = _extract_stars_price(rg)
            if price > 0 and (best_price is None or price < best_price):
                best_price = price
                best_link = _gift_link(rg)

        if best_price is None and best_ton is None:
            return None
        return {
            "id": str(item["id"]),
            "gift_id": item["id"],
            "name": item["name"],
            "stars": int(best_price) if best_price else 0,
            "ton": float(best_ton) if best_ton else 0.0,
            "link": best_link or best_ton_link,
            "listings": int(getattr(res, "count", len(gifts)) or len(gifts)),
        }
    except Exception as e:
        logger.debug(f"resale scan gift_id={item['id']}: {e}")
        return None


async def _list_live_market(session_id: int):
    """Parallel live resale scan — much faster than sequential."""
    client = clients.get_client(session_id)
    if not client:
        return []

    catalog = []
    try:
        from telethon.tl.functions.payments import GetStarGiftsRequest
        res = await client(GetStarGiftsRequest(hash=0))
        for g in getattr(res, "gifts", []) or []:
            gift_id = getattr(g, "id", None)
            if gift_id is None:
                continue
            availability_resale = getattr(g, "availability_resale", None)
            # Prefer types that actually have resale stock
            if not availability_resale:
                sold_out = bool(getattr(g, "sold_out", False))
                if not sold_out:
                    continue
            catalog.append({
                "id": int(gift_id),
                "name": _gift_title(g),
            })
    except Exception as e:
        logger.error(f"GetStarGifts failed: {e}")
        return []

    if not catalog:
        return []

    # Cap concurrent scans for speed + rate-limit safety
    catalog = catalog[:30]
    tasks = [_scan_one_resale(client, item) for item in catalog]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    out = []
    for r in results:
        if isinstance(r, dict) and (r.get("stars") or r.get("ton")):
            out.append(r)
    out.sort(key=lambda x: (x.get("stars") or 10**9, x.get("ton") or 10**9))
    return out[:40]


async def _find_cheapest_listing(session_id: int, gift_id: int = None, gift_name: str = None):
    client = clients.get_client(session_id)
    if not client:
        return None

    if gift_id is None and gift_name:
        catalog = await _list_live_market(session_id)
        for it in catalog:
            if gift_name.lower() in it["name"].lower() or it["name"].lower() in gift_name.lower():
                return {
                    "name": it["name"],
                    "stars": it["stars"],
                    "link": it.get("link"),
                    "gift_id": it.get("gift_id"),
                    "listings": it.get("listings"),
                }
        return None

    if gift_id is None:
        return None

    item = {"id": int(gift_id), "name": str(gift_name or gift_id)}
    return await _scan_one_resale(client, item)


async def _access_denied_kb():
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="📩 درخواست فعال‌سازی",
            url="https://t.me/KING_MN_FF",
        )
    )
    builder.row(InlineKeyboardButton(text="🔙 بازگشت", callback_data="panel:features"))
    return builder.as_markup()


async def show_nft_panel(callback: CallbackQuery):
    user_id = await db.resolve_owner_id(callback.from_user.id)
    if not await _require_access(user_id):
        text = (
            "<b>🎁 خرید NFT</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "برای فعال کردن این بخش درخواست بده.\n"
            "از دکمه زیر به ادمین پیام بده."
        )
        await edit_callback_message(callback, text, reply_markup=await _access_denied_kb())
        await callback.answer()
        return

    session = await db.get_user_session(user_id)
    if not session:
        await callback.answer("ابتدا اکانت وصل کنید", show_alert=True)
        return

    stars = await _get_stars_balance(session["id"])
    grams = await _get_gram_balance(session["id"])
    active_orders = await db.get_active_nft_orders(session["id"])
    paused = await db.get_nft_orders(session["id"], active_only=False)
    paused_count = sum(1 for o in paused if not o.get("is_active"))

    text = (
        "<b>🎁 خرید NFT (بازار هدایای تلگرام)</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"⭐ موجودی استارز: <b>{stars if stars is not None else '—'}</b>\n"
        f"💎 موجودی Gram (TON): <b>{grams if grams is not None else '—'}</b>\n"
        f"حداقل قیمت مجاز خرید: <b>{MIN_NFT_STARS}</b> استارز\n"
        f"سفارش فعال: <b>{len(active_orders)}</b> | متوقف: <b>{paused_count}</b>\n\n"
        "لیست از <b>بازار زنده Resale</b> خوانده می‌شود.\n"
        "می‌توانی با استارز یا Gram سفارش ثبت کنی."
    )

    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="📋 لیست زنده مارکت", callback_data="nft:list"))
    builder.row(InlineKeyboardButton(text="📦 سفارش‌ها", callback_data="nft:orders"))
    builder.row(InlineKeyboardButton(text="🔄 تازه‌سازی موجودی", callback_data="nft:refresh"))
    builder.row(InlineKeyboardButton(text="🔙 بازگشت", callback_data="panel:features"))
    await edit_callback_message(callback, text, reply_markup=builder.as_markup())
    await callback.answer()


async def handle_nft(callback: CallbackQuery, state=None):
    data = callback.data or ""
    tg_id = callback.from_user.id
    user_id = await db.resolve_owner_id(tg_id)
    draft_key = tg_id

    if not await _require_access(user_id):
        text = (
            "<b>🎁 خرید NFT</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "برای فعال کردن این بخش درخواست بده.\n"
            "از دکمه زیر به ادمین پیام بده."
        )
        await edit_callback_message(callback, text, reply_markup=await _access_denied_kb())
        await callback.answer()
        return

    session = await db.get_user_session(user_id)
    if not session:
        await callback.answer("اکانت متصل نیست", show_alert=True)
        return

    if data in ("panel:nft", "nft:main", "nft:refresh"):
        await show_nft_panel(callback)
        return

    if data == "nft:list":
        try:
            await callback.answer()
        except Exception:
            pass
        loading = (
            "<b>📋 بازار زنده NFT تلگرام</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "⏳ در حال خواندن بازار زنده (موازی)…\n"
            "چند ثانیه صبر کن."
        )
        kb = InlineKeyboardBuilder()
        kb.row(InlineKeyboardButton(text="🔙 انصراف", callback_data="nft:main"))
        await edit_callback_message(callback, loading, reply_markup=kb.as_markup())

        error_msg = None
        gifts = []
        try:
            gifts = await asyncio.wait_for(_list_live_market(session["id"]), timeout=40.0)
        except asyncio.TimeoutError:
            error_msg = "⏱ زمان انتظار تمام شد. دوباره تلاش کن."
            logger.error("nft:list timeout")
        except Exception as e:
            error_msg = f"خطا: <code>{e}</code>"
            logger.error(f"nft:list error: {e}")

        body = (
            "<b>📋 بازار زنده NFT تلگرام</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "قیمت = <b>ارزان‌ترین لیستینگ فعلی</b>\n\n"
        )
        builder = InlineKeyboardBuilder()
        if error_msg:
            body += error_msg + "\n\nپنل باز است."
            builder.row(InlineKeyboardButton(text="🔄 تلاش دوباره", callback_data="nft:list"))
            builder.row(InlineKeyboardButton(text="✍️ سفارش دستی", callback_data="nft:manual"))
        elif not gifts:
            body += (
                "هیچ لیستینگ فعالی پیدا نشد.\n"
                "فعالیت بسته نمی‌شود — دوباره تلاش کن یا سفارش دستی بساز."
            )
            builder.row(InlineKeyboardButton(text="🔄 تلاش دوباره", callback_data="nft:list"))
            builder.row(InlineKeyboardButton(text="✍️ سفارش دستی", callback_data="nft:manual"))
        else:
            _nft_draft[draft_key] = _stamp({"gifts": gifts})
            body += f"تعداد: <b>{len(gifts)}</b>\n\n"
            for i, g in enumerate(gifts[:20]):
                parts = [g["name"][:20]]
                if g.get("stars"):
                    parts.append(f"{g['stars']}⭐")
                if g.get("ton"):
                    parts.append(f"{g['ton']}💎")
                label = " · ".join(parts)
                if g.get("listings"):
                    label += f" ({g['listings']})"
                builder.row(InlineKeyboardButton(text=label, callback_data=f"nft:pick:{i}"))
        builder.row(InlineKeyboardButton(text="🔙 بازگشت", callback_data="nft:main"))
        ok = await edit_callback_message(callback, body, reply_markup=builder.as_markup())
        if not ok:
            try:
                await callback.bot.send_message(
                    callback.from_user.id, body, reply_markup=builder.as_markup()
                )
            except Exception as e:
                logger.error(f"nft:list fallback: {e}")
        return

    if data.startswith("nft:pick:"):
        idx = int(data.split(":")[-1])
        draft = _nft_draft.get(draft_key) or {}
        gifts = draft.get("gifts") or []
        if idx >= len(gifts):
            await callback.answer("منقضی شد؛ دوباره لیست بگیر", show_alert=True)
            return
        g = gifts[idx]
        try:
            await callback.answer("بررسی ارزان‌ترین…")
        except Exception:
            pass
        cheapest = await _find_cheapest_listing(
            session["id"], gift_id=int(g.get("gift_id") or g["id"])
        )
        _nft_draft[draft_key] = _stamp({
            "gift_name": g["name"],
            "gift_id": str(g.get("gift_id") or g["id"]),
            "step": "max_stars",
            "gifts": gifts,
            "stars": g.get("stars") or 0,
            "ton": g.get("ton") or 0,
        })
        lines = [
            f"<b>✅ انتخاب شما:</b> {g['name']}",
            "━━━━━━━━━━━━━━━━━━━━",
        ]
        if cheapest:
            lines.append("<b>ارزان‌ترین الان (زنده):</b>")
            lines.append(f"• نام: <b>{cheapest['name']}</b>")
            lines.append(f"• قیمت: <b>{cheapest['stars']}</b> ⭐")
            if cheapest.get("link"):
                lines.append(f"• لینک: {cheapest['link']}")
            if cheapest["stars"] < MIN_NFT_STARS:
                lines.append(f"⚠️ زیر کف {MIN_NFT_STARS} — خرید نمی‌شود.")
        else:
            lines.append(f"قیمت کف از لیست: <b>{g['stars']}</b> ⭐")
            if g.get("link"):
                lines.append(f"لینک: {g['link']}")
        lines.append(f"کف سیستم: <b>{MIN_NFT_STARS}</b> ⭐")
        lines.append("سقف قیمت را عدد بفرست (مثلاً 200).")
        lines.append("موجودی استارز باید ≥ سقف باشد.")
        builder = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(text="🔄 بررسی دوباره", callback_data=f"nft:recheck:{idx}"))
        builder.row(InlineKeyboardButton(text="❌ انصراف", callback_data="nft:main"))
        await edit_callback_message(callback, "\n".join(lines), reply_markup=builder.as_markup())
        return

    if data.startswith("nft:recheck:"):
        idx = int(data.split(":")[-1])
        draft = _nft_draft.get(draft_key) or {}
        gifts = draft.get("gifts") or []
        gift_id = draft.get("gift_id")
        if not gift_id and idx < len(gifts):
            gift_id = gifts[idx].get("gift_id") or gifts[idx].get("id")
        if not gift_id:
            await callback.answer("منقضی شد", show_alert=True)
            return
        cheapest = await _find_cheapest_listing(session["id"], gift_id=int(gift_id))
        if not cheapest:
            await callback.answer("چیزی پیدا نشد", show_alert=True)
            return
        msg = f"{cheapest['name']}\n{cheapest['stars']}⭐"
        if cheapest.get("link"):
            msg += f"\n{cheapest['link']}"
        await callback.answer(msg[:200], show_alert=True)
        return

    if data == "nft:manual":
        _nft_draft[draft_key] = _stamp({"step": "manual_name"})
        await edit_callback_message(
            callback,
            "نام NFT را در چت بفرست:\n(لغو: /cancel)",
            reply_markup=InlineKeyboardBuilder().row(
                InlineKeyboardButton(text="❌ انصراف", callback_data="nft:main")
            ).as_markup(),
        )
        await callback.answer()
        return

    if data == "nft:orders":
        all_orders = await db.get_nft_orders(session["id"], active_only=False)
        text = "<b>📦 سفارش‌های NFT</b>\n━━━━━━━━━━━━━━━━━━━━\n"
        builder = InlineKeyboardBuilder()
        if not all_orders:
            text += "سفارشی نیست."
        else:
            for o in all_orders[:15]:
                st = "🟢 فعال" if o.get("is_active") else "⏸ متوقف"
                text += (
                    f"• #{o['id']} <b>{o['gift_name']}</b> [{st}]\n"
                    f"  سقف: {o['max_stars']}⭐ | گیرنده: <code>{o['recipient_id']}</code>\n"
                    f"  خریده‌شده: {o['bought_count']}/{o['quantity']}\n"
                )
                if o.get("is_active"):
                    builder.row(
                        InlineKeyboardButton(text=f"⏸ توقف #{o['id']}", callback_data=f"nft:stop:{o['id']}")
                    )
                else:
                    builder.row(
                        InlineKeyboardButton(text=f"▶️ ادامه #{o['id']}", callback_data=f"nft:resume:{o['id']}")
                    )
        builder.row(InlineKeyboardButton(text="🔙 بازگشت", callback_data="nft:main"))
        await edit_callback_message(callback, text, reply_markup=builder.as_markup())
        await callback.answer()
        return

    if data.startswith("nft:stop:"):
        oid = int(data.split(":")[-1])
        await db.update_nft_order(oid, is_active=0)
        await callback.answer("متوقف شد — قابل ادامه است")
        callback.data = "nft:orders"
        await handle_nft(callback)
        return

    if data.startswith("nft:resume:"):
        oid = int(data.split(":")[-1])
        await db.update_nft_order(oid, is_active=1)
        await callback.answer("دوباره فعال شد")
        callback.data = "nft:orders"
        await handle_nft(callback)
        return

    await callback.answer()


async def handle_nft_text(message: Message) -> bool:
    tg_id = message.from_user.id if message.from_user else 0
    user_id = await db.resolve_owner_id(tg_id)
    draft = _nft_draft.get(tg_id) or _nft_draft.get(user_id)
    if not draft:
        return False

    raw = (message.text or "").strip()
    if raw.lower() in ("/cancel", "cancel", "لغو", "/لغو"):
        _nft_draft.pop(tg_id, None)
        _nft_draft.pop(user_id, None)
        await message.answer("لغو شد.")
        return True

    if not await _require_access(user_id):
        _nft_draft.pop(tg_id, None)
        return False

    session = await db.get_user_session(user_id)
    if not session:
        await message.answer("اکانت متصل نیست")
        _nft_draft.pop(tg_id, None)
        return True

    text = raw
    step = draft.get("step")

    if step == "manual_name":
        draft["gift_name"] = text[:64]
        draft["gift_id"] = text[:64]
        draft["step"] = "max_stars"
        draft["_ts"] = _time.time(); _nft_draft[tg_id] = draft
        await message.answer(f"سقف استارز را بفرست (حداقل {MIN_NFT_STARS}):\n/cancel برای لغو")
        return True

    if step == "max_stars":
        try:
            val = int(text)
        except ValueError:
            await message.answer("یک عدد معتبر بفرست. /cancel برای لغو")
            return True
        if val < MIN_NFT_STARS:
            await message.answer(f"سقف نمی‌تواند کمتر از {MIN_NFT_STARS} باشد.")
            return True
        # Require wallet balance >= max_stars
        bal = await _get_stars_balance(session["id"])
        if bal is not None and bal < val:
            await message.answer(
                f"❌ موجودی استارز اکانت سلف کافی نیست.\n"
                f"موجودی: <b>{bal}</b> ⭐\n"
                f"سقف درخواستی: <b>{val}</b> ⭐\n"
                "سقف کمتر بفرست یا استارز شارژ کن. /cancel برای لغو"
            )
            return True
        if bal is None:
            await message.answer(
                "⚠️ موجودی استارز خوانده نشد؛ اگر مطمئنی سقف را دوباره بفرست یا /cancel کن."
            )
            # still allow? User asked to reject if not enough. If unknown, reject for safety.
            await message.answer("برای احتیاط سفارش ثبت نشد تا موجودی مشخص شود.")
            return True
        draft["max_stars"] = val
        draft["step"] = "recipient"
        draft["_ts"] = _time.time(); _nft_draft[tg_id] = draft
        await message.answer("آیدی عددی گیرنده را بفرست:\n/cancel برای لغو")
        return True

    if step == "recipient":
        try:
            rid = int(text.replace("@", "").strip())
        except ValueError:
            await message.answer("آیدی عددی معتبر بفرست. /cancel برای لغو")
            return True
        draft["recipient_id"] = rid
        draft["step"] = "quantity"
        draft["_ts"] = _time.time(); _nft_draft[tg_id] = draft
        await message.answer("چند تا بخرد؟ (عدد):\n/cancel برای لغو")
        return True

    if step == "quantity":
        try:
            qty = int(text)
        except ValueError:
            await message.answer("عدد معتبر بفرست. /cancel برای لغو")
            return True
        if qty < 1 or qty > 50:
            await message.answer("تعداد باید بین ۱ تا ۵۰ باشد.")
            return True
        # Re-check balance
        bal = await _get_stars_balance(session["id"])
        need = int(draft["max_stars"])
        if bal is not None and bal < need:
            await message.answer(
                f"❌ موجودی کافی نیست ({bal} < {need}). سفارش ثبت نشد."
            )
            _nft_draft.pop(tg_id, None)
            return True
        oid = await db.add_nft_order(
            session_id=session["id"],
            owner_id=user_id,
            gift_name=draft["gift_name"],
            gift_id=str(draft.get("gift_id") or draft["gift_name"]),
            max_stars=int(draft["max_stars"]),
            recipient_id=int(draft["recipient_id"]),
            quantity=qty,
        )
        _nft_draft.pop(tg_id, None)
        await message.answer(
            f"✅ سفارش #{oid} ثبت شد.\n"
            f"NFT: <b>{draft['gift_name']}</b>\n"
            f"سقف: {draft['max_stars']}⭐ (کف {MIN_NFT_STARS})\n"
            f"گیرنده: <code>{draft['recipient_id']}</code>\n"
            f"تعداد: {qty}"
        )
        return True

    return False
