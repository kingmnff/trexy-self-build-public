"""
Premium custom-emoji mapping for outgoing bot messages, captions,
inline-query result content, and inline keyboard button icons.

Mappings live in global_settings and survive restarts. Notifications are excluded.
"""
import json
from typing import Dict

from aiogram import Bot
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.methods import TelegramMethod
from loguru import logger

from database.db import db

MAPPING_KEY = "premium_emoji_mappings"


class PremiumEmojiMiddleware(BaseRequestMiddleware):
    def __init__(self):
        self.mappings: Dict[str, str] = {}

    async def load(self):
        raw = await db.get_global(MAPPING_KEY, "{}")
        try:
            data = json.loads(raw or "{}")
            self.mappings = {
                str(emoji): str(custom_id)
                for emoji, custom_id in data.items()
                if emoji and str(custom_id).isdigit()
            }
        except (TypeError, ValueError):
            logger.exception("Could not load premium emoji mappings")
            self.mappings = {}
        logger.info("Loaded {} premium emoji mappings", len(self.mappings))

    async def save(self):
        await db.set_global(MAPPING_KEY, json.dumps(self.mappings, ensure_ascii=False))

    async def add_mapping(self, normal_emoji: str, custom_emoji_id: str):
        self.mappings[normal_emoji] = str(custom_emoji_id)
        await self.save()

    def _is_notification_text(self, value: str) -> bool:
        if not value:
            return False
        # Notifications must stay plain text (no premium emoji conversion).
        # The markers are kept narrow so normal panel texts that merely mention
        # «سشن» (like «وضعیت سشن») still get their premium emojis.
        markers = (
            "🔔", "سشن جدید وصل شد", "سشن قطع شد", "سشن جدید ساخته شد",
            "اعلان", "notification", "لینک سشن", "مدیریت این سشن",
        )
        return any(marker in value for marker in markers)

    def _convert_text(self, value: str) -> str:
        if not value or not self.mappings or self._is_notification_text(value):
            return value
        converted = value
        for emoji, custom_id in sorted(self.mappings.items(), key=lambda item: len(item[0]), reverse=True):
            converted = converted.replace(emoji, f'<tg-emoji emoji-id="{custom_id}">{emoji}</tg-emoji>')
        return converted

    def _convert_button_markup(self, markup):
        """Set Telegram's premium custom-emoji icon on matching inline buttons."""
        rows = getattr(markup, "inline_keyboard", None)
        if not rows or not self.mappings:
            return markup

        changed = False
        converted_rows = []
        ordered = sorted(self.mappings.items(), key=lambda item: len(item[0]), reverse=True)
        for row in rows:
            converted_row = []
            for button in row:
                if getattr(button, "icon_custom_emoji_id", None):
                    converted_row.append(button)
                    continue
                label = getattr(button, "text", "") or ""
                match = next(((emoji, cid) for emoji, cid in ordered if emoji in label), None)
                if match:
                    emoji, custom_id = match
                    # The premium icon appears before the label; avoid showing the ordinary duplicate.
                    new_label = label.replace(emoji, "", 1).strip() or "\u200b"
                    button = button.model_copy(update={
                        "text": new_label,
                        "icon_custom_emoji_id": str(custom_id),
                    })
                    changed = True
                converted_row.append(button)
            converted_rows.append(converted_row)

        return markup.model_copy(update={"inline_keyboard": converted_rows}) if changed else markup

    def _bind_keyboard_owner(self, method: TelegramMethod):
        """Bind direct private-chat inline keyboards to the user who received them."""
        chat_id = getattr(method, "chat_id", None)
        try:
            owner_id = int(chat_id)
        except (TypeError, ValueError):
            return method
        if owner_id <= 0:
            return method
        markup = getattr(method, "reply_markup", None)
        rows = getattr(markup, "inline_keyboard", None)
        if not rows:
            return method

        suffix = f":owner:{owner_id}"
        changed = False
        new_rows = []
        for row in rows:
            new_row = []
            for button in row:
                callback_data = getattr(button, "callback_data", None)
                if callback_data and ":owner:" not in callback_data:
                    candidate = callback_data + suffix
                    if len(candidate.encode("utf-8")) <= 64:
                        button = button.model_copy(update={"callback_data": candidate})
                        changed = True
                new_row.append(button)
            new_rows.append(new_row)
        if not changed:
            return method
        return method.model_copy(update={
            "reply_markup": markup.model_copy(update={"inline_keyboard": new_rows})
        })

    def _convert_inline_results(self, results):
        """Convert text and button icons nested in AnswerInlineQuery results (via mode)."""
        if not results:
            return results, False
        converted_results = []
        any_changed = False
        for result in results:
            updates = {}
            content = getattr(result, "input_message_content", None)
            message_text = getattr(content, "message_text", None) if content else None
            result_is_notification = isinstance(message_text, str) and self._is_notification_text(message_text)

            markup = getattr(result, "reply_markup", None)
            if markup and not result_is_notification:
                new_markup = self._convert_button_markup(markup)
                if new_markup is not markup:
                    updates["reply_markup"] = new_markup

            if content:
                content_updates = {}
                if (isinstance(message_text, str)
                        and not getattr(content, "entities", None)
                        and not result_is_notification):
                    parse_mode = getattr(content, "parse_mode", None)
                    if parse_mode is None or str(parse_mode).upper() in ("HTML", "PARSEMODE.HTML"):
                        converted_text = self._convert_text(message_text)
                        if converted_text != message_text:
                            content_updates["message_text"] = converted_text
                            content_updates["parse_mode"] = "HTML"
                if content_updates:
                    updates["input_message_content"] = content.model_copy(update=content_updates)

            if updates:
                result = result.model_copy(update=updates)
                any_changed = True
            converted_results.append(result)
        return converted_results, any_changed

    async def __call__(self, make_request, bot: Bot, method: TelegramMethod):
        outgoing_method = self._bind_keyboard_owner(method)
        if not self.mappings:
            return await make_request(bot, outgoing_method)

        top_text = getattr(outgoing_method, "text", None)
        top_caption = getattr(outgoing_method, "caption", None)
        is_notification = (
            isinstance(top_text, str) and self._is_notification_text(top_text)
        ) or (
            isinstance(top_caption, str) and self._is_notification_text(top_caption)
        )
        updates = {}

        if not is_notification:
            # Normal messages and captions.
            for field, entities_field in (("text", "entities"), ("caption", "caption_entities")):
                value = getattr(outgoing_method, field, None)
                if not isinstance(value, str) or not value or getattr(outgoing_method, entities_field, None):
                    continue
                parse_mode = getattr(outgoing_method, "parse_mode", None)
                if isinstance(parse_mode, str) and parse_mode.upper() not in ("HTML", "PARSEMODE.HTML"):
                    continue
                converted = self._convert_text(value)
                if converted != value:
                    updates[field] = converted
                    updates["parse_mode"] = "HTML"

            # Direct-message and edited-message keyboards.
            markup = getattr(outgoing_method, "reply_markup", None)
            if markup:
                converted_markup = self._convert_button_markup(markup)
                if converted_markup is not markup:
                    updates["reply_markup"] = converted_markup

            # Inline query results: both the selected message and its buttons.
            results = getattr(outgoing_method, "results", None)
            if results:
                converted_results, changed = self._convert_inline_results(results)
                if changed:
                    updates["results"] = converted_results

        if updates:
            outgoing_method = outgoing_method.model_copy(update=updates)
        return await make_request(bot, outgoing_method)


premium_emoji_middleware = PremiumEmojiMiddleware()
