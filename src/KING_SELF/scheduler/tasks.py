"""
TREXY SELF - Scheduler for multi-user tasks
"""

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.jobstores.memory import MemoryJobStore
from loguru import logger
from database.db import db
from core.client import clients
from modules.profile.fonts import apply_font
from datetime import datetime, timezone
import re
import random
import unicodedata
from datetime import timedelta

scheduler = AsyncIOScheduler(
    jobstores={"default": MemoryJobStore()},
    timezone="Asia/Tehran",
)


def _parse_last_run(value) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def _is_digit_like(ch: str) -> bool:
    """True for ASCII digits and common Unicode styled digits used in fonts."""
    if not ch:
        return False
    if ch.isdigit():
        return True
    # keycap digit sequences handled separately
    cat = unicodedata.category(ch)
    if cat == "Nd":  # Number, decimal digit
        return True
    # Enclosed / circled / fancy forms often used for clocks
    code = ord(ch)
    # Common ranges for decorative digits
    ranges = [
        (0x2460, 0x2473),  # ①-⑳
        (0x24EA, 0x24FF),  # ⓪ etc
        (0x2776, 0x2793),  # ❶-❿
        (0xFF10, 0xFF19),  # fullwidth ０-９
        (0x1D7CE, 0x1D7FF),  # mathematical digits
        (0x2080, 0x2089),  # subscript
        (0x2070, 0x2079),  # superscript
        (0x24F5, 0x24FE),
    ]
    for a, b in ranges:
        if a <= code <= b:
            return True
    # Private-use / other symbols often appear in custom fonts — treat lone symbols after space carefully
    return False


def _is_colon_like(ch: str) -> bool:
    return ch in (":", "：", "﹕", "꞉", "∶", "ꓽ")


def strip_clock_from_name(name: str) -> str:
    """
    Aggressively remove any trailing clock/time tokens from a profile name.
    Handles normal and Unicode-styled times (multiple stacked times too).
    """
    if not name:
        return ""

    s = name.strip()
    # Normalize weird spaces
    s = re.sub(r"[\u200e\u200f\u202a-\u202e]", "", s)

    # Repeat until stable (handles stacked times: "Ali 10:00 10:01 10:02")
    for _ in range(8):
        if not s:
            return ""

        # 1) Regex for common ASCII / simple times at end
        new = re.sub(
            r"[\s\-_|]*"
            r"(?:"
            r"\d{1,2}\s*[:：﹕]\s*\d{2}"
            r"|(?:[0-9]⃣){1,2}\s*[:：﹕]?\s*(?:[0-9]⃣){1,2}"
            r")\s*$",
            "",
            s,
        ).rstrip(" -_|")

        # 2) Token-based: walk from the end over digit-like / colon-like cluster
        if new == s:
            chars = list(s)
            i = len(chars) - 1
            # trailing spaces
            while i >= 0 and chars[i].isspace():
                i -= 1
            end = i
            # consume digit-like and colon-like and keycap combiner
            saw_digit = False
            saw_colon = False
            while i >= 0:
                ch = chars[i]
                if ch in ("⃣", "\u20e3"):  # keycap combining
                    i -= 1
                    continue
                if _is_digit_like(ch):
                    saw_digit = True
                    i -= 1
                    continue
                if _is_colon_like(ch):
                    saw_colon = True
                    i -= 1
                    continue
                break
            # optional space before the time token
            j = i
            while j >= 0 and chars[j].isspace():
                j -= 1

            if saw_digit and (saw_colon or saw_digit):
                # Only strip if it looks like a time suffix (has colon, or pure 3-4 digits)
                cluster = "".join(chars[j + 1 : end + 1])
                digit_count = sum(1 for c in cluster if _is_digit_like(c) or c.isdigit())
                if saw_colon or digit_count >= 3:
                    new = "".join(chars[: j + 1]).rstrip(" -_|")

        if new == s:
            break
        s = new

    return s.strip()


async def run_game_tasks():
    """Send game messages after each configured interval plus a persisted random 1-30s delay."""
    tasks = await db.get_active_game_tasks()
    now = datetime.now(timezone.utc)

    for task in tasks:
        try:
            session_id = task["session_id"]
            client = clients.get_client(session_id)
            if not client:
                continue

            st = await db.get_session_settings(session_id)
            if not st.get("self_enabled"):
                continue

            interval = int(task.get("interval_seconds") or 300)
            last_run = _parse_last_run(task.get("last_run"))
            game_type = task["game_type"]

            # Master switch: keep chats but skip activity when off
            if not await db.get_game_switch(session_id, game_type):
                continue

            # Catcher is event-driven; never send timed messages for it
            if game_type == "catcher":
                continue

            # Chico پروفیت has its own on/off (in addition to master switch)
            if game_type == "chico" and not int(st.get("chico_profit_enabled") if st.get("chico_profit_enabled") is not None else 1):
                continue

            # Keep the existing timing behavior of the piu_piu game unchanged.
            if game_type == "piu_piu":
                if last_run is not None and (now - last_run).total_seconds() < interval - 5:
                    continue
                from modules.userbot_handlers import GAME_MESSAGES
                text = st.get("piu_text") or GAME_MESSAGES.get(game_type, "پیو پیو")
                await client.send_message(task["chat_id"], text)
                await db.update_game_task_last_run(task["id"])
                logger.debug(f"Sent {text} to {task['chat_id']} (session {session_id})")
                continue

            next_run = _parse_last_run(task.get("next_run_at"))
            # Existing DB rows get one persisted due time, so random jitter is not recalculated
            # on every scheduler tick and messages never fire before the base interval.
            if last_run is not None and next_run is None:
                next_run = last_run + timedelta(seconds=interval + random.randint(1, 30))
                await db.set_game_task_next_run(task["id"], next_run.isoformat())

            if next_run is not None and now < next_run:
                continue

            from modules.userbot_handlers import GAME_MESSAGES
            text = GAME_MESSAGES.get(game_type, "غرش")
            if game_type == "trex":
                text = st.get("roar_text") or text
            elif game_type == "piu_piu":
                text = st.get("piu_text") or text
            elif game_type == "meowie":
                text = st.get("meow_text") or text

            await client.send_message(task["chat_id"], text)
            sent_at = datetime.now(timezone.utc)
            jitter = random.randint(1, 30)
            next_run_at = sent_at + timedelta(seconds=interval + jitter)
            await db.update_game_task_schedule(task["id"], sent_at.isoformat(), next_run_at.isoformat())
            logger.debug(
                f"Sent {text} to {task['chat_id']} (session {session_id}); "
                f"next send in {interval + jitter}s"
            )
        except Exception as e:
            logger.error(f"Game task error {task.get('id')}: {e}")


async def _resolve_clean_base(session_id: int, st: dict, me, target: str) -> str:
    """
    Always return a clean name WITHOUT any clock suffix.
    Self-heals DB if original was saved with time still attached.
    For last_name target: NEVER fall back to first_name (that caused full name in family field).
    """
    if target == "last_name":
        key = "original_last_name"
        current = me.last_name or ""
    else:
        key = "original_first_name"
        current = me.first_name or ""

    stored = (st.get(key) or "").strip()
    if stored:
        cleaned = strip_clock_from_name(stored)
        # If someone previously saved first_name into original_last_name, drop it
        if target == "last_name" and cleaned and me.first_name:
            # If stored original equals first_name, it was wrongly copied — ignore
            if cleaned == strip_clock_from_name(me.first_name or "") or cleaned == (me.first_name or "").strip():
                cleaned = strip_clock_from_name(me.last_name or "")
                await db.update_session_settings(session_id, original_last_name=cleaned)
                return cleaned
        if cleaned != stored:
            await db.update_session_settings(session_id, **{key: cleaned})
            logger.info(f"Healed polluted {key} for session {session_id}: {stored!r} → {cleaned!r}")
        if cleaned:
            return cleaned

    # Derive only from the correct field
    cleaned = strip_clock_from_name(current)
    await db.update_session_settings(session_id, **{key: cleaned})
    return cleaned


