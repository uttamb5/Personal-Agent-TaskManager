"""Terminal (CLI) interface for Uttam's Personal Agent.

Run:
    python -m interfaces.cli
"""

from __future__ import annotations

from typing import Any

from agent import PersonalAgent
import config


def confirm_in_terminal(tool_name: str, tool_input: dict[str, Any], preview: str) -> bool:
    """Prompt the user in the terminal before executing any write tool."""
    print("\n" + "=" * 60)
    print(f"CONFIRMATION REQUIRED for write tool: {tool_name}")
    print("-" * 60)
    print(preview)
    print("=" * 60)
    try:
        answer = input("Approve this action? [y/N]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return answer in {"y", "yes"}


def main() -> None:
    agent = PersonalAgent(confirm_fn=confirm_in_terminal)
    tool_names = ", ".join(sorted(agent.registry.keys()))
    print("Uttam's Personal Agent (CLI)")
    print(f"Model: {agent.model}")
    print(f"Loaded tools ({len(agent.registry)}): {tool_names}")
    if not config.ANTHROPIC_API_KEY:
        print(
            "NOTE: ANTHROPIC_API_KEY is not set in .env yet. "
            "Add it to .env when you are ready to run live requests."
        )
    print("Type 'exit' to quit, or 'reset' to clear conversation history.\n")

    while True:
        try:
            user_input = input("You> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting.")
            break

        if not user_input:
            continue
        if user_input.lower() in {"exit", "quit"}:
            print("Goodbye.")
            break
        if user_input.lower() == "reset":
            agent.reset()
            print("Conversation cleared.\n")
            continue

        try:
            reply = agent.run(user_input)
        except Exception as exc:
            reply = f"Error: {exc}"
        print(f"\nAgent> {reply}\n")


if __name__ == "__main__":
    main()
