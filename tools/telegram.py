"""Telegram notification tool: telegram_send.

Locked strictly to config.TELEGRAM_ALLOWED_USER_ID so the agent can only
message the owner.
"""

from __future__ import annotations

import asyncio
from typing import Any

import config

SCHEMA = {
    "name": "telegram_send",
    "description": (
        "Send a message or alert to the user via their personal Telegram bot. "
        "Requires user confirmation before executing."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "text": {
                "type": "string",
                "description": "Message text to send.",
            }
        },
        "required": ["text"],
    },
}

WRITES = True


def _validate_config() -> tuple[str, int]:
    if not config.TELEGRAM_BOT_TOKEN:
        raise ValueError("TELEGRAM_BOT_TOKEN is not configured in .env.")
    if config.TELEGRAM_ALLOWED_USER_ID is None:
        raise ValueError("TELEGRAM_ALLOWED_USER_ID is not configured in .env.")
    return config.TELEGRAM_BOT_TOKEN, config.TELEGRAM_ALLOWED_USER_ID


def preview(text: str) -> str:
    return f"  Send Telegram message to allowed user ID: {config.TELEGRAM_ALLOWED_USER_ID}\n  Message: {text}"


def run(text: str) -> dict[str, Any]:
    token, user_id = _validate_config()
    from telegram import Bot

    async def _send() -> int:
        bot = Bot(token=token)
        msg = await bot.send_message(chat_id=user_id, text=text)
        return msg.message_id

    message_id = asyncio.run(_send())
    return {"sent": True, "message_id": message_id, "chat_id": user_id}
