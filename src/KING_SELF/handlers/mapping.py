"""
Premium custom-emoji mapping wizard.
/mapping: receive a premium emoji (or emoji pack link), then map to ordinary emoji.
Supports single custom emoji and full custom-emoji packs via link.
"""
import html
import re
import unicodedata

from aiogram import Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder

from core.security import is_main_admin
from core.client import clients
from modules.premium_emoji import premium_emoji_middleware

router = Router(name="premium_emoji_mapping")


class MappingStates(StatesGroup):
    waiting_premium = State()
    waiting_choice = State()
    waiting_other = State()
    waiting_pack_confirm = State()


def _is_emoji_base(char: str) -> bool:
    cp = ord(char)
    return (
        0x1F000 <= cp <= 0x1FAFF
        or 0x2600 <= cp <= 0x27BF
        or 0x2300 <= cp <= 0x23FF
        or 0x2B00 <= cp <= 0x2BFF
        or cp in (0x00A9, 0x00AE, 0x203C, 0x2049, 0x2122, 0x2139, 0x3030, 0x303D, 0x3297, 0x3299)
    )


def _is_single_emoji(value: str) -> bool:
    value = value.strip()
    if not value or any(ch.isspace() for ch in value):
        return False

    clusters = 0
    join_next = False
    previous_regional = False
    for ch in value:
        cp = ord(ch)
        if ch == "\u200d":
            join_next = True
            continue
        if cp in (0xfe0e, 0xfe0f) or 0x1F3FB <= cp <= 0x1F3FF:
            continue
        if unicodedata.combining(ch):
            continue
        if 0x1F1E6 <= cp <= 0x1F1FF:
            if not previous_regional:
                clusters += 1
                previous_regional = True
            else:
                previous_regional = False
            continue
        previous_regional = False
        if not _is_emoji_base(ch):
            return False
        if join_next:
            join_next = False
        else:
            clusters += 1
    return clusters == 1


def _utf16_slice(value: str, offset: int, length: int) -> str:
    raw = value.encode("utf-16-le")
    return raw[offset * 2:(offset + length) * 2].decode("utf-16-le", errors="ignore")


_PACK_LINK_RE = re.compile(
    r"(?:https?://)?t\.me/addemoji/([A-Za-z0-9_]+)|"
    r"(?:https?://)?t\.me/addstickers/([A-Za-z0-9_]+)",
    re.IGNORECASE,
)


def _extract_pack_short_name(text: str) -> str | None:
    text = (text or "").strip()
    m = _PACK_LINK_RE.search(text)
    if not m:
        return None
    return m.group(1) or m.group(2)


async def _fetch_pack_emojis(short_name: str) -> list[dict]:
    """
    Use any connected Telethon user client to resolve a custom emoji / sticker set.
    Returns list of {"document_id": str, "emoji": str}.
    """
    from telethon.tl.functions.messages import GetStickerSetRequest
    from telethon.tl.types import InputStickerSetShortName

    client = None
    for c in clients.user_clients.values():
        if c and c.is_connected():
            client = c
            break
    if client is None:
        raise RuntimeError("هیچ سشن فعالی برای خواندن پک وجود ندارد. ابتدا اکانت را وصل کنید.")

    result = await client(GetStickerSetRequest(
        stickerset=InputStickerSetShortName(short_name=short_name),
        hash=0,
    ))

    items = []
    # packs may be stickers or custom emoji
    documents = getattr(result, "documents", None) or []
    packs = getattr(result, "packs", None) or []

    # Map document_id -> emoji from packs
    doc_to_emoji: dict[int, str] = {}
    for pack in packs:
        emo = getattr(pack, "emoticon", None) or ""
        for did in getattr(pack, "documents", []) or []:
            doc_to_emoji[int(did)] = emo

    for doc in documents:
        did = int(doc.id)
        emoji = doc_to_emoji.get(did, "")
        # Prefer alt/attributes if present
        if not emoji:
            for attr in getattr(doc, "attributes", []) or []:
                alt = getattr(attr, "alt", None)
                if alt:
                    emoji = alt
                    break
        items.append({"document_id": str(did), "emoji": emoji or "❓"})
    return items