async def run_clock_tasks():
    """Keep the clock in exactly one selected profile field and restore the other."""
    sessions = await db.get_all_active_sessions()
    for sess in sessions:
        try:
            session_id = sess["id"]
            st = await db.get_session_settings(session_id)
            if not st.get("clock_enabled") or not st.get("self_enabled"):
                continue

            client = clients.get_client(session_id)
            if not client:
                continue

            me = await client.get_me()
            target = st.get("clock_target") or "first_name"
            font_id = int(st.get("clock_font") or 0)

            # Resolve both originals independently. This also repairs profiles that
            # received the old bug's duplicate time suffix in both fields.
            first_base = await _resolve_clean_base(session_id, st, me, "first_name")
            last_base = await _resolve_clean_base(session_id, st, me, "last_name")
            now_text = apply_font(datetime.now().strftime("%H:%M"), font_id)

            first_value = first_base[:64]
            last_value = last_base[:64]
            about_base = strip_clock_from_name((st.get("original_about") or getattr(me, "about", None) or "").strip())
            about_value = about_base[:70]

            if target == "last_name":
                last_value = f"{last_base} {now_text}".strip()[:64] if last_base else now_text[:64]
            elif target == "about":
                about_value = (f"{about_base} {now_text}".strip() if about_base else now_text)[:70]
            else:
                first_value = f"{first_base} {now_text}".strip()[:64] if first_base else now_text[:64]

            current_first = me.first_name or ""
            current_last = me.last_name or ""
            current_about = getattr(me, "about", None) or ""
            from telethon.tl.functions.account import UpdateProfileRequest
            if target == "about":
                if current_about != about_value:
                    await client(UpdateProfileRequest(about=about_value))
                    # persist clean base
                    if about_base != (st.get("original_about") or ""):
                        await db.update_session_settings(session_id, original_about=about_base)
                    logger.debug(f"Clock about session {session_id}: {current_about!r} → {about_value!r}")
            elif current_first != first_value or current_last != last_value:
                await client(UpdateProfileRequest(first_name=first_value, last_name=last_value))
                logger.debug(
                    f"Clock profile session {session_id}: "
                    f"first {current_first!r} → {first_value!r}; "
                    f"last {current_last!r} → {last_value!r}"
                )

        except Exception as e:
            logger.error(f"Clock error session {sess['id']}: {e}")




async def run_nft_orders():
    """Poll collectible gift market (live resale) and attempt buys for active orders."""
    from panels.nft_panel import MIN_NFT_STARS, _find_cheapest_listing, _extract_stars_price
    orders = await db.get_active_nft_orders()
    if not orders:
        return
    for order in orders:
        try:
            if int(order["bought_count"] or 0) >= int(order["quantity"] or 1):
                await db.update_nft_order(order["id"], is_active=0)
                continue
            session_id = order["session_id"]
            st = await db.get_session_settings(session_id)
            if not st.get("self_enabled"):
                continue
            client = clients.get_client(session_id)
            if not client:
                continue
            max_stars = int(order["max_stars"])
            if max_stars < MIN_NFT_STARS:
                continue

            gift_id = None
            try:
                gift_id = int(order.get("gift_id") or 0) or None
            except Exception:
                gift_id = None

            cheapest = await _find_cheapest_listing(
                session_id,
                gift_id=gift_id,
                gift_name=order.get("gift_name"),
            )
            await db.update_nft_order(order["id"], last_check=datetime.now(timezone.utc).isoformat())
            if not cheapest:
                continue
            price = int(cheapest["stars"])
            if price < MIN_NFT_STARS or price > max_stars:
                continue

            logger.info(
                f"NFT live match order={order['id']} gift={order['gift_name']} "
                f"price={price} recipient={order['recipient_id']} link={cheapest.get('link')}"
            )
            # Actual purchase requires inputInvoiceStarGiftResale + GetPaymentForm + SendStarsForm
            # which is layer-dependent; log match so operator can confirm monitoring works.
            logger.success(
                f"NFT price OK order={order['id']} {price}⭐ ≤ {max_stars} "
                f"(buy API depends on Telethon layer / slug={cheapest.get('slug')})"
            )
        except Exception as e:
            logger.error(f"NFT order loop error: {e}")




async def run_dog_food():
    """Send 🥩 every 35-45 minutes (random) in groups where piu_piu is active."""
    import json
    sessions = await db.get_all_active_sessions()
    for sess in sessions:
        try:
            session_id = sess["id"]
            st = await db.get_session_settings(session_id)
            if not st.get("self_enabled"):
                continue
            if not int(st.get("dog_food_enabled") or 0):
                continue
            if not await db.get_game_switch(session_id, "piu_piu"):
                continue
            client = clients.get_client(session_id)
            if not client:
                continue
            tasks = await db.get_active_game_tasks(session_id)
            piu_chats = [x for x in tasks if x["game_type"] == "piu_piu" and x.get("is_active")]
            if not piu_chats:
                continue
            try:
                lasts = json.loads(st.get("dog_food_last") or "{}")
            except Exception:
                lasts = {}
            now = datetime.now(timezone.utc)
            changed = False
            for task in piu_chats:
                chat_id = str(task["chat_id"])
                last_s = lasts.get(chat_id)
                last_dt = None
                if last_s:
                    try:
                        last_dt = datetime.fromisoformat(last_s)
                        if last_dt.tzinfo is None:
                            last_dt = last_dt.replace(tzinfo=timezone.utc)
                    except Exception:
                        last_dt = None
                # interval random 35-45 min; if never sent, send after first window
                need_sec = random.randint(35 * 60, 45 * 60)
                if last_dt is not None and (now - last_dt).total_seconds() < need_sec:
                    continue
                try:
                    await client.send_message(int(task["chat_id"]), "🥩")
                    lasts[chat_id] = now.isoformat()
                    changed = True
                    logger.info(f"Dog food 🥩 sent chat={chat_id} session={session_id}")
                except Exception as e:
                    logger.warning(f"Dog food send failed chat={chat_id}: {e}")
            if changed:
                await db.update_session_settings(session_id, dog_food_last=json.dumps(lasts))
        except Exception as e:
            logger.error(f"Dog food loop error session={sess.get('id')}: {e}")




async def run_diamond_charge():
    """Every hour of self being ON costs 2 diamonds; auto-off at 0."""
    sessions = await db.get_all_active_sessions()
    now = datetime.now(timezone.utc)
    for sess in sessions:
        try:
            session_id = sess["id"]
            owner_id = sess.get("owner_id")
            if not owner_id:
                continue
            st = await db.get_session_settings(session_id)
            if not int(st.get("self_enabled") or 0):
                continue
            # Active time-based subscription → no diamond consumption
            if await db.is_subscription_active(owner_id):
                continue
            last_s = st.get("last_diamond_charge") or ""
            last_dt = None
            if last_s:
                try:
                    last_dt = datetime.fromisoformat(last_s)
                    if last_dt.tzinfo is None:
                        last_dt = last_dt.replace(tzinfo=timezone.utc)
                except Exception:
                    last_dt = None
            if last_dt and (now - last_dt).total_seconds() < 3600 - 30:
                continue
            bal = await db.get_diamonds(owner_id)
            if bal < 2:
                await db.update_session_settings(session_id, self_enabled=0)
                logger.info(f"Self auto-off session={session_id} no diamonds")
                try:
                    await clients.bot.send_message(owner_id, '⚠️ الماس تمام شد؛ سلف به\u200cصورت خودکار خاموش شد.\nاز پنل اشتراک الماس بخرید یا دعوت کنید.')
                except Exception:
                    pass
                continue
            new_bal = await db.add_diamonds(owner_id, -2)
            await db.update_session_settings(
                session_id, last_diamond_charge=now.isoformat()
            )
            logger.info(f"Diamond -2 session={session_id} bal={new_bal}")
        except Exception as e:
            logger.error(f"diamond charge error: {e}")




