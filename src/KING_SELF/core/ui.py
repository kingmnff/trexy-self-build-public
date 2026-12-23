"""Presentation-only helpers for Telegram inline keyboard buttons."""

from aiogram.types import InlineKeyboardButton as _TelegramInlineKeyboardButton


def InlineKeyboardButton(*args, **kwargs):
    """Create an inline button with semantic Telegram color.

    Rules (unless style is explicitly passed):
      - روشن / فعال / ✅  → success (green)
      - خاموش / متوقف / ❌ / حذف → danger (red)
      - غیرفعال / disabled → no style
      - otherwise → primary (blue)
    Pass style=False to force no color.
    """
    if kwargs.get("style") is False:
        kwargs.pop("style")
        return _TelegramInlineKeyboardButton(*args, **kwargs)

    label = str(kwargs.get("text", args[0] if args else ""))
    normalized = label.casefold()

    if "style" not in kwargs:
        # Explicit off / danger
        if any(k in normalized for k in (
            "خاموش", "حذف", "قطع", "انصراف", "بستن", "توقف", "غیرفعال",
            "❌", "🗑", "⏹", "🔴", "danger",
        )):
            # If also says روشن at start like "روشن | ..." leave to success check below
            if not normalized.strip().startswith("روشن") and "🟢" not in label:
                kwargs["style"] = "danger"
        # Explicit on / success
        if "style" not in kwargs and any(k in normalized for k in (
            "روشن", "فعال", "تأیید", "تایید", "شروع", "اجرا", "افزودن", "اتصال",
            "✅", "➕", "▶️", "🟢",
        )):
            kwargs["style"] = "success"
        # Disabled-looking
        if "style" not in kwargs and any(k in normalized for k in ("غیرفعال", "—", "قفل", "ندارد")):
            pass  # no style
        elif "style" not in kwargs:
            kwargs["style"] = "primary"

    return _TelegramInlineKeyboardButton(*args, **kwargs)
