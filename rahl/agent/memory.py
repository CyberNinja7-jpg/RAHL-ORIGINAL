"""Persistent SQLite memory system for RAHL."""

import sqlite3
import re
from pathlib import Path
from datetime import datetime, timezone
from contextlib import contextmanager


DEFAULT_DB = (
    Path(__file__).resolve().parents[2]
    / "data"
    / "agent_memory"
    / "rahl_memory.sqlite3"
)


class RAHLMemory:
    """Stores conversation history and explicitly saved long-term memories."""

    def __init__(self, database=DEFAULT_DB):
        self.database = Path(database)
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.database, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")

        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def _now():
        return datetime.now(timezone.utc).isoformat()

    def _initialize(self):
        with self._connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id INTEGER NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(session_id)
                        REFERENCES sessions(id)
                        ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_messages_session
                ON messages(session_id);

                CREATE INDEX IF NOT EXISTS idx_memories_category
                ON memories(category);
            """)

            db.executescript("""
                CREATE TABLE IF NOT EXISTS instructions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    content TEXT NOT NULL,
                    normalized_content TEXT NOT NULL,
                    category TEXT NOT NULL,
                    priority TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active',
                    source_session_id INTEGER,
                    source_message_id INTEGER,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    superseded_by INTEGER,
                    FOREIGN KEY(source_session_id)
                        REFERENCES sessions(id) ON DELETE SET NULL,
                    FOREIGN KEY(source_message_id)
                        REFERENCES messages(id) ON DELETE SET NULL,
                    FOREIGN KEY(superseded_by)
                        REFERENCES instructions(id) ON DELETE SET NULL
                );

                CREATE INDEX IF NOT EXISTS idx_instructions_status
                ON instructions(status);

                CREATE INDEX IF NOT EXISTS idx_instructions_category
                ON instructions(category);

                CREATE INDEX IF NOT EXISTS idx_instructions_normalized
                ON instructions(normalized_content);
            """)


    def search_conversations(self, query, limit=10):
        """Search historical messages across all conversation sessions."""
        if not isinstance(query, str) or not query.strip():
            raise ValueError("Conversation search query cannot be empty.")

        if not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValueError("Limit must be between 1 and 100.")

        # Search meaningful terms independently so older conversations
        # can still be found when the wording differs slightly.
        terms = list(dict.fromkeys(
            term.lower()
            for term in re.findall(r"[A-Za-z0-9_'-]{3,}", query)
        ))[:8]

        if not terms:
            return []

        conditions = " OR ".join(
            "LOWER(m.content) LIKE ?" for _ in terms
        )
        parameters = [f"%{term}%" for term in terms]
        parameters.append(limit)

        with self._connect() as db:
            rows = db.execute(
                f"""
                SELECT
                    m.id AS message_id,
                    m.session_id,
                    s.title AS session_title,
                    m.role,
                    m.content,
                    m.created_at
                FROM messages AS m
                JOIN sessions AS s ON s.id = m.session_id
                WHERE {conditions}
                ORDER BY m.id DESC
                LIMIT ?
                """,
                parameters,
            ).fetchall()

        return [dict(row) for row in rows]

    def create_session(self, title="RAHL conversation"):
        with self._connect() as db:
            cursor = db.execute(
                "INSERT INTO sessions(title, created_at) VALUES (?, ?)",
                (title, self._now())
            )
            return cursor.lastrowid


    @staticmethod
    def _normalize_instruction(content):
        return " ".join(content.casefold().split())

    @staticmethod
    def _classify_instruction(content):
        text = content.casefold()

        explicit_triggers = (
            "remember this", "remember that", "don't forget",
            "do not forget", "keep this in mind", "from now on",
        )

        automatic_patterns = (
            "i prefer", "my preference is", "i like",
            "i dislike", "i don't like", "always",
            "never", "make sure", "please ensure",
            "you must", "do not", "don't",
        )

        if any(trigger in text for trigger in explicit_triggers):
            return "explicit", "general"

        if any(pattern in text for pattern in automatic_patterns):
            category = "preference" if any(
                word in text for word in ("prefer", "like", "dislike")
            ) else "instruction"
            return "automatic", category

        return None, None

    def _capture_instruction_db(
        self, db, session_id, message_id, content
    ):
        priority, category = self._classify_instruction(content)

        if priority is None:
            return None

        normalized = self._normalize_instruction(content)

        existing = db.execute(
            """
            SELECT id FROM instructions
            WHERE normalized_content = ? AND status = 'active'
            LIMIT 1
            """,
            (normalized,),
        ).fetchone()

        if existing:
            return existing["id"]

        now = self._now()
        cursor = db.execute(
            """
            INSERT INTO instructions (
                content, normalized_content, category, priority,
                status, source_session_id, source_message_id,
                created_at, updated_at
            )
            VALUES (?, ?, ?, ?, 'active', ?, ?, ?, ?)
            """,
            (
                content.strip(), normalized, category, priority,
                session_id, message_id, now, now,
            ),
        )
        return cursor.lastrowid

    def search_instructions(self, query, limit=30):
        if not isinstance(query, str) or not query.strip():
            raise ValueError("Instruction search query cannot be empty.")
        if not 1 <= limit <= 100:
            raise ValueError("Limit must be between 1 and 100.")

        terms = list(dict.fromkeys(
            re.findall(r"[A-Za-z0-9_'-]{3,}", query.casefold())
        ))[:8]

        if not terms:
            return []

        conditions = " OR ".join(
            "LOWER(content) LIKE ?" for _ in terms
        )

        with self._connect() as db:
            rows = db.execute(
                f"""
                SELECT * FROM instructions
                WHERE status = 'active' AND ({conditions})
                ORDER BY
                    CASE priority WHEN 'explicit' THEN 0 ELSE 1 END,
                    id DESC
                LIMIT ?
                """,
                [f"%{term}%" for term in terms] + [limit],
            ).fetchall()

        return [dict(row) for row in rows]

    def list_instructions(self, limit=100, status="active"):
        if not 1 <= limit <= 200:
            raise ValueError("Limit must be between 1 and 200.")
        if status not in {"active", "superseded", "all"}:
            raise ValueError("Unsupported instruction status.")

        with self._connect() as db:
            if status == "all":
                rows = db.execute(
                    """
                    SELECT * FROM instructions
                    ORDER BY id DESC LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            else:
                rows = db.execute(
                    """
                    SELECT * FROM instructions
                    WHERE status = ?
                    ORDER BY
                        CASE priority WHEN 'explicit' THEN 0 ELSE 1 END,
                        id DESC
                    LIMIT ?
                    """,
                    (status, limit),
                ).fetchall()

        return [dict(row) for row in rows]

    def replace_instruction(self, instruction_id, content):
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Replacement instruction cannot be empty.")

        with self._connect() as db:
            old = db.execute(
                "SELECT * FROM instructions WHERE id = ?",
                (instruction_id,),
            ).fetchone()

            if old is None or old["status"] != "active":
                raise ValueError("Active instruction not found.")

            normalized = self._normalize_instruction(content)
            now = self._now()

            cursor = db.execute(
                """
                INSERT INTO instructions (
                    content, normalized_content, category, priority,
                    status, source_session_id, source_message_id,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, 'active', ?, ?, ?, ?)
                """,
                (
                    content.strip(), normalized, old["category"],
                    old["priority"], old["source_session_id"],
                    old["source_message_id"], now, now,
                ),
            )

            new_id = cursor.lastrowid

            db.execute(
                """
                UPDATE instructions
                SET status = 'superseded',
                    superseded_by = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (new_id, now, instruction_id),
            )

            return new_id

    def add_message(self, session_id, role, content):
        if role not in {"system", "user", "assistant", "tool"}:
            raise ValueError("Unsupported message role.")

        if not isinstance(content, str) or not content.strip():
            raise ValueError("Message content cannot be empty.")

        with self._connect() as db:
            exists = db.execute(
                "SELECT id FROM sessions WHERE id = ?",
                (session_id,)
            ).fetchone()

            if exists is None:
                raise ValueError("Conversation session does not exist.")

            cursor = db.execute(
                """
                INSERT INTO messages(session_id, role, content, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (session_id, role, content, self._now())
            )

            message_id = cursor.lastrowid

            if role == "user":
                self._capture_instruction_db(
                    db, session_id, message_id, content
                )

            return message_id

    def get_history(self, session_id, limit=50):
        if limit < 1:
            raise ValueError("Limit must be positive.")

        with self._connect() as db:
            rows = db.execute(
                """
                SELECT role, content, created_at
                FROM messages
                WHERE session_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (session_id, limit)
            ).fetchall()

        return [dict(row) for row in reversed(rows)]

    def remember(self, content, category="general"):
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Memory content cannot be empty.")

        if not isinstance(category, str) or not category.strip():
            raise ValueError("Memory category cannot be empty.")

        now = self._now()

        with self._connect() as db:
            cursor = db.execute(
                """
                INSERT INTO memories(category, content, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (category.strip(), content.strip(), now, now)
            )
            return cursor.lastrowid

    def search_memories(self, query, limit=20):
        if not isinstance(query, str) or not query.strip():
            raise ValueError("Search query cannot be empty.")

        if limit < 1:
            raise ValueError("Limit must be positive.")

        with self._connect() as db:
            rows = db.execute(
                """
                SELECT id, category, content, created_at, updated_at
                FROM memories
                WHERE content LIKE ? OR category LIKE ?
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (f"%{query.strip()}%", f"%{query.strip()}%", limit)
            ).fetchall()

        return [dict(row) for row in rows]

    def list_memories(self, limit=100):
        if limit < 1:
            raise ValueError("Limit must be positive.")

        with self._connect() as db:
            rows = db.execute(
                """
                SELECT id, category, content, created_at, updated_at
                FROM memories
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,)
            ).fetchall()

        return [dict(row) for row in rows]

    def delete_memory(self, memory_id):
        with self._connect() as db:
            cursor = db.execute(
                "DELETE FROM memories WHERE id = ?",
                (memory_id,)
            )
            return cursor.rowcount > 0

    def delete_session(self, session_id):
        with self._connect() as db:
            cursor = db.execute(
                "DELETE FROM sessions WHERE id = ?",
                (session_id,)
            )
            return cursor.rowcount > 0


# RAHL STAGE 14.10 — additive deep-memory extension
from .deep_memory import install_deep_memory as _install_deep_memory
_install_deep_memory(RAHLMemory)


# STAGE1412_AUTO_SCHEMA_INIT
# Initialize deep-memory tables whenever a RAHLMemory instance is created.
_original_rahl_memory_init_stage1412 = RAHLMemory.__init__

def _rahl_memory_init_stage1412(self, *args, **kwargs):
    _original_rahl_memory_init_stage1412(self, *args, **kwargs)
    self.initialise_deep_schema()

RAHLMemory.__init__ = _rahl_memory_init_stage1412