async def run_chico_love():
    """Periodic affection in chico groups when love is on and spouse mode is off."""
    import json
    import random
    sessions = await db.get_all_active_sessions()
    now = datetime.now(timezone.utc)
    for sess in sessions:
        try:
            session_id = sess["id"]
            st = await db.get_session_settings(session_id)
            if not st.get("self_enabled"):
                continue
            if not int(st.get("chico_love_enabled") or 0):
                continue
            if int(st.get("chico_spouse_enabled") or 0) and int(st.get("chico_spouse_id") or 0):
                continue
            if not await db.get_game_switch(session_id, "chico"):
                continue
            client = clients.get_client(session_id)
            if not client:
                continue
            tasks = await db.get_active_game_tasks(session_id)
            chico_tasks = [x for x in tasks if x["game_type"] == "chico" and x.get("is_active")]
            if not chico_tasks:
                continue
            love_text = st.get("chico_love_text") or "بوس"
            try:
                lasts = json.loads(st.get("chico_love_last") or "{}")
            except Exception:
                lasts = {}
            changed = False
            for task in chico_tasks:
                interval = max(300, int(task.get("interval_seconds") or 300))
                chat_id = str(task["chat_id"])
                last_s = lasts.get(chat_id)
                last_dt = None
                if last_s:
                    try:
                        last_dt = datetime.fromisoformat(last_s)
                        if last_dt.tzinfo is None:
                            last_dt = last_dt.replace(tzinfo=timezone.utc)
                    except Exception:
                        last_dt = None
                if last_dt and (now - last_dt).total_seconds() < interval - 5:
                    continue
                target_msg = None
                try:
                    async for m in client.iter_messages(int(task["chat_id"]), limit=25):
                        if m.out:
                            continue
                        sender = await m.get_sender()
                        if not sender or getattr(sender, "bot", False):
                            continue
                        target_msg = m
                        break
                except Exception as e:
                    logger.debug(f"chico love scan fail chat={chat_id}: {e}")
                    continue
                if not target_msg:
                    continue
                text = love_text
                if text == "رندوم":
                    text = random.choice(["بوس", "ماچ", "بغل", "های", "سلام"])
                try:
                    await client.send_message(int(task["chat_id"]), text, reply_to=target_msg.id)
                    lasts[chat_id] = now.isoformat()
                    changed = True
                    logger.info(f"Chico love sent chat={chat_id} text={text}")
                except Exception as e:
                    logger.warning(f"chico love send fail: {e}")
            if changed:
                await db.update_session_settings(session_id, chico_love_last=json.dumps(lasts))
        except Exception as e:
            logger.error(f"chico love loop: {e}")


# ---------------------------------------------------------------------------
# Meowie interactive helpers (button click automation)
# ---------------------------------------------------------------------------

# Button text fragments for matching (order matters for priority keys)
MEOWIE_FISH_BTN_MAP = {
    "یخچال": ["یخچال", "بنداز تو یخچال"],
    "بده بچه بخوره": ["بچه", "بده بچه"],
    "بده پیشی بخوره": ["پیشی بخوره", "بده پیشی"],
    "فروش": ["فروش ماهی", "فروش"],
}
MEOWIE_PISHI_COLLECT_FRAGS = ["برداشت میو", "برداشت", "میو پوینت"]
MEOWIE_COOK_FRAGS = ["بپوخش", "بپوخه", "بپز", "بپوش", "پخت", "بپزش"]
MEOWIE_RAW_FRAGS = ["خام", "خامه"]  # خامه contains خام; also explicit
MEOWIE_COOKED_FRAGS = ["پخته"]
MEOWIE_FEED_FRAGS = ["بده پیشی بخوره", "پیشی بخوره"]
MEOWIE_CONFIRM_OK = ["✅", "✓", "✔️", "✔", "تایید", "باشه", "آره"]
MEOWIE_ACTION_FRAGS = ["فروش", "بده پیشی", "بده بچه", "بپوخش", "بپز", "بپوش", "یخچال", "پخته"]
MEOWIE_FISH_BTN_MAP_EXTRA = {
    "فروش": ["فروش", "فروش ماهی"],
}
# Fridge menu buttons (the menu that opens right after «یخچال میویی»)
MEOWIE_FRIDGE_BTN_MAP = {
    "بده پیشی بخوره": ["بده پیشی", "پیشی بخوره"],
    "بده بچه بخوره": ["بده بچه", "بچه"],
    "فروش": ["فروش ماهی", "فروش"],
    "بپوخش": ["بپوخش", "بپوخه", "بپز", "بپوش"],
}
MEOWIE_FRIDGE_PRIORITY_DEFAULT = ["بده پیشی بخوره", "بده بچه بخوره", "فروش", "بپوخش"]


def _fridge_priority_from_settings(st: dict) -> list:
    """«اولویت یخچال» — ordered fridge-menu actions (default: بده پیشی بخوره)."""
    import json
    try:
        prio = json.loads(st.get("meowie_fridge_priority") or "[]")
        if isinstance(prio, list) and prio:
            return [str(x) for x in prio]
    except Exception:
        pass
    return list(MEOWIE_FRIDGE_PRIORITY_DEFAULT)


def _btn_text(btn) -> str:
    return (getattr(btn, "text", None) or "").strip()


def _find_button(message, fragments: list[str]):
    """Return (row, col, btn) of first button whose text contains any fragment."""
    buttons = getattr(message, "buttons", None) or []
    for ri, row in enumerate(buttons):
        for ci, btn in enumerate(row):
            t = _btn_text(btn)
            for frag in fragments:
                if frag and frag in t:
                    return ri, ci, btn
    return None


def _find_raw_fish_button(message):
    """Prefer button with خام/خامه; else first non-action button that is not پخته."""
    found = _find_button(message, MEOWIE_RAW_FRAGS)
    if found:
        return found
    for ri, row in enumerate(getattr(message, "buttons", None) or []):
        for ci, btn in enumerate(row):
            t = _btn_text(btn)
            if not t:
                continue
            if any(a in t for a in MEOWIE_ACTION_FRAGS):
                continue
            if any(c in t for c in MEOWIE_COOKED_FRAGS):
                continue
            # likely an uncooked fish entry
            return ri, ci, btn
    return None


def _find_cooked_or_any_fish_button(message, prefer_cooked: bool = True):
    """Find a fish item button. Prefer cooked if prefer_cooked."""
    buttons = getattr(message, "buttons", None) or []
    candidates = []
    for ri, row in enumerate(buttons):
        for ci, btn in enumerate(row):
            t = _btn_text(btn)
            if not t:
                continue
            if any(a in t for a in MEOWIE_ACTION_FRAGS if a not in MEOWIE_COOKED_FRAGS):
                continue
            is_cooked = any(c in t for c in MEOWIE_COOKED_FRAGS)
            candidates.append((ri, ci, btn, is_cooked))
    if not candidates:
        return None
    if prefer_cooked:
        for c in candidates:
            if c[3]:
                return c[0], c[1], c[2]
    return candidates[0][0], candidates[0][1], candidates[0][2]


def _pick_fridge_fish(message):
    """Pick a fish from the fridge fish list.
    Returns (row, col, btn, is_cooked); prefers «پخته شده», else a «خام» fish.
    """
    buttons = getattr(message, "buttons", None) or []
    cooked = None
    raw = None
    for ri, row in enumerate(buttons):
        for ci, btn in enumerate(row):
            t = _btn_text(btn)
            if not t:
                continue
            if any(a in t for a in MEOWIE_ACTION_FRAGS if a not in MEOWIE_COOKED_FRAGS):
                continue
            if any(c in t for c in MEOWIE_COOKED_FRAGS):
                if cooked is None:
                    cooked = (ri, ci, btn, True)
            elif any(r in t for r in MEOWIE_RAW_FRAGS):
                if raw is None:
                    raw = (ri, ci, btn, False)
            elif raw is None:
                raw = (ri, ci, btn, False)
    return cooked or raw


async def _click_button(message, fragments: list[str]) -> bool:
    found = _find_button(message, fragments)
    if not found:
        return False
    ri, ci, btn = found
    try:
        await message.click(ri, ci)
        return True
    except Exception as e:
        logger.warning(f"meowie click fail r={ri} c={ci}: {e}")
    try:
        # Telethon MessageButton.click() fallback
        await btn.click()
        return True
    except Exception as e2:
        logger.warning(f"meowie btn.click fail: {e2}")
    try:
        # fallback by text
        await message.click(text=_btn_text(btn))
        return True
    except Exception as e3:
        logger.warning(f"meowie click text fail: {e3}")
        return False


