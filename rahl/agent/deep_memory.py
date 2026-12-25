"""RAHL Stage 14.10 — additive deep-memory extension.

Preserves the original conversation archive and existing RAHLMemory APIs.
Adds episodic records, attributable memory items, entity relationships,
temporal status, retrieval and non-destructive consolidation.
"""

import re
import sqlite3
from datetime import datetime, timezone


def _now():
    return datetime.now(timezone.utc).isoformat()


def _normalise(text):
    return " ".join(str(text).lower().split())


def _tokens(text):
    return {
        word for word in re.findall(r"[a-z0-9_-]{2,}", str(text).lower())
        if word not in {
            "the", "and", "that", "this", "with", "from", "have",
            "what", "when", "where", "which", "would", "could",
            "should", "your", "you", "are", "was", "were", "for",
            "about", "into", "then", "than", "them", "they",
            "their", "there", "here", "will", "just", "does",
            "did", "how", "why", "who", "can", "not"
        }
    }


def _extract_facts(content):
    """Conservative extraction: questions and casual greetings are excluded."""
    text = str(content).strip()
    lower = text.lower()

    if not text or len(text) < 12:
        return []

    if text.endswith("?") or re.match(
        r"^(what|why|when|where|who|which|how|can you|could you|"
        r"would you|did you|do you|is it|are you)\b",
        lower
    ):
        return []

    patterns = [
        (r"\bmy preference is\b", "preference"),
        (r"\bi prefer\b", "preference"),
        (r"\bi like\b", "preference"),
        (r"\bi dislike\b", "preference"),
        (r"\bi don't like\b", "preference"),
        (r"\bi do not like\b", "preference"),
        (r"\bmy goal is\b", "goal"),
        (r"\bi want\b", "goal"),
        (r"\bi need\b", "goal"),
        (r"\bi decided\b", "decision"),
        (r"\bwe decided\b", "decision"),
        (r"\bwe agreed\b", "decision"),
        (r"\bmy project\b", "project"),
        (r"\bthe project\b", "project"),
        (r"\bmy name is\b", "personal_fact"),
        (r"\bi live in\b", "personal_fact"),
        (r"\bi work\b", "personal_fact"),
        (r"\bfrom now on\b", "instruction"),
        (r"\balways\b", "instruction"),
        (r"\bnever\b", "instruction"),
        (r"\bmake sure\b", "instruction"),
        (r"\bplease ensure\b", "instruction"),
        (r"\bi will\b", "commitment"),
        (r"\bi am going to\b", "commitment"),
        (r"\bmy codename is\b", "project"),
        (r"\bthe codename is\b", "project"),
    ]

    found = []
    for pattern, category in patterns:
        if re.search(pattern, lower):
            found.append((category, text))
            break

    return found


