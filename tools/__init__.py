"""Auto-discovering tool registry and structured audit logging.

Every module inside `tools/` can expose either:
  1. A single tool (the default contract from Uttam-Agent-ABOUT.md):
         SCHEMA = {...}
         WRITES = False
         def run(**kwargs) -> dict: ...
  2. Multiple tools via a `TOOLS` list (so related tools share one file,
     e.g. gmail_search + gmail_read in tools/gmail.py):
         TOOLS = [
             {"schema": SCHEMA_A, "writes": False, "run": fn_a},
             {"schema": SCHEMA_B, "writes": True,  "run": fn_b, "preview": preview_fn},
         ]

Every tool execution is logged to data/logs/tool_calls.jsonl.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import importlib
import json
from pathlib import Path
import pkgutil
from typing import Any, Callable

import config

_REDACT_KEYS = {"token", "password", "secret", "api_key", "authorization"}


@dataclass(frozen=True)
class ToolSpec:
    name: str
    schema: dict[str, Any]
    writes: bool
    run: Callable[..., dict[str, Any]]
    module_name: str
    preview: Callable[..., str] | None = None


def _sanitize_for_log(value: Any) -> Any:
    """Redact obvious secret-like keys and truncate huge strings for audit logs."""
    if isinstance(value, dict):
        return {
            k: "[REDACTED]" if any(s in str(k).lower() for s in _REDACT_KEYS) else _sanitize_for_log(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_sanitize_for_log(v) for v in value[:50]]
    if isinstance(value, str) and len(value) > 500:
        return value[:500] + f"... [+{len(value) - 500} chars]"
    return value


def log_tool_call(
    tool_name: str,
    inputs: dict[str, Any],
    outcome: str,
    error: str | None = None,
    log_file: Path | None = None,
) -> None:
    """Append a JSONL audit record for a tool invocation."""
    target = log_file or config.TOOL_LOG_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    record: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "tool": tool_name,
        "inputs": _sanitize_for_log(inputs),
        "outcome": outcome,
    }
    if error:
        record["error"] = error
    with target.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def _register_entry(
    registry: dict[str, ToolSpec],
    module_name: str,
    schema: dict[str, Any],
    writes: bool,
    fn: Callable[..., dict[str, Any]],
    preview: Callable[..., str] | None = None,
) -> None:
    name = schema["name"]
    if name in registry:
        existing = registry[name].module_name
        raise ValueError(
            f"Duplicate tool name '{name}' found in '{module_name}' and '{existing}'."
        )
    registry[name] = ToolSpec(
        name=name,
        schema=schema,
        writes=bool(writes),
        run=fn,
        module_name=module_name,
        preview=preview,
    )


def discover_tools() -> dict[str, ToolSpec]:
    """Import every module in tools/ and return a mapping of tool name -> ToolSpec."""
    registry: dict[str, ToolSpec] = {}
    package_dir = Path(__file__).resolve().parent

    for module_info in sorted(pkgutil.iter_modules([str(package_dir)]), key=lambda m: m.name):
        if module_info.name.startswith("_"):
            continue
        mod = importlib.import_module(f"{__name__}.{module_info.name}")

        if hasattr(mod, "TOOLS"):
            for entry in mod.TOOLS:
                _register_entry(
                    registry=registry,
                    module_name=module_info.name,
                    schema=entry["schema"],
                    writes=entry.get("writes", False),
                    fn=entry["run"],
                    preview=entry.get("preview"),
                )
        elif hasattr(mod, "SCHEMA") and hasattr(mod, "run"):
            _register_entry(
                registry=registry,
                module_name=module_info.name,
                schema=mod.SCHEMA,
                writes=getattr(mod, "WRITES", False),
                fn=mod.run,
                preview=getattr(mod, "preview", None),
            )

    return registry


def get_tool_schemas(registry: dict[str, ToolSpec]) -> list[dict[str, Any]]:
    """Return Anthropic-compatible tool schema definitions."""
    return [spec.schema for spec in registry.values()]
