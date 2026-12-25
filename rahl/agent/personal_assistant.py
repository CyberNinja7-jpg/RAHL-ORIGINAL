from contextlib import contextmanager

"""Persistent personal context for the RAHL Personal Assistant."""

from pathlib import Path
from datetime import datetime, timezone
import sqlite3


class RAHLPersonalAssistant:
    """Stores and retrieves structured personal context."""

    CATEGORIES = {
        "profile", "preference", "goal", "routine",
        "responsibility", "commitment", "note"
    }

    def __init__(self, database_path=None):
        if database_path is None:
            root = Path(__file__).resolve().parents[2]
            database_path = root / "data" / "personal_assistant" / "personal_context.sqlite3"

        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connect(self):
        """Open a transaction-scoped SQLite connection and always close it."""
        conn = sqlite3.connect(self.database_path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _initialize(self):
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS personal_context (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    key TEXT NOT NULL,
                    value TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active',
                    priority INTEGER NOT NULL DEFAULT 3,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT 'user',
                    UNIQUE(category, key)
                );

                CREATE TABLE IF NOT EXISTS personal_context_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    context_id INTEGER NOT NULL,
                    previous_value TEXT,
                    new_value TEXT NOT NULL,
                    changed_at TEXT NOT NULL,
                    change_source TEXT NOT NULL,
                    FOREIGN KEY(context_id)
                        REFERENCES personal_context(id)
                );

                CREATE TABLE IF NOT EXISTS personal_activity (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    activity_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    due_at TEXT,
                    status TEXT NOT NULL DEFAULT 'open',
                    priority INTEGER NOT NULL DEFAULT 3,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_personal_category
                ON personal_context(category, status);

                CREATE INDEX IF NOT EXISTS idx_personal_activity
                ON personal_activity(status, due_at);
            """)

    @staticmethod
    def _now():
        return datetime.now(timezone.utc).isoformat()

    def remember(self, category, key, value, priority=3, source="user"):
        category = str(category).strip().lower()
        key = str(key).strip()
        value = str(value).strip()

        if category not in self.CATEGORIES:
            raise ValueError(f"Unsupported category: {category}")
        if not key or not value:
            raise ValueError("Key and value cannot be empty.")
        if not 1 <= int(priority) <= 5:
            raise ValueError("Priority must be between 1 and 5.")

        now = self._now()

        with self._connect() as conn:
            existing = conn.execute(
                "SELECT id, value FROM personal_context "
                "WHERE category=? AND key=?",
                (category, key)
            ).fetchone()

            if existing:
                conn.execute(
                    "INSERT INTO personal_context_history "
                    "(context_id, previous_value, new_value, changed_at, change_source) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (existing["id"], existing["value"], value, now, source)
                )
                conn.execute(
                    "UPDATE personal_context SET value=?, status='active', "
                    "priority=?, updated_at=?, source=? WHERE id=?",
                    (value, priority, now, source, existing["id"])
                )
                return existing["id"]

            cursor = conn.execute(
                "INSERT INTO personal_context "
                "(category,key,value,priority,created_at,updated_at,source) "
                "VALUES (?,?,?,?,?,?,?)",
                (category,key,value,priority,now,now,source)
            )
            return cursor.lastrowid

    def get(self, category, key):
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM personal_context "
                "WHERE category=? AND key=? AND status='active'",
                (category, key)
            ).fetchone()
            return dict(row) if row else None

    def search(self, query="", category=None, limit=30):
        terms = [term.lower() for term in str(query).split() if term]
        limit = max(1, min(int(limit), 200))

        sql = "SELECT * FROM personal_context WHERE status='active'"
        params = []

        if category:
            sql += " AND category=?"
            params.append(category)

        sql += " ORDER BY priority ASC, updated_at DESC"

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        results = []
        for row in rows:
            item = dict(row)
            haystack = (item["key"] + " " + item["value"]).lower()
            if not terms or any(term in haystack for term in terms):
                results.append(item)
            if len(results) >= limit:
                break

        return results

    def list_context(self, category=None, limit=100):
        return self.search("", category=category, limit=limit)

    def forget(self, category, key):
        now = self._now()
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE personal_context SET status='inactive', "
                "updated_at=? WHERE category=? AND key=? AND status='active'",
                (now, category, key)
            )
            return cursor.rowcount > 0

    def add_activity(
        self, activity_type, title, description="",
        due_at=None, priority=3
    ):
        title = str(title).strip()
        if not title:
            raise ValueError("Activity title cannot be empty.")
        if not 1 <= int(priority) <= 5:
            raise ValueError("Priority must be between 1 and 5.")

        now = self._now()
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO personal_activity "
                "(activity_type,title,description,due_at,priority,created_at,updated_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (activity_type,title,description,due_at,priority,now,now)
            )
            return cursor.lastrowid

    def activities(self, status="open", limit=100):
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM personal_activity "
                "WHERE status=? ORDER BY "
                "CASE WHEN due_at IS NULL THEN 1 ELSE 0 END, due_at, priority "
                "LIMIT ?",
                (status, max(1, min(int(limit), 500)))
            ).fetchall()
            return [dict(row) for row in rows]

    def update_activity(self, activity_id, status):
        allowed = {"open", "in_progress", "completed", "cancelled"}
        if status not in allowed:
            raise ValueError("Invalid activity status.")

        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE personal_activity SET status=?, updated_at=? WHERE id=?",
                (status, self._now(), activity_id)
            )
            return cursor.rowcount > 0

    def summary(self):
        with self._connect() as conn:
            categories = conn.execute(
                "SELECT category, COUNT(*) AS total "
                "FROM personal_context WHERE status='active' "
                "GROUP BY category ORDER BY category"
            ).fetchall()

            activities = conn.execute(
                "SELECT status, COUNT(*) AS total "
                "FROM personal_activity GROUP BY status"
            ).fetchall()

        return {
            "context": {row["category"]: row["total"] for row in categories},
            "activities": {row["status"]: row["total"] for row in activities},
            "database": str(self.database_path)
        }