async def _wait_bot_menu(client, chat_id: int, after_id: int, timeout: float = 12.0, min_buttons: int = 1):
    """Poll for a newer bot message with inline buttons after `after_id`."""
    import asyncio
    deadline = datetime.now(timezone.utc).timestamp() + timeout
    while datetime.now(timezone.utc).timestamp() < deadline:
        try:
            async for m in client.iter_messages(chat_id, limit=8):
                if m.id <= after_id:
                    break
                if m.out:
                    continue
                if not getattr(m, "buttons", None):
                    continue
                # prefer bot messages
                sender = await m.get_sender()
                if sender and getattr(sender, "bot", False):
                    if sum(len(r) for r in m.buttons) >= min_buttons:
                        return m
                # fallback: any message with enough buttons (some games edit own msg)
                if sum(len(r) for r in m.buttons) >= min_buttons:
                    return m
        except Exception as e:
            logger.debug(f"meowie wait menu: {e}")
        await asyncio.sleep(1.2)
    return None


async def _wait_menu_update(
    client,
    chat_id: int,
    original_msg,
    timeout: float = 8.0,
    min_buttons: int = 1,
    require_frags: list | None = None,
):
    """Wait for a *new* bot message with buttons, OR the original message to be edited
    (same id, different button texts). Handles bots that edit the menu in place.
    """
    import asyncio
    after_id = original_msg.id
    orig_texts = set()
    for row in (getattr(original_msg, "buttons", None) or []):
        for btn in row:
            orig_texts.add(_btn_text(btn))
    deadline = datetime.now(timezone.utc).timestamp() + timeout
    while datetime.now(timezone.utc).timestamp() < deadline:
        try:
            # 1) newer messages
            async for m in client.iter_messages(chat_id, limit=8):
                if m.id <= after_id:
                    break
                if m.out:
                    continue
                if not getattr(m, "buttons", None):
                    continue
                if sum(len(r) for r in m.buttons) < min_buttons:
                    continue
                new_texts = {_btn_text(b) for row in m.buttons for b in row}
                if require_frags:
                    if not any(frag in t for t in new_texts for frag in require_frags if frag):
                        continue
                return m
            # 2) same message edited
            try:
                refreshed = await client.get_messages(chat_id, ids=after_id)
                if refreshed and getattr(refreshed, "buttons", None):
                    if sum(len(r) for r in refreshed.buttons) >= min_buttons:
                        new_texts = {_btn_text(b) for row in refreshed.buttons for b in row}
                        if new_texts != orig_texts:
                            if require_frags is None or any(
                                frag in t for t in new_texts for frag in require_frags if frag
                            ):
                                return refreshed
            except Exception:
                pass
        except Exception as e:
            logger.debug(f"meowie wait update: {e}")
        await asyncio.sleep(1.0)
    return None


async def _send_and_get_menu(
    client,
    chat_id: int,
    text: str,
    wait: float = 10.0,
    min_buttons: int = 1,
    initial_delay: float = 1.0,
):
    """Send command, wait, then poll for buttons.
    initial_delay: 7s only for یخچال; ~1s for پیشی/ماهی.
    """
    import asyncio
    sent = await client.send_message(chat_id, text)
    await asyncio.sleep(max(0.5, float(initial_delay)))
    menu = await _wait_bot_menu(
        client, chat_id, sent.id, timeout=max(8.0, wait), min_buttons=min_buttons
    )
    return sent, menu


async def _meowie_do_pishi(client, chat_id: int) -> bool:
    """Send پیشی and click collect button. Retry once after 10s on failure."""
    import asyncio
    for attempt in range(2):
        try:
            sent, menu = await _send_and_get_menu(
                client, chat_id, "پیشی", wait=10.0, min_buttons=1, initial_delay=1.0
            )
            if not menu:
                logger.info(f"meowie pishi: no menu chat={chat_id} attempt={attempt}")
                if attempt == 0:
                    await asyncio.sleep(10)
                    continue
                return False
            ok = await _click_button(menu, MEOWIE_PISHI_COLLECT_FRAGS)
            if ok:
                logger.info(f"meowie pishi collected chat={chat_id}")
                return True
            # try first green-ish / first button as fallback (top green)
            try:
                if menu.buttons and menu.buttons[0]:
                    await menu.click(0, 0)
                    logger.info(f"meowie pishi clicked first btn chat={chat_id}")
                    return True
            except Exception:
                pass
            if attempt == 0:
                await asyncio.sleep(10)
                continue
            return False
        except Exception as e:
            logger.warning(f"meowie pishi error chat={chat_id}: {e}")
            if attempt == 0:
                await asyncio.sleep(10)
    return False


async def _meowie_do_fish(client, chat_id: int, priority: list) -> str | None:
    """
    Send ماهی, pick button by priority.
    Returns action key chosen ('یخچال', 'بده پیشی بخوره', ...) or None.
    """
    import asyncio
    try:
        sent, menu = await _send_and_get_menu(
            client, chat_id, "ماهی", wait=12.0, min_buttons=1, initial_delay=1.0
        )
        if not menu:
            logger.info(f"meowie fish: no menu chat={chat_id}")
            return None
        available = []
        for row in (menu.buttons or []):
            for btn in row:
                available.append(_btn_text(btn))

        chosen_key = None
        for key in priority:
            frags = MEOWIE_FISH_BTN_MAP.get(key, [key])
            for frag in frags:
                if any(frag in t for t in available):
                    chosen_key = key
                    break
            if chosen_key:
                break

        if not chosen_key:
            logger.info(f"meowie fish: no priority match chat={chat_id} btns={available}")
            return None

        frags = MEOWIE_FISH_BTN_MAP.get(chosen_key, [chosen_key])
        ok = await _click_button(menu, frags)
        if not ok:
            logger.warning(f"meowie fish: click failed key={chosen_key}")
            return None
        logger.info(f"meowie fish chose {chosen_key} chat={chat_id}")
        await asyncio.sleep(2.0)
        return chosen_key
    except Exception as e:
        logger.warning(f"meowie fish error chat={chat_id}: {e}")
        return None


