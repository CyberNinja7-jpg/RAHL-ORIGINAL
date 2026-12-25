"""Controlled tool execution and persistent audit logging."""

import json
import sqlite3
import uuid

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


DEFAULT_AUDIT_DB = (
    Path(__file__).resolve().parents[2]
    / "data"
    / "agent_memory"
    / "rahl_tool_audit.sqlite3"
)


class ToolExecutionError(RuntimeError):
    """Raised when a registered tool fails."""


class RAHLToolExecutor:

    def __init__(self, registry, permissions, audit_database=DEFAULT_AUDIT_DB):
        if registry is None or permissions is None:
            raise TypeError("Registry and permissions are required.")

        self.registry = registry
        self.permissions = permissions
        self.audit_database = Path(audit_database)
        self.audit_database.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.audit_database, timeout=15)
        connection.row_factory = sqlite3.Row

        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self):
        with self._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS tool_audit (
                    id TEXT PRIMARY KEY,
                    tool_name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    arguments_json TEXT NOT NULL,
                    result_json TEXT,
                    error TEXT,
                    created_at TEXT NOT NULL
                )
            """)

    def _audit(
        self,
        execution_id,
        tool_name,
        status,
        arguments,
        result=None,
        error=None,
    ):
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO tool_audit (
                    id, tool_name, status, arguments_json,
                    result_json, error, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    execution_id,
                    tool_name,
                    status,
                    json.dumps(arguments, default=str),
                    json.dumps(result, default=str) if result is not None else None,
                    error,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )

    def execute(self, tool_name, arguments=None, approval_token=None):
        arguments = {} if arguments is None else arguments

        if not isinstance(arguments, dict):
            raise TypeError("Tool arguments must be a dictionary.")

        execution_id = str(uuid.uuid4())
        definition = self.registry.get(tool_name)

        if definition is None:
            self._audit(
                execution_id,
                str(tool_name),
                "rejected",
                arguments,
                error="Unregistered tool.",
            )
            raise ToolExecutionError(
                f"Tool is not registered: {tool_name}"
            )

        try:
            self.permissions.check(definition, arguments, approval_token)
        except Exception as exc:
            self._audit(
                execution_id,
                tool_name,
                "rejected",
                arguments,
                error=str(exc),
            )
            raise

        try:
            result = definition.handler(**arguments)

            self._audit(
                execution_id,
                tool_name,
                "completed",
                arguments,
                result=result,
            )

            return {
                "execution_id": execution_id,
                "tool": tool_name,
                "status": "completed",
                "result": result,
                "error": None,
            }

        except Exception as exc:
            self._audit(
                execution_id,
                tool_name,
                "failed",
                arguments,
                error=str(exc),
            )

            raise ToolExecutionError(
                f"Tool execution failed ({tool_name}): {exc}"
            ) from exc

    def get_audit_log(self, limit=50):
        if not isinstance(limit, int) or limit < 1:
            raise ValueError("Limit must be a positive integer.")

        with self._connect() as db:
            rows = db.execute(
                """
                SELECT * FROM tool_audit
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        return [
            {
                "id": row["id"],
                "tool_name": row["tool_name"],
                "status": row["status"],
                "arguments": json.loads(row["arguments_json"]),
                "result": (
                    json.loads(row["result_json"])
                    if row["result_json"] is not None else None
                ),
                "error": row["error"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]