def install_deep_memory(memory_class):
    """Attach the extension without replacing the original memory class."""

    if getattr(memory_class, "_stage1410_installed", False):
        return

    original_add_message = memory_class.add_message
    original_delete_session = memory_class.delete_session

    def initialise_deep_schema(self):
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS memory_episodes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id INTEGER,
                    message_id INTEGER,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    normalized_content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(session_id) REFERENCES sessions(id),
                    FOREIGN KEY(message_id) REFERENCES messages(id)
                );

                CREATE INDEX IF NOT EXISTS idx_memory_episodes_session
                ON memory_episodes(session_id);

                CREATE INDEX IF NOT EXISTS idx_memory_episodes_normalized
                ON memory_episodes(normalized_content);

                CREATE TABLE IF NOT EXISTS deep_memory_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    content TEXT NOT NULL,
                    normalized_content TEXT NOT NULL,
                    confidence REAL NOT NULL DEFAULT 0.75,
                    importance INTEGER NOT NULL DEFAULT 3,
                    status TEXT NOT NULL DEFAULT 'active',
                    source_session_id INTEGER,
                    source_message_id INTEGER,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    superseded_by INTEGER,
                    FOREIGN KEY(source_session_id) REFERENCES sessions(id),
                    FOREIGN KEY(source_message_id) REFERENCES messages(id),
                    FOREIGN KEY(superseded_by) REFERENCES deep_memory_items(id)
                );

                CREATE INDEX IF NOT EXISTS idx_deep_memory_status
                ON deep_memory_items(status, category);

                CREATE INDEX IF NOT EXISTS idx_deep_memory_source
                ON deep_memory_items(source_message_id);

                CREATE TABLE IF NOT EXISTS memory_entities (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    normalized_name TEXT NOT NULL,
                    entity_type TEXT NOT NULL DEFAULT 'topic',
                    created_at TEXT NOT NULL,
                    UNIQUE(normalized_name, entity_type)
                );

                CREATE TABLE IF NOT EXISTS memory_relations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_entity_id INTEGER NOT NULL,
                    relation TEXT NOT NULL,
                    target_entity_id INTEGER NOT NULL,
                    source_message_id INTEGER,
                    confidence REAL NOT NULL DEFAULT 0.7,
                    created_at TEXT NOT NULL,
                    UNIQUE(source_entity_id, relation, target_entity_id),
                    FOREIGN KEY(source_entity_id) REFERENCES memory_entities(id),
                    FOREIGN KEY(target_entity_id) REFERENCES memory_entities(id),
                    FOREIGN KEY(source_message_id) REFERENCES messages(id)
                );
            """)

    def add_deep_episode(self, session_id, message_id, role, content):
        now = _now()
        normalized = _normalise(content)

        with self._connect() as conn:
            conn.execute("""
                INSERT INTO memory_episodes
                (session_id, message_id, role, content,
                 normalized_content, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (session_id, message_id, role, content, normalized, now))

            if role != "user":
                return

            for category, fact in _extract_facts(content):
                key = _normalise(fact)

                existing = conn.execute("""
                    SELECT id FROM deep_memory_items
                    WHERE normalized_content = ? AND status = 'active'
                    LIMIT 1
                """, (key,)).fetchone()

                if existing:
                    conn.execute("""
                        UPDATE deep_memory_items
                        SET updated_at = ?
                        WHERE id = ?
                    """, (now, existing[0]))
                    continue

                cursor = conn.execute("""
                    INSERT INTO deep_memory_items
                    (category, content, normalized_content, confidence,
                     importance, status, source_session_id,
                     source_message_id, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?, ?)
                """, (
                    category, fact, key, 0.75, 4,
                    session_id, message_id, now, now
                ))

                # Preserve compatibility with the existing memory retrieval
                # path used by RAHLRuntime.chat().
                try:
                    self.remember(fact, category=category)
                except Exception:
                    pass

    def deep_add_message(self, session_id, role, content):
        result = original_add_message(self, session_id, role, content)

        try:
            with self._connect() as conn:
                row = conn.execute("""
                    SELECT id FROM messages
                    WHERE session_id = ? AND role = ? AND content = ?
                    ORDER BY id DESC LIMIT 1
                """, (session_id, role, content)).fetchone()

            if row:
                add_deep_episode(
                    self, session_id, row[0], role, content
                )
        except Exception as exc:
            # The original message is already safely stored. A deep-memory
            # extension error must not erase or invalidate that message.
            print("DEEP MEMORY WARNING:", repr(exc))

        return result

    def retrieve_deep_memory(self, query, limit=12, include_superseded=False):
        query_tokens = _tokens(query)
        if not query_tokens:
            return []

        initialise_deep_schema(self)

        with self._connect() as conn:
            if include_superseded:
                rows = conn.execute("""
                    SELECT id, category, content, status, confidence,
                           source_session_id, source_message_id, created_at
                    FROM deep_memory_items
                    ORDER BY updated_at DESC
                    LIMIT 500
                """).fetchall()
            else:
                rows = conn.execute("""
                    SELECT id, category, content, status, confidence,
                           source_session_id, source_message_id, created_at
                    FROM deep_memory_items
                    WHERE status = 'active'
                    ORDER BY updated_at DESC
                    LIMIT 500
                """).fetchall()

        ranked = []
        for row in rows:
            content_tokens = _tokens(row[2])
            overlap = len(query_tokens & content_tokens)
            if overlap:
                score = overlap / max(1, len(query_tokens))
                ranked.append((score, row))

        ranked.sort(key=lambda item: (item[0], item[1][7]), reverse=True)

        return [
            {
                "id": row[0],
                "category": row[1],
                "content": row[2],
                "status": row[3],
                "confidence": row[4],
                "source_session_id": row[5],
                "source_message_id": row[6],
                "created_at": row[7],
                "relevance": round(score, 3),
            }
            for score, row in ranked[:max(1, int(limit))]
        ]

    def get_memory_episodes(self, query=None, limit=20):
        initialise_deep_schema(self)

        with self._connect() as conn:
            if query:
                tokens = list(_tokens(query))
                if not tokens:
                    return []
                clauses = " OR ".join(
                    ["normalized_content LIKE ?" for _ in tokens[:8]]
                )
                params = [f"%{word}%" for word in tokens[:8]]
                rows = conn.execute(f"""
                    SELECT id, session_id, message_id, role, content, created_at
                    FROM memory_episodes
                    WHERE {clauses}
                    ORDER BY id DESC LIMIT ?
                """, (*params, max(1, int(limit)))).fetchall()
            else:
                rows = conn.execute("""
                    SELECT id, session_id, message_id, role, content, created_at
                    FROM memory_episodes
                    ORDER BY id DESC LIMIT ?
                """, (max(1, int(limit)),)).fetchall()

        return [
            {
                "id": r[0], "session_id": r[1], "message_id": r[2],
                "role": r[3], "content": r[4], "created_at": r[5]
            }
            for r in rows
        ]

    def add_memory_entity(self, name, entity_type="topic"):
        initialise_deep_schema(self)
        name = str(name).strip()
        if not name:
            raise ValueError("Entity name cannot be empty.")

        with self._connect() as conn:
            conn.execute("""
                INSERT OR IGNORE INTO memory_entities
                (name, normalized_name, entity_type, created_at)
                VALUES (?, ?, ?, ?)
            """, (name, _normalise(name), entity_type, _now()))

            row = conn.execute("""
                SELECT id, name, entity_type FROM memory_entities
                WHERE normalized_name = ? AND entity_type = ?
            """, (_normalise(name), entity_type)).fetchone()

        return {"id": row[0], "name": row[1], "type": row[2]}

    def link_memory_entities(
        self, source, relation, target, source_message_id=None
    ):
        left = add_memory_entity(self, source)
        right = add_memory_entity(self, target)
        initialise_deep_schema(self)

        with self._connect() as conn:
            conn.execute("""
                INSERT OR IGNORE INTO memory_relations
                (source_entity_id, relation, target_entity_id,
                 source_message_id, confidence, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                left["id"], str(relation), right["id"],
                source_message_id, 0.7, _now()
            ))

        return {"source": left, "relation": relation, "target": right}

    def search_memory_graph(self, query=None, limit=30):
        initialise_deep_schema(self)

        with self._connect() as conn:
            if query:
                term = f"%{_normalise(query)}%"
                rows = conn.execute("""
                    SELECT a.name, r.relation, b.name, r.confidence
                    FROM memory_relations r
                    JOIN memory_entities a ON a.id = r.source_entity_id
                    JOIN memory_entities b ON b.id = r.target_entity_id
                    WHERE a.normalized_name LIKE ?
                       OR b.normalized_name LIKE ?
                       OR r.relation LIKE ?
                    ORDER BY r.id DESC LIMIT ?
                """, (term, term, term, max(1, int(limit)))).fetchall()
            else:
                rows = conn.execute("""
                    SELECT a.name, r.relation, b.name, r.confidence
                    FROM memory_relations r
                    JOIN memory_entities a ON a.id = r.source_entity_id
                    JOIN memory_entities b ON b.id = r.target_entity_id
                    ORDER BY r.id DESC LIMIT ?
                """, (max(1, int(limit)),)).fetchall()

        return [
            {"source": r[0], "relation": r[1],
             "target": r[2], "confidence": r[3]}
            for r in rows
        ]

    def supersede_memory_item(self, old_id, new_content, category=None):
        initialise_deep_schema(self)
        now = _now()
        normalized = _normalise(new_content)

        with self._connect() as conn:
            old = conn.execute("""
                SELECT category, source_session_id
                FROM deep_memory_items WHERE id = ?
            """, (old_id,)).fetchone()

            if not old:
                raise ValueError(f"Memory item {old_id} was not found.")

            cursor = conn.execute("""
                INSERT INTO deep_memory_items
                (category, content, normalized_content, confidence,
                 importance, status, source_session_id,
                 created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?)
            """, (
                category or old[0], new_content, normalized,
                0.85, 4, old[1], now, now
            ))

            new_id = cursor.lastrowid
            conn.execute("""
                UPDATE deep_memory_items
                SET status = 'superseded', superseded_by = ?, updated_at = ?
                WHERE id = ?
            """, (new_id, now, old_id))

        return {"old_id": old_id, "new_id": new_id, "status": "superseded"}

    def consolidate_deep_memory(self):
        """Mark duplicate active items; never deletes messages or episodes."""
        initialise_deep_schema(self)
        now = _now()
        changed = 0

        with self._connect() as conn:
            rows = conn.execute("""
                SELECT id, normalized_content
                FROM deep_memory_items
                WHERE status = 'active'
                ORDER BY id ASC
            """).fetchall()

            seen = {}
            for item_id, normalized in rows:
                if normalized in seen:
                    conn.execute("""
                        UPDATE deep_memory_items
                        SET status = 'superseded',
                            superseded_by = ?, updated_at = ?
                        WHERE id = ?
                    """, (seen[normalized], now, item_id))
                    changed += 1
                else:
                    seen[normalized] = item_id

        return {"duplicates_marked_superseded": changed,
                "original_conversations_preserved": True}

    def deep_delete_session(self, session_id):
        # Remove dependent deep-memory records before the original
        # session deletion, preserving SQLite foreign-key integrity.
        initialise_deep_schema(self)

        with self._connect() as conn:
            message_rows = conn.execute(
                "SELECT id FROM messages WHERE session_id = ?",
                (session_id,)
            ).fetchall()

            message_ids = [row[0] for row in message_rows]

            conn.execute(
                "DELETE FROM memory_episodes WHERE session_id = ?",
                (session_id,)
            )

            conn.execute(
                "DELETE FROM deep_memory_items WHERE source_session_id = ?",
                (session_id,)
            )

            if message_ids:
                placeholders = ",".join("?" for _ in message_ids)

                conn.execute(
                    f"DELETE FROM memory_relations "
                    f"WHERE source_message_id IN ({placeholders})",
                    message_ids
                )

        # Keep the original deletion behaviour for existing RAHL tables.
        return original_delete_session(self, session_id)

    memory_class.initialise_deep_schema = initialise_deep_schema
    memory_class.add_deep_episode = add_deep_episode
    memory_class.delete_session = deep_delete_session
    memory_class.add_message = deep_add_message
    memory_class.retrieve_deep_memory = retrieve_deep_memory
    memory_class.get_memory_episodes = get_memory_episodes
    memory_class.add_memory_entity = add_memory_entity
    memory_class.link_memory_entities = link_memory_entities
    memory_class.search_memory_graph = search_memory_graph
    memory_class.supersede_memory_item = supersede_memory_item
    memory_class.consolidate_deep_memory = consolidate_deep_memory
    memory_class._stage1410_installed = True