async def _meowie_fridge_cycle(
    client, chat_id: int, state: dict, priority: list | None = None
) -> dict:
    """
    One step of the meowie fridge cycle.

    Flow:
      1. send «یخچال میویی» → fridge menu (فروش ماهی / بده پیشی بخوره /
         بده بچه بخوره / بپوخش)
      2. press the menu button picked by «اولویت یخچال» (default «بده پیشی بخوره»)
      3. fridge fish list appears:
         - cooked fish (پخته شده) exists → press it (action done)
         - else press a raw fish (خام) → «بپوخش» → confirm ✅ (left tick) → cooking
      4. cooking takes ~10 minutes; the loop runs again when done and then the
         same fridge priority is applied to the cooked fish.
    """
    import asyncio
    now = datetime.now(timezone.utc)
    priority = list(priority or MEOWIE_FRIDGE_PRIORITY_DEFAULT)
    status = state.get("status") or "idle"
    cooking_until = _parse_last_run(state.get("cooking_until"))
    if status == "cooking" and cooking_until and now < cooking_until:
        return state

    def _done(next_minutes: int = 15):
        state["status"] = "idle"
        state["last_check"] = now.isoformat()
        state["next_check"] = (now + timedelta(minutes=next_minutes)).isoformat()
        state.pop("cooking_until", None)
        return state

    try:
        sent, menu = await _send_and_get_menu(
            client, chat_id, "یخچال میویی", wait=10.0, min_buttons=0, initial_delay=7.0
        )
        if not menu:
            logger.info(f"fridge: no menu chat={chat_id}")
            return _done()

        # ---- step 1: press the fridge action from «اولویت یخچال» ----
        target = menu
        available = [_btn_text(b) for row in (menu.buttons or []) for b in row]
        chosen_key = None
        for key in priority:
            frags = MEOWIE_FRIDGE_BTN_MAP.get(key, [key])
            if any(frag in t for t in available for frag in frags if frag):
                chosen_key = key
                break
        if chosen_key:
            frags = MEOWIE_FRIDGE_BTN_MAP.get(chosen_key, [chosen_key])
            if not await _click_button(menu, frags):
                logger.info(f"fridge: action click fail key={chosen_key} chat={chat_id}")
                return _done()
            logger.info(f"fridge: pressed «{chosen_key}» chat={chat_id}")
        else:
            # Fridge-full menu: five emoji-only buttons in one column, top = highest
            # priority. There is no text to match, so press the top button.
            first = None
            for ri, row in enumerate(menu.buttons or []):
                for ci, _btn in enumerate(row):
                    first = (ri, ci)
                    break
                if first:
                    break
            if not first:
                logger.info(f"fridge: empty menu chat={chat_id}")
                return _done()
            try:
                await menu.click(first[0], first[1])
                logger.info(f"fridge: emoji menu, pressed button {first} chat={chat_id}")
            except Exception as e:
                logger.info(f"fridge: emoji menu click fail {first}: {e} chat={chat_id}")
                return _done()
        await asyncio.sleep(2.0)
        nxt = await _wait_menu_update(
            client, chat_id, menu, timeout=10.0, min_buttons=1,
            require_frags=MEOWIE_RAW_FRAGS + MEOWIE_COOKED_FRAGS + MEOWIE_COOK_FRAGS,
        )
        if not nxt:
            nxt = await _wait_bot_menu(client, chat_id, sent.id, timeout=6.0, min_buttons=1)
        if nxt:
            target = nxt

        # ---- step 2: fish list — cooked first, else raw (to cook) ----
        picked = _pick_fridge_fish(target)
        if not picked:
            logger.info(f"fridge: no fish button chat={chat_id}")
            return _done()
        ri, ci, btn, is_cooked = picked
        try:
            await target.click(ri, ci)
        except Exception as e:
            logger.warning(f"fridge: fish click fail r={ri} c={ci}: {e}")
            return _done()
        logger.info(
            f"fridge: clicked {'cooked' if is_cooked else 'raw'} fish "
            f"«{_btn_text(btn)}» chat={chat_id}"
        )

        if is_cooked:
            # ماهی پخته انتخاب شد → منوی بعدی (بده پیشی بخوره / فروش / بده بچه) باز می‌شود
            await asyncio.sleep(2.0)
            act = await _wait_menu_update(
                client, chat_id, target, timeout=10.0, min_buttons=1,
                require_frags=MEOWIE_FEED_FRAGS + ["فروش", "بده بچه"],
            )
            if not act:
                act = await _wait_bot_menu(client, chat_id, sent.id, timeout=6.0, min_buttons=1)
            if not act:
                logger.info(f"fridge: no action menu after cooked fish chat={chat_id}")
                return _done()
            avail = [_btn_text(b) for row in (act.buttons or []) for b in row]
            chosen = None
            for key in priority:
                frags = MEOWIE_FRIDGE_BTN_MAP.get(key, [key])
                if any(frag in t for t in avail for frag in frags if frag):
                    chosen = key
                    break
            if chosen:
                ok = await _click_button(act, MEOWIE_FRIDGE_BTN_MAP.get(chosen, [chosen]))
                if ok:
                    logger.info(f"fridge: cooked fish → pressed «{chosen}» chat={chat_id}")
                else:
                    logger.info(f"fridge: cooked fish action click fail key={chosen} chat={chat_id}")
                    return _done()
            else:
                # منوی بی‌متن: بالاترین دکمه (اولین) انتخاب می‌شود
                try:
                    await act.click(0, 0)
                    logger.info(f"fridge: cooked fish → pressed first button chat={chat_id}")
                except Exception as e:
                    logger.info(f"fridge: cooked fish first-button fail: {e} chat={chat_id}")
                    return _done()
            # اگر دیالوگ تأیید آمد، تیک ✅ زده می‌شود
            await asyncio.sleep(1.5)
            conf2 = await _wait_menu_update(
                client, chat_id, act, timeout=6.0, min_buttons=1,
                require_frags=MEOWIE_CONFIRM_OK,
            )
            if conf2:
                try:
                    if await _click_button(conf2, MEOWIE_CONFIRM_OK):
                        logger.info(f"fridge: cooked fish confirmed chat={chat_id}")
                    else:
                        await conf2.click(0, 0)
                except Exception as e:
                    logger.debug(f"fridge: cooked confirm fail: {e} chat={chat_id}")
            return _done()

        # ---- raw fish → «بپوخش» then confirm ✅ (left tick) ----
        await asyncio.sleep(2.0)
        cook_menu = await _wait_menu_update(
            client, chat_id, target, timeout=10.0, min_buttons=1,
            require_frags=MEOWIE_COOK_FRAGS,
        )
        if not cook_menu:
            cook_menu = await _wait_bot_menu(client, chat_id, sent.id, timeout=6.0, min_buttons=1)
        if not cook_menu or not await _click_button(cook_menu, MEOWIE_COOK_FRAGS):
            logger.info(f"fridge: cook button not found chat={chat_id}")
            return _done()
        logger.info(f"fridge: pressed بپوخش chat={chat_id}")
        await asyncio.sleep(1.5)

        conf = await _wait_menu_update(
            client, chat_id, cook_menu, timeout=8.0, min_buttons=1,
            require_frags=MEOWIE_CONFIRM_OK,
        )
        if not conf:
            conf = await _wait_bot_menu(client, chat_id, sent.id, timeout=5.0, min_buttons=1)
        confirmed = False
        if conf:
            if await _click_button(conf, MEOWIE_CONFIRM_OK):
                confirmed = True
            else:
                try:
                    await conf.click(0, 0)
                    confirmed = True
                except Exception as e:
                    logger.warning(f"fridge: confirm tick click fail: {e}")
        if not confirmed:
            logger.info(f"fridge: confirm dialog not found chat={chat_id}")
            return _done()

        logger.info(f"fridge: cooking started chat={chat_id}")
        state["status"] = "cooking"
        state["cooking_until"] = (now + timedelta(minutes=10)).isoformat()
        state["last_check"] = now.isoformat()
        state["next_check"] = state["cooking_until"]
        return state
    except Exception as e:
        logger.warning(f"fridge cycle error chat={chat_id}: {e}")
        state["last_check"] = now.isoformat()
        return state


async def run_meowie_pishi():
    """Periodic پیشی برداشت ~ every 60min ±10min."""
    import json
    sessions = await db.get_all_active_sessions()
    now = datetime.now(timezone.utc)
    for sess in sessions:
        try:
            session_id = sess["id"]
            st = await db.get_session_settings(session_id)
            if not st.get("self_enabled"):
                continue
            if not int(st.get("meowie_pishi_enabled") or 0):
                continue
            if not await db.get_game_switch(session_id, "meowie"):
                continue
            client = clients.get_client(session_id)
            if not client:
                continue
            tasks = await db.get_active_game_tasks(session_id)
            meow_tasks = [x for x in tasks if x["game_type"] == "meowie" and x.get("is_active")]
            if not meow_tasks:
                continue
            try:
                lasts = json.loads(st.get("meowie_pishi_last") or "{}")
            except Exception:
                lasts = {}
            changed = False
            for task in meow_tasks:
                chat_id = str(task["chat_id"])
                last_s = lasts.get(chat_id)
                last_dt = _parse_last_run(last_s)
                # base 3600s, jitter stored as next due
                interval = 3600
                jitter_window = 600  # ±10 min
                if last_dt:
                    # use stored next if available
                    next_s = lasts.get(f"{chat_id}_next")
                    next_dt = _parse_last_run(next_s)
                    if next_dt and now < next_dt:
                        continue
                    if not next_dt and (now - last_dt).total_seconds() < interval - jitter_window:
                        continue
                ok = await _meowie_do_pishi(client, int(task["chat_id"]))
                # schedule next: 50-70 min from now (even on failure, wait full hour as user asked)
                delay = interval + random.randint(-jitter_window, jitter_window)
                lasts[chat_id] = now.isoformat()
                lasts[f"{chat_id}_next"] = (now + timedelta(seconds=max(300, delay))).isoformat()
                changed = True
                if not ok:
                    logger.info(f"meowie pishi failed, next try in ~1h chat={chat_id}")
            if changed:
                await db.update_session_settings(session_id, meowie_pishi_last=json.dumps(lasts))
        except Exception as e:
            logger.error(f"meowie pishi loop: {e}")


