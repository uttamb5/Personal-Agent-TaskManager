"""Unit tests for the agent skeleton (no API keys or Google tokens required)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import agent as agent_module
import auth as auth_module
import config
from tools import discover_tools, log_tool_call
from tools import sheets as sheets_tool


def test_tool_auto_discovery_registers_all_planned_tools() -> None:
    registry = discover_tools()
    expected = {
        "gmail_search",
        "gmail_read",
        "calendar_list",
        "docs_search",
        "docs_read",
        "sheets_read",
        "sheets_update",
        "telegram_send",
        "slack_read",
        "slack_post",
    }
    assert expected.issubset(registry.keys())
    assert registry["sheets_update"].writes is True
    assert registry["telegram_send"].writes is True
    assert registry["slack_post"].writes is True
    assert registry["gmail_search"].writes is False
    assert registry["gmail_read"].writes is False
    assert registry["calendar_list"].writes is False
    assert registry["docs_search"].writes is False
    assert registry["docs_read"].writes is False
    assert registry["sheets_read"].writes is False
    assert registry["slack_read"].writes is False


def test_audit_log_redacts_secrets(tmp_path: Path) -> None:
    log_file = tmp_path / "tool_calls.jsonl"
    log_tool_call(
        tool_name="sample",
        inputs={"query": "hello", "api_key": "secret-value", "nested": {"token": "abc"}},
        outcome="ok",
        log_file=log_file,
    )
    record = json.loads(log_file.read_text(encoding="utf-8").strip())
    assert record["tool"] == "sample"
    assert record["inputs"]["query"] == "hello"
    assert record["inputs"]["api_key"] == "[REDACTED]"
    assert record["inputs"]["nested"]["token"] == "[REDACTED]"


def test_sheets_compute_diff_add_update_and_preserve() -> None:
    existing = [
        {
            "Task ID": "T-001",
            "Task": "Review budget email",
            "Source": "gmail:123",
            "Due date": "2026-12-25",
            "Status": "Not started",
            "Notes": "Original note",
            "Last updated": "2026-12-20 10:00 UTC",
        }
    ]
    proposed = [
        {
            "Task ID": "T-001",
            "Task": "Review budget email",
            "Status": "In progress",
        },
        {
            "Task ID": "T-002",
            "Task": "Send weekly status update",
            "Source": "calendar:456",
            "Due date": "2026-12-26",
            "Status": "Not started",
        },
    ]

    diff = sheets_tool.compute_diff(existing, proposed)
    assert len(diff["adds"]) == 1
    assert diff["adds"][0]["Task ID"] == "T-002"
    assert len(diff["updates"]) == 1
    assert diff["updates"][0]["task_id"] == "T-001"
    assert diff["updates"][0]["changes"] == {
        "Status": {"before": "Not started", "after": "In progress"}
    }
    # Omitted fields on update are preserved
    assert diff["updates"][0]["new_row"]["Notes"] == "Original note"
    assert diff["updates"][0]["new_row"]["Source"] == "gmail:123"


def test_sheets_rejects_invalid_status() -> None:
    with pytest.raises(ValueError, match="Invalid Status"):
        sheets_tool.compute_diff(
            [], [{"Task ID": "T-999", "Task": "Bad status", "Status": "Unknown"}]
        )


def test_agent_blocks_write_tool_without_confirmation(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(config, "TOOL_LOG_FILE", tmp_path / "tool_calls.jsonl")
    called = {"ran": False}

    def fake_write(value: str) -> dict:
        called["ran"] = True
        return {"written": value}

    fake_registry = {
        "fake_write": agent_module.ToolSpec(
            name="fake_write",
            schema={
                "name": "fake_write",
                "description": "Write test",
                "input_schema": {"type": "object", "properties": {"value": {"type": "string"}}},
            },
            writes=True,
            run=fake_write,
            module_name="fake",
            preview=lambda value: f"Would write: {value}",
        )
    }

    responses = [
        SimpleNamespace(
            content=[
                SimpleNamespace(
                    type="tool_use",
                    id="tu_1",
                    name="fake_write",
                    input={"value": "hello"},
                )
            ]
        ),
        SimpleNamespace(
            content=[SimpleNamespace(type="text", text="Action cancelled.")]
        ),
    ]

    class FakeMessages:
        def create(self, **kwargs):
            return responses.pop(0)

    fake_client = SimpleNamespace(messages=FakeMessages())
    ag = agent_module.PersonalAgent(
        client=fake_client,
        registry=fake_registry,
        confirm_fn=lambda name, inp, preview: False,
    )

    reply = ag.run("Write hello")
    assert reply == "Action cancelled."
    assert called["ran"] is False


def test_agent_executes_write_tool_when_approved(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(config, "TOOL_LOG_FILE", tmp_path / "tool_calls.jsonl")
    seen_preview: list[str] = []
    called = {"ran": False}

    def fake_write(value: str) -> dict:
        called["ran"] = True
        return {"written": value}

    fake_registry = {
        "fake_write": agent_module.ToolSpec(
            name="fake_write",
            schema={
                "name": "fake_write",
                "description": "Write test",
                "input_schema": {"type": "object", "properties": {"value": {"type": "string"}}},
            },
            writes=True,
            run=fake_write,
            module_name="fake",
            preview=lambda value: f"Would write: {value}",
        )
    }

    responses = [
        SimpleNamespace(
            content=[
                SimpleNamespace(
                    type="tool_use",
                    id="tu_2",
                    name="fake_write",
                    input={"value": "world"},
                )
            ]
        ),
        SimpleNamespace(
            content=[SimpleNamespace(type="text", text="Done.")]
        ),
    ]

    class FakeMessages:
        def create(self, **kwargs):
            return responses.pop(0)

    def approve(name: str, inp: dict, preview: str) -> bool:
        seen_preview.append(preview)
        return True

    fake_client = SimpleNamespace(messages=FakeMessages())
    ag = agent_module.PersonalAgent(
        client=fake_client,
        registry=fake_registry,
        confirm_fn=approve,
    )

    reply = ag.run("Write world")
    assert reply == "Done."
    assert called["ran"] is True
    assert seen_preview == ["Would write: world"]


def test_auth_blocks_interactive_flow_in_docker_without_flag(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(config, "RUNNING_IN_DOCKER", True)
    monkeypatch.setattr(config, "GOOGLE_TOKEN_FILE", tmp_path / "missing_token.json")
    with pytest.raises(auth_module.GoogleAuthError, match="auth.py --docker"):
        auth_module.get_credentials(interactive=True, docker_oauth=False)


def test_telegram_formatters_and_auth_check(monkeypatch: pytest.MonkeyPatch) -> None:
    from interfaces import telegram_bot

    monkeypatch.setattr(config, "TELEGRAM_ALLOWED_USER_ID", 123456)
    assert telegram_bot._is_authorized(123456) is True
    assert telegram_bot._is_authorized(999999) is False
    assert telegram_bot._is_authorized(None) is False

    tasks_msg = telegram_bot.format_tasks_message(
        {"tasks": [{"Task ID": "T-1", "Task": "Demo", "Status": "In progress", "Due date": "2026-12-22"}]}
    )
    assert "T-1" in tasks_msg and "Demo" in tasks_msg
    cal_msg = telegram_bot.format_calendar_message(
        {"events": [{"start": "2026-12-22T12:00:00+05:30", "summary": "Standup"}]}
    )
    assert "Standup" in cal_msg
    eml_msg = telegram_bot.format_emails_message(
        {"messages": [{"from": "Alice", "subject": "Hello"}]}
    )
    assert "Alice" in eml_msg and "Hello" in eml_msg
