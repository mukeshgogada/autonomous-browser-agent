"""Persistence and report/export helpers for agent executions."""

from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from database import connect, initialize_database


class MemoryStore:
    """Stores tasks, prompts, actions, screenshots, logs, and results in SQLite."""

    def __init__(self, database_path: Path, export_dir: Path) -> None:
        self.database_path = database_path
        self.export_dir = export_dir
        initialize_database(database_path)

    def create_execution(self, task: str, provider: str, model: str) -> int:
        with connect(self.database_path) as conn:
            cursor = conn.execute(
                "INSERT INTO executions (task, provider, model) VALUES (?, ?, ?)",
                (task, provider, model),
            )
            return int(cursor.lastrowid)

    def add_prompt(self, execution_id: int, role: str, content: str) -> None:
        with connect(self.database_path) as conn:
            conn.execute(
                "INSERT INTO prompts (execution_id, role, content) VALUES (?, ?, ?)",
                (execution_id, role, content),
            )

    def add_action(
        self,
        execution_id: int,
        step_number: int,
        thought: str,
        action_type: str,
        action_payload: dict[str, Any],
        observation: str,
        screenshot_path: str | None,
    ) -> None:
        with connect(self.database_path) as conn:
            conn.execute(
                """
                INSERT INTO actions (
                    execution_id, step_number, thought, action_type,
                    action_payload, observation, screenshot_path
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    execution_id,
                    step_number,
                    thought,
                    action_type,
                    json.dumps(action_payload, ensure_ascii=False),
                    observation,
                    screenshot_path,
                ),
            )

    def add_log(self, execution_id: int, level: str, message: str) -> None:
        with connect(self.database_path) as conn:
            conn.execute(
                "INSERT INTO logs (execution_id, level, message) VALUES (?, ?, ?)",
                (execution_id, level.upper(), message),
            )

    def finish_execution(
        self,
        execution_id: int,
        status: str,
        result: str | None = None,
        error: str | None = None,
    ) -> None:
        with connect(self.database_path) as conn:
            conn.execute(
                """
                UPDATE executions
                SET status = ?, result = ?, error = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (status, result, error, execution_id),
            )

    def list_executions(self, limit: int = 25) -> list[dict[str, Any]]:
        with connect(self.database_path) as conn:
            rows = conn.execute(
                """
                SELECT id, task, provider, model, status, result, error, created_at, updated_at
                FROM executions
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(row) for row in rows]

    def get_execution(self, execution_id: int) -> dict[str, Any] | None:
        with connect(self.database_path) as conn:
            row = conn.execute(
                "SELECT * FROM executions WHERE id = ?",
                (execution_id,),
            ).fetchone()
            return dict(row) if row else None

    def get_actions(self, execution_id: int) -> list[dict[str, Any]]:
        with connect(self.database_path) as conn:
            rows = conn.execute(
                "SELECT * FROM actions WHERE execution_id = ? ORDER BY step_number",
                (execution_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def get_logs(self, execution_id: int) -> list[dict[str, Any]]:
        with connect(self.database_path) as conn:
            rows = conn.execute(
                "SELECT * FROM logs WHERE execution_id = ? ORDER BY id",
                (execution_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def export_actions_csv(self, execution_id: int) -> Path:
        actions = self.get_actions(execution_id)
        self.export_dir.mkdir(parents=True, exist_ok=True)
        path = self.export_dir / f"execution_{execution_id}_actions.csv"
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=[
                    "step_number",
                    "thought",
                    "action_type",
                    "action_payload",
                    "observation",
                    "screenshot_path",
                    "created_at",
                ],
            )
            writer.writeheader()
            for action in actions:
                writer.writerow({field: action.get(field) for field in writer.fieldnames})
        return path

    def build_markdown_report(self, execution_id: int) -> Path:
        execution = self.get_execution(execution_id)
        if not execution:
            raise ValueError(f"Execution {execution_id} does not exist")

        actions = self.get_actions(execution_id)
        logs = self.get_logs(execution_id)
        self.export_dir.mkdir(parents=True, exist_ok=True)
        path = self.export_dir / f"execution_{execution_id}_report.md"

        lines = [
            f"# Execution {execution_id}",
            "",
            f"Generated: {datetime.now().isoformat(timespec='seconds')}",
            f"Task: {execution['task']}",
            f"Status: {execution['status']}",
            f"Provider: {execution['provider']} / {execution['model']}",
            "",
            "## Result",
            execution.get("result") or execution.get("error") or "No result recorded.",
            "",
            "## Steps",
        ]
        for action in actions:
            lines.extend(
                [
                    f"### Step {action['step_number']}: {action['action_type']}",
                    f"Thought: {action['thought'] or ''}",
                    f"Payload: `{action['action_payload']}`",
                    f"Observation: {action['observation'] or ''}",
                    f"Screenshot: {action['screenshot_path'] or 'None'}",
                    "",
                ]
            )

        lines.append("## Logs")
        for log in logs:
            lines.append(f"- [{log['created_at']}] {log['level']}: {log['message']}")

        path.write_text("\n".join(lines), encoding="utf-8")
        return path

