"""Google Sheets tools for the personal tasks tracker.

Implements the fixed 7-column schema from Uttam-Agent-ABOUT.md:
    Task ID | Task | Source | Due date | Status | Notes | Last updated

Rules enforced in code:
- Match existing rows by `Task ID` for updates.
- Never delete rows.
- `sheets_update` is marked WRITES = True and provides a diff preview function
  so the agent always shows proposed changes and waits for confirmation.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from auth import build_service
import config

COLUMNS = config.TASK_SHEET_COLUMNS

SHEETS_READ_SCHEMA = {
    "name": "sheets_read",
    "description": (
        "Read all current tasks from the configured tasks Google Sheet (read-only). "
        "Returns the fixed column headers and row objects."
    ),
    "input_schema": {
        "type": "object",
        "properties": {},
        "required": [],
    },
}

SHEETS_UPDATE_SCHEMA = {
    "name": "sheets_update",
    "description": (
        "Add new task rows or update existing task rows in the tasks Google Sheet. "
        "Matches rows by 'Task ID' and never deletes rows. "
        "Requires user confirmation before executing."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "tasks": {
                "type": "array",
                "description": "List of task objects to add or update.",
                "items": {
                    "type": "object",
                    "properties": {
                        "Task ID": {"type": "string"},
                        "Task": {"type": "string"},
                        "Source": {"type": "string"},
                        "Due date": {"type": "string", "description": "ISO date YYYY-MM-DD"},
                        "Status": {
                            "type": "string",
                            "enum": config.ALLOWED_TASK_STATUSES,
                        },
                        "Notes": {"type": "string"},
                    },
                    "required": ["Task ID", "Task"],
                },
            }
        },
        "required": ["tasks"],
    },
}


def _require_sheet_id() -> str:
    if not config.GOOGLE_TASKS_SHEET_ID:
        raise ValueError(
            "GOOGLE_TASKS_SHEET_ID is not configured in .env yet. "
            "Create your tasks sheet and add its ID to .env."
        )
    return config.GOOGLE_TASKS_SHEET_ID


def _sheet_range() -> str:
    return f"{config.GOOGLE_TASKS_SHEET_NAME}!A:G"


def _row_to_dict(values: list[str]) -> dict[str, str]:
    padded = values + [""] * (len(COLUMNS) - len(values))
    return {col: padded[idx] for idx, col in enumerate(COLUMNS)}


def _dict_to_row(task: dict[str, str]) -> list[str]:
    return [str(task.get(col, "")) for col in COLUMNS]


def _normalize_task_input(task: dict[str, Any], timestamp: str) -> dict[str, str]:
    task_id = str(task.get("Task ID", "")).strip()
    if not task_id:
        raise ValueError("Every task item must include a non-empty 'Task ID'.")

    status = str(task.get("Status", "Not started")).strip() or "Not started"
    if status not in config.ALLOWED_TASK_STATUSES:
        raise ValueError(
            f"Invalid Status '{status}' for Task ID '{task_id}'. "
            f"Allowed values: {', '.join(config.ALLOWED_TASK_STATUSES)}."
        )

    return {
        "Task ID": task_id,
        "Task": str(task.get("Task", "")).strip(),
        "Source": str(task.get("Source", "")).strip(),
        "Due date": str(task.get("Due date", "")).strip(),
        "Status": status,
        "Notes": str(task.get("Notes", "")).strip(),
        "Last updated": timestamp,
    }


def compute_diff(
    existing_rows: list[dict[str, str]],
    proposed_tasks: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute a non-destructive add/update diff keyed by Task ID."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    by_id: dict[str, tuple[int, dict[str, str]]] = {}
    for idx, row in enumerate(existing_rows):
        tid = row.get("Task ID", "").strip()
        if tid:
            by_id[tid] = (idx, row)

    adds: list[dict[str, str]] = []
    updates: list[dict[str, Any]] = []
    unchanged: list[str] = []

    for raw in proposed_tasks:
        normalized = _normalize_task_input(raw, now)
        tid = normalized["Task ID"]
        if tid not in by_id:
            adds.append(normalized)
            continue

        row_idx, current = by_id[tid]
        changes: dict[str, dict[str, str]] = {}
        for col in COLUMNS:
            if col == "Last updated":
                continue
            new_val = normalized[col]
            old_val = current.get(col, "")
            # Preserve existing value if caller omitted an optional field
            if col != "Task" and col not in raw:
                normalized[col] = old_val
                new_val = old_val
            if new_val != old_val:
                changes[col] = {"before": old_val, "after": new_val}

        if changes:
            updates.append(
                {
                    "row_index": row_idx,
                    "task_id": tid,
                    "changes": changes,
                    "new_row": normalized,
                }
            )
        else:
            unchanged.append(tid)

    return {"adds": adds, "updates": updates, "unchanged": unchanged}


def format_diff(diff: dict[str, Any]) -> str:
    """Format a task diff for human review before confirmation."""
    lines: list[str] = []
    for task in diff["adds"]:
        lines.append(
            f"  [ADD] {task['Task ID']}: {task['Task']} "
            f"(Status={task['Status']}, Due={task['Due date'] or '-'}, Source={task['Source'] or '-'})"
        )
    for upd in diff["updates"]:
        lines.append(f"  [UPDATE] {upd['task_id']}:")
        for col, pair in upd["changes"].items():
            lines.append(f"      {col}: '{pair['before']}' -> '{pair['after']}'")
    if diff["unchanged"]:
        lines.append(f"  [NO CHANGE] {', '.join(diff['unchanged'])}")
    if not lines:
        return "  No changes proposed."
    return "\n".join(lines)


def sheets_read() -> dict[str, Any]:
    """Read header and task rows from the configured tasks Google Sheet."""
    sheet_id = _require_sheet_id()
    service = build_service("sheets", "v4")
    resp = (
        service.spreadsheets()
        .values()
        .get(spreadsheetId=sheet_id, range=_sheet_range())
        .execute()
    )
    values = resp.get("values", [])
    if not values:
        return {"columns": COLUMNS, "count": 0, "tasks": []}

    header = values[0]
    rows = [_row_to_dict(r) for r in values[1:] if any(cell.strip() for cell in r)]
    return {"columns": header, "count": len(rows), "tasks": rows}


def preview_update(tasks: list[dict[str, Any]]) -> str:
    """Generate a human-readable diff against the current Google Sheet."""
    try:
        current = sheets_read()["tasks"]
    except Exception as exc:
        # Still show what would be attempted if reading fails (e.g. before sheet setup)
        lines = [f"  (Could not read current sheet to diff: {exc})"]
        for t in tasks:
            lines.append(f"  [PROPOSED] {t}")
        return "\n".join(lines)

    diff = compute_diff(current, tasks)
    return format_diff(diff)


def sheets_update(tasks: list[dict[str, Any]]) -> dict[str, Any]:
    """Apply non-destructive add/update changes to the tasks Google Sheet."""
    sheet_id = _require_sheet_id()
    service = build_service("sheets", "v4")

    current_data = sheets_read()
    existing_rows = current_data["tasks"]
    diff = compute_diff(existing_rows, tasks)

    # Ensure header row exists if sheet is blank
    if current_data["count"] == 0 and not (
        service.spreadsheets()
        .values()
        .get(spreadsheetId=sheet_id, range=f"{config.GOOGLE_TASKS_SHEET_NAME}!A1:G1")
        .execute()
        .get("values")
    ):
        service.spreadsheets().values().update(
            spreadsheetId=sheet_id,
            range=f"{config.GOOGLE_TASKS_SHEET_NAME}!A1:G1",
            valueInputOption="USER_ENTERED",
            body={"values": [COLUMNS]},
        ).execute()

    # Apply updates in place (sheet row number = list index + 2 because row 1 is header)
    batch_data = []
    for upd in diff["updates"]:
        sheet_row_num = upd["row_index"] + 2
        batch_data.append(
            {
                "range": f"{config.GOOGLE_TASKS_SHEET_NAME}!A{sheet_row_num}:G{sheet_row_num}",
                "values": [_dict_to_row(upd["new_row"])],
            }
        )
    if batch_data:
        service.spreadsheets().values().batchUpdate(
            spreadsheetId=sheet_id,
            body={"valueInputOption": "USER_ENTERED", "data": batch_data},
        ).execute()

    # Append new rows (never deletes existing rows)
    if diff["adds"]:
        service.spreadsheets().values().append(
            spreadsheetId=sheet_id,
            range=_sheet_range(),
            valueInputOption="USER_ENTERED",
            insertDataOption="INSERT_ROWS",
            body={"values": [_dict_to_row(t) for t in diff["adds"]]},
        ).execute()

    return {
        "added": len(diff["adds"]),
        "updated": len(diff["updates"]),
        "unchanged": len(diff["unchanged"]),
        "summary": format_diff(diff),
    }


TOOLS = [
    {"schema": SHEETS_READ_SCHEMA, "writes": False, "run": sheets_read},
    {
        "schema": SHEETS_UPDATE_SCHEMA,
        "writes": True,
        "run": sheets_update,
        "preview": preview_update,
    },
]