# ---------------------------------------------------------------------------
# Chico feature failure tracking (3 consecutive → disable + report to admin)
# ---------------------------------------------------------------------------

async def _chico_record_result(session_id: int, feature: str, success: bool, chat_title: str = "", owner_id: int | None = None):
    """Track consecutive failures. On 3rd failure disable feature and notify admin."""
    import json
    from config import settings
    st = await db.get_session_settings(session_id)
    try:
        counts = json.loads(st.get("chico_fail_counts") or "{}")
    except Exception:
        counts = {}
    key = feature
    if success:
        counts[key] = 0
        await db.update_session_settings(session_id, chico_fail_counts=json.dumps(counts))
        return
    counts[key] = int(counts.get(key) or 0) + 1
    await db.update_session_settings(session_id, chico_fail_counts=json.dumps(counts))
    if counts[key] < 3:
        return
    # Disable the feature
    disable_map = {
        "machine": {"chico_machine_enabled": 0, "chico_smuggle_enabled": 0},
        "work": {"chico_work_enabled": 0},
        "lesson": {"chico_lesson_enabled": 0},
    }
    if feature in disable_map:
        await db.update_session_settings(session_id, **disable_map[feature])
    counts[key] = 0
    await db.update_session_settings(session_id, chico_fail_counts=json.dumps(counts))
    # Report to admin
    feature_fa = {"machine": "ماشین", "work": "کار", "lesson": "درس"}.get(feature, feature)
    chat_part = f" در گپ «{chat_title}»" if chat_title else ""
    user_part = f" توسط کاربر {owner_id}" if owner_id else ""
    msg = (
        f"⚠️ سلف متوقف شد\n"
        f"بخش <b>{feature_fa}</b>{chat_part}{user_part}\n"
        f"به دلیل خطای پیدا نشدن دکمه (۳ بار پشت‌سرهم) خاموش شد."
    )
    try:
        if clients.bot and settings.ADMIN_ID:
            await clients.bot.send_message(settings.ADMIN_ID, msg)
    except Exception as e:
        logger.warning(f"chico fail report error: {e}")
    logger.warning(f"chico {feature} disabled after 3 fails session={session_id}")


# ---------------------------------------------------------------------------
# Chico ماشین (برداشت خودکار + قاچاق)
# ---------------------------------------------------------------------------

CHICO_MACHINE_COLLECT_FRAGS = ["جمع کن", "جمع‌کن", "جمعكن"]
CHICO_MACHINE_SMUGGLE_FRAGS = ["قاچاق", "قاچاقى", "قاچاقي"]


async def _chico_do_machine(client, chat_id: int, do_collect: bool, do_smuggle: bool) -> bool:
    """
    Send ماشین once. Click جمع کن if do_collect, then قاچاق if do_smuggle.
    Returns True if at least one requested action succeeded, or if menu had no
    relevant buttons (treated as soft fail so we don't spam).
    """
    import asyncio
    try:
        sent, menu = await _send_and_get_menu(
            client, chat_id, "ماشین", wait=10.0, min_buttons=1, initial_delay=1.5
        )
        if not menu:
            logger.info(f"chico machine: no menu chat={chat_id}")
            return False

        any_ok = False
        # 1) Collect first
        if do_collect:
            ok = await _click_button(menu, CHICO_MACHINE_COLLECT_FRAGS)
            if ok:
                any_ok = True
                logger.info(f"chico machine: جمع کن clicked chat={chat_id}")
                await asyncio.sleep(1.2)
                # refresh menu in case it edited
                try:
                    refreshed = await client.get_messages(chat_id, ids=menu.id)
                    if refreshed and getattr(refreshed, "buttons", None):
                        menu = refreshed
                except Exception:
                    pass
            else:
                logger.info(f"chico machine: جمع کن not found chat={chat_id}")

        # 2) Smuggle
        if do_smuggle:
            ok = await _click_button(menu, CHICO_MACHINE_SMUGGLE_FRAGS)
            if ok:
                any_ok = True
                logger.info(f"chico machine: قاچاق clicked chat={chat_id}")
            else:
                logger.info(f"chico machine: قاچاق not found chat={chat_id}")

        # If neither button existed, count as failure
        return any_ok
    except Exception as e:
        logger.warning(f"chico machine error chat={chat_id}: {e}")
        return False


async def run_chico_machine():
    """Periodic ماشین ~ every 60min ±8min when collect or smuggle is on."""
    import json
    sessions = await db.get_all_active_sessions()
    now = datetime.now(timezone.utc)
    for sess in sessions:
        try:
            session_id = sess["id"]
            st = await db.get_session_settings(session_id)
            if not st.get("self_enabled"):
                continue
            do_collect = bool(int(st.get("chico_machine_enabled") or 0))
            do_smuggle = bool(int(st.get("chico_smuggle_enabled") or 0))
            if not do_collect and not do_smuggle:
                continue
            if not await db.get_game_switch(session_id, "chico"):
                continue
            client = clients.get_client(session_id)
            if not client:
                continue
            tasks = await db.get_active_game_tasks(session_id)
            chico_tasks = [x for x in tasks if x["game_type"] == "chico" and x.get("is_active")]
            if not chico_tasks:
                continue
            try:
                lasts = json.loads(st.get("chico_machine_last") or "{}")
            except Exception:
                lasts = {}
            changed = False
            owner_id = sess.get("user_id") or sess.get("owner_id")
            for task in chico_tasks:
                chat_id = str(task["chat_id"])
                last_s = lasts.get(chat_id)
                last_dt = _parse_last_run(last_s)
                interval = 3600
                jitter_window = 480
                if last_dt:
                    next_s = lasts.get(f"{chat_id}_next")
                    next_dt = _parse_last_run(next_s)
                    if next_dt and now < next_dt:
                        continue
                    if not next_dt and (now - last_dt).total_seconds() < interval - jitter_window:
                        continue
                ok = await _chico_do_machine(client, int(task["chat_id"]), do_collect, do_smuggle)
                delay = interval + random.randint(-jitter_window, jitter_window)
                lasts[chat_id] = now.isoformat()
                lasts[f"{chat_id}_next"] = (now + timedelta(seconds=max(300, delay))).isoformat()
                changed = True
                title = task.get("chat_title") or chat_id
                await _chico_record_result(session_id, "machine", ok, title, owner_id)
            if changed:
                await db.update_session_settings(session_id, chico_machine_last=json.dumps(lasts))
        except Exception as e:
            logger.error(f"chico machine loop: {e}")


# ---------------------------------------------------------------------------
# Chico کار (every ~15 min, random button)
# ---------------------------------------------------------------------------

async def _chico_do_work(client, chat_id: int) -> bool:
    """Send کار and click a random button on the reply menu."""
    import asyncio
    try:
        sent, menu = await _send_and_get_menu(
            client, chat_id, "کار", wait=12.0, min_buttons=1, initial_delay=1.5
        )
        if not menu or not menu.buttons:
            logger.info(f"chico work: no menu chat={chat_id}")
            return False
        # 1s pause so buttons are fully ready before click
        await asyncio.sleep(1.0)
        # refresh message in case buttons updated
        try:
            refreshed = await client.get_messages(chat_id, ids=menu.id)
            if refreshed and getattr(refreshed, "buttons", None):
                menu = refreshed
        except Exception:
            pass
        candidates = []
        for ri, row in enumerate(menu.buttons or []):
            for ci, btn in enumerate(row):
                candidates.append((ri, ci, btn))
        if not candidates:
            return False
        ri, ci, btn = random.choice(candidates)
        try:
            await menu.click(ri, ci)
            logger.info(f"chico work: random click r={ri} c={ci} chat={chat_id}")
            return True
        except Exception as e:
            logger.warning(f"chico work click fail chat={chat_id}: {e}")
            try:
                await menu.click(text=_btn_text(btn))
                logger.info(f"chico work: text-click ok chat={chat_id}")
                return True
            except Exception as e2:
                logger.warning(f"chico work text-click fail: {e2}")
                return False
    except Exception as e:
        logger.warning(f"chico work error chat={chat_id}: {e}")
        return False