@router.message(Command("mapping"))
async def emoji_command(message: Message, state: FSMContext):
    if not message.from_user or not is_main_admin(message.from_user.id):
        return

    parts = (message.text or "").split(maxsplit=1)
    argument = parts[1].strip() if len(parts) > 1 else ""
    arg_lower = argument.lower()

    if arg_lower == "list":
        mappings = premium_emoji_middleware.mappings
        if not mappings:
            await message.answer("هنوز هیچ نگاشتی ثبت نشده است.")
            return
        lines = ["<b>📋 نگاشت‌های ایموجی پرمیوم</b>", ""]
        for normal, custom_id in mappings.items():
            lines.append(f"{html.escape(normal)}  →  <code>{html.escape(custom_id)}</code>")
        await message.answer("\n".join(lines))
        return

    if arg_lower == "cancel":
        await state.clear()
        await message.answer("عملیات نگاشت لغو شد.")
        return

    # Direct pack link as argument
    short_name = _extract_pack_short_name(argument) if argument else None
    if short_name:
        await state.clear()
        try:
            items = await _fetch_pack_emojis(short_name)
        except Exception as e:
            await message.answer(f"❌ خواندن پک ناموفق بود:\n<code>{html.escape(str(e))}</code>")
            return
        if not items:
            await message.answer("❌ هیچ ایموجی‌ای در این پک پیدا نشد.")
            return
        await state.update_data(pack_items=items, pack_name=short_name)
        await state.set_state(MappingStates.waiting_pack_confirm)
        preview = " ".join((it["emoji"] or "❓") for it in items[:30])
        more = f"\n… و {len(items) - 30} مورد دیگر" if len(items) > 30 else ""
        builder = InlineKeyboardBuilder()
        builder.button(text=f"✅ پرمیوم کردن همه ({len(items)})", callback_data="emoji:pack_all", style="success")
        builder.button(text="❌ انصراف", callback_data="emoji:pack_cancel", style="danger")
        builder.adjust(1)
        await message.answer(
            f"<b>📦 پک:</b> <code>{html.escape(short_name)}</code>\n"
            f"تعداد ایموجی: <b>{len(items)}</b>\n\n"
            f"{preview}{more}\n\n"
            "با زدن دکمه زیر، همهٔ ایموجی‌های پک به عنوان نگاشت پرمیوم ذخیره می‌شوند.",
            reply_markup=builder.as_markup(),
        )
        return

    await state.clear()
    await state.set_state(MappingStates.waiting_premium)
    await message.answer(
        "<b>✨ تنظیم ایموجی پرمیوم</b>\n\n"
        "یکی از این‌ها را بفرست:\n"
        "• یک <b>ایموجی پرمیوم</b> به‌تنهایی\n"
        "• لینک پک ایموجی مثل:\n"
        "<code>https://t.me/addemoji/PackName</code>\n\n"
        "برای لغو: <code>/mapping cancel</code>\n"
        "لیست نگاشت‌ها: <code>/mapping list</code>"
    )


@router.message(MappingStates.waiting_premium)
async def receive_premium_emoji(message: Message, state: FSMContext):
    if not message.from_user or not is_main_admin(message.from_user.id):
        await state.clear()
        return

    text_value = message.text or message.caption or ""

    # Pack link sent while waiting
    short_name = _extract_pack_short_name(text_value)
    if short_name:
        try:
            items = await _fetch_pack_emojis(short_name)
        except Exception as e:
            await message.answer(f"❌ خواندن پک ناموفق بود:\n<code>{html.escape(str(e))}</code>")
            return
        if not items:
            await message.answer("❌ هیچ ایموجی‌ای در این پک پیدا نشد.")
            return
        await state.update_data(pack_items=items, pack_name=short_name)
        await state.set_state(MappingStates.waiting_pack_confirm)
        preview = " ".join((it["emoji"] or "❓") for it in items[:30])
        more = f"\n… و {len(items) - 30} مورد دیگر" if len(items) > 30 else ""
        builder = InlineKeyboardBuilder()
        builder.button(text=f"✅ پرمیوم کردن همه ({len(items)})", callback_data="emoji:pack_all", style="success")
        builder.button(text="❌ انصراف", callback_data="emoji:pack_cancel", style="danger")
        builder.adjust(1)
        await message.answer(
            f"<b>📦 پک:</b> <code>{html.escape(short_name)}</code>\n"
            f"تعداد ایموجی: <b>{len(items)}</b>\n\n"
            f"{preview}{more}\n\n"
            "با زدن دکمه زیر، همهٔ ایموجی‌های پک به عنوان نگاشت پرمیوم ذخیره می‌شوند.",
            reply_markup=builder.as_markup(),
        )
        return

    custom_entities = [
        entity for entity in (message.entities or message.caption_entities or [])
        if getattr(entity.type, "value", entity.type) == "custom_emoji"
        and entity.custom_emoji_id
    ]
    if len(custom_entities) != 1:
        await message.answer(
            "❌ ایموجی پرمیوم یا لینک پک تشخیص داده نشد.\n"
            "فقط یک ایموجی پرمیوم به‌تنهایی یا لینک پک بفرست."
        )
        return

    entity = custom_entities[0]
    utf16_length = len(text_value.encode("utf-16-le")) // 2
    if entity.offset != 0 or entity.length != utf16_length:
        await message.answer("❌ ایموجی پرمیوم را به‌تنهایی و بدون متن اضافی بفرست.")
        return

    normal = _utf16_slice(text_value, entity.offset, entity.length)
    if not _is_single_emoji(normal):
        await message.answer("❌ ایموجی عادی متناظر از پیام قابل تشخیص نبود. یک ایموجی پرمیوم استاندارد بفرست.")
        return

    await state.update_data(premium_id=str(entity.custom_emoji_id), detected_normal=normal)
    await state.set_state(MappingStates.waiting_choice)

    builder = InlineKeyboardBuilder()
    builder.button(text=f"✅ انتخاب همین ایموجی {normal}", callback_data="emoji:same", style="success")
    builder.button(text="🔄 انتخاب ایموجی دیگر", callback_data="emoji:other", style="primary")
    builder.adjust(1)

    await message.answer(
        f"✅ شناسه پرمیوم دریافت شد: <code>{entity.custom_emoji_id}</code>\n"
        f"ایموجی عادی تشخیص‌داده‌شده: {html.escape(normal)}\n\n"
        "کدام گزینه را انتخاب می‌کنی؟",
        reply_markup=builder.as_markup(),
    )


