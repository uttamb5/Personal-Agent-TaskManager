"""Telegram bot interface (Phase 6) — long polling, locked to allowed user ID.

Built-in LLM-free commands (work even before ANTHROPIC_API_KEY is configured):
    /start, /help  — show available commands
    /tasks         — list current tasks from the Google Sheet
    /calendar      — show upcoming events (next 7 days)
    /emails        — list 5 most recent email subjects (last 3 days)

Free-form messages are routed through PersonalAgent (requires ANTHROPIC_API_KEY),
with write-tool actions paused until you reply YES.

Run:
    python -m interfaces.telegram_bot
"""

from __future__ import annotations

import asyncio
import concurrent.futures
from typing import Any

from agent import PersonalAgent
import config
from tools import calendar as calendar_tool
from tools import gmail as gmail_tool
from tools import log_tool_call
from tools import sheets as sheets_tool


def _is_authorized(user_id: int | None) -> bool:
    return (
        config.TELEGRAM_ALLOWED_USER_ID is not None
        and user_id == config.TELEGRAM_ALLOWED_USER_ID
    )


def format_tasks_message(data: dict[str, Any]) -> str:
    tasks = data.get("tasks", [])
    if not tasks:
        return "Your Tasks sheet currently has no tasks."
    lines = [f"Tasks ({len(tasks)}):"]
    for t in tasks[:25]:
        tid = t.get("Task ID", "?")
        title = t.get("Task", "(untitled)")
        status = t.get("Status", "")
        due = t.get("Due date") or t.get("Due Date") or "-"
        lines.append(f"• [{tid}] {title} — {status} (due {due})")
    if len(tasks) > 25:
        lines.append(f"...and {len(tasks) - 25} more.")
    return "\n".join(lines)


def format_calendar_message(data: dict[str, Any]) -> str:
    events = data.get("events", [])
    if not events:
        return "No upcoming events in the next 7 days."
    lines = [f"Upcoming events ({len(events)}):"]
    for ev in events:
        start = str(ev.get("start", "")).replace("T", " ")[:16]
        summary = ev.get("summary", "(no title)")
        lines.append(f"• [{start}] {summary}")
    return "\n".join(lines)


def format_emails_message(data: dict[str, Any]) -> str:
    messages = data.get("messages", [])
    if not messages:
        return "No recent emails found."
    lines = [f"Recent emails ({len(messages)}):"]
    for idx, msg in enumerate(messages, start=1):
        sender = msg.get("from", "unknown sender")
        subject = msg.get("subject", "(no subject)")
        lines.append(f"{idx}. {sender} — {subject}")
    return "\n".join(lines)


