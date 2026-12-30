"""
TREXY SELF - Telethon event handlers for connected user accounts
Handles ALL .commands from the user account itself (anywhere).
Panel is sent via INLINE MODE so it appears with via @bot even in Saved Messages.
"""

from telethon import events
from telethon.tl.functions.messages import GetInlineBotResultsRequest, SendInlineBotResultRequest
from loguru import logger
from database.db import db
from core.client import clients

GAME_COMMANDS = {
    "تیرکسی": "trex",
    "trex": "trex",
    "میویی": "meowie",
    "meowie": "meowie",
    "پیوپیو": "piu_piu",
    "پیو": "piu_piu",
    "piu": "piu_piu",
    "چیکو": "chico",
    "chico": "chico",
    "کچر": "catcher",
    "catcher": "catcher",
}

GAME_MESSAGES = {
    "trex": "غرش",
    "meowie": "میو",
    "piu_piu": "پیو پیو",
    "chico": "پروفیت",
    "catcher": "کچر",
}

GAME_NAMES_FA = {
    "trex": "تیرکسی",
    "meowie": "میویی",
    "piu_piu": "پیوپیو",
    "chico": "چیکو",
    "catcher": "کچر",
}

# Internal only — never show these usernames in user-facing UI
CATCHER_BOT_USERNAME = "Character_Catcher_Bot"
MARKETPLACE_BOT_USERNAME = "CCT_MARKETPLACE_BOT"
# Fallback identifier if marketplace times out or says drop not in records
CATCHER_FALLBACK_BOT = "BikaWaifuCheatBot"
CATCHER_NOT_IN_RECORDS = "not in my records"

# Rarity is carried by a custom premium emoji at the start of the spawn message.
# The emoji ids below are the ones the bots use; text fallback still works.
CATCHER_QUALITY_EMOJI = {
    5992118726751689956: "Uncommon",
    5992503079080045418: "Common",
    5989996325712698543: "Legendary",
    5992428479793078509: "Common",
    5992271064946713361: "Rare",
    5789637072016908593: "Mystical",
    5888703774054161493: "Divine",
    5888581964486682522: "Divine",
    5888713240162083098: "Divine",
    5888893182111915929: "Divine",
    5888917311238184442: "Divine",
    5789724642105106719: "Cataphract",
    5789533103743574685: "CrossVerse",
    5805384951859781513: "Mystical",
    5888666807270645620: "SUPREME",
}
# Every quality the catcher switches know about (CrossVerse included)
CATCHER_ALL_QUALITIES = [
    "Divine", "CrossVerse", "SUPREME", "Cataphract", "Mystical",
    "Legendary", "Rare", "Uncommon", "Common",
]
# Quality ids of the second bot, kept apart from the marketplace bot
CATCHER_QUALITY_EMOJI_SECOND = dict(CATCHER_QUALITY_EMOJI)

CATCHER_SPAWN_MARKERS = (
    "A CHARACTER HAS SPAWNED",
    "CHARACTER HAS SPAWNED",
    "ADD THIS CHARACTER TO YOUR HAREM",
    "/catch",
)

# Each connected account gets its own random timing window so two sessions
# never share the same catch rhythm. Max is +2s for both VIP and normal users.
_CATCHER_SESSION_SHIFT: dict[int, float] = {}
_CATCHER_MAX_SHIFT = 0.75


def _catcher_delay(session_id: int, is_vip: bool) -> float:
    import random
    lo, hi = (4.0, 7.5) if is_vip else (6.0, 10.0)
    shift = _CATCHER_SESSION_SHIFT.get(session_id)
    if shift is None:
        shift = random.uniform(0.0, _CATCHER_MAX_SHIFT)
        _CATCHER_SESSION_SHIFT[session_id] = shift
    win_lo = lo + shift
    win_hi = hi - (_CATCHER_MAX_SHIFT - shift)
    if win_hi <= win_lo:
        win_lo, win_hi = lo, hi
    return random.uniform(win_lo, win_hi)


async def _is_self_enabled(session_id: int) -> bool:
    st = await db.get_session_settings(session_id)
    return bool(st.get("self_enabled", 1))


async def _reply(event, text: str, delete_cmd: bool = True):
    try:
        await event.reply(text)
    except Exception as e:
        logger.error(f"Reply failed: {e}")
        try:
            await event.respond(text)
        except Exception:
            pass
    if delete_cmd:
        try:
            await event.delete()
        except Exception:
            pass


async def _send_panel_via_inline(client, event, owner_id: int) -> bool:
    """Use bot inline mode so panel shows as via @bot in Saved Messages / any chat."""
    if not clients.bot:
        return False
    try:
        me_bot = await clients.bot.get_me()
        bot_username = me_bot.username
        if not bot_username:
            return False

        bot_entity = await client.get_input_entity(bot_username)
        results = await client(
            GetInlineBotResultsRequest(
                bot=bot_entity,
                peer=await event.get_input_chat(),
                query="panel",
                offset="",
            )
        )
        if not results.results:
            logger.warning("Inline bot returned no results for panel")
            return False

        result = results.results[0]
        await client(
            SendInlineBotResultRequest(
                peer=await event.get_input_chat(),
                query_id=results.query_id,
                id=result.id,
            )
        )
        return True
    except Exception as e:
        logger.error(f"Inline panel send failed: {e}")
        return False


