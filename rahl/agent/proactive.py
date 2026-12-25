from contextlib import contextmanager
"""Persistent proactive conversation decision engine for RAHL."""

import json
import sqlite3
import threading
import uuid
from datetime import datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


DEFAULT_SETTINGS = {
    "enabled": True,
    "mode": "balanced",
    "quiet_hours_enabled": True,
    "quiet_start": "22:00",
    "quiet_end": "07:00",
    "timezone": "Africa/Nairobi",
    "cooldown_minutes": 120,
    "minimum_score": 55,
    "interruptions_enabled": False,
}


class RAHLProactiveConversation:
    """Decides whether a conversational opportunity should be surfaced.

    This component never invokes the planner, executor, or registered tools.
    """

    MODES = {"reactive", "balanced", "proactive"}

    def __init__(self, database):
        self.database = Path(database)
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._initialize()

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(str(self.database), timeout=10)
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
        with self._lock, self._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS proactive_settings (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    settings_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS proactive_opportunities (
                    id TEXT PRIMARY KEY,
                    fingerprint TEXT NOT NULL,
                    title TEXT NOT NULL,
                    message TEXT NOT NULL,
                    score INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    delivered_at TEXT
                )
            """)
            row = db.execute(
                "SELECT id FROM proactive_settings WHERE id = 1"
            ).fetchone()
            if row is None:
                db.execute(
                    "INSERT INTO proactive_settings "
                    "(id, settings_json, updated_at) VALUES (1, ?, ?)",
                    (
                        json.dumps(DEFAULT_SETTINGS),
                        datetime.now(timezone.utc).isoformat(),
                    ),
                )

    def get_settings(self):
        with self._lock, self._connect() as db:
            row = db.execute(
                "SELECT settings_json FROM proactive_settings WHERE id = 1"
            ).fetchone()
        settings = dict(DEFAULT_SETTINGS)
        settings.update(json.loads(row["settings_json"]))
        return settings

    def update_settings(self, updates):
        if not isinstance(updates, dict):
            raise ValueError("Settings must be an object.")

        allowed = set(DEFAULT_SETTINGS)
        unknown = set(updates) - allowed
        if unknown:
            raise ValueError(
                "Unsupported proactive settings: " + ", ".join(sorted(unknown))
            )

        settings = self.get_settings()
        settings.update(updates)

        if not isinstance(settings["enabled"], bool):
            raise ValueError("enabled must be a boolean.")
        if not isinstance(settings["quiet_hours_enabled"], bool):
            raise ValueError("quiet_hours_enabled must be a boolean.")
        if not isinstance(settings["interruptions_enabled"], bool):
            raise ValueError("interruptions_enabled must be a boolean.")
        if settings["mode"] not in self.MODES:
            raise ValueError("mode must be reactive, balanced, or proactive.")

        for field in ("quiet_start", "quiet_end"):
            try:
                time.fromisoformat(settings[field])
            except (TypeError, ValueError):
                raise ValueError(f"{field} must use HH:MM format.")

        try:
            ZoneInfo(settings["timezone"])
        except (ZoneInfoNotFoundError, TypeError):
            raise ValueError("timezone must be a valid IANA timezone.")

        for field, low, high in (
            ("cooldown_minutes", 5, 10080),
            ("minimum_score", 1, 100),
        ):
            value = settings[field]
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(f"{field} must be an integer.")
            if not low <= value <= high:
                raise ValueError(
                    f"{field} must be between {low} and {high}."
                )

        with self._lock, self._connect() as db:
            db.execute(
                "UPDATE proactive_settings SET settings_json = ?, "
                "updated_at = ? WHERE id = 1",
                (
                    json.dumps(settings),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
        return settings

    @staticmethod
    def _in_quiet_hours(now, start, end):
        current = now.timetz().replace(tzinfo=None)
        start_time = time.fromisoformat(start)
        end_time = time.fromisoformat(end)

        if start_time == end_time:
            return True
        if start_time < end_time:
            return start_time <= current < end_time
        return current >= start_time or current < end_time

    def evaluate(self, title, message, importance=1, urgency=1,
                 active_conversation=False, now=None):
        if not isinstance(title, str) or not title.strip():
            raise ValueError("Opportunity title cannot be empty.")
        if not isinstance(message, str) or not message.strip():
            raise ValueError("Opportunity message cannot be empty.")
        if not isinstance(importance, int) or isinstance(importance, bool):
            raise ValueError("importance must be an integer.")
        if not isinstance(urgency, int) or isinstance(urgency, bool):
            raise ValueError("urgency must be an integer.")
        if not 1 <= importance <= 5 or not 1 <= urgency <= 5:
            raise ValueError("importance and urgency must be between 1 and 5.")
        if not isinstance(active_conversation, bool):
            raise ValueError("active_conversation must be a boolean.")

        settings = self.get_settings()
        if now is None:
            now = datetime.now(timezone.utc)
        if now.tzinfo is None:
            raise ValueError("now must be timezone-aware.")

        local_now = now.astimezone(ZoneInfo(settings["timezone"]))
        fingerprint = " ".join(title.casefold().split())

        score = min(100, importance * 12 + urgency * 8 + 20)
        if settings["mode"] == "balanced":
            score -= 5
        elif settings["mode"] == "reactive":
            score = 0

        reason = None
        if not settings["enabled"]:
            reason = "disabled"
        elif settings["mode"] == "reactive":
            reason = "reactive_mode"
        elif active_conversation and not settings["interruptions_enabled"]:
            reason = "active_conversation"
        elif (
            settings["quiet_hours_enabled"]
            and self._in_quiet_hours(
                local_now, settings["quiet_start"], settings["quiet_end"]
            )
        ):
            reason = "quiet_hours"
        elif score < settings["minimum_score"]:
            reason = "below_threshold"

        now_iso = now.astimezone(timezone.utc).isoformat()

        with self._lock, self._connect() as db:
            if reason is None:
                duplicate = db.execute(
                    "SELECT id FROM proactive_opportunities "
                    "WHERE fingerprint = ? AND status != 'dismissed' "
                    "AND created_at >= ? LIMIT 1",
                    (
                        fingerprint,
                        datetime.fromtimestamp(
                            now.timestamp() - 86400, timezone.utc
                        ).isoformat(),
                    ),
                ).fetchone()
                if duplicate:
                    reason = "duplicate"

            if reason is None:
                latest = db.execute(
                    "SELECT created_at FROM proactive_opportunities "
                    "WHERE status IN ('pending', 'delivered') "
                    "ORDER BY created_at DESC LIMIT 1"
                ).fetchone()
                if latest:
                    last = datetime.fromisoformat(latest["created_at"])
                    elapsed = (now - last).total_seconds() / 60
                    if elapsed < settings["cooldown_minutes"]:
                        reason = "cooldown"

            if reason is not None:
                return {
                    "accepted": False,
                    "reason": reason,
                    "score": score,
                }

            opportunity_id = str(uuid.uuid4())
            db.execute(
                "INSERT INTO proactive_opportunities "
                "(id, fingerprint, title, message, score, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, 'pending', ?)",
                (
                    opportunity_id, fingerprint, title.strip(),
                    message.strip(), score, now_iso,
                ),
            )

        return {
            "accepted": True,
            "reason": "suggestion_created",
            "score": score,
            "opportunity": {
                "id": opportunity_id,
                "title": title.strip(),
                "message": message.strip(),
                "status": "pending",
                "created_at": now_iso,
            },
        }

    def list_opportunities(self, limit=30):
        limit = max(1, min(int(limit), 100))
        with self._lock, self._connect() as db:
            rows = db.execute(
                "SELECT id, title, message, score, status, created_at, "
                "delivered_at FROM proactive_opportunities "
                "WHERE status = 'pending' ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def update_opportunity_status(self, opportunity_id, status):
        if status not in {"delivered", "dismissed"}:
            raise ValueError("status must be delivered or dismissed.")
        with self._lock, self._connect() as db:
            cursor = db.execute(
                "UPDATE proactive_opportunities SET status = ?, "
                "delivered_at = CASE WHEN ? = 'delivered' "
                "THEN ? ELSE delivered_at END "
                "WHERE id = ? AND status = 'pending'",
                (
                    status, status,
                    datetime.now(timezone.utc).isoformat(),
                    opportunity_id,
                ),
            )
        return cursor.rowcount == 1