def main() -> None:
    if not config.TELEGRAM_BOT_TOKEN or config.TELEGRAM_ALLOWED_USER_ID is None:
        raise RuntimeError(
            "Set TELEGRAM_BOT_TOKEN and TELEGRAM_ALLOWED_USER_ID in .env before "
            "starting the Telegram bot (see Uttam-Agent-ABOUT.md section 10)."
        )

    from telegram import Update
    from telegram.ext import (
        ApplicationBuilder,
        CommandHandler,
        ContextTypes,
        MessageHandler,
        filters,
    )

    pending_confirmations: dict[int, concurrent.futures.Future[bool]] = {}
    agents: dict[int, PersonalAgent] = {}

    async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        message = update.effective_message
        if not user or not message or not _is_authorized(user.id):
            return
        mode_note = (
            "Free-form AI chat is enabled."
            if config.ANTHROPIC_API_KEY
            else "Free-form AI chat requires ANTHROPIC_API_KEY in .env."
        )
        await message.reply_text(
            "Uttam's Personal Agent is online.\n\n"
            "Commands:\n"
            "/tasks — list tasks from your Google Sheet\n"
            "/calendar — upcoming events (next 7 days)\n"
            "/emails — 5 most recent email subjects\n"
            "/help — show this message\n\n"
            f"{mode_note}"
        )

    async def cmd_tasks(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        message = update.effective_message
        if not user or not message or not _is_authorized(user.id):
            return
        try:
            data = await asyncio.to_thread(sheets_tool.sheets_read)
            log_tool_call("sheets_read", {"via": "telegram_cmd"}, outcome="ok")
            reply = format_tasks_message(data)
        except Exception as exc:
            log_tool_call("sheets_read", {"via": "telegram_cmd"}, outcome="error", error=str(exc))
            reply = f"Could not read Tasks sheet: {exc}"
        await message.reply_text(reply[:4000])

    async def cmd_calendar(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        message = update.effective_message
        if not user or not message or not _is_authorized(user.id):
            return
        try:
            data = await asyncio.to_thread(calendar_tool.run, 7, 10)
            log_tool_call("calendar_list", {"via": "telegram_cmd", "days_ahead": 7}, outcome="ok")
            reply = format_calendar_message(data)
        except Exception as exc:
            log_tool_call("calendar_list", {"via": "telegram_cmd"}, outcome="error", error=str(exc))
            reply = f"Could not read Calendar: {exc}"
        await message.reply_text(reply[:4000])

    async def cmd_emails(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        message = update.effective_message
        if not user or not message or not _is_authorized(user.id):
            return
        try:
            data = await asyncio.to_thread(gmail_tool.gmail_search, "newer_than:3d", 5)
            log_tool_call("gmail_search", {"via": "telegram_cmd", "max_results": 5}, outcome="ok")
            reply = format_emails_message(data)
        except Exception as exc:
            log_tool_call("gmail_search", {"via": "telegram_cmd"}, outcome="error", error=str(exc))
            reply = f"Could not read Gmail: {exc}"
        await message.reply_text(reply[:4000])

    async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        message = update.effective_message
        if not user or not message or not _is_authorized(user.id):
            return  # Silently ignore unauthorized senders

        text = (message.text or "").strip()
        if not text:
            return

        # Check if we are waiting for yes/no confirmation on a write tool
        pending = pending_confirmations.get(user.id)
        if pending and not pending.done():
            approved = text.lower() in {"y", "yes", "approve"}
            pending.set_result(approved)
            return

        if not config.ANTHROPIC_API_KEY:
            await message.reply_text(
                "Free-form chat needs ANTHROPIC_API_KEY in .env.\n"
                "Try /tasks, /calendar, or /emails right now!"
            )
            return

        chat_id = message.chat_id
        loop = asyncio.get_running_loop()

        def confirm_via_telegram(tool_name: str, tool_input: dict[str, Any], preview: str) -> bool:
            fut: concurrent.futures.Future[bool] = concurrent.futures.Future()
            pending_confirmations[user.id] = fut
            prompt = (
                f"CONFIRMATION REQUIRED: {tool_name}\n\n"
                f"{preview}\n\n"
                "Reply YES to approve or anything else to cancel."
            )
            asyncio.run_coroutine_threadsafe(
                context.bot.send_message(chat_id=chat_id, text=prompt),
                loop,
            )
            try:
                return fut.result(timeout=120)
            except Exception:
                return False
            finally:
                pending_confirmations.pop(user.id, None)

        agent = agents.setdefault(user.id, PersonalAgent(confirm_fn=confirm_via_telegram))
        try:
            reply = await asyncio.to_thread(agent.run, text)
        except Exception as exc:
            reply = f"Error: {exc}"
        await message.reply_text(reply[:4000])

    app = ApplicationBuilder().token(config.TELEGRAM_BOT_TOKEN).build()
    app.add_handler(CommandHandler(["start", "help"], cmd_help))
    app.add_handler(CommandHandler("tasks", cmd_tasks))
    app.add_handler(CommandHandler("calendar", cmd_calendar))
    app.add_handler(CommandHandler("emails", cmd_emails))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    print("Telegram bot started (long polling, locked to allowed user ID).")
    app.run_polling()


if __name__ == "__main__":
    main()