@router.callback_query(lambda c: (c.data or "").startswith("emoji:"))
async def emoji_choice_callback(callback: CallbackQuery, state: FSMContext):
    if not callback.from_user or not is_main_admin(callback.from_user.id):
        await callback.answer("دسترسی ندارید.", show_alert=True)
        return

    data_cb = callback.data or ""
    current = await state.get_state()
    data = await state.get_data()

    # Pack bulk confirm
    if data_cb == "emoji:pack_cancel":
        await state.clear()
        if callback.message:
            await callback.message.edit_text("❌ نگاشت پک لغو شد.")
        await callback.answer()
        return

    if data_cb == "emoji:pack_all":
        items = data.get("pack_items") or []
        if not items:
            await callback.answer("اطلاعات پک منقضی شده؛ دوباره /mapping را اجرا کن.", show_alert=True)
            await state.clear()
            return
        added = 0
        for it in items:
            emoji = (it.get("emoji") or "").strip()
            doc_id = str(it.get("document_id") or "")
            if not emoji or not doc_id.isdigit():
                continue
            # Use first cluster of emoji as key when multi-character
            key = emoji
            await premium_emoji_middleware.add_mapping(key, doc_id)
            added += 1
        await state.clear()
        pack_name = data.get("pack_name") or "—"
        if callback.message:
            await callback.message.edit_text(
                f"✅ نگاشت پک ذخیره شد.\n\n"
                f"پک: <code>{html.escape(str(pack_name))}</code>\n"
                f"تعداد نگاشت ذخیره‌شده: <b>{added}</b>"
            )
        await callback.answer("پک پرمیوم شد.")
        return

    premium_id = data.get("premium_id")
    normal = data.get("detected_normal")
    if current != MappingStates.waiting_choice.state or not premium_id or not normal:
        await callback.answer("این فرایند منقضی شده؛ دوباره /mapping را اجرا کن.", show_alert=True)
        return

    if data_cb == "emoji:same":
        await premium_emoji_middleware.add_mapping(normal, premium_id)
        await state.clear()
        if callback.message:
            await callback.message.edit_text(
                "✅ نگاشت ذخیره شد.\n\n"
                f"ایموجی عادی: {html.escape(normal)}\n"
                f"شناسه پرمیوم: <code>{html.escape(str(premium_id))}</code>"
            )
        await callback.answer("نگاشت ذخیره شد.")
        return

    if data_cb == "emoji:other":
        await state.set_state(MappingStates.waiting_other)
        if callback.message:
            await callback.message.edit_text(
                "🔄 حالا ایموجی عادی دیگری را که می‌خواهی با این ایموجی پرمیوم جایگزین شود بفرست."
            )
        await callback.answer()
        return

    await callback.answer()


@router.message(MappingStates.waiting_other)
async def receive_other_normal_emoji(message: Message, state: FSMContext):
    if not message.from_user or not is_main_admin(message.from_user.id):
        await state.clear()
        return

    normal = (message.text or "").strip()
    if not _is_single_emoji(normal):
        await message.answer("❌ فقط یک ایموجی عادی بفرست؛ بدون متن یا فاصله.")
        return

    data = await state.get_data()
    premium_id = data.get("premium_id")
    if not premium_id:
        await state.clear()
        await message.answer("❌ اطلاعات ایموجی پرمیوم پیدا نشد. دوباره /mapping را اجرا کن.")
        return

    await premium_emoji_middleware.add_mapping(normal, premium_id)
    await state.clear()
    await message.answer(
        "✅ نگاشت با موفقیت ذخیره شد.\n\n"
        f"ایموجی عادی انتخابی: {html.escape(normal)}\n"
        f"شناسه پرمیوم: <code>{html.escape(str(premium_id))}</code>"
    )