async def run_chico_work():
    """Periodic کار ~ every 15min ±2min."""
    import json
    sessions = await db.get_all_active_sessions()
    now = datetime.now(timezone.utc)
    for sess in sessions:
        try:
            session_id = sess["id"]
            st = await db.get_session_settings(session_id)
            if not st.get("self_enabled"):
                continue
            if not int(st.get("chico_work_enabled") or 0):
                continue
            if not await db.get_game_switch(session_id, "chico"):
                continue
            client = clients.get_client(session_id)
            if not client:
                continue
            tasks = await db.get_active_game_tasks(session_id)
            chico_tasks = [x for x in tasks if x["game_type"] == "chico" and x.get("is_active")]
            if not chico_tasks:
                continue
            try:
                lasts = json.loads(st.get("chico_work_last") or "{}")
            except Exception:
                lasts = {}
            changed = False
            owner_id = sess.get("user_id") or sess.get("owner_id")
            for task in chico_tasks:
                chat_id = str(task["chat_id"])
                last_s = lasts.get(chat_id)
                last_dt = _parse_last_run(last_s)
                interval = 900  # 15 min
                jitter_window = 120
                if last_dt:
                    next_s = lasts.get(f"{chat_id}_next")
                    next_dt = _parse_last_run(next_s)
                    if next_dt and now < next_dt:
                        continue
                    if not next_dt and (now - last_dt).total_seconds() < interval - jitter_window:
                        continue
                ok = await _chico_do_work(client, int(task["chat_id"]))
                delay = interval + random.randint(-jitter_window, jitter_window)
                lasts[chat_id] = now.isoformat()
                lasts[f"{chat_id}_next"] = (now + timedelta(seconds=max(180, delay))).isoformat()
                changed = True
                title = task.get("chat_title") or chat_id
                await _chico_record_result(session_id, "work", ok, title, owner_id)
            if changed:
                await db.update_session_settings(session_id, chico_work_last=json.dumps(lasts))
        except Exception as e:
            logger.error(f"chico work loop: {e}")


# ---------------------------------------------------------------------------
# Chico درس (every ~10 min → click ریاضی → random answer)
# ---------------------------------------------------------------------------

CHICO_LESSON_MATH_FRAGS = ["ریاضی", "رياضي", "math"]


async def _chico_do_lesson(client, chat_id: int) -> bool:
    """Send درس, click ریاضی, wait for edit/new menu, click random answer."""
    import asyncio
    try:
        sent, menu = await _send_and_get_menu(
            client, chat_id, "درس", wait=12.0, min_buttons=1, initial_delay=1.5
        )
        if not menu:
            logger.info(f"chico lesson: no menu chat={chat_id}")
            return False
        # 1s pause before first click
        await asyncio.sleep(1.0)
        try:
            refreshed = await client.get_messages(chat_id, ids=menu.id)
            if refreshed and getattr(refreshed, "buttons", None):
                menu = refreshed
        except Exception:
            pass
        # Click ریاضی
        ok = await _click_button(menu, CHICO_LESSON_MATH_FRAGS)
        if not ok:
            logger.info(f"chico lesson: ریاضی not found chat={chat_id}")
            return False
        logger.info(f"chico lesson: ریاضی clicked chat={chat_id}")
        await asyncio.sleep(1.5)
        # Wait for same message to be edited or a new menu
        question_menu = await _wait_menu_update(
            client, chat_id, menu, timeout=10.0, min_buttons=1
        )
        if not question_menu or not question_menu.buttons:
            try:
                refreshed = await client.get_messages(chat_id, ids=menu.id)
                if refreshed and getattr(refreshed, "buttons", None):
                    question_menu = refreshed
            except Exception:
                pass
        if not question_menu or not question_menu.buttons:
            logger.info(f"chico lesson: no question menu chat={chat_id}")
            return False
        # 1s pause before answer click
        await asyncio.sleep(1.0)
        candidates = []
        for ri, row in enumerate(question_menu.buttons):
            for ci, btn in enumerate(row):
                candidates.append((ri, ci, btn))
        if not candidates:
            return False
        ri, ci, btn = random.choice(candidates)
        try:
            await question_menu.click(ri, ci)
            logger.info(f"chico lesson: random answer r={ri} c={ci} chat={chat_id}")
            return True
        except Exception as e:
            logger.warning(f"chico lesson answer click fail: {e}")
            try:
                await question_menu.click(text=_btn_text(btn))
                return True
            except Exception as e2:
                logger.warning(f"chico lesson text-click fail: {e2}")
                return False
    except Exception as e:
        logger.warning(f"chico lesson error chat={chat_id}: {e}")
        return False


async def run_chico_lesson():
    """Periodic درس ~ every 10min ±90s."""
    import json
    sessions = await db.get_all_active_sessions()
    now = datetime.now(timezone.utc)
    for sess in sessions:
        try:
            session_id = sess["id"]
            st = await db.get_session_settings(session_id)
            if not st.get("self_enabled"):
                continue
            if not int(st.get("chico_lesson_enabled") or 0):
                continue
            if not await db.get_game_switch(session_id, "chico"):
                continue
            client = clients.get_client(session_id)
            if not client:
                continue
            tasks = await db.get_active_game_tasks(session_id)
            chico_tasks = [x for x in tasks if x["game_type"] == "chico" and x.get("is_active")]
            if not chico_tasks:
                continue
            try:
                lasts = json.loads(st.get("chico_lesson_last") or "{}")
            except Exception:
                lasts = {}
            changed = False
            owner_id = sess.get("user_id") or sess.get("owner_id")
            for task in chico_tasks:
                chat_id = str(task["chat_id"])
                last_s = lasts.get(chat_id)
                last_dt = _parse_last_run(last_s)
                interval = 600  # 10 min
                jitter_window = 90
                if last_dt:
                    next_s = lasts.get(f"{chat_id}_next")
                    next_dt = _parse_last_run(next_s)
                    if next_dt and now < next_dt:
                        continue
                    if not next_dt and (now - last_dt).total_seconds() < interval - jitter_window:
                        continue
                ok = await _chico_do_lesson(client, int(task["chat_id"]))
                delay = interval + random.randint(-jitter_window, jitter_window)
                lasts[chat_id] = now.isoformat()
                lasts[f"{chat_id}_next"] = (now + timedelta(seconds=max(120, delay))).isoformat()
                changed = True
                title = task.get("chat_title") or chat_id
                await _chico_record_result(session_id, "lesson", ok, title, owner_id)
            if changed:
                await db.update_session_settings(session_id, chico_lesson_last=json.dumps(lasts))
        except Exception as e:
            logger.error(f"chico lesson loop: {e}")