async def register_handlers_for_session(session_id: int, client):
    @client.on(events.NewMessage(outgoing=True, pattern=r"^\.(پنل|panel)$"))
    async def panel_handler(event):
        try:
            if not await _is_self_enabled(session_id):
                await _reply(event, "🔴 سلف خاموش است. از پنل ربات روشن کنید.")
                return

            sess = await db.get_session_by_id(session_id)
            if not sess:
                return

            owner_id = sess["owner_id"]
            try:
                await event.delete()
            except Exception:
                pass

            ok = await _send_panel_via_inline(client, event, owner_id)

            if not ok:
                from panels.main_panel import send_panel_to_chat
                sent = await send_panel_to_chat(owner_id, owner_id)
                if sent:
                    try:
                        await client.send_message(
                            event.chat_id,
                            "👑 پنل دکمه‌ای در **پیوی ربات** برات باز شد.",
                        )
                    except Exception:
                        pass
                else:
                    try:
                        await client.send_message(
                            event.chat_id,
                            "❌ پنل ارسال نشد. یک‌بار پیوی ربات /start بزن و Inline Mode را در BotFather روشن کن.",
                        )
                    except Exception:
                        pass

            logger.info(f"Panel requested session={session_id} inline_ok={ok}")
        except Exception as e:
            logger.error(f"Panel handler error: {e}")

    @client.on(events.NewMessage(
        outgoing=True,
        pattern=r"^\.(تیرکسی|میویی|پیوپیو|پیو\s*پیو|چیکو|کچر|trex|meowie|piu|chico|catcher)\s+اینجا$"
    ))
    async def game_activate_handler(event):
        try:
            if not await _is_self_enabled(session_id):
                await _reply(event, "🔴 سلف خاموش است.")
                return

            text = event.raw_text.strip()
            body = text[1:].strip()
            parts = body.split()
            if len(parts) < 2:
                return

            cmd = parts[0].lower().replace(" ", "")
            if cmd in ("پیوپیو", "پیو"):
                cmd = "پیوپیو"
            game_type = GAME_COMMANDS.get(cmd) or GAME_COMMANDS.get(parts[0].lower())
            if not game_type:
                return

            chat = await event.get_chat()
            chat_id = event.chat_id
            chat_title = getattr(chat, "title", None) or getattr(chat, "first_name", None) or str(chat_id)

            tasks = await db.get_active_game_tasks(session_id)
            existing = next(
                (t for t in tasks if t["game_type"] == game_type and t["chat_id"] == chat_id),
                None,
            )

            st = await db.get_session_settings(session_id)
            msg_text = GAME_MESSAGES.get(game_type, "غرش")
            if game_type == "trex":
                msg_text = st.get("roar_text") or msg_text
            elif game_type == "piu_piu":
                msg_text = st.get("piu_text") or msg_text

            if existing:
                await db.set_game_task_active(existing["id"], False)
                await _reply(event, f"🔴 **{msg_text}** در این چت متوقف شد.")
            else:
                if game_type == "catcher":
                    interval = 0
                else:
                    interval = await db.get_game_interval(session_id, game_type)
                    if not interval:
                        interval = 1800 if game_type == "chico" else 300
                await db.add_game_task(session_id, game_type, chat_id, chat_title, interval=interval)
                if game_type == "catcher":
                    await _reply(
                        event,
                        "🟢 **کچر** در این چت فعال شد.\n"
                        "با اسپاون کاراکتر به‌صورت خودکار کچ می‌کند.\n"
                        "حذف: `.حذف کچر اینجا`",
                    )
                else:
                    mins = max(1, interval // 60)
                    await _reply(
                        event,
                        f"🟢 **{msg_text}** در این چت فعال شد.\nهر **{mins} دقیقه** یکبار ارسال می‌شود.",
                    )
        except Exception as e:
            logger.error(f"Game activate error: {e}")

    @client.on(events.NewMessage(
        outgoing=True,
        pattern=r"^\.حذف\s+(تیرکسی|میویی|پیوپیو|پیو\s*پیو|چیکو|کچر|trex|meowie|piu|chico|catcher)\s+اینجا$"
    ))
    async def game_remove_handler(event):
        try:
            if not await _is_self_enabled(session_id):
                await _reply(event, "🔴 سلف خاموش است.")
                return
            body = event.raw_text.strip()[1:].strip()
            parts = body.split()
            if len(parts) < 3:
                return
            cmd = parts[1].lower().replace(" ", "")
            if cmd in ("پیوپیو", "پیو"):
                cmd = "پیوپیو"
            game_type = GAME_COMMANDS.get(cmd) or GAME_COMMANDS.get(parts[1].lower())
            if not game_type:
                return
            chat_id = event.chat_id
            tasks = await db.get_active_game_tasks(session_id)
            existing = next(
                (t for t in tasks if t["game_type"] == game_type and t["chat_id"] == chat_id),
                None,
            )
            name = GAME_NAMES_FA.get(game_type, game_type)
            if existing:
                await db.set_game_task_active(existing["id"], False)
                await _reply(event, f"🔴 **{name}** از این چت حذف شد.")
            else:
                await _reply(event, f"این بازی در این چت فعال نبود.")
        except Exception as e:
            logger.error(f"Game remove error: {e}")

    @client.on(events.NewMessage(outgoing=True, pattern=r"^\.(وضعیت|status)$"))
    async def status_handler(event):
        try:
            if not await _is_self_enabled(session_id):
                await _reply(event, "🔴 سلف خاموش است.")
                return
            st = await db.get_session_settings(session_id)
            tasks = await db.get_active_game_tasks(session_id)
            me = await client.get_me()
            text = (
                f"📊 **وضعیت سلف تیرکسی**\n"
                f"━━━━━━━━━━━━━━━━\n"
                f"اکانت: {me.first_name or '—'}\n"
                f"سلف: {'🟢' if st.get('self_enabled') else '🔴'}\n"
                f"ساعت: {'🟢' if st.get('clock_enabled') else '🔴'}\n"
                f"متن غرش: `{st.get('roar_text') or 'غرش'}`\n"
                f"بازی‌های فعال: **{len(tasks)}**\n"
            )
            await _reply(event, text)
        except Exception as e:
            logger.error(f"Status handler error: {e}")

    @client.on(events.NewMessage(outgoing=True, pattern=r"^\.(نام\s*)?ساعت\s+(روشن|خاموش)$"))
    async def clock_handler(event):
        try:
            if not await _is_self_enabled(session_id):
                await _reply(event, "🔴 سلف خاموش است.")
                return
            text = event.raw_text.strip().lower()
            enable = "روشن" in text
            if enable:
                me = await client.get_me()
                from scheduler.tasks import strip_clock_from_name
                # Always refresh clean original from current name (prevents stacked times)
                orig_first = strip_clock_from_name(me.first_name or "") or strip_clock_from_name(me.last_name or "") or (me.first_name or "")
                orig_last = strip_clock_from_name(me.last_name or "")
                await db.update_session_settings(
                    session_id,
                    clock_enabled=1,
                    original_first_name=orig_first,
                    original_last_name=orig_last,
                )
                await _reply(event, "✅ ساعت پروفایل **روشن** شد.")
            else:
                st = await db.get_session_settings(session_id)
                from scheduler.tasks import strip_clock_from_name
                me = await client.get_me()
                first = strip_clock_from_name(st.get("original_first_name") or "") or strip_clock_from_name(me.first_name or "")
                last = strip_clock_from_name(st.get("original_last_name") or "") or strip_clock_from_name(me.last_name or "")
                about = strip_clock_from_name(st.get("original_about") or "") or strip_clock_from_name(getattr(me, "about", None) or "")
                try:
                    from telethon.tl.functions.account import UpdateProfileRequest
                    kwargs = {"first_name": first, "last_name": last}
                    if about:
                        kwargs["about"] = about[:70]
                    await client(UpdateProfileRequest(**kwargs))
                except Exception as e:
                    logger.error(f"Restore name failed: {e}")
                await db.update_session_settings(
                    session_id,
                    clock_enabled=0,
                    original_first_name=first,
                    original_last_name=last,
                    original_about=about,
                )
                await _reply(event, "✅ ساعت پروفایل **خاموش** شد و نام اصلی بازگردانده شد.")
        except Exception as e:
            logger.error(f"Clock handler error: {e}")

    @client.on(events.NewMessage(outgoing=True, pattern=r"^\.(فونت|font)\s+(\d+)$"))
    async def font_handler(event):
        try:
            if not await _is_self_enabled(session_id):
                await _reply(event, "🔴 سلف خاموش است.")
                return
            from modules.profile.fonts import FONT_NAMES
            fid = int(event.pattern_match.group(2))
            if fid < 0 or fid >= len(FONT_NAMES):
                await _reply(event, f"شماره فونت باید بین ۰ تا {len(FONT_NAMES) - 1} باشد.")
                return
            await db.update_session_settings(session_id, clock_font=fid)
            await _reply(event, f"✅ فونت ساعت روی **{FONT_NAMES[fid]}** تنظیم شد.")
        except Exception as e:
            logger.error(f"Font handler error: {e}")

    @client.on(events.NewMessage(outgoing=True, pattern=r"^\.(راهنما|help)$"))
    async def help_handler(event):
        try:
            if not await _is_self_enabled(session_id):
                await _reply(event, "🔴 سلف خاموش است.")
                return
            text = (
                "📖 **راهنمای دستورات سلف تیرکسی**\n"
                "━━━━━━━━━━━━━━━━\n"
                "`.پنل` — پنل دکمه‌ای (via ربات)\n"
                "`.وضعیت` — وضعیت سریع\n"
                "`.ساعت روشن` / `.ساعت خاموش`\n"
                "`.فونت ۳` — انتخاب فونت ساعت (۰ تا ۱۵)\n"
                "`.تیرکسی اینجا` — فعال/غیرفعال غرش\n"
                "`.میویی اینجا` — فعال/غیرفعال میو\n"
                "`.پیوپیو اینجا` — فعال/غیرفعال شلیک\n"
                "`.چیکو اینجا` — فعال/غیرفعال پروفیت\n"
                "`.کچر اینجا` — فعال کچر خودکار\n"
                "`.حذف کچر اینجا` — حذف کچر از این چت\n"
                "`ایدی` — اطلاعات همین چت · `ایدی @یوزرنیم` — اطلاعات آن چت/کاربر\n"
                "`.اسپم متن | 10` — ارسال متن ۱۰ بار در همین چت\n"
                "`.اسپم` — اسپم با متن/تعداد ذخیره‌شده در پنل\n"
                "`.حذف 50` — حذف ۵۰ پیام آخر · `.حذف پیام من` — حذف همهٔ پیام‌های خودم\n"
                "`.پاسخ سریع کلمه | جواب` — پاسخ سریع در پیوی\n"
                "`.راهنما` — همین پیام\n\n"
                "دستورات رو **هر جایی** بفرست."
            )
            await _reply(event, text)
        except Exception as e:
            logger.error(f"Help handler error: {e}")

    # ========== ID / ایدی lookup (edit outgoing message) ==========
    @client.on(events.NewMessage(outgoing=True, pattern=r"(?i)^(?:ایدی|آیدی|id|ایدى)\b(.*)$"))
    async def id_lookup_handler(event):
        try:
            if not await _is_self_enabled(session_id):
                return
            import re
            from telethon.tl.types import User, Chat, Channel

            raw = (event.raw_text or "").strip()
            # Extract argument after keyword
            m = re.match(r"(?i)^(?:ایدی|آیدی|id|ایدى)\s*(.*)$", raw)
            arg = (m.group(1) if m else "").strip()

            # Only two valid modes:
            #   1) «ایدی @username» → info of that chat/user (the @ is required)
            #   2) bare «ایدی» → info of the chat we are in right now
            # Anything else (like «ایدی بده») → leave the message untouched.
            if arg:
                if not arg.startswith("@"):
                    return
                uname = arg[1:].strip()
                if not re.fullmatch(r"[A-Za-z0-9_]{3,}", uname):
                    return
            else:
                uname = ""

            target_entity = None
            title_prefix = "اطلاعات تلگرام"

            if not arg:
                # Current chat
                target_entity = await event.get_chat()
            else:
                # @username lookup only
                try:
                    target_entity = await client.get_entity(uname)
                except Exception as e:
                    await event.edit(f"❌ پیدا نشد: `@{uname}`\n{e}")
                    return

            if target_entity is None:
                await event.edit("❌ موجودیت پیدا نشد.")
                return

            lines = [f"📋 **{title_prefix}**", "━━━━━━━━━━━━━━━━"]

            if isinstance(target_entity, User):
                name = " ".join(filter(None, [target_entity.first_name, target_entity.last_name])) or "—"
                uname = f"@{target_entity.username}" if target_entity.username else "بدون یوزرنیم"
                lines.append(f"• **نوع:** کاربر")
                lines.append(f"• **نام:** {name}")
                lines.append(f"• **آیدی عددی:** `{target_entity.id}`")
                lines.append(f"• **Peer ID:** `{target_entity.id}`")
                lines.append(f"• **یوزرنیم:** {uname}")
                if target_entity.username:
                    lines.append(f"• **لینک:** https://t.me/{target_entity.username}")
                # Tap to open chat with this user
                lines.append(f"• **باز کردن چت:** [کلیک کن](tg://user?id={target_entity.id})")
                status = "ربات" if target_entity.bot else "کاربر"
                lines.append(f"• **وضعیت:** {status}")
                if getattr(target_entity, "phone", None):
                    lines.append(f"• **شماره:** `{target_entity.phone}`")
                try:
                    full = await client.get_entity(target_entity.id)
                    if getattr(full, "status", None):
                        lines.append(f"• **حضور:** {type(full.status).__name__}")
                except Exception:
                    pass
                lines.append(f"• **آیدی اکانت خودت:** `{(await client.get_me()).id}`")
            elif isinstance(target_entity, (Chat, Channel)):
                title = getattr(target_entity, "title", None) or "—"
                uname = getattr(target_entity, "username", None)
                kind = "چنل" if getattr(target_entity, "broadcast", False) else "گروه"
                lines.append(f"• **نوع:** {kind}")
                lines.append(f"• **عنوان:** {title}")
                lines.append(f"• **آیدی:** `{target_entity.id}`")
                if uname:
                    lines.append(f"• **یوزرنیم:** @{uname}")
                    lines.append(f"• **لینک:** https://t.me/{uname}")
                    lines.append(f"• **باز کردن چت:** [کلیک کن](https://t.me/{uname})")
                else:
                    # Private group/channel — best-effort deep link
                    lines.append(f"• **باز کردن (در صورت عضویت):** `tg://openmessage?chat_id={target_entity.id}`")
                lines.append(f"• **آیدی اکانت خودت:** `{(await client.get_me()).id}`")
            else:
                lines.append(f"• **آیدی:** `{getattr(target_entity, 'id', '—')}`")
                lines.append(f"• **نوع:** {type(target_entity).__name__}")

            lines.append("━━━━━━━━━━━━━━━━")
            lines.append("👆 روی «باز کردن چت» بزن تا مستقیم بری.")
            await event.edit("\n".join(lines), link_preview=False)
        except Exception as e:
            logger.error(f"ID lookup error: {e}")
            try:
                await event.edit(f"❌ خطا در دریافت اطلاعات: {e}")
            except Exception:
                pass

    # ========== Spam text (اسپم متن به تعداد دلخواه) ==========
    @client.on(events.NewMessage(outgoing=True, pattern=r"^\.اسپم(?:\s+(.+\S)\s*\|\s*(\d+))?\s*$"))
    async def spam_handler(event):
        """«.اسپم متن | 10» یا «.اسپم» (با متن/تعداد ذخیره‌شده در پنل) → اسپم در همین چت."""
        try:
            if not await _is_self_enabled(session_id):
                await _reply(event, "🔴 سلف خاموش است.")
                return
            import asyncio
            import random as _random
            g_text = (event.pattern_match.group(1) or "").strip()
            g_count = event.pattern_match.group(2)
            if g_text and g_count:
                text = g_text
                count = int(g_count)
            else:
                st = await db.get_session_settings(session_id)
                text = (st.get("spam_text") or "").strip()
                count = int(st.get("spam_count") or 5)
                if not text:
                    await _reply(
                        event,
                        "اول متن اسپم را تنظیم کن:\n`.اسپم متن | 10` یا از پنل «📨 اسپم متن».",
                    )
                    return
            count = max(1, min(100, count))
            chat_id = event.chat_id
            try:
                await event.delete()
            except Exception:
                pass
            for i in range(count):
                await client.send_message(chat_id, text)
                if i < count - 1:
                    await asyncio.sleep(_random.uniform(0.8, 2.0))
            logger.info(f"Spam sent {count} × to chat={chat_id}")
        except Exception as e:
            logger.error(f"Spam handler error: {e}")

    # ========== حذف تعداد پیام از گروه (حذف 50) ==========
    async def _delete_perms(client, chat_id):
        """آیا اختیار حذف برای همه داریم؟"""
        try:
            perms = await client.get_permissions(chat_id)
            if getattr(perms, "is_admin", False) or getattr(perms, "is_creator", False):
                return True
        except Exception:
            pass
        try:
            chat = await client.get_entity(chat_id)
            if getattr(chat, "creator", False):
                return True
        except Exception:
            pass
        return False

    @client.on(events.NewMessage(outgoing=True, pattern=r"^\.حذف\s+(\d+)\s*$"))
    async def delete_count_handler(event):
        try:
            if not await _is_self_enabled(session_id):
                await _reply(event, "🔴 سلف خاموش است.")
                return
            n = max(1, min(200, int(event.pattern_match.group(1))))
            chat_id = event.chat_id
            own_id = event.message.id
            ids = []
            async for m in client.iter_messages(chat_id, limit=n + 2):
                if m.id == own_id:
                    continue
                ids.append(m.id)
                if len(ids) >= n:
                    break
            try:
                await event.delete()
            except Exception:
                pass
            if not ids:
                return
            revoke = await _delete_perms(client, chat_id)
            try:
                await client.delete_messages(chat_id, ids, revoke=revoke)
            except Exception as e:
                logger.warning(f"delete {len(ids)} fail revoke={revoke}: {e}")
                try:
                    await client.delete_messages(chat_id, ids, revoke=True)
                    revoke = True
                except Exception as e2:
                    logger.warning(f"delete {len(ids)} fail: {e2}")
            logger.info(f"Deleted {len(ids)} messages chat={chat_id} revoke={revoke}")
        except Exception as e:
            logger.error(f"Delete count error: {e}")

    @client.on(events.NewMessage(outgoing=True, pattern=r"^\.حذف\s+پیام(?:\s*های)?\s+من\s*$"))
    async def delete_my_messages_handler(event):
        try:
            if not await _is_self_enabled(session_id):
                await _reply(event, "🔴 سلف خاموش است.")
                return
            import asyncio
            chat_id = event.chat_id
            own_id = event.message.id
            me = await client.get_me()
            ids = []
            async for m in client.iter_messages(chat_id, from_user=me, limit=1000):
                if m.id == own_id:
                    continue
                ids.append(m.id)
            try:
                await event.delete()
            except Exception:
                pass
            if not ids:
                return
            # پیام‌های خودم را برای همه پاک کن
            for i in range(0, len(ids), 100):
                chunk = ids[i:i + 100]
                try:
                    await client.delete_messages(chat_id, chunk, revoke=True)
                except Exception as e:
                    logger.warning(f"delete my chunk fail: {e}")
                await asyncio.sleep(0.4)
            logger.info(f"Deleted my {len(ids)} messages chat={chat_id}")
        except Exception as e:
            logger.error(f"Delete my messages error: {e}")

    # ========== Quick replies in private chats (پاسخ سریع پیوی) ==========
    @client.on(events.NewMessage(outgoing=True, pattern=r"^\.پاسخ\s+سریع(?:\s+(.*))?$"))
    async def quick_reply_cmd(event):
        """«.پاسخ سریع سلام | سلام چطوری» / «.پاسخ سریع» / «.پاسخ سریع حذف سلام»"""
        try:
            if not await _is_self_enabled(session_id):
                await _reply(event, "🔴 سلف خاموش است.")
                return
            import json
            st = await db.get_session_settings(session_id)
            try:
                rules = json.loads(st.get("quick_replies") or "[]")
                if not isinstance(rules, list):
                    rules = []
            except Exception:
                rules = []
            arg = (event.pattern_match.group(1) or "").strip()

            if not arg:
                if not rules:
                    await _reply(event, "⚡ **پاسخ سریع پیوی**\nهنوز چیزی تنظیم نشده.\nافزودن: `.پاسخ سریع کلمه | جواب`")
                    return
                lines = ["⚡ **پاسخ سریع‌های پیوی**", "━━━━━━━━━━━━━━━━"]
                for i, r in enumerate(rules, 1):
                    lines.append(f"{i}. «{r.get('t')}» → {r.get('a')}")
                lines.append("")
                lines.append("حذف: `.پاسخ سریع حذف کلمه`")
                await _reply(event, "\n".join(lines))
                return

            if arg.startswith("حذف "):
                key = arg[4:].strip().lower()
                new_rules = [r for r in rules if (r.get("t") or "").strip().lower() != key]
                await db.update_session_settings(
                    session_id, quick_replies=json.dumps(new_rules, ensure_ascii=False)
                )
                await _reply(event, f"🗑 «{key}» حذف شد." if len(new_rules) < len(rules) else "پیدا نشد.")
                return

            if "|" not in arg:
                await _reply(event, "فرمت: `.پاسخ سریع کلمه | جواب`")
                return
            trigger, answer = [x.strip() for x in arg.split("|", 1)]
            if not trigger or not answer:
                await _reply(event, "فرمت: `.پاسخ سریع کلمه | جواب`")
                return
            rules = [r for r in rules if (r.get("t") or "").strip().lower() != trigger.lower()]
            rules.append({"t": trigger, "a": answer})
            await db.update_session_settings(
                session_id, quick_replies=json.dumps(rules, ensure_ascii=False)
            )
            await _reply(event, f"✅ پاسخ سریع ثبت شد:\n«{trigger}» → {answer}")
        except Exception as e:
            logger.error(f"Quick reply command error: {e}")

    @client.on(events.NewMessage(incoming=True))
    async def quick_reply_handler(event):
        """پیوی: هر کس دقیقاً همان کلمه را نوشت، سلف درجا جواب می‌دهد."""
        try:
            if not await _is_self_enabled(session_id):
                return
            if not event.is_private:
                return
            if event.message.out:
                return
            sender = await event.get_sender()
            if sender is None or getattr(sender, "bot", False):
                return
            text = (event.raw_text or "").strip()
            if not text:
                return
            import json
            st = await db.get_session_settings(session_id)
            try:
                rules = json.loads(st.get("quick_replies") or "[]")
                if not isinstance(rules, list):
                    rules = []
            except Exception:
                rules = []
            low = text.lower()
            for r in rules:
                trig = (r.get("t") or "").strip()
                if not trig:
                    continue
                if low == trig.lower():
                    ans = (r.get("a") or "").strip()
                    if ans:
                        await event.reply(ans)
                        logger.info(f"Quick reply «{trig}» in chat={event.chat_id}")
                    return
        except Exception as e:
            logger.error(f"Quick reply handler error: {e}")

    # ========== Auto commenter for a channel (کامنت‌گذار کانال) ==========
    @client.on(events.NewMessage(incoming=True))
    async def auto_comment_handler(event):
        try:
            if not await _is_self_enabled(session_id):
                return
            if not event.is_channel:
                return
            st = await db.get_session_settings(session_id)
            if not int(st.get("comment_enabled") or 0):
                return
            target = (st.get("comment_channel") or "").strip()
            comment_text = (st.get("comment_text") or "").strip()
            if not target or not comment_text:
                return
            chat = await event.get_chat()
            if chat is None:
                return
            from telethon import utils as tl_utils
            want = target
            if want.startswith("https://t.me/"):
                want = want.rstrip("/").split("/")[-1]
            elif want.startswith("t.me/"):
                want = want.split("/")[-1]
            if want.startswith("@"):
                want = want[1:]
            try:
                chat_peer = tl_utils.get_peer_id(chat)
            except Exception:
                chat_peer = getattr(chat, "id", None)
            matched = False
            if want.lstrip("-").isdigit():
                matched = str(chat_peer) == want or str(getattr(chat, "id", "")) == want.lstrip("-")
            else:
                uname = (getattr(chat, "username", None) or "").lower()
                matched = bool(uname and uname == want.lower())
                if not matched:
                    try:
                        ent = await client.get_entity(want)
                        matched = getattr(ent, "id", None) == getattr(chat, "id", None)
                    except Exception:
                        matched = False
            if not matched:
                return
            import asyncio
            import random as _random
            from telethon.tl.functions.messages import GetDiscussionMessageRequest
            try:
                res = await client(GetDiscussionMessageRequest(peer=chat, msg_id=event.message.id))
            except Exception as e:
                logger.info(f"Auto comment: no discussion for post {event.message.id}: {e}")
                return
            dmsgs = getattr(res, "messages", None) or []
            if not dmsgs:
                logger.info(f"Auto comment: post {event.message.id} has no comments")
                return
            dmsg = dmsgs[0]
            variants = [v.strip() for v in comment_text.split("|") if v.strip()]
            text = _random.choice(variants) if variants else comment_text
            try:
                peer_id = tl_utils.get_peer_id(dmsg.peer_id)
            except Exception:
                peer_id = dmsg.peer_id

            # درجا به‌عنوان اولین کامنت؛ اگر عضو گروه بحث نیستیم، اول جوین می‌شویم
            try:
                await client.send_message(peer_id, text, reply_to=dmsg.id)
            except Exception as e:
                logger.info(f"Auto comment: first try failed ({e}); joining discussion chat")
                try:
                    from telethon.tl.functions.channels import JoinChannelRequest
                    await client(JoinChannelRequest(dmsg.peer_id))
                    await asyncio.sleep(1.0)
                except Exception as je:
                    logger.warning(f"Auto comment: join failed: {je}")
                await asyncio.sleep(0.5)
                await client.send_message(peer_id, text, reply_to=dmsg.id)
            logger.success(f"Auto comment sent on post {event.message.id}: {text!r}")
        except Exception as e:
            logger.error(f"Auto comment error: {e}")

    # ========== TTL Media Save (ذخیره تایمی) ==========
    @client.on(events.NewMessage(incoming=True))
    async def ttl_media_handler(event):
        try:
            if not await _is_self_enabled(session_id):
                return
            st = await db.get_session_settings(session_id)
            if not st.get("ttl_save_enabled"):
                return
            scope = st.get("ttl_save_scope") or "private"
            # Currently only private
            if scope != "private" and scope != "all":
                return
            if not event.is_private:
                return
            msg = event.message
            if not msg or not msg.media:
                return
            # Check TTL
            ttl = None
            media = msg.media
            if hasattr(media, "ttl_seconds") and media.ttl_seconds:
                ttl = media.ttl_seconds
            # Also check photo/document attributes
            if ttl is None and hasattr(media, "photo") and getattr(media.photo, "ttl_seconds", None):
                ttl = media.photo.ttl_seconds
            if not ttl:
                return

            # Download without forcing read if possible
            import io
            from telethon.tl.types import MessageMediaPhoto, MessageMediaDocument

            sender = await event.get_sender()
            sender_name = getattr(sender, "first_name", None) or getattr(sender, "title", None) or "ناشناس"
            sender_uname = f"@{sender.username}" if getattr(sender, "username", None) else ""
            sender_id = getattr(sender, "id", 0)

            file_bytes = await client.download_media(msg, file=bytes)
            if not file_bytes:
                logger.warning("TTL media download returned empty")
                return

            caption = (
                f"⏳ رسانه موقت ذخیره شد\n"
                f"فرستنده: {sender_name} {sender_uname}\n"
                f"آیدی: `{sender_id}`\n"
                f"TTL: {ttl} ثانیه\n"
                f"چت: پیوی"
            )

            from io import BytesIO
            is_photo = isinstance(media, MessageMediaPhoto) or (
                hasattr(media, "photo") and media.photo is not None
            )
            bio = BytesIO(file_bytes)
            bio.name = f"ttl_{msg.id}.jpg" if is_photo else f"ttl_{msg.id}.mp4"

            await client.send_file("me", bio, caption=caption, force_document=False)
            logger.info(f"TTL media saved from {sender_id} ttl={ttl}s session={session_id} photo={is_photo}")
        except Exception as e:
            logger.error(f"TTL save error: {e}")

    # ========== Delete-chat backup (پیام‌های پاک‌شده → پیام‌های ذخیره‌شده) ==========
    from collections import OrderedDict as _OrderedDict
    _delchat_cache = _OrderedDict()   # (chat_id, msg_id) -> Message

    @client.on(events.NewMessage(incoming=True))
    async def delchat_seen_handler(event):
        try:
            if not event.is_private:
                return
            st = await db.get_session_settings(session_id)
            if not int(st.get("delchat_private") or 0):
                return
            msg = event.message
            if not msg:
                return
            _delchat_cache[(int(event.chat_id), int(msg.id))] = msg
            while len(_delchat_cache) > 400:
                _delchat_cache.popitem(last=False)
        except Exception as e:
            logger.debug(f"delchat seen: {e}")

    @client.on(events.MessageDeleted())
    async def delchat_deleted_handler(event):
        try:
            st = await db.get_session_settings(session_id)
            if not (int(st.get("delchat_private") or 0) or int(st.get("delchat_group") or 0)
                    or int(st.get("delchat_channel") or 0)):
                return
            ids = list(getattr(event, "deleted_ids", None) or [])
            if not ids:
                return
            chat_id = getattr(event, "chat_id", None)
            for mid in ids:
                msg = _delchat_cache.pop((int(chat_id), int(mid)), None) if chat_id is not None else None
                if msg is None:
                    for k in list(_delchat_cache.keys()):
                        if k[1] == int(mid):
                            msg = _delchat_cache.pop(k, None)
                            break
                if not msg:
                    continue
                try:
                    # کپی کامل پیام (متن، عکس، فایل، ویدیو، ...) در Saved Messages
                    await client.send_message("me", msg)
                    logger.info(f"delchat: deleted message {mid} saved to Saved Messages")
                except Exception as e1:
                    logger.warning(f"delchat copy failed: {e1}")
                    try:
                        txt = (msg.message or "").strip()
                        if txt:
                            await client.send_message("me", txt)
                        else:
                            await client.send_message("me", "🗑 پیام پاک‌شده (رسانه ذخیره نشد)")
                    except Exception as e2:
                        logger.warning(f"delchat fallback save failed: {e2}")
        except Exception as e:
            logger.error(f"delchat delete handler: {e}")

    def _normalize_catch_text(text: str) -> str:
        """Fold stylized unicode (small-caps, math letters) toward plain ascii lowercase."""
        import unicodedata
        if not text:
            return ""
        # Explicit small-capital / phonetic map (marketplace uses these a lot)
        small_caps = {
            "ᴀ": "a", "ʙ": "b", "ᴄ": "c", "ᴅ": "d", "ᴇ": "e", "ꜰ": "f", "ɢ": "g",
            "ʜ": "h", "ɪ": "i", "ᴊ": "j", "ᴋ": "k", "ʟ": "l", "ᴍ": "m", "ɴ": "n",
            "ᴏ": "o", "ᴘ": "p", "ǫ": "q", "ʀ": "r", "ꜱ": "s", "ᴛ": "t", "ᴜ": "u",
            "ᴠ": "v", "ᴡ": "w", "x": "x", "ʏ": "y", "ᴢ": "z",
            "ɑ": "a", "ɓ": "b", "ɔ": "o", "ɖ": "d", "ɛ": "e", "ʃ": "s", "ʒ": "z",
        }
        out = []
        for ch in text:
            if ch in small_caps:
                out.append(small_caps[ch])
                continue
            o = ord(ch)
            # Mathematical Alphanumeric Symbols
            if 0x1D400 <= o <= 0x1D7FF:
                decomp = unicodedata.normalize("NFKD", ch)
                out.append(decomp)
            else:
                out.append(ch)
        s = "".join(out)
        s = unicodedata.normalize("NFKD", s)
        s = "".join(c for c in s if not unicodedata.combining(c))
        return s.lower()

    def _is_not_in_records(text: str) -> bool:
        if not text:
            return False
        # Fast path on raw text
        raw_l = text.lower()
        if "not in my records" in raw_l or "not in records" in raw_l:
            return True
        if "❔" in text and ("drop" in raw_l or "record" in raw_l or "ᴅʀᴏᴘ" in text or "ʀᴇᴄᴏʀᴅ" in text):
            return True
        n = _normalize_catch_text(text)
        if "not in my records" in n or "not in records" in n:
            return True
        if "this drop is not" in n and "record" in n:
            return True
        # stylized leftovers
        if "drop" in n and "record" in n and ("not" in n or "isnt" in n or "isn't" in n):
            return True
        return False

    async def _parse_catch_name(text: str):
        import re
        if not text:
            return None
        # Never treat marketplace error as a character name
        if _is_not_in_records(text):
            return None
        if CATCHER_NOT_IN_RECORDS in text.lower():
            return None
        catches = re.findall(r"`?/catch\s+([^`\n]+)`?", text, re.IGNORECASE)
        if not catches:
            catches = re.findall(r"/catch\s+(.+)", text, re.IGNORECASE)
        # Filter out catch lines that are actually errors
        cleaned = []
        for c in catches:
            c = c.strip()
            if _is_not_in_records(c):
                continue
            if "record" in c.lower() and "not" in c.lower():
                continue
            cleaned.append(c)
        catches = cleaned
        if not catches:
            for ln in (text.splitlines() or []):
                ln = ln.strip().lstrip("•").strip()
                if not ln or ln.startswith("/") or "Tap a line" in ln:
                    continue
                if "SPAWN" in ln.upper() or "HAREM" in ln.upper():
                    continue
                if _is_not_in_records(ln):
                    continue
                if len(ln) > 2 and any(c.isalpha() for c in ln):
                    catches.append(ln)
        if not catches:
            return None
        name = max((c.strip() for c in catches), key=len).strip("` *•-")
        if _is_not_in_records(name):
            return None
        return name


    def _parse_catch_quality(text: str):
        """Extract rarity/quality keyword from marketplace response (emoji-agnostic)."""
        if not text:
            return None
        import re
        qualities = [
            "CrossVerse", "Cataphract", "SUPREME", "Supreme", "Divine", "Mystical",
            "Legendary", "Uncommon", "Common", "Rare",
        ]
        for ln in (text.splitlines() or [text]):
            ln_plain = ln.strip()
            if not ln_plain or "/catch" in ln_plain.lower():
                continue
            for q in qualities:
                if re.search(rf"(?i)(?<![a-z]){re.escape(q)}(?![a-z])", ln_plain):
                    return "SUPREME" if q.lower() == "supreme" else q
        for q in qualities:
            if re.search(rf"(?i)(?<![a-z]){re.escape(q)}(?![a-z])", text):
                return "SUPREME" if q.lower() == "supreme" else q
        return None

    def _quality_from_emoji(msg, mapping: dict):
        """Read the custom-emoji id of the first entity and map it to a quality."""
        try:
            entities = getattr(msg, "entities", None) or []
            for ent in entities:
                doc_id = getattr(ent, "document_id", None)
                if doc_id and int(doc_id) in mapping:
                    return mapping[int(doc_id)]
            for ent in (getattr(getattr(msg, "photo", None), "entities", None) or []):
                doc_id = getattr(ent, "document_id", None)
                if doc_id and int(doc_id) in mapping:
                    return mapping[int(doc_id)]
        except Exception as e:
            logger.debug(f"quality emoji parse: {e}")
        return None

    async def _identify_character_name(client, event_message, use_second_bot: bool = True,
                                       spawn_quality=None):
        """کیفیت از پیام اسپاونِ Character_Catcher_Bot خوانده می‌شود؛ اگر معلوم بود مستقیم
        از ربات دوم اسم گرفته می‌شود، وگرنه ربات اول (مارکت) امتحان می‌شود.
        Returns dict {name, quality, source} or None. source: market|fallback
        """
        import asyncio

        async def _try_bot(bot_username: str, wait_seconds: float = 5.0, mapping=None):
            mapping = mapping or CATCHER_QUALITY_EMOJI
            try:
                bot_ent = await client.get_entity(bot_username)
            except Exception as e:
                logger.error(f"Cannot resolve identify bot: {e}")
                return None
            forwarded = await client.forward_messages(bot_ent, event_message)
            if isinstance(forwarded, list):
                forwarded = forwarded[0] if forwarded else None
            if not forwarded:
                return None
            for _ in range(int(wait_seconds * 2)):
                await asyncio.sleep(0.5)
                async for m in client.iter_messages(bot_ent, limit=8):
                    if m.out:
                        continue
                    txt = m.message or ""
                    if not txt:
                        continue
                    if m.date and forwarded.date and m.date < forwarded.date:
                        continue
                    if _is_not_in_records(txt) or CATCHER_NOT_IN_RECORDS in txt.lower():
                        return {"error": "not_in_records", "text": txt}
                    if "/catch" not in txt.lower() and (
                        "record" in _normalize_catch_text(txt) or "❔" in txt
                    ):
                        return {"error": "not_in_records", "text": txt}
                    name = await _parse_catch_name(txt)
                    if name:
                        if _is_not_in_records(name) or "record" in _normalize_catch_text(name) or "❔" in name:
                            return {"error": "not_in_records", "text": txt}
                        quality = (_quality_from_emoji(m, mapping)
                                   or _parse_catch_quality(txt))
                        return {"name": name, "quality": quality, "text": txt}
            return None

        # کیفیت از پیام اسپاون معلوم است → اسم را از ربات دوم می‌گیریم
        if spawn_quality and use_second_bot and CATCHER_FALLBACK_BOT and \
                CATCHER_FALLBACK_BOT.lower() != MARKETPLACE_BOT_USERNAME.lower():
            try:
                res_second = await _try_bot(CATCHER_FALLBACK_BOT, 6.0, CATCHER_QUALITY_EMOJI_SECOND)
            except Exception as e:
                logger.warning(f"Catcher: second bot error: {e}")
                res_second = None
            if res_second and not res_second.get("error") and res_second.get("name"):
                return {"name": res_second["name"], "quality": spawn_quality, "source": "fallback"}
            logger.info("Catcher: second bot gave no name → trying market")

        res = await _try_bot(MARKETPLACE_BOT_USERNAME, 5.0)
        if res and not res.get("error") and res.get("name") and (res.get("quality") or spawn_quality):
            return {"name": res["name"], "quality": res.get("quality") or spawn_quality,
                    "source": "market"}

        # No usable market result → third bot (no quality required)
        if res and res.get("error") == "not_in_records":
            logger.info("Catcher: market not in records → fallback")
        elif res and res.get("name") and not res.get("quality"):
            logger.info("Catcher: market name without quality → fallback")
        else:
            logger.info("Catcher: market empty/timeout → fallback")

        if use_second_bot and CATCHER_FALLBACK_BOT and CATCHER_FALLBACK_BOT.lower() != MARKETPLACE_BOT_USERNAME.lower():
            logger.info("Catcher: trying ربات دوم")
            res2 = await _try_bot(CATCHER_FALLBACK_BOT, 5.0, CATCHER_QUALITY_EMOJI_SECOND)
            if res2 and not res2.get("error") and res2.get("name"):
                # ربات دوم کیفیت خودش را دارد و جداگانه فیلتر می‌شود
                return {"name": res2["name"], "quality": res2.get("quality"),
                        "source": "fallback"}
            if res2 and res2.get("text"):
                name = await _parse_catch_name(res2["text"])
                if name and not _is_not_in_records(name):
                    return {"name": name, "quality": _parse_catch_quality(res2["text"]),
                            "source": "fallback"}

        return None

    # ========== Catcher auto-catch ==========
    @client.on(events.NewMessage(incoming=True))
    async def catcher_handler(event):
        try:
            if not await _is_self_enabled(session_id):
                return
            if event.message.fwd_from:
                return

            sender = await event.get_sender()
            if not sender:
                return
            uname = (getattr(sender, "username", None) or "").lower()
            if uname != CATCHER_BOT_USERNAME.lower():
                return
            if not event.message.media:
                return

            caption = (event.message.message or event.raw_text or "") or ""
            caption_up = caption.upper()
            if not any(m in caption_up for m in CATCHER_SPAWN_MARKERS) and "/catch" not in caption.lower():
                if "SPAWN" not in caption_up and "CHARACTER" not in caption_up and "HAREM" not in caption_up:
                    return

            chat_id = event.chat_id
            tasks = await db.get_active_game_tasks(session_id)
            active = any(
                t["game_type"] == "catcher" and t["chat_id"] == chat_id and t["is_active"]
                for t in tasks
            )
            if not active:
                return
            if not await db.get_game_switch(session_id, "catcher"):
                return

            logger.info(f"Catcher spawn detected chat={chat_id} session={session_id}")
            # کیفیت را از خودِ پیام اسپاون (ایموجی پریمیومِ ربات کچر) می‌خوانیم
            spawn_quality = None
            try:
                spawn_quality = (_quality_from_emoji(event.message, CATCHER_QUALITY_EMOJI)
                                 or _parse_catch_quality(caption))
            except Exception as qerr:
                logger.debug(f"spawn quality parse: {qerr}")
            if spawn_quality:
                import json as _json
                st_q = await db.get_session_settings(session_id)
                try:
                    qmap = _json.loads(st_q.get("catcher_qualities") or "{}")
                except Exception:
                    qmap = {}
                if qmap and not qmap.get(spawn_quality, 1):
                    logger.info(f"Catcher: spawn quality {spawn_quality} is off → skip")
                    return
                logger.info(f"Catcher: spawn quality = {spawn_quality}")

            st_catch = await db.get_session_settings(session_id)
            sec_raw = st_catch.get("catcher_second_bot")
            use_second_bot = bool(int(sec_raw)) if sec_raw is not None else True
            result = await _identify_character_name(
                client, event.message, use_second_bot, spawn_quality=spawn_quality
            )
            if not result or not isinstance(result, dict) or not result.get("name"):
                # backward compat if string returned
                if isinstance(result, str) and result:
                    result = {"name": result, "quality": None, "source": "market"}
                else:
                    logger.warning("Catcher: could not identify character name")
                    return
            name = result["name"]
            source = result.get("source") or "market"
            quality = result.get("quality")
            norm = _normalize_catch_text(name)
            if (
                _is_not_in_records(name)
                or "record" in norm
                or "❔" in name
                or name.strip() in ("__NOT_IN_RECORDS__",)
            ):
                logger.warning(f"Catcher refused error-like name: {name!r}")
                return
            clean = name.strip()
            if clean.lower().startswith("/catch"):
                clean = clean[6:].strip()
            if not clean or _is_not_in_records(clean) or "record" in _normalize_catch_text(clean):
                logger.warning(f"Catcher refused cleaned name: {clean!r}")
                return

            # Quality filter — کیفیتِ پیام اسپاون با لیست اصلی سنجیده می‌شود؛
            # وگرنه هر ربات فهرست خودش را دارد تا با هم قاطی نشوند.
            import json
            st = await db.get_session_settings(session_id)
            if spawn_quality:
                field = "catcher_qualities"
            else:
                field = ("catcher_qualities_second" if source == "fallback"
                         else "catcher_qualities")
            quality = quality or spawn_quality
            try:
                quals = json.loads(st.get(field) or "{}")
            except Exception:
                quals = {}
            for q in CATCHER_ALL_QUALITIES:
                if q not in quals:
                    quals[q] = 1
            if not quality:
                logger.info(f"Catcher: {source} result without quality → skip")
                return
            if not quals.get(quality):
                logger.info(f"Catcher: quality {quality} disabled → skip (source={source})")
                return

            # Human-like random delay: VIP 4–7.5s, normal 6–10s.
            # هر اکانت پنجرهٔ زمانی تصادفی خودش را دارد تا با اکانت دیگر یکی نشود.
            import asyncio
            is_vip = False
            try:
                sess_row = await db.get_session_by_id(session_id)
                owner_id = (sess_row or {}).get("owner_id")
                if owner_id:
                    is_vip = await db.is_subscription_active(int(owner_id))
            except Exception:
                pass

            delay = _catcher_delay(session_id, is_vip)
            await asyncio.sleep(delay)

            reply_text = f"/catch {clean}"
            await client.send_message(chat_id, reply_text, reply_to=event.message.id)
            logger.success(
                f"Catcher replied '{reply_text}' chat={chat_id} source={source} "
                f"quality={quality} delay={delay}s vip={is_vip}"
            )

        except Exception as e:
            logger.error(f"Catcher handler error: {e}")


    # ========== Auto message style (edit outgoing plain text) ==========
    @client.on(events.NewMessage(outgoing=True))
    async def auto_style_handler(event):
        try:
            if not await _is_self_enabled(session_id):
                return
            # Only plain text messages without media
            if event.message.media:
                return
            raw = (event.raw_text or event.message.message or "")
            if not raw or not raw.strip():
                return
            # Skip commands / panel / game activations
            s = raw.strip()
            if s.startswith(".") or s.startswith("/"):
                return
            # Skip if already has entities (user formatted manually)
            if event.message.entities:
                return
            st = await db.get_session_settings(session_id)
            styles = []
            if st.get("msg_style_bold"):
                styles.append("bold")
            if st.get("msg_style_italic"):
                styles.append("italic")
            if st.get("msg_style_underline"):
                styles.append("underline")
            if st.get("msg_style_strike"):
                styles.append("strike")
            if st.get("msg_style_spoiler"):
                styles.append("spoiler")
            if st.get("msg_style_quote"):
                styles.append("quote")
            if not styles:
                return

            # Build nested Markdown-like formatting via Telethon entities
            from telethon.tl.types import (
                MessageEntityBold,
                MessageEntityItalic,
                MessageEntityUnderline,
                MessageEntityStrike,
                MessageEntitySpoiler,
                MessageEntityBlockquote,
            )
            # For UTF-16 length used by Telegram entities
            def utf16_len(s: str) -> int:
                return len(s.encode("utf-16-le")) // 2

            length = utf16_len(raw)
            entities = []
            for st_name in styles:
                if st_name == "bold":
                    entities.append(MessageEntityBold(offset=0, length=length))
                elif st_name == "italic":
                    entities.append(MessageEntityItalic(offset=0, length=length))
                elif st_name == "underline":
                    entities.append(MessageEntityUnderline(offset=0, length=length))
                elif st_name == "strike":
                    entities.append(MessageEntityStrike(offset=0, length=length))
                elif st_name == "spoiler":
                    entities.append(MessageEntitySpoiler(offset=0, length=length))
                elif st_name == "quote":
                    entities.append(MessageEntityBlockquote(offset=0, length=length))
            if not entities:
                return
            await client.edit_message(event.chat_id, event.message.id, text=raw, formatting_entities=entities)
        except Exception as e:
            logger.debug(f"auto_style skip: {e}")

    # ========== Piu auto-revenge (all groups) ==========
    PIU_CMDS = ("شلیک", "بنگ بنگ", "پیو پیو", "بنگ‌بنگ", "پیوپیو")

    @client.on(events.NewMessage(incoming=True))
    async def piu_revenge_handler(event):
        try:
            if not await _is_self_enabled(session_id):
                return
            st = await db.get_session_settings(session_id)
            if not int(st.get("piu_revenge") or 0):
                return
            # Must be a reply to our message
            if not event.is_reply:
                return
            reply_msg = await event.get_reply_message()
            if not reply_msg or not reply_msg.out:
                return
            text = (event.raw_text or event.message.message or "").strip()
            if not text:
                return
            # Normalize spaces
            norm = " ".join(text.split())
            matched = None
            for cmd in PIU_CMDS:
                if norm == cmd or norm.replace(" ", "") == cmd.replace(" ", ""):
                    matched = cmd
                    break
            if not matched:
                return
            # Reply with configured piu text (or default)
            shoot = st.get("piu_text") or "پیو پیو"
            await client.send_message(event.chat_id, shoot, reply_to=event.message.id)
            # Heal without reply
            await client.send_message(event.chat_id, "پیو هیل")
            logger.info(f"Piu revenge in chat={event.chat_id} vs msg={event.message.id}")
        except Exception as e:
            logger.error(f"piu revenge error: {e}")



    # ========== Notify Saved Messages when someone replies in game groups ==========
    @client.on(events.NewMessage(incoming=True))
    async def game_reply_notify(event):
        try:
            if not await _is_self_enabled(session_id):
                return
            if not event.is_group and not event.is_channel:
                return
            if not event.is_reply:
                return
            sender = await event.get_sender()
            if not sender or getattr(sender, "bot", False):
                return
            reply_msg = await event.get_reply_message()
            if not reply_msg or not reply_msg.out:
                return
            chat_id = event.chat_id
            tasks = await db.get_active_game_tasks(session_id)
            if not any(int(t["chat_id"]) == int(chat_id) and t.get("is_active") for t in tasks):
                return
            chat = await event.get_chat()
            title = getattr(chat, "title", None) or str(chat_id)
            uname = getattr(sender, "username", None)
            name = getattr(sender, "first_name", "") or ""
            if getattr(sender, "last_name", None):
                name = (name + " " + sender.last_name).strip()
            sender_line = name
            if uname:
                sender_line += f" (@{uname})"
            body = event.raw_text or event.message.message or ""
            if not body:
                if event.message.sticker:
                    body = "[استیکر]"
                elif event.message.photo:
                    body = "[عکس]"
                elif event.message.video:
                    body = "[ویدیو]"
                elif event.message.voice:
                    body = "[ویس]"
                elif event.message.document:
                    body = "[فایل]"
                else:
                    body = "[رسانه]"
            body = body[:500]
            link = ""
            try:
                if getattr(chat, "username", None):
                    link = f"https://t.me/{chat.username}/{event.message.id}"
                else:
                    cid = str(chat_id)
                    if cid.startswith("-100"):
                        cid = cid[4:]
                    link = f"https://t.me/c/{cid}/{event.message.id}"
            except Exception:
                link = ""
            lines = [
                "🔔 <b>ریپلای و منشن جدید</b>",
                "",
                f"فرستنده: {sender_line}",
                f"گروه: {title}",
                f"پیام: {body}",
            ]
            if link:
                lines.append(f"لینک: {link}")
            await client.send_message("me", "\n".join(lines))
        except Exception as e:
            logger.debug(f"game_reply_notify: {e}")



    # ========== Chico spouse affection (reactive) ==========
    @client.on(events.NewMessage(incoming=True))
    async def chico_spouse_handler(event):
        try:
            if not await _is_self_enabled(session_id):
                return
            if not event.is_group and not event.is_channel:
                return
            st = await db.get_session_settings(session_id)
            if not int(st.get("chico_spouse_enabled") or 0):
                return
            spouse_id = int(st.get("chico_spouse_id") or 0)
            if not spouse_id:
                return
            sender = await event.get_sender()
            if not sender or getattr(sender, "bot", False):
                return
            if int(sender.id) != spouse_id:
                return
            chat_id = event.chat_id
            tasks = await db.get_active_game_tasks(session_id)
            if not any(
                t["game_type"] == "chico" and int(t["chat_id"]) == int(chat_id) and t.get("is_active")
                for t in tasks
            ):
                return
            if not await db.get_game_switch(session_id, "chico"):
                return
            import random
            text = st.get("chico_love_text") or "بوس"
            if text == "رندوم":
                text = random.choice(["بوس", "ماچ", "بغل", "های", "سلام"])
            await client.send_message(chat_id, text, reply_to=event.message.id)
        except Exception as e:
            logger.debug(f"chico spouse: {e}")


    logger.success(f"Userbot handlers registered for session {session_id}")
