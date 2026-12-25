"""RAHL autonomous, read-only multi-source research intelligence."""

import json
import re
import sqlite3
import hashlib
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from .web_tools import RAHLWebTools


class RAHLResearchIntelligence:
    """Research the public web, collect evidence and preserve reports."""

    def __init__(self, data_directory, web_tools=None):
        self.data_directory = Path(data_directory)
        self.data_directory.mkdir(parents=True, exist_ok=True)
        self.database = self.data_directory / "rahl_research.sqlite3"
        self.web = web_tools or RAHLWebTools()
        self._initialize()

    def _connect(self):
        connection = sqlite3.connect(self.database, timeout=20)
        connection.row_factory = sqlite3.Row
        return connection

    @contextmanager
    def _connection(self):
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self):
        with self._connection() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS research_reports (
                    id TEXT PRIMARY KEY,
                    query TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    report_json TEXT NOT NULL
                )
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS idx_research_created
                ON research_reports(created_at)
            """)

    @staticmethod
    def _queries(query, max_queries):
        """Create focused search variations without inventing facts."""
        candidates = [
            query.strip(),
            query.strip() + " latest developments",
            query.strip() + " analysis and evidence",
            query.strip() + " official information",
        ]

        result = []
        for item in candidates:
            if item not in result:
                result.append(item)
            if len(result) >= max_queries:
                break
        return result

    @staticmethod
    def _domain(url):
        return (urlparse(url).hostname or "").lower()

    @staticmethod
    def _sentences(content):
        return [
            re.sub(r"\s+", " ", item).strip()
            for item in re.split(r"(?<=[.!?])\s+", content)
            if len(item.strip()) >= 35
        ]

    def _compare(self, sources):
        """Find recurring textual evidence; do not infer agreement."""
        evidence = {}

        for source in sources:
            seen = set()
            for sentence in self._sentences(source["content"]):
                key = re.sub(r"[^a-z0-9]+", " ", sentence.lower()).strip()
                if len(key) < 35 or key in seen:
                    continue
                seen.add(key)
                evidence.setdefault(key, []).append({
                    "title": source["title"],
                    "url": source["url"],
                })

        recurring = [
            {
                "statement": key,
                "source_count": len(refs),
                "sources": refs,
            }
            for key, refs in evidence.items()
            if len(refs) >= 2
        ]

        return {
            "recurring_textual_evidence": recurring[:15],
            "method": (
                "Exact normalized sentence matching across retrieved pages. "
                "This identifies textual overlap, not independent confirmation."
            ),
        }

    def research_web(self, query=None, max_sources=5, max_queries=3, queries=None):
        if type(max_sources) is not int or not 1 <= max_sources <= 8:
            raise ValueError("max_sources must be between 1 and 8.")

        if type(max_queries) is not int or not 1 <= max_queries <= 4:
            raise ValueError("max_queries must be between 1 and 4.")

        if queries is not None:
            if query is not None:
                raise ValueError("Supply query or queries, not both.")

            if not isinstance(queries, list) or not queries:
                raise ValueError("queries must be a non-empty list of search questions.")

            normalized = []
            for item in queries:
                if not isinstance(item, str) or not item.strip():
                    raise ValueError("Every search query must be a non-empty string.")
                item = item.strip()
                if len(item) > 500:
                    raise ValueError("A search query is too long.")
                if item not in normalized:
                    normalized.append(item)

            search_queries = normalized[:max_queries]
            query = " | ".join(search_queries)
        else:
            if not isinstance(query, str) or not query.strip():
                raise ValueError("A research question is required.")

            query = query.strip()
            if len(query) > 500:
                raise ValueError("Research question is too long.")

            search_queries = self._queries(query, max_queries)

        collected = {}
        searches = []
        errors = []

        for search_query in search_queries:
            if len(collected) >= max_sources:
                break

            try:
                result = self.web.web_search(search_query, max_results=8)
                searches.append({
                    "query": search_query,
                    "result_count": result.get("result_count", 0),
                })

                for item in result.get("results", []):
                    url = item.get("url", "").strip()
                    if not url:
                        continue

                    canonical = url.split("#", 1)[0].rstrip("/")
                    if canonical in collected:
                        continue

                    collected[canonical] = {
                        "title": item.get("title", ""),
                        "url": url,
                    }

                    if len(collected) >= max_sources:
                        break

            except Exception as exc:
                errors.append({
                    "query": search_query,
                    "error": type(exc).__name__,
                })

        sources = []

        for item in collected.values():
            try:
                page = self.web.open_web_page(
                    item["url"], max_chars=12000
                )

                content = page.get("content", "").strip()
                if not content:
                    continue

                sources.append({
                    "title": page.get("title") or item["title"],
                    "url": page.get("url") or item["url"],
                    "domain": self._domain(item["url"]),
                    "content": content,
                    "truncated": page.get("truncated", False),
                })

            except Exception as exc:
                errors.append({
                    "url": item["url"],
                    "error": type(exc).__name__,
                })

        report_id = hashlib.sha256(
            (query + datetime.now(timezone.utc).isoformat()).encode()
        ).hexdigest()[:20]

        report = {
            "id": report_id,
            "status": "completed" if sources else "no_sources",
            "query": query,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "searches": searches,
            "source_count": len(sources),
            "sources": sources,
            "cross_source_analysis": self._compare(sources),
            "limitations": [
                "Only publicly accessible HTML pages were retrieved.",
                "JavaScript-dependent content may be unavailable.",
                "Retrieved statements require critical evaluation.",
                "Textual overlap does not establish independent verification.",
            ],
            "errors": errors,
        }

        with self._connection() as db:
            db.execute(
                "INSERT INTO research_reports VALUES (?, ?, ?, ?)",
                (
                    report_id,
                    query,
                    report["created_at"],
                    json.dumps(report, ensure_ascii=False),
                ),
            )

        return report

    def get_report(self, report_id):
        with self._connection() as db:
            row = db.execute(
                "SELECT report_json FROM research_reports WHERE id = ?",
                (report_id,),
            ).fetchone()

        return json.loads(row["report_json"]) if row else None

    def list_reports(self, limit=20):
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100.")

        with self._connection() as db:
            rows = db.execute(
                "SELECT id, query, created_at FROM research_reports "
                "ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()

        return [dict(row) for row in rows]


def register_research_tool(registry, data_directory, web_tools=None):
    research = RAHLResearchIntelligence(
        data_directory,
        web_tools=web_tools,
    )

    registry.register(
        "research_web",
        (
            "Conduct multi-query public-web research. Collect multiple "
            "web sources, extract evidence, compare textual overlap, "
            "and save a structured research report. Read-only."
        ),
        research.research_web,
        permission="read",
    )

    return research