async def run_meowie_fish():
    """Periodic ماهی every ~40 min + fridge cycle when priority chose یخچال."""
    import json
    sessions = await db.get_all_active_sessions()
    now = datetime.now(timezone.utc)
    for sess in sessions:
        try:
            session_id = sess["id"]
            st = await db.get_session_settings(session_id)
            if not st.get("self_enabled"):
                continue
            if not int(st.get("meowie_fish_enabled") or 0):
                continue
            if not await db.get_game_switch(session_id, "meowie"):
                continue
            client = clients.get_client(session_id)
            if not client:
                continue
            tasks = await db.get_active_game_tasks(session_id)
            meow_tasks = [x for x in tasks if x["game_type"] == "meowie" and x.get("is_active")]
            if not meow_tasks:
                continue
            try:
                lasts = json.loads(st.get("meowie_fish_last") or "{}")
            except Exception:
                lasts = {}
            try:
                priority = json.loads(st.get("meowie_fish_priority") or "[]")
                if not isinstance(priority, list) or not priority:
                    priority = ["یخچال", "بده پیشی بخوره", "بده بچه بخوره", "فروش"]
            except Exception:
                priority = ["یخچال", "بده پیشی بخوره", "بده بچه بخوره", "فروش"]
            try:
                fridge_all = json.loads(st.get("meowie_fridge_state") or "{}")
            except Exception:
                fridge_all = {}
            fridge_priority = _fridge_priority_from_settings(st)

            fish_changed = False
            fridge_changed = False
            for task in meow_tasks:
                cid = int(task["chat_id"])
                chat_key = str(cid)

                # --- fridge follow-up (independent of fish interval) ---
                fstate = fridge_all.get(chat_key) or {}
                next_check = _parse_last_run(fstate.get("next_check"))
                needs_fridge = fstate.get("status") in ("cooking", "pending") or (
                    next_check is not None and now >= next_check
                )
                # also run fridge if we previously chose یخچال and have pending state
                if needs_fridge or fstate.get("status") == "cooking":
                    if next_check is None or now >= next_check or (
                        fstate.get("status") == "cooking"
                        and _parse_last_run(fstate.get("cooking_until"))
                        and now >= _parse_last_run(fstate.get("cooking_until"))
                    ):
                        new_state = await _meowie_fridge_cycle(client, cid, dict(fstate), fridge_priority)
                        fridge_all[chat_key] = new_state
                        fridge_changed = True

                # --- fish catch ---
                last_dt = _parse_last_run(lasts.get(chat_key))
                next_dt = _parse_last_run(lasts.get(f"{chat_key}_next"))
                if next_dt and now < next_dt:
                    continue
                if last_dt and not next_dt and (now - last_dt).total_seconds() < 40 * 60 - 30:
                    continue

                chosen = await _meowie_do_fish(client, cid, priority)
                delay = 40 * 60 + random.randint(0, 90)
                lasts[chat_key] = now.isoformat()
                lasts[f"{chat_key}_next"] = (now + timedelta(seconds=delay)).isoformat()
                fish_changed = True

                if chosen == "یخچال":
                    # start fridge cycle immediately
                    fstate = fridge_all.get(chat_key) or {}
                    fstate["status"] = "pending"
                    fstate["next_check"] = now.isoformat()  # run now / next loop
                    new_state = await _meowie_fridge_cycle(client, cid, fstate, fridge_priority)
                    fridge_all[chat_key] = new_state
                    fridge_changed = True
                elif chosen and chosen != "یخچال":
                    # user said: if not fridge, press بده پیشی بخوره — already handled by priority pick
                    pass

            if fish_changed:
                await db.update_session_settings(session_id, meowie_fish_last=json.dumps(lasts))
            if fridge_changed:
                await db.update_session_settings(
                    session_id, meowie_fridge_state=json.dumps(fridge_all, ensure_ascii=False)
                )
        except Exception as e:
            logger.error(f"meowie fish loop: {e}")


async def run_tabchi():
    """Send scheduled tabchi messages (min interval 5 min, max 2 active per session)."""
    now = datetime.now(timezone.utc)
    try:
        items = await db.get_active_tabchi_all()
    except Exception as e:
        logger.error(f"tabchi list error: {e}")
        return
    for item in items:
        try:
            session_id = item["session_id"]
            st = await db.get_session_settings(session_id)
            if not st.get("self_enabled"):
                continue
            client = clients.get_client(session_id)
            if not client:
                continue
            next_run = _parse_last_run(item.get("next_run_at"))
            last_run = _parse_last_run(item.get("last_run"))
            interval = max(300, int(item.get("interval_seconds") or 300))
            if next_run and now < next_run:
                continue
            if last_run and not next_run and (now - last_run).total_seconds() < interval - 5:
                continue

            target = item.get("target_chat_id")
            text = (item.get("message_text") or "").strip()
            if not text:
                continue
            if not target:
                # try resolve from link once
                link = (item.get("target_link") or "").strip()
                if not link:
                    continue
                try:
                    entity = await client.get_entity(link)
                    target = int(entity.id)
                    if getattr(entity, "megagroup", False) or getattr(entity, "broadcast", False):
                        if target > 0:
                            target = int(f"-100{target}")
                    await db.update_tabchi(item["id"], target_chat_id=target)
                except Exception as e:
                    logger.warning(f"tabchi resolve fail id={item['id']}: {e}")
                    continue

            await client.send_message(int(target), text)
            sent_at = datetime.now(timezone.utc)
            next_at = sent_at + timedelta(seconds=interval)
            await db.update_tabchi(
                item["id"],
                last_run=sent_at.isoformat(),
                next_run_at=next_at.isoformat(),
            )
            logger.info(f"tabchi sent id={item['id']} chat={target}")
        except Exception as e:
            logger.warning(f"tabchi send error id={item.get('id')}: {e}")


async def start_scheduler():
    if not scheduler.running:
        scheduler.add_job(run_game_tasks, IntervalTrigger(seconds=5), id="game_runner", replace_existing=True)
        scheduler.add_job(run_clock_tasks, IntervalTrigger(seconds=60), id="clock_runner", replace_existing=True)
        scheduler.add_job(run_nft_orders, IntervalTrigger(seconds=3), id="nft_runner", replace_existing=True)
        scheduler.add_job(run_dog_food, IntervalTrigger(seconds=30), id="dog_food_runner", replace_existing=True)
        scheduler.add_job(run_diamond_charge, IntervalTrigger(seconds=60), id="diamond_charge_runner", replace_existing=True)
        scheduler.add_job(run_chico_love, IntervalTrigger(seconds=30), id="chico_love_runner", replace_existing=True)
        scheduler.add_job(run_chico_machine, IntervalTrigger(seconds=45), id="chico_machine_runner", replace_existing=True)
        scheduler.add_job(run_chico_work, IntervalTrigger(seconds=30), id="chico_work_runner", replace_existing=True)
        scheduler.add_job(run_chico_lesson, IntervalTrigger(seconds=30), id="chico_lesson_runner", replace_existing=True)
        scheduler.add_job(run_meowie_pishi, IntervalTrigger(seconds=45), id="meowie_pishi_runner", replace_existing=True)
        scheduler.add_job(run_meowie_fish, IntervalTrigger(seconds=45), id="meowie_fish_runner", replace_existing=True)
        scheduler.add_job(run_tabchi, IntervalTrigger(seconds=20), id="tabchi_runner", replace_existing=True)
        from modules.automation import run_always_online, run_fake_activity
        scheduler.add_job(run_always_online, IntervalTrigger(seconds=30), id="online_runner", replace_existing=True)
        # typing indicator lasts ~5s; refresh every 5-6s for visible effect
        scheduler.add_job(run_fake_activity, IntervalTrigger(seconds=6), id="typing_runner", replace_existing=True)

        async def _cleanup_pending_drafts():
            """Silent 1-hour timeout for interactive drafts (no user message)."""
            try:
                from core.pending import cleanup_expired
                n = cleanup_expired()
                # also expire local draft dicts by timestamp if present
                import time as _t
                try:
                    from panels.games_panel import _chico_draft
                    for uid, d in list(_chico_draft.items()):
                        if _t.time() - d.get("_ts", 0) > 3600:
                            _chico_draft.pop(uid, None)
                except Exception:
                    pass
                try:
                    from panels.nft_panel import _nft_draft
                    for uid, d in list(_nft_draft.items()):
                        ts = d.get("_ts") if isinstance(d, dict) else None
                        if ts and _t.time() - ts > 3600:
                            _nft_draft.pop(uid, None)
                except Exception:
                    pass
                try:
                    from panels.tabchi_panel import _tabchi_draft
                    for uid, d in list(_tabchi_draft.items()):
                        ts = d.get("_ts") if isinstance(d, dict) else None
                        if ts and _t.time() - float(ts) > 3600:
                            _tabchi_draft.pop(uid, None)
                except Exception:
                    pass
                if n:
                    logger.debug(f"pending drafts cleaned: {n}")
            except Exception as e:
                logger.debug(f"pending cleanup: {e}")

        scheduler.add_job(
            _cleanup_pending_drafts,
            IntervalTrigger(seconds=300),
            id="pending_cleanup",
            replace_existing=True,
        )
        scheduler.start()
        logger.info("Scheduler started")


async def stop_scheduler():
    if scheduler.running:
        scheduler.shutdown(wait=False)
