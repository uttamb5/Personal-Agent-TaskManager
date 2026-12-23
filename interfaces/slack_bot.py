"""Slack bot interface (Phase 7) — Socket Mode, locked to allowed user/channels.

Run:
    python -m interfaces.slack_bot
"""

from __future__ import annotations

from agent import PersonalAgent
import config


def main() -> None:
    if not config.SLACK_BOT_TOKEN or not config.SLACK_APP_TOKEN:
        raise RuntimeError(
            "Set SLACK_BOT_TOKEN and SLACK_APP_TOKEN in .env before starting "
            "the Slack bot (see Uttam-Agent-ABOUT.md section 10)."
        )
    if not config.SLACK_ALLOWED_USER_ID:
        raise RuntimeError(
            "Set SLACK_ALLOWED_USER_ID in .env so the bot ignores other users."
        )

    from slack_bolt import App
    from slack_bolt.adapter.socket_mode import SocketModeHandler

    app = App(token=config.SLACK_BOT_TOKEN)
    # Write actions remain denied in Slack until interactive button approval is enabled.
    agent = PersonalAgent(confirm_fn=None)

    def _allowed(event: dict) -> bool:
        user_ok = event.get("user") == config.SLACK_ALLOWED_USER_ID
        channel = event.get("channel", "")
        channel_ok = (
            not config.SLACK_ALLOWED_CHANNEL_IDS
            or channel in config.SLACK_ALLOWED_CHANNEL_IDS
        )
        return user_ok and channel_ok

    @app.event("app_mention")
    def handle_mention(event: dict, say) -> None:
        if not _allowed(event):
            return
        text = event.get("text", "").strip()
        if not text:
            return
        try:
            reply = agent.run(text)
        except Exception as exc:
            reply = f"Error: {exc}"
        say(reply)

    print("Slack bot started (Socket Mode, read-only until confirmation UI is enabled).")
    SocketModeHandler(app, config.SLACK_APP_TOKEN).start()


if __name__ == "__main__":
    main()
